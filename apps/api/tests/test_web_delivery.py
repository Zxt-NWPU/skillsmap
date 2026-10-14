"""Compiled SPA routes preserve API errors and cannot traverse source files."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from skillsmap.api.web_delivery import install_frontend


class WebDeliveryTests(unittest.TestCase):
    def test_static_history_and_api_boundaries(self):
        with TemporaryDirectory() as directory:
            root=Path(directory);(root/'index.html').write_text('compiled UI',encoding='utf-8')
            (root/'assets').mkdir();(root/'assets/app.js').write_text('test',encoding='utf-8')
            app=FastAPI()
            @app.get('/api/v1/health')
            def health():return {'status':'ok'}
            install_frontend(app,root)
            with TestClient(app) as client:
                self.assertEqual(client.get('/').text,'compiled UI')
                self.assertEqual(client.get('/history').text,'compiled UI')
                self.assertEqual(client.get('/assets/app.js').text,'test')
                self.assertEqual(client.get('/api/v1/health').json(),{'status':'ok'})
                self.assertEqual(client.get('/api/v1/missing').status_code,404)
                self.assertEqual(client.get('/assets/missing.js').status_code,404)
                self.assertEqual(client.get('/%2e%2e/secret.py').status_code,404)
                self.assertEqual(client.get('/api').status_code,404)

    def test_missing_build_cannot_silently_start(self):
        with TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError):install_frontend(FastAPI(),directory)
