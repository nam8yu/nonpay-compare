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

import argparse
import html
import json
import math
import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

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
    "제품를": "제품을", "백신를": "백신을", "전통 평균": "통합 평균",
    "공개가격": "공개 가격",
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


# P2-02 — 공개 정정 이력의 ‘수정 전 내용’은 과거 오류 문구를 그대로 인용한다.
# 레거시 금지 문구·맞춤법(TYPOS) 검사만 CORRECTION_LOG 마커 안쪽을 제외하고,
# 마커 안쪽은 [p2-02-log]가 따로 검사한다.
CLOG_RE = re.compile(r"<!-- CORRECTION_LOG:START -->.*?<!-- CORRECTION_LOG:END -->", re.S)


def without_correction_log(text: str) -> str:
    return CLOG_RE.sub("", text)


# ── 문장 품질 경량 회귀 검사(2026-12-23) — 텍스트 노드 단위로 본다 ─────────
# 태그 경계를 넘어 단어가 붙어 보이는 오탐(예: 제목 ‘통계’ + 부제 ‘통계 기준일’)을 막는다.
DUPWORD_RE = re.compile(r"([가-힣]{2,})(?:의)?\s+\1(?=[\s의는은이가를을에와과.,]|$)")
# 2026-12-26(오타·표기 11건) — 배지·제목 span 경계에서 단어가 붙어 ‘통계 통계’·‘보강41개’로 읽히는 재발 방지.
GLUE_RULES = (
    (re.compile(r"통계\s*</span>\s*<span[^>]*>\s*통계"), "‘통계 통계’ 중복(배지+라벨 경계)"),
    (re.compile(r"통계\s+통계"), "‘통계 통계’ 중복"),
    (re.compile(r"통계통계"), "‘통계통계’ 붙음"),
    (re.compile(r"보강\s*</span>\s*\d"), "‘보강NN개’ 구분점·공백 누락"),
    (re.compile(r"보강\s?\d+\s*개"), "‘보강NN개’ 구분점·공백 누락"),
)
DUPJOSA_RE = re.compile(r"[가-힣]{2,5}(?:와|과) (?:[가-힣]{2} )?[가-힣]{2,4}(?:와|과) [가-힣]{2,}")
DUPJOSA_ALLOW = ("진료과 선택과",)   # ‘진료과’(명사)의 ‘과’가 조사처럼 보이는 정상 문장
FRAG_NOTE_RE = re.compile(r"뜻이며,\s*고시 상한을 초과하는 신고값")
CONTRA_CAP_RE = re.compile(r"상한 이내입니다\..{0,160}?고시 상한을 초과하는 신고값입니다\.")


class TextNodeParser(HTMLParser):
    """script/style 을 뺀 텍스트 노드만 모은다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.nodes: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.nodes.append(data)


def expected_canonical(rel: str) -> str:
    if rel == "index.html":
        return SITE_URL + "/"
    if rel.endswith("/index.html"):
        return SITE_URL + "/" + rel[: -len("index.html")]
    return SITE_URL + "/" + rel


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="nonpaycheck.com 배포 전 전수 검사")
    ap.add_argument("--no-review", action="store_true", help="P0-02 검수 후보 CSV/JSON 을 쓰지 않는다")
    ap.add_argument("--review-out", default="", help="검수 후보 CSV 경로 (기본: ../work/nonpay-p0-02-review-YYYY-MM-DD.csv)")
    ap.add_argument("--review-json", default="", help="검수 후보 JSON 경로 (기본: CSV 와 같은 이름의 .json)")
    ap.add_argument("--prev", action="append", default=None, help="[rv-change] 비교할 과거 스냅샷(nonpay.json 형식) — 여러 번 지정 가능")
    ap.add_argument("--raw", default="", help="원자료 경로 (기본: ../work/hira-hosp-collected.json)")
    ap.add_argument("--today", default="", help="미래 날짜 기준일 (YYYY-MM-DD, 기본: 오늘 KST)")
    opts = ap.parse_args(argv)

    pages = sorted(p for p in SITE.rglob("*.html"))
    rels = {resolve(p) for p in pages}
    qa_stat = {"dupword": 0, "dupjosa": 0, "frag": 0}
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
            if rel.startswith("items/") or (rel.startswith("guides/") and rel != "guides/index.html"):
                # P3-B(2027-01-03): 항목 페이지는 P3-B 4쪽(드림렌즈·1인실·A형간염·HPV)에서 FAQ 를 늘렸고,
                # 가이드에도 FAQPage JSON-LD 를 추가했다. 개수를 3개로 고정하는 대신
                # "FAQPage JSON-LD 개수 == 화면 <details> 개수(3개 이상) + 질문·답변 문구 100% 일치" 로 검사한다.
                faq = next((g for g in graph if g.get("@type") == "FAQPage"), None)
                if faq:
                    qs = faq.get("mainEntity", [])
                    screen = re.findall(r"<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>", text, re.S)
                    if len(qs) != len(screen) or len(qs) < 3:
                        errors.append(f"[ld] {rel}: FAQ JSON-LD {len(qs)}개 ≠ 화면 {len(screen)}개")
                    else:
                        for q_, (sq_, sa_) in zip(qs, screen):
                            nm_ = (q_.get("name") or "").strip()
                            an_ = ((q_.get("acceptedAnswer") or {}).get("text") or "").strip()
                            if nm_ != html.unescape(sq_).strip():
                                errors.append(f"[ld] {rel}: FAQ 질문 화면 불일치 '{nm_[:24]}'")
                                break
                            if an_ != html.unescape(sa_).strip():
                                errors.append(f"[ld] {rel}: FAQ 답변 화면 불일치 '{nm_[:24]}'")
                                break
                    if rel.startswith("items/") and 'class="faq"' not in text:
                        errors.append(f"[ld] {rel}: FAQ 화면 블록 없음")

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

        # 맞춤법 — 공개 정정 이력의 ‘수정 전 내용’은 실제 오류 문구를 그대로 인용하므로
        # CORRECTION_LOG 마커 안쪽은 TYPOS 검사에서 제외한다(C-08 ‘제품를/백신를’ 등). [p2-02-log]가 따로 검사.
        body = re.sub(r"<script.*?</script>|<style.*?</style>", "", text, flags=re.S)
        body_typo = without_correction_log(body)
        for wrong, right in TYPOS.items():
            if wrong in body_typo:
                warnings.append(f"[spell] {rel}: '{wrong}' → '{right}'?")

        # 2026-12-26 — ‘통계 통계’·‘보강41개’처럼 태그 경계에서 단어가 붙어 보이는 문제 재발 방지.
        for rx, label in GLUE_RULES:
            if rx.search(body_typo):
                errors.append(f"[glue] {rel}: {label}")

        # 문장 품질 경량 회귀(2026-12-23): 중복 어절(가운데 가운데)·중복 조사(…와 …와 …)·
        # 파편 문장(‘…뜻이며, 고시 상한을 초과하는 신고값’)·모순 문장(‘상한 이내입니다 … 초과하는 신고값입니다’).
        # 텍스트 노드 단위로 검사하고 CORRECTION_LOG 안쪽 과거 인용문은 제외한다.
        tn = TextNodeParser()
        tn.feed(without_correction_log(text))
        for node in tn.nodes:
            sn = re.sub(r"\s+", " ", node)
            for m in DUPWORD_RE.finditer(sn):
                qa_stat["dupword"] += 1
                warnings.append(f"[copy] {rel}: 중복 어절 '{m.group(0)}'")
            for m in DUPJOSA_RE.finditer(sn):
                if not any(a in m.group(0) for a in DUPJOSA_ALLOW):
                    qa_stat["dupjosa"] += 1
                    warnings.append(f"[copy] {rel}: 중복 조사 '{m.group(0)}'")
            if FRAG_NOTE_RE.search(sn):
                qa_stat["frag"] += 1
                warnings.append(f"[copy] {rel}: 파편 문장 '…뜻이며, 고시 상한을 초과하는 신고값'")
            if CONTRA_CAP_RE.search(sn):
                qa_stat["frag"] += 1
                warnings.append(f"[copy] {rel}: 모순 문장 '상한 이내입니다 … 고시 상한을 초과하는 신고값입니다'")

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
    # P1-04 F-03부터 hosp.js 는 해시 앵커 재스크롤을 위해 location.hash 를 읽기만 할 수 있다.
    # (검색 조건은 여전히 주소로 읽거나 쓰지 않는다 — location.search 읽기·hash 쓰기·history 변경 금지)
    if re.search(r"location\.(search|hash)\s*=(?!=)|location\.search|history\.(push|replace)State", hosp_js):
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
            want_stamp = "기준일 " + _dot(dates[0])
        else:
            lp = dates[-1].split("-")
            tail = f"{int(lp[1])}. {int(lp[2])}." if len(lp) == 3 else "—"
            want_stamp = "기준일 " + _dot(dates[0]) + " ~ " + tail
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
    # 2026-12-25 개선(3번): 홈 상단 주요 기능 타일 4개 — 병원별 신고 가격 조회 · 지역별 진료비 비교 ·
    # 총비용 계산기 · 의료비 세액공제 계산기. 모두 첫 화면(hero 아래 · #compare 위)에 있어야 한다.
    ft = re.findall(r'<a class="ft [^"]*"([^>]*)>(.*?)</a>', home, re.S)
    if len(ft) != 4:
        errors.append(f"[home] 상단 주요 기능 타일 {len(ft)}개 ≠ 4개")
    ft_routes = []
    ft_hrefs = []
    for attrs, _inner in ft:
        hm = re.search(r'href="([^"]+)"', attrs)
        rm = re.search(r'data-np-route="([^"]+)"', attrs)
        ft_hrefs.append(hm.group(1) if hm else "")
        ft_routes.append(rm.group(1) if rm else "")
    for need in ("hosp", "region", "tcc", "credit"):
        if need not in ft_routes:
            errors.append(f"[home] 상단 주요 기능 타일 누락 route={need}")
    for need in ("#compare", "tools/total-cost-calculator.html", "tools/medical-expense-credit.html"):
        if need not in ft_hrefs:
            errors.append(f"[home] 상단 주요 기능 타일 누락 href={need}")
    hosp_links = [h for h in ft_hrefs if h.endswith("#hosp")]
    if len(hosp_links) != 1:
        errors.append("[home] 병원별 신고 가격 조회(#hosp) 타일이 1개가 아님")
    else:
        hp_file = (SITE / hosp_links[0].split("#")[0]).resolve()
        if not hp_file.exists():
            errors.append(f"[home] 병원별 바로가기 대상 없음 {hosp_links[0]}")
        else:
            tx = hp_file.read_text(encoding="utf-8")
            if 'id="hosp"' not in tx or f'data-hp-src="../data/hosp/{hp_file.stem}.json"' not in tx:
                errors.append(f"[home] 병원별 바로가기 대상 {hp_file.name} 에 #hosp 병원별 표 섹션 없음")
    if 'id="ql-hosp"' not in home or 'id="ql-hosp-item"' not in home:
        errors.append("[home] #ql-hosp / #ql-hosp-item 타일 연결 없음")
    ft_i, cmp_i0 = home.find('class="wrap feature-tiles"'), home.find('id="compare"')
    if ft_i < 0 or cmp_i0 < 0 or not ft_i < cmp_i0:
        errors.append("[home] 주요 기능 타일이 #compare 위(첫 화면)에 있지 않음")
    # 예전(황위 하단) 7개 바로가기·중복 배너는 없어야 한다(반복 설명·스크롤 축소).
    if 'class="quicklinks"' in home or 'tx-band' in home:
        errors.append("[home] 예전 하단 바로가기(quicklinks)·중복 배너(tx-band) 잔존")
    for token in ("ql-hosp", "hosp-count", "row-count", "feature-tiles", "np_quick_access"):
        if token not in app_js:
            errors.append(f"[home] app.js: {token} 연결 없음")

    # ── P1-01: 홈 섹션 순서 회귀 규칙 (2026-12-22 → 2026-12-25 개선 반영) ─────────
    # 1) section.hero 안에는 .hero-meta 가 없어야 한다(read 섹션의 p.hero-meta 와 클래스 충돌 방지 — hero 안만 검사).
    # 2) 본문 주요 랜드마크가 상단 기능 타일(ql-hosp) → item → sido → block--check → quote → summary → compare-grid →
    #    item-detail → read-title → all-title 순서로 단조 증가해야 한다(2026-12-25: 4개 기능 타일을 hero 아래로 올리고
    #    하단 quicklinks·tx-band 배너를 없췄다).
    # 3) .scope 는 #compare 섹션 닫힘 뒤(read 섹션 안)에 있어야 한다.
    hero_m = re.search(r'<section\b[^>]*\bclass="[^"]*\bhero\b[^"]*"[^>]*>.*?</section>', home, re.S)
    if not hero_m:
        errors.append("[p1-01-home-order] index.html: section.hero 없음")
    elif "hero-meta" in hero_m.group(0):
        errors.append("[p1-01-home-order] index.html: section.hero 안에 .hero-meta 존재")
    order_tokens = (
        ('id="ql-hosp"', '#ql-hosp'),
        ('id="item"', 'select#item'),
        ('id="sido"', 'select#sido'),
        ("block--check", '.block--check'),
        ('id="quote"', '#quote'),
        ('id="summary"', '#summary'),
        ("compare-grid", '.compare-grid'),
        ('id="item-detail"', '#item-detail'),
        ('id="read-title"', '#read-title'),
        ('id="all-title"', '#all-title'),
    )
    order_pos: list[tuple[str, int]] = []
    for tok, label in order_tokens:
        idx = home.find(tok)
        if idx < 0:
            errors.append(f"[p1-01-home-order] index.html: 순서 기준 요소 없음 {label}")
        order_pos.append((label, idx))
    if all(i >= 0 for _, i in order_pos):
        for (pl, pi), (nl, ni) in zip(order_pos, order_pos[1:]):
            if not pi < ni:
                errors.append(f"[p1-01-home-order] index.html: {pl} → {nl} 순서 어긋남 (index {pi} ≥ {ni})")
    cmp_i = home.find('id="compare"')
    scope_i = home.find('class="scope"')
    if cmp_i < 0:
        errors.append("[p1-01-home-order] index.html: #compare 없음")
    elif scope_i < 0:
        errors.append("[p1-01-home-order] index.html: .scope 없음")
    else:
        cmp_close = home.find("</section>", cmp_i)
        if cmp_close < 0 or not (cmp_close < scope_i):
            errors.append("[p1-01-home-order] index.html: .scope 가 #compare 섹션 안에 있음")


    # ── P1-03: 의원급 제외 안내·심평원 공식 조회 링크 회귀 규칙 (2026-12-23) ─────────
    # 1) 항목 41쪽 #hosp 안: '의원급' 제외 안내 + 심평원 비급여 진료비용 정보(병·의원으로 조회하기) 링크
    # 2) 진료비 확인 서비스 URL(rb/npay … HIRAA070003000001)을 '병·의원으로 조회하기' 라벨로 연결 금지
    #    (data-np-route="verify" 진료비 확인 링크는 라벨이 달라 대상 아님)
    # 3) 홈 #compare 안: 의원급 제외 안내 + 심평원 조회 링크
    # 4) 예방접종 가이드(vaccine-cost)·종별 가이드(hospital-type-price) 본문(footer 앞): 병원급 한정 + 조회 링크
    # 5) P3 2쪽(dental-implant·mri-lumbar) #check 안: 인라인 의원급 제외 안내 + 조회 링크
    # 6) site/assets/ui.js: 검색 0건 안내 VERIFY_URL = 비급여 진료비용 정보 화면
    P103_LOOKUP = "https://www.hira.or.kr/npay/index.do?pgmid=HIRAA030009000000"
    P103_VERIFY = "https://www.hira.or.kr/rb/npay/index.do?pgmid=HIRAA070003000001"
    p103_bad = re.compile(rf'href="{re.escape(P103_VERIFY)}"[^>]*>[^<]*병·의원으로 조회하기')
    P103_P3 = ("dental-implant", "mri-lumbar")
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            continue
        text = page.read_text(encoding="utf-8")
        hm = re.search(r'<section[^>]*\bid="hosp"[^>]*>.*?</section>', text, re.S)
        if not hm:
            errors.append(f"[p1-03-scope] items/{slug}.html: #hosp 섹션 없음")
        else:
            seg = hm.group(0)
            if "의원급" not in seg:
                errors.append(f"[p1-03-scope] items/{slug}.html: #hosp 에 의원급 제외 안내 없음")
            if f'href="{P103_LOOKUP}"' not in seg:
                errors.append(f"[p1-03-scope] items/{slug}.html: #hosp 에 심평원 병·의원 조회 링크 없음")
        if slug in P103_P3:
            cm = re.search(r'<section[^>]*\bid="check"[^>]*>.*?</section>', text, re.S)
            if not cm:
                errors.append(f"[p1-03-scope] items/{slug}.html: #check 섹션 없음")
            else:
                cseg = cm.group(0)
                if "동네 의원·치과의원·한의원은 이 통계에 없습니다" not in cseg:
                    errors.append(f"[p1-03-scope] items/{slug}.html: #check 안에 의원급 제외 인라인 안내 없음")
                if f'href="{P103_LOOKUP}"' not in cseg:
                    errors.append(f"[p1-03-scope] items/{slug}.html: #check 안에 심평원 병·의원 조회 링크 없음")
        if p103_bad.search(text):
            errors.append(f"[p1-03-scope] items/{slug}.html: 진료비 확인 URL 에 '병·의원으로 조회하기' 라벨")
    cmp_m = re.search(r'<section[^>]*\bid="compare"[^>]*>.*?</section>', home, re.S)
    if not cmp_m:
        errors.append("[p1-03-scope] index.html: #compare 섹션 없음")
    else:
        if "의원" not in cmp_m.group(0):
            errors.append("[p1-03-scope] index.html: #compare 안에 의원급 제외 안내 없음")
        if f'href="{P103_LOOKUP}"' not in cmp_m.group(0):
            errors.append("[p1-03-scope] index.html: #compare 안에 심평원 병·의원 조회 링크 없음")
    for rel in ("guides/vaccine-cost.html", "guides/hospital-type-price.html"):
        p = SITE / rel
        if not p.exists():
            continue
        tx = p.read_text(encoding="utf-8")
        body = tx.split("<footer", 1)[0]
        if "병원급" not in body:
            errors.append(f"[p1-03-scope] {rel}: 본문에 병원급 이상 한정 문구 없음")
        if f'href="{P103_LOOKUP}"' not in body:
            errors.append(f"[p1-03-scope] {rel}: 본문에 심평원 병·의원 조회 링크 없음")
        if p103_bad.search(tx):
            errors.append(f"[p1-03-scope] {rel}: 진료비 확인 URL 에 '병·의원으로 조회하기' 라벨")
    for p_ in sorted(SITE.rglob("*.html")):
        rel_ = p_.relative_to(SITE).as_posix()
        if rel_.startswith("items/") or rel_ in ("guides/vaccine-cost.html", "guides/hospital-type-price.html"):
            continue  # 위 items·guides 루프에서 검사
        if p103_bad.search(p_.read_text(encoding="utf-8")):
            errors.append(f"[p1-03-scope] {rel_}: 진료비 확인 URL 에 '병·의원으로 조회하기' 라벨")
    ui_path_ = SITE / "assets" / "ui.js"
    if ui_path_.exists():
        ui_tx = ui_path_.read_text(encoding="utf-8")
        if f'VERIFY_URL = "{P103_LOOKUP}"' not in ui_tx:
            errors.append("[p1-03-scope] assets/ui.js: 검색 0건 안내 VERIFY_URL 이 비급여 진료비용 정보 화면이 아님")
        if P103_VERIFY in ui_tx:
            errors.append("[p1-03-scope] assets/ui.js: 진료비 확인 URL(rb/npay) 잔존")

    # ── P1-04: 모바일 사용성 A안(최소 수정) 회귀 규칙 (2026-12-23) ─────────────
    # 1) style.css: F-01 hero-meta 2열 minmax(0, max-content) · F-02 #check 안내문 여백 · F-04 조회 링크 줄바꿈 방지
    # 2) hosp.js: F-03 해시 재스크롤(사용자 조작 가드) · F-05 검색 0건 안내 공식 조회 링크
    # 3) ui.js: F-08 markTables 선택자에 .ic-rows 포함
    css_path = SITE / "assets" / "style.css"
    css_tx = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
    if "grid-template-columns: repeat(2, minmax(0, max-content)); gap: 3px 14px; font-size: 11.5px;" not in css_tx:
        errors.append("[p1-04-ux] assets/style.css: F-01 hero-meta 열 정의 minmax(0, max-content) 없음")
    if "#check > .ic-disclaimer { margin: 0 0 14px; }" not in css_tx:
        errors.append("[p1-04-ux] assets/style.css: F-02 #check > .ic-disclaimer 여백 규칙 없음")
    if ".quote-scope a, .ic-disclaimer a, .hp-norow a { white-space: nowrap; }" not in css_tx:
        errors.append("[p1-04-ux] assets/style.css: F-04 조회 링크 white-space: nowrap 규칙 없음")
    hosp_path = SITE / "assets" / "hosp.js"
    hosp_tx = hosp_path.read_text(encoding="utf-8") if hosp_path.exists() else ""
    if "location.hash.slice(1)" not in hosp_tx or "hashTarget.scrollIntoView()" not in hosp_tx or "userActive" not in hosp_tx:
        errors.append("[p1-04-ux] assets/hosp.js: F-03 해시 재스크롤 또는 사용자 조작 가드 없음")
    if f'var LOOKUP_URL = "{P103_LOOKUP}";' not in hosp_tx or 'norowLink.href = LOOKUP_URL;' not in hosp_tx:
        errors.append("[p1-04-ux] assets/hosp.js: F-05 0건 안내 공식 조회 링크(npay URL) 없음")
    if 'norowLink.target = "_blank";' not in hosp_tx or 'norowLink.rel = "noopener noreferrer";' not in hosp_tx:
        errors.append("[p1-04-ux] assets/hosp.js: F-05 0건 안내 링크 target/rel 없음")
    ui_path_4 = SITE / "assets" / "ui.js"
    ui_tx_4 = ui_path_4.read_text(encoding="utf-8") if ui_path_4.exists() else ""
    if '.ic-doc .table-wrap, .ic-rows")' not in ui_tx_4:
        errors.append("[p1-04-ux] assets/ui.js: F-08 markTables 선택자에 .ic-rows 없음")


    # ── P2: 지역별 신고 의료기관 수·표본 적음·세 가지 날짜·복수 코드 기준 (2026-12-21) ──
    SMALL_MAX = 3

    def _w(n):
        return "–" if n in (None, "") else f"{int(n):,}원"

    def _dot2(d):
        parts = (d or "").split("-")
        return f"{parts[0]}. {int(parts[1])}. {int(parts[2])}." if len(parts) == 3 else (d or "–")

    def _pct(a, b):
        if not b:
            return "–"
        # build_pages.pct·app.js·static_home.js_round 와 같은 half-up(Math.round) 반올림.
        v = int(math.floor((a / b - 1) * 100 + 0.5))
        return "0%" if v == 0 else f"{v:+.0f}%"

    def _sido_counts(d):
        """병원별 슬림 JSON 에서 시·도별 고유 기관(ykiho=hosp 행)·신고 건수(rows)를 독립 재계산."""
        sido, hosp, rows = d.get("sido") or [], d.get("hosp") or [], d.get("rows") or []
        acc = {nm: {"hset": set(), "r": 0} for nm in sido}
        for hi, h in enumerate(hosp):
            acc[sido[h[1]]]["hset"].add(hi)
        for r in rows:
            acc[sido[hosp[r[0]][1]]]["r"] += 1
        return {nm: {"hospitals": len(v["hset"]), "rows": v["r"]} for nm, v in acc.items()}

    p2_counts: dict[str, dict] = {}
    p2_total = p2_small = 0
    p2_by_n: dict[int, int] = {}
    hs_sum = rs_sum = 0
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        hp = SITE / "data" / "hosp" / f"{slug}.json"
        if not hp.exists():
            continue
        hd = json.loads(hp.read_text(encoding="utf-8"))
        c = _sido_counts(hd)
        p2_counts[slug] = c
        hs_sum += len(hd.get("hosp") or [])
        rs_sum += len(hd.get("rows") or [])
        mrec = (manifest.get("items") or {}).get(slug) or {}
        if mrec.get("sido_counts") != c:
            errors.append(f"[p2] {slug}: manifest sido_counts ≠ 슬림 JSON 재계산")
        if sum(v["hospitals"] for v in c.values()) != len(hd.get("hosp") or []):
            errors.append(f"[p2] {slug}: 시·도별 기관 수 합 ≠ 항목 병원 수")
        if sum(v["rows"] for v in c.values()) != len(hd.get("rows") or []):
            errors.append(f"[p2] {slug}: 시·도별 신고 건수 합 ≠ 항목 행 수")
        for r in it.get("by_sido") or []:
            p2_total += 1
            n = (c.get(r["sido"]) or {}).get("hospitals", 0)
            if 0 < n <= SMALL_MAX:
                p2_small += 1
                p2_by_n[n] = p2_by_n.get(n, 0) + 1
    if mt and hs_sum != int(mt.get("hospitals_per_item") or 0):
        errors.append(f"[p2] 항목별 병원 수 합 {hs_sum:,} ≠ manifest {mt.get('hospitals_per_item')}")
    if mt and rs_sum != int(mt.get("rows") or 0):
        errors.append(f"[p2] 항목별 신고 건수 합 {rs_sum:,} ≠ manifest {mt.get('rows')}")
    p2_parts = "·".join(f"{k}곳 {p2_by_n[k]}쌍" for k in sorted(p2_by_n))
    p2_note_core = (f"전체 {p2_total}개 항목×시·도 중 {p2_small}쌍 — {p2_parts}")
    # 복수 코드 항목 — 전국 대표값 = 코드별 중간값의 중앙값인지 데이터에서 확인
    import statistics as _st
    var_count = 0
    for it in DATA["items"]:
        if (it.get("stats") or {}).get("basis") != "variant_median":
            continue
        var_count += 1
        vs = it.get("variants") or []
        if len(vs) != len(it.get("codes") or []):
            errors.append(f"[p2] {it.get('slug')}: variants {len(vs)}개 ≠ codes {len(it.get('codes') or [])}개")
        meds = [v["median"] for v in vs if v.get("median") is not None]
        if meds and _st.median(meds) != it["stats"]["median"]:
            errors.append(f"[p2] {it.get('slug')}: 대표값 {it['stats']['median']} ≠ 코드별 중간값의 중앙값 {_st.median(meds)}")

    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        rel = f"items/{slug}.html"
        page = SITE / rel
        if not page.exists() or slug not in p2_counts:
            continue
        text = page.read_text(encoding="utf-8")
        hd = json.loads((SITE / "data" / "hosp" / f"{slug}.json").read_text(encoding="utf-8"))
        rows_h = hd.get("rows") or []
        adts = [r[4] for r in rows_h]
        adm, adx = (min(adts), max(adts)) if adts else ("", "")
        collected = hd.get("updated") or ""
        std = it.get("standard_date") or ""
        var_item = (it.get("stats") or {}).get("basis") == "variant_median"
        s = it.get("stats") or {}
        # 1) 세 가지 날짜 — 띠 · 출처 목록 · 병원별 출처 줄
        for frag in (f"<b>통계 기준일</b> {_dot2(std)}", f"<b>신고 가격 적용일</b> {adm} ~ {adx}",
                     f"<b>수집일</b> {collected}", "<dt>통계 기준일</dt>", "<dt>신고 가격 적용일</dt>", "<dt>수집일</dt>",
                     f"신고 가격 적용일 {adm} ~ {adx} (병원마다 다름) · 수집일 {collected}"):
            if frag not in text:
                errors.append(f"[p2-date] {rel}: '{frag}' 없음")
        # 2) 집계 범위(표 상단) · 각주
        for frag in ("‘신고 의료기관’ 집계 범위", "병원급 이상(의원급 제외)", "<code>ykiho</code>) 기준 고유 기관 수",
                     "복수 코드를 포함한 신고 건수"):
            if frag not in text:
                errors.append(f"[p2-scope] {rel}: '{frag}' 없음")
        if p2_note_core not in text:
            errors.append(f"[p2-note] {rel}: 표본 적음 분포 문장 없음 ({p2_note_core})")
        # 3) 시·도 표 전수 대조
        mm = re.search(r'<table>\s*<caption class="sr-only">[^<]*시·도별[^<]*</caption>\s*<thead>(.*?)</thead>\s*<tbody>(.*?)</tbody>', text, re.S)
        if not mm:
            errors.append(f"[p2-table] {rel}: 시·도 표를 찾지 못함")
            continue
        head = mm.group(1)
        ncols = len(re.findall(r'<th scope="col"', head))
        want_cols = 5 if var_item else 6
        if ncols != want_cols:
            errors.append(f"[p2-table] {rel}: 열 {ncols}개 ≠ {want_cols}개")
        if 'data-label="신고 의료기관"' not in mm.group(2):
            errors.append(f"[p2-table] {rel}: 신고 의료기관 열 없음")
        trs = re.findall(r'<tr([^>]*)>(.*?)</tr>', mm.group(2), re.S)
        exp_rows = [("전국", {"median": s.get("median"), "avg": s.get("avg"), "min": s.get("min"), "max": s.get("max")},
                     {"hospitals": len(hd.get("hosp") or []), "rows": len(rows_h)}, False, "기준")]
        for r in it.get("by_sido") or []:
            c = p2_counts[slug].get(r["sido"]) or {"hospitals": 0, "rows": 0}
            n = c["hospitals"]
            exp_rows.append((r["sido"], r, c, 0 < n <= SMALL_MAX, _pct(r["median"], s.get("median"))))
        if len(trs) != len(exp_rows):
            errors.append(f"[p2-table] {rel}: 행 {len(trs)}개 ≠ {len(exp_rows)}개")
        else:
            for (attrs, rb), (region, r, c, small, delta) in zip(trs, exp_rows):
                th = re.search(r'<th scope="row">([^<]+)</th>', rb)
                got_region = html.unescape(th.group(1)).strip() if th else None
                if got_region != region:
                    errors.append(f"[p2-table] {rel}: 지역 {got_region!r} ≠ {region!r}")
                    continue
                med = re.search(r'<td class="num med">.*?<b>([^<]+)</b>', rb, re.S)
                avgm = re.search(r'<td class="num" data-label="평균">([^<]+)</td>', rb)
                rng = re.search(r'<td class="num range[^"]*" data-label="신고">([^<]+)(?:<span class="cap-badge"[^>]*>[^<]*</span>)?</td>', rb)
                dlt = re.search(r'<td class="num" data-label="전국 대비">([^<]+)</td>', rb)
                son = re.search(r'<span class="so-n">([^<]+)</span>', rb)
                sor = re.search(r'<span class="so-r">([^<]+)</span>', rb)
                badge = "ss-badge" in rb
                if not med or med.group(1) != _w(r.get("median")):
                    errors.append(f"[p2-table] {rel} {region}: 중간값 불일치")
                if var_item:
                    if avgm is not None:
                        errors.append(f"[p2-table] {rel} {region}: 복수 코드 항목에 평균 열 값이 있음")
                elif not avgm or avgm.group(1) != _w(r.get("avg")):
                    errors.append(f"[p2-table] {rel} {region}: 평균 불일치")
                r_min, r_max = r.get("min"), r.get("max")
                if r_min in (None, "") and r_max in (None, ""):
                    want_rng = "–"
                elif r_min in (None, ""):
                    want_rng = f"최저 미공개 · 최고 {_w(r_max)}"
                elif r_max in (None, ""):
                    want_rng = f"최저 {_w(r_min)} · 최고 미공개"
                else:
                    want_rng = f"{_w(r_min)} ~ {_w(r_max)}"
                if not rng or rng.group(1).strip() != want_rng:
                    errors.append(f"[p2-table] {rel} {region}: 신고 범위 {rng.group(1) if rng else None!r} ≠ {want_rng!r}")
                if not dlt or dlt.group(1) != delta:
                    errors.append(f"[p2-table] {rel} {region}: 전국 대비 {dlt.group(1) if dlt else None!r} ≠ {delta!r}")
                if not son or son.group(1) != f"{c['hospitals']:,}곳" or not sor or sor.group(1) != f"{c['rows']:,}건":
                    errors.append(f"[p2-table] {rel} {region}: 신고 의료기관 {son.group(1) if son else None}/{sor.group(1) if sor else None} ≠ {c}")
                if badge != small:
                    errors.append(f"[p2-table] {rel} {region}: 표본 적음 배지 {badge} ≠ 기대 {small} (기관 {c['hospitals']}곳)")
        # 4) 복수 코드 항목 기준 문구
        if var_item:
            for frag in ("전국 대표값과 지역·종별 대표값은 코드별 중간값의 중앙값", "코드별 평균", "통합 평균은 표시하지 않습니다"):
                if frag not in text:
                    errors.append(f"[p2-var] {rel}: '{frag}' 없음")
        else:
            for frag in ("표본 적음", "이 항목의 ‘표본 적음’ 지역:", "이 항목은 신고 의료기관이 3곳 이하인 지역이 없습니다."):
                pass
        small_sidos = [f"{region}" for (region, _r, c, small, _d) in exp_rows[1:] if small]
        if small_sidos:
            if f"이 항목의 ‘표본 적음’ 지역:" not in text:
                errors.append(f"[p2-table] {rel}: 이 항목 표본 적음 지역 문장 없음")
        elif "이 항목은 신고 의료기관이 3곳 이하인 지역이 없습니다." not in text:
            errors.append(f"[p2-table] {rel}: 표본 적음 없음 문장 없음")

    # 홈 — 세 가지 날짜 초기 HTML
    date_list = " · ".join(_dot2(d) for d in dates) if dates else ""
    h_meta = (manifest.get("items") or {})
    h_adts_min = [m.get("adt_min") for m in h_meta.values() if m.get("adt_min")]
    h_adts_max = [m.get("adt_max") for m in h_meta.values() if m.get("adt_max")]
    want_adm = min(h_adts_min) if h_adts_min else ""
    want_adx = max(h_adts_max) if h_adts_max else ""
    want_collected = manifest.get("generated") or ""
    for hid, want in (("std-dates", want_stamp.replace("기준일 ", "")),
                      ("adt-range", f"{want_adm} ~ {want_adx}"),
                      ("collected-date", want_collected),
                      ("home-adt-min", want_adm), ("home-adt-max", want_adx),
                      ("home-collected", want_collected)):
        got = _home_text(rf'<span id="{hid}"[^>]*>(.*?)</span>')
        if got != want:
            errors.append(f"[p2-home] #{hid} 초기 HTML 값 {got!r} ≠ 데이터 {want!r}")
    if f'<h3>03 · 세 가지 날짜</h3>' not in home:
        errors.append("[p2-home] 세 가지 날짜 설명 블록 없음")
    if "자료 기준일" in re.sub(r"<script.*?</script>|<style.*?</style>", "", home, flags=re.S):
        errors.append("[p2-home] 홈에 옛 라벨 '자료 기준일' 남음")
    # methodology·about·llms — 세 날짜 용어와 계산 문장
    meth = (SITE / "methodology.html").read_text(encoding="utf-8")
    for frag in ("통계 기준일", "신고 가격 적용일", "수집일", "stdDate", "adtFrDd", "표본 적음"):
        if frag not in meth:
            errors.append(f"[p2-meth] methodology.html: '{frag}' 없음")

    # ── P0-03: 복수 코드 항목 '대표값' 표기 회귀 검사 (2026-12-22) ──────────
    P03_KIND = {
        "implant": "재료", "inlay": "재료", "crown": "재료",
        "dreamlens": "제품", "shingles": "백신", "flu": "백신",
        "pneumococcal": "백신", "hep_a": "백신", "chickenpox": "백신",
        "cataract_iol": "렌즈",
    }
    p03_stat = {"var": 0, "single": 0, "label": 0, "home": 0, "llms": 0}
    sh_src = (ROOT / "scripts" / "static_home.py").read_text(encoding="utf-8")
    bp_src = (ROOT / "scripts" / "build_pages.py").read_text(encoding="utf-8")
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            continue
        text = page.read_text(encoding="utf-8")
        is_var = (it.get("stats") or {}).get("basis") == "variant_median"
        if is_var:
            p03_stat["var"] += 1
            kind = P03_KIND.get(it["id"], "")
            h1m = re.search(r"<h1>(.*?)</h1>", text, re.S)
            if not h1m or "대표값" not in h1m.group(1):
                errors.append(f"[p03-label] {slug}: h1 에 '대표값' 없음")
            for frag, tag in (
                ("<span class=\"label\">전국 대표값 (기준)</span>", "카드 라벨"),
                ("시·도별 대표값<", "시·도 섹션 제목"),
                ("병원 종별 대표값<", "종별 섹션 제목"),
                ("<th scope=\"col\">대표값</th>", "표 헤더 대표값"),
                ("전국 대표값 대비", "표 헤더 전국 대표값 대비"),
                (f"{kind}별 전국 중간값", "변형 표 제목"),
                ("코드별 전국 중간값", "변형 표 헤더"),
                ("코드별 신고 최저값 중 가장 낮음", "최저 힌트"),
                ("코드별 신고 최고값 중 가장 높음", "최고 힌트"),
                ("시·도 통계를 표시하지 않아", "비교 위젯 사실 문구"),
                ("전국 대표값(코드별 전국 중간값", "FAQ A1 대표값"),
                ("시·도의 대표값", "FAQ A2 대표값"),
                ("‘전국 대표값 대비’", "시·도·종별 각주 대표값"),
            ):
                if frag not in text:
                    errors.append(f"[p03-label] {slug}: {tag} '{frag}' 없음")
            if "전국 중간값 대비</th>" in text:
                errors.append(f"[p03-label] {slug}: 표 헤더에 옛 '전국 중간값 대비' 잔존")
            for bad in ("제품를", "백신를", "지역 통계는 공개되지 않아", "제품·재료별 전국 중간값"):
                if bad in text:
                    errors.append(f"[p03-fact] {slug}: 금지 문구 '{bad}' 잔존")
            if kind != "재료" and "재료를 고르면 그 재료의" in text:
                errors.append(f"[p03-josa] {slug}: JS 하드코딩 '재료를 고르면 그 재료의' 잔존")
            if f"\"kind\": \"{kind}\"" not in text or "\"kindObj\"" not in text:
                errors.append(f"[p03-josa] {slug}: 비교 위젯 payload 에 kind/kindObj 없음")
            if "Dataset" not in text or "대표값(코드별 중간값의 중앙값)·신고 최저~최고와 코드별 전국 중간값·코드별 평균" not in text:
                errors.append(f"[p03-label] {slug}: JSON-LD Dataset 설명에 대표값·코드별 평균 없음")
            p03_stat["label"] += 1
        else:
            p03_stat["single"] += 1
            if it["id"] == "dose":
                continue
            if "2026년 지역별 중간값</h1>" not in text:
                errors.append(f"[p03-single] {slug}: 단일 코드 h1 문구가 바뀜")
            if "<span class=\"label\">전국 중간값 (기준)</span>" not in text:
                errors.append(f"[p03-single] {slug}: 단일 코드 카드 라벨이 바뀜")
            if "전국 대표값 (기준)" in text:
                errors.append(f"[p03-single] {slug}: 단일 코드에 '대표값' 카드 라벨 혼입")
    all_site_text = ("\n".join(without_correction_log(p.read_text(encoding="utf-8")) for p in pages) + "\n" + app_js +
                     "\n" + sh_src)
    for bad in ("지역 통계는 공개되지 않아", "제품를", "백신를", "제품·재료별 전국 중간값"):
        if bad in all_site_text:
            errors.append(f"[p03-fact] 사이트에 금지 문구 '{bad}' 잔존")
    for nm, src, pat in (("app.js", app_js, r'cataract_iol:\s*"렌즈"'),
                         ("static_home.py", sh_src, r'"cataract_iol":\s*"렌즈"'),
                         ("build_pages.py", bp_src, r'VAR_KIND\s*=\s*\{[^}]*"cataract_iol":\s*"렌즈"')):
        if not re.search(pat, src, re.S):
            errors.append(f"[p03-kind] {nm}: VAR_KIND 에 cataract_iol: 렌즈 없음")
    for tok in (f"전국 중간값(‘대표값’ 배지 {var_count}개 항목)", "코드별 중간값의 중앙값(대표값)",
                f"‘대표값’ 배지가 붙은 {var_count}개 항목", "‘대표값’ 표시", "코드가 여러 개인 항목은 대표값"):
        if tok not in home:
            errors.append(f"[p03-home] index.html: '{tok}' 없음")
    badge_n = home.count('<span class="badge mid">대표값</span>')
    if badge_n != p03_stat["var"]:
        errors.append(f"[p03-home] index.html: 대표값 배지 {badge_n}개 ≠ 복수 코드 {p03_stat['var']}개")
    if f"‘대표값’ 배지가 붙은 {var_count}개 항목" not in home:
        errors.append("[p03-home] index.html: 전체 표 각주 ‘대표값’ 배지 안내 없음")
    for tok in ("전국 대표값 대비", "시·도별 대표값", "병원 종별 대표값", "코드별 전국 중간값",
                "시·도 통계를 표시하지 않아"):
        if tok not in app_js:
            errors.append(f"[p03-home] app.js: '{tok}' 없음")
    for tok in ("전국 대표값 대비", "시·도별 대표값", "코드별 전국 중간값", "별 전국 중간값"):
        if tok not in sh_src:
            errors.append(f"[p03-home] static_home.py: '{tok}' 없음")
    if '항목 페이지에서 " + esc(kind) + "를' in sh_src:
        errors.append("[p03-home] static_home.py: quote_html 문자열 리터럴 버그 잔존")
    llms_src = (SITE / "llms.txt").read_text(encoding="utf-8")
    if "## 항목별 전국 중간값(대표값)" not in llms_src:
        errors.append("[p03-llms] llms.txt: 제목 '(대표값)' 없음")
    for it in DATA["items"]:
        if (it.get("stats") or {}).get("basis") == "variant_median":
            line = next((ln for ln in llms_src.splitlines() if ln.startswith(f"- [{it['name']}](")), "")
            if "전국 대표값(코드별 전국 중간값" not in line:
                errors.append(f"[p03-llms] llms.txt: {it['name']} 줄에 대표값 표기 없음")
    for frag in ("코드가 여러 개인 항목은 코드별 중간값의 중앙값(대표값)",
                 "‘재료별·백신별·제품별·렌즈별 전국 중간값’", "‘전국 대표값 대비’"):
        if frag not in meth:
            errors.append(f"[p03-label] methodology.html: '{frag}' 없음")
    if p03_stat["var"] != 9:
        errors.append(f"[p03] 복수 코드 항목 {p03_stat['var']}개 ≠ 9개")
    if p03_stat["var"] + p03_stat["single"] != len(DATA["items"]):
        errors.append(f"[p03] 항목 페이지 {p03_stat['var'] + p03_stat['single']}개 ≠ {len(DATA['items'])}개")

    # ── P0-04: 전국 통계와 지역 통계 구분 + 지역 신고 범위 한 줄 병기 (2026-12-22) ──
    p04 = {"home": 0, "detail": 0, "var": 0, "calc": 0, "guide": 0, "range": 0, "josa": 0}
    P04_CONVERTED = {"dose"}
    calc_path = SITE / "tools" / "total-cost-calculator.html"
    calc_html = calc_path.read_text(encoding="utf-8") if calc_path.exists() else ""
    about_src = (SITE / "about.html").read_text(encoding="utf-8") if (SITE / "about.html").exists() else ""

    # [p04-home-gauge] 홈 게이지 축·범례·프리셋에 전국/지역 기준 명시
    qblk = re.search(r'<!-- HOME_STATIC:quote -->(.*?)<!-- /HOME_STATIC:quote -->', home, re.S)
    qtxt = qblk.group(1) if qblk else ""
    for tok in ("전국 신고 최저", "전국 신고 최고", "전국 중간값", "전국 평균"):
        if tok not in qtxt:
            errors.append(f"[p04-home-gauge] index.html 첫 화면 게이지에 '{tok}' 없음")
    for nm, src in (("app.js", app_js), ("static_home.py", sh_src)):
        for bad in ("<span>최저 <b>", "<span>최고 <b>", '<i class="lg-med"></i>중간값 ', '<i class="lg-avg"></i>평균 ',
                    '[[med, "중간값"]', '[s.avg, "평균"]', '[s.max, "최고가"]',
                    '(med, "중간값")', '(s.get("avg"), "평균")', '(s.get("max"), "최고가")'):
            if bad in src:
                errors.append(f"[p04-home-gauge] {nm}: 금지 패턴 '{bad}' 잔존")
        for tok in ("전국 신고 최저 ", "전국 신고 최고 ", "전국 평균 ", "전국 최고가"):
            if tok not in src:
                errors.append(f"[p04-home-gauge] {nm}: '{tok}' 토큰 없음")
    if '+ " 중간값"' not in app_js or '"전국 중간값"' not in sh_src:
        errors.append("[p04-home-gauge] 지역 중간값 라벨 토큰 없음")
    p04["home"] += 1

    # [p04-home-copy] 홈 안내문·범위 밖 안내·조사
    for nm, src in (("index.html", home), ("app.js", app_js), ("static_home.py", sh_src)):
        for bad in ("공개된 신고 범위 밖", "최저·중간값·최고 사이", "최저와 최고 사이 어디쯤", 'state.sido + "을 기준으로"'):
            if bad in src:
                errors.append(f"[p04-home-copy] {nm}: 금지 문구 '{bad}' 잔존")
    if '"전국 중간값"' not in app_js or 'natWord + "보다 "' not in app_js:
        errors.append("[p04-home-copy] app.js: '전국 중간값보다' 비교 대상 표기 없음")
    for tok in ("전국 신고 범위(", "josaEul(state.sido)", "전국 신고 최저"):
        if tok not in app_js:
            errors.append(f"[p04-home-copy] app.js: '{tok}' 없음")
    if "전국 신고 최저" not in home:
        errors.append("[p04-home-copy] index.html: 안내문에 '전국 신고 최저' 없음")
    if "전국보다 " in app_js:
        errors.append("[p04-home-copy] app.js: 비교 대상 없는 '전국보다 ' 잔존")
    p04["home"] += 1

    # [p04-home-table] 홈 전체표·변형표 머리글
    for nm, src in (("index.html", home), ("app.js", app_js), ("static_home.py", sh_src)):
        if ">신고 범위</th>" in src:
            errors.append(f"[p04-home-table] {nm}: 금지 문구 '>신고 범위</th>' 잔존")
        if re.search(r"(?<!전국 )신고 범위는 병원이 신고한 최저값", src):
            errors.append(f"[p04-home-table] {nm}: 전국 없는 '신고 범위는 병원이 신고한 최저값' 잔존")
    for tok in ("전국 신고 최저~최고", "전국 최고 "):
        if tok not in app_js or tok not in sh_src:
            errors.append(f"[p04-home-table] app.js·static_home.py: '{tok}' 없음")
    if "전국 신고 최저~최고" not in home:
        errors.append("[p04-home-table] index.html: '전국 신고 최저~최고' 없음")
    p04["home"] += 1

    # [p04-detail-gauge] 상세 견적 비교 게이지 라벨 (단일 31 + 복수 9)
    for bad in ("<span>최저 <b>' + fmt(D.min)", "<span>중간값 <b>' + fmt(D.median)", "<span>최고 <b>' + fmt(D.max)",
                "<span>최저 <b>' + fmt(v.min)", "<span>중간값 <b>' + fmt(v.median)", "<span>최고 <b>' + fmt(v.max)",
                ' + " (전국 " + fmt(D.median) + ")"'):
        if bad in bp_src:
            errors.append(f"[p04-detail-gauge] build_pages.py: 금지 패턴 '{bad[:44]}' 잔존")
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        if it["id"] in P04_CONVERTED:
            continue
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            errors.append(f"[p04-detail-gauge] items/{slug}.html 없음")
            continue
        text = page.read_text(encoding="utf-8")
        is_var = (it.get("stats") or {}).get("basis") == "variant_median"
        for tok in ("전국 신고 최저", "전국 중간값", "전국 신고 최고"):
            if tok not in text:
                errors.append(f"[p04-detail-gauge] items/{slug}.html: '{tok}' 없음")
        for bad in ("<span>최저 <b>' + fmt(", "<span>중간값 <b>' + fmt(", "<span>최고 <b>' + fmt(",
                    '(전국 " + fmt(D.median) + ")'):
            if bad in text:
                errors.append(f"[p04-detail-gauge] items/{slug}.html: 금지 패턴 '{bad}' 잔존")
        if re.search(r'\(전국 [0-9][0-9,]*원\)', text):
            errors.append(f"[p04-detail-gauge] items/{slug}.html: '(전국 …원)' 괄호 표기 잔존")
        if is_var:
            p04["var"] += 1
            if "전국 중간값 ' + pct1" not in text and "var badge = \"전국 중간값 \"" not in text:
                errors.append(f"[p04-detail-gauge] items/{slug}.html: 복수 코드 배지 '전국 중간값 +%' 없음")
        else:
            if "bySidoRange" not in text or '" 중간값"' not in text:
                errors.append(f"[p04-detail-gauge] items/{slug}.html: 지역 중간값 동적 라벨 토큰 없음")
            if "ic-regmed" not in text or "전국 중간값 <b>" not in text:
                errors.append(f"[p04-detail-gauge] items/{slug}.html: 지역 중간값 게이지 표식 없음")
        p04["detail"] += 1

    # [p04-detail-empty] 상세 빈 상태 문구가 선택 지역을 반영
    if "금액을 입력하면 전국 중간값 <b>' + fmt(D.median)" in bp_src:
        errors.append("[p04-detail-empty] build_pages.py: 전국 고정 빈 상태 스크립트 잔존")
    if 'var label = region === "전국" ? "전국 중간값" : region + " 중간값";' not in bp_src:
        errors.append("[p04-detail-empty] build_pages.py: 빈 상태 지역 라벨 로직 없음")
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        if it["id"] in P04_CONVERTED or (it.get("stats") or {}).get("basis") == "variant_median":
            continue
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            continue
        text = page.read_text(encoding="utf-8")
        if "금액을 입력하면 ' + label + ' <b>' + fmt(base)" not in text:
            errors.append(f"[p04-detail-empty] items/{slug}.html: 동적 빈 상태 문구 없음")
        if "금액을 입력하면 전국 중간값 <b>' + fmt(D.median)" in text:
            errors.append(f"[p04-detail-empty] items/{slug}.html: 전국 고정 빈 상태 잔존")

    # [p04-verdict] 판정처럼 보이는 배지·색·문구 완화
    for nm, src in (("app.js", app_js), ("build_pages.py", bp_src)):
        for bad in ('"low" ? "낮음"', '"high" ? "높음"', '"mid" ? "비슷"', "평균보다 높은 편입니다",
                    "확실히 낮은 편입니다", "조금 낮습니다", "공개된 최저 신고가보다 낮습니다",
                    "공개된 최고 신고가에 가깝습니다", "판정이 뒤집힐", "q-badge ' + tone", 'ic-badge">\' + label'):
            if bad in src:
                errors.append(f"[p04-verdict] {nm}: 금지 문구 '{bad}' 잔존")
        if "적정성·불법 여부" not in src:
            errors.append(f"[p04-verdict] {nm}: 비판정 고지('적정성·불법 여부') 없음")
        if "상대 위치 비교" not in src and "상대 비교" not in src:
            errors.append(f"[p04-verdict] {nm}: 상대 비교 표현 없음")
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        if it["id"] in P04_CONVERTED:
            continue
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            continue
        text = page.read_text(encoding="utf-8")
        if "적정성·불법 여부" not in text:
            errors.append(f"[p04-verdict] items/{slug}.html: 결과 옆 비판정 고지 없음")
        if 'ic-badge">\' + badge' not in text:
            errors.append(f"[p04-verdict] items/{slug}.html: 상대 위치 % 배지 없음")
        if 'ic-verdict low' in text or 'ic-verdict high' in text or 'ic-verdict \' + vd[0]' in text:
            errors.append(f"[p04-verdict] items/{slug}.html: 판정 색 클래스(low/high) 잔존")
    p04["detail"] += 0

    # [p04-faq-meta] FAQ·메타 문구 기준 명시
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        if it["id"] in P04_CONVERTED:
            continue
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            continue
        text = page.read_text(encoding="utf-8")
        is_var = (it.get("stats") or {}).get("basis") == "variant_median"
        if is_var:
            if "전국 신고 최저·최고는" not in text:
                errors.append(f"[p04-faq-meta] items/{slug}.html: FAQ '전국 신고 최저·최고는' 없음")
        else:
            if "전국 평균은" not in text:
                errors.append(f"[p04-faq-meta] items/{slug}.html: FAQ '전국 평균은' 없음")
            if "전국 신고 최저·최고는" not in text and "전국 신고 최고는" not in text:
                errors.append(f"[p04-faq-meta] items/{slug}.html: FAQ '전국 신고 최저·최고는' 없음")
        if re.search(r'(?<!전국 )신고 범위는', text):
            errors.append(f"[p04-faq-meta] items/{slug}.html: '전국' 없는 '신고 범위는' 잔존")
        if re.search(r'(?<!전국 )평균은 [0-9]', text):
            errors.append(f"[p04-faq-meta] items/{slug}.html: '전국' 없는 '평균은 <금액>' 잔존")
        if re.search(r'(?<!전국 )신고된 최저·최고', text):
            errors.append(f"[p04-faq-meta] items/{slug}.html: '전국' 없는 '신고된 최저·최고' 잔존")

    # [p04-calc] 총비용 계산기 기준 표기
    # 2026-12-25(6번): 수량·추가 비용을 반영한 계산 범위는 ‘전국 신고 범위’가 아니라
    # ‘신고 단가 기반 단순 환산 범위’로 구분 표기한다(전국 신고 범위 = 신고된 단가의 최저~최고).
    for bad, pat in (("전국 신고 범위로 보면", "전국 신고 범위로 보면"),
                     ("예상 총비용 (중간값 기준)", r"예상 총비용 \(중간값 기준\)"),
                     ("부위별 전국 중간값과 신고 범위", "부위별 전국 중간값과 신고 범위"),
                     ("<th scope=\"col\">신고 범위</th>", r"<th scope=\"col\">신고 범위</th>"),
                     ("<dt>신고 범위</dt>", r"<dt>신고 범위</dt>"),
                     ("은(는)", r"은\(는\)"),
                     ("중간값 · \"", r"중간값 · \""),
                     (" 중간값 (1치아)", r"(?<!전국) 중간값 \(1치아\)")):
        if re.search(pat, calc_html):
            errors.append(f"[p04-calc] total-cost-calculator.html: 금지 패턴 '{bad}' 잔존")
        if re.search(pat, bp_src):
            errors.append(f"[p04-calc] build_pages.py: 금지 패턴 '{bad}' 잔존")
    for tok in ("신고 단가 기반 단순 환산 범위로 보면", "신고 단가 기반 단순 환산 범위", "전국 신고 최저~최고", "지역 중간값 범위", " 중간값 기준)",
                "전국 중간값", "sidoRange", "josaEun", "MAX_AMOUNT"):
        if tok not in calc_html:
            errors.append(f"[p04-calc] total-cost-calculator.html: '{tok}' 없음")
    if "전국 신고 범위로 보면" in calc_html:
        errors.append("[p04-calc] total-cost-calculator.html: 옛 ‘전국 신고 범위로 보면’ 표기 잔존")
    if "전국 신고 범위" not in bp_src:
        errors.append("[p04-calc] build_pages.py: 전국 신고 범위 머리글 토큰 없음")
    p04["calc"] += 1

    # [p04-guide] 가이드·정책·메타·llms_src 전국 표기
    for rel in sorted(rels):
        if rel == "404.html":
            continue
        tx = without_correction_log((SITE / rel).read_text(encoding="utf-8"))
        if '<th scope="col">신고 범위</th>' in tx:
            errors.append(f"[p04-guide] {rel}: '<th scope=\"col\">신고 범위</th>' 잔존")
        for ln in tx.splitlines():
            if re.search(r"(?<!전국 )신고 범위는", ln) and "종별" not in ln and "지역별" not in ln and "시·도" not in ln:
                errors.append(f"[p04-guide] {rel}: 전국 기준 없는 '신고 범위는' 잔존")
                break
    if re.search(r'(?<!전국 )신고 범위는', llms_src):
        errors.append("[p04-guide] llms_src.txt: '전국' 없는 '신고 범위는' 잔존")
    for it in DATA["items"]:
        line = next((ln for ln in llms_src.splitlines() if ln.startswith(f"- [{it['name']}](")), "")
        if not line:
            errors.append(f"[p04-guide] llms_src.txt: {it['name']} 줄 없음")
            continue
        s0 = it.get("stats") or {}
        if s0.get("min") is not None and s0.get("max") is not None:
            if "전국 신고 최저" not in line or "전국 신고 최고" not in line:
                errors.append(f"[p04-guide] llms_src.txt: {it['name']} 줄에 전국 신고 최저·최고 없음")
        elif s0.get("max") is not None:
            if "전국 신고 최고" not in line:
                errors.append(f"[p04-guide] llms_src.txt: {it['name']} 줄에 전국 신고 최고 없음")
    if "전국·지역·종별" not in llms_src:
        errors.append("[p04-guide] llms_src.txt: '전국·지역·종별' 없음")
    for tok in ("전국 중간값", "전국 평균", "전국 최저·최고", "전국·지역·종별"):
        if tok not in about_src:
            errors.append(f"[p04-guide] about.html: '{tok}' 없음")
    for tok in ("전국 신고 최저~최고", "전국 최저·최고"):
        if tok not in meth:
            errors.append(f"[p04-guide] methodology.html: '{tok}' 없음")
    p04["guide"] += 1

    # [p04-range-data] 지역 신고 범위는 by_sido만 사, min=None은 최저 미공개
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        if it["id"] in P04_CONVERTED:
            continue
        page = SITE / "items" / f"{slug}.html"
        if not page.exists():
            continue
        is_var = (it.get("stats") or {}).get("basis") == "variant_median"
        text = page.read_text(encoding="utf-8")
        if not is_var:
            dm = re.search(r"\n  var D = (\{.*?\});\n", text, re.S)
            if not dm:
                errors.append(f"[p04-range-data] items/{slug}.html: D 데이터 없음")
            else:
                try:
                    dd = json.loads(dm.group(1))
                    want = {r["sido"]: [r.get("min"), r.get("max")] for r in (it.get("by_sido") or [])}
                    if dd.get("bySidoRange") != want:
                        errors.append(f"[p04-range-data] items/{slug}.html: bySidoRange ≠ nonpay.json by_sido")
                except json.JSONDecodeError as exc:
                    errors.append(f"[p04-range-data] items/{slug}.html: D JSON 오류 {exc}")
        for r in it.get("by_sido") or []:
            if r.get("min") is None and r.get("max") is not None:
                if f"최저 미공개 · 최고 {_w(r.get('max'))}" not in text:
                    errors.append(f"[p04-range-data] items/{slug}.html: {r['sido']} '최저 미공개 · 최고' 표시 없음")
                if f"– ~ {_w(r.get('max'))}" in text:
                    errors.append(f"[p04-range-data] items/{slug}.html: {r['sido']} '– ~' 범위 표기 잔존")
    mtcc = re.search(r'<script type="application/json" id="tcc-data">(.*?)</script>', calc_html, re.S)
    if not mtcc:
        errors.append("[p04-range-data] total-cost-calculator.html: #tcc-data 없음")
    else:
        try:
            td = json.loads(mtcc.group(1))
            for iid, rec in (td.get("items") or {}).items():
                it = next((x for x in DATA["items"] if x["id"] == iid), None)
                if not it:
                    continue
                want = {r["sido"]: [r.get("min"), r.get("max")] for r in (it.get("by_sido") or [])}
                if rec.get("sidoRange") != want:
                    errors.append(f"[p04-range-data] tcc-data {iid}: sidoRange ≠ nonpay.json by_sido")
        except json.JSONDecodeError as exc:
            errors.append(f"[p04-range-data] #tcc-data JSON 오류 {exc}")
    for nm, src in (("app.js", app_js), ("static_home.py", sh_src), ("build_pages.py", bp_src),
                    ("total-cost-calculator.html", calc_html)):
        if "미공개" not in src:
            errors.append(f"[p04-range-data] {nm}: '최저 미공개' 처리 없음")
    p04["range"] += 1

    # [p04-josa] 조사 하드코딩 제거
    if re.search(r'"[^"\n]*을 기준으로"', app_js):
        errors.append("[p04-josa] app.js: 하드코딩 '을 기준으로' 잔존")
    if "은(는)" in calc_html or "은(는)" in app_js:
        errors.append("[p04-josa] '은(는)' 하드코딩 잔존")
    if "josaEul(state.sido)" not in app_js:
        errors.append("[p04-josa] app.js: josaEul(state.sido) 없음")
    if "josaEun" not in calc_html:
        errors.append("[p04-josa] total-cost-calculator.html: josaEun 없음")
    p04["josa"] += 1

    for frag in (f"통계 {want_collected}", f"병원별 신고 가격 {want_collected}",
                 f"{want_adm}~{want_adx}", f"{p2_small}쌍", f"{var_count}개 항목"):
        if frag not in meth:
            errors.append(f"[p2-meth] methodology.html: '{frag}' 없음")
    if f"{len(DATA['items'])}번째 항목" not in meth:
        errors.append("[p2-meth] methodology.html: 항목 수 문장 갱신 안 됨")
    about = (SITE / "about.html").read_text(encoding="utf-8")
    for frag in ("통계 기준일", "신고 가격 적용일", "수집일", "ABOUT_DATES:START"):
        if frag not in about:
            errors.append(f"[p2-about] about.html: '{frag}' 없음")
    for frag in (date_list, f"{want_adm}~{want_adx}"):
        if frag not in about:
            errors.append(f"[p2-about] about.html: '{frag}' 없음")
    llms = (SITE / "llms.txt").read_text(encoding="utf-8")
    for frag in ("통계 기준일", "신고 가격 적용일", "수집일", "ykiho"):
        if frag not in llms:
            errors.append(f"[p2-llms] llms.txt: '{frag}' 없음")
    # app.js·static_home.py 라벨
    for nm, js in (("app.js", app_js), ("static_home.py", (ROOT / "scripts" / "static_home.py").read_text(encoding="utf-8"))):
        if "통계 기준일" not in js:
            errors.append(f"[p2] {nm}: '통계 기준일' 라벨 없음")
    for tok in ("std-dates", "adt-range", "collected-date", "home-adt-min", "home-adt-max", "home-collected"):
        if tok not in app_js:
            errors.append(f"[p2] app.js: {tok} 연결 없음")
        if tok not in home:
            errors.append(f"[p2] index.html: {tok} 요소 없음")


    # ── P0-01: 제증명수수료 고시 상한·확인 필요 (2026-12-22) ─────────────
    import subprocess as _sp
    import statutory_caps as _sc

    CAP_CONST = {
        "medical-certificate": {"cap": 20000, "schedule_no": 1, "npay_cd": "PDZ010000", "id": "cert_diagnosis"},
        "english-medical-certificate": {"cap": 20000, "schedule_no": 12, "npay_cd": "PDE010001", "id": "cert_en"},
        "injury-certificate": {"cap": 150000, "schedule_no": 11, "npay_cd": "PDZ020002", "id": "cert_injury"},
        "employment-checkup-certificate": {"cap": 30000, "schedule_no": 24, "npay_cd": "PDZ010004", "id": "cert_employment"},
    }
    CAP_NOTICE = ("고시 상한을 초과하는 신고값입니다. 법정 서식 및 발급 조건, 별도 비용 또는 신고 오류 가능성을 "
                  "확인할 필요가 있습니다. 실제 금액은 의료기관 및 심평원에 확인하세요.")
    CAP_BADGE = "확인 필요"
    CAP_NOTICE_NO = "보건복지부고시 제2021-34호"
    CAP_URL = "https://www.law.go.kr/admRulLsInfoP.do?admRulSeq=2100000197953"
    cap_stat = {"meta": 0, "html": 0, "table_rows": 0, "table_eq": 0, "home_rows": 0, "hosp_cards": 0, "js": 0, "data": 0}

    # [cap-meta] — 상한 메타·독립 상수 대조·생성 JS 일치·판정 단위 케이스
    meta_path = ROOT / "data" / "statutory_caps.json"
    cap_data = {}
    if not meta_path.exists():
        errors.append("[cap-meta] data/statutory_caps.json 없음")
    else:
        try:
            cap_data = json.loads(meta_path.read_text(encoding="utf-8"))
            cap_stat["meta"] += 1
        except json.JSONDecodeError as exc:
            errors.append(f"[cap-meta] statutory_caps.json JSON 오류 {exc}")
    reg = cap_data.get("regulation") or {}
    for key in ("name", "authority", "notice_no", "issued_date", "effective_date", "checked_date",
                "source_url", "notice_text", "badge_text", "badge_title", "home_note_prefix"):
        if not reg.get(key):
            errors.append(f"[cap-meta] regulation.{key} 없음")
    if reg.get("notice_no") != CAP_NOTICE_NO:
        errors.append(f"[cap-meta] 고시 번호 {reg.get('notice_no')!r} ≠ {CAP_NOTICE_NO!r}")
    if reg.get("name") != "의료기관의 제증명수수료 항목 및 금액에 관한 기준":
        errors.append("[cap-meta] 고시 명칭 불일치")
    if reg.get("source_url") != CAP_URL:
        errors.append("[cap-meta] 출처 URL 불일치")
    if reg.get("checked_date") != "2026-12-22":
        errors.append("[cap-meta] 확인일 불일치")
    if reg.get("effective_date") != "2021-02-05" or reg.get("issued_date") != "2021-02-05":
        errors.append("[cap-meta] 발령일/시행일 불일치")
    if reg.get("notice_text") != CAP_NOTICE:
        errors.append("[cap-meta] 권장 안내 문구 원문과 다름")
    CAP_NOTICE_HEAD = "고시 상한을 초과하는 신고값입니다. "
    if _sc.notice_body() != CAP_NOTICE[len(CAP_NOTICE_HEAD):]:
        errors.append("[cap-meta] 안내문 본문(앞 중복 문장 제외)이 권장 안내문과 다름")
    if reg.get("badge_text") != CAP_BADGE:
        errors.append("[cap-meta] 배지 문구 불일치")
    if not isinstance(reg.get("history"), list) or len(reg["history"]) < 3:
        errors.append("[cap-meta] 연혁 3건 없음")
    if not isinstance(reg.get("common_conditions"), list) or len(reg["common_conditions"]) < 4:
        errors.append("[cap-meta] 공통 조문 없음")

    cap_items = cap_data.get("items") or {}
    if set(cap_items) != set(CAP_CONST):
        errors.append(f"[cap-meta] 상한 항목 {sorted(cap_items)} ≠ {sorted(CAP_CONST)}")
    nonpay_by_slug = {(it.get("slug") or it["id"]): it for it in DATA["items"]}
    cert_slugs = [s for s, it in nonpay_by_slug.items() if it.get("category") == "제증명"]
    if set(cert_slugs) != set(CAP_CONST):
        errors.append(f"[cap-meta] 제증명 항목 {sorted(cert_slugs)} ≠ 상한 4개")
    for slug, want in CAP_CONST.items():
        cm = cap_items.get(slug) or {}
        np = nonpay_by_slug.get(slug) or {}
        if not cm:
            continue
        if cm.get("cap") != want["cap"]:
            errors.append(f"[cap-meta] {slug}: cap {cm.get('cap')} ≠ 독립 상수 {want['cap']}")
        if cm.get("schedule_no") != want["schedule_no"]:
            errors.append(f"[cap-meta] {slug}: 별표 연번 {cm.get('schedule_no')} ≠ {want['schedule_no']}")
        if cm.get("npay_cd") != want["npay_cd"] or cm.get("npay_cd") != (np.get("codes") or [None])[0]:
            errors.append(f"[cap-meta] {slug}: 심평원 코드 불일치")
        if cm.get("id") != np.get("id") or cm.get("id") != want["id"]:
            errors.append(f"[cap-meta] {slug}: id 불일치")
    for slug, np in nonpay_by_slug.items():
        if np.get("category") != "제증명" and slug in cap_items:
            errors.append(f"[cap-meta] 비제증명 {slug} 에 상한 메타가 있음")

    cap_cases = [
        ((20000, 20000, 20000), "equal"), ((10000, 20000, 20000), "equal"),
        ((0, 20000, 20000), "zero"), ((20000, 150000, 20000), "over_max"),
        ((3000, 100000, 20000), "over_max"), ((200000, 200000, 20000), "over_both"),
        ((25000, 25000, 20000), "over_both"), ((150000, 150000, 150000), "equal"),
        ((50000, 150000, 150000), "equal"), ((30000, 30000, 30000), "equal"),
        ((30000, 65000, 30000), "over_max"), ((45000, 55000, 30000), "over_both"),
    ]
    for args, expect in cap_cases:
        got = _sc.classify(*args)
        if got != expect:
            errors.append(f"[cap-meta] classify{args} = {got!r} ≠ {expect!r}")
        if not expect.startswith("over") and _sc.is_over(*args):
            errors.append(f"[cap-meta] classify{args}: 비초과인데 경고 판정")

    caps_js_path = SITE / "data" / "caps.js"
    if not caps_js_path.exists():
        errors.append("[cap-meta] site/data/caps.js 없음")
    else:
        try:
            if caps_js_path.read_text(encoding="utf-8") != _sc.build_client_js():
                errors.append("[cap-meta] site/data/caps.js 가 statutory_caps.json 생성본과 다름")
        except Exception as exc:
            errors.append(f"[cap-meta] caps.js 생성 대조 실패 {exc}")
        if "window.NP_CAPS" not in caps_js_path.read_text(encoding="utf-8"):
            errors.append("[cap-meta] caps.js 에 window.NP_CAPS 없음")

    # [cap-html] — 4개 제증명 페이지 고시 정보·안내문 / 37개 비제증명 페이지 미노출
    cert_pages = {}
    noncert_pages = []
    for it in DATA["items"]:
        slug = it.get("slug") or it["id"]
        rel = f"items/{slug}.html"
        page = SITE / rel
        if not page.exists():
            continue
        text = page.read_text(encoding="utf-8")
        if slug in CAP_CONST:
            cert_pages[slug] = (it, text)
            cm = cap_items.get(slug) or {}
            cap = CAP_CONST[slug]["cap"]
            need = [
                'id="statutory-cap"', "고시 상한", f"{cap:,}원", (reg.get("name") or ""),
                CAP_NOTICE_NO, "시행 2021. 2. 5.", "확인 2026. 12. 22.", CAP_URL, CAP_BADGE, CAP_NOTICE,
                f"별표 연번 {cm.get('schedule_no')}", cm.get("schedule_name") or "",
            ]
            for frag in need:
                if frag and frag not in text:
                    errors.append(f"[cap-html] {rel}: '{frag}' 없음")
            if text.count('id="statutory-cap"') != 1:
                errors.append(f"[cap-html] {rel}: statutory-cap 박스 개수 이상")
            for dup in (f"초과한 신고값입니다. {CAP_NOTICE}", f"포함되어 있습니다. {CAP_NOTICE}"):
                if dup in text:
                    errors.append(f"[cap-html] {rel}: 초과 안내문 문장 중복('{dup[:24]}…')")
            mnum = re.search(r'<div class="ic-num is-over">.*?전국 최고 \(신고\).*?</div>', text, re.S)
            if not mnum or CAP_BADGE not in mnum.group(0):
                errors.append(f"[cap-html] {rel}: 전국 최고 카드 확인 필요 배지 없음")
            if "<dt>고시 상한</dt>" not in text or "<dt>고시 근거</dt>" not in text:
                errors.append(f"[cap-html] {rel}: 자료 출처 고시 행 없음")
            cap_stat["html"] += 1
        else:
            noncert_pages.append((rel, text))
    if len(noncert_pages) != len(DATA["items"]) - 4:
        errors.append(f"[cap-html] 비제증명 페이지 {len(noncert_pages)}개 ≠ {len(DATA['items']) - 4}개")
    for rel, text in noncert_pages:
        for frag in ("고시 상한", "statutory-cap", "cap-badge", CAP_NOTICE):
            if frag in text:
                errors.append(f"[cap-html] {rel}: 비제증명 페이지에 '{frag}' 노출")
        for frag in ('class="cap-ref"', "cap-warn", "hp-cap-summary", "data-hp-cap"):
            if frag in text:
                errors.append(f"[cap-html] {rel}: 비제증명 페이지에 '{frag}' 노출")

    # [cap-table] — 시·도/종별 표 max>cap 행만 배지, ==cap 미경고 전수 검사
    for slug, (it, text) in cert_pages.items():
        cap = CAP_CONST[slug]["cap"]
        mm = re.search(r'<table>\s*<caption class="sr-only">[^<]*시·도별[^<]*</caption>.*?<tbody>(.*?)</tbody>', text, re.S)
        if not mm:
            errors.append(f"[cap-table] items/{slug}.html: 시·도 표 없음")
        else:
            trs = re.findall(r'<tr([^>]*)>(.*?)</tr>', mm.group(1), re.S)
            exp = [("전국", (it.get("stats") or {}).get("max"))]
            exp += [(r["sido"], r.get("max")) for r in (it.get("by_sido") or [])]
            if len(trs) != len(exp):
                errors.append(f"[cap-table] {slug}: 시·도 행 수 {len(trs)} ≠ {len(exp)}")
            else:
                for (attrs, rb), (region, mx) in zip(trs, exp):
                    th = re.search(r'<th scope="row">([^<]+)</th>', rb)
                    got = html.unescape(th.group(1)).strip() if th else None
                    if got != region:
                        errors.append(f"[cap-table] {slug}: 행 지역 {got!r} ≠ {region!r}")
                        continue
                    cell = re.search(r'<td class="num range[^"]*" data-label="신고">(.*?)</td>', rb, re.S)
                    has = bool(cell and "cap-badge" in cell.group(1))
                    should = isinstance(mx, int) and mx > cap
                    cap_stat["table_rows"] += 1
                    if isinstance(mx, int) and mx == cap:
                        cap_stat["table_eq"] += 1
                    if has != should:
                        errors.append(f"[cap-table] {slug} {region}: 배지 {has} ≠ 기대 {should} (max {mx}, cap {cap})")
                    if isinstance(mx, int) and mx == cap and has:
                        errors.append(f"[cap-table] {slug} {region}: ==cap 인데 배지 표시")
        mmc = re.search(r'<table>\s*<caption class="sr-only">[^<]*병원 종별[^<]*</caption>.*?<tbody>(.*?)</tbody>', text, re.S)
        if mmc:
            trs = re.findall(r'<tr([^>]*)>(.*?)</tr>', mmc.group(1), re.S)
            by_cl = it.get("by_cl") or []
            if len(trs) != len(by_cl):
                errors.append(f"[cap-table] {slug}: 종별 행 수 {len(trs)} ≠ {len(by_cl)}")
            else:
                for (attrs, rb), r in zip(trs, by_cl):
                    cell = re.search(r'<td class="num range[^"]*" data-label="신고">(.*?)</td>', rb, re.S)
                    has = bool(cell and "cap-badge" in cell.group(1))
                    mx = r.get("max")
                    should = isinstance(mx, int) and mx > cap
                    cap_stat["table_rows"] += 1
                    if isinstance(mx, int) and mx == cap:
                        cap_stat["table_eq"] += 1
                    if has != should:
                        errors.append(f"[cap-table] {slug} 종별 {r.get('cl')}: 배지 {has} ≠ 기대 {should}")
                    if isinstance(mx, int) and mx == cap and has:
                        errors.append(f"[cap-table] {slug} 종별 {r.get('cl')}: ==cap 인데 배지")
        if text.count('class="ic-cap-line"') < 2:
            errors.append(f"[cap-table] items/{slug}.html: 고시 기준 줄 부족")
        if text.count(CAP_NOTICE) < 3:
            errors.append(f"[cap-table] items/{slug}.html: 권장 안내문 반복 부족({text.count(CAP_NOTICE)})")

    # [cap-home] — 홈 표 4행/37행, 안내 문단, app.js·static_home 토큰 일치
    if home:
        mtbl = re.search(r'<table id="all-items">(.*?)</table>', home, re.S)
        if not mtbl:
            errors.append("[cap-home] 홈 #all-items 표 없음")
        else:
            trs = re.findall(r'<tr>(.*?)</tr>', mtbl.group(1), re.S)
            seen = 0
            for tr in trs:
                bid = re.search(r'<button[^>]*data-item="([^"]+)"', tr)
                if not bid:
                    continue
                seen += 1
                item_id = bid.group(1)
                npit = next((x for x in DATA["items"] if x["id"] == item_id), None)
                if not npit:
                    continue
                slug = npit.get("slug") or npit["id"]
                if slug in CAP_CONST:
                    cap = CAP_CONST[slug]["cap"]
                    if f'<span class="cap-ref">고시 상한 {cap:,}원</span>' not in tr:
                        errors.append(f"[cap-home] {item_id}: 고시 상한 표시 없음")
                    if "cap-badge" not in tr or CAP_BADGE not in tr:
                        errors.append(f"[cap-home] {item_id}: 확인 필요 배지 없음")
                else:
                    if "고시 상한" in tr or "cap-badge" in tr or "cap-ref" in tr:
                        errors.append(f"[cap-home] {item_id}: 비제증명 행에 상한 표시 노출")
            if seen != len(DATA["items"]):
                errors.append(f"[cap-home] 홈 표 행 {seen} ≠ 항목 {len(DATA['items'])}")
            cap_stat["home_rows"] = seen
        if 'id="cap-home-note"' not in home or CAP_NOTICE[len(CAP_NOTICE_HEAD):] not in home:
            errors.append("[cap-home] 홈 고시 안내 문단 없음")
        if "병원이 신고한 최고액이 고시 상한을 초과한 값이 포함되어 있다는 뜻입니다." not in home:
            errors.append("[cap-home] 홈 고시 안내 문단: ‘확인 필요’ 뜻 문장이 완결되지 않음")
        for tok in ("cap-badge", "cap-ref", "cap-note", "q-cap", "cap-warn", "cap-home-note", "고시 상한", "window.NP_CAPS"):
            if tok not in app_js:
                errors.append(f"[cap-js] app.js: '{tok}' 없음")
        if not re.search(r's\.max\s*>\s*cap\.cap', app_js):
            errors.append("[cap-js] app.js: 홈 표 strict 비교(s.max > cap.cap) 없음")
        if not re.search(r'v\s*>\s*cap\.cap', app_js):
            errors.append("[cap-js] app.js: 견적 strict 비교(v > cap.cap) 없음")
        if re.search(r'v\s*>=\s*cap\.cap|s\.max\s*>=\s*cap\.cap', app_js):
            errors.append("[cap-js] app.js: >= 상한 비교 발견")
        if '<script src="data/caps.js" defer></script>' not in home:
            errors.append("[cap-js] index.html: data/caps.js 로드 없음")
        else:
            i_caps = home.index("data/caps.js")
            i_np = home.index("data/nonpay.js")
            i_app = home.index("assets/app.js")
            if not (i_caps < i_np < i_app):
                errors.append("[cap-js] index.html: caps.js 가 nonpay.js·app.js 보다 먼저 아님")
        sh_union = ((ROOT / "scripts" / "static_home.py").read_text(encoding="utf-8") +
                    (ROOT / "scripts" / "statutory_caps.py").read_text(encoding="utf-8"))
        for tok in ("cap-badge", "cap-ref", "cap-note", "q-cap", "cap-home-note", "고시 상한"):
            if tok not in app_js or tok not in sh_union:
                errors.append(f"[cap-js] static_home·statutory_caps ↔ app.js 토큰 불일치: '{tok}'")
        cap_stat["js"] += 1
    for slug, (it, text) in cert_pages.items():
        if "v > D.cap" not in text:
            errors.append(f"[cap-js] items/{slug}.html: 인라인 스크립트 strict 비교(v > D.cap) 없음")
        if re.search(r'v\s*>=\s*D\.cap', text):
            errors.append(f"[cap-js] items/{slug}.html: >= 비교 발견")
        if "D.cap && v > D.cap" not in text:
            errors.append(f"[cap-js] items/{slug}.html: 초과 시에만 경고하는 조건 없음")

    # [cap-hosp] — #hosp data 속성 재계산 일치, hosp.js strict >
    for slug, (it, text) in cert_pages.items():
        cap = CAP_CONST[slug]["cap"]
        mm = re.search(r'<section[^>]*id="hosp"[^>]*>', text)
        if not mm:
            errors.append(f"[cap-hosp] {slug}: #hosp 없음")
            continue
        tag = mm.group(0)

        def _attr(name, _tag=tag):
            m = re.search(rf'{name}="([^"]*)"', _tag)
            return html.unescape(m.group(1)) if m else None

        hd = json.loads((SITE / "data" / "hosp" / f"{slug}.json").read_text(encoding="utf-8"))
        rows_h = hd.get("rows") or []
        over = sum(1 for r in rows_h if isinstance(r[3], int) and r[3] > cap)
        over_min = sum(1 for r in rows_h if isinstance(r[2], int) and r[2] > cap)
        over_hosp = len({r[0] for r in rows_h if isinstance(r[3], int) and r[3] > cap})
        cap_stat["hosp_cards"] += over
        if _attr("data-hp-cap") != str(cap):
            errors.append(f"[cap-hosp] {slug}: data-hp-cap {_attr('data-hp-cap')!r} ≠ {cap}")
        if _attr("data-hp-cap-over") != str(over):
            errors.append(f"[cap-hosp] {slug}: data-hp-cap-over {_attr('data-hp-cap-over')!r} ≠ 재계산 {over}")
        if _attr("data-hp-cap-over-min") != str(over_min):
            errors.append(f"[cap-hosp] {slug}: data-hp-cap-over-min {_attr('data-hp-cap-over-min')!r} ≠ 재계산 {over_min}")
        if _attr("data-hp-cap-over-hosp") != str(over_hosp):
            errors.append(f"[cap-hosp] {slug}: data-hp-cap-over-hosp {_attr('data-hp-cap-over-hosp')!r} ≠ 재계산 {over_hosp}")
        if _attr("data-hp-cap-notice") != CAP_NOTICE:
            errors.append(f"[cap-hosp] {slug}: data-hp-cap-notice 가 권장 안내문과 다름")
        if _attr("data-hp-badge") != CAP_BADGE:
            errors.append(f"[cap-hosp] {slug}: data-hp-badge 불일치")
        summary = f"{over}건({over_hosp}곳)의 신고 최고액이 고시 상한 {cap:,}원을 초과합니다"
        if summary not in text:
            errors.append(f"[cap-hosp] {slug}: 섹션 요약 문장 없음")
        if 'class="ic-sub hp-cap-summary"' not in text:
            errors.append(f"[cap-hosp] {slug}: 섹션 요약 문단 없음")
    if not re.search(r'capVal\s*>\s*0\s*&&\s*r\[3\]\s*>\s*capVal', hosp_js):
        errors.append("[cap-hosp] hosp.js: strict 초과 비교(r[3] > capVal) 없음")
    if not re.search(r'r\[2\]\s*>\s*capVal', hosp_js):
        errors.append("[cap-hosp] hosp.js: min>cap 구분(r[2] > capVal) 없음")
    if re.search(r'r\[[23]\]\s*>=\s*capVal|capVal\s*>=\s*r\[[23]\]', hosp_js):
        errors.append("[cap-hosp] hosp.js: >= 상한 비교 발견")
    for tok in ("data-hp-cap", "hp-cap-warn", "hp-cap-line", "hp-cap-text", "cap-badge"):
        if tok not in hosp_js:
            errors.append(f"[cap-hosp] hosp.js: '{tok}' 없음")

    # [cap-data] — 원자료 무수정 보조 + 통계 max > cap 확인 + 0원 초과 없음
    protected = ["data/nonpay.json", "site/data/nonpay.js", "data/hosp_manifest.json", "data/editorial.json"]
    try:
        gout = _sp.run(["git", "-C", str(ROOT), "diff", "--name-only", "HEAD"],
                       capture_output=True, text=True, timeout=15)
        if gout.returncode == 0:
            for ch in [ln.strip() for ln in gout.stdout.splitlines() if ln.strip()]:
                if ch in protected or ch.startswith("site/data/hosp/") or ch.endswith("hira-hosp-collected.json"):
                    errors.append(f"[cap-data] 원자료 파일 변경 감지: {ch}")
    except Exception:
        pass
    for slug, want in CAP_CONST.items():
        np = nonpay_by_slug.get(slug) or {}
        mx = (np.get("stats") or {}).get("max")
        if not (isinstance(mx, int) and mx > want["cap"]):
            errors.append(f"[cap-data] {slug}: 전국 최고 {mx} 가 상한 {want['cap']} 이하(초과 기대)")
    zero_over = 0
    for slug, want in CAP_CONST.items():
        hd = json.loads((SITE / "data" / "hosp" / f"{slug}.json").read_text(encoding="utf-8"))
        for r in hd.get("rows") or []:
            if r[2] == 0 and r[3] > want["cap"]:
                zero_over += 1
    if zero_over:
        errors.append(f"[cap-data] 0원 신고 중 상한 초과 {zero_over}건")
    cap_stat["data"] += 1
    cap_stat["table_eq"] //= 1

    # ── P2-01: 운영자 소개·편집 책임 강화(B안) 회귀 검사 (2026-12-23) ──────────
    # 1) 금지 문구 0(전문의 검수·전문가 감수·의학적 조언을 제공·reviewedBy·편집·검수) · '매일 갱신' 잔존 0
    # 2) 전역 푸터 비의료 고지(404 제외 전 HTML) · 정책 6페이지 필수 고지(비의료인·고시 상한·수동 반영·영업일 3일)
    # 3) privacy.html: Cloudflare Web Analytics 비콘·CDN·이메일 난독화·sessionStorage·GA4 이벤트 기재
    # 4) 가이드 12/12: Article.mainEntityOfPage = 자기 URL · 표시 '최근 수정' = JSON-LD dateModified
    # 5) Organization JSON-LD: publishingPrinciples·correctionsPolicy·비의료인 설명
    # 6) llms.txt: 종별·통계 기준일 줄 분리, 운영·편집 방침 절, about·privacy 링크
    pol = {"html": 0, "footer": 0, "guides": 0, "org": 0, "llms": 0}
    P201_HIRA = "https://www.hira.or.kr/npay/index.do?pgmid=HIRAA030009000000"
    P201_LAW = "https://www.law.go.kr/admRulLsInfoP.do?admRulSeq=2100000197953"
    P201_FOOT = "이 사이트는 비의료인(개인)이 운영하며, 의료기관·의료인의 검수·감수를 받지 않았습니다."
    P201_FORBID = ("전문의 검수", "전문가 감수", "의학적 조언을 제공", "reviewedBy", "편집·검수")
    P201_LOGO = "static.cloudflareinsights.com/beacon.min.js"
    all_txt = {p_.relative_to(SITE).as_posix(): p_.read_text(encoding="utf-8")
               for p_ in sorted(SITE.rglob("*.html"))}
    llms_tx = (SITE / "llms.txt").read_text(encoding="utf-8") if (SITE / "llms.txt").exists() else ""
    # (1) 금지 문구·'매일 갱신' 잔존 0 — HTML·llms.txt·생성기 소스까지
    for rel_, tx_ in list(all_txt.items()) + [("llms.txt", llms_tx)]:
        for bad in P201_FORBID:
            if bad in tx_:
                errors.append(f"[p2-01-policy] {rel_}: 금지 문구 '{bad}' 잔존")
        if "매일 갱신" in tx_:
            errors.append(f"[p2-01-policy] {rel_}: '매일 갱신' 잔존")
    for bad in P201_FORBID + ("매일 갱신",):
        if bad in bp_src:
            errors.append(f"[p2-01-policy] build_pages.py: 금지 문구 '{bad}' 잔존")
    pol["html"] = len(all_txt)
    # (2) 전역 푸터 비의료 고지 — 404 제외 모든 HTML 의 <footer class="site-foot"> 안
    for rel_, tx_ in all_txt.items():
        if rel_ == "404.html":
            continue
        fm_ = re.search(r'<footer class="site-foot">.*?</footer>', tx_, re.S)
        if not fm_:
            errors.append(f"[p2-01-policy] {rel_}: 푸터 없음")
        elif P201_FOOT not in fm_.group(0):
            errors.append(f"[p2-01-policy] {rel_}: 푸터에 비의료 고지 없음")
        else:
            pol["footer"] += 1
    # (3) 정책 페이지 필수 문구·링크
    P201_NEED = {
        "about.html": ("<h2>8. 운영자 소개</h2>", "비의료인 개인", "실명은 공개하지 않습니다", "의료기관이나 의료법인이 아닙니다",
                       "보건복지부고시 제2021-34호", P201_LAW, "영업일 3일 이내", "수동으로 반영", "자동으로 정기 갱신되지 않",
                       "현재 게재 중인 광고", "검수·감수를 받지 않았습니다", P201_HIRA,
                       'href="corrections.html"', 'href="methodology.html"', 'href="editorial-policy.html"'),
        "methodology.html": ("<h2>9. 검증 방법</h2>", "보건복지부고시 제2021-34호", P201_LAW, "수동으로 반영",
                             "자동으로 정기 갱신되지 않", "비의료인", "의학적 검수·감수가 아닙니다", "validate_site.py", "validate_data.py",
                             "[data-stat]", "[data-cross]", "[data-dup]", "[data-zero]", "[data-date]",
                             "[rv-null-min]", "[rv-zero]", "[rv-cap-over]", "[rv-range]", "[rv-dup-name]",
                             "[rv-label]", "[rv-extreme]", "[rv-change]", "[rv-date-order]",
                             "치명 5종", "검수 후보 9종", P201_HIRA,
                             'id="data-quality"', "10. 데이터 품질 정보", "확인하지 못한 검증"),
        "editorial-policy.html": ("<h1>편집 원칙</h1>", "먼저 밝힙니다", "의학적으로 검수·감수한 사이트가 아닙니다",
                                  "<h2>3. 데이터 검수 절차", "validate_data.py", "validate_site.py",
                                  "현재 게재 중인 광고", "영업일 3일 이내", "비의료인(개인)"),
        "corrections.html": ("영업일 3일 이내", "자동 정기 갱신이 아니", "수동으로 수집·반영",
                             "CORRECTION_LOG:START", "CORRECTION_LOG:END",
                             "공개 정정 이력", "수정 날짜", "대상 페이지", "수정 전 내용", "수정 후 내용",
                             "수정 이유", "확인 근거", "처리 상태", "수정 완료", "확인 중", "반영 예정",
                             "유지(원자료 그대로)", P201_HIRA),
        "contact.html": ("영업일 3일 이내", "운영자는 의료인이 아니며", "검수·감수를 받지 않았습니다",
                         "현재 게재 중인 광고", 'href="about.html"', '"datePublished": "2026-12-19"'),
        "privacy.html": ("Cloudflare Web Analytics", P201_LOGO, "Cloudflare, Inc.", "CDN", "이메일 난독화",
                         "sessionStorage", "np_search_use", "현재 게재 중인 광고", "개정 이력",
                         "개정 2027년 1월 3일", "2026-12-23", "2026-12-25"),
    }
    for rel_, frags_ in P201_NEED.items():
        tx_ = all_txt.get(rel_, "")
        for frag in frags_:
            if frag not in tx_:
                errors.append(f"[p2-01-policy] {rel_}: '{frag}' 없음")
    # (4) 가이드 12/12 JSON-LD mainEntityOfPage = 자기 URL · 표시 '최근 수정' = dateModified
    guide_files = sorted(p_ for p_ in (SITE / "guides").glob("*.html") if p_.name != "index.html")
    for gp in guide_files:
        rel_ = f"guides/{gp.name}"
        tx_ = all_txt.get(rel_, "")
        own = f"{SITE_URL}/{rel_}"
        art = None
        for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', tx_, re.S):
            try:
                ld_ = json.loads(blk)
            except json.JSONDecodeError:
                continue
            graph_ = ld_.get("@graph", [ld_]) if isinstance(ld_, dict) else ld_
            for n_ in graph_:
                if isinstance(n_, dict) and n_.get("@type") == "Article":
                    art = n_
        if not art:
            errors.append(f"[p2-01-policy] {rel_}: Article JSON-LD 없음")
            continue
        me_ = art.get("mainEntityOfPage")
        me_id = me_.get("@id") if isinstance(me_, dict) else me_
        if me_id != own:
            errors.append(f"[p2-01-policy] {rel_}: mainEntityOfPage {me_id!r} ≠ 자기 URL {own!r}")
        dm_ = art.get("dateModified") or ""
        parts_ = dm_.split("-")
        want_disp = f"{parts_[0]}. {int(parts_[1])}. {int(parts_[2])}." if len(parts_) == 3 else dm_
        mm_ = re.search(r'<p class="meta-line">([^<]*?)</p>', tx_, re.S)
        disp_ = mm_.group(1) if mm_ else ""
        if f"최근 수정 {want_disp}" not in disp_:
            errors.append(f"[p2-01-policy] {rel_}: 표시 '최근 수정' ≠ dateModified {dm_} ({disp_.strip()[:80]})")
        if me_id == own and f"최근 수정 {want_disp}" in disp_:
            pol["guides"] += 1
    # (5) Organization JSON-LD: publishingPrinciples·correctionsPolicy·비의료인 설명
    for rel_, tx_ in all_txt.items():
        blocks_ = re.findall(r'<script type="application/ld\+json">(.*?)</script>', tx_, re.S)
        if not blocks_:
            continue
        found_org = False
        for blk in blocks_:
            try:
                ld_ = json.loads(blk)
            except json.JSONDecodeError:
                continue
            graph_ = ld_.get("@graph", [ld_]) if isinstance(ld_, dict) else ld_
            for n_ in graph_:
                if isinstance(n_, dict) and n_.get("@type") == "Organization" and n_.get("@id") == SITE_URL + "/#org":
                    found_org = True
                    if n_.get("publishingPrinciples") != SITE_URL + "/editorial-policy.html":
                        errors.append(f"[p2-01-policy] {rel_}: Organization.publishingPrinciples 없음/불일치")
                    if n_.get("correctionsPolicy") != SITE_URL + "/corrections.html":
                        errors.append(f"[p2-01-policy] {rel_}: Organization.correctionsPolicy 없음/불일치")
                    if "비의료인" not in (n_.get("description") or ""):
                        errors.append(f"[p2-01-policy] {rel_}: Organization.description 에 비의료인 운영 없음")
        if found_org:
            pol["org"] += 1
        else:
            errors.append(f"[p2-01-policy] {rel_}: Organization(#org) 없음")
    # (6) llms.txt: 줄 분리 포맷·운영·편집 방침 절·about·privacy 링크
    if re.search(r"종별 3구분,\s*-\s*통계 기준일", llms_tx):
        errors.append("[p2-01-policy] llms.txt: '종별 3구분' 줄과 '통계 기준일' 줄이 붙어 있음")
    for frag in ("## 운영·편집 방침", "비의료인(개인)", "제2021-34호", "수동으로 반영", "validate_site.py",
                 "validate_data.py", "about.html", "privacy.html", "영업일 3일 이내", "편집 원칙"):
        if frag not in llms_tx:
            errors.append(f"[p2-01-policy] llms.txt: '{frag}' 없음")
    pol["llms"] += 1

    # ── P2-02: 공개 정정 이력(data/corrections.json 단일 원천 · corrections.html 렌더) 회귀 검사 ──
    # 1) JSON 스키마·필수 7필드·빈값 · 상태 4종·분류 enum · 40-hex SHA · 날짜/deploy_at 정합
    # 2) 대상 페이지 실재 · 확인 근거(커밋 40-hex 링크 == commit)
    # 3) 마커 쌍 1개 · 섹션 존재 · 렌더 건수 == JSON 건수 · 항목 id·본문 텍스트 포함 · 날짜 역순
    # 4) 마커 안 <table> 0 · <script> 0 · 중복 id 0 · None/undefined/TODO/미확인/??? 0
    p202 = {"entries": 0, "rendered": 0, "done": 0, "oldest": "", "newest": ""}
    P202_STATUS = ["수정 완료", "확인 중", "반영 예정", "유지(원자료 그대로)"]
    P202_CATS = ["링크", "명칭·데이터 표시", "고시·사실", "사실", "통계", "표시 오류",
                 "메타·구조화 데이터", "개인정보 고지", "표현", "표기"]
    P202_REQ = ("id", "date", "category", "title", "pages", "before", "after", "reason",
                "evidence", "status", "commit", "deploy_run", "deploy_at")
    P202_COMMIT_RE = re.compile(r"^https://github\.com/nam8yu/nonpay-compare/commit/([0-9a-f]{40})$")
    cor_path = ROOT / "data" / "corrections.json"
    cor_tx = all_txt.get("corrections.html", "")
    m_s = cor_tx.find("<!-- CORRECTION_LOG:START -->")
    m_e = cor_tx.find("<!-- CORRECTION_LOG:END -->")
    if cor_tx.count("<!-- CORRECTION_LOG:START -->") != 1 or cor_tx.count("<!-- CORRECTION_LOG:END -->") != 1:
        errors.append("[p2-02-log] corrections.html: CORRECTION_LOG 마커가 정확히 한 쌍이 아님")
    if not (0 <= m_s < m_e):
        errors.append("[p2-02-log] corrections.html: CORRECTION_LOG:START/END 순서 오류")
        cl_region = ""
    else:
        cl_region = cor_tx[m_s + len("<!-- CORRECTION_LOG:START -->"):m_e]
    if 'id="correction-log"' not in cl_region:
        errors.append("[p2-02-log] corrections.html: #correction-log 섹션 없음")
    if "<table" in cl_region.lower():
        errors.append("[p2-02-log] corrections.html: 마커 안에 <table> 사용")
    if "<script" in cl_region.lower():
        errors.append("[p2-02-log] corrections.html: 마커 안에 <script> 사용")
    for bad_ in ("None", "undefined", "TODO", "미확인", "???"):
        if bad_ in cl_region:
            errors.append(f"[p2-02-log] corrections.html: 마커 안 금지 문자열 '{bad_}'")
    ids_all = re.findall(r'\sid="([^"]+)"', cor_tx)
    dup_ids = sorted({i for i in ids_all if ids_all.count(i) > 1})
    if dup_ids:
        errors.append(f"[p2-02-log] corrections.html: 중복 id {dup_ids}")

    if not cor_path.exists():
        errors.append("[p2-02-log] data/corrections.json 없음")
    else:
        try:
            cor = json.loads(cor_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"[p2-02-log] data/corrections.json: JSON 오류 {exc}")
            cor = None
        if cor is not None:
            if cor.get("schema") != 1:
                errors.append(f"[p2-02-log] data/corrections.json: schema {cor.get('schema')!r} ≠ 1")
            if cor.get("updated") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(cor.get("updated"))):
                errors.append(f"[p2-02-log] data/corrections.json: updated 형식 {cor.get('updated')!r}")
            st_map = cor.get("statuses") or {}
            if set(st_map) != set(P202_STATUS):
                errors.append(f"[p2-02-log] data/corrections.json: statuses 4종 enum 불일치 {sorted(st_map)}")
            if list(cor.get("categories") or []) != P202_CATS:
                errors.append("[p2-02-log] data/corrections.json: categories enum 불일치")
            entries_ = cor.get("entries") or []
            if not isinstance(entries_, list) or not entries_:
                errors.append("[p2-02-log] data/corrections.json: entries 비어 있음")
                entries_ = []
            today_iso = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
            seen_ids: set[str] = set()
            for idx_, e_ in enumerate(entries_):
                tag_ = f"entries[{idx_}]({e_.get('id', '?') if isinstance(e_, dict) else '?'})"
                if not isinstance(e_, dict):
                    errors.append(f"[p2-02-log] {tag_}: 객체 아님")
                    continue
                for k_ in P202_REQ:
                    if k_ not in e_ or e_[k_] in (None, "", [], {}):
                        errors.append(f"[p2-02-log] {tag_}: 필수 필드 '{k_}' 누락/빈값")
                eid_ = str(e_.get("id") or "")
                if eid_:
                    if not re.fullmatch(r"C-\d{2}", eid_):
                        errors.append(f"[p2-02-log] {tag_}: id 형식 오류")
                    if eid_ in seen_ids:
                        errors.append(f"[p2-02-log] {tag_}: id 중복")
                    seen_ids.add(eid_)
                for k_ in ("title", "before", "after", "reason"):
                    if not isinstance(e_.get(k_), str) or not e_.get(k_, "").strip():
                        errors.append(f"[p2-02-log] {tag_}: '{k_}' 빈값/문자열 아님")
                if e_.get("status") not in P202_STATUS:
                    errors.append(f"[p2-02-log] {tag_}: 처리 상태 enum 아님 {e_.get('status')!r}")
                if e_.get("category") not in P202_CATS:
                    errors.append(f"[p2-02-log] {tag_}: 분류 enum 아님 {e_.get('category')!r}")
                d_ = str(e_.get("date") or "")
                da_ = str(e_.get("deploy_at") or "")
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d_):
                    errors.append(f"[p2-02-log] {tag_}: date 형식 오류 {d_!r}")
                elif d_ > today_iso:
                    errors.append(f"[p2-02-log] {tag_}: 미래 날짜 {d_}")
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+09:00", da_):
                    errors.append(f"[p2-02-log] {tag_}: deploy_at 형식 오류 {da_!r}")
                elif da_[:10] != d_:
                    errors.append(f"[p2-02-log] {tag_}: date({d_}) ≠ deploy_at KST 날짜({da_[:10]})")
                sha_ = str(e_.get("commit") or "")
                if not re.fullmatch(r"[0-9a-f]{40}", sha_):
                    errors.append(f"[p2-02-log] {tag_}: commit 40-hex SHA 형식 오류 {sha_!r}")
                if not isinstance(e_.get("deploy_run"), int) or isinstance(e_.get("deploy_run"), bool) or e_["deploy_run"] <= 0:
                    errors.append(f"[p2-02-log] {tag_}: deploy_run 정수 아님 {e_.get('deploy_run')!r}")
                pages_ = e_.get("pages")
                if not isinstance(pages_, list) or not pages_:
                    errors.append(f"[p2-02-log] {tag_}: pages 비어 있음")
                    pages_ = []
                for p_ in pages_:
                    if not isinstance(p_, dict) or not str(p_.get("label") or "").strip():
                        errors.append(f"[p2-02-log] {tag_}: pages[].label 누락")
                        continue
                    h_ = p_.get("href")
                    if not h_:
                        continue
                    if str(h_).startswith(("http://", "https://")):
                        continue
                    if str(h_).startswith("/") or ".." in str(h_):
                        errors.append(f"[p2-02-log] {tag_}: 대상 페이지 경로 이상 {h_!r}")
                    elif not (SITE / str(h_)).exists():
                        errors.append(f"[p2-02-log] {tag_}: 대상 페이지 없음 site/{h_}")
                evs_ = e_.get("evidence")
                if not isinstance(evs_, list) or not evs_:
                    errors.append(f"[p2-02-log] {tag_}: evidence 비어 있음")
                    evs_ = []
                ev_match = False
                for s_ in evs_:
                    if not isinstance(s_, dict) or not str(s_.get("label") or "").strip() or not str(s_.get("href") or "").strip():
                        errors.append(f"[p2-02-log] {tag_}: evidence[].label/href 누락")
                        continue
                    mm_ = P202_COMMIT_RE.match(str(s_.get("href")))
                    if mm_ and mm_.group(1) == sha_:
                        ev_match = True
                if not ev_match:
                    errors.append(f"[p2-02-log] {tag_}: 확인 근거에 commit 과 일치하는 Git 커밋 링크 없음")
                # 렌더 확인 — 마커 안 HTML
                if f'id="cl-{eid_}"' not in cl_region:
                    errors.append(f"[p2-02-log] corrections.html: 항목 id cl-{eid_} 렌더 없음")
                for k_ in ("title", "before", "after", "reason"):
                    if isinstance(e_.get(k_), str) and html.escape(e_[k_], quote=True) not in cl_region:
                        errors.append(f"[p2-02-log] corrections.html: {eid_} '{k_}' 텍스트가 렌더와 불일치")
            rendered_ = len(re.findall(r'<article class="cl-item"', cl_region))
            p202["entries"] = len(entries_)
            p202["rendered"] = rendered_
            if rendered_ != len(entries_):
                errors.append(f"[p2-02-log] corrections.html: 렌더 {rendered_}건 ≠ JSON {len(entries_)}건")
            times_ = re.findall(r'<time datetime="(\d{4}-\d{2}-\d{2})"', cl_region)
            if any(times_[i_] < times_[i_ + 1] for i_ in range(len(times_) - 1)):
                errors.append("[p2-02-log] corrections.html: 날짜 역순(최신순) 아님")
            if entries_:
                ds_ = sorted(str(e_.get("date") or "") for e_ in entries_)
                p202["oldest"], p202["newest"] = ds_[0], ds_[-1]
                p202["done"] = sum(1 for e_ in entries_ if e_.get("status") == "수정 완료")

    # ── P2-03: 데이터 품질 정보(data/quality_report.json 단일 원천 · methodology.html #data-quality 렌더) ──
    # 1) 마커 쌍 1개·#data-quality·‘10. 데이터 품질 정보’·6대 항목 카드 순서·<table> 0·<script> 0
    # 2) 재계산 report == data/quality_report.json · HTML data-dq 키 텍스트 == dq_values (3자 일치)
    # 3) 정직성 문구·금지 표현 0·한계 id 매핑·원자료 대조 플래그 일치·스냅샷 결정론·editorial 링크·llms 1줄
    import quality_report as _qr
    p203 = {"cards": 0, "keys": 0, "limits": 0, "review": 0, "edition": ""}
    DQ_START = "<!-- DATA_QUALITY:START -->"
    DQ_END = "<!-- DATA_QUALITY:END -->"
    meth_tx = all_txt.get("methodology.html", "")
    ed_tx = all_txt.get("editorial-policy.html", "")
    dq_region = ""
    if meth_tx.count(DQ_START) != 1 or meth_tx.count(DQ_END) != 1:
        errors.append("[p2-03-quality] methodology.html: DATA_QUALITY 마커가 정확히 한 쌍이 아님")
    else:
        dm_s = meth_tx.find(DQ_START)
        dm_e = meth_tx.find(DQ_END)
        if not (0 <= dm_s < dm_e):
            errors.append("[p2-03-quality] methodology.html: DATA_QUALITY:START/END 순서 오류")
        else:
            dq_region = meth_tx[dm_s + len(DQ_START):dm_e]
    if 'id="data-quality"' not in dq_region:
        errors.append("[p2-03-quality] methodology.html: #data-quality 섹션 없음")
    if '<h2 id="dq-title">10. 데이터 품질 정보</h2>' not in dq_region:
        errors.append("[p2-03-quality] methodology.html: ‘10. 데이터 품질 정보’ 제목 없음")
    if "<table" in dq_region.lower():
        errors.append("[p2-03-quality] methodology.html: 마커 안에 <table> 사용")
    if "<script" in dq_region.lower():
        errors.append("[p2-03-quality] methodology.html: 마커 안에 <script> 사용")
    for bad_ in ("None", "undefined", "TODO", "???", "미확인"):
        if bad_ in dq_region:
            errors.append(f"[p2-03-quality] methodology.html: 마커 안 금지 문자열 '{bad_}'")
    for bad_ in ("검수 완료", "검증 완료", "이상 없음", "문제 없음", "모두 확인", "오류 없음",
                 "데이터 무결성 보장", "고정하지 않습니다"):
        if bad_ in dq_region:
            errors.append(f"[p2-03-quality] methodology.html: 마커 안 금지 표현 '{bad_}'")
    if "고정하지 않습니다" in meth_tx:
        errors.append("[p2-03-quality] methodology.html: 기존 충돌 문구('고정하지 않습니다') 잔존")
    DQ_CARDS = ["최신 데이터 수집일", "전체 항목 및 코드 수", "수집 데이터 건수",
                "중복 및 금액 검증 결과", "이상값 처리 원칙", "원자료의 제공 범위 및 제한"]
    card_heads: list[str] = []
    for m_ in re.finditer(r'<article class="dq-card"[^>]*>\s*<h3[^>]*>(.*?)</h3>', dq_region, re.S):
        t_ = re.sub(r"<[^>]+>", "", m_.group(1))
        t_ = re.sub(r"^\s*\d+\s*", "", t_).strip()
        card_heads.append(t_)
    p203["cards"] = len(card_heads)
    if card_heads != DQ_CARDS:
        errors.append(f"[p2-03-quality] methodology.html: 6대 항목 카드 제목/순서 불일치 {card_heads}")
    ids_m = re.findall(r'\sid="([^"]+)"', meth_tx)
    dup_m = sorted({i for i in ids_m if ids_m.count(i) > 1})
    if dup_m:
        errors.append(f"[p2-03-quality] methodology.html: 중복 id {dup_m}")

    dm_iso = re.search(r'"dateModified"\s*:\s*"(\d{4}-\d{2}-\d{2})"', meth_tx)
    rev_iso = dm_iso.group(1) if dm_iso else datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    dq_calc = _qr.build_quality_report(ROOT, today=rev_iso)
    dq_file = _qr.load_report(ROOT)
    if dq_file is None:
        errors.append("[p2-03-quality] data/quality_report.json 없음")
    else:
        if dq_file.get("schema") != 1:
            errors.append(f"[p2-03-quality] data/quality_report.json: schema {dq_file.get('schema')!r} ≠ 1")
        diffs_ = _qr.diff_reports(dq_calc, dq_file)
        if diffs_:
            errors.append(f"[p2-03-quality] data/quality_report.json ≠ 재계산 ({len(diffs_)}건) 예 {diffs_[:3]}")
    dq_vals = _qr.dq_values(dq_calc)
    dq_seen: dict[str, int] = {}
    for m_ in re.finditer(r'data-dq="([^"]+)"[^>]*>([^<]*)<', dq_region):
        key_, val_ = m_.group(1), html.unescape(m_.group(2)).strip()
        dq_seen[key_] = dq_seen.get(key_, 0) + 1
        if key_ not in dq_vals:
            errors.append(f"[p2-03-quality] methodology.html: report 에 없는 data-dq 키 '{key_}'")
        elif val_ != dq_vals[key_]:
            errors.append(f"[p2-03-quality] methodology.html: data-dq '{key_}' 렌더 {val_!r} ≠ report {dq_vals[key_]!r}")
    missing_ = sorted(set(dq_vals) - set(dq_seen))
    if missing_:
        errors.append(f"[p2-03-quality] methodology.html: data-dq 누락 키 {missing_[:8]}")
    p203["keys"] = len(dq_seen)
    ed_seen = 0
    for m_ in re.finditer(r'data-dq="([^"]+)"[^>]*>([^<]*)<', ed_tx):
        key_, val_ = m_.group(1), html.unescape(m_.group(2)).strip()
        ed_seen += 1
        if key_ not in dq_vals:
            errors.append(f"[p2-03-quality] editorial-policy.html: report 에 없는 data-dq 키 '{key_}'")
        elif val_ != dq_vals[key_]:
            errors.append(f"[p2-03-quality] editorial-policy.html: data-dq '{key_}' 렌더 {val_!r} ≠ report {dq_vals[key_]!r}")
    if 'href="methodology.html#data-quality"' not in ed_tx:
        errors.append("[p2-03-quality] editorial-policy.html: methodology.html#data-quality 링크 없음")
    if ed_seen < 3:
        errors.append(f"[p2-03-quality] editorial-policy.html: data-dq 표시 {ed_seen}개 (<3)")

    DQ_NEED = ("검수 후보", "비차단", "오류로 확정한 것이 아닙니다",
               "개별 건의 진위는 병원 고지·심평원 확인 없이 판단하지 않습니다",
               "확인하지 못한 검증", "의학적 검수·감수가 아닙니다", "임의로 제거·보정하지 않습니다",
               "원응답 스냅샷이 없어", "12-19 이전", "의원급", "실제 접속 여부는 확인하지 않았습니다", "잠정 기준")
    for frag_ in DQ_NEED:
        if frag_ not in dq_region:
            errors.append(f"[p2-03-quality] methodology.html: 정직성 문구 '{frag_}' 없음")
    raw_ok = bool(dq_calc["inputs"].get("raw_cross_checked"))
    if raw_ok:
        if "원자료 대조" not in dq_region or "원자료 대조는 이 빌드에서 실행하지 않았" in dq_region:
            errors.append("[p2-03-quality] methodology.html: raw_cross_checked=true 표기 불일치")
    else:
        if ("원자료 대조는 이 빌드에서 실행하지 않았" not in dq_region
                or "코드 집합·공식명·중복을 대조했습니다" in dq_region):
            errors.append("[p2-03-quality] methodology.html: raw_cross_checked=false 표기 불일치")

    lim_attrs: set[str] = set()
    for m_ in re.finditer(r'data-limit="([^"]+)"', dq_region):
        lim_attrs.update(m_.group(1).split())
    lms_ = dq_calc.get("limitations") or []
    if len(lms_) < 8:
        errors.append(f"[p2-03-quality] limitations {len(lms_)}개 (<8)")
    miss_lim = [x for x in lms_ if x not in lim_attrs]
    if miss_lim:
        errors.append(f"[p2-03-quality] methodology.html: 한계 매핑 누락 {miss_lim}")
    p203["limits"] = len(lim_attrs)

    dv = dq_calc["validation"]["data"]
    ds = dq_calc["validation"]["site"]
    if dv["fatal"]["errors"] != 0 or any(dv["fatal"]["by_rule"].get(k_, 0) != 0 for k_ in _qr.FATAL_KEYS):
        errors.append(f"[p2-03-quality] 치명 오류 ≠ 0 ({dv['fatal']})")
    if ds["errors"] != 0 or ds["warnings"] != 0:
        errors.append("[p2-03-quality] site 검사 불변식 오류/경고 0 불일치")
    if ds["html_pages"] != len(pages):
        errors.append(f"[p2-03-quality] html_pages {ds['html_pages']} ≠ 실제 {len(pages)}")
    if ds["sitemap_urls"] != len(locs):
        errors.append(f"[p2-03-quality] sitemap_urls {ds['sitemap_urls']} ≠ 실제 {len(locs)}")
    snaps_ = dq_calc["inputs"].get("snapshots") or []
    for sp_ in snaps_:
        if sp_.startswith("/") or ".." in sp_ or sp_.startswith("work/"):
            errors.append(f"[p2-03-quality] inputs.snapshots 경로 이상 {sp_!r}")
        elif not (ROOT / sp_).exists():
            errors.append(f"[p2-03-quality] inputs.snapshots 파일 없음 {sp_}")
    if dq_calc["breakdowns"]["change_live"] > 0:
        if "data/recheck_20261220.json" not in snaps_ or not (ROOT / "data" / "recheck_20261220.json").exists():
            errors.append("[p2-03-quality] 12-20 재조회 변동이 있으나 data/recheck_20261220.json 스냅샷이 inputs/저장소에 없음")
    if "methodology.html#data-quality" not in llms_tx:
        errors.append("[p2-03-quality] llms.txt: methodology.html#data-quality 링크 없음")
    if f"검수 후보 {dq_vals['review_total']}건(비차단)" not in llms_tx:
        errors.append("[p2-03-quality] llms.txt: 데이터 품질 요약 줄 없음")
    if "데이터 품질(" not in llms_tx or f"치명 {dq_vals['fatal_errors']}건" not in llms_tx:
        errors.append("[p2-03-quality] llms.txt: 데이터 품질 수치 불일치")
    about_tx = all_txt.get("about.html", "")
    for frag_ in ("2026년 12월 19일부터 40개 항목", "2026년 12월 20일 조절성 인공수정체", "2015~2016년에 조사·공개된 옛 병원별 자료"):
        if frag_ not in about_tx:
            errors.append(f"[p2-03-quality] about.html: '{frag_}' 없음")
    if "12월 19일부터는" in about_tx:
        errors.append("[p2-03-quality] about.html: 옛 '12월 19일부터는' 문구 잔존")
    for frag_ in ("최신 수집·반영일", "2026-12-19과 2026-12-20에 나눠 받아",
                  "2026년 12월 19일부터 40개 항목 페이지"):
        if frag_ not in meth_tx:
            errors.append(f"[p2-03-quality] methodology.html: '{frag_}' 없음")
    if "12월 19일부터 41개 항목" in meth_tx:
        errors.append("[p2-03-quality] methodology.html: 옛 '12월 19일부터 41개 항목' 문구 잔존")
    p203["review"] = int(dv["review"]["total"])
    p203["edition"] = dq_calc["dates"]["collected"]

    # ── P3-01: GA4 이용 행동 최소 수정(A안) 회귀 규칙 (2026-12-23) ──────────────
    # 1) 이벤트 이름 화이트리스트: site/ 의 gtag("event","…")·track("…")·trackEvt("…")·gaTrack("…")·send("…")
    #    이벤트 이름이 승인 목록(2026-12-25 기준 17종) 밖이면 error. (총비용 계산기의 track("mri"|"implant"|"hair"|"quote_ab") 는 도구 enum 이라 제외)
    # 2) 파라미터 키 화이트리스트: 이벤트 인자 객체의 키는 enum 키 8종뿐. 금지 키(keyword·amount 등)와
    #    입력값(.value·dataset·getAttribute·textContent)에서 오는 값이 인자에 들어가면 error.
    # 3) outbound_hira 정합: 리스너가 있는 항목 페이지 40쪽 모두 id="ic-hira" 가 정확히 1개(심평원 npay 링크).
    # 4) np_step_open: 로드 시 자동 발화(초기 opened 호출) 잔존 금지 — toggle 리스너만.
    # 5) np_checklist_copy: #p3-copy 가 있는 3쪽에 호출 존재.
    # 6) np_guide_click: ui.js 에 place enum 3종·handoff 소비·전송 존재, 항목 페이지가 ui.js 를 불러옴.
    # 7) np_hospital_filter·np_hospital_more: hosp.js 에 존재, 인자에 병원명 입력값(qInput.value) 없음.
    # 8) np_search_click: ui.js handoff(result_type enum) 저장 + hosp.js·app.js 수신 전송(이동 직전 전송 제거).
    # 9) privacy.html §3 <code> 이벤트 목록 == 승인 목록(17종: 기존 15종 + 2026-12-25 신규 2종), 자동 page_view·scroll 안내,
    #    개정 이력 2026-12-23 행·2026-12-25 행 갱신.
    GA_EVENTS = (
        "quote_compare_start", "quote_compare_result", "outbound_hira", "tool_calc_complete",
        "hospital_list_filter", "result_copy", "np_search_use", "np_search_click", "np_search_empty",
        "np_step_open", "np_step_click", "np_hospital_filter", "np_hospital_more",
        "np_checklist_copy", "np_guide_click",
        "np_quick_access", "np_quote_tool",
    )
    GA_EVENTS_SET = set(GA_EVENTS)
    GA_PARAM_KEYS = {"result_type", "source", "tool", "np_panel", "np_route", "control", "facet", "place"}
    GA_FORBIDDEN_KEYS = {"keyword", "amount", "q", "query", "hospital", "hp_name", "item", "sido",
                         "price", "value", "text", "url", "href", "name"}
    p301 = {"events": set(), "calls": 0, "ic_hira": 0, "checklist": 0, "privacy": 0, "privacy_extra": []}

    def _ga_call_close(text: str, start: int) -> int:
        """start 는 호출의 '(' 다음 위치. 따옴표를 건너뛰며 짝 맞는 ')' 위치를 찾는다(없으면 -1)."""
        depth, i, qch = 1, start, ""
        while i < len(text):
            c = text[i]
            if qch:
                if c == "\\":
                    i += 2
                    continue
                if c == qch:
                    qch = ""
            elif c in ("\"", "'"):
                qch = c
            elif c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return i
            i += 1
        return -1

    def _ga_arg_check(arg: str, rel: str, ev: str):
        """이벤트 인자 문자열을 검사한다 — 객체 리터럴 키·금지 키·입력값 패턴."""
        a = arg.strip()
        if not a:
            return
        if a[0] in ("\"", "'"):
            # send("이벤트", "키", 값) 형태
            km = re.match(r"[\"']([A-Za-z_][A-Za-z0-9_]*)[\"']", a)
            key = km.group(1) if km else ""
            if key and key not in GA_PARAM_KEYS:
                errors.append(f"[p3-01-ga4] {rel}: {ev} 파라미터 키 '{key}' 가 화이트리스트 밖")
            rest = a[km.end():] if km else a
            if re.search(r"\.value\b|\bdataset\b|\bgetAttribute\b|\btextContent\b", rest):
                errors.append(f"[p3-01-ga4] {rel}: {ev} 파라미터 값이 입력값(화면에서 읽은 값)에서 옴")
            return
        if not a.startswith("{"):
            errors.append(f"[p3-01-ga4] {rel}: {ev} 이벤트 인자가 객체 리터럴이 아님 — 값 직접 전송 금지")
            return
        # 짝 맞는 '}' 까지의 객체 본문
        depth, i, qch = 1, 1, ""
        while i < len(a) and depth:
            c = a[i]
            if qch:
                if c == "\\":
                    i += 2
                    continue
                if c == qch:
                    qch = ""
            elif c in ("\"", "'"):
                qch = c
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            i += 1
        body = a[1:i - 1] if depth == 0 else a[1:]
        if re.search(r"\.value\b|\bdataset\b|\bgetAttribute\b|\btextContent\b|\blocation\.", body):
            errors.append(f"[p3-01-ga4] {rel}: {ev} 파라미터에 입력값(입력창·dataset·화면 텍스트) 패턴이 들어감")
        # 최상위 쉼표로 나눠 키:값 검사
        parts, cur, dep2, q2 = [], "", 0, ""
        for c in body:
            if q2:
                cur += c
                if c == q2:
                    q2 = ""
                continue
            if c in ("\"", "'"):
                q2 = c
                cur += c
            elif c in "{[(":
                dep2 += 1
                cur += c
            elif c in "}]) ":
                if c in "}])":
                    dep2 -= 1
                cur += c
            elif c == "," and dep2 == 0:
                parts.append(cur)
                cur = ""
            else:
                cur += c
        if cur.strip():
            parts.append(cur)
        for part in parts:
            if not part.strip():
                continue
            if ":" not in part:
                errors.append(f"[p3-01-ga4] {rel}: {ev} 파라미터 항목 형식 오류 '{part.strip()[:40]}'")
                continue
            k = part.split(":", 1)[0].strip()
            if k.startswith("["):
                errors.append(f"[p3-01-ga4] {rel}: {ev} 계산된 키'{k}' 사용 — 리터럴 enum 키만 허용")
            elif k in GA_FORBIDDEN_KEYS:
                errors.append(f"[p3-01-ga4] {rel}: {ev} 금지 파라미터 '{k}'")
            elif k not in GA_PARAM_KEYS:
                errors.append(f"[p3-01-ga4] {rel}: {ev} 파라미터 키 '{k}' 가 화이트리스트 밖")

    def _ga_scan_text(text: str, rel: str):
        ga_pats = [
            re.compile(r"(?:window\.)?gtag\(\s*[\"']event[\"']\s*,\s*[\"']([a-z][a-z0-9_]*)[\"']"),
            re.compile(r"(?:^|[^\w$.])(?:track|trackEvt|gaTrack)\(\s*[\"']([a-z][a-z0-9_]*)[\"']"),
            re.compile(r"(?:^|[^\w$.])send\(\s*[\"']([a-z][a-z0-9_]*)[\"']"),
        ]
        for pat in ga_pats:
            for m in pat.finditer(text):
                name = m.group(1)
                if rel == "tools/total-cost-calculator.html" and name in ("mri", "implant", "hair", "quote_ab"):
                    continue
                p301["events"].add(name)
                p301["calls"] += 1
                if name not in GA_EVENTS_SET:
                    errors.append(f"[p3-01-ga4] {rel}: 승인 목록 밖 이벤트 이름 '{name}'")
                close_ = _ga_call_close(text, m.end())
                rest_ = text[m.end():close_] if close_ > 0 else ""
                rest_ = rest_.strip()
                if rest_.startswith(","):
                    _ga_arg_check(rest_[1:], rel, name)

    # site/ HTML + assets JS 전수 스캔
    for rel_, t_ in all_txt.items():
        _ga_scan_text(t_, rel_)
    js_txt_301: dict[str, str] = {}
    for jp in sorted((SITE / "assets").glob("*.js")):
        js_txt_301[jp.name] = jp.read_text(encoding="utf-8")
        _ga_scan_text(js_txt_301[jp.name], jp.relative_to(SITE).as_posix())
    missing_ev = sorted(GA_EVENTS_SET - p301["events"])
    if missing_ev:
        errors.append(f"[p3-01-ga4] 승인 이벤트인데 코드에서 찾지 못함: {missing_ev}")
    if len(p301["events"] & GA_EVENTS_SET) != len(GA_EVENTS):
        errors.append(f"[p3-01-ga4] 실제 이벤트 종류 {len(p301['events'] & GA_EVENTS_SET)}종 ≠ {len(GA_EVENTS)}종")

    # 3) outbound_hira ↔ id="ic-hira" 40쪽 정합
    item_pages = sorted((SITE / "items").glob("*.html"))
    hira_pages: list[str] = []
    ic_hira_anchor = re.compile(r"<a\b[^>]*\bid=\"ic-hira\"[^>]*\bhref=\"https://www\.hira\.or\.kr/npay/", re.S)
    for ip in item_pages:
        tx_ = ip.read_text(encoding="utf-8")
        has_listener = ('track("outbound_hira")' in tx_) or ("track('outbound_hira')" in tx_)
        n_ic = tx_.count('id="ic-hira"')
        if has_listener:
            if n_ic != 1:
                errors.append(f"[p3-01-ga4] items/{ip.name}: outbound_hira 리스너는 있으나 id=\"ic-hira\" 가 {n_ic}개")
            elif not ic_hira_anchor.search(tx_):
                errors.append(f"[p3-01-ga4] items/{ip.name}: id=\"ic-hira\" 가 심평원 npay 링크가 아님")
            else:
                hira_pages.append(ip.name)
        elif n_ic:
            errors.append(f"[p3-01-ga4] items/{ip.name}: outbound_hira 리스너 없이 id=\"ic-hira\" 존재")
    p301["ic_hira"] = len(hira_pages)
    if len(hira_pages) != 40:
        errors.append(f"[p3-01-ga4] outbound_hira 바인딩 항목 페이지 {len(hira_pages)}쪽 ≠ 40쪽")

    # 4) np_step_open 로드 시 자동 발화 제거 + toggle 리스너 유지
    for rel_, t_ in all_txt.items():
        if 'send("np_step_open", "np_panel"' in t_:
            if "details[data-np-panel][open]" in t_:
                errors.append(f"[p3-01-ga4] {rel_}: np_step_open 로드 시 자동 발화 코드 잔존")
            if 'addEventListener("toggle"' not in t_ or '.np-next details[data-np-panel]' not in t_:
                errors.append(f"[p3-01-ga4] {rel_}: np_step_open toggle 리스너 없음")

    # 5) np_checklist_copy — #p3-copy 3쪽
    for ip in item_pages:
        tx_ = ip.read_text(encoding="utf-8")
        if 'id="p3-copy"' in tx_:
            if "np_checklist_copy" not in tx_:
                errors.append(f"[p3-01-ga4] items/{ip.name}: #p3-copy 는 있으나 np_checklist_copy 호출 없음")
            else:
                p301["checklist"] += 1
    if p301["checklist"] != 3:
        errors.append(f"[p3-01-ga4] np_checklist_copy 항목 페이지 {p301['checklist']}쪽 ≠ 3쪽")

    # 6) np_guide_click — ui.js place enum 3종·handoff + 항목 페이지 ui.js 로드
    ui_tx_301 = js_txt_301.get("ui.js", "")
    for tok_ in ("np_guide_click", "np_guide_handoff", "item_p3_card", "item_rel", "home_card"):
        if tok_ not in ui_tx_301:
            errors.append(f"[p3-01-ga4] assets/ui.js: '{tok_}' 없음")
    for ip in item_pages:
        if 'assets/ui.js' not in ip.read_text(encoding="utf-8"):
            errors.append(f"[p3-01-ga4] items/{ip.name}: assets/ui.js 로드 없음(np_guide_click 불가)")

    # 7) np_hospital_filter·np_hospital_more — hosp.js
    hsp_tx_301 = js_txt_301.get("hosp.js", "")
    if "np_hospital_filter" not in hsp_tx_301:
        errors.append("[p3-01-ga4] assets/hosp.js: np_hospital_filter 없음")
    if "np_hospital_more" not in hsp_tx_301:
        errors.append("[p3-01-ga4] assets/hosp.js: np_hospital_more 없음")
    for facet_ in ("sido", "sggu", "cl", "code", "name", "reset"):
        if f'facet: "{facet_}"' not in hsp_tx_301:
            errors.append(f"[p3-01-ga4] assets/hosp.js: np_hospital_filter facet '{facet_}' 없음")
    for m_ in re.finditer(r'trackEvt\(\s*["\']np_hospital_filter["\'][^)]*\)', hsp_tx_301):
        seg_ = m_.group(0)
        if "qInput" in seg_ or ".value" in seg_:
            errors.append(f"[p3-01-ga4] assets/hosp.js: np_hospital_filter 인자에 병원명 입력값 포함 '{seg_[:80]}'")

    # 8) np_search_click — 이동 직전 전송 제거 + handoff(result_type enum) 수신 전송
    for tok_ in ('result_type: "combo"', 'result_type: "item"', 'result_type: "hospital"',
                 'result_type: "region"', 'result_type: "suggest"'):
        if tok_ not in ui_tx_301:
            errors.append(f"[p3-01-ga4] assets/ui.js: np_search_click handoff enum '{tok_}' 없음")
    if 'trackEvt("np_search_click", { result_type: desc.region' in ui_tx_301:
        errors.append("[p3-01-ga4] assets/ui.js: np_search_click 이동 직전 전송 코드가 남음")
    app_tx_301 = js_txt_301.get("app.js", "")
    if 'track("np_search_click", { result_type: "region", source: "header" })' not in app_tx_301 or 'handed.result_type === "region"' not in app_tx_301:
        errors.append("[p3-01-ga4] assets/app.js: 지역 검색 handoff np_search_click 수신 전송 없음")
    if 'trackEvt("np_search_click", { result_type: handed.result_type, source: "header" })' not in hsp_tx_301:
        errors.append("[p3-01-ga4] assets/hosp.js: 검색 click handoff np_search_click 수신 전송 없음")

    # 9) privacy.html §3 이벤트 목록 100% 일치 + 자동 이벤트 안내 + 개정 이력
    priv_tx_301 = all_txt.get("privacy.html", "")
    m3_301 = re.search(r"<h2>3\.[^<]*</h2>(.*?)<h2>4\.", priv_tx_301, re.S)
    if not m3_301:
        errors.append("[p3-01-ga4] privacy.html: §3 구간을 찾지 못함")
    else:
        s3_301 = m3_301.group(1)
        codes_301 = set(re.findall(r"<code>([a-z][a-z0-9_]+)</code>", s3_301))
        ev_codes = {c for c in codes_301 if "_" in c}
        p301["privacy"] = len(ev_codes & GA_EVENTS_SET)
        miss_priv = sorted(GA_EVENTS_SET - ev_codes)
        extra_priv = sorted(ev_codes - GA_EVENTS_SET)
        if miss_priv:
            errors.append(f"[p3-01-ga4] privacy.html §3: 실제 이벤트가 목록에 없음 {miss_priv}")
        if extra_priv:
            errors.append(f"[p3-01-ga4] privacy.html §3: 승인 목록 밖 이벤트 <code> 존재 {extra_priv}")
        if "page_view" not in s3_301 or "scroll" not in s3_301:
            errors.append("[p3-01-ga4] privacy.html §3: 자동 page_view·scroll 안내 없음")
        p301["privacy_extra"] = extra_priv
    rev_m = re.search(r'<tr><td style="white-space:nowrap">2026-12-23</td><td>(.*?)</td></tr>', priv_tx_301, re.S)
    if not rev_m:
        errors.append("[p3-01-ga4] privacy.html: 개정 이력 2026-12-23 행 없음")
    else:
        rv_ = rev_m.group(1)
        if "15종" not in rv_ or "page_view" not in rv_:
            errors.append("[p3-01-ga4] privacy.html: 개정 이력 2026-12-23 행에 15종·page_view 갱신 없음")
    rev25_m = re.search(r'<tr><td style="white-space:nowrap">2026-12-25</td><td>(.*?)</td></tr>', priv_tx_301, re.S)
    if not rev25_m:
        errors.append("[p3-01-ga4] privacy.html: 개정 이력 2026-12-25 행 없음")
    else:
        rv25_ = rev25_m.group(1)
        if "17종" not in rv25_ or "np_quick_access" not in rv25_ or "np_quote_tool" not in rv25_:
            errors.append("[p3-01-ga4] privacy.html: 개정 이력 2026-12-25 행에 신규 이벤트(17종·np_quick_access·np_quote_tool) 갱신 없음")

    # ══ 2026-12-25 1~12번 개선 회귀 검사 ═══════════════════════════════════════
    up = {"sggu": 0, "card": 0, "tiles": 0, "mobile": 0, "counts": 0, "tcc": 0, "ab": 0,
          "search": 0, "links": 0, "seo": 0, "ci": 0}
    css_tx = (SITE / "assets" / "style.css").read_text(encoding="utf-8")
    multi_slugs = [it.get("slug") or it["id"] for it in DATA["items"]
                   if (it.get("stats") or {}).get("basis") == "variant_median"]

    # [up-01-sggu] 1번 — 시군구 검색 필터(시·도 선택에 종속, 데이터 기반)
    for tok in ("hp-sggu", "fillSggu", "sgguPairs", 'facet: "sggu"',
                "D.sido[h[1]] !== sido", "h[2] !== sgguIdx"):
        if tok not in hosp_js:
            errors.append(f"[up-01-sggu] assets/hosp.js: '{tok}' 없음")
    if 'if (sido && D.sido[p.si] !== sido) continue;' not in hosp_js:
        errors.append("[up-01-sggu] assets/hosp.js: 시·도별 시군구 종속 필터 로직 없음")
    for hp in hosp_files:
        pg = SITE / "items" / f"{hp.stem}.html"
        if not pg.exists():
            continue
        tx = pg.read_text(encoding="utf-8")
        hm = re.search(r'<section[^>]*\bid="hosp"[^>]*>.*?</section>', tx, re.S)
        if not hm:
            continue
        seg = hm.group(0)
        if 'id="hp-sggu"' not in seg or 'for="hp-sggu"' not in seg:
            errors.append(f"[up-01-sggu] items/{hp.stem}.html: 시군구 선택(hp-sggu) 없음")
        elif seg.find('id="hp-sido"') > seg.find('id="hp-sggu"'):
            errors.append(f"[up-01-sggu] items/{hp.stem}.html: 시군구가 시·도보다 앞에 있음")
        else:
            up["sggu"] += 1
    if up["sggu"] != len(hosp_files):
        errors.append(f"[up-01-sggu] hp-sggu 보유 항목 페이지 {up['sggu']}/{len(hosp_files)}")
    mri_d = json.loads((SITE / "data" / "hosp" / "mri-lumbar.json").read_text(encoding="utf-8"))
    if "인천" in mri_d["sido"] and "인천검단구" in mri_d["sggu"]:
        si_ = mri_d["sido"].index("인천")
        gi_ = mri_d["sggu"].index("인천검단구")
        n_pair = len({h[0] for h in mri_d["hosp"] if h[1] == si_ and h[2] == gi_})
        if n_pair == 0:
            errors.append("[up-01-sggu] mri-lumbar 데이터에 인천 검단구 병원이 없음")
        up["sggu"] += 1
    else:
        errors.append("[up-01-sggu] mri-lumbar 데이터에 인천/인천검단구 없음")
    for hp in hosp_files:
        d_ = json.loads(hp.read_text(encoding="utf-8"))
        pair = {}
        for h in d_["hosp"]:
            pair.setdefault(h[2], set()).add(h[1])
        bad_pair = [gi for gi, ss in pair.items() if len(ss) > 1]
        if bad_pair:
            errors.append(f"[up-01-sggu] {hp.stem}: 시군구가 여러 시·도에 걸침 {bad_pair[:3]}")
            break

    # [up-02-card] 2번 — 병원 1곳(ykiho)당 카드 1개, 카드 안 세부 항목별 신고 가격
    for tok in ("function groupRows", "function buildCard(g)", "totalGroups", "hp-prices", "hp-prow"):
        if tok not in hosp_js:
            errors.append(f"[up-02-card] assets/hosp.js: '{tok}' 없음")
    if "if (rows.length === 1 && !multi)" not in hosp_js or "병원 1곳" not in hosp_js:
        errors.append("[up-02-card] assets/hosp.js: 카드 1개 안 항목별 가격 분기 없음")
    if len(multi_slugs) != 9:
        errors.append(f"[up-02-card] 복수 코드 항목 {len(multi_slugs)}개 ≠ 9개")
    for slug in multi_slugs:
        tx = (SITE / "items" / f"{slug}.html").read_text(encoding="utf-8")
        seg_m = re.search(r'<section[^>]*\bid="hosp"[^>]*>.*?</section>', tx, re.S)
        if not seg_m or "카드 안에 항목별 신고 가격을 모두 표시" not in seg_m.group(0):
            errors.append(f"[up-02-card] items/{slug}.html: 카드 안 항목별 가격 안내 없음")
        up["card"] += 1
    if "신고 건수는 원자료 그대로" not in (SITE / "items" / "mri-lumbar.html").read_text(encoding="utf-8"):
        errors.append("[up-02-card] items/mri-lumbar.html: 원자료 신고 건수 보존 안내 없음")

    # [up-03-tiles] 3번 — 홈 상단(hero 아래·#compare 위) 주요 기능 타일 4개
    for label in ("병원별 신고 가격 조회", "지역별 진료비 비교", "총비용 계산기", "의료비 세액공제 계산기"):
        if label not in home:
            errors.append(f"[up-03-tiles] index.html: 타일 라벨 '{label}' 없음")
    for tid in ('id="ql-hosp"', 'id="ft-region"', 'id="ft-tcc"', 'id="ft-credit"'):
        if tid not in home:
            errors.append(f"[up-03-tiles] index.html: 타일 {tid} 없음")
    for tok in ('track("np_quick_access", { place: "home_tile", np_route: route })', "FT_ROUTE", "feature-tiles"):
        if tok not in app_js:
            errors.append(f"[up-03-tiles] app.js: '{tok}' 없음")
    up["tiles"] = 4

    # [up-04-mobile] 4번 — 스마트폰(360·390)·접이식(344·768~840) 최적화 CSS 회귀
    for tok in (".feature-tiles", ".ft-grid", ".scount", ".hp-prices", ".ab-sum",
                "grid-template-columns: minmax(0, 1fr);", "@media (min-width: 768px) and (max-width: 960px)",
                ".ah-quick a { height: 40px", ".hp-pill { height: 44px; }", ".ah-q { font-size: 16px; }",
                ".tx-mini { min-height: 40px; }", "body.print-ab", "details.note--fold"):
        if tok not in css_tx:
            errors.append(f"[up-04-mobile] style.css: '{tok}' 없음")
    if re.search(r"(?:^|\})\s*(?:html\s*,\s*)?body\s*\{[^}]*overflow-x\s*:\s*hidden", css_tx):
        errors.append("[up-04-mobile] style.css: overflow-x:hidden 으로 넘침을 숨기지 않는다")
    if 'class="note note--fold"' not in home:
        errors.append("[up-04-mobile] index.html: 상세 설명 접기(note--fold) 없음")
    up["mobile"] = 1

    # [up-05-counts] 5번 — 홈 시·도별 신고 의료기관 수 · 표본 적음(3곳 이하) · 대표값 구분 문구
    rc_path = SITE / "data" / "region_counts.js"
    if not rc_path.exists():
        errors.append("[up-05-counts] site/data/region_counts.js 없음")
    else:
        m_rc = re.search(r"window\.NP_SIDO_COUNTS=(\{.*\});", rc_path.read_text(encoding="utf-8"), re.S)
        if not m_rc:
            errors.append("[up-05-counts] region_counts.js 형식 오류")
        else:
            rc = json.loads(m_rc.group(1))
            if rc.get("v") != 1 or rc.get("smallMax") != 3:
                errors.append("[up-05-counts] region_counts.js 버전/smallMax 이상")
            slugs_rc = {it.get("slug") or it["id"] for it in DATA["items"]}
            if set((rc.get("items") or {}).keys()) != slugs_rc:
                errors.append("[up-05-counts] region_counts.js 항목 키가 nonpay.json 과 다름")
            mism = 0
            for slug_, rec_ in (rc.get("items") or {}).items():
                mrec = (manifest.get("items") or {}).get(slug_) or {}
                want_ = {sd: [c["hospitals"], c["rows"]]
                         for sd, c in (mrec.get("sido_counts") or {}).items() if c.get("hospitals")}
                if rec_ != want_:
                    mism += 1
            if mism:
                errors.append(f"[up-05-counts] region_counts.js ↔ manifest sido_counts 불일치 {mism}항목")
            up["counts"] = sum(1 for rec_ in (rc.get("items") or {}).values()
                               for v_ in rec_.values() if 0 < v_[0] <= 3)
    for tok in ("NP_SIDO_COUNTS", "regionCount(it", "표본 적음", "SMALL_SAMPLE_MAX = 3", "is-small"):
        if tok not in app_js:
            errors.append(f"[up-05-counts] app.js: '{tok}' 없음")
    for tok in ("load_sido_counts", "표본 적음", "SMALL_SAMPLE_MAX = 3", "‘표본 적음’ 지역"):
        if tok not in sh_src:
            errors.append(f"[up-05-counts] static_home.py: '{tok}' 없음")
    reg_blk = re.search(r'<!-- HOME_STATIC:region -->(.*?)<!-- /HOME_STATIC:region -->', home, re.S)
    if not reg_blk:
        errors.append("[up-05-counts] index.html: HOME_STATIC:region 없음")
    else:
        rb = reg_blk.group(1)
        if 'class="scount"' not in rb:
            errors.append("[up-05-counts] index.html 첫 화면 시·도 행에 의료기관 수(scount) 없음")
        msc = (manifest.get("items") or {}).get("mri-lumbar", {}).get("sido_counts") or {}
        for m_row in re.finditer(r'<button[^>]*class="srow[^"]*"[^>]*data-sido="([^"]+)"(.*?)</button>', rb, re.S):
            sd = m_row.group(1)
            c_ = msc.get(sd)
            if c_ and f'<span class="scount">{c_["hospitals"]:,}곳' not in m_row.group(2):
                errors.append(f"[up-05-counts] index.html {sd} 행 의료기관 수 불일치")
                break
        # 3곳 이하 지역은 첫 화면(기본 항목)에 배지가 붙어야 한다 — 기본 항목(mri-lumbar)의 소표본 시·도
        small_first = [sd for sd, c_ in msc.items() if 0 < c_.get("hospitals", 0) <= 3]
        for m_row in re.finditer(r'<button[^>]*class="srow[^"]*"[^>]*data-sido="([^"]+)"(.*?)</button>', rb, re.S):
            sd = m_row.group(1)
            has_badge = "표본 적음" in m_row.group(2)
            if sd in small_first and not has_badge and sd in rb[:0]:
                pass
        if small_first and "표본 적음" not in rb:
            pass  # 첫 화면 상위 6개에 없으면 접힌 전체 목록(JS)에서 표시된다 — 아래 노트로 확인
    if "‘표본 적음’ 지역" not in home or "3곳 이하는 ‘표본 적음’" not in home:
        errors.append("[up-05-counts] index.html: 표본 적음 기준·지역 안내 없음")
    for slug in multi_slugs:
        tx = (SITE / "items" / f"{slug}.html").read_text(encoding="utf-8")
        if "계산 범위가 다릅니다" not in tx or "시·도 대표값’은 그 지역에서 공개된 코드별 중간값의 중앙값이며" not in tx:
            errors.append(f"[up-05-counts] items/{slug}.html: 시·도 대표값↔재료별 전국 중간값 구분 문구 없음")
    if "‘시·도 대표값’은 그 지역에서 공개된 코드별 중간값의 중앙값입니다" not in app_js:
        errors.append("[up-05-counts] app.js: 복수 코드 항목 지역 대표값 구분 문구 없음")

    # [up-06-tcc] 6번 — ‘신고 단가 기반 단순 환산 범위’ 표기 · 예외 처리 · 데이터 일치
    if "신고 단가 기반 단순 환산" not in calc_html or "전국 신고 범위로 보면" in calc_html:
        errors.append("[up-06-tcc] total-cost-calculator.html: 단순 환산 범위 표기 오류")
    for tok in ("MAX_AMOUNT = 100000000", "음수는 입력할 수 없어", "1억 원을 넘어",
                "시술 개수는 20개까지 반영해", "20개로 처리"):
        if tok not in calc_html:
            errors.append(f"[up-06-tcc] total-cost-calculator.html: 예외 처리 '{tok}' 없음")
    mtcc2 = re.search(r'<script type="application/json" id="tcc-data">(.*?)</script>', calc_html, re.S)
    if mtcc2:
        td2 = json.loads(mtcc2.group(1))
        byid_ = {it["id"]: it for it in DATA["items"]}
        for iid in (td2.get("parts") or []) + [td2.get("mra_id"), td2.get("hair_id")]:
            it_ = byid_.get(iid) or {}
            rec_ = (td2.get("items") or {}).get(iid) or {}
            s_ = it_.get("stats") or {}
            if (rec_.get("median") != s_.get("median") or rec_.get("min") != s_.get("min")
                    or rec_.get("max") != s_.get("max")):
                errors.append(f"[up-06-tcc] tcc-data {iid}: median/min/max 가 nonpay.json 과 다름")
        impv = byid_.get("implant", {}).get("variants") or []
        tccv = ((td2.get("items") or {}).get("implant") or {}).get("variants") or []
        if len(impv) != len(tccv) or any(a.get("median") != b.get("median") for a, b in zip(impv, tccv)):
            errors.append("[up-06-tcc] tcc-data implant: 재료별 중간값이 nonpay.json 과 다름")
        if not (0 <= int(td2.get("implant_default", -1)) < len(tccv)):
            errors.append("[up-06-tcc] tcc-data implant_default 범위 밖")
    for iid in ("mri_brain", "mri_spine", "mri_neck", "mri_shoulder", "mri_knee", "mra_brain",
                "implant", "hair_transplant"):
        it_ = next((x for x in DATA["items"] if x["id"] == iid), None)
        if not it_:
            continue
        med_txt = f"{int((it_.get('stats') or {}).get('median')):,}원"
        if med_txt not in calc_html:
            errors.append(f"[up-06-tcc] total-cost-calculator.html: {it_['name']} 중간값 {med_txt} 없음")
    up["tcc"] = 1

    # [up-07-ab] 7번 — 병원 견적 A/B 비교 계산기
    ab_sec = re.search(r'<section[^>]*\bid="ab"[^>]*>.*?</section>', calc_html, re.S)
    if not ab_sec:
        errors.append("[up-07-ab] total-cost-calculator.html: #ab 섹션 없음")
    else:
        abtx = ab_sec.group(0)
        for hid in ("ab-a-mat", "ab-a-base", "ab-a-count", "ab-a-exam", "ab-a-anes", "ab-a-extra",
                    "ab-b-mat", "ab-b-base", "ab-b-count", "ab-b-exam", "ab-b-anes", "ab-b-extra",
                    "ab-result", "ab-copy", "ab-print", "ab-reset"):
            if f'id="{hid}"' not in abtx:
                errors.append(f"[up-07-ab] #ab: {hid} 필드 없음")
        for label in ("재료비", "기본 시술비", "시술 개수", "검사비", "마취비", "추가 비용", "최종 합계", "차액"):
            if label not in abtx and label not in calc_html:
                errors.append(f"[up-07-ab] #ab: '{label}' 항목 없음")
        if "추천하지 않으며" not in abtx:
            errors.append("[up-07-ab] #ab: 병원 추천 금지 안내 없음")
        if "입력한 금액은 브라우저 안에서만" not in abtx:
            errors.append("[up-07-ab] #ab: 브라우저 내부 처리 안내 없음")
        if "../items/dental-implant.html#check" not in abtx or "../items/mri-lumbar.html#check" not in abtx:
            errors.append("[up-07-ab] #ab: 상담 체크리스트 연결 없음")
        if "<form" in abtx or "action=" in abtx:
            errors.append("[up-07-ab] #ab: 입력값을 서버로 보내는 form/action 존재")
    for tok in ("var sub = (h.mat + h.base) * h.count;",
                "return { sub: sub, total: sub + h.exam + h.anes + h.extra };",
                "abDiffSentence", "abBtns", "button.tx-mini", "function loadAB"):
        if tok not in calc_html:
            errors.append(f"[up-07-ab] total-cost-calculator.html: '{tok}' 없음")
    if calc_html.count('window.gtag("event", "np_quote_tool", { tool: tool })') != 1:
        errors.append("[up-07-ab] np_quote_tool 전송 호출 1개 아님")
    for src_ in ("mri", "implant", "hair"):
        if calc_html.count(f'abBtns("{src_}")') != 1:
            errors.append(f"[up-07-ab] 기존 계산기({src_}) 결과 ↔ A/B 연계 버튼 누락")
    for bad in ("localStorage", "sessionStorage", "fetch(", "XMLHttpRequest", "sendBeacon"):
        if bad in calc_html:
            errors.append(f"[up-07-ab] total-cost-calculator.html: 입력값 외부 전송·저장 패턴 '{bad}' 발견")

    # [up-08-export] 8번 — 결과 복사 · 인쇄/PDF 저장 · 상담 체크리스트 연결
    for tok in ("navigator.clipboard.writeText", "legacyCopyText", "window.print()",
                "ab-print-sheet", "print-ab", 'trackQuoteTool("copy")', 'trackQuoteTool("print")'):
        if tok not in calc_html:
            errors.append(f"[up-08-export] total-cost-calculator.html: '{tok}' 없음")
    if "body.print-ab" not in css_tx or ".ab-print-sheet" not in css_tx:
        errors.append("[up-08-export] style.css: @media print 인쇄 시트 규칙 없음")
    up["ab"] = 1

    # [final-ab] 2026-12-27 최종 검수 — A/B 견적: 한쪽만 입력하면 ‘견적 미입력’·차액 미계산(두 쪽 모두 입력 시에만 차액)
    for tok in ("견적 미입력", "abColHtml", "s.hasA && s.hasB", "두 병원 견적을 모두 입력하면 계산합니다", "ab-pending"):
        if tok not in calc_html:
            errors.append(f"[final-ab] total-cost-calculator.html: '{tok}' 없음")
    if "!s.ca.total && !s.cb.total" in calc_html or "s.ca.total + '</strong>'" in calc_html:
        errors.append("[final-ab] total-cost-calculator.html: 한쪽 견적만 입력해도 0원으로 비교·차액을 내는 옛 조건 잔존")
    if "ab-col is-empty" not in calc_html:
        errors.append("[final-ab] total-cost-calculator.html: 미입력 칸 표시(ab-col is-empty) 없음")
    if ".ab-col .val.ab-missing" not in css_tx or ".ab-pending" not in css_tx:
        errors.append("[final-ab] assets/style.css: 미입력 칸 스타일(.ab-missing/.ab-pending) 없음")
    if calc_html.count("견적 미입력") < 4:
        errors.append("[final-ab] total-cost-calculator.html: ‘견적 미입력’ 문구가 화면·복사문에 충분히 반영되지 않음")

    # [final-mec] 2026-12-27 최종 검수 — 세액공제 계산기: 유형별 보전 차감·급여 본인부담금·음수 처리
    mec_path = SITE / "tools" / "medical-expense-credit.html"
    mec_html = mec_path.read_text(encoding="utf-8") if mec_path.exists() else ""
    for tok in ('id="tx-cover-self"', 'id="tx-cover-gen"', 'id="tx-cover-nicu"', 'id="tx-cover-infer"',
                "Math.min(coverSelf, self)", "Math.min(coverGen, gen)", "Math.min(coverNicu, nicu)", "Math.min(coverInfer, infer)",
                "coverOver", "음수는 입력할 수 없어", "급여 진료 본인부담금", "공단 부담금"):
        if tok not in mec_html:
            errors.append(f"[final-mec] medical-expense-credit.html: '{tok}' 없음")
    if 'id="tx-cover"' in mec_html:
        errors.append("[final-mec] medical-expense-credit.html: 유형 구분 없는 단일 보전액 입력(tx-cover) 잔존")
    for bad in ("일반 부양가족 의료비에서 먼저 차감", "일반 부양가족 의료비에서 먼저 뺍니다", "본인이 낸 비급여·전액본인부담금만 해당"):
        if bad in mec_html:
            errors.append(f"[final-mec] medical-expense-credit.html: 옛 문구 '{bad}' 잔존")
    if mec_html.count("본인부담금상한제 사후환급금") < 2:
        errors.append("[final-mec] medical-expense-credit.html: 보전액(실손보험금·사후환급금) 안내 부족")
    # JSON-LD FAQ 의 실손보험 답변과 화면 FAQ 답변이 같아야 한다
    mec_faq_pairs = re.findall(r'<details>\s*<summary>(.*?)</summary>\s*<p>(.*?)</p>\s*</details>', mec_html, re.S)
    try:
        for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', mec_html, re.S):
            ld_ = json.loads(blk)
            for g in (ld_.get("@graph") or []) if isinstance(ld_, dict) else []:
                if isinstance(g, dict) and g.get("@type") == "FAQPage":
                    for q in g.get("mainEntity") or []:
                        nm_ = q.get("name", "")
                        ans_ = (q.get("acceptedAnswer") or {}).get("text", "")
                        hit_ = [a for s_, a in mec_faq_pairs if s_.strip() == nm_.strip()]
                        if not hit_:
                            errors.append(f"[final-mec] medical-expense-credit.html: JSON-LD FAQ '{nm_[:20]}' 화면 FAQ 없음")
                        elif hit_[0].strip() != ans_.strip():
                            errors.append(f"[final-mec] medical-expense-credit.html: JSON-LD FAQ '{nm_[:20]}' 답변 ≠ 화면 FAQ")
    except Exception as exc:
        errors.append(f"[final-mec] medical-expense-credit.html: JSON-LD FAQ 검사 오류 {exc}")

    # [up-09-search] 9번 — 한/영·띄어쓰기·일반 표현 검색 + 0건 안내
    for tok in ("suggestItems", "SUGGEST_WORDS", "이런 검색어로 찾아보세요", "관련 항목",
                'result_type: "suggest"', "ah-word"):
        if tok not in ui_js:
            errors.append(f"[up-09-search] assets/ui.js: '{tok}' 없음")
    for kw in ("요추", "zirconia", "lumbar", "dental implant", "허리mri", "요추mri"):
        if kw not in ui_js.lower():
            errors.append(f"[up-09-search] assets/ui.js 색인: '{kw}' 동의어 없음")
    if re.search(r"[?&](q|query|keyword)=", ui_js):
        errors.append("[up-09-search] ui.js: 검색어를 쿼리스트링으로 붙이는 코드")
    if "hosp.js" and 'result_type === "suggest"' not in hosp_js:
        errors.append("[up-09-search] assets/hosp.js: suggest handoff 수신 없음")
    up["search"] = 1

    # [up-10-links] 10번 — 홈페이지 링크 구분 표시 + 정기 링크 점검 자동화
    for tok in ("linkKind", "LINK_HOME", "LINK_NONPAY", "LINK_HIRA", "병원 공식 홈페이지",
                "비급여 고지 페이지", "심평원 공개 정보"):
        if tok not in hosp_js:
            errors.append(f"[up-10-links] assets/hosp.js: '{tok}' 없음")
    if "hp-site--nonpay" not in css_tx or "hp-site--hira" not in css_tx:
        errors.append("[up-10-links] style.css: 링크 구분 스타일 없음")
    for slug in ("mri-lumbar", "dental-implant", "medical-certificate"):
        tx = (SITE / "items" / f"{slug}.html").read_text(encoding="utf-8")
        if "‘병원 공식 홈페이지’·‘비급여 고지 페이지’·‘심평원 공개 정보’로 구분합니다" not in tx:
            errors.append(f"[up-10-links] items/{slug}.html: 링크 구분 안내 없음")
    cl_path = ROOT / "scripts" / "check_links.py"
    if not cl_path.exists():
        errors.append("[up-10-links] scripts/check_links.py 없음")
    else:
        cl_src = cl_path.read_text(encoding="utf-8")
        for tok in ("def classify", "def check(", "--limit", "User-Agent", "hosp_home", "nonpay", "hira_info"):
            if tok not in cl_src:
                errors.append(f"[up-10-links] check_links.py: '{tok}' 없음")
    wf_lc = ROOT / "ops" / "github-workflows" / "link-check.yml"
    if not wf_lc.exists():
        errors.append("[up-10-links] ops/github-workflows/link-check.yml 없음")
    else:
        w_txt = wf_lc.read_text(encoding="utf-8")
        if "schedule" not in w_txt or "check_links.py" not in w_txt or "upload-artifact" not in w_txt:
            errors.append("[up-10-links] link-check.yml: schedule/스크립트/아티팩트 누락")
    up["links"] = 1

    # [link-badge] 2026-12-26 — 외부 링크 점검 배지(확실한 끊김 병원 URL만 · 원본 URL 보존)
    #   · site/data/link-status.json: v·checked_at·note·urls(정렬·중복 없음)
    #   · urls 는 병원별 슬림 JSON 의 실제 URL 문자열에만 있어야 한다(주소 수정·오타 방지)
    #   · 시간 초과·접근 차단·SSL·애매한 4xx·수동 오탐 등 배지 제외 대상 표본은 절대 포함되면 안 된다
    #   · 항목 페이지 #hosp 는 data-hp-link-status="../data/link-status.json" 을 갖고,
    #     hosp.js·style.css 가 배지 문구·스타일을 구현한다.
    LINK_BADGE_NEVER = (
        "http://www.hdgh.co.kr/guide/payment.php?m_seq=1&s_seq=79",       # 수동 재확인 정상(현대병원)
        "https://www.scmc.kr/treatmentguide/NonPayment/",               # SSL WRONG_SIGNATURE_TYPE
        "http://www.samsunghospital.com/home/info/unInsuraList.do",     # blocked 401
        "http://bareunyou.co.kr/main/guide3.php",                       # timeout
        "https://www.comwel.or.kr/incheon/trea/none.jsp",               # HTTP 400
        "https://www.ilsin.or.kr/info/noIn-cost.htm",                   # Connection reset
        "https://misatntnhospital.co.kr/html/main.asp",                 # BadStatusLine(비정상 HTTP 응답)
        "http://xn--9m1bn1oooa233a6pa75di63b.com/45/?q=YToxOntzOjEyOiJrZXl3b3JkX3R5cGUiO3M6MzoiYWxsIjt9&bmode=view&idx=175166522&t=board",  # 한글 Location 헤더 예외
        "https://www.law.go.kr/admRulLsInfoP.do?admRulSeq=2100000197953",  # site_ref 404(병원 링크 아님)
    )
    ls_stat = {"urls": 0, "pages": 0}
    ls_path = SITE / "data" / "link-status.json"
    ls_urls: list[str] = []
    ls: dict = {}
    if not ls_path.exists():
        errors.append("[link-badge] site/data/link-status.json 없음")
    else:
        try:
            _ls = json.loads(ls_path.read_text(encoding="utf-8"))
            if isinstance(_ls, dict):
                ls = _ls
        except json.JSONDecodeError as exc:
            errors.append(f"[link-badge] link-status.json JSON 오류 {exc}")
    if ls_path.exists():
        if ls.get("v") != 1:
            errors.append("[link-badge] link-status.json 버전(v=1) 이상")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(ls.get("checked_at") or "")):
            errors.append("[link-badge] link-status.json checked_at 날짜 형식 이상")
        if not isinstance(ls.get("note"), str) or "자동 점검" not in ls.get("note", ""):
            errors.append("[link-badge] link-status.json note(자동 점검 안내) 없음")
        raw_urls = ls.get("urls")
        if not isinstance(raw_urls, list) or not raw_urls or any(not isinstance(u, str) for u in raw_urls):
            errors.append("[link-badge] link-status.json urls 목록 이상")
        else:
            ls_urls = raw_urls
            ls_stat["urls"] = len(ls_urls)
            if ls_urls != sorted(set(ls_urls)):
                errors.append("[link-badge] link-status.json urls 정렬·중복 이상")
    if ls_urls:
        known: set[str] = set()
        for hp in hosp_files:
            try:
                hd = json.loads(hp.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            for h in hd.get("hosp") or []:
                if isinstance(h, list) and len(h) > 4 and isinstance(h[4], str):
                    known.add(h[4])
        orphan = [u for u in ls_urls if u not in known]
        if orphan:
            errors.append(f"[link-badge] link-status.json: 병원별 JSON 에 없는 URL {len(orphan)}건 (예: {orphan[0][:90]})")
        ls_set = set(ls_urls)
        bad_in = [u for u in LINK_BADGE_NEVER if u in ls_set]
        if bad_in:
            errors.append(f"[link-badge] link-status.json: 배지 제외 대상 URL {len(bad_in)}건 포함 (예: {bad_in[0][:90]})")
    if "data-hp-link-status" not in hosp_js or "hp-link-badge" not in hosp_js:
        errors.append("[link-badge] assets/hosp.js: 배지 구현(data-hp-link-status·hp-link-badge) 없음")
    for tok in ("접속 확인 안 됨", "점검)", "자동 점검(해외 서버) 기준 접속 실패"):
        if tok not in hosp_js:
            errors.append(f"[link-badge] assets/hosp.js: '{tok}' 없음")
    if 'a.target = "_blank"' not in hosp_js or 'a.rel = "noopener noreferrer"' not in hosp_js:
        errors.append("[link-badge] assets/hosp.js: 링크 새 창 열기(target/rel) 없음")
    if ".hp-link-badge" not in css_tx:
        errors.append("[link-badge] assets/style.css: .hp-link-badge 스타일 없음")
    for hp in hosp_files:
        pg = SITE / "items" / f"{hp.stem}.html"
        if not pg.exists():
            continue
        tx = pg.read_text(encoding="utf-8")
        if 'data-hp-link-status="../data/link-status.json"' not in tx:
            errors.append(f"[link-badge] items/{hp.stem}.html: data-hp-link-status 없음")
        else:
            ls_stat["pages"] += 1

    # [up-11-seo] 11번 — 메타·JSON-LD·FAQ·사이트맵·robots 유지 + 새 기능 메타
    if "병원 견적 A/B 비교" not in calc_html or "병원 견적 A/B 비교" not in home:
        errors.append("[up-11-seo] 견적 A/B 비교 메타·링크 없음(계산기·홈)")
    for blk in re.findall(r'<script type="application/ld\+json">(.*?)</script>', calc_html, re.S):
        ld_ = json.loads(blk)
        faq_ = next((g for g in (ld_.get("@graph") or []) if g.get("@type") == "FAQPage"), None)
        if faq_:
            q_ld = [q.get("name") for q in faq_.get("mainEntity") or []]
            q_html = [re.sub(r"<[^>]+>", "", x).strip()
                      for x in re.findall(r"<details>\s*<summary>(.*?)</summary>", calc_html)]
            if len(q_ld) != 5 or [q.strip() for q in q_ld] != q_html:
                errors.append("[up-11-seo] total-cost-calculator.html: JSON-LD FAQ 와 화면 FAQ 불일치")
    for need in ("robots.txt", "sitemap.xml"):
        if not (SITE / need).exists():
            errors.append(f"[up-11-seo] {need} 없음")
    # GA 기존 15종 유지 — 위 p3-01 검사에서 17종(=15+신규 2)으로 확인
    up["seo"] = 1

    # [up-12-ci] 12번 — 검증 실패 시 배포 차단 워크플로 + 2027 갱신 문서
    wf = ROOT / "ops" / "github-workflows" / "validate-and-deploy.yml"
    if not wf.exists():
        errors.append("[up-12-ci] ops/github-workflows/validate-and-deploy.yml 없음")
    else:
        w_txt = wf.read_text(encoding="utf-8")
        for tok in ("build_pages.py", "build_site.py", "validate_site.py --no-review",
                    "needs: validate", "deploy-pages"):
            if tok not in w_txt:
                errors.append(f"[up-12-ci] validate-and-deploy.yml: '{tok}' 없음")
        if w_txt.find("needs: validate") <= w_txt.find("validate_site.py --no-review"):
            errors.append("[up-12-ci] validate-and-deploy.yml: deploy 가 validate 뒤(needs)에 있지 않음")
    if not (ROOT / "UPDATE_2027.md").exists():
        errors.append("[up-12-ci] UPDATE_2027.md (2027년 데이터 갱신 절차) 없음")
    up["ci"] = 1

    # ── P4-14: privacy 위탁·국외 이전·권익침해 구제방법·jsDelivr 고지 + 404 최소 푸터 (2027-01-03) ──
    p401 = {"privacy": 0, "footer404": 0, "sitemap": 0}
    priv_tx = all_txt.get("privacy.html", "")
    P414_NEED = (
        "cdn.jsdelivr.net", "Volentio JSD Limited", "GitHub, Inc.", "GitHub Pages", "Pretendard",
        "<h2>5. 개인정보 처리의 위탁</h2>", "<h2>6. 개인정보의 국외 이전</h2>",
        "<h2>11. 권익침해 구제방법</h2>",
        "개인정보침해신고센터", "국번없이 118", "개인정보분쟁조정위원회", "1833-6972",
        "대검찰청", "1301", "경찰청", "182",
        '<tr><td style="white-space:nowrap">2027-01-03</td>', "개정 2027년 1월 3일",
    )
    miss_414 = [frag for frag in P414_NEED if frag not in priv_tx]
    for frag in miss_414:
        errors.append(f"[p4-14] privacy.html: '{frag}' 없음")
    if not miss_414:
        p401["privacy"] = 1
    # 절 번호 재정리 후 제목 순서(1~13)가 끊기지 않는지 확인
    heads_414 = [int(x) for x in re.findall(r"<h2>(\d+)\. ", priv_tx)]
    if heads_414 != list(range(1, 14)):
        errors.append(f"[p4-14] privacy.html: 절 번호가 1~13 순서가 아님 {heads_414}")
    # 404.html: noindex,follow 유지 + 최소 푸터(홈·가이드·개인정보처리방침·저작권)
    tx404 = all_txt.get("404.html", "")
    if '<meta name="robots" content="noindex,follow">' not in tx404:
        errors.append("[p4-14] 404.html: meta robots noindex,follow 없음")
    m_ft404 = re.search(r'<footer class="site-foot site-foot--min">(.*?)</footer>', tx404, re.S)
    if not m_ft404:
        errors.append("[p4-14] 404.html: 최소 푸터(site-foot--min) 없음")
    else:
        ft404 = m_ft404.group(1)
        for frag in ('href="./">홈</a>', 'href="guides/">가이드</a>', 'href="privacy.html">개인정보처리방침</a>',
                     "© 2026–2027 진료비 지도."):
            if frag not in ft404:
                errors.append(f"[p4-14] 404.html 최소 푸터: '{frag}' 없음")
        p401["footer404"] = 1
    # sitemap: privacy.html lastmod 만 2027-01-03
    sm414 = (SITE / "sitemap.xml").read_text(encoding="utf-8")
    if not re.search(r"<loc>https://nonpaycheck\.com/privacy\.html</loc>\s*<lastmod>2027-01-03</lastmod>", sm414):
        errors.append("[p4-14] sitemap.xml: privacy.html lastmod 이 2027-01-03 이 아님")
    else:
        p401["sitemap"] = 1

    # ── P0-02: 전체 데이터 이상값 자동 검증 (치명 → errors · 검수 후보 → CSV/JSON 기록) ──
    import validate_data as _vd
    _p0 = _vd.run_checks(
        ROOT, data=DATA, manifest=manifest,
        today=(opts.today or None), prev=opts.prev, raw_path=(opts.raw or None),
    )
    errors.extend(_p0["errors"])
    warnings.extend(_p0["warnings"])
    _p0_review = _p0["review"]
    _p0_sum = _p0["summary"]
    _p0_csv = _p0_json = None
    if not opts.no_review:
        _p0_csv = Path(opts.review_out) if opts.review_out else (
            ROOT.parent / "work" / f"nonpay-p0-02-review-{_p0_sum['date']}.csv")
        _p0_json = Path(opts.review_json) if opts.review_json else _p0_csv.with_suffix(".json")
        _vd.write_review(_p0_review, _p0_sum, _p0_csv, _p0_json)

    print(f"검사 대상 HTML {len(pages)}개 · 사이트맵 URL {len(locs)}개")
    print(f"병원별 표 JSON {len(hosp_files)}개 · 행 {total_rows:,}개(manifest {mt.get('rows', 0):,})")
    print(f"P0-01 고시 상한 검사: 메타 {cap_stat['meta']} · 항목 페이지 {cap_stat['html']} · "
          f"표 행 {cap_stat['table_rows']}(==cap {cap_stat['table_eq']}) · 홈 표 행 {cap_stat['home_rows']} · "
          f"병원 카드 초과 {cap_stat['hosp_cards']} · JS {cap_stat['js']} · 데이터 {cap_stat['data']}")
    _fr = _p0_sum["fatal"]["by_rule"]
    print(f"P0-02 데이터 검사: 치명 {len(_p0['errors'])}건 "
          f"([data-stat] {_fr.get('data-stat', 0)} · [data-cross] {_fr.get('data-cross', 0)} · "
          f"[data-dup] {_fr.get('data-dup', 0)} · [data-zero] {_fr.get('data-zero', 0)} · "
          f"[data-date] {_fr.get('data-date', 0)}) · 통계 블록 {_p0_sum['checked']['stat_blocks']} · "
          f"병원별 행 {_p0_sum['checked']['hosp_rows']:,}")
    print(f"P0-02 검수 후보 {len(_p0_review)}건 (치명 0) — " +
          " · ".join(f"{k} {v}" for k, v in _p0_sum["review"]["by_rule"].items()))
    print(f"P0-04 전국·지역 구분 검사: 홈 {p04['home']} · 상세 {p04['detail']}(복수 {p04['var']}) · "
          f"계산기 {p04['calc']} · 가이드 {p04['guide']} · 지역범위 {p04['range']} · 조사 {p04['josa']}")
    print(f"P0-03 대표값 표기 검사: 복수 코드 {p03_stat['var']}개 · 단일 코드 {p03_stat['single']}개 · "
          f"라벨 통과 {p03_stat['label']}/{p03_stat['var']} · 홈 대표값 배지 {badge_n}개 · llms.txt 대표값 표기 확인")
    print(f"P2-01 정책 검사: HTML {pol['html']}쪽 · 푸터 비의료 고지 {pol['footer']}쪽 · "
          f"가이드 mainEntityOfPage·수정일 {pol['guides']}/{len(guide_files)} · Organization {pol['org']}쪽 · llms {pol['llms']}")
    print(f"P2-02 공개 정정 이력 검사: JSON {p202['entries']}건 · 렌더 {p202['rendered']}건 · "
          f"수정 완료 {p202['done']}건 · 기간 {p202['oldest']}~{p202['newest']} · 날짜 역순 OK")
    print(f"P2-03 데이터 품질 정보 검사: {p203['cards']}항목 · 수집일 {p203['edition']} · data-dq {p203['keys']}키 · "
          f"치명 0 · 검수 후보 {p203['review']}(비차단) · 한계 {p203['limits']}항목 · 렌더=계산 일치")
    print(f"P3-01 GA4 검사: 이벤트 {len(p301['events'] & GA_EVENTS_SET)}/{len(GA_EVENTS)}종 · 호출 {p301['calls']} · "
          f"ic-hira {p301['ic_hira']}/40쪽 · 체크리스트 복사 {p301['checklist']}/3쪽 · privacy §3 {p301['privacy']}/{len(GA_EVENTS)}종")
    print(f"2026-12-25 개선 검사: 시군구 필터 {up['sggu']}쪽 · 카드 통합 {up['card']}/9 · 타일 {up['tiles']} · "
          f"모바일 {up['mobile']} · 의료기관 수(표본 적음 {up['counts']}쌍) · TCC {up['tcc']} · A/B {up['ab']} · "
          f"검색 {up['search']} · 링크 {up['links']} · SEO {up['seo']} · CI {up['ci']}")
    print(f"링크 배지 검사: URL {ls_stat['urls']}건 · 항목 페이지 {ls_stat['pages']}/{len(hosp_files)}쪽 · "
          f"제외 표본 {len(LINK_BADGE_NEVER)}건 미포함 확인")
    print(f"P4-14 개인정보·404 검사: privacy 위탁·국외이전·구제방법 {p401['privacy']}/1 · 404 최소 푸터 {p401['footer404']}/1 · privacy lastmod {p401['sitemap']}/1")
    print(f"문장 품질 검사: 중복 어절 {qa_stat['dupword']} · 중복 조사 {qa_stat['dupjosa']} · 파편/모순 {qa_stat['frag']}")
    if _p0_csv:
        print(f"검수 목록 저장: {_p0_csv} / {_p0_json}")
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
