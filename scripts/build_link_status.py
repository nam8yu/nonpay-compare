#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
외부 링크 점검 결과 → 배지용 경량 메타 JSON (2026-12-26)
────────────────────────────────────────────────────────────
`scripts/check_links.py`(전체: `--all`)가 만든 점검 JSON 에서 **확실히 끊긴 병원 URL**만 골라
`site/data/link-status.json` 에 따로 저장한다. 원본 병원 데이터(`data/nonpay.json`,
`site/data/hosp/*.json`)의 URL·금액·병원명은 한 글자도 바꾸지 않는다 —
이 파일은 화면에 회색 배지를 붙일지만 알려 주는 표시용 목록이다.

  python3 scripts/build_link_status.py --src ../work/link-check-full-20261225.json
  python3 scripts/build_link_status.py --src ../work/link-check-2027-01-05.json --checked-at 2027-01-05
  python3 scripts/build_link_status.py --src ... --dry-run     # 파일을 쓰지 않고 집계만

배지 대상(허용 목록 — 보수적)
  · DNS 조회 실패 (도메인 없음·주소 없음)
  · HTTP 404
  · 연결 거부 (Connection refused)
  · HTTP 5xx (500·503·521 …)
  · URL 형식 오류 (InvalidURL — javascript:void(0); 가 주소에 섞인 경우 등)
배지 대상에서 뺀 것 (오탐 가능)
  · timeout (해외 접속 차단·느린 서버일 수 있음)
  · blocked 401·403·405·429·999 (봇 차단·인증 요구 — 사람이 열면 정상일 수 있음)
  · SSL/TLS 오류 (구형 암호화·인증서 문제 등 — 브라우저에서는 열릴 수 있음)
  · 400·407·409, Connection reset, 비정상 HTTP 응답(BadStatusLine) 등 애매한 실패
  · 한글 Location 헤더 때문에 스크립트가 예외를 낸 1건(수동 재확인 결과 정상)
  · 사이트 참고 링크(site_ref) · 심평원 공개 정보(hira_info)
  · MANUAL_EXCLUDE 에 적은 수동 오탐(www.hdgh.co.kr 현대병원 — DoH A 레코드 + curl 200 정상)

산출물 `site/data/link-status.json`
  { "v": 1, "checked_at": "2026-12-25", "note": "자동 점검(해외 서버) 기준 …", "urls": [ … 정렬 … ] }
  · `site/assets/hosp.js` 가 이 파일을 읽어 urls 에 있는 링크에만 회색 배지
    `접속 확인 안 됨 (YYYY-MM-DD 점검)` 을 붙인다. `scripts/build_site.py` 가 파일 이름에 해시를 붙여 docs/ 로 복사한다.
  · 다시 점검한 결과로 갈아끼울 때: 새 점검 JSON 으로 이 스크립트를 다시 실행 → build_pages.py → build_site.py → validate_site.py.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOSP_DIR = ROOT / "site" / "data" / "hosp"
OUT_PATH = ROOT / "site" / "data" / "link-status.json"
DEFAULT_SRC = ROOT.parent / "work" / "link-check-full.json"

# hosp.js 의 배지 title 기본값과 같은 문장(JSON 에 note 가 없을 때만 쓰는 대비책).
BADGE_NOTE = "자동 점검(해외 서버) 기준 접속 실패. 병원 사정에 따라 브라우저에서는 열릴 수 있습니다."

# 자동 판정으로는 끊김으로 보이지만 수동 재확인에서 정상이었던 주소 — 배지에서 뺀다.
MANUAL_EXCLUDE = {
    "http://www.hdgh.co.kr/guide/payment.php?m_seq=1&s_seq=79":
        "현대병원 — Google DoH A 레코드 확인 + IP 직결 curl 200 정상(로컬 DNS 조회 실패 오탐)",
}

KIND_LABEL = {
    "dns": "DNS 조회 실패",
    "http_404": "HTTP 404",
    "connection_refused": "연결 거부",
    "http_5xx": "HTTP 5xx",
    "invalid_url": "URL 형식 오류",
}

# 병원 URL 분류만 본다(사이트 참고 링크·심평원 공개 정보는 병원 카드 링크가 아니다).
HOSP_CLASSES = ("hosp_home", "nonpay")


def classify(r: dict) -> str | None:
    """점검 결과 1건을 배지 유형으로. 배지 대상이 아니면 None."""
    if r.get("verdict") != "broken":
        return None
    err = str(r.get("error") or "")
    low = err.lower()
    # 시간 초과는 끊김 확정이 아니다(해외 접속 차단·느린 서버 가능).
    if "timed out" in low or "timeout" in low:
        return None
    if ("name or service not known" in low or "no address associated with hostname" in low
            or "temporary failure in name resolution" in low):
        return "dns"
    if "connection refused" in low:
        return "connection_refused"
    if r.get("status") == 404:
        return "http_404"
    st = r.get("status")
    if isinstance(st, int) and 500 <= st <= 599:
        return "http_5xx"
    if "invalidurl" in low or "nonnumeric port" in low:
        return "invalid_url"
    # SSL/TLS · Connection reset · 400/407/409 · BadStatusLine · UnicodeEncodeError 등은 제외.
    return None


def checked_at_from_name(path: Path) -> str | None:
    m = re.search(r"(20\d{2})(\d{2})(\d{2})", path.name)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def hosp_urls() -> dict[str, list[tuple[str, str]]]:
    """site/data/hosp/*.json 의 URL → [(slug, 병원명), …]. 원본 URL 문자열 그대로 비교한다."""
    out: dict[str, list[tuple[str, str]]] = {}
    for fp in sorted(HOSP_DIR.glob("*.json")):
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for h in d.get("hosp") or []:
            if isinstance(h, list) and len(h) > 4 and isinstance(h[4], str):
                out.setdefault(h[4], []).append((fp.stem, h[0]))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="링크 점검 결과 → site/data/link-status.json (배지 대상 URL 목록)")
    ap.add_argument("--src", default=str(DEFAULT_SRC), help="check_links.py 가 만든 점검 JSON (기본 ../work/link-check-full.json)")
    ap.add_argument("--out", default=str(OUT_PATH), help="출력 경로 (기본 site/data/link-status.json)")
    ap.add_argument("--checked-at", default="", help="점검 기준일 YYYY-MM-DD (기본: 점검 파일 이름의 8자리 날짜)")
    ap.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 집계만 출력")
    args = ap.parse_args(argv)

    src = Path(args.src)
    if not src.exists():
        print(f"점검 JSON 이 없습니다: {src}", file=sys.stderr)
        return 1
    report = json.loads(src.read_text(encoding="utf-8"))
    results = report.get("results")
    if not isinstance(results, list) or not results:
        print(f"점검 JSON 에 results 배열이 없습니다: {src}", file=sys.stderr)
        return 1

    checked_at = args.checked_at or checked_at_from_name(src) or ""
    try:
        checked_at = date.fromisoformat(checked_at).isoformat()
    except ValueError:
        print("점검 기준일을 정할 수 없습니다 — --checked-at YYYY-MM-DD 를 주세요.", file=sys.stderr)
        return 1

    kinds: dict[str, str] = {}
    manual_hits = 0
    for r in results:
        if not isinstance(r, dict):
            continue
        if r.get("cls") not in HOSP_CLASSES:
            continue
        url = r.get("url")
        if not isinstance(url, str):
            continue
        kind = classify(r)
        if kind is None:
            continue
        if url in MANUAL_EXCLUDE:
            manual_hits += 1
            continue
        kinds[url] = kind

    urls = sorted(kinds)
    by_kind = Counter(kinds.values())
    ids = hosp_urls()
    orphans = [u for u in urls if u not in ids]
    if orphans:
        print(f"병원별 JSON 에 없는 URL {len(orphans)}건 — 점검 결과와 데이터가 어긋납니다:", file=sys.stderr)
        for u in orphans[:10]:
            print("  - " + u[:120], file=sys.stderr)
        return 1

    cards = sum(len(ids[u]) for u in urls)
    pages = sorted({slug for u in urls for slug, _ in ids[u]})
    hospitals = sorted({name for u in urls for _, name in ids[u]})

    payload = {
        "v": 1,
        "checked_at": checked_at,
        "note": BADGE_NOTE,
        "urls": urls,
    }
    out_path = Path(args.out)
    text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
    if not args.dry_run:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text, encoding="utf-8")

    print(f"링크 배지 대상 → {out_path} ({'dry-run' if args.dry_run else '기록'})")
    all_pages = len(list(HOSP_DIR.glob("*.json")))
    print(f"  점검 기준일 {checked_at} · 배지 URL {len(urls)}건 · 병원 {len(hospitals)}곳 · "
          f"항목 페이지 {len(pages)}/{all_pages}쪽 · 카드 {cards}건")
    print("  유형별: " + " · ".join(f"{KIND_LABEL[k]} {by_kind[k]}" for k in KIND_LABEL if by_kind.get(k)))
    if manual_hits:
        print(f"  수동 제외 {manual_hits}건: " + ", ".join(MANUAL_EXCLUDE))
    else:
        print("  수동 제외 0건")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
