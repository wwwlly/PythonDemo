from __future__ import annotations

import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import unquote, urlparse


CHUNK_SIZE = 1024 * 1024
STALE_TEMP_SECONDS = 24 * 60 * 60


def sanitize_filename(filename: str) -> str:
    filename = unquote(filename)
    filename = Path(filename).name

    filename = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "_", filename)
    filename = filename.strip().rstrip(".")

    if not filename:
        filename = "attachment"

    return filename


def ensure_unique_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix

    index = 1

    while True:
        candidate = path.with_name(
            f"{stem}_{index}{suffix}"
        )

        if not candidate.exists():
            return candidate

        index += 1


def cleanup_stale_temp_files(output_dir: Path) -> None:
    now = time.time()

    for path in output_dir.glob(".jira_download_*.part"):
        try:
            age = now - path.stat().st_mtime

            if age >= STALE_TEMP_SECONDS:
                path.unlink()
        except OSError:
            pass


def _safe_target_path(
    output_dir: Path,
    filename: str,
) -> Path:
    output_dir = output_dir.resolve()

    safe_name = sanitize_filename(filename)
    target = (output_dir / safe_name).resolve()

    if target.parent != output_dir:
        raise RuntimeError(
            f"Unsafe attachment filename: {filename}"
        )

    return ensure_unique_path(target)


def download_attachment(
    client,
    attachment: dict,
    output_dir: Path,
) -> Path:
    content_url = attachment.get("content")

    if not content_url:
        raise RuntimeError(
            "Attachment has no content URL"
        )

    filename = attachment.get("filename")

    if not filename:
        filename = Path(
            urlparse(content_url).path
        ).name or "attachment"

    target = _safe_target_path(
        output_dir,
        filename,
    )

    part_file = output_dir / (
        f".jira_download_{uuid.uuid4().hex}.part"
    )

    print(f"Downloading: {filename}")

    response = None

    try:
        response = client.safe_get(
            content_url,
            stream=True,
        )

        response.raise_for_status()

        content_length = response.headers.get(
            "Content-Length"
        )

        total = (
            int(content_length)
            if content_length
            and content_length.isdigit()
            else None
        )

        downloaded = 0

        with part_file.open("wb") as fp:
            for chunk in response.iter_content(
                chunk_size=CHUNK_SIZE
            ):
                if not chunk:
                    continue

                fp.write(chunk)
                downloaded += len(chunk)

                if total:
                    percent = downloaded * 100 / total
                    print(
                        f"\r  {percent:6.2f}% "
                        f"({downloaded}/{total})",
                        end="",
                        flush=True,
                    )

        if total:
            print()

        os.replace(part_file, target)

        print(f"Saved: {target}")

        return target

    except Exception:
        try:
            part_file.unlink(missing_ok=True)
        except OSError:
            pass

        raise

    finally:
        if response is not None:
            response.close()


def download_attachments(
    client,
    attachments: list[dict],
    output_dir: Path,
) -> list[Path]:
    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    cleanup_stale_temp_files(output_dir)

    downloaded_files: list[Path] = []

    for attachment in attachments:
        path = download_attachment(
            client,
            attachment,
            output_dir,
        )

        downloaded_files.append(path)

    return downloaded_files