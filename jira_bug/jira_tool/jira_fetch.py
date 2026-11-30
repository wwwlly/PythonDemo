from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import requests

from jira_client import JiraClient
from attachment_downloader import (
    download_attachments,
)
from issue_exporter import (
    save_issue_json,
    save_issue_markdown,
)


ISSUE_KEY_PATTERN = re.compile(
    r"^[A-Za-z][A-Za-z0-9_]*-\d+$"
)


SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIR / "jira_config.json"


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        raise RuntimeError(
            f"Config file not found: {CONFIG_FILE}"
        )

    with CONFIG_FILE.open(
        "r",
        encoding="utf-8",
    ) as fp:
        config = json.load(fp)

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
        raise RuntimeError(
            "Missing config fields: "
            + ", ".join(missing)
        )

    return config


def validate_issue_key(issue_key: str) -> str:
    issue_key = issue_key.strip()

    if not ISSUE_KEY_PATTERN.fullmatch(
        issue_key
    ):
        raise RuntimeError(
            f"Invalid Jira issue key: {issue_key}"
        )

    return issue_key.upper()


def main() -> int:
    if len(sys.argv) != 2:
        print(
            "Usage: python jira_fetch.py "
            "<ISSUE_KEY>"
        )
        return 2

    try:
        issue_key = validate_issue_key(
            sys.argv[1]
        )

        config = load_config()

        output_root = Path(
            config["output_root"]
        )

        issue_dir = (
            output_root / issue_key
        )

        issue_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        client = JiraClient(
            base_url=config[
                "jira_base_url"
            ],
            token=config[
                "jira_token"
            ],
            client_cert=config[
                "client_cert"
            ],
            client_key=config[
                "client_key"
            ],
        )

        print(
            f"Fetching Jira issue: {issue_key}"
        )

        issue = client.get_issue(
            issue_key
        )

        print("Fetching Jira fields...")

        field_definitions = (
            client.get_field_definitions()
        )

        print("Fetching comments...")

        comments = client.get_comments(
            issue_key
        )

        issue_json = (
            issue_dir / "issue.json"
        )

        issue_md = (
            issue_dir / "issue.md"
        )

        print("Writing issue.json...")

        save_issue_json(
            issue,
            comments,
            field_definitions,
            issue_json,
        )

        print("Writing issue.md...")

        save_issue_markdown(
            issue,
            comments,
            field_definitions,
            issue_md,
        )

        attachments = (
            issue
            .get("fields", {})
            .get("attachment", [])
            or []
        )

        if attachments:
            print(
                f"Downloading "
                f"{len(attachments)} attachments..."
            )

            download_attachments(
                client,
                attachments,
                issue_dir,
            )
        else:
            print("No attachments.")

        print()
        print("Done.")
        print(f"Output: {issue_dir}")

        return 0

    except (
        requests.RequestException,
        OSError,
        RuntimeError,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        print(
            f"ERROR: {exc}",
            file=sys.stderr,
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())