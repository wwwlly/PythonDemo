from __future__ import annotations

import json
from pathlib import Path
from typing import Any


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


def format_jira_value(value: Any) -> str:
    if value is None:
        return "-"

    if isinstance(value, str):
        return value

    if isinstance(value, (bool, int, float)):
        return str(value)

    if isinstance(value, list):
        values = [
            format_jira_value(item)
            for item in value
        ]

        return ", ".join(
            value
            for value in values
            if value and value != "-"
        ) or "-"

    if isinstance(value, dict):
        for key in (
            "value",
            "name",
            "displayName",
            "key",
        ):
            if key in value and value[key] is not None:
                return format_jira_value(
                    value[key]
                )

        return json.dumps(
            value,
            ensure_ascii=False,
        )

    return str(value)


def get_important_fields(
    issue: dict,
    field_definitions: dict[str, str],
) -> dict[str, str]:
    fields = issue.get("fields", {})

    result: dict[str, str] = {}

    for field_id, value in fields.items():
        field_name = field_definitions.get(
            field_id,
            field_id,
        )

        if field_name in IMPORTANT_FIELDS:
            result[field_name] = (
                format_jira_value(value)
            )

    return result


def save_issue_json(
    issue: dict,
    comments: list[dict],
    field_definitions: dict[str, str],
    output_file: Path,
) -> None:
    data = {
        "issue": issue,
        "comments": comments,
        "field_definitions": field_definitions,
    }

    with output_file.open(
        "w",
        encoding="utf-8",
    ) as fp:
        json.dump(
            data,
            fp,
            ensure_ascii=False,
            indent=2,
        )


def generate_markdown(
    issue: dict,
    comments: list[dict],
    field_definitions: dict[str, str],
) -> str:
    fields = issue.get("fields", {})

    issue_key = issue.get("key", "-")

    summary = format_jira_value(
        fields.get("summary")
    )

    status = format_jira_value(
        fields.get("status")
    )

    priority = format_jira_value(
        fields.get("priority")
    )

    description = format_jira_value(
        fields.get("description")
    )

    important = get_important_fields(
        issue,
        field_definitions,
    )

    lines: list[str] = []

    lines.append(f"# {issue_key}")
    lines.append("")

    lines.append("## Summary")
    lines.append("")
    lines.append(summary)
    lines.append("")

    lines.append("## Basic Information")
    lines.append("")
    lines.append(f"- Status: {status}")
    lines.append(f"- Priority: {priority}")
    lines.append("")

    lines.append("## Bug Information")
    lines.append("")

    for name in IMPORTANT_FIELDS:
        if name not in important:
            continue

        value = important[name]

        lines.append(f"### {name}")
        lines.append("")
        lines.append(value)
        lines.append("")

    lines.append("## Description")
    lines.append("")
    lines.append(description)
    lines.append("")

    lines.append("## Comments")
    lines.append("")

    if comments:
        for index, comment in enumerate(
            comments,
            start=1,
        ):
            author = format_jira_value(
                comment.get("author")
            )

            created = format_jira_value(
                comment.get("created")
            )

            body = format_jira_value(
                comment.get("body")
            )

            lines.append(
                f"### Comment {index}"
            )
            lines.append("")
            lines.append(
                f"- Author: {author}"
            )
            lines.append(
                f"- Created: {created}"
            )
            lines.append("")
            lines.append(body)
            lines.append("")
    else:
        lines.append("-")
        lines.append("")

    lines.append("## Attachments")
    lines.append("")

    attachments = fields.get(
        "attachment",
        [],
    ) or []

    if attachments:
        for attachment in attachments:
            filename = attachment.get(
                "filename",
                "-"
            )

            size = attachment.get(
                "size",
                "-"
            )

            created = attachment.get(
                "created",
                "-"
            )

            lines.append(
                f"- {filename} "
                f"(size={size}, created={created})"
            )
    else:
        lines.append("-")

    lines.append("")

    return "\n".join(lines)


def save_issue_markdown(
    issue: dict,
    comments: list[dict],
    field_definitions: dict[str, str],
    output_file: Path,
) -> None:
    markdown = generate_markdown(
        issue,
        comments,
        field_definitions,
    )

    output_file.write_text(
        markdown,
        encoding="utf-8",
    )