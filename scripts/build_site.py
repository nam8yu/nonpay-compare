#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
site/ → docs/ 동기화 (콘텐츠 해시 파일명)
────────────────────────────────────────────────────────────
GitHub Pages 는 `main` 브랜치의 `/docs` 폴더를 그대로 서빙한다.

이 스크립트가 하는 일
  1. `site/data/nonpay.js`, `site/data/link-status.json`, `site/assets/app.js`, `site/assets/hosp.js`, `site/assets/style.css` 와
     `site/data/hosp/*.json` 의 내용 해시를 구해 `docs/` 안에서 **파일 이름 자체**에 해시를 붙여 복사한다.
     (예: `data/nonpay.2f743539.js`, `assets/app.9f9e7189.js`, `data/hosp/mri-lumbar.1a2b3c4d.json`)
     GitHub Pages CDN 은 `?v=` 쿼리를 캐시 키로 쓰지 않아, 쿼리만 바꾸면 예전 파일이 계속
     내려온다. 파일 이름을 바꾸면 CDN 에 없는 새 주소가 되어 항상 최신 파일이 서빙된다.
  2. `docs/` 의 HTML 이 그 해시 파일명을 참조하도록 바꾼다.
  3. 나머지 파일은 그대로 복사한다.

사이트를 고칠 때는 `site/` 만 고치고 이 스크립트를 실행한다.
(`docs/` 를 직접 고치면 다음 동기화 때 덮어써진다.)
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

# site/ 기준 경로 → docs/ 안에서 해시를 붙일 파일
# data/link-status.json(2026-12-26) — 외부 링크 점검 배지 대상 URL 목록. 항목 페이지 #hosp 섹션의
# data-hp-link-status=\"../data/link-status.json\" 이 해시 파일명으로 바뀐다(hosp.js 가 fetch).
ASSETS = ["data/nonpay.js", "data/caps.js", "data/region_counts.js", "data/link-status.json",
          "assets/app.js", "assets/hosp.js", "assets/ui.js", "assets/style.css"]
# 항목별 병원 가격 슬림 JSON(site/data/hosp/*.json)도 같은 방식으로 해시 파일명을 붙인다.
# 그러지 않으면 데이터를 새로 올려도 GitHub Pages CDN 이 예전 JSON 을 계속 내려준다.
HOSP_GLOB = "data/hosp/*.json"
# 통합 검색 병원 색인(site/data/search/*.json)도 같다 — HTML 의 data-hosp-index 속성에
# 적힌 이름을 해시 파일명으로 바꾼다.
SEARCH_GLOB = "data/search/*.json"


def collect_assets(src: Path) -> list[str]:
    rels = list(ASSETS)
    rels += sorted(p.relative_to(src).as_posix() for p in src.glob(HOSP_GLOB))
    rels += sorted(p.relative_to(src).as_posix() for p in src.glob(SEARCH_GLOB))
    return rels


def digest(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()[:8]


def hashed_rel(rel: str, version: str) -> str:
    p = Path(rel)
    return str(p.with_name(f"{p.stem}.{version}{p.suffix}"))


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    src, dst = root / "site", root / "docs"
    if not (src / "index.html").exists():
        print(f"site/index.html 이 없습니다: {src}", file=sys.stderr)
        return 1

    versions = {}
    for rel in collect_assets(src):
        p = src / rel
        if p.exists():
            versions[rel] = digest(p)

    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    written = []
    for rel, ver in versions.items():
        plain = dst / rel
        target = dst / hashed_rel(rel, ver)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(plain, target)
        plain.unlink()                     # 해시 없는 사본은 남기지 않는다
        written.append(str(target.relative_to(dst)))

    for html in dst.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        out = text
        for rel, ver in versions.items():
            name = re.escape(Path(rel).name)
            new = Path(hashed_rel(rel, ver)).name
            # 뒤에 글자·숫자가 붙으면(예: 안내 문구 속 ‘nonpay.json’) 바꾸지 않는다 — 자산 파일명만 해시로 바꾼다.
            out = re.sub(rf'{name}(?![A-Za-z0-9])(\?v=[^"\']*)?', new, out)
        if out != text:
            html.write_text(out, encoding="utf-8")

    files = [p for p in dst.rglob("*") if p.is_file()]
    print(f"site/ → docs/ 복사 완료 — 파일 {len(files)}개 · 해시 {written}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
