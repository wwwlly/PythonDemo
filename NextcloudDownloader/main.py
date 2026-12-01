import argparse
import asyncio
import getpass
import json
import logging
from pathlib import Path
from urllib.parse import urlsplit

from core.download_flow import download_url
from core.fdm_client import FDMClient, FDMIntegrationError
from core.fdm_tasks import run_task
from utils.logger import setup_logger

ROOT = Path(__file__).resolve().parent


def load_config(path: Path) -> dict:
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict):
        raise ValueError("配置必须是 JSON 对象")
    for key in ("timeout", "download_timeout"):
        if type(config.get(key)) is not int or config[key] <= 0:
            raise ValueError(f"{key} 必须是正整数（毫秒）")
    if type(config.get("headless")) is not bool:
        raise ValueError("headless 必须是布尔值")
    if not isinstance(config.get("download_dir"), str) or not config["download_dir"].strip():
        raise ValueError("download_dir 必须是非空路径")
    if config.get("retry_count", 0) != 0:
        raise ValueError("第一阶段未实现自动重试，请设置 retry_count 为 0")
    if not isinstance(config.get("fdm"), dict) or not isinstance(config["fdm"].get("executable"), str):
        raise ValueError("请配置 fdm.executable 为本机 fdm.exe 的完整路径")
    return config


def main() -> int:
    parser = argparse.ArgumentParser(description="Nextcloud → FDM 下载工具（FDM 6.34.1.6907 适配器）")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fdm-doctor", action="store_true", help="仅检查 FDM 原生通信，不创建下载任务")
    mode.add_argument("--prepare-only", action="store_true", help="仅捕获并加密保存请求，不提交下载")
    mode.add_argument("--submit-task", metavar="ID", help="将已准备任务提交 FDM，必须同时使用 --start")
    mode.add_argument("--resume-task", metavar="ID", help="恢复原 FDM 任务，必须同时使用 --start")
    mode.add_argument("--task-status", metavar="ID", help="读取任务在 FDM 中的真实状态")
    parser.add_argument("--start", action="store_true", help="明确允许 FDM 发起请求并实际下载文件")
    parser.add_argument("--url", help="Nextcloud 分享链接")
    parser.add_argument("--code", help="取件码；不指定时安全提示输入")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    parser.add_argument("--download-dir", help="覆盖配置中的下载目录")
    parser.add_argument("--headless", action="store_true", help="隐藏浏览器")
    args = parser.parse_args()
    if (args.submit_task or args.resume_task) and not args.start:
        parser.error("提交/恢复会真正下载文件，必须显式加 --start；仅准备请求请使用 --prepare-only")
    if args.start and not (args.submit_task or args.resume_task):
        parser.error("--start 只能与 --submit-task 或 --resume-task 一起使用")
    logger = setup_logger(ROOT)
    try:
        config = load_config(args.config)
        if args.fdm_doctor:
            result = asyncio.run(FDMClient(Path(config["fdm"]["executable"])).capabilities())
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.submit_task or args.resume_task or args.task_status:
            if args.url or args.code or args.download_dir:
                parser.error("已有任务使用加密记录的 URL/目录；若需修改，请重新准备任务")
            task_id = args.submit_task or args.resume_task or args.task_status
            action = "submit" if args.submit_task else "resume" if args.resume_task else "status"
            result = asyncio.run(run_task(ROOT, config, task_id, action, logger))
            if action == "status":
                print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        url = args.url or config.get("url")
        parsed = urlsplit(url or "")
        if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("请通过 --url 或本地配置提供有效的 HTTP(S) 分享链接")
        code = args.code or config.get("code")
        if code is not None and not isinstance(code, str):
            raise ValueError("本地配置中的 code 必须为字符串")
        if code is None:
            code = getpass.getpass("取件码（无密码分享直接回车）：") or None
        # Playwright 异常可能包含操作参数，日志格式化阶段统一脱敏。
        for handler in logger.handlers:
            handler.setFormatter(RedactingFormatter([code, url]))
        if args.download_dir:
            config["download_dir"] = args.download_dir
        if args.headless:
            config["headless"] = True
        logger.info("开始准备请求" if args.prepare_only else "开始自动认证并通过 FDM 下载")
        asyncio.run(download_url(url, code, config, ROOT, logger, prepare_only=args.prepare_only))
        return 0
    except KeyboardInterrupt:
        logger.error("任务已由用户取消")
        return 130
    except FDMIntegrationError as exc:
        logger.error("%s", exc)
        return 1
    except Exception as exc:
        logger.error("任务失败（%s）；请检查 logs/download.log 和 screenshots", type(exc).__name__)
        return 1


class RedactingFormatter(logging.Formatter):
    def __init__(self, secrets):
        super().__init__("%(asctime)s %(levelname)s %(message)s")
        self.secrets = [value for value in secrets if value]

    def format(self, record):
        text = super().format(record)
        for secret in self.secrets:
            text = text.replace(secret, "[REDACTED]")
        return text


if __name__ == "__main__":
    raise SystemExit(main())
