"""All collection authorization and persistence cross this PostgreSQL interface."""
import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
from uuid import UUID, uuid4
import asyncpg
from fastapi import HTTPException
from cryptography.fernet import Fernet
from .config import DEFAULT_ORG, DEFAULT_COLLECTION

def uid(value):
    try: return value if isinstance(value, UUID) else UUID(str(value))
    except (ValueError,TypeError,AttributeError): raise HTTPException(404,'Niet gevonden.') from None

def serial(row):
    if row is None: return None
    return {k: str(v) if isinstance(v,UUID) else v.isoformat() if hasattr(v,'isoformat') else v for k,v in dict(row).items()}

class Store:
    def __init__(self, settings):
        self.settings = settings
        self.cipher = Fernet(settings.encryption_key.encode())
        self.pool = None
        self.vector_extension = False
        from .access import AccessControl
        self.access = AccessControl(self)

    async def open(self, pool_size=25, *, migrate=True):
        async def codec(c):
            for name in ('json','jsonb'):
                await c.set_type_codec(name, encoder=json.dumps, decoder=json.loads, schema='pg_catalog')
        self.pool = await asyncpg.create_pool(self.settings.database_url, min_size=min(2,pool_size), max_size=pool_size, init=codec, command_timeout=120)
        from .provider_settings import load
        if not migrate:
            # The parent initializes schema before starting any worker. Replaying
            # DDL in a child can deadlock with another worker's job transaction.
            self.vector_extension = await self.pool.fetchval(
                "SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname='vector')")
            await load(self)
            return self
        async with self.pool.acquire() as c, c.transaction():
            await c.execute("SELECT pg_advisory_xact_lock(71280330)")
            await c.execute(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8'))
            # pgvector accelerates production retrieval; ordinary PostgreSQL also
            # stores the exact vectors, with bounded CPU ranking as a fallback.
            available = await c.fetchval("SELECT EXISTS(SELECT 1 FROM pg_available_extensions WHERE name='vector')")
            if available:
                try:
                    # A failed optional extension must not abort schema setup.
                    async with c.transaction():
                        await c.execute('CREATE EXTENSION IF NOT EXISTS vector')
                    self.vector_extension = True
                except asyncpg.InsufficientPrivilegeError:
                    self.vector_extension = False
            await c.execute('INSERT INTO organisations VALUES($1,$2) ON CONFLICT DO NOTHING',DEFAULT_ORG,'SCP')
            await c.execute("INSERT INTO collections(id,name,description,kind,organisation_id) VALUES($1,'SCP-publicaties','Gedeelde organisatorische kennis','organisation',$2) ON CONFLICT DO NOTHING",DEFAULT_COLLECTION,DEFAULT_ORG)
            await c.execute(Path(__file__).with_name('access_schema.sql').read_text(encoding='utf-8'))
            for email in self.settings.admin_emails:
                await c.execute("INSERT INTO organisation_accounts(organisation_id,email,role) VALUES($1,$2,'admin') ON CONFLICT DO NOTHING",DEFAULT_ORG,email)
        await load(self)
        return self

    async def close(self):
        if self.pool: await self.pool.close()

    async def register(self, principal):
        email=principal.email.strip().lower()
        async with self.pool.acquire() as c, c.transaction():
            await c.execute('INSERT INTO users(id,email) VALUES($1,$2) ON CONFLICT(id) DO UPDATE SET email=excluded.email',principal.user_id,email)
            initial_role='admin' if email in self.settings.admin_emails or (self.settings.dev_user and principal.user_id=='local-development') else 'member'
            await c.execute('INSERT INTO organisation_accounts(organisation_id,email,role) VALUES($1,$2,$3) ON CONFLICT DO NOTHING',DEFAULT_ORG,email,initial_role)
            await self.access.account(principal.user_id,c)
        return principal

    async def collection(self, user, collection_id, write=False, connection=None):
        return await self.access.collection(user,collection_id,write,connection)

    async def collections(self, user):
        return await self.access.collections(user)

    async def ingestion_overview(self, user):
        """One consistent, authorized view; totals never depend on the row cap."""
        from .ingestion_status import public_jobs
        async with self.pool.acquire() as db, db.transaction(isolation='repeatable_read', readonly=True):
            collections = await db.fetch(self.access.permitted_sql + """,
                counts AS (
                  SELECT d.collection_id,count(*) AS total_count,
                    count(*) FILTER(WHERE d.status='processed') AS document_count,
                    count(*) FILTER(WHERE d.status='pending' AND NOT EXISTS(
                      SELECT 1 FROM jobs j WHERE j.collection_id=d.collection_id AND j.document_id=d.id
                        AND j.status='pending' AND j.wait_reason IS NOT NULL)) AS queued_count,
                    count(*) FILTER(WHERE d.status='pending' AND EXISTS(
                      SELECT 1 FROM jobs j WHERE j.collection_id=d.collection_id AND j.document_id=d.id
                        AND j.status='pending' AND j.wait_reason IS NOT NULL)) +
                    count(*) FILTER(WHERE EXISTS(SELECT 1 FROM jobs j WHERE j.collection_id=d.collection_id AND j.document_id=d.id AND j.status='cancelling')) AS waiting_count,
                    count(*) FILTER(WHERE d.status='cancelled' AND NOT EXISTS(SELECT 1 FROM jobs j WHERE j.collection_id=d.collection_id AND j.document_id=d.id AND j.status='cancelling')) AS cancelled_count,
                    count(*) FILTER(WHERE d.status='processing') AS running_count,
                    count(*) FILTER(WHERE d.status='failed') AS failed_count
                  FROM documents d JOIN permitted p ON p.id=d.collection_id AND p.can_read
                  WHERE d.status<>'deleted' GROUP BY d.collection_id
                )
                SELECT p.*,COALESCE(c.total_count,0) AS total_count,
                  COALESCE(c.document_count,0) AS document_count,
                  COALESCE(c.queued_count,0) AS queued_count,
                  COALESCE(c.waiting_count,0) AS waiting_count,
                  COALESCE(c.running_count,0) AS running_count,
                  COALESCE(c.failed_count,0) AS failed_count,
                  COALESCE(c.cancelled_count,0) AS cancelled_count,
                  COALESCE(c.queued_count+c.running_count+c.waiting_count,0) AS pending_count
                FROM permitted p LEFT JOIN counts c ON c.collection_id=p.id
                WHERE p.can_read ORDER BY p.kind,p.name,p.id
            """, user, DEFAULT_ORG)
            jobs = await db.fetch(self.access.permitted_sql + """,
                latest AS (
                  SELECT DISTINCT ON (j.collection_id,j.document_id)
                    j.id,j.collection_id,j.document_id,j.status,j.stage,j.error,j.updated_at,j.progress,
                    j.mode,j.phase,j.wait_reason,j.next_run_at,j.desired_mode,j.control_error,j.created_at,j.quick_after,
                    d.title,d.filename,d.folder,(j.user_id=$1) AS mine
                  FROM jobs j JOIN permitted p ON p.id=j.collection_id AND p.can_read
                    JOIN documents d ON d.collection_id=j.collection_id AND d.id=j.document_id
                  WHERE d.status<>'deleted'
                  ORDER BY j.collection_id,j.document_id,j.created_at DESC,j.id DESC
                )
                SELECT * FROM latest ORDER BY
                  CASE status WHEN 'cancelling' THEN 0 WHEN 'processing' THEN 0 WHEN 'pending' THEN 1 WHEN 'failed' THEN 2 ELSE 3 END,
                  updated_at DESC,id LIMIT 501
            """, user, DEFAULT_ORG)
            public = await public_jobs(db,jobs[:500])
        return {'collections': [serial(row) for row in collections],
                'jobs': public, 'truncated': len(jobs)>500}

    async def create_collection(self,user,name,kind,description=''):
        if not isinstance(name,str) or not isinstance(description,str) or not isinstance(kind,str):
            raise HTTPException(422,'Naam, beschrijving en soort moeten tekst zijn.')
        name=name.strip()
        if not 1<=len(name)<=160 or kind not in {'personal','organisation'}:
            raise HTTPException(422,'Geef een geldige collectienaam en soort.')
        if len(description)>1000: raise HTTPException(422,'De beschrijving is te lang.')
        identifier=uuid4()
        async with self.pool.acquire() as db, db.transaction():
            await db.execute('SELECT pg_advisory_xact_lock(71280333)')
            account=await self.access.account(user,db)
            if kind=='organisation' and account['role'] not in {'curator','admin'}:
                raise HTTPException(403,'Alleen kennisbeheerders en administrators maken organisatiecollecties.')
            if await db.fetchval('SELECT count(*) FROM collections WHERE owner_id=$1',user)>=50:
                raise HTTPException(422,'Je kunt maximaal 50 persoonlijke collecties maken.')
            await db.execute("INSERT INTO collections(id,name,description,kind,owner_id,organisation_id,manager_id,visibility) VALUES($1,$2,$3,$4,$5,$6,$7,'groups')",
                identifier,name,description,kind,user if kind=='personal' else None,
                DEFAULT_ORG if kind=='organisation' else None,user if kind=='organisation' else None)
            if kind=='organisation':
                await db.execute("INSERT INTO administration_events(organisation_id,actor,origin,action,target,after_state) VALUES($1,$2,'web','collection.create',$3,$4)",
                    DEFAULT_ORG,account['email'],str(identifier),{'name':name,'visibility':'groups'})
        return await self.collection(user,identifier)

    async def credential_status(self,user):
        from .provider_settings import status
        return await status(self,user)

    async def set_key(self,user,key):
        async with self.pool.acquire() as db,db.transaction():
            await db.execute('SELECT pg_advisory_xact_lock(71280334)')
            if key is None:
                await db.execute('DELETE FROM credentials WHERE user_id=$1',user)
            else:
                if not isinstance(key,str) or not 20<=len(key.strip())<=512 or any(ch.isspace() for ch in key.strip()): raise HTTPException(422,'Voer een geldige API-sleutel in.')
                key=key.strip()
                await db.execute('INSERT INTO credentials(user_id,ciphertext,suffix,updated_at) VALUES($1,$2,$3,now()) ON CONFLICT(user_id) DO UPDATE SET ciphertext=excluded.ciphertext,suffix=excluded.suffix,updated_at=now()',user,self.cipher.encrypt(key.encode()).decode(),key[-4:])
        return await self.credential_status(user)

    async def credential(self,user):
        row=await self.pool.fetchrow('SELECT ciphertext FROM credentials WHERE user_id=$1',user)
        if row: return self.cipher.decrypt(row['ciphertext'].encode()).decode(),'personal'
        if self.settings.shared_api_key: return self.settings.shared_api_key,'organisation'
        raise HTTPException(422,'Stel eerst je API-sleutel in bij Instellingen, of vraag de beheerder om een organisatiesleutel.')

    async def embedding_credential(self,user,chat_key):
        return (await self.provider_credentials(user))['embedding_key']

    async def provider_credentials(self,user):
        from .provider_settings import snapshot
        async with self.pool.acquire() as db,db.transaction():
            await db.execute('SELECT pg_advisory_xact_lock(71280334)')
            connection=await snapshot(self,db,user)
        if not connection['key']:
            raise HTTPException(422,'Stel eerst je API-sleutel in bij Instellingen.')
        if not connection['embedding_key']:
            raise HTTPException(422,'Stel een aparte API-sleutel voor het embeddingmodel in bij Instellingen.')
        return connection

    async def usage(self,user):
        rows=await self.pool.fetch("""SELECT stage,model,credential_source,execution_mode,count(*) AS calls,
          coalesce(sum(input_tokens),0)::bigint AS input_tokens,coalesce(sum(output_tokens),0)::bigint AS output_tokens,
          coalesce(sum(cached_tokens),0)::bigint AS cached_tokens,count(*) FILTER(WHERE status='unknown') AS unknown_calls
          FROM usage_events WHERE user_id=$1 AND created_at>=date_trunc('month',now() AT TIME ZONE 'Europe/Amsterdam') AT TIME ZONE 'Europe/Amsterdam'
          GROUP BY stage,model,credential_source,execution_mode ORDER BY stage,model,execution_mode""",user)
        return {'period':'Deze maand','timezone':'Europe/Amsterdam','rows':[serial(r) for r in rows]}

    async def record_usage(self,user,collection,operation,stage,model,source,usage,*,connection=None,event_id=None,execution_mode='quick'):
        await (connection or self.pool).execute('INSERT INTO usage_events(id,user_id,collection_id,operation_id,stage,model,credential_source,input_tokens,output_tokens,cached_tokens,status,execution_mode) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12) ON CONFLICT(id) DO NOTHING',event_id or uuid4(),user,uid(collection) if collection else None,uid(operation),stage,model,source,int((usage or {}).get('prompt_tokens',0)),int((usage or {}).get('completion_tokens',0)),int((usage or {}).get('cached_tokens',0)),'recorded' if usage is not None else 'unknown',execution_mode)

    async def document_rows(self,user,collection):
        await self.collection(user,collection)
        return [serial(r) for r in await self.pool.fetch("SELECT * FROM documents WHERE collection_id=$1 AND status<>'deleted' ORDER BY id",uid(collection))]

    async def check_selection(self,user,collection,selection):
        await self.collection(user,collection)
        if selection is None: return None
        if not isinstance(selection,list) or any(type(n) is not int for n in selection): raise HTTPException(422,'Ongeldige bronselectie.')
        valid=await self.pool.fetch("SELECT id FROM documents WHERE collection_id=$1 AND status='processed' AND id=ANY($2::integer[])",uid(collection),selection)
        if {r['id'] for r in valid}!=set(selection): raise HTTPException(422,'Een geselecteerde publicatie is niet beschikbaar in deze collectie.')
        return sorted(set(selection))

    async def chats(self,user):
        return await self.access.chats(user)

    async def chat(self,user,chat_id):
        row=await self.pool.fetchrow('SELECT * FROM chats WHERE id=$1 AND owner_id=$2',uid(chat_id),user)
        if not row: raise HTTPException(404,'Dit gesprek is niet beschikbaar.')
        await self.collection(user,row['collection_id'])
        return serial(row)

    async def create_chat(self,user,collection):
        await self.collection(user,collection)
        identifier=uuid4()
        await self.pool.execute('INSERT INTO chats(id,owner_id,collection_id) VALUES($1,$2,$3)',identifier,user,uid(collection))
        return await self.chat(user,identifier)

    async def update_chat(self,user,chat_id,revision,fields):
        current=await self.chat(user,chat_id)
        if type(revision) is not int: raise HTTPException(422,'Een gespreksversie is vereist.')
        title=str(fields.get('title',current['title'])).strip()[:160] or 'Nieuw gesprek'
        selected=await self.check_selection(user,current['collection_id'],fields.get('document_ids',current['document_ids']))
        messages=fields.get('messages',current['messages'])
        if not isinstance(messages,list) or len(messages)>500 or len(json.dumps(messages))>2000000: raise HTTPException(422,'Dit gesprek is te groot.')
        for m in messages:
            if not isinstance(m,dict) or m.get('role') not in {'user','assistant'} or not isinstance(m.get('content'),str): raise HTTPException(422,'Ongeldig gespreksbericht.')
        row=await self.pool.fetchrow('UPDATE chats SET title=$1,document_ids=$2,messages=$3,revision=revision+1,updated_at=now() WHERE id=$4 AND owner_id=$5 AND revision=$6 RETURNING id',title,selected,messages,uid(chat_id),user,revision)
        if not row: raise HTTPException(409,'Dit gesprek is in een ander venster gewijzigd. Laad de opgeslagen versie opnieuw.')
        return await self.chat(user,chat_id)

    @asynccontextmanager
    async def query_slot(self,user):
        identifier=uuid4()
        async with self.pool.acquire() as c,c.transaction():
            await c.execute('SELECT pg_advisory_xact_lock(71280331)')
            await c.execute('DELETE FROM query_leases WHERE expires_at<now()')
            total=await c.fetchval('SELECT count(*) FROM query_leases')
            own=await c.fetchval('SELECT count(*) FROM query_leases WHERE user_id=$1',user)
            if total>=self.settings.max_concurrent or own>=self.settings.per_user_concurrent:
                raise HTTPException(429,'Er zijn te veel vragen tegelijk. Probeer het over enkele seconden opnieuw.',headers={'Retry-After':'10'})
            await c.execute("INSERT INTO query_leases VALUES($1,$2,now()+interval '90 seconds')",identifier,user)
        async def renew():
            while True:
                await asyncio.sleep(20)
                await self.pool.execute("UPDATE query_leases SET expires_at=now()+interval '90 seconds' WHERE id=$1",identifier)
        task=asyncio.create_task(renew())
        try: yield
        finally:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
            await asyncio.shield(self.pool.execute('DELETE FROM query_leases WHERE id=$1',identifier))
