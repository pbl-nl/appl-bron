"""Copy one indexed BRON organisation collection without API calls or user data.

Dry-run is the default. Example:
  python scripts/copy_collection.py --source-env .env.local --target-env .env.starter
Add --apply only after reviewing the preflight summary. The target collection must
already exist and be empty. Private receipts and COPY files stay beside target data.
"""
import argparse
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sys
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import asyncpg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COLLECTION = UUID('9db687fc-320a-4e75-95d9-b7a5fe8c09e0')
FILE_TREES = ('publicaties', 'evidence_store', 'media_store', 'previews')
COLUMNS = {
    'documents': ('collection_id','id','title','filename','folder','sha256','storage_path','status','uploaded_by','metadata','created_at'),
    'chunks': ('collection_id','id','document_id','payload'),
    'vectors': ('collection_id','namespace','id','source_document','payload','embedding'),
    'graph_records': ('collection_id','source_document','kind','id','payload'),
    'media': ('collection_id','id','document_id','payload'),
}
ORDER = {'documents':'id','chunks':'id','vectors':'namespace,id,source_document','graph_records':'source_document,kind,id','media':'id'}
PRESERVED_TABLES = ('users','credentials','provider_configuration','organisation_accounts','collection_grants','access_groups','group_members','chats')


class CopyError(Exception):
    """A safe, actionable validation failure; never contains connection secrets."""


@dataclass
class Endpoint:
    env_file: Path
    data_dir: Path
    values: dict

    @property
    def database_url(self):
        return self.values['BRON_DATABASE_URL']


def load_endpoint(path):
    path = Path(path).resolve()
    values = dict(dotenv_values(path))
    if not values.get('BRON_DATABASE_URL'):
        raise CopyError('An environment file is missing BRON_DATABASE_URL.')
    data = Path(values.get('BRON_DATA_DIR') or ROOT / 'var')
    if not data.is_absolute():
        data = ROOT / data
    return Endpoint(path, data.resolve(), values)


def safe_relative(value):
    if not isinstance(value, str):
        raise CopyError('A source file path is not text.')
    path = PurePosixPath(value.replace('\\', '/'))
    if not value or path.is_absolute() or ':' in value or any(part in ('', '.', '..') for part in value.replace('\\','/').split('/')):
        raise CopyError('A source file path escapes its collection.')
    return path


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def file_manifest(root):
    root = Path(root)
    if root.is_symlink() or root.is_junction():
        raise CopyError('Source links/junctions are not supported.')
    root = root.resolve()
    manifest = {}
    def visit(folder):
        if folder.is_symlink() or folder.is_junction() or not folder.resolve().is_relative_to(root):
            raise CopyError('Source links/junctions are not supported.')
        for item in sorted(folder.iterdir()):
            if item.is_symlink() or item.is_junction() or not item.resolve().is_relative_to(root):
                raise CopyError('Source links/junctions are not supported.')
            if item.is_dir():
                visit(item)
            elif item.is_file():
                manifest[item.relative_to(root).as_posix()] = sha256(item)
            else:
                raise CopyError('A source entry is not an ordinary file.')
    for name in FILE_TREES:
        folder = root / name
        if folder.exists():
            visit(folder)
    return manifest


def decoded(value):
    return json.loads(value) if isinstance(value, str) else value


def verify_files(documents, media, manifest):
    for document in documents:
        relative = safe_relative(document['storage_path']).as_posix()
        if not relative.startswith('publicaties/') or not relative.lower().endswith('.pdf'):
            raise CopyError('This copier accepts the original PDF collection only; unexpected document storage path.')
        if manifest.get(relative) != document['sha256']:
            raise CopyError('A source PDF is missing or does not match its recorded SHA-256.')
    for row in media:
        payload = decoded(row['payload'])
        for fragment in payload.get('fragments', []):
            if fragment.get('image'):
                relative = safe_relative(fragment['image']).as_posix()
                if not relative.startswith('media_store/pages/') or manifest.get(relative) != fragment.get('image_sha256'):
                    raise CopyError('A referenced media image is missing or has a different SHA-256.')


def ensure_empty_directory(path):
    path = Path(path)
    if path.is_symlink() or path.is_junction():
        raise CopyError('The target collection directory must not be a link or junction.')
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise CopyError('The target collection directory is not empty; existing files will not be overwritten.')


def copy_files(source, staging, manifest):
    staging.mkdir(exist_ok=False)
    for relative, expected in manifest.items():
        target = staging.joinpath(*safe_relative(relative).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source.joinpath(*safe_relative(relative).parts), target)
        if sha256(target) != expected:
            raise CopyError('A copied source file failed its SHA-256 check.')


def binary_query(table):
    return f"SELECT {','.join(COLUMNS[table])} FROM {table} WHERE collection_id=$1 ORDER BY {ORDER[table]}"


async def table_counts(connection, collection):
    counts = {table: await connection.fetchval(f'SELECT count(*) FROM {table} WHERE collection_id=$1', collection)
              for table in (*COLUMNS, 'jobs', 'chats')}
    # Query leases are user-scoped, not collection-scoped. Require the target
    # instance to be idle instead of assuming a nonexistent collection column.
    counts['query_leases'] = await connection.fetchval('SELECT count(*) FROM query_leases WHERE expires_at>now()')
    return counts


async def embedding_space(connection, endpoint):
    values = endpoint.values
    base = values.get('BRON_EMBEDDING_API_BASE') or values.get('BRON_API_BASE') or 'https://api.openai.com/v1'
    model = values.get('BRON_EMBEDDING_MODEL') or 'text-embedding-3-small'
    if await connection.fetchval("SELECT to_regclass('public.provider_configuration')"):
        stored = await connection.fetchval('SELECT configuration FROM provider_configuration WHERE id=1')
        if stored:
            config = decoded(stored)
            base = config.get('embedding_api_base', base)
            model = config.get('embedding_model', model)
    return base.rstrip('/'), model


async def preserved_digest(connection, collection):
    digest = hashlib.sha256()
    for table in PRESERVED_TABLES:
        if await connection.fetchval('SELECT to_regclass($1)', 'public.' + table):
            rows = await connection.fetch(f'SELECT to_jsonb(t)::text payload FROM {table} t ORDER BY to_jsonb(t)::text')
            digest.update(table.encode())
            for row in rows:
                digest.update(row['payload'].encode())
    for row in await connection.fetch('SELECT to_jsonb(c)::text payload FROM collections c WHERE id<>$1 ORDER BY id', collection):
        digest.update(row['payload'].encode())
    return digest.hexdigest()


async def preflight(source_db, target_db, source, target, collection, expected_documents):
    source_identity = await source_db.fetchrow('SELECT current_database() db,inet_server_addr() host,inet_server_port() port')
    target_identity = await target_db.fetchrow('SELECT current_database() db,inet_server_addr() host,inet_server_port() port')
    if source_identity == target_identity:
        raise CopyError('Source and target must be different databases.')
    source_root = source.data_dir / 'collections' / str(collection)
    target_root = target.data_dir / 'collections' / str(collection)
    if source_root.resolve() == target_root.resolve() or target_root.resolve().is_relative_to(source_root.resolve()):
        raise CopyError('Source and target collection directories overlap.')
    ensure_empty_directory(target_root)
    source_row = await source_db.fetchrow('SELECT * FROM collections WHERE id=$1', collection)
    target_row = await target_db.fetchrow('SELECT * FROM collections WHERE id=$1', collection)
    if not source_row or not target_row:
        raise CopyError('The source collection and an empty target placeholder must already exist.')
    if (source_row['kind'] != 'organisation' or target_row['kind'] != 'organisation'
            or source_row['organisation_id'] != target_row['organisation_id']
            or source_row['visibility'] != target_row['visibility']):
        raise CopyError('Organisation identity/visibility differ; permissions will not be silently changed.')
    source_counts = await table_counts(source_db, collection)
    target_counts = await table_counts(target_db, collection)
    if any(target_counts.values()):
        raise CopyError('The target collection must have no documents, index rows, jobs, chats or active queries.')
    if source_counts['documents'] != expected_documents:
        raise CopyError('The source document count does not match the expected reviewed collection.')
    documents = await source_db.fetch('SELECT * FROM documents WHERE collection_id=$1 ORDER BY id', collection)
    if any(row['status'] != 'processed' for row in documents):
        raise CopyError('Every source document must be completely processed.')
    if await source_db.fetchval("SELECT count(*) FROM jobs WHERE collection_id=$1 AND status IN ('pending','processing')", collection):
        raise CopyError('Source document processing is still active.')
    if any(row['uploaded_by'] is not None for row in documents):
        raise CopyError('This original-corpus copy does not transfer uploader accounts.')
    space = await embedding_space(source_db, source)
    if space != await embedding_space(target_db, target):
        raise CopyError('Source and target embedding API/model differ. No vectors or provider settings were changed.')
    dimensions = await source_db.fetchrow('SELECT min(array_length(embedding,1)) minimum,max(array_length(embedding,1)) maximum FROM vectors WHERE collection_id=$1', collection)
    if dimensions['minimum'] != 1536 or dimensions['maximum'] != 1536:
        raise CopyError('Source vectors must have exactly 1536 dimensions.')
    if await source_db.fetchval('SELECT count(*) FROM chunks WHERE collection_id=$1', collection) == 0:
        raise CopyError('The source text index is empty.')
    media = await source_db.fetch('SELECT payload FROM media WHERE collection_id=$1', collection)
    manifest = await asyncio.to_thread(file_manifest, source_root)
    verify_files(documents, media, manifest)
    return {
        'collection': str(collection), 'source_database': source_identity['db'], 'target_database': target_identity['db'],
        'source_counts': source_counts, 'target_counts_before': target_counts,
        'source_collection': dict(source_row), 'target_collection_before': dict(target_row),
        'embedding_api_base': space[0], 'embedding_model': space[1], 'embedding_dimensions': 1536,
        'files': manifest, 'file_bytes': sum((source_root / relative).stat().st_size for relative in manifest),
        'target_config_sha256': sha256(target.env_file),
    }


async def binary_digest(connection, table, collection):
    digest = hashlib.sha256()
    async def consume(block):
        digest.update(block)
    await connection.copy_from_query(binary_query(table), collection, output=consume, format='binary')
    return digest.hexdigest()


def private_json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, default=str, ensure_ascii=False), encoding='utf-8')
    temporary.replace(path)


async def transfer(source, target, collection=DEFAULT_COLLECTION, expected_documents=10, apply=False):
    source_db = await asyncpg.connect(source.database_url, timeout=10, command_timeout=180)
    target_db = None
    staging = None
    published = False
    committed = False
    receipt_path = None
    try:
        target_db = await asyncpg.connect(target.database_url, timeout=10, command_timeout=180)
        async with source_db.transaction(isolation='repeatable_read', readonly=True):
            if not apply:
                async with target_db.transaction(readonly=True):
                    plan = await preflight(source_db, target_db, source, target, collection, expected_documents)
                return {'mode':'dry-run', **summary(plan)}
            async with target_db.transaction():
                await target_db.execute('SELECT pg_advisory_xact_lock(71280334)')
                await target_db.fetchrow('SELECT id FROM collections WHERE id=$1 FOR UPDATE', collection)
                plan = await preflight(source_db, target_db, source, target, collection, expected_documents)
                preserved = await preserved_digest(target_db, collection)
                source_root = source.data_dir / 'collections' / str(collection)
                target_root = target.data_dir / 'collections' / str(collection)
                parent = target_root.parent
                parent.mkdir(parents=True, exist_ok=True)
                transfer_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8]
                receipt_dir = target.data_dir.parent / 'collection-transfers' / transfer_id
                receipt_dir.mkdir(parents=True, exist_ok=False)
                receipt_path = receipt_dir / 'receipt.json'
                plan.update({'state':'prepared','transfer_id':transfer_id,'preserved_state_sha256':preserved,'binary_sha256':{}})
                private_json(receipt_dir / 'target-collection-before.json', plan['target_collection_before'])
                private_json(receipt_path, plan)
                staging = parent / ('.copy-' + transfer_id)
                await asyncio.to_thread(copy_files, source_root, staging, plan['files'])
                for table in COLUMNS:
                    binary = receipt_dir / (table + '.copy')
                    await source_db.copy_from_query(binary_query(table), collection, output=binary, format='binary')
                    expected_hash = await asyncio.to_thread(sha256, binary)
                    await target_db.copy_to_table(table, source=binary, columns=COLUMNS[table], format='binary')
                    if await binary_digest(target_db, table, collection) != expected_hash:
                        raise CopyError('Copied database rows differ from the source snapshot.')
                    plan['binary_sha256'][table] = expected_hash
                after = await table_counts(target_db, collection)
                if any(after[table] != plan['source_counts'][table] for table in COLUMNS):
                    raise CopyError('Copied row counts differ from the source snapshot.')
                if after['jobs'] or after['chats'] or after['query_leases']:
                    raise CopyError('Unexpected target jobs, chats or active queries appeared.')
                if await preserved_digest(target_db, collection) != preserved or sha256(target.env_file) != plan['target_config_sha256']:
                    raise CopyError('Target configuration or unrelated user data changed during the copy.')
                ensure_empty_directory(target_root)
                had_empty_directory = target_root.exists()
                if had_empty_directory:
                    target_root.rmdir()  # Verified empty; never recursively delete a user directory.
                staging.rename(target_root)
                published = True
                await target_db.execute('UPDATE collections SET name=$2,description=$3,revision=revision+1 WHERE id=$1', collection, plan['source_collection']['name'], plan['source_collection']['description'])
                plan.update({'state':'verified','target_counts_after':after,'copied_at':datetime.now(timezone.utc).isoformat()})
                private_json(receipt_path, plan)
            committed = True
            plan['state'] = 'complete'
            private_json(receipt_path, plan)
            return {'mode':'copied', **summary(plan), 'receipt':str(receipt_path)}
    except Exception:
        if published and not committed:
            # Retain this attempt's files for inspection, outside the visible collection.
            target_root.rename(staging)
            if had_empty_directory:
                target_root.mkdir()
        if receipt_path:
            plan['state'] = 'complete' if committed else 'failed-rolled-back'
            private_json(receipt_path, plan)
        raise
    finally:
        if target_db:
            await target_db.close()
        await source_db.close()


def summary(plan):
    return {key:plan[key] for key in ('collection','source_database','target_database','source_counts','target_counts_before','embedding_api_base','embedding_model','embedding_dimensions','file_bytes')} | {'source_files':len(plan['files'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-env', required=True, type=Path)
    parser.add_argument('--target-env', required=True, type=Path)
    parser.add_argument('--collection', type=UUID, default=DEFAULT_COLLECTION)
    parser.add_argument('--expected-documents', type=int, default=10)
    parser.add_argument('--apply', action='store_true', help='Perform the reviewed copy; otherwise only preflight checks run.')
    args = parser.parse_args()
    try:
        if args.expected_documents < 1:
            raise CopyError('Expected document count must be positive.')
        result = asyncio.run(transfer(load_endpoint(args.source_env), load_endpoint(args.target_env), args.collection, args.expected_documents, args.apply))
        print(json.dumps(result, indent=2))
        return 0
    except CopyError as error:
        print(str(error), file=sys.stderr)
    except Exception as error:
        print(f'Collection copy stopped ({type(error).__name__}); no credentials are shown. Inspect the private receipt if one was created.', file=sys.stderr)
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
