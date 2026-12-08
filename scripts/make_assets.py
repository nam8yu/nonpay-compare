#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
대표 이미지(og:image) · favicon.ico 생성
────────────────────────────────────────────────────────────
SNS·메신저 공유 미리보기와 구글 검색 결과, AI 검색 인용 카드에 쓰이는 1200×630 대표 이미지를
`data/nonpay.json` 의 실제 수치로 그린다. 숫자를 손으로 적지 않으므로 데이터를 갱신하면
이미지도 함께 최신이 된다.

    python3 scripts/make_assets.py

산출물
  site/assets/og-cover.png    1200×630  (og:image · Article image · Organization logo)
  site/assets/favicon.ico     32×32 + 16×16 (구형 브라우저·크롤러가 /favicon.ico 를 찾는다)
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA_PATH = ROOT / "data" / "nonpay.json"
FONT_PATH = "/usr/share/fonts/pickle-hwp/NotoSansCJKkr-Regular.otf"

W, H = 1200, 630
PAPER = (248, 250, 252)
CARD = (255, 255, 255)
INK = (15, 23, 42)
INK2 = (51, 65, 85)
MUTED = (95, 107, 124)
LINE = (230, 235, 242)
ACCENT = (15, 118, 110)
ACCENT_SOFT = (207, 233, 227)
MARK_BG = (20, 25, 29)
MARK_FG = (251, 250, 247)


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_PATH, size)


def money(n) -> str:
    return f"{int(n):,}원" if n is not None else "–"


def draw_mark(draw: ImageDraw.ImageDraw, x: int, y: int, size: int) -> None:
    """favicon.svg 와 같은 표식 — 어두운 사각형 + 고리 + 중심점."""
    r = size * 0.22
    draw.rounded_rectangle([x, y, x + size, y + size], radius=r, fill=MARK_BG)
    cx, cy = x + size / 2, y + size / 2
    ring = size * 0.265
    draw.ellipse([cx - ring, cy - ring, cx + ring, cy + ring],
                 outline=MARK_FG, width=max(1, round(size * 0.05)))
    dot = size * 0.081
    draw.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=(12, 107, 93))


def build_og(items: list[dict]) -> Image.Image:
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)

    # 배경: 아주 옅은 틸 워시 (오른쪽 아래)
    wash = Image.new("RGB", (W, H), PAPER)
    wd = ImageDraw.Draw(wash)
    wd.ellipse([760, 260, 1500, 1000], fill=(239, 250, 247))
    img = Image.composite(wash, img, Image.new("L", (W, H), 0))
    img = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(img)
    d.ellipse([690, 210, 1520, 1040], fill=(240, 250, 247))

    # 브랜드
    draw_mark(d, 72, 64, 44)
    d.text((128, 62), "진료비 지도", font=font(28), fill=INK, stroke_width=0)
    d.text((128, 96), "비급여 진료비 비교", font=font(18), fill=MUTED)

    # 제목
    d.text((72, 176), "비급여 진료비,", font=font(62), fill=INK, stroke_width=1, stroke_fill=INK)
    d.text((72, 254), "지역·종별 중간값 비교", font=font(62), fill=INK, stroke_width=1, stroke_fill=INK)

    item_count = len(items)
    sidos = len((items[0].get("by_sido") or [])) if items else 0
    d.text((72, 352), f"2026년 심평원 공개 통계 · {item_count}개 항목 · 시·도 {sidos}개",
           font=font(24), fill=INK2)

    d.line([72, 412, 640, 412], fill=LINE, width=2)
    d.text((72, 432), "같은 검사도 지역과 병원 규모에 따라 값이 다릅니다.",
           font=font(21), fill=MUTED)
    d.text((72, 466), "중간값을 기준으로 내 가격의 위치를 확인하세요.",
           font=font(21), fill=MUTED)

    d.text((72, 552), "nonpaycheck.com", font=font(22), fill=ACCENT)
    d.text((72, 586), "출처 건강보험심사평가원 · 공공누리 제1유형 · 병원급 이상 신고값",
           font=font(16), fill=MUTED)

    # 오른쪽 카드: MRI(허리) 시·도 중간값
    spine = next((i for i in items if i["id"] == "mri_spine"), items[0] if items else None)
    card_x, card_y, card_w, card_h = 730, 108, 398, 414
    d.rounded_rectangle([card_x, card_y, card_x + card_w, card_y + card_h],
                        radius=26, fill=CARD, outline=LINE, width=2)
    if spine:
        name = spine["name"].replace(" (허리·요천추)", " (허리)")
        d.text((card_x + 30, card_y + 28), f"{name} 시·도 중간값", font=font(19), fill=MUTED)
        rows = sorted(spine.get("by_sido") or [], key=lambda r: -r["median"])[:5]
        top = max((r["median"] for r in rows), default=1)
        y = card_y + 72
        for r in rows:
            d.text((card_x + 30, y), r["sido"], font=font(19), fill=INK2)
            bar_x0 = card_x + 96
            bar_x1 = card_x + card_w - 132
            bar_w = (bar_x1 - bar_x0) * (r["median"] / top)
            d.rounded_rectangle([bar_x0, y + 26, bar_x1, y + 30], radius=2, fill=(241, 245, 249))
            d.rounded_rectangle([bar_x0, y + 26, bar_x0 + max(6, bar_w), y + 30],
                                radius=2, fill=ACCENT)
            value = money(r["median"])
            tw = d.textlength(value, font=font(19))
            d.text((card_x + card_w - 30 - tw, y - 2), value, font=font(19), fill=INK, stroke_width=0)
            y += 62
        d.line([card_x + 30, card_y + card_h - 62, card_x + card_w - 30, card_y + card_h - 62],
               fill=LINE, width=1)
        d.text((card_x + 30, card_y + card_h - 46), "전국 중간값 " + money((spine["stats"] or {}).get("median")),
               font=font(17), fill=MUTED)

    return img


def main() -> int:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    items = data["items"]

    og = build_og(items)
    og_path = SITE / "assets" / "og-cover.png"
    og.save(og_path, "PNG", optimize=True)

    ico = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    dd = ImageDraw.Draw(ico)
    draw_mark(dd, 0, 0, 64)
    ico_path = SITE / "assets" / "favicon.ico"
    ico.save(ico_path, sizes=[(16, 16), (32, 32), (48, 48)])
    # 루트 /favicon.ico 도 함께 둔다 — 브라우저·크롤러가 링크 태그 없이 이 경로를 먼저 찾는다.
    root_ico = SITE / "favicon.ico"
    ico.save(root_ico, sizes=[(16, 16), (32, 32), (48, 48)])

    print(f"og-cover.png {og_path.stat().st_size:,}B · favicon.ico {ico_path.stat().st_size:,}B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
