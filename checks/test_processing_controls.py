"""User actions through HTTP, real PostgreSQL, SDK and LightRAG boundaries."""
import asyncio
import logging
from unittest.mock import patch

from backend.ingestion import Ingestion
from backend.ingestion_control import maintenance_tick
from backend.ingestion_checkpoint import IngestionCheckpoint, RecoveryRequired
from backend.store import uid
from checks import test_ingestion_execution as execution
from checks.processing_provider_fixture import ProcessingProvider


class ProcessingControlsTests(execution.IngestionDatabaseCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.settings.provider_default_rpm=100000
        self.settings.provider_default_tpm=100000000
        self.remote = ProcessingProvider()
        for name in ('lightrag','nano-vectordb'):
            logger=logging.getLogger(name)
            self.addCleanup(logger.setLevel,logger.level)
            logger.setLevel(logging.CRITICAL)
        for name in ('backend.provider.AsyncOpenAI','backend.ingestion_batch.AsyncOpenAI'):
            replace=patch(name,self.remote.client); replace.start(); self.addCleanup(replace.stop)

    async def action(self, uploaded, action, expected=202, user='alice'):
        identifiers=[item['job_id'] for item in uploaded] if isinstance(uploaded,list) else [uploaded['job_id']]
        response=await self.client.post(self.url+'/processing-control',json={'jobs':identifiers,'action':action},headers={'x-test-user':user})
        self.assertEqual(response.status_code,expected,response.text)
        return response

    async def tick(self):
        await self.store.pool.execute("UPDATE jobs SET next_run_at=now() WHERE status='cancelling'")
        await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now()')
        await maintenance_tick(self.store)

    async def process(self):
        service=Ingestion(self.store)
        job=await service.claim()
        self.assertIsNotNone(job)
        await asyncio.wait_for(service.process(job),30)
        return job

    async def test_cancel_queued_is_idempotent_and_bulk_permissions_are_atomic(self):
        a,b=await self.upload('a.txt'),await self.upload('b.txt')
        await self.action([a,b],'cancel',expected=404,user='bob')
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM jobs WHERE status='pending'"),2)
        await self.action([a,b],'cancel')
        generation=await self.store.pool.fetchval('SELECT generation FROM jobs WHERE id=$1',uid(a['job_id']))
        await self.action([a,b],'cancel')
        self.assertEqual(await self.store.pool.fetchval('SELECT generation FROM jobs WHERE id=$1',uid(a['job_id'])),generation)
        await self.tick()
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM jobs WHERE status='cancelled'"),2)
        self.assertIsNone(await Ingestion(self.store).claim())
        overview=(await self.client.get('/api/ingestion')).json()
        self.assertEqual(next(c for c in overview['collections'] if c['id']==self.collection)['cancelled_count'],2)
        await self.action(a,'resume')
        await self.tick(); await self.process()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(a['job_id'])),'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(b['job_id'])),'cancelled')

    async def test_batch_to_quick_reuses_partial_results_and_never_repeats_cancelling_post(self):
        item=await self.upload(mode='batch')
        await self.process()
        self.assertGreater(len(self.remote.batches),0)
        self.remote.cancel_delay=True
        await self.action(item,'quick')
        await self.tick(); await self.tick()
        cancel_calls=[x for x in self.remote.calls if x[1].endswith('/cancel')]
        self.assertEqual(len(cancel_calls),1)
        self.assertEqual(await self.store.pool.fetchval('SELECT mode FROM jobs'),'batch')
        self.assertIsNone(await Ingestion(self.store).claim())
        for identifier in self.remote.batches: self.remote.finish(identifier,'cancelled',partial=True)
        await self.tick()
        # There can be another independent endpoint batch to reconcile.
        self.remote.cancel_delay=False
        for _ in range(4): await self.tick()
        completed_before=list(self.remote.executed)
        self.assertTrue(completed_before)
        await self.process()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'complete')
        self.assertEqual(await self.store.pool.fetchval('SELECT mode FROM jobs'),'quick')
        for call in completed_before:
            self.assertEqual(self.remote.executed.count(call),1,'Known paid result was repeated.')
        self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM chunks'),0)

    async def test_cancel_inflight_retains_result_but_prevents_publication_and_next_send(self):
        item=await self.upload()
        sent,release=asyncio.Event(),asyncio.Event()
        async def delayed(request):
            if request.url.path=='/v1/embeddings': sent.set(); await release.wait()
        self.remote.delay=delayed
        service=Ingestion(self.store); job=await service.claim()
        task=asyncio.create_task(service.process(job))
        await asyncio.wait_for(sent.wait(),10)
        await self.action(item,'cancel')
        await self.tick()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'cancelling')
        release.set(); await asyncio.wait_for(task,20)
        await self.tick()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'cancelled')
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'),0)
        self.assertGreater(await self.store.pool.fetchval("SELECT count(*) FROM ingestion_requests WHERE status='complete'"),0)
        with self.assertRaises(ValueError): await service.commit(job,*execution.IngestionExecutionTest.publication_index())
        self.remote.delay=None
        await self.action(item,'resume'); await self.tick(); await self.process()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'complete')

    async def test_delete_complete_removes_index_files_and_allows_same_file_reupload(self):
        item=await self.upload(); await self.process()
        row=await self.store.pool.fetchrow('SELECT * FROM documents')
        original=self.settings.data_dir/'collections'/self.collection/row['storage_path']
        self.assertTrue(original.is_file())
        await self.action(item,'delete'); await self.tick()
        self.assertFalse(original.exists())
        for table in ('jobs','ingestion_requests','ingestion_checkpoints','chunks','vectors','graph_records'):
            self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM '+table),0,table)
        again=await self.upload()
        self.assertEqual(again['status'],'pending')
        self.assertGreater(again['document_id'],item['document_id'],'Never reuse an old source ID.')
        await self.process()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'complete')

    async def test_delete_inflight_and_reupload_cannot_resurrect_old_document(self):
        item=await self.upload()
        sent,release=asyncio.Event(),asyncio.Event()
        async def delay(request):
            if request.url.path=='/v1/embeddings': sent.set(); await release.wait()
        self.remote.delay=delay
        service=Ingestion(self.store);job=await service.claim()
        task=asyncio.create_task(service.process(job))
        await asyncio.wait_for(sent.wait(),10)
        await self.action(item,'delete')
        again=await self.upload()
        self.assertGreater(again['document_id'],item['document_id'])
        release.set();await asyncio.wait_for(task,20)
        self.remote.delay=None
        await self.tick();await self.process()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM documents WHERE id=$1',item['document_id']),'deleted')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM documents WHERE id=$1',again['document_id']),'processed')
        self.assertEqual(set(await self.store.pool.fetch('SELECT DISTINCT document_id FROM chunks')),{(again['document_id'],)})

    async def test_read_only_visible_collection_refuses_every_processing_action(self):
        from backend.config import DEFAULT_ORG
        item=await self.upload()
        await self.store.pool.execute("UPDATE collections SET kind='organisation',owner_id=NULL,organisation_id=$2,visibility='organisation' WHERE id=$1",uid(self.collection),DEFAULT_ORG)
        response=await self.client.get(self.url+'/documents',headers={'x-test-user':'bob'})
        self.assertEqual(response.status_code,200,response.text)
        for action in ('cancel','resume','quick','delete'):
            await self.action(item,action,expected=404,user='bob')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'pending')

    async def test_mixed_completed_selection_is_atomic_and_cancel_survives_reconnect(self):
        a=await self.upload();await self.process()
        b=await self.upload('waiting.txt')
        await self.action([a,b],'cancel',expected=409)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(b['job_id'])),'pending')
        await self.action(b,'cancel')
        from backend.store import Store
        other=Store(self.settings);await other.open(migrate=False)
        try: await maintenance_tick(other)
        finally: await other.close()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(b['job_id'])),'cancelled')

    async def test_unknown_regular_outcome_needs_explicit_retry_after_resume(self):
        item=await self.upload(mode='hybrid');job=await Ingestion(self.store).claim()
        doc=await self.store.pool.fetchrow('SELECT * FROM documents')
        checkpoint=IngestionCheckpoint(self.store,job)
        await checkpoint.prepare(await self.store.provider_credentials('alice'),doc)
        key=await checkpoint.put_pending('/chat/completions',{'model':'fixture'})
        await self.store.pool.execute("UPDATE ingestion_requests SET status='sending' WHERE request_key=$1",key)
        await self.action(item,'cancel')
        await self.store.pool.execute("UPDATE jobs SET control_lease_until=now()-interval '1 second'")
        await self.tick()
        await self.action(item,'resume');await self.tick()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'failed')
        self.assertEqual(await self.store.pool.fetchval('SELECT wait_reason FROM jobs'),'uncertain')
        self.assertEqual(self.remote.calls,[])
        response=await self.client.post(self.url+'/jobs/'+item['job_id']+'/retry',json={})
        self.assertEqual(response.status_code,202,response.text)
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM ingestion_requests'),'pending')

    async def test_cancel_during_upload_and_create_retains_cleanup_identity(self):
        for boundary in ('/v1/files','/v1/batches'):
            with self.subTest(boundary=boundary):
                item=await self.upload(boundary.rsplit('/',1)[1]+'.txt',mode='batch')
                sent,release=asyncio.Event(),asyncio.Event()
                async def delay(request):
                    if request.method=='POST' and request.url.path==boundary:
                        sent.set(); await release.wait()
                self.remote.delay=delay
                service=Ingestion(self.store);job=await service.claim()
                task=asyncio.create_task(service.process(job))
                await asyncio.wait_for(sent.wait(),10)
                await self.action(item,'cancel')
                await self.tick()
                self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',job['id']),'cancelling')
                release.set();await asyncio.wait_for(task,20)
                self.remote.delay=None
                for _ in range(3): await self.tick()
                self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',job['id']),'cancelled')
                self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM chunks'),0)
                self.assertEqual(self.remote.files,{})
                if boundary=='/v1/files': self.assertEqual(self.remote.batches,{})
                else: self.assertTrue(all(b['status']=='cancelled' for b in self.remote.batches.values()))

    async def test_opt_in_deadline_switches_only_due_active_work_and_validates_input(self):
        for hours in ('0','169','1.5','wrong'):
            response=await self.client.post(self.url+'/uploads',files={'files':('bad.txt',b'bad')},data={'mode':'batch','switch_after_hours':hours})
            self.assertEqual(response.status_code,422,response.text)
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM jobs'),0)
        response=await self.client.post(self.url+'/uploads',files={'files':('deadline.txt',b'Deadline report')},data={'mode':'hybrid','switch_after_hours':'6'})
        self.assertEqual(response.status_code,202,response.text)
        item=response.json()['files'][0]
        self.assertTrue(await self.store.pool.fetchval("SELECT quick_after>now()+interval '5 hours' FROM jobs"))
        untouched=await self.upload('manual.txt',mode='batch')
        stopped=await self.upload('stopped.txt',mode='batch')
        await self.action(stopped,'cancel');await self.tick()
        await self.store.pool.execute("UPDATE jobs SET quick_after=now()-interval '1 second' WHERE id=ANY($1::uuid[])",[uid(item['job_id']),uid(stopped['job_id'])])
        await self.tick()
        self.assertEqual(await self.store.pool.fetchval('SELECT mode FROM jobs WHERE id=$1',uid(item['job_id'])),'quick')
        self.assertEqual(await self.store.pool.fetchval('SELECT mode FROM jobs WHERE id=$1',uid(untouched['job_id'])),'batch')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(stopped['job_id'])),'cancelled')
        await self.process()
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(item['job_id'])),'complete')

    async def test_hybrid_multichunk_preserves_quick_index_and_request_bodies(self):
        import json
        self.remote.auto_complete=True
        content='\n'.join(f'Paragraaf {i}. Linde onderzoekt de bibliotheek, sociale samenhang en vertrouwen. Bewoners vertellen over hun buurt.' for i in range(190))
        snapshots=[];calls=[]
        def clean(value):
            if isinstance(value,dict): return {k:clean(v) for k,v in value.items() if k not in {'__created_at__','created_at','create_time','update_time','llm_cache_list'}}
            if isinstance(value,list): return [clean(v) for v in value]
            return value
        with patch('lightrag.utils.time.time',return_value=1700000000):
            for mode in ('quick','hybrid'):
                collection=(await self.client.post('/api/collections',json={'name':mode})).json()['id']
                response=await self.client.post('/api/collections/'+collection+'/uploads',files={'files':('report.txt',content.encode())},data={'mode':mode})
                item=response.json()['files'][0]
                start=len(self.remote.executed)
                for _ in range(15):
                    await self.process()
                    if await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(item['job_id']))=='complete': break
                    await self.store.pool.execute('UPDATE jobs SET next_run_at=now()')
                    await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now()')
                self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs WHERE id=$1',uid(item['job_id'])),'complete')
                self.assertGreater(await self.store.pool.fetchval('SELECT count(*) FROM chunks WHERE collection_id=$1',uid(collection)),3)
                snapshot={}
                for table in ('chunks','vectors','graph_records'):
                    rows=await self.store.pool.fetch('SELECT * FROM '+table+' WHERE collection_id=$1',uid(collection))
                    snapshot[table]=sorted(json.dumps(clean({k:v for k,v in row.items() if k!='collection_id'}),sort_keys=True,default=str) for row in rows)
                snapshots.append(snapshot)
                calls.append(sorted(json.dumps(call,sort_keys=True) for call in self.remote.executed[start:]))
        self.assertEqual(snapshots[0],snapshots[1])
        self.assertEqual(calls[0],calls[1])
        self.assertEqual(len(self.remote.batches),1,'Independent chunks should share one extraction batch.')

    async def test_batch_packs_requests_into_remaining_quota(self):
        from backend.ingestion_batch import BatchExecution
        from backend.provider import Provider
        from backend.provider_gateway import ProviderDeferred
        self.settings.batch_queue_tokens=10
        for index,costs in enumerate(((7,),(4,3))):
            await self.upload(str(index)+'.txt',mode='batch')
            job=await Ingestion(self.store).claim()
            doc=await self.store.pool.fetchrow('SELECT * FROM documents WHERE id=$1',job['document_id'])
            connection=await self.store.provider_credentials('alice')
            checkpoint=IngestionCheckpoint(self.store,job);await checkpoint.prepare(connection,doc)
            provider=Provider(self.store,'alice',self.collection,connection['key'],connection['source'],job['id'],purpose='ingestion',connection=connection)
            self.addAsyncCleanup(provider.close)
            batch=BatchExecution(self.store,job,provider,checkpoint)
            for cost in costs:
                body={'model':self.settings.model,'messages':[{'role':'user','content':str(cost)}]}
                batch.pending[checkpoint.key('/chat/completions',body)]=('/chat/completions',body)
            with patch.object(batch,'_tokens',side_effect=lambda endpoint,body:int(body['messages'][0]['content'])):
                with self.assertRaises(ProviderDeferred): await batch.finish_discovery()
        self.assertEqual(sorted(r['input_tokens'] for r in await self.store.pool.fetch('SELECT input_tokens FROM ingestion_batches')),[3,7])
        self.assertEqual(len(self.remote.batches),2)

    async def test_hybrid_completes_with_one_extraction_batch_and_regular_followups(self):
        self.remote.auto_complete=True
        item=await self.upload(mode='hybrid')
        for _ in range(12):
            await self.process()
            if await self.store.pool.fetchval('SELECT status FROM jobs')=='complete': break
            await self.store.pool.execute('UPDATE jobs SET next_run_at=now()')
            await self.store.pool.execute('UPDATE ingestion_batches SET next_poll_at=now()')
        self.assertEqual(await self.store.pool.fetchval('SELECT status FROM jobs'),'complete')
        self.assertEqual(len(self.remote.batches),1)
        self.assertEqual(next(iter(self.remote.batches.values()))['endpoint'],'/v1/chat/completions')
        self.assertIn(('POST','/v1/embeddings'),self.remote.calls)
        self.assertIn(('POST','/v1/chat/completions'),self.remote.calls)
        self.assertEqual(set(await self.store.pool.fetch('SELECT DISTINCT execution_mode FROM usage_events')),{('quick',),('batch',)})
