"""Collection copying must preserve sources and leave unrelated local state alone."""
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('bron_collection_copy', ROOT / 'scripts/copy_collection.py')
copy = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = copy
spec.loader.exec_module(copy)


def digest(value):
    return hashlib.sha256(value).hexdigest()


def transaction():
    return AsyncMock()


class CollectionFileTest(unittest.TestCase):
    def test_media_windows_paths_normalize_without_changing_identity(self):
        self.assertEqual(copy.safe_relative(r'media_store\pages\doc02-p019.png'), PurePosixPath('media_store/pages/doc02-p019.png'))
        self.assertEqual(copy.safe_relative('publicaties/report.pdf'), PurePosixPath('publicaties/report.pdf'))

    def test_rejects_absolute_traversal_and_alternate_stream_paths(self):
        for value in ['/tmp/source.pdf', r'C:\source.pdf', r'\\host\share\source.pdf', '../source.pdf', r'publicaties\..\source.pdf', 'publicaties/source.pdf:stream', '', 'publicaties//source.pdf']:
            with self.subTest(path=value), self.assertRaises(copy.CopyError):
                copy.safe_relative(value)

    def test_manifest_excludes_private_audits_and_legacy_index_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            allowed = {'publicaties/report.pdf':b'pdf bytes', 'evidence_store/provenance.json':b'{}', 'media_store/pages/doc01-p001.png':b'png bytes', 'previews/1-1-hash.png':b'preview'}
            excluded = {'audit/private-user/answer.json':b'private answer', 'catalogue/registry.json':b'legacy', 'inputs/report.txt':b'text', 'files/unreviewed.pdf':b'other'}
            for name, content in (allowed | excluded).items():
                path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(content)
            self.assertEqual(copy.file_manifest(root), {name:digest(content) for name,content in allowed.items()})

    def test_manifest_rejects_linked_source_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / 'publicaties/report.pdf'; source.parent.mkdir(); source.write_bytes(b'pdf')
            original = Path.is_symlink
            with patch.object(Path, 'is_symlink', lambda path: path == source or original(path)):
                with self.assertRaisesRegex(copy.CopyError, 'links/junctions'):
                    copy.file_manifest(root)

    def test_pdf_and_media_checks_accept_matching_windows_path(self):
        documents = [{'storage_path':r'publicaties\report.pdf','sha256':digest(b'pdf')}]
        payload = {'fragments':[{'image':r'media_store\pages\doc01-p001.png','image_sha256':digest(b'png')}]}
        manifest = {'publicaties/report.pdf':digest(b'pdf'),'media_store/pages/doc01-p001.png':digest(b'png')}
        copy.verify_files(documents, [{'payload':payload}], manifest)
        copy.verify_files(documents, [{'payload':json.dumps(payload)}], manifest)

    def test_pdf_hash_mismatch_or_missing_pdf_blocks_copy(self):
        documents = [{'storage_path':'publicaties/report.pdf','sha256':digest(b'expected')}]
        for manifest in [{}, {'publicaties/report.pdf':digest(b'changed')}]:
            with self.subTest(manifest=manifest), self.assertRaisesRegex(copy.CopyError, 'PDF'):
                copy.verify_files(documents, [], manifest)

    def test_non_original_upload_is_rejected_instead_of_silently_omitted(self):
        with self.assertRaisesRegex(copy.CopyError, 'original PDF collection'):
            copy.verify_files([{'storage_path':'files/upload.pdf','sha256':digest(b'pdf')}], [], {'files/upload.pdf':digest(b'pdf')})

    def test_missing_wrong_hash_or_outside_media_image_blocks_copy(self):
        for path, expected, manifest in [
            ('media_store/pages/page.png', digest(b'png'), {}),
            ('media_store/pages/page.png', digest(b'png'), {'media_store/pages/page.png':digest(b'changed')}),
            ('audit/answer.png', digest(b'png'), {'audit/answer.png':digest(b'png')})]:
            with self.subTest(path=path, manifest=manifest), self.assertRaisesRegex(copy.CopyError, 'media image'):
                copy.verify_files([], [{'payload':{'fragments':[{'image':path,'image_sha256':expected}]}}], manifest)

    def test_existing_target_files_are_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'collection'; target.mkdir()
            existing = target / 'do-not-delete.txt'; existing.write_bytes(b'user contents')
            with self.assertRaisesRegex(copy.CopyError, 'not empty'):
                copy.ensure_empty_directory(target)
            self.assertEqual(existing.read_bytes(), b'user contents')

    def test_missing_or_empty_target_directory_is_allowed(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'collection'
            copy.ensure_empty_directory(target)
            self.assertFalse(target.exists())
            target.mkdir(); copy.ensure_empty_directory(target)
            self.assertEqual(list(target.iterdir()), [])

    def test_copy_detects_source_changes_after_preflight(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); source = root / 'source'; source.mkdir()
            document = source / 'publicaties/report.pdf'; document.parent.mkdir(); document.write_bytes(b'original')
            manifest = copy.file_manifest(source)
            document.write_bytes(b'changed after review')
            with self.assertRaisesRegex(copy.CopyError, 'SHA-256'):
                copy.copy_files(source, root / 'staging', manifest)
            self.assertEqual(document.read_bytes(), b'changed after review')


class CollectionTransferTest(unittest.IsolatedAsyncioTestCase):
    def make_connection(self):
        result = AsyncMock()
        result.transaction = Mock(side_effect=lambda **kwargs: transaction())
        return result

    def endpoints(self, root):
        return (
            copy.Endpoint(root / 'source.env', root / 'source-data', {'BRON_DATABASE_URL':'postgresql://source-user:source-secret@localhost/source'}),
            copy.Endpoint(root / 'target.env', root / 'target-data', {'BRON_DATABASE_URL':'postgresql://target-user:target-secret@localhost/target'}),
        )

    def plan(self):
        return {'collection':str(copy.DEFAULT_COLLECTION), 'source_database':'source', 'target_database':'target',
                'source_counts':{'documents':10,'chunks':565}, 'target_counts_before':{'documents':0},
                'embedding_api_base':'https://api.openai.com/v1', 'embedding_model':'text-embedding-3-small',
                'embedding_dimensions':1536, 'files':{'publicaties/report.pdf':digest(b'pdf')}, 'file_bytes':3}

    async def test_default_dry_run_uses_readonly_transactions_and_never_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); source, target = self.endpoints(root)
            source_db, target_db = self.make_connection(), self.make_connection()
            with patch.object(copy.asyncpg, 'connect', AsyncMock(side_effect=[source_db,target_db])), \
                 patch.object(copy, 'preflight', AsyncMock(return_value=self.plan())) as preflight, \
                 patch.object(copy, 'copy_files') as files, patch.object(copy, 'private_json') as receipt:
                result = await copy.transfer(source, target)
            self.assertEqual(result['mode'], 'dry-run')
            self.assertEqual(result['source_files'], 1)
            source_db.transaction.assert_called_once_with(isolation='repeatable_read',readonly=True)
            target_db.transaction.assert_called_once_with(readonly=True)
            preflight.assert_awaited_once()
            source_db.execute.assert_not_awaited(); target_db.execute.assert_not_awaited()
            source_db.copy_from_query.assert_not_awaited(); target_db.copy_to_table.assert_not_awaited()
            files.assert_not_called(); receipt.assert_not_called()
            source_db.close.assert_awaited_once(); target_db.close.assert_awaited_once()
            self.assertFalse(target.data_dir.exists())
            self.assertNotIn('secret', json.dumps(result))

    async def test_apply_preflight_failure_never_stages_or_changes_records(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); source, target = self.endpoints(root)
            source_db, target_db = self.make_connection(), self.make_connection()
            with patch.object(copy.asyncpg, 'connect', AsyncMock(side_effect=[source_db,target_db])), \
                 patch.object(copy, 'preflight', AsyncMock(side_effect=copy.CopyError('Target is not empty'))), \
                 patch.object(copy, 'copy_files') as files, patch.object(copy, 'private_json') as receipt:
                with self.assertRaisesRegex(copy.CopyError, 'not empty'):
                    await copy.transfer(source, target, apply=True)
            target_db.copy_to_table.assert_not_awaited(); source_db.copy_from_query.assert_not_awaited()
            files.assert_not_called(); receipt.assert_not_called()
            self.assertFalse(target.data_dir.exists())
            source_db.close.assert_awaited_once(); target_db.close.assert_awaited_once()

    async def test_query_leases_count_uses_actual_global_lease_schema(self):
        connection = self.make_connection(); connection.fetchval.return_value = 0
        result = await copy.table_counts(connection, copy.DEFAULT_COLLECTION)
        queries = [call.args[0] for call in connection.fetchval.call_args_list]
        leases = [query for query in queries if 'query_leases' in query]
        self.assertEqual(len(leases), 1)
        self.assertNotIn('collection_id', leases[0])
        self.assertIn('query_leases', result)


if __name__ == '__main__':
    unittest.main()
