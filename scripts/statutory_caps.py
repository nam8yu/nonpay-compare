#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
보건복지부 고시 제증명수수료 상한 메타 (P0-01)
────────────────────────────────────────────────────────────
· data/statutory_caps.json  — 고시 메타 + 제증명 4개 항목 상한 (원자료 nonpay.json 과 분리)
· site/data/caps.js         — 홈 app.js 가 읽는 window.NP_CAPS (이 파일에서 생성)

판정은 반드시 **엄격한 **초과(>)** 만** 사용한다.
  max == cap 인 신고(예: 진단서 20,000원)는 정상 신고이므로 경고하지 않는다.
  평균·중간값 같은 통계값은 판정 대상이 아니다.
"""

from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META_PATH = ROOT / "data" / "statutory_caps.json"
SITE = ROOT / "site"
CLIENT_JS_PATH = SITE / "data" / "caps.js"

CERT_SLUGS = (
    "medical-certificate",
    "english-medical-certificate",
    "injury-certificate",
    "employment-checkup-certificate",
)

_CACHE: dict | None = None


def load() -> dict:
    global _CACHE
    if _CACHE is None:
        _CACHE = json.loads(META_PATH.read_text(encoding="utf-8"))
    return _CACHE


def reload() -> dict:
    global _CACHE
    _CACHE = None
    return load()


def regulation() -> dict:
    return load()["regulation"]


def items() -> dict:
    return load()["items"]


def by_slug(slug: str | None) -> dict | None:
    if not slug:
        return None
    return items().get(slug)


def by_id(item_id: str | None) -> dict | None:
    if not item_id:
        return None
    for meta in items().values():
        if meta.get("id") == item_id:
            return meta
    return None


def classify(min_prc, max_prc, cap) -> str:
    """상한 대비 신고 범위 판정 (엄격 초과만 경고 대상).

    반환: "none" | "below" | "equal" | "zero" | "over_max" | "over_both"
      - below     : max < cap
      - equal     : max == cap (경고 없음)
      - zero      : min == 0 이고 max <= cap (기존 ‘병원 확인 필요’ 유지, 상한 경고 없음)
      - over_max  : min <= cap < max (최고액만 초과)
      - over_both : cap < min <= max (최저·최고 모두 초과)
    """
    if cap is None or max_prc is None:
        return "none"
    if max_prc <= cap:
        if min_prc is not None and min_prc == 0:
            return "zero"
        return "equal" if max_prc == cap else "below"
    if min_prc is not None and min_prc > cap:
        return "over_both"
    return "over_max"


def is_over(min_prc, max_prc, cap) -> bool:
    return classify(min_prc, max_prc, cap) in ("over_max", "over_both")


def esc(text) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def won(value) -> str:
    if value is None:
        return "–"
    return f"{int(value):,}원"


def dot(date: str) -> str:
    parts = (date or "").split("-")
    if len(parts) == 3:
        return f"{parts[0]}. {int(parts[1])}. {int(parts[2])}."
    return date or ""


def notice_text() -> str:
    return regulation()["notice_text"]


_NOTICE_HEAD = "고시 상한을 초과하는 신고값입니다. "


def notice_body() -> str:
    """notice_text 에서 첫 문장 ‘고시 상한을 초과하는 신고값입니다.’를 뺀 나머지.

    바로 앞 문장이 이미 ‘…은 고시 상한 …을 초과한 신고값입니다.’ 라고 말하는 곳에서만 쓴다.
    같은 뜻의 문장이 연달아 두 번 찍히지 않게 하려는 것이며, 법적 조건·주의 문구는 그대로 둔다.
    """
    text = regulation()["notice_text"]
    return text[len(_NOTICE_HEAD):] if text.startswith(_NOTICE_HEAD) else text


def badge_text() -> str:
    return regulation()["badge_text"]


def home_note() -> str:
    """홈 고시 상한 각주 — ‘확인 필요’의 뜻을 완결 문장으로 맺고 권장 안내문의 본문만 잇는다.

    예전에는 home_note_prefix(‘…뜻이며, ’로 끝남) 뒤에 notice_text 첫 문장
    ‘고시 상한을 초과하는 신고값입니다.’를 그대로 붙여, 서술어가 목적어 없이 떠도는
    파편 문장이 됐다(E4). notice_body()로 앞 중복 문장을 빼고 ‘뜻입니다.’로 끊는다.
    """
    reg = regulation()
    prefix = reg["home_note_prefix"]
    if prefix.endswith("뜻이며, "):
        prefix = prefix[: -len("뜻이며, ")] + "뜻입니다. "
    return prefix + notice_body()


def badge_html() -> str:
    reg = regulation()
    return (f'<span class="cap-badge" title="{esc(reg["badge_title"])}">'
            f'{esc(reg["badge_text"])}</span>')


def cap_ref_html(meta: dict) -> str:
    """홈 전체 항목 표 항목명 옆 ‘고시 상한 20,000원’."""
    return f'<span class="cap-ref">고시 상한 {won(meta["cap"])}</span>'


def cap_sentence(meta: dict) -> str:
    """홈 지역별·종별 블록 안내문 끝에 붙이는 한 문장."""
    return f"고시 상한 {won(meta['cap'])}({regulation()['notice_no']})이 적용되는 제증명 항목입니다."


def cap_line_html(meta: dict, scope: str) -> str:
    """시·도/종별 표 바로 위 고시 기준 줄."""
    return (f'<p class="ic-cap-line"><strong>고시 상한 {won(meta["cap"])}</strong> · '
            f'‘확인 필요’는 {scope} 신고 최고액이 상한을 초과한 값이 포함되어 있음을 뜻합니다.</p>')


def table_cap_note(meta: dict, scope: str, over_count: int) -> str:
    """표 아래 각주에 덧붙이는 고시 안내 + 권장 안내문 전문."""
    reg = regulation()
    base = (f"이 항목은 {reg['notice_no']} 별표 연번 {meta['schedule_no']} "
            f"‘{meta['schedule_name']}’ 상한 {won(meta['cap'])}이 적용되는 제증명 항목입니다. ")
    if over_count > 0:
        base += (f"‘확인 필요’가 붙은 {scope} 신고 범위에는 상한을 초과하는 신고값이 포함되어 있습니다. "
                 f"{notice_body()}")
    else:
        # 종별 표에 초과 신고가 없어도 notice_text 첫 문장(‘고시 상한을 초과하는 신고값입니다.’)을
        # 그대로 붙이면 앞 문장 ‘상한 이내입니다.’와 모순된다(E5) — notice_body()만 붙인다.
        base += (f"{scope} 표의 신고 최고액은 상한 이내입니다. "
                 f"상한을 초과하는 병원은 병원별 신고 가격 카드의 ‘확인 필요’ 표시에서 확인할 수 있습니다. "
                 f"{notice_body()}")
    return base


def compare_cap_line_html(meta: dict) -> str:
    """항목 페이지 견적 비교 영역 상단 고시 기준 줄."""
    reg = regulation()
    return (f'<p class="ic-cap-ref"><strong>고시 상한 {won(meta["cap"])}</strong> · '
            f'{esc(reg["notice_no"])} 별표 연번 {meta["schedule_no"]} '
            f"‘{esc(meta['schedule_name'])}’ · "
            f'<a href="{esc(reg["source_url"])}" target="_blank" rel="noopener">고시 원문</a></p>')


def quote_cap_line_html(meta: dict) -> str:
    """홈 견적 위젯 상단 고시 기준 줄 (app.js 와 같은 마크업)."""
    reg = regulation()
    return (f'<p class="q-cap"><strong>고시 상한 {won(meta["cap"])}</strong> · '
            f'{esc(reg["notice_no"])} 별표 연번 {meta["schedule_no"]} '
            f"‘{esc(meta['schedule_name'])}’ · "
            f'<a href="{esc(reg["source_url"])}" target="_blank" rel="noopener">고시 원문</a></p>')


def cap_box_html(meta: dict, hi) -> str:
    """항목 페이지 상단 ic-sum 안 고시 상한 박스 (4개 제증명 항목 전용)."""
    reg = regulation()
    over = hi is not None and int(hi) > int(meta["cap"])
    conds = "".join(f"<li>{esc(c)}</li>" for c in meta.get("conditions") or [])
    warn = ""
    if over:
        warn = (f'<p class="cap-box-warn">{badge_html()} '
                f'<span class="cap-box-warn-t">이 항목의 전국 최고 신고액 {won(hi)}은 고시 상한 '
                f'{won(meta["cap"])}을 초과한 신고값입니다. {esc(notice_body())}</span></p>')
    head_badge = badge_html() if over else ""
    return (
        f'<div class="cap-box" id="statutory-cap" aria-label="보건복지부 고시 상한">\n'
        f'    <div class="cap-box-head"><span class="cap-box-kicker">보건복지부 고시 상한</span>{head_badge}</div>\n'
        f'    <div class="cap-box-main"><strong class="cap-box-amount">{won(meta["cap"])}</strong>'
        f'<span class="cap-box-for">별표 연번 {meta["schedule_no"]} ‘{esc(meta["schedule_name"])}’ · '
        f'{esc(meta.get("unit") or "1통")} 기준</span></div>\n'
        f'    <p class="cap-box-meta">{esc(reg["name"])} · {esc(reg["notice_no"])} · '
        f'시행 {dot(reg["effective_date"])} · 확인 {dot(reg["checked_date"])} · '
        f'<a href="{esc(reg["source_url"])}" target="_blank" rel="noopener noreferrer">고시 원문</a></p>\n'
        f'    <p class="cap-box-basis"><span class="cap-box-label">별표 기준</span> {esc(meta["basis"])}</p>\n'
        f'    <ul class="cap-box-cond">{conds}</ul>\n'
        f'    {warn}\n'
        f'  </div>'
    )


def cap_src_rows_html(meta: dict) -> str:
    """항목 페이지 ‘자료 출처와 기준일’ 목록에 넣는 고시 행."""
    reg = regulation()
    return (
        f'<div><dt>고시 상한</dt><dd>{won(meta["cap"])} '
        f'(별표 연번 {meta["schedule_no"]} ‘{esc(meta["schedule_name"])}’)</dd></div>\n'
        f'      <div><dt>고시 근거</dt><dd>{esc(reg["name"])} · {esc(reg["notice_no"])} · '
        f'시행 {dot(reg["effective_date"])} · 확인 {dot(reg["checked_date"])} · '
        f'<a href="{esc(reg["source_url"])}" target="_blank" rel="noopener noreferrer">원문</a></dd></div>'
    )


def build_client_js() -> str:
    """site/data/caps.js 내용 — 홈 app.js 용 window.NP_CAPS."""
    data = load()
    payload = {
        "schema": data.get("schema", 1),
        "regulation": data["regulation"],
        "items": data["items"],
    }
    head = ("/* 진료비 지도 — 보건복지부 고시 상한 메타\n"
            "   data/statutory_caps.json 에서 scripts/statutory_caps.py 가 생성합니다. 직접 고치지 마세요. */\n")
    return head + "window.NP_CAPS = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"


def write_client_js() -> Path:
    CLIENT_JS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CLIENT_JS_PATH.write_text(build_client_js(), encoding="utf-8")
    return CLIENT_JS_PATH


if __name__ == "__main__":
    p = write_client_js()
    print(f"caps.js 생성 → {p.relative_to(ROOT)}")
