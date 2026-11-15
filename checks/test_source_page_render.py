"""An uncached source page must render with the declared runtime dependencies."""
import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

from cryptography.fernet import Fernet
import httpx
from PIL import Image
from pypdf import PdfWriter

from backend.app import create_app
from backend.config import Settings
from backend.runtime import DatabaseCatalog


class SourcePageRenderTest(unittest.IsolatedAsyncioTestCase):
    async def test_uncached_pdf_page_renders_and_then_uses_cached_png(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'publicaties').mkdir()
            original = root / 'publicaties/report.pdf'
            writer = PdfWriter()
            writer.add_blank_page(width=200, height=300)
            writer.write(original)
            digest = hashlib.sha256(original.read_bytes()).hexdigest()
            catalog = DatabaseCatalog(root, [{
                'id':1, 'title':'Source page fixture', 'filename':'report.pdf', 'folder':'',
                'sha256':digest, 'storage_path':'publicaties/report.pdf', 'status':'processed',
                'metadata':{'pages':1, 'origin':'upload'},
            }], {}, 1)
            store = Mock()
            store.register = AsyncMock(side_effect=lambda principal: principal)
            runtime = Mock()
            runtime.snapshot = AsyncMock(return_value=SimpleNamespace(root=root, catalog=catalog))
            settings = Settings(database_url='postgresql://unused', encryption_key=Fernet.generate_key().decode(),
                                data_dir=root, dev_user='test@scp.nl', allowed_hosts=('testserver',))
            with patch('backend.app.Store', return_value=store), patch('backend.app.Runtime', return_value=runtime):
                app = create_app(settings, start_workers=False)
            # ASGI transport exercises the real route/render function; no server,
            # database connection, ingestion worker or provider call is started.
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://testserver') as client:
                route = '/api/collections/9db687fc-320a-4e75-95d9-b7a5fe8c09e0/bronpagina/1/1'
                response = await client.get(route)
                self.assertEqual(response.status_code, 200, response.text[:100] if response.status_code != 200 else '')
                self.assertEqual(response.headers['content-type'], 'image/png')
                with Image.open(BytesIO(response.content)) as image:
                    self.assertEqual(image.size, (360, 540))
                cache = next((root / 'previews').glob('*.png'))
                timestamp = cache.stat().st_mtime_ns
                repeated = await client.get(route)
                self.assertEqual(repeated.content, response.content)
                self.assertEqual(cache.stat().st_mtime_ns, timestamp)
                self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(), digest)
