import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

from playwright.async_api import async_playwright


@asynccontextmanager
async def browser_page(root: Path, *, headless: bool, timeout: int, download_dir: Path):
    # 支持项目内安装，避免要求修改系统目录；仍尊重用户显式设置。
    if (root / ".browsers").exists():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(root / ".browsers"))
    with tempfile.TemporaryDirectory(prefix=".browser-", dir=download_dir) as temporary:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                channel="chromium", headless=headless, downloads_path=temporary,
            )
            try:
                # Playwright 只负责认证和捕获请求，不允许它接管文件下载。
                context = await browser.new_context(accept_downloads=False, service_workers="block")
                page = await context.new_page()
                page.set_default_timeout(timeout)
                page.set_default_navigation_timeout(timeout)
                yield page
            finally:
                await browser.close()
