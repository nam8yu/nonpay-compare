#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
두 수집 결과를 항목 단위로 합친다 (기준일이 다른 응답을 섞을 때)
────────────────────────────────────────────────────────────
2026-12 지역별 통계 API가 일시 중단되어, 새 항목은 12-07 응답으로,
이미 검수해 배포한 20개 항목은 12-02 응답 그대로 두고 합친다.

규칙
  · 같은 id 가 양쪽에 있으면 `--prefer` 쪽(기본 prev)을 쓴다.
  · meta.standard_date 는 가장 최근 기준일, meta.standard_dates 에 전체 목록.
  · 항목마다 standard_date 를 그대로 남긴다(페이지 상단에 표시됨).

사용
    python3 scripts/merge_sources.py data/nonpay_prev.json data/nonpay_new.json data/nonpay.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def slug_map() -> dict[str, str]:
    """수집 스펙의 id → slug (예전 데이터에는 slug 필드가 없다)."""
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "scripts"))
    import fetch_hira
    return {spec["id"]: spec.get("slug", spec["id"]) for spec in fetch_hira.CURATED}


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    if len(sys.argv) < 4:
        print(__doc__)
        return 1
    prev_p, new_p, out_p = (Path(a) for a in sys.argv[1:4])
    prev, new = load(prev_p), load(new_p)

    slugs = slug_map()
    merged: list[dict] = []
    seen: set[str] = set()
    for item in prev["items"]:
        if not item.get("slug"):
            item["slug"] = slugs.get(item["id"], item["id"])
        merged.append(item)
        seen.add(item["id"])
    for item in new["items"]:
        if item["id"] in seen:
            continue
        if not item.get("slug"):
            item["slug"] = slugs.get(item["id"], item["id"])
        merged.append(item)
        seen.add(item["id"])

    # 항목 순서: 기존 순서를 유지하고 새 항목은 뒤에 붙인다(카테고리 순서는 meta에서 재계산)
    categories: list[str] = []
    for it in merged:
        if it["category"] not in categories:
            categories.append(it["category"])
    sidos = sorted({r["sido"] for it in merged for r in it["by_sido"]},
                   key=lambda s: prev["meta"]["sidos"].index(s) if s in prev["meta"]["sidos"] else 99)
    dates = sorted({it["standard_date"] for it in merged if it["standard_date"]})
    skipped = prev["meta"].get("skipped_items", []) + [
        s for s in new["meta"].get("skipped_items", [])
        if not any(p["id"] == s["id"] for p in prev["meta"].get("skipped_items", []))
    ]
    # 실제로 게시된 항목은 '보류' 목록에서 뺀다 (이전 판에 이미 있던 항목이 여기 섞이는 것을 막는다)
    skipped = [s for s in skipped if s["id"] not in seen]
    meta = dict(prev["meta"])
    meta.update({
        "item_count": len(merged),
        "category_count": len(categories),
        "categories": categories,
        "sido_count": len(sidos),
        "sidos": sidos,
        "standard_date": dates[-1] if dates else "",
        "standard_dates": dates,
        "merged_sources": [str(prev_p.name), str(new_p.name)],
        "skipped_items": skipped,
    })
    meta["basis_note"] = (
        "항목마다 심평원 응답의 기준일이 다를 수 있습니다. 각 항목 페이지 상단에 그 항목의 "
        "기준일을 표시합니다. 이번 판은 2026-12-02와 2026-12-07 응답을 항목 단위로 합쳤습니다."
    )
    payload = {"meta": meta, "items": merged}

    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    js = SITE / "data" / "nonpay.js"
    js.parent.mkdir(parents=True, exist_ok=True)
    js.write_text(
        "/* 자동 생성 파일 — 직접 고치지 마세요. scripts/fetch_hira.py 가 만듭니다. */\n"
        "window.NONPAY_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    print(f"병합 완료 — 항목 {len(merged)}개 · 기준일 {', '.join(dates)} · 보류 {len(skipped)}개")
    print(f"  {out_p}\n  {js}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
