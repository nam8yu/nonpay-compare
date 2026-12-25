#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
병원 홈페이지·외부 링크 유효성 점검 (2026-12-25)
────────────────────────────────────────────────────────────
site/data/hosp/*.json 에 실린 병원 홈페이지 주소(고유 URL)와 사이트 본문의 외부 링크를
'병원 공식 홈페이지 / 비급여 고지 페이지 / 심평원 공개 정보 / 사이트 참고 링크'로 나눠
연결 여부를 점검한다. 비용 0원(표준 라이브러리만 사용).

원칙 — 외부 사이트에 무리를 주지 않는다
  · 한 번에 하나씩 순차로, 요청 사이에 쉬는 시간(--sleep, 기본 0.3초)을 둔다.
  · 요청 수는 --limit 로 제한한다(기본 120개). 전체(--all)는 운영자가 직접 실행할 때만.
  · timeout(-​-timeout, 기본 8초)을 짧게 두고, User-Agent 에 사이트 주소를 밝힌다.
  · HEAD 가 막히면(400·403·405·501) 한 번만 GET(본문 512B 만 읽고 닫음)으로 다시 본다.

분류·판정
  · hosp_home  : 병원 공식 홈페이지 (병원 도메인의 일반 주소)
  · nonpay     : 비급여 고지 페이지 (병원 도메인 또는 심평원의 비급여 고지 화면)
  · hira_info  : 심평원 공개 정보 페이지 (hira.or.kr 의 그 밖의 화면)
  · site_ref   : 사이트 본문에 링크된 외부 참고 자료(data.go.kr·law.go.kr 등)
  · ok(200~399) · blocked(401·403·405·429·999 — 사람 확인 필요/접근 차단) ·
    broken(그 밖의 4xx·5xx·연결 실패·시간 초과)

실행
  python3 scripts/check_links.py --limit 120 --out ../work/link-check-YYYY-MM-DD.json
  python3 scripts/check_links.py --all --sleep 0.5 --out ../work/link-check-full.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
HOSP_DIR = SITE / "data" / "hosp"
UA = "nonpaycheck-linkcheck/1.0 (+https://nonpaycheck.com/about.html)"
CLASS_LABEL = {
    "hosp_home": "병원 공식 홈페이지",
    "nonpay": "비급여 고지 페이지",
    "hira_info": "심평원 공개 정보",
    "site_ref": "사이트 참고 링크",
}
BLOCK_STATUS = {401, 403, 405, 429, 999}
NP_RE = re.compile(r"npay|non_?pay|nonpayment|uninsured|self.?pay|비급여|진료비", re.I)
SITE_REF_SKIP = ("googletagmanager.com", "cloudflareinsights.com", "jsdelivr.net",
                 "google-analytics.com", "doubleclick.net")


def classify(url: str) -> str:
    """홈페이지 주소 구분 — hosp.js 의 linkKind 와 같은 규칙(주소만으로 판단)."""
    p = urlparse(url)
    host = (p.hostname or "").lower()
    path = unquote(p.path or "")
    hira = host == "hira.or.kr" or host.endswith(".hira.or.kr")
    if hira:
        return "nonpay" if re.search(r"npay|non_?pay", path, re.I) else "hira_info"
    if NP_RE.search(path):
        return "nonpay"
    return "hosp_home"


def collect_hosp_urls() -> dict[str, dict]:
    """병원별 슬림 JSON 에서 고유 URL 과 등장 횟수(items)를 모은다."""
    out: dict[str, dict] = {}
    for fp in sorted(HOSP_DIR.glob("*.json")):
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for h in d.get("hosp") or []:
            u = h[4] if len(h) > 4 else None
            if not isinstance(u, str) or not re.match(r"^https?://[^\s\"'<>]+$", u):
                continue
            rec = out.setdefault(u, {"url": u, "cls": classify(u), "items": set(), "refs": 0})
            rec["items"].add(fp.stem)
            rec["refs"] += 1
    return {u: {**r, "items": sorted(r["items"])} for u, r in out.items()}


def collect_site_refs() -> list[dict]:
    """사이트 HTML 본문의 외부 참고 링크(내부·추적·광고 도메인 제외)."""
    seen: dict[str, dict] = {}
    for fp in sorted(SITE.rglob("*.html")):
        text = fp.read_text(encoding="utf-8")
        for href in re.findall(r'href="(https?://[^"]+)"', text):
            host = (urlparse(href).hostname or "").lower()
            if host.endswith("nonpaycheck.com") or any(s in host for s in SITE_REF_SKIP):
                continue
            u = href.split("#")[0]
            rec = seen.setdefault(u, {"url": u, "cls": "site_ref", "items": set(), "refs": 0})
            rec["items"].add(fp.relative_to(SITE).as_posix())
            rec["refs"] += 1
    return [{**r, "items": sorted(r["items"])} for r in seen.values()]


def pick_sample(recs: list[dict], limit: int) -> list[dict]:
    """stratified — 희소한 분류(hira_info·site_ref)를 먼저 넣고, 나머지는 균등 간격으로 고른다."""
    if limit <= 0 or limit >= len(recs):
        return recs
    by_cls: dict[str, list[dict]] = {}
    for r in recs:
        by_cls.setdefault(r["cls"], []).append(r)
    picked: list[dict] = []
    take: dict[str, int] = {}
    small = [c for c in ("site_ref", "hira_info") if c in by_cls]
    big = [c for c in by_cls if c not in small]
    # 희소한 분류도 최대 1/3 까지만 먼저 담고, 나머지 한도는 병원 URL 분류에 나눠 준다.
    small_cap = limit // 3 if big else limit
    small_want = sum(len(by_cls[c]) for c in small) or 1
    for c in small:
        take[c] = min(len(by_cls[c]), max(1, round(small_cap * len(by_cls[c]) / small_want))) if small_cap > 0 else 0
    rest = max(0, limit - sum(take.values()))
    total_big = sum(len(by_cls[c]) for c in big) or 1
    for c in big:
        take[c] = max(1, round(rest * len(by_cls[c]) / total_big)) if rest > 0 else 0
    for c in by_cls:
        arr = by_cls[c]
        n = min(len(arr), take.get(c, 0))
        if n >= len(arr) or n == 0:
            picked.extend(arr[:n])
            continue
        step = len(arr) / n
        picked.extend(arr[int(i * step)] for i in range(n))
    return picked[:limit]


def _once(url: str, method: str, timeout: float) -> tuple[int | None, str]:
    req = urllib.request.Request(url, method=method, headers={
        "User-Agent": UA, "Accept": "*/*", "Accept-Language": "ko-KR,ko;q=0.8"})
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as res:
            code = getattr(res, "status", None) or res.getcode() or 0
            return int(code), ""
    except urllib.error.HTTPError as e:
        return int(e.code), f"HTTP {e.code}"
    except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, OSError) as e:
        return None, f"{type(e).__name__}: {str(e)[:120]}"


def check(url: str, timeout: float) -> dict:
    code, err = _once(url, "HEAD", timeout)
    if code is None or code in (400, 403, 405, 501):
        code2, err2 = _once(url, "GET", timeout)
        if code2 is not None and (code is None or code2 < 400):
            code, err = code2, ""
        elif code is None:
            code, err = code2, err2 or err
    if code is None:
        verdict = "broken"
    elif 200 <= code < 400:
        verdict = "ok"
    elif code in BLOCK_STATUS:
        verdict = "blocked"
    else:
        verdict = "broken"
    return {"status": code, "verdict": verdict, "error": err}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="병원 홈페이지·외부 링크 유효성 점검 (무료)")
    ap.add_argument("--limit", type=int, default=120, help="요청할 고유 URL 최대 수 (기본 120)")
    ap.add_argument("--all", action="store_true", help="제한 없이 전체 URL 점검")
    ap.add_argument("--timeout", type=float, default=8.0, help="요청당 시간 제한(초)")
    ap.add_argument("--sleep", type=float, default=0.3, help="요청 사이 간격(초)")
    ap.add_argument("--class", dest="cls", action="append", default=None,
                    help="분류 제한(hosp_home·nonpay·hira_info·site_ref) — 여러 번 지정 가능")
    ap.add_argument("--no-site-refs", action="store_true", help="사이트 참고 링크는 건너뛴다")
    ap.add_argument("--out", default="", help="보고서 JSON 경로")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date().isoformat()
    hosp = collect_hosp_urls()
    refs = [] if args.no_site_refs else collect_site_refs()
    recs = list(hosp.values()) + refs
    if args.cls:
        recs = [r for r in recs if r["cls"] in set(args.cls)]
    # 분류별 전체 통계 (샘플 전)
    all_by_cls = Counter(r["cls"] for r in recs)
    recs.sort(key=lambda r: (r["cls"], r["url"]))
    sample = recs if args.all else pick_sample(recs, args.limit)

    results: list[dict] = []
    t0 = time.time()
    for i, r in enumerate(sample, 1):
        res = check(r["url"], args.timeout)
        results.append({"url": r["url"], "cls": r["cls"], "items": r["items"][:5],
                        "refs": r["refs"], **res})
        if not args.quiet and (i % 25 == 0 or i == len(sample)):
            print(f"  … {i}/{len(sample)} 확인 ({time.time() - t0:.0f}초)", flush=True)
        if args.sleep > 0 and i < len(sample):
            time.sleep(args.sleep)

    by_verdict = Counter(x["verdict"] for x in results)
    by_cls_verdict: dict[str, Counter] = {}
    for x in results:
        by_cls_verdict.setdefault(x["cls"], Counter())[x["verdict"]] += 1
    broken = [x for x in results if x["verdict"] == "broken"]
    report = {
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"),
        "scope": {
            "unique_hosp_urls": len(hosp), "site_refs": len(refs),
            "allowed_classes": args.cls or sorted(all_by_cls),
            "all_by_class": dict(all_by_cls),
            "checked": len(sample), "limit": None if args.all else args.limit,
            "timeout_s": args.timeout, "sleep_s": args.sleep,
        },
        "totals": {"verdict": dict(by_verdict), "by_class": {k: dict(v) for k, v in by_cls_verdict.items()}},
        "broken": broken[:200],
        "blocked_sample": [x for x in results if x["verdict"] == "blocked"][:50],
        "results": results,
    }
    out = Path(args.out) if args.out else (ROOT.parent / "work" / f"link-check-{today}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"링크 점검 — 고유 병원 URL {len(hosp):,}개 · 사이트 참고 링크 {len(refs):,}개 중 {len(sample):,}개 확인")
    print(f"  판정: " + " · ".join(f"{k} {v}" for k, v in sorted(by_verdict.items())))
    for cls in sorted(by_cls_verdict):
        c = by_cls_verdict[cls]
        print(f"  - {CLASS_LABEL.get(cls, cls)}({cls}): " + " · ".join(f"{k} {v}" for k, v in sorted(c.items())))
    if broken:
        print(f"  끊김 의심 {len(broken)}건 (첫 10건):")
        for x in broken[:10]:
            print(f"    · [{x['cls']}] {x['url'][:110]} — {x['error'] or x['status']}")
    print(f"  보고서 → {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
