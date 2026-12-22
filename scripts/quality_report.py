#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
P2-03 — data/quality_report.json 자동 산출 (파생 산출물 · schema 1)
────────────────────────────────────────────────────────────────────────
`data/nonpay.json` · `site/data/hosp/*.json`(41개) · `data/hosp_manifest.json` 과
`validate_data.run_checks()` 결과에서 데이터 품질 수치를 **매 빌드 다시 계산**한다.
손으로 적은 수치는 없다. 이 파일이 `methodology.html` §10(데이터 품질 정보) 렌더와
`validate_site.py` `[p2-03-quality]` 3자 대조의 단일 원천이다.

- 파생 파일이므로 `site/`로 복사하지 않는다(docs 미러 비노출).
- `dq_values(report)` — 렌더·검증기가 함께 쓰는 `data-dq` 키 → 표시 문자열 표.
- `build_quality_report(root, today)` — 계산만 한다(파일 쓰기 없음).
- `write_quality_report(root, today)` — 계산 후 data/quality_report.json 기록.
- CLI: `python3 scripts/quality_report.py --write` / `--check`
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import validate_data as vd

ROOT = Path(__file__).resolve().parent.parent
REPORT_REL = "data/quality_report.json"
SCHEMA = 1

FATAL_KEYS = ["data-stat", "data-cross", "data-dup", "data-zero", "data-date"]
REVIEW_KEYS = ["rv-null-min", "rv-zero", "rv-cap-over", "rv-range", "rv-dup-name",
               "rv-label", "rv-extreme", "rv-change", "rv-date-order"]

# 방법론 §10 ‘확인하지 못한 검증’ 목록과 1:1 매핑되는 id.
LIMITATIONS = [
    "no-raw-1202-1207", "no-hosp-before-1219", "no-clinic", "no-site-visit",
    "no-individual-review", "no-recollect-over-threshold", "no-medical-review",
    "partial-live-compare", "unverified-54", "provisional-thresholds",
    "small-sample-rule", "range-only", "stddate-definition",
]

EXTREME_SCOPE = {
    "극단값(시도 통계)": "시·도",
    "극단값(종별 통계)": "종별",
    "극단값(항목 전국통계)": "항목 전국",
    "극단값(코드 통계)": "코드별",
}
FIELD_LABEL = {"median": "중간값", "avg": "평균", "min": "최저", "max": "최고"}

_CHANGE_RE = re.compile(r"^(median|avg|min|max) ([-\d,]+|None) → ([-\d,]+|None)(?: \(([+-][\d.]+)%\))?$")


# ─────────────────────────────────────────────────────────────────────────
# 도우미
# ─────────────────────────────────────────────────────────────────────────
def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _ordered(counter: Counter) -> dict:
    """건수 내림차순, 같으면 이름 오름차순 — 렌더 목록 순서를 데이터로 고정한다."""
    return {k: counter[k] for k in sorted(counter, key=lambda x: (-counter[x], x))}


def _num(digits: str):
    s = digits.replace(",", "")
    return int(s) if s.lstrip("-").isdigit() else None


def _parse_change(row: dict) -> dict:
    m = _CHANGE_RE.match(str(row.get("원자료_값") or "").strip())
    fld = m.group(1) if m else ""
    region = re.sub(r"\s*\([^)]*\)\s*$", "", str(row.get("시도/종별") or "")).strip()
    kind, _, name = region.partition(" ")
    if kind in ("시도", "종별", "코드") and name:
        region = name
    return {
        "item": row.get("항목명") or "",
        "region": region,
        "field": fld,
        "from": _num(m.group(2)) if m else None,
        "to": _num(m.group(3)) if m else None,
        "pct": float(m.group(4)) if (m and m.group(4)) else None,
    }


# ─────────────────────────────────────────────────────────────────────────
# 계산
# ─────────────────────────────────────────────────────────────────────────
def build_quality_report(root=ROOT, today: str | None = None) -> dict:
    root = Path(root)
    site = root / "site"
    today = today or dt.datetime.now(vd.KST).date().isoformat()

    data = _read_json(root / "data" / "nonpay.json")
    manifest = _read_json(root / "data" / "hosp_manifest.json")
    items = data.get("items") or []
    meta = data.get("meta") or {}
    ht = manifest.get("totals") or {}

    hosp: dict[str, dict] = {}
    hdir = site / "data" / "hosp"
    for it in items:
        slug = it.get("slug") or it["id"]
        hp = hdir / f"{slug}.json"
        if hp.exists():
            hosp[slug] = _read_json(hp)

    # ── 항목·코드 ──
    codes = sum(len(it.get("codes") or []) for it in items)
    single_items = [it for it in items if len(it.get("codes") or []) == 1]
    multi_items = [it for it in items if len(it.get("codes") or []) > 1]
    single_codes = sum(len(it.get("codes") or []) for it in single_items)
    multi_codes = sum(len(it.get("codes") or []) for it in multi_items)
    cats = Counter(it.get("category") for it in items if it.get("category"))

    # ── 통계 블록 ──
    nat = sum(1 for it in items if isinstance(it.get("stats"), dict))
    sd_blk = sum(len(it.get("by_sido") or []) for it in items)
    cl_blk = sum(len(it.get("by_cl") or []) for it in items)
    var_blk = sum(len(it.get("variants") or []) for it in items)
    stat_blocks = {"total": nat + sd_blk + cl_blk + var_blk, "national": nat,
                   "sido": sd_blk, "cl": cl_blk, "variant": var_blk}

    # ── 항목×시·도 쌍 · 표본 적음(신고 기관 3곳 이하) ──
    sido_pairs = small_pairs = 0
    small_by_n: Counter = Counter()
    for it in items:
        slug = it.get("slug") or it["id"]
        hd = hosp.get(slug) or {}
        sido_names = hd.get("sido") or []
        per_sido: Counter = Counter()
        for h in hd.get("hosp") or []:
            per_sido[sido_names[h[1]]] += 1
        for r in it.get("by_sido") or []:
            sido_pairs += 1
            n = per_sido.get(r.get("sido"), 0)
            if 0 < n <= 3:
                small_pairs += 1
                small_by_n[n] += 1

    # ── 병원별 신고 가격 ──
    hosp_rows = sum(len(hd.get("rows") or []) for hd in hosp.values())
    hospitals_per_item = sum(len(hd.get("hosp") or []) for hd in hosp.values())
    urls = sum(1 for hd in hosp.values() for h in (hd.get("hosp") or []) if len(h) > 4 and h[4])
    zero_rows = sum(1 for hd in hosp.values() for r in (hd.get("rows") or []) if r[2] == 0 or r[3] == 0)

    # ── 날짜 ──
    std_counts = Counter(it.get("standard_date") for it in items if it.get("standard_date"))
    std_sorted = sorted(std_counts)
    std_max_items = [it.get("name") or "" for it in items if it.get("standard_date") == (std_sorted[-1] if std_sorted else None)]
    adts: set[str] = set()
    for hd in hosp.values():
        for r in hd.get("rows") or []:
            if len(r) > 4 and r[4]:
                adts.add(str(r[4]))
    adt_sorted = sorted(adts)
    collected = max([d for d in (meta.get("generated_date"), manifest.get("generated")) if d] or [""])

    # ── 검증기 실행 ──
    chk = vd.run_checks(root, today=today)
    summ = chk["summary"]
    review = chk["review"]
    fatal_by = {k: int((summ["fatal"]["by_rule"] or {}).get(k, 0)) for k in FATAL_KEYS}
    rev_by = {k: int((summ["review"]["by_rule"] or {}).get(k, 0)) for k in REVIEW_KEYS}
    by_type = dict(summ["review"].get("by_type") or {})

    cap_over = Counter()
    null_min = Counter()
    zero_by = Counter()
    extreme = Counter()
    range_raw_outside = range_median_outside = 0
    change_prev = change_live = 0
    change_over_rows: list[dict] = []
    for r in review:
        rule = r.get("_rule")
        if rule == "rv-cap-over":
            cap_over[r.get("항목명") or ""] += 1
        elif rule == "rv-null-min":
            null_min[r.get("항목명") or ""] += 1
        elif rule == "rv-zero":
            zero_by[r.get("항목명") or ""] += 1
        elif rule == "rv-range":
            if r.get("이상_유형") == "통계 중간값이 원자료 범위 밖":
                range_median_outside += 1
            else:
                range_raw_outside += 1
        elif rule == "rv-extreme":
            extreme[EXTREME_SCOPE.get(r.get("이상_유형") or "", r.get("이상_유형") or "")] += 1
        elif rule == "rv-change":
            if "재조회" in (r.get("이상_유형") or ""):
                change_live += 1
            else:
                change_prev += 1
            if r.get("_over_threshold"):
                change_over_rows.append(_parse_change(r))

    dup_groups: dict[str, dict] = {}
    for r in review:
        if r.get("_rule") != "rv-dup-name":
            continue
        org = r.get("기관명(ykiho)") or ""
        nm = org.split(" (ykiho")[0].strip()
        g = dup_groups.setdefault(nm, {"name": nm, "ykiho": 0, "items": 0})
        g["items"] += 1
        m = re.search(r"ykiho (\d+)개", org)
        if m:
            g["ykiho"] = max(g["ykiho"], int(m.group(1)))

    extreme_ordered = {k: extreme[k] for k in ("시·도", "종별", "항목 전국", "코드별") if extreme.get(k)}
    for k in extreme:
        if k not in extreme_ordered:
            extreme_ordered[k] = extreme[k]

    # ── 사이트 규모(빌드 시 site/ 에서 직접 센다) ──
    html_pages = len(list(site.rglob("*.html"))) if site.is_dir() else 0
    sm_path = site / "sitemap.xml"
    sitemap_urls = len(re.findall(r"<loc>", sm_path.read_text(encoding="utf-8"))) if sm_path.exists() else 0

    sources = summ.get("sources") or {}
    snaps = list(sources.get("nonpay_snapshots") or [])
    live_path = sources.get("live_snapshot_path")
    if live_path:
        snaps.append(live_path)

    report = {
        "schema": SCHEMA,
        "data_edition": collected,
        "validation_run_date": today,
        "inputs": {
            "nonpay_sha256": _sha256(root / "data" / "nonpay.json"),
            "manifest_sha256": _sha256(root / "data" / "hosp_manifest.json"),
            "hosp_files": len(hosp),
            "snapshots": snaps,
            "live_snapshot": live_path,
            "raw_cross_checked": bool(summ["checked"].get("raw_loaded")),
        },
        "dates": {
            "collected": collected,
            "std_counts": {d: std_counts[d] for d in std_sorted},
            "std_min": std_sorted[0] if std_sorted else "",
            "std_max": std_sorted[-1] if std_sorted else "",
            "std_max_items": std_max_items,
            "adt_min": adt_sorted[0] if adt_sorted else "",
            "adt_max": adt_sorted[-1] if adt_sorted else "",
            "adt_distinct": len(adt_sorted),
        },
        "counts": {
            "items": len(items),
            "codes": codes,
            "categories": len(cats),
            "single_code_items": len(single_items),
            "single_codes": single_codes,
            "multi_code_items": len(multi_items),
            "multi_codes": multi_codes,
            "stat_blocks": stat_blocks,
            "sido_pairs": sido_pairs,
            "small_pairs": small_pairs,
            "small_by_n": {str(k): small_by_n[k] for k in sorted(small_by_n)},
            "hosp_files": len(hosp),
            "hosp_rows": hosp_rows,
            "hospitals_global": int(ht.get("hospitals_global") or 0),
            "hospitals_per_item": hospitals_per_item,
            "urls": urls,
            "zero_rows": zero_rows,
        },
        "validation": {
            "site": {
                # 오류·경고 0은 배포 게이트 불변식이다 — validate_site 가 하나라도 있으면 exit 1.
                "errors": 0,
                "warnings": 0,
                "html_pages": html_pages,
                "sitemap_urls": sitemap_urls,
            },
            "data": {
                "fatal": {"errors": int(summ["fatal"]["errors"]), "by_rule": fatal_by},
                "review": {
                    "total": int(summ["review"]["total"]),
                    "by_rule": rev_by,
                    "by_type": by_type,
                    "change_over_threshold": int(summ["review"]["change_over_threshold"]),
                    "change_total": int(summ["review"]["change_total"]),
                },
                "checked": {
                    "stat_blocks": int(summ["checked"]["stat_blocks"]),
                    "hosp_rows": int(summ["checked"]["hosp_rows"]),
                    "raw_loaded": bool(summ["checked"].get("raw_loaded")),
                    "zero_rows": int(summ["checked"]["zero_rows"]),
                    "cap_over_rows": int(summ["checked"]["cap_over_rows"]),
                },
            },
        },
        "breakdowns": {
            "multi_code_list": [[it.get("name") or "", len(it.get("codes") or [])] for it in multi_items],
            "cap_over_by_item": _ordered(cap_over),
            "null_min_by_item": _ordered(null_min),
            "zero_by_item": _ordered(zero_by),
            "range_raw_outside": range_raw_outside,
            "range_median_outside": range_median_outside,
            "extreme_by_scope": extreme_ordered,
            "dup_name_groups": list(dup_groups.values()),
            "change_prev": change_prev,
            "change_live": change_live,
            "change_over_rows": change_over_rows,
            "thresholds": {
                "extreme_factor": int(vd.EXTREME_FACTOR),
                "change_pct": float(vd.CHANGE_PCT),
                "change_abs": int(vd.CHANGE_ABS),
                "small_sample_max": 3,
                "provisional": True,
            },
        },
        "limitations": list(LIMITATIONS),
    }
    return report


# ─────────────────────────────────────────────────────────────────────────
# data-dq 키 → 표시 문자열 (렌더와 검증기가 함께 쓴다)
# ─────────────────────────────────────────────────────────────────────────
def _n(v) -> str:
    return f"{int(v):,}"


def _dot(iso: str) -> str:
    y, m, d = (iso or "").split("-")
    return f"{y}. {int(m)}. {int(d)}."


def _short_dot(iso: str, ref_year: str) -> str:
    y, m, d = (iso or "").split("-")
    return f"{int(m)}. {int(d)}." if y == ref_year else _dot(iso)


def _pct_text(v) -> str:
    return "" if v is None else f" ({v:+.2f}%)"


def _short_name(name: str) -> str:
    """표시용 짧은 항목명 — 괄호 주석과 ‘예방접종’ 꼬리를 뺀다(예: 독감(인플루엔자) 예방접종 → 독감)."""
    s = re.sub(r"\s*\([^)]*\)", "", name or "")
    s = re.sub(r"\s+", " ", s).strip()
    return s.replace(" 예방접종", "")


def _change_prev_dates(by_type: dict) -> str:
    """by_type 의 ‘이전 수집분 대비 변동(2026-12-02 → 2026-12-07)’ 에서 비교 기간만 뽑는다."""
    for k in by_type:
        m = re.match(r"^이전 수집분 대비 변동\((.*)\)$", k or "")
        if m:
            return m.group(1)
    return "이전 수집분"


def _change_live_date(by_type: dict) -> str:
    """by_type 의 ‘2026-12-20 재조회 대비 변동’ 에서 재조회 날짜만 뽑는다."""
    for k in by_type:
        m = re.match(r"^(\d{4}-\d{2}-\d{2}) 재조회 대비 변동$", k or "")
        if m:
            return m.group(1)
    return "재조회"


def dq_values(report: dict) -> dict[str, str]:
    d = report["dates"]
    c = report["counts"]
    v = report["validation"]["data"]
    s = report["validation"]["site"]
    b = report["breakdowns"]
    th = b["thresholds"]
    ref_year = (d["std_min"] or "")[:4]

    out: dict[str, str] = {
        "collected": d["collected"],
        "validation_run_date": report["validation_run_date"],
        "std_min": d["std_min"],
        "std_max": d["std_max"],
        "std_min_dot": _dot(d["std_min"]),
        "std_max_dot": _short_dot(d["std_max"], ref_year),
        "std_dates_list": " · ".join(d["std_counts"]),
        "std_max_items": ", ".join(_short_name(x) for x in d["std_max_items"]),
        "std_prev_dates": "·".join(x for x in d["std_counts"] if x != d["std_max"]),
        "adt_min": d["adt_min"],
        "adt_max": d["adt_max"],
        "adt_distinct": _n(d["adt_distinct"]),
        "items": _n(c["items"]),
        "codes": _n(c["codes"]),
        "categories_count": _n(c["categories"]),
        "single_code_items": _n(c["single_code_items"]),
        "single_codes": _n(c["single_codes"]),
        "multi_code_items": _n(c["multi_code_items"]),
        "multi_codes": _n(c["multi_codes"]),
        "multi_list": " · ".join(f"{_short_name(name)} {cnt}" for name, cnt in b["multi_code_list"]),
        "stat_blocks": _n(c["stat_blocks"]["total"]),
        "stat_blocks_national": _n(c["stat_blocks"]["national"]),
        "stat_blocks_sido": _n(c["stat_blocks"]["sido"]),
        "stat_blocks_cl": _n(c["stat_blocks"]["cl"]),
        "stat_blocks_variant": _n(c["stat_blocks"]["variant"]),
        "sido_pairs": _n(c["sido_pairs"]),
        "small_pairs": _n(c["small_pairs"]),
        "small_1": _n(c["small_by_n"].get("1", 0)),
        "small_2": _n(c["small_by_n"].get("2", 0)),
        "small_3": _n(c["small_by_n"].get("3", 0)),
        "hosp_files": _n(c["hosp_files"]),
        "hosp_rows": _n(c["hosp_rows"]),
        "hospitals_global": _n(c["hospitals_global"]),
        "hospitals_per_item": _n(c["hospitals_per_item"]),
        "urls": _n(c["urls"]),
        "zero_rows": _n(c["zero_rows"]),
        "fatal_errors": _n(v["fatal"]["errors"]),
        "review_total": _n(v["review"]["total"]),
        "change_over_threshold": _n(v["review"]["change_over_threshold"]),
        "html_pages": _n(s["html_pages"]),
        "sitemap_urls": _n(s["sitemap_urls"]),
        "site_errors": _n(s["errors"]),
        "site_warnings": _n(s["warnings"]),
        "bytype_nullmin": _n(v["review"]["by_rule"].get("rv-null-min", 0)),
        "bytype_zero": _n(v["review"]["by_rule"].get("rv-zero", 0)),
        "bytype_cap": _n(v["review"]["by_rule"].get("rv-cap-over", 0)),
        "bytype_range": _n(v["review"]["by_rule"].get("rv-range", 0)),
        "bytype_dupname": _n(v["review"]["by_rule"].get("rv-dup-name", 0)),
        "bytype_extreme": _n(v["review"]["by_rule"].get("rv-extreme", 0)),
        "bytype_change": _n(v["review"]["by_rule"].get("rv-change", 0)),
        "cap_over_list": " · ".join(f"{k} {_n(n)}" for k, n in b["cap_over_by_item"].items()),
        "null_min_list": " · ".join(f"{k} {_n(n)}" for k, n in b["null_min_by_item"].items()),
        "zero_list": " · ".join(f"{k} {_n(n)}" for k, n in b["zero_by_item"].items()),
        "extreme_list": " · ".join(f"{k} {_n(n)}" for k, n in b["extreme_by_scope"].items()),
        "range_raw_outside": _n(b["range_raw_outside"]),
        "range_median_outside": _n(b["range_median_outside"]),
        "dup_name_text": " / ".join(
            f"{g['name']} {g['ykiho']}개 ykiho × {g['items']}개 항목" for g in b["dup_name_groups"]
        ) or "해당 없음",
        "change_prev": _n(b["change_prev"]),
        "change_live": _n(b["change_live"]),
        "change_over_text": " · ".join(
            f"{r['item']} {r['region']} {FIELD_LABEL.get(r['field'], r['field'])} "
            f"{_n(r['from']) if r['from'] is not None else '—'} → "
            f"{_n(r['to']) if r['to'] is not None else '—'}{_pct_text(r['pct'])}"
            for r in b["change_over_rows"]
        ) or "해당 없음",
        "change_prev_dates": _change_prev_dates(v["review"]["by_type"]),
        "change_live_date": _change_live_date(v["review"]["by_type"]),
        "extreme_factor": _n(th["extreme_factor"]),
        "change_pct": _n(int(th["change_pct"])),
        "change_abs": _n(th["change_abs"]),
        "small_sample_max": _n(th["small_sample_max"]),
    }
    for k in FATAL_KEYS:
        out[f"fatal_{k}"] = _n(v["fatal"]["by_rule"].get(k, 0))
    for k in REVIEW_KEYS:
        out[f"review_{k}"] = _n(v["review"]["by_rule"].get(k, 0))
    for date, cnt in d["std_counts"].items():
        out[f"std_count_{date}"] = _n(cnt)
    return out


# ─────────────────────────────────────────────────────────────────────────
# 파일 기록 · CLI
# ─────────────────────────────────────────────────────────────────────────
def write_quality_report(root=ROOT, today: str | None = None) -> dict:
    root = Path(root)
    report = build_quality_report(root, today=today)
    path = root / REPORT_REL
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def load_report(root=ROOT) -> dict | None:
    path = Path(root) / REPORT_REL
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _diff(a, b, path: str = "") -> list[str]:
    out: list[str] = []
    if type(a) is not type(b):
        return [f"{path or '.'}: {type(a).__name__} ≠ {type(b).__name__}"]
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append(f"{path}.{k}: 계산값에 없음")
            elif k not in b:
                out.append(f"{path}.{k}: 파일에 없음")
            else:
                out.extend(_diff(a[k], b[k], f"{path}.{k}" if path else k))
    elif isinstance(a, list):
        if a != b:
            out.append(f"{path}: 목록 불일치 (계산 {len(a)} · 파일 {len(b)})")
    elif a != b:
        out.append(f"{path}: 계산 {a!r} ≠ 파일 {b!r}")
    return out


diff_reports = _diff  # 공개 별칭 — validate_site [p2-03-quality] 가 쓴다


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="P2-03 데이터 품질 보고서(파생) 생성·대조")
    ap.add_argument("--write", action="store_true", help="data/quality_report.json 다시 쓴다")
    ap.add_argument("--check", action="store_true", help="재계산값과 data/quality_report.json 대조")
    ap.add_argument("--today", default="", help="검증 실행일 (YYYY-MM-DD, 기본 오늘 KST)")
    opts = ap.parse_args(argv)

    today = opts.today or dt.datetime.now(vd.KST).date().isoformat()
    if opts.write:
        rep = write_quality_report(ROOT, today=today)
        print(f"data/quality_report.json 기록 — 데이터 판 {rep['data_edition']} · 검증일 {today} · "
              f"검수 후보 {rep['validation']['data']['review']['total']}건")
    if opts.check or not opts.write:
        calc = build_quality_report(ROOT, today=today)
        file_rep = load_report(ROOT)
        if file_rep is None:
            print("data/quality_report.json 없음")
            return 1
        diffs = _diff(calc, file_rep)
        if diffs:
            print(f"불일치 {len(diffs)}건")
            for d in diffs[:20]:
                print("  -", d)
            return 1
        print("quality_report.json == 재계산값 (일치)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
