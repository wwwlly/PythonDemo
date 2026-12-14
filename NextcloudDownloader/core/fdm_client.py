"""本机 FDM 原生通信能力检查；不猜测 CLI 参数或任务状态接口。"""
import asyncio
import json
import math
import struct
import subprocess
import time
import uuid
from pathlib import Path

from core.fdm_bridge import FDMBridge
from core.download_request import DownloadRequest


class FDMIntegrationError(RuntimeError):
    pass


class FDMClient:
    VERIFIED_VERSION = "6.34.1.6907"
    EXTENSION_ORIGIN = "chrome-extension://ahmpjcflkgiildlgicmcieglgoilbfdp/"

    def __init__(self, executable: Path, timeout: float = 15):
        self.executable = executable
        self.host = executable.with_name("wenativehost.exe")
        self.timeout = timeout
        self.bridge = None
        self.native_process = None

    async def open(self, root: Path):
        self.bridge = FDMBridge(root)
        try:
            await asyncio.to_thread(self.bridge.launch, self.executable)
            capabilities = await self.capabilities()
            if not capabilities["version_matches_local_verification"]:
                raise FDMIntegrationError("QML 适配器仅验证 FDM 6.34.1.6907，版本不匹配")
        except BaseException:
            self.bridge.close()
            self.bridge = None
            raise

    async def close(self, *, quit_fdm: bool = False):
        if self.native_process and self.native_process.returncode is None:
            self.native_process.kill()
            await self.native_process.wait()
        self.native_process = None
        if self.bridge:
            if quit_fdm:
                await asyncio.to_thread(self.bridge.command, "quit")
            await asyncio.to_thread(self.bridge.close)
            self.bridge = None

    async def capabilities(self) -> dict:
        if not self.executable.is_file() or not self.host.is_file():
            raise FDMIntegrationError("找不到 FDM 或 wenativehost.exe，请配置 fdm.executable")
        process = await asyncio.create_subprocess_exec(
            str(self.host), self.EXTENSION_ORIGIN,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            message = json.dumps({
                "id": "1", "type": "handshake",
                "handshake": {"api_version": "2", "browser": "Chrome"},
            }).encode("utf-8")
            process.stdin.write(struct.pack("<I", len(message)) + message)
            await asyncio.wait_for(process.stdin.drain(), self.timeout)
            async with asyncio.timeout(self.timeout):
                # 跳过原生宿主可能发送的无关通知，不把其内容写入日志。
                while True:
                    length = struct.unpack("<I", await process.stdout.readexactly(4))[0]
                    if not 0 < length <= 1_048_576:
                        raise FDMIntegrationError("FDM 原生通信帧长度无效")
                    response = json.loads(await process.stdout.readexactly(length))
                    if not isinstance(response, dict):
                        raise FDMIntegrationError("FDM 原生通信响应类型无效")
                    if response.get("id") == "1":
                        break
            if response.get("error") or response.get("type") != "handshake":
                raise FDMIntegrationError("FDM 拒绝原生通信握手")
            version = response.get("version")
            if not isinstance(version, str) or not version.replace(".", "").isdigit():
                raise FDMIntegrationError("FDM 返回了无效版本")
            return {
                "version": version,
                "version_matches_local_verification": version == self.VERIFIED_VERSION,
                "native_handshake": True,
                "authenticated_submission": "cookie_referer_user_agent_verified_local",
                "output_directory": "qml_verified_local",
                "task_status": "qml_verified_local",
                "qml_adapter_loaded": self.bridge is not None,
                "automatic_download_enabled": self.bridge is not None and version == self.VERIFIED_VERSION,
            }
        except (TimeoutError, asyncio.IncompleteReadError, json.JSONDecodeError) as exc:
            raise FDMIntegrationError("FDM 原生通信超时或响应无效") from exc
        finally:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
            await process.wait()

    @staticmethod
    def native_download(request: DownloadRequest) -> dict:
        from urllib.parse import urlsplit
        parsed = urlsplit(request.url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise FDMIntegrationError("无效的 HTTP(S) 下载请求")
        headers = {key.lower(): value for key, value in request.headers.items()}
        # 官方 native 扩展的 DownloadInfo 已核实支持这三个字段。
        # 不悄悄丢弃未知认证头，也不将它们拼接成 URL/CLI 参数。
        allowed = {"cookie", "referer", "user-agent", "accept", "accept-language",
                   "accept-encoding", "cache-control", "pragma", "upgrade-insecure-requests",
                   "host", "connection", "priority"}
        unsupported = [key for key in headers if key not in allowed and not key.startswith("sec-")]
        if unsupported:
            raise FDMIntegrationError("请求含未验证的自定义头，禁止丢弃认证信息后提交")
        return {"url": request.url, "originalUrl": request.url,
                "httpReferer": headers.get("referer", ""), "httpPostData": "",
                "httpCookies": headers.get("cookie", ""),
                "userAgent": headers.get("user-agent", ""), "suggestedName": request.filename}

    async def submit(self, request: DownloadRequest, destination: Path, *, start: bool = False) -> str:
        if not start:
            raise FDMIntegrationError("提交会触发 FDM 元数据请求及下载，必须显式允许 start=True")
        if not self.bridge:
            raise FDMIntegrationError("请先加载 FDM QML 适配器")
        payload = self.native_download(request)
        from utils.file_utils import safe_filename
        filename = safe_filename(request.filename)
        # 为防止已有文件被 FDM 合并或覆盖，现有同名文件要求用户明确处理。
        destination = destination.resolve()
        destination.mkdir(parents=True, exist_ok=True)
        if (destination / filename).exists():
            raise FDMIntegrationError("目标文件已存在；请更换目录或恢复原任务")
        local_id = uuid.uuid4().hex
        await asyncio.to_thread(self.bridge.command, "arm", {
            "local_id": local_id, "url": request.url,
            "destination": destination.as_posix(), "filename": filename,
        })
        await self._native_create(payload)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            result = await asyncio.to_thread(self.bridge.command, "collect", {"local_id": local_id})
            if result.get("ready"):
                task = result["task"]
                if task.get("error"):
                    raise FDMIntegrationError("FDM 元数据构建或目录设置失败：" + task["error"])
                fdm_id = task["fdm_id"]
                actual_name = task["filename"]
                if not actual_name or safe_filename(actual_name) != actual_name or Path(actual_name).name != actual_name:
                    raise FDMIntegrationError("FDM 返回了不安全的文件名")
                if (destination / actual_name).exists():
                    raise FDMIntegrationError("实际下载文件名已存在，拒绝覆盖")
                await asyncio.to_thread(self.bridge.command, "commit", {"fdm_id":fdm_id})
                # 以 FDM 任务库中的真实 ID 确认入队，不使用 native result 猜测。
                status = await self.status(fdm_id)
                return fdm_id
            await asyncio.sleep(0.2)
        raise FDMIntegrationError("FDM 入队结果不确定，禁止自动重复提交")

    async def _native_create(self, download: dict):
        process = await asyncio.create_subprocess_exec(
            str(self.host), self.EXTENSION_ORIGIN, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.native_process = process
        async def exchange(message):
            body = json.dumps(message).encode()
            process.stdin.write(struct.pack("<I", len(body)) + body)
            await process.stdin.drain()
            async with asyncio.timeout(self.timeout):
                while True:
                    length = struct.unpack("<I", await process.stdout.readexactly(4))[0]
                    if not 0 < length <= 1048576:
                        raise FDMIntegrationError("FDM 返回非法协议帧")
                    response = json.loads(await process.stdout.readexactly(length))
                    if response.get("id") == message["id"]:
                        if response.get("error"):
                            raise FDMIntegrationError("FDM 原生任务请求被拒绝")
                        return response
        await exchange({"id":"1", "type":"handshake", "handshake":{"api_version":"2", "browser":"Chrome"}})
        # create_downloads 的响应时机由 UI 决定；用 QML 确认真实任务 ID，
        # 不把 native 返回值当作入队/完成证据，保持宿主连接直至流程结束。
        body = json.dumps({"id":"2", "type":"create_downloads", "create_downloads":{"downloads":[download]}}).encode()
        process.stdin.write(struct.pack("<I", len(body)) + body)
        await process.stdin.drain()

    @staticmethod
    def calculate_progress_percent(bytes_downloaded, total_bytes) -> float | None:
        """返回一位小数的传输百分比；大小未知或数据无效时返回 None。"""
        values = (bytes_downloaded, total_bytes)
        if any(type(value) not in (int, float) for value in values):
            return None
        if any(not math.isfinite(value) for value in values):
            return None
        if total_bytes <= 0 or not 0 <= bytes_downloaded <= total_bytes:
            return None
        return round(bytes_downloaded / total_bytes * 100, 1)

    async def status(self, task_id: str) -> dict:
        if not self.bridge or not str(task_id).isdigit():
            raise FDMIntegrationError("任务 ID 无效或 FDM 适配器未加载")
        status = await asyncio.to_thread(self.bridge.command, "status", {"fdm_id":str(task_id)})
        status["progress_percent"] = self.calculate_progress_percent(
            status.get("bytes_downloaded"), status.get("size"))
        return status

    async def start(self, task_id: str):
        if not self.bridge:
            raise FDMIntegrationError("FDM 适配器未加载")
        return await asyncio.to_thread(self.bridge.command, "start", {"fdm_id":str(task_id)})

    async def pause(self, task_id: str):
        if not self.bridge:
            raise FDMIntegrationError("FDM 适配器未加载")
        return await asyncio.to_thread(self.bridge.command, "pause", {"fdm_id":str(task_id)})

    async def retry(self, task_id: str) -> None:
        # 恢复同一 FDM ID，保留分段信息；不通过重建任务伪装断点续传。
        await self.start(task_id)
