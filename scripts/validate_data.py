#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
P0-02 데이터 정합성 자동 검증 (치명 · 배포 차단) + 검수 후보 수집 (비차단)
────────────────────────────────────────────────────────────────────────
치명 규칙 (errors → validate_site.py exit 1)
  [data-stat]  nonpay.json 통계 913블록 타입·음수·범위(min≤median≤max, avg∈[min,max])·n/code_count
  [data-cross] nonpay.json ↔ nonpay.js ↔ editorial.json ↔ statutory_caps.json ↔ hosp_manifest.json
               ↔ site/data/hosp/*.json ↔ site/items/*.html ↔ (원자료) 항목명·단위·코드집합·공식명 일치
  [data-dup]   hosp JSON (hospIdx, codeIdx) 중복 · 원자료 (ykiho, npayCd) 중복 · 항목 간 코드 중복
               · 한 ykiho의 병원명 1개
  [data-zero]  hosp_manifest.json zero_rows == hosp JSON 0원 행 재계산 일치
  [data-date]  날짜 형식·실존 날짜·미래 날짜·수집일 이후·meta 기준일 집합·manifest adtFrDd 재계산
               · hosp.updated == manifest.generated 일치

검수 후보 (비차단 — CSV(UTF-8 BOM)·JSON 요약만 기록; 원본 데이터는 건드리지 않는다)
  [rv-null-min] [rv-zero] [rv-cap-over] [rv-range] [rv-dup-name] [rv-label]
  [rv-extreme]  [rv-change]  [rv-date-order]

검수 후보 CSV 열(11개): 항목명, 항목슬러그, 코드, 기관명(ykiho), 시도/종별, 원자료_값,
  이상_유형, 심각도(치명/검수후보), 확인_근거, 처리_방법, 검증_날짜

원자료(/workspace/work/hira-hosp-collected.json)는 없으면 원자료 의존 검사만 건너뛴다(치명 아님).
--prev 를 주면 [rv-change] 가 그 스냅샷(nonpay.json 형식)만 비교한다. 없으면 아래 스냅샷을
자동으로 찾아 비교한다: data/nonpay_prev.json · nonpay_new.json · nonpay_add.json ·
data/recheck_*.json(P2-03: 12-20 재조회 경량 파생 스냅샷 — 저장소 안에서 재현).
저장소 안 재조회 스냅샷이 없을 때만 work/clcd_live_*.json+work/sido_live_*.json(재조회)과
work/nonpay.json.backup-*.json(현재값과 비교)을 찾는다.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RAW_ADT_RE = re.compile(r"^\d{8}$")
TODAY_DEFAULT = lambda: dt.datetime.now(KST).date().isoformat()  # noqa: E731

REVIEW_FIELDS = [
    "항목명", "항목슬러그", "코드", "기관명(ykiho)", "시도/종별", "원자료_값",
    "이상_유형", "심각도(치명/검수후보)", "확인_근거", "처리_방법", "검증_날짜",
]

# 심평원 비급여 통계 응답의 시·도/종별 필드 접미 (검수 근거 표시용)
SIDO_FIELD = [
    ("서울", "Sl"), ("부산", "Ps"), ("대구", "Tg"), ("인천", "Ich"), ("대전", "Dj"),
    ("울산", "Usn"), ("세종", "Sj"), ("경기", "Kyg"), ("강원", "Kaw"), ("충북", "Ccb"),
    ("충남", "Ccn"), ("전북", "Clb"), ("전남광주", "Cln"), ("경북", "Ksb"), ("경남", "Ksn"),
    ("제주", "Chj"),
]
SIDO_SUF = dict(SIDO_FIELD)
CL_FIELD = {"상급종합": "Usgh", "종합병원": "Gnhp", "병원": "Hosp"}

# [rv-change] 임계값 (임시 기준 — 검수 결정 대상)
CHANGE_PCT = 20.0        # |Δ| ≥ 20%
CHANGE_ABS = 10000       # 또는 |Δ| ≥ 10,000원
# [rv-extreme] 임시 기준
EXTREME_FACTOR = 5

FATAL_RULES = ["data-stat", "data-cross", "data-dup", "data-zero", "data-date"]
REVIEW_RULES = ["rv-null-min", "rv-zero", "rv-cap-over", "rv-range", "rv-dup-name",
                "rv-label", "rv-extreme", "rv-change", "rv-date-order"]


# ─────────────────────────────────────────────────────────────────────────
# 공통 도우미
# ─────────────────────────────────────────────────────────────────────────
def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _norm_sido(s: str) -> str:
    return "세종" if s == "세종시" else (s or "")


def _slug_of(it: dict) -> str:
    return it.get("slug") or it["id"]


def _iter_blocks(it: dict):
    """항목의 통계 블록(전국·시도·종별·코드별)을 (문맥키, 블록) 으로 돌려준다."""
    yield "전국", it.get("stats") or {}
    for r in it.get("by_sido") or []:
        yield f"시도:{r.get('sido')}", r
    for r in it.get("by_cl") or []:
        yield f"종별:{r.get('cl')}", r
    for v in it.get("variants") or []:
        yield f"코드:{v.get('code')}", v


def _disp(key: str) -> str:
    return key.replace(":", " ")


def _hosp_ctx(hd: dict, hi: int) -> str:
    x = hd["hosp"][hi]
    return f"{hd['sido'][x[1]]} {hd['sggu'][x[2]]} · {hd['cl'][x[3]]}"


def _row(item: dict | None, slug: str, *, today: str, rule: str, code: str = "", org: str = "",
         region: str = "", value: str = "", kind: str = "", evidence: str = "",
         action: str = "", over_threshold: bool = False) -> dict:
    return {
        "항목명": (item or {}).get("name", ""),
        "항목슬러그": slug,
        "코드": code,
        "기관명(ykiho)": org,
        "시도/종별": region,
        "원자료_값": value,
        "이상_유형": kind,
        "심각도(치명/검수후보)": "검수후보",
        "확인_근거": evidence,
        "처리_방법": action,
        "검증_날짜": today,
        "_rule": rule,
        "_over_threshold": over_threshold,
    }


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, OSError):
        return None


# ─────────────────────────────────────────────────────────────────────────
# 치명 규칙 1 — [data-stat] 통계 913블록 구조·범위
# ─────────────────────────────────────────────────────────────────────────
def check_data_stat(data: dict, errors: list[str]) -> int:
    blocks = 0
    for it in data.get("items") or []:
        slug = _slug_of(it)
        codes = it.get("codes")
        if not isinstance(codes, list) or not codes:
            errors.append(f"[data-stat] {slug}: codes 없음")
            continue
        s = it.get("stats")
        if not isinstance(s, dict):
            errors.append(f"[data-stat] {slug}: stats 블록 없음/형식 오류")
            continue
        if not _is_int(s.get("n")) or s["n"] != len(codes):
            errors.append(f"[data-stat] {slug}: stats.n {s.get('n')!r} ≠ 코드 수 {len(codes)}")
        if not _is_int(s.get("code_count")) or s["code_count"] != len(codes):
            errors.append(f"[data-stat] {slug}: stats.code_count {s.get('code_count')!r} ≠ 코드 수 {len(codes)}")
        basis = s.get("basis")
        nvar = len(it.get("variants") or [])
        if basis not in ("single", "variant_median"):
            errors.append(f"[data-stat] {slug}: stats.basis {basis!r} 이상")
        elif basis == "variant_median" and nvar != len(codes):
            errors.append(f"[data-stat] {slug}: variants {nvar}개 ≠ 코드 {len(codes)}개")
        elif basis == "single" and nvar:
            errors.append(f"[data-stat] {slug}: single 인데 variants {nvar}개")
        # 2026-12-25(12번): 복수 코드 항목의 대표값 = 코드별 중간값의 중앙값이고,
        # 전국 최저·최고 = 코드별 신고값 전체의 최저·최고여야 한다(재계산 대조).
        if basis == "variant_median" and nvar == len(codes) and nvar >= 2:
            vs = [v for v in (it.get("variants") or []) if isinstance(v, dict)]
            vmeds = sorted(v["median"] for v in vs if _is_int(v.get("median")))
            if len(vmeds) == nvar and _is_int(s.get("median")):
                if nvar % 2:
                    mid_v = float(vmeds[nvar // 2])
                else:
                    mid_v = (vmeds[nvar // 2 - 1] + vmeds[nvar // 2]) / 2.0
                if abs(mid_v - s["median"]) > 0.5:
                    errors.append(f"[data-stat] {slug}: 대표값 {s['median']:,} ≠ 코드별 중간값의 중앙값 {mid_v:,.1f}")
            vmins = [v.get("min") for v in vs if _is_int(v.get("min"))]
            vmaxs = [v.get("max") for v in vs if _is_int(v.get("max"))]
            if vmins and _is_int(s.get("min")) and min(vmins) != s["min"]:
                errors.append(f"[data-stat] {slug}: 전국 최저 {s['min']:,} ≠ 코드별 최저의 최소 {min(vmins):,}")
            if vmaxs and _is_int(s.get("max")) and max(vmaxs) != s["max"]:
                errors.append(f"[data-stat] {slug}: 전국 최고 {s['max']:,} ≠ 코드별 최고의 최대 {max(vmaxs):,}")

        # 지역·종별 신고 범위는 전국 신고 최저~최고 안에 있어야 한다.
        if _is_int(s.get("min")) and _is_int(s.get("max")):
            for key, b in _iter_blocks(it):
                if not key.startswith(("시도:", "종별:")) or not isinstance(b, dict):
                    continue
                dname = _disp(key)
                bmn, bmx = b.get("min"), b.get("max")
                if _is_int(bmn) and bmn < s["min"]:
                    errors.append(f"[data-stat] {slug} {dname}: 지역·종별 최저 {bmn:,} < 전국 최저 {s['min']:,}")
                if _is_int(bmx) and bmx > s["max"]:
                    errors.append(f"[data-stat] {slug} {dname}: 지역·종별 최고 {bmx:,} > 전국 최고 {s['max']:,}")

        for key, b in _iter_blocks(it):
            blocks += 1
            d = _disp(key)
            if not isinstance(b, dict):
                errors.append(f"[data-stat] {slug} {d}: 통계 블록 형식 오류")
                continue
            mn, md, av, mx = b.get("min"), b.get("median"), b.get("avg"), b.get("max")
            mn_ok = mn is None or (_is_int(mn) and mn >= 0)
            if not mn_ok:
                errors.append(f"[data-stat] {slug} {d}: min {mn!r} (null 또는 0 이상 정수만 허용)")
            md_ok = _is_int(md) and md >= 0
            if not md_ok:
                errors.append(f"[data-stat] {slug} {d}: median {md!r} (0 이상 정수 아님)")
            av_ok = _is_int(av) and av >= 0
            if not av_ok:
                errors.append(f"[data-stat] {slug} {d}: avg {av!r} (0 이상 정수 아님)")
            mx_ok = _is_int(mx) and mx >= 0
            if not mx_ok:
                errors.append(f"[data-stat] {slug} {d}: max {mx!r} (0 이상 정수 아님)")
            if key.startswith(("시도:", "종별:")):
                n = b.get("n")
                if not _is_int(n) or not (1 <= n <= len(codes)):
                    errors.append(f"[data-stat] {slug} {d}: n {n!r} 범위 이상 (1..{len(codes)})")
            if not mn_ok or not mx_ok:
                continue
            if mn is not None and mn > mx:
                errors.append(f"[data-stat] {slug} {d}: min {mn:,} > max {mx:,}")
            if md_ok and mn is not None and md < mn:
                errors.append(f"[data-stat] {slug} {d}: median {md:,} < min {mn:,}")
            if md_ok and md > mx:
                errors.append(f"[data-stat] {slug} {d}: median {md:,} > max {mx:,}")
            if av_ok and mn is not None and av < mn:
                errors.append(f"[data-stat] {slug} {d}: avg {av:,} < min {mn:,}")
            if av_ok and av > mx:
                errors.append(f"[data-stat] {slug} {d}: avg {av:,} > max {mx:,}")
    return blocks


# ─────────────────────────────────────────────────────────────────────────
# 치명 규칙 2 — [data-cross] 소스 간 항목명·단위·코드집합·공식명 일치
# ─────────────────────────────────────────────────────────────────────────
def check_data_cross(site: Path, data: dict, editorial, caps, manifest, hosp: dict, raw,
                     errors: list[str], warnings: list[str]) -> None:
    items = data.get("items") or []
    slugs = [_slug_of(it) for it in items]
    for label, seq in (("slug", slugs), ("id", [it.get("id") for it in items])):
        dup = sorted({k for k, v in Counter(seq).items() if v > 1 and k is not None})
        if dup:
            errors.append(f"[data-cross] 항목 {label} 중복: {dup[:5]}")
    by_slug = {s: it for s, it in zip(slugs, items)}

    # 1) editorial.json
    if not isinstance(editorial, dict):
        errors.append("[data-cross] data/editorial.json 없음/형식 오류")
    else:
        miss = sorted(set(slugs) - set(editorial))
        extra = sorted(set(editorial) - set(slugs))
        if miss or extra:
            errors.append(f"[data-cross] editorial 항목 집합 불일치 — 누락 {miss[:5]} · 초과 {extra[:5]}")
        for it in items:
            slug = _slug_of(it)
            ed = editorial.get(slug) or {}
            if ed.get("unit") != it.get("unit"):
                errors.append(f"[data-cross] {slug}: editorial.unit {ed.get('unit')!r} ≠ nonpay.unit {it.get('unit')!r}")
            if ed.get("codes") != len(it.get("codes") or []):
                errors.append(f"[data-cross] {slug}: editorial.codes {ed.get('codes')!r} ≠ 코드 수 {len(it.get('codes') or [])}")

    # 2) statutory_caps.json
    if not isinstance(caps, dict):
        errors.append("[data-cross] data/statutory_caps.json 없음/형식 오류")
    else:
        for slug, cm in (caps.get("items") or {}).items():
            it = by_slug.get(slug)
            if not it:
                errors.append(f"[data-cross] statutory_caps 항목 {slug} 가 nonpay.json 에 없음")
                continue
            for f_cap, f_np in (("name", "name"), ("unit", "unit"), ("official_name", "official_name")):
                if cm.get(f_cap) != it.get(f_np):
                    errors.append(f"[data-cross] {slug}: statutory_caps.{f_cap} {cm.get(f_cap)!r} ≠ nonpay.{f_np} {it.get(f_np)!r}")
            if cm.get("npay_cd") != (it.get("codes") or [None])[0]:
                errors.append(f"[data-cross] {slug}: statutory_caps.npay_cd {cm.get('npay_cd')!r} ≠ nonpay.codes[0]")
            if cm.get("id") != it.get("id"):
                errors.append(f"[data-cross] {slug}: statutory_caps.id {cm.get('id')!r} ≠ nonpay.id {it.get('id')!r}")

    # 3) hosp_manifest.json
    if not isinstance(manifest, dict) or not isinstance(manifest.get("items"), dict):
        errors.append("[data-cross] data/hosp_manifest.json 없음/형식 오류")
    else:
        mslugs = set(manifest["items"])
        if mslugs != set(slugs):
            errors.append(f"[data-cross] manifest 항목 집합 불일치 — 누락 {sorted(set(slugs) - mslugs)[:5]} · 초과 {sorted(mslugs - set(slugs))[:5]}")
        for it in items:
            slug = _slug_of(it)
            mm = manifest["items"].get(slug) or {}
            for f_m, f_np in (("id", "id"), ("item", "name"), ("slug", "slug")):
                if mm.get(f_m) != it.get(f_np):
                    errors.append(f"[data-cross] {slug}: manifest.{f_m} {mm.get(f_m)!r} ≠ nonpay.{f_np} {it.get(f_np)!r}")
            if mm.get("codes") != len(it.get("codes") or []):
                errors.append(f"[data-cross] {slug}: manifest.codes {mm.get('codes')!r} ≠ 코드 수 {len(it.get('codes') or [])}")

    # 4) hosp JSON · items/*.html
    hdir = site / "data" / "hosp"
    hfiles = {p.stem for p in hdir.glob("*.json")} if hdir.is_dir() else set()
    if hfiles != set(slugs):
        errors.append(f"[data-cross] site/data/hosp/*.json 항목 집합 불일치 — 누락 {sorted(set(slugs) - hfiles)[:5]} · 초과 {sorted(hfiles - set(slugs))[:5]}")
    idir = site / "items"
    htmls = {p.stem for p in idir.glob("*.html")} if idir.is_dir() else set()
    if htmls != set(slugs):
        errors.append(f"[data-cross] site/items/*.html 항목 집합 불일치 — 누락 {sorted(set(slugs) - htmls)[:5]} · 초과 {sorted(htmls - set(slugs))[:5]}")
    for it in items:
        slug = _slug_of(it)
        hd = hosp.get(slug)
        if not isinstance(hd, dict):
            errors.append(f"[data-cross] {slug}: hosp JSON 없음/오류")
            continue
        if hd.get("slug") != slug:
            errors.append(f"[data-cross] {slug}: hosp.slug {hd.get('slug')!r} 불일치")
        if hd.get("item") != it.get("name"):
            errors.append(f"[data-cross] {slug}: hosp.item {hd.get('item')!r} ≠ nonpay.name {it.get('name')!r}")
        hcodes = [c[0] for c in (hd.get("codes") or []) if isinstance(c, list) and c]
        if set(hcodes) != set(it.get("codes") or []):
            errors.append(f"[data-cross] {slug}: hosp codes 집합 ≠ nonpay codes")
        page = idir / f"{slug}.html"
        if page.exists():
            us = re.findall(r"기준 <b>([^<]+)</b>", page.read_text(encoding="utf-8"))
            if not us:
                errors.append(f"[data-cross] items/{slug}.html: '기준 <b>단위</b>' 표시 없음")
            else:
                badu = sorted({u for u in us if u != it.get("unit")})
                if badu:
                    errors.append(f"[data-cross] items/{slug}.html: 단위 표시 {badu} ≠ {it.get('unit')!r}")

    # 5) site/data/nonpay.js == data/nonpay.json
    js_path = site / "data" / "nonpay.js"
    if not js_path.exists():
        errors.append("[data-cross] site/data/nonpay.js 없음")
    else:
        raw_js = js_path.read_text(encoding="utf-8")
        marker = "window.NONPAY_DATA = "
        pos = raw_js.find(marker)
        if pos < 0:
            errors.append("[data-cross] site/data/nonpay.js: window.NONPAY_DATA 없음")
        else:
            body = raw_js[pos + len(marker):].strip()
            if body.endswith(";"):
                body = body[:-1].strip()
            try:
                js_data = json.loads(body)
            except json.JSONDecodeError as exc:
                errors.append(f"[data-cross] site/data/nonpay.js: JSON 오류 {exc}")
            else:
                if js_data != data:
                    errors.append("[data-cross] site/data/nonpay.js ≠ data/nonpay.json")

    # 6) 원자료 — targets·코드집합·공식명
    if not (isinstance(raw, dict) and isinstance(raw.get("codes"), dict)):
        warnings.append("[data-cross] 원자료(hira-hosp-collected.json) 없음 — targets·공식명 대조 생략")
        return
    rcodes = raw["codes"]
    all_codes = [c for it in items for c in (it.get("codes") or [])]
    if set(rcodes) != set(all_codes):
        errors.append(f"[data-cross] 원자료 codes 집합 불일치 — 누락 {len(set(all_codes) - set(rcodes))} · 초과 {len(set(rcodes) - set(all_codes))}")
    targets = [t for t in (raw.get("targets") or []) if isinstance(t, dict)]
    tcodes = {t.get("code") for t in targets}
    if tcodes != set(all_codes):
        errors.append(f"[data-cross] 원자료 targets 코드 집합 불일치 — 누락 {len(set(all_codes) - tcodes)} · 초과 {len(tcodes - set(all_codes))}")
    for it in items:
        slug = _slug_of(it)
        codes = it.get("codes") or []
        t_by_item = {t.get("code") for t in targets if t.get("item_id") == it.get("id")}
        if t_by_item != set(codes):
            errors.append(f"[data-cross] {slug}: 원자료 targets 코드 집합 ≠ nonpay codes")
        official: dict[str, str] = {}
        for c in codes:
            cobj = rcodes.get(c) or {}
            rows = cobj.get("rows") or []
            if not rows:
                errors.append(f"[data-cross] {slug} {c}: 원자료 행 없음")
                continue
            if cobj.get("item_name") != it.get("name"):
                errors.append(f"[data-cross] {slug}: 원자료 item_name {cobj.get('item_name')!r} ≠ nonpay.name {it.get('name')!r}")
            names = {r.get("npayKorNm") for r in rows}
            if len(names) != 1:
                errors.append(f"[data-cross] {slug} {c}: 원자료 npayKorNm 값이 {len(names)}개")
                official[c] = rows[0].get("npayKorNm") or ""
            else:
                official[c] = next(iter(names)) or ""
        if len(codes) == 1:
            if it.get("official_name") != official.get(codes[0]):
                errors.append(f"[data-cross] {slug}: nonpay.official_name {it.get('official_name')!r} ≠ 원자료 npayKorNm {official.get(codes[0])!r}")
        elif codes:
            prefs = {"/".join((official.get(c) or "").split("/")[:2]) for c in codes}
            if len(prefs) != 1:
                errors.append(f"[data-cross] {slug}: 코드 공통 2단 접두가 1개가 아님 {sorted(prefs)[:3]}")
            elif it.get("official_name") != next(iter(prefs)):
                errors.append(f"[data-cross] {slug}: nonpay.official_name {it.get('official_name')!r} ≠ 공통 2단 접두 {next(iter(prefs))!r}")
        vs = it.get("variants") or []
        if vs and {v.get("code") for v in vs} != set(codes):
            errors.append(f"[data-cross] {slug}: variants 코드 집합 ≠ codes")
        for v in vs:
            if v.get("official_name") != official.get(v.get("code")):
                errors.append(f"[data-cross] {slug} {v.get('code')}: variant.official_name ≠ 원자료 npayKorNm")
        hd = hosp.get(slug) or {}
        for hc in hd.get("codes") or []:
            if not (isinstance(hc, list) and len(hc) == 3):
                continue
            c, short, off = hc
            rows = (rcodes.get(c) or {}).get("rows") or []
            if not rows:
                continue
            shorts = {r.get("npayDtlDivCdNm") for r in rows}
            if len(shorts) != 1 or short != next(iter(shorts)):
                errors.append(f"[data-cross] {slug} {c}: hosp 코드 세부명 {short!r} ≠ 원자료 npayDtlDivCdNm")
            if off != official.get(c):
                errors.append(f"[data-cross] {slug} {c}: hosp 공식명 ≠ 원자료 npayKorNm")


# ─────────────────────────────────────────────────────────────────────────
# 치명 규칙 3 — [data-dup] 중복 식별자
# ─────────────────────────────────────────────────────────────────────────
def check_data_dup(items: list[dict], hosp: dict, raw, errors: list[str]) -> None:
    for it in items:
        slug = _slug_of(it)
        hd = hosp.get(slug) or {}
        rows = hd.get("rows") or []
        c = Counter((r[0], r[1]) for r in rows if isinstance(r, list) and len(r) >= 2)
        dups = [(k, v) for k, v in c.items() if v > 1]
        if dups:
            errors.append(f"[data-dup] {slug}: (hospIdx, codeIdx) 중복 {len(dups)}쌍 예 {dups[:3]}")
        # 2026-12-25(12번): 행이 가리키는 병원·코드 색인 범위, 쓰이지 않는 병원 행, 신고 건수 합계를 재계산한다.
        nh, nc = len(hd.get("hosp") or []), len(hd.get("codes") or [])
        bad_ref = sum(1 for r in rows if not isinstance(r, list) or len(r) < 2
                      or not (0 <= r[0] < nh) or not (0 <= r[1] < nc))
        if nh and bad_ref:
            errors.append(f"[data-dup] {slug}: hospIdx/codeIdx 범위 밖 행 {bad_ref}건")
        used_h = {r[0] for r in rows if isinstance(r, list) and r}
        if nh and len(used_h) != nh:
            errors.append(f"[data-dup] {slug}: hosp {nh}곳 중 신고 행이 없는 병원 {nh - len(used_h)}곳")
        used_c = {r[1] for r in rows if isinstance(r, list) and len(r) > 1}
        if nc and len(used_c) != nc:
            errors.append(f"[data-dup] {slug}: codes {nc}개 중 신고 행이 없는 코드 {nc - len(used_c)}개")
    code_items: dict[str, list[str]] = defaultdict(list)
    for it in items:
        for c in it.get("codes") or []:
            code_items[c].append(_slug_of(it))
    overlap = {c: v for c, v in code_items.items() if len(v) > 1}
    if overlap:
        errors.append(f"[data-dup] 항목 간 코드 중복 {len(overlap)}개 예 {list(overlap.items())[:3]}")
    if isinstance(raw, dict) and isinstance(raw.get("codes"), dict):
        cc = Counter()
        name_by_yk: dict[str, set] = defaultdict(set)
        for cobj in raw["codes"].values():
            for r in cobj.get("rows") or []:
                cc[(r.get("ykiho"), r.get("npayCd"))] += 1
                name_by_yk[r.get("ykiho")].add(r.get("yadmNm"))
        dup_n = sum(1 for v in cc.values() if v > 1)
        if dup_n:
            errors.append(f"[data-dup] 원자료 (ykiho, npayCd) 중복 {dup_n}쌍")
        multi = [yk for yk, ns in name_by_yk.items() if len(ns) > 1]
        if multi:
            errors.append(f"[data-dup] 원자료 한 ykiho의 병원명이 2개 이상 {len(multi)}곳 예 {multi[:2]}")


# ─────────────────────────────────────────────────────────────────────────
# 치명 규칙 4 — [data-zero] manifest zero_rows == hosp JSON 0원 행 재계산
# ─────────────────────────────────────────────────────────────────────────
def recompute_zero_rows(items: list[dict], hosp: dict) -> list[dict]:
    out = []
    for it in items:
        slug = _slug_of(it)
        hd = hosp.get(slug) or {}
        hrows = hd.get("hosp") or []
        hcodes = hd.get("codes") or []
        for r in hd.get("rows") or []:
            if r[2] == 0 or r[3] == 0:
                out.append({
                    "slug": slug,
                    "item": hd.get("item") or it.get("name"),
                    "hospital": hrows[r[0]][0] if r[0] < len(hrows) else "",
                    "code": hcodes[r[1]][0] if r[1] < len(hcodes) else "",
                    "min": r[2], "max": r[3], "adt": r[4],
                    "_hi": r[0], "_ci": r[1],
                })
    return out


def check_data_zero(manifest, zero_rows: list[dict], errors: list[str]) -> None:
    if not isinstance(manifest, dict):
        return
    mz = manifest.get("zero_rows")
    if not isinstance(mz, list):
        errors.append("[data-zero] hosp_manifest.json zero_rows 없음")
    else:
        flds = ("slug", "item", "hospital", "code", "min", "max", "adt")

        def key(z):
            if not isinstance(z, dict):
                return ("<bad>",)
            return tuple(z.get(f) for f in flds)

        want, got = Counter(map(key, zero_rows)), Counter(map(key, mz))
        if want != got:
            missing = list((want - got).elements())[:3]
            extra = list((got - want).elements())[:3]
            errors.append(
                f"[data-zero] manifest zero_rows {len(mz)}건 ≠ hosp JSON 0원 행 재계산 {len(zero_rows)}건 "
                f"(누락 {sum((want - got).values())} · 초과 {sum((got - want).values())}) 예 누락 {missing} / 초과 {extra}"
            )
    mt = manifest.get("totals") or {}
    if mt.get("zero_rows") != len(zero_rows):
        errors.append(f"[data-zero] manifest totals.zero_rows {mt.get('zero_rows')!r} ≠ 재계산 {len(zero_rows)}")
    per = Counter(z["slug"] for z in zero_rows)
    for slug, mm in (manifest.get("items") or {}).items():
        if not isinstance(mm, dict):
            continue
        if mm.get("zero_rows") != per.get(slug, 0):
            errors.append(f"[data-zero] manifest items[{slug}].zero_rows {mm.get('zero_rows')!r} ≠ 재계산 {per.get(slug, 0)}")
        if "zero_detail" in mm and len(mm.get("zero_detail") or []) != mm.get("zero_rows"):
            errors.append(f"[data-zero] manifest items[{slug}].zero_detail 수 {len(mm.get('zero_detail') or [])} ≠ zero_rows {mm.get('zero_rows')}")


# ─────────────────────────────────────────────────────────────────────────
# 치명 규칙 5 — [data-date] 날짜 형식·미래·수집일·기준일 집합·adt 재계산
# ─────────────────────────────────────────────────────────────────────────
def check_data_date(items: list[dict], data: dict, hosp: dict, manifest, raw, today: str,
                    errors: list[str]) -> None:
    def ok_date(s):
        if not isinstance(s, str) or not DATE_RE.match(s):
            return None
        try:
            return dt.date.fromisoformat(s)
        except ValueError:
            return None

    today_d = dt.date.fromisoformat(today)
    if not isinstance(manifest, dict):
        errors.append("[data-date] hosp_manifest.json 없음 — 날짜 검사 불가")
        return
    coll = manifest.get("generated")
    cd = ok_date(coll)
    if cd is None:
        errors.append(f"[data-date] manifest.generated 형식 오류 {coll!r}")
    elif cd > today_d:
        errors.append(f"[data-date] manifest.generated {coll} > 오늘 {today}")
    sca = manifest.get("source_completed_at")
    if sca is not None:
        try:
            dt.datetime.fromisoformat(sca)
        except (ValueError, TypeError):
            errors.append(f"[data-date] manifest.source_completed_at 형식 오류 {sca!r}")
    meta = data.get("meta") or {}
    if ok_date(meta.get("generated_date")) is None:
        errors.append(f"[data-date] meta.generated_date 형식 오류 {meta.get('generated_date')!r}")

    std_list = []
    for it in items:
        slug = _slug_of(it)
        std = it.get("standard_date")
        ds = ok_date(std)
        if ds is None:
            errors.append(f"[data-date] {slug}: standard_date 형식/실존 날짜 오류 {std!r}")
        else:
            std_list.append(std)
            if ds > today_d:
                errors.append(f"[data-date] {slug}: standard_date {std} > 오늘 {today}")
            if cd and ds > cd:
                errors.append(f"[data-date] {slug}: standard_date {std} > 수집일 {coll}")
        hd = hosp.get(slug) or {}
        upd = hd.get("updated")
        du = ok_date(upd)
        if du is None:
            errors.append(f"[data-date] {slug}: hosp.updated 형식 오류 {upd!r}")
        else:
            if du > today_d:
                errors.append(f"[data-date] {slug}: hosp.updated {upd} > 오늘 {today}")
            if coll and upd != coll:
                errors.append(f"[data-date] {slug}: hosp.updated {upd} ≠ manifest.generated {coll}")
        adts: list[str] = []
        bad_fmt: list[str] = []
        future: list[str] = []
        after_coll: list[str] = []
        for r in hd.get("rows") or []:
            a = r[4]
            da = ok_date(a)
            if da is None:
                bad_fmt.append(str(a))
                continue
            adts.append(a)
            if da > today_d:
                future.append(a)
            if cd and da > cd:
                after_coll.append(a)
        if bad_fmt:
            errors.append(f"[data-date] {slug}: adtFrDd 형식/실존 날짜 오류 {len(bad_fmt)}건 예 {bad_fmt[:3]}")
        if future:
            errors.append(f"[data-date] {slug}: adtFrDd 미래 날짜 {len(future)}건 예 {sorted(set(future))[:3]}")
        if after_coll:
            errors.append(f"[data-date] {slug}: adtFrDd 수집일({coll}) 이후 {len(after_coll)}건 예 {sorted(set(after_coll))[:3]}")
        mm = (manifest.get("items") or {}).get(slug) or {}
        if adts and (mm.get("adt_min") != min(adts) or mm.get("adt_max") != max(adts)):
            errors.append(
                f"[data-date] {slug}: manifest adt_min/max {mm.get('adt_min')}~{mm.get('adt_max')} "
                f"≠ 재계산 {min(adts)}~{max(adts)}"
            )

    uniq = sorted(set(std_list))
    if sorted(meta.get("standard_dates") or []) != uniq:
        errors.append(f"[data-date] meta.standard_dates {meta.get('standard_dates')} ≠ 항목 standard_date 집합 {uniq}")
    if meta.get("standard_date") != (uniq[-1] if uniq else None):
        errors.append(f"[data-date] meta.standard_date {meta.get('standard_date')!r} ≠ 최대 기준일 {uniq[-1] if uniq else None!r}")

    if isinstance(raw, dict):
        rcd = None
        rc_raw = raw.get("completed_at")
        if rc_raw is not None:
            try:
                rcd = dt.datetime.fromisoformat(rc_raw).date()
            except (ValueError, TypeError):
                errors.append(f"[data-date] 원자료 completed_at 형식 오류 {rc_raw!r}")
        raw_bad = raw_future = raw_after = 0
        for cobj in (raw.get("codes") or {}).values():
            for r in cobj.get("rows") or []:
                a = str(r.get("adtFrDd") or "")
                if not RAW_ADT_RE.match(a):
                    raw_bad += 1
                    continue
                try:
                    d = dt.date(int(a[:4]), int(a[4:6]), int(a[6:8]))
                except ValueError:
                    raw_bad += 1
                    continue
                if d > today_d:
                    raw_future += 1
                if cd and d > cd:
                    raw_after += 1
        if raw_bad:
            errors.append(f"[data-date] 원자료 adtFrDd 형식/실존 날짜 오류 {raw_bad}건")
        if raw_future:
            errors.append(f"[data-date] 원자료 adtFrDd 미래 날짜 {raw_future}건")
        if raw_after:
            errors.append(f"[data-date] 원자료 adtFrDd 수집일 이후 {raw_after}건")
        for it in items:
            slug = _slug_of(it)
            adts = []
            for c in it.get("codes") or []:
                for r in ((raw.get("codes") or {}).get(c) or {}).get("rows") or []:
                    a = str(r.get("adtFrDd") or "")
                    if RAW_ADT_RE.match(a):
                        adts.append(f"{a[:4]}-{a[4:6]}-{a[6:]}")
            mm = (manifest.get("items") or {}).get(slug) or {}
            if adts and (mm.get("adt_min") != min(adts) or mm.get("adt_max") != max(adts)):
                errors.append(f"[data-date] {slug}: manifest adt_min/max ≠ 원자료 adtFrDd 재계산")


# ─────────────────────────────────────────────────────────────────────────
# 검수 후보 규칙 (비차단)
# ─────────────────────────────────────────────────────────────────────────
def _build_yk_maps(items, hosp, raw):
    """원자료에서 (병원명·시도·시군구·종별) → ykiho 집합을 항목별·전체로 만든다."""
    item_tuple_yk: dict[str, dict[tuple, set]] = {}
    tuple_yk: dict[tuple, set] = defaultdict(set)
    if not (isinstance(raw, dict) and isinstance(raw.get("codes"), dict)):
        return item_tuple_yk, tuple_yk
    rcodes = raw["codes"]
    for it in items:
        slug = _slug_of(it)
        m = item_tuple_yk.setdefault(slug, defaultdict(set))
        for c in it.get("codes") or []:
            for r in (rcodes.get(c) or {}).get("rows") or []:
                tup = (
                    (r.get("yadmNm") or "").strip(),
                    _norm_sido(r.get("sidoCdNm") or ""),
                    (r.get("sgguCdNm") or "").strip(),
                    (r.get("clCdNm") or "").strip(),
                )
                m[tup].add(r.get("ykiho"))
                tuple_yk[tup].add(r.get("ykiho"))
    return item_tuple_yk, tuple_yk


def _ykiho_for(hd: dict, hi: int, slug: str, item_tuple_yk: dict) -> str:
    x = hd["hosp"][hi]
    tup = (x[0], hd["sido"][x[1]], hd["sggu"][x[2]], hd["cl"][x[3]])
    hits = (item_tuple_yk.get(slug) or {}).get(tup) or set()
    if len(hits) == 1:
        return next(iter(hits))
    return "|".join(sorted(str(h) for h in hits)) if hits else ""


def _load_live_snapshots(work: Path):
    """work/ 의 재조회 스냅샷(clcd_live_YYYYMMDD·sido_live_YYYYMMDD)을 최신 날짜로 읽는다."""
    out = None
    if not work.is_dir():
        return out
    cl_files = sorted(work.glob("clcd_live_*.json"))
    sd_files = sorted(work.glob("sido_live_*.json"))
    for clf in reversed(cl_files):
        stamp = clf.stem.replace("clcd_live_", "")
        sdf = work / f"sido_live_{stamp}.json"
        if not sdf.exists():
            continue
        cl_raw = _read_json(clf)
        sd_raw = _read_json(sdf)
        if not isinstance(cl_raw, list) or not isinstance(sd_raw, list):
            continue
        d = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}" if len(stamp) == 8 else stamp
        out = {
            "date": d,
            "cl": {r.get("npayCd"): r for r in cl_raw if isinstance(r, dict)},
            "sd": {r.get("npayCd"): r for r in sd_raw if isinstance(r, dict)},
            "cl_name": clf.name,
            "sd_name": sdf.name,
            "std_date": cl_raw[0].get("stdDate") if cl_raw else "",
        }
        break
    return out


def _load_repo_recheck(root: Path):
    """저장소에 커밋된 12-20 재조회 경량 스냅샷(data/recheck_*.json)을 최신 날짜로 읽는다.

    work/ 의 원본(clcd_live_YYYYMMDD.json + sido_live_YYYYMMDD.json)에서 [rv-change] 와
    최저 null 근거가 쓰는 필드만 추린 파생 파일이다. 저장소만으로 같은 검수 후보 수가 재현된다.
    """
    ddir = root / "data"
    if not ddir.is_dir():
        return None
    for f in reversed(sorted(ddir.glob("recheck_*.json"))):
        obj = _read_json(f)
        if not isinstance(obj, dict) or obj.get("schema") != 1:
            continue
        if not isinstance(obj.get("cl"), dict) or not isinstance(obj.get("sd"), dict):
            continue
        date = str(obj.get("date") or "").strip()
        std_raw = str(obj.get("std_date") or "").replace("-", "")
        return {
            "date": date,
            "cl": obj["cl"],
            "sd": obj["sd"],
            # 원본 스냅샷 파일 이름을 그대로 쓴다(근거 문구·출처 표기가 예전과 같아지도록).
            "cl_name": f"clcd_live_{std_raw or date.replace('-', '')}.json",
            "sd_name": f"sido_live_{std_raw or date.replace('-', '')}.json",
            "std_date": std_raw,
            "source_path": f"data/{f.name}",
            "repo": True,
        }
    return None


def _live_min_evidence(it: dict, key: str, live) -> str:
    if not live:
        return ""
    codes = it.get("codes") or []
    if len(codes) != 1:
        return ""
    code = codes[0]
    if key == "전국":
        rec = live["cl"].get(code)
        fld, src = "prcMinAll", live["cl_name"]
    elif key.startswith("시도:"):
        suf = SIDO_SUF.get(key.split(":", 1)[1])
        rec = live["sd"].get(code)
        fld, src = (f"prcMin{suf}" if suf else None), live["sd_name"]
    elif key.startswith("종별:"):
        suf = CL_FIELD.get(key.split(":", 1)[1])
        rec = live["cl"].get(code)
        fld, src = (f"prcMin{suf}" if suf else None), live["cl_name"]
    else:
        return ""
    if rec and fld and rec.get(fld) == "0":
        return f" / {src} {code}.{fld}='0' ({live['date']} 재조회)"
    return ""


def _collect_null_min(items, review, today, live):
    for it in items:
        slug = _slug_of(it)
        codes = it.get("codes") or []
        for key, b in _iter_blocks(it):
            if isinstance(b, dict) and b.get("min") is None:
                if key.startswith("코드:"):
                    code = b.get("code") or ""
                else:
                    code = codes[0] if len(codes) == 1 else ""
                ev = "data/nonpay.json 통계 min=null (원천 0원 신고가 fetch_hira.to_int()에서 None 처리)" + _live_min_evidence(it, key, live)
                review.append(_row(
                    it, slug, today=today, rule="rv-null-min", code=code, region=_disp(key),
                    value="min=null (원천 통계 prcMin '0')",
                    kind="통계 최저 null(원천 0원 신고)", evidence=ev,
                    action="0원 신고가 null→화면 '–'로 표시됨. 0원 표기 여부는 검수 결정(자동 치환 금지).",
                ))


def _collect_zero(items, hosp, zero_rows, review, today, item_tuple_yk):
    by_slug = {_slug_of(it): it for it in items}
    for z in zero_rows:
        slug = z["slug"]
        it = by_slug.get(slug)
        hd = hosp.get(slug) or {}
        hi, ci = z.get("_hi"), z.get("_ci")
        yk = _ykiho_for(hd, hi, slug, item_tuple_yk) if hi is not None and hd.get("hosp") else ""
        org = z["hospital"] + (f" ({yk})" if yk else "")
        review.append(_row(
            it, slug, today=today, rule="rv-zero", code=z["code"], org=org,
            region=_hosp_ctx(hd, hi) if hi is not None else "",
            value=f"{z['min']:,} ~ {z['max']:,}원 · 적용일 {z['adt']}",
            kind="0원 신고 가격",
            evidence=f"data/hosp_manifest.json zero_rows + site/data/hosp/{slug}.json rows[{hi},{ci}]",
            action="0원을 그대로 보존(삭제·보정 금지). 병원 확인 필요 안내 유지, 검수 목록에만 기록.",
        ))


def _collect_cap_over(items, hosp, caps, review, today, item_tuple_yk):
    if not isinstance(caps, dict):
        return
    by_slug = {_slug_of(it): it for it in items}
    for slug, cm in (caps.get("items") or {}).items():
        it = by_slug.get(slug)
        hd = hosp.get(slug)
        cap = cm.get("cap")
        if not it or not hd or not _is_int(cap):
            continue
        for r in hd.get("rows") or []:
            if r[3] > cap:
                yk = _ykiho_for(hd, r[0], slug, item_tuple_yk)
                org = hd["hosp"][r[0]][0] + (f" ({yk})" if yk else "")
                review.append(_row(
                    it, slug, today=today, rule="rv-cap-over", code=hd["codes"][r[1]][0], org=org,
                    region=_hosp_ctx(hd, r[0]),
                    value=f"신고 {r[2]:,}~{r[3]:,}원 (최고 > 상한 {cap:,}원) · 적용일 {r[4]}",
                    kind="고시 상한 초과(확인 필요 표시 대상)",
                    evidence=(f"보건복지부고시 제2021-34호 별표 연번 {cm.get('schedule_no')}({cm.get('schedule_name')}) "
                              f"상한 {cap:,}원, strict r[3] > cap · site/data/hosp/{slug}.json row[{r[0]}, {r[1]}]"),
                    action="현행 '확인 필요' 표시 유지(P0-01 반영 완료) · ==cap·0원은 비경고 · 원자료 무수정",
                ))


def _collect_range(items, hosp, review, today):
    for it in items:
        slug = _slug_of(it)
        hd = hosp.get(slug) or {}
        rows = hd.get("rows") or []
        hosp_a = hd.get("hosp") or []
        if not rows:
            continue
        std = it.get("standard_date")

        def compare(ctx_key: str, block: dict, grp: list):
            lo = min(x[2] for x in grp)
            hi = max(x[3] for x in grp)
            md = block.get("median")
            if _is_int(md) and (md < lo or md > hi):
                review.append(_row(
                    it, slug, today=today, rule="rv-range",
                    region=_disp(ctx_key).replace("코드 ", "코드 "),
                    value=f"통계 중간값 {md:,}원 ∉ 원자료 신고범위 [{lo:,} ~ {hi:,}원]",
                    kind="통계 중간값이 원자료 범위 밖",
                    evidence=(f"data/nonpay.json {ctx_key} median={md:,} (std {std}) vs "
                              f"site/data/hosp/{slug}.json rows — 원자료 {lo:,}~{hi:,}원. "
                              f"통계 응답과 병원별 목록의 기준 시점·모집단 차이 가능성"),
                    action="오류 단정 금지 — 표시 금액은 각 기준일 명시대로 유효. 검수 목록 기록(자동 보정 금지).",
                ))
            mn_v, mx_v = block.get("min"), block.get("max")
            if mn_v is None or mx_v is None:
                pass
            if mn_v is not None and lo < mn_v:
                code = ctx_key.split(":", 1)[1] if ctx_key.startswith("코드:") else ""
                review.append(_row(
                    it, slug, today=today, rule="rv-range", code=code,
                    region=_disp(ctx_key),
                    value=f"원자료 min {lo:,}원 ∉ 통계 [min {mn_v:,}원]",
                    kind="원자료 범위가 통계 최저·최고 범위 밖",
                    evidence=(f"site/data/hosp/{slug}.json rows min={lo:,} vs data/nonpay.json 해당 통계 min={mn_v:,} "
                              f"(통계 std {std})"),
                    action="통계 응답과 병원별 목록의 시점·모집단 차이 가능성 — 표시상 오류 아님, 검수 목록 기록(자동 보정 금지).",
                ))
            if mx_v is not None and hi > mx_v:
                code = ctx_key.split(":", 1)[1] if ctx_key.startswith("코드:") else ""
                review.append(_row(
                    it, slug, today=today, rule="rv-range", code=code,
                    region=_disp(ctx_key),
                    value=f"원자료 max {hi:,}원 ∉ 통계 [max {mx_v:,}원]",
                    kind="원자료 범위가 통계 최저·최고 범위 밖",
                    evidence=(f"site/data/hosp/{slug}.json rows max={hi:,} vs data/nonpay.json 해당 통계 max={mx_v:,} "
                              f"(통계 std {std})"),
                    action="통계 응답과 병원별 목록의 시점·모집단 차이 가능성 — 표시상 오류 아님, 검수 목록 기록(자동 보정 금지).",
                ))

        compare("전국", it.get("stats") or {}, rows)
        for r in it.get("by_sido") or []:
            nm = r.get("sido")
            grp = [x for x in rows if hd["sido"][hosp_a[x[0]][1]] == nm]
            if grp:
                compare(f"시도:{nm}", r, grp)
        for r in it.get("by_cl") or []:
            nm = r.get("cl")
            grp = [x for x in rows if hd["cl"][hosp_a[x[0]][3]] == nm]
            if grp:
                compare(f"종별:{nm}", r, grp)
        codes = hd.get("codes") or []
        for v in it.get("variants") or []:
            ci = next((i for i, c in enumerate(codes) if c[0] == v.get("code")), None)
            if ci is None:
                continue
            grp = [x for x in rows if x[1] == ci]
            if grp:
                compare(f"코드:{v.get('code')}", v, grp)


def _collect_dup_name(items, hosp, raw, review, today, item_tuple_yk, tuple_yk):
    if isinstance(raw, dict) and tuple_yk:
        groups = {t: yks for t, yks in tuple_yk.items() if len(yks) > 1}
        for tup, yks in groups.items():
            for it in items:
                slug = _slug_of(it)
                hd = hosp.get(slug) or {}
                idx = [
                    i for i, x in enumerate(hd.get("hosp") or [])
                    if x[0] == tup[0] and hd["sido"][x[1]] == tup[1]
                    and hd["sggu"][x[2]] == tup[2] and hd["cl"][x[3]] == tup[3]
                ]
                if len(idx) < 2:
                    continue
                vals, codes = [], set()
                for i in idx:
                    rr = [r for r in hd["rows"] if r[0] == i]
                    vals.append("; ".join(f"{hd['codes'][r[1]][0]} {r[2]:,}~{r[3]:,}({r[4]})" for r in rr))
                    codes |= {hd["codes"][r[1]][0] for r in rr}
                review.append(_row(
                    it, slug, today=today, rule="rv-dup-name", code=",".join(sorted(codes)),
                    org=f"{tup[0]} (ykiho {len(yks)}개: {', '.join(sorted(str(x) for x in yks))})",
                    region=f"{tup[1]} {tup[2]} · {tup[3]}",
                    value=" / ".join(f"기관{i + 1}: {v}" for i, v in enumerate(vals)),
                    kind="동일 이름·지역·종별 다른 ykiho(중복 표시 가능)",
                    evidence=(f"HIRA 원자료 ykiho {len(yks)}개가 (병원명, 시도, 시군구, 종별)="
                              f"({tup[0]}, {tup[1]}, {tup[2]}, {tup[3]}) 공유 — site/data/hosp/{slug}.json "
                              f"hosp[] {len(idx)}항목·rows 동일 코드 {len(idx)}행"),
                    action="별개 요양기관(ykiho) 신고 행을 합치거나 삭제하지 않음. 검수 목록 기록.",
                ))
        return
    # 원자료가 없을 때: 한 항목 안에서 같은 (병원명·시도·시군구·종별) hosp 항목이 2개 이상
    for it in items:
        slug = _slug_of(it)
        hd = hosp.get(slug) or {}
        by_tup = defaultdict(list)
        for i, x in enumerate(hd.get("hosp") or []):
            by_tup[(x[0], hd["sido"][x[1]], hd["sggu"][x[2]], hd["cl"][x[3]])].append(i)
        for tup, idx in by_tup.items():
            if len(idx) < 2:
                continue
            vals = []
            for i in idx:
                rr = [r for r in hd["rows"] if r[0] == i]
                vals.append("; ".join(f"{hd['codes'][r[1]][0]} {r[2]:,}~{r[3]:,}({r[4]})" for r in rr))
            review.append(_row(
                it, slug, today=today, rule="rv-dup-name",
                org=tup[0], region=f"{tup[1]} {tup[2]} · {tup[3]}",
                value=" / ".join(f"기관{i + 1}: {v}" for i, v in enumerate(vals)),
                kind="동일 이름·지역·종별 다른 ykiho(중복 표시 가능)",
                evidence=f"site/data/hosp/{slug}.json hosp[] 동일 (병원명·시도·시군구·종별) {len(idx)}항목",
                action="별개 요양기관 신고 행을 합치거나 삭제하지 않음. 검수 목록 기록(ykiho 대조는 원자료 필요).",
            ))


def _collect_label(items, editorial, hosp, review, today):
    for it in items:
        slug = _slug_of(it)
        ed = (editorial or {}).get(slug) if isinstance(editorial, dict) else None
        if isinstance(ed, dict) and ed.get("label") != it.get("name"):
            review.append(_row(
                it, slug, today=today, rule="rv-label", region="전국 (편집 라벨)",
                value=f"editorial.label='{ed.get('label')}' ≠ nonpay.name='{it.get('name')}'",
                kind="표시 라벨 불일치(편집 라벨≠항목명)",
                evidence=f"data/editorial.json label 은 항목 첫 문단(lead)에 사용됨 — site/items/{slug}.html",
                action="표시 문안 통일 여부 검수 결정(원자료 nonpay.json 무수정).",
            ))
        hd = hosp.get(slug) or {}
        dtl = {c[0]: c[1] for c in hd.get("codes") or [] if isinstance(c, list) and len(c) >= 2}
        for v in it.get("variants") or []:
            code = v.get("code")
            if code in dtl and v.get("name") != dtl[code]:
                review.append(_row(
                    it, slug, today=today, rule="rv-label", code=code, region="코드별 표",
                    value=f"variants.name='{v.get('name')}' ≠ 공식 세부명 '{dtl[code]}'",
                    kind="코드 표시명 불일치(짧은 이름 절단)",
                    evidence=(f"data/nonpay.json variants[].name ≠ site/data/hosp/{slug}.json "
                              f"codes[].npayDtlDivCdNm ('{dtl[code]}')"),
                    action="표시명을 공식 세부명으로 통일할지 검수 결정(원자료 무수정).",
                ))


def _pos(v) -> bool:
    return _is_int(v) and v > 0


def _collect_extreme(items, review, today):
    for it in items:
        slug = _slug_of(it)
        s = it.get("stats") or {}
        md, mn, mx = s.get("median"), s.get("min"), s.get("max")
        hits = []
        if _pos(mx) and _pos(md) and mx >= md * EXTREME_FACTOR:
            hits.append(f"max={mx:,}원 ≥ 중간값×{EXTREME_FACTOR} (중간값 {md:,}원의 {mx / md:.1f}배)")
        if _pos(mn) and _pos(md) and mn <= md / EXTREME_FACTOR:
            hits.append(f"min={mn:,}원 ≤ 중간값×1/{EXTREME_FACTOR} (중간값 {md:,}원의 {md / mn:.1f}배)")
        if hits:
            review.append(_row(
                it, slug, today=today, rule="rv-extreme", region="전국 (항목 통계)",
                value=f"중간값 {md:,}원 · 최저 {f'{mn:,}' if mn is not None else '—'} · 최고 {mx:,}원 — " + "; ".join(hits),
                kind="극단값(항목 전국통계)",
                evidence=f"data/nonpay.json stats (std {it.get('standard_date')}) — 기준 max≥median×{EXTREME_FACTOR} 또는 min≤median/{EXTREME_FACTOR} (양의 정수)",
                action="오류 단정 금지. 할증·재료·패키지 포함·이벤트가 등 정상적 특수 가격일 수 있음 — 병원별 원자료 카드에서 확인. 검수 목록 기록(자동 제외·삭제 금지).",
            ))
        for r in it.get("by_sido") or []:
            nm, mn2, mx2 = r.get("median"), r.get("min"), r.get("max")
            if (_pos(mx2) and _pos(nm) and mx2 >= nm * EXTREME_FACTOR) or (_pos(mn2) and _pos(nm) and mn2 <= nm / EXTREME_FACTOR):
                review.append(_row(
                    it, slug, today=today, rule="rv-extreme", region=f"시도 {r.get('sido')}",
                    value=f"시도 중간값 {nm:,} · 최저 {f'{mn2:,}' if mn2 is not None else '—'} · 최고 {mx2:,}",
                    kind="극단값(시도 통계)",
                    evidence=f"data/nonpay.json by_sido {r.get('sido')} — 기준 max≥median×{EXTREME_FACTOR} 또는 min≤median/{EXTREME_FACTOR}",
                    action="정상적 특수 가격(할증·이벤트·패키지 등) 가능 — 오류 단정 금지, 검수 목록 기록.",
                ))
        for r in it.get("by_cl") or []:
            nm, mn2, mx2 = r.get("median"), r.get("min"), r.get("max")
            if (_pos(mx2) and _pos(nm) and mx2 >= nm * EXTREME_FACTOR) or (_pos(mn2) and _pos(nm) and mn2 <= nm / EXTREME_FACTOR):
                review.append(_row(
                    it, slug, today=today, rule="rv-extreme", region=f"종별 {r.get('cl')}",
                    value=f"종별 중간값 {nm:,} · 최저 {f'{mn2:,}' if mn2 is not None else '—'} · 최고 {mx2:,}",
                    kind="극단값(종별 통계)",
                    evidence=f"data/nonpay.json by_cl {r.get('cl')} — 기준 max≥median×{EXTREME_FACTOR} 또는 min≤median/{EXTREME_FACTOR}",
                    action="정상적 특수 가격 가능 — 오류 단정 금지, 검수 목록 기록.",
                ))
        for v in it.get("variants") or []:
            nm, mn2, mx2 = v.get("median"), v.get("min"), v.get("max")
            if (_pos(mx2) and _pos(nm) and mx2 >= nm * EXTREME_FACTOR) or (_pos(mn2) and _pos(nm) and mn2 <= nm / EXTREME_FACTOR):
                review.append(_row(
                    it, slug, today=today, rule="rv-extreme", code=v.get("code"), org=v.get("name") or "",
                    region="코드별 통계",
                    value=f"코드 중간값 {nm:,} · 최저 {f'{mn2:,}' if mn2 is not None else '—'} · 최고 {mx2:,}",
                    kind="극단값(코드 통계)",
                    evidence=f"data/nonpay.json variants[{v.get('code')}] — 기준 max≥median×{EXTREME_FACTOR} 또는 min≤median/{EXTREME_FACTOR}",
                    action="정상적 특수 가격(브랜드·재료·수입 여부 등) 가능 — 오류 단정 금지, 검수 목록 기록.",
                ))


def _change_row(item: dict, slug: str, ctx_key: str, fld: str, cur_v, snap_v, *, kind: str,
                evidence_extra: str, today: str, region_suffix: str = "") -> dict:
    if cur_v is not None and snap_v is not None:
        diff = snap_v - cur_v
        pct = (diff / cur_v * 100.0) if cur_v else None
        pct_s = f" ({pct:+.2f}%)" if pct is not None else ""
        value = f"{fld} {cur_v:,} → {snap_v:,}{pct_s}"
        over = (pct is not None and abs(pct) >= CHANGE_PCT) or abs(diff) >= CHANGE_ABS
    else:
        diff, pct, over = None, None, False
        value = f"{fld} {cur_v} → {snap_v}"
    code = ctx_key.split(":", 1)[1] if ctx_key.startswith("코드:") else ""
    region = _disp(ctx_key) + region_suffix
    action = (
        f"임계값(±{CHANGE_PCT:.0f}% 또는 ±{CHANGE_ABS:,}원) 초과 — 자동 반영 금지, 재수집·심평원 확인 검토."
        if over else
        f"임계값(±{CHANGE_PCT:.0f}% 또는 ±{CHANGE_ABS:,}원) 미만 — 기록만, 자동 변경 없음."
    )
    return _row(
        item, slug, today=today, rule="rv-change", code=code, region=region, value=value,
        kind=kind,
        evidence=f"{evidence_extra} (기준 ±{CHANGE_PCT:.0f}% 또는 ±{CHANGE_ABS:,}원)",
        action=action, over_threshold=over,
    )


def _compare_nonpay_snapshot(items, snap: dict, snap_name: str, review, today):
    """현재 nonpay.json ↔ 과거 스냅샷(nonpay.json 형식)의 수치 필드 변동."""
    snap_items = {x.get("slug") or x.get("id"): x for x in snap.get("items") or [] if isinstance(x, dict)}
    for it in items:
        slug = _slug_of(it)
        prev = snap_items.get(slug)
        if not prev:
            continue
        cur_std, prev_std = it.get("standard_date"), prev.get("standard_date")
        if cur_std and prev_std and cur_std != prev_std:
            kind = f"이전 수집분 대비 변동({cur_std} → {prev_std})"
        else:
            kind = f"이전 수집분 대비 변동({snap_name} 대비)"
        ev_extra = f"data/nonpay.json 현재값 vs {snap_name} 같은 항목 '{slug}' (현재 {cur_std} · 스냅샷 {prev_std})"

        def cmp_blocks(ctx_key: str, a: dict, b: dict):
            for fld in ("median", "avg", "min", "max"):
                va, vb = a.get(fld), b.get(fld)
                if va == vb or (va is None and vb is None):
                    continue
                review.append(_change_row(it, slug, ctx_key, fld, va, vb, kind=kind,
                                          evidence_extra=ev_extra, today=today))

        cmp_blocks("전국", it.get("stats") or {}, prev.get("stats") or {})
        for key, label in (("by_sido", "sido"), ("by_cl", "cl")):
            amap = {r.get(label): r for r in it.get(key) or []}
            bmap = {r.get(label): r for r in prev.get(key) or []}
            for nm in amap:
                if nm in bmap:
                    cmp_blocks(f"{'시도' if key == 'by_sido' else '종별'}:{nm}", amap[nm], bmap[nm])
        vmap_a = {v.get("code"): v for v in it.get("variants") or []}
        vmap_b = {v.get("code"): v for v in prev.get("variants") or []}
        for code in vmap_a:
            if code in vmap_b:
                cmp_blocks(f"코드:{code}", vmap_a[code], vmap_b[code])


def _ti(v):
    """HIRA 통계 응답 문자열 → 정수. '0'·'-'·빈 값은 None (fetch_hira.to_int 와 동일 규칙)."""
    if v in (None, "", "-", "0"):
        return None
    digits = "".join(ch for ch in str(v) if ch.isdigit())
    return int(digits) if digits else None


def _compare_live_snapshot(items, live: dict, review, today):
    """현재 nonpay.json ↔ 12-20 재조회 스냅샷(clcd_live·sido_live)의 전국(코드)·시도 수치 변동."""
    cl, sd = live["cl"], live["sd"]
    kind = f"{live['date']} 재조회 대비 변동"
    rsuf = f" ({live['date']} 재조회)"
    for it in items:
        slug = _slug_of(it)
        codes = it.get("codes") or []
        for code in codes:
            rec = cl.get(code)
            if not rec:
                continue
            variant = next((x for x in it.get("variants") or [] if x.get("code") == code), None)
            cur_med = variant.get("median") if variant else (it.get("stats") or {}).get("median")
            live_med = _ti(rec.get("middAvgAll"))
            if live_med != cur_med:
                review.append(_change_row(
                    it, slug, f"코드:{code}", "median", cur_med, live_med, kind=kind,
                    evidence_extra=(f"data/nonpay.json 코드:{code} median={cur_med} (통계 기준일 {it.get('standard_date')}) vs "
                                    f"{live['cl_name']} 재조회값 {live_med} (stdDate {live.get('std_date')})"),
                    today=today, region_suffix=rsuf,
                ))
        for s in it.get("by_sido") or []:
            suf = SIDO_SUF.get(s.get("sido"))
            if not suf:
                continue
            available = [c for c in codes if c in sd]
            meds = [_ti(sd[c].get(f"middAvg{suf}")) for c in available]
            mins = [_ti(sd[c].get(f"prcMin{suf}")) for c in available]
            maxs = [_ti(sd[c].get(f"prcMax{suf}")) for c in available]
            lmed = int(round(statistics.median([m for m in meds if m]))) if any(m for m in meds if m) else None
            lmin = min([m for m in mins if m]) if any(m for m in mins if m) else None
            lmax = max([m for m in maxs if m]) if any(m for m in maxs if m) else None
            ctx = f"시도:{s.get('sido')}"
            for fld, cur_v, live_v in (("median", s.get("median"), lmed), ("min", s.get("min"), lmin), ("max", s.get("max"), lmax)):
                if live_v != cur_v:
                    review.append(_change_row(
                        it, slug, ctx, fld, cur_v, live_v, kind=kind,
                        evidence_extra=(f"data/nonpay.json {ctx} {fld}={cur_v} (통계 기준일 {it.get('standard_date')}) vs "
                                        f"{live['sd_name']} 재조회값 {live_v} (stdDate {live.get('std_date')})"),
                        today=today, region_suffix=rsuf,
                    ))


def _collect_change(items, review, today, *, prev_paths, auto_sources):
    if prev_paths:
        for p in prev_paths:
            snap = _read_json(Path(p))
            if not isinstance(snap, dict) or not isinstance(snap.get("items"), list):
                continue
            _compare_nonpay_snapshot(items, snap, Path(p).name, review, today)
        return
    for sp in auto_sources.get("nonpay", []):
        snap = _read_json(sp)
        if isinstance(snap, dict) and isinstance(snap.get("items"), list):
            _compare_nonpay_snapshot(items, snap, sp.name, review, today)
    live = auto_sources.get("live")
    if live:
        _compare_live_snapshot(items, live, review, today)


def _collect_date_order(items, hosp, review, today, item_tuple_yk):
    for it in items:
        slug = _slug_of(it)
        std = it.get("standard_date")
        if not isinstance(std, str):
            continue
        hd = hosp.get(slug) or {}
        for r in hd.get("rows") or []:
            if str(r[4]) > std:
                yk = _ykiho_for(hd, r[0], slug, item_tuple_yk)
                org = hd["hosp"][r[0]][0] + (f" ({yk})" if yk else "")
                review.append(_row(
                    it, slug, today=today, rule="rv-date-order",
                    code=hd["codes"][r[1]][0], org=org, region=_hosp_ctx(hd, r[0]),
                    value=f"적용일 {r[4]} > 통계 기준일 {std}",
                    kind="가격 적용일 > 통계 기준일",
                    evidence=f"site/data/hosp/{slug}.json row[{r[0]},{r[1]}] adtFrDd {r[4]} vs data/nonpay.json standard_date {std}",
                    action="기준일 차이 — 신고 적용일이 통계 기준일 이후. 표시 오류 여부 검수 검토.",
                ))


# ─────────────────────────────────────────────────────────────────────────
# 진입점
# ─────────────────────────────────────────────────────────────────────────
def _load_hosp(root: Path, items: list[dict], errors: list[str]) -> dict:
    hdir = root / "site" / "data" / "hosp"
    out = {}
    for it in items:
        slug = _slug_of(it)
        p = hdir / f"{slug}.json"
        if not p.exists():
            continue
        try:
            out[slug] = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"[data-cross] {slug}: hosp JSON 오류 {exc}")
    return out


def _src_label(p: Path, root: Path) -> str:
    """스냅샷 출처 표기 — 저장소 안이면 상대 경로, 밖이면 work/<이름>."""
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return "work/" + p.name


def run_checks(root=Path(__file__).resolve().parent.parent, *, data=None, manifest=None,
               today: str | None = None, prev: list | None = None, raw_path=None) -> dict:
    root = Path(root)
    site = root / "site"
    work = root.parent / "work"
    today = today or TODAY_DEFAULT()
    errors: list[str] = []
    warnings: list[str] = []

    if data is None:
        data = _read_json(root / "data" / "nonpay.json")
    if not isinstance(data, dict):
        return {"errors": ["[data-stat] data/nonpay.json 없음/형식 오류"], "warnings": [], "review": [],
                "summary": {"date": today, "fatal": {"errors": 1, "by_rule": {"data-stat": 1}},
                            "review": {"total": 0, "by_rule": {}, "by_type": {}}}}
    items = data.get("items") or []
    if manifest is None:
        manifest = _read_json(root / "data" / "hosp_manifest.json")
    editorial = _read_json(root / "data" / "editorial.json")
    caps = _read_json(root / "data" / "statutory_caps.json")

    if raw_path is not None:
        raw = _read_json(Path(raw_path))
        if raw is None:
            warnings.append(f"[data-cross] 원자료 없음/읽기 실패: {raw_path}")
    else:
        cand = work / "hira-hosp-collected.json"
        raw = _read_json(cand) if cand.exists() else None

    hosp = _load_hosp(root, items, errors)
    zero_rows = recompute_zero_rows(items, hosp)

    # ── 치명 규칙 ──
    blocks = check_data_stat(data, errors)
    check_data_cross(site, data, editorial, caps, manifest, hosp, raw, errors, warnings)
    check_data_dup(items, hosp, raw, errors)
    check_data_zero(manifest, zero_rows, errors)
    check_data_date(items, data, hosp, manifest, raw, today, errors)

    # ── 검수 후보 (비차단) ──
    review: list[dict] = []
    item_tuple_yk, tuple_yk = _build_yk_maps(items, hosp, raw)
    # P2-03: 저장소 안 data/recheck_*.json 을 먼저 쓴다. 없을 때만 work/ 원본 스냅샷으로 넘어간다.
    repo_live = None if prev else _load_repo_recheck(root)
    live = repo_live if repo_live is not None else (_load_live_snapshots(work) if not prev else None)
    backup_snaps = sorted(work.glob("nonpay.json.backup-*.json")) if (work.is_dir() and repo_live is None) else []
    auto_sources = {
        "nonpay": [p for p in ([
            root / "data" / "nonpay_prev.json",
            root / "data" / "nonpay_new.json",
            root / "data" / "nonpay_add.json",
        ] + backup_snaps) if p.exists()],
        "live": live,
    }
    _collect_null_min(items, review, today, live)
    _collect_zero(items, hosp, zero_rows, review, today, item_tuple_yk)
    _collect_cap_over(items, hosp, caps, review, today, item_tuple_yk)
    _collect_range(items, hosp, review, today)
    _collect_dup_name(items, hosp, raw, review, today, item_tuple_yk, tuple_yk)
    _collect_label(items, editorial, hosp, review, today)
    _collect_extreme(items, review, today)
    _collect_change(items, review, today, prev_paths=prev, auto_sources=auto_sources)
    _collect_date_order(items, hosp, review, today, item_tuple_yk)

    by_rule = Counter(r["_rule"] for r in review)
    by_type = Counter(r["이상_유형"] for r in review)
    fatal_by_rule_raw = Counter(e.split("]", 1)[0][1:] for e in errors if e.startswith("["))
    fatal_by_rule = {k: fatal_by_rule_raw.get(k, 0) for k in FATAL_RULES}
    for k, v in fatal_by_rule_raw.items():
        if k not in fatal_by_rule:
            fatal_by_rule[k] = v
    review_by_rule = {k: by_rule.get(k, 0) for k in REVIEW_RULES}
    for k, v in by_rule.items():
        if k not in review_by_rule:
            review_by_rule[k] = v
    summary = {
        "date": today,
        "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
        "fatal": {"errors": len(errors), "by_rule": fatal_by_rule},
        "review": {
            "total": len(review),
            "by_rule": review_by_rule,
            "by_type": dict(sorted(by_type.items())),
            "change_over_threshold": sum(1 for r in review if r.get("_over_threshold")),
            "change_total": by_rule.get("rv-change", 0),
        },
        "warnings": warnings,
        "checked": {
            "items": len(items),
            "stat_blocks": blocks,
            "hosp_files": len(hosp),
            "hosp_rows": sum(len(h.get("rows") or []) for h in hosp.values()),
            "raw_loaded": bool(raw),
            "zero_rows": len(zero_rows),
            "cap_over_rows": by_rule.get("rv-cap-over", 0),
        },
        "sources": {
            "nonpay_snapshots": [_src_label(Path(p), root) for p in prev] if prev else
                                 [_src_label(p, root) for p in auto_sources["nonpay"]],
            "live_snapshot": (f"{live['cl_name']} + {live['sd_name']} ({live['date']})" if live and not prev else None),
            "live_snapshot_path": (live.get("source_path") if live and not prev else None),
        },
    }
    return {"errors": errors, "warnings": warnings, "review": review, "summary": summary}


def write_review(review: list[dict], summary: dict, csv_path, json_path) -> None:
    csv_path, json_path = Path(csv_path), Path(json_path)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=REVIEW_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in review:
            w.writerow(r)
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
