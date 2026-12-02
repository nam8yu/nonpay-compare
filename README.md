# 진료비 지도 — 비급여 진료비 비교 (프로토타입)

건강보험심사평가원이 공개하는 **비급여 진료비** 자료를 받아, 항목·지역·병원 종별로
비교해 주는 정적 웹사이트와 수집 스크립트입니다. 애드센스·SEO 프로젝트 1호의 출발점으로
만든 프로토타입입니다. 빌드 도구도, 프레임워크도, 외부 CDN도 쓰지 않습니다.

> **사이트 이름 `진료비 지도`는 임시 이름입니다.** 원하는 이름으로 바꾸려면
> `site/` 안의 HTML에서 `진료비 지도` 문자열을 찾아 바꾸면 됩니다.

---

## 1. 지금 바로 보기 (인증키 없이)

```bash
python3 scripts/fetch_hira.py --sample
open site/index.html          # macOS
# 윈도우: start site\index.html
```

- 데이터는 `site/data/nonpay.js` 한 파일로 들어 있어 **서버 없이 file:// 로도 열립니다.**
- 이 상태는 **샘플 데이터 모드**입니다. 병원 이름이 모두 `샘플...`으로 시작하고,
  화면 맨 위에 주황색 경고 띠가 뜹니다. 실제 병원 가격이 아닙니다.
- 로컬 서버로 보고 싶다면: `cd site && python3 -m http.server 8000` → http://localhost:8000

---

## 2. 실제 데이터로 바꾸기

### 2-1. 인증키 발급 (5분, 자동승인)

1. [공공데이터포털](https://www.data.go.kr) 로그인
2. [건강보험심사평가원_비급여진료비정보조회서비스](https://www.data.go.kr/data/15001700/openapi.do) 접속
3. **활용신청** → 이용목적(예: "비급여 진료비 비교 정보 사이트 운영") 입력 → 신청
4. 보통 즉시 자동승인. 마이페이지 → 오픈API → 인증키(Encoding/Decoding) 확인

무료이며 개발계정 기준 **하루 10,000회** 호출 한도가 있습니다. 이 스크립트는 항목 17개 기준
**30~50회**만 호출하므로 하루 몇 번 돌려도 여유가 큽니다.

### 2-2. 수집 실행

```bash
export DATA_GO_KR_KEY='발급받은_인증키'      # 윈도우 PowerShell: $env:DATA_GO_KR_KEY="..."
python3 scripts/fetch_hira.py
```

| 옵션 | 설명 |
| --- | --- |
| `--sample` | 키가 있어도 샘플 데이터로 생성 |
| `--items 도수치료,MRI` | 일부 항목만 수집 |
| `--max-rows-per-item 3000` | 항목당 최대 행 수 (기본 3000) |
| `--out`, `--js` | 저장 경로 변경 |

결과물은 두 곳에 동시에 씁니다.

- `data/nonpay.json` — 원본 JSON (다른 프로그램·분석용)
- `site/data/nonpay.js` — 같은 내용을 `window.NONPAY_DATA` 로 감싼 파일 (사이트가 읽는 파일)

### 2-3. 실제로 쓰는 API 오퍼레이션

| 용도 | 오퍼레이션 | 비고 |
| --- | --- | --- |
| 비급여 항목 코드 목록 | `getNonPaymentItemCodeList` | 54개. `divCd1`(대분류)+`divCd2`(코드) 구조 |
| 병원별 최소·최대 가격 | `getNonPaymentItemHospList` | `itemCd` 필수(`divCd2`, 예: `A1100`). 항목별로 호출 |
| 종별 통계 | `getNonPaymentItemClcdList` | 714개 `npayCd`. `middAvgUsgh/Gnhp/Hosp` |
| 지역별 통계 | `getNonPaymentItemSidoCdList` | 714개 `npayCd`. `middAvgSl/Ich/Kyg…` 16개 시도 |

> 오퍼레이션 이름과 필드명은 2026-12-02 실제 호출로 확인했습니다. (`getNonPaymentItemHospListDtl`,
> `getNonPaymentDamtClList` 같은 추정 이름은 12번 오류 `NO_OPENAPI_SERVICE_ERROR`가 납니다.)

실제 응답 필드는 이렇습니다. 문서에 따라 짐작하지 말고 이 이름을 쓰십시오.

| 오퍼레이션 | 필드 |
| --- | --- |
| 병원목록 | `yadmNm, ykiho, clCdNm, sidoCdNm, sgguCdNm, url, prcMin, prcMax, itmCd, itmCdNm, itmPrcMin, itmPrcMax, invtDt` |
| 항목코드 | `divCd1, divCd1Nm, divCd2, divCd2Nm, divCd2Dsc` |
| 종별·지역 통계 | `npayCd, npayKorNm, middAvgAll, prcMinAll, prcMaxAll, middAvgUsgh/Gnhp/Hosp, middAvgSl/Ich/…` |

**중요한 구조 차이** — 병원별 가격은 54개 코드 체계(`divCd2`), 지역·종별 통계는 714개
`npayCd` 체계입니다. 서로 코드가 맞지 않으므로 한 항목을 두 체계에 각각 연결해야 합니다.
`scripts/fetch_hira.py`의 `CURATED` 가 그 연결표입니다(`codes` = 병원별, `stats` = 통계 이름).

---

## 3. 수집하는 17개 항목과 자료 수준

심평원이 병원별 가격을 공개하는 항목은 **54개뿐**이라, 17개 항목 모두가 병원별 자료를
가지는 것은 아닙니다. 화면과 데이터에 `data_level`로 구분해 두었습니다.

| 분류 | 항목 | 자료 수준 |
| --- | --- | --- |
| 재활·물리치료 | 도수치료(1회), 체외충격파치료(1회) | `stats` 지역·종별 통계만 |
| 영상검사 | MRI(뇌·뇌혈관), MRI(허리·요추), 초음파(복부) | `hospital` 병원별+통계 |
| 영상검사 | CT(복부·조영제) | `none` 공개 항목에 없음 |
| 내시경·검사 | 수면 위내시경 | `hospital` 병원별(진정내시경 환자관리료) |
| 치과 | 임플란트(1개) | `hospital` 병원별+통계 |
| 치과 | 틀니(1악) | `none` 공개 항목에 없음 |
| 안과 | 백내장 수술(단안) | `none` 공개 항목에 없음 |
| 예방접종 | 대상포진, 독감(인플루엔자) | `stats` 지역·종별 통계만 |
| 입원·병실 | 상급병실료 차액(1인실·1일), (2인실·1일) | `hospital` 병원별+통계 |
| 제증명 | 진단서(일반), 소견서, 영문 진단서 | `hospital` 병원별+통계 |

2026-12-02 수집 결과: 항목 17개(병원별 10 · 통계만 4 · 자료없음 3), 병원 행 3,737건.

---

## 4. 데이터 구조

`data/nonpay.json`

```jsonc
{
  "meta": {
    "generated_at": "2026-12-02T19:34:09+09:00",
    "source": "건강보험심사평가원_비급여진료비정보조회서비스",
    "license": "공공누리 제1유형(출처표시)",
    "sample_mode": false,             // true면 화면에 주황색 경고 띠
    "item_count": 17,
    "hospital_row_count": 3737,
    "coverage": { "hospital": 10, "stats": 4, "none": 3 },
    "unavailable_items": [ { "id": "cataract", "name": "백내장 수술 (단안)", "reason": "심평원 오픈API 공개 항목에 없음" } ]
  },
  "items": [
    {
      "id": "mri_spine",                  // 사이트가 쓰는 고정 키
      "code": "G1400",                    // 병원목록 코드 (여러 개면 G1100+G1200)
      "name": "MRI (허리·요추)",
      "official_name": "MRI진단료 · 요천추(허리부위)",
      "category": "영상검사",
      "unit": "1회",
      "data_level": "hospital",          // hospital | stats | none
      "stats": { "count": 306, "min": 200000, "median": 470000, "max": 750000,
                 "median_source": "computed", "basis": "공개된 병원 최소가격의 중간값" },
      "by_sido": [ { "sido": "인천", "count": 20, "min": 420000, "median": 470000, "max": 470000 } ],
      "by_cl":   [ { "cl": "상급종합", "count": 44, "min": 420000, "median": 620000, "max": 750000 } ],
      "official_stats": { "median": 480000, "min": 120000, "max": 995000 },  // 참고용
      "price_asof": { "from": "2015-09-11", "to": "2016-07-18" }          // 원자료 공개 시점
    }
  ],
  "hospitals": [
    { "item": "mri_spine", "name": "온누리병원", "cl": "종합병원",
      "sido": "인천", "sggu": "검단구", "url": "",
      "min": 470000, "max": 470000, "invt": "2015-12-30", "lines": 1, "code": "G1400" }
  ]
}
```

- `data_level`
  - `hospital` — 병원별 공개 가격이 있음. `median_source: "computed"`(수집한 병원 최소가격으로 계산)
  - `stats` — 병원별 공개 없음, 시·도·종별 통계만. `median_source: "official"`(통계 1개 항목)
    또는 `"official_aggregate"`(예: 독감 백신 14개 제품 중간값의 중앙)
  - `none` — 이 오픈API 공개 항목에 아예 없음(CT·틀니·백내장). 화면에 ‘자료 없음’으로 표시
- 병원별 자료가 있는 항목은 **같은 병원 집합끼리** 비교해야 배지가 어긋나지 않으므로, 지역 중간값을
  수집한 행으로 직접 계산합니다. 심평원 통계 중간값은 `official_stats` 에 참고용으로 함께 둡니다.
- `hospitals[].invt` 는 원자료 `invtDt`(조사·공개 시점)입니다. 적용 시작·종료일은 이 API에 없습니다.
- **병원별 가격은 2015~2016년 공개분입니다** (`meta.hospital_price_asof`, `items[].price_asof`).
  지역·종별 통계(`stdDate`)는 2026-12-02 기준입니다. 이 차이는 화면·about에 명시합니다.
- `hospitals[].item` 은 `items[].id` 와 같은 값입니다(조인 키).

---

## 5. 파일 구조

```
nonpay-compare/                (저장소 루트 = 이 폴더)
├─ README.md
├─ .gitignore                 .env·키 파일·캐시 제외
├─ scripts/
│  ├─ fetch_hira.py          수집 스크립트 (표준 라이브러리만 사용)
│  └─ build_site.py          site/ → docs/ 동기화 (배포용)
├─ data/
│  └─ nonpay.json            수집 결과(JSON)
├─ site/                     ← 수정은 항상 여기서
└─ docs/                     ← site/ 복사본. GitHub Pages 가 서빙하는 폴더
```

---

## 6. 배포

현재 배포: **GitHub Pages** — https://nam8yu.github.io/nonpay-compare/

### GitHub Pages (현재 방식)

- Settings → Pages → Source: **Deploy from a branch** / Branch: `main` / Folder: **`/docs`**
- 사이트를 고친 뒤에는 항상 `python3 scripts/build_site.py` 로 `site/` → `docs/` 를 복사하고
  `docs/` 를 함께 커밋합니다.
- 하위 경로(`/<저장소>/`)로 서빙되므로 `site/` 안의 링크는 반드시 **상대 경로**여야 합니다
  (`/assets/...` 같은 루트 절대 경로는 깨집니다).

> 처음에 만든 `.github/workflows/pages.yml` (Actions 배포)은 연결된 GitHub 앱에 `workflows`
> 쓰기 권한이 없어 푸시가 거부되어 `docs/` 방식으로 바꿨습니다.

### Cloudflare Pages (대안)

1. 저장소를 연결하고 **Build command: 비워 둠 / Build output directory: `site`**
2. 도메인 연결 (루트 배포이므로 절대 경로도 동작)

### 데이터 갱신

하루 1회 정도 로컬에서 아래를 실행하고 커밋하는 것이 가장 단순합니다.

```bash
export DATA_GO_KR_KEY='발급받은키'
python3 scripts/fetch_hira.py && python3 scripts/build_site.py
git add -A && git commit -m "데이터 갱신 $(date +%F)" && git push
```

정기 실행이 필요하면 GitHub Actions Secrets 에 `DATA_GO_KR_KEY` 를 넣고 같은 명령을 돌리는
워크플로를 추가할 수 있습니다(공공데이터포털 키는 저장소에 절대 커밋하지 마세요).

---

## 7. 배포 전 체크리스트

- [x] **도메인 치환** — `nam8yu.github.io/nonpay-compare` 로 바꿈
      (`site/*.html`의 canonical·og:url, `site/sitemap.xml`, `site/robots.txt`)
- [ ] **문의 이메일** — `contact@example.com` 을 실제 주소로 (`about.html`, `privacy.html`)
- [ ] **사이트 이름** — `진료비 지도` 를 원하는 이름으로
- [ ] **실제 데이터 수집** — 인증키로 `fetch_hira.py` 실행 (샘플 모드 경고 띠가 사라져야 함)
- [ ] **애드센스** — 심사 승인 후 각 페이지 `<head>`에 스크립트 삽입,
      `ads.txt`를 사이트 루트에 배치
- [ ] **Search Console / 네이버 서치어드바이저** — 사이트맵 제출

### 애드센스 심사에서 주의할 점

- 이 사이트는 **YMYL(건강·금융)** 영역입니다. 지금의 `about`·`privacy`·가이드 2편은
  최소 요건이고, 승인 확률을 올리려면 가이드 글을 10편 이상으로 늘리는 편이 안전합니다.
- 데이터가 **샘플 모드인 채로 배포하면 안 됩니다.** 병원명이 `샘플...`인 화면은
  신뢰도 심사에서 불리하고, 무엇보다 방문자에게 틀린 정보를 보여 줍니다.
- `about.html`의 정정 정책·출처 표시는 그대로 유지하세요. 공공누리 제1유형은
  출처 표시가 조건입니다.

---

## 8. 화면·로직 메모

- 필터: 항목 / 시·도 / 시·군·구 / 병원명 / 종별(단일 선택, 다시 누르면 해제)
- 정렬: 가격 낮은 순·높은 순·중간값 대비 낮은 순·병원명 순
- **배지** = (병원 최소가격 − 지역 중간값) ÷ 지역 중간값 × 100.
  ±3% 안쪽은 `비슷함`, 낮으면 초록, 높으면 주황.
- 주소창에 조건이 남습니다(`?item=SAMPLE-dose&sido=인천`). 링크 공유·뒤로 가기 대응.
- 접근성: 모든 입력에 `label`, 결과 수에 `aria-live`, 칩은 `aria-pressed`.

### 알려진 한계 (다음 단계 후보)

1. **항목 1개 = 코드 1개**로 매칭합니다. 실제로는 한 항목에 코드가 여러 개(부위·횟수·재료)라
   코드 그룹으로 묶으면 비교가 더 정확해집니다.
2. **시·군·구 필터는 수집된 행 기준**입니다. 원자료에 없는 구는 목록에 뜨지 않습니다.
3. 항목별 고정 URL(`/item/dose/`)과 지역별 페이지(`/region/인천/`)를 만들면 SEO 표면적이 커집니다.
   지금은 쿼리 파라미터만 있어 검색 유입 페이지가 1개입니다.
4. 병원 상세(요양기관 URL·주소)는 `getNonPaymentItemHospDtlList`로 보강할 수 있습니다.
5. 데이터 갱신이 수동입니다. GitHub Actions 정기 실행을 붙이면 "자료 기준일"이 자동으로 최신이 됩니다.

---

## 9. 데이터 이용 조건

- 출처: 건강보험심사평가원 「비급여진료비정보」, 공공데이터포털(data.go.kr) 오픈API, 데이터 ID 15001700
- 라이선스: **공공누리 제1유형(출처표시)** — 출처를 밝히면 상업적 이용·변형 허용
  (저작권법 제24조의2)
- 범위: **병원급 이상 의료기관만** 포함. 의원·치과의원·한의원은 원자료에 없습니다.
- 표시 금액은 고지의 효력이 없고, 실제 금액은 해당 병원 고지가 우선합니다.
  이 문구는 사이트 상단·하단·`about.html`에 모두 들어가 있습니다.
