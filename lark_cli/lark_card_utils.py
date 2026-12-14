"""飞书卡片模板读取和基础结构检查，不负责身份或网络发送。"""
from __future__ import annotations

import json
from pathlib import Path


def validate_card(card: object) -> dict:
    """检查卡片根结构；组件字段的完整合法性仍由飞书服务端校验。"""
    if not isinstance(card, dict):
        raise ValueError("卡片 JSON 必须是对象")
    if "msg_type" in card or "content" in card:
        raise ValueError("请提供卡片本体 JSON，不要包含消息接口的 msg_type/content 外层包装")
    schema = card.get("schema")
    if schema == "2.0":
        body = card.get("body")
        elements = body.get("elements") if isinstance(body, dict) else None
        if "elements" in card:
            raise ValueError("2.0 卡片组件应放在 body.elements，不能放在根 elements")
    elif schema is None or schema == "1.0":
        elements = card.get("elements")
    else:
        raise ValueError("只支持 Card JSON 2.0 或传统 1.0 卡片")
    if not isinstance(elements, list) or not elements:
        raise ValueError("卡片必须包含非空组件数组：2.0 使用 body.elements，1.0 使用 elements")
    if any(not isinstance(element, dict) or not isinstance(element.get("tag"), str) for element in elements):
        raise ValueError("卡片组件必须是包含 tag 的对象")
    try:
        json.dumps(card, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("卡片包含无法编码为标准 JSON 的值") from exc
    return card


def read_card(path: str | Path) -> dict:
    """支持普通 UTF-8 和 Windows 常见的 UTF-8 BOM JSON 文件。"""
    card = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return validate_card(card)
