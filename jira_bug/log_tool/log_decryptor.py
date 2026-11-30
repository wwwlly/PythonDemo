# log_decryptor.py

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


# ============================================================
# 配置文件
# ============================================================

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = SCRIPT_DIR / "log_config.json"


def load_config() -> dict:
    """
    从当前脚本目录读取 log_config.json。
    """

    if not CONFIG_FILE.is_file():
        raise RuntimeError(
            "Log config file not found:\n"
            f"{CONFIG_FILE}"
        )

    try:
        with CONFIG_FILE.open(
            "r",
            encoding="utf-8",
        ) as file:
            config = json.load(file)

    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "Invalid log_config.json:\n"
            f"{exc}"
        ) from exc

    mars_xlog_exe = config.get(
        "mars_xlog_exe"
    )

    if not mars_xlog_exe:
        raise RuntimeError(
            "Missing config: mars_xlog_exe"
        )

    # private key 可以为空。
    #
    # 如果 Xlog 没有启用加密：
    #
    # "mars_xlog_private_key": ""
    #
    # 此时调用 decoder 时不会传 --key。
    config.setdefault(
        "mars_xlog_private_key",
        "",
    )

    return config


def validate_decoder(
    decoder: Path,
) -> None:
    """
    检查 mars-xlog-cli 是否存在。
    """

    if not decoder.is_file():
        raise RuntimeError(
            "mars-xlog-cli not found:\n"
            f"{decoder}\n\n"
            "Please check mars_xlog_exe "
            "in log_config.json."
        )


def decrypt_file(
    source: Path,
    output_dir: Path,
    decoder: Path,
    private_key: str,
) -> Path:
    """
    解密单个 Mars Xlog 文件。
    """

    source = source.resolve()
    output_dir = output_dir.resolve()

    if not source.is_file():
        raise RuntimeError(
            f"Log file not found: {source}"
        )

    output_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 例如：
    #
    # media.xlog
    #     ↓
    # media.xlog.log
    #
    output_file = (
        output_dir
        / f"{source.name}.log"
    )

    command = [
        str(decoder),
        "decode",
        "--input",
        str(source),
        "--output",
        str(output_file),
    ]

    if private_key:
        command.extend(
            [
                "--key",
                private_key,
            ]
        )

    print("=" * 70)
    print(f"Input : {source}")
    print(f"Output: {output_file}")
    print("Decoding...")

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    stdout = result.stdout.strip()
    stderr = result.stderr.strip()

    if stdout:
        print(stdout)

    if result.returncode != 0:
        error_message = (
            stderr
            or stdout
            or "Unknown decoder error"
        )

        raise RuntimeError(
            "Decode failed\n"
            f"Input: {source}\n"
            f"Exit code: {result.returncode}\n"
            f"Error: {error_message}"
        )

    if not output_file.is_file():
        raise RuntimeError(
            "Decoder returned success, "
            "but output file was not created:\n"
            f"{output_file}"
        )

    print("Decode success.")

    return output_file


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Decode selected Tencent Mars "
            "Xlog files."
        )
    )

    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help=(
            "Directory used to save "
            "decoded log files."
        ),
    )

    parser.add_argument(
        "files",
        nargs="+",
        type=Path,
        help=(
            "One or more Xlog files "
            "to decode."
        ),
    )

    args = parser.parse_args()

    try:
        # ----------------------------------------------------
        # 1. 加载配置
        # ----------------------------------------------------

        config = load_config()

        decoder = Path(
            config["mars_xlog_exe"]
        ).expanduser().resolve()

        private_key = (
            config.get(
                "mars_xlog_private_key",
                "",
            )
            .strip()
        )

        # ----------------------------------------------------
        # 2. 检查 Decoder
        # ----------------------------------------------------

        validate_decoder(
            decoder
        )

        output_dir = (
            args.output
            .expanduser()
            .resolve()
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        # ----------------------------------------------------
        # 3. 批量解密
        # ----------------------------------------------------

        success_files: list[Path] = []

        failed_files: list[
            tuple[Path, str]
        ] = []

        for source in args.files:

            try:
                output_file = decrypt_file(
                    source=source,
                    output_dir=output_dir,
                    decoder=decoder,
                    private_key=private_key,
                )

                success_files.append(
                    output_file
                )

            except (
                RuntimeError,
                OSError,
            ) as exc:

                failed_files.append(
                    (
                        source,
                        str(exc),
                    )
                )

                print(
                    f"ERROR: {exc}",
                    file=sys.stderr,
                )

        # ----------------------------------------------------
        # 4. 输出结果
        # ----------------------------------------------------

        print()
        print("=" * 70)
        print("Decode summary")
        print("=" * 70)

        print(
            f"Success: {len(success_files)}"
        )

        print(
            f"Failed : {len(failed_files)}"
        )

        if success_files:
            print()
            print("Decoded files:")

            for path in success_files:
                print(f"  {path}")

        if failed_files:
            print()
            print("Failed files:")

            for path, error in failed_files:
                print(f"  {path}")
                print(f"    {error}")

            return 1

        return 0

    except (
        RuntimeError,
        OSError,
    ) as exc:

        print(
            f"ERROR: {exc}",
            file=sys.stderr,
        )

        return 1


if __name__ == "__main__":
    raise SystemExit(main())