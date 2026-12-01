import logging
from datetime import datetime
from pathlib import Path

from core.browser import browser_page
from core.nextcloud import open_share, capture_download_request
from utils.secure_tasks import save_task
from utils.file_utils import validate_file


async def save_diagnostics(page, root: Path, logger: logging.Logger) -> None:
    directory = root / "screenshots"
    directory.mkdir(parents=True, exist_ok=True)
    prefix = directory / datetime.now().strftime("failure_%Y%m%d_%H%M%S_%f")
    try:
        await page.screenshot(
            path=str(prefix.with_suffix(".png")), full_page=True,
            mask=[page.locator("input")], timeout=10000,
        )
    except Exception:
        logger.exception("保存异常截图失败（浏览器可能已经退出）")
    try:
        # 不保存 Cookie、表单值和脚本中的页面令牌。
        html = await page.evaluate("""() => {
            const clone = document.documentElement.cloneNode(true);
            clone.querySelectorAll('script,input,textarea').forEach(e => e.remove());
            return clone.outerHTML;
        }""")
        prefix.with_suffix(".html").write_text(html, encoding="utf-8")
    except Exception:
        logger.exception("保存异常 DOM 失败")


async def download_share(url: str, code: str | None, config: dict,
                         root: Path, logger: logging.Logger, *, prepare_only: bool = True) -> str:
    """准备 FDM 任务，返回本地任务 ID；不将准备成功误报为下载完成。"""
    if not prepare_only:
        raise ValueError("请分两步调用：先准备请求，再用 core.fdm_tasks.run_task 显式提交")
    destination = Path(config["download_dir"])
    if not destination.is_absolute():
        destination = root / destination
    destination.mkdir(parents=True, exist_ok=True)
    # 准备请求不触碰 FDM；否则 native 握手可能提前启动普通界面，
    # 导致随后无法加载实际下载所需的控制适配器。
    async with browser_page(root, headless=config["headless"], timeout=config["timeout"], download_dir=destination) as page:
        try:
            shared = await open_share(page, url, code, config["timeout"], logger)
            request = await capture_download_request(page, shared, config["timeout"])
            task_id = save_task(root, request, destination, "prepared_not_submitted")
            logger.info("已捕获并加密保存请求，任务 ID：%s；未下载文件", task_id)
            return task_id
        except Exception as exc:
            # 认证请求的底层错误有可能含原始请求头，不输出异常消息。
            logger.error("准备 FDM 任务失败，异常类型：%s", type(exc).__name__)
            await save_diagnostics(page, root, logger)
            raise


def verify_completed_file(path: Path, expected_size: int | None, sha256: str | None = None) -> int:
    """仅供未来已确认 FDM completed 状态后调用，不能用于推断任务状态。"""
    import hashlib
    import re
    size = validate_file(path, expected_size)
    if sha256:
        if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
            raise ValueError("SHA256 格式无效")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest.lower() != sha256.lower():
            raise ValueError("SHA256 校验失败")
    return size
