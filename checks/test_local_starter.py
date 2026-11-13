"""Regression coverage for browser onboarding and isolated local startup."""
import asyncio
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import AsyncMock, Mock, patch
import urllib.error
import urllib.request
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('local_starter', ROOT / 'scripts/local_starter.py')
starter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(starter)


def values():
    return {'BRON_DATABASE_URL': 'postgresql://bron:secret@127.0.0.1:5432/bron',
            'BRON_ENCRYPTION_KEY': 'retained-key', 'BRON_DEV_USER': 'local@scp.nl',
            'BRON_HOST': '127.0.0.1', 'BRON_PORT': '9636',
            'BRON_ALLOWED_HOSTS': '127.0.0.1,localhost', 'BRON_DATA_DIR': 'var/local-starter/data'}


class LocalConfigurationTest(unittest.TestCase):
    def test_changed_release_source_invalidates_prebuilt_interface(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(starter, 'ROOT', Path(folder)):
            root = Path(folder)
            (root / 'ui').mkdir(); (root / 'webui').mkdir()
            source = root / 'ui/main.tsx'; source.write_text('original')
            build = root / 'webui/index.html'; build.write_text('built')
            (root / 'manifest.sha256.json').write_text(json.dumps({
                'ui/main.tsx': hashlib.sha256(source.read_bytes()).hexdigest(),
                'webui/index.html': hashlib.sha256(build.read_bytes()).hexdigest()}))
            self.assertTrue(starter.packaged_ui_current())
            source.write_text('changed')
            self.assertFalse(starter.packaged_ui_current())

    def test_recreated_environment_installs_dependencies_despite_old_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'requirements.txt').write_text('asyncpg')
            (root / 'webui').mkdir(); (root / 'webui/index.html').write_text('built')
            (root / 'manifest.sha256.json').write_text('{}')
            with patch.object(starter, 'ROOT', root), patch.object(starter, 'STATE', root / 'state'), patch.object(starter, 'CONFIG', root / '.env.starter'), patch.object(starter, 'source_digest', return_value='ui'), patch.object(starter, 'packaged_ui_current', return_value=True):
                instance = starter.Starter()
                (starter.STATE / 'dependencies.sha256').write_text(hashlib.sha256(b'asyncpg').hexdigest())
                with patch.object(instance, 'command') as command:
                    instance.prepare()
                self.assertEqual(instance.snapshot()['stage'], 'database')
                self.assertTrue(any('pip' in call.args[0] for call in command.call_args_list))

    def test_crashed_app_does_not_redirect_users_to_dead_server(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(starter, 'STATE', Path(folder)):
            instance = starter.Starter()
            instance.update(stage='ready', url='http://127.0.0.1:9636/webui/')
            self.assertIn('url', instance.snapshot())
            instance.update(stage='error', busy=False, message='Stopped')
            self.assertNotIn('url', instance.snapshot())

    def test_double_icon_launch_has_only_one_owner(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(starter, 'STATE', Path(folder)):
            owner = starter.acquire_instance_lock()
            self.assertIsNotNone(owner)
            try:
                self.assertIsNone(starter.acquire_instance_lock())
            finally:
                owner.close()
            replacement = starter.acquire_instance_lock()
            self.assertIsNotNone(replacement)
            replacement.close()

    def test_starter_never_inherits_demo_configuration(self):
        with patch.dict(os.environ, {'BRON_SHARED_API_KEY': 'secret', 'BRON_DATABASE_URL': 'remote-demo', 'BRON_DEV_INHERIT_API_KEY': '1', 'PATH': 'retained'}, clear=True):
            result = starter.server_environment(values())
        self.assertNotIn('BRON_SHARED_API_KEY', result)
        self.assertNotIn('BRON_DEV_INHERIT_API_KEY', result)
        self.assertEqual(result['BRON_DATABASE_URL'], values()['BRON_DATABASE_URL'])
        self.assertEqual(result['PATH'], 'retained')
        self.assertEqual(result['BRON_ENV_FILE'], str(starter.CONFIG))

    def test_refuses_public_listener_and_remote_database(self):
        for field, value in [('BRON_HOST', '0.0.0.0'), ('BRON_ALLOWED_HOSTS', '*'), ('BRON_DATABASE_URL', 'postgresql://u:p@example.org/db'), ('BRON_PORT', '80')]:
            config = values(); config[field] = value
            with self.subTest(field=field), self.assertRaises(starter.SetupError):
                starter.validate_config(config)

    def test_rejects_invalid_form_without_echoing_password(self):
        for form in [{'port': 'bad'}, {'port': 70000}, {'mode': 'arbitrary'}, {'password': 'secret\ninjected=value'}, {'user': ''}]:
            with self.subTest(form=list(form)), self.assertRaises(starter.SetupError) as error:
                starter.validate_database_form(form)
            self.assertNotIn('secret', str(error.exception))

    def test_config_roundtrip_preserves_key_and_encoded_password(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(starter, 'CONFIG', Path(folder) / '.env.starter'):
            config = values()
            config['BRON_DATABASE_URL'] = 'postgresql://user:p%40ss%23%24@127.0.0.1:5432/bron'
            starter.save_config(config)
            self.assertEqual(starter.read_config(), config)
            self.assertFalse(starter.CONFIG.with_suffix('.starter.tmp').exists())

    def test_occupied_port_fails_before_spawning_another_server(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(starter, 'STATE', Path(folder)), socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            config = values(); config['BRON_PORT'] = str(occupied.getsockname()[1])
            instance = starter.Starter()
            with patch.object(starter, 'read_config', return_value=config), patch.object(starter.subprocess, 'Popen') as process:
                with self.assertRaisesRegex(starter.SetupError, 'bezet'):
                    instance.launch()
                process.assert_not_called()


class DatabaseProvisioningTest(unittest.IsolatedAsyncioTestCase):
    async def test_existing_bron_database_requires_original_configuration(self):
        connection = AsyncMock()
        connection.fetchval.return_value = 'schema_migrations'
        with self.assertRaisesRegex(starter.SetupError, 'oorspronkelijke encryptiesleutel'):
            await starter.validate_existing_database(connection, None, 'old_bron')
        connection.fetch.assert_not_awaited()

    async def test_existing_database_rejects_wrong_encryption_key(self):
        from cryptography.fernet import Fernet
        connection = AsyncMock()
        connection.fetchval.return_value = 'schema_migrations'
        connection.fetch.return_value = [{'chat':Fernet(Fernet.generate_key()).encrypt(b'original-secret').decode(),'embedding':None}]
        restored = values(); restored['BRON_ENCRYPTION_KEY'] = Fernet.generate_key().decode()
        with self.assertRaisesRegex(starter.SetupError, 'encryptiesleutel past niet'):
            await starter.validate_existing_database(connection, restored, 'bron')

    async def test_existing_database_requires_restored_document_files(self):
        from cryptography.fernet import Fernet
        connection = AsyncMock()
        connection.fetchval.return_value = 'schema_migrations'
        connection.fetch.side_effect = [[], [{'collection_id':'existing-collection','storage_path':'files/original.pdf'}]]
        restored = values(); restored['BRON_ENCRYPTION_KEY'] = Fernet.generate_key().decode()
        with tempfile.TemporaryDirectory() as folder:
            restored['BRON_DATA_DIR'] = folder
            with self.assertRaisesRegex(starter.SetupError, 'documentbestanden ontbreken'):
                await starter.validate_existing_database(connection, restored, 'bron')

    async def test_new_database_initialization_failure_removes_database_and_role(self):
        connection = AsyncMock()
        connect = AsyncMock(side_effect=[connection, OSError('private details')])
        with self.assertRaises(starter.SetupError):
            await starter.configure_database({'password': 'secret'}, connect=connect)
        commands = [call.args[0] for call in connection.execute.call_args_list]
        self.assertTrue(commands[-2].startswith('DROP DATABASE bron_local_'))
        self.assertTrue(commands[-1].startswith('DROP ROLE bron_local_'))

    async def test_creates_least_privilege_runtime_login_not_admin_password(self):
        admin, target = AsyncMock(), AsyncMock()
        target.fetchval.return_value = False
        connect = AsyncMock(side_effect=[admin, target])
        result = await starter.configure_database({'mode': 'create', 'user': 'admin', 'password': 'admin-super-secret', 'port': 55432}, connect=connect)
        self.assertNotIn('admin-super-secret', json.dumps(result))
        dsn = urlsplit(result['BRON_DATABASE_URL'])
        self.assertTrue(dsn.username.startswith('bron_local_'))
        self.assertEqual(dsn.path, '/' + dsn.username)
        self.assertEqual(len(dsn.password), 48)
        commands = [call.args[0] for call in admin.execute.call_args_list]
        self.assertTrue(commands[0].startswith('CREATE ROLE bron_local_'))
        self.assertNotIn('SUPERUSER', commands[0])
        self.assertTrue(commands[1].startswith('CREATE DATABASE bron_local_'))
        admin.close.assert_awaited_once(); target.close.assert_awaited_once()

    async def test_database_create_failure_removes_new_role(self):
        connection = AsyncMock()
        connection.execute.side_effect = [None, RuntimeError('internal secret'), None]
        with self.assertRaises(starter.SetupError) as error:
            await starter.configure_database({'password': 'secret'}, connect=AsyncMock(return_value=connection))
        self.assertNotIn('internal secret', str(error.exception))
        self.assertTrue(connection.execute.call_args_list[2].args[0].startswith('DROP ROLE bron_local_'))
        connection.close.assert_awaited_once()

    async def test_existing_database_checks_permissions_and_keeps_key(self):
        connection = AsyncMock()
        connection.fetchval.return_value = None
        transaction = AsyncMock()
        connection.transaction = Mock(return_value=transaction)
        result = await starter.configure_database({'mode': 'existing', 'user': 'my user', 'password': 'p@ss:#/%', 'database': 'own db'}, values(), connect=AsyncMock(return_value=connection))
        self.assertEqual(result['BRON_ENCRYPTION_KEY'], 'retained-key')
        dsn = urlsplit(result['BRON_DATABASE_URL'])
        self.assertEqual(unquote(dsn.username), 'my user')
        self.assertEqual(unquote(dsn.password), 'p@ss:#/%')
        self.assertEqual(unquote(dsn.path), '/own db')
        transaction.start.assert_awaited_once(); transaction.rollback.assert_awaited_once()
        self.assertEqual(len(connection.execute.call_args_list), 1)

    async def test_unreachable_database_is_actionable_and_hides_connection_details(self):
        with self.assertRaises(starter.SetupError) as error:
            await starter.configure_database({'password': 'private'}, connect=AsyncMock(side_effect=OSError('postgresql://user:private@host/db')))
        self.assertIn('niet bereikbaar', str(error.exception))
        self.assertNotIn('private', str(error.exception))


class BrowserSetupServerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.patch = patch.object(starter, 'STATE', Path(self.temp.name)); self.patch.start()
        self.instance = starter.Starter()
        self.instance.update(stage='database', busy=False, message='Configureer database')
        self.server = starter.create_server(self.instance)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.origin = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.patch.stop(); self.temp.cleanup()

    def request(self, path='/status', token=True, data=None, origin=None, extra=None):
        headers = {'X-BRON-Setup-Token': self.instance.token} if token else {}
        if data is not None:
            headers.update({'Content-Type': 'application/json', 'Origin': origin or self.origin})
        headers.update(extra or {})
        req = urllib.request.Request(self.origin + path, data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=2) as response:
                return response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            return error.code, error.read(), error.headers

    def test_page_and_status_require_random_token(self):
        self.assertEqual(self.request(token=False)[0], 403)
        status, body, headers = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['stage'], 'database')
        self.assertNotIn('password', body.decode())
        status, body, headers = self.request('/?token=' + self.instance.token, token=False)
        self.assertEqual(status, 200)
        self.assertIn('PostgreSQL verbinden', body.decode())
        self.assertEqual(headers['Referrer-Policy'], 'no-referrer')

    def test_database_post_rejects_cross_origin_and_missing_token(self):
        self.assertEqual(self.request('/database', data={}, origin='https://attacker.example')[0], 403)
        self.assertEqual(self.request('/database', data={}, token=False)[0], 403)
        self.assertEqual(self.request('/database', data={}, extra={'Sec-Fetch-Site': 'cross-site'})[0], 403)

    def test_invalid_form_returns_validation_error(self):
        status, body, _ = self.request('/database', data={'port': 'not-a-port'})
        self.assertEqual(status, 400)
        self.assertIn('poort', json.loads(body)['error'])

    def test_duplicate_click_cannot_provision_two_databases(self):
        self.instance.update(busy=True)
        status, _, _ = self.request('/database', data={'password': 'secret'})
        self.assertEqual(status, 409)

    def test_valid_form_starts_background_work_without_blocking_browser(self):
        with patch.object(self.instance, 'configure') as configure:
            status, body, _ = self.request('/database', data={'password': 'local-secret'})
            self.assertEqual(status, 202)
            self.assertNotIn('local-secret', body.decode())
            configure.assert_called_once()
        self.assertTrue(self.instance.snapshot()['busy'])


if __name__ == '__main__':
    unittest.main()
