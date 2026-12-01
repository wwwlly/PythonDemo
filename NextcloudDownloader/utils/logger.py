import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(root: Path) -> logging.Logger:
    directory = root / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("nextcloud_downloader")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        file_handler = RotatingFileHandler(
            directory / "download.log", maxBytes=5_000_000,
            backupCount=3, encoding="utf-8",
        )
        for handler in (logging.StreamHandler(), file_handler):
            handler.setFormatter(formatter)
            logger.addHandler(handler)
    return logger
