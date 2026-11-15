"""Audited organisation administration, shared by the dashboard and host CLI."""
from uuid import uuid4
from typing import Literal
from contextlib import asynccontextmanager
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from fastapi import HTTPException
from .config import DEFAULT_ORG
from .store import uid, serial
from .email_domains import allowed_email


class Command(BaseModel):
    model_config = ConfigDict(extra='forbid')


class AccountChange(Command):
    email: str = Field(max_length=254)
    role: Literal['member', 'curator', 'admin'] = 'member'
    active: StrictBool = True
    revision: StrictInt = Field(default=0, ge=0)


class GroupChange(Command):
    name: str = Field(min_length=1, max_length=120)
    emails: list[str] = Field(default_factory=list, max_length=1000)
    active: StrictBool = True
    revision: StrictInt = Field(default=0, ge=0)


class Grant(Command):
    group_id: str
    permission: Literal['read', 'edit']


class CollectionChange(Command):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default='', max_length=1000)
    visibility: Literal['organisation', 'groups']
    grants: list[Grant] = Field(default_factory=list, max_length=1000)
    revision: StrictInt = Field(ge=1)


class Administration:
    def __init__(self, store, user):
        self.store, self.user = store, user
        self.operator = None

    @classmethod
    def for_cli(cls, store, operator):
        # Only the server-side CLI constructs this authority. HTTP inputs never
        # select an actor, transport, user ID, or bypass flag.
        instance = cls(store, None)
        instance.operator = 'serveroperator:' + operator[:120]
        return instance

    def email(self, value):
        normalized = allowed_email(value, self.store.settings.allowed_domains)
        if normalized is None:
            raise HTTPException(422, 'Gebruik een geldig e-mailadres van ' + ', '.join(self.store.settings.allowed_domains) + '.')
        return normalized

    async def authorize(self, db):
        if self.operator:
            return self.operator
        return (await self.store.access.admin(self.user, db))['email']

    @asynccontextmanager
    async def transaction(self):
        async with self.store.pool.acquire() as db, db.transaction():
            # Serializes last-admin checks and writes across web and CLI.
            await db.execute('SELECT pg_advisory_xact_lock(71280333)')
            actor = await self.authorize(db)
            yield db, actor

    async def audit(self, db, actor, action, target, before, after):
        await db.execute("""
            INSERT INTO administration_events(organisation_id,actor,origin,action,target,before_state,after_state)
            VALUES($1,$2,$3,$4,$5,$6,$7)
        """, DEFAULT_ORG, actor, 'cli' if self.operator else 'web', action, str(target), before, after)

    async def state(self):
        async with self.store.pool.acquire() as db, db.transaction(isolation='repeatable_read', readonly=True):
            await self.authorize(db)
            accounts = [serial(r) for r in await db.fetch("""
                SELECT a.email,a.role,a.active,a.revision,a.created_at,a.updated_at,
                  EXISTS(SELECT 1 FROM users u WHERE lower(u.email)=a.email) AS has_signed_in
                FROM organisation_accounts a WHERE a.organisation_id=$1 ORDER BY a.email
            """, DEFAULT_ORG)]
            groups = [serial(r) for r in await db.fetch("""
                SELECT g.id,g.name,g.active,g.revision,
                  ARRAY(SELECT email FROM group_members m WHERE m.group_id=g.id ORDER BY email) AS emails
                FROM access_groups g WHERE organisation_id=$1 ORDER BY name
            """, DEFAULT_ORG)]
            collections = [serial(r) for r in await db.fetch("""
                SELECT c.id,c.name,c.description,c.visibility,c.access_revision AS revision,
                  u.email AS manager_email,
                  (SELECT count(*) FROM documents d WHERE d.collection_id=c.id AND d.status='processed') AS document_count,
                  COALESCE((SELECT jsonb_agg(jsonb_build_object('group_id',cg.group_id,'permission',cg.permission)
                    ORDER BY cg.group_id) FROM collection_grants cg WHERE cg.collection_id=c.id),'[]'::jsonb) AS grants
                FROM collections c LEFT JOIN users u ON u.id=c.manager_id
                WHERE c.kind='organisation' AND c.organisation_id=$1 ORDER BY c.name
            """, DEFAULT_ORG)]
            events = [serial(r) for r in await db.fetch("""
                SELECT id,actor,origin,action,target,before_state,after_state,created_at
                FROM administration_events WHERE organisation_id=$1 ORDER BY id DESC LIMIT 100
            """, DEFAULT_ORG)]
        return {'accounts': accounts, 'groups': groups, 'collections': collections, 'events': events}

    async def account(self, change: AccountChange):
        email = self.email(change.email)
        async with self.transaction() as (db, actor):
            row = await db.fetchrow('SELECT email,role,active,revision FROM organisation_accounts WHERE organisation_id=$1 AND email=$2 FOR UPDATE', DEFAULT_ORG, email)
            if (row['revision'] if row else 0) != change.revision:
                raise HTTPException(409, 'Deze gebruiker is intussen gewijzigd. Vernieuw het overzicht.')
            if row and row['role'] == 'admin' and row['active'] and (change.role != 'admin' or not change.active):
                remaining = await db.fetchval("SELECT count(*) FROM organisation_accounts WHERE organisation_id=$1 AND role='admin' AND active AND email<>$2", DEFAULT_ORG, email)
                if not remaining:
                    raise HTTPException(409, 'Er moet minimaal één actieve administrator overblijven.')
            updated = await db.fetchrow("""
                INSERT INTO organisation_accounts(organisation_id,email,role,active) VALUES($1,$2,$3,$4)
                ON CONFLICT(organisation_id,email) DO UPDATE SET role=excluded.role,active=excluded.active,
                  revision=organisation_accounts.revision+1,updated_at=now()
                RETURNING email,role,active,revision
            """, DEFAULT_ORG, email, change.role, change.active)
            await self.audit(db, actor, 'account.update' if row else 'account.create', email, serial(row), serial(updated))
        return serial(updated)

    async def group(self, change: GroupChange, identifier=None):
        creating = identifier is None
        name = change.name.strip()
        if not name:
            raise HTTPException(422, 'Geef de groep een naam.')
        emails = sorted({self.email(email) for email in change.emails})
        identifier = uid(identifier) if identifier else uuid4()
        async with self.transaction() as (db, actor):
            row = await db.fetchrow('SELECT id,name,active,revision FROM access_groups WHERE id=$1 AND organisation_id=$2 FOR UPDATE', identifier, DEFAULT_ORG)
            if not creating and not row:
                raise HTTPException(404, 'Deze groep is niet beschikbaar.')
            if (row['revision'] if row else 0) != change.revision:
                raise HTTPException(409, 'Deze groep is intussen gewijzigd. Vernieuw het overzicht.')
            if not row and change.revision:
                raise HTTPException(404, 'Deze groep is niet beschikbaar.')
            if await db.fetchval('SELECT EXISTS(SELECT 1 FROM access_groups WHERE organisation_id=$1 AND lower(name)=lower($2) AND id<>$3)', DEFAULT_ORG, name, identifier):
                raise HTTPException(422, 'Er bestaat al een groep met deze naam.')
            known = await db.fetch('SELECT email FROM organisation_accounts WHERE organisation_id=$1 AND email=ANY($2::text[])', DEFAULT_ORG, emails)
            if len(known) != len(emails):
                raise HTTPException(422, 'Voeg de geselecteerde gebruikers eerst toe bij Gebruikers.')
            before = serial(row)
            if before:
                before['emails'] = [r['email'] for r in await db.fetch('SELECT email FROM group_members WHERE group_id=$1 ORDER BY email', identifier)]
            updated = await db.fetchrow("""
                INSERT INTO access_groups(id,organisation_id,name,active) VALUES($1,$2,$3,$4)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,active=excluded.active,revision=access_groups.revision+1
                RETURNING id,name,active,revision
            """, identifier, DEFAULT_ORG, name, change.active)
            await db.execute('DELETE FROM group_members WHERE group_id=$1', identifier)
            if emails:
                await db.executemany('INSERT INTO group_members VALUES($1,$2,$3)', [(DEFAULT_ORG, identifier, email) for email in emails])
            after = {**serial(updated), 'emails': emails}
            await self.audit(db, actor, 'group.update' if row else 'group.create', identifier, before, after)
        return after

    async def collection(self, identifier, change: CollectionChange):
        identifier = uid(identifier)
        name = change.name.strip()
        if not name:
            raise HTTPException(422, 'Geef de collectie een naam.')
        grants = {uid(g.group_id): g.permission for g in change.grants}
        if len(grants) != len(change.grants):
            raise HTTPException(422, 'Een groep mag maar één keer voorkomen.')
        async with self.transaction() as (db, actor):
            row = await db.fetchrow("SELECT id,name,description,visibility,access_revision AS revision FROM collections WHERE id=$1 AND organisation_id=$2 AND kind='organisation' FOR UPDATE", identifier, DEFAULT_ORG)
            if not row:
                raise HTTPException(404, 'Deze organisatiecollectie is niet beschikbaar.')
            if row['revision'] != change.revision:
                raise HTTPException(409, 'Deze collectierechten zijn intussen gewijzigd. Vernieuw het overzicht.')
            known = await db.fetch('SELECT id FROM access_groups WHERE organisation_id=$1 AND id=ANY($2::uuid[])', DEFAULT_ORG, list(grants))
            if len(known) != len(grants):
                raise HTTPException(422, 'Een geselecteerde groep hoort niet bij deze organisatie.')
            before = serial(row)
            before['grants'] = [serial(r) for r in await db.fetch('SELECT group_id,permission FROM collection_grants WHERE collection_id=$1 ORDER BY group_id', identifier)]
            await db.execute('DELETE FROM collection_grants WHERE collection_id=$1', identifier)
            if grants:
                await db.executemany('INSERT INTO collection_grants VALUES($1,$2,$3)', [(identifier, group, permission) for group, permission in grants.items()])
            updated = await db.fetchrow("""
                UPDATE collections SET name=$2,description=$3,visibility=$4,
                  revision=revision+1,access_revision=access_revision+1
                WHERE id=$1 RETURNING id,name,description,visibility,access_revision AS revision
            """, identifier, name, change.description, change.visibility)
            after = {**serial(updated), 'grants': [{'group_id': str(g), 'permission': p} for g, p in sorted(grants.items())]}
            await self.audit(db, actor, 'collection.access', identifier, before, after)
        return after
