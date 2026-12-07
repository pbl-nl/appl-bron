"""Upload route validation shared by file and folder imports."""
from fastapi import HTTPException

OPENAI_BASE = 'https://api.openai.com/v1'
BATCH_MODELS = frozenset({'gpt-6-luna', 'gpt-6-sol'})
BATCH_EMBEDDINGS = frozenset({'text-embedding-3-small', 'text-embedding-3-large'})
REASONS = {
    'disabled': 'Batchverwerking is uitgeschakeld door de beheerder. Bestaande batches worden wel hervat.',
    'missing_credentials': 'Stel eerst de verbinding voor het taalmodel en embeddings in bij Instellingen.',
    'unsupported_provider': 'Kan wachten is beschikbaar voor de rechtstreeks aangesloten OpenAI-API.',
    'unsupported_model': 'Kan wachten is nog niet beschikbaar voor deze combinatie van modellen. Kies Snel.',
}


def supports_batch(config):
    return (config.get('provider') == 'openai'
        and all(str(config.get(key, '')).rstrip('/') == OPENAI_BASE
                for key in ('api_base', 'embedding_api_base'))
        and config.get('model') in BATCH_MODELS
        and config.get('embedding_model') in BATCH_EMBEDDINGS)


async def capabilities(store, user):
    reason = None
    if not store.settings.batch_enabled:
        reason = 'disabled'
    else:
        try:
            connection = await store.provider_credentials(user)
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            reason = 'missing_credentials'
        else:
            config = connection['config']
            if config.get('provider') != 'openai' or any(
                    str(config.get(key, '')).rstrip('/') != OPENAI_BASE
                    for key in ('api_base', 'embedding_api_base')):
                reason = 'unsupported_provider'
            elif not supports_batch(config):
                reason = 'unsupported_model'
    return {'batch': {'available': reason is None, 'reason_code': reason,
                      'reason': REASONS.get(reason)}}


async def validate_mode(store, user, value):
    if value not in ('quick', 'batch', 'hybrid'):
        raise HTTPException(422, 'Kies Snel of Kan wachten voor deze upload.')
    if value in ('batch', 'hybrid'):
        capability = (await capabilities(store, user))['batch']
        if not capability['available']:
            raise HTTPException(422, capability['reason'])
    return value
