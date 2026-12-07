"""Domain configuration, account validation and local/hosted wiring."""
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
import httpx

from backend.administration import Administration
from backend.app import create_app
from backend.config import ROOT, Settings


class DomainConfigurationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / 'var')
        self.addCleanup(self.temp.cleanup)

    def settings(self, **kwargs):
        return Settings(database_url='postgresql://unused/unused', encryption_key=Fernet.generate_key().decode(),
                        data_dir=Path(self.temp.name), dev_user='local@outside.example', **kwargs)

    def test_defaults_legacy_and_plural_precedence(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(self.settings().allowed_domains, ('scp.nl', 'pbl.nl', 'uu.nl'))
            legacy = self.settings(allowed_domain='SCP.NL')
            self.assertEqual(legacy.allowed_domains, ('scp.nl',))
            self.assertEqual(legacy.allowed_domain, 'scp.nl')
            plural = self.settings(allowed_domain='scp.nl', allowed_domains=(' PBL.NL ', 'uu.nl', 'pbl.nl'))
            self.assertEqual(plural.allowed_domains, ('pbl.nl', 'uu.nl'))
        with patch.dict(os.environ, {'BRON_ALLOWED_DOMAIN': 'scp.nl'}, clear=True):
            self.assertEqual(self.settings().allowed_domains, ('scp.nl',))
        with patch.dict(os.environ, {'BRON_ALLOWED_DOMAIN': 'scp.nl', 'BRON_ALLOWED_DOMAINS': 'scp.nl,pbl.nl,uu.nl'}, clear=True):
            self.assertEqual(self.settings().allowed_domains, ('scp.nl', 'pbl.nl', 'uu.nl'))

    def test_empty_or_wildcard_config_fails_closed(self):
        for value in ('', ' ', '*', '*.scp.nl', 'scp.nl,', 'scp.nl,,pbl.nl', 'scp.nl/path'):
            with self.subTest(value=value), patch.dict(os.environ, {'BRON_ALLOWED_DOMAINS': value}, clear=True):
                with self.assertRaises(ValueError):
                    self.settings()

    def test_administration_uses_same_exact_domains(self):
        admin = Administration(SimpleNamespace(settings=SimpleNamespace(allowed_domains=('scp.nl', 'pbl.nl', 'uu.nl'))), None)
        for domain in ('scp.nl', 'pbl.nl', 'uu.nl'):
            self.assertEqual(admin.email(' Person@' + domain.upper() + ' '), 'person@' + domain)
        for value in ('x@sub.pbl.nl', 'x@uu.nl.evil', 'x@notuu.nl', 'x@example.org'):
            with self.subTest(value=value), self.assertRaises(HTTPException) as error:
                admin.email(value)
            self.assertEqual(error.exception.status_code, 422)

    def test_hosted_app_passes_configured_domains_to_jwt_verifier(self):
        access_file = Path(self.temp.name) / 'access.json'
        access_file.write_text(json.dumps({'team_domain': 'https://bron-test.cloudflareaccess.com', 'audience': 'a' * 64}), encoding='utf-8')
        with patch.dict(os.environ, {}, clear=True):
            settings = self.settings(allowed_domains=('pbl.nl', 'uu.nl'), access_config=str(access_file))
        settings.dev_user = ''
        with patch('backend.app.AccessIdentity') as identity:
            create_app(settings, start_workers=False)
        identity.assert_called_once_with('https://bron-test.cloudflareaccess.com', 'a' * 64, allowed_domains=('pbl.nl', 'uu.nl'))


class LocalDomainBypassTest(unittest.IsolatedAsyncioTestCase):
    async def test_dev_identity_stays_loopback_only_and_does_not_require_partner_email(self):
        with tempfile.TemporaryDirectory(dir=ROOT / 'var') as directory:
            settings = Settings(database_url='postgresql://unused/unused', encryption_key=Fernet.generate_key().decode(),
                data_dir=Path(directory), dev_user='local@outside.example', allowed_domains=('scp.nl',), allowed_hosts=('testserver',))
            with patch('backend.app.AccessIdentity') as identity:
                app = create_app(settings, start_workers=False)
                identity.assert_not_called()
            app.state.store.register = AsyncMock(side_effect=lambda principal: principal)
            app.state.store.access.account = AsyncMock(return_value={'role': 'admin'})
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as client:
                response = await client.get('/api/me')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['email'], 'local@outside.example')
            self.assertTrue(response.json()['development'])
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=('192.0.2.25', 1234)), base_url='http://testserver') as client:
                response = await client.get('/api/me')
            self.assertEqual(response.status_code, 403)


if __name__ == '__main__':
    unittest.main()
