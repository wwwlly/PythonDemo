#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过本机 lark-cli 发送文本和卡片，默认复用 CLI 的用户授权。"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if __package__:
    from .lark_card_utils import read_card, validate_card
else:
    from lark_card_utils import read_card, validate_card

# ==================== 需要你改的地方 ====================
DEFAULT_CHAT = "oc_fe6d0f8a5e3a0b711843caf60f2c2546"          # 群名称，或 oc_ 开头的 chat_id；留空则只列群不发 oc_b2df19d19feccf46a699b574becf6d76
# ======================================================

BASE_DIR = Path(__file__).resolve().parent
LOG_FILE = BASE_DIR / "send_msg.log"

try:  # Windows 控制台中文输出
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


def log(msg: str) -> None:
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def resolve_cli_binary(path: str) -> str:
    """直接执行原生程序，避免 Windows cmd 二次解释 JSON 和文本。"""
    candidate = Path(path)
    if os.name == "nt" and candidate.suffix.lower() in {".cmd", ".ps1", ""}:
        native = candidate.parent / "node_modules/@larksuite/cli/bin/lark-cli.exe"
        if native.is_file():
            return str(native)
        if candidate.suffix.lower() in {".cmd", ".ps1"}:
            raise ValueError("CLI 安装不完整：找不到 npm 包内的 lark-cli.exe，请修复安装")
    if not candidate.is_file():
        raise ValueError("PATH 中的 lark-cli 不存在，请检查安装和 PATH")
    return str(candidate)


def find_cli() -> str:
    """只从 PATH 定位预先安装的 CLI，不安装、不扫描其他目录。"""
    found = shutil.which("lark-cli") or shutil.which("lark-cli.exe")
    if not found:
        raise ValueError("PATH 中找不到 lark-cli，请先安装并确认终端能运行 lark-cli --help")
    return resolve_cli_binary(found)


def run(cli: str, args: list[str]) -> tuple[int, str, str]:
    result = subprocess.run([cli, *args], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=120,
                            shell=False)
    return result.returncode, result.stdout or "", result.stderr or ""


def parse_json(output: str) -> dict:
    """只接受完整 JSON 对象，避免将混杂输出误认为成功响应。"""
    try:
        value = json.loads(output)
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def api_failed(data: dict) -> bool:
    return data.get("ok") is False or data.get("code", 0) not in (0, None)


def authorization_missing(data: dict, output: str) -> bool:
    # 只检测已知错误标识，不记录 CLI 原始输出（可能含敏感信息）。
    text = json.dumps(data, ensure_ascii=False) + output
    return any(marker in text for marker in ("need_user_authorization", "token_missing"))


def list_chats(cli: str, identity: str = "user") -> list[dict]:
    chats = []
    page_token = ""
    seen = set()
    while True:
        args = ["im", "+chat-list", "--as", identity, "--types=group", "--page-size", "100", "--json"]
        if page_token:
            args += ["--page-token", page_token]
        code, out, err = run(cli, args)
        data = parse_json(out)
        if code != 0 or api_failed(data):
            if authorization_missing(data, out + err):
                raise ValueError("CLI 用户授权缺失或失效，请执行 lark-cli auth login 并按提示授权")
            raise ValueError("查询群列表失败，请检查 CLI 身份、权限和网络（未记录原始输出）")
        result = data.get("data")
        if not isinstance(result, dict) or not isinstance(result.get("chats"), list):
            raise ValueError("CLI 群列表响应格式异常，未找到 data.chats")
        items = result["chats"]
        if any(not isinstance(c, dict) or not c.get("chat_id") for c in items):
            raise ValueError("CLI 群列表响应包含无效会话")
        chats.extend(items)
        if not result.get("has_more"):
            return chats
        page_token = result.get("page_token")
        if not page_token or page_token in seen:
            raise ValueError("拉取群列表失败：分页标记无效")
        seen.add(page_token)


def resolve_chat(cli: str, spec: str, identity: str = "user") -> tuple[str, str]:
    """把群名解析成 chat_id；已是 oc_ 开头则原样返回。"""
    spec = spec.strip()
    if spec.startswith("oc_"):
        return spec, spec

    chats = list_chats(cli, identity)
    if not chats:
        raise SystemExit("当前身份未查询到群。")

    named = [(c.get("name") or "").strip() for c in chats]
    exact = [c for c, n in zip(chats, named) if n == spec]
    if len(exact) == 1:
        return exact[0]["chat_id"], exact[0].get("name") or spec

    fuzzy = [c for c, n in zip(chats, named) if spec and spec in n]
    if len(fuzzy) == 1:
        return fuzzy[0]["chat_id"], fuzzy[0].get("name") or spec

    lines = ["匹配不到唯一的群，请从下面挑一个群名或用 chat_id 重试："]
    for c in chats:
        lines.append(f"  - 群名：{c.get('name') or '(无名称)'}   chat_id：{c.get('chat_id')}")
    raise SystemExit("\n".join(lines))


def send(cli: str, chat_id: str, text: str, dry_run: bool = False,
         idem: bool = True, identity: str = "user") -> int:
    if not text.strip():
        raise ValueError("消息内容不能为空")
    return _send_message(cli, chat_id, {"text": text}, "text", dry_run, idem, identity)


def send_card(cli: str, chat_id: str, card: dict, dry_run: bool = False,
              idem: bool = True, identity: str = "user") -> int:
    return _send_message(cli, chat_id, validate_card(card), "interactive", dry_run, idem, identity)


def _send_message(cli, chat_id, payload, msg_type, dry_run, idem, identity):
    if identity not in {"bot", "user"}:
        raise ValueError("发送身份只支持 user 或 bot")
    if not chat_id.startswith("oc_"):
        raise ValueError("发送需要 oc_ 开头的 chat_id")
    content = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    args = ["im", "+messages-send", "--as", identity, "--chat-id", chat_id, "--json"]
    if msg_type == "text":
        args += ["--text", payload["text"]]
    else:
        args += ["--msg-type", "interactive", "--content", content]
    key = None
    if idem:
        seed = f"{datetime.now():%Y%m%d}|{identity}|{chat_id}|{msg_type}|{content}"
        key = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:40]
        args += ["--idempotency-key", key]
    if dry_run:
        print(json.dumps({"receive_id_type": "chat_id", "receive_id": chat_id,
                          "msg_type": msg_type, "content": payload,
                          "idempotency_key": key, "identity": identity}, ensure_ascii=False, indent=2))
        log("DRY-RUN 本地请求检查完成，未执行 CLI、未验证权限")
        return 0
    try:
        code, out, err = run(cli, args)
    except (subprocess.TimeoutExpired, OSError):
        log("发送结果未确认：CLI 执行异常或超时，请核查消息，勿盲目重发")
        return 3
    data = parse_json(out)
    if identity == "user" and authorization_missing(data, out + err):
        log("用户授权缺失或失效，请执行 lark-cli auth login 并按提示授权")
        return 2
    if code != 0 or api_failed(data):
        log(f"发送失败：CLI 退出码={code}；请检查 CLI 身份、权限和网络（未记录原始输出）")
        return 1
    result = data.get("data")
    message_id = result.get("message_id") if isinstance(result, dict) else None
    if not message_id:
        log("发送结果未确认：CLI 未返回 message_id，请核查消息，勿自动重发")
        return 3
    log(f"发送成功 message_id={message_id}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="通过本机 lark-cli 发送文本或 JSON 卡片")
    ap.add_argument("--chat", default=DEFAULT_CHAT, help="群名称或 oc_ 开头的 chat_id")
    content = ap.add_mutually_exclusive_group()
    content.add_argument("--text", default="", help="普通文本消息内容")
    content.add_argument("--card", type=Path, metavar="JSON_FILE", help="卡片本体 JSON 文件")
    ap.add_argument("--as", dest="identity", choices=("user", "bot"), default="user", help="默认本人身份；bot 使用 CLI 配置的机器人身份")
    ap.add_argument("--list", action="store_true", help="列出当前身份可见的群")
    ap.add_argument("--dry-run", action="store_true", help="仅本地检查，不访问飞书；需准确 chat_id")
    ap.add_argument("--no-idem", action="store_true", help="不使用幂等键")
    args = ap.parse_args()
    try:
        card = read_card(args.card) if args.card else None
        if args.dry_run and (args.list or not args.chat.startswith("oc_")):
            raise ValueError("--dry-run 不查询群，请提供 oc_ 开头的 chat_id，且不要组合 --list")
        if not args.list and not args.card and not args.text.strip():
            raise ValueError("请用 --text 指定消息内容，或用 --card 指定卡片文件")
        cli = "" if args.dry_run else find_cli()
        if args.list:
            chats = list_chats(cli, args.identity)
            if not chats:
                log(f"群列表为空（当前身份：{args.identity}）。")
                if args.identity == "bot":
                    log("请确认应用机器人已加入目标群；此处不会列出你本人加入的所有群。")
                else:
                    log("请检查用户授权对应的账号及可访问范围。")
            for chat in chats:
                print(f"{chat['name']}  {chat['chat_id']}")
            return 0
        if not args.chat:
            raise ValueError("请用 --chat 指定群，或使用 --list")
        chat_id, _ = resolve_chat(cli, args.chat, args.identity)
        if card is not None:
            return send_card(cli, chat_id, card, args.dry_run, not args.no_idem, args.identity)
        text = args.text.strip()
        if not text:
            raise ValueError("消息内容不能为空")
        return send(cli, chat_id, text, args.dry_run, not args.no_idem, args.identity)
    except (ValueError, OSError) as exc:
        log(str(exc))
        return 2
    except Exception:
        log("CLI 操作异常，请检查网络和 CLI 配置；未记录异常原文以保护凭据")
        return 1


if __name__ == "__main__":
    sys.exit(main())
