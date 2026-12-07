"""Reuse BRON's reviewed retrieval pipeline with collection-scoped database data."""
import asyncio
from collections import OrderedDict
import hashlib
import json
from pathlib import Path
import re
import time
from types import SimpleNamespace
import networkx as nx
import numpy as np
from fastapi import HTTPException
from backend.pipeline.evidence_retrieval import EvidenceRetriever
from backend.pipeline.pilot_queries import PilotQueries
from backend.pipeline.passage_units import PassageIndex
from .store import uid

class DatabaseCatalog:
    def __init__(self,root,documents,chunks,revision):
        self.root=root
        self.by_id={r['id']:{**r['metadata'],'document_id':r['id'],'title':r['title'],'filename':r['filename'],
          'folder':r['folder'],'sha256':r['sha256'],'local_pdf_path':r['storage_path'],'status':r['status'],
          'queryable':r['status']=='processed','pdf_available':r['filename'].lower().endswith('.pdf'),
          'origin':r['metadata'].get('origin','upload'),'source_aliases':r['metadata'].get('source_aliases',[]),
          'pages':r['metadata'].get('pages'),'pdf_url':r['metadata'].get('pdf_url',f"document:{r['id']}")}
          for r in sorted(documents,key=lambda r:r['id']) if r['status']!='deleted'}
        self.source_chunks=chunks
        self.chunk_documents={cid:c['_document_id'] for cid,c in chunks.items()}
        self.by_file_path={}
        for n,doc in self.by_id.items():
            for alias in set(doc['source_aliases'])|{doc['pdf_url']}:
                self.by_file_path[alias]=(n,doc)
        self.store_documents={c.get('full_doc_id'):c['_document_id'] for c in chunks.values()}
        self.version=str(revision)
        self.counts={'publications':len(self.by_id),'queryable':sum(d['queryable'] for d in self.by_id.values()),
          'processed_registrations':sum(d['queryable'] for d in self.by_id.values()),'duplicate_registrations':0,
          'pending':sum(d['status'] in {'pending','processing'} for d in self.by_id.values()),'failed':sum(d['status']=='failed' for d in self.by_id.values())}
    def refresh(self,*args,**kwargs): return self
    def publications(self,*args,**kwargs):
        return [{k:v for k,v in r.items() if k not in {'local_pdf_path','source_aliases'}} for r in self.by_id.values()]
    def document_for_chunk(self,chunk):
        number=chunk.get('_document_id',self.store_documents.get(chunk.get('full_doc_id')))
        return (number,self.by_id[number]) if number in self.by_id else self.by_file_path.get(chunk.get('file_path'))
    def resolve_pdf(self,number):
        doc=self.by_id.get(number)
        if not doc: return None
        target=(self.root/doc['local_pdf_path']).resolve()
        if not target.is_relative_to(self.root.resolve()) or not target.is_file(): return None
        if hashlib.sha256(target.read_bytes()).hexdigest()!=doc['sha256']: raise ValueError('Het bronbestand is gewijzigd.')
        return target
    def word_pages(self,number):
        doc=self.by_id.get(number)
        if not doc or not doc['pdf_available']: return []
        target=self.root/'evidence_store'/f'doc{number:02d}-words.json'
        if target.exists():
            pages=json.loads(target.read_text(encoding='utf-8'))
            if pages and all(p.get('pdf_sha256')==doc['sha256'] for p in pages): return pages
        source=self.resolve_pdf(number)
        if source is None: return []
        import pdfplumber
        pages=[]
        with pdfplumber.open(source) as pdf:
            for page in pdf.pages:
                pages.append({'pdf_sha256':doc['sha256'],'width':float(page.width),'height':float(page.height),
                  'words':[{k:w[k] for k in ('text','x0','x1','top','bottom')} for w in page.extract_words(x_tolerance=2,y_tolerance=3)]})
                page.close()
        # Atomic derived cache; PostgreSQL remains the source of index metadata.
        target.parent.mkdir(parents=True,exist_ok=True)
        from uuid import uuid4
        temp=target.with_suffix('.'+uuid4().hex+'.tmp')
        temp.write_text(json.dumps(pages,ensure_ascii=False),encoding='utf-8');temp.replace(target)
        return pages

class DatabaseVectors:
    def __init__(self,store,collection,namespace): self.store,self.collection,self.namespace=store,uid(collection),namespace
    async def rank(self,vectors,allowed,key='__id__',limit=45,minimum=0):
        if not allowed: return [[] for _ in vectors]
        # Match on stored record IDs, even when callers request the entity name.
        if self.store.vector_extension:
            result=[]
            for vector in vectors:
                literal='['+','.join(str(float(v)) for v in vector)+']'
                rows=await self.store.pool.fetch("""SELECT payload,1-(embedding::vector(1536)<=>$4::vector) AS score FROM vectors
                  WHERE collection_id=$1 AND namespace=$2 AND payload->>$5=ANY($3::text[])
                  ORDER BY embedding::vector(1536)<=>$4::vector LIMIT $6""",self.collection,self.namespace,list(allowed),literal,key,limit*2)
                result.append(list(dict.fromkeys(r['payload'][key] for r in rows if r['score']>=minimum))[:limit])
            return result
        rows=await self.store.pool.fetch('SELECT payload,embedding FROM vectors WHERE collection_id=$1 AND namespace=$2 AND payload->>$4=ANY($3::text[])',self.collection,self.namespace,list(allowed),key)
        def rank():
            if not rows: return [[] for _ in vectors]
            matrix=np.asarray([r['embedding'] for r in rows],dtype=np.float32)
            norms=np.maximum(np.linalg.norm(matrix,axis=1),1e-9)
            results=[]
            for vector in vectors:
                vector=np.asarray(vector,dtype=np.float32)
                scores=matrix@vector/(norms*max(np.linalg.norm(vector),1e-9))
                ordered=np.argsort(-scores)
                results.append(list(dict.fromkeys(rows[int(i)]['payload'][key] for i in ordered if scores[i]>=minimum))[:limit])
            return results
        return await asyncio.to_thread(rank)

class Runtime:
    def __init__(self,store): self.store=store;self.cache=OrderedDict();self.locks={}
    async def snapshot(self,user,collection):
        metadata=await self.store.collection(user,collection)
        identifier=str(uid(collection))
        async with self.locks.setdefault(identifier,asyncio.Lock()):
            cached=self.cache.get(identifier)
            if cached and cached.revision==metadata['revision']:
                self.cache.move_to_end(identifier);return cached
            async with self.store.pool.acquire() as c,c.transaction(isolation='repeatable_read',readonly=True):
                revision=await c.fetchval('SELECT revision FROM collections WHERE id=$1',uid(collection))
                docs=await c.fetch('SELECT * FROM documents WHERE collection_id=$1',uid(collection))
                rows=await c.fetch("SELECT c.id,c.document_id,c.payload FROM chunks c JOIN documents d ON d.collection_id=c.collection_id AND d.id=c.document_id WHERE c.collection_id=$1 AND d.status='processed'",uid(collection))
                graph_rows=await c.fetch('SELECT kind,payload FROM graph_records WHERE collection_id=$1 ORDER BY source_document,id',uid(collection))
                media_rows=await c.fetch("SELECT m.payload FROM media m JOIN documents d ON d.collection_id=m.collection_id AND d.id=m.document_id WHERE m.collection_id=$1 AND d.status='processed'",uid(collection))
            root=self.store.settings.data_dir/'collections'/identifier
            root.mkdir(parents=True,exist_ok=True)
            chunks={r['id']:{**r['payload'],'_document_id':r['document_id']} for r in rows}
            def build():
                graph=nx.Graph()
                for row in graph_rows:
                    p=dict(row['payload'])
                    if row['kind']=='node':
                        name=p.pop('_id'); old=graph.nodes.get(name,{})
                        for key in ('source_id','description'):
                            if old.get(key) and p.get(key)!=old[key]: p[key]='<SEP>'.join(dict.fromkeys((old[key]+'<SEP>'+str(p.get(key,''))).split('<SEP>')))
                        graph.add_node(name,**p)
                    else:
                        a,b=p.pop('_source'),p.pop('_target');old=graph.get_edge_data(a,b,{})
                        for key in ('source_id','description'):
                            if old.get(key) and p.get(key)!=old[key]: p[key]='<SEP>'.join(dict.fromkeys((old[key]+'<SEP>'+str(p.get(key,''))).split('<SEP>')))
                        graph.add_edge(a,b,**p)
                catalog=DatabaseCatalog(root,docs,chunks,revision)
                media=SimpleNamespace(records=lambda:[r['payload'] for r in media_rows])
                return SimpleNamespace(root=root,revision=revision,graph=graph,chunks=chunks,catalog=catalog,media=media,
                  passages=PassageIndex(root,chunks,catalog),metadata=metadata)
            snapshot=await asyncio.to_thread(build)
            self.cache[identifier]=snapshot
            while len(self.cache)>8: self.cache.popitem(last=False)
            return snapshot

    async def query_service(self,user,collection,provider):
        snapshot=await self.snapshot(user,collection)
        # Provider and mutable retrieval state belong to exactly one request.
        provider.chunks_vdb=DatabaseVectors(self.store,collection,'chunks')
        provider.entities_vdb=DatabaseVectors(self.store,collection,'entities')
        provider.relationships_vdb=DatabaseVectors(self.store,collection,'relationships')
        return await asyncio.to_thread(DatabaseQueries,provider,snapshot,user)

class DatabaseQueries(PilotQueries):
    def __init__(self,rag,snapshot,user):
        self.rag=rag;self.root=snapshot.root;self.catalog=snapshot.catalog;self.media=snapshot.media
        self.graph=snapshot.graph;self.chunks=snapshot.chunks
        self.graph_hash=hashlib.sha256((str(snapshot.metadata['id'])+':'+str(snapshot.revision)).encode()).hexdigest()
        self.corpus_version=self.graph_hash
        self.audit_dir=self.root/'audit'/hashlib.sha256(user.encode()).hexdigest()
        self.audit_dir.mkdir(parents=True,exist_ok=True)
        self.rag.language_audit_dir=self.audit_dir
        self.evidence_retriever=EvidenceRetriever(rag,self.root,self.chunks,self.graph,self.media,catalog=self.catalog)
        self.refresh_publications()
    async def prepare_metadata_evidence(self,request):
        from .metadata_router import retrieve_metadata
        # The snapshot was authorized before construction. Scope is rechecked by
        # prepare() and again inside the optional router; no global catalog data
        # or unscoped graph records become evidence here.
        try:
            return await asyncio.to_thread(retrieve_metadata,request,self.catalog,
                self.evidence_retriever.passages,self.chunks,self.rag.tokenizer)
        except (OSError,ValueError,KeyError,TypeError):
            # Optional source metadata must never make an otherwise valid
            # question fail when a reviewed file or page is unavailable.
            return None
    async def snapshot(self): return self.graph,self.chunks,self.graph_hash
    async def prepare(self,request,progress=None):
        if request.retrieval_strategy=='legacy': raise HTTPException(422,'De oude zoekroute is niet beschikbaar in deze versie.')
        if request.base_case_id: raise HTTPException(422,'Vergelijkingshergebruik is niet beschikbaar in deze versie.')
        self.validate_scope(request)
        if request.document_ids==[]: raise HTTPException(422,'Selecteer minstens één publicatie.')
        if progress: await progress('preparing','Bronselectie en gesprekscontext voorbereiden')
        history,usage=self.conversation(request,self.corpus_version)
        return await self.prepare_evidence(request.model_copy(update={'conversation_history':history}),time.monotonic(),self.graph_hash,usage,progress)

def scope_links(value,collection):
    prefix=f'/api/collections/{uid(collection)}'
    if isinstance(value,str):
        return re.sub(r'(?<![\w/])/(bron\?|bewijs/|catalogus/pdf/|bronpagina/)',lambda m:prefix+'/'+m.group(1),value)
    if isinstance(value,list): return [scope_links(v,collection) for v in value]
    if isinstance(value,dict): return {k:scope_links(v,collection) for k,v in value.items()}
    return value
