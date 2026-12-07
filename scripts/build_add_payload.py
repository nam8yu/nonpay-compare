#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""보류 9개 항목만 골라 지역·종별 통계로 다시 만든다.

지역별 통계(getNonPaymentItemSidoCdList)가 504로 막혀 페이지 단위로 따로 받아 둔
응답(.cache/sd20, .cache/sd5)을 모아, 보류 항목 중 지역 통계가 확보된 것만
data/nonpay_add.json 으로 만든다. 확보하지 못한 항목은 skipped 로 남긴다.

  python3 scripts/build_add_payload.py
"""
from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_hira  # noqa: E402

HELD_IDS = [
    "prolo_limb", "mri_shoulder", "mri_knee", "mra_brain", "us_breast_detail",
    "cert_injury", "cert_employment", "resin_filling", "inlay",
]


def load_sido_rows() -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for pattern in (".cache/sd20/*.json", ".cache/sd5/*.json", ".cache/sd/p*.json"):
        for f in sorted(glob.glob(str(ROOT / pattern))):
            for r in json.loads(Path(f).read_text(encoding="utf-8")):
                if r.get("npayCd"):
                    rows[r["npayCd"]] = r
    return rows


def main() -> int:
    cl_rows = json.loads((ROOT / ".cache/npay_cl.json").read_text(encoding="utf-8"))
    cl_stats = {r["npayCd"]: r for r in cl_rows}
    sd_rows = load_sido_rows()
    print(f"종별 {len(cl_stats)}건 · 지역 {len(sd_rows)}건", flush=True)

    items, skipped = [], []
    for spec in fetch_hira.CURATED:
        if spec["id"] not in HELD_IDS:
            continue
        item = fetch_hira.build_item(spec, cl_stats, sd_rows)
        if item is None:
            skipped.append({"id": spec["id"], "name": spec["name"],
                            "reason": "심평원 통계(npayCd)에 해당 항목이 없음"})
            print(f"  ! {spec['name']}: 통계 없음", flush=True)
            continue
        if len(item.get("by_sido") or []) < 3:
            missing = [c for c in spec["codes"] if c not in sd_rows]
            skipped.append({"id": spec["id"], "name": spec["name"],
                            "reason": "지역별 통계(시·도) 응답 미확보 — 지역 표를 만들 수 없어 보류"})
            print(f"  ! {spec['name']}: 시·도 {len(item.get('by_sido') or [])}개 — 보류 (미확보 코드 {missing})",
                  flush=True)
            continue
        if not item.get("by_cl"):
            print(f"  ! {item['name']}: 종별 통계 없음", flush=True)
        items.append(item)
        print(f"  + {item['name']:<24} 중간값 {item['stats']['median']:>9,}원 · 시도 "
              f"{len(item['by_sido'])}개 · 종별 {len(item['by_cl'])}개 · 기준일 {item['standard_date']}",
              flush=True)

    payload = fetch_hira.finish_payload(items, sample_mode=False, skipped=skipped)
    out = ROOT / "data" / "nonpay_add.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{out} — 항목 {len(items)}개 · 보류 {len(skipped)}개", flush=True)
    return 0 if items else 2


if __name__ == "__main__":
    raise SystemExit(main())
