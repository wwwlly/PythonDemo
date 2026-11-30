#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
feishu_daily_send.py —— 用你自己的飞书账号，定时往指定群发消息

原理
    调用本机已登录的 lark-cli（豆包自带），以 user 身份发送。
    群里显示的是你本人的头像和名字，不是机器人。

用法
    python feishu_daily_send.py --list                    # 列出你所在的群，拿到群名/群ID
    python feishu_daily_send.py --chat "项目通知群" --text "今天 18:00 开会"
    python feishu_daily_send.py                           # 用下面「需要你改的地方」里的配置
    python feishu_daily_send.py --dry-run                 # 只打印请求，不真正发送

定时（Windows 任务计划程序，每天 18:00 跑一次）
    schtasks /Create /SC DAILY /ST 18:00 /TN "FeishuDailySend" /TR "\"D:\\Python\\Python314\\python.exe\" \"本脚本的绝对路径\"" /F

注意
    1. 到点电脑必须处于开机状态（休眠/关机会跳过），且飞书登录态有效；
       登录过期时脚本会失败，日志里会写明原因。
    2. --idempotency-key 用当天日期，同一天重复触发 1 小时内只会发一条，避免重发。
"""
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

# ==================== 需要你改的地方 ====================
DEFAULT_CHAT = "oc_fe6d0f8a5e3a0b711843caf60f2c2546"          # 群名称，或 oc_ 开头的 chat_id；留空则只列群不发 oc_b2df19d19feccf46a699b574becf6d76
DEFAULT_TEXT = ""          # 固定文案；留空则读取同目录 message.txt
# ======================================================

BASE_DIR = Path(__file__).resolve().parent
TEXT_FILE = BASE_DIR / "message.txt"
LOG_FILE = BASE_DIR / "feishu_send_log.txt"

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


def find_cli(preferred: str = "") -> str:
    """定位 lark-cli：--cli / LARK_CLI > PATH > 豆包会话目录里的最新版本。"""
    if preferred and Path(preferred).exists():
        return preferred
    found = shutil.which("lark-cli") or shutil.which("lark-cli.exe")
    if found:
        return found
    root = Path.home() / "AppData/Local/Doubao/User Data/Profile 1/sandbox_envs_dir/envs"
    if root.is_dir():
        cands = sorted(
            root.glob("*/override_dlcs/lark-cli.exe"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if cands:
            return str(cands[0])
    raise SystemExit("找不到 lark-cli。请确认豆包/飞书 CLI 已安装，或在脚本里写死它的绝对路径。")


def run(cli: str, args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        [cli, *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def parse_json(out: str) -> dict:
    out = out.strip()
    start = out.find("{")
    if start < 0:
        return {}
    try:
        return json.loads(out[start:])
    except json.JSONDecodeError:
        # 容错：截到最后一个 } 再试一次
        end = out.rfind("}")
        try:
            return json.loads(out[start : end + 1])
        except json.JSONDecodeError:
            return {}


def list_chats(cli: str) -> list[dict]:
    code, out, err = run(cli, ["im", "+chat-list", "--types=group", "--page-all"])
    if code != 0:
        raise SystemExit(f"拉取群列表失败：{err.strip() or out.strip()}")
    data = parse_json(out)
    return data.get("data", {}).get("chats", [])


def resolve_chat(cli: str, spec: str) -> tuple[str, str]:
    """把群名解析成 chat_id；已是 oc_ 开头则原样返回。"""
    spec = spec.strip()
    if spec.startswith("oc_"):
        return spec, spec

    chats = list_chats(cli)
    if not chats:
        raise SystemExit("你的账号下没有可发消息的群。")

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


def read_text(text_arg: str) -> str:
    text = (text_arg or DEFAULT_TEXT or "").strip()
    if text:
        return text
    if TEXT_FILE.exists():
        return TEXT_FILE.read_text(encoding="utf-8").strip()
    raise SystemExit("没有内容可发：请用 --text 传文案，或在本脚本同目录建一个 message.txt。")


def send(cli: str, chat_id: str, text: str, dry_run: bool, idem: bool = True) -> int:
    args = ["im", "+messages-send", "--as", "user", "--chat-id", chat_id, "--text", text]
    # 幂等键必须把「群 + 内容」都算进去：只按日期算会导致当天第二次发送被去重，
    # 接口返回成功和旧 message_id，但新消息根本没发出去。
    if idem:
        digest = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]
        key = f"daily-{datetime.now():%Y%m%d}-{chat_id[-6:]}-{digest}"
        args += ["--idempotency-key", key]
    if dry_run:
        args.append("--dry-run")

    code, out, err = run(cli, args)
    raw = (err or out).strip()
    if code != 0:
        if "need_user_authorization" in raw or "token_missing" in raw:
            log("发送失败：当前 lark-cli 没有你的用户授权（只有机器人身份）。")
            log("       请先执行一次授权：lark-cli auth login --domain im")
            log(f"       当前使用的 CLI：{cli}")
            return 2
        log(f"发送失败（退出码 {code}）：{raw[:800]}")
        return 1

    data = parse_json(out)
    if data.get("ok") is False:
        log(f"发送失败：{json.dumps(data, ensure_ascii=False)[:800]}")
        return 1

    if dry_run:
        log(f"DRY-RUN 通过，请求如下：{out.strip()[:600]}")
    else:
        log(f"发送成功 message_id={ (data.get('data') or {}).get('message_id', '?') }")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="用你自己的飞书账号往群里发消息")
    ap.add_argument("--chat", default=DEFAULT_CHAT, help="群名称或 oc_ 开头的 chat_id")
    ap.add_argument("--text", default="", help="消息内容")
    ap.add_argument("--list", action="store_true", help="只列出你所在的群")
    ap.add_argument("--dry-run", action="store_true", help="只打印请求，不真正发送")
    ap.add_argument("--cli", default=os.environ.get("LARK_CLI", ""), help="指定 lark-cli 的完整路径")
    ap.add_argument("--no-idem", action="store_true", help="不用幂等键，强制每次都发（调试用）")
    args = ap.parse_args()

    cli = find_cli(args.cli)
    log(f"使用 CLI：{cli}")

    if args.list:
        for c in list_chats(cli):
            print(f"{c.get('name') or '(无名称)':<30} {c.get('chat_id')}")
        return 0

    if not args.chat:
        raise SystemExit("请用 --chat 指定群，或先跑 --list 查看群名。")

    chat_id, chat_name = resolve_chat(cli, args.chat)
    text = read_text(args.text)
    log(f"准备发送 -> 群：{chat_name}（{chat_id}），长度 {len(text)} 字")
    return send(cli, chat_id, text, args.dry_run, idem=not args.no_idem)


if __name__ == "__main__":
    sys.exit(main())
