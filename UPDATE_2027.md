# 2027년 공식 데이터 갱신 절차 (운영 안내)

`nonpaycheck.com` 은 건강보험심사평가원 「비급여진료비정보」(공공데이터포털 오픈API 15001700)가
새로 공개될 때 아래 순서로 데이터를 갱신합니다. **추가 비용은 없고**, 이 저장소의 도구만 씁니다.

> 원칙 — 공식 확인 없이 의료 정책·통계 수치를 바꾸지 않는다. 없는 값을 만들지 않는다.
> 수집 → 검증 → 빌드 → 배포(검증 통과 시에만) 순서를 지킨다.

## 0. 준비

- 저장소: `nam8yu/nonpay-compare` · 배포: GitHub Pages(`docs/`) · 도메인 `nonpaycheck.com`
- 심평원 인증키는 저장소 밖 환경변수로만 둡니다(커밋 금지). 키 발급: 공공데이터포털 → 활용신청(자동승인, 무료).
- 갱신 전 백업 태그를 남깁니다.
  ```bash
  git fetch origin && git status
  git tag backup/pre-update-$(date +%Y%m%d) origin/main && git push origin backup/pre-update-$(date +%Y%m%d)
  ```
- 작업 위치: `/workspace/nonpay-compare` (로컬 클론이 없으면 `git clone`)

## 1. 원자료 수집 (심평원 API)

```bash
export DATA_GO_KR_KEY='발급받은_인증키'
python3 scripts/fetch_hira.py
```

- 결과: `data/nonpay.json`(통계 원본) 과 `site/data/nonpay.js`(브라우저용 동봉 파일).
- `fetch_hira.py` 는 API 가 빈 응답 창(`resultCode 00`·`totalCount 0`)을 주는 시간대를 감지해 **0건을 완료로 기록하지 않습니다.** 다시 시도하세요.
- 항목이 추가/삭제되면 `data/editorial.json`(항목별 문안) 키가 항목 목록과 정확히 일치해야 빌드가 됩니다.
- 심평원 행정구역 개편은 시·도 **16개**(‘전남광주’ 통합 기준)를 유지합니다. 17개로 바꾸지 않습니다.

## 2. 병원별 신고 가격(선택)

병원별 가격(`getNonPaymentItemHospList2`)은 3천만 행 규모라 별도 체크포인트로 받습니다.
운영자가 수집 체크포인트(`../work/hira-hosp-collected.json`, 상태 `completed`)를 준비한 경우:

```bash
python3 scripts/build_hosp.py --src ../work/hira-hosp-collected.json
```

- 산출물: `site/data/hosp/{slug}.json` 41개, `data/hosp_manifest.json`.
- 이 단계는 원본 행을 슬림 JSON 으로 되돌려(왕복 검증) **원자료와 신고 건수를 그대로 보존**합니다.
  병원 1곳(요양기관 식별코드 `ykiho`)은 카드 1개로 묶여 화면에 표시됩니다.

## 3. 한 번에 실행 (빌드 + 멱등성 + 검증)

```bash
python3 scripts/update_pipeline.py --fetch \
  --hosp-src ../work/hira-hosp-collected.json
```

- `--fetch` / `--hosp-src` 를 빼면 이미 받아 둔 `data/` 로 빌드·검증만 합니다.
- 하는 일: `build_pages.py` → `build_site.py(site/→docs/)` → **재빌드 SHA-256 동일 확인** →
  `validate_site.py --no-review`(내부에서 `validate_data.py` 전수 검사 실행).
- 검증이 실패하면 그 자리에서 멈추고 0이 아닌 종료코드를 돌려줍니다.

### 따로 실행할 때 (같은 순서)

```bash
python3 scripts/build_pages.py     # 항목 41쪽·신뢰 페이지·사이트맵·홈 정적 렌더·region_counts.js·검색 색인
python3 scripts/build_site.py      # site/ → docs/ (파일명 해시 갱신)
python3 scripts/validate_site.py --no-review   # 오류 0 확인 (종료코드 1이면 배포 중단)
```

## 4. 자동 검증이 막아 주는 것

| 검사 | 내용 |
| --- | --- |
| `validate_data.py` (치명 5종) | `data-stat`(통계 형식·대표값 재계산·지역 범위⊂전국) · `data-cross`(소스 간 코드·명칭·수치 일치) · `data-dup`(중복 행·색인 범위·코드) · `data-zero`(0원 행 재계산) · `data-date`(날짜 순서·미래 날짜) |
| `validate_data.py` (비차단 검수 후보 9종) | `data/quality_report.json`·`methodology.html` §10 에 자동 반영 (예: 최저가 미공개, 고시 상한 초과, 급변 항목) |
| `validate_site.py` | 링크·canonical·제목·설명 중복, 사이트맵 61+ URL, 수치 ↔ 데이터 대조, 병원별 JSON↔manifest, GA4 17종 이벤트 화이트리스트·개인정보 패턴(검색어·병원명·금액 금지), privacy.html §3 동기화, 계산기·시군구·카드 통합·홈 타일·모바일·링크 구분 회귀 규칙 |
| 빌드 멱등성 | `build_pages`→`build_site` 를 두 번 돌려 `docs/` 전체 SHA-256 동일 |

검증 후 `data/quality_report.json`(자동 산출)과 `data/corrections.json`(공개 정정 이력)을 확인하고,
수치가 크게 바뀐 항목은 `data/quality_report.json` 의 `rv-change` 후보를 운영자가 확인합니다.

## 5. 배포 — 검증 실패 시 자동 배포되지 않는다

GitHub Actions 워크플로 템플릿은 **`ops/github-workflows/`** 에 있습니다.
(이 저장소에 연결된 자동화 계정에는 GitHub App 의 `workflows` 권한이 없어 `.github/workflows/` 로 직접 push 할 수 없습니다.
대표가 GitHub 웹에서 파일을 추가하거나 권한을 허용하면 아래가 작동합니다.)

- `ops/github-workflows/validate-and-deploy.yml` → 저장소의 `.github/workflows/validate-and-deploy.yml` 로 만들면,
  `main` push·PR·수동 실행마다 ① `build_pages.py` ② `build_site.py` ③ `validate_site.py --no-review` ④ 재빌드 멱등성 검사를
  통과해야만 `docs/` 를 GitHub Pages 로 배포(deploy-pages)합니다.
  → **검증이 실패하면 deploy 잡이 실행되지 않아 사이트가 바뀌지 않습니다.**
  (Pages 배포 소스가 `GitHub Actions` 일 때 deploy 잡이 실행됩니다. `main /docs` 레거시 빌드이면 검증만 하고 deploy 는 건너뜁니다.)
- `ops/github-workflows/link-check.yml` → `.github/workflows/link-check.yml` 로 만들면
  매주 월요일 03:00 KST(일요일 18:00 UTC), 병원 홈페이지·비급여 고지·심평원 공개 정보 링크를 **한 번에 150개·순차·0.4초 간격·timeout 8초**로
  가볍게 점검해 보고서를 아티팩트로 남깁니다(수동 실행 가능).
  전체 점검은 운영자가 로컬에서: `python3 scripts/check_links.py --all --sleep 0.5 --out ../work/link-check-full.json`
- 링크 점검 결과를 사이트 배지로 반영(2026-12-26): `python3 scripts/build_link_status.py --src ../work/link-check-full-<YYYYMMDD>.json`
  → `site/data/link-status.json`(확실한 끊김 URL만: DNS 조회 실패·HTTP 404·연결 거부·5xx·URL 형식 오류; timeout·차단·SSL·애매한 4xx 제외)
  → `build_pages.py` → `build_site.py` → `validate_site.py --no-review`(`[link-badge]` 검사). 점검 파일 이름에 날짜가 없으면 `--checked-at YYYY-MM-DD` 지정.

### 하드 게이트 켜기 (대표 1분)
1. 워크플로 파일 설치: GitHub → 저장소 → **Add file → Create new file** 에서 경로 `.github/workflows/validate-and-deploy.yml` 로
   `ops/github-workflows/validate-and-deploy.yml` 내용을 붙여넣고 Commit. `link-check.yml` 도 같은 방법.
2. Settings → **Pages → Build and deployment → Source = GitHub Actions** 로 바꾸면 그때부터 push 는 이 워크플로를 통과해야만 배포됩니다.
   (Source 를 바꾸지 않으면 지금처럼 `main /docs` 레거시 빌드가 push 즉시 배포합니다 — 검증은 별도로 돌지만 실패해도 레거시 배포를 막지는 못합니다.)

배포 절차:

```bash
git add -A
git commit -m "데이터 갱신 $(date +%F) — 심평원 비급여 통계 반영"
git push origin main
```

- push 하면 Actions 실행 결과를 확인합니다: `gh run list -R nam8yu/nonpay-compare -L 3 && gh run watch <run-id>`
- 배포 후 라이브 확인: `https://nonpaycheck.com/` · `sitemap.xml` · 새 기준일 표시 · 주요 항목 페이지.
- 참고: 저장소 Pages 설정이 `main /docs` 레거시 빌드인 경우 push 만으로도 Pages 가 빌드됩니다.
  이때도 검증 워크플로가 같은 커밋에서 실패하면 즉시 이전 커밋으로 되돌리거나(cherry-pick revert) 재검증합니다.
  검증 실패 시 배포 자체를 막으려면 저장소 Settings → Pages → Build and deployment → Source 를 **GitHub Actions** 로 두세요.

## 6. 되돌리기

- 직전 상태는 백업 태그(`backup/pre-...`)로 남아 있습니다. `git checkout backup/<tag> -- site data docs` 로 복원 후 재커밋.
- 문제가 된 배포는 GitHub 에서 `Revert` 커밋으로 되돌리면 같은 워크플로가 다시 검증·배포합니다.

## 7. 갱신 후 확인 목록

- [ ] `validate_site.py --no-review` 오류 0 · 경고 0 (경고는 CI 로그로도 확인)
- [ ] `docs/` 2회 빌드 SHA-256 동일
- [ ] 홈: 41개 항목 수·시·도 16개·의료기관 수(ykiho)·신고 건수·세 날짜가 데이터와 일치
- [ ] 새 기준일(`stamp`·각 항목 `standard_date`) 이 바뀌면 `about.html`·`methodology.html`·`llms.txt` 문장 자동 반영 확인
- [ ] `site/data/region_counts.js`·`site/data/search/hospitals.json`·`site/data/hosp/*.json` 크기·건수 정상
- [ ] `privacy.html` 개정 이력(데이터 갱신만으로는 보통 변경 없음)
- [ ] 라이브 스모크: 홈·항목(예: `items/mri-lumbar.html`)·계산기 2쪽 HTTP 200, GA4 요청은 테스트 시 차단
