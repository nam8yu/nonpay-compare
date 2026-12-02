#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
site/ → docs/ 동기화
────────────────────────────────────────────────────────────
GitHub Pages 는 `main` 브랜치의 `/docs` 폴더를 그대로 서빙한다.

이 스크립트가 하는 일
  1. `site/data/nonpay.js`, `site/assets/app.js`, `site/assets/style.css` 의 내용 해시를 구해
     HTML 의 참조에 `?v=<해시>` 를 붙인다. (GitHub Pages 캐시 때문에 데이터를 새로 받아도
     예전 파일이 보이는 문제를 막는다. 파일이 바뀌면 주소도 바뀐다.)
  2. `site/` 를 `docs/` 폴더로 복사한다.

사이트를 고칠 때는 `site/` 만 고치고 이 스크립트를 실행한다.
(`docs/` 를 직접 고치면 다음 동기화 때 덮어써진다.)
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

ASSETS = ["data/nonpay.js", "assets/app.js", "assets/style.css"]


def digest(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()[:8]


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    src, dst = root / "site", root / "docs"
    if not (src / "index.html").exists():
        print(f"site/index.html 이 없습니다: {src}", file=sys.stderr)
        return 1

    versions = {}
    for rel in ASSETS:
        p = src / rel
        if p.exists():
            versions[rel] = digest(p)

    for html in src.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        out = text
        for rel, ver in versions.items():
            name = re.escape(Path(rel).name)
            out = re.sub(rf'({name})(\?v=[^"\']*)?', rf"\1?v={ver}", out)
        if out != text:
            html.write_text(out, encoding="utf-8")

    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)

    files = [p for p in dst.rglob("*") if p.is_file()]
    print(f"site/ → docs/ 복사 완료 — 파일 {len(files)}개 · 버전 {versions}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
