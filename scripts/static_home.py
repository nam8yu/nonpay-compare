#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
홈 첫 상태 정적 렌더 (P1)
────────────────────────────────────────────────────────────
`site/assets/app.js` 가 브라우저에서 그리던 첫 화면(기본 항목 · 전국 기준)을
빌드 시점에 HTML 로 미리 그려 넣는다. 목적은 세 가지다.

  1. 자바스크립트를 실행하지 않는 크롤러(AI 검색·공유 미리보기)가 표를 읽는다.
  2. 첫 렌더에서 요약 카드가 자라며 아래 블록을 밀어내던 CLS(0.253)를 없앤다.
  3. app.js 는 "선택이 바뀔 때 덮어쓰기"만 맡는다(정적 렌더가 있으면 첫 렌더를 건너뛴다).

마크업은 app.js 의 render 함수와 **같은 문자열**을 만든다. app.js 쪽 로직을 고치면
이 파일도 같이 고쳐야 하며, 어긋나면 `scripts/check_static_home.py` 가 잡는다.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import statutory_caps

SITE = Path(__file__).resolve().parent.parent / "site"
DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "nonpay.json"
HOSP_MANIFEST_PATH = Path(__file__).resolve().parent.parent / "data" / "hosp_manifest.json"


def load_hosp_totals() -> dict:
    """data/hosp_manifest.json 의 합계 — 의료기관 수(ykiho 기준)·신고 자료 건수·신고 가격 적용일 범위·수집일."""
    if not HOSP_MANIFEST_PATH.exists():
        raise SystemExit(f"{HOSP_MANIFEST_PATH} 가 없습니다.")
    manifest = json.loads(HOSP_MANIFEST_PATH.read_text(encoding="utf-8")) or {}
    totals = manifest.get("totals") or {}
    items = manifest.get("items") or {}
    adts_min = [m.get("adt_min") for m in items.values() if m.get("adt_min")]
    adts_max = [m.get("adt_max") for m in items.values() if m.get("adt_max")]
    return {
        "hospitals": int(totals.get("hospitals_global") or 0),
        "rows": int(totals.get("rows") or 0),
        "adt_min": min(adts_min) if adts_min else "",
        "adt_max": max(adts_max) if adts_max else "",
        "collected": manifest.get("generated") or "",
    }

CL_ORDER = ["상급종합", "종합병원", "병원"]
TOP_REGIONS = 6
QUICK_PICKS = ["dose", "mri_spine", "us_abdomen", "implant", "endo_sedation",
               "room_1p", "shingles", "cert_diagnosis"]

# app.js 의 GUIDE_INFO 중 첫 화면에서 쓰는 항목 (기본 항목 = 데이터 첫 번째)
GUIDE_INFO = {
    "guides/nonpay-basics.html": ("비급여·선택진료·전액본인부담, 뭐가 다른가요",
                                  "진료비 고지서의 네 가지 표기와 병원 비급여 고지 확인 방법."),
    "guides/insurance-claim.html": ("비급여 진료비, 실손보험으로 돌려받는 방법",
                                    "병원에서 챙길 서류, 청구 경로, 3년의 기한, 반려되는 이유."),
    "guides/mri-cost-guide.html": ("MRI 비용, 무엇이 가격을 가르나",
                                   "부위·조영제·종별에 따른 차이와 2026년 지역별 중간값."),
    "guides/ultrasound-guide.html": ("복부·갑상선·유방 초음파, 가격이 다른 이유",
                                     "검사 범위와 장비, 판독 방식에 따라 갈리는 초음파 값."),
    "guides/endoscopy-sedation-guide.html": ("수면 위내시경, 진정료가 따로 붙는 이유",
                                             "진정관리료와 검사비를 나눠 보는 법, 예약 전 확인 사항."),
    "guides/dental-implant-cost.html": ("임플란트·크라운, 견적서에서 확인할 것",
                                        "재료별 가격 차이와 뼈이식·발치 같은 추가 비용."),
    "guides/physical-therapy-cost.html": ("체외충격파·도수치료, 관리급여 전환과 회차권",
                                          "도수치료 관리급여 기준과 체외충격파 회차권 계산법."),
    "guides/hospital-room-cost.html": ("상급병실료, 하루 차액이 총액이 되는 순간",
                                       "1인실·2인실 차액 계산과 입원 전 확인 사항."),
    "guides/vaccine-cost.html": ("대상포진·독감 예방접종, 병원마다 왜 다를까",
                                 "백신 종류와 접종 시기, 병원별 가격 차이의 이유."),
    "guides/medical-certificate-cost.html": ("진단서·영문 진단서 수수료, 왜 병원마다 다를까",
                                             "제증명 수수료의 기준과 발급 전에 알아둘 점."),
    "guides/hospital-type-price.html": ("비급여 진료비, 병원 종별·지역별 차이",
                                        "종별·장비·재료가 비급여 가격을 가르는 구조."),
    "guides/checkup-nonpay.html": ("건강검진과 비급여, 어디까지가 무료인가",
                                   "국가검진 항목과 추가 비급여 검사를 구분하는 법."),
}

ITEM_GUIDE = {
    "dose": "guides/physical-therapy-cost.html",
    "shockwave": "guides/physical-therapy-cost.html",
    "prolo": "guides/hospital-type-price.html",
    "mri_brain": "guides/mri-cost-guide.html",
    "mri_spine": "guides/mri-cost-guide.html",
    "mri_neck": "guides/mri-cost-guide.html",
    "us_abdomen": "guides/ultrasound-guide.html",
    "us_thyroid": "guides/ultrasound-guide.html",
    "us_breast": "guides/ultrasound-guide.html",
    "endo_sedation": "guides/endoscopy-sedation-guide.html",
    "implant": "guides/dental-implant-cost.html",
    "crown": "guides/dental-implant-cost.html",
    "room_1p": "guides/hospital-room-cost.html",
    "room_2p": "guides/hospital-room-cost.html",
    "shingles": "guides/vaccine-cost.html",
    "flu": "guides/vaccine-cost.html",
    "cert_diagnosis": "guides/medical-certificate-cost.html",
    "cert_en": "guides/medical-certificate-cost.html",
    "chuna": "guides/nonpay-basics.html",
    "lasik": "guides/nonpay-basics.html",
}

CATEGORY_GUIDE = {
    "재활·물리치료": "guides/physical-therapy-cost.html",
    "영상검사": "guides/mri-cost-guide.html",
    "내시경·검사": "guides/endoscopy-sedation-guide.html",
    "치과": "guides/dental-implant-cost.html",
    "입원·병실": "guides/hospital-room-cost.html",
    "예방접종": "guides/vaccine-cost.html",
    "제증명": "guides/medical-certificate-cost.html",
    "한방": "guides/nonpay-basics.html",
    "안과": "guides/nonpay-basics.html",
}


def esc(value) -> str:
    text = "" if value is None else str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def money(n) -> str:
    return "–" if n is None else f"{int(n):,}원"


def js_round(x: float) -> int:
    return int(math.floor(x + 0.5))


def pct(n) -> str:
    if n is None or not math.isfinite(n):
        return "–"
    r = js_round(n)
    if r == 0:
        return "0%"
    return ("+" if r > 0 else "\u2212") + str(abs(r)) + "%"


def subject(word: str) -> str:
    if not word:
        return "가"
    last = ord(word[-1]) - 0xAC00
    return "이" if 0 <= last < 11172 and last % 28 != 0 else "가"


def josaEul(word: str) -> str:
    """받침에 따라 을/를 (재료→를·백신→을·제품→을·렌즈→를)."""
    if not word:
        return "를"
    last = ord(word[-1]) - 0xAC00
    return "을" if 0 <= last < 11172 and last % 28 != 0 else "를"


def josaEunNeun(word: str) -> str:
    """마지막 한글 글자의 받침으로 은/는을 고른다(괄호·영문·숫자 뒤는 건너뛴다).

    예: 도수치료 (1회)→는 · 임플란트 (1치아)→는 · 드림렌즈 (각막교정렌즈)→는 ·
    인레이 (재료별)→은 · 조절성 인공수정체 (다초점·난시교정 등)→은.
    scripts/build_pages.py 의 josa_은는 과 같은 규칙이다.
    """
    for ch in reversed(str(word)):
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            return "은" if (code - 0xAC00) % 28 else "는"
    return "는"


def delta_class(n) -> str:
    if n is None:
        return "mid"
    if abs(n) < 3:
        return "mid"
    return "up" if n > 0 else "down"


def clamp(n: float) -> float:
    return max(0.0, min(100.0, n))


def stat(label: str, value: str, hint: str) -> str:
    return ('<div class="stat"><span class="s-label">' + esc(label) + "</span>" +
            '<span class="s-value">' + value + "</span>" +
            '<span class="hint">' + esc(hint or "") + "</span></div>")


def summary_html(item: dict, sidos: list[str]) -> str:
    """app.js renderSummary — 전국 기준(state.sido 없음)."""
    s = item.get("stats") or {}
    cl_rows = sorted(item.get("by_cl") or [], key=lambda r: -r["median"])
    spread = None
    if len(cl_rows) > 1 and cl_rows[-1]["median"]:
        spread = cl_rows[0]["median"] / cl_rows[-1]["median"]
    if len(cl_rows) > 1:
        spread_hint = cl_rows[0]["cl"] + " ↔ " + cl_rows[-1]["cl"]
    elif cl_rows:
        spread_hint = cl_rows[0]["cl"] + " 통계만 공개"
    else:
        spread_hint = "자료 없음"
    if is_converted(item):
        return "".join([
            stat("관리급여", "2026. 7. 1. 전환", "비급여 가격 비교를 중단했습니다"),
            stat("본인부담", "수가·부담률", "항목 페이지에서 확인"),
            stat("인정 기준", "주 2회", "연 15회(예외 인정 시 24회)"),
            stat("비급여 신고 중간값", money(s.get("median")), "참고자료 · 급여 본인부담과 다름"),
        ])
    kind = VAR_KIND.get(item["id"], "제품·재료")
    if is_variant(item):
        third = stat("대표값 계산", f"{kind}별 중간값",
                     f"코드 {s.get('code_count') or len(item.get('variants') or [])}개의 중앙값")
        first_hint = f"{kind}별 중간값의 중앙값"
    else:
        third = stat("전국 평균", money(s.get("avg")), "평균은 비싼 병원 쪽으로 끌립니다")
        first_hint = "병원급 이상 신고값의 중간"
    return "".join([
        stat("전국 대표값" if is_variant(item) else "전국 중간값", money(s.get("median")), first_hint),
        stat("시·도별 대표값" if is_variant(item) else "시·도 중간값", f"{len(sidos)}개 지역", "지역을 고르면 전국과 비교"),
        third,
        stat("종별 격차", f"약 {spread:.1f}배" if spread else "–", spread_hint),
    ])


SMALL_SAMPLE_MAX = 3
_SIDO_COUNTS_CACHE: dict | None = None


def load_sido_counts() -> dict:
    """data/hosp_manifest.json 의 항목별 시·도 신고 의료기관 수(hospitals)·신고 건수(rows).
    app.js 는 data/region_counts.js 에서 같은 값을 읽는다(빌드가 manifest 로 만든다)."""
    global _SIDO_COUNTS_CACHE
    if _SIDO_COUNTS_CACHE is None:
        manifest = json.loads(HOSP_MANIFEST_PATH.read_text(encoding="utf-8")) or {}
        _SIDO_COUNTS_CACHE = {slug: (m.get("sido_counts") or {})
                              for slug, m in (manifest.get("items") or {}).items()}
    return _SIDO_COUNTS_CACHE


def _region_count(item: dict, sido: str) -> dict | None:
    c = (load_sido_counts().get(item.get("slug") or item["id"]) or {}).get(sido)
    if not c:
        return None
    return {"hospitals": int(c.get("hospitals") or 0), "rows": int(c.get("rows") or 0)}


def _region_row(r: dict, s: dict, max_median: int, nat_word: str = "전국 중간값",
                 c: dict | None = None) -> str:
    d = ((r["median"] - s["median"]) / s["median"] * 100) if s.get("median") else None
    tip = f"{nat_word} 대비 {pct(d)}"
    small = bool(c and c["hospitals"] > 0 and c["hospitals"] <= SMALL_SAMPLE_MAX)
    full_tip = tip + (f" · 신고 의료기관 {c['hospitals']}곳 · 신고 {c['rows']}건"
                      + (f" · 표본 적음({SMALL_SAMPLE_MAX}곳 이하)" if small else "") if c else "")
    cnt = (f'<span class="scount">{c["hospitals"]:,}곳'
           + (f'<span class="ss-badge">표본 적음</span>' if small else "") + "</span>") if c else ""
    return ('<button type="button" class="srow' + (" is-small" if small else "") + '" data-sido="' + esc(r["sido"]) +
            '" aria-pressed="false" title="' + esc(full_tip) + '" aria-label="' + esc(r["sido"] + " " + full_tip) + '">' +
            '<span class="sname"><span class="sname-t">' + esc(r["sido"]) + "</span>" + cnt + "</span>" +
            '<span class="sbar"><i style="width:' +
            f"{max(3, r['median'] / max_median * 100):.1f}" + '%"></i></span>' +
            '<span class="sval">' + money(r["median"]) + "</span>" +
            '<span class="sdelta ' + delta_class(d) + '">' + pct(d) + "</span>" +
            "</button>")


def region_html(item: dict) -> str:
    s = item.get("stats") or {}
    rows = sorted(item.get("by_sido") or [], key=lambda r: -r["median"])
    if not rows:
        return '<p class="plain">이 항목은 지역별 통계가 없습니다.</p>'
    max_median = max(r["median"] for r in rows)
    nat_word = "전국 대표값" if is_variant(item) else "전국 중간값"
    return "".join(_region_row(r, s, max_median, nat_word, _region_count(item, r["sido"]))
                   for r in rows[:TOP_REGIONS])


def region_note_html(item: dict, sidos: list[str]) -> str:
    rows = sorted(item.get("by_sido") or [], key=lambda r: -r["median"])
    if not rows:
        return ""
    parts = []
    if len(rows) > 1 and rows[0]["median"] and rows[-1]["median"]:
        base_word = "시·도 대표값" if is_variant(item) else "시·도 중간값"
        parts.append(base_word + "이 가장 높은 곳은 " + rows[0]["sido"] + " " + money(rows[0]["median"]) +
                     ", 가장 낮은 곳은 " + rows[-1]["sido"] + " " + money(rows[-1]["median"]) +
                     " (" + f"{rows[0]['median'] / rows[-1]['median']:.1f}" + "배).")
    missing = [name for name in sidos if name not in {r["sido"] for r in rows}]
    if missing:
        parts.append("표시되지 않은 지역: " + ", ".join(missing))
    parts.append(f"지역 이름 아래 숫자는 그 항목을 신고한 병원급 이상 의료기관 수(ykiho 기준)이고, "
                 f"{SMALL_SAMPLE_MAX}곳 이하는 ‘표본 적음’으로 표시합니다.")
    small = [(r["sido"], _region_count(item, r["sido"])["hospitals"]) for r in rows
             if (_region_count(item, r["sido"]) or {}).get("hospitals", 0) and
             (_region_count(item, r["sido"]) or {}).get("hospitals", 0) <= SMALL_SAMPLE_MAX]
    if small:
        parts.append("이 항목의 ‘표본 적음’ 지역: " + ", ".join(f"{sd} {n}곳" for sd, n in small) + ".")
    if is_variant(item):
        kind = VAR_KIND.get(item["id"], "제품·재료")
        vs = (item.get("variants") or [])[:3]
        vtxt = " · ".join(f"{v['name']} {money(v['median'])}" for v in vs)
        more = f" 등 {len(item.get('variants') or [])}개" if len(item.get("variants") or []) > 3 else ""
        parts.append("이 항목은 코드가 여러 개라 ‘시·도 대표값’은 그 지역에서 공개된 코드별 중간값의 중앙값입니다. "
                     f"{kind}별 전국 중간값({vtxt}{more})과는 계산 범위가 다릅니다.")
    parts.append("지역 이름을 누르면 그 지역 기준으로 요약과 신고 가격 기준선 비교가 바뀝니다.")
    cap = statutory_caps.by_slug(item.get("slug") or item["id"])
    if cap:
        parts.append(statutory_caps.cap_sentence(cap))
    return " ".join(parts)


def region_toggle_html(item: dict) -> tuple[str, bool]:
    rows = item.get("by_sido") or []
    if len(rows) > TOP_REGIONS:
        return f"{len(rows)}개 지역 전체 보기", False
    return "", True


def cl_html(item: dict) -> str:
    rows = sorted(item.get("by_cl") or [],
                  key=lambda r: CL_ORDER.index(r["cl"]) if r["cl"] in CL_ORDER else 99)
    if not rows:
        return '<p class="plain">이 항목은 종별 통계가 없습니다.</p>'
    max_median = max(r["median"] for r in rows)
    national = (item.get("stats") or {}).get("median")
    out = []
    for r in rows:
        d = ((r["median"] - national) / national * 100) if national else None
        out.append('<div class="clcard">' +
                   '<div class="cl-top"><span class="cl-name">' + esc(r["cl"]) + "</span>" +
                   '<strong class="cl-price">' + money(r["median"]) + "</strong></div>" +
                   '<div class="clbar"><i style="width:' +
                   f"{max(4, r['median'] / max_median * 100):.1f}" + '%"></i></div>' +
                   '<div class="cl-foot"><span class="badge ' + delta_class(d) + '">' +
                   pct(d) + "</span>" +
                   '<span class="cl-note">' + ("전국 대표값 대비" if is_variant(item) else "전국 중간값 대비") + "</span></div>" +
                   "</div>")
    return "".join(out)


def cl_insight_html(item: dict) -> str:
    rows = item.get("by_cl") or []
    if not rows:
        return ""
    by_high = sorted(rows, key=lambda r: -r["median"])
    hi, lo = by_high[0], by_high[-1]
    if len(rows) == 1:
        one = rows[0]
        text = "이 항목은 " + one["cl"] + " 통계만 공개되어 있습니다."
        if one.get("min") is not None and one.get("min") == one.get("max"):
            text += " 신고된 값이 " + money(one["median"]) + " 하나뿐이라 참고용으로만 보세요."
    elif hi["median"] == lo["median"] and hi["cl"] != lo["cl"]:
        text = "공개된 종별 " + ("대표값" if is_variant(item) else "중간값") + "이 모두 " + money(hi["median"]) + "으로 같습니다."
    elif hi.get("min") is not None and hi.get("min") == hi.get("max") and hi["median"] == hi["avg"]:
        text = (hi["cl"] + " 통계가 한 가지 값(" + money(hi["median"]) +
                ")으로만 모여 있어 참고용입니다.")
    else:
        text = (hi["cl"] + subject(hi["cl"]) + " " + lo["cl"] + "보다 약 " +
                f"{hi['median'] / lo['median']:.1f}" + "배 높습니다. " +
                money(hi["median"]) + " vs " + money(lo["median"]))
    cap = statutory_caps.by_slug(item.get("slug") or item["id"])
    if cap:
        text += " " + statutory_caps.cap_sentence(cap)
    return text


def guide_for(item: dict) -> tuple[str, str, str]:
    file = ITEM_GUIDE.get(item["id"]) or CATEGORY_GUIDE.get(item["category"]) or "guides/nonpay-basics.html"
    title, desc = GUIDE_INFO.get(file, GUIDE_INFO["guides/nonpay-basics.html"])
    return file, title, desc


def dot(date: str) -> str:
    parts = (date or "").split("-")
    if len(parts) == 3:
        return f"{parts[0]}. {int(parts[1])}. {int(parts[2])}."
    return date or ""


def detail_html(item: dict, items: list[dict]) -> str:
    """app.js renderDetail — 전국 기준."""
    s = item.get("stats") or {}
    guide_file, guide_title, guide_desc = guide_for(item)
    parts = ['<div class="detail-grid"><div class="detail-main">']
    parts.append('<div class="detail-title"><h3>' + esc(item["name"]) + "</h3>" +
                 "<span>" + esc(item["category"]) + " · " + esc(item.get("unit")) + " 기준</span></div>")
    parts.append('<dl class="kv">')
    parts.append("<dt>심평원 항목명</dt><dd>" + esc(item.get("official_name")) + "</dd>")
    parts.append("<dt>통계 기준일</dt><dd>" + esc(dot(item.get("standard_date"))) + "</dd>")
    parts.append('<dt>통계 코드</dt><dd class="code">' +
                 ", ".join(esc(c) for c in item.get("codes") or []) + "</dd>")
    if s.get("basis") == "variant_median":
        parts.append("<dt>대표값 계산</dt><dd>대표값은 코드별 신고 중간값의 중앙값(코드 " +
                     str(s.get("code_count") or len(item.get("codes") or [])) + "개)</dd>")
    cap = statutory_caps.by_slug(item.get("slug") or item["id"])
    if cap:
        reg = statutory_caps.regulation()
        parts.append("<dt>고시 상한</dt><dd><strong>" + money(cap["cap"]) + "</strong> · " +
                     esc(reg["notice_no"]) + ' <a class="cap-src-link" href="' +
                     esc(reg["source_url"]) + '" target="_blank" rel="noopener">고시 원문</a></dd>')
    parts.append("</dl>")
    note = (cap.get("display_note") if cap and cap.get("display_note") else item.get("note"))
    if note:
        parts.append('<p class="detail-note">' + esc(note) + "</p>")
    if cap and isinstance(s.get("max"), int) and s["max"] > cap["cap"]:
        reg = statutory_caps.regulation()
        parts.append('<p class="cap-note">' + statutory_caps.badge_html() +
                     ' <span class="cap-note-text">전국 최고 신고액 ' + money(s.get("max")) +
                     "은 고시 상한 " + money(cap["cap"]) + "을 초과한 신고값입니다. " +
                     esc(statutory_caps.notice_body()) + "</span></p>")

    variants = item.get("variants") or []
    if variants:
        vkind = VAR_KIND.get(item["id"], "제품·재료")
        rows = "".join(
            '<tr><th scope="row">' + esc(v["name"]) + '</th><td class="num">' + money(v["median"]) +
            '</td><td class="num">' + money(v.get("avg")) + '</td><td class="num range">' +
            (money(v.get("min")) + " ~ " + money(v.get("max")) if v.get("min") is not None else "–") +
            "</td></tr>"
            for v in variants
        )
        parts.append('<details class="variants"><summary>' + esc(vkind) + '별 전국 중간값 ' +
                     str(len(variants)) + '개 보기</summary><div class="table-wrap"><table>' +
                     '<thead><tr><th scope="col">구분</th><th scope="col">코드별 전국 중간값</th>' +
                     '<th scope="col">코드별 평균</th><th scope="col">코드별 전국 신고 최저~최고</th></tr></thead><tbody>' +
                     rows + "</tbody></table></div></details>")

    sibs = [x for x in items if x["category"] == item["category"] and x["id"] != item["id"]]
    if sibs:
        parts.append('<div class="related"><span class="related-label">같은 분류 다른 항목</span>' +
                     '<div class="quick">' + "".join(
                         '<button type="button" data-item="' + esc(x["id"]) + '">' + esc(x["name"]) + "</button>"
                         for x in sibs) + "</div></div>")
    parts.append("</div>")

    parts.append('<aside class="detail-guide">' +
                 '<span class="kicker">이 항목 더 알아보기</span>' +
                 '<a class="guide-card" href="' + guide_file + '">' +
                 '<span class="g-title">' + esc(guide_title) + "</span>" +
                 '<span class="g-desc">' + esc(guide_desc) + "</span>" +
                 '<span class="g-more">가이드 읽기 →</span>' +
                 "</a>" +
                 '<a class="guide-alt" href="guides/insurance-claim.html"><span>실손보험 청구</span><b>서류와 기한 →</b></a>' +
                 "</aside></div>")
    return "".join(parts)


def quick_html(items_by_id: dict) -> str:
    return "".join(
        '<button type="button" data-item="' + esc(i) + '" aria-pressed="' +
        ("true" if i == DEFAULT_ID else "false") + '">' + esc(items_by_id[i]["name"]) + "</button>"
        for i in QUICK_PICKS if i in items_by_id
    )


def gauge_html(o: dict) -> str:
    med_pos = f"{o['medPos']:.1f}"
    lo_txt = o.get("loLabel") if o.get("loLabel") is not None else money(o["lo"])
    hi_txt = o.get("hiLabel") if o.get("hiLabel") is not None else money(o["hi"])
    med_txt = o.get("medLabel") or "전국 중간값"
    return ('<div class="q-gauge" aria-hidden="true">' +
            '<div class="q-track">' +
            '<span class="q-zone" style="width:' + med_pos + '%"></span>' +
            '<span class="q-zone q-zone--high" style="left:' + med_pos + '%"></span>' +
            '<span class="q-med" style="left:' + med_pos + '%"></span>' +
            ('<span class="q-avg" style="left:' + f"{o['avgPos']:.1f}" + '%"></span>' if o.get("avgPos") is not None else "") +
            "</div>" +
            '<div class="q-scale"><span>전국 신고 최저 <b>' + lo_txt + "</b></span>" +
            "<span>전국 신고 최고 <b>" + hi_txt + "</b></span></div>" +
            '<div class="q-legend"><span><i class="lg-med"></i>' + esc(med_txt) + ' ' + money(o["med"]) + "</span>" +
            ('<span><i class="lg-avg"></i>전국 평균 ' + money(o["avg"]) + "</span>" if o.get("avg") is not None else "") +
            "</div></div>")


def quote_html(item: dict) -> str:
    s = item.get("stats") or {}
    if is_converted(item):
        return ('<p class="q-lead">' + esc(item["name"]) + josaEunNeun(item["name"]) + " 2026년 7월 1일부터 <strong>관리급여</strong>로 " +
                '전환되어 비급여 가격 비교를 제공하지 않습니다. 항목 페이지에서 1회 수가와 본인부담률을 확인하세요.</p>')
    if is_variant(item):
        kind = VAR_KIND.get(item["id"], "제품·재료")
        return ('<p class="q-lead">' + esc(item["name"]) + josaEunNeun(item["name"]) + " " + esc(kind) + "마다 중간값이 달라 하나의 대표값으로 " +
                '비교하지 않습니다. 항목 페이지에서 ' + esc(kind) + josaEul(kind) + ' 고른 뒤 비교하세요.</p>')
    med = s.get("median")
    lo = s.get("min") if s.get("min") is not None else js_round(med * 0.5)
    hi = s.get("max") if s.get("max") is not None else js_round(med * 1.8)
    if hi <= lo:
        hi = lo + 1
    lo_label = money(s.get("min")) if s.get("min") is not None else "미공개"
    hi_label = money(s.get("max")) if s.get("max") is not None else "미공개"
    med_pos = clamp((med - lo) / (hi - lo) * 100)
    avg_pos = clamp((s["avg"] - lo) / (hi - lo) * 100) if s.get("avg") is not None else None
    presets = [("전국 중간값", med), ("전국 평균", s.get("avg")), ("전국 최고가", s.get("max"))]
    presets = [(label, v) for label, v in presets if v]
    cap = statutory_caps.by_slug(item.get("slug") or item["id"])
    cap_line = statutory_caps.quote_cap_line_html(cap) if cap else ""
    return cap_line + ('<p class="q-lead">' + esc(item["name"]) + "의 " + "전국 중간값" + "은 <strong>" + money(med) +
            "</strong>입니다. 안내받은 금액을 넣으면 전국 신고 최저 " + lo_label + "~전국 신고 최고 " + hi_label +
            " 범위에서 어디쯤인지 전국 중간값 기준으로 표시해 드립니다.</p>" +
            '<div class="q-presets">' + "".join(
                '<button type="button" data-quote="' + str(v) + '">' + label + " " + money(v) + "</button>"
                for label, v in presets) + "</div>" +
            gauge_html({"lo": lo, "hi": hi, "loLabel": lo_label, "hiLabel": hi_label,
                        "med": med, "medLabel": "전국 중간값", "avg": s.get("avg"),
                        "medPos": med_pos, "avgPos": avg_pos}))


def all_table_html(items: list[dict]) -> str:
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for it in items:
        if it["category"] not in groups:
            groups[it["category"]] = []
            order.append(it["category"])
        groups[it["category"]].append(it)
    out = ['<thead><tr><th scope="col">항목</th><th scope="col">전국 중간값(‘대표값’ 배지 '
           + str(sum(1 for it in items if is_variant(it))) + '개 항목)</th>'
           '<th scope="col">전국 평균</th><th scope="col">전국 신고 최저~최고</th></tr></thead>']
    for cat in order:
        out.append('<tbody><tr class="grp"><th scope="colgroup" colspan="4">' + esc(cat) + "</th></tr>")
        for it in groups[cat]:
            s = it.get("stats") or {}
            cap = statutory_caps.by_slug(it.get("slug") or it["id"])
            rng = (money(s.get("min")) + " ~ " + money(s.get("max"))
                   if s.get("min") is not None
                   else ("전국 최고 " + money(s.get("max")) if s.get("max") is not None else "–"))
            if cap and s.get("max") is not None and s["max"] > cap["cap"]:
                rng += " " + statutory_caps.badge_html()
            item_cell = ('<button type="button" class="linkish" data-item="' + esc(it["id"]) + '">' +
                         esc(it["name"]) + "</button>" +
                         (" " + statutory_caps.cap_ref_html(cap) if cap else ""))
            out.append("<tr><td>" + item_cell + "</td>" +
                       '<td class="num">' + ("관리급여" if is_converted(it) else
                                              money(s.get("median")) + (' <span class="badge mid">대표값</span>' if is_variant(it) else "")) + "</td>" +
                       '<td class="num">' + ("–" if (is_converted(it) or is_variant(it)) else money(s.get("avg"))) + "</td>" +
                       '<td class="num range">' + rng + "</td></tr>")
        out.append("</tbody>")
    return "".join(out)


def item_options_html(items: list[dict]) -> str:
    """app.js buildItemSelect 와 같은 optgroup·option 마크업 — JS off 첫 화면에도 선택지를 미리 그린다."""
    groups: dict[str, list[dict]] = {}
    order: list[str] = []
    for it in items:
        if it["category"] not in groups:
            groups[it["category"]] = []
            order.append(it["category"])
        groups[it["category"]].append(it)
    return "".join(
        '<optgroup label="' + esc(cat) + '">' + "".join(
            '<option value="' + esc(it["id"]) + '">' + esc(it["name"]) + "</option>"
            for it in groups[cat]) + "</optgroup>"
        for cat in order)


def sido_options_html(sidos: list[str]) -> str:
    """app.js buildSidoSelect 와 같은 시·도 선택지."""
    return '<option value="">전국</option>' + "".join(
        '<option value="' + esc(s) + '">' + esc(s) + "</option>" for s in sidos)


def dates_text(meta: dict) -> str:
    """홈 표시용 통계 기준일 범위 — '2026. 12. 2. ~ 12. 20.' (app.js 표기와 같게)."""
    dates = meta.get("standard_dates") or []
    dates = sorted(dates) if dates else [meta.get("standard_date") or ""]
    first = dates[0] or ""
    last = dates[-1] or ""

    def pretty(d: str) -> str:
        p = (d or "").split("-")
        return f"{p[0]}. {int(p[1])}. {int(p[2])}." if len(p) == 3 else (d or "—")

    if first == last:
        return pretty(first)
    lp = last.split("-")
    # app.js 의 표기("12. 20.")와 같은 모양으로 맞춘다.
    tail = f"{int(lp[1])}. {int(lp[2])}." if len(lp) == 3 else "—"
    return pretty(first) + " ~ " + tail


def stamp_text(meta: dict) -> str:
    # 2026-12-26(1번): 배지 ‘2026년 심평원 최신 통계’와 겹쳐 ‘통계 통계’로 읽히지 않게 ‘기준일’로 쓴다.
    return "기준일 " + dates_text(meta)


def dates_list_text(meta: dict) -> str:
    """항목별 통계 기준일 목록 — '2026. 12. 2. · 2026. 12. 7. · 2026. 12. 20.' (데이터에서 계산)."""
    dates = sorted(d for d in (meta.get("standard_dates") or []) if d)
    out = []
    for d in dates:
        p = d.split("-")
        out.append(f"{p[0]}. {int(p[1])}. {int(p[2])}." if len(p) == 3 else d)
    return " · ".join(out)


DEFAULT_ID = ""


DEFAULT_ITEM = "mri_spine"   # 첫 화면 기본 항목 = 허리·요천추 MRI
CONVERTED = {"dose"}          # 2026-07-01 관리급여 전환 — 비급여 비교 중단
VAR_KIND = {
    "implant": "재료", "inlay": "재료", "crown": "재료",
    "dreamlens": "제품", "shingles": "백신", "flu": "백신",
    "pneumococcal": "백신", "hep_a": "백신", "chickenpox": "백신",
    "cataract_iol": "렌즈",
}


def is_variant(item: dict) -> bool:
    return (item.get("stats") or {}).get("basis") == "variant_median"


def is_converted(item: dict) -> bool:
    return item.get("id") in CONVERTED


def build_static(items: list[dict], meta: dict) -> dict[str, str]:
    """홈 첫 상태 마크업 묶음. 기본 항목은 허리·요천추 MRI다."""
    global DEFAULT_ID
    by_id = {it["id"]: it for it in items}
    default = by_id.get(DEFAULT_ITEM) or items[0]
    DEFAULT_ID = default["id"]
    items_by_id = {it["id"]: it for it in items}
    sidos = meta.get("sidos") or []
    ht = load_hosp_totals()
    toggle_text, toggle_hidden = region_toggle_html(default)
    return {
        "summary": summary_html(default, sidos),
        "region": region_html(default),
        "region-note": region_note_html(default, sidos),
        "region-toggle": toggle_text,
        "region-toggle-hidden": "true" if toggle_hidden else "false",
        "cl": cl_html(default),
        "cl-insight": cl_insight_html(default),
        "detail": detail_html(default, items),
        "quick": quick_html(items_by_id),
        "quote": quote_html(default),
        "all-table": all_table_html(items),
        "cap-home-note": esc(statutory_caps.home_note()),
        "item-options": item_options_html(items),
        "sido-options": sido_options_html(sidos),
        "stamp": stamp_text(meta),
        "stat-dates": dates_text(meta),
        "std-dates-list": dates_list_text(meta),
        "adt-range": f"{ht['adt_min']} ~ {ht['adt_max']}",
        "collected-date": ht["collected"],
        "adt-min": ht["adt_min"],
        "adt-max": ht["adt_max"],
        "collected-raw": ht["collected"],
        "item-count": str(len(items)),
        "sido-count": str(len(sidos)),
        "hosp-count": f"{ht['hospitals']:,}",
        "row-count": f"{ht['rows']:,}",
        "hospitals": str(ht["hospitals"]),
        "rows": str(ht["rows"]),
        "item-id": default["id"],
    }


def apply_to_home(home_text: str, blocks: dict[str, str]) -> str:
    """site/index.html 의 HOME_STATIC 마커 사이를 정적 마크업으로 바꾼다."""
    import re

    out = home_text
    for key, value in blocks.items():
        if key in ("region-toggle-hidden", "item-id"):
            continue
        pattern = re.compile(
            rf"(<!-- HOME_STATIC:{re.escape(key)} -->)(.*?)(<!-- /HOME_STATIC:{re.escape(key)} -->)",
            re.S)
        if not pattern.search(out):
            raise SystemExit(f"site/index.html 에 HOME_STATIC:{key} 마커가 없습니다.")
        out = pattern.sub(lambda m: m.group(1) + value + m.group(3), out)
    return out


if __name__ == "__main__":
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    blocks = build_static(data["items"], data["meta"])
    print(json.dumps({k: (v[:120] + "…") if len(v) > 120 else v for k, v in blocks.items()},
                     ensure_ascii=False, indent=2))
