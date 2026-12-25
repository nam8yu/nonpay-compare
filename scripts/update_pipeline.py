#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
2027년 공식 데이터 갱신 파이프라인 (수집 → 검증 → 빌드 → 배포 준비)
────────────────────────────────────────────────────────────
공식 데이터가 새로 공개됐을 때 운영자가 순서대로 실행하는 한 줄짜리 도구입니다.
(상세 절차·되돌리기 방법은 저장소 루트의 UPDATE_2027.md 참고)

  python3 scripts/update_pipeline.py --fetch                 # 심평원 통계 재수집(fetch_hira) + 빌드·검증
  python3 scripts/update_pipeline.py --hosp-src ../work/hira-hosp-collected.json
  python3 scripts/update_pipeline.py                         # 이미 받아 둔 data/ 로 빌드·검증만

하는 일
  1) (--fetch)         scripts/fetch_hira.py 실행 — DATA_GO_KR_KEY 환경변수 필요, 결과는 data/nonpay.json·site/data/nonpay.js
  2) (--hosp-src 경로) scripts/build_hosp.py --src 경로 — 병원별 수집 체크포인트 → site/data/hosp/*.json·data/hosp_manifest.json
  3) scripts/build_pages.py → scripts/build_site.py (site/ → docs/)
  4) 같은 빌드를 한 번 더 돌려 docs/ 전체 SHA-256 이 같은지 확인(멱등성)
  5) scripts/validate_site.py --no-review — 데이터(validate_data 포함)·사이트 자동 검증. 실패하면 0이 아닌 코드로 중단
  6) git 상태 요약과 다음 단계(커밋·push → GitHub Actions 가 검증 후 배포) 안내

원칙
  · 수집 스크립트는 API 가 빈 응답(resultCode 00·totalCount 0)을 주는 창에서 0건을 완료로 기록하지 않는다(fetch_hira.py 가드).
  · 이 도구는 커밋·push 를 하지 않는다. 사람이 변경(build·검증)을 확인한 뒤 커밋한다.
"""
from __future__ import annotations

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"


def run(label: str, cmd: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    print(f"\n▶ {label}\n  $ {' '.join(cmd)}", flush=True)
    cp = subprocess.run(cmd, cwd=str(ROOT), text=True,
                        stdout=subprocess.PIPE if capture else None,
                        stderr=subprocess.STDOUT if capture else None)
    if cp.returncode != 0:
        if capture and cp.stdout:
            print(cp.stdout[-4000:])
        raise SystemExit(f"✗ {label} 실패 (exit {cp.returncode}) — 여기서 중단합니다. 앞 단계 변경을 확인·되돌린 뒤 다시 실행하세요.")
    if capture and cp.stdout:
        tail = [ln for ln in cp.stdout.strip().splitlines() if ln.strip()][-3:]
        for ln in tail:
            print("  " + ln)
    return cp


def docs_hashes() -> dict[str, str]:
    docs = ROOT / "docs"
    return {p.relative_to(docs).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(docs.rglob("*")) if p.is_file()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="2027년 데이터 갱신 파이프라인 (수집→검증→빌드→배포 준비)")
    ap.add_argument("--fetch", action="store_true", help="scripts/fetch_hira.py 로 심평원 통계를 다시 받는다(DATA_GO_KR_KEY 필요)")
    ap.add_argument("--hosp-src", default="", help="병원별 수집 체크포인트 JSON 경로 → build_hosp.py 로 site/data/hosp/*.json 재생성")
    ap.add_argument("--today", default="", help="검증 기준일(YYYY-MM-DD, 기본: 오늘 KST) — validate_site 에 넘긴다")
    ap.add_argument("--skip-validate", action="store_true", help="검증을 건너뛴다(진단용 — 배포 전에는 쓰지 않는다)")
    args = ap.parse_args(argv)
    py = sys.executable

    if args.fetch:
        run("1) 심평원 통계 수집 (fetch_hira.py)", [py, "scripts/fetch_hira.py"])
    if args.hosp_src:
        run("2) 병원별 슬림 JSON 생성 (build_hosp.py)", [py, "scripts/build_hosp.py", "--src", args.hosp_src])

    run("3-1) 페이지 생성 (build_pages.py)", [py, "scripts/build_pages.py"], capture=True)
    run("3-2) docs/ 동기화 (build_site.py)", [py, "scripts/build_site.py"], capture=True)
    before = docs_hashes()

    run("4) 재빌드 멱등성 확인", [py, "scripts/build_pages.py"], capture=True)
    run("4) 재빌드 멱등성 확인", [py, "scripts/build_site.py"], capture=True)
    after = docs_hashes()
    if before != after:
        diff = [k for k in sorted(set(before) | set(after)) if before.get(k) != after.get(k)]
        raise SystemExit(f"✗ [idempotency] 재빌드 결과가 다릅니다({len(diff)}개): {diff[:8]}")
    print(f"  ✓ docs/ {len(after)}개 파일 SHA-256 동일 (2회 빌드)")

    if not args.skip_validate:
        vcmd = [py, "scripts/validate_site.py", "--no-review"]
        if args.today:
            vcmd += ["--today", args.today]
        cp = run("5) 데이터·사이트 자동 검증 (validate_site → validate_data 포함)", vcmd, capture=True)
        for ln in (cp.stdout or "").strip().splitlines()[-3:]:
            print("  " + ln)
    else:
        print("\n! 검증을 건너뛰었습니다 — 사람 확인용입니다. 배포 전에는 반드시 validate_site.py 를 통과시키세요.")

    print("\n▶ 6) 다음 단계")
    st = subprocess.run(["git", "status", "--short"], cwd=str(ROOT), text=True, capture_output=True)
    if st.stdout.strip():
        changed = st.stdout.strip().splitlines()
        print(f"  변경 파일 {len(changed)}개 (상위 12개):")
        for ln in changed[:12]:
            print("   ", ln)
        print("  · 변경 내용을 확인한 뒤 커밋하고 main 으로 push 하세요.")
        print("  · push 하면 GitHub Actions 'validate-and-deploy' 가 빌드·검증을 다시 통과한 경우에만 GitHub Pages 로 배포합니다.")
        print("  · 되돌리기: 이전 커밋으로 revert 하거나 backup/ 태그를 확인하세요.")
    else:
        print("  변경 파일 없음 — 데이터·사이트가 이미 최신입니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
