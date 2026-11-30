from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta
from pathlib import Path


TIME_PATTERNS = [
    # 20260915_152030
    re.compile(
        r"(?P<date>\d{8})[_-]?"
        r"(?P<time>\d{6})"
    ),

    # 2026-09-15_15-20-30
    re.compile(
        r"(?P<year>\d{4})[-_]"
        r"(?P<month>\d{2})[-_]"
        r"(?P<day>\d{2})"
        r"[_ T-]"
        r"(?P<hour>\d{2})"
        r"[-_:]"
        r"(?P<minute>\d{2})"
        r"[-_:]"
        r"(?P<second>\d{2})"
    ),
]


def parse_time_from_text(
    text: str,
) -> datetime | None:
    match = TIME_PATTERNS[0].search(text)

    if match:
        try:
            return datetime.strptime(
                match.group("date")
                + match.group("time"),
                "%Y%m%d%H%M%S",
            )
        except ValueError:
            pass

    match = TIME_PATTERNS[1].search(text)

    if match:
        try:
            return datetime(
                int(match.group("year")),
                int(match.group("month")),
                int(match.group("day")),
                int(match.group("hour")),
                int(match.group("minute")),
                int(match.group("second")),
            )
        except ValueError:
            pass

    return None


def detect_file_time(
    file_path: Path,
    root: Path,
) -> tuple[datetime, str]:
    """
    优先级：
    1. 文件名
    2. 相对目录路径
    3. 文件mtime
    """
    parsed = parse_time_from_text(
        file_path.name
    )

    if parsed:
        return parsed, "filename"

    try:
        relative = file_path.relative_to(
            root
        )

        parsed = parse_time_from_text(
            str(relative.parent)
        )

        if parsed:
            return parsed, "directory"

    except ValueError:
        pass

    return (
        datetime.fromtimestamp(
            file_path.stat().st_mtime
        ),
        "mtime",
    )


def select_files(
    root: Path,
    target_time: datetime,
    window_minutes: int,
) -> list[
    tuple[Path, datetime, str, float]
]:
    start = target_time - timedelta(
        minutes=window_minutes
    )

    end = target_time + timedelta(
        minutes=window_minutes
    )

    result = []

    for path in root.rglob("*"):
        if not path.is_file():
            continue

        try:
            file_time, source = (
                detect_file_time(
                    path,
                    root,
                )
            )
        except OSError:
            continue

        if start <= file_time <= end:
            distance = abs(
                (
                    file_time
                    - target_time
                ).total_seconds()
            )

            result.append(
                (
                    path,
                    file_time,
                    source,
                    distance,
                )
            )

    result.sort(
        key=lambda item: item[3]
    )

    return result


def main() -> int:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--dir",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--time",
        required=True,
        help=(
            "Jira issue time, "
            "example: 2026-09-15 15:20"
        ),
    )

    parser.add_argument(
        "--window",
        type=int,
        default=10,
        help="Time window in minutes",
    )

    args = parser.parse_args()

    try:
        root = args.dir.resolve()

        if not root.is_dir():
            raise RuntimeError(
                f"Directory not found: {root}"
            )

        target_time = datetime.strptime(
            args.time,
            "%Y-%m-%d %H:%M",
        )

        matches = select_files(
            root,
            target_time,
            args.window,
        )

        print(
            f"Target time : {target_time}"
        )

        print(
            f"Window      : "
            f"±{args.window} minutes"
        )

        print(
            f"Matched     : "
            f"{len(matches)} file(s)"
        )

        print()

        for (
            path,
            file_time,
            source,
            distance,
        ) in matches:
            print(
                f"{file_time} "
                f"[{source}] "
                f"Δ={distance:.0f}s "
                f"{path}"
            )

        return 0

    except (
        OSError,
        RuntimeError,
        ValueError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())