import hashlib
import logging
import os
import tempfile
import unittest
from pathlib import Path

from playwright.async_api import async_playwright

from core.download_request import DownloadRequest
from core.downloader import verify_completed_file
from core.fdm_client import FDMClient, FDMIntegrationError
from core.nextcloud import capture_download_request, find_file
from main import ROOT
from utils.secure_tasks import load_task, save_task


class FDMTests(unittest.IsolatedAsyncioTestCase):
    def test_native_payload_preserves_authentication(self):
        request = DownloadRequest("https://fixture.invalid/file", "GET", {
            "Cookie":"session=synthetic", "Referer":"https://fixture.invalid/share", "User-Agent":"test",
        }, "file.bin", 3)
        payload = FDMClient.native_download(request)
        self.assertEqual(payload["httpCookies"], "session=synthetic")
        self.assertEqual(payload["httpReferer"], "https://fixture.invalid/share")
        self.assertEqual(payload["userAgent"], "test")

    def test_unsupported_auth_header_is_rejected(self):
        request = DownloadRequest("https://fixture.invalid/file", "GET", {"Authorization":"Bearer synthetic"}, "f", 3)
        with self.assertRaises(FDMIntegrationError):
            FDMClient.native_download(request)

    async def test_fail_closed(self):
        client = FDMClient(Path("fdm.exe"))
        request = DownloadRequest("https://example.invalid/file", "GET", {"cookie": "secret"}, "file", 3)
        self.assertNotIn("secret", repr(request))
        self.assertNotIn("example.invalid", repr(request))
        with self.assertRaises(FDMIntegrationError):
            await client.submit(request, Path("downloads"))
        with self.assertRaises(FDMIntegrationError):
            await client.status("anything")

    async def test_capture_blocks_request_and_preserves_auth(self):
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".browsers"))
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(channel="chromium", headless=True)
            try:
                context = await browser.new_context(accept_downloads=False, service_workers="block")
                await context.add_cookies([{"name": "session", "value": "synthetic-cookie", "url": "https://fixture.invalid"}])
                await context.set_extra_http_headers({"X-Test-Auth": "synthetic-token"})
                page = await context.new_page()
                html = '<table><tr data-file="test.bin" data-size="3"><td><a href="/download?file=test">test</a></td></tr></table>'
                await page.route("https://fixture.invalid/share", lambda route: route.fulfill(body=html, content_type="text/html"))
                await page.goto("https://fixture.invalid/share")
                shared = await find_file(page)
                result = await capture_download_request(page, shared, 3000)
                self.assertEqual(result.method, "GET")
                self.assertEqual(result.headers["cookie"], "session=synthetic-cookie")
                self.assertEqual(result.headers["x-test-auth"], "synthetic-token")
                self.assertEqual(result.expected_size, 3)
            finally:
                await browser.close()


class TaskTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows DPAPI only")
    def test_encrypted_task_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            request = DownloadRequest("https://fixture.invalid/secret", "GET", {"cookie": "synthetic-cookie"}, "a.bin", 3)
            task_id = save_task(root, request, root, "prepared_not_submitted")
            raw = (root / "tasks" / f"{task_id}.task").read_bytes()
            self.assertNotIn(b"synthetic-cookie", raw)
            task = load_task(root, task_id)
            self.assertEqual(task["request"]["headers"]["cookie"], "synthetic-cookie")
            self.assertEqual(task["state"], "prepared_not_submitted")

    def test_verify_sha256(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "file"
            path.write_bytes(b"abc")
            self.assertEqual(verify_completed_file(path, 3, hashlib.sha256(b"abc").hexdigest()), 3)
            with self.assertRaisesRegex(ValueError, "SHA256"):
                verify_completed_file(path, 3, "0" * 64)

    def test_reject_post(self):
        with self.assertRaises(ValueError):
            DownloadRequest("https://fixture.invalid", "POST", {}, "file", None)

    def test_reject_task_path_traversal(self):
        with self.assertRaises(ValueError):
            load_task(ROOT, "../config.json")
