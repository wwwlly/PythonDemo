"""任务生命周期：持久化真实 FDM ID、状态监控和完成后的结果校验。"""
import asyncio
import logging
import time
from pathlib import Path

from core.download_request import DownloadRequest
from core.downloader import verify_completed_file
from core.fdm_client import FDMClient, FDMIntegrationError
from utils.file_utils import check_space
from utils.secure_tasks import load_task, update_task


async def run_task(root: Path, config: dict, task_id: str, action: str,
                   logger: logging.Logger) -> dict:
    task = load_task(root, task_id)
    request = DownloadRequest(**task["request"])
    destination = Path(task["destination"])
    client = FDMClient(Path(config["fdm"]["executable"]))
    quit_fdm = action == "status"
    try:
        if action == "submit":
            if task.get("fdm_id") or task["state"] != "prepared_not_submitted":
                raise FDMIntegrationError("任务已提交或结果不确定，请查询/恢复原任务，不要重复创建")
            FDMClient.native_download(request)  # 启动 FDM 前检查认证信息是否完整可传递。
            destination.mkdir(parents=True, exist_ok=True)
            check_space(destination, request.expected_size)
        elif not task.get("fdm_id"):
            raise FDMIntegrationError("该任务尚无确认的 FDM ID，不能查询或恢复")
        await client.open(root)
        if action == "submit":
            update_task(root, task_id, state="submission_uncertain")
            fdm_id = await client.submit(request, destination, start=True)
            update_task(root, task_id, fdm_id=fdm_id, state="submitted")
            logger.info("已提交 FDM，任务 ID：%s；FDM ID：%s", task_id, fdm_id)
        else:
            fdm_id = task["fdm_id"]
            if action == "resume":
                await client.retry(fdm_id)
                update_task(root, task_id, state="resumed")
        if action == "status":
            result = await client.status(fdm_id)
            # 查询不主动暂停/退出仍在运行的任务。
            quit_fdm = not result["running"]
            return result
        deadline = time.monotonic() + config["download_timeout"] / 1000
        last_log = 0
        while time.monotonic() < deadline:
            status = await client.status(fdm_id)
            if status["has_error"] or status["missing_files"]:
                update_task(root, task_id, state="failed", last_status=status)
                raise FDMIntegrationError("FDM 报告下载失败；任务已保留，可尝试恢复原任务")
            if status["finished"] and not any(status[k] for k in ("building", "merging", "checking")):
                filename = status["filename"]
                target = (destination / filename).resolve()
                if target.parent != destination.resolve():
                    raise FDMIntegrationError("FDM 最终文件路径越界")
                # 可信大小以页面为准；未知时使用 FDM 返回的远端大小。
                expected = request.expected_size
                if expected is None and status["size"] > 0:
                    expected = status["size"]
                try:
                    size = verify_completed_file(target, expected, request.sha256)
                except Exception as exc:
                    update_task(root, task_id, state="validation_failed", error_type=type(exc).__name__)
                    raise
                update_task(root, task_id, state="completed", last_status=status, file_size=size, output=str(target))
                logger.info("FDM 下载完成且校验通过：%s；%s 字节", target, size)
                quit_fdm = True
                return status
            if time.monotonic() - last_log >= 5:
                progress = status["progress_percent"]
                logger.info("FDM ID %s：已下载 %s / %s 字节；progress_percent=%s",
                            fdm_id, status["bytes_downloaded"], status["size"],
                            "null" if progress is None else f"{progress:.1f}")
                last_log = time.monotonic()
            await asyncio.sleep(1)
        update_task(root, task_id, state="monitor_timeout")
        raise FDMIntegrationError("监控超时；FDM 任务已保留，文件可能仍在下载，不会重复提交")
    except BaseException as exc:
        latest = load_task(root, task_id)
        if latest.get("fdm_id") and latest["state"] in {"submitted", "resumed"}:
            update_task(root, task_id, state="monitor_interrupted" if isinstance(exc, asyncio.CancelledError) else "monitor_failed",
                        error_type=type(exc).__name__)
        # Ctrl-C/超时仅停止监控；不删除 FDM 分段任务。
        raise
    finally:
        await client.close(quit_fdm=quit_fdm)
