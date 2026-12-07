import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import package_hosting


class ReleasePackageTests(unittest.TestCase):
    def test_downloaded_source_keeps_launchers_and_docs_without_private_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            contents = {
                'run.py': '# application',
                'start_bron.py': '# Python launcher',
                'stop_bron.py': '# Python stop',
                'backend/pipeline/pilot_queries.py': '# answer pipeline',
                'backend/static/source-viewer.html': '<main>source</main>',
                'config/pilot-defaults.json': '{}',
                'Start-BRON.vbs': "' launcher",
                'Start-Local.cmd': '@echo off',
                'scripts/local_starter.py': '# bootstrap',
                'scripts/Start-Local.ps1': '# entry',
                'docs/GETTING_STARTED.md': '# guide',
                'webui/index.html': '<main>BRON</main>',
                'webui/assets/app.js': 'console.info("BRON")',
                '.env.example': 'BRON_SHARED_API_KEY=',
                '.env.starter': 'private settings',
                'var/original.txt': 'private document',
                'archive/legacy-workspace/secrets/api-key.txt': 'private historical key',
                'local-tools/postgres/data.txt': 'private machine data',
                'secrets/demo.env': 'private demo configuration',
                'scripts/.env.local': 'private settings',
                'ui/node_modules/module/index.js': 'dependency',
                'checks/runtime/trace.json': 'private trace',
                'checks/test_example.py': '# regression',
            }
            for name, content in contents.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding='utf-8')
            result = package_hosting.package(package_hosting.source_files(root), root)
            with zipfile.ZipFile(result['archive']) as archive:
                names = set(archive.namelist())
                for name in ['start_bron.py', 'stop_bron.py', 'backend/pipeline/pilot_queries.py',
                             'backend/static/source-viewer.html', 'config/pilot-defaults.json',
                             'Start-BRON.vbs', 'Start-Local.cmd', 'scripts/local_starter.py',
                             'scripts/Start-Local.ps1', 'docs/GETTING_STARTED.md', '.env.example']:
                    self.assertIn(name, names)
                for name in ['.env.starter', 'var/original.txt', 'scripts/.env.local',
                             'archive/legacy-workspace/secrets/api-key.txt',
                             'local-tools/postgres/data.txt', 'secrets/demo.env',
                             'ui/node_modules/module/index.js', 'checks/runtime/trace.json']:
                    self.assertNotIn(name, names)
                manifest = json.loads(archive.read('manifest.sha256.json'))
                self.assertEqual(set(manifest), names - {'manifest.sha256.json'})
                for name, digest in manifest.items():
                    self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)

    def test_explicit_private_file_is_rejected_even_if_tracked(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'webui').mkdir()
            (root / 'webui/index.html').write_text('BRON')
            path = root / '.env.starter'
            path.write_text('private')
            with self.assertRaisesRegex(ValueError, 'Private or linked'):
                package_hosting.package([path], root)

    def test_missing_web_build_fails_before_creating_archive(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(FileNotFoundError, 'Build ui/'):
                package_hosting.package([], root)
            self.assertFalse((root / 'dist').exists())


if __name__ == '__main__':
    unittest.main()
