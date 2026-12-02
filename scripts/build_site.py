#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
site/ → docs/ 동기화
────────────────────────────────────────────────────────────
GitHub Pages 는 `main` 브랜치의 `/docs` 폴더를 그대로 서빙한다.
사이트를 고칠 때는 `site/` 만 고치고 이 스크립트를 실행해 `docs/` 를 다시 만든다.
(`docs/` 를 직접 고치면 다음 동기화 때 덮어써진다.)
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    src, dst = root / "site", root / "docs"
    if not (src / "index.html").exists():
        print(f"site/index.html 이 없습니다: {src}", file=sys.stderr)
        return 1
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    files = [p for p in dst.rglob("*") if p.is_file()]
    print(f"site/ → docs/ 복사 완료 — 파일 {len(files)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
