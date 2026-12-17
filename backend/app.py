"""Authenticated collection API; no route exposes an unscoped corpus."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
from pathlib import Path
import tempfile
import time
from uuid import uuid4
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import FileResponse,HTMLResponse,JSONResponse,RedirectResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from urllib.parse import urlsplit
from backend.access_auth import AccessIdentity
from backend.identity import Principal
from backend.pipeline.conversation_context import context_info,estimate_usage
from lightrag.utils import TiktokenTokenizer
from pydantic import ValidationError
from backend.pipeline.pilot_queries import PilotRequest,ANSWER_INSTRUCTIONS
from .config import Settings,ROOT
from .version import VERSION
from .store import Store,serial,uid
from .provider import Provider
from .runtime import Runtime,scope_links
from .ingestion import Ingestion,SUPPORTED,relative_name,enqueue,scan_import_folder
from .administration import Administration,AccountChange,GroupChange,CollectionChange
from .input_security import guard_query_input
from . import graph as graph_view

class RequestGuard:
    def __init__(self,app,maximum): self.app,self.maximum=app,maximum
    async def __call__(self,scope,receive,send):
        if scope['type']!='http': return await self.app(scope,receive,send)
        request=Request(scope)
        origin=request.headers.get('origin')
        if request.method not in {'GET','HEAD','OPTIONS'}:
            if request.headers.get('sec-fetch-site')=='cross-site' or (origin and urlsplit(origin).netloc.lower()!=request.headers.get('host','').lower()):
                return await JSONResponse({'detail':'Deze aanvraag moet vanuit BRON komen.'},status_code=403)(scope,receive,send)
        try: length=int(request.headers.get('content-length','0'))
        except ValueError: length=self.maximum+1
        maximum=self.maximum if '/uploads' in scope['path'] else 2_500_000
        if length>maximum:
            return await JSONResponse({'detail':'De upload of aanvraag is te groot.'},status_code=413)(scope,receive,send)
        count=0
        async def bounded():
            nonlocal count
            message=await receive()
            count+=len(message.get('body',b''))
            if count>maximum: raise HTTPException(413,'De upload of aanvraag is te groot.')
            return message
        async def protected(message):
            if message['type']=='http.response.start':
                headers=list(message.get('headers',[]))
                headers.extend([(b'cache-control',b'private, no-store'),(b'x-content-type-options',b'nosniff'),(b'referrer-policy',b'same-origin'),(b'content-security-policy',b"frame-ancestors 'self'; object-src 'none'; base-uri 'self'")])
                message={**message,'headers':headers}
            await send(message)
        await self.app(scope,bounded,protected)

def create_app(settings=None,identity=None,provider_factory=Provider,start_workers=True):
    settings=settings or Settings()
    store=Store(settings);runtime=Runtime(store);ingestion=Ingestion(store)
    if identity is None and not settings.dev_user:
        config=json.loads(Path(settings.access_config).read_text(encoding='utf-8-sig'))
        identity=AccessIdentity(config['team_domain'],config['audience'],allowed_domains=settings.allowed_domains)
    @asynccontextmanager
    async def lifespan(app):
        await store.open()
        from lightrag.kg.shared_storage import initialize_share_data,initialize_pipeline_status
        initialize_share_data()
        await initialize_pipeline_status()
        from .ingestion_worker import IngestionWorkers
        workers=IngestionWorkers(settings) if start_workers else None
        from .ingestion_control import maintenance_loop
        maintenance=asyncio.create_task(maintenance_loop(store)) if start_workers else None
        if workers: workers.start()
        try: yield
        finally:
            if maintenance:
                maintenance.cancel()
                await asyncio.gather(maintenance,return_exceptions=True)
            if workers: await workers.close()
            await ingestion.close();await store.close()
    app=FastAPI(title='BRON collecties',version=VERSION,lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.add_middleware(RequestGuard,maximum=settings.max_batch_bytes+5*1024*1024)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=list(settings.allowed_hosts))
    app.state.store=store;app.state.runtime=runtime;app.state.ingestion=ingestion

    async def principal(request):
        if settings.dev_user:
            if request.client is None or request.client.host not in {'127.0.0.1','::1','testclient'} or request.url.hostname not in {'127.0.0.1','localhost','testserver'}:
                raise HTTPException(403,'De ontwikkelomgeving is alleen lokaal toegankelijk.')
            account=Principal('local-development',settings.dev_user)
        else: account=await identity(request)
        return await store.register(account)

    async def data(request):
        if request.headers.get('content-type','').split(';')[0]!='application/json': raise HTTPException(415,'JSON vereist.')
        try: value=await request.json()
        except ValueError: raise HTTPException(422,'Ongeldige JSON.') from None
        if not isinstance(value,dict): raise HTTPException(422,'Een object is vereist.')
        return value

    @app.get('/health')
    async def health():
        await store.pool.fetchval('SELECT 1')
        return {'status':'healthy','version':VERSION,'storage':'postgresql'}

    @app.get('/api/me')
    async def me(request:Request):
        p=await principal(request)
        account=await store.access.account(p.user_id)
        return {'id':p.user_id,'email':p.email,'role':account['role'],'is_admin':account['role']=='admin',
          'can_create_organisation':account['role'] in {'admin','curator'},'development':bool(settings.dev_user),
          'max_concurrent':settings.max_concurrent,'per_user_concurrent':settings.per_user_concurrent}

    async def administration(request):
        p=await principal(request)
        await store.access.admin(p.user_id)
        return Administration(store,p.user_id)

    async def command(request,model):
        try: return model.model_validate(await data(request))
        except ValidationError: raise HTTPException(422,'Controleer de ingevulde gegevens en vernieuw zo nodig het overzicht.') from None

    @app.get('/api/admin')
    async def admin_state(request:Request):
        return await (await administration(request)).state()

    @app.put('/api/admin/accounts')
    async def admin_account(request:Request):
        admin=await administration(request)
        return await admin.account(await command(request,AccountChange))

    @app.post('/api/admin/groups',status_code=201)
    async def admin_group_create(request:Request):
        admin=await administration(request)
        return await admin.group(await command(request,GroupChange))

    @app.put('/api/admin/groups/{group_id}')
    async def admin_group_update(group_id:str,request:Request):
        admin=await administration(request)
        return await admin.group(await command(request,GroupChange),group_id)

    @app.put('/api/admin/collections/{collection}')
    async def admin_collection(collection:str,request:Request):
        admin=await administration(request)
        return await admin.collection(collection,await command(request,CollectionChange))

    @app.get('/api/collections/{collection}/graph/search')
    async def graph_search(collection:str,request:Request,q:str=''):
        if len(q)>300: raise HTTPException(422,'De zoekterm is te lang.')
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        result=await asyncio.to_thread(graph_view.search,snap,q)
        await store.collection(p.user_id,collection)
        return {'nodes':result}

    @app.get('/api/collections/{collection}/graph')
    async def graph(collection:str,request:Request,focus:str|None=None,limit:int=160):
        if not 20<=limit<=400 or (focus and len(focus)>1000): raise HTTPException(422,'Kies 20 tot 400 begrippen.')
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        result=await asyncio.to_thread(graph_view.view,snap,str(uid(collection)),focus,limit)
        await store.collection(p.user_id,collection)
        return result

    @app.get('/api/collections')
    async def collections(request:Request): return {'collections':await store.collections((await principal(request)).user_id)}
    @app.get('/api/ingestion')
    async def ingestion_overview(request:Request):
        return await store.ingestion_overview((await principal(request)).user_id)
    @app.get('/api/ingestion/capabilities')
    async def ingestion_capabilities(request:Request):
        from .ingestion_contract import capabilities
        return await capabilities(store,(await principal(request)).user_id)
    @app.post('/api/collections',status_code=201)
    async def create_collection(request:Request):
        p=await principal(request);body=await data(request)
        return await store.create_collection(p.user_id,body.get('name',''),body.get('kind','personal'),body.get('description',''))
    @app.get('/api/settings')
    async def get_settings(request:Request): return await store.credential_status((await principal(request)).user_id)
    @app.put('/api/settings/key')
    async def set_key(request:Request):
        p=await principal(request);body=await data(request)
        if 'api_key' not in body: raise HTTPException(422,'API-sleutel ontbreekt.')
        return await store.set_key(p.user_id,body['api_key'])
    @app.put('/api/settings/provider')
    async def set_provider(request:Request):
        from .provider_settings import save
        p=await principal(request)
        return await save(store,p.user_id,await data(request))
    @app.post('/api/settings/delete-documents')
    async def delete_documents(request:Request):
        from .ingestion_control import delete_all_documents
        p=await principal(request)
        return await delete_all_documents(store,p.user_id,await data(request))
    @app.get('/api/usage')
    async def usage(request:Request): return await store.usage((await principal(request)).user_id)
    @app.get('/api/chats')
    async def chats(request:Request): return {'chats':await store.chats((await principal(request)).user_id)}
    @app.post('/api/chats',status_code=201)
    async def create_chat(request:Request):
        p=await principal(request);body=await data(request)
        return await store.create_chat(p.user_id,body.get('collection_id'))
    @app.get('/api/chats/{chat_id}')
    async def chat(chat_id:str,request:Request): return await store.chat((await principal(request)).user_id,chat_id)
    @app.patch('/api/chats/{chat_id}')
    async def update_chat(chat_id:str,request:Request):
        p=await principal(request);body=await data(request)
        return await store.update_chat(p.user_id,chat_id,body.get('revision'),body)
    @app.delete('/api/chats/{chat_id}',status_code=204)
    async def delete_chat(chat_id:str,request:Request):
        p=await principal(request);await store.chat(p.user_id,chat_id)
        await store.pool.execute('DELETE FROM chats WHERE id=$1 AND owner_id=$2',uid(chat_id),p.user_id)
    @app.get('/api/logout')
    async def logout(): return RedirectResponse('/cdn-cgi/access/logout',status_code=303)

    @app.get('/api/collections/{collection}/bibliotheek')
    async def bibliography(collection:str,request:Request):
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        return scope_links({'publications':snap.catalog.publications(),'counts':snap.catalog.counts,'version':str(snap.revision)},collection)
    @app.get('/api/collections/{collection}/documents')
    async def documents(collection:str,request:Request):
        from .ingestion_status import public_jobs
        p=await principal(request);rows=await store.document_rows(p.user_id,collection)
        return {'documents':[{k:v for k,v in r.items() if k not in {'storage_path','uploaded_by','metadata'}} for r in rows],
          'jobs':await public_jobs(store.pool,await store.pool.fetch('SELECT id,document_id,status,stage,error,attempt,updated_at,progress,mode,phase,wait_reason,next_run_at,desired_mode,control_error,created_at,quick_after FROM jobs WHERE collection_id=$1 ORDER BY created_at DESC LIMIT 500',uid(collection)))}

    @app.post('/api/collections/{collection}/uploads',status_code=202)
    async def uploads(collection:str,request:Request):
        p=await principal(request);await store.collection(p.user_id,collection,write=True)
        await store.credential(p.user_id)
        scratch=settings.data_dir/'uploads';scratch.mkdir(exist_ok=True)
        results=[];files=[];total=0
        async with request.form(max_files=settings.max_batch_files,max_fields=10) as form:
            from .ingestion_contract import validate_mode
            mode=await validate_mode(store,p.user_id,form.get('mode','quick'))
            with tempfile.TemporaryDirectory(dir=scratch) as directory:
                for _,upload in form.multi_items():
                    if not hasattr(upload,'filename'): continue
                    name=relative_name(upload.filename)
                    if name.suffix.lower() not in SUPPORTED:
                        results.append({'filename':str(name),'status':'skipped','reason':'Niet-ondersteund bestandstype'});continue
                    path=Path(directory)/uuid4().hex;size=0;digest=hashlib.sha256()
                    with path.open('wb') as target:
                        while chunk:=await upload.read(1024*1024):
                            size+=len(chunk);total+=len(chunk)
                            if size>settings.max_upload_bytes or total>settings.max_batch_bytes: raise HTTPException(413,'Maximaal 50 MB per bestand en 500 MB per upload.')
                            await asyncio.to_thread(target.write,chunk);digest.update(chunk)
                    if not size: results.append({'filename':str(name),'status':'skipped','reason':'Leeg bestand'});continue
                    files.append((str(name),path,digest.hexdigest()))
                if not files and not results: raise HTTPException(422,'Selecteer minstens één bestand.')
                results+=await enqueue(store,p.user_id,collection,files,mode=mode,switch_after_hours=form.get('switch_after_hours'))
        return {'files':results}

    @app.get('/api/import-locations')
    async def import_locations(request:Request):
        p=await principal(request)
        return {'locations':list(settings.import_roots.get(p.email,{}))}

    @app.post('/api/collections/{collection}/import-folder',status_code=202)
    async def import_folder(collection:str,request:Request):
        p=await principal(request);await store.collection(p.user_id,collection,write=True)
        await store.credential(p.user_id);body=await data(request)
        from .ingestion_contract import validate_mode
        mode=await validate_mode(store,p.user_id,body.get('mode','quick'))
        roots=settings.import_roots.get(p.email,{})
        if body.get('location') not in roots: raise HTTPException(403,'Deze importlocatie is niet aan jouw account toegewezen.')
        base=Path(roots[body['location']]).resolve()
        raw=body.get('path','')
        if not isinstance(raw,str) or len(raw)>1000: raise HTTPException(422,'Ongeldig mappad.')
        selected=(base/raw).resolve()
        if not selected.is_relative_to(base) or not selected.is_dir(): raise HTTPException(422,'Kies een bestaande map binnen de toegestane importlocatie.')
        files,skipped=await asyncio.to_thread(scan_import_folder,selected,base,settings)
        return {'files':await enqueue(store,p.user_id,collection,files,mode=mode,switch_after_hours=body.get('switch_after_hours'))+skipped}

    @app.post('/api/collections/{collection}/processing-control',status_code=202)
    async def processing_control(collection:str,request:Request):
        from .ingestion_control import control_jobs
        p=await principal(request);body=await data(request)
        return await control_jobs(store,p.user_id,collection,body.get('jobs'),body.get('action'))

    @app.post('/api/collections/{collection}/jobs/{job_id}/retry',status_code=202)
    async def retry(collection:str,job_id:str,request:Request):
        p=await principal(request);await store.collection(p.user_id,collection,write=True);await store.credential(p.user_id)
        async with store.pool.acquire() as c,c.transaction():
            row=await c.fetchrow("SELECT * FROM jobs WHERE id=$1 AND collection_id=$2 AND status='failed' FOR UPDATE",uid(job_id),uid(collection))
            if not row: raise HTTPException(409,'Alleen een mislukte verwerking kan opnieuw worden gestart.')
            # Retry is the user's explicit acknowledgement of a changed input
            # snapshot or an uncertain request; background recovery never does this.
            if row['wait_reason']=='inputs_changed':
                await c.execute('UPDATE ingestion_batches SET job_id=NULL WHERE job_id=$1',row['id'])
                await c.execute('DELETE FROM ingestion_requests WHERE job_id=$1',row['id'])
                await c.execute('DELETE FROM ingestion_checkpoints WHERE job_id=$1',row['id'])
                await c.execute("UPDATE jobs SET input_fingerprint=NULL,credential_fingerprint=NULL,progress='{}'::jsonb WHERE id=$1",row['id'])
            elif row['wait_reason']=='credentials_changed':
                await c.execute('UPDATE jobs SET credential_fingerprint=NULL WHERE id=$1',row['id'])
                await c.execute('UPDATE ingestion_batches SET job_id=NULL WHERE job_id=$1',row['id'])
            # Failed intents keep their remote cleanup identity; successful
            # request responses remain reusable in the retried job.
            await c.execute("UPDATE ingestion_batches SET job_id=NULL WHERE job_id=$1 AND state='failed'",row['id'])
            if row['mode'] in {'quick','hybrid'} and row['wait_reason']=='uncertain':
                await c.execute("UPDATE ingestion_requests SET status='pending',worker_id=NULL,updated_at=now() WHERE job_id=$1 AND status IN ('sending','uncertain')",row['id'])
            await c.execute("UPDATE ingestion_requests SET retry_count=0 WHERE job_id=$1 AND status='pending'",row['id'])
            await c.execute("UPDATE jobs SET status='pending',phase='queued',stage='In wachtrij',error=NULL,wait_reason=NULL,next_run_at=NULL,lease_until=NULL,worker_id=NULL,attempt=0,user_id=$2,updated_at=now() WHERE id=$1",row['id'],p.user_id)
            await c.execute("UPDATE documents SET status='pending' WHERE collection_id=$1 AND id=$2",uid(collection),row['document_id'])
            await c.execute('UPDATE collections SET revision=revision+1 WHERE id=$1',uid(collection))
        return {'status':'pending'}

    @app.get('/pilot/context-info')
    async def context_information(request:Request):
        await principal(request);return context_info(settings.model)

    @app.post('/api/collections/{collection}/pilot/context-estimate')
    async def estimate(collection:str,request:Request):
        p=await principal(request);body=await data(request)
        await store.check_selection(p.user_id,collection,body.get('document_ids'))
        return {'context_usage':estimate_usage(TiktokenTokenizer(),settings.model,str(body.get('query',''))[:8000],body.get('conversation_history') or [],ANSWER_INSTRUCTIONS,evidence_budget=min(40000,max(4000,body.get('evidence_budget',24000))))}

    async def query_response(collection,request,stream):
        p=await principal(request);body=await data(request)
        guard_query_input(body)
        await store.check_selection(p.user_id,collection,body.get('document_ids'))
        if body.get('chat_id'):
            chat=await store.chat(p.user_id,body['chat_id'])
            if chat['collection_id']!=str(uid(collection)): raise HTTPException(422,'Het gesprek hoort bij een andere collectie.')
        if not isinstance(body.get('query'),str) or not 1<=len(body['query'].strip())<=8000: raise HTTPException(422,'Een vraag bevat 1 tot 8000 tekens.')
        history=body.get('conversation_history') or []
        if not isinstance(history,list) or len(history)>100 or len(json.dumps(history))>150000: raise HTTPException(422,'Begin een nieuw gesprek; deze geschiedenis is te lang.')
        try: parsed=PilotRequest(**body)
        except ValidationError: raise HTTPException(422,'Een zoekinstelling of gespreksbericht is ongeldig.') from None
        if parsed.context_vector_strategy!='none': raise HTTPException(422,'Losse experimentele contextvector-indexen zijn niet beschikbaar voor databasecollecties.')
        if parsed.only_need_prompt or parsed.only_need_context: raise HTTPException(422,'Deze route beantwoordt alleen vragen.')
        connection=await store.provider_credentials(p.user_id)
        key,source=connection['key'],connection['source']
        lease=store.query_slot(p.user_id);await lease.__aenter__()
        provider=None
        try:
            provider=provider_factory(store,p.user_id,collection,key,source,connection=connection)
            service=await runtime.query_service(p.user_id,collection,provider)
        except BaseException:
            if provider: await provider.close()
            await lease.__aexit__(None,None,None);raise
        async def execute(progress):
            started=time.monotonic();case=await service.prepare(parsed,progress)
            arm='paths' if parsed.use_paths else 'baseline'
            await progress('answering','Antwoord formuleren met bronpassages')
            draft=await service.answer(case,arm)
            await progress('checking','Bronverwijzingen en tabelwaarden controleren')
            answer=await service.review(case,arm,draft)
            result=service.save_answer(case,arm,answer,time.monotonic()-started)
            result['provider_usage']=provider.totals
            await store.collection(p.user_id,collection)
            return scope_links(result,collection)
        async def close():
            await provider.close();await lease.__aexit__(None,None,None)
        if not stream:
            async def progress(*args): pass
            try: return await execute(progress)
            finally: await close()
        async def generate():
            events=asyncio.Queue()
            last_event=time.monotonic()
            async def progress(stage,label): await events.put({'progress':{'stage':stage,'label':label}})
            task=asyncio.create_task(execute(progress))
            try:
                while not task.done():
                    try: event=await asyncio.wait_for(events.get(),timeout=1)
                    except asyncio.TimeoutError:
                        if time.monotonic()-last_event>=15:
                            yield json.dumps({'heartbeat':True})+'\n'
                            last_event=time.monotonic()
                        continue
                    yield json.dumps(event,ensure_ascii=False)+'\n'
                    last_event=time.monotonic()
                result=await task
                yield json.dumps(result,ensure_ascii=False)+'\n'
                yield json.dumps({'done':True,**{k:v for k,v in result.items() if k!='response'}},ensure_ascii=False)+'\n'
            except Exception as exc:
                message=str(exc.detail) if isinstance(exc,HTTPException) else 'Het antwoord kon niet worden voltooid. Controleer je API-instellingen of probeer opnieuw.'
                yield json.dumps({'error':message,'done':True})+'\n'
            finally:
                task.cancel();await asyncio.gather(task,return_exceptions=True);await close()
        return StreamingResponse(generate(),media_type='application/x-ndjson',headers={'X-Accel-Buffering':'no'})

    @app.post('/api/collections/{collection}/pilot/query')
    async def query(collection:str,request:Request): return await query_response(collection,request,False)
    @app.post('/api/collections/{collection}/pilot/query/stream')
    async def query_stream(collection:str,request:Request): return await query_response(collection,request,True)

    @app.get('/api/collections/{collection}/bewijs/{evidence_id}')
    async def evidence(collection:str,evidence_id:str,request:Request):
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        record=await asyncio.to_thread(snap.passages.get,evidence_id)
        if record is None and evidence_id in snap.chunks:
            chunk=snap.chunks[evidence_id];number=chunk['_document_id']
            record={'document':number,'title':snap.catalog.by_id[number]['title'],'text':chunk['content'],'kind':'text','pages':[],'status':'unresolved'}
        if record is None:
            media=next((r for r in snap.media.records() if r['id']==evidence_id),None)
            if media:
                number,doc=snap.catalog.by_file_path[media['pdf_url']]
                record={'document':number,'title':doc['title'],'text':json.dumps([f['item'] for f in media['fragments']],ensure_ascii=False,indent=2),'kind':'media','pages':[{'page':f['pdf_page'],'rectangles':[]} for f in media['fragments']],'status':'page_only'}
        if not record: raise HTTPException(404,'Deze bronpassage is niet beschikbaar.')
        doc=snap.catalog.by_id[record['document']]
        return scope_links({**record,'pdf_url':f"/catalogus/pdf/{doc['document_id']}" if doc['pdf_available'] else None,
          'original_url':doc['pdf_url'] if doc['origin']=='manifest' else f"/api/collections/{uid(collection)}/files/{doc['document_id']}",
          'original_label':'Publicatie bij SCP' if doc['origin']=='manifest' else 'Oorspronkelijk bestand downloaden'},collection)

    @app.get('/api/collections/{collection}/files/{number}')
    async def original_file(collection:str,number:int,request:Request):
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        path=await asyncio.to_thread(snap.catalog.resolve_pdf,number)
        if path is None: raise HTTPException(404,'Dit bestand is niet beschikbaar.')
        return FileResponse(path,media_type='application/octet-stream',filename=snap.catalog.by_id[number]['filename'])

    @app.get('/api/collections/{collection}/catalogus/pdf/{number}')
    async def pdf(collection:str,number:int,request:Request):
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        path=await asyncio.to_thread(snap.catalog.resolve_pdf,number)
        if path is None or path.suffix.lower()!='.pdf': raise HTTPException(404,'Deze PDF is niet beschikbaar.')
        return FileResponse(path,media_type='application/pdf')

    @app.get('/api/collections/{collection}/bronpagina/{number}/{page}')
    async def page_image(collection:str,number:int,page:int,request:Request):
        p=await principal(request);snap=await runtime.snapshot(p.user_id,collection)
        doc=snap.catalog.by_id.get(number)
        if not doc or not 1<=page<=min(doc.get('pages') or 0,2000): raise HTTPException(404,'Deze pagina is niet beschikbaar.')
        source=await asyncio.to_thread(snap.catalog.resolve_pdf,number)
        if source is None: raise HTTPException(404,'Deze PDF is niet beschikbaar.')
        target=snap.root/'previews'/f'{number}-{page}-{doc["sha256"][:12]}.png'
        def render():
            if target.exists(): return
            import pypdfium2 as pdfium
            target.parent.mkdir(exist_ok=True)
            with pdfium.PdfDocument(source) as pdf:
                image=pdf[page-1].render(scale=1.8).to_pil()
                temp=target.with_suffix('.'+uuid4().hex+'.png');image.save(temp);temp.replace(target)
        await asyncio.to_thread(render)
        return FileResponse(target,media_type='image/png')

    @app.get('/api/collections/{collection}/bron',response_class=HTMLResponse)
    async def source_viewer(collection:str,request:Request):
        p=await principal(request);await store.collection(p.user_id,collection)
        prefix=f'/api/collections/{uid(collection)}'
        html=(ROOT/'backend/static/source-viewer.html').read_text(encoding='utf-8')
        return html.replace('`/bronpagina/','`'+prefix+'/bronpagina/').replace("fetch('/bewijs/'","fetch('"+prefix+"/bewijs/'")

    @app.get('/')
    async def home(): return RedirectResponse('/webui/')
    app.mount('/webui',StaticFiles(directory=ROOT/'webui',html=True),name='webui')
    return app
