import asyncio
import logging
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.async_api import Locator, Page
from core.download_request import DownloadRequest


class ShareError(RuntimeError):
    pass


class AuthenticationError(ShareError):
    pass


@dataclass
class SharedFile:
    name: str
    size: int | None
    download: Locator


async def visible_first(locator: Locator) -> Locator | None:
    for index in range(await locator.count()):
        candidate = locator.nth(index)
        if await candidate.is_visible():
            return candidate
    return None


async def find_file(page: Page) -> SharedFile | None:
    # 下列定位来自真实站点 DOM：每个文件对应 tr[data-file][data-size]。
    rows = page.locator("tr[data-file]")
    files = []
    for index in range(await rows.count()):
        row = rows.nth(index)
        link = await visible_first(row.locator('a[href*="/download"]'))
        if link:
            raw_size = await row.get_attribute("data-size")
            files.append(SharedFile(
                await row.get_attribute("data-file") or "download",
                int(raw_size) if raw_size and raw_size.isdigit() else None,
                link,
            ))
    if len(files) > 1:
        raise ShareError("分享包含多个文件；第一阶段仅支持单文件，请使用单文件分享")
    if files:
        return files[0]
    # 文件夹列表异步加载时不抢先选择“下载所有文件”，避免变成 ZIP 打包下载。
    if await page.locator("table").count():
        return None
    # 兼容单文件分享和中英文下载按钮；只使用页面真实存在且可见的元素。
    link = await visible_first(page.get_by_role("link", name=re.compile(r"^(下载|Download)(所有文件| all files)?", re.I)))
    if link is None:
        link = await visible_first(page.get_by_role("button", name=re.compile(r"^(下载|Download)$", re.I)))
    if link:
        heading = await visible_first(page.locator("h1"))
        return SharedFile(await heading.inner_text() if heading else "download", None, link)
    return None


async def open_share(page: Page, url: str, code: str | None,
                     timeout: int, logger: logging.Logger) -> SharedFile:
    logger.info("正在打开 Nextcloud 分享页面")
    response = await page.goto(url, wait_until="domcontentloaded")
    # 分享路径本身也是访问凭据，不在日志中输出完整链接。
    logger.info("当前站点：%s", urlsplit(page.url).hostname)
    if response and response.status >= 400:
        raise ShareError(f"分享页面访问失败，HTTP {response.status}")
    submitted = False
    deadline = asyncio.get_running_loop().time() + timeout / 1000
    while asyncio.get_running_loop().time() < deadline:
        shared_file = await find_file(page)
        if shared_file:
            logger.info("%s，识别到文件：%s", "密码验证成功" if submitted else "已进入分享页", shared_file.name)
            return shared_file
        password = await visible_first(page.locator('input[type="password"]'))
        body = await page.locator("body").inner_text()
        if re.search(r"(密码错误|密码不正确|取件码错误|wrong password|incorrect password|password is incorrect)", body, re.I):
            raise AuthenticationError("取件码验证失败")
        if re.search(r"(分享不存在|共享不存在|分享已过期|共享已过期|share (?:not found|has expired)|page (?:not|could not be) found)", body, re.I):
            raise ShareError("分享链接不存在或已过期")
        if password and not submitted:
            if not code:
                raise AuthenticationError("分享需要取件码，请通过 --code 或交互提示提供")
            logger.info("检测到密码输入框，正在提交验证")
            await password.fill("")
            # 实测本站通过键盘事件启用提交按钮，单独 fill 不足以启用。
            await password.press_sequentially(code)
            submit = await visible_first(page.locator("#password-submit"))
            if submit:
                await submit.click()
            else:
                await password.press("Enter")
            submitted = True
        await asyncio.sleep(0.2)
    if submitted:
        raise AuthenticationError("提交取件码后未进入下载页；请检查错误截图和 DOM")
    raise ShareError("未识别到密码输入框或下载按钮；请检查截图和 DOM")


async def capture_download_request(page: Page, shared: SharedFile, timeout: int) -> DownloadRequest:
    """点击真实 DOM 链接，拦截并中止 GET 请求；不接收文件响应/文件内容。"""
    href = await shared.download.get_attribute("href")
    if not href:
        raise ShareError("当前分享不是可核对的直接下载链接，拒绝猜测下载请求")
    from urllib.parse import urljoin
    target = urljoin(page.url, href)
    origin = urlsplit(page.url)
    parsed = urlsplit(target)
    if (parsed.scheme, parsed.netloc) != (origin.scheme, origin.netloc):
        raise ShareError("下载链接跨站，尚未验证认证信息传递规则，停止准备")
    if parsed.scheme not in {"http", "https"}:
        raise ShareError("不支持的下载链接类型")
    captured = asyncio.get_running_loop().create_future()

    async def intercept(route):
        request = route.request
        try:
            if request.url != target:
                if not captured.done():
                    captured.set_exception(ShareError("点击后出现未核对的请求，已阻止网络传输"))
                return
            headers = await request.all_headers()
            result = DownloadRequest(target, request.method, headers, shared.name, shared.size)
            if not captured.done():
                captured.set_result(result)
        except Exception as exc:
            if not captured.done():
                captured.set_exception(exc)
        finally:
            await route.abort("blockedbyclient")

    # 捕获期间所有新请求均阻止，避免页面脚本改写链接后意外下载。
    await page.context.route("**/*", intercept)
    try:
        # click 可能因主动拦截导航抛出错误；仅已捕获请求时接受此特定结果。
        from playwright.async_api import Error as PlaywrightError
        try:
            await shared.download.click(timeout=timeout)
        except PlaywrightError:
            if not captured.done():
                raise
        return await asyncio.wait_for(captured, timeout / 1000)
    finally:
        await page.context.unroute("**/*", intercept)
        if not captured.done():
            captured.cancel()
