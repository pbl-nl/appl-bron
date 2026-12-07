"""Small, synchronous guard for submitted model text; never inspect credentials/corpus."""
import json
from pathlib import Path
import re

from fastapi import HTTPException


_RULES = json.loads(Path(__file__).with_name('input_security_patterns.json').read_text(encoding='utf-8'))
INPUT_SECURITY_MESSAGE = _RULES['message']
_EMAIL = re.compile(_RULES['email'], re.IGNORECASE)
_API_KEYS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in _RULES['api_keys'])


def has_sensitive_text(value):
    """Recognize email addresses and API-key shapes, without storing matches."""
    return isinstance(value, str) and (
        ('@' in value and _EMAIL.search(value) is not None)
        or any(pattern.search(value) is not None for pattern in _API_KEYS)
    )


def guard_query_input(body):
    """Check only text that can become model input, before validation or model work.

    Every submitted history role is untrusted, including assistant messages.
    Non-string content is rejected by the existing request/history validation.
    """
    texts = [body.get(field) for field in _RULES['text_fields']]
    history = body.get('conversation_history')
    if isinstance(history, list):
        texts.extend(item.get('content') for item in history if isinstance(item, dict))
    if any(has_sensitive_text(text) for text in texts):
        raise HTTPException(status_code=422, detail=INPUT_SECURITY_MESSAGE)
