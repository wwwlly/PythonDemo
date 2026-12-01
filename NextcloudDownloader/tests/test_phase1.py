import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.async_api import async_playwright

from core.nextcloud import AuthenticationError, ShareError, find_file, open_share
from main import ROOT, RedactingFormatter, load_config
from utils.file_utils import check_space, safe_filename, validate_file


class FileTests(unittest.TestCase):
    def test_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.bin"
            path.write_bytes(b"abc")
            self.assertEqual(validate_file(path, 3), 3)
            with self.assertRaises(ValueError):
                validate_file(path, 4)
            path.write_bytes(b"")
            with self.assertRaises(ValueError):
                validate_file(path, None)

    def test_space(self):
        with patch("utils.file_utils.shutil.disk_usage") as usage:
            usage.return_value.free = 2
            with self.assertRaises(OSError):
                check_space(ROOT, 3)

    def test_filename(self):
        self.assertNotIn("/", safe_filename("../bad.exe"))
        self.assertEqual(safe_filename("CON.txt"), "_CON.txt")

    def test_config(self):
        self.assertFalse(load_config(ROOT / "config.json")["headless"])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps({"timeout": 0}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(path)

    def test_secret_redaction(self):
        formatter = RedactingFormatter(["example-secret"])
        record = logging.LogRecord("test", 40, "", 0, "example-secret failed", (), None)
        self.assertNotIn("example-secret", formatter.format(record))


class DomTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".browsers"))
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(channel="chromium", headless=True)
        self.page = await self.browser.new_page()
        self.page.set_default_timeout(1500)
        self.logger = logging.getLogger("test")

    async def asyncTearDown(self):
        await self.browser.close()
        await self.playwright.stop()

    async def route_html(self, html, status=200):
        await self.page.route("**/*", lambda route: route.fulfill(status=status, body=html, content_type="text/html"))

    async def test_password_keyboard_events(self):
        # 只有 keyup 才启用按钮，模拟真实 Nextcloud 的观察结果；不触发任何下载。
        await self.route_html('''<input id="password" type="password"
            onkeyup="document.getElementById('password-submit').disabled=false">
            <input id="password-submit" type="submit" disabled onclick="document.body.innerHTML=
            '&lt;table&gt;&lt;tr data-file=sample.bin data-size=3&gt;&lt;td&gt;&lt;a href=/download&gt;sample.bin&lt;/a&gt;&lt;/td&gt;&lt;/tr&gt;&lt;/table&gt;'">''')
        result = await open_share(self.page, "https://fixture.invalid/share", "test-code", 2000, self.logger)
        self.assertEqual(result.name, "sample.bin")
        self.assertEqual(result.size, 3)

    async def test_wrong_password(self):
        await self.route_html("<body>密码错误<input type=password></body>")
        with self.assertRaises(AuthenticationError):
            await open_share(self.page, "https://fixture.invalid/share", "x", 500, self.logger)

    async def test_expired_link(self):
        await self.route_html("not found", status=404)
        with self.assertRaisesRegex(ShareError, "HTTP 404"):
            await open_share(self.page, "https://fixture.invalid/share", None, 500, self.logger)

    async def test_changed_structure(self):
        await self.route_html("<body>Unknown page layout</body>")
        with self.assertRaisesRegex(ShareError, "未识别"):
            await open_share(self.page, "https://fixture.invalid/share", None, 300, self.logger)

    async def test_multiple_files(self):
        await self.page.set_content('''<table>
            <tr data-file="a"><td><a href="/download?a">a</a></td></tr>
            <tr data-file="b"><td><a href="/download?b">b</a></td></tr>
            </table>''')
        with self.assertRaisesRegex(ShareError, "多个文件"):
            await find_file(self.page)


if __name__ == "__main__":
    unittest.main()
