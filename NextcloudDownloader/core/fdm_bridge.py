"""FDM 官方 --qurl 扩展入口的当前用户本地适配器。"""
import json
import queue
import secrets
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class FDMBridge:
    def __init__(self, root: Path):
        self.root = root
        self.token = secrets.token_hex(32)
        self.commands = queue.Queue()
        self.results = {}
        self.lock = threading.Lock()
        self.ready = threading.Event()
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass  # HTTP body/认证令牌不能进入普通日志。

            def authorized(self):
                return (self.headers.get("Authorization") == "Bearer " + bridge.token
                        and self.headers.get("Host") == f"127.0.0.1:{bridge.server.server_port}"
                        and self.headers.get("Origin") in (None, "null"))

            def respond(self, value):
                body = json.dumps(value).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if not self.authorized() or self.path != "/command":
                    self.send_error(403)
                    return
                try:
                    command = bridge.commands.get_nowait()
                except queue.Empty:
                    command = {}
                self.respond(command)

            def do_POST(self):
                if not self.authorized() or self.path not in {"/result", "/ready"}:
                    self.send_error(403)
                    return
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 1_048_576:
                        raise ValueError()
                    data = json.loads(self.rfile.read(size))
                    if self.path == "/ready":
                        bridge.ready.set()
                    else:
                        with bridge.lock:
                            bridge.results[data["id"]] = data
                except (ValueError, KeyError):
                    self.send_error(400)
                    return
                self.respond({"ok": True})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.process = None
        self.qml = None

    def launch(self, executable: Path):
        directory = self.root / "tasks"
        directory.mkdir(exist_ok=True)
        self.qml = directory / f"fdm_bridge_{uuid.uuid4().hex}.qml"
        template = (self.root / "core" / "fdm_bridge.qml").read_text(encoding="utf-8")
        template = template.replace("__ENDPOINT__", json.dumps(f"http://127.0.0.1:{self.server.server_port}"))
        template = template.replace("__TOKEN__", json.dumps(self.token))
        self.qml.write_text(template, encoding="utf-8")
        self.process = subprocess.Popen(
            [str(executable), "--qurl", self.qml.as_uri()],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if not self.ready.wait(15):
            raise RuntimeError("FDM 适配器未加载，请从托盘完全退出已有 FDM 后重试")

    def command(self, op: str, data: dict | None = None, timeout: float = 30) -> dict:
        command_id = uuid.uuid4().hex
        self.commands.put({"id": command_id, "op": op, "data": data or {}})
        import time
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with self.lock:
                result = self.results.pop(command_id, None)
            if result is not None:
                if result.get("error"):
                    # QML 仅返回固定错误代码，不包含原始请求信息。
                    raise RuntimeError("FDM 适配器操作失败：" + result["error"])
                return result.get("result", {})
            time.sleep(0.05)
        raise TimeoutError("FDM 适配器操作超时；禁止盲目重复提交")

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        if self.qml:
            self.qml.unlink(missing_ok=True)
