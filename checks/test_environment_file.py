"""Deployment must never silently load a development identity."""
import os
from pathlib import Path
import runpy
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

class EnvironmentFileTest(unittest.TestCase):
    def test_explicit_file_is_the_only_dotenv_source(self):
        fake = types.ModuleType('backend.app')
        fake.create_app = lambda: 'app'
        original = Path.cwd()
        try:
            with tempfile.NamedTemporaryFile(suffix='.env') as config:
                with patch.dict(os.environ, {'BRON_ENV_FILE': config.name}, clear=True), patch.dict('sys.modules', {'backend.app': fake}), patch('dotenv.load_dotenv') as load:
                    result = runpy.run_path(str(ROOT/'run.py'))
                    self.assertEqual(result['app'], 'app')
                    load.assert_called_once_with(Path(config.name))
        finally:
            os.chdir(original)

    def test_missing_explicit_file_fails_instead_of_falling_back(self):
        with patch.dict(os.environ, {'BRON_ENV_FILE': 'missing-demo-config.env'}, clear=True), patch('dotenv.load_dotenv') as load:
            with self.assertRaises(FileNotFoundError):
                runpy.run_path(str(ROOT/'run.py'))
            load.assert_not_called()

    def test_legacy_development_credentials_require_an_explicit_location(self):
        environment = {'BRON_DEV_USER': 'local@scp.nl', 'BRON_DEV_INHERIT_API_KEY': '1'}
        with patch.dict(os.environ, environment, clear=True), patch('dotenv.load_dotenv'):
            with self.assertRaisesRegex(ValueError, 'BRON_DEV_API_ENV_FILE'):
                runpy.run_path(str(ROOT/'run.py'))

    def test_explicit_development_credential_file_works_outside_repository(self):
        fake = types.ModuleType('backend.app')
        fake.create_app = lambda: 'app'
        original = Path.cwd()
        try:
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder) / 'development.env'
                source.write_text('LLM_BINDING_API_KEY=synthetic-development-key\n')
                environment = {'BRON_DEV_USER': 'local@scp.nl', 'BRON_DEV_INHERIT_API_KEY': '1',
                               'BRON_DEV_API_ENV_FILE': str(source)}
                with patch.dict(os.environ, environment, clear=True), patch('dotenv.load_dotenv'), patch.dict('sys.modules', {'backend.app': fake}):
                    os.chdir(folder)
                    result = runpy.run_path(str(ROOT/'run.py'))
                    self.assertEqual(result['app'], 'app')
                    self.assertEqual(os.environ['BRON_SHARED_API_KEY'], 'synthetic-development-key')
        finally:
            os.chdir(original)
