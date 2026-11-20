"""Small, diverse concept suggestions; provenance remains in retrieval metadata."""
import re

from backend.pipeline.path_context import normalize
from backend.pipeline.text_matching import terms


def concept_paths(paths, titles, limit=4):
    titles = {normalize(title) for title in titles}
    candidates = []
    for path in paths:
        nodes = path["nodes"]
        if any(normalize(node) in titles or re.match(
                r"^(?:tabel|figuur|schema|hoofdstuk|bijlage)\s+\d", normalize(node)) for node in nodes):
            continue
        candidates.append(path)
    # Short, distinct paths are more useful than four near-identical walks.
    selected, seen = [], []
    for path in sorted(candidates, key=lambda p: (len(p["nodes"]), -p.get("score", 0), p["nodes"])):
        nodes = {normalize(node) for node in path["nodes"]}
        if any(nodes <= previous or previous <= nodes for previous in seen):
            continue
        selected.append(path)
        seen.append(nodes)
        if len(selected) == limit:
            break
    return selected


def source_concepts(graph, query):
    """Fallback direct relations from already admitted sources, never a search.

    The caller passes a graph scoped to admitted original passages. Question
    overlap keeps this a short reading suggestion rather than a general graph.
    """
    words = terms(query)
    normalized_query = " " + normalize(query) + " "
    generic = {"scp", "nederland", "onderzoek", "beleid", "overheid", "mensen",
               "sociaal en cultureel planbureau", "sociaal en cultureel planbureau scp"}
    paths = []
    for a, b, record in graph.edges(data=True):
        if normalize(a) in generic or normalize(b) in generic:
            continue
        overlap = len((terms(a) | terms(b)) & words)
        ids = [cid for cid in record.get("source_id", "").split("<SEP>") if cid]
        literal = any(" " + normalize(node) + " " in normalized_query for node in (a, b))
        if ids and (overlap >= 2 or literal):
            paths.append({"nodes": sorted([a, b]), "edge_source_ids": [ids],
                          "score": overlap / (1 + graph.degree(a) + graph.degree(b))})
    return paths
