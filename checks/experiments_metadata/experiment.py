"""Offline metadata/typed-graph component trial. Never calls a model provider."""
from __future__ import annotations
import argparse
from collections import defaultdict
import hashlib
import importlib.metadata
import json
import logging
from pathlib import Path
import re
import socket
import statistics
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
REPO=ROOT.parents[1]
sys.path.insert(0,str(REPO))
from backend.pipeline.evidence_retrieval import LexicalIndex, fusion, ordered
from backend.pipeline.passage_units import PassageIndex
from backend.pipeline.text_matching import terms
from freeze_corpus import normal
import networkx as nx
from pypdf import PdfReader
import tiktoken

BIBLIOGRAPHIC=re.compile(r'auteur|schrijv|geschreven|schreef|titelpagina|colofon|planbureaus|gedrukte titel',re.I)
ATTRIBUTION=re.compile(r'(?:welk|welke|in welk) (?:rapport|publicatie)',re.I)

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def write(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def blocked_network(*args,**kwargs):raise RuntimeError('Network disabled for this offline experiment.')

class Catalog:
    def __init__(self,docs):
        self.by_id={d['id']:d for d in docs}
        self.by_file_path={d['pdf_url']:d for d in docs}
    def document_for_chunk(self,chunk):
        doc=self.by_file_path.get(chunk['file_path'])
        return (doc['id'],doc) if doc else None

class Components:
    """No gold/question records are accepted by this retrieval implementation."""
    def __init__(self,docs,chunks,corpus_parent,encoder):
        self.docs={d['id']:d for d in docs};self.encoder=encoder
        catalog=Catalog(docs)
        # Same canonical-source preference as production EvidenceRetriever.
        self.chunks={k:v for k,v in chunks.items() if v['file_path'] in catalog.by_file_path}
        passages=PassageIndex(corpus_parent,self.chunks,catalog)
        self.units={u['evidence_id']:u for cid in self.chunks for u in passages.split_chunk(cid)}
        self.lexical=LexicalIndex({k:u['text'] for k,u in self.units.items()})
        self.author_units={d:sorted(k for k,u in self.units.items()
             if u['document']==d and self.docs[d]['author_page'] in u['pages']) for d in self.docs}
        self.authors=defaultdict(set)
        for d in docs:
            for name in d['authors']+d['corporate_authors']:self.authors[normal(name)].add(d['id'])
        self.titles={d['id']:[normal(t) for t in d['title_aliases']] for d in docs}
        self.graph=nx.DiGraph()
        for d in docs:
            report=f'report:{d["id"]}';self.graph.add_node(report,kind='report')
            for name in d['authors']+d['corporate_authors']:
                author='author:'+normal(name);self.graph.add_node(author,kind='author')
                self.graph.add_edge(author,report,kind='AUTHORED')
            for pid,u in self.units.items():
                if u['document']!=d['id']:continue
                self.graph.add_node(pid,kind='passage')
                self.graph.add_edge(report,pid,kind='CONTAINS',authorship_support=pid in self.author_units[d['id']])
        self.metadata_tokens=len(encoder.encode(json.dumps(docs,ensure_ascii=False)))

    def classify(self,query):
        if BIBLIOGRAPHIC.search(query):return 'bibliographic'
        if ATTRIBUTION.search(query):return 'passage_attribution'
        return 'substantive'

    def seeds(self,query):
        """Select by source labels; never by benchmark IDs, gold facts or strata."""
        q=normal(query)
        exact_titles=[d for d,labels in self.titles.items() if any(t in q for t in labels)]
        # Longest matching title wins, avoiding overlapping title aliases.
        if exact_titles:
            length=max(max(len(t) for t in self.titles[d] if t in q) for d in exact_titles)
            return [d for d in exact_titles if max(len(t) for t in self.titles[d] if t in q)==length],[]
        authors=[name for name in self.authors if re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',q)]
        if authors:return [],authors
        words=terms(query)
        overlaps={d:max(len(words & terms(t)) for t in labels) for d,labels in self.titles.items()}
        best=max(overlaps.values(),default=0)
        return ([d for d in self.docs if overlaps[d]==best] if best>=2 else []),[]

    def metadata(self,query,representation):
        reports,authors=self.seeds(query)
        if representation=='flat':
            ids=sorted(set(reports)|{d for name in authors for d in self.authors[name]})
            candidates=[pid for d in ids for pid in self.author_units[d]]
        else:
            nodes={f'report:{d}' for d in reports}
            for name in authors:
                nodes.update(n for n in self.graph.successors('author:'+name)
                             if self.graph.edges['author:'+name,n]['kind']=='AUTHORED')
            candidates=sorted(pid for report in nodes for pid in self.graph.successors(report)
                        if self.graph.edges[report,pid]['authorship_support'])
            ids=sorted(int(n.split(':')[1]) for n in nodes)
        # Stable doc/page/source ordering makes flat/graph representations comparable.
        return sorted(set(candidates),key=lambda p:(self.units[p]['document'],self.units[p]['pages'],self.units[p]['start'],p)),ids

    def retrieve(self,query,representation,router,budget,maximum):
        lane=self.classify(query)
        baseline=self.lexical.search(query,limit=80)
        metadata=[];reports=[]
        if representation!='baseline':metadata,reports=self.metadata(query,representation)
        if representation=='baseline':ranked=baseline
        elif router and lane=='bibliographic':ranked=metadata if metadata else baseline
        elif router:ranked=baseline
        else:ranked=ordered(fusion([baseline,metadata]))
        selected=[];tokens=2
        for pid in ranked:
            u=self.units[pid]
            item={'id':pid,'document':u['document'],'title':u['title'],'pages':u['pages'],'text':u['text']}
            candidate=selected+[item]
            size=len(self.encoder.encode(json.dumps(candidate,ensure_ascii=False,separators=(',',':'))))
            if size>budget:continue
            selected=candidate;tokens=size
            if len(selected)>=maximum:break
        return selected,{'route':lane,'metadata_documents':reports,'metadata_candidate_count':len(metadata),'context_tokens':tokens,'query_tokens':len(self.encoder.encode(query))}

def verify_gold(docs,questions,pdf_dir):
    """Gold is evaluator-only and read after retrieval components are created."""
    readers={d['id']:PdfReader(pdf_dir/d['filename']) for d in docs}
    count=0
    for q in questions:
        for atom in q['gold_atoms']:
            count+=1
            page=readers[atom['document']].pages[atom['page']-1].extract_text()
            if normal(atom['span']) not in normal(page):raise ValueError(f'Gold source verification failed: {q["id"]}')
    return count


def score(question,selected):
    atoms=question['gold_atoms']
    if not atoms:return {'atom_recall':None,'complete_evidence':None,'matched_atoms':0,'total_atoms':0}
    hits=[any(u['document']==a['document'] and a['page'] in u['pages']
              and normal(a['span']) in normal(u['text']) for u in selected) for a in atoms]
    return {'atom_recall':sum(hits)/len(atoms),'complete_evidence':all(hits),
            'matched_atoms':sum(hits),'total_atoms':len(atoms)}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['freeze','run'])
    parser.add_argument('--corpus-dir',type=Path,required=True)
    parser.add_argument('--chunks-file',type=Path,required=True)
    parser.add_argument('--output',type=Path,default=ROOT/'results.json')
    args=parser.parse_args()
    logging.getLogger('pypdf').setLevel(logging.ERROR)
    # Tokenizer uses its installed cache. Any attempt to fetch data or call APIs fails.
    socket.socket.connect=blocked_network
    encoder=tiktoken.get_encoding('cl100k_base')
    docs=read(ROOT/'corpus.json')['documents']
    for d in docs:
        if digest(args.corpus_dir/d['filename'])!=d['sha256']:raise ValueError('Source PDF hash changed.')
    chunks=read(args.chunks_file)
    components=Components(docs,chunks,args.corpus_dir.parent,encoder)
    questions=read(ROOT/'questions.json')['questions']
    verified_atoms=verify_gold(docs,questions,args.corpus_dir)
    lock={
      'protocol':'metadata-component-2026-11-15-v1','kind':'Offline known-corpus component comparison, no generated answers',
      'source_files':{name:digest(ROOT/name) for name in ['corpus.json','questions.json','experiment.py','freeze_corpus.py']},
      'production_source':{name:digest(REPO/name) for name in ['evidence_retrieval.py','passage_units.py','text_matching.py','path_context.py','research_table_passages.py']},
      'chunks_sha256':digest(args.chunks_file),
      'source_pdf_count':len(docs),'source_pdf_pages':sum(d['pages'] for d in docs),
      'input_chunks':len(chunks),'canonical_chunks':len(components.chunks),'passages':len(components.units),
      'questions':len(questions),'verified_gold_atoms':verified_atoms,
      'arms':['baseline_off','baseline_on','flat_off','flat_on','graph_off','graph_on'],
      'budgets':[2000,4000],'maximum_passages':12,'tokenizer':'cl100k_base',
      'model_calls':0,'embedding_calls':0,'router':'query-text rules only; no gold/IDs; metadata only for explicit bibliographic intent, normal fallback otherwise',
      'curation':'Manual corpus bibliography; exact names and pages verified before any rankings; not automated extraction',
      'metrics':'Original passage gold-atom recall and complete evidence, context tokens; no answer accuracy/quality',
      'dependencies':{name:importlib.metadata.version(name) for name in ['pypdf','networkx','tiktoken']},
    }
    protocol=ROOT/'protocol.json'
    if args.action=='freeze':
        if protocol.exists():raise SystemExit('Protocol already frozen.')
        write(protocol,lock);print('Protocol frozen; no rankings executed.');return
    if read(protocol)!=lock:raise ValueError('Frozen inputs/code changed. Do not overwrite the original protocol.')
    if args.output.exists():raise SystemExit('Output exists; preserve it and use a different --output for replay.')
    rows=[]
    for budget in lock['budgets']:
        for question in questions:
            for representation in ['baseline','flat','graph']:
                for router in [False,True]:
                    selected,diagnostic=components.retrieve(question['query'],representation,router,budget,lock['maximum_passages'])
                    rows.append({'question':question['id'],'stratum':question['stratum'],'arm':representation+('_on' if router else '_off'),
                        'budget':budget,**score(question,selected),**diagnostic,
                        'selected':[{'id':u['id'],'document':u['document'],'pages':u['pages']} for u in selected]})
    summary=[]
    for budget in lock['budgets']:
        for arm in lock['arms']:
            group=[r for r in rows if r['budget']==budget and r['arm']==arm]
            measured=[r for r in group if r['complete_evidence'] is not None]
            summary.append({'budget':budget,'arm':arm,'complete_evidence':sum(r['complete_evidence'] for r in measured),
              'measured_questions':len(measured),'mean_atom_recall':statistics.mean(r['atom_recall'] for r in measured),
              'mean_context_tokens':statistics.mean(r['context_tokens'] for r in group),
              'total_context_tokens':sum(r['context_tokens'] for r in group),
              'strata':{s:{'complete':sum(r['complete_evidence'] for r in measured if r['stratum']==s),
                            'n':sum(r['stratum']==s for r in measured)} for s in sorted({r['stratum'] for r in measured})}})
    equal=all(next(r for r in rows if r['question']==a['question'] and r['budget']==a['budget'] and r['arm']==a['arm'].replace('flat','graph'))['selected']==a['selected'] for a in rows if a['arm'].startswith('flat'))
    write(args.output,{'protocol_sha256':digest(protocol),'metadata_serialized_tokens':components.metadata_tokens,
        'typed_graph_nodes':components.graph.number_of_nodes(),'typed_graph_edges':components.graph.number_of_edges(),
        'flat_graph_identical_contexts':equal,'network_calls':0,'summary':summary,'rows':rows})
    print(json.dumps({'summary':summary,'flat_graph_identical_contexts':equal},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
