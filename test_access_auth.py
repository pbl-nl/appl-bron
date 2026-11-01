import time
import unittest
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from starlette.requests import Request

from access_auth import AccessIdentity


class AccessIdentityTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def setUp(self):
        self.issuer = 'https://bron-test.cloudflareaccess.com'
        self.audience = 'a' * 64
        public = self.private.public_key()
        keys = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=public))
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


if __name__ == '__main__':
    unittest.main()
