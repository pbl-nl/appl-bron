"""One authorization policy for collections, documents, chat and graph views.

Authentication supplies a verified identity. Organisation permissions are keyed
by that verified email so administrators can provision access before first login.
Personal data remains bound to the immutable identity ID, not to an email entry.
"""
from fastapi import HTTPException
from .config import DEFAULT_ORG


class AccessControl:
    def __init__(self, store):
        self.store = store

    async def account(self, user, connection=None):
        db = connection or self.store.pool
        row = await db.fetchrow("""
            SELECT a.*,u.id AS user_id FROM users u
            JOIN organisation_accounts a ON a.email=lower(u.email)
              AND a.organisation_id=$2
            WHERE u.id=$1 AND a.active
        """, user, DEFAULT_ORG)
        if not row:
            raise HTTPException(403, 'Je account heeft geen actieve toegang tot BRON. Neem contact op met een administrator.')
        return row

    async def admin(self, user, connection=None):
        account = await self.account(user, connection)
        if account['role'] != 'admin':
            raise HTTPException(403, 'Alleen administrators kunnen het beheer openen.')
        return account

    # $1 is always an authenticated user ID; $2 is the organisation ID.
    # Explicit edit grants also imply read access. Admins have no special access
    # to personal collections: only their owner can see those collections.
    permitted_sql = """
      WITH account AS (
        SELECT a.* FROM users u JOIN organisation_accounts a
          ON a.email=lower(u.email) AND a.organisation_id=$2
        WHERE u.id=$1 AND a.active
      ), permitted AS (
        SELECT c.*,
          (c.kind='personal' AND c.owner_id=$1) OR
          (c.kind='organisation' AND c.organisation_id=a.organisation_id AND (
            a.role='admin' OR (a.role='curator' AND c.manager_id=$1)
            OR c.visibility='organisation' OR EXISTS (
              SELECT 1 FROM collection_grants cg
              JOIN access_groups g ON g.id=cg.group_id AND g.active
              JOIN group_members gm ON gm.group_id=g.id AND gm.email=a.email
              WHERE cg.collection_id=c.id AND g.organisation_id=a.organisation_id
            ))) AS can_read,
          (c.kind='personal' AND c.owner_id=$1) OR
          (c.kind='organisation' AND c.organisation_id=a.organisation_id AND (
            a.role='admin' OR (a.role='curator' AND c.manager_id=$1)
            OR EXISTS (
              SELECT 1 FROM collection_grants cg
              JOIN access_groups g ON g.id=cg.group_id AND g.active
              JOIN group_members gm ON gm.group_id=g.id AND gm.email=a.email
              WHERE cg.collection_id=c.id AND cg.permission='edit'
                AND g.organisation_id=a.organisation_id
            ))) AS can_write
        FROM collections c CROSS JOIN account a
      )
    """

    async def collection(self, user, collection_id, write=False, connection=None):
        from .store import uid, serial
        db = connection or self.store.pool
        row = await db.fetchrow(self.permitted_sql +
            'SELECT * FROM permitted WHERE can_read AND id=$3', user, DEFAULT_ORG, uid(collection_id))
        if not row or (write and not row['can_write']):
            raise HTTPException(404, 'Deze collectie is niet beschikbaar.')
        return serial(row)

    async def collections(self, user):
        from .store import serial
        rows = await self.store.pool.fetch(self.permitted_sql + """
            SELECT c.*,
              (SELECT count(*) FROM documents d WHERE d.collection_id=c.id AND d.status='processed') AS document_count,
              (SELECT count(*) FROM documents d WHERE d.collection_id=c.id AND d.status IN ('pending','processing')) AS pending_count
            FROM permitted c WHERE can_read ORDER BY kind,name
        """, user, DEFAULT_ORG)
        return [serial(row) for row in rows]

    async def chats(self, user):
        from .store import serial
        rows = await self.store.pool.fetch(self.permitted_sql + """
            SELECT ch.id,ch.collection_id,ch.title,ch.revision,ch.created_at,ch.updated_at,
              jsonb_array_length(ch.messages) AS message_count
            FROM chats ch JOIN permitted p ON p.id=ch.collection_id AND p.can_read
            WHERE ch.owner_id=$1 ORDER BY ch.updated_at DESC LIMIT 200
        """, user, DEFAULT_ORG)
        return [serial(row) for row in rows]
