"""Request-local canonical graph views. Never writes GraphML or vectors.

Aliases are identity metadata, never traversable relationship edges. Every edge
in a view retains its original endpoints and scoped source chunk identifiers.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import unicodedata

import networkx as nx

STRATEGIES = {"none", "casefold", "curated"}
TYPE_ALIASES = {"concept":"concept", "person":"person", "persoon":"person",
    "organization":"organization", "organisatie":"organization", "content":"content",
    "method":"method", "methode":"method", "data":"data", "event":"event",
    "evenement":"event", "gebeurtenis":"event", "location":"location", "locatie":"location",
    "artifact":"artifact", "naturalobject":"naturalobject", "creature":"creature"}


def name_key(value):
    return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())


def entity_type(value):
    return TYPE_ALIASES.get(name_key(value))


def source_ids(record):
    return set(record.get("source_id", "").split("<SEP>")) - {""}


@dataclass
class CanonicalView:
    graph: nx.Graph
    member_to_node: dict
    alias_names: dict
    metadata: dict


def load_registry(root):
    path = Path(root)/"entity_resolution_aliases.json"
    if not path.exists():
        return {"version":1,"groups":[]}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not isinstance(value.get("groups"), list):
        raise ValueError("Het aliasregister heeft geen geldig formaat.")
    return value


def canonical_view(scoped_graph, strategy="none", registry=None, allowed_source_ids=None):
    """Input must already be scoped; optional allowed IDs enforce that boundary.

    Same spelling is a candidate, not proof of identity. The casefold experiment
    deliberately uses a conservative type-compatible rule, audited separately.
    Curated joins additionally require an approved source definition IN scope.
    """
    if strategy not in STRATEGIES:
        raise ValueError("Onbekende entity-resolutionstrategie.")
    if allowed_source_ids is not None:
        for _, record in scoped_graph.nodes(data=True):
            if not source_ids(record) <= allowed_source_ids:
                raise ValueError("Ongeselecteerde nodebron vóór entity resolution.")
        for _, _, record in scoped_graph.edges(data=True):
            if not source_ids(record) <= allowed_source_ids:
                raise ValueError("Ongeselecteerde relatiebron vóór entity resolution.")
    if strategy == "none":
        return CanonicalView(scoped_graph, {n:n for n in scoped_graph}, {}, {
            "strategy":"none","input_nodes":len(scoped_graph),"output_nodes":len(scoped_graph),
            "input_edges":scoped_graph.number_of_edges(),"output_edges":scoped_graph.number_of_edges(),
            "merged_groups":[],"node_reduction":0,"alias_edges_added":0})
    parent={n:n for n in scoped_graph}
    def find(n):
        while parent[n] != n:
            parent[n]=parent[parent[n]]; n=parent[n]
        return n
    def union(members):
        leader=min(find(n) for n in members)
        for n in members: parent[find(n)]=leader
    grouped=defaultdict(list)
    for n,record in scoped_graph.nodes(data=True):
        typ=entity_type(record.get("entity_type", ""))
        if typ is not None:
            grouped[(name_key(n),typ)].append(n)
    for members in grouped.values():
        if len(members)>1: union(members)
    approved=[]; skipped=[]
    if strategy == "curated":
        available = allowed_source_ids if allowed_source_ids is not None else set().union(*(source_ids(d) for _,d in scoped_graph.nodes(data=True)))
        for group in (registry or {}).get("groups",[]):
            if group.get("status") != "approved": continue
            members=[n for n in group.get("members",[]) if n in scoped_graph]
            proof_ids=set(p["chunk_id"] for p in group.get("proofs",[]) if p.get("chunk_id") in available)
            compatible=bool(members) and all(entity_type(scoped_graph.nodes[n].get("entity_type","")) == group.get("entity_type") for n in members)
            if len(members)<2 or not proof_ids or not compatible:
                skipped.append({"concept_id":group.get("concept_id"),"reason":"insufficient scoped members/proof or incompatible type"})
                continue
            union(members)
            approved.append({**group,"members":members,"proofs":[p for p in group["proofs"] if p["chunk_id"] in proof_ids]})
    classes=defaultdict(list)
    for n in scoped_graph:classes[find(n)].append(n)
    graph=nx.Graph(); mapping={}; groups=[]; names={}
    for members in classes.values():
        members=sorted(members)
        controls=[g for g in approved if set(g["members"]) & set(members)]
        preferred=next((g["preferred_name"] for g in controls if g.get("preferred_name") in members), members[0])
        ids=set().union(*(source_ids(scoped_graph.nodes[n]) for n in members))
        typ=entity_type(scoped_graph.nodes[members[0]].get("entity_type",""))
        concept_id="er-"+hashlib.sha256((str(typ)+"\0"+"\0".join(members)).encode()).hexdigest()[:24]
        graph.add_node(preferred,source_id="<SEP>".join(sorted(ids)),entity_type=typ,
                       original_members=members,concept_id=concept_id)
        for n in members:mapping[n]=preferred
        if len(members)>1:
            groups.append({"canonical_node":preferred,"concept_id":concept_id,"members":members,"entity_type":typ,
                "rule":"source_approved" if controls else "casefold_type_compatible",
                "source_ids":sorted(ids),"definition_source_ids":sorted({p["chunk_id"] for g in controls for p in g["proofs"]})})
        for g in controls:
            for alias in g.get("query_aliases",[]): names[alias]=preferred
    dropped=[]
    for a,b,record in scoped_graph.edges(data=True):
        ca,cb=mapping[a],mapping[b]
        original={"source":a,"target":b,"source_ids":sorted(source_ids(record)),"weight":float(record.get("weight",1))}
        if ca==cb:
            dropped.append(original)
            continue  # A statement between equivalent labels is not a new hop.
        if not graph.has_edge(ca,cb):graph.add_edge(ca,cb,source_id="",weight=0.,original_edges=[])
        data=graph[ca][cb]
        data["source_id"]="<SEP>".join(sorted(source_ids(data)|source_ids(record)))
        data["weight"]=max(data["weight"],original["weight"])
        data["original_edges"].append(original)
    return CanonicalView(graph,mapping,names,{"strategy":strategy,"input_nodes":len(scoped_graph),"output_nodes":len(graph),
        "input_edges":scoped_graph.number_of_edges(),"output_edges":graph.number_of_edges(),
        "merged_groups":sorted(groups,key=lambda g:g["canonical_node"]),"node_reduction":len(scoped_graph)-len(graph),
        "alias_edges_added":0,"internal_original_edges_not_traversed":dropped,"curated_groups_skipped":skipped,
        "edge_weight_rule":"maximum original weight; source_ids union; no duplicate weight summation",
        "warning":"Canonical paths may join original edges via verified naming identity; identity is not a substantive relation."})


def path_provenance(view, path):
    """Expose original assertions for each hop; never invent an alias assertion."""
    edges=[]
    for a,b in zip(path,path[1:]):
        record=view.graph[a][b]
        originals=record.get("original_edges") or [{"source":a,"target":b,"source_ids":sorted(source_ids(record)),"weight":record.get("weight",1)}]
        edges.append({"source":a,"target":b,"original_edges":originals})
    joins=[]
    for node in path[1:-1]:
        members=view.graph.nodes[node].get("original_members",[node])
        if len(members)>1: joins.append({"canonical_node":node,"members":members,"kind":"identity_join_not_relation"})
    return {"original_edge_provenance":edges,"identity_joins":joins}
