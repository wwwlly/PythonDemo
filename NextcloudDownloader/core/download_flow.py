"""一条命令协调认证、准备任务、FDM 提交与结果校验。"""
import logging
from pathlib import Path

from core.downloader import download_share
from core.fdm_tasks import run_task


async def download_url(url: str, code: str | None, config: dict,
                       root: Path, logger: logging.Logger, *, prepare_only: bool = False):
    task_id = await download_share(url, code, config, root, logger)
    if prepare_only:
        return task_id
    logger.info("认证完成，自动提交 FDM；任务 ID：%s", task_id)
    return await run_task(root, config, task_id, "submit", logger)
