#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
병원별 비급여 신고 가격 슬림 JSON 생성기
────────────────────────────────────────────────────────────
심평원 「비급여진료비정보」 병원별 목록 수집 체크포인트
(work/hira-hosp-collected.json, getNonPaymentItemHospList2 원본 응답)을
항목 페이지가 fetch 로 불러올 수 있는 슬림 JSON 40개로 나눈다.

    python3 scripts/build_hosp.py                 # 기본 입력: ../work/hira-hosp-collected.json
    python3 scripts/build_hosp.py --src 경로.json

산출물
  site/data/hosp/{slug}.json   항목별 병원별 신고 가격 (40개)
  data/hosp_manifest.json      검수용 요약(행·병원 수, 적용일 범위, 0원 행, 해시)

슬림 JSON 구조 (v1)
  {
    "v": 1, "slug": "mri-lumbar", "item": "MRI (허리·요천추)", "updated": "2026-12-19",
    "codes": [[npayCd, npayDtlDivCdNm, npayKorNm], ...],
    "sido": [...], "sggu": [...], "cl": [...],
    "hosp": [[yadmNm, sidoIdx, sgguIdx, clIdx, urlAddr|null], ...],
    "rows": [[hospIdx, codeIdx, minPrc, maxPrc, adtFrDd(YYYY-MM-DD)], ...]
  }

원칙
  · 병원급 이상 의료기관이 심평원에 신고한 최저·최고 금액을 그대로 옮긴다(가공·추정 없음).
  · 정렬은 순위가 아니라 중립 기준 — 시·도 → 시군구 → 병원명 가나다순 → 코드 순.
  · 홈페이지 링크는 http/https 스킴 + 호스트 + 공백 없음이 모두 맞을 때만 남긴다.
  · minPrc(또는 maxPrc)가 0인 행은 지우지 않고 그대로 둔다. 화면(hosp.js)에서
    '병원 확인 필요'로 표시하도록 값 0을 그대로 보존한다.
  · 주소의 '세종시'는 사이트의 다른 표와 같은 '세종'으로 맞춘다(표기만).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = ROOT / "data" / "nonpay.json"
OUT_DIR = ROOT / "site" / "data" / "hosp"
MANIFEST_PATH = ROOT / "data" / "hosp_manifest.json"
DEFAULT_SRC = ROOT.parent / "work" / "hira-hosp-collected.json"

SCHEMA = 1
SOURCE_NOTE = "건강보험심사평가원 「비급여진료비정보」 · getNonPaymentItemHospList2 · 공공누리 제1유형(출처표시)"

# 사이트의 다른 표(NP_REGIONS)와 같은 16개 시·도. 데이터의 '세종시'만 '세종'으로 맞춘다.
SIDO_FIX = {"세종시": "세종"}
CL_ORDER = ["상급종합", "종합병원", "병원", "요양병원", "치과병원", "한방병원", "정신병원"]


def safe_url(raw) -> str | None:
    """홈페이지 주소로 쓸 수 있는 http/https URL만 돌려준다."""
    u = (raw or "").strip()
    if not u or len(u) > 400:
        return None
    if any(ch.isspace() for ch in u):
        return None
    try:
        p = urlparse(u)
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    host = p.hostname or ""
    if not p.netloc or "." not in host:
        return None
    # 'Http://…' 처럼 대문자 스킴이 섮인 주소는 소문자로 맞춘다.
    return p.scheme + u[len(p.scheme):]


def norm_sido(name: str) -> str:
    s = (name or "").strip()
    return SIDO_FIX.get(s, s)


def norm_adt(raw: str) -> str:
    d = re.sub(r"[^0-9]", "", raw or "")
    if len(d) != 8:
        raise ValueError(f"적용일 형식이 이상합니다: {raw!r}")
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


def build_item(item: dict, codes: dict, code_order: list[str], updated: str) -> tuple[dict, dict]:
    """항목 하나의 슬림 JSON과 manifest 항목을 만든다."""
    slug = item.get("slug") or item["id"]

    code_list = []          # [code, 세부명, 공식명]
    code_index: dict[str, int] = {}
    for code in code_order:
        rec = codes.get(code)
        if not rec:
            raise SystemExit(f"[{slug}] 수집 결과에 코드 {code} 가 없습니다.")
        rows = rec["rows"]
        kor = sorted({r.get("npayKorNm", "") for r in rows if r.get("npayKorNm")})
        dtl = sorted({r.get("npayDtlDivCdNm", "") for r in rows if r.get("npayDtlDivCdNm")})
        if len(kor) != 1 or len(dtl) != 1:
            raise SystemExit(f"[{slug}/{code}] npayKorNm·npayDtlDivCdNm 이 코드 안에서 하나가 아닙니다.")
        code_index[code] = len(code_list)
        code_list.append([code, dtl[0], kor[0]])

    hosp_index: dict[str, int] = {}
    raw_hosp: list[tuple[str, str, str, str, str | None]] = []
    raw_rows: list[list] = []

    for code in code_order:
        ci = code_index[code]
        for r in codes[code]["rows"]:
            ykiho = r.get("ykiho") or ""
            if not ykiho:
                raise SystemExit(f"[{slug}/{code}] ykiho 없는 행이 있습니다: {r.get('yadmNm')}")
            if ykiho not in hosp_index:
                hosp_index[ykiho] = len(raw_hosp)
                raw_hosp.append((
                    (r.get("yadmNm") or "").strip(),
                    norm_sido(r.get("sidoCdNm", "")),
                    (r.get("sgguCdNm") or "").strip(),
                    (r.get("clCdNm") or "").strip(),
                    safe_url(r.get("urlAddr")),
                ))
            try:
                mn, mx = int(r["minPrc"]), int(r["maxPrc"])
            except (KeyError, TypeError, ValueError):
                raise SystemExit(f"[{slug}/{code}] 금액이 숫자가 아닌 행: {r.get('yadmNm')}")
            if mn < 0 or mx < 0 or mn > mx:
                raise SystemExit(f"[{slug}/{code}] 금액 범위 이상: {r.get('yadmNm')} {mn}~{mx}")
            raw_rows.append([hosp_index[ykiho], ci, mn, mx, norm_adt(r.get("adtFrDd", ""))])

    # 사전 값 정리: 시·도·시군구는 가나다순, 종별은 사이트 공통 순서
    sido_names = sorted({h[1] for h in raw_hosp})
    sggu_names = sorted({h[2] for h in raw_hosp})
    cl_used = {h[3] for h in raw_hosp}
    cl_names = [c for c in CL_ORDER if c in cl_used] + sorted(c for c in cl_used if c not in CL_ORDER)
    sido_idx = {v: i for i, v in enumerate(sido_names)}
    sggu_idx = {v: i for i, v in enumerate(sggu_names)}
    cl_idx = {v: i for i, v in enumerate(cl_names)}
    hosp2 = [[name, sido_idx[si], sggu_idx[gi], cl_idx[ci_], url]
             for (name, si, gi, ci_, url) in raw_hosp]

    # 중립 정렬: 시·도 → 시군구 → 병원명(가나다) → 코드 순. 금액으로는 정렬하지 않는다.
    rows = sorted(
        raw_rows,
        key=lambda r: (sido_names[hosp2[r[0]][1]], sggu_names[hosp2[r[0]][2]],
                       hosp2[r[0]][0], r[1], r[0]),
    )

    payload = {
        "v": SCHEMA,
        "slug": slug,
        "item": item["name"],
        "updated": updated,
        "codes": code_list,
        "sido": sido_names,
        "sggu": sggu_names,
        "cl": cl_names,
        "hosp": hosp2,
        "rows": rows,
    }

    zero = [r for r in rows if r[2] == 0 or r[3] == 0]
    adts = [r[4] for r in rows]
    # 시·도별 고유 의료기관 수(요양기관 식별코드 ykiho 기준 — hosp2 는 ykiho 당 한 행)와
    # 신고 건수(복수 코드를 포함한 rows 행 수). 항목 페이지 시·도 표의 ‘신고 의료기관’ 열이 이 값을 쓴다.
    sido_hosp = {name: set() for name in sido_names}
    for hi, h in enumerate(hosp2):
        sido_hosp[sido_names[h[1]]].add(hi)
    sido_rows = Counter()
    for r in rows:
        sido_rows[sido_names[hosp2[r[0]][1]]] += 1
    sido_counts = {
        name: {"hospitals": len(sido_hosp[name]), "rows": sido_rows[name]}
        for name in sido_names
    }
    meta = {
        "id": item["id"],
        "slug": slug,
        "item": item["name"],
        "rows": len(rows),
        "hospitals": len(hosp2),
        "codes": len(code_list),
        "sido": len(sido_names),
        "cl": len(cl_names),
        "sido_counts": sido_counts,
        "adt_min": min(adts) if adts else None,
        "adt_max": max(adts) if adts else None,
        "zero_rows": len(zero),
        "zero_detail": [
            {"hospital": hosp2[r[0]][0], "code": code_list[r[1]][0],
             "min": r[2], "max": r[3], "adt": r[4]} for r in zero
        ],
        "urls": sum(1 for h in hosp2 if h[4]),
        "bytes": 0,
        "sha256": "",
    }
    return payload, meta


def verify_roundtrip(payload: dict, src_rows: list[tuple]) -> None:
    """슬림 JSON만으로 원본 행(multiset)을 그대로 되살릴 수 있는지 확인한다."""
    hosp, rows, codes = payload["hosp"], payload["rows"], payload["codes"]
    sido, sggu, cl = payload["sido"], payload["sggu"], payload["cl"]
    out = Counter()
    for (hi, ci, mn, mx, adt) in rows:
        h = hosp[hi]
        out[(h[0], sido[h[1]], sggu[h[2]], cl[h[3]], h[4], codes[ci][0], codes[ci][2], mn, mx, adt)] += 1
    if out != src_rows:
        missing = src_rows - out
        extra = out - src_rows
        raise SystemExit(
            f"[{payload['slug']}] 슬림 JSON 왕복 검증 불일치 — 원본에만 {sum(missing.values())}행, "
            f"슬림에만 {sum(extra.values())}행. 예: {list(missing)[:1]} / {list(extra)[:1]}"
        )


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="병원별 비급여 신고 가격 슬림 JSON 생성")
    ap.add_argument("--src", default=str(DEFAULT_SRC), help="수집 체크포인트 JSON 경로")
    ap.add_argument("--check", action="store_true", help="파일을 쓰지 않고 검증만 한다")
    args = ap.parse_args(argv)

    src_path = Path(args.src)
    if not src_path.exists():
        print(f"수집 체크포인트가 없습니다: {src_path}", file=sys.stderr)
        return 1

    src = json.loads(src_path.read_text(encoding="utf-8"))
    if src.get("status") != "completed":
        print(f"수집이 완료되지 않았습니다(status={src.get('status')}).", file=sys.stderr)
        return 1
    codes = src["codes"]
    completed_at = src.get("completed_at") or src.get("updated_at") or ""
    updated = completed_at[:10] or "2026-12-19"

    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    items = data["items"]

    # 수집 대상 코드와 nonpay.json 코드가 정확히 같은지 먼저 확인한다.
    targets_by_item: dict[str, list[str]] = defaultdict(list)
    for t in src["targets"]:
        targets_by_item[t["item_id"]].append(t["code"])
    for it in items:
        want = list(it.get("codes") or [])
        got = targets_by_item.get(it["id"], [])
        if len(want) != len(got) or set(want) != set(got):
            raise SystemExit(f"[{it['id']}] 코드 표 불일치 — nonpay.json {want} / 수집 {got}")
        if not all((codes.get(c) or {}).get("rows") for c in want):
            raise SystemExit(f"[{it['id']}] 수집 행이 비어 있는 코드가 있습니다.")

    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    if not args.check:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        for old in OUT_DIR.glob("*.json"):
            old.unlink()

    manifest_items: dict[str, dict] = {}
    totals = Counter()
    sizes = []
    global_hosp = set()
    all_zero = []
    for it in items:
        slug = it.get("slug") or it["id"]
        payload, meta = build_item(it, codes, list(it["codes"]), updated)

        src_rows = Counter()
        for code in it["codes"]:
            for r in codes[code]["rows"]:
                src_rows[(r.get("yadmNm", "").strip(), norm_sido(r.get("sidoCdNm", "")),
                          (r.get("sgguCdNm") or "").strip(), (r.get("clCdNm") or "").strip(),
                          safe_url(r.get("urlAddr")), code, r.get("npayKorNm", ""),
                          int(r["minPrc"]), int(r["maxPrc"]), norm_adt(r["adtFrDd"]))] += 1
                global_hosp.add(r.get("ykiho"))
        verify_roundtrip(payload, src_rows)

        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        raw = text.encode("utf-8")
        meta["bytes"] = len(raw)
        meta["sha256"] = hashlib.sha256(raw).hexdigest()
        sizes.append(len(raw))
        manifest_items[slug] = meta
        totals["items"] += 1
        totals["rows"] += meta["rows"]
        totals["hospitals_per_item"] += meta["hospitals"]
        totals["zero_rows"] += meta["zero_rows"]
        totals["bytes"] += meta["bytes"]
        totals["urls"] += meta["urls"]
        for z in meta["zero_detail"]:
            all_zero.append({"slug": slug, "item": meta["item"], **z})

        if not args.check:
            (OUT_DIR / f"{slug}.json").write_text(text, encoding="utf-8")

    totals["hospitals_global"] = len(global_hosp)
    manifest = {
        "schema": SCHEMA,
        "generated": updated,
        "source": SOURCE_NOTE,
        "source_completed_at": completed_at,
        "items": manifest_items,
        "totals": dict(totals),
        "zero_rows": all_zero,
    }
    if not args.check:
        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if args.check:
        print(f"검증만 실행 — 항목 {totals['items']}개 · 행 {totals['rows']:,} · 파일 합계 {totals['bytes']:,}B")
        return 0

    print(f"항목별 슬림 JSON {totals['items']}개 → {OUT_DIR.relative_to(ROOT)}/")
    print(f"  행 {totals['rows']:,} · 항목별 병원 합계 {totals['hospitals_per_item']:,} · "
          f"전국 고유 병원 {totals['hospitals_global']:,}곳 · 홈페이지 링크 {totals['urls']:,}")
    print(f"  용량 합계 {sum(sizes):,}B · 평균 {sum(sizes)//len(sizes):,}B · 최대 {max(sizes):,}B "
          f"({max(manifest_items.items(), key=lambda kv: kv[1]['bytes'])[0]})")
    print(f"  최소 {min(sizes):,}B ({min(manifest_items.items(), key=lambda kv: kv[1]['bytes'])[0]})")
    print(f"  적용일 {min(m['adt_min'] for m in manifest_items.values())} ~ "
          f"{max(m['adt_max'] for m in manifest_items.values())}")
    print(f"  0원 신고 행 {totals['zero_rows']}건:")
    for z in all_zero:
        print(f"    - {z['item']} · {z['hospital']} · {z['code']} · {z['min']}~{z['max']} · 적용일 {z['adt']}")
    print(f"  manifest → {MANIFEST_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
