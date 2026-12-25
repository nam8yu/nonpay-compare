# 진료비 지도 — 비급여 진료비 지역·종별 통계 비교

건강보험심사평가원이 공개하는 **2026년 비급여 진료비 통계**를 받아, 항목·지역(시·도)·병원 종별로
중간값을 비교해 주는 정적 웹사이트와 수집 스크립트입니다. 애드센스·SEO 프로젝트 1호로 만든 사이트로,
빌드 도구도, 프레임워크도, 외부 CDN도 쓰지 않습니다.

- 라이브: **https://nonpaycheck.com/**
- 수집 항목 41개 · 지역 16개 시·도 · 종별 3구분(상급종합·종합병원·병원)
- 자료는 심평원 통계 기준일(현재 2026-12-02)의 값이며, 스크립트를 다시 돌리면 최신으로 바뀝니다.

> **사이트 이름 `진료비 지도`는 임시 이름입니다.** 바꾸려면 `site/` 안의 HTML에서 `진료비 지도`를 찾아 바꾸면 됩니다.

---

## 1. 2026-12-07 1단계 개편에서 바뀐 것

| 구분 | 이전 | 지금 |
| --- | --- | --- |
| 구조 | 홈 1장 + 가이드 12편 (16 URL) | **항목 전용 페이지 40개 + 계산기 1종 + 신뢰 페이지 3종 + 홈·가이드 (61 HTML, 사이트맵 60 URL)** |
| 검색 노출 | 항목이 JS 버튼으로만 연결 | `/items/{slug}.html` 고유 URL·제목·설명·JSON-LD, 시·도/종별 **정적 HTML 표** |
| 항목 | 20개 | **40개** (라섹·단순/특수추나·약침·3인실·HPV·폐렴구균·모발이식·드림렌즈·A형간염·수두 + MRI 어깨·무릎·MRA·유방 정밀초음파·상해진단서·채용신체검사서·레진·인레이·증식치료 사지) |
| 신뢰 장치 | about·privacy | + `methodology.html`(산출 기준) · `editorial-policy.html`(편집 원칙) · `corrections.html`(정정 요청), 전 페이지 푸터 연결 |
| 검수 | 수동 | `scripts/validate_site.py` — 링크·GA4·canonical·제목 중복·수치 일치·사이트맵 전수 검사 |

지역별 통계 API(`getNonPaymentItemSidoCdList`)는 2026-12-07에도 `SERVICETIMEOUT_ERROR`(HTTP 504,
`ResourceLimitException: No resources currently available in pool dsOpenapi`)를 간헐적으로 반환했습니다.
그래서 이번 판은 **이미 받아 둔 응답으로 항목 단위 병합**했습니다: 기존 20개는 2026-12-02 응답,
나머지 20개는 2026-12-07 응답이며 각 페이지에 자기 기준일을 표시합니다.

지역 통계가 없어 보류했던 9개(MRI 어깨·무릎, MRA, 유방 정밀초음파, 상해진단서, 채용신체검사서,
레진, 인레이, 증식치료 사지)는 2026-12-07 재시도에서 **필요한 행이 든 페이지만 골라 받아** 모두
확보했습니다. 행 순서가 종별 통계와 같아 20행 단위 페이지(26·29·31·34·36)와 5행 단위 페이지(73)만
받으면 되었고, `scripts/build_add_payload.py` 로 `data/nonpay_add.json` 을 만들어 병합했습니다.
현재 `meta.skipped_items` 는 비어 있습니다.

### 2026-12-02 개편(이전 단계)에서 바뀐 것

| 구분 | 이전 | 지금 |
| --- | --- | --- |
| 자료 | 병원별 최소·최대 가격(2015~2016년 공개분) + 지역·종별 통계 | **지역·종별 통계만** (매일 갱신) |
| 항목 | 17개 (병원별 10 · 통계만 4 · 자료없음 3) | **20개, 전부 최신 통계 존재** |
| 화면 | 병원 목록을 필터·정렬 | 시·도 중간값 비교 + 종별 비교 + 가격 기준선 체크 |
| 포지셔닝 | "병원별 공개 가격" | "2026년 심평원 최신 지역·종별 비급여 중간값" |
| 가이드 | 2편 | **12편** |

병원별 가격(10년 전 자료)을 화면과 데이터에서 완전히 뺐습니다. 이유는 `about.html`에 적어 두었습니다.
CT·틀니·백내장 수술 행위는 이 오픈API 공개 통계에 없어 목록에도 넣지 않았습니다. 다만 백내장 수술에 쓰는 비급여 치료재료인 조절성 인공수정체(심평원 분류 치료재료/조절성 인공수정체)는 2026-12-20에 41번째 항목으로 추가했습니다.

---

## 2. 바로 보기

```bash
python3 scripts/fetch_hira.py --sample   # 인증키 없이 샘플 데이터로
open site/index.html                     # 파일로 열어도 동작 (site/data/nonpay.js 사용)
```

- 실제 데이터는 `site/data/nonpay.js` 한 파일에 들어 있어 **서버 없이 file:// 로도 열립니다.**
- 샘플 모드에서는 화면 맨 위에 주황색 경고 띠가 뜹니다.
- 로컬 서버: `cd site && python3 -m http.server 8000` → http://localhost:8000

---

## 3. 실제 데이터 수집

### 3-1. 인증키

[공공데이터포털](https://www.data.go.kr) → [건강보험심사평가원_비급여진료비정보조회서비스](https://www.data.go.kr/data/15001700/openapi.do)
→ 활용신청(자동승인) → 마이페이지 인증키. 무료이며 개발계정 기준 하루 10,000회 호출 한도가 있습니다.
이 스크립트는 **4회**만 호출합니다.

```bash
export DATA_GO_KR_KEY='발급받은_인증키'
python3 scripts/fetch_hira.py
```

| 옵션 | 설명 |
| --- | --- |
| `--sample` | 키가 있어도 샘플 데이터로 생성 |
| `--items 도수치료,MRI` | 일부 항목만 수집 |
| `--out`, `--js` | 저장 경로 변경 |

결과물은 두 곳에 동시에 씁니다.

- `data/nonpay.json` — 원본 JSON
- `site/data/nonpay.js` — 같은 내용을 `window.NONPAY_DATA` 로 감싼 파일

### 3-2. 쓰는 API 오퍼레이션

| 용도 | 오퍼레이션 | 비고 |
| --- | --- | --- |
| 종별 통계 | `getNonPaymentItemClcdList` | 714개 `npayCd`. `middAvgUsgh/Gnhp/Hosp` |
| 지역별 통계 | `getNonPaymentItemSidoCdList` | 714개 `npayCd`. `middAvgSl/Ich/Kyg…` 16개 시도 |

> 2026-12-02 실제 호출로 확인한 구조입니다. 병원별 가격(`getNonPaymentItemHospList`)은 이 버전에서 쓰지 않습니다.

| 오퍼레이션 | 필드 |
| --- | --- |
| 통계 공통 | `npayCd, npayKorNm, stdDate` |
| 전국 | `middAvgAll, prcAvgAll, prcMinAll, prcMaxAll` |
| 종별 | `middAvgUsgh/Gnhp/Hosp, prcAvg…, prcMin…, prcMax…` |
| 지역 | `middAvgSl/Ps/Tg/Ich/Dj/Usn/Sj/Kyg/Kaw/Ccb/Ccn/Clb/Cln/Ksb/Ksn/Chj` (+ `prcAvg/…`) |

- `middAvg` = 중간값, `prcAvg` = 평균, `prcMin/prcMax` = 신고된 최저·최고
- 2026년 행정구역 개편으로 광주(`Kw`)가 사라지고 **전남광주(`Cln`)** 로 통합됐습니다. 세종은 `Sj`.
- 한 항목에 코드가 여러 개(임플란트 보철 7종, 독감 백신 14종, 대상포진 3종)면
  **코드별 중간값의 중앙값**을 대표값으로 씁니다. `basis: "variant_median"`, 근거는 `variants`에 남습니다.

---

## 4. 수집·게시 항목 (스펙 41개)

| 분류 | 항목 (통계 코드) |
| --- | --- |
| 재활·물리치료 | 도수치료(`MX1220000`), 체외충격파치료(`SZ0840000`), 증식치료-척추(`MY1430000`) |
| 영상검사 | MRI 뇌(`HE1010001`), MRI 허리(`HE1110000`), MRI 목(`HE1090000`), 복부 초음파(`EB4410000`), 갑상선 초음파(`EB4140000`), 유방 초음파(`EB4210000`) |
| 내시경·검사 | 수면 위내시경 – 진정관리료 Ⅲ(`EA0030000`) |
| 치과 | 임플란트 1치아(7개 코드), 크라운 지르코니아(`UW609F350`) |
| 입원·병실 | 상급병실료 1인실(`ABZ010001`), 2인실(`ABZ020001`) |
| 예방접종 | 대상포진(3개 코드), 독감(14개 코드) |
| 제증명 | 진단서 일반(`PDZ010000`), 영문 진단서(`PDE010001`) |
| 한방 | 추나요법 복잡(`407200000`) |
| 안과 | 라식(`2Z9610001`), 라섹·드림렌즈, 조절성 인공수정체(`BI02…` 80개 코드, 2026-12-20 추가) |

2026-12-20 현재 게시 결과: **항목 41개** · 기준일 2026-12-02/2026-12-07/2026-12-20(항목별 상이) · 시·도 최대 16개.
지역 자료가 없는 항목(2인실 15개, 라식 11개, 모발이식 6개 시·도 등)은 값이 있는 지역만 표시합니다.

추가된 11개: 라섹(`2Z9620001`), 단순추나(`407100000`), 특수추나(`407300001`), 약침(`490100000`),
3인실(`ABZ030001`), HPV 가다실9(`3Z5201003`), 폐렴구균(4개 코드), 모발이식 500~1,000모(`1Z9230002`),
드림렌즈(11개 코드), A형간염(9개 코드), 수두(4개 코드).
추가 9개: 증식치료 사지(`MY1420000`), MRI 어깨(`HE1150000`), MRI 무릎(`HE1200000`), MRA(`HZ1620000`),
유방 정밀초음파(`EB4230000`), 상해진단서 3주 이상(`PDZ020002`), 채용신체검사서 일반(`PDZ010004`),
레진 충전(`U02390000`), 인레이(4개 코드). 보류 항목은 없습니다.

2026-12-20 추가 1개: **조절성 인공수정체**(`cataract-multifocal`, 안과). 심평원 비급여 분류 '치료재료/조절성 인공수정체'(코드 `1992A080` 아래) 코드 95개 중 통계(`getNonPaymentItemClcdList`·`getNonPaymentItemSidoCdList`, stdDate 2026-12-20)에 공개된 80개 코드를 항목 코드로 씁니다(통계 미공개 15개는 제외). 같은 80개 코드의 병원별 목록(`getNonPaymentItemHospList2`)을 새 체크포인트`work/hira-hosp-collected-cataract.json`에 수집(2,115행·병원 152곳·적용일 2026-09-03~2026-11-27·0원 행 0)한 뒤 `work/merge_hosp_checkpoint.py`로 `work/hira-hosp-collected.json`에 합쳤습니다.

---

## 5. 데이터 구조 (schema 2)

`data/nonpay.json`

```jsonc
{
  "meta": {
    "schema": 2,
    "generated_at": "2026-12-02T21:03:30+09:00",
    "source": "건강보험심사평가원_비급여진료비정보조회서비스",
    "license": "공공누리 제1유형(출처표시)",
    "sample_mode": false,
    "item_count": 20,
    "sidos": ["서울", "부산", "…", "제주"],
    "cl_types": ["상급종합", "종합병원", "병원"],
    "standard_date": "2026-12-02",
    "method": "…중간값(middAvg)과 평균(prcAvg)… 코드가 여러 개면 중앙값…"
  },
  "items": [
    {
      "id": "mri_spine",
      "name": "MRI (허리·요천추)",
      "category": "영상검사",
      "unit": "1회",
      "codes": ["HE1110000"],
      "official_name": "자기공명영상진단료(MRI-기본검사)/척추-요천추/일반",
      "note": "허리 디스크·협착을 볼 때 …",
      "standard_date": "2026-12-02",
      "stats": { "median": 480000, "avg": 500396, "min": 120000, "max": 995000,
                 "n": 1, "basis": "single", "code_count": 1 },
      "by_sido": [ { "sido": "인천", "median": 454800, "avg": 471000, "min": 120000, "max": 995000, "n": 1 } ],
      "by_cl":   [ { "cl": "상급종합", "median": 790000, "avg": 830000, "min": 400000, "max": 995000, "n": 1 } ],
      "variants": []            // 코드가 여러 개인 항목만 채워짐
    }
  ]
}
```

- `basis`: `single`(코드 1개) | `variant_median`(코드 여러 개 → 중간값의 중앙값)
- `n`: 그 지역·종별에서 자료가 있는 코드 수
- 병원별 개별 가격(`hospitals`) 배열은 더 이상 없습니다.

---

## 6. 파일 구조

```
nonpay-compare/
├─ README.md
├─ .gitignore
├─ scripts/
│  ├─ fetch_hira.py          통계 수집 (표준 라이브러리만, --from-cache 지원)
│  ├─ merge_sources.py       기준일이 다른 두 수집 결과를 항목 단위로 병합
│  ├─ build_hosp.py          병원별 신고 가격 슬림 JSON 41개 + manifest 생성
│  ├─ build_link_status.py   링크 점검 JSON → 배지 대상 URL 목록(site/data/link-status.json, 2026-12-26)
│  ├─ build_pages.py         항목 페이지 41개·신뢰 페이지·사이트맵·홈 색인 생성
│  ├─ validate_site.py       배포 전 전수 검사 (링크·GA4·canonical·수치·사이트맵)
│  └─ build_site.py          site/ → docs/ 동기화 + 에셋 버전 해시
├─ data/
│  ├─ nonpay.json            수집 결과(JSON)
│  └─ hosp_manifest.json     병원별 표 요약(행·병원 수·적용일·0원 행·SHA-256)
├─ site/                     ← 수정은 항상 여기서
│  ├─ index.html             비교 화면 (지역·종별·가격 체크·전체 표·FAQ)
│  ├─ about.html             자료 소개(출처·계산 방식·한계)
│  ├─ methodology.html       산출 기준
│  ├─ editorial-policy.html  편집·검수 원칙
│  ├─ corrections.html       정정 요청 (문의: nam8yu@gmail.com)
│  ├─ items/{slug}.html      항목 전용 페이지 41개 (요약 3수치·체크·정적 표·FAQ·JSON-LD)
│  ├─ tools/medical-expense-credit.html  의료비 세액공제 계산기 (2026년 귀속)
│  ├─ tools/total-cost-calculator.html   총비용 계산기 (MRI·임플란트·모발이식, 입력은 데이터에서 채움)
│  ├─ privacy.html           개인정보처리방침
│  ├─ 404.html
│  ├─ sitemap.xml            홈 1·신뢰 페이지 6·가이드 13(목록 포함)·계산기 2·항목 41 = 63 URL
│  ├─ robots.txt
│  ├─ assets/{app.js,hosp.js,style.css,favicon.svg}
│  ├─ data/nonpay.js
│  ├─ data/hosp/{slug}.json  항목별 병원별 신고 가격 슬림 JSON 41개
│  └─ guides/                가이드 12편 + 목록
└─ docs/                     ← site/ 복사본. GitHub Pages 가 서빙
```

### 6-1. 병원별 신고 가격 표 (2026-12-19 추가)

41개 항목 페이지 아래 `#hosp` 섹션이 항목별 슬림 JSON `site/data/hosp/{slug}.json` 하나만 `fetch` 해
병원별 비급여 신고 가격(병원급 이상) 표를 그립니다. 정렬은 시·도 → 시군구 → 병원명 가나다순뿐이며
가격순 정렬·순위·추천·최저가 강조는 없습니다. 필터(시·도·종별·세부 항목·병원명)는 브라우저 안에서만
동작하고 입력값을 서버·URL·GA4 로 보내지 않습니다.

```bash
python3 scripts/build_hosp.py --src ../work/hira-hosp-collected.json   # 심평원 getNonPaymentItemHospList2 수집 체크포인트 → site/data/hosp/*.json + data/hosp_manifest.json
python3 scripts/build_pages.py    # 항목 페이지에 #hosp 섹션(수치·필터·안내문) 생성
python3 scripts/validate_site.py  # 병원별 표 수치·경로·안전한 URL 검사 포함
python3 scripts/build_site.py     # docs/ 로 복사하며 hosp.js·data/hosp/*.json 파일명에 해시를 붙임
```

- 슬림 JSON(v1): `{v, slug, item, updated, codes[[npayCd, 세부명, npayKorNm]], sido[], sggu[], cl[], hosp[[병원명, sidoIdx, sgguIdx, clIdx, url|null]], rows[[hospIdx, codeIdx, minPrc, maxPrc, 'YYYY-MM-DD']]}` — 29MB 체크포인트가 41개 파일 합계 약 4.8MB 로 줄어듭니다.
- `minPrc`(또는 `maxPrc`)가 0인 행은 지우지 않고 0을 그대로 두며, 화면(hosp.js)에서 `병원 확인 필요`로 표시합니다.
- 홈페이지 링크(`urlAddr`)는 `http://`·`https://` 스킴 + 호스트 + 공백 없음일 때만 남기고 나머지는 버립니다(`javascript:` 등 포함 제외). `세종시` 는 표시만 `세종` 으로 맞춥니다.
- `data/hosp_manifest.json` 은 항목별 행·병원 수·적용일 범위·0원 행·SHA-256 요약으로 `validate_site.py` 가 대조합니다.

### 6-2. 외부 링크 점검 배지 (2026-12-26 추가)

`scripts/check_links.py --all` 점검 결과에서 **확실히 끊긴 병원 URL**(DNS 조회 실패 · HTTP 404 · 연결 거부 ·
HTTP 5xx · URL 형식 오류)만 골라 `site/data/link-status.json` 에 따로 저장하고, 그 URL 의 병원 카드 링크
옆에 회색 배지 `접속 확인 안 됨 (YYYY-MM-DD 점검)` 을 붙입니다(제목: `자동 점검(해외 서버) 기준 접속 실패. …`).
원본 URL·금액·병원명은 고치지 않으며 링크는 그대로 새 창에서 열립니다. 시간 초과(timeout)·접근 차단(401/403/405/429/999)·
SSL/TLS 오류·400/407/409·Connection reset·수동 재확인 정상(`www.hdgh.co.kr`)은 배지 대상에서 뺍니다.

```bash
python3 scripts/build_link_status.py --src ../work/link-check-full-20261225.json   # → site/data/link-status.json (checked_at 2026-12-25)
python3 scripts/build_pages.py && python3 scripts/build_site.py                    # docs/ 에 해시 파일 link-status.<hash>.json 으로 반영
python3 scripts/validate_site.py --no-review                                       # [link-badge] 검사 포함
```

- 점검 파일 이름에 8자리 날짜(예: `…20261225.json`)가 있으면 `checked_at` 이 그 날짜로 정해집니다. 다른 이름이면 `--checked-at YYYY-MM-DD` 를 줍니다.
- `data-hp-link-status="../data/link-status.json"`(`#hosp` 섹션)을 `hosp.js` 가 `fetch` 해, 목록에 있는 링크에만 배지를 붙입니다. 파일을 못 읽으면 배지 없이 카드만 그립니다.
- 교체 절차: 새 점검 JSON 으로 `build_link_status.py` 재실행 → `build_pages.py` → `build_site.py` → `validate_site.py --no-review` → 커밋·push.

---

## 7. 화면·로직 메모

- 항목(20) → 시·도(전국 포함 16) 선택. 주소창에 `?item=mri_spine&sido=인천` 이 남아 링크 공유가 됩니다.
- 요약 4칸: 전국 중간값 · 선택 지역 중간값(전국 대비 %) · 전국 평균 · 종별 격차(배수)
- **시·도별 중간값**: 16개 지역을 가격순으로 세우고 막대·전국 대비 % 표시. 행을 누르면 그 지역이 기준이 됩니다.
- **종별 중간값**: 상급종합·종합병원·병원 카드와 배수 인사이트.
- **적정 가격 기준선 체크**: 금액 입력 → 중간값·평균과 비교, 신고 범위 위에 위치 표시.
  금액은 브라우저 안에서만 계산합니다(서버 전송 없음).
- **전체 항목 표**: 41개 항목의 전국 중간값·평균·신고 범위. 항목을 누르면 비교 화면으로 이동.
- 접근성: 입력마다 `label`, 결과 영역 `aria-live`, 지역 행 `aria-pressed`.

---

## 8. 배포

GitHub Pages — `main` 브랜치의 `/docs` 폴더를 서빙합니다.

```bash
python3 scripts/build_site.py      # site/ → docs/ (에셋 ?v= 해시 갱신 포함)
git add -A && git commit -m "…" && git push
```

- 하위 경로(`/nonpay-compare/`)로 서빙되므로 `site/` 안의 링크는 **상대 경로**여야 합니다.
- 데이터 갱신 루틴:

```bash
export DATA_GO_KR_KEY='발급받은키'
python3 scripts/fetch_hira.py && python3 scripts/build_site.py
git add -A && git commit -m "데이터 갱신 $(date +%F)" && git push
```

---

## 9. 배포 전 체크리스트

```bash
python3 scripts/build_pages.py     # 항목·신뢰 페이지·사이트맵 재생성
python3 scripts/build_site.py      # site/ → docs/
python3 scripts/validate_site.py   # 오류 0건 확인 (종료코드 1이면 배포 중단)
```


- [x] 도메인 — `nonpaycheck.com`
- [x] 문의 이메일 — `nam8yu@gmail.com` (about·privacy)
- [x] 실제 데이터 — `sample_mode: false`, 기준일 2026-12-02
- [x] 가이드 12편 + sitemap 반영
- [ ] 애드센스 — 승인 후 각 페이지 `<head>`에 스크립트, 사이트 루트에 `ads.txt`
- [ ] Search Console / 네이버 서치어드바이저 — 사이트맵 제출
- [ ] 사이트 이름 — `진료비 지도` 를 원하는 이름으로

### 애드센스 심사에서 주의할 점

- YMYL(건강·금융) 영역입니다. `about`의 정정 정책·출처 표시는 그대로 유지하세요(공공누리 제1유형은 출처 표시가 조건).
- 샘플 모드(`sample_mode: true`)인 채로 배포하면 안 됩니다.
- 모든 금액 페이지에 "고지의 효력이 없음" 문구가 있어야 합니다.

---

## 10. 알려진 한계

1. **개별 병원 가격이 없습니다.** 2015~2016년 자료를 뺀 대가입니다. 특정 병원 가격은 그 병원의 비급여 고지로만 확인할 수 있습니다.
2. **의원·치과의원·한의원이 없습니다.** 원자료가 병원급 이상만 포함합니다.
3. **CT·틀니·백내장 수술 행위 통계가 없습니다.** 이 오픈API의 714개 항목에 없습니다. 백내장 수술에 쓰는 비급여 치료재료인 조절성 인공수정체는 2026-12-20부터 41번째 항목(80개 코드)으로 다룹니다.
4. 신고 최저·최고에는 특수 조건의 값이 섞일 수 있어(예: 도수치료 2,000원) 가격 체크의 눈금이 넓게 보일 수 있습니다.
5. 데이터 갱신이 수동입니다. GitHub Actions 정기 실행을 붙이면 기준일이 자동으로 최신이 됩니다.

---

## 11. 데이터 이용 조건

- 출처: 건강보험심사평가원 「비급여진료비정보」, 공공데이터포털(data.go.kr) 오픈API, 데이터 ID 15001700
- 라이선스: **공공누리 제1유형(출처표시)** — 출처를 밝히면 상업적 이용·변형 허용(저작권법 제24조의2)
- 범위: **병원급 이상 의료기관만**. 의원·치과의원·한의원은 원자료에 없습니다.
- 표시 금액은 고지의 효력이 없고, 실제 금액은 해당 병원 고지가 우선합니다.

---

## 12. 2026-12-25 1~12번 개선 요약 (구현·검증·배포)

| # | 개선 | 핵심 변경 |
| --- | --- | --- |
| 1 | 시군구 검색 필터 | 항목 페이지 `#hosp` 에 `#hp-sggu` 추가(시·도 선택에 종속). `hosp.js` 가 `D.hosp` 의 (시·도, 시군구) 쌍으로 선택지를 채우고 `D.sggu` 인덱스로 필터. 예: 인천 → 검단구 |
| 2 | 동일 병원 카드 통합 | `hosp.js` `groupRows()` — `ykiho` 당 카드 1개. 재료·세부 항목이 여러 개면 카드 안에 항목별 신고 가격 나열(신고 건수·원자료 그대로) |
| 3 | 메인 화면 편의성 | hero 아래 `.feature-tiles` 4개 타일(병원별 신고 가격 조회·지역별 진료비 비교·총비용 계산기·의료비 세액공제 계산기). 하단 quicklinks·중복 tx-band 배너 제거, 01·02 읽기 규칙 접기 |
| 4 | 모바일 최적화 | 344·360·390·768·840·1280 점검 — 터치 영역(≥40~44px), 입력 16px, 시·도 행 격자, 세액공제 계산기 격자 넘침 수정(`minmax(0,1fr)`), 접이식 펼침(768~960) 규칙 |
| 5 | 지역별 통계 신뢰성 | `site/data/region_counts.js`(매 빌드 재계산) — 홈 시·도 행에 신고 의료기관 수(‘N곳’)와 3곳 이하 ‘표본 적음’. 복수 코드 9개 항목의 시·도 대표값 ↔ 재료별 전국 중간값 구분 문구(홈·항목 페이지) |
| 6 | 총비용 계산기 | 계산 범위를 **‘신고 단가 기반 단순 환산 범위’** 로 구분 표기(‘전국 신고 범위’와 구분). 음수→0·1억 원 상한·개수 1~20 클램프와 경고 문구 |
| 7 | 병원 견적 A/B 비교 | 총비용 계산기 `#ab` 섹션 — 병원 A/B 재료비·기본 시술비·시술 개수·검사비·마취비·추가 비용 → 최종 합계·차액. 추천 없음, 브라우저 내부만. MRI·임플란트·모발이식 결과의 ‘A에 넣기/B에 넣기’ 연계 |
| 8 | 견적 결과 활용 | 결과 복사(clipboard+fallback) · 인쇄/PDF 저장(`@media print` 전용 시트) · 상담 체크리스트(임플란트·MRI 허리·수면 위내시경 `#check`) 연결 |
| 9 | 통합 검색 | 한/영·띄어쓰기·일반 표현 동의어(요추 MRI·허리mri·Zirconia·dental implant·lumbar 등). 0건일 때 관련 항목(바이그램 유사도)·대체 검색어 칩. 제안 클릭은 `np_search_click` result_type `suggest` handoff |
| 10 | 병원 홈페이지 링크 | 링크를 ‘병원 공식 홈페이지 / 비급여 고지 페이지 / 심평원 공개 정보’로 구분 표시. `scripts/check_links.py` + `.github/workflows/link-check.yml`(주 1회, 150개·0.4초 간격·8초 timeout) |
| 11 | SEO·성능 | 기존 URL 63개·사이트맵 유지, 계산기 제목·설명·JSON-LD FAQ 갱신, GA4 기존 15종 + 신규 2종(`np_quick_access`·`np_quote_tool`) = 17종, privacy.html §3·개정 이력 동기화, `validate_site.py` 화이트리스트 |
| 12 | 자동 검증·운영 | `validate_data.py`(대표값 재계산·지역 범위⊂전국·색인 범위) · `validate_site.py` `[up-01..12]` 회귀 규칙 · `.github/workflows/validate-and-deploy.yml`(검증 실패 시 deploy 미실행) · `scripts/update_pipeline.py` · `UPDATE_2027.md` |

### 배포·운영

- CI/CD 워크플로 템플릿: `ops/github-workflows/validate-and-deploy.yml` · `ops/github-workflows/link-check.yml`
  (연결된 자동화 계정의 GitHub App 에 `workflows` 권한이 없어 `.github/workflows/` 로 push 할 수 없어 이 폴더에 둠 —
  GitHub 웹에서 `.github/workflows/` 로 옮기면 바로 작동합니다. 절차는 `UPDATE_2027.md` §5)
- `main` push → Actions `validate-and-deploy`: `build_pages → build_site → validate_site --no-review → 재빌드 멱등성` 통과 시에만 `docs/` 를 Pages 로 배포합니다(deploy 잡은 `needs: validate`).
- 저장소 Pages Source 가 `GitHub Actions`(build_type=workflow)이면 위 워크플로가 유일한 배포 경로가 되어 **검증 실패 시 배포가 차단**됩니다. 현재는 `main /docs` 레거시 빌드이므로 push 만으로 Pages 가 빌드되고, 워크플로는 검증만 수행합니다(deploy 잡은 건너뜀).
- 외부 링크 정기 점검: `ops/github-workflows/link-check.yml`(매주 월요일 03:00 KST) · 로컬 `python3 scripts/check_links.py --limit 120 --out ../work/link-check.json`.
- 링크 점검 배지 갱신: `python3 scripts/build_link_status.py --src ../work/link-check-full-<YYYYMMDD>.json && python3 scripts/build_pages.py && python3 scripts/build_site.py && python3 scripts/validate_site.py --no-review`.
- 2027년 데이터 갱신은 `UPDATE_2027.md` 와 `python3 scripts/update_pipeline.py --fetch --hosp-src <체크포인트>` 를 따릅니다.
