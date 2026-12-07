"""Cloudflare Access identity verification for personal BRON chats.

Quick Tunnel e-mail gates deliberately do not forward identity. This module
requires an Access application (custom domain or workers.dev) and validates the signed assertion itself;
neither browser-submitted e-mail addresses nor identity headers are trusted.
"""
from __future__ import annotations

import asyncio
import hashlib
import re

import jwt
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from backend.email_domains import allowed_email, normalize_domains


class AccessIdentity:
    def __init__(self, team_domain: str, audience: str, allowed_domain: str | None = None, key_client=None, *, allowed_domains=None):
        team_domain = team_domain.rstrip("/")
        if not re.fullmatch(r"https://[a-z0-9-]+\.cloudflareaccess\.com", team_domain):
            raise ValueError("Stel een geldig Cloudflare Access-teamdomein in.")
        if not re.fullmatch(r"[a-fA-F0-9]{64}", audience):
            raise ValueError("Stel de Application Audience (AUD) van BRON in.")
        self.allowed_domains = normalize_domains(allowed_domains if allowed_domains is not None else allowed_domain)
        self.issuer, self.audience, self.allowed_domain = team_domain, audience, self.allowed_domains[0]
        self.keys = key_client or jwt.PyJWKClient(
            team_domain + "/cdn-cgi/access/certs", cache_jwk_set=True,
            lifespan=300, timeout=5,
        )

    def verify(self, token: str):
        if not token or len(token) > 16384:
            raise HTTPException(401, "Log in met je toegestane organisatie-e-mailadres om BRON te gebruiken.")
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
                raise jwt.InvalidTokenError("Unexpected key")
            # Never follow jku/x5u URLs from a visitor's token.
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(token, key, algorithms=["RS256"],
                audience=self.audience, issuer=self.issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "email"]}, leeway=10)
            email = claims["email"]
            subject = claims["sub"]
            if not isinstance(email, str) or not isinstance(subject, str) or not subject:
                raise jwt.InvalidTokenError("Invalid identity")
            # Access's standard application JWT omits email_verified: its
            # signed email claim is already verified by the identity provider.
            # Reject an explicit unverified claim, including custom OIDC claims.
            custom = claims.get('custom')
            if ('email_verified' in claims and claims['email_verified'] is not True) or (
                    isinstance(custom, dict) and 'email_verified' in custom and custom['email_verified'] is not True):
                raise HTTPException(403, "Verifieer je e-mailadres voordat je BRON gebruikt.")
            email = allowed_email(email, self.allowed_domains)
            if email is None:
                raise HTTPException(403, "Alleen geverifieerde e-mailadressen van " + ', '.join(self.allowed_domains) + " hebben toegang.")
            from backend.identity import Principal
            user_id = hashlib.sha256((self.issuer + "|" + subject).encode()).hexdigest()
            return Principal(user_id=user_id, email=email)
        except HTTPException:
            raise
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            raise HTTPException(401, "Je aanmelding is verlopen of ongeldig. Log opnieuw in.") from None

    async def __call__(self, request: Request):
        values = request.headers.getlist("cf-access-jwt-assertion")
        if len(values) != 1:
            raise HTTPException(401, "Log in met je toegestane organisatie-e-mailadres om BRON te gebruiken.")
        return await asyncio.to_thread(self.verify, values[0])


def access_routes(identity: AccessIdentity) -> APIRouter:
    router = APIRouter()

    @router.get("/demo/me")
    async def me(request: Request):
        principal = await identity(request)
        return {"user": {"id": principal.user_id, "email": principal.email}}

    @router.get("/demo/logout")
    async def logout():
        return RedirectResponse("/cdn-cgi/access/logout", status_code=303,
            headers={"Cache-Control": "private, no-store"})

    return router
