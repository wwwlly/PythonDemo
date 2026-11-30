import argparse
import json
import os
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests


# ============================================================
# 固定配置
# ============================================================

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIR / "jira_config.json"

CHUNK_SIZE = 1024 * 1024  # 1 MiB
REQUEST_TIMEOUT = (10, 120)
PART_FILE_MAX_AGE = timedelta(hours=24)
MAX_REDIRECTS = 5

ISSUE_KEY_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9_]*-\d+$"
)

# 需要重点写入 issue.md 的 Jira 字段
IMPORTANT_FIELDS = [
    "Step",
    "Bug摘出车种",
    "Responsible Company",
    "BugRank",
    "再现率",
    "FunctionType",
    "TestType",
    "Environment",
    "TestSteps",
    "RecoveryCondition",
    "Block",
]


# ============================================================
# 基础工具
# ============================================================

def die(message: str, code: int = 1):
    print(f"[ERROR] {message}", file=sys.stderr)
    sys.exit(code)


# ============================================================
# 读取配置
# ============================================================

def load_config() -> dict:
    if not CONFIG_FILE.is_file():
        die(
            f"配置文件不存在: {CONFIG_FILE}\n"
            "请创建 jira_config.json"
        )

    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as f:
            config = json.load(f)

    except json.JSONDecodeError as exc:
        die(f"配置文件 JSON 格式错误: {exc}")

    except OSError as exc:
        die(f"无法读取配置文件: {exc}")

    required = [
        "jira_base_url",
        "jira_token",
        "client_cert",
        "client_key",
        "output_root",
    ]

    missing = [
        key
        for key in required
        if not config.get(key)
    ]

    if missing:
        die(
            "配置文件缺少配置项: "
            + ", ".join(missing)
        )

    return config


CONFIG = load_config()

JIRA_BASE_URL = str(
    CONFIG["jira_base_url"]
).rstrip("/")

JIRA_TOKEN = str(
    CONFIG["jira_token"]
)

CLIENT_CERT = Path(
    CONFIG["client_cert"]
).expanduser()

CLIENT_KEY = Path(
    CONFIG["client_key"]
).expanduser()

DEFAULT_OUTPUT_ROOT = Path(
    CONFIG["output_root"]
).expanduser()


# ============================================================
# URL 安全检查
# ============================================================

def effective_port(parsed):
    try:
        if parsed.port is not None:
            return parsed.port
    except ValueError:
        return None

    scheme = parsed.scheme.lower()

    if scheme == "https":
        return 443

    if scheme == "http":
        return 80

    return None


def is_same_jira_origin(url: str) -> bool:
    """
    只允许访问和 Jira Base URL 相同的：
        scheme
        hostname
        port

    防止重定向到其他服务器时泄露：
        Jira PAT
        客户端证书
    """

    try:
        base = urlparse(JIRA_BASE_URL)
        target = urlparse(url)

        return (
            target.scheme.lower() == base.scheme.lower()
            and
            (target.hostname or "").lower()
            == (base.hostname or "").lower()
            and
            effective_port(target)
            == effective_port(base)
        )

    except Exception:
        return False


def safe_get(
    session: requests.Session,
    url: str,
    *,
    stream: bool = False,
):
    """
    手动处理 HTTP Redirect。
    只允许重定向到同一个 Jira Origin。
    """

    current_url = url

    for _ in range(MAX_REDIRECTS + 1):

        if not is_same_jira_origin(current_url):
            raise RuntimeError(
                f"拒绝访问非 Jira 地址: {current_url}"
            )

        response = session.get(
            current_url,
            stream=stream,
            allow_redirects=False,
            timeout=REQUEST_TIMEOUT,
        )

        if response.status_code not in {
            301,
            302,
            303,
            307,
            308,
        }:
            return response

        location = response.headers.get("Location")

        if not location:
            response.close()

            raise RuntimeError(
                "服务器返回重定向，"
                "但没有提供 Location"
            )

        next_url = urljoin(
            current_url,
            location,
        )

        response.close()

        if not is_same_jira_origin(next_url):
            raise RuntimeError(
                "检测到 Jira 重定向到其他服务器，"
                f"已拒绝访问: {next_url}"
            )

        current_url = next_url

    raise RuntimeError(
        "Jira 重定向次数过多"
    )


# ============================================================
# 创建 Session
# ============================================================

def create_session() -> requests.Session:

    if not CLIENT_CERT.is_file():
        die(
            f"客户端证书不存在:\n"
            f"{CLIENT_CERT}"
        )

    if not CLIENT_KEY.is_file():
        die(
            f"客户端私钥不存在:\n"
            f"{CLIENT_KEY}"
        )

    session = requests.Session()

    session.headers.update({
        "Authorization": f"Bearer {JIRA_TOKEN}",
        "Accept": "application/json",
        "User-Agent": "jira-fetch/1.0",
    })

    # mTLS 客户端认证
    session.cert = (
        str(CLIENT_CERT),
        str(CLIENT_KEY),
    )

    return session


# ============================================================
# 获取 Issue
# ============================================================

def fetch_issue(
    session: requests.Session,
    issue_key: str,
) -> dict:

    url = (
        f"{JIRA_BASE_URL}"
        f"/rest/api/2/issue/"
        f"{issue_key}"
    )

    print(
        f"[INFO] 获取 Jira Issue: {issue_key}"
    )

    response = safe_get(
        session,
        url,
    )

    try:
        if response.status_code != 200:

            body = response.text[:2000]

            raise RuntimeError(
                f"获取 Issue 失败\n"
                f"HTTP: {response.status_code}\n"
                f"Response:\n{body}"
            )

        try:
            return response.json()

        except ValueError as exc:
            raise RuntimeError(
                f"Jira 返回内容不是有效 JSON: {exc}"
            )

    finally:
        response.close()


# ============================================================
# 获取 Jira 字段定义
# ============================================================

def fetch_field_definitions(
    session: requests.Session,
) -> dict:
    """
    获取 Jira 字段定义。

    返回：

        {
            "summary": "Summary",
            "description": "Description",
            "customfield_12345": "TestSteps",
            "customfield_12346": "再现率",
            ...
        }

    这样就不需要在脚本中写死 customfield_xxxxx。
    """

    url = (
        f"{JIRA_BASE_URL}"
        f"/rest/api/2/field"
    )

    print(
        "[INFO] 获取 Jira 字段定义..."
    )

    response = safe_get(
        session,
        url,
    )

    try:
        if response.status_code != 200:

            raise RuntimeError(
                "获取 Jira 字段定义失败\n"
                f"HTTP: {response.status_code}\n"
                f"Response:\n"
                f"{response.text[:2000]}"
            )

        try:
            data = response.json()

        except ValueError as exc:
            raise RuntimeError(
                "字段定义接口返回内容不是有效 JSON: "
                f"{exc}"
            )

    finally:
        response.close()

    result = {}

    for field in data:

        field_id = field.get("id")
        field_name = field.get("name")

        if field_id and field_name:
            result[field_id] = field_name

    print(
        "[INFO] Jira 字段数量: "
        f"{len(result)}"
    )

    return result


# ============================================================
# 获取全部评论
# ============================================================

def fetch_comments(
    session: requests.Session,
    issue_key: str,
) -> list:

    comments = []

    start_at = 0
    max_results = 100

    while True:

        url = (
            f"{JIRA_BASE_URL}"
            f"/rest/api/2/issue/"
            f"{issue_key}/comment"
            f"?startAt={start_at}"
            f"&maxResults={max_results}"
        )

        response = safe_get(
            session,
            url,
        )

        try:
            if response.status_code != 200:

                raise RuntimeError(
                    "获取评论失败\n"
                    f"HTTP: {response.status_code}\n"
                    f"Response:\n"
                    f"{response.text[:2000]}"
                )

            try:
                data = response.json()

            except ValueError as exc:
                raise RuntimeError(
                    "评论接口返回内容不是有效 JSON: "
                    f"{exc}"
                )

        finally:
            response.close()

        page = data.get(
            "comments",
            [],
        )

        comments.extend(page)

        total = data.get(
            "total",
            len(comments),
        )

        if not page:
            break

        start_at += len(page)

        if start_at >= total:
            break

    return comments


# ============================================================
# Jira 字段格式化
# ============================================================

def format_jira_value(value) -> str:
    """
    将 Jira API 返回的各种字段结构转换为适合 Markdown
    阅读的文本。
    """

    if value is None:
        return ""

    if isinstance(value, str):
        return value

    if isinstance(value, bool):
        return str(value)

    if isinstance(value, (int, float)):
        return str(value)

    if isinstance(value, list):

        values = [
            format_jira_value(item)
            for item in value
        ]

        values = [
            item
            for item in values
            if item
        ]

        return "\n".join(values)

    if isinstance(value, dict):

        # Jira Select List 等字段经常是：
        #
        # {
        #     "id": "...",
        #     "value": "台架"
        # }

        for key in (
            "value",
            "name",
            "displayName",
            "key",
        ):

            field_value = value.get(key)

            if field_value is not None:
                return str(field_value)

        # 对于无法识别的复杂字段，
        # 不直接丢弃，保留 JSON。
        return json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
        )

    return str(value)


def get_important_fields(
    issue: dict,
    field_definitions: dict,
) -> list:
    """
    根据 Jira 字段名称提取我们真正关心的 Bug 信息。

    不写死 customfield_xxxxx。
    """

    fields = (
        issue.get("fields")
        or {}
    )

    # 构造：
    #
    # {
    #     "TestSteps": value,
    #     "再现率": value,
    #     ...
    # }

    values_by_name = {}

    for field_id, value in fields.items():

        field_name = (
            field_definitions.get(
                field_id
            )
        )

        if field_name:
            values_by_name[
                field_name
            ] = value

    result = []

    for field_name in IMPORTANT_FIELDS:

        value = values_by_name.get(
            field_name
        )

        formatted = format_jira_value(
            value
        )

        # 空字段不写入 Markdown
        if formatted:

            result.append(
                (
                    field_name,
                    formatted,
                )
            )

    return result


# ============================================================
# 附件文件名处理
# ============================================================

def safe_filename(filename: str) -> str:
    """
    防止：

        ../../xxx
        C:\\xxx

    等路径穿越。
    """

    filename = Path(
        str(filename)
    ).name.strip()

    if not filename:
        filename = "attachment"

    return filename


def unique_target(
    folder: Path,
    filename: str,
) -> Path:
    """
    防止覆盖已有附件。

    例如：

        log.zip
        log_1.zip
        log_2.zip
    """

    target = folder / filename

    if not target.exists():
        return target

    path = Path(filename)

    stem = path.stem
    suffix = path.suffix

    index = 1

    while True:

        candidate = (
            folder
            / f"{stem}_{index}{suffix}"
        )

        if not candidate.exists():
            return candidate

        index += 1


# ============================================================
# 清理残留临时文件
# ============================================================

def cleanup_stale_part_files(
    folder: Path,
):

    now = datetime.now()

    for file in folder.glob(
        ".jira_download_*.part"
    ):

        try:
            mtime = datetime.fromtimestamp(
                file.stat().st_mtime
            )

            if (
                now - mtime
                > PART_FILE_MAX_AGE
            ):

                print(
                    "[INFO] 删除残留临时文件: "
                    f"{file.name}"
                )

                file.unlink()

        except OSError as exc:

            print(
                "[WARN] 无法清理临时文件 "
                f"{file}: {exc}"
            )


# ============================================================
# 下载单个附件
# ============================================================

def download_attachment(
    session: requests.Session,
    folder: Path,
    attachment: dict,
):

    filename = safe_filename(
        attachment.get(
            "filename",
            "attachment",
        )
    )

    content_url = attachment.get(
        "content"
    )

    if not content_url:

        print(
            "[WARN] 附件没有 Content URL: "
            f"{filename}"
        )

        return

    content_url = urljoin(
        JIRA_BASE_URL + "/",
        content_url,
    )

    target = unique_target(
        folder,
        filename,
    )

    part_file = (
        folder
        / (
            ".jira_download_"
            f"{uuid.uuid4().hex}"
            ".part"
        )
    )

    print(
        f"[DOWNLOAD] {filename}"
    )

    response = None

    try:

        response = safe_get(
            session,
            content_url,
            stream=True,
        )

        if response.status_code != 200:

            body = response.text[:1000]

            raise RuntimeError(
                f"下载失败: {filename}\n"
                f"HTTP: {response.status_code}\n"
                f"Response:\n{body}"
            )

        content_length = (
            response.headers.get(
                "Content-Length"
            )
        )

        total_size = None

        if content_length:

            try:
                total_size = int(
                    content_length
                )

            except ValueError:
                pass

        downloaded = 0

        with part_file.open(
            "wb"
        ) as output:

            for chunk in response.iter_content(
                chunk_size=CHUNK_SIZE
            ):

                if not chunk:
                    continue

                output.write(chunk)

                downloaded += len(chunk)

                if total_size:

                    percent = (
                        downloaded
                        * 100
                        / total_size
                    )

                    print(
                        "\r    "
                        f"{downloaded / 1024 / 1024:.1f} MB"
                        " / "
                        f"{total_size / 1024 / 1024:.1f} MB"
                        f" ({percent:.1f}%)",
                        end="",
                        flush=True,
                    )

        if total_size:
            print()

        # 当前设计针对单进程下载。
        os.replace(
            part_file,
            target,
        )

        print(
            f"[OK] {target}"
        )

    except (
        requests.exceptions.RequestException,
        OSError,
        RuntimeError,
    ) as exc:

        print(
            "[ERROR] 附件下载失败 "
            f"{filename}: {exc}",
            file=sys.stderr,
        )

        try:

            if part_file.exists():
                part_file.unlink()

        except OSError:
            pass

    finally:

        if response is not None:
            response.close()


# ============================================================
# 下载全部附件
# ============================================================

def download_all_attachments(
    session: requests.Session,
    issue: dict,
    folder: Path,
):

    fields = (
        issue.get("fields")
        or {}
    )

    attachments = (
        fields.get("attachment")
        or []
    )

    print(
        "[INFO] 附件数量: "
        f"{len(attachments)}"
    )

    for attachment in attachments:

        download_attachment(
            session,
            folder,
            attachment,
        )


# ============================================================
# Markdown 工具
# ============================================================

def get_display_name(user) -> str:

    if not user:
        return ""

    return (
        user.get("displayName")
        or user.get("name")
        or user.get("key")
        or ""
    )


def generate_markdown(
    issue: dict,
    comments: list,
    field_definitions: dict,
) -> str:

    fields = (
        issue.get("fields")
        or {}
    )

    key = issue.get(
        "key",
        "",
    )

    summary = (
        fields.get("summary")
        or ""
    )

    description = (
        fields.get("description")
        or ""
    )

    status = (
        (
            fields.get("status")
            or {}
        ).get("name")
        or ""
    )

    priority = (
        (
            fields.get("priority")
            or {}
        ).get("name")
        or ""
    )

    reporter = get_display_name(
        fields.get("reporter")
    )

    assignee = get_display_name(
        fields.get("assignee")
    )

    created = (
        fields.get("created")
        or ""
    )

    updated = (
        fields.get("updated")
        or ""
    )

    attachments = (
        fields.get("attachment")
        or []
    )

    important_fields = (
        get_important_fields(
            issue,
            field_definitions,
        )
    )

    # ========================================================
    # 基础信息
    # ========================================================

    lines = [
        f"# {key}",
        "",
        "## Summary",
        "",
        str(summary),
        "",
        "## Status",
        "",
        str(status),
        "",
        "## Priority",
        "",
        str(priority),
        "",
    ]

    # ========================================================
    # Bug 关键字段
    # ========================================================

    lines.extend([
        "## Bug Information",
        "",
    ])

    if important_fields:

        for field_name, value in important_fields:

            lines.extend([
                f"### {field_name}",
                "",
                value,
                "",
            ])

    else:

        lines.extend([
            "No important custom fields.",
            "",
        ])

    # ========================================================
    # Description
    # ========================================================

    lines.extend([
        "## Description",
        "",
        str(description),
        "",
        "## Reporter",
        "",
        reporter,
        "",
        "## Assignee",
        "",
        assignee,
        "",
        "## Created",
        "",
        str(created),
        "",
        "## Updated",
        "",
        str(updated),
        "",
    ])

    # ========================================================
    # Comments
    # ========================================================

    lines.extend([
        "## Comments",
        "",
    ])

    if comments:

        for comment in comments:

            author = get_display_name(
                comment.get("author")
            )

            created_at = (
                comment.get("created")
                or ""
            )

            body = (
                comment.get("body")
                or ""
            )

            lines.extend([
                f"### {author}",
                "",
                f"Time: {created_at}",
                "",
                str(body),
                "",
            ])

    else:

        lines.extend([
            "No comments.",
            "",
        ])

    # ========================================================
    # Attachments
    # ========================================================

    lines.extend([
        "## Attachments",
        "",
    ])

    if attachments:

        for attachment in attachments:

            filename = attachment.get(
                "filename",
                "attachment",
            )

            size = attachment.get(
                "size"
            )

            if size is not None:

                lines.append(
                    f"- {filename} "
                    f"({size} bytes)"
                )

            else:

                lines.append(
                    f"- {filename}"
                )

    else:

        lines.append(
            "No attachments."
        )

    lines.append("")

    return "\n".join(lines)


# ============================================================
# 保存 Issue JSON
# ============================================================

def save_issue_json(
    issue_dir: Path,
    issue: dict,
    comments: list,
    field_definitions: dict,
):

    json_file = (
        issue_dir
        / "issue.json"
    )

    with json_file.open(
        "w",
        encoding="utf-8",
    ) as f:

        json.dump(
            {
                "issue": issue,
                "comments": comments,

                # 同时保存字段定义，
                # 后续分析 customfield 时很有用
                "field_definitions":
                    field_definitions,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    print(
        f"[OK] {json_file}"
    )


# ============================================================
# 保存 Markdown
# ============================================================

def save_issue_markdown(
    issue_dir: Path,
    issue: dict,
    comments: list,
    field_definitions: dict,
):

    markdown = generate_markdown(
        issue,
        comments,
        field_definitions,
    )

    markdown_file = (
        issue_dir
        / "issue.md"
    )

    markdown_file.write_text(
        markdown,
        encoding="utf-8",
    )

    print(
        f"[OK] {markdown_file}"
    )


# ============================================================
# 主程序
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "读取 Jira Issue、评论、"
            "关键 Bug 字段并下载全部附件"
        )
    )

    parser.add_argument(
        "issue_key",
        help="例如 MPWCDC-14537",
    )

    parser.add_argument(
        "--output-dir",
        help=(
            "覆盖 jira_config.json "
            "中的 output_root"
        ),
    )

    args = parser.parse_args()

    issue_key = (
        args.issue_key
        .strip()
        .upper()
    )

    # ========================================================
    # Issue Key 校验
    # ========================================================

    if not ISSUE_KEY_PATTERN.fullmatch(
        issue_key
    ):

        die(
            "非法 Jira Issue Key: "
            f"{issue_key}"
        )

    # ========================================================
    # 输出目录
    # ========================================================

    if args.output_dir:

        output_root = Path(
            args.output_dir
        ).expanduser()

    else:

        output_root = (
            DEFAULT_OUTPUT_ROOT
        )

    issue_dir = (
        output_root
        / issue_key
    )

    try:

        issue_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

    except OSError as exc:

        die(
            "无法创建目录 "
            f"{issue_dir}: {exc}"
        )

    # ========================================================
    # 清理历史残留文件
    # ========================================================

    cleanup_stale_part_files(
        issue_dir
    )

    # ========================================================
    # 创建 Jira Session
    # ========================================================

    session = create_session()

    try:

        # ----------------------------------------------------
        # 1. 获取 Issue
        # ----------------------------------------------------

        issue = fetch_issue(
            session,
            issue_key,
        )

        # ----------------------------------------------------
        # 2. 获取 Jira 字段定义
        # ----------------------------------------------------

        field_definitions = (
            fetch_field_definitions(
                session
            )
        )

        # ----------------------------------------------------
        # 3. 获取全部评论
        # ----------------------------------------------------

        print(
            "[INFO] 获取 Jira 评论..."
        )

        comments = fetch_comments(
            session,
            issue_key,
        )

        print(
            "[INFO] 评论数量: "
            f"{len(comments)}"
        )

        # ----------------------------------------------------
        # 4. 保存完整 JSON
        # ----------------------------------------------------

        save_issue_json(
            issue_dir,
            issue,
            comments,
            field_definitions,
        )

        # ----------------------------------------------------
        # 5. 生成 Codex 友好的 Markdown
        # ----------------------------------------------------

        save_issue_markdown(
            issue_dir,
            issue,
            comments,
            field_definitions,
        )

        # ----------------------------------------------------
        # 6. 下载全部附件
        # ----------------------------------------------------

        download_all_attachments(
            session,
            issue,
            issue_dir,
        )

    except (
        requests.exceptions.RequestException
    ) as exc:

        die(
            f"网络请求失败: {exc}"
        )

    except RuntimeError as exc:

        die(
            str(exc)
        )

    except OSError as exc:

        die(
            f"文件操作失败: {exc}"
        )

    finally:

        session.close()

    print()
    print(
        "========================================"
    )
    print(
        "Jira Issue 获取完成"
    )
    print(
        "========================================"
    )
    print(
        f"Issue : {issue_key}"
    )
    print(
        f"目录  : {issue_dir}"
    )


if __name__ == "__main__":
    main()