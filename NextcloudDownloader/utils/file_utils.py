import re
import shutil
from pathlib import Path


def safe_filename(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).rstrip(" .")
    if not name or name in {".", ".."}:
        raise ValueError("下载文件名无效")
    if name.split(".")[0].upper() in {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }:
        name = "_" + name
    return name


def check_space(directory: Path, expected_size: int | None) -> None:
    if expected_size is not None and shutil.disk_usage(directory).free < expected_size:
        raise OSError("下载目录磁盘空间不足")


def validate_file(path: Path, expected_size: int | None) -> int:
    size = path.stat().st_size
    if size <= 0:
        raise ValueError("下载文件为空")
    if expected_size is not None and size != expected_size:
        raise ValueError(f"文件大小不匹配：实际 {size}，页面标注 {expected_size} 字节")
    return size
