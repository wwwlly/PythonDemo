from __future__ import annotations

import argparse
import shutil
import tarfile
import zipfile
from pathlib import Path


def safe_destination(
    output_dir: Path,
    member_name: str,
) -> Path:
    output_dir = output_dir.resolve()

    target = (
        output_dir / member_name
    ).resolve()

    try:
        target.relative_to(output_dir)
    except ValueError:
        raise RuntimeError(
            f"Unsafe archive path: "
            f"{member_name}"
        )

    return target


def extract_zip(
    archive: Path,
    output_dir: Path,
) -> None:
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            target = safe_destination(
                output_dir,
                info.filename,
            )

            if info.is_dir():
                target.mkdir(
                    parents=True,
                    exist_ok=True,
                )
                continue

            target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            with zf.open(info, "r") as src:
                with target.open("wb") as dst:
                    shutil.copyfileobj(
                        src,
                        dst,
                    )


def extract_tar(
    archive: Path,
    output_dir: Path,
) -> None:
    with tarfile.open(
        archive,
        mode="r:*",
    ) as tf:
        for member in tf.getmembers():
            target = safe_destination(
                output_dir,
                member.name,
            )

            # 不允许归档中的软链接/硬链接。
            if member.issym() or member.islnk():
                raise RuntimeError(
                    f"Archive contains link: "
                    f"{member.name}"
                )

            if member.isdir():
                target.mkdir(
                    parents=True,
                    exist_ok=True,
                )
                continue

            if not member.isfile():
                continue

            target.parent.mkdir(
                parents=True,
                exist_ok=True,
            )

            src = tf.extractfile(member)

            if src is None:
                continue

            with src:
                with target.open("wb") as dst:
                    shutil.copyfileobj(
                        src,
                        dst,
                    )


def extract_archive(
    archive: Path,
    output_dir: Path,
) -> None:
    archive = archive.resolve()

    if not archive.is_file():
        raise RuntimeError(
            f"Archive not found: {archive}"
        )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    lower_name = archive.name.lower()

    if lower_name.endswith(".zip"):
        extract_zip(
            archive,
            output_dir,
        )
        return

    if (
        lower_name.endswith(".tar")
        or lower_name.endswith(".tar.gz")
        or lower_name.endswith(".tgz")
    ):
        extract_tar(
            archive,
            output_dir,
        )
        return

    raise RuntimeError(
        f"Unsupported archive type: "
        f"{archive.name}"
    )


def main() -> int:
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--archive",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
    )

    args = parser.parse_args()

    try:
        extract_archive(
            args.archive,
            args.output,
        )

        print(
            f"Extracted to: "
            f"{args.output.resolve()}"
        )

        return 0

    except (
        OSError,
        RuntimeError,
        zipfile.BadZipFile,
        tarfile.TarError,
    ) as exc:
        print(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())