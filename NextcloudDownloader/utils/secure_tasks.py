"""使用 Windows 当前用户 DPAPI 保存认证请求，不创建明文 Cookie 文件。"""
import ctypes
import json
import os
import uuid
from ctypes import wintypes
from dataclasses import asdict
from pathlib import Path

from core.download_request import DownloadRequest


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def protect(data: bytes, *, decrypt: bool = False) -> bytes:
    if os.name != "nt":
        raise RuntimeError("认证任务存储要求 Windows DPAPI，不允许回退到明文")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise OSError("Windows DPAPI 处理任务数据失败")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel.LocalFree(result.data)


def save_task(root: Path, request: DownloadRequest, destination: Path, state: str) -> str:
    directory = root / "tasks"
    directory.mkdir(parents=True, exist_ok=True)
    task_id = uuid.uuid4().hex
    payload = {"request": asdict(request), "destination": str(destination), "state": state}
    encrypted = protect(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    # 整个任务加密，包括分享 URL；不把令牌写入旁置 JSON 元数据。
    with (directory / f"{task_id}.task").open("xb") as stream:
        stream.write(encrypted)
    return task_id


def load_task(root: Path, task_id: str) -> dict:
    if len(task_id) != 32 or any(c not in "0123456789abcdef" for c in task_id):
        raise ValueError("无效任务 ID")
    return json.loads(protect((root / "tasks" / f"{task_id}.task").read_bytes(), decrypt=True))


def update_task(root: Path, task_id: str, **changes) -> dict:
    payload = load_task(root, task_id)
    payload.update(changes)
    encrypted = protect(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    directory = root / "tasks"
    temporary = directory / (uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(encrypted)
        temporary.replace(directory / (task_id + ".task"))
    finally:
        temporary.unlink(missing_ok=True)
    return payload
