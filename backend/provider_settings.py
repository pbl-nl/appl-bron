"""Validated, local-instance provider setup; secrets stay in encrypted credentials."""
import asyncio
import math
from urllib.parse import urlsplit

from fastapi import HTTPException
from openai import AsyncOpenAI

OPENAI_BASE = 'https://api.openai.com/v1'
EMBEDDING_DIMENSIONS = 1536


def endpoint(value):
    if not isinstance(value, str) or len(value) > 1000:
        raise HTTPException(422, 'Vul een geldige API-basis-URL in.')
    value = value.strip().rstrip('/')
    parts = urlsplit(value)
    if (parts.scheme not in {'https', 'http'} or not parts.hostname or parts.username
            or parts.password or parts.query or parts.fragment
            or (parts.scheme == 'http' and parts.hostname not in {'localhost', '127.0.0.1', '::1'})):
        raise HTTPException(422, 'Gebruik HTTPS, of HTTP voor een API op localhost. Zet geen sleutel in de URL.')
    return value


def model_name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 160 or any(c.isspace() for c in value.strip()):
        raise HTTPException(422, 'Vul de exacte modelnaam van je provider in.')
    return value.strip()


def api_key(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 4096 or any(c.isspace() for c in value.strip()):
        raise HTTPException(422, 'Vul een API-sleutel in zonder spaties.')
    return value.strip()


def configuration(body):
    provider = body.get('provider', 'openai')
    if provider not in {'openai', 'openai-compatible'}:
        raise HTTPException(422, 'Kies OpenAI of een OpenAI-compatibele API.')
    base = OPENAI_BASE if provider == 'openai' else endpoint(body.get('api_base'))
    return {
        'provider': provider,
        'api_base': base,
        'model': model_name(body.get('model')),
        'embedding_api_base': endpoint(body.get('embedding_api_base', base)),
        'embedding_model': model_name(body.get('embedding_model', 'text-embedding-3-small')),
    }


def current(settings):
    return {
        'provider': 'openai' if settings.api_base.rstrip('/') == OPENAI_BASE else 'openai-compatible',
        'api_base': settings.api_base.rstrip('/'),
        'model': settings.model,
        'embedding_api_base': settings.embedding_api_base.rstrip('/'),
        'embedding_model': settings.embedding_model,
    }


def generation_options(config, options):
    """Send reasoning-only parameters only to the OpenAI reasoning-model API."""
    options = dict(options)
    reasoning = config['api_base'].rstrip('/') == OPENAI_BASE and config['model'].startswith(('gpt-5', 'gpt-6', 'o1', 'o3', 'o4'))
    if reasoning:
        options.setdefault('reasoning_effort', 'low')
        if options['reasoning_effort'] != 'none':
            options.pop('temperature', None)
            options.pop('top_p', None)
        options.setdefault('max_completion_tokens', 16384)
    else:
        options.pop('reasoning_effort', None)
        options['max_tokens'] = options.pop('max_completion_tokens', 16384)
    return options


async def probe(config, key, embedding_key):
    """Two small, explicitly requested billable calls, bounded by a total deadline."""
    async def run():
        async with AsyncOpenAI(api_key=key, base_url=config['api_base'], timeout=20, max_retries=0) as client:
            result = await client.chat.completions.create(
                model=config['model'], messages=[{'role': 'user', 'content': 'Reply with OK.'}],
                **generation_options(config, {'max_completion_tokens': 256}))
            if not result.choices or not isinstance(result.choices[0].message.content, str) or not result.choices[0].message.content.strip():
                raise ValueError('empty completion')
        async with AsyncOpenAI(api_key=embedding_key, base_url=config['embedding_api_base'], timeout=20, max_retries=0) as client:
            result = await client.embeddings.create(model=config['embedding_model'], input=['BRON verbindingstest'], dimensions=EMBEDDING_DIMENSIONS)
            vector = result.data[0].embedding if result.data else []
            if len(vector) != EMBEDDING_DIMENSIONS or not all(math.isfinite(v) for v in vector):
                raise ValueError('embedding dimensions')
    try:
        await asyncio.wait_for(run(), timeout=45)
    except Exception as error:
        # Provider errors can include URLs, request fragments and credentials.
        # Never pass their message through to a browser or log.
        status = getattr(error, 'status_code', None)
        detail = ('De API-sleutel is geweigerd. Controleer sleutel en toegangsrechten.' if status in {401, 403}
                  else 'De provider heeft geen capaciteit of tegoed beschikbaar.' if status == 429
                  else 'Verbindingstest mislukt. Controleer beide API-URLs, sleutels en modelnamen. Het embeddingmodel moet 1536 dimensies ondersteunen.')
        raise HTTPException(422, detail) from None


async def status(store, user):
    async with store.pool.acquire() as db, db.transaction():
        await db.execute('SELECT pg_advisory_xact_lock(71280334)')
        connection = await snapshot(store, db, user)
        row = await db.fetchrow('SELECT suffix,embedding_ciphertext,embedding_suffix,embedding_use_chat_key FROM credentials WHERE user_id=$1', user)
    config = connection['config']
    chat_available = bool(connection['key'])
    separate = bool(row and row['embedding_ciphertext'])
    same_endpoint = config['api_base'].rstrip('/') == config['embedding_api_base'].rstrip('/')
    embedding_available = bool(connection['embedding_key'])
    locked = await store.pool.fetchval("SELECT EXISTS(SELECT 1 FROM documents WHERE status<>'deleted') OR EXISTS(SELECT 1 FROM vectors)")
    return {
        **config, 'personal_key': bool(row), 'suffix': row['suffix'] if row else None,
        'shared_key_available': bool(store.settings.shared_api_key), 'source': 'personal' if row else 'organisation',
        'embedding_key': separate, 'embedding_suffix': row['embedding_suffix'] if separate else None,
        'use_chat_key': bool(row and row['embedding_use_chat_key']) or (same_endpoint and not separate and not store.settings.shared_embedding_api_key),
        'embedding_dimensions': EMBEDDING_DIMENSIONS, 'embedding_locked': bool(locked),
        'can_configure_provider': bool(store.settings.dev_user),
        'setup_required': not (chat_available and embedding_available),
        'database': 'PostgreSQL', 'database_ready': True,
    }


async def load(store):
    value = await store.pool.fetchval('SELECT configuration FROM provider_configuration WHERE id=1')
    if value and store.settings.dev_user:
        for name, value in value.items():
            if name != 'provider':
                setattr(store.settings, name, value)


async def snapshot(store, db, user):
    """Caller holds the provider lock: bind every secret to its authoritative endpoint."""
    config = await db.fetchval('SELECT configuration FROM provider_configuration WHERE id=1') if store.settings.dev_user else None
    config = dict(config or current(store.settings))
    row = await db.fetchrow('SELECT ciphertext,embedding_ciphertext,embedding_use_chat_key FROM credentials WHERE user_id=$1', user)
    key = store.cipher.decrypt(row['ciphertext'].encode()).decode() if row else store.settings.shared_api_key
    same_endpoint = config['api_base'].rstrip('/') == config['embedding_api_base'].rstrip('/')
    if row and row['embedding_use_chat_key']:
        embedding_key = key if same_endpoint else None
    elif row and row['embedding_ciphertext']:
        embedding_key = store.cipher.decrypt(row['embedding_ciphertext'].encode()).decode()
    elif store.settings.shared_embedding_api_key:
        embedding_key = store.settings.shared_embedding_api_key
    else:
        embedding_key = key if same_endpoint else None
    return {'config': config, 'key': key, 'embedding_key': embedding_key, 'source': 'personal' if row else 'organisation'}


async def save(store, user, body):
    if not store.settings.dev_user:
        raise HTTPException(403, 'De beheerder stelt de provider en modellen van deze gedeelde omgeving in.')
    config = configuration(body)
    async with store.pool.acquire() as db, db.transaction():
        await db.execute('SELECT pg_advisory_xact_lock(71280334)')
        previous = await snapshot(store, db, user)
        existing = previous['config']
        locked = await db.fetchval("SELECT EXISTS(SELECT 1 FROM documents WHERE status<>'deleted') OR EXISTS(SELECT 1 FROM vectors)")
        if locked and any(config[k] != existing[k] for k in ('embedding_api_base', 'embedding_model')):
            raise HTTPException(409, 'Deze collecties gebruiken het huidige embeddingmodel. Gebruik een nieuwe installatie voor een ander embeddingmodel of andere embedding-API.')
        raw_key = body.get('api_key')
        if raw_key:
            key = api_key(raw_key)
        else:
            if config['api_base'] != existing['api_base']:
                raise HTTPException(422, 'Vul opnieuw een sleutel in voor de nieuwe chat-API.')
            key = previous['key']
            if not key:
                raise HTTPException(422, 'Vul de API-sleutel voor het taalmodel in.')
        raw_embedding = body.get('embedding_api_key')
        if raw_embedding:
            embedding_key = api_key(raw_embedding)
        elif body.get('use_chat_key') is True:
            if config['api_base'] != config['embedding_api_base']:
                raise HTTPException(422, 'Gebruik een aparte sleutel wanneer chat en embeddings verschillende API-URLs gebruiken.')
            embedding_key = key
        else:
            if config['embedding_api_base'] != existing['embedding_api_base']:
                raise HTTPException(422, 'Vul opnieuw een sleutel in voor de nieuwe embedding-API.')
            embedding_key = previous['embedding_key']
            if not embedding_key:
                raise HTTPException(422, 'Vul de API-sleutel voor het embeddingmodel in.')
        await probe(config, key, embedding_key)
        if any(config[k] != existing[k] for k in ('embedding_api_base', 'embedding_model')):
            # A first import could have started while the connection test ran.
            # Serialize its insert with the final compatibility check.
            await db.execute('LOCK TABLE documents, vectors IN SHARE MODE')
            if await db.fetchval("SELECT EXISTS(SELECT 1 FROM documents WHERE status<>'deleted') OR EXISTS(SELECT 1 FROM vectors)"):
                raise HTTPException(409, 'Er zijn inmiddels documenten toegevoegd. Het embeddingmodel kan niet meer worden gewijzigd.')
        # Explicit columns preserve compatibility with legacy credential writes.
        await db.execute('''INSERT INTO credentials(user_id,ciphertext,suffix,embedding_ciphertext,embedding_suffix,embedding_use_chat_key)
            VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(user_id) DO UPDATE SET ciphertext=excluded.ciphertext,
            suffix=excluded.suffix,embedding_ciphertext=excluded.embedding_ciphertext,
            embedding_suffix=excluded.embedding_suffix,embedding_use_chat_key=excluded.embedding_use_chat_key,updated_at=now()''',
            user, store.cipher.encrypt(key.encode()).decode(), key[-4:],
            None if body.get('use_chat_key') is True else store.cipher.encrypt(embedding_key.encode()).decode(),
            None if body.get('use_chat_key') is True else embedding_key[-4:], body.get('use_chat_key') is True)
        await db.execute('INSERT INTO provider_configuration(id,configuration) VALUES(1,$1) ON CONFLICT(id) DO UPDATE SET configuration=excluded.configuration,updated_at=now()', config)
    for name, value in config.items():
        if name != 'provider':
            setattr(store.settings, name, value)
    return await status(store, user)
