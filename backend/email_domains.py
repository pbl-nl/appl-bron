"""Exact email-domain policy shared by authentication and account administration."""
import re


DEFAULT_ALLOWED_DOMAINS = ('scp.nl', 'pbl.nl', 'uu.nl')
_DOMAIN = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}')


def normalize_domains(value=None):
    if value is None:
        return DEFAULT_ALLOWED_DOMAINS
    parts = value.split(',') if isinstance(value, str) else value
    if not isinstance(parts, (tuple, list)) or not parts:
        raise ValueError('Configure at least one exact email domain.')
    result = []
    for part in parts:
        if not isinstance(part, str):
            raise ValueError('Email domains must be text.')
        domain = part.strip().lower()
        if len(domain) > 253 or not _DOMAIN.fullmatch(domain):
            raise ValueError('Use exact email domains without @, wildcards, URLs or empty entries.')
        if domain not in result:
            result.append(domain)
    return tuple(result)


def allowed_email(value, domains):
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    match = re.fullmatch(r'[^\s@\x00-\x1f\x7f]+@([a-z0-9.-]+)', email)
    return email if len(email) <= 254 and match and match.group(1) in domains else None
