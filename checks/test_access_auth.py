import time
import unittest
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from starlette.requests import Request

from backend.access_auth import AccessIdentity


class AccessIdentityTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.issuer = 'https://bron-test.cloudflareaccess.com'
        self.audience = 'a' * 64
        public = self.private.public_key()
        keys = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=public))
        self.keys = keys
        self.auth = AccessIdentity(self.issuer, self.audience, key_client=keys)

    def token(self, **updates):
        claims = dict(iss=self.issuer, aud=self.audience, sub='user-a',
                      email='persoon@scp.nl', iat=int(time.time()), exp=int(time.time())+3600)
        claims.update(updates)
        return jwt.encode(claims, self.private, algorithm='RS256', headers={'kid': 'test'})

    def test_stable_isolated_identity(self):
        first = self.auth.verify(self.token())
        again = self.auth.verify(self.token())
        other = self.auth.verify(self.token(sub='user-b', email='collega@scp.nl'))
        self.assertEqual(first.user_id, again.user_id)
        self.assertNotEqual(first.user_id, other.user_id)

    def test_rejects_wrong_issuer_audience_expiry_and_domain(self):
        for override in [dict(iss='https://evil.cloudflareaccess.com'), dict(aud='b'*64),
                         dict(exp=int(time.time())-60), dict(email='x@scp.nl.evil'),
                         dict(email='x@sub.scp.nl'), dict(email='x@example.org')]:
            with self.subTest(override=override), self.assertRaises(HTTPException):
                self.auth.verify(self.token(**override))

    def test_accepts_exact_partner_domains_and_normalizes_case(self):
        for domain in ('scp.nl', 'pbl.nl', 'uu.nl'):
            with self.subTest(domain=domain):
                principal = self.auth.verify(self.token(email=f' Onderzoeker@{domain.upper()} ', email_verified=True))
                self.assertEqual(principal.email, f'onderzoeker@{domain}')
        for email in ('x@sub.scp.nl', 'x@sub.pbl.nl', 'x@sub.uu.nl', 'x@scp.nl.evil',
                      'x@pbl.nl.evil', 'x@uu.nl.evil', 'x@notpbl.nl', 'x@notuu.nl',
                      'x@scp.nl@uu.nl', 'x@scp.nl.', 'x@sc\u0440.nl', 'x@example.org'):
            with self.subTest(email=email), self.assertRaises(HTTPException) as error:
                self.auth.verify(self.token(email=email))
            self.assertEqual(error.exception.status_code, 403)

    def test_explicit_unverified_claims_are_rejected_but_standard_access_token_is_valid(self):
        # Cloudflare's documented application JWT uses a verified email claim
        # and does not require a separate email_verified field.
        self.assertEqual(self.auth.verify(self.token()).email, 'persoon@scp.nl')
        for value in (False, None, 0, 1, 'false', 'true'):
            for claim in ({'email_verified': value}, {'custom': {'email_verified': value}}):
                with self.subTest(claim=claim), self.assertRaises(HTTPException) as error:
                    self.auth.verify(self.token(**claim))
                self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(self.auth.verify(self.token(custom={'email_verified': True})).email, 'persoon@scp.nl')

    def test_legacy_single_domain_and_explicit_domain_list_remain_restrictive(self):
        legacy = AccessIdentity(self.issuer, self.audience, 'scp.nl', self.keys)
        self.assertEqual(legacy.verify(self.token()).email, 'persoon@scp.nl')
        with self.assertRaises(HTTPException):
            legacy.verify(self.token(email='partner@pbl.nl'))
        partner = AccessIdentity(self.issuer, self.audience, key_client=self.keys, allowed_domains=('PBL.NL', 'uu.nl'))
        self.assertEqual(partner.verify(self.token(email='partner@pbl.nl')).email, 'partner@pbl.nl')
        with self.assertRaises(HTTPException):
            partner.verify(self.token())

    def test_rejects_unsigned_and_wrong_signature(self):
        with self.assertRaises(HTTPException):
            self.auth.verify(jwt.encode({'email':'persoon@scp.nl'}, '', algorithm='none'))
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        forged = jwt.encode({'email':'persoon@scp.nl'}, other, algorithm='RS256', headers={'kid':'test'})
        with self.assertRaises(HTTPException):
            self.auth.verify(forged)

    async def test_email_headers_never_authenticate(self):
        request = Request({'type':'http', 'headers':[(b'cf-access-authenticated-user-email', b'persoon@scp.nl')]})
        with self.assertRaises(HTTPException) as error:
            await self.auth(request)
        self.assertEqual(error.exception.status_code, 401)

    async def test_duplicate_assertions_rejected(self):
        token = self.token().encode()
        request = Request({'type':'http', 'headers':[(b'cf-access-jwt-assertion', token)] * 2})
        with self.assertRaises(HTTPException):
            await self.auth(request)

    def test_configuration_fails_closed(self):
        for issuer,aud in [('http://localhost', self.audience), (self.issuer, ''), ('https://evil.example',self.audience)]:
            with self.assertRaises(ValueError):
                AccessIdentity(issuer,aud)
        for domains in ('', '*', '*.scp.nl', '@scp.nl', 'scp.nl,', 'https://scp.nl', [], ['scp.nl', None]):
            with self.subTest(domains=domains), self.assertRaises(ValueError):
                AccessIdentity(self.issuer, self.audience, allowed_domains=domains)


if __name__ == '__main__':
    unittest.main()
