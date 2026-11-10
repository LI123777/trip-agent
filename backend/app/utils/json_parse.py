"""JSON 解析与修复：模型输出兜底。"""
from __future__ import annotations

import json
import re


def parse_json_loose(text: str) -> dict | list:
    """先严格解析；失败则截取第一个 { 或 [ 到最后一个 } 或 ] 再解析。"""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    for left, right in (("{", "}"), ("[", "]")):
        start = text.find(left)
        end = text.rfind(right)
        if start != -1 and end > start:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                continue
    raise ValueError("无法解析 JSON 输出")


def strip_code_fence(text: str) -> str:
    return re.sub(r"^\s*```(?:json)?|\s*```\s*$", "", text.strip())
