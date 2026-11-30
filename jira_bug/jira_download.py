"""Download all attachments of a Jira Data Center issue safely."""
import argparse
import os
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

import requests

JIRA_BASE_URL = "https://tmecjira.pjt.nedl.com.cn"
DEFAULT_DOWNLOAD_ROOT = r"D:\workspace_ai\log"
CHUNK_SIZE = 1024 * 1024
ISSUE_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_]*-\d+\Z")
REDIRECT_CODES = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5
STALE_PART_SECONDS = 24 * 60 * 60


def format_size(size):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.2f} {unit}"
        size /= 1024


def safe_filename(name):
    name = name.replace("\\", "/").split("/")[-1]
    if (not name or name in (".", "..") or
            re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or
            name.endswith((" ", ".")) or
            re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", name)):
        raise ValueError(f"不安全或不兼容 Windows 的附件文件名: {name!r}")
    return name


def unique_path(folder, filename):
    original = Path(filename)
    candidate = folder / filename
    number = 1
    while candidate.exists():
        candidate = folder / f"{original.stem}_{number}{original.suffix}"
        number += 1
    return candidate


def effective_port(parsed):
    """Return the explicit port, or the scheme's default port."""
    if parsed.port is not None:
        return parsed.port
    if parsed.scheme.lower() == "https":
        return 443
    if parsed.scheme.lower() == "http":
        return 80
    return None


def same_jira_origin(url):
    """Only the exact Jira origin (scheme + host + effective port) may receive PAT."""
    base = urlparse(JIRA_BASE_URL)
    target = urlparse(url)
    return (
        target.scheme.lower() == base.scheme.lower()
        and target.hostname == base.hostname
        and effective_port(target) == effective_port(base)
    )


def checked_jira_url(url):
    full_url = urljoin(JIRA_BASE_URL.rstrip("/") + "/", url)
    if not same_jira_origin(full_url):
        raise ValueError("URL 与 Jira 服务器不同源，拒绝发送 Token")
    return full_url


def open_download_response(session, url, params=None):
    """Follow redirects manually; PAT is sent only to the same Jira host."""
    current = checked_jira_url(url)
    for redirect_count in range(MAX_REDIRECTS + 1):
        response = session.get(
            current,
            params=params if redirect_count == 0 else None,
            stream=True,
            timeout=(30, 300),
            allow_redirects=False,
        )
        if response.status_code not in REDIRECT_CODES:
            response.raise_for_status()
            return response

        location = response.headers.get("Location")
        response.close()
        if not location:
            raise ValueError("Jira 返回重定向，但没有 Location 响应头")

        next_url = urljoin(current, location)
        target = urlparse(next_url)
        if not same_jira_origin(next_url):
            raise ValueError(
                f"重定向到不同源 {target.netloc!r}，为避免 Token 泄露已停止请求"
            )
        current = next_url

    raise ValueError(f"附件重定向次数超过 {MAX_REDIRECTS} 次")


def cleanup_stale_parts(folder):
    """Remove only our hidden .part files older than 24 hours."""
    cutoff = time.time() - STALE_PART_SECONDS
    for part in folder.glob(".jira_download_*.part"):
        try:
            if part.is_file() and part.stat().st_mtime < cutoff:
                part.unlink()
                print(f"清理过期临时文件: {part.name}")
        except OSError as exc:
            print(f"警告：无法清理临时文件 {part}: {exc}")


def fetch_issue(session, issue_key):
    url = f"{JIRA_BASE_URL}/rest/api/2/issue/{quote(issue_key)}"
    with open_download_response(
        session,
        url,
        params={"fields": "summary,attachment"},
    ) as response:
        return response.json()


def download_attachment(session, attachment, folder):
    filename = safe_filename(attachment["filename"])
    url = checked_jira_url(attachment["content"])
    part = folder / f".jira_download_{uuid.uuid4().hex}.part"
    written = 0

    try:
        with open_download_response(session, url) as response:
            raw_size = response.headers.get("Content-Length")
            try:
                expected = int(raw_size) if raw_size else None
                if expected is not None and expected < 0:
                    expected = None
            except (ValueError, TypeError):
                expected = None

            # Content-Length is used only for progress display. It is not used
            # as an integrity check because transfer/content encoding or proxies
            # can make it differ from the bytes yielded by iter_content().
            with part.open("xb") as output:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue
                    output.write(chunk)
                    written += len(chunk)
                    if expected:
                        percent = min(written / expected * 100, 100.0)
                        print(f"\r  {filename}: {percent:.1f}%", end="", flush=True)

        # Move the completed temporary file into place. The generated target
        # name avoids overwriting an existing same-name attachment.
        target = unique_path(folder, filename)
        os.replace(part, target)

        print(f"\n  保存成功: {target} ({format_size(written)})")
        return True

    except (requests.exceptions.RequestException, OSError, ValueError, KeyError) as exc:
        print(f"\n  下载失败: {filename}: {exc}")
        return False
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError as exc:
            print(f"  警告：临时文件清理失败 {part}: {exc}")


def main():
    parser = argparse.ArgumentParser(description="下载 Jira Issue 的全部附件")
    parser.add_argument("issue", nargs="?", help="例如 MPWCDC-13130")
    parser.add_argument(
        "--output",
        default=os.getenv("JIRA_DOWNLOAD_ROOT", DEFAULT_DOWNLOAD_ROOT),
        help=r"下载根目录，默认 D:\workspace_ai\log",
    )
    args = parser.parse_args()

    issue = (args.issue or input("请输入 Jira Issue Key: ")).strip().upper()
    if not ISSUE_PATTERN.fullmatch(issue):
        parser.error("Issue Key 格式不正确，例如 MPWCDC-13130")

    token = os.getenv("JIRA_TOKEN")
    if not token:
        parser.error("请先设置 JIRA_TOKEN 环境变量")

    folder = Path(args.output).expanduser() / issue
    session = requests.Session()
    session.cert = (
        r".\jira_cert\client.crt",
        r".\jira_cert\client.key",
    )
    session.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})

    try:
        data = fetch_issue(session, issue)
        attachments = data.get("fields", {}).get("attachment") or []
        print(f"Issue: {issue}\n标题: {data.get('fields', {}).get('summary', '')}\n附件数: {len(attachments)}")
        if not attachments:
            return 0

        folder.mkdir(parents=True, exist_ok=True)
        cleanup_stale_parts(folder)

        success = failure = 0
        for index, attachment in enumerate(attachments, 1):
            print(f"[{index}/{len(attachments)}] {attachment.get('filename', '<无文件名>')}")
            try:
                ok = download_attachment(session, attachment, folder)
            except (ValueError, KeyError) as exc:
                print(f"  附件跳过: {exc}")
                ok = False
            success += bool(ok)
            failure += not ok

        print(f"\n下载结束：成功 {success}，失败 {failure}\n目录：{folder.resolve()}")
        return 1 if failure else 0

    except requests.exceptions.HTTPError as exc:
        body = exc.response.text[:1000].strip() if exc.response is not None else ""
        print(f"Jira 请求失败：HTTP {exc.response.status_code}（检查 PAT、Issue 权限和地址）", file=sys.stderr)
        if body:
            print(f"Jira 返回：{body}", file=sys.stderr)
        return 1
    except (requests.exceptions.RequestException, OSError, ValueError) as exc:
        print(f"Jira 访问或目录操作失败：{exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
