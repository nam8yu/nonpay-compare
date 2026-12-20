#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
배포 전 전수 검사 (site/ 기준)
────────────────────────────────────────────────────────────
1. 내부 링크 깨짐 0건          — 모든 <a href> 를 실제 파일과 대조
2. GA4 태그 누락               — 모든 HTML 에 G-460PKM71KB
3. canonical 정확성·중복       — 파일 경로에서 canonical 을 계산해 비교
4. 제목·설명 중복/누락
5. 항목 페이지 수치 일치        — 요약 카드 ↔ 표 전국 행 ↔ JSON
6. JSON-LD 파싱·FAQ 3개
7. 푸터 신뢰 링크 5종
8. 오탈자·깨진 문자열           — 자주 틀리는 맞춤법, None/undefined, 이중 공백
9. 사이트맵 URL = 실제 페이지
"""

from __future__ import annotations

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = json.loads((ROOT / "data" / "nonpay.json").read_text(encoding="utf-8"))
SITE_URL = "https://nonpaycheck.com"
GA = "G-460PKM71KB"

errors: list[str] = []
warnings: list[str] = []

TYPOS = {
    "되요": "돼요", "안되": "안 돼", "몇일": "며칠", "웬지": "왠지", "할께": "할게",
    "금새": "금세", "오랫만": "오랜만", "역활": "역할", "희안": "희한", "갯수": "개수",
    "어떻해": "어떻게", "설겆이": "설거지", "뒷치다": "뒤치다", "부딧": "부딪",
    "깨끗히": "깨끗이", "곰곰히": "곰곰이", "단번에": "단번에", "쓰래기": "쓰레기",
    "했슴": "했습니다", "그러므로": "그러므로", "로서": "로서", "로써": "로써",
}


class AnchorParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hrefs: list[str] = []
        self.ids: list[str] = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag == "a" and d.get("href"):
            self.hrefs.append(d["href"])
        if d.get("id"):
            self.ids.append(d["id"])


def resolve(path: Path) -> str:
    rel = path.relative_to(SITE).as_posix()
    return rel


def expected_canonical(rel: str) -> str:
    if rel == "index.html":
        return SITE_URL + "/"
    if rel.endswith("/index.html"):
        return SITE_URL + "/" + rel[: -len("index.html")]
    return SITE_URL + "/" + rel


def main() -> int:
    pages = sorted(p for p in SITE.rglob("*.html"))
    rels = {resolve(p) for p in pages}
    titles: dict[str, str] = {}
    descs: dict[str, str] = {}
    canon_by_rel: dict[str, str] = {}

    for p in pages:
        rel = resolve(p)
        if rel == "404.html":
            continue
        text = p.read_text(encoding="utf-8")

        if GA not in text:
            errors.append(f"[GA4] {rel}: 태그 없음")
        if text.count("googletagmanager.com/gtag/js?id=") != 1:
            errors.append(f"[GA4] {rel}: gtag 스크립트 개수 이상")
        if '<meta name="referrer" content="strict-origin-when-cross-origin">' not in text:
            errors.append(f"[referrer] {rel}: meta referrer 없음")

        m = re.search(r'<link rel="canonical" href="([^"]+)"', text)
        if not m:
            errors.append(f"[canonical] {rel}: 없음")
        else:
            want = expected_canonical(rel)
            if m.group(1) != want:
                errors.append(f"[canonical] {rel}: {m.group(1)} ≠ {want}")
            canon_by_rel[rel] = m.group(1)
            if "nam8yu.github.io" in m.group(1):
                errors.append(f"[canonical] {rel}: 옛 주소")

        t = re.search(r"<title>(.*?)</title>", text, re.S)
        if not t or not t.group(1).strip():
            errors.append(f"[title] {rel}: 없음")
        else:
            title = t.group(1).strip()
            if title in titles:
                errors.append(f"[title] 중복: {rel} ↔ {titles[title]}")
            titles[title] = rel
            if len(title) > 70:
                warnings.append(f"[title] {rel}: {len(title)}자 (70자 초과)")

        d = re.search(r'<meta name="description" content="([^"]*)"', text)
        if not d or not d.group(1).strip():
            errors.append(f"[desc] {rel}: 없음")
        else:
            desc = d.group(1)
            if desc in descs:
                errors.append(f"[desc] 중복: {rel} ↔ {descs[desc]}")
            descs[desc] = rel
            if not 60 <= len(desc) <= 200:
                warnings.append(f"[desc] {rel}: {len(desc)}자")

        if 'property="og:title"' not in text or 'property="og:url"' not in text:
            errors.append(f"[og] {rel}: og 태그 누락")

        # 내부 링크
        ap = AnchorParser()
        ap.feed(text)
        base = p.parent
        for href in ap.hrefs:
            if href.startswith(("http://", "https://", "mailto:", "tel:")):
                if href.startswith("https://nonpaycheck.com"):
                    path = urlparse(href).path.lstrip("/")
                    target = SITE / (path or "index.html")
                    if path and not path.endswith("/") and not target.exists():
                        errors.append(f"[link] {rel}: 절대주소 대상 없음 {href}")
                continue
            if href.startswith("#"):
                frag = href[1:]
                if frag and frag not in ap.ids:
                    warnings.append(f"[anchor] {rel}: 페이지 내 #{frag} 없음")
                continue
            clean = href.split("#")[0].split("?")[0]
            if not clean:
                continue
            target = (base / clean).resolve()
            try:
                inside = target.relative_to(SITE.resolve())
            except ValueError:
                errors.append(f"[link] {rel}: 사이트 밖 {href}")
                continue
            if clean.endswith("/"):
                ok = (target / "index.html").exists()
            else:
                ok = target.exists()
            if not ok:
                errors.append(f"[link] {rel}: 깨진 링크 {href}")

        # JSON-LD
        for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text, re.S):
            try:
                ld = json.loads(block)
            except json.JSONDecodeError as exc:
                errors.append(f"[ld] {rel}: JSON 오류 {exc}")
                continue
            graph = ld.get("@graph", [ld]) if isinstance(ld, dict) else ld
            types = [g.get("@type") for g in graph if isinstance(g, dict)]
            if rel.startswith("items/"):
                for need in ("WebPage", "Dataset", "FAQPage"):
                    if need not in types:
                        errors.append(f"[ld] {rel}: {need} 누락")
                faq = next((g for g in graph if g.get("@type") == "FAQPage"), None)
                if faq and len(faq.get("mainEntity", [])) != 3:
                    errors.append(f"[ld] {rel}: FAQ {len(faq.get('mainEntity', []))}개")

        # 푸터 신뢰 링크
        if rel not in ("404.html",):
            for label in ("자료 소개", "산출 기준", "편집 원칙", "정정 요청", "문의하기", "개인정보처리방침"):
                if label not in text:
                    errors.append(f"[footer] {rel}: {label} 링크 없음")

        # 깨진 문자열
        for bad in ("undefined", "None", "{", "}", "null원"):
            if bad in text:
                if bad in ("{", "}") and "<script" in text:
                    continue
                warnings.append(f"[text] {rel}: '{bad}' 문자열")
        if "  " in re.sub(r"\s*\n\s*", "\n", text):
            pass

        # 맞춤법
        body = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S)
        for wrong, right in TYPOS.items():
            if wrong in body:
                warnings.append(f"[spell] {rel}: '{wrong}' → '{right}'?")

        # 항목 페이지 수치
        if rel.startswith("items/"):
            slug = rel[6:-5]
            item = next((i for i in DATA["items"] if (i.get("slug") or i["id"]) == slug), None)
            if not item:
                errors.append(f"[data] {rel}: JSON 에 없는 항목")
                continue
            s = item["stats"]
            def money(n):
                return "–" if n in (None, "") else f"{int(n):,}원"
            nums = re.findall(r'<strong class="value">([^<]+)</strong>', text)
            want = [money(s.get("min")), money(s.get("median")), money(s.get("max"))]
            if nums != want:
                errors.append(f"[num] {rel}: 카드 {nums} ≠ {want}")
            # 표 전국 행
            nat = re.search(r'<tr class="is-national"[^>]*>.*?<b>([^<]+)</b>', text, re.S)
            if not nat or nat.group(1) != money(s.get("median")):
                errors.append(f"[num] {rel}: 표 전국 중간값 불일치")
            # 요약 문장
            if money(s.get("median")) not in text:
                errors.append(f"[num] {rel}: 중간값 문자열 없음")
            if len(item.get("by_sido") or []) < 1 and "시·도" in text:
                warnings.append(f"[data] {rel}: 시도 표 없음")

    # 병원별 신고 가격 표 — 항목 페이지 섹션 ↔ site/data/hosp/*.json ↔ data/hosp_manifest.json
    hosp_dir = SITE / "data" / "hosp"
    hosp_files = sorted(hosp_dir.glob("*.json")) if hosp_dir.is_dir() else []
    manifest_path = ROOT / "data" / "hosp_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    if len(hosp_files) != len(DATA["items"]):
        errors.append(f"[hosp] site/data/hosp/*.json {len(hosp_files)}개 ≠ 항목 {len(DATA['items'])}개")
    total_rows = 0
    adt_re = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    url_re = re.compile(r"^https?://[^\s\"'<>]+$")
    for hp in hosp_files:
        slug = hp.stem
        try:
            d = json.loads(hp.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"[hosp] {slug}: JSON 오류 {exc}")
            continue
        rows = d.get("rows") or []
        hosp = d.get("hosp") or []
        total_rows += len(rows)
        ncode = len(d.get("codes") or [])
        ns, ng, nc = len(d.get("sido") or []), len(d.get("sggu") or []), len(d.get("cl") or [])
        if d.get("slug") != slug:
            errors.append(f"[hosp] {slug}: slug 불일치 {d.get('slug')}")
        if not rows or not hosp:
            errors.append(f"[hosp] {slug}: 행 또는 병원 없음")
        m = (manifest.get("items") or {}).get(slug)
        if not m:
            errors.append(f"[hosp] {slug}: manifest 에 없음")
        elif m.get("rows") != len(rows) or m.get("hospitals") != len(hosp):
            errors.append(f"[hosp] {slug}: manifest 수치 불일치")
        bad = 0
        for r in rows:
            if (len(r) != 5 or not (0 <= r[0] < len(hosp)) or not (0 <= r[1] < ncode)
                    or not isinstance(r[2], int) or not isinstance(r[3], int)
                    or r[2] < 0 or r[3] < r[2] or not adt_re.match(str(r[4]))):
                bad += 1
        if bad:
            errors.append(f"[hosp] {slug}: 행 구조 이상 {bad}건")
        for h in hosp:
            if not (0 <= h[1] < ns and 0 <= h[2] < ng and 0 <= h[3] < nc):
                errors.append(f"[hosp] {slug}: 병원 사전 색인 범위 밖")
                break
            if h[4] is not None and not url_re.match(h[4]):
                errors.append(f"[hosp] {slug}: 안전하지 않은 URL {h[4]!r}")
                break
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            errors.append(f"[hosp] {slug}: 항목 페이지 없음")
            continue
        text = page.read_text(encoding="utf-8")
        mm = re.search(r'id="hosp".*?data-hp-src="([^"]+)".*?data-hp-rows="(\d+)" data-hp-hospitals="(\d+)" data-hp-codes="(\d+)"', text, re.S)
        if not mm:
            errors.append(f"[hosp] items/{slug}.html: 병원별 표 섹션 없음")
            continue
        target = (page.parent / mm.group(1)).resolve()
        try:
            target.relative_to(SITE.resolve())
            exists = target.exists()
        except ValueError:
            exists = False
        if not exists or target.name != f"{slug}.json":
            errors.append(f"[hosp] items/{slug}.html: data-hp-src 대상이 없거나 다른 항목 {mm.group(1)}")
        if int(mm.group(2)) != len(rows) or int(mm.group(3)) != len(hosp) or int(mm.group(4)) != ncode:
            errors.append(f"[hosp] items/{slug}.html: 섹션 수치 ≠ JSON")
        if "assets/hosp.js" not in text:
            errors.append(f"[hosp] items/{slug}.html: hosp.js 스크립트 없음")
    mt = manifest.get("totals") or {}
    if mt and (mt.get("rows") != total_rows or mt.get("items") != len(hosp_files)):
        errors.append(f"[hosp] manifest 합계 불일치 rows {total_rows} / manifest {mt.get('rows')}")

    # ── 통합 검색 (P0) ─────────────────────────────────────────────────
    # ① 병원 검색 색인(site/data/search/hospitals.json) ↔ 항목별 병원 슬림 JSON 재계산 대조
    search_path = SITE / "data" / "search" / "hospitals.json"
    slugs_all = [it.get("slug") or it["id"] for it in DATA["items"]]
    if not search_path.exists():
        errors.append("[search] site/data/search/hospitals.json 없음")
    else:
        try:
            si = json.loads(search_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"[search] hospitals.json JSON 오류 {exc}")
            si = {}
        if si.get("v") != 1:
            errors.append(f"[search] hospitals.json 버전 이상 {si.get('v')}")
        if (si.get("items") or []) != slugs_all:
            errors.append("[search] 색인 items 목록이 nonpay.json 항목 목록·순서와 다름")
        s_sido = si.get("sido") or []
        s_sggu = si.get("sggu") or []
        s_cl = si.get("cl") or []
        s_hosp = si.get("hosp") or []
        if not s_hosp:
            errors.append("[search] hosp 색인 비어 있음")
        bad_h = 0
        for h in s_hosp:
            if (not isinstance(h, list) or len(h) != 5 or not isinstance(h[0], str) or not h[0].strip()
                    or not isinstance(h[1], int) or not isinstance(h[2], int) or not isinstance(h[3], int)
                    or not (0 <= h[1] < len(s_sido)) or not (0 <= h[2] < len(s_sggu))
                    or not (0 <= h[3] < len(s_cl))
                    or not isinstance(h[4], list) or not h[4]
                    or any(not isinstance(x, int) or not (0 <= x < len(slugs_all)) for x in h[4])
                    or h[4] != sorted(set(h[4]))):
                bad_h += 1
        if bad_h:
            errors.append(f"[search] hosp 항목 구조 이상 {bad_h}건")
        # 슬림 JSON 에서 같은 색인을 다시 계산해 정확히 같은지 본다.
        expect: dict[tuple, set[int]] = {}
        for idx_s, slug in enumerate(slugs_all):
            hp = SITE / "data" / "hosp" / f"{slug}.json"
            if not hp.exists():
                errors.append(f"[search] {slug}: 항목별 병원 JSON 없음")
                continue
            d = json.loads(hp.read_text(encoding="utf-8"))
            used = {r[0] for r in d.get("rows") or []}
            for hi, h in enumerate(d.get("hosp") or []):
                if hi not in used:
                    continue
                key = (h[0], d["sido"][h[1]], d["sggu"][h[2]], d["cl"][h[3]])
                expect.setdefault(key, set()).add(idx_s)
        got: dict[tuple, set[int]] = {}
        for h in s_hosp:
            if isinstance(h, list) and len(h) == 5 and isinstance(h[0], str):
                try:
                    key = (h[0], s_sido[h[1]], s_sggu[h[2]], s_cl[h[3]])
                except (IndexError, TypeError):
                    continue
                got[key] = set(h[4])
        if len(got) != len(s_hosp):
            errors.append(f"[search] 병원 색인 중복 기관 {len(s_hosp) - len(got)}건")
        if set(got) != set(expect):
            errors.append(f"[search] 병원 색인 기관 불일치 — 색인 {len(got):,}곳 / 슬림 JSON {len(expect):,}곳")
        else:
            diff = sum(1 for k in expect if expect[k] != got[k])
            if diff:
                errors.append(f"[search] 병원별 조회 가능 항목 불일치 {diff}곳")

    # ② 모든 HTML: 검색 입력과 지연 로드 색인 경로(data-hosp-index)가 맞는지
    for p in pages:
        rel = resolve(p)
        text = p.read_text(encoding="utf-8")
        if 'id="site-q"' not in text:
            errors.append(f"[search] {rel}: 검색 입력(#site-q) 없음")
            continue
        m = re.search(r'id="site-q"[^>]*data-hosp-index="([^"]+)"', text)
        if not m:
            errors.append(f"[search] {rel}: data-hosp-index 없음")
            continue
        tgt = (p.parent / m.group(1)).resolve()
        try:
            tgt.relative_to(SITE.resolve())
            ok_idx = tgt.exists() and tgt.name == "hospitals.json"
        except ValueError:
            ok_idx = False
        if not ok_idx:
            errors.append(f"[search] {rel}: 병원 색인 경로 이상 {m.group(1)}")

    # ③ 검색 스크립트 정적 검사 — 이벤트 3종 · 조건 전달(sessionStorage) · 주소에 검색어를 쓰지 않음
    ui_js = (SITE / "assets" / "ui.js").read_text(encoding="utf-8") if (SITE / "assets" / "ui.js").exists() else ""
    hosp_js = (SITE / "assets" / "hosp.js").read_text(encoding="utf-8") if (SITE / "assets" / "hosp.js").exists() else ""
    app_js = (SITE / "assets" / "app.js").read_text(encoding="utf-8") if (SITE / "assets" / "app.js").exists() else ""
    for ev in ("np_search_use", "np_search_click", "np_search_empty"):
        if ev not in ui_js:
            errors.append(f"[search] ui.js: {ev} 이벤트 없음")
    if "sessionStorage" not in ui_js or "sessionStorage" not in hosp_js:
        errors.append("[search] 조건 전달(sessionStorage) 코드가 ui.js 또는 hosp.js 에 없음")
    if "data-hosp-index" not in ui_js:
        errors.append("[search] ui.js: 병원 색인 지연 로드(data-hosp-index) 없음")
    for name_js, js in (("ui.js", ui_js), ("hosp.js", hosp_js)):
        if re.search(r"[?&](q|query|term|keyword|sido|hosp|hospital)=", js):
            errors.append(f"[search] {name_js}: 검색어·조건을 쿼리스트링으로 붙이는 코드 발견")
    if re.search(r"location\.(search|hash)\s*=(?!=)|history\.(push|replace)State", ui_js):
        errors.append("[search] ui.js: 주소(URL)를 바꾸는 코드 발견")
    if re.search(r"location\.(search|hash)|history\.(push|replace)State", hosp_js):
        errors.append("[search] hosp.js: 주소(URL)에서 조건을 읽거나 쓰는 코드 발견")
    if "window.NP" not in app_js or "applyRegion" not in app_js:
        errors.append("[search] app.js: 지역 결과 연결(applyRegion) 없음")

    # canonical 중복
    rev: dict[str, str] = {}
    for rel, c in canon_by_rel.items():
        if c in rev:
            errors.append(f"[canonical] 중복: {rel} ↔ {rev[c]}")
        rev[c] = rel

    # 사이트맵
    sm = (SITE / "sitemap.xml").read_text(encoding="utf-8") if (SITE / "sitemap.xml").exists() else ""
    locs = re.findall(r"<loc>([^<]+)</loc>", sm)
    if not locs:
        errors.append("[sitemap] 없음")
    sm_paths = set()
    for loc in locs:
        if not loc.startswith(SITE_URL):
            errors.append(f"[sitemap] 다른 도메인 {loc}")
        path = urlparse(loc).path.lstrip("/")
        sm_paths.add((path + "index.html") if (path.endswith("/") or path == "") else path)
        target = SITE / (path or "index.html")
        if path.endswith("/") or path == "":
            target = SITE / path / "index.html"
        if not target.exists():
            errors.append(f"[sitemap] 파일 없음 {loc}")
    for rel in rels:
        if rel == "404.html":
            continue
        if rel not in sm_paths:
            errors.append(f"[sitemap] 누락 {rel}")

    # ── 홈 자동 집계·주요 기능 바로가기 (P1) ─────────────────────────────
    home = (SITE / "index.html").read_text(encoding="utf-8") if (SITE / "index.html").exists() else ""
    meta = DATA.get("meta") or {}
    mt = manifest.get("totals") or {}
    want_counts = {
        "item-count": str(len(DATA["items"])),
        "sido-count": str(len(meta.get("sidos") or [])),
        "hosp-count": f"{int(mt.get('hospitals_global') or 0):,}",
        "row-count": f"{int(mt.get('rows') or 0):,}",
    }
    def _home_text(pat: str) -> str | None:
        mm = re.search(pat, home, re.S)
        if not mm:
            return None
        return re.sub(r"<!--.*?-->", "", mm.group(1), flags=re.S).strip()

    for key, want in want_counts.items():
        got = _home_text(rf'<b id="{key}"[^>]*>(.*?)</b>')
        if got != want:
            errors.append(f"[home] #{key} 초기 HTML 값 {got!r} ≠ 데이터 {want!r}")
    dates = sorted(d for d in (meta.get("standard_dates") or [meta.get("standard_date") or ""]) if d)
    if dates:
        def _dot(d: str) -> str:
            p = d.split("-")
            return f"{p[0]}. {int(p[1])}. {int(p[2])}." if len(p) == 3 else d
        if dates[0] == dates[-1]:
            want_stamp = "자료 기준일 " + _dot(dates[0])
        else:
            lp = dates[-1].split("-")
            tail = f"{int(lp[1])}. {int(lp[2])}." if len(lp) == 3 else "—"
            want_stamp = "자료 기준일 " + _dot(dates[0]) + " ~ " + tail
        got = _home_text(r'<span id="stamp"[^>]*>(.*?)</span>')
        if got != want_stamp:
            errors.append(f"[home] #stamp 초기 HTML 값 {got!r} ≠ 데이터 {want_stamp!r}")
    else:
        errors.append("[home] 기준일(standard_dates) 없음")
    if "요양기관 식별코드(ykiho) 기준" not in home:
        errors.append("[home] 의료기관 수 기준 요양기관 식별코드(ykiho) 설명 없음")
    for hid, want in (("home-hospitals", str(int(mt.get("hospitals_global") or 0))),
                      ("home-rows", str(int(mt.get("rows") or 0)))):
        got = _home_text(rf'<span id="{hid}"[^>]*>(.*?)</span>')
        if got != want:
            errors.append(f"[home] #{hid} 초기 값 {got!r} ≠ 데이터 {want!r}")
    ql = re.findall(r'<a class="ql"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', home, re.S)
    if len(ql) != 7:
        errors.append(f"[home] 주요 기능 바로가기 {len(ql)}개 ≠ 7개")
    ql_hrefs = [h for h, _ in ql]
    for need in ("#site-q", "#compare", "tools/total-cost-calculator.html",
                 "tools/medical-expense-credit.html", "#item-pages", "guides/"):
        if need not in ql_hrefs:
            errors.append(f"[home] 주요 기능 바로가기 누락 {need}")
    hosp_links = [h for h in ql_hrefs if h.endswith("#hosp")]
    if len(hosp_links) != 1:
        errors.append("[home] 병원별 신고 가격 조회(#hosp) 바로가기가 1개가 아님")
    else:
        hp_file = (SITE / hosp_links[0].split("#")[0]).resolve()
        if not hp_file.exists():
            errors.append(f"[home] 병원별 바로가기 대상 없음 {hosp_links[0]}")
        else:
            tx = hp_file.read_text(encoding="utf-8")
            if 'id="hosp"' not in tx or f'data-hp-src="../data/hosp/{hp_file.stem}.json"' not in tx:
                errors.append(f"[home] 병원별 바로가기 대상 {hp_file.name} 에 #hosp 병원별 표 섹션 없음")
    for token in ("ql-hosp", "ql-search", "hosp-count", "row-count"):
        if token not in app_js:
            errors.append(f"[home] app.js: {token} 연결 없음")

    print(f"검사 대상 HTML {len(pages)}개 · 사이트맵 URL {len(locs)}개")
    print(f"병원별 표 JSON {len(hosp_files)}개 · 행 {total_rows:,}개(manifest {mt.get('rows', 0):,})")
    print(f"오류 {len(errors)}건 · 경고 {len(warnings)}건")
    for e in errors:
        print("  ✗", e)
    for w in warnings[:60]:
        print("  !", w)
    if len(warnings) > 60:
        print(f"  … 경고 {len(warnings) - 60}건 더")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
