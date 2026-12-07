"""Integration tests against an isolated real PostgreSQL database and HTTP API."""
import asyncio
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4
import asyncpg
from dotenv import load_dotenv
import httpx
from backend.app import create_app
from backend.config import Settings,ROOT,DEFAULT_COLLECTION
from backend.store import uid,Store
from backend.provider import Provider
from openai import AsyncOpenAI
from backend.ingestion import relative_name
from backend.identity import Principal
from cryptography.fernet import Fernet

load_dotenv(ROOT/'.env.local')
DSN=os.environ['BRON_DATABASE_URL']
TEST_DB='bron_test_'+uuid4().hex[:12]

class CollectionsTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        async def create():
            c=await asyncpg.connect(DSN.rsplit('/',1)[0]+'/postgres')
            await c.execute('CREATE DATABASE '+TEST_DB);await c.close()
        asyncio.run(create())
    @classmethod
    def tearDownClass(cls):
        async def drop():
            c=await asyncpg.connect(DSN.rsplit('/',1)[0]+'/postgres')
            await c.execute('DROP DATABASE '+TEST_DB);await c.close()
        asyncio.run(drop())
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=ROOT/'var')
        self.settings=Settings(database_url=DSN.rsplit('/',1)[0]+'/'+TEST_DB,encryption_key=Fernet.generate_key().decode(),data_dir=Path(self.temp.name),shared_api_key='test-organisation-key-with-enough-characters',dev_user='test@scp.nl',admin_emails=('admin@scp.nl',),allowed_hosts=('testserver',))
        self.settings.dev_user=''
        self.tag=uuid4().hex[:8]
        async def identity(request):
            user=request.headers.get('x-test-user','alice')
            return Principal(self.tag+'-'+user,user if '@' in user else user+'@scp.nl')
        self.app=create_app(self.settings,identity=identity,start_workers=False)
        self.lifespan=self.app.router.lifespan_context(self.app);await self.lifespan.__aenter__()
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url='http://testserver')
        self.store=self.app.state.store
        # Each test has fresh organisation permissions in this disposable DB.
        await self.store.pool.execute("DELETE FROM organisation_accounts WHERE email<>'admin@scp.nl'")
        await self.store.pool.execute("UPDATE organisation_accounts SET role='admin',active=true,revision=1 WHERE email='admin@scp.nl'")
    async def asyncTearDown(self):
        await self.client.aclose();await self.lifespan.__aexit__(None,None,None);self.temp.cleanup()
    async def create(self,kind='personal',user='alice'):
        r=await self.client.post('/api/collections',headers={'x-test-user':user},json={'name':'Collectie '+self.tag,'kind':kind})
        self.assertEqual(r.status_code,201,r.text);return r.json()['id']
    async def administration(self):
        r=await self.client.get('/api/admin',headers={'x-test-user':'admin'})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    async def permissions(self,collection,visibility='groups',grants=None):
        current=next(c for c in (await self.administration())['collections'] if c['id']==collection)
        r=await self.client.put('/api/admin/collections/'+collection,headers={'x-test-user':'admin'},json={
            'name':current['name'],'description':current['description'],'revision':current['revision'],
            'visibility':visibility,'grants':grants or []})
        self.assertEqual(r.status_code,200,r.text);return r.json()
    async def role(self,email,role='member',active=True):
        row=next((u for u in (await self.administration())['accounts'] if u['email']==email),None)
        return await self.client.put('/api/admin/accounts',headers={'x-test-user':'admin'},json={
            'email':email,'role':role,'active':active,'revision':row['revision'] if row else 0})
    async def test_private_collection_and_all_source_routes_deny_other_user(self):
        collection=await self.create()
        listing=(await self.client.get('/api/collections',headers={'x-test-user':'bob'})).json()
        self.assertNotIn(collection,[c['id'] for c in listing['collections']])
        for suffix in ('/documents','/bibliotheek','/bewijs/chunk-other','/catalogus/pdf/1','/bronpagina/1/1','/bron','/files/1'):
            r=await self.client.get('/api/collections/'+collection+suffix,headers={'x-test-user':'bob'})
            self.assertEqual(r.status_code,404,(suffix,r.text))
        r=await self.client.post('/api/collections/'+collection+'/pilot/query',headers={'x-test-user':'bob'},json={'query':'test'})
        self.assertEqual(r.status_code,404)
    async def test_organisation_permissions_and_multiple_collections(self):
        r=await self.client.post('/api/collections',json={'name':'Verboden','kind':'organisation'})
        self.assertEqual(r.status_code,403)
        a=await self.create('organisation','admin');b=await self.create('organisation','admin')
        await self.permissions(a,'organisation');await self.permissions(b,'organisation')
        listing=(await self.client.get('/api/collections')).json()['collections']
        self.assertTrue({a,b}.issubset({c['id'] for c in listing}))
        r=await self.client.post('/api/collections/'+a+'/uploads',files={'files':('x.txt',b'test')})
        self.assertEqual(r.status_code,404)
    async def test_chats_scope_owner_revision_and_collection_binding(self):
        collection=await self.create()
        chat=(await self.client.post('/api/chats',json={'collection_id':collection})).json()
        self.assertEqual((await self.client.get('/api/chats/'+chat['id'],headers={'x-test-user':'bob'})).status_code,404)
        updated=await self.client.patch('/api/chats/'+chat['id'],json={'revision':1,'title':'Nieuwe titel'})
        self.assertEqual(updated.status_code,200,updated.text)
        conflict=await self.client.patch('/api/chats/'+chat['id'],json={'revision':1,'title':'Verouderd'})
        self.assertEqual(conflict.status_code,409)
        other=await self.create()
        r=await self.client.post('/api/collections/'+other+'/pilot/query',json={'query':'test','chat_id':chat['id']})
        self.assertEqual(r.status_code,422)
        r=await self.client.patch('/api/chats/'+chat['id'],json={'revision':2,'document_ids':[999]})
        self.assertEqual(r.status_code,422)
    async def test_encrypted_keys_and_per_user_usage(self):
        key='sk-test-'+uuid4().hex
        r=await self.client.put('/api/settings/key',json={'api_key':key})
        self.assertEqual(r.status_code,200,r.text);self.assertNotIn(key,r.text)
        user=self.tag+'-alice';cipher=await self.store.pool.fetchval('SELECT ciphertext FROM credentials WHERE user_id=$1',user)
        self.assertNotIn(key,cipher);self.assertEqual((await self.store.credential(user))[0],key)
        other=await self.client.get('/api/settings',headers={'x-test-user':'bob'})
        self.assertFalse(other.json()['personal_key'])
        collection=await self.create()
        await self.store.record_usage(user,collection,uuid4(),'generation','test','personal',{'prompt_tokens':10,'completion_tokens':5})
        own=(await self.client.get('/api/usage')).json();other=(await self.client.get('/api/usage',headers={'x-test-user':'bob'})).json()
        self.assertEqual(sum(r['input_tokens'] for r in own['rows']),10);self.assertEqual(other['rows'],[])
        await self.client.put('/api/settings/key',json={'api_key':None})
        self.assertEqual((await self.store.credential(user))[1],'organisation')
    async def test_recursive_upload_dedup_traversal_and_status(self):
        collection=await self.create();path='/api/collections/'+collection
        files=[('files',('folder/one.txt',b'First document contents')),('files',('folder/nested/two.md',b'Second document contents')),('files',('folder/image.png',b'image'))]
        r=await self.client.post(path+'/uploads',files=files)
        self.assertEqual(r.status_code,202,r.text)
        self.assertEqual(sorted(x['status'] for x in r.json()['files']),['pending','pending','skipped'])
        r=await self.client.post(path+'/uploads',files={'files':('renamed.txt',b'First document contents')})
        self.assertEqual(r.json()['files'][0]['status'],'duplicate')
        docs=(await self.client.get(path+'/documents')).json()
        self.assertEqual(len(docs['documents']),2);self.assertEqual(len(docs['jobs']),2)
        self.assertIn('folder/nested',[d['folder'] for d in docs['documents']])
        r=await self.client.post(path+'/uploads',files={'files':('../outside.txt',b'data')})
        self.assertEqual(r.status_code,422)
        r=await self.client.get(path+'/bibliotheek')
        self.assertFalse(any(d['queryable'] for d in r.json()['publications']))
    async def test_upload_file_copy_keeps_api_event_loop_responsive(self):
        import shutil
        collection=await self.create()
        original=shutil.copyfile
        heartbeat=asyncio.Event()
        loop=asyncio.get_running_loop()
        responsive=[]
        def slow_copy(*args,**kwargs):
            loop.call_soon_threadsafe(heartbeat.set)
            time.sleep(.12)  # Reproduce a slow disk while staging a local upload.
            responsive.append(heartbeat.is_set())
            return original(*args,**kwargs)
        with patch('backend.ingestion.shutil.copyfile',side_effect=slow_copy):
            result=await self.client.post('/api/collections/'+collection+'/uploads',files={'files':('local.txt',b'Local document contents')})
        self.assertEqual(result.status_code,202,result.text)
        self.assertEqual(responsive,[True],'Staging an upload blocked the API event loop')
    async def test_server_paths_require_explicit_user_grant(self):
        collection=await self.create();root=Path(self.temp.name)/'imports';(root/'nested').mkdir(parents=True)
        (root/'nested'/'one.txt').write_text('A document for server import',encoding='utf-8')
        self.settings.import_roots={'alice@scp.nl':{'Onderzoek':str(root)}}
        r=await self.client.post('/api/collections/'+collection+'/import-folder',json={'location':'Onderzoek','path':'nested'})
        self.assertEqual(r.status_code,202,r.text)
        r=await self.client.post('/api/collections/'+collection+'/import-folder',json={'location':'Onderzoek','path':'../'})
        self.assertEqual(r.status_code,422)
        other=(await self.client.get('/api/import-locations',headers={'x-test-user':'bob'})).json()
        self.assertEqual(other['locations'],[])
    async def test_global_concurrency_shared_across_store_instances(self):
        await self.client.get('/api/me');user=self.tag+'-alice'
        self.settings.max_concurrent=2;self.settings.per_user_concurrent=2
        second=await Store(self.settings).open()
        try:
            async with self.store.query_slot(user),second.query_slot(user):
                from fastapi import HTTPException
                with self.assertRaises(HTTPException) as error:
                    async with second.query_slot(user): pass
                self.assertEqual(error.exception.status_code,429)
        finally: await second.close()
        self.assertEqual(await self.store.pool.fetchval('SELECT count(*) FROM query_leases WHERE user_id=$1',user),0)
    async def test_parallel_provider_keys_and_usage_are_isolated(self):
        collections=[await self.create(user=u) for u in ('alice','bob')]
        seen=[]
        async def response(request):
            payload=json.loads(request.content);seen.append((request.headers['authorization'],payload['messages'][-1]['content']))
            await asyncio.sleep(.02)
            return httpx.Response(200,json={'id':'test','object':'chat.completion','created':0,'model':'test',
                'choices':[{'index':0,'message':{'role':'assistant','content':'Testantwoord'},'finish_reason':'stop'}],
                'usage':{'prompt_tokens':11,'completion_tokens':7,'total_tokens':18,'prompt_tokens_details':{'cached_tokens':3}}})
        providers=[]
        for user,collection in zip(('alice','bob'),collections):
            p=Provider(self.store,self.tag+'-'+user,collection,'test-'+user,'personal')
            await p.client.close()
            p.client=AsyncOpenAI(api_key='test-'+user,http_client=httpx.AsyncClient(transport=httpx.MockTransport(response)))
            providers.append(p)
        try:
            result=await asyncio.gather(*(p.llm_model_func(user) for p,user in zip(providers,('alice','bob'))))
            self.assertEqual(result,['Testantwoord','Testantwoord'])
            self.assertCountEqual(seen,[('Bearer test-alice','alice'),('Bearer test-bob','bob')])
            for user in ('alice','bob'):
                usage=(await self.client.get('/api/usage',headers={'x-test-user':user})).json()['rows']
                self.assertEqual(sum(r['input_tokens'] for r in usage),11)
                self.assertEqual(sum(r['output_tokens'] for r in usage),7)
                self.assertEqual(sum(r['cached_tokens'] for r in usage),3)
        finally:
            for p in providers: await p.close()
    async def test_unknown_provider_usage_is_not_reported_as_zero_cost(self):
        collection=await self.create();p=Provider(self.store,self.tag+'-alice',collection,'test-alice','personal')
        await p.client.close()
        def fail(request): raise httpx.ReadTimeout('Synthetic network failure',request=request)
        p.client=AsyncOpenAI(api_key='test-alice',max_retries=0,http_client=httpx.AsyncClient(transport=httpx.MockTransport(fail)))
        try:
            with self.assertRaises(Exception): await p.llm_model_func('test')
            usage=(await self.client.get('/api/usage')).json()['rows']
            self.assertEqual(sum(r['unknown_calls'] for r in usage),1)
        finally: await p.close()
    async def test_invalid_query_options_rejected_before_provider(self):
        collection=await self.create()
        r=await self.client.post('/api/collections/'+collection+'/pilot/query',json={'query':'test','retrieval_strategy':'invalid'})
        self.assertEqual(r.status_code,422,r.text)
    async def test_actual_ingestion_keeps_identical_passages_in_separate_documents(self):
        import numpy as np
        class OfflineProvider:
            llm_model_name='offline-test'
            def __init__(self,*args,**kwargs): pass
            async def close(self): pass
            async def embedding_func(self,texts): return np.ones((len(texts),1536),dtype=np.float32)
            async def llm_model_func(self,*args,**kwargs):
                return '\n'.join(['entity<|#|>Linde<|#|>organization<|#|>Linde onderzoekt de bibliotheek.',
                    'entity<|#|>Bibliotheek<|#|>location<|#|>Een bibliotheek in de buurt.',
                    'relation<|#|>Linde<|#|>Bibliotheek<|#|>onderzoek<|#|>Linde onderzoekt de bibliotheek.',
                    '<|COMPLETE|>'])
        collection=await self.create();route='/api/collections/'+collection
        for filename,content in [('one.txt',b'Linde onderzoekt de bibliotheek. De opening is op woensdag.'),('two.txt',b'Linde onderzoekt de bibliotheek. De opening is op donderdag.')]:
            response=await self.client.post(route+'/uploads',files={'files':(filename,content)})
            jobid=uid(response.json()['files'][0]['job_id'])
            # Claim only this test's job; other test cases deliberately leave
            # queued documents to exercise visibility before processing.
            job=await self.store.pool.fetchrow("UPDATE jobs SET status='processing',worker_id=$2,lease_until=now()+interval '120 seconds' WHERE id=$1 RETURNING *",jobid,uuid4())
            with patch('backend.ingestion.Provider',OfflineProvider):
                await self.app.state.ingestion.process(job)
            record=await self.store.pool.fetchrow('SELECT status,error FROM jobs WHERE id=$1',jobid)
            self.assertEqual(record['status'],'complete',record['error'])
        docs=(await self.client.get(route+'/bibliotheek')).json()['publications']
        self.assertEqual(len(docs),2);self.assertTrue(all(d['queryable'] for d in docs))
        self.assertEqual(await self.store.pool.fetchval('SELECT count(DISTINCT document_id) FROM chunks WHERE collection_id=$1',uid(collection)),2)
        snapshot=await self.app.state.runtime.snapshot(self.tag+'-alice',collection)
        sources=snapshot.graph.nodes['Linde']['source_id'].split('<SEP>')
        self.assertEqual(len(set(sources)),2)
        self.assertTrue(set(sources).issubset(snapshot.chunks))
    async def test_cross_origin_mutations_rejected(self):
        r=await self.client.post('/api/collections',headers={'Origin':'https://attacker.invalid'},json={'name':'bad'})
        self.assertEqual(r.status_code,403)

    async def test_group_read_edit_and_revocation_cover_all_collection_routes(self):
        collection=await self.create('organisation','admin');route='/api/collections/'+collection
        await self.client.get('/api/me');await self.client.get('/api/me',headers={'x-test-user':'bob'})
        self.assertEqual((await self.client.get(route+'/graph')).status_code,404)
        group=await self.client.post('/api/admin/groups',headers={'x-test-user':'admin'},json={'name':'Onderzoekers '+self.tag,'emails':['alice@scp.nl']})
        self.assertEqual(group.status_code,201,group.text);g=group.json()
        await self.permissions(collection,grants=[{'group_id':g['id'],'permission':'read'}])
        self.assertEqual((await self.client.get(route+'/graph')).status_code,200)
        self.assertEqual((await self.client.get(route+'/graph/search?q=test',headers={'x-test-user':'bob'})).status_code,404)
        self.assertEqual((await self.client.post(route+'/uploads',files={'files':('x.txt',b'test document')})).status_code,404)
        chat=(await self.client.post('/api/chats',json={'collection_id':collection})).json()
        await self.permissions(collection,grants=[{'group_id':g['id'],'permission':'edit'}])
        self.assertEqual((await self.client.post(route+'/uploads',files={'files':('x.txt',b'test document')})).status_code,202)
        inactive=await self.client.put('/api/admin/groups/'+g['id'],headers={'x-test-user':'admin'},json={'name':g['name'],'emails':['alice@scp.nl'],'active':False,'revision':g['revision']})
        self.assertEqual(inactive.status_code,200,inactive.text);g=inactive.json()
        self.assertEqual((await self.client.get(route+'/graph')).status_code,404)
        restored=await self.client.put('/api/admin/groups/'+g['id'],headers={'x-test-user':'admin'},json={'name':g['name'],'emails':['alice@scp.nl'],'active':True,'revision':g['revision']})
        self.assertEqual(restored.status_code,200,restored.text);g=restored.json()
        self.assertEqual((await self.client.get(route+'/graph')).status_code,200)
        revoked=await self.client.put('/api/admin/groups/'+g['id'],headers={'x-test-user':'admin'},json={'name':g['name'],'emails':[],'revision':g['revision']})
        self.assertEqual(revoked.status_code,200,revoked.text)
        for suffix in ('/documents','/bibliotheek','/graph','/graph/search?q=test','/bewijs/x','/catalogus/pdf/1','/bronpagina/1/1','/bron','/files/1'):
            self.assertEqual((await self.client.get(route+suffix)).status_code,404,suffix)
        self.assertEqual((await self.client.get('/api/chats/'+chat['id'])).status_code,404)
        self.assertNotIn(chat['id'],[c['id'] for c in (await self.client.get('/api/chats')).json()['chats']])
        self.assertEqual((await self.client.post(route+'/pilot/query',json={'query':'test'})).status_code,404)

    async def test_curator_creation_drafts_and_no_administrator_private_override(self):
        await self.client.get('/api/me')
        self.assertEqual((await self.role('alice@scp.nl','curator')).status_code,200)
        mine=await self.create('organisation');other=await self.create('organisation','admin')
        me=(await self.client.get('/api/me')).json()
        self.assertTrue(me['can_create_organisation']);self.assertFalse(me['is_admin'])
        self.assertEqual((await self.client.get('/api/collections/'+other+'/documents')).status_code,404)
        self.assertEqual((await self.client.post('/api/collections/'+mine+'/uploads',files={'files':('mine.txt',b'Own organisational document')})).status_code,202)
        private=await self.create()
        self.assertEqual((await self.client.get('/api/collections/'+private+'/graph',headers={'x-test-user':'admin'})).status_code,404)
        self.assertNotIn(private,[c['id'] for c in (await self.administration())['collections']])
        for path,method,body in [('/api/admin','GET',None),('/api/admin/accounts','PUT',{'email':'alice@scp.nl','role':'admin','revision':2}),('/api/admin/groups','POST',{'name':'Escape'}),('/api/admin/collections/'+mine,'PUT',{'name':'Escape','visibility':'organisation','revision':1})]:
            response=await self.client.request(method,path,json=body)
            self.assertEqual(response.status_code,403,(path,response.text))

    async def test_provision_before_login_disable_and_role_persistence(self):
        result=await self.role('carol@scp.nl','curator');self.assertEqual(result.status_code,200,result.text)
        state=await self.administration();self.assertFalse(next(a for a in state['accounts'] if a['email']=='carol@scp.nl')['has_signed_in'])
        me=(await self.client.get('/api/me',headers={'x-test-user':'carol'})).json();self.assertEqual(me['role'],'curator')
        self.assertEqual((await self.role('carol@scp.nl','member',False)).status_code,200)
        self.assertEqual((await self.client.get('/api/me',headers={'x-test-user':'carol'})).status_code,403)
        second=await Store(self.settings).open()
        try:
            self.assertFalse(await second.pool.fetchval("SELECT active FROM organisation_accounts WHERE email='carol@scp.nl'"))
        finally: await second.close()

    async def test_partner_domain_accounts_keep_member_roles_group_grants_and_private_ownership(self):
        self.settings.allowed_domains=('scp.nl','pbl.nl','uu.nl')
        emails=[f'partner-{self.tag}@{domain}' for domain in self.settings.allowed_domains]
        private={}
        for email in emails:
            provisioned=await self.role(email)
            self.assertEqual(provisioned.status_code,200,provisioned.text)
            me=await self.client.get('/api/me',headers={'x-test-user':email})
            self.assertEqual(me.status_code,200,me.text)
            self.assertEqual(me.json()['role'],'member')
            self.assertFalse(me.json()['is_admin'])
            private[email]=await self.create(user=email)
        shared=await self.create('organisation','admin')
        group=await self.client.post('/api/admin/groups',headers={'x-test-user':'admin'},json={'name':'Partners '+self.tag,'emails':emails})
        self.assertEqual(group.status_code,201,group.text)
        await self.permissions(shared,grants=[{'group_id':group.json()['id'],'permission':'read'}])
        for email in emails:
            headers={'x-test-user':email}
            listing=(await self.client.get('/api/collections',headers=headers)).json()['collections']
            ids={item['id'] for item in listing}
            self.assertIn(shared,ids)
            self.assertIn(private[email],ids)
            self.assertTrue(set(private.values()).intersection(ids)=={private[email]})
            self.assertEqual((await self.client.get('/api/admin',headers=headers)).status_code,403)
            denied=await self.client.post('/api/collections/'+shared+'/uploads',headers=headers,files={'files':('read-only.txt',b'test')})
            self.assertEqual(denied.status_code,404)
        self.assertEqual((await self.role(emails[1],active=False)).status_code,200)
        self.assertEqual((await self.client.get('/api/me',headers={'x-test-user':emails[1]})).status_code,403)
        self.assertEqual((await self.role('outside@example.org')).status_code,422)

    async def test_last_admin_and_stale_updates_are_rejected_and_audited(self):
        r=await self.role('admin@scp.nl','member');self.assertEqual(r.status_code,409)
        await self.role('alice@scp.nl','admin')
        r=await self.role('admin@scp.nl','curator');self.assertEqual(r.status_code,200)
        self.assertEqual((await self.client.get('/api/me',headers={'x-test-user':'admin'})).json()['role'],'curator')
        second=await Store(self.settings).open()
        try: self.assertEqual(await second.pool.fetchval("SELECT role FROM organisation_accounts WHERE email='admin@scp.nl'"),'curator')
        finally: await second.close()
        r=await self.client.put('/api/admin/accounts',json={'email':'alice@scp.nl','role':'member','revision':1})
        self.assertEqual(r.status_code,409)
        state=(await self.client.get('/api/admin')).json()
        r=await self.client.put('/api/admin/accounts',json={'email':'admin@scp.nl','role':'member','revision':1})
        self.assertEqual(r.status_code,409)
        self.assertTrue(any(e['action']=='account.update' and e['before_state']['role']=='admin' for e in state['events'] if e['before_state']))

    async def test_cli_uses_same_permission_model_and_audit(self):
        from backend.administration import Administration,AccountChange
        operator=Administration.for_cli(self.store,'integration-test')
        result=await operator.account(AccountChange(email='cli-user@scp.nl',role='curator'))
        self.assertEqual(result['role'],'curator')
        state=await operator.state()
        event=next(e for e in state['events'] if e['target']=='cli-user@scp.nl')
        self.assertEqual(event['origin'],'cli');self.assertEqual(event['actor'],'serveroperator:integration-test')

    async def test_graph_is_bounded_scoped_and_searchable(self):
        collection=await self.create();other=await self.create(user='bob')
        rows=[]
        for n in range(30): rows.append((uid(collection),0,'node','Begrip '+str(n),{'_id':'Begrip '+str(n),'entity_type':'concept','description':'Uitleg '+str(n)}))
        for n in range(1,30): rows.append((uid(collection),0,'edge','edge-'+str(n),{'_source':'Begrip 0','_target':'Begrip '+str(n),'keywords':'verband'}))
        rows.append((uid(other),0,'node','PRIVE-BOB',{'_id':'PRIVE-BOB','description':'Mag niet zichtbaar zijn'}))
        await self.store.pool.executemany('INSERT INTO graph_records VALUES($1,$2,$3,$4,$5)',rows)
        graph=(await self.client.get('/api/collections/'+collection+'/graph?limit=20')).json()
        self.assertEqual(graph['total_nodes'],30);self.assertEqual(len(graph['nodes']),20);self.assertTrue(graph['limited'])
        self.assertNotIn('PRIVE-BOB',json.dumps(graph))
        result=(await self.client.get('/api/collections/'+collection+'/graph/search?q=Begrip%2029')).json()['nodes']
        self.assertEqual(result[0]['id'],'Begrip 29')
        self.assertEqual((await self.client.get('/api/collections/'+collection+'/graph?focus=PRIVE-BOB')).status_code,404)
        self.assertEqual((await self.client.get('/api/collections/'+other+'/graph')).status_code,404)

    async def test_foreign_group_cannot_be_overwritten_by_id(self):
        from backend.config import DEFAULT_ORG
        foreign=uuid4();group=uuid4()
        await self.store.pool.execute('INSERT INTO organisations VALUES($1,$2)',foreign,'Other organisation')
        await self.store.pool.execute('INSERT INTO access_groups(id,organisation_id,name) VALUES($1,$2,$3)',group,foreign,'Hidden')
        r=await self.client.put('/api/admin/groups/'+str(group),headers={'x-test-user':'admin'},json={'name':'Changed','revision':0})
        self.assertEqual(r.status_code,404)
        self.assertEqual(await self.store.pool.fetchval('SELECT name FROM access_groups WHERE id=$1',group),'Hidden')

    async def test_simultaneous_admin_demotions_leave_one_active_admin(self):
        await self.client.get('/api/me')
        self.assertEqual((await self.role('alice@scp.nl','admin')).status_code,200)
        state=await self.administration()
        users={u['email']:u for u in state['accounts']}
        responses=await asyncio.gather(*[
            self.client.put('/api/admin/accounts',headers={'x-test-user':user},json={
                'email':user+'@scp.nl','role':'member','active':True,'revision':users[user+'@scp.nl']['revision']})
            for user in ('alice','admin')])
        self.assertEqual(sorted(r.status_code for r in responses),[200,409])
        self.assertEqual(await self.store.pool.fetchval("SELECT count(*) FROM organisation_accounts WHERE role='admin' AND active"),1)

    async def test_revocation_during_query_prevents_answer_delivery(self):
        from unittest.mock import AsyncMock
        collection=await self.create('organisation','admin')
        await self.permissions(collection,'organisation')
        started=asyncio.Event();finish=asyncio.Event()
        class Query:
            async def prepare(self,*args): return {}
            async def answer(self,*args):
                started.set();await finish.wait();return 'REVOKED-SECRET'
            async def review(self,*args): return 'REVOKED-SECRET'
            def save_answer(self,*args): return {'response':'REVOKED-SECRET'}
        with patch.object(self.app.state.runtime,'query_service',AsyncMock(return_value=Query())):
            request=asyncio.create_task(self.client.post('/api/collections/'+collection+'/pilot/query',json={'query':'test'}))
            await asyncio.wait_for(started.wait(),10)
            await self.permissions(collection,'groups')
            finish.set();response=await request
        self.assertEqual(response.status_code,404,response.text)
        self.assertNotIn('REVOKED-SECRET',response.text)

    async def test_actual_cli_entrypoint_provisions_without_touching_live_database(self):
        import sys
        environment={**os.environ,'BRON_DATABASE_URL':self.settings.database_url,
            'BRON_ENCRYPTION_KEY':self.settings.encryption_key,'BRON_DEV_USER':'test@scp.nl','BRON_ADMIN_EMAILS':'admin@scp.nl'}
        process=await asyncio.create_subprocess_exec(sys.executable,'-B',str(ROOT/'admin.py'),'user-set','cli-entry@scp.nl','--role','curator',
            cwd=ROOT,env=environment,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
        output,error=await asyncio.wait_for(process.communicate(),20)
        self.assertEqual(process.returncode,0,error.decode())
        self.assertEqual(json.loads(output)['role'],'curator')
        self.assertEqual(await self.store.pool.fetchval("SELECT role FROM organisation_accounts WHERE email='cli-entry@scp.nl'"),'curator')

if __name__=='__main__': unittest.main()
