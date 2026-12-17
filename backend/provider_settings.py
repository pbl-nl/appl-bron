"""Validated, local-instance provider setup; secrets stay in encrypted credentials."""
import asyncio
import math
from urllib.parse import urlsplit

from fastapi import HTTPException
from openai import AsyncOpenAI, APIConnectionError, APITimeoutError

OPENAI_BASE = 'https://api.openai.com/v1'
EMBEDDING_DIMENSIONS = 1536
AZURE_HOST_SUFFIXES = ('.openai.azure.com', '.cognitiveservices.azure.com', '.services.ai.azure.com')
REASONING_MODELS = ('gpt-5', 'gpt-6', 'o1', 'o3', 'o4')


def azure_base(value):
    """The Azure OpenAI v1 API for an Azure resource URL, or None for other hosts.

    The v1 API accepts the resource key with the standard OpenAI client, so any
    pasted resource, portal or deployment URL is reduced to its resource root.
    """
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or '').lower()
    if (parts.scheme != 'https' or not host.endswith(AZURE_HOST_SUFFIXES) or parts.username
            or parts.password or port not in {None, 443}):
        return None
    return f'https://{host}/openai/v1'


def is_azure(base):
    return azure_base(base) is not None


def provider_for(base):
    base = base.rstrip('/')
    return 'openai' if base == OPENAI_BASE else 'azure-openai' if is_azure(base) else 'openai-compatible'


def endpoint(value):
    if not isinstance(value, str) or len(value) > 1000:
        raise HTTPException(422, 'Vul een geldige API-basis-URL in.')
    azure = azure_base(value)
    if azure:
        return azure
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


def provider_base(provider, value):
    if provider not in {'openai', 'azure-openai', 'openai-compatible'}:
        raise HTTPException(422, 'Kies OpenAI, Azure OpenAI of een OpenAI-compatibele API.')
    base = OPENAI_BASE if provider == 'openai' else endpoint(value)
    if provider == 'azure-openai' and not is_azure(base):
        raise HTTPException(422, 'Vul het endpoint van je Azure OpenAI-resource in, bijvoorbeeld https://naam.openai.azure.com.')
    return base


def configuration(body):
    provider = body.get('provider', 'openai')
    base = provider_base(provider, body.get('api_base'))
    if provider == 'openai-compatible' and is_azure(base):
        provider = 'azure-openai'
    # Older clients send only the embedding URL. The embedding provider is not
    # stored: it is derived from that URL, keeping the stored configuration and
    # ingestion fingerprints unchanged.
    embedding_provider = body.get('embedding_provider')
    embedding_base = (endpoint(body.get('embedding_api_base', base)) if embedding_provider is None
                      else provider_base(embedding_provider, body.get('embedding_api_base')))
    return {
        'provider': provider,
        'api_base': base,
        'model': model_name(body.get('model')),
        'embedding_api_base': embedding_base,
        'embedding_model': model_name(body.get('embedding_model', 'text-embedding-3-small')),
    }


def current(settings):
    # Hosted deployments may configure an Azure resource URL instead of its v1 API.
    api_base = azure_base(settings.api_base) or settings.api_base.rstrip('/')
    embedding_api_base = azure_base(settings.embedding_api_base) or settings.embedding_api_base.rstrip('/')
    return {
        'provider': provider_for(api_base),
        'api_base': api_base,
        'model': settings.model,
        'embedding_api_base': embedding_api_base,
        'embedding_model': settings.embedding_model,
    }


def generation_options(config, options):
    """Send reasoning-only parameters only to OpenAI or Azure OpenAI reasoning models.

    Azure model names are deployment names; reasoning deployments named after
    their model still receive reasoning options. Azure reasoning models reject
    max_tokens, while every Azure v1 chat model accepts max_completion_tokens.
    """
    options = dict(options)
    azure = is_azure(config['api_base'])
    reasoning = (config['api_base'].rstrip('/') == OPENAI_BASE or azure) and config['model'].startswith(REASONING_MODELS)
    if reasoning:
        options.setdefault('reasoning_effort', 'low')
        if options['reasoning_effort'] != 'none':
            options.pop('temperature', None)
            options.pop('top_p', None)
        options.setdefault('max_completion_tokens', 16384)
    else:
        options.pop('reasoning_effort', None)
        tokens = options.pop('max_completion_tokens', 16384)
        options['max_completion_tokens' if azure else 'max_tokens'] = tokens
    return options


class _ProbeFailure(Exception):
    """Only fixed internal reasons; never an upstream message or credential."""


def _probe_error(error, stage):
    prefix = 'Taalmodel' if stage == 'chat' else 'Embeddingmodel'
    if isinstance(error, _ProbeFailure):
        detail = {
            'output_limit': 'De API-verbinding werkt, maar het testantwoord bereikte de uitvoerlimiet voordat er tekst beschikbaar was. Dit betekent niet dat je API-sleutel ongeldig is.',
            'empty_output': 'De provider antwoordde zonder leesbare tekst. Controleer of het gekozen model tekstuitvoer ondersteunt.',
            'embedding_dimensions': 'De API-verbinding werkt, maar het model levert geen geldige vector van 1536 dimensies. Kies een embeddingmodel dat 1536 dimensies ondersteunt.',
        }[error.args[0]]
    elif isinstance(error, (APITimeoutError, TimeoutError)):
        detail = 'De provider reageerde niet op tijd. Probeer de verbindingstest opnieuw.'
    elif isinstance(error, APIConnectionError):
        detail = 'De provider is niet bereikbaar. Controleer je internetverbinding en eventuele proxy- of certificaatinstellingen.'
    else:
        status = getattr(error, 'status_code', None)
        code = getattr(error, 'code', None)
        code = code if isinstance(code, str) else None
        kind = getattr(error, 'type', None)
        quota_codes = {'insufficient_quota', 'credit_balance_exhausted', 'organization_usage_limit_exceeded',
                       'organization_spend_limit_exceeded', 'project_spend_limit_exceeded'}
        if status == 401:
            detail = 'De API-sleutel is niet geaccepteerd. Controleer of je de volledige, actieve sleutel hebt ingevuld.'
        elif status == 403:
            endpoint_name = 'Chat Completions' if stage == 'chat' else 'Embeddings'
            detail = f'Deze sleutel of dit project heeft geen toegang. Controleer modeltoegang en schrijfrechten voor {endpoint_name}.'
        elif status == 404:
            detail = 'Het ingestelde model of de API-route is niet beschikbaar voor dit project. Controleer de modelnaam, modeltoegang en API-basis-URL.'
        elif status == 429 and (code in quota_codes or kind == 'insufficient_quota'):
            detail = 'Het API-tegoed of een bestedingslimiet blokkeert de aanvraag. Controleer de facturering en limieten van je API-project; een nieuwe sleutel voegt geen tegoed toe.'
        elif status == 429:
            detail = 'De provider begrenst tijdelijk het aantal aanvragen of tokens. Wacht even en probeer opnieuw.'
        elif status == 400:
            detail = 'De provider accepteert deze modelinstellingen niet. Controleer de modelnaam en of de API het gekozen model ondersteunt.'
        elif status is not None and status >= 500:
            detail = 'De provider heeft een tijdelijke serverfout. Probeer het later opnieuw.'
        else:
            detail = 'De verbindingstest is niet gelukt. Controleer de instellingen van deze provider.'
    return f'{prefix}: {detail}'


async def probe(config, key, embedding_key, *, gateway=None, record=None):
    """Two small, explicitly requested billable calls, bounded by a total deadline."""
    stage = 'chat'
    async def request(client,base,model,body,embedding=False):
        async def send():
            method=client.embeddings if embedding else client.chat.completions
            raw=await method.with_raw_response.create(model=model,**body)
            return raw.parse().model_dump(mode='json'),raw.headers
        try:
            result=(await send())[0] if gateway is None else await gateway.call(base,model,300,send,purpose='connection',stage='probe_'+stage)
        except BaseException as error:
            from .provider_gateway import failure_kind
            if record is not None and failure_kind(error)=='uncertain': await record(stage,model,None)
            raise
        if record is not None: await record(stage,model,result.get('usage'))
        return result
    async def run():
        nonlocal stage
        options = {'max_completion_tokens': 256}
        # Luna supports no-reasoning mode. This readiness check needs an OK,
        # not hidden reasoning that can exhaust the small test-output budget.
        # Normal question/ingestion generation keeps its existing settings.
        if (config['api_base'].rstrip('/') == OPENAI_BASE or is_azure(config['api_base'])) and config['model'] == 'gpt-6-luna':
            options['reasoning_effort'] = 'none'
        async with AsyncOpenAI(api_key=key, base_url=config['api_base'], timeout=20, max_retries=0) as client:
            result = await request(client,config['api_base'],config['model'],dict(
                messages=[{'role': 'user', 'content': 'Reply with OK.'}],**generation_options(config, options)))
            choices=result.get('choices') or []
            content=choices[0]['message'].get('content') if choices else None
            if not isinstance(content,str) or not content.strip():
                exhausted = bool(choices and choices[0].get('finish_reason') == 'length')
                raise _ProbeFailure('output_limit' if exhausted else 'empty_output')
        stage = 'embedding'
        async with AsyncOpenAI(api_key=embedding_key, base_url=config['embedding_api_base'], timeout=20, max_retries=0) as client:
            result = await request(client,config['embedding_api_base'],config['embedding_model'],
                dict(input=['BRON verbindingstest'],dimensions=EMBEDDING_DIMENSIONS),True)
            data=result.get('data') or []
            vector=data[0]['embedding'] if data else []
            if (len(data) != 1 or data[0]['index'] != 0
                    or not isinstance(vector, list) or len(vector) != EMBEDDING_DIMENSIONS
                    or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in vector)):
                raise _ProbeFailure('embedding_dimensions')
    try:
        await asyncio.wait_for(run(), timeout=45)
    except Exception as error:
        # Provider errors can include URLs, request fragments and credentials.
        # Never pass their message through to a browser or log.
        raise HTTPException(422, _probe_error(error, stage)) from None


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
    document_count = await store.pool.fetchval("SELECT count(*) FROM documents WHERE status<>'deleted'") if locked else 0
    return {
        **config, 'embedding_provider': provider_for(config['embedding_api_base']),
        'personal_key': bool(row), 'suffix': row['suffix'] if row else None,
        'shared_key_available': bool(store.settings.shared_api_key), 'source': 'personal' if row else 'organisation',
        'embedding_key': separate, 'embedding_suffix': row['embedding_suffix'] if separate else None,
        'use_chat_key': bool(row and row['embedding_use_chat_key']) or (same_endpoint and not separate and not store.settings.shared_embedding_api_key),
        'embedding_dimensions': EMBEDDING_DIMENSIONS, 'embedding_locked': bool(locked), 'document_count': document_count,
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
    # Local forms queue without holding a database connection during provider
    # tests. The final snapshot comparison also protects other server processes.
    if not hasattr(store,'_provider_save_lock'): store._provider_save_lock=asyncio.Lock()
    async with store._provider_save_lock:
        return await _save(store,user,body,config)


async def _save(store,user,body,config):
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
    from .provider_gateway import ProviderGateway
    from uuid import uuid4
    operation=uuid4()
    async def record(stage,model,usage):
        if usage is not None:
            usage={**usage,'cached_tokens':(usage.get('prompt_tokens_details') or {}).get('cached_tokens',0)}
        await store.record_usage(user,None,operation,'connection_'+stage,model,'personal',usage)
    await probe(config,key,embedding_key,gateway=ProviderGateway(store),record=record)
    async with store.pool.acquire() as db, db.transaction():
        await db.execute('SELECT pg_advisory_xact_lock(71280334)')
        if await snapshot(store,db,user)!=previous:
            raise HTTPException(409,'De providerinstellingen zijn ondertussen gewijzigd. Vernieuw de instellingen en probeer opnieuw.')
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
