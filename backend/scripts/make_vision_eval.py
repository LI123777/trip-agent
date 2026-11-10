# -*- coding: utf-8 -*-
"""生成 V1 截图评测集：10 张自造聊天/便签截图 + 人工 ground truth。

产出：
- backend/data/vision_eval/images/screenshot_XX.png
- backend/data/vision_eval/labels.jsonl

用法：
    cd D:\agent_program\trip-agent
    python backend/scripts/make_vision_eval.py
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PROJECT = Path(__file__).resolve().parents[2]
OUT_DIR = PROJECT / "backend" / "data" / "vision_eval"
IMG_DIR = OUT_DIR / "images"
FONT_CANDIDATES = [
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/msyhbd.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
]

CASES = [
    {
        "id": "V01", "city": "北京", "days": 3, "budget": 2500,
        "dates": "2026-11-15", "interests": ["历史", "美食"], "constraints": ["不早起"],
        "lines": ["用户：我想去北京玩三天", "预算大概 2500 元", "喜欢历史景点和美食", "11 月 15 日出发", "要求：不要早起"],
        "absent": [],
    },
    {
        "id": "V02", "city": "成都", "days": 2, "budget": 1800,
        "dates": None, "interests": ["自然", "美食"], "constraints": ["带老人"],
        "lines": ["下周去成都玩 2 天", "预算 1800 左右", "想看看自然风景、吃点好吃的", "带着老人，节奏别太赶"],
        "absent": [],
    },
    {
        "id": "V03", "city": "杭州", "days": 4, "budget": 4000,
        "dates": None, "interests": ["历史", "艺术"], "constraints": ["雨天备选"],
        "lines": ["杭州 4 天行程求推荐", "预算 4000 元", "对历史建筑和美术馆感兴趣", "如果下雨要有室内备选方案"],
        "absent": [],
    },
    {
        "id": "V04", "city": "西安", "days": 3, "budget": 3000,
        "dates": None, "interests": ["历史"], "constraints": ["每天最多3个景点"],
        "lines": ["西安三天，预算 3000", "主要看历史古迹", "每天最多安排 3 个景点，别太累"],
        "absent": [],
    },
    {
        "id": "V05", "city": "青岛", "days": 2, "budget": 1500,
        "dates": None, "interests": ["自然", "夜景"], "constraints": [],
        "lines": ["周末去青岛两天", "预算 1500 元", "想看海和夜景"],
        "absent": [],
    },
    {
        "id": "V06", "city": "厦门", "days": 3, "budget": 2600,
        "dates": None, "interests": ["艺术", "美食"], "constraints": ["不爬山"],
        "lines": ["计划和朋友去厦门玩 3 天", "预算 2600", "喜欢艺术展和当地小吃", "不爬山，轻松一点"],
        "absent": [],
    },
    {
        "id": "V07", "city": "大理", "days": 4, "budget": 4500,
        "dates": None, "interests": ["自然"], "constraints": ["不早起"],
        "lines": ["大理四天慢旅行", "预算 4500 元", "主要看自然风景", "不想早起，每天睡到自然醒"],
        "absent": [],
    },
    {
        "id": "V08", "city": "长沙", "days": 2, "budget": 1200,
        "dates": None, "interests": ["美食"], "constraints": ["预算优先"],
        "lines": ["长沙两天，预算 1200", "主要想吃美食", "预算优先，别太贵"],
        "absent": [],
    },
    {
        "id": "V09", "city": "哈尔滨", "days": 3, "budget": None,
        "dates": None, "interests": ["历史"], "constraints": [],
        "lines": ["想去哈尔滨玩三天", "看看历史建筑", "预算还没想好"],
        "absent": ["budget_cny"], "expected_clarification": True,
    },
    {
        "id": "V10", "city": None, "days": 2, "budget": 2000,
        "dates": None, "interests": ["自然"], "constraints": [],
        "lines": ["下周想出去玩两天", "预算 2000 元", "想看自然风景", "城市还没定"],
        "absent": ["city"], "expected_clarification": True,
    },
]


def load_font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def render(case: dict, path: Path) -> None:
    width = 860
    height = max(420, 150 + len(case["lines"]) * 62 + 70)
    image = Image.new("RGB", (width, height), "#F2F2F7")
    draw = ImageDraw.Draw(image)
    # 顶部标题栏
    draw.rounded_rectangle([24, 20, width - 24, 86], radius=16, fill="#FFFFFF")
    title_font = load_font(26)
    small_font = load_font(18)
    draw.text((48, 40), "旅行助手 · 聊天记录", font=title_font, fill="#1C1C1E")
    draw.text((width - 190, 46), "9:41", font=small_font, fill="#8E8E93")
    # 聊天气泡
    font = load_font(24)
    y = 118
    for index, line in enumerate(case["lines"]):
        bubble_width = min(width - 190, 26 * len(line) + 80)
        fill = "#FFFFFF" if index % 2 == 0 else "#D9F7D0"
        x0 = 40 if index % 2 == 0 else width - bubble_width - 40
        draw.rounded_rectangle([x0, y, x0 + bubble_width, y + 52], radius=14, fill=fill)
        draw.text((x0 + 22, y + 13), line, font=font, fill="#1C1C1E")
        y += 66
    draw.text((40, height - 46), "截图评测集（自造，用于 V1 intake 指标）", font=small_font, fill="#8E8E93")
    image.save(path)


def main() -> int:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    labels = []
    for case in CASES:
        path = IMG_DIR / f"{case['id']}.png"
        render(case, path)
        source_text = "\n".join(case["lines"])
        labels.append(
            {
                "id": case["id"],
                "image": str(path.relative_to(OUT_DIR)),
                "source_text": source_text,
                "expected": {
                    "city": case["city"],
                    "days": case["days"],
                    "budget_cny": case["budget"],
                    "dates": case["dates"],
                    "interests": case["interests"],
                    "constraints": case["constraints"],
                },
                "absent_fields": case["absent"],
                "expected_clarification": bool(case.get("expected_clarification", False)),
            }
        )
    (OUT_DIR / "labels.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in labels) + "\n", encoding="utf-8"
    )
    print(f"生成 {len(labels)} 张截图 -> {IMG_DIR}")
    print(f"labels -> {OUT_DIR / 'labels.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
