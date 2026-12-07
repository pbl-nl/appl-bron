"""Durable document ingestion with isolated temporary LightRAG workspaces."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import threading
from uuid import uuid4
import zipfile
import xml.etree.ElementTree as ET
import numpy as np
import networkx as nx
from fastapi import HTTPException
from lightrag import LightRAG
from lightrag.utils import EmbeddingFunc
from .provider import Provider,ProviderDispatchStopped
from .ingestion_progress import IngestionProgress,note_activity
from .ingestion_vectors import DeferredGraphVectors
from .ingestion_checkpoint import IngestionCheckpoint,RecoveryRequired
from .store import uid,serial

SUPPORTED={'.pdf','.txt','.md','.docx','.csv','.tsv'}

# LightRAG 1.4.9.3 has a process-global pipeline_status, even when its storage
# workspaces differ. Its busy path returns before another workspace is indexed.
# Own the complete lifecycle and acquire this slot before claiming a DB job.
_PIPELINE_SLOT = threading.Lock()


@asynccontextmanager
async def pipeline_slot():
    # Nonblocking acquisition makes cancellation safe: unlike to_thread(acquire),
    # a cancelled waiter cannot acquire the lock later and strand the pipeline.
    while not _PIPELINE_SLOT.acquire(blocking=False):
        await asyncio.sleep(.05)
    try:
        yield
    finally:
        _PIPELINE_SLOT.release()


async def release_ingestion_rag(rag):
    """Stop this attempt's workers and release only its private memory stores."""
    from lightrag.kg import shared_storage
    for function in (rag.llm_model_func, rag.embedding_func):
        shutdown = getattr(function, 'shutdown', None)
        if shutdown:
            await shutdown()
    await rag.finalize_storages()
    # Upstream finalize_storages leaves shared data/flags alive. There is no
    # per-namespace disposal API in the pinned version; remove only namespaces
    # owned by this fresh temporary workspace, never pipeline/query caches.
    stores = ('full_docs','text_chunks','full_entities','full_relations',
              'entities_vdb','relationships_vdb','chunks_vdb',
              'chunk_entity_relation_graph','llm_response_cache','doc_status')
    namespaces = {getattr(getattr(rag, name, None), 'final_namespace', '') for name in stores}
    namespaces = {name for name in namespaces if name.startswith(rag.workspace + '_')}
    async with shared_storage.get_internal_lock():
        for attribute in ('_shared_dicts','_init_flags','_update_flags'):
            registry = getattr(shared_storage, attribute, None)
            if registry is not None:
                for name in namespaces:
                    registry.pop(name, None)

def hash_file(path):
    digest=hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()

def scan_import_folder(selected,base,settings):
    """Bounded disk work; callers run this outside the API event loop."""
    files=[];skipped=[];total=0
    for directory,dirs,names in os.walk(selected,followlinks=False):
        dirs[:]=[d for d in dirs if not (Path(directory)/d).is_symlink() and not getattr(os.path,'isjunction',lambda p:False)(Path(directory)/d)]
        for name in names:
            if len(files)+len(skipped)>=settings.max_batch_files:
                raise HTTPException(413,'De map is te groot. Maximaal 500 bestanden en 500 MB per import.')
            source=Path(directory)/name
            relative=source.relative_to(selected).as_posix()
            if source.is_symlink() or not source.resolve().is_relative_to(base):
                raise HTTPException(422,'De map bevat een verwijzing buiten de importlocatie.')
            if source.suffix.lower() not in SUPPORTED:
                skipped.append({'filename':relative,'status':'skipped','reason':'Niet-ondersteund bestandstype'});continue
            size=source.stat().st_size;total+=size
            if size>settings.max_upload_bytes or total>settings.max_batch_bytes:
                raise HTTPException(413,'De map is te groot. Maximaal 500 bestanden en 500 MB per import.')
            if not size:
                skipped.append({'filename':relative,'status':'skipped','reason':'Leeg bestand'});continue
            files.append((relative,source,hash_file(source)))
    if not files: raise HTTPException(422,'Deze map bevat geen ondersteunde documenten.')
    return files,skipped

def relative_name(name):
    if not isinstance(name,str) or not name or len(name)>800 or '\\' in name or ':' in name or any(ord(c)<32 for c in name):
        raise HTTPException(422,'Een bestandsnaam of mappad is ongeldig.')
    path=PurePosixPath(name)
    if path.is_absolute() or any(p in {'.','..',''} for p in name.split('/')):
        raise HTTPException(422,'Een bestandsnaam valt buiten de geselecteerde map.')
    return path

def extract(path,title):
    suffix=path.suffix.lower()
    pages=None
    if suffix=='.pdf':
        from pypdf import PdfReader
        pdf=PdfReader(path)
        if pdf.is_encrypted: raise ValueError('Dit PDF-bestand is beveiligd. Upload een onbeveiligde kopie.')
        if len(pdf.pages)>2000: raise ValueError('Maximaal 2000 pagina’s per document.')
        pages=len(pdf.pages)
        texts=[f'Publicatie: {title}\n[PDF-pagina {n}]\n{p.extract_text() or ""}' for n,p in enumerate(pdf.pages,1)]
        if sum(len(t.split(']\n',1)[-1].strip()) for t in texts)<40:
            raise ValueError('Deze PDF bevat geen leesbare tekst. Voer eerst OCR uit en upload de tekstherkende PDF.')
        text='\n\n'.join(texts)
    elif suffix=='.docx':
        with zipfile.ZipFile(path) as archive:
            if sum(x.file_size for x in archive.infolist())>100*1024*1024: raise ValueError('Dit document is na uitpakken te groot.')
            xml=ET.fromstring(archive.read('word/document.xml'))
            text='\n'.join(''.join(p.itertext()) for p in xml.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'))
    else:
        text=path.read_text(encoding='utf-8-sig')
    if len(text)>8_000_000: raise ValueError('Dit document bevat te veel tekst; splits het in kleinere documenten.')
    if not text.strip(): raise ValueError('Dit document bevat geen leesbare tekst.')
    return text,pages

def read_vectors(path):
    import base64
    raw=json.loads(path.read_text(encoding='utf-8'))
    matrix=np.frombuffer(base64.b64decode(raw['matrix']),dtype=np.float32).reshape(-1,raw['embedding_dim'])
    return [(row,vector.tolist()) for row,vector in zip(raw['data'],matrix)]

async def enqueue(store,user,collection,files,mode='quick',switch_after_hours=None):
    """files are already validated (relative name, temporary path, digest)."""
    if mode not in {'quick','batch','hybrid'}: raise HTTPException(422,'Kies een geldige verwerkingswijze.')
    if switch_after_hours not in (None, ''):
        try:
            if isinstance(switch_after_hours, bool): raise ValueError
            hours = int(switch_after_hours)
            if str(hours) != str(switch_after_hours) or not 1 <= hours <= 168 or mode == 'quick': raise ValueError
        except (ValueError, TypeError):
            raise HTTPException(422,'Kies een wachttijd van 1 tot 168 uur bij Batch of Hybride.') from None
    else: hours = None
    await store.collection(user,collection,write=True)
    root=store.settings.data_dir/'collections'/str(uid(collection))
    (root/'files').mkdir(parents=True,exist_ok=True)
    results=[]
    async with store.pool.acquire() as c,c.transaction():
        await store.collection(user,collection,write=True,connection=c)
        await c.fetchrow('SELECT id FROM collections WHERE id=$1 FOR UPDATE',uid(collection))
        next_id=(await c.fetchval('SELECT coalesce(max(id),0)+1 FROM documents WHERE collection_id=$1',uid(collection)))
        for name,temp,digest in files:
            rel=relative_name(name)
            duplicate=await c.fetchrow("SELECT id,status FROM documents WHERE collection_id=$1 AND sha256=$2 AND status<>'deleted'",uid(collection),digest)
            if duplicate:
                results.append({'filename':name,'status':'duplicate','document_id':duplicate['id']});continue
            number=next_id;next_id+=1
            storage='files/'+uuid4().hex+rel.suffix.lower()
            await asyncio.to_thread(shutil.copyfile,temp,root/storage)
            folder='' if str(rel.parent)=='.' else str(rel.parent)
            title=rel.stem.replace('_',' ')
            metadata={'origin':'upload','pdf_url':f'document:{number}','source_aliases':[f'document:{number}'],
              'coverage_note':'Tekstextractie; visuele tabellen en grafieken zijn niet afzonderlijk geïndexeerd.','media_extraction_status':'not_processed'}
            await c.execute("INSERT INTO documents(collection_id,id,title,filename,folder,sha256,storage_path,status,uploaded_by,metadata) VALUES($1,$2,$3,$4,$5,$6,$7,'pending',$8,$9)",uid(collection),number,title,rel.name,folder,digest,storage,user,metadata)
            job=uuid4()
            await c.execute("INSERT INTO jobs(id,collection_id,document_id,user_id,status,mode,quick_after) VALUES($1,$2,$3,$4,'pending',$5,now()+$6::int*interval '1 hour')",job,uid(collection),number,user,mode,hours)
            results.append({'filename':name,'status':'pending','document_id':number,'job_id':str(job)})
        await c.execute('UPDATE collections SET revision=revision+1 WHERE id=$1',uid(collection))
    return results

class Ingestion:
    def __init__(self,store,*,checkpoint_factory=IngestionCheckpoint):
        self.store=store;self.tasks=[];self.stop=asyncio.Event();self.checkpoint_factory=checkpoint_factory
    def start(self,*,workers=None):
        count=self.store.settings.ingestion_workers if workers is None else workers
        self.tasks=[asyncio.create_task(self.loop()) for _ in range(count)]
    async def close(self):
        self.stop.set()
        for task in self.tasks: task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
    async def claim(self):
        async with self.store.pool.acquire() as c,c.transaction():
            await c.execute('SELECT pg_advisory_xact_lock(71280332)')
            active=await c.fetchval("SELECT count(*) FROM jobs WHERE status='processing' AND lease_until>now()")
            if active>=self.store.settings.ingestion_workers: return None
            row=await c.fetchrow("SELECT * FROM jobs WHERE (status='pending' AND (next_run_at IS NULL OR next_run_at<=now())) OR (status='processing' AND lease_until<now()) ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1")
            if not row: return None
            if row['attempt']>=3:
                await c.execute("UPDATE jobs SET status='failed',error='Verwerking onderbroken. Probeer opnieuw.',stage='Mislukt' WHERE id=$1",row['id'])
                await c.execute("UPDATE documents SET status='failed' WHERE collection_id=$1 AND id=$2",row['collection_id'],row['document_id'])
                return None
            worker=uuid4()
            claimed=await c.fetchrow("UPDATE jobs SET status='processing',stage='Tekst lezen',attempt=attempt+1,lease_until=now()+interval '120 seconds',worker_id=$2,wait_reason=NULL,next_run_at=NULL,updated_at=now() WHERE id=$1 RETURNING *",row['id'],worker)
            await c.execute("UPDATE documents SET status='processing' WHERE collection_id=$1 AND id=$2",row['collection_id'],row['document_id'])
            return claimed
    async def loop(self):
        while not self.stop.is_set():
            try:
                async with pipeline_slot():
                    if self.stop.is_set(): return
                    job=await self.claim()
                    if job: await self._process(job)
                if not job: await asyncio.sleep(2)
            except asyncio.CancelledError: raise
            except Exception as exc:
                logging.getLogger(__name__).error('Ingestion worker interrupted: %s; retrying',type(exc).__name__)
                await asyncio.sleep(5)
    async def process(self,job):
        # Also protect direct callers (maintenance and isolated regression tests).
        async with pipeline_slot():
            await self._process(job)

    async def _process(self,job):
        provider=None;rag=None;graph_vectors=None;batch=None;interrupted=[]
        active_provider_calls=set()
        progress=IngestionProgress(self.store,job);progress_entered=False
        async def heartbeat():
            while True:
                await asyncio.sleep(20)
                await self.store.pool.execute("UPDATE jobs SET lease_until=now()+interval '120 seconds' WHERE id=$1 AND worker_id=$2",job['id'],job['worker_id'])
        beat=asyncio.create_task(heartbeat())
        try:
            await progress.__aenter__();progress_entered=True
            await self.store.collection(job['user_id'],job['collection_id'],write=True)
            connection=await self.store.provider_credentials(job['user_id'])
            doc=await self.store.pool.fetchrow('SELECT * FROM documents WHERE collection_id=$1 AND id=$2',job['collection_id'],job['document_id'])
            if doc is None or doc.get('status')=='deleted': raise RecoveryRequired('ownership')
            root=self.store.settings.data_dir/'collections'/str(job['collection_id'])
            path=(root/doc['storage_path']).resolve()
            if not path.is_relative_to(root.resolve()) or await asyncio.to_thread(hash_file,path)!=doc['sha256']: raise ValueError('Het bestand is gewijzigd of niet beschikbaar.')
            checkpoint=self.checkpoint_factory(self.store,job)
            await checkpoint.prepare(connection,doc)
            key,source=connection['key'],connection['source']
            async def check_dispatch():
                if not await self.store.pool.fetchval("SELECT EXISTS(SELECT 1 FROM jobs WHERE id=$1 AND worker_id=$2 AND status='processing' AND generation=$3)", job['id'],job['worker_id'],job.get('generation',0)):
                    raise ProviderDispatchStopped('Processing stopped by the user.')
                if interrupted:
                    raise ProviderDispatchStopped('This ingestion attempt is already interrupted.') from interrupted[0]
            provider=Provider(self.store,job['user_id'],job['collection_id'],key,source,job['id'],purpose='ingestion',connection=connection,dispatch_guard=check_dispatch)
            provider.request_adapter=checkpoint.request
            text,pages=await checkpoint.extraction(path,doc['title'],extract)
            note_activity()
            if job.get('mode','quick') in {'batch','hybrid'}:
                from .ingestion_batch import BatchExecution,BatchPending
                batch=BatchExecution(self.store,job,provider,checkpoint)
                await batch.prepare()
                provider.request_adapter=batch.request
            await self.store.pool.execute("UPDATE jobs SET stage='Zoekindex en kennisnetwerk opbouwen',updated_at=now() WHERE id=$1 AND worker_id=$2",job['id'],job['worker_id'])
            scratch=self.store.settings.data_dir/'scratch';scratch.mkdir(exist_ok=True)
            # LightRAG calls dataclasses.asdict(), which deep-copies bound
            # methods and their owner. Plain closures keep the live per-job
            # provider and database pool out of that copy operation.
            async def invoke_provider(function,*args,**kwargs):
                # Once this attempt is interrupted, queued callbacks must not
                # start more paid work while its existing calls finish.
                # Discovery must reach its local miss without awaiting the DB;
                # upstream cancels siblings at the first exception. Ownership is
                # checked in the journal and again at the actual HTTP boundary.
                if interrupted and batch is None: raise interrupted[0]
                finished=asyncio.get_running_loop().create_future()
                active_provider_calls.add(finished)
                try: response=await function(*args,**kwargs)
                except Exception as exc:
                    if not interrupted and not (batch is not None and isinstance(exc,BatchPending)):
                        interrupted.append(exc)
                    raise
                finally:
                    finished.set_result(None)
                    active_provider_calls.discard(finished)
                note_activity()
                return response

            async def llm(*args,**kwargs):
                kwargs.setdefault('request_stage',progress.data.get('phase','extracting'))
                return await invoke_provider(provider.llm_model_func,*args,**kwargs)

            async def embed(texts):
                return await invoke_provider(provider.embedding_func,texts)
            with tempfile.TemporaryDirectory(dir=scratch,prefix='ingest-') as directory:
                try:
                    # Each claim/retry owns a new namespace; deleted temporary
                    # files must never be mistaken for an earlier in-memory index.
                    rag=LightRAG(working_dir=directory,workspace=f"{job['id']}-{uuid4().hex}",llm_model_name=provider.llm_model_name,
                      llm_model_func=llm,embedding_func=EmbeddingFunc(embedding_dim=1536,max_token_size=8192,func=embed),
                      chunk_token_size=1200,chunk_overlap_token_size=150,enable_llm_cache=False,enable_llm_cache_for_entity_extract=False,
                      llm_model_max_async=self.store.settings.ingestion_llm_concurrency,embedding_func_max_async=self.store.settings.ingestion_embedding_concurrency,embedding_batch_num=64,addon_params={'language':'Dutch'})
                    await rag.initialize_storages()
                    from .ingestion_stages import install_stage_checkpoint
                    await install_stage_checkpoint(rag,checkpoint)
                    if batch: await batch.configure_discovery(rag,llm,embed)
                    graph_vectors=DeferredGraphVectors(rag.entities_vdb,rag.relationships_vdb)
                    progress.set_phase('extracting')
                    await rag.ainsert(text,file_paths=f"document:{doc['id']}")
                    if interrupted: raise interrupted[0]
                    if batch: await batch.finish_discovery()
                    locations=list(Path(directory).rglob('kv_store_doc_status.json'))
                    if not locations: raise ValueError('Er is geen verwerkingsresultaat ontvangen.')
                    index=locations[0].parent
                    statuses=json.loads(locations[0].read_text(encoding='utf-8'))
                    if not statuses or any(v.get('status')!='processed' for v in statuses.values()): raise ValueError('De indexering is niet afgerond. Controleer je API-sleutel en probeer opnieuw.')
                    try:
                        await graph_vectors.flush(lambda current,total: progress.set_phase('embedding',current,total),collect_all=batch is not None)
                    finally:
                        if batch and not interrupted: await batch.finish_discovery()
                    if interrupted: raise interrupted[0]
                    progress.set_phase('saving')
                    await graph_vectors.persist()
                    await rag.finalize_storages()
                    chunks=json.loads((index/'kv_store_text_chunks.json').read_text(encoding='utf-8'))
                    graph=await asyncio.to_thread(nx.read_graphml,index/'graph_chunk_entity_relation.graphml')
                    vectors={name:read_vectors(index/f'vdb_{name}.json') for name in ('chunks','entities','relationships')}
                    await self.commit(job,chunks,graph,vectors,pages)
                    progress.finish('complete')
                finally:
                    if rag:
                        try:
                            try:
                                # LightRAG stops sibling chunk consumers on the
                                # first error, then shutdown cancels their provider
                                # workers after five seconds. Let already dispatched
                                # calls save their results before a routine retry.
                                # Actual application cancellation still stops work
                                # and retains ambiguous requests for explicit retry.
                                if active_provider_calls and not asyncio.current_task().cancelling():
                                    await asyncio.wait(tuple(active_provider_calls))
                            finally:
                                await release_ingestion_rag(rag)
                        except Exception as exc:
                            # A disposal failure must not turn a committed index
                            # into a failed document or hide the original error.
                            logging.getLogger(__name__).warning('Ingestion cleanup failed: %s',type(exc).__name__)
                        finally:
                            rag=None
                    if graph_vectors:
                        graph_vectors.close();graph_vectors=None
        except asyncio.CancelledError:
            progress.pause()
            await self.store.pool.execute("UPDATE jobs SET lease_until=now(),stage='Wacht op hervatten',attempt=GREATEST(attempt-1,0) WHERE id=$1 AND worker_id=$2 AND status='processing'",job['id'],job['worker_id'])
            raise
        except Exception as exc:
            from .provider_gateway import ProviderDeferred,failure_kind
            # Upstream wraps/swallows callback errors; retain their typed cause
            # so a capacity wait can never be misreported as a failed document.
            if interrupted and batch is None: exc=interrupted[0]
            if isinstance(exc,ProviderDeferred):
                progress.pause()
                await progress.flush()
                async with self.store.pool.acquire() as c,c.transaction():
                    changed=await c.fetchval("UPDATE jobs SET status='pending',stage='Wacht op hervatten',wait_reason=$3,next_run_at=$4,attempt=GREATEST(attempt-1,0),lease_until=NULL,worker_id=NULL,updated_at=now() WHERE id=$1 AND worker_id=$2 AND status='processing' RETURNING id",job['id'],job['worker_id'],exc.reason,exc.next_run_at)
                    if changed:
                        await c.execute("UPDATE documents SET status='pending' WHERE collection_id=$1 AND id=$2 AND status<>'deleted'",job['collection_id'],job['document_id'])
                return
            progress.finish('failed')
            logging.getLogger(__name__).error('Ingestion failed for job %s: %s',job['id'],type(exc).__name__)
            kind=failure_kind(exc)
            if kind=='uncertain': exc=RecoveryRequired('uncertain')
            message=str(exc) if isinstance(exc,ValueError) else 'Verwerking mislukt. Controleer het bestand en je API-instellingen en probeer opnieuw.'
            from .ingestion_batch import BatchRecoveryRequired
            reason=exc.reason if isinstance(exc,(RecoveryRequired,BatchRecoveryRequired)) else kind
            async with self.store.pool.acquire() as c,c.transaction():
                changed=await c.fetchval("UPDATE jobs SET status='failed',stage='Mislukt',error=$3,wait_reason=$4,lease_until=NULL,updated_at=now() WHERE id=$1 AND worker_id=$2 RETURNING id",job['id'],job['worker_id'],message[:500],reason)
                if changed:
                    await c.execute("UPDATE documents SET status='failed' WHERE collection_id=$1 AND id=$2",job['collection_id'],job['document_id'])
                    await c.execute('UPDATE collections SET revision=revision+1 WHERE id=$1',job['collection_id'])
        finally:
            beat.cancel();await asyncio.gather(beat,return_exceptions=True)
            try:
                if rag:
                    try: await rag.finalize_storages()
                    except Exception: pass
                if provider: await provider.close()
            finally:
                if progress_entered: await progress.__aexit__(None,None,None)
    async def commit(self,job,chunks,graph,vectors,pages):
        cid,number=job['collection_id'],job['document_id']
        # Identical passages in different reports must retain both document
        # identities, even though upstream chunk IDs are content hashes.
        names={old:'chunk-'+hashlib.sha256((str(number)+':'+old).encode()).hexdigest() for old in chunks}
        chunks={names[old]:value for old,value in chunks.items()}
        def scoped_source(value):
            return '<SEP>'.join(names.get(part,part) for part in str(value).split('<SEP>'))
        for _,attrs in graph.nodes(data=True):
            if 'source_id' in attrs: attrs['source_id']=scoped_source(attrs['source_id'])
        for _,_,attrs in graph.edges(data=True):
            if 'source_id' in attrs: attrs['source_id']=scoped_source(attrs['source_id'])
        for namespace,rows in vectors.items():
            for record,_ in rows:
                if namespace=='chunks': record['__id__']=names[record['__id__']]
                if 'source_id' in record: record['source_id']=scoped_source(record['source_id'])
        async with self.store.pool.acquire() as c,c.transaction():
            await self.store.collection(job['user_id'],cid,write=True,connection=c)
            valid=await c.fetchval("SELECT j.id FROM jobs j JOIN documents d ON d.collection_id=j.collection_id AND d.id=j.document_id WHERE j.id=$1 AND j.worker_id=$2 AND j.status='processing' AND j.lease_until>now() AND d.status<>'deleted' FOR UPDATE OF j,d",job['id'],job['worker_id'])
            if not valid: raise ValueError('Deze verwerking is overgenomen door een andere worker.')
            await c.execute('DELETE FROM chunks WHERE collection_id=$1 AND document_id=$2',cid,number)
            await c.executemany('INSERT INTO chunks VALUES($1,$2,$3,$4) ON CONFLICT(collection_id,id) DO UPDATE SET document_id=excluded.document_id,payload=excluded.payload',[(cid,k,number,v) for k,v in chunks.items()])
            await c.execute('DELETE FROM vectors WHERE collection_id=$1 AND source_document=$2',cid,number)
            for namespace,rows in vectors.items():
                await c.executemany('INSERT INTO vectors VALUES($1,$2,$3,$4,$5,$6)',[(cid,namespace,r['__id__'],number,{k:v for k,v in r.items() if k!='vector'},vec) for r,vec in rows])
            await c.execute('DELETE FROM graph_records WHERE collection_id=$1 AND source_document=$2',cid,number)
            await c.executemany('INSERT INTO graph_records VALUES($1,$2,$3,$4,$5)',
              [(cid,number,'node',n,{**v,'_id':n}) for n,v in graph.nodes(data=True)]+
              [(cid,number,'edge',json.dumps([a,b]),{**v,'_source':a,'_target':b}) for a,b,v in graph.edges(data=True)])
            await c.execute("UPDATE documents SET status='processed',metadata=metadata || $3::jsonb WHERE collection_id=$1 AND id=$2",cid,number,{'pages':pages})
            await c.execute('UPDATE collections SET revision=revision+1 WHERE id=$1',cid)
            await c.execute("UPDATE jobs SET status='complete',phase='complete',stage='Beschikbaar voor vragen',error=NULL,wait_reason=NULL,next_run_at=NULL,updated_at=now(),lease_until=NULL WHERE id=$1",job['id'])
