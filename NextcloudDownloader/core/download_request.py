"""下载引擎无关的请求描述；认证数据禁止进入 repr/普通日志。"""
from dataclasses import dataclass, field


@dataclass
class DownloadRequest:
    url: str = field(repr=False)
    method: str
    headers: dict[str, str] = field(repr=False)
    filename: str
    expected_size: int | None
    sha256: str | None = None

    def __post_init__(self):
        if self.method != "GET":
            raise ValueError("当前仅支持 GET 下载，不丢弃 POST 请求体后继续提交")
