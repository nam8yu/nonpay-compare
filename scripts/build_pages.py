#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
항목별 전용 페이지 · 신뢰 페이지 · 사이트맵 생성기
────────────────────────────────────────────────────────────
`data/nonpay.json` (fetch_hira.py 산출물)만 읽어 아래를 만든다.

  site/items/{slug}.html        37개 항목 전용 페이지 (정적 HTML 표 포함)
  site/methodology.html         산출 기준
  site/editorial-policy.html    편집 원칙
  site/corrections.html         정정 요청
  site/sitemap.xml              전체 URL
  site/index.html               항목 링크 목록(마커 사이) 갱신
  site/about.html               항목 수·목록 문구 갱신(마커 사이)

수치·문장은 모두 data/nonpay.json 에서 계산한다. 페이지에 손으로 적은
금액은 없다. 실행 순서:

    python3 scripts/build_pages.py
    python3 scripts/build_site.py

(build_site.py 가 site/ → docs/ 로 복사하며 에셋 해시를 바꾼다.)
"""

from __future__ import annotations

import html
import json
import math
import os
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import statutory_caps

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA_PATH = ROOT / "data" / "nonpay.json"

SITE_URL = "https://nonpaycheck.com"
GA_ID = "G-460PKM71KB"
# 심평원 공식 병원별 비급여 조회 화면(소개 페이지). 페이지마다 '직접 조회' 버튼이 이 주소로 나간다.
HIRA_URL = "https://www.hira.or.kr/npay/index.do?pgmid=HIRAA030009000000"
NAVER = "87fcb748b8e05e7085ea139539c285a0f6c0a8cf"
# Google AdSense 게시자 ID(2026-12-29, nam8yu@gmail.com 계정 · pub-6278221833405490).
# 소유권 확인용 메타 태그만 넣는다 — 광고 스크립트(adsbygoogle.js)는 승인 전까지 넣지 않는다.
ADSENSE_CLIENT = "ca-pub-6278221833405490"
BRAND = "진료비 지도"
EMAIL = "nam8yu@gmail.com"

# 사이트 전체가 한 판에 바뀌는 날의 수정일. JSON-LD dateModified · 화면 '최근 수정' ·
# sitemap lastmod 가 모두 이 값을 쓴다(세 곳이 어긋나지 않게). 필요하면 SITE_REVISION 으로 고정한다.
REVISION = os.environ.get("SITE_REVISION") or datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
# 페이지별 수정일 예외(2027-01-03 추가): 이번 빌드에서 내용이 실제로 바뀐 페이지만 따로 올린다(일괄 갱신 금지).
# 예) SITE_REVISION=2026-12-29 SITE_CHANGED_REVISION=2027-01-03 SITE_CHANGED_PAGES="index.html,items/dose-therapy.html"
_CHANGED_PAGES = {p.strip() for p in os.environ.get("SITE_CHANGED_PAGES", "").split(",") if p.strip()}
_CHANGED_REVISION = os.environ.get("SITE_CHANGED_REVISION", "")


def rev_for(rel: str) -> str:
    """페이지(또는 sitemap 경로)별 수정일 — 내용이 실제로 바뀐 페이지에만 다른 날짜를 쓴다."""
    if rel in _CHANGED_PAGES and _CHANGED_REVISION:
        return _CHANGED_REVISION
    return REVISION
# 항목 전용 40페이지를 처음 공개한 날(README 2026-12-07 1단계 개편). data 기준일과는 다른 값이다.
ITEMS_PUBLISHED = "2026-12-07"
TRUST_PUBLISHED = "2026-12-02"

OG_IMAGE = SITE_URL + "/assets/og-cover.png"
ORG_ID = SITE_URL + "/#org"
ORG_DESC = "건강보험심사평가원 공개 비급여 진료비 통계를 항목·지역·종별로 정리한 비의료인 운영 정보 사이트"
EDITORIAL_URL = SITE_URL + "/editorial-policy.html"
CORRECTIONS_URL = SITE_URL + "/corrections.html"
LAW_CAP_URL = "https://www.law.go.kr/admRulLsInfoP.do?admRulSeq=2100000197953"
# P2-02 — 공개 정정 이력의 단일 원천(루트 data/. site/data 로 복사하지 않아 docs 미러에 노출되지 않는다).
CORRECTIONS_PATH = ROOT / "data" / "corrections.json"
CL_BADGE = {
    "수정 완료": "cl-badge--done",
    "확인 중": "cl-badge--checking",
    "반영 예정": "cl-badge--planned",
    "유지(원자료 그대로)": "cl-badge--kept",
}
CL_STATUS_ORDER = ["수정 완료", "확인 중", "반영 예정", "유지(원자료 그대로)"]
CL_CATEGORIES = ["링크", "명칭·데이터 표시", "고시·사실", "사실", "통계", "표시 오류",
                 "메타·구조화 데이터", "개인정보 고지", "표현", "표기"]
# 전역 푸터 1줄 비의료 고지(P2-01). 모든 페이지 푸터에 같은 문장이 들어간다.
FOOT_NONMED = "이 사이트는 비의료인(개인)이 운영하며, 의료기관·의료인의 검수·감수를 받지 않았습니다."
ORGANIZATION = {
    "@type": "Organization",
    "@id": ORG_ID,
    "name": BRAND,
    "url": SITE_URL + "/",
    "logo": {"@type": "ImageObject", "url": OG_IMAGE, "width": 1200, "height": 630},
    "description": ORG_DESC,
    "publishingPrinciples": EDITORIAL_URL,
    "correctionsPolicy": CORRECTIONS_URL,
    "contactPoint": {"@type": "ContactPoint", "contactType": "customer service", "email": EMAIL},
}

# ── 항목별 세 번째 FAQ (나머지 두 개는 데이터에서 자동 생성) ──────────────
FAQ3: dict[str, tuple[str, str]] = {
    "dose": (
        "도수치료는 몇 회를 기준으로 견적을 봐야 하나요?",
        "1회 가격만 보면 총액을 놓치기 쉽습니다. 10회·20회 묶음 견적을 받을 때는 ① 회차당 금액 "
        "② 중간에 그만둘 때의 환불 규정 ③ 실손보험의 연간 횟수 한도를 함께 확인하세요. "
        "이 페이지의 금액은 1회 기준이라 묶음 총액과 바로 비교할 수 없습니다.",
    ),
    "shockwave": (
        "체외충격파와 도수치료를 함께 받으면 어떻게 청구되나요?",
        "두 항목은 각각 비급여로 따로 청구됩니다. 묶음 상품으로 안내받았다면 항목별 단가가 적힌 "
        "견적서를 요청해 이 페이지의 값과 하나씩 비교하세요. 장비 종류와 치료 부위에 따라 "
        "적용 코드가 달라질 수 있습니다. 같은 ‘체외충격파’여도 집중형(초점형)과 방사형은 충격파 "
        "발생 방식과 도달 깊이가 다른 장비이므로, 장비 방식·치료 부위·권장 총 횟수를 함께 "
        "확인해 1회 가격과 총액을 나눠 받아 두세요.",
    ),
    "prolo": (
        "증식치료와 프롤로테라피는 같은 시술인가요?",
        "같은 시술을 부르는 다른 이름입니다. 다만 부위별로 코드가 나뉘어 있어 척추부위와 "
        "사지관절부위의 가격을 따로 확인해야 합니다. 이 페이지는 척추부위 1회 기준입니다.",
    ),
    "mri_brain": (
        "뇌 MRI와 MRA를 함께 찍으면 비용이 어떻게 되나요?",
        "MRI와 MRA는 각각 다른 코드로 청구되어 합산됩니다. 조영제를 쓰면 조영제 주입 전·후 "
        "촬영 판독 코드가 적용돼 금액이 더 높아집니다. 이 페이지는 조영제를 쓰지 않는 기본 "
        "MRI 1회 기준입니다.",
    ),
    "mri_spine": (
        "허리 MRI에도 건강보험이 적용되나요?",
        "진료상 필요성이 인정되는 경우에는 건강보험이 적용될 수 있고, 그때 본인부담금은 이 "
        "페이지의 비급여 금액과 다릅니다. 이 사이트는 심평원이 공개한 비급여 신고값만 다룹니다. "
        "급여 적용 여부는 진단과 의사의 판단에 따르므로 병원에 직접 확인하세요.",
    ),
    "mri_neck": (
        "목 MRI와 허리 MRI 가격은 왜 비슷한가요?",
        "기본검사 코드가 부위별로 나뉘어 있지만 신고 가격대는 비슷하게 형성되는 경우가 많습니다. "
        "다만 병원별 장비·판독 방식에 따라 차이가 커서, 같은 지역에서도 견적이 다를 수 있습니다.",
    ),
    "us_abdomen": (
        "건강검진에 포함된 복부 초음파와 같은 검사인가요?",
        "같은 부위를 보더라도 건강검진 항목으로 묶여 있으면 검진 비용에 포함되고, 진료 중 "
        "비급여로 따로 시행하면 이 페이지의 금액처럼 별도 청구됩니다. 검사 범위(간·담낭·담도·"
        "비장·췌장)가 같은지 병원에 확인하세요.",
    ),
    "us_thyroid": (
        "갑상선 초음파에 조직검사 비용이 포함되나요?",
        "포함되지 않습니다. 결절이 보여 세침흡인검사(FNA)를 하면 검사료와 병리비가 별도로 "
        "붙습니다. 초음파 견적을 받을 때 조직검사 가능성과 그 비용을 함께 물어보면 좋습니다.",
    ),
    "us_breast": (
        "유방 초음파 ‘일반’과 ‘정밀’은 무엇이 다른가요?",
        "정밀 초음파는 검사 범위와 시간이 더 넓고 코드도 따로 있습니다. 이 페이지는 일반 "
        "유방·액와부 초음파 기준입니다. 정밀 검사나 자동유방초음파를 받으면 금액이 달라집니다.",
    ),
    "endo_sedation": (
        "수면내시경 총비용은 이 금액인가요?",
        "아닙니다. 이 금액은 진정(수면)내시경 환자관리료 Ⅲ만입니다. 내시경 검사료 자체와 "
        "마취·회복 관리, 조직검사 비용은 따로 붙습니다. 병원에 ‘수면내시경 총액’을 물어 "
        "항목별 내역을 받아 두세요.",
    ),
    "implant": (
        "임플란트 1개 견적에 뼈이식이 포함되나요?",
        "이 페이지의 금액은 수술료와 보철료를 합친 1개 가격이며, 뼈이식·상악동 거상·발치 "
        "비용은 포함되지 않습니다. 이런 추가 시술이 필요하면 총액이 올라가므로 견적서에서 "
        "항목을 하나씩 확인하세요. 만 65세 이상은 부분 무치악 부위에 한해 평생 2개까지 "
        "PFM(비귀금속도재관) 또는 지르코니아 크라운으로 건강보험(본인부담률 30%) 적용을 받을 수 "
        "있고, 완전 무치악·관골 식립·일체형·다른 보철 재료는 시술 전체가 비급여입니다. 급여 "
        "적용 시에도 고정체(픽스처)·지대주는 별도로 산정되고 맞춤형 지대주는 비급여이므로, "
        "견적서에서 급여와 비급여를 나눠 확인하세요.",
    ),
    "crown": (
        "크라운 재료를 바꾸면 가격이 얼마나 달라지나요?",
        "재료별로 코드가 따로 있어 가격 차이가 큽니다. 이 페이지는 지르코니아 1개 기준이며, "
        "금·PFM·올세라믹 등은 별도 금액입니다. 치아 위치와 남은 치아 구조에 따라 필요한 "
        "재료가 달라지므로 진료 후 견적을 받으세요.",
    ),
    "room_1p": (
        "1인실에 입원하면 총액은 어떻게 계산하나요?",
        "이 금액은 건강보험이 적용되는 병실과 1인실의 하루 차액입니다. 총액은 ‘하루 차액 × "
        "입원일수’로 계산하고, 여기에 치료비·식대가 더해집니다. 입원 기간이 길어질수록 "
        "차액 부담이 크게 늘어납니다.",
    ),
    "room_2p": (
        "2인실도 상급병실료를 내야 하나요?",
        "병원이 2인실을 상급병실로 운영하면 차액을 내고, 기준병실로 운영하면 차액이 없거나 "
        "아주 낮습니다. 같은 2인실이라도 병원마다 다르므로 입원 전에 확인하는 것이 좋습니다.",
    ),
    "shingles": (
        "대상포진 백신은 1회 접종으로 끝나나요?",
        "백신 종류에 따라 다릅니다. 싱그릭스는 2회, 스카이조스터·조스타박스는 1회 접종입니다. "
        "이 페이지의 대표값은 3개 백신 중간값의 중앙값이라, 실제 총액은 선택한 백신과 "
        "접종 횟수로 계산해야 합니다. 질병관리청 예방접종도우미 기준으로 조스타박스·스카이조스터는 "
        "50세 이상 성인에게 상완 외측면 피하로 1회, 싱그릭스는 50세 이상 성인(및 18세 이상 "
        "면역저하자)에게 2~6개월 간격으로 2회 삼각근에 근육주사합니다. 안내받은 금액이 1회 "
        "가격인지 2회 총액인지, 제품명이 무엇인지 확인하세요.",
    ),
    "flu": (
        "독감 백신은 무료로 맞을 수 있나요?",
        "국가지원 대상(연령·임신·기저질환 등)이면 무료이거나 본인부담이 줄어듭니다. 대상이 "
        "아니면 이 페이지의 금액처럼 비급여로 접종합니다. 제품(3가·4가·고용량)에 따라 가격이 "
        "다르므로 접종 전에 백신 종류를 확인하세요.",
    ),
    "cert_diagnosis": (
        "진단서와 소견서는 무엇이 다른가요?",
        "진단서는 질병명과 진단 내용을 공식적으로 증명하는 서류, 소견서는 치료 경과와 의견을 "
        "적는 서류입니다. 용도와 서류 종류가 다르면 수수료도 달라집니다. 제출처가 요구하는 "
        "서류 이름을 정확히 확인하고 발급받으세요.",
    ),
    "cert_en": (
        "영문 진단서에 번역·공증 비용이 포함되나요?",
        "포함되지 않습니다. 병원에서 발급하는 영문 진단서 수수료만 이 금액이고, 별도 번역이나 "
        "공증이 필요하면 그 비용이 더해집니다. 해외 제출처의 요구 형식을 미리 확인하면 "
        "재발급을 줄일 수 있습니다.",
    ),
    "chuna": (
        "추나요법은 건강보험이 되나요?",
        "진료 내용과 조건에 따라 건강보험이 적용될 수 있고, 급여로 받으면 실제 부담금은 이 "
        "비급여 금액보다 낮습니다. 이 페이지는 비급여로 받을 때의 신고값입니다. 급여 적용 "
        "여부와 본인부담금은 한의원에 직접 확인하세요.",
    ),
    "lasik": (
        "라식과 라섹 중 어느 쪽이 더 비싼가요?",
        "이 페이지의 통계에서는 라식 전국 중간값이 라섹보다 높습니다. 다만 수술 장비와 검사 "
        "범위, 재수술 보장 여부에 따라 병원별 견적 차이가 크므로, 두 수술을 같은 기준(검사비·"
        "약제비 포함 여부)으로 비교해야 합니다.",
    ),
    "lasek": (
        "라섹이 라식보다 저렴한 이유는 무엇인가요?",
        "수술 방식과 사용 장비가 달라 코드가 분리되어 있고, 이 통계에서는 라섹의 중간값이 "
        "라식보다 낮습니다. 다만 회복 기간과 통증, 재수술 가능성은 다른 문제이므로 가격만으로 "
        "선택하지 말고 안과 상담에서 확인하세요.",
    ),
    "chuna_simple": (
        "단순추나와 복잡추나는 어떻게 다른가요?",
        "시술 부위와 손기술의 복잡도에 따라 나뉘고, 코드와 가격이 다릅니다. 이 페이지는 "
        "단순추나 1회 기준입니다. 치료 계획에 따라 여러 회를 받게 되므로 1회 가격과 총 "
        "횟수를 함께 확인하세요.",
    ),
    "chuna_special": (
        "특수추나는 어떤 경우에 받나요?",
        "관절이 어긋난(탈구) 상태를 바로잡는 시술로, 단순·복잡추나와 구분됩니다. 시술 전 "
        "진찰과 영상검사가 필요할 수 있고 그 비용은 별도입니다. 이 페이지는 탈구 특수추나 "
        "1회 기준입니다.",
    ),
    "pharmacopuncture": (
        "약침은 보통 몇 회 단위로 받나요?",
        "증상과 치료 계획에 따라 다르지만 여러 회를 묶어 받는 경우가 많습니다. 약침 종류와 "
        "사용량에 따라 회당 비용이 달라지므로, 총 횟수와 회당 단가를 나눠서 견적을 받아 "
        "비교하세요.",
    ),
    "prolo_limb": (
        "증식치료 사지관절과 척추부위는 왜 가격이 다른가요?",
        "주입 부위와 난이도에 따라 코드가 나뉘어 있기 때문입니다. 이 페이지는 사지관절부위 "
        "1회 기준이고, 척추부위는 별도 금액입니다. 치료 부위를 정확히 말하고 견적을 받으세요.",
    ),
    "room_3p": (
        "3인실은 상급병실료가 없는 경우도 있나요?",
        "있습니다. 3인실을 기준병실로 운영하는 병원에서는 차액이 없거나 아주 낮습니다. 이 "
        "페이지의 값은 3인실을 상급병실로 운영하는 병원의 신고값이므로, 입원 전에 해당 "
        "병원의 병실 운영 기준을 확인하세요.",
    ),
    "mri_shoulder": (
        "어깨 MRI에 조영제를 쓰면 더 비싼가요?",
        "네, 조영제를 쓰면 조영제 주입 전·후 촬영 판독 코드가 적용되어 금액이 올라갑니다. "
        "이 페이지는 조영제를 쓰지 않는 기본검사 기준입니다. 관절조영 MRI는 또 다른 코드입니다.",
    ),
    "mri_knee": (
        "무릎 MRI와 X-ray는 무엇이 다른가요?",
        "X-ray는 뼈를, MRI는 인대·연골·반월상연골 같은 연부조직을 봅니다. 두 검사는 목적과 "
        "코드가 달라 각각 청구됩니다. 이 페이지는 무릎 MRI 기본검사 1회 기준입니다.",
    ),
    "mra_brain": (
        "MRA만 따로 찍을 수 있나요?",
        "검사 목적에 따라 MRA만 시행하기도 하고 뇌 MRI와 함께 찍기도 합니다. 이 코드는 이 "
        "검사를 위해 함께 실시한 MRA를 포함합니다. 함께 찍으면 MRI 비용이 더해져 총액이 "
        "커집니다.",
    ),
    "us_breast_detail": (
        "정밀초음파 후 조직검사를 하면 비용이 얼마나 더 드나요?",
        "조직검사는 초음파와 다른 코드로 청구되어 별도 비용이 발생합니다. 검사 종류(세침·"
        "맘모톰 등)에 따라 금액이 다르고 병리검사비도 붙습니다. 이 페이지는 정밀초음파 1회 "
        "금액만 보여 줍니다.",
    ),
    "cert_injury": (
        "상해진단서 3주 미만과 3주 이상은 왜 다른가요?",
        "치료 예상 기간에 따라 서류 코드가 나뉘어 수수료가 다릅니다. 이 페이지는 3주 이상 "
        "기준입니다. 진단서 발급 전 진찰·검사 비용과 재발급 수수료는 별도로 붙을 수 있습니다.",
    ),
    "cert_employment": (
        "채용신체검사 비용은 서류 수수료만 내면 되나요?",
        "아닙니다. 보건복지부고시 제2021-34호 별표 연번 24에 따른 채용신체검사서(일반) 상한 "
        "30,000원에는 계측검사, 일반혈액검사, 요검사, 흉부방사선검사 비용이 포함됩니다. "
        "다만 마약류 검사·특이질환 검사 비용 등은 제외되어 따로 붙을 수 있습니다. "
        "회사가 요구하는 검사 항목이 어디에 해당하는지 확인해 총액을 물어보세요.",
    ),
    "hpv": (
        "가다실9 총 접종비는 얼마인가요?",
        "1회 접종 가격에 접종 횟수를 곱해 계산합니다. 접종 완료까지 보통 2~3회가 필요하므로 "
        "이 페이지의 1회 금액만으로는 총액을 알 수 없습니다. 국가지원 대상 여부도 함께 "
        "확인하세요.",
    ),
    "pneumococcal": (
        "13가와 23가 백신 중 무엇을 맞아야 하나요?",
        "백신 선택은 나이와 기저질환, 접종 이력에 따라 달라 의사와 상담해 정할 일입니다. "
        "이 사이트는 가격 비교만 다루며 어떤 백신을 권하지 않습니다. 이 페이지의 대표값은 "
        "공개된 4개 제품 중간값의 중앙값입니다.",
    ),
    "hair_transplant": (
        "모발이식 견적은 이식 모수로 정해지나요?",
        "모수 구간별로 코드가 나뉘어 있어 이식량이 늘면 가격이 올라갑니다. 이 페이지는 "
        "500모 이상 1,000모 미만 기준입니다. 견적은 모수와 수술 방법, 검사·약제비를 적어 받고, "
        "총액은 총비용 계산기의 견적 합산기에서 항목별로 더해 확인하세요.",
    ),
    "resin_filling": (
        "레진 충전과 크라운 중 어느 쪽이 비싼가요?",
        "치아 손상 범위가 크면 크라운을 씁니다. 이 사이트의 전국 중간값 기준으로 크라운 "
        "(지르코니아)가 레진 충전 (충치 1면)보다 높습니다. 다만 충치 범위와 신경치료 여부에 따라 "
        "필요한 치료가 달라지므로 진료 후 견적을 비교하세요.",
    ),
    "dreamlens": (
        "드림렌즈 비용에 검사비가 포함되나요?",
        "이 페이지의 금액은 제품(렌즈)별로 공개된 값이며, 처방 전 검사비와 정기 검진비가 포함됐는지는 "
        "병원마다 다릅니다. 착용 단위(한쪽·양안)도 확인해야 총액을 알 수 있습니다.",
    ),
    "hep_a": (
        "A형간염 백신은 몇 회 맞아야 하나요?",
        "접종 완료까지 보통 2회가 필요하고, 이 페이지의 금액은 1회 기준입니다. 나이와 제품에 따라 "
        "성인용·소아용 코드가 달라 가격이 다르므로, 접종 일정과 함께 총액을 물어보세요.",
    ),
    "chickenpox": (
        "수두 백신은 무료로 맞을 수 있나요?",
        "국가지원 대상이면 무료로 접종할 수 있고, 대상이 아니면 이 페이지의 금액처럼 비급여로 "
        "접종합니다. 대상 여부는 보건소나 접종 기관에 확인하세요.",
    ),
    "inlay": (
        "인레이와 크라운은 어떻게 다른가요?",
        "인레이는 충치 부위만 본떠 채워 넣고, 크라운은 치아 전체를 덮습니다. 손상 범위가 "
        "크면 크라운이 필요합니다. 재료별 가격 차이가 크므로 이 페이지의 재료별 표와 크라운 "
        "페이지를 함께 보세요.",
    ),
    "cataract_iol": (
        "다초점 인공수정체를 쓰면 백내장 수술비 전체가 비급여인가요?",
        "아닙니다. 백내장 수술 행위는 건강보험(질병군 포괄수가 등)으로 청구되고, 이 페이지의 "
        "금액은 비급여 치료재료인 조절성 인공수정체 1개의 신고 가격입니다. 일반 단초점 "
        "인공수정체와는 부담 구조가 다르며, 수술 전 계측·정밀검사, 마취, 수술 후 관리·약제비가 "
        "이 금액에 포함되는지는 병원마다 다릅니다. 견적서에서 급여와 비급여를 나눠 확인하세요.",
    ),
}

# ── 카테고리별 관련 가이드 ────────────────────────────────────────────────
GUIDES = {
    "재활·물리치료": ["physical-therapy-cost", "insurance-claim"],
    "영상검사": ["mri-cost-guide", "ultrasound-guide"],
    "내시경·검사": ["endoscopy-sedation-guide", "checkup-nonpay"],
    "치과": ["dental-implant-cost", "nonpay-basics"],
    "입원·병실": ["hospital-room-cost", "hospital-type-price"],
    "예방접종": ["vaccine-cost", "nonpay-basics"],
    "제증명": ["medical-certificate-cost", "insurance-claim"],
    "한방": ["nonpay-basics", "insurance-claim"],
    "안과": ["nonpay-basics", "checkup-nonpay"],
    "수술·시술": ["nonpay-basics", "insurance-claim"],
}


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def won(value) -> str:
    if value in (None, "", 0) and value != 0:
        return "–"
    return f"{int(value):,}원"


def twon(value) -> str:
    """표 셀용 금액 — 원 단위 숫자는 그대로 두고 '원'만 span.won 으로 감싼다.
    모바일 CSS 에서 span.won 을 숨기고 표 오른쪽 위 '(단위: 원)' 로 단위를 밝혀
    좁은 화면에서 금액 열 사이가 촘촘해지지 않게 한다. 데스크톱 HTML 원본·접근성·
    크로스체크 문자열은 그대로 보존된다."""
    if value in (None, ""):
        return "–"
    return f'{int(value):,}<span class="won">원</span>'


def man(value) -> str:
    """금액을 만원 단위로 줄여 쓴다(제목·스니펫용). 490000 → '49만원', 35000 → '3만 5천원'."""
    if value in (None, ""):
        return "–"
    n = int(round(float(value)))
    if n == 0:
        return "0원"
    if n % 10000 == 0:
        return f"{n // 10000}만원"
    if n < 10000:
        return f"{n // 1000}천원" if n % 1000 == 0 else f"{n:,}원"
    man_, rest = divmod(n, 10000)
    if rest % 1000 == 0:
        return f"{man_}만 {rest // 1000}천원"
    return f"{man_}만 {rest:,}원"


def man_won(value) -> str:
    """본문 표기와 같은 단위 띄어쓰기(49만 원, 3만 5천 원)로 줄여 쓴다 — 제목·스니펫·계산기 칩 전용."""
    return man(value).replace("만원", "만 원").replace("천원", "천 원")


# ── 편집 문안(첫 화면 문단·다음 행동) 2026-12-18 ──────────────────────
# 편집 원본은 data/editorial.json 하나다. 수치는 실제 data/nonpay.json 에서만 채운다
# (키트의 sample_stats.json 같은 시험자료는 읽지 않는다).
EDITORIAL_PATH = ROOT / "data" / "editorial.json"
EDITORIAL = json.loads(EDITORIAL_PATH.read_text(encoding="utf-8"))
PILOT = ("mri-lumbar", "endoscopy-sedation", "dental-implant", "hospital-room-2p", "dose-therapy")
NP_DENTAL = {"dental-implant", "dental-crown", "resin-filling", "dental-inlay"}
NP_IMAGING = set("mri-brain mri-lumbar mri-neck ultrasound-abdomen ultrasound-thyroid "
                 "ultrasound-breast mri-shoulder mri-knee mra-brain ultrasound-breast-detail".split())
NP_REGIONS = "서울 부산 대구 인천 대전 울산 세종 경기 강원 충북 충남 전북 전남광주 경북 경남 제주".split()
NP_CL_TYPES = ("병원", "종합병원", "상급종합")   # a=병원 H, b=종합병원 G, c=상급종합
NP_PRICE_URL = HIRA_URL
NP_VERIFY_URL = "https://www.hira.or.kr/rb/npay/index.do?pgmid=HIRAA070003000001"
NP_GUIDE = {"notice": "nonpay-basics.html", "claim": "insurance-claim.html"}
NP_ANCHOR = {"notice": "s5", "claim": "step2"}


def _np_amount(n) -> bool:
    return type(n) is int and n > 0


def _np_won(n) -> str:
    if not _np_amount(n):
        raise ValueError("양의 정수 금액 필요")
    return f"{n:,}원"


def josa_은는(word: str) -> str:
    """마지막 한글 글자의 받침으로 은/는을 고른다(괄호·영문·숫자 뒤는 건너뛴다)."""
    for ch in reversed(str(word)):
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            return "은" if (code - 0xAC00) % 28 else "는"
    return "는"


def josa_을를(word: str) -> str:
    """마지막 한글 글자의 받침으로 을/를을 고른다(재료→를·백신→을·제품→을·렌즈→를)."""
    for ch in reversed(str(word)):
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            return "을" if (code - 0xAC00) % 28 else "를"
    return "를"


def np_actions(slug: str, group: str) -> str:
    """Q 질문 · P 심평원 가격 조회 · G 급여 여부 확인 · I 실손 서류(유형별 예외표)."""
    if group == "a":
        return "QPG" if slug in NP_DENTAL else "QPGI"
    if group == "f":
        return "QPI" if slug == "hospital-room-1p" else "QPGI"
    return {"b": "QGI", "c": "QP", "d": "QP", "e": "QP"}[group]


def np_stats(item: dict, ed: dict) -> dict:
    """실제 data/nonpay.json 항목을 문장 생성용 정규화 형식으로 옮긴다."""
    s = item.get("stats") or {}
    variant = s.get("basis") == "variant_median"
    return {
        "as_of": item.get("standard_date") or "",
        "unit": item.get("unit") or "",
        "codes": len(item.get("codes") or []),
        "national": {
            "median": s.get("median"),
            "mean": None if variant else s.get("avg"),
            "min": s.get("min"),
            "max": s.get("max"),
        },
        "types": {r["cl"]: r.get("median") for r in (item.get("by_cl") or [])
                  if r.get("cl") in NP_CL_TYPES},
        "regions": {r["sido"]: r.get("median") for r in (item.get("by_sido") or []) if r.get("sido")},
        "same_basis": ed.get("same_basis") is True,
    }


def np_validate(slug: str, e: dict, s: dict) -> None:
    if not re.fullmatch(r"[a-z0-9-]+", slug) or e.get("group") not in tuple("abcdef"):
        raise ValueError(f"항목 키/유형 오류: {slug}")
    for key in ("why", "question", "label", "unit"):
        if not str(e.get(key) or "").strip():
            raise ValueError(f"{slug} 빈 필드 {key}")
    if not _np_amount(s["codes"]) or s["codes"] != e["codes"] or s["unit"] != e["unit"]:
        raise ValueError(f"{slug} 코드 수/단위가 편집 문안과 다릅니다 — 문안 재확인 필요")
    datetime.strptime(s["as_of"], "%Y-%m-%d")
    n = s["national"]
    if not _np_amount(n.get("median")) and e["group"] != "b":
        raise ValueError(f"{slug} 전국 중간값 누락")
    if e["group"] == "b":
        return
    if set(s["regions"]) - set(NP_REGIONS) or set(s["types"]) - set(NP_CL_TYPES):
        raise ValueError(f"{slug} 지역명/종별명 매핑 확인")
    for v in [n.get("mean"), n.get("min"), n.get("max"), *s["regions"].values(), *s["types"].values()]:
        if v is not None and (type(v) is not int or v < 0):
            raise ValueError(f"{slug} 금액 형식 오류")
    if ((_np_amount(n.get("min")) and n["min"] > n["median"])
            or (_np_amount(n.get("max")) and n["max"] < n["median"])):
        raise ValueError(f"{slug} 전국 중간값 범위 오류")


def np_example(slug: str, e: dict, s: dict):
    """조건을 모두 통과할 때만 가상 견적 예시 금액을 만든다(통합 평균·무작위 값 없음)."""
    if (e["group"] != "a" or slug not in NP_IMAGING or s["codes"] != 1
            or s["unit"] != "1회" or s.get("same_basis") is not True):
        return None
    if not all(_np_amount(s["regions"].get(k)) for k in NP_REGIONS):
        return None
    n = s["national"]
    a, b, c = [s["types"].get(t) for t in NP_CL_TYPES]
    lo, hi, m = n.get("min"), n.get("max"), n.get("median")
    if not all(map(_np_amount, (a, b, c, lo, hi, m))) or not lo <= min(a, b, c, m) <= max(a, b, c, m) <= hi:
        return None
    step = 50000 if m >= 300000 else (10000 if m >= 100000 else 5000)
    x = ((a + b + step) // (2 * step)) * step
    if min(a, b) < x < max(a, b) and lo < x < hi and x not in (m, c):
        return x
    return None


def np_region_sentence(s: dict, label: str = "중간값") -> str:
    """지역명을 주어로 쓰지 않는 범위 문장(조사 오류가 구조적으로 생기지 않는다).
    복수 코드 항목은 label="대표값"으로 부른다."""
    v = [s["regions"][k] for k in NP_REGIONS if _np_amount(s["regions"].get(k))]
    if len(v) < 2:
        return ""
    if min(v) == max(v):
        return f"공개된 {len(v)}개 시·도의 {label}은 모두 {_np_won(v[0])}입니다."
    return f"공개된 {len(v)}개 시·도의 {label} 범위는 {_np_won(min(v))}~{_np_won(max(v))}입니다."


def _np_compare(x: int, y: int, end: str) -> str:
    d = x - y
    return f"{_np_won(abs(d))} " + (("높" if d > 0 else "낮") + end)


def np_compose(slug: str, e: dict, s: dict) -> dict:
    """A형(단일 코드) · B형(다중 코드 중앙값) · C형(관리급여) 첫 화면 문단."""
    np_validate(slug, e, s)
    g = e["group"]
    m = s["national"].get("median")
    lead = f"{s['as_of']} 기준, 병원급 이상 의료기관의 {e['label']} 신고 자료"
    if g == "b":
        intro = "도수치료는 2026년 7월 1일부터 관리급여로 전환됐습니다."
    elif s["codes"] > 1:
        intro = f"{lead}에서 코드별 전국 중간값 {s['codes']}개의 중앙값은 {_np_won(m)}입니다."
    else:
        intro = f"{lead}에서 {s['unit']} 기준 전국 중간값은 {_np_won(m)}입니다."
    if g == "b":
        # 관리급여 전환 항목(도수치료)의 첫 문단 — 편집 원본(data/editorial.json)은 원자료 보호 대상이라
        # 건드리지 않고, 전환 이후 공개·갱신 중인 비급여 신고 통계이고 급여 본인부담과 직접 비교하는 값이
        # 아님을 생성기에서 붙인다(2027-01-03 P0-1 문구 수정).
        intro += (" 진료 날짜와 영수증의 급여 구분을 먼저 확인하세요. 이 페이지의 비급여 신고 통계는 "
                  "관리급여 전환 이후에도 심평원 비급여진료비정보에 공개·갱신 중인 자료로, "
                  "급여 본인부담금(43,850원 × 95% ≈ 41,650원)과 직접 비교하는 값이 아닙니다.")
    else:
        intro += " " + e["why"]
    x = np_example(slug, e, s)
    if x:
        a, b = [s["types"][k] for k in NP_CL_TYPES[:2]]
        intro += (f" 같은 항목·단위·포함 범위를 가정한 계산 예시입니다. 가상 금액 {_np_won(x)}은"
                  f" 종별 병원 중간값({_np_won(a)})보다 {_np_compare(x, a, '고')},"
                  f" 종별 종합병원 중간값({_np_won(b)})보다 {_np_compare(x, b, '습니다')}.")
    return {
        "slug": slug, "group": g, "lead": intro, "question": e["question"], "example": x,
        "actions": np_actions(slug, g),
        "faq_range": np_region_sentence(s) if g != "b" and s["codes"] == 1 else "",
    }


def np_link(route: str, href: str, label: str, external: bool = False) -> str:
    attrs = ' target="_blank" rel="noopener noreferrer"' if external else ""
    shown = label + " (새 창)" if external else label
    return f'<a data-np-route="{route}" href="{esc(href)}"{attrs}>{esc(shown)}</a>'


def np_next_markup(row: dict, p3: bool = False, hira_id: bool = False) -> str:
    """견적 비교 위젯 아래 '다음 행동' 2패널(진료 전 첫 패널 펼침 · 결제 후 접힘).

    hira_id=True 면 가격 조회 링크에 id="ic-hira" 를 붙여 outbound_hira(GA4) 가 바인딩되게 한다.
    P3 시범 페이지(p3=True)는 #check 안 인라인 안내 링크(NP_SCOPE_INLINE)가 id 를 가지므로 False.
    """
    slug = row["slug"]
    flags = row["actions"]

    def guide_link(route: str, label: str) -> str:
        return np_link(route, f"../guides/{NP_GUIDE[route]}#{NP_ANCHOR[route]}", label)

    def ext_link(route: str, href: str, label: str, el_id: str = "") -> str:
        a = np_link(route, href, label, True)
        if el_id:
            a = a.replace("<a ", f'<a id="{el_id}" ', 1)
        return a

    pre = [f'<section class="{"np-next p3-next" if p3 else "wrap np-next"}" aria-label="비용 확인 방법">',
           '<details data-np-panel="before" open><summary>비용을 문의할 때</summary>',
           f'<p>{esc(row["question"])}</p>']
    if "P" in flags:
        pre.append(guide_link("notice", "고지에서 확인할 네 가지"))
    pre.append("</details>")
    if "P" in flags:
        pre.append('<p>이 통계에는 의원급이 빠져 있습니다. 공개 대상 병·의원은 심평원에서 조회할 수 있습니다.</p>')
        pre.append(ext_link("price", NP_PRICE_URL, "병·의원 공개 가격 조회", "ic-hira" if hira_id else ""))
    if "G" in flags or "I" in flags:
        pre.append('<details data-np-panel="paid"><summary>이미 결제했다면</summary>')
        pre.append('<p>최종 영수증과 세부내역서에서 항목명과 부담 구분을 확인하세요.</p>')
        if slug == "endoscopy-sedation":
            pre.append('<p>검진 목적의 검사비와 질병 진료비를 구분하세요. 아래 안내는 질병 진료분에 한합니다.</p>')
        if slug == "dose-therapy":
            pre.append('<p>관리급여 본인일부부담금은 심평원 진료비 확인 대상에 포함되지 않습니다.</p>')
        if slug in ("hospital-room-2p", "hospital-room-3p"):
            pre.append('<p>2·3인실은 일부 의료기관에서 건강보험이 적용됩니다. '
                       '영수증에서 급여 본인부담금과 비급여 차액을 구분해 확인하세요.</p>')
        if slug in NP_DENTAL:
            pre.append('<p>일반 보철 가격 차이를 심사하는 절차가 아닙니다. '
                       '급여 대상인 진료가 섞였는지 의문이 있을 때만 확인하세요.</p>')
        if "G" in flags:
            pre.append('<p>비급여·전액본인부담으로 낸 진료비가 건강보험 대상인지 의문이 있을 때만 확인하세요. '
                       '가격 차이로 환불 여부를 판단할 수 없습니다.</p>')
            pre.append(ext_link("verify", NP_VERIFY_URL, "심평원 진료비 확인 대상·제외 사유 보기"))
        if "I" in flags:
            pre.append('<p>실손 가입자는 약관과 보험사 요구 서류를 확인하세요. '
                       '보장 여부는 계약과 진료 내용에 따라 달라집니다.</p>')
            pre.append(guide_link("claim", "실손 청구 서류 확인"))
        pre.append("</details>")
    pre.append('<p class="ic-disclaimer np-disclaimer">이 비교는 심평원에 신고된 <strong>병원급 이상</strong> '
               '통계와의 비교이며, 실제 청구액이나 가격의 적정성을 판단하지 않습니다.</p>')
    pre.append("</section>")
    return "\n".join(pre)


NP_NEXT_SCRIPT = """<script>
(function () {
  if (window.__npNextBound) return;
  window.__npNextBound = true;
  function send(name, key, value) {
    if (typeof window.gtag === "function") window.gtag("event", name, { [key]: value });
  }
  function opened(el) {
    if (el.dataset.npCounted) return;
    el.dataset.npCounted = "1";
    var panel = el.dataset.npPanel;
    if (panel === "before" || panel === "paid") send("np_step_open", "np_panel", panel);
  }
  document.addEventListener("toggle", function (event) {
    var el = event.target;
    if (!el || !el.matches || !el.matches(".np-next details[data-np-panel]") || !el.open) return;
    opened(el);
  }, true);
  document.addEventListener("click", function (event) {
    var el = event.target && event.target.closest ? event.target.closest(".np-next a[data-np-route]") : null;
    var route = el && el.dataset ? el.dataset.npRoute : "";
    if (route === "notice" || route === "price" || route === "verify" || route === "claim") {
      send("np_step_click", "np_route", route);
    }
  });
  /* A8(P3-01): 처음부터 열려 있는 before 패널은 페이지 로드만으로 보내지 않는다.
     사용자가 실제로 패널을 여는 toggle 동작이 있을 때만 np_step_open 이 발화한다. */
})();
</script>"""


def np_check_guide_anchors() -> None:
    for route, name in NP_GUIDE.items():
        anchor = NP_ANCHOR[route]
        path = SITE / "guides" / name
        if not path.exists():
            raise SystemExit(f"가이드 파일이 없습니다: {path}")
        text = path.read_text(encoding="utf-8")
        if len(re.findall(r"\sid\s*=\s*[\"']" + re.escape(anchor) + r"[\"']", text)) != 1:
            raise SystemExit(f"가이드 앵커가 없거나 중복됨: {name}#{anchor}")


# ── P1 제목 (검색 스니펫 30자 이내 · 핵심 금액은 데이터에서 계산) ──────────
# 모바일 검색 결과는 30자 안팎에서 잘리므로 브랜드 접미사 없이 '항목 + 2026 + 중간값'으로 쓴다.
# 금액 자리 {m}은 item_title() 이 데이터의 중간값으로 채운다(손으로 적은 값 없음).
ITEM_TITLE = {
    "dose": "도수치료 1회 2026 — 중간값 {m}",
    "shockwave": "체외충격파 1회 2026 — 중간값 {m}",
    "prolo": "증식치료 척추 2026 — 중간값 {m}",
    "prolo_limb": "증식치료 사지관절 2026 — 중간값 {m}",
    "mri_brain": "뇌 MRI 비용 2026 — 중간값 {m}",
    "mri_spine": "허리 MRI 비용 2026 — 중간값 {m}",
    "mri_neck": "목 MRI 비용 2026 — 중간값 {m}",
    "mri_shoulder": "어깨 MRI 비용 2026 — 중간값 {m}",
    "mri_knee": "무릎 MRI 비용 2026 — 중간값 {m}",
    "mra_brain": "뇌 MRA 비용 2026 — 중간값 {m}",
    "us_abdomen": "복부 초음파 비용 2026 — 중간값 {m}",
    "us_thyroid": "갑상선 초음파 비용 2026 — 중간값 {m}",
    "us_breast": "유방 초음파 비용 2026 — 중간값 {m}",
    "us_breast_detail": "유방 정밀초음파 2026 — 중간값 {m}",
    "endo_sedation": "수면내시경 진정료 2026 — 중간값 {m}",
    "implant": "임플란트 2026 — 재료별 중간값의 대표값 {m}",
    "crown": "지르코니아 크라운 2026 — 중간값 {m}",
    "room_1p": "1인실 병실료 2026 — 1일 중간값 {m}",
    "room_2p": "2인실 병실료 2026 — 1일 중간값 {m}",
    "room_3p": "3인실 병실료 2026 — 1일 중간값 {m}",
    "shingles": "대상포진 백신 2026 — 백신별 대표값 {m}",
    "flu": "독감 백신 2026 — 백신별 대표값 {m}",
    "hpv": "HPV 백신 가격 2026 — 가다실9 1회 {m}",
    "pneumococcal": "폐렴구균 백신 2026 — 백신별 대표값 {m}",
    "hep_a": "A형간염 백신 2026 — 백신별 대표값 {m}",
    "chickenpox": "수두 백신 2026 — 백신별 대표값 {m}",
    "cert_diagnosis": "진단서 수수료 2026 — 중간값 {m}",
    "cert_en": "영문 진단서 2026 — 중간값 {m}",
    "cert_injury": "상해진단서 2026 — 중간값 {m}",
    "cert_employment": "채용신체검사서 2026 — 중간값 {m}",
    "chuna": "복잡추나 2026 — 1회 중간값 {m}",
    "chuna_simple": "단순추나 2026 — 1회 중간값 {m}",
    "chuna_special": "특수추나 2026 — 1회 중간값 {m}",
    "pharmacopuncture": "약침 비용 2026 — 1회 중간값 {m}",
    "lasik": "라식 비용 2026 — 중간값 {m}",
    "lasek": "라섹 비용 2026 — 중간값 {m}",
    "dreamlens": "드림렌즈 가격 2026 — 1개 50만 원, 양쪽 100만 원(2배)·병원별 비교",
    "hair_transplant": "모발이식 비용 2026 — 중간값 {m}",
    "resin_filling": "레진 충전 2026 — 1면 중간값 {m}",
    "inlay": "인레이 비용 2026 — 재료별 중간값의 대표값 {m}",
    "cataract_iol": "백내장 다초점 인공수정체 2026 — 렌즈별 대표값 {m}",
}

# 총비용 계산기로 이어지는 항목 (보유 데이터가 계산에 그대로 쓰이는 항목만)
CALC_LINK = {
    "mri_brain": ("#mri", "MRI 총비용 계산기", "부위·MRA·조영제"),
    "mri_spine": ("#mri", "MRI 총비용 계산기", "부위·MRA·조영제"),
    "mri_neck": ("#mri", "MRI 총비용 계산기", "부위·MRA·조영제"),
    "mri_shoulder": ("#mri", "MRI 총비용 계산기", "부위·MRA·조영제"),
    "mri_knee": ("#mri", "MRI 총비용 계산기", "부위·MRA·조영제"),
    "mra_brain": ("#mri", "MRI 총비용 계산기", "부위·MRA·조영제"),
    "implant": ("#implant", "임플란트 총비용 계산기", "개수·재료별"),
    "hair_transplant": ("#hair", "모발이식 견적 총액 계산기", "수술료+검사비+약제비"),
}


# 검색 스니펫용 설명을 직접 쓰는 항목. 금액 자리는 빌드할 때 데이터에서 채운다
# (손으로 적은 값이 없어 데이터가 갱신되면 설명도 함께 바뀐다).
ITEM_DESC_TMPL = {
    "hair_transplant": (
        "모발이식 500~1,000모 수술료는 2026년 심평원 공개 기준 전국 중간값 {median}입니다. "
        "상급종합병원 {hi}, 병원 {lo}으로 종별 차이가 크고 검사·약제비는 별도입니다. "
        "안내받은 견적을 항목별로 더해 보는 총비용 계산기도 있습니다."
    ),
    "cataract_iol": (
        "백내장 수술에 쓰는 비급여 조절성 인공수정체 (다초점·난시교정 등) 1개의 전국 대표값(렌즈별 중간값 "
        "{nv}개의 중앙값)은 {median}입니다. 심평원 비급여 분류 코드별 중간값을 모은 값이고, 수술료·검사비는 "
        "별도입니다. 상급종합 {hi}, 병원 {lo}이며 렌즈별·병원별 신고 가격을 함께 정리했습니다."
    ),
}

# 계산기로 이어질 때 설명문에 쓸 문장 (계산기가 실제로 하는 일만 적는다).
CALC_DESC = {
    "#mri": "총비용 계산기에서 부위와 지역 중간값에 MRA를 더하고, 조영제·판독료 견적까지 넣어 볼 수 있습니다.",
    "#implant": "총비용 계산기에서 보철 재료와 개수를 곱하고, 뼈이식·발치 견적을 더해 볼 수 있습니다.",
    "#hair": "총비용 계산기에서 안내받은 수술료·검사비·약제비·기타를 더해 견적 총액을 계산할 수 있습니다.",
}

# ── P4(2026-12-21): 검색 스니펫·공유 카드·구조화 데이터 설명 문안 ─────────
# P4 감사에서 고른 우선 7개 항목(드림렌즈·2인실·무릎 MRI·1인실·HPV·독감·임플란트)만
# <meta name="description"> · og:description · JSON-LD WebPage.description 을 새 문안으로
# 바꾼다(세 곳 모두 같은 문구). 승인 범위 밖 페이지는 item_desc() 결과가 1글자도 바뀌지 않는다.
# 금액 자리(중간값·종별·시·도·신고 범위·코드 수)는 빌드할 때 데이터에서 채운다.
ITEM_META_DESC_TMPL = {
    # P3-B(2027-01-03): 드림렌즈 — 검색어 '드림렌즈 가격'·'한쪽 가격'에 맞춰 대표값·제품 범위·신고 범위를 앞에 둔다.
    "dreamlens": (
        "드림렌즈 가격은 2026년 심평원 통계 기준 1개 대표값 {median_man}입니다. 제품별 중간값은 {v_lo_man}~{v_hi_man}, "
        "전국 신고 최저 {min_man}~최고 {max_man}입니다. 상급종합 {hi_cl}·병원 {lo_cl}, 검사비·양안·관리 주기·실손보험 확인법을 정리했습니다."
    ),
    # P3-C(2027-01-03): meta description 160자 초과 8쪽을 155자 안팎으로 축약(핵심 금액·범위는 유지).
    "cataract_iol": (
        "백내장 수술용 비급여 조절성 인공수정체 1개의 전국 대표값(렌즈별 중간값 {nv}개의 중앙값)은 {median}입니다. "
        "상급종합 {hi_cl}·병원 {lo_cl}이고 수술료·검사비는 별도입니다. 렌즈별·병원별 신고 가격을 함께 정리했습니다."
    ),
    "shingles": (
        "대상포진 예방접종 1회 전국 대표값(백신별 중간값 {nv}개의 중앙값)은 {median}입니다. "
        "전국 신고 범위는 {min}~{max}, 시·도별 대표값은 {sido_lo}~{sido_hi}입니다. 백신 제품별 가격과 접종 횟수가 다릅니다."
    ),
    "pneumococcal": (
        "폐렴구균 예방접종 1회 전국 대표값(백신별 중간값 {nv}개의 중앙값)은 {median}입니다. "
        "전국 신고 범위는 {min}~{max}, 시·도별 대표값은 {sido_lo}~{sido_hi}입니다. 13가·23가 등 제품별 가격 차이를 정리했습니다."
    ),
    "hep_a": (
        "A형간염 예방접종 1회 전국 대표값(백신별 중간값 {nv}개의 중앙값)은 {median}입니다. "
        "전국 신고 범위는 {min}~{max}, 시·도별 대표값은 {sido_lo}~{sido_hi}입니다. 접종 횟수와 추가 확인사항을 정리했습니다."
    ),
    "inlay": (
        "인레이 (재료별) 전국 대표값(재료별 중간값 {nv}개의 중앙값)은 {median}입니다. "
        "전국 신고 범위는 {min}~{max}, 시·도별 대표값은 {sido_lo}~{sido_hi}입니다. 재료별 가격과 크라운과의 차이를 정리했습니다."
    ),
    "chickenpox": (
        "수두 예방접종 1회 전국 대표값(백신별 중간값 {nv}개의 중앙값)은 {median}입니다. "
        "전국 신고 범위는 {min}~{max}, 시·도별 대표값은 {sido_lo}~{sido_hi}입니다. 백신 제품별 가격과 국가지원 여부 확인법을 정리했습니다."
    ),
    "mri_shoulder": (
        "어깨 MRI 1회 전국 중간값은 2026년 심평원 통계 기준 {median}이고, 상급종합 {hi_cl}·종합병원 {mid_cl}·병원 {lo_cl}입니다. "
        "시·도는 {sido_lo}~{sido_hi}이며 조영제·판독료는 총비용 계산기에서 더해 보세요."
    ),
    "mri_spine": (
        "허리 MRI 1회 전국 중간값은 2026년 심평원 통계 기준 {median}이고, 상급종합 {hi_cl}·종합병원 {mid_cl}·병원 {lo_cl}입니다. "
        "시·도는 {sido_lo}~{sido_hi}이며 조영제·판독료는 총비용 계산기에서 더해 보세요."
    ),
    "room_2p": (
        "상급병실료 차액 2인실 1일 전국 중간값은 2026년 심평원 통계 기준 {median}입니다. "
        "시·도는 {sido_lo}~{sido_hi}, 전국 신고 범위는 {min}~{max}입니다. "
        "2·3인실 건강보험 적용과 급여·비급여 구분 확인법을 정리했습니다."
    ),
    "mri_knee": (
        "무릎 MRI 1회 전국 중간값은 2026년 심평원 통계 기준 {median}입니다. "
        "시·도는 {sido_lo}~{sido_hi}, 종별은 상급종합 {hi_cl}·종합병원 {mid_cl}·병원 {lo_cl}입니다. "
        "MRA·조영제·판독료는 총비용 계산기에서 더해 보세요."
    ),
    "room_1p": (
        "상급병실료 차액 1인실 1일 전국 중간값은 2026년 심평원 통계 기준 {median}입니다. "
        "시·도는 {sido_lo}~{sido_hi}, 종별은 상급종합 {hi_cl}·종합병원 {mid_cl}·병원 {lo_cl}입니다. "
        "하루 차액이 입원일수만큼 쌓이는 구조입니다."
    ),
    "hpv": (
        "가다실9 기준 HPV 백신 1회 전국 중간값은 2026년 심평원 통계 기준 {median}입니다. "
        "시·도는 {sido_lo}~{sido_hi}, 전국 신고 범위는 {min}~{max}입니다. "
        "여러 회를 묶은 금액과 구분해 1회 가격을 확인하세요."
    ),
    "flu": (
        "독감(인플루엔자) 예방접종 1회 전국 대표값(백신별 중간값 {nv}개의 중앙값)은 2026년 심평원 통계 기준 {median}입니다. "
        "시·도는 {sido_lo}~{sido_hi}, 전국 신고 범위는 {min}~{max}입니다. "
        "가격과 지원 대상 여부를 정리했습니다."
    ),
    "implant": (
        "임플란트 1치아 전국 대표값(재료별 중간값 {nv}개의 중앙값)은 2026년 심평원 통계 기준 {median}입니다. "
        "시·도는 {sido_lo}~{sido_hi}, "
        "상급종합 {hi_cl}·병원 {lo_cl}입니다. 뼈이식·발치 견적은 계산기에서 더합니다."
    ),
}

# ── P3 시범: 항목별 상세 페이지 흐름 정비 (2026-12-21) ────────────────────
# 승인된 3개 항목에만 적용한다. 나머지 38개 항목 페이지는 이 블록의 영향을 받지 않는다.
#   사용자 흐름 5단계: ① 전국·지역별 가격 확인 → ② 병원별 신고 가격 확인 →
#   ③ 동일 조건 견적 비교 → ④ 예상 총비용 계산 → ⑤ 병원 상담 전 확인사항
# 문안은 data/editorial.json · data/nonpay.json · 심평원 공개 자료(가이드)에서 확인된 사실만 쓴다.
# 금액 자리(중간값 등)는 빌드할 때 데이터에서 채운다 — 페이지에 손으로 적은 금액 없음.
P3_PILOT_SLUGS = ("mri-lumbar", "dental-implant", "cataract-multifocal")
P3_PILOT: dict[str, dict] = {
    "mri-lumbar": {
        "step1_sub": "허리 MRI(MRI 허리·요천추)는 요천추 일반 촬영 1회 기준입니다. 같은 검사라도 지역과 병원 종별에 따라 "
                     "신고 가격이 다르므로, 먼저 전국·시·도·종별 중간값을 확인하세요.",
        "step3_sub": "병원에서 안내받은 금액을 넣으면 이 페이지의 전국·선택 지역 중간값과 비교해 어디쯤인지 보여 드립니다. "
                     "다만 이 통계는 조영제를 쓰지 않는 기본 검사 값이라, 조영제를 쓰는 견적은 조건이 다릅니다.",
        "calc_sub": "공개된 통계로 예상 총비용을 계산하고, 연말정산 의료비 세액공제까지 이어서 확인해 보세요. "
                    "계산 결과는 참고값이며 실제 진료비는 병원 고지가 우선합니다.",
        "calc_cards": [
            ("calc", "../tools/total-cost-calculator.html#mri", "MRI 총비용 계산기",
             "촬영 부위와 지역 중간값에 뇌혈관 MRA 동시 촬영, 조영제·판독료 견적을 더해 예상 총비용을 계산합니다.", True),
            ("calc", "../tools/medical-expense-credit.html", "연말정산 의료비 세액공제 계산기",
             "비급여로 낸 MRI 진료비도 본인이 부담한 금액이면 의료비 세액공제 대상에 들어갑니다. "
             "총급여 3% 문턱과 700만 원 한도를 반영해 계산합니다.", False),
            ("guide", "../guides/mri-cost-guide.html", "MRI 비용, 무엇이 가격을 가르나",
             "부위·조영제·병원 규모에 따라 MRI 가격이 어떻게 달라지는지 정리한 가이드입니다.", False),
            ("guide", "../guides/insurance-claim.html", "비급여 진료비, 실손보험으로 돌려받는 방법",
             "병원에서 챙길 서류와 청구 경로, 청구 기한을 정리한 가이드입니다.", False),
            ("guide", "../guides/hospital-type-price.html", "비급여 진료비, 병원 종별·지역별로 왜 다를까",
             "상급종합·종합병원·병원과 지역에 따라 가격이 벌어지는 구조를 설명합니다.", False),
        ],
        "calc_points": [
            "<strong>조영제를 쓰는 검사는 별도 코드입니다.</strong> 이 페이지 통계는 조영제를 쓰지 않는 기본 검사 값이라 "
            "조영제 주입 전·후 촬영 견적은 이 값보다 높습니다. 계산기의 ‘추가 항목’에 병원 견적 금액을 직접 넣어 더해 보세요.",
            "<strong>판독료·재료비는 공개 데이터에 없습니다.</strong> 촬영만인지 영상의학과 전문의 판독까지 포함인지 견적서에서 "
            "확인하고, 포함되지 않았다면 계산기의 ‘추가 항목’에 넣으세요.",
            "<strong>실손보험금을 받으면 세액공제에서 빼야 합니다.</strong> 의료비 세액공제 계산기의 ‘보전받은 금액’에 "
            "실손보험금을 넣으면 차감해 계산합니다.",
        ],
        "cond_sub": "상담 전에 확인할 가격 구성 요소와 질문을 정리했습니다. 체크리스트를 복사해 상담 메모에 붙여 넣거나 "
                    "인쇄해 가져가세요. 체크 상태와 입력 내용은 저장되지 않으며 어디로도 전송되지 않습니다.",
        "parts_sub": "이 통계는 조영제를 쓰지 않는 요천추 일반 촬영 1회 기준입니다. 아래 항목은 이 통계에 포함되거나 따로 붙습니다.",
        "parts": [
            ("촬영 부위", "요천추(허리) 일반 촬영인지, 경추·뇌 같은 다른 부위나 추가 촬영이 포함됐는지. 부위마다 코드와 통계가 따로 있습니다."),
            ("조영제", "조영제를 주입하는 검사인지, 사용한다면 조영제 비용이 견적에 포함됐는지. 조영 촬영은 기본 검사와 다른 코드로 청구됩니다."),
            ("판독료", "촬영만인지, 영상의학과 전문의 판독과 결과 설명까지 금액에 포함인지."),
            ("장비", "1.5T와 3.0T는 해상도와 가격이 다릅니다. 필요한 사양인지, 견적이 어느 장비 기준인지 확인하세요."),
            ("결과 수령", "판독지와 영상 CD를 언제 받을 수 있는지. 다른 병원에 가져갈 일이 있으면 미리 요청하세요."),
            ("건강보험 적용 여부", "질환과 조건에 따라 건강보험이 적용되는 경우가 있습니다. 이번 검사가 급여인지 비급여인지 확인하세요."),
        ],
        "checklist_sub": "상담 전에 물어볼 질문입니다. 확인한 항목은 체크하고 ‘체크리스트 복사’로 복사해 메모장·상담 자료에 붙여 넣어 보세요.",
        "checklist": [
            "이번 검사는 요천추(허리) 일반 촬영인가요? 다른 부위나 추가 촬영이 포함되나요?",
            "조영제를 사용하나요? 사용한다면 조영제 비용이 견적에 포함되나요?",
            "금액에 영상의학과 전문의 판독과 결과 설명이 포함되나요?",
            "장비 사양(1.5T·3.0T 등)은 무엇이고, 견적은 그 장비 기준인가요?",
            "판독지와 영상 CD는 언제 받을 수 있나요?",
            "이번 검사는 급여인가요, 비급여인가요?",
            "견적 금액이 조영제·판독료까지 포함된 총액인가요?",
        ],
        "checklist_note": "체크한 내용은 기기에 저장되지 않고 서버로도 보내지 않습니다. ‘체크리스트 복사’는 이 브라우저의 클립보드에만 복사합니다.",
    },
    "dental-implant": {
        "step1_sub": "임플란트는 보철 재료(7개 코드)마다 가격이 다릅니다. 먼저 재료별 전국 중간값을 고르고, 이어서 "
                     "전국·시·도·종별 중간값으로 비교 범위를 확인하세요.",
        "step3_sub": "안내받은 금액이 어떤 보철 재료 기준인지 먼저 고르세요. 재료를 바꾸면 입력 금액과 결과가 초기화됩니다.",
        "calc_sub": "보철 재료와 개수를 골라 예상 총비용을 계산하고, 뼈이식·발치 같은 추가 비용 견적을 더해 보세요. "
                    "계산 결과는 참고값이며 실제 진료비는 병원 고지가 우선합니다.",
        "calc_cards": [
            ("calc", "../tools/total-cost-calculator.html#implant", "임플란트 총비용 계산기",
             "보철 재료와 개수를 골라 1개 중간값으로 계산하고, 뼈이식·상악동 거상·발치 견적을 더해 볼 수 있습니다.", True),
            ("calc", "../tools/medical-expense-credit.html", "연말정산 의료비 세액공제 계산기",
             "비급여로 낸 임플란트 진료비도 본인이 부담한 금액이면 의료비 세액공제 대상에 들어갑니다. "
             "총급여 3% 문턱과 700만 원 한도를 반영해 계산합니다.", False),
            ("guide", "../guides/dental-implant-cost.html", "임플란트·크라운, 견적서에서 확인할 것",
             "재료별 가격 차이와 뼈이식·발치 같은 추가 비용, 65세 이상 건강보험 조건을 정리한 가이드입니다.", False),
            ("guide", "../guides/nonpay-basics.html", "비급여·선택진료·전액본인부담, 뭐가 다른가요",
             "진료비 고지서의 표기와 병원 비급여 고지 확인 방법을 정리한 가이드입니다.", False),
            ("guide", "../guides/insurance-claim.html", "비급여 진료비, 실손보험으로 돌려받는 방법",
             "병원에서 챙길 서류와 청구 경로, 청구 기한을 정리한 가이드입니다.", False),
        ],
        "calc_points": [
            "<strong>이 통계는 수술료와 보철료를 합친 1개 가격입니다.</strong> 뼈이식·상악동 거상·발치·임시치아는 공개 "
            "데이터에 없어서 계산기의 ‘추가 항목’에 견적서 금액을 직접 넣어 더합니다.",
            "<strong>치과의원은 이 통계에 없습니다.</strong> 병원급 이상 의료기관의 신고값만 수록되어 있어, 치과의원 견적과는 차이가 클 수 있습니다.",
            "<strong>개수를 곱한 값은 참고값입니다.</strong> 같은 재료·같은 병원에서 여러 개를 식립한다고 가정한 값이며, 실제 견적은 개별 조건에 따라 달라집니다.",
        ],
        "cond_sub": "상담 전에 확인할 가격 구성 요소와 질문을 정리했습니다. 체크리스트를 복사해 상담 메모에 붙여 넣거나 "
                    "인쇄해 가져가세요. 체크 상태와 입력 내용은 저장되지 않으며 어디로도 전송되지 않습니다.",
        "parts_sub": "이 통계는 수술료와 보철료를 합친 1개 가격입니다. 아래 항목은 이 통계에 포함되거나 따로 붙는 비용입니다.",
        "parts": [
            ("고정체(픽스처)", "잇몸뼈에 심는 본체. 브랜드(국산·수입)에 따라 단가가 다르므로 견적에 포함됐는지 확인하세요."),
            ("지대주", "고정체와 보철을 잇는 부품. 맞춤형 지대주는 별도 비용인지 확인하세요."),
            ("보철(크라운) 재료", "Zirconia·PFM·올세라믹·Gold 등 재료에 따라 1개 중간값이 다릅니다. 이 통계는 7개 재료별로 공개됩니다."),
            ("뼈이식·상악동 거상", "잇몸뼈가 부족하면 뼈 이식재와 시술비가, 위쪽 어금니 부위는 상악동 거상술이 붙습니다. 공개 통계에 없는 비용입니다."),
            ("발치·주변 치료", "기존 치아를 뽑아야 하면 발치비가, 필요하면 신경치료·잇몸치료가 따로 붙습니다."),
            ("임시치아·본뜨기", "치료 기간 동안 쓰는 임시 보철 비용이 견적에 포함됐는지 확인하세요."),
            ("만 65세 이상 건강보험", "부분 무치악 부위에 한해 평생 2개까지 PFM 또는 지르코니아 크라운으로 건강보험 적용(본인부담률 30%)을 받을 수 있습니다. 완전 무치악·일체형·다른 보철 재료는 시술 전체가 비급여입니다."),
        ],
        "checklist_sub": "상담 전에 물어볼 질문입니다. 확인한 항목은 체크하고 ‘체크리스트 복사’로 복사해 메모장·상담 자료에 붙여 넣어 보세요.",
        "checklist": [
            "이 견적에 고정체(픽스처)·지대주·보철이 모두 포함인가요?",
            "보철 재료는 무엇이고, 다른 재료를 고르면 얼마인가요?",
            "뼈이식·상악동 거상·발치·임시치아 비용이 견적에 포함됐나요?",
            "맞춤형 지대주인지, 별도 비용이 있나요?",
            "만 65세 이상 건강보험 적용 대상(부분 무치악·평생 2개·PFM 또는 지르코니아)에 해당하나요?",
            "치료 기간과 내원 횟수는 어떻게 되나요?",
            "보증 기간과 사후 관리 비용이 있나요?",
            "최종 총액은 얼마인가요?",
        ],
        "checklist_note": "체크한 내용은 기기에 저장되지 않고 서버로도 보내지 않습니다. ‘체크리스트 복사’는 이 브라우저의 클립보드에만 복사합니다.",
    },
    "cataract-multifocal": {
        "step1_sub": "이 페이지 금액은 백내장 수술에 쓰는 비급여 치료재료인 조절성 인공수정체(렌즈) 1개의 신고 가격입니다. "
                     "렌즈 80개 코드마다 가격이 다르므로 먼저 코드별 전국 중간값을 보고, 이어서 시·도·종별 중간값을 확인하세요.",
        "step3_sub": "안내받은 렌즈 금액이 어떤 렌즈 제품(코드) 기준인지 먼저 고르세요. 같은 다초점이라도 초점 설계와 "
                     "난시교정 여부에 따라 코드와 가격이 다릅니다.",
        "calc_sub": "공개된 통계로 예상 비용을 확인하고, 연말정산 의료비 세액공제까지 이어서 확인해 보세요. "
                    "계산 결과는 참고값이며 실제 진료비는 병원 고지가 우선합니다.",
        "calc_cards": [
            ("calc", "../tools/total-cost-calculator.html", "비급여 총비용 계산기 (MRI·임플란트·모발이식)",
             "부위·재료·개수별 공개 중간값에 병원 견적을 더해 계산하는 계산기입니다. 조절성 인공수정체는 아직 이 계산기의 "
             "항목에 없어, 렌즈 값은 이 페이지의 코드별 표에서 확인하세요.", True),
            ("calc", "../tools/medical-expense-credit.html", "연말정산 의료비 세액공제 계산기",
             "비급여로 낸 렌즈 값도 본인이 부담한 금액이면 의료비 세액공제 대상에 들어갑니다. "
             "총급여 3% 문턱과 700만 원 한도, 실손보험금 차감을 반영해 계산합니다.", False),
            ("guide", "../guides/nonpay-basics.html", "비급여·선택진료·전액본인부담, 뭐가 다른가요",
             "진료비 고지서의 표기와 병원 비급여 고지 확인 방법을 정리한 가이드입니다.", False),
            ("guide", "../guides/checkup-nonpay.html", "건강검진과 비급여, 어디까지가 무료인가",
             "국가검진 항목과 추가 비급여 검사를 구분하는 방법을 정리한 가이드입니다.", False),
            ("guide", "../guides/insurance-claim.html", "비급여 진료비, 실손보험으로 돌려받는 방법",
             "병원에서 챙길 서류와 청구 경로, 청구 기한을 정리한 가이드입니다.", False),
        ],
        "calc_points": [
            "<strong>이 금액은 렌즈(치료재료) 1개의 비급여 신고 가격입니다.</strong> 백내장 수술 행위(질병군 포괄수가 등)와 "
            "수술 전 검사·마취·수술 후 관리·약제비는 이 금액에 포함되지 않으므로, 견적서에서 급여와 비급여 항목을 나눠 확인하세요.",
            "<strong>백내장 수술 행위는 건강보험으로 청구됩니다.</strong> 일반 단초점 인공수정체와 부담 구조가 다르므로, "
            "급여 본인부담금과 비급여 렌즈 값을 나눠 받아 두세요.",
            "<strong>실손보험금을 받으면 세액공제에서 빼야 합니다.</strong> 의료비 세액공제 계산기의 ‘보전받은 금액’에 "
            "실손보험금을 넣으면 차감해 계산합니다.",
        ],
        "cond_sub": "상담 전에 확인할 가격 구성 요소와 질문을 정리했습니다. 체크리스트를 복사해 상담 메모에 붙여 넣거나 "
                    "인쇄해 가져가세요. 체크 상태와 입력 내용은 저장되지 않으며 어디로도 전송되지 않습니다.",
        "parts_sub": "이 통계는 렌즈 1개의 비급여 신고 가격입니다. 백내장 수술 견적은 아래 항목들이 더해져 총액이 정해집니다.",
        "parts": [
            ("조절성 인공수정체(렌즈)", "다초점·삼초점·연속초점(EDOF)·난시교정용 등 80개 코드가 함께 들어 있습니다. 렌즈 제품(코드)마다 가격이 다르고, 이 통계의 단위는 1개입니다."),
            ("단안·양안", "이 통계는 렌즈 1개 기준입니다. 양쪽 눈(양안)에 렌즈를 넣으면 렌즈 값은 2개분으로 계산하세요."),
            ("백내장 수술 행위(급여)", "백내장 수술 행위는 건강보험(질병군 포괄수가 등)으로 청구됩니다. 렌즈 값과 따로 청구되므로 견적서에서 급여와 비급여를 나눠 확인하세요."),
            ("수술 전 계측·정밀검사", "각막 굴절률·안축장 등 계측 검사, 각막 내피세포 검사 등 정밀검사가 렌즈 값에 포함되는지 확인하세요."),
            ("마취", "마취 비용이 렌즈 값에 포함되는지 확인하세요."),
            ("수술 후 관리·약제비", "수술 후 관리와 처방 약제비가 렌즈 값에 포함되는지는 병원마다 다릅니다."),
        ],
        "checklist_sub": "상담 전에 물어볼 질문입니다. 확인한 항목은 체크하고 ‘체크리스트 복사’로 복사해 메모장·상담 자료에 붙여 넣어 보세요.",
        "checklist": [
            "어떤 렌즈 제품명(코드)인가요? 단초점인지 다초점·연속초점·난시교정용인지 알려 주세요.",
            "렌즈 가격은 1개 기준인가요? 양안 수술이면 렌즈가 2개 들어가나요?",
            "수술 전 계측 검사(각막 굴절률·안축장 등)와 각막 내피세포 검사 비용이 렌즈 값에 포함되나요?",
            "마취 비용이 포함되나요?",
            "수술 후 관리와 약제비가 포함되나요?",
            "백내장 수술 행위(급여)와 렌즈(비급여)를 견적서에서 나눠서 보여 주실 수 있나요?",
            "견적 총액에서 급여 본인부담금과 비급여 렌즈 값이 각각 얼마인가요?",
        ],
        "checklist_note": "체크한 내용은 기기에 저장되지 않고 서버로도 보내지 않습니다. ‘체크리스트 복사’는 이 브라우저의 클립보드에만 복사합니다.",
    },
}

# P3 시범 3개 항목 페이지에만 넣는 스타일(공용 style.css 는 건드리지 않는다 — 다른 38개 페이지 무변경).
P3_STYLE = """<style>
/* P3 시범 3개 항목 전용 — 5단계 흐름·계산 카드·상담 체크리스트 */
.p3-step { scroll-margin-top: calc(var(--tabs-h) + 12px); }
.p3-head { display: flex; align-items: center; gap: 9px; }
.p3-head h2 { margin: 0; }
.p3-n { flex: none; display: inline-grid; place-items: center; width: 27px; height: 27px; border-radius: 9px; background: var(--app-blue); color: #fff; font-size: 14px; font-weight: 800; line-height: 1; letter-spacing: 0; }
.p3-step .ic-sub { margin-top: 6px; }
.p3-sub { margin-top: 24px; }
.p3-sub-h { font-size: 15.5px; font-weight: 800; letter-spacing: -0.03em; color: var(--ink); margin: 0 0 6px; line-height: 1.4; }
.p3-sub-p { margin: 0 0 12px; font-size: 12.5px; color: var(--muted); line-height: 1.6; max-width: 78ch; }
.p3-sublock { margin: 0; }
.p3-step .ic-check { margin-top: 2px; }
.p3-step .ic-aftercheck { padding-top: 14px; }
.p3-step .p3-next { margin: 18px 0 0; padding: 6px 20px 14px; background: #fff; border: 1px solid #E5EAF0; border-radius: 16px; box-shadow: 0 1px 2px rgba(25, 31, 40, 0.04); }
.p3-step .p3-next details:first-of-type { border-block-start-color: transparent; }

/* ④ 예상 총비용 계산 */
.p3-calc-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 4px; }
.p3-calc-card { display: flex; flex-direction: column; gap: 5px; padding: 15px 16px 13px; background: #fff; border: 1px solid #E5EAF0; border-radius: 16px; box-shadow: 0 1px 2px rgba(25, 31, 40, 0.04); text-decoration: none; color: var(--ink); }
.p3-calc-card:hover { border-color: var(--app-blue); }
.p3-calc-card--main { background: linear-gradient(180deg, #F5F8FF 0%, #FFFFFF 100%); border-color: #D6E2FF; }
.p3-calc-tag { align-self: flex-start; font-size: 10.5px; font-weight: 700; color: var(--app-blue-ink); background: #EFF4FF; border-radius: 999px; padding: 2px 8px; letter-spacing: -0.01em; }
.p3-calc-card strong { font-size: 15px; font-weight: 800; letter-spacing: -0.03em; line-height: 1.35; }
.p3-calc-desc { font-size: 12.5px; color: var(--ink-2); line-height: 1.6; }
.p3-calc-go { margin-top: auto; padding-top: 6px; font-size: 12px; font-weight: 700; color: var(--app-blue); }
.p3-calc-points { margin: 14px 0 0; padding: 12px 14px 12px 30px; background: var(--paper); border: 1px solid var(--line); border-radius: 12px; font-size: 12.5px; color: var(--ink-2); line-height: 1.65; }
.p3-calc-points li { margin: 3px 0; }
.p3-calc-points strong { color: var(--ink); }
.p3-privacy { margin: 10px 0 0; font-size: 11.5px; color: var(--muted); line-height: 1.55; }

/* ⑤ 가격 구성 요소 표 · 상담 체크리스트 */
.p3-parts { margin-top: 2px; }
.p3-parts table { table-layout: fixed; }
.p3-parts th[scope="row"] { width: 118px; white-space: normal; vertical-align: top; color: var(--ink); font-size: 12.5px; line-height: 1.45; word-break: keep-all; }
.p3-parts td { font-size: 12.8px; line-height: 1.62; color: var(--ink-2); word-break: keep-all; }
.p3-ck { margin-top: 24px; padding: 18px 18px 14px; background: #fff; border: 1px solid #E5EAF0; border-radius: 16px; box-shadow: var(--app-shadow); }
.p3-ck-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px 16px; flex-wrap: wrap; }
.p3-ck-sub { margin: 4px 0 0; font-size: 12.5px; color: var(--muted); line-height: 1.6; max-width: 62ch; }
.p3-ck-actions { display: flex; gap: 8px; flex: none; }
.p3-btn { height: 38px; padding: 0 15px; border-radius: 999px; border: 1px solid #D7DCE3; background: #fff; color: var(--ink-2); font: inherit; font-size: 12.5px; font-weight: 700; cursor: pointer; white-space: nowrap; }
.p3-btn:hover { border-color: var(--app-blue); color: var(--app-blue-ink); background: #EFF4FF; }
.p3-btn--primary { border-color: var(--app-blue); background: var(--app-blue); color: #fff; }
.p3-btn--primary:hover { border-color: var(--app-blue-ink); background: var(--app-blue-ink); color: #fff; }
.p3-ck-list { list-style: none; margin: 12px 0 0; padding: 0; border-top: 1px solid var(--line); }
.p3-ck-list li { border-bottom: 1px solid var(--line); }
.p3-ck-list label { display: flex; align-items: flex-start; gap: 10px; padding: 10px 2px; cursor: pointer; font-size: 13.5px; line-height: 1.6; color: var(--ink); }
.p3-ck-list input[type="checkbox"] { flex: none; width: 18px; height: 18px; margin: 2px 0 0; accent-color: var(--app-blue); }
.p3-ck-list input:checked + span { color: var(--muted); }
.p3-ck-note { margin: 10px 0 0; font-size: 11.5px; color: var(--muted); line-height: 1.55; }
.p3-cond-h { margin-top: 24px; }
.p3-toast { position: fixed; left: 50%; bottom: 26px; transform: translate(-50%, 10px); z-index: 95; max-width: calc(100vw - 32px); padding: 10px 16px; border-radius: 999px; background: rgba(24, 30, 39, 0.94); color: #fff; font-size: 12.5px; font-weight: 600; line-height: 1.4; text-align: center; opacity: 0; pointer-events: none; transition: opacity 0.18s ease, transform 0.18s ease; box-shadow: 0 12px 28px -12px rgba(15, 23, 42, 0.6); }
.p3-toast.is-on { opacity: 1; transform: translate(-50%, 0); }
@media (max-width: 767px) { .p3-toast { bottom: calc(76px + env(safe-area-inset-bottom)); } }
@media (max-width: 720px) {
  .p3-calc-grid { grid-template-columns: 1fr; }
  .p3-ck { padding: 14px 14px 12px; }
  .p3-ck-actions { width: 100%; }
  .p3-btn { flex: 1 1 0; padding: 0 10px; }
  .p3-parts th[scope="row"] { width: 88px; font-size: 12px; }
  .p3-parts td { font-size: 12px; }
  .p3-step .p3-next { padding: 4px 14px 12px; }
}
@media print {
  @page { margin: 12mm 10mm; }
  html, body { background: #fff !important; }
  body { padding-bottom: 0 !important; }
  .skip, .app-header, .ah-tabs-bar, .tabbar, .site-foot, .ic-crumb, .p3-toast { display: none !important; }
  .wrap { width: auto !important; max-width: none !important; margin: 0 !important; padding: 0 !important; }
  .ic-sum, .p3-ck, .ic-table, .p3-calc-card, .ic-src, .ic-note-box, .p3-calc-points { box-shadow: none !important; background: #fff !important; }
  .p3-step { padding-top: 14px !important; }
  .p3-n { background: #181E27 !important; color: #fff !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  .ic-check, .ic-aftercheck, .np-next, .p3-ck-actions, .p3-sublock, .ic-links-inline, .ic-swipe, .p3-calc-go,
  section[aria-labelledby="rel-title"], section[aria-labelledby="faq-title"],
  #hosp .hp-controls, #hosp .hp-bar, #hosp .hp-cards, #hosp .hp-more-wrap, #hosp .hp-verify, #hosp .hp-noscript { display: none !important; }
  a { color: inherit !important; text-decoration: none !important; }
  .ic-table tr.is-national, .ic-num.is-key { background: #fff !important; }
  /* A4 폭에 맞춰 표를 줄인다(오른쪽 칸이 잘리지 않게) */
  .ic-table table { font-size: 10.5px; }
  .ic-table th, .ic-table td { padding: 5px 6px; }
  .ic-table .ic-bar { display: none; }
  .p3-parts th[scope="row"] { width: 96px; font-size: 10.5px; }
  .p3-parts td { font-size: 10.5px; }
  .p3-ck, .p3-parts, .p3-calc-grid { break-inside: avoid-page; }
  .p3-ck-list li { break-inside: avoid; }
  .p3-ck-list input[type="checkbox"] { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
}
</style>
"""

# P3 시범 3개 항목 페이지에만 넣는 스크립트 — 체크리스트 복사 · 인쇄. 외부 전송·저장 없음.
P3_SCRIPT = r"""<script>
/* P3 시범 3개 항목 전용 — 상담 체크리스트 복사 · 인쇄. 100% 브라우저 안에서만 동작(외부 전송·URL·저장 없음). */
(function () {
  var box = document.getElementById("p3-checklist");
  if (!box) return;
  var copyBtn = document.getElementById("p3-copy");
  var printBtn = document.getElementById("p3-print");
  var toastTimer = null;
  function toast(msg) {
    var el = document.getElementById("p3-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "p3-toast";
      el.className = "p3-toast";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.add("is-on");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove("is-on"); }, 2600);
  }
  function listText() {
    var lines = [box.getAttribute("data-title") || "병원 상담 체크리스트"];
    var items = box.querySelectorAll(".p3-ck-list input[type=checkbox]");
    for (var i = 0; i < items.length; i++) {
      var span = items[i].parentNode.querySelector("span");
      var q = span ? span.textContent.replace(/\s+/g, " ").trim() : "";
      lines.push((items[i].checked ? "[\u2713] " : "[ ] ") + (i + 1) + ". " + q);
    }
    var foot = box.getAttribute("data-foot") || "";
    if (foot) lines.push("", foot);
    return lines.join("\n");
  }
  function legacyCopy(text) {
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-1000px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    var ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    document.body.removeChild(ta);
    return ok;
  }
  if (copyBtn) {
    copyBtn.addEventListener("click", function () {
      var text = listText();
      var done = function () { toast("체크리스트를 복사했습니다"); if (typeof window.gtag === "function") window.gtag("event", "np_checklist_copy"); };
      var fallback = function () {
        if (legacyCopy(text)) done();
        else toast("복사하지 못했습니다. 목록을 직접 선택해 복사해 주세요.");
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        try { navigator.clipboard.writeText(text).then(done, fallback); }
        catch (e) { fallback(); }
      } else { fallback(); }
    });
  }
  if (printBtn) {
    printBtn.addEventListener("click", function () { window.print(); });
  }
})();
</script>"""


# ── P3-B(2027-01-03): 유입 기회 항목 콘텐츠 보강 ─────────────────────────────
# 표준 템플릿(FAQ 3개) 항목 가운데 검색 노출이 큰 4개에만 항목별 고유 섹션과 FAQ를 더한다.
# 나머지 항목 페이지는 이 블록의 영향을 받지 않는다. 금액·수치는 data/nonpay.json 값만 채운다.
P3B_SLUGS = ("dreamlens", "hospital-room-1p", "hepatitis-a-vaccine", "hpv-vaccine")


def _p3b_item(items: list[dict], slug: str):
    return next((it for it in items if (it.get("slug") or it["id"]) == slug), None)


def p3b_faq(slug: str, item: dict, items: list[dict]) -> list[tuple[str, str]]:
    """P3-B 항목별 추가 FAQ — 화면 <details> 와 FAQPage JSON-LD 가 같은 목록을 쓴다."""
    s = item.get("stats") or {}
    med = s.get("median")
    if slug == "dreamlens":
        vs = item.get("variants") or []
        vlo = min(vs, key=lambda v: v["median"])
        vhi = max(vs, key=lambda v: v["median"])
        return [
            ("드림렌즈는 한쪽과 양쪽(2개) 가격이 어떻게 다른가요?",
             f"이 통계의 단위는 1개이고 전국 대표값은 {won(med)}입니다. 양쪽 눈에 착용하면 렌즈가 2개 들어가므로 "
             f"대표값을 단순히 2배로 계산하면 {won(med * 2)}입니다. 다만 실제 견적은 병원이 고른 제품, 검사비·시험 착용 포함 여부, "
             "사후관리 조건에 따라 달라지므로 양안 견적서에서 렌즈 2개 가격과 검사비를 나눠 확인하세요."),
            ("드림렌즈 제품(수입·국산)에 따라 가격이 왜 다른가요?",
             f"심평원에 공개된 드림렌즈 제품은 {len(vs)}개 코드로 나뉘어 있고, 제품별 전국 중간값은 {won(vlo['median'])}({vlo['name']})에서 "
             f"{won(vhi['median'])}({vhi['name']})까지 차이가 납니다. 제품 설계와 난시교정 여부 등에 따라 코드와 신고 가격이 다르므로, "
             "견적서에 어떤 제품명을 기준으로 했는지 적어 달라고 요청하고 이 페이지의 제품별 표와 비교하세요."),
            ("드림렌즈는 얼마나 쓰고 언제 교체하나요?",
             "렌즈의 교체·재구매 주기와 관리 방법은 착용자의 근시 진행 정도, 렌즈 상태, 병원의 관리 지침에 따라 다릅니다. "
             "이 사이트 통계에는 교체 주기나 사후관리 비용이 없으므로, 상담할 때 교체 시기와 재구매 가격, 분실·파손 시 비용을 함께 확인하세요."),
            ("드림렌즈 비용은 실손보험으로 돌려받을 수 있나요?",
             "비급여로 낸 진료비가 가입한 실손의료보험 약관의 보장 범위에 해당하면 청구할 수 있습니다. 다만 시력교정 목적의 비용이나 "
             "안경·콘택트렌즈 관련 비용을 약관에서 보장 대상에서 빼 둔 상품도 있으므로, 보장 특약과 한도는 가입한 보험사 약관에서 확인해야 합니다. "
             "이 사이트는 보험금 지급 여부를 판단하지 않습니다."),
            ("드림렌즈 견적에서 검사비·재검사비는 따로인가요?",
             "병원마다 다릅니다. 이 페이지 금액은 심평원에 신고된 렌즈(보장구/굴절교정렌즈) 1개의 가격이라 착용 전 검사, 시험 착용, "
             "정기 검사, 재검사·재제작 비용은 포함되지 않습니다. 견적서에서 검사비가 렌즈 값에 포함인지 별도인지, 재검사할 때 비용이 또 드는지 확인하세요."),
        ]
    if slug == "hospital-room-1p":
        r2 = _p3b_item(items, "hospital-room-2p")
        r3 = _p3b_item(items, "hospital-room-3p")
        r2_txt = f"{won((r2.get('stats') or {}).get('median'))}({dot(r2.get('standard_date') or '')} 기준)" if r2 else "미공개"
        r3_txt = f"{won((r3.get('stats') or {}).get('median'))}({dot(r3.get('standard_date') or '')} 기준)" if r3 else "미공개"
        return [
            ("실손보험으로 상급병실료 차액을 돌려받을 수 있나요?",
             "실손의료보험은 상급병실료 차액을 기본 담보로 보장하지 않고, '상급병실료' 관련 담보(특약)나 입원 일당 특약을 둔 상품에서 "
             "약관의 한도 안에 보장하는 경우가 있습니다. 가입한 약관에서 상급병실료 보장 여부와 1일 한도·입원일수 한도를 확인하세요. "
             "담보가 있어도 한도를 넘는 차액은 본인 부담입니다. 이 사이트는 보험금 지급 여부를 판단하지 않습니다."),
            ("1인실과 2인실·3인실 차액은 얼마나 차이 나나요?",
             f"2026년 심평원 통계 기준 전국 중간값은 1인실 1일 {won(med)}, 2인실 {r2_txt}, 3인실 {r3_txt}입니다. "
             "병원마다 2·3인실을 상급병실로 운영하는 기준이 다르므로 입원 전에 그 병원의 병실 운영 기준을 확인하세요."),
        ]
    if slug == "hepatitis-a-vaccine":
        vs = item.get("variants") or []
        vlo = min(vs, key=lambda v: v["median"])
        vhi = max(vs, key=lambda v: v["median"])
        hi_names = [v["name"] for v in vs if v["median"] == vhi["median"]]
        return [
            ("A형간염 예방접종 전에 항체 검사가 필요한가요?",
             "A형간염 항체(면역)가 있는지는 접종 이력과 과거 감염 이력에 따라 달라집니다. 항체 검사가 필요한지, 결과를 어떻게 "
             "해석하는지는 의료진에게 확인하세요. 이 사이트 통계에는 항체 검사 비용이 없습니다."),
            ("A형간염 예방접종은 국가지원(무료) 대상인가요?",
             "국가지원 대상 여부와 지원 범위는 거주 지역 보건소와 질병관리청 안내에 따라 달라질 수 있으므로 접종 전에 확인하세요. "
             "이 페이지 금액은 국가지원과 무관한 비급여 신고 통계입니다."),
            ("A형간염 백신 제품에 따라 가격이 얼마나 차이 나나요?",
             f"공개된 {len(vs)}개 제품 코드의 전국 중간값은 {won(vlo['median'])}({vlo['name']})에서 {won(vhi['median'])}"
             f"({'·'.join(hi_names)})까지입니다. 제품과 용량(0.5ml·1.0ml)에 따라 코드와 가격이 다르고, 같은 제품이라도 병원마다 신고 금액은 다릅니다."),
            ("A형간염 예방접종 비용에 진찰료가 포함되나요?",
             "이 통계는 심평원에 신고된 '예방접종료/A형간염' 1회 가격입니다. 진찰료나 접종 전 상담 비용은 별도일 수 있으므로 "
             "견적서에서 항목을 나눠 확인하세요."),
        ]
    if slug == "hpv-vaccine":
        return [
            ("HPV 백신은 몇 회 접종해야 하나요?",
             f"이 통계는 가다실9 1회 접종 기준입니다. 접종 완료까지 보통 2~3회가 필요하므로 총액은 횟수만큼 늘어납니다. "
             f"전국 중간값 {won(med)}을 기준으로 단순 계산하면 2회 {won(med * 2)}, 3회 {won(med * 3)}입니다. "
             "실제 횟수와 간격은 연령과 의료진 판단에 따르므로 병원에서 회차별 총액을 확인하세요."),
            ("HPV 백신은 국가지원 대상인가요?",
             "국가지원 대상 여부와 지원 범위는 연령·성별 등 조건에 따라 다르므로 거주지 보건소나 질병관리청 안내에서 확인하세요. "
             "이 페이지 금액은 국가지원과 무관한 비급여 신고 통계입니다."),
            ("HPV 백신 가격에 진찰료·접종료가 포함되나요?",
             "이 통계는 심평원에 신고된 '예방접종료/사람유두종바이러스 감염증(HPV 백신)' 1회 가격입니다. 진찰료나 접종 전 상담 비용은 "
             "별도일 수 있으므로 견적서에서 항목을 나눠 확인하세요."),
            ("가다실9 말고 다른 HPV 백신 가격도 이 페이지에 있나요?",
             "이 사이트의 HPV 항목 통계는 가다실9 1개 코드만 공개되어 있어 다른 HPV 백신 가격은 포함되지 않습니다. "
             "병원에서 다른 백신을 안내하면 제품명과 1회 가격을 따로 확인해 비교하세요."),
        ]
    return []


def _p3b_section(sec_id: str, title: str, body: str) -> str:
    return (f'  <section class="wrap ic-sec" id="{sec_id}" aria-labelledby="{sec_id}-title">\n'
            f'    <h2 id="{sec_id}-title">{title}</h2>\n{body}  </section>\n')


def p3b_sections(slug: str, item: dict, items: list[dict]) -> str:
    """P3-B 항목별 고유 섹션 HTML — 표준 템플릿 FAQ 바로 위에 들어간다."""
    s = item.get("stats") or {}
    med = s.get("median")
    out = []
    if slug == "dreamlens":
        vs = item.get("variants") or []
        out.append(_p3b_section("p3b-check", "드림렌즈 상담 전 체크리스트",
            '    <p class="ic-sub">견적서를 받기 전에 아래 항목을 확인하세요. 같은 드림렌즈라도 병원마다 포함 범위와 가격이 다릅니다.</p>\n'
            '    <ul class="ic-cond">\n'
            '      <li><strong>검사비</strong> — 착용 전 검사와 시험 착용 비용이 렌즈 값에 포함인지, 따로인지 확인하세요. 이 통계에는 검사비가 포함되지 않습니다.</li>\n'
            '      <li><strong>한쪽·양쪽(렌즈 개수)</strong> — 이 통계의 단위는 1개입니다. 양쪽에 착용하면 렌즈가 2개 들어가므로 견적서에 개수와 2개 가격이 적혀 있는지 보세요.</li>\n'
            f'      <li><strong>제품명</strong> — 공개된 {len(vs)}개 제품 코드마다 전국 중간값이 다릅니다. 어떤 제품을 기준으로 한 견적인지 적어 달라고 요청하세요.</li>\n'
            '      <li><strong>재검사·재제작</strong> — 착용 후 정기 검사 주기와 재검사·재제작 비용이 별도인지 확인하세요.</li>\n'
            '      <li><strong>관리·교체 주기</strong> — 렌즈 관리 방법, 권장 교체 시기, 분실·파손 시 재구매 비용을 물어보세요.</li>\n'
            '      <li><strong>환불 규정</strong> — 제작 후 착용이 맞지 않거나 중단할 때의 환불·교환 기준이 있는지 확인하세요.</li>\n'
            '    </ul>\n'))
        out.append(_p3b_section("p3b-extra", "추가 비용과 실손보험 적용 안내",
            '    <p class="ic-sub">이 페이지 금액은 렌즈 1개의 비급여 신고 통계입니다. 실제 총비용에는 아래 항목이 더해질 수 있습니다.</p>\n'
            '    <ul class="ic-cond">\n'
            '      <li><strong>검사·시험 착용</strong> — 착용 전 각막 상태 확인 검사와 시험 착용 비용은 렌즈 값과 별도로 청구될 수 있습니다.</li>\n'
            '      <li><strong>사후관리·재제작</strong> — 정기 검사, 렌즈 재제작·재구매 비용이 별도인지 견적서에서 확인하세요.</li>\n'
            '      <li><strong>관리 용품</strong> — 세척·보관 용품과 정기 교체 비용은 이 통계에 포함되지 않습니다.</li>\n'
            '    </ul>\n'
            '    <p class="ic-item-note">실손보험 적용 여부는 가입한 약관의 보장 범위와 특약에 따라 다릅니다. 시력교정 목적 비용을 보장 대상에서 제외한 상품도 있으므로 보험사 약관에서 먼저 확인하세요. 청구 서류와 기한은 <a href="../guides/insurance-claim.html">실손보험 청구 방법</a> 가이드에 정리했습니다.</p>\n'))
    if slug == "hospital-room-1p":
        rows = []
        for sl, label in (("hospital-room-1p", "1인실"), ("hospital-room-2p", "2인실"), ("hospital-room-3p", "3인실")):
            it = item if sl == "hospital-room-1p" else _p3b_item(items, sl)
            if not it:
                continue
            st = it.get("stats") or {}
            rows.append(
                f'<tr><th scope="row"><a href="{sl}.html">{label}</a></th>'
                f'<td class="num med">{won(st.get("median"))}</td>'
                f'<td class="num">{won(st.get("avg"))}</td>'
                f'<td class="num range">{_range_text(st.get("min"), st.get("max"))}</td>'
                f'<td>{dot(it.get("standard_date") or "")}</td></tr>')
        out.append(_p3b_section("p3b-insurance", "실손보험과 상급병실료 차액",
            '    <p class="ic-sub">상급병실료 차액은 실손의료보험에서 별도 담보(특약)로 다루는 경우가 많아, 가입한 약관을 먼저 확인해야 합니다.</p>\n'
            '    <ul class="ic-cond">\n'
            '      <li><strong>상급병실료 담보 확인</strong> — 실손보험은 상급병실료 차액을 기본 담보로 보장하지 않고, ‘상급병실료’ 관련 특약이나 입원 일당 특약을 둔 상품에서 약관의 한도 안에 보장하는 경우가 있습니다.</li>\n'
            '      <li><strong>1일 한도·입원일수 한도</strong> — 담보가 있어도 약관의 한도를 넘는 차액은 본인 부담입니다.</li>\n'
            '      <li><strong>청구 서류</strong> — 진료비 계산서·영수증, 진료비 세부내역서, 진단서·소견서 등이 필요할 수 있습니다. 자세한 내용은 <a href="../guides/insurance-claim.html">실손보험 청구 방법</a> 가이드에 정리했습니다.</li>\n'
            '    </ul>\n'
            '    <p class="ic-item-note">보험금 지급 여부와 한도는 가입한 상품의 약관과 보험사 심사에 따릅니다. 이 사이트는 보험금 지급 여부를 판단하지 않으며 보험 가입을 권유하지 않습니다.</p>\n'))
        out.append(_p3b_section("p3b-room-compare", "1·2·3인실 차액 비교",
            '    <p class="ic-sub">같은 상급병실료 차액도 병실 종류에 따라 금액이 다릅니다. 각 항목의 통계 기준일도 함께 확인하세요.</p>\n'
            '    <div class="table-wrap">\n      <table>\n'
            '        <caption class="sr-only">상급병실료 차액 1인실·2인실·3인실 전국 통계 비교</caption>\n'
            '        <thead><tr><th scope="col">병실</th><th scope="col">전국 중간값 (1일)</th><th scope="col">전국 평균</th><th scope="col">전국 신고 범위</th><th scope="col">기준일</th></tr></thead>\n'
            f'        <tbody>{"".join(rows)}</tbody>\n      </table>\n    </div>\n'
            '    <p class="table-note">2인실·3인실은 병원이 상급병실로 운영하는 경우에만 차액이 있고, 기준병실로 운영하면 차액이 없거나 아주 낮습니다.</p>\n'))
    if slug == "hepatitis-a-vaccine":
        vs = item.get("variants") or []
        out.append(_p3b_section("p3b-check", "A형간염 예방접종 전 확인사항",
            '    <p class="ic-sub">이 페이지 금액은 1회 접종 기준입니다. 접종 전에 아래 항목을 확인하세요.</p>\n'
            '    <ul class="ic-cond">\n'
            f'      <li><strong>접종 횟수</strong> — 접종 완료까지 보통 2회가 필요합니다. 대표값 {won(med)}을 기준으로 단순 계산하면 2회 {won(med * 2)}입니다. 실제 총액은 병원 견적서에서 확인하세요.</li>\n'
            f'      <li><strong>제품·용량</strong> — 공개된 {len(vs)}개 제품 코드는 0.5ml·1.0ml 등 용량과 제조사에 따라 가격이 다릅니다. 접종할 제품명과 1회 가격을 확인하세요.</li>\n'
            '      <li><strong>항체 검사</strong> — 접종 이력이나 과거 감염 여부에 따라 항체 검사가 필요할 수 있습니다. 검사비는 이 통계에 포함되지 않습니다.</li>\n'
            '      <li><strong>진찰료·기타 비용</strong> — 진찰료나 접종 전 상담 비용이 별도인지 견적서에서 확인하세요.</li>\n'
            '      <li><strong>국가지원 여부</strong> — 무료 또는 지원 대상인지는 거주지 보건소에 확인하세요. 이 통계는 비급여 신고값입니다.</li>\n'
            '    </ul>\n'))
    if slug == "hpv-vaccine":
        out.append(_p3b_section("p3b-check", "HPV 백신 접종 회차와 확인사항",
            '    <p class="ic-sub">이 페이지 금액은 가다실9 1회 접종 기준입니다. 접종 전에 아래 항목을 확인하세요.</p>\n'
            '    <ul class="ic-cond">\n'
            f'      <li><strong>접종 횟수</strong> — 접종 완료까지 보통 2~3회가 필요합니다. 전국 중간값 {won(med)}을 기준으로 단순 계산하면 2회 {won(med * 2)}, 3회 {won(med * 3)}입니다. 실제 횟수와 간격은 연령과 의료진 판단에 따릅니다.</li>\n'
            '      <li><strong>제품명</strong> — 이 통계는 가다실9 1개 코드만 공개되어 있습니다. 다른 HPV 백신을 안내받으면 제품명과 1회 가격을 따로 확인하세요.</li>\n'
            '      <li><strong>진찰료·접종 전 상담</strong> — 진찰료나 상담 비용이 별도인지 견적서에서 확인하세요.</li>\n'
            '      <li><strong>국가지원 여부</strong> — 지원 대상과 범위는 거주지 보건소나 질병관리청 안내에서 확인하세요. 이 통계는 비급여 신고값입니다.</li>\n'
            '      <li><strong>접종 후 기록</strong> — 이상 반응 시 연락 방법과 접종 기록 발급 여부를 확인하세요.</li>\n'
            '      <li><strong>실손보험</strong> — 예방접종은 일반적으로 실손보험 보장 대상이 아닙니다. 특약이 있는지 약관을 확인하세요.</li>\n'
            '    </ul>\n'))
    return "".join(out)


def p3_ck_foot(item: dict) -> str:
    """체크리스트 복사 본문 끝줄 — 금액은 데이터에서 채운다."""
    name = item["name"]
    med = (item.get("stats") or {}).get("median")
    if is_variant(item):
        rep = f"코드별 전국 중간값 {len(item.get('variants') or [])}개의 중앙값"
    else:
        rep = "병원급 이상 신고값"
    if is_variant(item):
        return (f"※ 2026년 심평원 공개 통계 기준 · {name} 전국 대표값 {won(med)} ({rep}) · "
                f"실제 진료비는 해당 병원 고지가 우선합니다.")
    return (f"※ 2026년 심평원 공개 통계 기준 · {name} 전국 중간값 {won(med)} ({rep}) · "
            f"실제 진료비는 해당 병원 고지가 우선합니다.")


def p3_tabs(rows: int) -> str:
    """P3 시범 항목의 빠른 섹션 탭 — 5단계 흐름 순서(요약 → 가격 확인 → 병원별 → 견적 비교 → 계산·체크)."""
    tabs = [("summary", "요약"), ("prices", "가격 확인")]
    tabs.append(("hosp", f"병원별 {rows:,}") if rows else ("hosp", "병원별"))
    tabs += [("check", "견적 비교"), ("calc", "계산·체크")]
    out = []
    for i, (tid, label) in enumerate(tabs):
        cls = "ah-tab is-on" if i == 0 else "ah-tab"
        out.append(f'<a class="{cls}" href="#{tid}">{esc(label)}</a>')
    return ('<div class="ah-tabs-bar"><nav class="ah-tabs" aria-label="페이지 섹션">'
            + "".join(out) + "</nav></div>")


def p3_calc_section(item: dict, c: dict) -> str:
    """④ 예상 총비용 계산 — 계산기·가이드로 가는 중립 카드와 항목별 참고 포인트."""
    cards = []
    for kind, href, title, desc, main in c["calc_cards"]:
        cls = "p3-calc-card p3-calc-card--main" if main else "p3-calc-card"
        tag = "계산기" if kind == "calc" else "가이드"
        go = "계산기 열기 →" if kind == "calc" else "가이드 읽기 →"
        cards.append(
            f'<a class="{cls}" href="{esc(href)}">'
            f'<span class="p3-calc-tag">{tag}</span>'
            f'<strong>{esc(title)}</strong>'
            f'<span class="p3-calc-desc">{esc(desc)}</span>'
            f'<span class="p3-calc-go">{go}</span></a>')
    points = "".join(f"<li>{p}</li>" for p in c["calc_points"])
    return f"""  <section class="wrap ic-sec p3-step" id="calc" aria-labelledby="calc-title">
    <div class="p3-head"><span class="p3-n" aria-hidden="true">④</span> <h2 id="calc-title">예상 총비용 계산</h2></div>
    <p class="ic-sub">{esc(c["calc_sub"])}</p>
    <div class="p3-calc-grid">
      {''.join(cards)}
    </div>
    <ul class="p3-calc-points">{points}</ul>
    <p class="p3-privacy">계산기는 브라우저 안에서만 동작하며, 입력한 금액을 서버·주소(URL)로 보내지 않습니다. 계산 결과는 심평원 공개 통계 기준 참고값이고, 실제 진료비는 병원 고지가 우선합니다.</p>
  </section>"""


def p3_cond_section(item: dict, c: dict, cond_html: str, next_html: str) -> str:
    """⑤ 병원 상담 전 확인사항 — 가격 구성 요소 표 · 체크리스트(복사·인쇄) · 다음 행동 · 조건과 주의사항."""
    name = item["name"]
    parts = "".join(
        f'<tr><th scope="row">{esc(k)}</th><td>{esc(v)}</td></tr>' for k, v in c["parts"])
    checks = "".join(
        f'<li><label><input type="checkbox"><span>{esc(q)}</span></label></li>' for q in c["checklist"])
    title_attr = esc(f"{BRAND} · {name} 병원 상담 체크리스트")
    foot_attr = esc(p3_ck_foot(item))
    cap_meta = statutory_caps.by_slug(item.get("slug") or item["id"])
    note = (cap_meta.get("display_note") if cap_meta and cap_meta.get("display_note") else item.get("note") or "")
    note_html = f'<p class="ic-item-note">{esc(note)}</p>' if note else ""
    next_block = ("\n" + next_html.strip("\n") + "\n") if next_html else ""
    return f"""  <section class="wrap ic-sec p3-step" id="cond" aria-labelledby="cond-title">
    <div class="p3-head"><span class="p3-n" aria-hidden="true">⑤</span> <h2 id="cond-title">병원 상담 전 확인사항</h2></div>
    <p class="ic-sub">{esc(c["cond_sub"])}</p>

    <h3 class="p3-sub-h" id="parts-title">{esc(name)} 가격 구성 요소</h3>
    <p class="p3-sub-p">{esc(c["parts_sub"])}</p>
    <div class="table-wrap ic-table p3-parts">
      <table>
        <caption class="sr-only">{esc(name)} 가격 구성 요소와 확인할 점</caption>
        <thead><tr><th scope="col">구성 요소</th><th scope="col">확인할 점</th></tr></thead>
        <tbody>{parts}</tbody>
      </table>
    </div>

    <div class="p3-ck" id="p3-checklist" data-title="{title_attr}" data-foot="{foot_attr}">
      <div class="p3-ck-head">
        <div>
          <h3 class="p3-sub-h" id="ck-title">병원 상담 체크리스트</h3>
          <p class="p3-ck-sub">{esc(c["checklist_sub"])}</p>
        </div>
        <div class="p3-ck-actions">
          <button type="button" class="p3-btn p3-btn--primary" id="p3-copy">체크리스트 복사</button>
          <button type="button" class="p3-btn" id="p3-print">인쇄</button>
        </div>
      </div>
      <ul class="p3-ck-list">{checks}</ul>
      <p class="p3-ck-note">{esc(c["checklist_note"])}</p>
    </div>{next_block}
    <h3 class="p3-sub-h p3-cond-h">함께 알아둘 점</h3>
    <ul class="ic-cond">{cond_html}</ul>
    {note_html}
  </section>"""

# ── 2026-07-01 관리급여로 전환된 항목 ──────────────────────────────────
# 도수치료는 2026-07-01부터 관리급여로 바뀌었다. 1회 수가 43,850원 · 본인부담률 95%,
# 1일 1회·주 2회·연 15회(예외 24회), 비질환 목적만 비급여.
# 출처: 보건복지부 2026-07-01 정책뉴스, 심평원 「도수치료 급여기준 Q&A」.
# (43,850×0.95 = 41,657.5원 → 절사 시 41,650원. 절사 규칙 근거가 확인되지 않아 ‘약 41,650원’으로만 표기한다.)
CONVERTED_INFO: dict[str, dict] = {
    "dose": {
        "title": "도수치료 2026 — 관리급여 전환, 1회 수가 43,850원",
        "desc": ("2026년 7월 1일부터 도수치료는 관리급여로 전환됐습니다. 1회 수가 43,850원과 "
                 "본인부담률 95%, 주 2회·연 15회 기준, 관리급여 전환 이후에도 심평원 비급여진료비정보에 "
                 "공개·갱신 중인 신고 통계(기준일 2026-12-02)를 정리했습니다."),
        "h1": "도수치료 — 2026년 7월 1일부터 관리급여로 바뀌었습니다",
        "lede": ("2026년 7월 1일부터 도수치료는 건강보험이 적용되는 관리급여입니다. "
                 "이 페이지는 달라진 본인부담 기준을 먼저 안내하고, 관리급여 전환 이후에도 심평원 "
                 "비급여진료비정보에 공개·갱신 중인 신고 통계는 접어서 참고자료로만 둡니다."),
    },
}

# 다중 코드 항목의 대표값 문구에 쓸 코드 종류
VAR_KIND = {
    "implant": "재료", "inlay": "재료", "crown": "재료",
    "dreamlens": "제품", "shingles": "백신", "flu": "백신",
    "pneumococcal": "백신", "hep_a": "백신", "chickenpox": "백신",
    "cataract_iol": "렌즈",
}


def is_variant(item: dict) -> bool:
    return (item.get("stats") or {}).get("basis") == "variant_median"


def cl_median(item: dict, cl: str):
    """병원 종별(상급종합·종합병원·병원) 중간값. 없으면 None."""
    for row in item.get("by_cl") or []:
        if row.get("cl") == cl:
            return row.get("median")
    return None


def home_price_label(item: dict) -> str:
    """목록·링크에 붙는 금액 라벨. 관리급여로 전환된 항목은 금액 대신 상태를 쓴다."""
    if item["id"] in CONVERTED_INFO:
        return "관리급여 전환"
    return won(item["stats"]["median"])


def item_title(item: dict) -> str:
    if item["id"] in CONVERTED_INFO:
        return CONVERTED_INFO[item["id"]]["title"]
    s = item.get("stats") or {}
    tpl = ITEM_TITLE.get(item["id"], "{name} 2026 — 중간값 {m}")
    return tpl.format(m=man_won(s.get("median")), name=item["name"])


def item_desc(item: dict) -> str:
    """검색 스니펫용 설명 — 금액은 데이터에서만, 모바일에서 잘리지 않게 2문장."""
    if item["id"] in CONVERTED_INFO:
        return CONVERTED_INFO[item["id"]]["desc"]
    s = item.get("stats") or {}
    tmpl = ITEM_DESC_TMPL.get(item["id"])
    if tmpl:
        hi, lo = cl_median(item, "상급종합"), cl_median(item, "병원")
        if hi and lo:
            return tmpl.format(median=man_won(s.get("median")), hi=man_won(hi), lo=man_won(lo),
                               nv=len(item.get("variants") or []))
    name = item["name"]
    if is_variant(item):
        kind = VAR_KIND.get(item["id"], "제품·재료")
        parts = [f"2026년 심평원 공개분 기준 {name} 전국 대표값({kind}별 중간값 "
                 f"{len(item.get('variants') or [])}개의 중앙값)은 {won(s.get('median'))}입니다."]
    else:
        parts = [f"2026년 심평원 공개분 기준 {name} 전국 중간값 {won(s.get('median'))}."]
    by = item.get("by_sido") or []
    if len(by) >= 2:
        lo = min(by, key=lambda r: r["median"])
        hi = max(by, key=lambda r: r["median"])
        sido_word = "시·도별 대표값은" if is_variant(item) else "시·도 중간값은"
        parts.append(f"{sido_word} {lo['sido']} {won(lo['median'])}에서 {hi['sido']} {won(hi['median'])}까지입니다.")
    calc = CALC_LINK.get(item["id"])
    tail = CALC_DESC.get(calc[0], "") if calc \
        else "병원 종별 비교와 안내받은 금액 비교, 자주 묻는 질문까지 한 페이지에 정리했습니다."
    parts.append(tail)
    parts.append(f"기준일 {dot(item.get('standard_date') or '')}")
    return " ".join(parts)


def item_meta_desc(item: dict) -> str:
    """P4(2026-12-21): 항목 페이지 설명 문구 — <meta description>·og:description·JSON-LD WebPage.description 공통.

    · 우선 7개 항목은 ITEM_META_DESC_TMPL 의 새 문안(금액은 데이터에서 채움).
    · 시·도 중간값이 모든 시·도에서 같은 항목은 'A원에서 A원까지' 대신
      'N개 시·도 중간값이 모두 A원으로 같습니다.'로 쓴다.
    · 그 밖의 항목은 item_desc() 와 1글자도 다르지 않다.
    """
    s = item.get("stats") or {}
    by = item.get("by_sido") or []
    tmpl = ITEM_META_DESC_TMPL.get(item["id"])
    if tmpl:
        lo = min(by, key=lambda r: r["median"])
        hi = max(by, key=lambda r: r["median"])
        vs = item.get("variants") or []
        return tmpl.format(
            median=won(s.get("median")),
            hi_cl=won(cl_median(item, "상급종합")),
            mid_cl=won(cl_median(item, "종합병원")),
            lo_cl=won(cl_median(item, "병원")),
            sido_lo=f"{lo['sido']} {won(lo['median'])}",
            sido_hi=f"{hi['sido']} {won(hi['median'])}",
            min=won(s.get("min")),
            max=won(s.get("max")),
            nv=len(vs),
            # P3-B(2027-01-03): 만 원 단위 표기·제품별 중간값 범위 자리.
            median_man=man_won(s.get("median")),
            min_man=man_won(s.get("min")),
            max_man=man_won(s.get("max")),
            v_lo=won(min(v["median"] for v in vs)) if vs else "",
            v_hi=won(max(v["median"] for v in vs)) if vs else "",
            v_lo_man=man_won(min(v["median"] for v in vs)) if vs else "",
            v_hi_man=man_won(max(v["median"] for v in vs)) if vs else "",
        )
    desc = item_desc(item)
    if len(by) >= 2:
        vals = [r.get("median") for r in by]
        if all(isinstance(v, int) for v in vals) and min(vals) == max(vals):
            lo = min(by, key=lambda r: r["median"])
            hi = max(by, key=lambda r: r["median"])
            if is_variant(item):
                old = (f"시·도별 대표값은 {lo['sido']} {won(lo['median'])}에서 "
                       f"{hi['sido']} {won(hi['median'])}까지입니다.")
                new = f"{len(by)}개 시·도 대표값이 모두 {won(vals[0])}으로 같습니다."
            else:
                old = (f"시·도 중간값은 {lo['sido']} {won(lo['median'])}에서 "
                       f"{hi['sido']} {won(hi['median'])}까지입니다.")
                new = f"{len(by)}개 시·도 중간값이 모두 {won(vals[0])}으로 같습니다."
            if old in desc:
                desc = desc.replace(old, new, 1)
    return desc


def pct(a: int, b: int) -> str:
    if not b:
        return "–"
    # JS Math.round 와 같은 half-up(음수는 +∞ 쪽으로) — static_home.js_round·app.js pct 와 일치시킨다.
    # 예: 80.5 → +81%, −12.5 → −12% (Python round 는 80·−12 로 은행가 반올림).
    value = int(math.floor((a / b - 1) * 100 + 0.5))
    if value == 0:
        return "0%"
    return f"{value:+.0f}%"


def dot(date: str) -> str:
    if not date:
        return "–"
    parts = date.split("-")
    if len(parts) == 3:
        return f"{parts[0]}. {int(parts[1])}. {int(parts[2])}."
    return date


# ── 4번 시안(검색·비교 앱형) 공통 앱 헤더 · 하단 탭바 ────────────────────
APP_CATEGORIES: list[str] = []


def _rel_from_url(url: str) -> str:
    if url.startswith(SITE_URL + "/"):
        return url[len(SITE_URL) + 1:] or "index.html"
    return "index.html"


def _prefix_for_rel(rel: str) -> str:
    return "../" if "/" in rel else ""


def _nav_links(prefix: str, rel: str) -> str:
    links = [
        (f"{prefix}guides/", "가이드", rel.startswith("guides/")),
        (f"{prefix}about.html", "자료 소개", rel == "about.html"),
        (f"{prefix}tools/medical-expense-credit.html", "세액공제", rel == "tools/medical-expense-credit.html"),
        (f"{prefix}tools/total-cost-calculator.html", "총비용 계산기", rel == "tools/total-cost-calculator.html"),
    ]
    out = []
    for href, label, on in links:
        cur = ' aria-current="page"' if on else ""
        out.append(f'<a href="{href}"{cur}>{label}</a>')
    return "".join(out)


def _category_chips(prefix: str, rel: str) -> str:
    home = rel == "index.html"
    # P3-A(2027-01-03): 분류 칩이 canonical(`/`)이 아닌 `index.html?cat=…` 변형 URL 을 가리켜
    # GSC '적절한 표준 태그가 포함된 대체 페이지'가 생기던 원인을 없앤다.
    # 루트 페이지는 `./?cat=…`, 하위 폴더 페이지는 `../?cat=…` 로 홈(`/`)을 가리킨다.
    home_url = "./" if not prefix else prefix
    out = []
    for cat in [""] + list(APP_CATEGORIES):
        label = cat or "전체"
        if home:
            href = "#item-pages"
        elif cat:
            href = f"{home_url}?cat={quote(cat)}#item-pages"
        else:
            href = f"{home_url}#item-pages"
        cls = "cat-chip is-on" if (home and not cat) else "cat-chip"
        out.append(f'<a class="{cls}" href="{href}" data-cat="{esc(cat)}">{esc(label)}</a>')
    return "".join(out)


def item_tabs(rows: int = 0, converted: bool = False) -> str:
    """항목 페이지 빠른 섹션 탭 — 모든 콘텐츠는 DOM 에 그대로 두고 앵커로 이동한다.
    헤더 바깥의 sticky 막대로 두어 로고·검색·카테고리 칩이 스크롤로 올라간 뒤에도
    이 탭만 상단에 고정된다."""
    tabs = ['<a class="ah-tab is-on" href="#summary">요약</a>']
    if rows:
        tabs.append(f'<a class="ah-tab" href="#hosp">병원별 {rows:,}</a>')
    tabs.append('<a class="ah-tab" href="#cond">진료 전 체크</a>')
    return ('<div class="ah-tabs-bar"><nav class="ah-tabs" aria-label="페이지 섹션">'
            + "".join(tabs) + "</nav></div>")


def _quick_links(prefix: str, rel: str) -> str:
    """모바일 헤더 우측의 간결한 바로가기 버튼 2개(데스크톱은 .ah-nav 가 대신한다)."""
    links = [
        (f"{prefix}tools/medical-expense-credit.html", "세액공제", rel == "tools/medical-expense-credit.html"),
        (f"{prefix}tools/total-cost-calculator.html", "계산기", rel == "tools/total-cost-calculator.html"),
    ]
    out = ['<nav class="ah-quick" aria-label="바로가기">']
    for href, label, on in links:
        cur = ' aria-current="page"' if on else ""
        out.append(f'<a href="{href}"{cur}>{label}</a>')
    out.append("</nav>")
    return "".join(out)


def app_header(prefix: str, rel: str = "index.html", tabs: str = "") -> str:
    """짙은 차콜 앱 헤더 — 브랜드 · 통합 검색바 · 카테고리 칩.
    항목 페이지의 섹션 탭은 헤더 밖 sticky 막대(tabs)로 따로 둔다."""
    cls = "app-header has-tabs" if tabs else "app-header"
    return f"""<header class="{cls}">
  <div class="app-header-in">
    <div class="ah-top">
      <a class="ah-brand" href="{prefix}./" aria-label="{BRAND} 홈">
        <span class="ah-logo" aria-hidden="true"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s7-6.1 7-11a7 7 0 1 0-14 0c0 4.9 7 11 7 11z"/><circle cx="12" cy="10" r="2.3"/></svg></span>
        <span class="ah-brand-t">{BRAND}</span>
      </a>
      {_quick_links(prefix, rel)}
      <nav class="ah-nav" aria-label="주요 메뉴">{_nav_links(prefix, rel)}</nav>
    </div>
    <div class="ah-search" role="search">
      <svg class="ah-sico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#6B7684" stroke-width="2.3" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/></svg>
      <input class="ah-q" id="site-q" type="search" placeholder="항목·병원·지역 검색" aria-label="비급여 항목·병원·지역 검색" autocomplete="off" spellcheck="false" enterkeyhint="go" role="combobox" aria-haspopup="listbox" aria-expanded="false" aria-controls="site-q-list" aria-autocomplete="list" data-base="{prefix}" data-hosp-index="{prefix}data/search/hospitals.json">
      <button type="button" class="ah-clr" id="site-q-clear" aria-label="검색어 지우기" hidden><svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
      <div class="ah-dd" id="site-q-list" role="listbox" aria-label="검색 결과" hidden></div>
    </div>
    <nav class="ah-cats" aria-label="항목 분류">{_category_chips(prefix, rel)}</nav>
  </div>
</header>
{tabs}"""


def bottom_tabbar(prefix: str, rel: str) -> str:
    """모바일(<768px) 하단 탭바 — 실제로 동작하는 세 메뉴만 둔다(가짜 '내 주변' 없음)."""
    def tab(href: str, on: bool, label: str, icon: str) -> str:
        c = "tb is-on" if on else "tb"
        cur = ' aria-current="page"' if on else ""
        return (f'<a class="{c}" href="{href}"{cur}>'
                f'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{icon}</svg>'
                f'<span>{label}</span></a>')
    search_ico = '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/>'
    bars_ico = '<path d="M4 19V9M10 19V5M16 19v-7M21 19H3"/>'
    guide_ico = '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v16H6.5A2.5 2.5 0 0 0 4 21.5z"/><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>'
    return ('<nav class="tabbar" aria-label="빠른 이동">'
            + tab(f"{prefix}./", rel == "index.html", "검색", search_ico)
            + tab(f"{prefix}tools/total-cost-calculator.html", rel == "tools/total-cost-calculator.html", "비교", bars_ico)
            + tab(f"{prefix}guides/hospital-type-price.html", rel == "guides/hospital-type-price.html", "가이드", guide_ico)
            + "</nav>")


def head(title: str, desc: str, url: str, prefix: str, og_type: str = "website",
         jsonld: dict | list | None = None, tabs: str = "", extra_head: str = "") -> str:
    ld = ""
    if jsonld is not None:
        ld = ('<script type="application/ld+json">\n'
              + json.dumps(jsonld, ensure_ascii=False, indent=2)
              + "\n</script>\n")
    rel = _rel_from_url(url)
    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="google-adsense-account" content="{ADSENSE_CLIENT}">
<!-- Google tag (gtag.js) — GA4 -->
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>
window.dataLayer = window.dataLayer || [];
function gtag(){{dataLayer.push(arguments);}}
gtag('js', new Date());
gtag('config', '{GA_ID}');
</script>
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{url}">
<meta name="naver-site-verification" content="{NAVER}" />
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:locale" content="ko_KR">
<meta property="og:site_name" content="{BRAND}">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#181E27">
<link rel="icon" href="{prefix}assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css">
<link rel="stylesheet" href="{prefix}assets/style.css">
{ld}{extra_head}</head>
<body>
<a class="skip" href="#main">본문으로</a>
{app_header(prefix, rel, tabs)}
"""


def footer_only(prefix: str) -> str:
    return f"""<footer class="site-foot">
  <div class="wrap">
    <div class="foot-top">
      <div class="foot-brand">
        <a class="brand" href="{prefix}./">
          <span class="brand-mark" aria-hidden="true"></span>
          {BRAND}
        </a>
        <p>건강보험심사평가원이 공개한 2026년 비급여 진료비 통계를 항목·지역·종별로 정리해 보여 주는 정보 사이트입니다.
          진료나 보험 가입을 권유하지 않으며, 의학적 판단을 대신하지 않습니다.</p>
      </div>
      <div class="foot-links">
        <div class="foot-col">
          <h2>사이트</h2>
          <a href="{prefix}about.html">자료 소개</a>
          <a href="{prefix}methodology.html">산출 기준</a>
          <a href="{prefix}editorial-policy.html">편집 원칙</a>
          <a href="{prefix}corrections.html">정정 요청</a>
          <a href="{prefix}contact.html">문의하기</a>
          <a href="{prefix}privacy.html">개인정보처리방침</a>
        </div>
        <div class="foot-col">
          <h2>원자료</h2>
          <a href="https://www.data.go.kr/data/15001700/openapi.do" target="_blank" rel="noopener">공공데이터포털</a>
          <a href="https://www.hira.or.kr" target="_blank" rel="noopener">건강보험심사평가원</a>
        </div>
      </div>
    </div>
    <div class="foot-legal">
      <p>{FOOT_NONMED}</p>
      <p>출처: 건강보험심사평가원 「비급여진료비정보」, 공공데이터포털(data.go.kr) 오픈API · 공공누리 제1유형(출처표시).</p>
      <p>본 사이트의 금액은 고지의 효력이 없으며, 실제 진료비는 각 의료기관의 고지가 우선합니다. 병원급 이상 의료기관만 수록되어 의원급은 표시되지 않습니다.</p>
      <p>© 2026–2027 {BRAND}.</p>
    </div>
  </div>
</footer>"""


def footer(prefix: str) -> str:
    return footer_only(prefix) + "\n</body>\n</html>\n"


NP_SCOPE_INLINE = ('<p class="ic-disclaimer">동네 의원·치과의원·한의원은 이 통계에 없습니다. 의원급 가격은 심평원 '
                                  f'<a id="ic-hira" href="{HIRA_URL}" target="_blank" rel="noopener noreferrer">‘병·의원으로 조회하기’</a>에서 확인하세요.</p>')


def compare_block(item: dict, with_hira: bool = True, p3: bool = False) -> str:
    """단일 코드 항목의 '안내받은 금액' 비교 (지역 선택 포함).

    with_hira=False 면 기존 심평원 링크를 넣지 않는다 — 다음 행동 2패널의 가격 조회 링크가 그 자리를 대신한다.
    """
    median = (item.get("stats") or {}).get("median")
    # JS 가 채우는 지역 선택지와 같은 순서·문구로 초기 HTML 에도 미리 넣는다(JS off ↔ JS on 일치).
    sido_opts = "".join(f'<option value="{esc(r["sido"])}">{esc(r["sido"])}</option>'
                        for r in (item.get("by_sido") or []))
    after = (f"""
  <{'div' if p3 else 'section'} class="{'ic-aftercheck' if p3 else 'wrap ic-aftercheck'}">
    <p class="ic-disclaimer">이 비교는 심평원에 신고된 <strong>병원급 이상</strong> 통계와의 비교이며(의원·치과의원·한의원 제외), 실제 청구액이나 가격의 적정성을 판단하지 않습니다.</p>
    <a class="ic-hira-btn" id="ic-hira" href="{HIRA_URL}" target="_blank" rel="noopener">심평원 ‘병·의원으로 조회하기’<span class="ic-ext" aria-hidden="true">↗</span><span class="sr-only">(새 창)</span></a>
  </{'div' if p3 else 'section'}>""" if with_hira else ("\n  " + NP_SCOPE_INLINE if p3 else ""))
    htag = "h3" if p3 else "h2"
    cap_meta = statutory_caps.by_slug(item.get("slug") or item["id"])
    cap_ref = ("\n        " + statutory_caps.compare_cap_line_html(cap_meta)) if cap_meta else ""
    if p3:
        pre, post = '  <div class="ic-check p3-compare" id="check-box">\n', after
    else:
        pre, post = '  <section class="wrap">\n    <div class="ic-check" id="check">\n', "\n  </section>" + after
    return pre + f"""      <div class="ic-check-in">
        <{htag}>안내받은 금액, 신고 가격과 비교해 보기</{htag}>
        <p class="ic-check-desc">안내받은 금액을 넣으면 전국·선택 지역 중간값과 비교해 위치를 보여 드립니다.
          계산은 브라우저 안에서만 하고, 입력값은 어디로도 보내지 않습니다.</p>{cap_ref}
        <div class="ic-fields">
          <div class="field">
            <label for="ic-amount">병원에서 안내받은 금액</label>
            <div class="ic-input">
              <input id="ic-amount" type="text" inputmode="numeric" autocomplete="off" placeholder="예: {median if median else 100000}">
              <span>원</span>
              <button type="button" id="ic-clear">지우기</button>
            </div>
          </div>
          <div class="field">
            <label for="ic-sido">비교할 지역</label>
            <select id="ic-sido" class="control"><option value="">전국</option>{sido_opts}</select>
          </div>
        </div>
      </div>
      <div id="ic-result" class="ic-result" aria-live="polite">
        <p class="ic-empty">금액을 입력하면 전국 중간값 <b>{won(median)}</b>과 비교한 위치가 표시됩니다.</p>
      </div>
    </div>""" + post


def variant_compare_block(item: dict, variants: list[dict], with_hira: bool = True, p3: bool = False) -> tuple[str, str]:
    """다중 코드 항목의 비교 — 재료(제품)를 고르기 전에는 비교하지 않는다.

    코드별 통합값(대표값)과 개별 견적을 바로 대면하지 않는다(임플란트가 대표 사례).
    재료를 바꾸면 입력 금액과 결과를 초기화한다.
    """
    kind = VAR_KIND.get(item["id"], "제품·재료")
    obj = kind + josa_을를(kind)
    after = (f"""
  <{'div' if p3 else 'section'} class="{'ic-aftercheck' if p3 else 'wrap ic-aftercheck'}">
    <p class="ic-disclaimer">이 비교는 심평원에 신고된 <strong>병원급 이상</strong> 통계와의 비교이며(의원·치과의원·한의원 제외), 실제 청구액이나 가격의 적정성을 판단하지 않습니다.</p>
    <a class="ic-hira-btn" id="ic-hira" href="{HIRA_URL}" target="_blank" rel="noopener">심평원 ‘병·의원으로 조회하기’<span class="ic-ext" aria-hidden="true">↗</span><span class="sr-only">(새 창)</span></a>
  </{'div' if p3 else 'section'}>""" if with_hira else ("\n  " + NP_SCOPE_INLINE if p3 else ""))
    opts = "".join(
        f'<option value="{n}">{esc(v["name"])} — 전국 중간값 {won(v["median"])}</option>'
        for n, v in enumerate(variants)
    )
    payload = {
        "name": item["name"],
        "unit": item.get("unit", ""),
        "kind": kind,
        "kindObj": obj,
        "variants": [{"name": v["name"], "median": v["median"],
                      "min": v.get("min"), "max": v.get("max")} for v in variants],
    }
    htag = "h3" if p3 else "h2"
    if p3:
        pre, post = '  <div class="ic-check p3-compare" id="check-box">\n', after
    else:
        pre, post = '  <section class="wrap">\n    <div class="ic-check" id="check">\n', "\n  </section>" + after
    html_text = pre + f"""      <div class="ic-check-in">
        <{htag}>안내받은 금액, 같은 {kind}의 신고 가격과 비교해 보기</{htag}>
        <p class="ic-check-desc">이 항목은 {kind}마다 코드와 가격이 달라 하나의 대표값으로 비교하면 결과가 달라질 수 있습니다.
          {obj} 먼저 고르면 그 {kind}의 전국 중간값과 비교합니다. 이 사이트는 {kind}별 시·도 통계를 표시하지 않아 전국 값과만 비교하며,
          {obj} 바꾸면 입력 금액과 결과가 초기화됩니다.</p>
        <div class="ic-fields">
          <div class="field">
            <label for="icv-variant">{kind} 선택 (필수)</label>
            <select id="icv-variant" class="control"><option value="">— {kind} 선택 —</option>{opts}</select>
          </div>
          <div class="field">
            <label for="icv-amount">병원에서 안내받은 금액</label>
            <div class="ic-input">
              <input id="icv-amount" type="text" inputmode="numeric" autocomplete="off" placeholder="{obj} 먼저 선택하세요" disabled>
              <span>원</span>
              <button type="button" id="icv-clear">지우기</button>
            </div>
          </div>
        </div>
      </div>
      <div id="icv-result" class="ic-result" aria-live="polite">
        <p class="ic-empty">{obj} 고르면 그 {kind}의 전국 중간값과 비교합니다.</p>
      </div>
    </div>""" + post
    script = """<script>
(function () {
  var D = """ + json.dumps(payload, ensure_ascii=False) + """;
  var sel = document.getElementById("icv-variant");
  var amount = document.getElementById("icv-amount");
  var out = document.getElementById("icv-result");
  var clear = document.getElementById("icv-clear");
  if (!sel || !amount || !out) return;
  var track = function (name) { if (typeof window.gtag === "function") window.gtag("event", name); };
  var started = false, resultTimer = null;
  var fmt = function (n) { return Number(n).toLocaleString("ko-KR") + "원"; };
  function formatAmount() {
    var pos = amount.selectionStart || 0;
    var before = amount.value.slice(0, pos).replace(/[^0-9]/g, "").length;
    var digits = amount.value.replace(/[^0-9]/g, "").slice(0, 12);
    var text = digits ? parseInt(digits, 10).toLocaleString("ko-KR") : "";
    if (text === amount.value) return;
    amount.value = text;
    var i = 0, seen = 0;
    while (i < text.length && seen < before) { if (/[0-9]/.test(text.charAt(i))) seen++; i++; }
    try { amount.setSelectionRange(i, i); } catch (e) {}
  }
  function variant() {
    var i = sel.value === "" ? -1 : parseInt(sel.value, 10);
    return i >= 0 ? D.variants[i] : null;
  }
  var empty = '<p class="ic-empty">' + D.kindObj + ' 고르면 그 ' + D.kind + '의 전국 중간값과 비교합니다.</p>';
  function reset() {
    amount.value = "";
    amount.disabled = true;
    out.innerHTML = empty;
  }
  function render() {
    var v = variant();
    if (!v) { out.innerHTML = empty; return; }
    var digits = amount.value.replace(/[^0-9]/g, "");
    if (!digits) {
      out.innerHTML = '<p class="ic-empty">' + v.name + '의 전국 중간값 <b>' + fmt(v.median) + '</b>과 비교합니다. 금액을 입력하세요.</p>';
      return;
    }
    var val = parseInt(digits, 10);
    if (!started) { started = true; track("quote_compare_start"); }
    clearTimeout(resultTimer);
    resultTimer = setTimeout(function () { track("quote_compare_result"); }, 600);
    formatAmount();
    var diff = val - v.median;
    var pctv = v.median ? ((diff / v.median) * 100) : 0;
    var abs = Math.abs(pctv);
    var absTxt = (Math.round(abs * 10) / 10).toFixed(1).replace(".0", "");
    var tail = diff === 0 ? "과 같습니다." : (diff > 0 ? "보다 " + fmt(diff) + "(" + absTxt + "%) 높습니다." : "보다 " + fmt(-diff) + "(" + absTxt + "%) 낮습니다.");
    var badge = "전국 중간값 " + (diff === 0 ? "0%" : (diff > 0 ? "+" : "\u2212") + absTxt + "%");
    var lo = Math.min(v.min || 0, val), hi = Math.max(v.max || 0, val);
    var span = hi - lo || 1;
    var pos = function (x) { return Math.max(1.5, Math.min(98.5, ((x - lo) / span) * 100)); };
    out.innerHTML =
      '<div class="ic-verdict mid"><span class="ic-badge">' + badge + '</span>' +
      '<p><strong>' + fmt(val) + '</strong>은 ' + v.name + '의 전국 중간값 ' + fmt(v.median) + tail + '</p></div>' +
      '<div class="ic-gauge"><div class="ic-track">' +
      '<span class="ic-med" style="left:' + pos(v.median) + '%"></span>' +
      '<span class="ic-dot mid" style="left:' + pos(val) + '%"></span></div>' +
      '<div class="ic-scale"><span>전국 신고 최저 <b>' + fmt(v.min) + '</b></span><span>전국 중간값 <b>' + fmt(v.median) + '</b></span><span>전국 신고 최고 <b>' + fmt(v.max) + '</b></span></div></div>' +
      '<p class="ic-caveat">이 결과는 심평원 신고 통계와의 상대 비교이며, 가격의 적정성·불법 여부를 판단하지 않습니다. ' + v.name + ' 기준 비교입니다. 실제 청구액은 재료·검사·마취 포함 범위에 따라 달라집니다.</p>' +
      '<p class="ic-copy-row"><button type="button" class="ic-copy" data-copy="1">결과 복사</button></p>';
  }
  sel.addEventListener("change", function () {
    started = false;
    var v = variant();
    if (!v) { reset(); return; }
    amount.disabled = false;
    amount.value = "";
    render();
    if (!amount.disabled) amount.focus();
  });
  amount.addEventListener("input", render);
  clear.addEventListener("click", function () { amount.value = ""; render(); amount.focus(); });
  out.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-copy]");
    if (!btn) return;
    var v = variant();
    var digits = amount.value.replace(/[^0-9]/g, "");
    if (!v || !digits) return;
    var p = v.median ? (Math.round(((parseInt(digits, 10) - v.median) / v.median) * 1000) / 10) : 0;
    var line = (D.name || "비급여 항목") + " · " + v.name + " " + fmt(parseInt(digits, 10)) +
      " · " + v.name + " 전국 중간값 " + fmt(v.median) + " 대비 " + (p > 0 ? "+" : "") + p +
      "% (코드별 값, 심평원 신고 통계 기준, 진료비 지도)";
    var done = function () { btn.textContent = "복사됨"; track("result_copy"); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(line).then(done, function () {});
    }
  });
  var hira = document.getElementById("ic-hira");
  if (hira) hira.addEventListener("click", function () { track("outbound_hira"); });
})();
</script>"""
    return html_text, script


# ── 병원별 신고 가격 표 (2026-12-19) ────────────────────────────────────
# site/data/hosp/{slug}.json 은 scripts/build_hosp.py 가 심평원 getNonPaymentItemHospList2
# 수집분(2026-09-03~2026-11-30 적용일)에서 만든 슬림 JSON 이다. 항목 페이지는 자기 파일
# 하나만 fetch 해 표를 그리고(assets/hosp.js), 서버는 표 틀·안내문·숫자를 정적으로 담는다.
# 순위·추천·최저가 강조·가격순 정렬은 넣지 않는다. 정렬은 시·도 → 시군구 → 병원명 가나다순.
HOSP_DIR = SITE / "data" / "hosp"
HOSP_VERIFY_URL = HIRA_URL               # 심평원 공식 '병·의원으로 조회하기' = 비급여 진료비용 정보 화면
HOSP_CAUTION = "실제 진료비와 선택항목·추가 비용은 해당 병원에 직접 확인해야 합니다."


def load_hosp(slug: str) -> dict | None:
    path = HOSP_DIR / f"{slug}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_hosp_manifest() -> dict:
    """scripts/build_hosp.py 가 남긴 요약(행·병원 수, 적용일 범위, 0원 행)."""
    path = ROOT / "data" / "hosp_manifest.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def hosp_totals() -> dict:
    """신뢰 페이지·llms.txt 문장에 쓰는 숫자(모두 데이터에서 계산)."""
    hm = load_hosp_manifest()
    ht = hm.get("totals") or {}
    items = hm.get("items") or {}
    adts_min = [m.get("adt_min") for m in items.values() if m.get("adt_min")]
    adts_max = [m.get("adt_max") for m in items.values() if m.get("adt_max")]
    return {
        "items": ht.get("items", 0),
        "codes": sum(int(m.get("codes") or 0) for m in items.values()),
        "hospitals": ht.get("hospitals_global", 0),
        "rows": ht.get("rows", 0),
        "zero": ht.get("zero_rows", 0),
        "adt_min": min(adts_min) if adts_min else "2026-09-03",
        "adt_max": max(adts_max) if adts_max else "2026-11-30",
        # 수집일 — build_hosp.py 가 수집 체크포인트의 completed_at 날짜로 남긴 값(manifest.generated).
        "collected": hm.get("generated") or "",
        "completed_at": hm.get("source_completed_at") or "",
    }


def stats_collected_date() -> str:
    """통계 원자료(data/nonpay.json)의 수집·반영일(generated_date)."""
    try:
        d = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        return (d.get("meta") or {}).get("generated_date") or ""
    except Exception:
        return ""


def hosp_meta(data: dict) -> dict:
    rows = data.get("rows") or []
    hosp = data.get("hosp") or []
    adts = [r[4] for r in rows]
    return {
        "rows": len(rows),
        "hospitals": len(hosp),
        "codes": len(data.get("codes") or []),
        "multi": len(data.get("codes") or []) > 1,
        "adt_min": min(adts) if adts else "",
        "adt_max": max(adts) if adts else "",
        "collected": data.get("updated") or "",
        "zero": sum(1 for r in rows if r[2] == 0 or r[3] == 0),
        "urls": sum(1 for h in hosp if h[4]),
    }


# 신고 의료기관 3곳 이하 = ‘표본 적음’. 1~3개 값의 중간값은 개별 병원 1곳의 신고가에 그대로 좌우되어
# 지역 대표값으로 보기 어렵다는 기준이다(근거·분포는 시·도 표 각주와 methodology.html 에 자동 계산으로 적는다).
SMALL_SAMPLE_MAX = 3


def hosp_sido_counts(data: dict | None) -> dict:
    """병원별 슬림 JSON 의 시·도별 고유 의료기관 수(ykiho 기준)와 신고 건수(복수 코드 포함).
    hosp 배열은 ykiho 당 한 행(build_hosp.py)이므로 hosp 색인을 세면 고유 기관 수가 된다."""
    if not data:
        return {}
    sido = data.get("sido") or []
    hosp = data.get("hosp") or []
    rows = data.get("rows") or []
    acc = {s: {"hospitals": set(), "rows": 0} for s in sido}
    for hi, h in enumerate(hosp):
        acc[sido[h[1]]]["hospitals"].add(hi)
    for r in rows:
        acc[sido[hosp[r[0]][1]]]["rows"] += 1
    return {s: {"hospitals": len(v["hospitals"]), "rows": v["rows"]} for s, v in acc.items()}


_SIDO_COUNTS_CACHE: dict[str, dict] = {}


def hosp_sido_counts_cached(slug: str) -> dict:
    if slug not in _SIDO_COUNTS_CACHE:
        _SIDO_COUNTS_CACHE[slug] = hosp_sido_counts(load_hosp(slug))
    return _SIDO_COUNTS_CACHE[slug]


def small_sample_stats(items: list[dict]) -> dict:
    """(항목 × 시·도) 쌍 가운데 신고 의료기관이 SMALL_SAMPLE_MAX 곳 이하인 쌍의 수 — 매 빌드마다 데이터에서 계산."""
    total = small = 0
    by_n: Counter = Counter()
    for it in items:
        slug = it.get("slug") or it["id"]
        counts = hosp_sido_counts_cached(slug)
        for r in it.get("by_sido") or []:
            total += 1
            n = (counts.get(r["sido"]) or {}).get("hospitals", 0)
            if 0 < n <= SMALL_SAMPLE_MAX:
                small += 1
                by_n[n] += 1
    return {"total_pairs": total, "small": small, "by_n": dict(sorted(by_n.items()))}


def small_sample_note(ss: dict) -> str:
    """표본 적음 기준과 분포 문장 — 모든 숫자는 small_sample_stats() 결과다."""
    bn = ss.get("by_n") or {}
    parts = "·".join(f"{k}곳 {bn[k]}쌍" for k in sorted(bn))
    return (f"신고 의료기관이 {SMALL_SAMPLE_MAX}곳 이하인 지역은 ‘표본 적음’으로 표시합니다"
            f"(전체 {ss.get('total_pairs', 0)}개 항목×시·도 중 {ss.get('small', 0)}쌍 — {parts}). "
            f"{SMALL_SAMPLE_MAX}곳 이하이면 중간값·평균이 소수 병원의 신고가에 그대로 좌우되어 지역 대표값으로 보기 어렵습니다.")


def dates_strip(std: str, hm: dict) -> str:
    """항목 페이지 상단의 세 가지 날짜 구분 띠 — 통계 기준일 / 신고 가격 적용일 / 수집일."""
    return (f'<p class="ic-dates" aria-label="세 가지 날짜 구분">'
            f'<span><b>통계 기준일</b> {dot(std)}<small>심평원 공개 통계 stdDate</small></span>'
            f'<span><b>신고 가격 적용일</b> {esc(hm.get("adt_min", ""))} ~ {esc(hm.get("adt_max", ""))}'
            f'<small>병원마다 다름 · 병원별 신고 가격 표</small></span>'
            f'<span><b>수집일</b> {esc(hm.get("collected", ""))}<small>이 사이트가 원자료를 받아 반영</small></span></p>')


def dates_dl(std: str, hm: dict) -> str:
    """‘자료 출처와 기준일’ 목록에 넣는 세 날짜 행."""
    return (f'<div><dt>통계 기준일</dt><dd>{dot(std)} (심평원 공개 통계 응답의 <code>stdDate</code>)</dd></div>'
            f'<div><dt>신고 가격 적용일</dt><dd>{esc(hm.get("adt_min", ""))} ~ {esc(hm.get("adt_max", ""))} '
            f'(병원마다 다름 · 병원별 신고 가격 표의 <code>adtFrDd</code>)</dd></div>'
            f'<div><dt>수집일</dt><dd>{esc(hm.get("collected", ""))} (원자료를 받아 이 사이트에 반영한 날)</dd></div>')


def _org_cell(hospitals: int, rows: int, small: bool = False) -> str:
    """시·도 표의 ‘신고 의료기관’ 셀 — 고유 기관 수(ykiho) + 신고 건수(복수 코드 포함) + 표본 적음 배지."""
    if not hospitals and not rows:
        return "–"
    title = (f"병원급 이상 · 요양기관 식별코드(ykiho) 기준 {hospitals:,}곳 · "
             f"복수 코드 포함 신고 {rows:,}건" + (f" · 표본 적음({SMALL_SAMPLE_MAX}곳 이하)" if small else ""))
    badge = (f' <span class="ss-badge" title="{esc(title)}">표본 적음</span>') if small else ""
    return (f'<span class="so" title="{esc(title)}"><span class="so-n">{hospitals:,}곳</span>'
            f'<span class="so-r">{rows:,}건</span></span>{badge}')


def _range_text(lo, hi) -> str:
    """신고 최저~최고 셀 문구. 최저가 공개되지 않은 행(min=None)은 0원 등으로 대체하지 않고 '최저 미공개'로 둔다."""
    if lo in (None, "") and hi in (None, ""):
        return "–"
    if lo in (None, ""):
        return f"최저 미공개 · 최고 {won(hi)}"
    if hi in (None, ""):
        return f"최저 {won(lo)} · 최고 미공개"
    return f"{won(lo)} ~ {won(hi)}"


def sido_table_html(item: dict, data: dict | None, items_all: list[dict],
                    converted: bool = False, base_note: str | None = None) -> tuple[str, str, str]:
    """시·도별 표(공개 통계) + 표 상단 집계 범위 + 표 아래 각주. 일반 항목·도수치료 참고자료가 함께 쓴다.
    ‘신고 의료기관’ 열은 병원별 슬림 JSON 에서 시·도별 고유 기관 수(ykiho 기준)와 신고 건수(복수 코드 포함)를
    매 빌드 다시 계산해 넣는다(하드코딩 없음)."""
    name = item["name"]
    std = item.get("standard_date") or ""
    by_sido = item.get("by_sido") or []
    var_item = is_variant(item)
    s = item.get("stats") or {}
    median, avg, lo, hi = s.get("median"), s.get("avg"), s.get("min"), s.get("max")
    cap_meta = statutory_caps.by_slug(item.get("slug") or item["id"])
    cap_val = cap_meta["cap"] if cap_meta else None

    def _cap_over(max_v):
        return bool(cap_meta and isinstance(max_v, int) and max_v > cap_val)

    def _cap_badge(max_v):
        return (" " + statutory_caps.badge_html()) if _cap_over(max_v) else ""
    m = hosp_meta(data) if data else {"rows": 0, "hospitals": 0, "adt_min": "", "adt_max": "", "collected": ""}
    counts = hosp_sido_counts_cached(item.get("slug") or item["id"])
    max_med = max([r["median"] for r in by_sido], default=1)
    head_title = ("병원급 이상 · 요양기관 식별코드(ykiho) 기준 고유 의료기관 수 · "
                  "‘건’은 복수 코드를 포함한 신고 건수")
    rows = [f"""<tr class="is-national" style="--w:100">
      <th scope="row">전국</th>
      <td class="num med"><span class="ic-bar" style="--w:100"></span><b>{won(median)}</b></td>
      {'' if var_item else f'<td class="num" data-label="평균">{won(avg)}</td>'}
      <td class="num range{' has-cap' if _cap_over(hi) else ''}" data-label="신고">{_range_text(lo, hi)}{_cap_badge(hi)}</td>
      <td class="num" data-label="전국 대비">기준</td>
      <td class="num so-cell" data-label="신고 의료기관">{_org_cell(m['hospitals'], m['rows'])}</td>
    </tr>"""]
    small_sidos = []
    for r in by_sido:
        w = max(3, round(r["median"] / max_med * 100))
        diff = pct(r["median"], median) if median else "–"
        c = counts.get(r["sido"]) or {"hospitals": 0, "rows": 0}
        small = 0 < c["hospitals"] <= SMALL_SAMPLE_MAX
        if small:
            small_sidos.append(f"{r['sido']} {c['hospitals']}곳")
        rows.append(f"""<tr{' class="is-small"' if small else ''} style="--w:{w}">
      <th scope="row">{esc(r['sido'])}</th>
      <td class="num med"><span class="ic-bar" style="--w:{w}"></span><b>{won(r['median'])}</b></td>
      {'' if var_item else f'<td class="num" data-label="평균">{won(r.get("avg"))}</td>'}
      <td class="num range{' has-cap' if _cap_over(r.get('max')) else ''}" data-label="신고">{_range_text(r.get('min'), r.get('max'))}{_cap_badge(r.get('max'))}</td>
      <td class="num" data-label="전국 대비">{diff}</td>
      <td class="num so-cell" data-label="신고 의료기관">{_org_cell(c['hospitals'], c['rows'], small)}</td>
    </tr>""")
    if var_item:
        cap = f"{name} 시·도별 대표값(코드별 중간값의 중앙값)·신고 범위·신고 의료기관 수"
    else:
        cap = f"{name} 시·도별 중간값·평균·신고 범위·신고 의료기관 수"
    if converted:
        cap += f" (관리급여 전환 이후 공개·갱신 중인 비급여 신고값 · 통계 기준일 {dot(std)})"
    over_count = (1 if _cap_over(hi) else 0) + sum(1 for _r in by_sido if _cap_over(_r.get("max")))
    cap_line = statutory_caps.cap_line_html(cap_meta, "해당 지역") if cap_meta else ""
    cap_note = (" " + statutory_caps.table_cap_note(cap_meta, "지역", over_count)) if cap_meta else ""
    table = f"""{cap_line}<div class="table-wrap ic-table ic-rows">
      <table>
        <caption class="sr-only">{esc(cap)}</caption>
        <thead><tr><th scope="col">지역</th><th scope="col">{'대표값' if var_item else '중간값'}</th>{'' if var_item else '<th scope="col">평균</th>'}<th scope="col">신고 최저~최고</th><th scope="col">{'전국 대표값 대비' if var_item else '전국 중간값 대비'}</th><th scope="col" title="{esc(head_title)}">신고 의료기관</th></tr></thead>
        <tbody>
        {''.join(rows)}
        </tbody>
      </table>
    </div>"""
    scope = ('<p class="ic-scope"><strong>‘신고 의료기관’ 집계 범위</strong> 병원급 이상(의원급 제외) · '
             '해당 항목 신고가 확인된 요양기관 식별코드(<code>ykiho</code>) 기준 고유 기관 수. '
             '‘N건’은 복수 코드를 포함한 신고 건수. '
             f'병원별 신고 가격 자료(신고 가격 적용일 {esc(m["adt_min"])} ~ {esc(m["adt_max"])}, 병원마다 다름)에서 집계.</p>')
    if base_note is None:
        if var_item:
            base_note = ("신고 자료가 없는 지역은 표에 나오지 않습니다. 이 항목은 여러 코드(재료·제품·백신·렌즈)로 나뉘어, "
                         "지역·종별 대표값은 그 지역·종별에서 공개된 코드별 중간값의 중앙값이고 신고 최저~최고는 "
                         "코드별 신고값 전체의 최저·최고입니다. ‘전국 대표값 대비’는 그 지역·종별 대표값을 "
                         "코드별 전국 중간값의 중앙값(전국 대표값)과 비교한 값입니다. 코드를 합친 통합 평균은 표시하지 않습니다.")
        else:
            base_note = ("신고 자료가 없는 지역은 표에 나오지 않습니다. 평균은 비싼 병원의 영향을 받기 쉬워, "
                         "판단은 중간값을 기준으로 하세요.")
    ss = small_sample_stats(items_all)
    if small_sidos:
        item_part = f"이 항목의 ‘표본 적음’ 지역: {', '.join(small_sidos)}."
    else:
        item_part = f"이 항목은 신고 의료기관이 {SMALL_SAMPLE_MAX}곳 이하인 지역이 없습니다."
    note = (f"{base_note} ‘전남광주’는 2026년 7월 1일 전남광주통합특별시(약칭 광주특별시) 출범에 따라 전남과 광주가 한 행으로 표시됩니다. "
            f"{item_part} {small_sample_note(ss)} "
            f"이 수는 병원별 신고 가격 자료(수집일 {esc(m.get('collected', ''))})의 신고 시점 기준이라 "
            f"통계 기준일({dot(std)})의 심평원 공개 통계와 모집단 시점이 다를 수 있습니다.{cap_note}")
    return table, scope, note


def hosp_section(item: dict, data: dict | None, converted: bool = False, p3_step: str | None = None) -> str:
    """항목 페이지의 '병원별 신고 가격' 섹션(필터 칩·카드 틀·안내문). 카드는 hosp.js 가 그린다."""
    if not data or not data.get("rows") or not data.get("hosp"):
        return ""
    slug = data["slug"]
    name = item["name"]
    m = hosp_meta(data)
    present = set(data["sido"])
    # 시·도 선택지는 사이트 공통 순서(서울 … 제주)로, 데이터에 있는 것만 둔다.
    sido_order = [s for s in NP_REGIONS if s in present] + [s for s in data["sido"] if s not in NP_REGIONS]
    sido_opts = "".join(f'<option value="{esc(s)}">{esc(s)}</option>' for s in sido_order)
    cl_opts = "".join(f'<option value="{esc(c)}">{esc(c)}</option>' for c in data["cl"])

    multi = m["multi"]
    cap_meta = statutory_caps.by_slug(slug)
    cap_attrs = ""
    cap_summary_html = ""
    if cap_meta:
        cap_val = cap_meta["cap"]
        rows_data = data.get("rows") or []
        over_rows = [r for r in rows_data if isinstance(r[3], int) and r[3] > cap_val]
        over_min = [r for r in rows_data if isinstance(r[2], int) and r[2] > cap_val]
        over_hosp = len({r[0] for r in over_rows})
        reg = statutory_caps.regulation()
        notice = reg["notice_text"]
        cap_attrs = (f' data-hp-cap="{cap_val}" data-hp-cap-over="{len(over_rows)}"'
                     f' data-hp-cap-over-min="{len(over_min)}" data-hp-cap-over-hosp="{over_hosp}"'
                     f' data-hp-cap-notice="{esc(notice)}" data-hp-badge="{esc(reg["badge_text"])}"'
                     f' data-hp-badge-title="{esc(reg["badge_title"])}"'
                     f' data-hp-name="{esc(cap_meta["schedule_name"])}"')
        cap_summary_html = (
            f'\n  <p class="ic-sub hp-cap-summary">이 항목은 {esc(reg["notice_no"])} 별표 연번 '
            f'{cap_meta["schedule_no"]} ‘{esc(cap_meta["schedule_name"])}’의 상한 '
            f'{statutory_caps.won(cap_val)}이 적용되는 제증명 항목입니다. '
            f'병원급 이상 {m["hospitals"]:,}곳이 신고한 {m["rows"]:,}건 중 '
            f'{len(over_rows)}건({over_hosp}곳)의 신고 최고액이 고시 상한 '
            f'{statutory_caps.won(cap_val)}을 초과합니다. 해당 카드에는 ‘확인 필요’를 표시했습니다. '
            f'{esc(notice)}</p>')
    code_field = ""
    if multi:
        copts = "".join(
            f'<option value="{i}" title="{esc(c[2])} ({esc(c[0])})">{esc(c[1])}</option>'
            for i, c in enumerate(data["codes"]))
        code_field = f"""
    <div class="hp-pill hp-pill--code">
      <label for="hp-code">세부 항목</label>
      <select id="hp-code"><option value="">전체</option>{copts}</select>
    </div>"""

    card_note = ("병원 1곳(요양기관 식별코드 ykiho 기준)당 카드 1개로 묶어 "
                 + ("재료·세부 항목이 여러 개인 병원은 카드 안에 항목별 신고 가격을 모두 표시합니다. " if multi else ""))
    if converted:
        intro = (
            "도수치료는 2026년 7월 1일부터 관리급여입니다. 아래 목록은 관리급여 전환(2026-07-01) 이후에도 "
            "심평원 비급여진료비정보에 공개·갱신 중인 병원 신고 비급여 가격으로, "
            "급여가 적용되는 진료의 본인부담금(43,850원 × 95% ≈ 41,650원)과 직접 비교하는 값이 아닙니다. 비질환 목적 등 비급여로 받는 경우에만 참고하세요. "
            f"병원급 이상 의료기관 {m['hospitals']:,}곳(요양기관 식별코드 ykiho 기준)이 신고한 {m['rows']:,}건을 시·도 → 시군구 → 병원명 "
            f"가나다순 카드로 정리했으며, {card_note}{HOSP_CAUTION}")
    else:
        intro = (
            f"건강보험심사평가원이 공개한 병원별 비급여 진료비 신고 자료입니다. 병원급 이상 의료기관 "
            f"{m['hospitals']:,}곳(요양기관 식별코드 ykiho 기준)이 신고한 {m['rows']:,}건을 시·도 → 시군구 → 병원명 가나다순 카드로 정리했습니다. "
            f"{card_note}순위·추천이 아니며 병원별 신고 가격을 그대로 보여 줍니다. {HOSP_CAUTION}")

    zero_note = ""
    if m["zero"]:
        zero_note = (f" 이 항목에서 0원으로 신고된 {m['zero']}건은 무료를 뜻하지 않을 수 있어 "
                     "금액 대신 ‘병원 확인 필요’로 표시했습니다.")

    if p3_step:
        hosp_head = (f'<div class="p3-head"><span class="p3-n" aria-hidden="true">{p3_step}</span> '
                     f'<h2 id="hosp-title">병원별 신고 가격 확인</h2></div>')
    else:
        hosp_head = '<h2 id="hosp-title">병원별 신고 가격</h2>'
    return f"""<section class="wrap ic-sec hp-sec" id="hosp" aria-labelledby="hosp-title" data-hp-src="../data/hosp/{esc(slug)}.json" data-hp-rows="{m['rows']}" data-hp-hospitals="{m['hospitals']}" data-hp-codes="{m['codes']}" data-hp-link-status="../data/link-status.json"{cap_attrs}>
  {hosp_head}
  <p class="ic-sub">{esc(intro)}</p>{cap_summary_html}
  <p class="ic-sub hp-source">출처: 건강보험심사평가원 비급여 진료비 공개 자료 · 공공누리 제1유형(출처표시) · 신고 가격 적용일 {esc(m['adt_min'])} ~ {esc(m['adt_max'])} (병원마다 다름) · 수집일 {esc(m.get('collected', ''))}</p>
  <div class="hp-controls" role="search" aria-label="병원별 가격 필터">
    <div class="hp-pill">
      <label for="hp-sido">시·도</label>
      <select id="hp-sido"><option value="">전체</option>{sido_opts}</select>
    </div>
    <div class="hp-pill hp-pill--sggu">
      <label for="hp-sggu">시군구</label>
      <select id="hp-sggu" aria-describedby="hp-sggu-hint"><option value="">전체</option></select>
    </div>
    <div class="hp-pill">
      <label for="hp-cl">종별</label>
      <select id="hp-cl"><option value="">전체</option>{cl_opts}</select>
    </div>{code_field}
    <div class="hp-pill hp-pill--q">
      <label for="hp-q">병원명 검색</label>
      <input id="hp-q" type="search" autocomplete="off" spellcheck="false" maxlength="60" enterkeyhint="search" placeholder="예: 서울대학교병원">
    </div>
    <button type="button" class="hp-reset" id="hp-reset">초기화</button>
  </div>
  <p class="hp-sggu-hint" id="hp-sggu-hint">시·도를 고르면 그 지역의 시군구만 고를 수 있습니다(예: 인천 → 검단구).</p>
  <div class="hp-bar">
    <p class="hp-status" id="hp-status" role="status" aria-live="polite">병원별 자료를 불러오는 중…</p>
    <span class="hp-order">시·도 → 시군구 → 병원명 가나다순 · <span class="sr-only">{esc(name)} 병원별 비급여 신고 가격, 신고 가격 적용일 {esc(m['adt_min'])}~{esc(m['adt_max'])}</span>순위·추천 아님</span>
  </div>
  <div class="hp-cards" id="hp-rows"><p class="hp-loading">병원별 자료를 불러오는 중…</p></div>
  <div class="hp-more-wrap">
    <button type="button" class="hp-more" id="hp-more" hidden>더 보기</button>
  </div>
  <p class="table-note hp-note">신고 가격은 병원이 심평원에 신고한 최저~최고 금액이고, 한 금액이면 하나로 표시합니다. 카드는 요양기관 식별코드(ykiho) 기준으로 병원 1곳당 1개이며, 재료·세부 항목이 여러 개면 카드 안에 항목별 신고 가격을 나열합니다(신고 건수는 원자료 그대로). 카드 순서는 시·도 → 시군구 → 병원명 가나다순이며 가격순 정렬·추천·평점은 없습니다. 병원명 옆 링크는 심평원 원자료에 등록된 http/https 주소가 있을 때만 표시하고, 주소 경로에 따라 ‘병원 공식 홈페이지’·‘비급여 고지 페이지’·‘심평원 공개 정보’로 구분합니다.{zero_note}</p>
  <p class="ic-links-inline hp-verify">의원급 의료기관은 이 자료에 없습니다. 의원·치과의원·한의원 가격은 심평원 공식 <a href="{HOSP_VERIFY_URL}" target="_blank" rel="noopener noreferrer">‘병·의원으로 조회하기’</a>에서 확인하세요. · <a href="../methodology.html">산출 기준</a></p>
  <noscript><p class="hp-noscript">병원별 가격 목록은 브라우저에서 자바스크립트로 불러옵니다. 자바스크립트를 켜거나 위 심평원 공식 조회에서 확인하세요.</p></noscript>
</section>
<script src="../assets/hosp.js" defer></script>"""


def converted_item_page(item: dict, items: list[dict], row: dict) -> str:
    """2026-07-01 관리급여로 전환된 항목(도수치료) 전용 페이지.

    비급여 가격 비교 위젯을 두지 않고, 전환 고지 3문단을 먼저 보여 준 뒤 기존 신고 통계는
    접어서 참고자료로만 남긴다.
    """
    slug = item.get("slug") or item["id"]
    next_html = np_next_markup(row) if slug in PILOT else ""
    np_script_html = NP_NEXT_SCRIPT if slug in PILOT else ""
    hosp_c_data = load_hosp(slug)
    hm_c = hosp_meta(hosp_c_data) if hosp_c_data else {"rows": 0, "hospitals": 0, "adt_min": "", "adt_max": "", "collected": ""}
    tabs_c = item_tabs(hm_c["rows"], converted=True)
    hosp_html = hosp_section(item, hosp_c_data, converted=True)
    url = f"{SITE_URL}/items/{slug}.html"
    s = item["stats"]
    std = item.get("standard_date") or ""
    by_sido = item.get("by_sido") or []
    by_cl = item.get("by_cl") or []
    median, avg, lo, hi = s.get("median"), s.get("avg"), s.get("min"), s.get("max")
    name = item["name"]
    info = CONVERTED_INFO[item["id"]]
    title, desc = info["title"], info["desc"]

    faqs = [
        ("도수치료는 이제 건강보험이 되나요?",
         "2026년 7월 1일부터 도수치료는 건강보험이 적용되는 관리급여입니다. 1회 수가는 43,850원이고 "
         "본인부담률은 95%입니다. 급여 인정 기준은 1일 1회·주 2회, 연 15회이며, 예외 사유가 인정되면 "
         "연 24회까지 적용됩니다."),
        (f"그럼 이 페이지의 {won(median)}은 무엇인가요?",
         f"심평원 비급여진료비정보의 도수치료 비급여 신고 통계로, 통계 기준일(적용시작일, stdDate)은 {dot(std)}입니다. "
         "2026년 7월 1일 관리급여 전환 이후에도 심평원 비급여진료비정보에 공개·갱신 중인 신고 자료이며, "
         "지금 급여로 받을 때의 본인부담금(1회 수가 43,850원 × 95% ≈ 41,650원)과 직접 비교하는 값이 아닙니다. "
         "참고자료로만 봐 주세요."),
        ("비급여로 받는 도수치료는 언제인가요?",
         "미용·체형 관리처럼 질환 치료가 아닌 목적의 도수치료는 비급여로 남습니다. 비급여로 받는 경우 "
         "가격은 병원이 정해 고지하며, 이 사이트의 통계와 다를 수 있습니다."),
    ]

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebPage",
                "@id": url + "#webpage",
                "url": url,
                "name": title,
                "description": desc,
                "inLanguage": "ko-KR",
                "datePublished": std,
                "dateModified": std,
                "isPartOf": {"@type": "WebSite", "name": BRAND, "url": SITE_URL + "/"},
                "about": {"@type": "MedicalProcedure", "name": name},
            },
            {
                "@type": "Dataset",
                "name": f"{name} 비급여 진료비 지역·종별 통계 (2026)",
                "description": (
                    f"2026년 7월 1일 관리급여 전환 이후에도 건강보험심사평가원 비급여진료비정보에 공개·갱신 중인 "
                    f"병원급 이상 의료기관의 {name} 비급여 진료비 지역({len(by_sido)}개 시·도)·종별(상급종합·종합병원·병원) "
                    f"중간값·평균·최저·최고. 통계 기준일(stdDate) {std}. 항목 페이지에는 신고 가격 적용일 {hm_c['adt_min']}~{hm_c['adt_max']} 기준 병원별 신고 가격도 표시합니다."
                ),
                "creator": {"@type": "Organization", "name": "건강보험심사평가원"},
                "isBasedOn": "https://www.data.go.kr/data/15001700/openapi.do",
                "license": "https://www.kogl.or.kr/info/licenseType1.do",
                "spatialCoverage": "대한민국",
                "temporalCoverage": std,
                "inLanguage": "ko-KR",
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {"@type": "Question", "name": q,
                     "acceptedAnswer": {"@type": "Answer", "text": a}}
                    for q, a in faqs
                ],
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
                    {"@type": "ListItem", "position": 2, "name": "비급여 항목", "item": SITE_URL + "/#item-pages"},
                    {"@type": "ListItem", "position": 3, "name": name, "item": url},
                ],
            },
        ],
    }

    # 참고자료 — 관리급여 전환 이후 공개·갱신 중인 비급여 신고 통계(접어 둔다)
    sido_table, sido_scope, sido_note = sido_table_html(
        item, hosp_c_data, items, converted=True,
        base_note="신고 자료가 없는 지역은 표에 나오지 않습니다. 관리급여 전환(2026-07-01) 이후에도 심평원 비급여진료비정보에 공개·갱신 중인 신고값이며, 지금은 급여 기준이 적용됩니다.")
    if by_cl:
        crows = "".join(f"""<tr>
        <th scope="row">{esc(r['cl'])}</th>
        <td class="num med"><b>{won(r['median'])}</b></td>
        <td class="num" data-label="평균">{won(r.get('avg'))}</td>
        <td class="num range" data-label="신고">{_range_text(r.get('min'), r.get('max'))}</td>
        <td class="num" data-label="전국 대비">{pct(r['median'], median)}</td>
      </tr>""" for r in by_cl)
        cl_block = f"""<div class="table-wrap ic-table ic-rows ic-rows--plain">
        <table>
          <caption class="sr-only">{name} 병원 종별 중간값·평균·신고 범위 (관리급여 전환 이후 공개·갱신 중인 비급여 신고값 · 통계 기준일 {dot(std)})</caption>
          <thead><tr><th scope="col">종별</th><th scope="col">중간값</th><th scope="col">평균</th><th scope="col">신고 최저~최고</th><th scope="col">전국 중간값 대비</th></tr></thead>
          <tbody>{crows}</tbody>
        </table>
      </div>"""
    else:
        cl_block = ""

    faq_html = "".join(
        f'<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faqs)
    related = [it for it in items if it["category"] == item["category"] and it["id"] != item["id"]]
    related_html = "".join(
        f'<a class="ic-rel-link" href="{esc(it.get("slug") or it["id"])}.html">{esc(it["name"])}'
        f'<span>{home_price_label(it)}</span></a>' for it in related[:6])
    related_block = (f'<div>\n        <h3>같은 분류 항목</h3>\n'
                     f'        <div class="ic-rel-list">{related_html}</div>\n      </div>') if related else ""
    guides_html = "".join(
        f'<a class="ic-rel-link" href="../guides/{g}.html">{esc(t)}<span>가이드</span></a>'
        for g, t in (("physical-therapy-cost", "체외충격파·도수치료 2026 — 관리급여 전환과 회차권"),
                     ("insurance-claim", "비급여 진료비, 실손보험으로 돌려받는 방법"),
                     ("hospital-type-price", "비급여 진료비, 병원 종별·지역별로 왜 다를까")))

    return head(title, desc, url, "../", "article", ld, tabs=tabs_c) + f"""
<main id="main">
  <nav class="ic-crumb wrap" aria-label="위치">
    <a href="../">홈</a><span aria-hidden="true">›</span>
    <a href="../#item-pages">비급여 항목</a><span aria-hidden="true">›</span>
    <span aria-current="page">{esc(name)}</span>
  </nav>

  <section class="ic-hero wrap" id="summary">
    <p class="eyebrow"><span class="eb-badge">2026. 7. 1. 관리급여 전환</span><span>급여 기준 안내</span></p>
    <h1>{esc(info['h1'])}</h1>
    <p class="hero-meta">
      <span>분류 <b>{esc(item['category'])}</b></span>
      <span>기준 <b>{esc(item.get('unit') or '1회')}</b></span>
      <span class="opt">공개 코드 <b>{len(item.get('codes') or [])}개</b></span>
      <a href="../methodology.html">산출 기준</a>
    </p>
    <p class="lede np-lead">{esc(row['lead'])}</p>
  </section>

  <section class="wrap ic-sec" aria-labelledby="notice-title" id="cond">
    <h2 id="notice-title">2026년 7월 1일부터 관리급여입니다</h2>
    <div class="ic-note-box ic-notice">
      <p><strong>급여 전환.</strong> 도수치료는 2026년 7월 1일부터 건강보험이 적용되는 관리급여로 바뀌었습니다.
        기준은 <strong>1회 수가 43,850원·본인부담률 95%</strong>이며, 본인부담금은 43,850원 × 95% ≈ 41,650원입니다(절사 기준에 따라 조금 다를 수 있음).</p>
      <p><strong>인정 기준.</strong> 1일 1회·주 2회, 연 15회입니다. 예외 사유가 인정되면 연 24회까지 적용됩니다.
        미용·체형 관리처럼 질환 치료가 아닌 목적의 도수치료만 비급여로 남습니다.</p>
      <p><strong>이 페이지의 가격 비교.</strong> 비급여 가격 비교 기능은 중단했습니다.
        아래에 접어 둔 통계는 관리급여 전환(2026-07-01) 이후에도 심평원 비급여진료비정보에 공개·갱신 중인 신고 자료로,
        지금 급여로 받을 때의 본인부담금(43,850원 × 95% ≈ 41,650원)과 직접 비교하는 값이 아닙니다.
        실제 부담은 진료 내용과 병원 청구에 따르므로 원무과에 확인하세요.</p>
    </div>
    <p class="table-note">근거: 보건복지부 2026년 7월 1일 정책뉴스 · 건강보험심사평가원 「도수치료 급여기준 Q&amp;A」.
      급여 적용 여부와 본인부담금은 진단과 청구 내용에 따라 달라질 수 있습니다.</p>
  </section>

  {next_html}

  <section class="wrap ic-sec" aria-labelledby="ref-title">
    <h2 id="ref-title">참고자료 — 관리급여 전환 이후 공개·갱신 중인 비급여 신고 통계</h2>
    <p class="ic-sub">관리급여 전환(2026-07-01) 이후에도 심평원 비급여진료비정보에 공개·갱신 중인 병원 신고 자료입니다. 통계 기준일 {dot(std)}, 신고 가격 적용일 {esc(hm_c['adt_min'])}~{esc(hm_c['adt_max'])}. 급여 본인부담금(43,850원 × 95% ≈ 41,650원)과 직접 비교하는 값이 아닙니다.</p>
    <details class="ic-doc" id="ref-stats">
      <summary>관리급여 전환 이후 공개·갱신 중인 비급여 신고 통계 펼쳐 보기 (전국·시·도·종별)</summary>
      <div class="ic-nums" aria-label="비급여 신고 전국 수치">
        <div class="ic-num">
          <span class="label">전국 최저 (신고)</span>
          <strong class="value">{won(lo)}</strong>
          <span class="hint">병원이 신고한 값 중 가장 낮음</span>
        </div>
        <div class="ic-num is-key">
          <span class="label">전국 중간값 (비급여 신고)</span>
          <strong class="value">{won(median)}</strong>
          <span class="hint">병원을 가격순으로 세웠을 때 중앙에 오는 값</span>
        </div>
        <div class="ic-num">
          <span class="label">전국 최고 (신고)</span>
          <strong class="value">{won(hi)}</strong>
          <span class="hint">병원이 신고한 값 중 가장 높음</span>
        </div>
      </div>
      <p class="ic-stamp">통계 기준일 {dot(std)} · 병원급 이상 신고값 · 전국 평균 {won(avg)} · 최근 수정 {dot(rev_for(f"items/{slug}.html"))}</p>
      {dates_strip(std, hm_c)}

      <h3>시·도별 중간값</h3>
      {sido_scope}
      {sido_table}
      <p class="table-note">{sido_note}</p>

      <h3>병원 종별 중간값</h3>
      {cl_block}
    </details>
  </section>

  {hosp_html}

  <section class="wrap ic-sec" aria-labelledby="faq-title">
    <h2 id="faq-title">{esc(name)} 자주 묻는 질문</h2>
    <div class="faq">{faq_html}</div>
  </section>

  <section class="wrap ic-sec" aria-labelledby="src-title">
    <h2 id="src-title">자료 출처와 기준일</h2>
    <dl class="ic-src">
      <div><dt>급여 기준</dt><dd>2026년 7월 1일 시행 — 1회 수가 43,850원 · 본인부담률 95% · 1일 1회·주 2회·연 15회(예외 24회) · 비질환 목적은 비급여</dd></div>
      <div><dt>출처</dt><dd>보건복지부 정책뉴스(2026-07-01) · 건강보험심사평가원 「도수치료 급여기준 Q&amp;A」 · 심평원 「비급여진료비정보」</dd></div>
      <div><dt>통계 기준일</dt><dd>{dot(std)} (심평원 비급여진료비정보 공개 통계의 적용시작일, <code>stdDate</code>)</dd></div>
      <div><dt>신고 가격 적용일</dt><dd>{esc(hm_c['adt_min'])} ~ {esc(hm_c['adt_max'])} (병원마다 다름 · 병원별 신고 가격 표의 <code>adtFrDd</code>)</dd></div>
      <div><dt>수집일</dt><dd>{esc(hm_c['collected'])} (원자료를 받아 이 사이트에 반영한 날)</dd></div>
      <div><dt>공식 항목명</dt><dd>{esc(item.get('official_name') or name)}</dd></div>
      <div><dt>이용 조건</dt><dd>공공누리 제1유형(출처표시) · 표시 금액은 고지의 효력이 없으며 실제 금액은 해당 병원 고지가 우선합니다</dd></div>
      <div><dt>계산 방식</dt><dd>심평원 공개 전국 통계(중간값·평균·전국 신고 최저·최고)를 그대로 표시(관리급여 전환 이후 공개·갱신 중인 비급여 신고값)</dd></div>
    </dl>
    <p class="ic-links-inline"><a href="../methodology.html">산출 기준 자세히 보기</a> ·
      <a href="../corrections.html">오류 정정 요청</a></p>
  </section>

  <section class="wrap ic-sec" aria-labelledby="rel-title">
    <h2 id="rel-title">함께 보면 좋은 자료</h2>
    <div class="ic-rel">
      <div>
        <h3>가이드</h3>
        <div class="ic-rel-list">{guides_html}</div>
      </div>
      {related_block}
    </div>
  </section>
</main>
{np_script_html}
""" + footer("../")


def item_page(item: dict, items: list[dict], row: dict) -> str:
    if item["id"] in CONVERTED_INFO:
        return converted_item_page(item, items, row)
    slug = item.get("slug") or item["id"]
    is_pilot = slug in PILOT
    p3 = slug in P3_PILOT_SLUGS
    cap_meta = statutory_caps.by_slug(slug)
    cap_reg = statutory_caps.regulation() if cap_meta else None
    next_html = np_next_markup(row, p3=p3, hira_id=(not p3)) if is_pilot else ""
    np_script_html = NP_NEXT_SCRIPT if is_pilot else ""
    hosp_data = load_hosp(slug)
    hosp_html = hosp_section(item, hosp_data, p3_step="②" if p3 else None)
    hm = hosp_meta(hosp_data) if hosp_data else {"rows": 0, "hospitals": 0, "adt_min": "", "adt_max": "", "collected": ""}
    tabs_html = p3_tabs(hm["rows"]) if p3 else item_tabs(hm["rows"])
    hosp_cap = (f'<span title="병원급 이상 · 요양기관 식별코드(ykiho) 기준 고유 기관 수 · 복수 코드 포함 신고 건수">'
                f'병원급 이상 {hm["hospitals"]:,}곳(ykiho) · 신고 {hm["rows"]:,}건</span>') if hm["rows"] else ""
    lead_html = f'<p class="lede np-lead">{esc(row["lead"])}</p>'
    url = f"{SITE_URL}/items/{slug}.html"
    s = item["stats"]
    std = item.get("standard_date") or ""
    by_sido = item.get("by_sido") or []
    by_cl = item.get("by_cl") or []
    variants = item.get("variants") or []

    name = item["name"]
    median = s.get("median")
    avg = s.get("avg")
    lo = s.get("min")
    hi = s.get("max")
    cap_over = bool(cap_meta and isinstance(hi, int) and hi > cap_meta["cap"])

    range_html = ""
    if isinstance(lo, int) and isinstance(hi, int) and isinstance(median, int) and hi > lo and lo <= median <= hi:
        pos = (median - lo) / (hi - lo) * 100.0
        range_html = (f'<div class="ic-range" aria-hidden="true"><div class="ic-range-track">'
                      f'<span class="ic-range-fill" style="width:{pos:.1f}%"></span>'
                      f'<span class="ic-range-dot" style="left:{pos:.1f}%"></span></div></div>')

    title = item_title(item)
    # P4: <meta description>·og:description·JSON-LD WebPage.description 을 같은 새 문구로 맞춘다.
    #      승인 범위 밖 항목은 item_meta_desc() == item_desc() 라 출력이 바뀌지 않는다.
    desc = item_meta_desc(item)

    faqs = build_faqs(item, items)
    # P3-B(2027-01-03): 유입 기회 항목 4개에만 항목별 고유 섹션을 FAQ 앞에 더한다(나머지 항목은 빈 문자열).
    p3b_html = p3b_sections(slug, item, items) if slug in P3B_SLUGS else ""    # 같은 분류 항목만 보여 준다. 없으면 섹션을 숨긴다(다른 분류로 억지로 채우지 않는다).
    related = [it for it in items if it["category"] == item["category"] and it["id"] != item["id"]]

    guide_links = list(GUIDES.get(item["category"], ["nonpay-basics", "insurance-claim"]))
    # 종별·지역 차이를 다루는 가이드로 항목 페이지에서 직접 연결한다(P2 내부 링크).
    if item["category"] in ("영상검사", "재활·물리치료") and "hospital-type-price" not in guide_links:
        guide_links.append("hospital-type-price")
    guide_titles = {
        "physical-therapy-cost": "체외충격파·도수치료, 관리급여 전환과 회차권",
        "mri-cost-guide": "MRI 비용 2026 — 뇌·허리 중간값 비교",
        "ultrasound-guide": "초음파 검사비, 종류별로 어떻게 다른가",
        "endoscopy-sedation-guide": "수면내시경, 진정관리료는 무엇인가",
        "checkup-nonpay": "건강검진에서 비급여로 나오는 항목",
        "dental-implant-cost": "임플란트·크라운, 견적서에서 확인할 것",
        "nonpay-basics": "비급여·선택진료·전액본인부담, 뭐가 다른가요",
        "hospital-room-cost": "상급병실료, 하루 차액이 총액이 되는 순간",
        "hospital-type-price": "비급여 진료비, 병원 종별·지역별로 왜 다를까",
        "vaccine-cost": "예방접종 비용, 국가지원과 비급여 구분",
        "medical-certificate-cost": "진단서·제증명 수수료, 무엇에 따라 달라지나",
        "insurance-claim": "비급여 진료비, 실손보험으로 돌려받는 방법",
    }

    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebPage",
                "@id": url + "#webpage",
                "url": url,
                "name": title,
                "description": desc,
                "inLanguage": "ko-KR",
                "datePublished": std,
                "dateModified": std,
                "isPartOf": {"@type": "WebSite", "name": BRAND, "url": SITE_URL + "/"},
                "about": {"@type": "MedicalTest" if item["category"] in ("영상검사", "내시경·검사") else "MedicalProcedure",
                           "name": name},
            },
            {
                "@type": "Dataset",
                "name": f"{name} 비급여 진료비 지역·종별 통계 (2026)",
                "description": (
                    (f"건강보험심사평가원이 공개한 병원급 이상 의료기관의 {name} 비급여 진료비 "
                     f"지역({len(by_sido)}개 시·도)·종별(상급종합·종합병원·병원) 대표값(코드별 중간값의 중앙값)·신고 최저~최고와 "
                     f"코드별 전국 중간값·코드별 평균."
                     if is_variant(item) else
                     f"건강보험심사평가원이 공개한 병원급 이상 의료기관의 {name} 비급여 진료비 "
                     f"지역({len(by_sido)}개 시·도)·종별(상급종합·종합병원·병원) 중간값·평균·최저·최고.")
                    + (f" 항목 페이지에는 신고 가격 적용일 {hm['adt_min']}~{hm['adt_max']} 기준 병원별 신고 가격(병원급 이상)도 표시합니다."
                       if hosp_data else "")
                ),
                "creator": {"@type": "Organization", "name": "건강보험심사평가원"},
                "isBasedOn": "https://www.data.go.kr/data/15001700/openapi.do",
                "license": "https://www.kogl.or.kr/info/licenseType1.do",
                "spatialCoverage": "대한민국",
                "temporalCoverage": std,
                "inLanguage": "ko-KR",
            },
            {
                "@type": "FAQPage",
                "mainEntity": [
                    {"@type": "Question", "name": q,
                     "acceptedAnswer": {"@type": "Answer", "text": a}}
                    for q, a in faqs
                ],
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
                    {"@type": "ListItem", "position": 2, "name": "비급여 항목", "item": SITE_URL + "/#item-pages"},
                    {"@type": "ListItem", "position": 3, "name": name, "item": url},
                ],
            },
        ],
    }

    # ── 시·도 표 ──
    # 다중 코드 항목은 코드를 합친 통합 평균이 의미를 갖지 않으므로 평균 열 자체를 두지 않는다.
    var_item = is_variant(item)
    sido_table, sido_scope, sido_note = sido_table_html(item, hosp_data, items)

    # ── 종별 표 ──
    cl_cap_over = 0
    if by_cl:
        crows = []
        for r in by_cl:
            r_over = bool(cap_meta and isinstance(r.get("max"), int) and r["max"] > cap_meta["cap"])
            if r_over:
                cl_cap_over += 1
            crows.append(f"""<tr>
      <th scope="row">{esc(r['cl'])}</th>
      <td class="num med"><b>{won(r['median'])}</b></td>
      {'' if var_item else f'<td class="num" data-label="평균">{won(r.get("avg"))}</td>'}
      <td class="num range{' has-cap' if r_over else ''}" data-label="신고">{_range_text(r.get('min'), r.get('max'))}{(' ' + statutory_caps.badge_html()) if r_over else ''}</td>
      <td class="num" data-label="전국 대비">{pct(r['median'], median)}</td>
    </tr>""")
        cl_table = f"""<div class="table-wrap ic-table ic-rows ic-rows--plain">
      <table>
        <caption class="sr-only">{name} 병원 종별 {'대표값(코드별 중간값의 중앙값)·신고 범위' if var_item else '중간값·평균·신고 범위'}</caption>
        <thead><tr><th scope="col">종별</th><th scope="col">{'대표값' if var_item else '중간값'}</th>{'' if var_item else '<th scope="col">평균</th>'}<th scope="col">신고 최저~최고</th><th scope="col">{'전국 대표값 대비' if var_item else '전국 중간값 대비'}</th></tr></thead>
        <tbody>{''.join(crows)}</tbody>
      </table>
    </div>"""
        if cap_meta:
            cl_table = (statutory_caps.cap_line_html(cap_meta, "해당 종별") + cl_table +
                        '<p class="table-note cl-cap-note">' +
                        statutory_caps.table_cap_note(cap_meta, "종별", cl_cap_over) + '</p>')
    else:
        cl_table = ('<p class="ic-note-box">이 항목은 심평원이 병원 종별 구분 없이 전체 값만 공개해 '
                    '종별 표를 제공하지 않습니다.</p>')

    # ── 재료·제품별 표 ──
    variant_block = ""
    if variants:
        v_open = ('<section class="p3-sublock" aria-labelledby="v-title">' if p3
                  else '<section class="wrap ic-sec" aria-labelledby="v-title">')
        v_kind = VAR_KIND.get(item["id"], "제품·재료")
        v_heading = (f'<h3 class="p3-sub-h" id="v-title">{v_kind}별 전국 중간값</h3>' if p3
                     else f'<h2 id="v-title">{v_kind}별 전국 중간값</h2>')
        vrows = "".join(
            f"""<tr><th scope="row">{esc(v['name'])}</th><td class="num med">{won(v['median'])}</td>
            <td class="num" data-label="평균">{won(v.get('avg'))}</td>
            <td class="num range" data-label="신고">{_range_text(v.get('min'), v.get('max'))}</td></tr>"""
            for v in variants
        )
        variant_block = f"""{v_open}
      {v_heading}
      <p class="ic-sub">한 항목이 여러 코드로 나뉠 때 코드별 전국 값을 그대로 보여 줍니다. 전국 대표값과 지역·종별 대표값은 코드별 중간값의 중앙값이고, 지역·종별 대표값은 ‘{v_kind}별 전국 중간값’이 아니라 그 지역·종별에서 공개된 코드별 중간값의 중앙값입니다. 전국 신고 최저~최고는 코드별 신고값 전체의 최저·최고입니다. 표의 ‘코드별 평균’은 그 코드의 전국 평균이며, 코드를 합친 통합 평균은 표시하지 않습니다.</p>
      <div class="table-wrap ic-table ic-rows ic-rows--plain">
        <table>
          <caption class="sr-only">{name} 코드별 전국 중간값·평균·전국 신고 범위</caption>
          <thead><tr><th scope="col">구분</th><th scope="col">코드별 전국 중간값</th><th scope="col">코드별 평균</th><th scope="col">코드별 전국 신고 최저~최고</th></tr></thead>
          <tbody>{vrows}</tbody>
        </table>
      </div>
    </section>"""
    # 다중 코드 항목은 제품·재료별 표를 요약 카드 바로 아래로 올린다(대표값의 근거를 첫 화면에서 보여 준다).
    variant_at_top = bool(variants) and var_item
    variant_top = variant_block if variant_at_top else ""
    variant_late = "" if variant_at_top else variant_block
    rep_note = (f" · 대표값 = 코드별 신고 중간값의 중앙값({len(variants)}개 코드)"
                if var_item else "")
    # 카드 힌트: 다중 코드 항목은 ‘중앙에 오는 값’이 아니라 코드 중앙값이다.
    key_hint = (f"{VAR_KIND.get(item['id'], '제품·재료')}별 전국 중간값 {len(variants)}개의 중앙값"
                if var_item else "병원을 가격순으로 세웠을 때 중앙에 오는 값")
    stamp_avg = "" if var_item else f" · 전국 평균 {won(avg)}"
    var_kind = VAR_KIND.get(item["id"], "제품·재료")
    if var_item:
        h1_text = f"{name} 비급여 진료비 — 2026년 {var_kind}별 중간값의 대표값"
        key_label = "전국 대표값 (기준)"
        lo_hint = "코드별 신고 최저값 중 가장 낮음"
        hi_hint = "코드별 신고 최고값 중 가장 높음"
        sido_heading = f"{len(by_sido)}개 시·도별 대표값"
        sido_sub = ("같은 항목을 지역별로 세운 표입니다. 막대는 지역 간 차이를 보여 줍니다. "
                    f"이 항목은 코드가 여러 개라 ‘시·도 대표값’은 그 지역에서 공개된 코드별 중간값의 중앙값이며, "
                    f"‘{var_kind}별 전국 중간값’(코드별 전국 값 {len(variants)}개)과는 계산 범위가 다릅니다. "
                    "‘전국 대표값 대비’ 열은 그 지역 대표값을 코드별 전국 중간값의 중앙값(전국 대표값)과 비교한 값입니다. "
                    "심평원이 값을 공개한 지역만 표시합니다.")
        cl_heading = "병원 종별 대표값"
    else:
        h1_text = f"{name} 비급여 진료비 — 2026년 지역별 중간값"
        key_label = "전국 중간값 (기준)"
        lo_hint = "병원이 신고한 값 중 가장 낮음"
        hi_hint = "병원이 신고한 값 중 가장 높음"
        sido_heading = f"{len(by_sido)}개 시·도별 중간값"
        sido_sub = ("같은 항목을 지역별로 세운 표입니다. 막대는 지역 간 차이를 보여 줍니다. ‘전국 중간값 대비’ 열은 "
                    "그 지역 중간값이 전국 중간값보다 높은지 낮은지를 나타냅니다. "
                    "심평원이 값을 공개한 지역만 표시합니다.")
        cl_heading = "병원 종별 중간값"

    # 2026-12-26(9번): 임플란트 단위는 ‘1개 기준’으로 통일하고, 첫 등장(히어로 메타)에만 ‘1개(1치아)’로 병기한다.
    # 주의: 단위값을 담는 <b> 안은 unit 값 그대로 둔다(validate_data [data-cross] 단위 일치 검사).
    unit_disp = item.get("unit") or "1회"
    unit_gloss = "(1치아)" if item["id"] == "implant" else ""
    sido_map = {r["sido"]: r["median"] for r in by_sido}
    sido_range = {r["sido"]: [r.get("min"), r.get("max")] for r in by_sido}
    check_data = {
        "name": name, "median": median, "avg": avg, "min": lo, "max": hi,
        "bySido": sido_map, "bySidoRange": sido_range, "unit": item.get("unit", ""),
    }
    if cap_meta:
        # 비제증명 페이지에는 상한 관련 문자열·클래스가 한 글자도 남지 않도록 값 자체를 여기서만 싣는다.
        check_data.update({
            "cap": cap_meta["cap"],
            "capNotice": cap_reg["notice_text"],
            "capBadge": cap_reg["badge_text"],
            "capBadgeTitle": cap_reg["badge_title"],
            "capWord": "고시 상한",
            "capOverWord": "초과(확인 필요)",
            "capWarnCls": "cap-warn ic-cap-warn",
            "capBadgeCls": "cap-badge",
            "capTextCls": "cap-warn-text",
        })
    if var_item:
        check_html, extra_script = variant_compare_block(item, variants, with_hira=not is_pilot, p3=p3)
    else:
        check_html, extra_script = compare_block(item, with_hira=not is_pilot, p3=p3), ""

    faq_html = "".join(
        f'<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>' for q, a in faqs
    )

    related_html = "".join(
        f'<a class="ic-rel-link" href="{esc(it.get("slug") or it["id"])}.html">{esc(it["name"])}'
        f'<span>{home_price_label(it)}</span></a>'
        for it in related[:6]
    )
    related_block = (f'<div>\n        <h3>같은 분류 항목</h3>\n'
                     f'        <div class="ic-rel-list">{related_html}</div>\n      </div>') if related else ""

    guides_html = "".join(
        f'<a class="ic-rel-link" href="../guides/{g}.html">{esc(guide_titles.get(g, g))}<span>가이드</span></a>'
        for g in guide_links
    )

    cond_items = [
        "<strong>공개 가격 ≠ 실제 총청구액.</strong> 여기 금액은 병원이 신고한 비급여 가격의 통계입니다. "
        "재료비·마취비·검사비·부가세 포함 여부가 병원마다 달라 실제 청구액과 다를 수 있습니다.",
        "<strong>병원급 이상만 수록.</strong> 동네 의원·치과의원·한의원은 원자료에 없습니다. "
        "해당 항목을 의원급에서 받는다면 이 금액은 참고 기준일 뿐입니다.",
        ("<strong>전국 신고 최저·최고는 특수 조건을 포함합니다.</strong> 전국 기준 코드별 신고값 전체에서 가장 낮은 값과 가장 높은 값이라, "
         "이벤트 가격이나 특수 장비·재료 가격이 섞여 있을 수 있습니다. 비교는 대표값을 기준으로 하세요."
         if var_item else
         "<strong>전국 신고 최저·최고는 특수 조건을 포함합니다.</strong> 전국에서 신고된 값 가운데 가장 낮은 값과 높은 값이라, "
         "이벤트 가격이나 특수 장비·재료 가격이 섞여 있을 수 있습니다. 비교는 중간값을 기준으로 하세요."),
        f"<strong>기준일 {dot(std)}</strong> 비급여 가격은 수시로 바뀌고, 변경은 다음 공개 때 반영됩니다. "
        "방문 전에 병원의 비급여 고지나 원무과에 한 번 더 확인하세요.",
    ]
    if item["category"] == "치과":
        cond_items.append(
            "<strong>치과의원은 이 통계에 없습니다.</strong> 치과의원에서 받는 레진·인레이·크라운 가격은 "
            "병원급 신고값과 차이가 클 수 있습니다.")
    if item["category"] == "한방":
        cond_items.append(
            "<strong>급여 적용 여부를 확인하세요.</strong> 추나·약침은 진료 내용에 따라 건강보험이 적용될 수 있고, "
            "그때 실제 부담금은 이 비급여 금액과 다릅니다.")
    if item["id"] == "cataract_iol":
        cond_items.append(
            "<strong>이 금액은 렌즈(치료재료) 1개의 비급여 신고 가격입니다.</strong> 백내장 수술 행위(질병군 "
            "포괄수가 등)와 수술 전 검사·마취·수술 후 관리·약제비는 이 금액에 포함되지 않으므로, "
            "견적서에서 급여와 비급여 항목을 나눠 확인하세요.")
    if cap_meta:
        cond_items.append(
            f"<strong>고시 상한이 있는 항목입니다.</strong> {esc(cap_reg['notice_no'])} 별표 연번 "
            f"{cap_meta['schedule_no']} ‘{esc(cap_meta['schedule_name'])}’의 상한은 "
            f"{won(cap_meta['cap'])}입니다. " + " ".join(esc(c) for c in cap_meta.get("conditions") or []))
        if cap_over:
            cond_items.append(f"<strong>확인 필요.</strong> {esc(cap_reg['notice_text'])}")
    cond_html = "".join(f"<li>{c}</li>" for c in cond_items)

    calc = CALC_LINK.get(item["id"])
    calc_html = ""
    if calc:
        calc_html = ("\n      <div>\n        <h3>계산기</h3>\n"
                     "        <div class=\"ic-rel-list\">"
                     f"<a class=\"ic-rel-link\" href=\"../tools/total-cost-calculator.html{calc[0]}\">"
                     f"{esc(calc[1])}<span>{esc(calc[2])}</span></a>"
                     "</div>\n      </div>")

    item_note = (cap_meta.get("display_note") if cap_meta and cap_meta.get("display_note") else item.get("note", ""))
    p3_step1 = ""
    p3_step3 = ""
    p3_calc = ""
    p3_cond = ""
    if p3:
        c = P3_PILOT[slug]
        p3_step1 = f"""  <section class="wrap ic-sec p3-step" id="prices" aria-labelledby="prices-title">
    <div class="p3-head"><span class="p3-n" aria-hidden="true">①</span> <h2 id="prices-title">전국·지역별 가격 확인</h2></div>
    <p class="ic-sub">{esc(c["step1_sub"])}</p>
    {variant_top}
    <div class="p3-sub">
      <h3 class="p3-sub-h" id="sido-title">{sido_heading}</h3>
      <p class="ic-sub">{sido_sub}</p>
      {sido_scope}
      {sido_table}
      <p class="ic-swipe">표가 화면보다 넓으면 좌우로 넘겨 {'신고 범위·전국 대비' if var_item else '평균·신고 범위'}·신고 의료기관 수를 볼 수 있습니다.</p>
      <p class="table-note">{sido_note}</p>
    </div>
    <div class="p3-sub">
      <h3 class="p3-sub-h" id="cl-title">{cl_heading}</h3>
      <p class="ic-sub">상급종합·종합병원·병원의 차이입니다. 항목에 따라 순서가 다르므로 표에서 직접 확인하세요.</p>
      {cl_table}
    </div>
  </section>"""
        p3_step3 = f"""  <section class="wrap ic-sec p3-step" id="check" aria-labelledby="check-title">
    <div class="p3-head"><span class="p3-n" aria-hidden="true">③</span> <h2 id="check-title">동일 조건 견적 비교</h2></div>
    <p class="ic-sub">{esc(c["step3_sub"])}</p>
    {check_html}
  </section>"""
        p3_calc = p3_calc_section(item, c)
        p3_cond = p3_cond_section(item, c, cond_html, next_html)

    if p3:
        mid_html = f"""  {p3_step1}

  {hosp_html}

  {p3_step3}

  {p3_calc}

  {p3_cond}

"""
    else:
        mid_html = f"""  {variant_top}

  {check_html}

  {next_html}

  <section class="wrap ic-sec" aria-labelledby="sido-title">
    <h2 id="sido-title">{sido_heading}</h2>
    <p class="ic-sub">{sido_sub}</p>
    {sido_scope}
    {sido_table}
    <p class="ic-swipe">표가 화면보다 넓으면 좌우로 넘겨 {'신고 범위·전국 대비' if var_item else '평균·신고 범위'}·신고 의료기관 수를 볼 수 있습니다.</p>
    <p class="table-note">{sido_note}</p>
  </section>

  <section class="wrap ic-sec" aria-labelledby="cl-title">
    <h2 id="cl-title">{cl_heading}</h2>
    <p class="ic-sub">상급종합·종합병원·병원의 차이입니다. 항목에 따라 순서가 다르므로 표에서 직접 확인하세요.</p>
    {cl_table}
  </section>

  {variant_late}

  {hosp_html}

  <section class="wrap ic-sec" aria-labelledby="cond-title" id="cond">
    <h2 id="cond-title">조건과 주의사항</h2>
    <ul class="ic-cond">{cond_html}</ul>
    <p class="ic-item-note">{esc(item_note)}</p>
  </section>

"""

    cap_box = statutory_caps.cap_box_html(cap_meta, hi) if cap_meta else ""
    cap_box_block = ("\n    " + cap_box) if cap_box else ""
    cap_num_warn = ("        <span class=\"cap-num-warn\">" + statutory_caps.badge_html() +
                    '<span class="cap-num-note">고시 상한 초과</span></span>\n') if cap_over else ""
    cap_src_rows = ("\n      " + statutory_caps.cap_src_rows_html(cap_meta)) if cap_meta else ""
    if cap_meta:
        cap_js_defs = ("    var capWarn = (D.cap && v > D.cap) ? ('<div class=\"' + D.capWarnCls + '\" role=\"note\"><span class=\"' + D.capBadgeCls + '\" title=\"' + D.capBadgeTitle + '\">' + D.capBadge + '</span><p class=\"' + D.capTextCls + '\">' + D.capNotice + '</p></div>') : '';\n"
                       "    var capRow = D.cap ? ('<dl class=\"q-compare\"><div><dt>' + D.capWord + '</dt><dd>' + fmt(D.cap) + '</dd></div></dl>') : '';\n")
        cap_js_warn_use = "      capWarn +\n"
        cap_js_row_use = "      capRow +\n"
        cap_js_copy = "    if (D.cap && v > D.cap) line += \" · \" + D.capWord + \" \" + fmt(D.cap) + \" \" + D.capOverWord;\n"
    else:
        cap_js_defs = cap_js_warn_use = cap_js_row_use = cap_js_copy = ""
    p3_script_tail = ("\n" + P3_SCRIPT) if p3 else ""
    if var_item:
        # 복수 코드 항목은 variant 비교 스크립트만 쓴다(미실행 단일 코드 스크립트를 남기지 않는다).
        compare_script = ""
    else:
        compare_script = f"""<script>
(function () {{
  var D = {json.dumps(check_data, ensure_ascii=False)};
  var amount = document.getElementById("ic-amount");
  var sido = document.getElementById("ic-sido");
  var out = document.getElementById("ic-result");
  var clear = document.getElementById("ic-clear");
  if (!amount || !out) return;
  var track = function (name) {{ if (typeof window.gtag === "function") window.gtag("event", name); }};
  var started = false, resultTimer = null;
  var fmt = function (n) {{ return Number(n).toLocaleString("ko-KR") + "원"; }};
  // 입력 중 콤마를 다시 쓰면서 커서가 끝으로 튀지 않게, 커서 앞 숫자 개수를 기준으로 자리를 되찾는다.
  function formatAmount() {{
    var pos = amount.selectionStart || 0;
    var before = amount.value.slice(0, pos).replace(/[^0-9]/g, "").length;
    var digits = amount.value.replace(/[^0-9]/g, "").slice(0, 12);
    var text = digits ? parseInt(digits, 10).toLocaleString("ko-KR") : "";
    if (text === amount.value) return;
    amount.value = text;
    var i = 0, seen = 0;
    while (i < text.length && seen < before) {{ if (/[0-9]/.test(text.charAt(i))) seen++; i++; }}
    try {{ amount.setSelectionRange(i, i); }} catch (e) {{}}
  }}
  // 초기 HTML 에 이미 같은 선택지가 있으므로 다시 그린다(중복 방지 — JS off ↔ JS on 선택지 일치).
  sido.innerHTML = '<option value="">전국</option>';
  Object.keys(D.bySido).forEach(function (name) {{
    var o = document.createElement("option");
    o.value = name; o.textContent = name;
    sido.appendChild(o);
  }});
  function pctSigned(n) {{
    if (n == null || !isFinite(n)) return "–";
    var r = Math.round(n);
    return r === 0 ? "0%" : (r > 0 ? "+" : "\\u2212") + Math.abs(r) + "%";
  }}
  function rangeLine(region) {{
    if (region === "전국") return "";
    var r = (D.bySidoRange || {{}})[region];
    if (!r) return "";
    var rlo = r[0] != null ? fmt(r[0]) : "미공개";
    var rhi = r[1] != null ? fmt(r[1]) : "미공개";
    return '<p class="ic-range-line">' + region + ' 신고 최저 ' + rlo + ' ~ ' + region + ' 신고 최고 ' + rhi + ' (심평원 시·도 통계)</p>';
  }}
  function render() {{
    var digits = amount.value.replace(/[^0-9]/g, "");
    var region = sido.value || "전국";
    var base = region === "전국" ? D.median : D.bySido[region];
    var label = region === "전국" ? "전국 중간값" : region + " 중간값";
    if (!digits) {{
      out.innerHTML = '<p class="ic-empty">금액을 입력하면 ' + label + ' <b>' + fmt(base) + '</b>과 비교한 위치가 표시됩니다.</p>' + rangeLine(region);
      return;
    }}
    var v = parseInt(digits, 10);
    if (!started) {{ started = true; track("quote_compare_start"); }}
    clearTimeout(resultTimer);
    resultTimer = setTimeout(function () {{ track("quote_compare_result"); }}, 600);
    formatAmount();
    var diff = v - base;
    var pctv = base ? Math.round((diff / base) * 100) : 0;
    var abs = Math.abs(pctv);
    var badge = label + " " + pctSigned(pctv);
    var cmp = diff === 0 ? "과 같습니다" : (diff > 0 ? "보다 " + fmt(diff) + "(" + abs + "%) 높습니다" : "보다 " + fmt(-diff) + "(" + abs + "%) 낮습니다");
    var full = '<strong>' + fmt(v) + '</strong>은 ' + label + ' ' + fmt(base) + cmp;
    if (region !== "전국") {{
      var pNat = D.median ? Math.round(((v - D.median) / D.median) * 100) : 0;
      full += '(전국 중간값 ' + fmt(D.median) + ' 대비 ' + pctSigned(pNat) + ')';
    }}
    full += '.';
    var lo = Math.min(D.min != null ? D.min : v, v), hi = Math.max(D.max != null ? D.max : v, v);
    var span = hi - lo || 1;
    var pos = function (x) {{ return Math.max(1.5, Math.min(98.5, ((x - lo) / span) * 100)); }};
    var outOfRange = (D.min != null && v < D.min) || (D.max != null && v > D.max);
    var loTxt = D.min != null ? fmt(D.min) : "미공개";
    var hiTxt = D.max != null ? fmt(D.max) : "미공개";
{cap_js_defs}    out.innerHTML =
      '<div class="ic-verdict mid"><span class="ic-badge">' + badge + '</span>' +
      '<p>' + full + '</p></div>' +
{cap_js_warn_use}      '<div class="ic-gauge"><div class="ic-track">' +
      '<span class="ic-med" style="left:' + pos(D.median) + '%"></span>' +
      (region !== "전국" ? '<span class="ic-regmed" style="left:' + pos(base) + '%"></span>' : '') +
      '<span class="ic-dot mid" style="left:' + pos(v) + '%"></span></div>' +
      '<div class="ic-scale"><span>전국 신고 최저 <b>' + loTxt + '</b></span><span>전국 중간값 <b>' + fmt(D.median) + '</b></span><span>전국 신고 최고 <b>' + hiTxt + '</b></span></div>' +
      (region !== "전국" ? '<div class="ic-legend"><span><i class="ic-lg-region"></i>' + region + ' 중간값 ' + fmt(base) + '</span></div>' : '') +
      '</div>' +
      (outOfRange ? '<p class="ic-range-out">입력한 금액이 전국 신고 범위(' + loTxt + '~' + hiTxt + ') 밖에 있습니다.</p>' : '') +
      rangeLine(region) +
{cap_js_row_use}      '<p class="ic-caveat">이 결과는 심평원 신고 통계와의 상대 비교이며, 가격의 적정성·불법 여부를 판단하지 않습니다. 실제 청구액은 재료·검사·마취 포함 범위에 따라 달라집니다. 이 결과는 참고용입니다.</p>' +
      '<p class="ic-copy-row"><button type="button" class="ic-copy" data-copy="1">결과 복사</button></p>';
  }}
  amount.addEventListener("input", render);
  sido.addEventListener("change", render);
  clear.addEventListener("click", function () {{ amount.value = ""; render(); amount.focus(); }});
  out.addEventListener("click", function (e) {{
    var btn = e.target.closest("[data-copy]");
    if (!btn) return;
    var digits = amount.value.replace(/[^0-9]/g, "");
    if (!digits) return;
    var v = parseInt(digits, 10);
    var region = sido.value || "전국";
    var base = region === "전국" ? D.median : D.bySido[region];
    var p = base ? Math.round(((v - base) / base) * 100) : 0;
    var line = (D.name || "비급여 항목") + " " + fmt(v) + " · " + region + " 중간값 " + fmt(base) +
      " 대비 " + (p > 0 ? "+" : "") + p + "%";
    if (region !== "전국" && D.median) {{
      var pn = Math.round(((v - D.median) / D.median) * 100);
      line += " (전국 중간값 " + fmt(D.median) + " 대비 " + (pn > 0 ? "+" : "") + pn + "%)";
    }}
    line += " (심평원 신고 통계 기준, 진료비 지도)";
{cap_js_copy}    var done = function () {{ btn.textContent = "복사됨"; track("result_copy"); }};
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(line).then(done, function () {{}});
    }}
  }});
  var hira = document.getElementById("ic-hira");
  if (hira) hira.addEventListener("click", function () {{ track("outbound_hira"); }});
}})();
</script>"""
    return head(title, desc, url, "../", "article", ld, tabs=tabs_html,
                extra_head=(P3_STYLE if p3 else "")) + f"""
<main id="main">
  <nav class="ic-crumb wrap" aria-label="위치">
    <a href="../">홈</a><span aria-hidden="true">›</span>
    <a href="../#item-pages">비급여 항목</a><span aria-hidden="true">›</span>
    <span aria-current="page">{esc(name)}</span>
  </nav>

  <section class="ic-hero wrap" id="summary">
    <p class="eyebrow"><span class="eb-badge">2026년 심평원 통계</span> <span>기준일 {dot(std)}</span></p>
    <h1>{esc(h1_text)}</h1>
    <p class="hero-meta">
      <span>분류 <b>{esc(item['category'])}</b></span>
      <span>기준 <b>{esc(unit_disp)}</b>{esc(unit_gloss)}</span>
      <span class="opt">공개 코드 <b>{len(item.get('codes') or [])}개</b></span>
      <a href="../methodology.html">산출 기준</a>
    </p>
  </section>

  <section class="wrap ic-sum" aria-label="전국 핵심 수치">
    <div class="ic-nums">
      <div class="ic-num">
        <span class="label">전국 최저 (신고)</span>
        <strong class="value">{won(lo)}</strong>
        <span class="hint">{lo_hint}</span>
      </div>
      <div class="ic-num is-key">
        <span class="label">{key_label}</span>
        <strong class="value">{won(median)}</strong>
        <span class="hint">{key_hint}</span>
      </div>
      <div class="ic-num{' is-over' if cap_over else ''}">
        <span class="label">전국 최고 (신고)</span>
        <strong class="value">{won(hi)}</strong>
        <span class="hint">{hi_hint}</span>
{cap_num_warn}      </div>
    </div>
    {range_html}
    <div class="ic-sum-cap"><span>{esc(key_hint)}</span>{hosp_cap}</div>
    <p class="ic-stamp">통계 기준일 {dot(std)} · 병원급 이상 신고값{stamp_avg}{rep_note} · 최근 수정 {dot(rev_for(f"items/{slug}.html"))}</p>
    {dates_strip(std, hm)}{cap_box_block}
  </section>

  <section class="wrap ic-lead" aria-label="항목 설명">
    {lead_html}
  </section>

{mid_html}{p3b_html}  <section class="wrap ic-sec" aria-labelledby="faq-title">
    <h2 id="faq-title">{esc(name)} 자주 묻는 질문</h2>
    <div class="faq">{faq_html}</div>
  </section>

  <section class="wrap ic-sec" aria-labelledby="src-title">
    <h2 id="src-title">자료 출처와 기준일</h2>
    <dl class="ic-src">
      <div><dt>출처</dt><dd>건강보험심사평가원 「비급여진료비정보」 · 공공데이터포털 오픈API(15001700)</dd></div>
      {dates_dl(std, hm)}{cap_src_rows}
      <div><dt>공식 항목명</dt><dd>{esc(item.get('official_name') or item['name'])}</dd></div>
      <div><dt>이용 조건</dt><dd>공공누리 제1유형(출처표시) · 표시 금액은 고지의 효력이 없으며 실제 금액은 해당 병원 고지가 우선합니다</dd></div>
      <div><dt>계산 방식</dt><dd>{'전국 대표값과 지역·종별 대표값은 공개된 코드별 중간값의 중앙값(전국 신고 최저~최고는 코드별 신고값 전체의 범위, 코드를 합친 통합 평균 미표시)' if (item.get('stats') or {}).get('basis') == 'variant_median' else '심평원 공개 전국 통계(중간값·평균·전국 신고 최저·최고)를 그대로 표시'}</dd></div>
    </dl>
    <p class="ic-links-inline"><a href="../methodology.html">산출 기준 자세히 보기</a> ·
      <a href="../corrections.html">오류 정정 요청</a></p>
  </section>

  <section class="wrap ic-sec" aria-labelledby="rel-title">
    <h2 id="rel-title">함께 보면 좋은 자료</h2>
    <div class="ic-rel">{calc_html}
      <div>
        <h3>가이드</h3>
        <div class="ic-rel-list">{guides_html}</div>
      </div>
      {related_block}
    </div>
  </section>
</main>
{compare_script}
{extra_script}
{np_script_html}{p3_script_tail}
""" + footer("../")


def build_faqs(item: dict, items: list[dict] | None = None) -> list[tuple[str, str]]:
    s = item["stats"]
    name = item["name"]
    std = item.get("standard_date", "")
    by_sido = item.get("by_sido") or []
    by_cl = item.get("by_cl") or []
    unit = item.get("unit") or "1회"

    q1 = f"{name} 비급여 진료비는 얼마인가요?"
    var_item = is_variant(item)
    lo_v, hi_v = s.get("min"), s.get("max")
    if lo_v is None and hi_v is not None:
        rng_txt = f"전국 신고 최고는 {won(hi_v)}입니다(전국 신고 최저는 미공개)"
        rng_txt_go = f"전국 신고 최고는 {won(hi_v)}이고(전국 신고 최저는 미공개), 금액은 {unit} 기준이며"
    else:
        rng_txt = f"전국 신고 최저·최고는 {won(lo_v)}~{won(hi_v)}입니다"
        rng_txt_go = f"전국 신고 최저·최고는 {won(lo_v)}~{won(hi_v)}이고, 금액은 {unit} 기준이며"
    if var_item:
        a1 = (f"{dot(std)} 심평원 공개 통계 기준으로 {name}의 전국 대표값(코드별 전국 중간값 "
              f"{len(item.get('variants') or [])}개의 중앙값)은 {won(s.get('median'))}입니다. "
              f"{rng_txt_go} 병원급 이상 의료기관의 신고값입니다.")
    else:
        a1 = (f"{dot(std)} 심평원 공개 통계 기준으로 {name}의 전국 중간값은 {won(s.get('median'))}, "
              f"전국 평균은 {won(s.get('avg'))}, {rng_txt}. "
              f"금액은 {unit} 기준이며 병원급 이상 의료기관의 신고값입니다.")
    if var_item:
        kind = VAR_KIND.get(item["id"], "제품·재료")
        a1 += (f" 여러 {kind} 코드가 있는 항목이라 대표값은 코드별 신고 중간값의 중앙값이며, "
               f"코드를 합친 통합 평균은 표시하지 않습니다.")

    if len(by_sido) >= 2:
        # 지역명을 주어로 쓰지 않아 받침에 따른 조사 오류가 나지 않는다.
        base_word = "대표값" if var_item else "중간값"
        range_sentence = np_region_sentence({"regions": {r["sido"]: r.get("median") for r in by_sido}},
                                             label=base_word)
        q2 = f"{name}{josa_은는(name)} 지역에 따라 얼마나 차이가 나나요?"
        a2 = (f"{range_sentence} "
              f"다만 같은 지역에서도 병원 규모와 장비에 따라 차이가 크므로, 표의 {base_word}을 기준으로 "
              f"내가 받은 견적과 비교해 보세요.")
    elif by_cl:
        hi = max(by_cl, key=lambda r: r["median"])
        lo = min(by_cl, key=lambda r: r["median"])
        q2 = f"{name}{josa_은는(name)} 병원 종류에 따라 얼마나 차이가 나나요?"
        a2 = (f"종별 중간값은 {lo['cl']} {won(lo['median'])}, {hi['cl']} {won(hi['median'])}입니다. "
              f"항목에 따라 상급종합병원이 항상 비싼 것은 아니므로 표에서 직접 확인하세요.")
    else:
        q2 = f"{name} 가격은 어디에서 확인할 수 있나요?"
        a2 = ("심평원 비급여진료비정보에서 항목·지역별로 조회할 수 있습니다. 이 페이지는 그중 "
              "병원급 이상 공개 통계를 정리한 것입니다.")

    q3, a3 = FAQ3.get(item["id"], (
        f"{name} 견적을 받을 때 무엇을 확인해야 하나요?",
        "항목별 단가, 포함 범위(재료·검사·마취), 추가 비용 발생 조건, 취소·환불 규정을 적은 견적서를 "
        "요청하세요. 이 페이지의 금액은 참고 기준이며 실제 청구액은 병원 고지가 우선합니다.",
    ))
    base = [(q1, a1), (q2, a2), (q3, a3)]
    # P3-B(2027-01-03): 항목별 추가 FAQ — 화면 <details> 와 FAQPage JSON-LD 가 같은 목록을 쓴다.
    slug = item.get("slug") or item["id"]
    if slug in P3B_SLUGS:
        base += p3b_faq(slug, item, items or [])
    return base


# ── 신뢰 페이지 ──────────────────────────────────────────────────────────
def _cl_dot(iso: str) -> str:
    """2026-12-23 → 2026. 12. 23."""
    y, m, d = iso.split("-")
    return f"{y}. {int(m)}. {int(d)}."


def render_correction_log() -> str:
    """P2-02 — data/corrections.json(단일 원천)으로 공개 정정 이력 카드형 <dl>을 만든다.

    - 표(<table>)·스크립트 없음, 정적 HTML 만.
    - 최근 배포순(date desc, deploy_at desc, id asc)으로 정렬한다.
    - 수정 전/후는 항상 세로 스택 + 텍스트 라벨(‘수정 전’/‘수정 후’) 병기.
    """
    data = json.loads(CORRECTIONS_PATH.read_text(encoding="utf-8"))
    statuses = data["statuses"]
    entries = sorted(data["entries"], key=lambda e: e["id"])
    entries.sort(key=lambda e: (e["date"], e["deploy_at"]), reverse=True)

    legend = []
    for st in CL_STATUS_ORDER:
        legend.append(
            f'      <div class="cl-legend-row"><dt><span class="cl-badge {CL_BADGE[st]}">{esc(st)}</span></dt>'
            f'<dd>{esc(statuses.get(st, ""))}</dd></div>')

    cards = []
    for e in entries:
        eid = esc(e["id"])
        anchor = f"cl-{eid}"
        date_dot = esc(_cl_dot(e["date"]))
        hhmm = esc(e["deploy_at"][11:16])
        badge = CL_BADGE.get(e["status"], "cl-badge--kept")

        pg = []
        for p in e["pages"]:
            lab = esc(p["label"])
            if p.get("href"):
                href_ = p["href"]
                # P3-A(2027-01-03): 정정 이력의 대상 페이지 링크가 canonical(`/`)이 아닌 index.html 을 가리키지 않게 한다.
                # (원천 data/corrections.json 은 무변경 — 렌더할 때만 홈 링크로 바꿔 건다.)
                if href_ == "index.html":
                    href_ = "./"
                pg.append(f'<a href="{esc(href_)}">{lab}</a>')
            else:
                pg.append(f'<span class="cl-plain">{lab}</span>')
        pages_html = ' <span class="cl-sep" aria-hidden="true">·</span> '.join(pg)

        ev = []
        for s in e["evidence"]:
            ext = s["href"].startswith(("http://", "https://"))
            attrs = ' target="_blank" rel="noopener noreferrer"' if ext else ""
            ev.append(f'<a href="{esc(s["href"])}"{attrs}>{esc(s["label"])}</a>')
        ev_html = ' <span class="cl-sep" aria-hidden="true">·</span> '.join(ev)
        src_html = (f'<span class="cl-src">커밋 <code>{esc(e["commit"][:7])}</code> · '
                    f'배포 run <span class="cl-num">{int(e["deploy_run"])}</span> · '
                    f'배포 {date_dot} {hhmm} KST</span>')

        cards.append(f'''    <li>
      <article class="cl-item" id="{anchor}" aria-labelledby="{anchor}-title">
        <header class="cl-head">
          <time class="cl-date" datetime="{esc(e["date"])}">{date_dot}</time>
          <span class="cl-badge {badge}">{esc(e["status"])}</span>
          <span class="cl-cat">{esc(e["category"])}</span>
        </header>
        <h3 class="cl-title" id="{anchor}-title">{esc(e["title"])}</h3>
        <dl class="cl-fields">
          <div class="cl-row"><dt>수정 날짜</dt><dd><time datetime="{esc(e["date"])}">{date_dot}</time> <span class="cl-sub">(배포 {hhmm} KST)</span></dd></div>
          <div class="cl-row"><dt>대상 페이지</dt><dd class="cl-pages">{pages_html}</dd></div>
          <div class="cl-row"><dt>수정 전 내용</dt><dd class="cl-diff cl-before"><span class="cl-diff-tag">수정 전</span><span class="cl-diff-text">{esc(e["before"])}</span></dd></div>
          <div class="cl-row"><dt>수정 후 내용</dt><dd class="cl-diff cl-after"><span class="cl-diff-tag">수정 후</span><span class="cl-diff-text">{esc(e["after"])}</span></dd></div>
          <div class="cl-row"><dt>수정 이유</dt><dd>{esc(e["reason"])}</dd></div>
          <div class="cl-row"><dt>확인 근거</dt><dd class="cl-evidence">{ev_html}<br>{src_html}</dd></div>
          <div class="cl-row"><dt>처리 상태</dt><dd><span class="cl-badge {badge}">{esc(e["status"])}</span></dd></div>
        </dl>
      </article>
    </li>''')

    nl = "\n"
    return f'''<section class="cl-log" id="correction-log" aria-labelledby="correction-log-title">
  <h2 id="correction-log-title">공개 정정 이력</h2>
  <p class="cl-intro">배포 기록과 Git 수정 내역으로 확인된 정정만 싣습니다. 확인되지 않은 과거 수정 이력은 만들지 않습니다. 최근 정정이 위에 오며, 현재 <strong>{len(entries)}건</strong>입니다.</p>
  <div class="cl-legend" aria-label="처리 상태 뜻">
    <p class="cl-legend-title">처리 상태 범례</p>
    <dl class="cl-legend-list">
{nl.join(legend)}
    </dl>
  </div>
  <ol class="cl-list">
{nl.join(cards)}
  </ol>
</section>'''


def render_quality_html(report: dict) -> str:
    """P2-03 — methodology.html §10 ‘데이터 품질 정보’ 자동 렌더 (정적 HTML · 표 0 · 스크립트 0).

    모든 수치는 data-dq="키" 로 표시한다. validate_site [p2-03-quality] 가 같은 report 로
    재계산한 dq_values 와 1:1 대조한다.
    """
    import quality_report as qr

    dq = qr.dq_values(report)
    raw_ok = bool(report["inputs"].get("raw_cross_checked"))
    std_rows = report["dates"]["std_counts"]

    def v(key: str) -> str:
        return f'<span data-dq="{key}">{esc(dq[key])}</span>'

    std_parts = []
    for date in std_rows:
        part = f'{date} {v(f"std_count_{date}")}개 항목'
        if date == report["dates"]["std_max"]:
            part += f'({v("std_max_items")})'
        std_parts.append(part)
    std_parts_html = " · ".join(std_parts)

    if raw_ok:
        raw_html = ("심평원 병원별 목록 원자료와 코드 집합·공식명·중복을 대조했습니다 "
                    "(<code>[data-cross]</code>·<code>[data-dup]</code>).")
    else:
        raw_html = ("원자료 대조는 이 빌드에서 실행하지 않았습니다(원자료 파일이 없는 환경). "
                    "데이터 소스 간 대조만 수행했습니다.")

    limits = [
        ("no-raw-1202-1207",
         f'통계 응답 {v("std_prev_dates")} 원응답 스냅샷이 없어 원 응답 자체는 재확인하지 못했습니다'
         '(가공 스냅샷과 12-20 재조회로 간접 확인).'),
        ("no-hosp-before-1219",
         '12-19 이전 병원별 목록 스냅샷이 없어 그 이전 병원별 가격 이력은 검증하지 못했습니다.'),
        ("no-clinic",
         '의원급 가격은 원자료에 없어 검증 대상이 아닙니다.'),
        ("no-site-visit",
         f'개별 병원 고지·현장 대조, 병원 홈페이지 {v("urls")}개 주소의 실제 접속 여부는 확인하지 않았습니다(주소 형식만 확인).'),
        ("no-individual-review",
         f'검수 후보 {v("review_total")}건의 개별 진위는 확인하지 않았습니다.'),
        ("no-recollect-over-threshold",
         f'임계 초과 변동 {v("change_over_threshold")}건의 재수집·심평원 확인은 하지 않았습니다.'),
        ("partial-live-compare",
         '12-20 재조회 비교는 전국(코드별) 중간값과 시·도 수치만 포함하며 종별·평균·병원별 변동은 비교하지 않았습니다.'),
        ("provisional-thresholds",
         f'극단값 기준(중간값×{v("extreme_factor")})과 변동 기준(±{v("change_pct")}% 또는 ±{v("change_abs")}원)은 잠정 기준입니다.'),
        ("small-sample-rule range-only",
         f'표본 적음 기준({v("small_sample_max")}곳 이하)은 통계적 유의성 검정이 아닌 운영 기준이며, '
         '병원별 자료는 신고 최저~최고 범위만 제공됩니다(개별 단가·가중치 없음).'),
        ("stddate-definition",
         '통계 응답의 stdDate는 공공데이터포털 활용가이드(15001700)에 ‘적용시작일’로 정의되어 있습니다. '
         '다만 2026-12-02·12-07 통계 응답 원문에서 stdDate 값을 직접 확인하지는 못했고(12-20 재조회 응답은 전 코드 20261220), 항목별 표시 기준일은 저장 스냅샷 메타를 따릅니다.'),
        ("no-medical-review",
         '의료기관·의료인의 의학적 검수·감수는 받지 않았습니다.'),
    ]
    limits_html = "\n".join(f'      <li data-limit="{ids}">{text}</li>' for ids, text in limits)

    tiles = f'''  <div class="dq-summary" role="list" aria-label="데이터 품질 요약">
    <div class="dq-tile" role="listitem">
      <p class="dq-tile-k">최신 데이터 수집일</p>
      <p class="dq-tile-v">{v("collected")}</p>
      <p class="dq-tile-s">통계 기준일 {v("std_min_dot")} ~ {v("std_max_dot")}</p>
    </div>
    <div class="dq-tile" role="listitem">
      <p class="dq-tile-k">전체 항목 · 코드</p>
      <p class="dq-tile-v">{v("items")}개 · {v("codes")}개</p>
      <p class="dq-tile-s">단일 {v("single_code_items")}항목 · 복수 {v("multi_code_items")}항목</p>
    </div>
    <div class="dq-tile" role="listitem">
      <p class="dq-tile-k">병원별 신고 데이터</p>
      <p class="dq-tile-v">{v("hosp_rows")}건</p>
      <p class="dq-tile-s">고유 의료기관 {v("hospitals_global")}곳</p>
    </div>
    <div class="dq-tile" role="listitem">
      <p class="dq-tile-k">자동 검증 결과</p>
      <p class="dq-tile-v">치명 {v("fatal_errors")}건</p>
      <p class="dq-tile-s">검수 후보 {v("review_total")}건 · 비차단</p>
    </div>
  </div>'''

    cards = f'''  <div class="dq-grid">
    <article class="dq-card" aria-labelledby="dq-h-1">
      <h3 id="dq-h-1"><span class="dq-n" aria-hidden="true">1</span>최신 데이터 수집일</h3>
      <dl class="dq-rows">
        <div class="dq-row"><dt>최신 수집·반영일</dt><dd><strong>{v("collected")}</strong> (통계 원자료·병원별 신고 가격 모두)</dd></div>
        <div class="dq-row"><dt>통계 기준일</dt><dd>항목마다 다름 — {std_parts_html}</dd></div>
        <div class="dq-row"><dt>기준일 범위</dt><dd>{v("std_min")} ~ {v("std_max")}</dd></div>
        <div class="dq-row"><dt>신고 가격 적용일</dt><dd>{v("adt_min")} ~ {v("adt_max")} (병원·항목마다 다름, {v("adt_distinct")}개 날짜)</dd></div>
        <div class="dq-row"><dt>수집 내역</dt><dd>통계 응답({v("std_dates_list")})을 {v("collected")} 이번 판으로 통합 반영 · 병원별 신고 가격 {v("collected")} 수집 완료</dd></div>
        <div class="dq-row"><dt>반영 방식</dt><dd>자동 정기 갱신 아님 — 운영자가 원자료 공개 상황에 맞춰 수동으로 반영</dd></div>
      </dl>
    </article>

    <article class="dq-card" aria-labelledby="dq-h-2">
      <h3 id="dq-h-2"><span class="dq-n" aria-hidden="true">2</span>전체 항목 및 코드 수</h3>
      <dl class="dq-rows">
        <div class="dq-row"><dt>전체 항목</dt><dd><strong>{v("items")}</strong>개 ({v("categories_count")}개 분류)</dd></div>
        <div class="dq-row"><dt>전체 코드</dt><dd><strong>{v("codes")}</strong>개 — 단일 코드 {v("single_code_items")}개 항목({v("single_codes")}개 코드) · 복수 코드 {v("multi_code_items")}개 항목({v("multi_codes")}개 코드)</dd></div>
        <div class="dq-row"><dt>통계 값 묶음</dt><dd>{v("stat_blocks")}개 — 전국 {v("stat_blocks_national")} · 시·도 {v("stat_blocks_sido")} · 종별 {v("stat_blocks_cl")} · 코드별 {v("stat_blocks_variant")}</dd></div>
        <div class="dq-row"><dt>복수 코드 항목</dt><dd>{v("multi_list")}</dd></div>
      </dl>
    </article>

    <article class="dq-card" aria-labelledby="dq-h-3">
      <h3 id="dq-h-3"><span class="dq-n" aria-hidden="true">3</span>수집 데이터 건수</h3>
      <dl class="dq-rows">
        <div class="dq-row"><dt>병원별 신고 행</dt><dd><strong>{v("hosp_rows")}</strong>건 (항목별 파일 {v("hosp_files")}개)</dd></div>
        <div class="dq-row"><dt>고유 의료기관</dt><dd>{v("hospitals_global")}곳 — 요양기관 식별코드(ykiho) 기준, 병원급 이상 (항목별 기관 합계 {v("hospitals_per_item")})</dd></div>
        <div class="dq-row"><dt>항목×시·도 조합</dt><dd>{v("sido_pairs")}쌍 — 신고 기관 {v("small_sample_max")}곳 이하 ‘표본 적음’ {v("small_pairs")}쌍(1곳 {v("small_1")} · 2곳 {v("small_2")} · 3곳 {v("small_3")})</dd></div>
        <div class="dq-row"><dt>병원 홈페이지 링크</dt><dd>{v("urls")}건 (http/https 형식 확인)</dd></div>
        <div class="dq-row"><dt>0원 신고</dt><dd>{v("zero_rows")}건 (금액 대신 ‘병원 확인 필요’로 표시, 행 유지)</dd></div>
      </dl>
    </article>

    <article class="dq-card" aria-labelledby="dq-h-4">
      <h3 id="dq-h-4"><span class="dq-n" aria-hidden="true">4</span>중복 및 금액 검증 결과</h3>
      <p class="dq-lead">데이터와 표기는 배포 전 자동 검증기로 전수 검사했습니다. <strong>배포를 막는 치명 오류 {v("fatal_errors")}건</strong>입니다.</p>
      <dl class="dq-rows">
        <div class="dq-row"><dt>치명 5종</dt><dd>[data-stat] {v("fatal_data-stat")} · [data-cross] {v("fatal_data-cross")} · [data-dup] {v("fatal_data-dup")} · [data-zero] {v("fatal_data-zero")} · [data-date] {v("fatal_data-date")}</dd></div>
        <div class="dq-row"><dt>중복 검사</dt><dd>[data-dup] — 병원별 행 (병원, 코드) 중복 · 항목 간 코드 중복 · 원자료 (요양기관, 코드) 중복 · 한 기관의 병원명 2개 이상을 전수 검사합니다.</dd></div>
        <div class="dq-row"><dt>금액 범위 검사</dt><dd>통계 {v("stat_blocks")}개 묶음 — 최저 ≤ 중간값 ≤ 최고 · 평균이 최저~최고 안 · 음수 없음: [data-stat] {v("fatal_data-stat")}건</dd></div>
        <div class="dq-row"><dt>원자료 대조</dt><dd>{raw_html}</dd></div>
        <div class="dq-row"><dt>사이트 검사</dt><dd>HTML {v("html_pages")}쪽 · 사이트맵 {v("sitemap_urls")}개 URL · 병원별 JSON {v("hosp_files")}개(행 {v("hosp_rows")}건) 대조 — 오류 {v("site_errors")}건 · 경고 {v("site_warnings")}건</dd></div>
        <div class="dq-row"><dt>검수 후보 9종</dt><dd><strong>{v("review_total")}건</strong> — 배포를 막지 않고 기록해 검토하는 항목이며, <strong>오류로 확정한 것이 아닙니다</strong>.<br>
          [rv-null-min] {v("review_rv-null-min")} · [rv-zero] {v("review_rv-zero")} · [rv-cap-over] {v("review_rv-cap-over")} · [rv-range] {v("review_rv-range")} · [rv-dup-name] {v("review_rv-dup-name")} · [rv-label] {v("review_rv-label")} · [rv-extreme] {v("review_rv-extreme")} · [rv-change] {v("review_rv-change")}(임계 초과 {v("change_over_threshold")}) · [rv-date-order] {v("review_rv-date-order")}</dd></div>
      </dl>
      <details class="dq-detail">
        <summary>검수 후보 유형별 내역 보기</summary>
        <ul>
          <li>통계 최저 null {v("bytype_nullmin")} — 원천 0원 신고: {v("null_min_list")} → 화면 ‘–’</li>
          <li>0원 신고 {v("bytype_zero")} — {v("zero_list")}</li>
          <li>고시 상한 초과 {v("bytype_cap")} — {v("cap_over_list")}</li>
          <li>범위 밖 {v("bytype_range")} — 원자료 범위가 통계 밖 {v("range_raw_outside")} · 통계 중간값이 원자료 범위 밖 {v("range_median_outside")}</li>
          <li>동일 이름·지역·종별 다른 ykiho {v("bytype_dupname")} — {v("dup_name_text")}</li>
          <li>극단값 {v("bytype_extreme")} — {v("extreme_list")}</li>
          <li>이전 수집분 대비 변동 {v("bytype_change")} — {v("change_prev_dates")} {v("change_prev")} · {v("change_live_date")} 재조회 {v("change_live")} (임계 초과 {v("change_over_threshold")}: {v("change_over_text")})</li>
          <li>표시 라벨 불일치 {v("review_rv-label")} · 적용일 &gt; 기준일 {v("review_rv-date-order")}</li>
        </ul>
      </details>
    </article>

    <article class="dq-card" aria-labelledby="dq-h-5">
      <h3 id="dq-h-5"><span class="dq-n" aria-hidden="true">5</span>이상값 처리 원칙</h3>
      <dl class="dq-rows">
        <div class="dq-row"><dt>기본 원칙</dt><dd>요약 카드와 병원별 표의 최저·최고는 병원이 신고한 값 그대로입니다. <strong>이상치를 임의로 제거·보정하지 않습니다.</strong> 이벤트 가격·특수 장비·재료·다른 범위의 검사가 섞일 수 있어 최저·최고만으로 판단하는 것을 권하지 않습니다.</dd></div>
        <div class="dq-row"><dt>0원 신고</dt><dd>{v("zero_rows")}건 — 무료를 뜻하지 않을 수 있어 금액 대신 ‘병원 확인 필요’로 표시. 행은 지우지 않음</dd></div>
        <div class="dq-row"><dt>통계 최저 null</dt><dd>{v("review_rv-null-min")}개 묶음 — 원천 0원 신고가 값 없음으로 처리됨 → 화면 ‘–’·‘최저 미공개’</dd></div>
        <div class="dq-row"><dt>고시 상한 초과</dt><dd>{v("review_rv-cap-over")}행 — 신고 최고액이 상한을 엄격히 초과(&gt;)할 때만 ‘확인 필요’ 배지. 상한 이하 적법·초과 위법 단정 안 함</dd></div>
        <div class="dq-row"><dt>표본 적음</dt><dd>신고 기관 {v("small_sample_max")}곳 이하 {v("small_pairs")}쌍({v("sido_pairs")}쌍 중) — ‘표본 적음’ 표시</dd></div>
        <div class="dq-row"><dt>과거 가격</dt><dd>2015~2016년 병원별 자료는 현재 가격으로 오해될 수 있어 미수록</dd></div>
        <div class="dq-row"><dt>검수 후보</dt><dd>극단값·범위 밖·동명 기관·변동 등 {v("review_total")}건은 탐지·기록만 하며 자동 삭제·합산·보정하지 않습니다. 개별 건의 진위는 병원 고지·심평원 확인 없이 판단하지 않습니다.</dd></div>
        <div class="dq-row"><dt>잠정 기준</dt><dd>극단값 기준 중간값×{v("extreme_factor")} · 변동 기준 ±{v("change_pct")}% 또는 ±{v("change_abs")}원은 <strong>잠정 기준</strong>이며 최종 승인 전입니다.</dd></div>
      </dl>
    </article>

    <article class="dq-card" aria-labelledby="dq-h-6">
      <h3 id="dq-h-6"><span class="dq-n" aria-hidden="true">6</span>원자료의 제공 범위 및 제한</h3>
      <dl class="dq-rows">
        <div class="dq-row"><dt>출처·라이선스</dt><dd>건강보험심사평가원 「비급여진료비정보」, 공공데이터포털 오픈API(15001700), 공공누리 제1유형(출처표시)</dd></div>
        <div class="dq-row"><dt>제공 범위</dt><dd>병원급 이상 의료기관만(의원·치과의원·한의원 없음). 2015~2016년 자료를 뺀 {v("items")}개 항목·{v("codes")}개 코드</dd></div>
        <div class="dq-row"><dt>제공 형태</dt><dd>병원별 행은 신고 최저~최고 범위(minPrc~maxPrc)와 신고 가격 적용일만 있으며 개별 단가·가중치는 없음</dd></div>
        <div class="dq-row"><dt>담기지 않은 값</dt><dd>할인·패키지가 적용된 실제 청구액, 선택항목·추가 비용, 식대·간병비 등 비급여 외 비용. 오픈API에 없는 항목(CT·틀니·백내장 수술 행위 등)은 싣지 않음</dd></div>
        <div class="dq-row"><dt>제한</dt><dd>표시 금액은 고지의 효력이 없으며 실제 청구액은 해당 병원의 비급여 고지가 우선. 통계 응답과 병원별 목록은 수집 시점·모집단이 달라 범위가 다를 수 있음(검수 후보 {v("review_rv-range")}건). 지역 구분은 2026년 행정구역 기준(광주·전남 ‘전남광주’ 통합)</dd></div>
      </dl>
    </article>
  </div>'''

    return f'''<!-- DATA_QUALITY:START -->
<section class="dq" id="data-quality" aria-labelledby="dq-title">
  <h2 id="dq-title">10. 데이터 품질 정보</h2>
  <p class="dq-intro">이 절의 수치는 빌드할 때 <code>data/nonpay.json</code>·병원별 신고 가격 자료·<code>scripts/validate_data.py</code> 결과에서 자동으로 계산합니다. 최신 수집·반영일 <strong>{v("collected")}</strong> 데이터 판을 {v("validation_run_date")}에 자동 검증한 결과이며, 데이터가 바뀌면 다시 계산됩니다. 이는 데이터·표기의 정합성 검사이고 의료기관·의료인의 의학적 검수·감수가 아닙니다.</p>

{tiles}

{cards}

  <div class="dq-limits" role="note" aria-labelledby="dq-limits-title">
    <h3 id="dq-limits-title">확인하지 못한 검증(한계)</h3>
    <ul>
{limits_html}
    </ul>
  </div>
  <p class="dq-foot">이 결과는 데이터 판(수집·반영일 {v("collected")})에 대해 자동 검증기로 산출했으며, 자료 소개(<a href="about.html">about.html</a>)의 포함 범위와 한계도 함께 확인하세요.</p>
</section>
<!-- DATA_QUALITY:END -->'''


def trust_page(slug: str, title: str, desc: str, h1: str, lede: str, body: str, updated: str,
               published: str = TRUST_PUBLISHED) -> str:
    url = f"{SITE_URL}/{slug}.html"
    ld = {
        "@context": "https://schema.org",
        "@type": "WebPage",
        "url": url,
        "name": title,
        "description": desc,
        "inLanguage": "ko-KR",
        "datePublished": published,
        "dateModified": rev_for(slug + ".html"),
        "isPartOf": {"@type": "WebSite", "name": BRAND, "url": SITE_URL + "/"},
    }
    return head(title, desc, url, "", "article", ld) + f"""
<main id="main">
  <nav class="ic-crumb wrap" aria-label="위치">
    <a href="./">홈</a><span aria-hidden="true">›</span><span aria-current="page">{esc(h1)}</span>
  </nav>
  <article class="wrap page ic-doc">
    <h1>{esc(h1)}</h1>
    <p class="lede">{lede}</p>
    {body}
    <p class="meta-line">최근 수정 {dot(rev_for(slug + ".html"))}</p>
  </article>
</main>
""" + footer("")


def build_trust_pages(std: str, items: list[dict], meta: dict, qrep: dict | None = None) -> dict[str, str]:
    if qrep is None:
        import quality_report as _qr
        qrep = _qr.build_quality_report(ROOT, today=rev_for("methodology.html"))
    import quality_report as _qr2
    dq_vals = _qr2.dq_values(qrep)
    dq_html = render_quality_html(qrep)
    ht = hosp_totals()
    ss = small_sample_stats(items)
    bn = ss.get("by_n") or {}
    ss_parts = "·".join(f"{k}곳 {bn[k]}쌍" for k in sorted(bn))
    by_std: dict[str, list[dict]] = {}
    for it in items:
        by_std.setdefault(it.get("standard_date") or "", []).append(it)
    std_parts = []
    for d in sorted(by_std):
        its = by_std[d]
        if len(its) <= 2:
            std_parts.append(f"{d} 응답 {len(its)}개 항목 — {', '.join(it['name'] for it in its)}")
        else:
            std_parts.append(f"{d} 응답 {len(its)}개 항목")
    std_sentence = " · ".join(std_parts)
    std_dates = sorted(d for d in (meta.get("standard_dates") or []) if d)
    std_first, std_last = (std_dates[0], std_dates[-1]) if std_dates else (std, std)

    def _short(d: str) -> str:
        parts = (d or "").split("-")
        return f"{int(parts[1])}. {int(parts[2])}." if len(parts) == 3 else (d or "")

    std_range = dot(std_first) if std_first == std_last else f"{dot(std_first)} ~ {_short(std_last)}"
    stats_collected = meta.get("generated_date") or ""
    var_items = [it for it in items if (it.get("stats") or {}).get("basis") == "variant_median"]
    var_sentence = ", ".join(
        f"{it['name']} {len(it.get('codes') or it.get('variants') or [])}개 코드" for it in var_items)
    methodology = f"""
<h2>1. 데이터 출처</h2>
<p>진료비 지도의 모든 금액은 <strong>건강보험심사평가원 「비급여진료비정보」</strong>를 공공데이터포털
오픈API(데이터 ID 15001700)로 받아 정리한 것입니다. 의료법 제45조의2에 따라 의료기관이 보고하고
심평원이 공개한 자료이며, 공공누리 제1유형(출처표시) 조건으로 이용합니다. 사이트가 가격을 추정하거나
새로 조사한 값은 없습니다. 코드가 여러 개인 항목의 대표값은 심평원 공개 코드별 중간값의 중앙값으로
이 사이트가 계산하며, 추정한 가격이 아닙니다.</p>
<p>제증명수수료 4개 항목(진단서·영문 진단서·상해진단서·채용신체검사서)은 「의료기관의 제증명수수료 항목 및 금액에 관한 기준」(보건복지부고시 제2021-34호)의 상한이 있습니다(<a href="{LAW_CAP_URL}" target="_blank" rel="noopener">고시 원문</a>).
이 사이트는 신고 최고액이 고시 상한을 엄격히 초과(&gt;)하는 경우에만 ‘확인 필요’ 배지를 표시하며, 상한 이하라는 이유로 적법을 단정하거나 초과를 위법으로 단정하지 않습니다.</p>

<h2>2. 세 가지 날짜 — 통계 기준일 · 신고 가격 적용일 · 수집일</h2>
<p>이 사이트에는 서로 다른 날짜가 세 개 있고, 화면에서도 이름을 나눠 표시합니다.</p>
<ul>
  <li><strong>통계 기준일</strong>(<code>stdDate</code>) — 심평원이 공개한 항목별 통계(중간값·평균·최저·최고)의 기준일입니다.
  공공데이터포털 활용가이드(15001700)의 필드 정의는 ‘적용시작일’(stdDate)이며, 병원별 신고 가격의 신고 가격 적용일(<code>adtFrDd</code>, ‘적용개시일자’)과는 다른 필드입니다.
  이번 판은 {std_sentence}으로 구성했고, 가장 최근 통계 기준일은 <strong>{dot(std)}</strong>입니다.
  한 페이지 안에서 기준일이 다른 값을 섞지 않으며, 항목의 통계 기준일은 그 페이지 상단·요약 카드·‘자료 출처와 기준일’에 표시합니다.
  홈에는 항목별 통계 기준일 범위({std_range})를 표시합니다.</li>
  <li><strong>신고 가격 적용일</strong>(<code>adtFrDd</code>) — ‘병원별 신고 가격’ 표에서 각 병원 가격이 적용되는 시작일입니다.
  통계 기준일과 다른 필드이며, 항목과 병원에 따라 {ht['adt_min']}~{ht['adt_max']} 사이의 값이 붙어 있습니다(병원마다 다름).</li>
  <li><strong>수집일</strong> — 이 사이트가 심평원 원자료를 받아 반영한 날짜입니다.
  이번 판의 최신 수집·반영일은 <strong>{qrep['dates']['collected']}</strong>입니다 — 통계 {stats_collected or '—'} 판, 병원별 신고 가격 {ht.get('collected') or '—'} 수집 완료.
  통계는 {std_sentence}으로 항목별로 받았고, 병원별 신고 가격은 2026-12-19과 2026-12-20에 나눠 받아 {ht.get('collected') or '—'}에 완료했습니다.</li>
</ul>
<p><strong>반영 방식</strong> — 이 사이트는 자동으로 정기 갱신되지 않으며, 원자료 공개 상황에 맞춰 운영자가 수집 스크립트를 실행해 수동으로 반영합니다.
공공데이터포털 화면과 첨부 활용가이드의 갱신 주기 표기가 서로 달라, 이 사이트는 특정 주기를 단정하지 않습니다.</p>
<p>비급여 가격은 병원이 바꿀 수 있고 변경분은 다음 공개 때 반영되므로, 방문 전에 해당 병원의 고지로
확인하는 것이 가장 정확합니다.</p>

<h2>3. 중간값을 기준으로 쓰는 이유</h2>
<p>비급여 가격은 아주 비싼 병원 몇 곳이 평균을 위로 끌어올리기 쉽습니다. 단일 코드 항목에서 중간값은
병원을 가격순으로 세웠을 때 중앙에 오는 값이고, 코드가 여러 개인 항목은 코드별 중간값의 중앙값(대표값)을
씁니다(4장). 그래서 요약 카드와 순위 판단은 이 기준값으로 하고, 평균은 참고로 함께 표시합니다.
다만 여러 코드가 있는 항목은 코드를 합친 통합 평균을 표시하지 않습니다.</p>

<h2>4. 한 항목에 코드가 여러 개일 때</h2>
<p>{var_sentence}처럼 한 항목이 여러 코드로 나뉘는 경우가 있습니다(이번 판 {len(var_items)}개 항목). 이때는
<strong>전국 대표값과 지역·종별 대표값은 코드별 중간값의 중앙값</strong>이며, 전국 신고 최저~최고는 코드별 신고값
전체의 최저·최고입니다. ‘전국 대표값 대비’는 그 지역·종별 대표값을 코드별 전국 중간값의 중앙값(전국 대표값)과
비교한 값입니다.</p>
<p>항목 페이지의 ‘재료별·백신별·제품별·렌즈별 전국 중간값’ 표에 코드별 전국 값을 그대로 공개합니다. 표의 ‘코드별 평균’은
그 코드의 전국 평균이고, 코드를 합친 통합 평균은 코드 구성에 따라 값이 달라져 의미가 흔들리므로
대표값으로 쓰지 않고 화면에도 표시하지 않습니다.</p>
<p>MRI(뇌·허리·목·어깨·무릎)나 초음파처럼 부위·검사별로 코드가 나뉜 항목은 이 사이트에서 검사별로
각각 다른 항목 페이지로 다룹니다. 한 항목 안에 여러 코드가 섞인 위 {len(var_items)}개 항목과 달리,
그 페이지들은 코드가 하나씩입니다.</p>

<h2>5. 최저·최고를 그대로 두는 이유</h2>
<p>요약 카드의 전국 최저·최고는 병원이 신고한 값 가운데 가장 낮은 값과 높은 값입니다(코드가 여러 개인 항목은
코드별 신고 최저값 중 가장 낮은 값과 코드별 신고 최고값 중 가장 높은 값입니다). 이상치를 임의로
제거하지 않았습니다. 이벤트 가격, 특수 장비·재료, 다른 범위의 검사가 섞여 있을 수 있어 최저·최고만으로
판단하는 것은 권하지 않습니다.</p>

<h2>6. 병원별 신고 가격 표</h2>
<p>2026년 12월 19일부터 40개 항목 페이지에 <strong>병원별 신고 가격</strong> 표를 싣기 시작했고,
2026년 12월 20일 조절성 인공수정체 항목을 더해 지금은 {ht['items']}개 항목 페이지에 싣습니다.
같은 오픈API의 항목별 병원 목록(<code>getNonPaymentItemHospList2</code>)에서 받은 자료로, 병원급 이상 의료기관
{ht['hospitals']:,}곳이 심평원에 신고한 {ht['rows']:,}건({ht['items']}개 항목·{ht['codes']}개 코드)입니다.
병원별 <code>minPrc</code>~<code>maxPrc</code> 금액과 신고 가격 적용일(<code>adtFrDd</code>, {ht['adt_min']}~{ht['adt_max']}, 병원·항목마다 다름)을
그대로 옮겼습니다.</p>
<ul>
  <li><strong>정렬은 시·도 → 시군구 → 병원명 가나다순</strong>입니다. 가격순 정렬, 순위, 추천, 평점, 최저가 강조는 없습니다.</li>
  <li><strong>여러 코드가 있는 항목</strong>은 세부 항목(코드별 제품·재료·백신 이름) 열과 필터로 구분해 보여 줍니다.</li>
  <li><strong>신고 의료기관 수</strong>는 병원별 신고 가격 자료에서 시·도별로 집계한 고유 의료기관 수(요양기관 식별코드 <code>ykiho</code> 기준, 병원급 이상, 의원급 제외)이고, ‘신고 건수’는 복수 코드를 포함한 행 수입니다.
  항목 페이지의 시·도 표에 함께 표시하며, 신고 의료기관이 {SMALL_SAMPLE_MAX}곳 이하인 지역은 ‘표본 적음’으로 표시합니다
  (전체 {ss['total_pairs']}개 항목×시·도 중 {ss['small']}쌍 — {ss_parts}). {SMALL_SAMPLE_MAX}곳 이하이면 중간값·평균이 소수 병원의 신고가에 그대로 좌우되어 지역 대표값으로 보기 어렵습니다.
  이 수는 병원별 신고 가격 자료의 신고 시점 기준이라 통계 기준일의 심평원 공개 통계와 모집단 시점이 다를 수 있습니다.</li>
  <li><strong>0원으로 신고된 {ht['zero']}건</strong>은 무료를 뜻하지 않을 수 있어 금액 대신 ‘병원 확인 필요’로 표시했습니다. 행 자체는 지우지 않았습니다.</li>
  <li><strong>병원 홈페이지 링크</strong>는 원자료에 등록된 주소가 http/https 주소일 때만 병원명 옆에 붙입니다.</li>
  <li><strong>검색·필터는 브라우저 안에서만</strong> 동작합니다. 입력한 병원명은 서버로 보내지 않고 주소(URL)에도 쓰지 않습니다.</li>
  <li>병원별 표의 신고 가격 적용일(<code>adtFrDd</code>)과 위 지역·종별 통계의 기준일(<code>stdDate</code>)은 서로 다른 필드입니다.</li>
</ul>

<h2>7. 포함 범위와 한계</h2>
<ul>
  <li><strong>비의료인 운영</strong> — 이 사이트는 의료기관·의료인이 운영하지 않으며, 의료기관·의료인의 검수·감수를 받지 않았습니다. 의원급 가격은 심평원 공식 <a href="{HIRA_URL}" target="_blank" rel="noopener noreferrer">‘병·의원으로 조회하기’</a>에서 확인하세요.</li>
  <li><strong>병원급 이상만</strong> 들어 있습니다. 의원·치과의원·한의원은 원자료에 없어 표시되지 않습니다.</li>
  <li><strong>요약 수치는 통계, 병원별 표는 개별 병원의 신고값</strong>입니다. 특정 병원 견적과 직접 비교하려면 같은 조건인지 확인해야 합니다.</li>
  <li><strong>표시 금액은 고지의 효력이 없습니다.</strong> 실제 청구액은 해당 병원의 비급여 고지가 우선합니다.</li>
  <li>재료비·마취비·검사비·부가세 포함 여부는 병원마다 달라, 같은 항목도 총액이 달라집니다.</li>
  <li>지역 구분은 2026년 행정구역 기준이며, 광주와 전남은 ‘전남광주’로 통합되어 있습니다.</li>
  <li>병원별 과거 가격(2015~2016년 공개분)은 현재 가격으로 오해될 수 있어 싣지 않습니다. 병원별 표는 2026년 적용일 자료만 씁니다.</li>
</ul>

<h2>8. 확인되지 않은 정보는 싣지 않습니다</h2>
<p>오픈API에 없는 항목(예: CT, 틀니, 백내장 수술 행위)은 페이지를 만들지 않았습니다. 백내장 수술에 쓰는
비급여 치료재료인 조절성 인공수정체는 심평원 비급여 분류 ‘치료재료/조절성 인공수정체’ 코드가 통계와
병원별 목록에 공개되어 있어 {len(items)}번째 항목으로 싣습니다. 검색 수요가 있어도
자료가 없으면 임의 수치를 만들지 않는 것이 이 사이트의 원칙입니다.</p>

<h2>9. 검증 방법</h2>
<p>이 사이트는 배포 전에 두 개의 자동 검증 스크립트를 실행하고, 오류가 없을 때만 배포합니다.
이 검증은 데이터와 표기가 서로 맞는지 확인하는 정합성 검사이며, 의료기관·의료인의 의학적 검수·감수가 아닙니다.</p>
<ul>
  <li><strong><code>scripts/validate_site.py</code></strong> — 모든 HTML과 사이트맵을 대상으로 금액·표 수치와 원자료·데이터의 일치, 원자료 대조, 깨진 링크, canonical·제목·설명, 구조화 데이터(JSON-LD), GA4 태그 누락, 고시 상한 표시 등을 확인합니다. 오류가 있으면 배포하지 않습니다.</li>
  <li><strong><code>scripts/validate_data.py</code></strong> — 데이터 자체의 이상을 검사합니다. 치명 5종(<code>[data-stat]</code> 통계값 형식·범위, <code>[data-cross]</code> 데이터 소스 간 일치, <code>[data-dup]</code> 중복, <code>[data-zero]</code> 0원 신고 수, <code>[data-date]</code> 날짜)은 오류로 처리해 배포를 막고, 검수 후보 9종(<code>[rv-null-min]</code>, <code>[rv-zero]</code>, <code>[rv-cap-over]</code>, <code>[rv-range]</code>, <code>[rv-dup-name]</code>, <code>[rv-label]</code>, <code>[rv-extreme]</code>, <code>[rv-change]</code>, <code>[rv-date-order]</code>)은 배포를 막지 않고 별도로 기록해 검토합니다.</li>
  <li><strong>문장 확인</strong> — 페이지의 문장은 운영자(비의료인)가 직접 읽어 사실과 표현을 확인합니다. 확인되지 않은 추정은 넣지 않습니다.</li>
</ul>
<p>이 검증은 데이터 정합성 검사이며, 진료의 적정성이나 의학적 판단을 검증하지 않습니다.
이번 판의 자동 검증 결과(치명 오류·검수 후보 건수, 유형별 내역, 확인하지 못한 검증)는 아래 ‘10. 데이터 품질 정보’ 절에 빌드할 때마다 다시 계산해 싣습니다.</p>

{dq_html}

<p class="ic-links-inline"><a href="corrections.html">오류를 발견하셨나요? 정정 요청</a> ·
<a href="editorial-policy.html">편집 원칙</a></p>
"""

    editorial = """
<div class="callout">
  <span class="t">먼저 밝힙니다</span>
  진료비 지도는 의료기관·의료인이 운영하거나 의학적으로 검수·감수한 사이트가 아닙니다. 이 사이트는 비의료인(개인)이 운영합니다.
  이 페이지에서 ‘검수’는 데이터·표기 정합성의 자동 검증과 운영자의 문장 확인을 뜻하며, 의료기관·의료인의 의학적 검수·감수가 아닙니다.
</div>

<h2>1. 무엇을 하는 사이트인가</h2>
<p>진료비 지도는 건강보험심사평가원이 공개한 비급여 진료비 통계를 항목·지역·종별로 다시 정리해
보여 주는 <strong>정보 사이트</strong>입니다. 진료를 권유하거나 특정 병원을 추천·알선하지 않습니다.
이 사이트는 비의료인(개인)이 운영하며, 의료기관이나 의료인의 검수·감수를 받지 않았습니다.</p>

<h2>2. 편집 원칙</h2>
<ul>
  <li><strong>공공데이터만 씁니다.</strong> 병원 홈페이지 가격, 커뮤니티 후기, 추정치를 섞지 않습니다.</li>
  <li><strong>수치는 데이터에서 계산합니다.</strong> 페이지의 금액은 모두 수집 데이터에서 자동 계산되며, 손으로 적은 값이 없습니다.</li>
  <li><strong>출처와 기준일을 붙입니다.</strong> 모든 항목 페이지에 원자료, 기준일, 산출 방식을 표시합니다.</li>
  <li><strong>한계를 함께 씁니다.</strong> ‘공개 가격 ≠ 실제 총청구액’, 병원급만 수록, 최저·최고의 성격을 페이지마다 고지합니다.</li>
  <li><strong>순위를 만들지 않습니다.</strong> 병원별 표는 시·도 → 시군구 → 병원명 가나다순이고, 가격순 정렬·최저가 강조·평점·배지를 쓰지 않습니다.</li>
  <li><strong>없는 자료를 만들지 않습니다.</strong> API에 없는 항목은 비워 두고 그 사실을 밝힙니다.</li>
</ul>

<h2>3. 데이터 검수 절차(자동 검증·원자료 대조)</h2>
<p>이 페이지에서 ‘검수’는 의료기관·의료인의 의학적 검수·감수가 아니라, 데이터와 표기가 서로 맞는지 확인하는 자동 검증과 운영자의 문장 확인을 뜻합니다.</p>
<ol>
  <li>수집 스크립트가 API 응답을 그대로 저장하고, 기준일·코드 수·지역 수를 기록합니다.</li>
  <li><code>validate_data.py</code>가 데이터 이상을 검사합니다. 치명 규칙 위반은 배포를 막고, 검수 후보 규칙 위반은 배포를 막지 않고 기록해 별도로 검토합니다.</li>
  <li><code>validate_site.py</code>가 금액·표 수치와 데이터의 일치, 깨진 링크, GA4 태그 누락, canonical·제목 오류, 구조화 데이터, 고시 상한 표시 등을 전수 확인합니다. 오류가 있으면 배포하지 않습니다.</li>
  <li>문장은 운영자(비의료인)가 직접 읽어 사실과 표현을 확인합니다. 확인되지 않은 추정은 넣지 않으며, 의료기관·의료인의 의학적 검수·감수를 받지 않습니다.</li>
</ol>
<p>검증 방법과 규칙의 전체 내용은 <a href="methodology.html">산출 기준</a>의 ‘검증 방법’ 절에, 이번 판의 수집·검증 수치(최신 수집·반영일 <span data-dq="collected">__DQ_COLLECTED__</span> · 치명 <span data-dq="fatal_errors">__DQ_FATAL__</span>건 · 검수 후보 <span data-dq="review_total">__DQ_REVIEW__</span>건, 비차단)는 <a href="methodology.html#data-quality">데이터 품질 정보</a> 절에 정리했습니다.</p>

<h2>4. 특정 병원 추천·알선이 아닙니다</h2>
<p>이 사이트에는 병원별 순위, 평점, 추천, 예약 연결이 없습니다. 의료법 제27조는 환자를 특정 의료기관에
유인·알선하는 행위를 금지합니다. 진료비 지도는 지역·종별 통계와, 심평원이 공개한 병원별 신고 가격을
시·도 → 시군구 → 병원명 가나다순으로만 보여 주며(가격순 정렬 없음), 병원 선택은 진료와 상담을
통해 결정할 일입니다.</p>

<h2>5. 광고와 제휴</h2>
<p>현재 게재 중인 광고나 특정 병원의 제휴는 없습니다. 서버·도메인 비용을 충당하기 위해 Google AdSense 승인 후
디스플레이 광고를 게재할 수 있으며, 광고를 도입하게 되면 이 페이지와 <a href="privacy.html">개인정보처리방침</a>에 먼저 반영하고
광고임을 표시합니다. 광고가 통계·정렬·순위에 영향을 주지 않도록 합니다.</p>

<h2>6. 의학적 조언이 아닙니다</h2>
<p>이 사이트는 검사·시술의 필요성, 백신 선택, 치료 방법을 판단하지 않습니다. 가격 정보는 참고용이며,
진단과 치료는 의료기관에서 상담하세요.</p>

<h2>7. 정정</h2>
<p>원자료와 다른 값, 잘못된 링크, 표현 오류를 발견하면 <a href="corrections.html">정정 요청</a>으로
알려 주세요. 확인 후 고치고, 수정 날짜를 남깁니다. 접수 확인은 영업일 3일 이내에 1차 회신드립니다
(반영 시점은 확인 범위·난이도에 따라 별도 안내).</p>

<p class="ic-links-inline"><a href="methodology.html">산출 기준</a> ·
<a href="corrections.html">정정 요청</a></p>
"""

    editorial = (editorial
                 .replace("__DQ_COLLECTED__", esc(dq_vals["collected"]))
                 .replace("__DQ_FATAL__", esc(dq_vals["fatal_errors"]))
                 .replace("__DQ_REVIEW__", esc(dq_vals["review_total"])))
    log_html = render_correction_log()
    corrections = f"""
<p>이 사이트의 숫자는 공공데이터에서 자동으로 계산되지만, 표시 과정에서 오류가 생길 수 있습니다.
원자료와 다른 값, 깨진 링크, 잘못된 기준일, 표현 오류를 발견하면 알려 주세요. 확인 후 고치고
수정 날짜를 남깁니다.</p>

<h2>보내실 곳</h2>
<p>이메일 <a href="mailto:{EMAIL}">{EMAIL}</a></p>

<h2>함께 적어 주시면 좋은 것</h2>
<ul>
  <li>문제가 있는 페이지 주소(예: <code>/items/mri-lumbar.html</code>)</li>
  <li>화면에 보이는 값과, 원자료에서 확인한 값(가능하면 심평원 조회 화면의 기준일·지역·종별)</li>
  <li>사용하신 브라우저와 화면 크기(레이아웃 문제일 때)</li>
</ul>

<h2>처리 절차</h2>
<ol>
  <li>접수 후 원자료(심평원 오픈API)와 화면 값을 대조합니다. 접수 확인은 <strong>영업일 3일 이내</strong>에
      1차 회신드립니다(반영 시점은 확인 범위·난이도에 따라 별도 안내).</li>
  <li>표시 오류면 즉시 고치고 수정 날짜를 갱신합니다.</li>
  <li>원자료 자체가 다르면 심평원 비급여진료비정보의 해당 기준일 값을 확인해 안내드립니다.
      원자료 정정은 심평원에 문의하셔야 합니다.</li>
  <li>처리 결과를 회신합니다. 여러 건이면 한 번에 정리해 알려 드립니다.</li>
</ol>
<!-- CORRECTION_LOG:START -->
{log_html}
<!-- CORRECTION_LOG:END -->

<h2>자주 있는 문의</h2>
<details>
  <summary>우리 동네 의원 가격이 왜 없나요?</summary>
  <p>이 사이트가 쓰는 오픈API는 병원급 이상 의료기관만 제공합니다. 의원·치과의원·한의원은 원자료에
  없어 표시할 수 없습니다. 의원급은 심평원 공식 <a href="{HIRA_URL}" target="_blank" rel="noopener noreferrer">‘병·의원으로 조회하기’</a>에서 조회할 수 있습니다.</p>
</details>
<details>
  <summary>병원에서 받은 견적과 숫자가 다른데 잘못된 건가요?</summary>
  <p>이 사이트의 금액은 전국·지역·종별 중간값(코드가 여러 개인 항목은 대표값)이고, 개별 병원의 실제 견적과는 다를 수 있습니다. 재료·검사·
  마취 포함 범위가 다르면 같은 항목도 총액이 달라집니다. 병원 견적이 이례적으로 높거나 낮다면
  포함 범위를 확인해 보세요.</p>
</details>
<details>
  <summary>기준일이 지났는데 갱신은 언제 되나요?</summary>
  <p>이 사이트는 자동 정기 갱신이 아니며, 운영자가 원자료 공개 상황에 맞춰 수동으로 수집·반영합니다.
  원자료가 갱신되기 전에는 새 값을 만들 수 없으므로, 화면의 기준일이 오래되었다고 느껴지면 알려 주세요.</p>
</details>

<p class="ic-links-inline"><a href="methodology.html">산출 기준</a> ·
<a href="editorial-policy.html">편집 원칙</a></p>
"""
    contact = f"""
<p>진료비 지도에 대한 문의는 운영자 이메일로 받습니다. 오류 제보, 데이터 수정 요청, 그 밖의 일반 문의를
모두 같은 주소로 보내 주시면 확인 후 답변드립니다. 운영자는 의료인이 아니며, 이 메일은 자료 문의·정정 접수 용도입니다.
운영자와 운영 방식은 <a href="about.html">자료 소개</a>에서 확인할 수 있습니다.</p>

<h2>보내실 곳</h2>
<p>이메일 <a href="mailto:{EMAIL}">{EMAIL}</a></p>
<p>운영자가 직접 읽고 답변합니다. 접수하신 내용은 문의 답변 목적에만 사용하며, 다른 곳에 공개하거나
제삼자에게 넘기지 않습니다. 자세한 내용은 <a href="privacy.html">개인정보처리방침</a>을 참고하세요.</p>

<h2>어떤 문의를 받나요</h2>
<ul>
  <li><strong>오류 제보</strong> — 화면의 숫자, 기준일, 링크, 문장에 잘못된 점이 있을 때 알려 주세요.
      처리 절차는 <a href="corrections.html">정정 요청</a> 페이지에 정리해 두었습니다.</li>
  <li><strong>데이터 수정 요청</strong> — 이 사이트의 숫자는 심평원이 공개한 원자료에서 계산하므로, 표시 오류면
      바로 고치고 수정 날짜를 갱신합니다. 원자료 자체가 다르다고 판단되면 심평원 비급여진료비정보의
      해당 기준일 값을 확인해 안내드립니다. 원자료의 정정 자체는 심평원에 문의하셔야 합니다.</li>
  <li><strong>일반 문의</strong> — 사이트 이용, 자료 인용·출처 표기, 의견 제안, 광고·제휴 문의 등.
      현재 게재 중인 광고나 특정 병원의 제휴는 없으며, Google AdSense 승인 후 광고를 게재할 수 있습니다.</li>
</ul>

<h2>함께 적어 주시면 좋은 것</h2>
<ul>
  <li>문의 유형(오류 제보·데이터 수정 요청·일반 문의)</li>
  <li>해당 페이지 주소(예: <code>/items/mri-lumbar.html</code>)</li>
  <li>화면에 보이는 값과 원자료에서 확인한 값(가능하면 심평원 조회 화면의 기준일·지역·종별)</li>
  <li>답변을 받으실 이메일 주소</li>
</ul>

<h2>처리 절차</h2>
<ol>
  <li>메일을 확인한 뒤 원자료(심평원 오픈API)와 화면 값을 대조합니다. 접수 확인은 <strong>영업일 3일 이내</strong>에
      1차 회신드립니다(반영 시점은 확인 범위·난이도에 따라 별도 안내).</li>
  <li>표시 오류면 바로 고치고 수정 날짜를 갱신한 뒤, 처리 결과를 회신합니다.</li>
  <li>여러 건이면 한 번에 정리해 알려 드립니다.</li>
</ol>

<h2>알아 두실 점</h2>
<ul>
  <li>이 사이트는 진료를 권유하거나 특정 병원을 추천·알선하지 않습니다. 개별 병원의 진료나 가격 상담은
      해당 병원에 문의하세요.</li>
  <li>운영자는 의료인이 아니며, 이 사이트는 의료기관·의료인의 검수·감수를 받지 않았습니다.
      진료 상담이나 의학적 판단, 법률·세무 상담은 제공하지 않습니다.</li>
  <li>진료비 관련 제도 문의는 건강보험심사평가원(1644-2000)으로, 원자료 정정은 심평원에 문의하시면
      정확합니다.</li>
</ul>

<p class="ic-links-inline"><a href="corrections.html">정정 요청</a> ·
<a href="methodology.html">산출 기준</a> · <a href="editorial-policy.html">편집 원칙</a></p>
"""
    return {
        "methodology": trust_page(
            "methodology",
            f"산출 기준 — 중간값·기준일·한계 | {BRAND}",
            "비급여 진료비 통계의 출처, 기준일, 중간값 계산, 여러 코드 처리, 최저·최고, 포함 범위와 한계를 설명합니다.",
            "산출 기준",
            f"이 사이트의 숫자가 어디서 왔고 어떻게 계산됐는지, 무엇을 말할 수 없고 무엇을 말할 수 있는지 정리했습니다. 가장 최근 통계 기준일은 {dot(std)}입니다.",
            methodology, std),
        "editorial-policy": trust_page(
            "editorial-policy",
            f"편집 원칙 | {BRAND}",
            "비의료인 개인 운영과 데이터 검수 절차, 공공데이터만 사용하는 원칙, 특정 병원 추천·알선이 아니라는 점, 광고와 의학적 조언의 경계를 밝힙니다.",
            "편집 원칙",
            "진료비 지도가 무엇을 근거로 쓰고, 무엇을 하지 않는지 밝힙니다. 특정 병원을 추천하거나 알선하지 않습니다.",
            editorial, std),
        "corrections": trust_page(
            "corrections",
            f"정정 요청 — 오류 신고와 문의 | {BRAND}",
            f"진료비 지도의 오류를 알려 주는 방법과 처리 절차를 안내합니다. 문의 이메일 {EMAIL}.",
            "정정 요청",
            "숫자나 링크가 원자료와 다르면 알려 주세요. 확인 후 고치고 수정 날짜를 남깁니다.",
            corrections, std),
        "contact": trust_page(
            "contact",
            f"문의하기 — 오류 제보·수정 요청·일반 문의 | {BRAND}",
            f"진료비 지도 운영자에게 문의하는 방법을 안내합니다. 오류 제보, 데이터 수정 요청, 일반 문의를 이메일 {EMAIL}으로 받습니다.",
            "문의하기",
            "오류 제보, 데이터 수정 요청, 일반 문의를 받는 곳입니다. 운영자 이메일로 보내 주시면 확인 후 답변드립니다.",
            contact, std, published="2026-12-19"),
    }


# ── 사이트맵 ────────────────────────────────────────────────────────────
# ── 총비용 계산기 (/tools/total-cost-calculator.html) ─────────────────
# 계산기의 입력·금액은 모두 이 스크립트가 데이터에서 채운다(손으로 적은 금액 없음).
# 페이지의 마커 사이만 교체하므로 디자인·문장은 HTML 에서 고친다.
TCC_PARTS = ["mri_brain", "mri_spine", "mri_neck", "mri_shoulder", "mri_knee"]
TCC_CHIP = {
    "mri_brain": "뇌", "mri_spine": "허리", "mri_neck": "목",
    "mri_shoulder": "어깨", "mri_knee": "무릎",
}


def _tcc_item(it: dict, label: str = "") -> dict:
    s = it.get("stats") or {}
    return {
        "label": label or it["name"],
        "median": s.get("median"),
        "min": s.get("min"),
        "max": s.get("max"),
        "avg": s.get("avg"),
        "date": it.get("standard_date"),
        "sido": {r["sido"]: r["median"] for r in (it.get("by_sido") or [])},
        "sidoRange": {r["sido"]: [r.get("min"), r.get("max")] for r in (it.get("by_sido") or [])},
        "cl": {r["cl"]: r["median"] for r in (it.get("by_cl") or [])},
        "variants": [
            {"name": v["name"], "median": v["median"],
             "min": v.get("min"), "max": v.get("max")}
            for v in (it.get("variants") or [])
        ],
    }


def _range(min_v, max_v) -> str:
    if min_v in (None, "") and max_v in (None, ""):
        return "공개 범위 없음"
    if min_v in (None, ""):
        return f"최고 {won(max_v)}"
    if max_v in (None, ""):
        return f"최저 {won(min_v)}"
    return f"{won(min_v)} ~ {won(max_v)}"


def _sido_span(item: dict) -> str:
    rows = item.get("by_sido") or []
    if len(rows) < 2:
        return "–"
    lo = min(rows, key=lambda r: r["median"])
    hi = max(rows, key=lambda r: r["median"])
    return f"{esc(lo['sido'])} {won(lo['median'])} ~ {esc(hi['sido'])} {won(hi['median'])}"


def update_total_cost_calculator(items: list[dict]) -> None:
    path = SITE / "tools" / "total-cost-calculator.html"
    if not path.exists():
        raise SystemExit("tools/total-cost-calculator.html 이 없습니다.")
    text = path.read_text(encoding="utf-8")
    by = {it["id"]: it for it in items}
    for need in TCC_PARTS + ["mra_brain", "implant", "hair_transplant"]:
        if need not in by:
            raise SystemExit(f"계산기에 필요한 항목이 데이터에 없습니다: {need}")

    def put(marker: str, value: str) -> None:
        nonlocal text
        pattern = re.compile(rf"(<!-- {re.escape(marker)} -->)(.*?)(<!-- /{re.escape(marker)} -->)", re.S)
        if not pattern.search(text):
            raise SystemExit(f"total-cost-calculator.html 에 {marker} 마커가 없습니다.")
        text = pattern.sub(lambda m: m.group(1) + value + m.group(3), text)

    # 1) 계산기 데이터 (JS)
    implant = by["implant"]
    variants = implant.get("variants") or []
    default_index = next((i for i, v in enumerate(variants)
                          if v["median"] == (implant.get("stats") or {}).get("median")), 0)
    payload = {
        "items": {i: _tcc_item(by[i], by[i]["name"]) for i in TCC_PARTS + ["mra_brain", "implant", "hair_transplant"]},
        "parts": TCC_PARTS,
        "mra_id": "mra_brain",
        "implant_id": "implant",
        "implant_default": default_index,
        "hair_id": "hair_transplant",
    }
    payload["items"]["mra_brain"]["label"] = by["mra_brain"]["name"]
    put("TCC_DATA", '<script type="application/json" id="tcc-data">'
                    + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    + "</script>")

    # 2) MRI 부위 칩
    chips = "".join(
        f'<button type="button" data-part="{i}" aria-pressed="{"true" if i == TCC_PARTS[0] else "false"}">'
        f'{esc(TCC_CHIP.get(i, by[i]["name"]))} {(by[i].get("stats") or {}).get("median") and man_won((by[i]["stats"])["median"]) or "–"}</button>'
        for i in TCC_PARTS
    )
    put("TCC_PARTS", chips)

    # 3) 임플란트 재료 선택지
    opts = "".join(
        f'<option value="{n}">{esc(v["name"])} — 전국 중간값 {won(v["median"])}</option>'
        for n, v in enumerate(variants)
    )
    put("TCC_IMPLANT_OPTS", opts)

    # 4) 기준값 요약 (스크립트 없이도 보이는 숫자)
    mri_facts = "<dl class=\"tx-facts\">" + "".join(
        f'<div><dt>{esc(TCC_CHIP[i])} MRI</dt><dd>{won((by[i]["stats"])["median"])}</dd></div>' for i in TCC_PARTS
    ) + f'<div><dt>MRA (뇌혈관)</dt><dd>{won((by["mra_brain"]["stats"])["median"])}</dd></div>' \
      + '<div><dt>조영제·판독료</dt><dd>공개 데이터 없음</dd></div></dl>' \
      + '<p class="tx-caveat">2026년 심평원 공개분 전국 중간값입니다. 조영제를 쓰는 검사는 별도 코드로 청구되어 이 값보다 높습니다.</p>'
    put("TCC_FACTS:MRI", mri_facts)

    vmed = [v["median"] for v in variants]
    imp_facts = '<dl class="tx-facts">' \
        + f'<div><dt>대표값 (재료별 중간값의 중앙)</dt><dd>{won((implant["stats"])["median"])}</dd></div>' \
        + f'<div><dt>재료 {len(variants)}종 중간값</dt><dd>{won(min(vmed))} ~ {won(max(vmed))}</dd></div>' \
        + '<div><dt>뼈이식·상악동 거상</dt><dd>공개 데이터 없음</dd></div>' \
        + '</dl><p class="tx-caveat">1개(수술료+보철료) 기준 전국 대표값(재료별 중간값의 중앙값)입니다. 치과의원은 통계에 없습니다.</p>'
    put("TCC_FACTS:IMPLANT", imp_facts)

    hair = by["hair_transplant"]
    hs = hair["stats"]
    hair_facts = '<dl class="tx-facts">' \
        + f'<div><dt>500모 이상 1,000모 미만 전국 중간값 (수술료)</dt><dd>{won(hs["median"])}</dd></div>' \
        + f'<div><dt>전국 평균</dt><dd>{won(hs.get("avg"))}</dd></div>' \
        + f'<div><dt>전국 신고 범위</dt><dd>{_range(hs.get("min"), hs.get("max"))}</dd></div>' \
        + '<div><dt>검사·약제비</dt><dd>공개 데이터 없음</dd></div>' \
        + '</dl><p class="tx-caveat">심평원 신고값은 500모 이상 1,000모 미만 수술료의 통계입니다. 견적의 수술료와 비교할 때 같은 모수 구간인지 확인하세요.</p>'
    put("TCC_FACTS:HAIR", hair_facts)

    # 5) 부위·재료 표
    mri_rows = "".join(
        f'<tr><th scope="row"><a href="../items/{(by[i].get("slug") or i)}.html">{esc(by[i]["name"])}</a></th>'
        f'<td class="num"><b>{won((by[i]["stats"])["median"])}</b></td>'
        f'<td class="num range">{_range((by[i]["stats"]).get("min"), (by[i]["stats"]).get("max"))}</td>'
        f'<td class="range">{_sido_span(by[i])}</td></tr>'
        for i in TCC_PARTS
    )
    mra = by["mra_brain"]
    mri_rows += (f'<tr><th scope="row"><a href="../items/{mra.get("slug") or "mra-brain"}.html">{esc(mra["name"])}</a></th>'
                 f'<td class="num"><b>{won((mra["stats"])["median"])}</b></td>'
                 f'<td class="num range">{_range((mra["stats"]).get("min"), (mra["stats"]).get("max"))}</td>'
                 f'<td class="range">{_sido_span(mra)}</td></tr>')
    put("TCC_TABLE:MRI", '<table>\n<caption class="sr-only">MRI 부위별·MRA 전국 중간값과 전국 신고 범위, 지역 중간값 범위</caption>\n'
        '<thead><tr><th scope="col">부위</th><th scope="col">전국 중간값</th><th scope="col">전국 신고 범위</th><th scope="col">지역 중간값 범위(최저~최고 지역)</th></tr></thead>\n'
        f'<tbody>{mri_rows}</tbody>\n</table>')

    imp_rows = "".join(
        f'<tr><th scope="row">{esc(v["name"])}</th><td class="num"><b>{won(v["median"])}</b></td>'
        f'<td class="num range">{_range(v.get("min"), v.get("max"))}</td></tr>'
        for v in variants
    )
    put("TCC_TABLE:IMPLANT", '<table>\n<caption class="sr-only">임플란트 보철 재료별 1개 전국 중간값과 전국 신고 범위</caption>\n'
        '<thead><tr><th scope="col">보철 재료</th><th scope="col">재료별 전국 중간값(1개)</th><th scope="col">전국 신고 범위</th></tr></thead>\n'
        f'<tbody>{imp_rows}</tbody>\n</table>')

    hrows = (f'<tr><th scope="row">전국 중간값 (500모 이상 1,000모 미만 수술료)</th><td class="num"><b>{won(hs["median"])}</b></td></tr>'
             f'<tr><th scope="row">전국 평균</th><td class="num">{won(hs.get("avg"))}</td></tr>'
             f'<tr><th scope="row">전국 신고 범위</th><td class="num range">{_range(hs.get("min"), hs.get("max"))}</td></tr>')
    put("TCC_TABLE:HAIR", '<table>\n<caption class="sr-only">모발이식 500모 이상 1,000모 미만 수술료 전국 통계</caption>\n'
        '<thead><tr><th scope="col">구분</th><th scope="col">값</th></tr></thead>\n'
        f'<tbody>{hrows}</tbody>\n</table>')

    # 6) 수정일
    put("TCC_REV", dot(rev_for("tools/total-cost-calculator.html")))
    path.write_text(text, encoding="utf-8")


def update_medical_expense_credit() -> None:
    """세액공제 계산기 화면의 '최근 수정'을 JSON-LD dateModified·sitemap lastmod 와 같은 값으로 맞춘다.

    total-cost-calculator.html 의 TCC_REV 와 같은 방식으로 마커 사이만 교체한다
    (B-02: 예전에는 화면에 2026. 12. 9. 가 고정돼 있어 dateModified 와 어긋났다).
    """
    path = SITE / "tools" / "medical-expense-credit.html"
    if not path.exists():
        raise SystemExit("tools/medical-expense-credit.html 이 없습니다.")
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(r"(<!-- MEC_REV -->)(.*?)(<!-- /MEC_REV -->)", re.S)
    if not pattern.search(text):
        raise SystemExit("medical-expense-credit.html 에 MEC_REV 마커가 없습니다.")
    text = pattern.sub(lambda m: m.group(1) + dot(rev_for("tools/medical-expense-credit.html")) + m.group(3), text)
    path.write_text(text, encoding="utf-8")


def build_sitemap(items: list[dict], std: str) -> str:
    urls = [
        ("/", "1.0", "weekly"),
        ("/about.html", "0.6", "monthly"),
        ("/methodology.html", "0.7", "monthly"),
        ("/editorial-policy.html", "0.6", "monthly"),
        ("/corrections.html", "0.5", "monthly"),
        ("/contact.html", "0.4", "monthly"),
        ("/privacy.html", "0.3", "yearly"),
        ("/guides/", "0.7", "monthly"),
        ("/tools/medical-expense-credit.html", "0.8", "monthly"),
        ("/tools/total-cost-calculator.html", "0.8", "monthly"),
    ]
    guides = sorted(p.name for p in (SITE / "guides").glob("*.html") if p.name != "index.html")
    urls += [(f"/guides/{g}", "0.6", "monthly") for g in guides]
    urls += [(f"/items/{(it.get('slug') or it['id'])}.html", "0.9", "weekly") for it in items]

    def _rel(path: str) -> str:
        # sitemap 경로 → site/ 기준 파일 경로 (페이지별 수정일 rev_for 에 넘긴다)
        if path == "/":
            return "index.html"
        if path.endswith("/"):
            return path.lstrip("/") + "index.html"
        return path.lstrip("/")

    body = "".join(
        f"  <url>\n    <loc>{SITE_URL}{path}</loc>\n    <lastmod>{rev_for(_rel(path))}</lastmod>\n"
        f"    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>\n"
        for path, prio, freq in urls
    )
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + body + "</urlset>\n")


# ── 홈·소개 페이지 갱신 ─────────────────────────────────────────────────
def update_home(items: list[dict]) -> None:
    path = SITE / "index.html"
    text = path.read_text(encoding="utf-8")
    n = len(items)

    # 개수 문구
    text = text.replace("등 20개 비급여 항목의", f"등 {n}개 비급여 항목의")
    text = text.replace("통계로 20개 비급여 항목의", f"통계로 {n}개 비급여 항목의")
    text = text.replace('<b id="item-count">20</b>', f'<b id="item-count">{n}</b>')

    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(it["category"], []).append(it)
    var_n = sum(1 for it in items if is_variant(it))
    blocks = []
    for cat, its in groups.items():
        links = "".join(
            f'<a href="items/{(it.get("slug") or it["id"])}.html">{esc(it["name"])}'
            f'<span>{home_price_label(it)}{" · 대표값" if is_variant(it) else ""}</span></a>'
            for it in its
        )
        blocks.append(f"""<div class="item-group">
          <h3>{esc(cat)} <small>{len(its)}개</small></h3>
          <div class="item-links">{links}</div>
        </div>""")
    section = f"""<!-- ITEM_INDEX:START -->
  <section class="section" aria-labelledby="item-pages-title" id="item-pages">
    <div class="wrap">
      <h2 id="item-pages-title">항목별 상세 페이지</h2>
      <p class="sub">항목마다 전용 페이지에서 전국 3수치, 시·도별 표, 병원 종별 표, 안내받은 금액 비교, 자주 묻는 질문을 볼 수 있습니다. 금액은 {n}개 항목의 전국 중간값(‘대표값’ 배지 {var_n}개 항목은 코드별 중간값의 중앙값)입니다.</p>
      <div class="item-index">
        {''.join(blocks)}
      </div>
      <p class="table-note">‘대표값’ 표시 {var_n}개 항목은 코드별 중간값의 중앙값(대표값)입니다. 항목을 누르면 지역별 표와 신고 가격 비교 화면으로 이동합니다.</p>
    </div>
  </section>
  <!-- ITEM_INDEX:END -->"""
    text = re.sub(r"<!-- ITEM_INDEX:START -->.*?<!-- ITEM_INDEX:END -->", section, text, flags=re.S)
    if "<!-- ITEM_INDEX:START -->" not in text:
        marker = '  <section class="section" aria-labelledby="faq-title">'
        assert marker in text
        text = text.replace(marker, section + "\n\n" + marker, 1)

    # 소개 문구: 20개 → n개 (남아 있는 경우)
    text = text.replace("비급여 20개 항목", f"비급여 {n}개 항목")
    # 제목·설명(og:description 포함)의 '40개 비급여 항목' 같은 항목 수도 실제 개수로 맞춘다.
    text = re.sub(r"\d+개 비급여 항목", f"{n}개 비급여 항목", text)
    path.write_text(text, encoding="utf-8")


def update_about(items: list[dict], std: str, meta: dict) -> None:
    path = SITE / "about.html"
    text = path.read_text(encoding="utf-8")
    names = []
    groups: dict[str, list[str]] = {}
    for it in items:
        groups.setdefault(it["category"], []).append(it["name"])
    parts = [f"{cat} {len(v)}종" for cat, v in groups.items()]
    summary = f"총 {len(items)}개 — " + " · ".join(parts)
    row = f'<tr><td>항목</td><td>{esc(summary)}</td></tr>'
    text = re.sub(r"<tr><td>항목</td><td>.*?</td></tr>", row, text, count=1)
    text = text.replace("<td>20개 — 도수치료", "<td>37개 — 도수치료")
    # 항목 수·병원별 표 합계·적용일을 manifest 와 맞춘다(손으로 고치지 않는다).
    ht = hosp_totals()
    text = re.sub(r"\d+개 항목 페이지의 ‘병원별 신고 가격’ 표에 실었습니다",
                  f"{ht['items']}개 항목 페이지의 ‘병원별 신고 가격’ 표에 실었습니다", text)
    text = re.sub(r"\d+개 항목 페이지 아래의 ‘병원별 신고 가격’ 표",
                  f"{ht['items']}개 항목 페이지 아래의 ‘병원별 신고 가격’ 표", text)
    text = re.sub(r"<strong>전국 [\d,]+곳 · [\d,]+건</strong>\(\d+개 항목·\d+개 코드\)",
                  f"<strong>전국 {ht['hospitals']:,}곳 · {ht['rows']:,}건</strong>"
                  f"({ht['items']}개 항목·{ht['codes']}개 코드)", text)
    text = re.sub(r"— \d+개 항목·\d+개 코드, 전국 [\d,]+곳·[\d,]+건",
                  f"— {ht['items']}개 항목·{ht['codes']}개 코드, "
                  f"전국 {ht['hospitals']:,}곳·{ht['rows']:,}건", text)
    text = re.sub(r"0원으로 신고된 \d+건", f"0원으로 신고된 {ht['zero']}건", text)
    text = re.sub(r"\d{4}-\d{2}-\d{2}~\d{4}-\d{2}-\d{2}",
                  f"{ht['adt_min']}~{ht['adt_max']}", text)
    # 세 가지 날짜(통계 기준일·신고 가격 적용일·수집일) — 모두 데이터에서 계산해 마커 사이에 넣는다.
    std_dates = sorted({it.get("standard_date") for it in items if it.get("standard_date")})
    std_txt = " · ".join(dot(d) for d in std_dates)
    collected = max([x for x in (meta.get("generated_date"), ht.get("collected")) if x] or [""])
    about_dates = (
        '<p>\n'
        '        심평원이 공개하는 원자료는 갱신될 수 있으며, 이 사이트의 숫자는 운영자가 수집 스크립트를 실행해 반영한 시점의 스냅샷입니다.\n'
        '        자동으로 정기 갱신되지 않으며, 원자료 공개 상황에 맞춰 운영자가 수동으로 반영합니다.\n'
        '        이 사이트에는 날짜가 세 개 있습니다. <strong>통계 기준일</strong>(<code>stdDate</code>)은 심평원이 공개한 '
        f'항목별 통계의 기준일로, 이번 판은 {std_txt}(항목마다 다름)입니다. 홈에는 항목별 범위를, 항목 페이지에는 그 항목의 통계 기준일을 표시합니다.\n'
        '        <strong>신고 가격 적용일</strong>(<code>adtFrDd</code>)은 ‘병원별 신고 가격’ 표의 각 병원 가격이 적용되는 '
        f"시작일입니다({ht['adt_min']}~{ht['adt_max']}, 병원마다 다름).\n"
        '        <strong>수집일</strong>은 이 사이트가 원자료를 받아 반영한 날짜로, 최신 수집·반영일은 '
        f"{collected}(통계 {meta.get('generated_date') or '—'} 판 · 병원별 신고 가격 {ht.get('collected') or '—'} 수집 완료)입니다. "
        f'통계는 {std_txt} 응답(항목마다 다름)을 {collected} 판으로 통합 반영했고, 병원별 신고 가격은 2026-12-19과 2026-12-20에 나눠 받았습니다.\n'
        '        비급여 가격은 병원이 바꾸면 다음 공개 때 반영되므로, 방문 전에 병원 고지로 한 번 더 확인하시길 권합니다.\n'
        '      </p>'
    )
    text = re.sub(r"<!-- ABOUT_DATES:START -->.*?<!-- ABOUT_DATES:END -->",
                  lambda m: "<!-- ABOUT_DATES:START -->\n      " + about_dates + "\n      <!-- ABOUT_DATES:END -->",
                  text, flags=re.S)
    # 새 백내장 항목을 '이 API에 없는 항목' 예시에서 빼고 설명을 고친다.
    text = re.sub(
        r"<td>이 API에 없는 항목</td><td>.*?</td>",
        "<td>이 API에 없는 항목</td><td>CT(전산화단층촬영), 틀니, 백내장 수술 행위는 공개 항목에 없어 "
        "싣지 않았습니다. 백내장 수술에 쓰는 비급여 치료재료인 조절성 인공수정체는 심평원 비급여 "
        "분류 ‘치료재료/조절성 인공수정체’ 코드가 통계와 병원별 목록에 공개되어 있어 41번째 항목으로 "
        "싣습니다. 없는 자료를 만들지 않는다는 원칙은 같습니다</td>",
        text, count=1)
    try:
        rd = datetime.strptime(rev_for("about.html"), "%Y-%m-%d")
        text = re.sub(r"(<p class=\"meta-line\"[^>]*>최초 작성 [^<]*?· 최근 수정 )[^<]+(</p>)",
                      lambda m: m.group(1) + f"{rd.year}년 {rd.month}월 {rd.day}일" + m.group(2),
                      text, count=1)
    except ValueError:
        pass
    path.write_text(text, encoding="utf-8")


def update_footers() -> None:
    # 404.html은 자체 최소 푸터(홈·가이드·개인정보처리방침, © 2026–2027 진료비 지도.)를 유지한다(2027-01-03, P4-14e).
    pages = [SITE / "index.html", SITE / "about.html", SITE / "privacy.html"]
    pages += sorted((SITE / "guides").glob("*.html"))
    for p in pages:
        text = p.read_text(encoding="utf-8")
        prefix = "../" if p.parent.name == "guides" else ""
        new = footer(prefix).replace("</body>\n</html>\n", "")
        text2, n = re.subn(r'<footer class="site-foot">.*?</footer>', new.rstrip(), text, flags=re.S)
        if n:
            p.write_text(text2, encoding="utf-8")
        else:
            print(f"  ! 푸터를 찾지 못함: {p}")


# ── 홈 첫 상태 정적 렌더 (P1) ────────────────────────────────────────
def update_home_static(items: list[dict], meta: dict) -> None:
    import static_home

    path = SITE / "index.html"
    blocks = static_home.build_static(items, meta)
    text = static_home.apply_to_home(path.read_text(encoding="utf-8"), blocks)
    if blocks["region-toggle-hidden"] == "true":
        text = text.replace('id="region-toggle" aria-expanded="false"',
                            'id="region-toggle" aria-expanded="false" hidden')
    path.write_text(text, encoding="utf-8")


# ── 가이드: 병원 종별·지역별 가격 차이 (P2) ────────────────────────
def _cl_prices(item: dict) -> dict[str, int]:
    return {r["cl"]: r["median"] for r in (item.get("by_cl") or [])}


def _ratio(a: int, b: int) -> str:
    return f"{a / b:.2f}".rstrip("0").rstrip(".") + "배"


def _hosp_json(slug: str) -> dict:
    """항목 페이지의 병원별 신고 가격 슬림 JSON(site/data/hosp/{slug}.json)."""
    return json.loads((SITE / "data" / "hosp" / f"{slug}.json").read_text(encoding="utf-8"))


def _pctile(vals: list[int], p: float) -> float:
    v = sorted(vals)
    k = (len(v) - 1) * p
    f, c = math.floor(k), math.ceil(k)
    return v[f] if f == c else v[f] + (v[c] - v[f]) * (k - f)


def _code_medians(h: dict) -> list[tuple[float, str]]:
    """코드별 중간값(각 병원 최저 신고가 기준, 0원 제외)과 코드 세부명."""
    by: dict[int, list[int]] = defaultdict(list)
    for r in h["rows"]:
        if r[2] > 0:
            by[r[1]].append(r[2])
    return sorted((statistics.median(v), h["codes"][ci][1]) for ci, v in by.items())


def _top_classes(cl: dict) -> list[str]:
    mx = max(cl.values())
    return [k for k, v in cl.items() if v == mx]


def guide_type_price_extra(items: list[dict]) -> str:
    """가이드 9~12절 — 41개 항목 전수 비교·종별 내부 범위·공개 밖 4개 종별·선택 체크리스트.

    모든 수치는 data/nonpay.json(공식 종별 통계)과 site/data/hosp/*.json(병원별 신고 표)에서
    계산한다. 병원별 표에서 집계한 값은 문장·표 캡션에 그 출처를 밝힌다.
    """
    by_id = {it["id"]: it for it in items}

    # ── 9절: 종별 중간값 순서 (종별 2개 이상 공개 항목 전수, 관리급여 전환 항목 제외) ──
    order = []
    for it in items:
        cl = _cl_prices(it)
        if len(cl) < 2:
            continue
        order.append({"it": it, "cl": cl, "ratio": max(cl.values()) / min(cl.values())})
    n_with_cl = len(order)
    ranked = [r for r in order if r["it"]["id"] not in CONVERTED_INFO]
    n_ranked = len(ranked)
    hi_sup = [r for r in ranked if _top_classes(r["cl"]) == ["상급종합"]]
    hi_hosp = sorted([r for r in ranked if _top_classes(r["cl"]) == ["병원"]], key=lambda r: -r["ratio"])
    strict = [r for r in ranked
              if r["cl"].get("상급종합", 0) > r["cl"].get("종합병원", 0) > r["cl"].get("병원", 0) > 0]
    sup_low = [r for r in ranked
               if r["cl"].get("상급종합") == min(r["cl"].values()) and r["ratio"] > 1]
    same = [r for r in ranked if r["ratio"] <= 1.05]
    hi_gen = [r for r in ranked if _top_classes(r["cl"]) == ["종합병원"]]
    tie_top = [r for r in ranked if len(_top_classes(r["cl"])) > 1]
    exact = sorted(r["it"]["name"] for r in ranked if r["ratio"] == 1.0)

    rows_t4 = []
    for r in hi_hosp:
        it, cl = r["it"], r["cl"]
        cells = "".join(f'<td class="num">{twon(cl.get(c))}</td>' for c in ("상급종합", "종합병원", "병원"))
        rows_t4.append(f'<tr><th scope="row"><a href="../items/{it.get("slug") or it["id"]}.html">'
                       f'{esc(it["name"])}</a></th>{cells}'
                       f'<td class="num"><b>{_ratio(max(cl.values()), min(cl.values()))}</b></td></tr>')

    # 조절성 인공수정체 — 코드별 종별 우위·고가 구간 비중·신고 기관 수
    cat = _hosp_json("cataract-multifocal")
    cat_by: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in cat["rows"]:
        if r[2] > 0:
            cat_by[r[1]][cat["cl"][cat["hosp"][r[0]][3]]].append(r[2])
    cat_cnt = {"상급종합": 0, "종합병원": 0, "병원": 0, "동일": 0}
    cat_multi_codes = 0
    for d in cat_by.values():
        if len(d) < 2:
            continue
        cat_multi_codes += 1
        meds = {k: statistics.median(v) for k, v in d.items()}
        tops = [k for k, v in meds.items() if v == max(meds.values())]
        cat_cnt["동일" if len(tops) > 1 else tops[0]] += 1
    cat_p75 = int(round(_pctile([r[2] for r in cat["rows"] if r[2] > 0], 0.75)))
    cat_share = {}
    for cl in ("상급종합", "종합병원", "병원"):
        vals = [r[2] for r in cat["rows"] if r[2] > 0 and cat["cl"][cat["hosp"][r[0]][3]] == cl]
        n_hi = sum(1 for v in vals if v >= cat_p75)
        cat_share[cl] = (n_hi, len(vals), (n_hi / len(vals) * 100) if vals else 0)
    cat_hosp = Counter(cat["cl"][hh[3]] for hh in cat["hosp"])
    cat_cm = _code_medians(cat)
    cat_cl = _cl_prices(by_id["cataract_iol"])

    # 드림렌즈 — 코드별 종별 우위·신고 기관 수
    dl = _hosp_json("dreamlens")
    dl_by: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for r in dl["rows"]:
        if r[2] > 0:
            dl_by[r[1]][dl["cl"][dl["hosp"][r[0]][3]]].append(r[2])
    dl_cnt = {"상급종합": 0, "종합병원": 0, "병원": 0, "동일": 0}
    for d in dl_by.values():
        meds = {k: statistics.median(v) for k, v in d.items()}
        tops = [k for k, v in meds.items() if v == max(meds.values())]
        dl_cnt["동일" if len(tops) > 1 else tops[0]] += 1
    dl_hosp = Counter(dl["cl"][hh[3]] for hh in dl["hosp"])
    dl_cl = _cl_prices(by_id["dreamlens"])

    # 예방접종 — 제품 코드 구성(0.5mL 비중·백신 제품 비중)과 코드별 종별 중간값
    ha = _hosp_json("hepatitis-a-vaccine")
    ha_dose = defaultdict(lambda: [0, 0])
    for r in ha["rows"]:
        cl = ha["cl"][ha["hosp"][r[0]][3]]
        ha_dose[cl][1] += 1
        if "0.5" in ha["codes"][r[1]][1]:
            ha_dose[cl][0] += 1
    ha_share = {cl: (a / b * 100 if b else 0) for cl, (a, b) in ha_dose.items()}
    ha_by: dict[int, list[int]] = defaultdict(list)
    for r in ha["rows"]:
        if r[2] > 0:
            ha_by[r[1]].append(r[2])
    ha_small = sorted(statistics.median(v) for ci, v in ha_by.items() if "0.5" in ha["codes"][ci][1])
    ha_large = sorted(statistics.median(v) for ci, v in ha_by.items() if "0.5" not in ha["codes"][ci][1])
    ha_cl = _cl_prices(by_id["hep_a"])

    pn = _hosp_json("pneumococcal-vaccine")
    pn_code: dict[str, Counter] = defaultdict(Counter)
    pn_rows: dict[str, int] = defaultdict(int)
    for r in pn["rows"]:
        cl = pn["cl"][pn["hosp"][r[0]][3]]
        pn_code[cl][r[1]] += 1
        pn_rows[cl] += 1
    pn_top = {cl: [(pn["codes"][ci][1], n / pn_rows[cl] * 100) for ci, n in pn_code[cl].most_common(2)]
              for cl in ("상급종합", "병원")}

    def _code_cl_med(h: dict, match: str, cl: str):
        ci = next((i for i, c in enumerate(h["codes"]) if match in c[1]), None)
        if ci is None:
            return None
        vals = [r[2] for r in h["rows"] if r[1] == ci and r[2] > 0 and h["cl"][h["hosp"][r[0]][3]] == cl]
        return statistics.median(vals) if vals else None

    pn_prev_med = (_code_cl_med(pn, "프리베나", "상급종합"), _code_cl_med(pn, "프리베나", "병원"))
    pn_box_med = (_code_cl_med(pn, "박스뉴반스", "상급종합"), _code_cl_med(pn, "박스뉴반스", "병원"))
    pn_cl = _cl_prices(by_id["pneumococcal"])

    # 시력교정술·재활 — 신고 기관 수
    lk = _hosp_json("lasik")
    lk_hosp = Counter(lk["cl"][hh[3]] for hh in lk["hosp"])
    lk_cl = _cl_prices(by_id["lasik"])
    pl = _hosp_json("prolotherapy-spine")
    pl_hosp = Counter(pl["cl"][hh[3]] for hh in pl["hosp"])
    pl_cl = _cl_prices(by_id["prolo"])

    # ── 표 5: 공식 종별 통계의 신고 최저~최고 (중간값과 같은 원자료) ──
    t5 = []
    for iid in ("mri_spine", "us_thyroid", "room_1p", "implant"):
        it = by_id.get(iid)
        if not it:
            continue
        bcl = {r["cl"]: r for r in (it.get("by_cl") or [])}
        cls = [c for c in ("상급종합", "종합병원", "병원") if c in bcl]
        for j, c in enumerate(cls):
            b = bcl[c]
            head = ""
            if j == 0:
                head = (f'<th scope="row" rowspan="{len(cls)}">'
                        f'<a href="../items/{it.get("slug") or it["id"]}.html">{esc(it["name"])}</a></th>')
            if b.get("min") and b.get("max"):
                rng = f'{twon(b["min"])}~{twon(b["max"])}'
                rt = _ratio(b["max"], b["min"])
            else:
                rng, rt = "–", "–"
            t5.append(f'<tr>{head}<td>{esc(c)}</td><td class="num"><b>{twon(b.get("median"))}</b></td>'
                      f'<td class="num">{rng}</td><td class="num">{rt}</td></tr>')

    # MRI(허리) 병원별 표 집계 — 중간값 집중도와 종별 간 범위 겹침
    mr = _hosp_json("mri-lumbar")
    mr_by: dict[str, list[int]] = defaultdict(list)
    for r in mr["rows"]:
        if r[2] > 0:
            mr_by[mr["cl"][mr["hosp"][r[0]][3]]].append(r[2])
    mr_cl = _cl_prices(by_id["mri_spine"])
    mr_bcl = {r["cl"]: r for r in (by_id["mri_spine"].get("by_cl") or [])}
    mr_cl_bw, mr_cl_gn, mr_cl_sup = mr_bcl["병원"], mr_bcl["종합병원"], mr_bcl["상급종합"]
    mr_off_med = mr_cl.get("병원", 0)
    bw, gn = mr_by["병원"], mr_by["종합병원"]
    bw_at = sum(1 for v in bw if v == mr_off_med)
    bw_p10, bw_p90 = int(round(_pctile(bw, 0.10))), int(round(_pctile(bw, 0.90)))
    gn_le = sum(1 for v in gn if v <= mr_off_med)

    # 범위(최저≠최고) 신고가 많은 항목
    rng_items = []
    zero_rows = 0
    for it in items:
        slug = it.get("slug") or it["id"]
        try:
            h = _hosp_json(slug)
        except FileNotFoundError:
            continue
        rows = h["rows"]
        zero_rows += sum(1 for r in rows if not (r[2] > 0))
        rng_n = sum(1 for r in rows if r[2] > 0 and r[2] != r[3])
        if rows:
            rng_items.append((rng_n / len(rows), it["name"], rng_n, len(rows)))
    rng_items.sort(reverse=True)
    rng_top = rng_items[:4]
    rng_imp = next((x for x in rng_items if x[1].startswith("임플란트")), None)
    rng_mri = next((x for x in rng_items if x[1].startswith("MRI (허리")), None)

    # 코드가 여러 개인 항목의 코드별 중간값 범위
    imp_cm = _code_medians(_hosp_json("dental-implant"))
    inl_cm = _code_medians(_hosp_json("dental-inlay"))
    flu_cm = _code_medians(_hosp_json("flu-vaccine"))
    shg_cm = _code_medians(_hosp_json("shingles-vaccine"))

    # ── 표 6: 공개 종별 통계(3종별) 밖 4개 종별 — 병원별 신고 표 집계 ──
    t6_specs = [("room_2p", "요양병원"), ("room_3p", "요양병원"), ("room_1p", "요양병원"),
                ("room_1p", "한방병원"), ("room_1p", "정신병원"), ("chuna", "한방병원"),
                ("mri_spine", "한방병원"), ("crown", "치과병원")]
    t6 = []
    t6_val = {}
    for iid, cl in t6_specs:
        it = by_id.get(iid)
        if not it:
            continue
        h = _hosp_json(it.get("slug") or it["id"])
        vals = [r[2] for r in h["rows"] if r[2] > 0 and h["cl"][h["hosp"][r[0]][3]] == cl]
        n_h = sum(1 for hh in h["hosp"] if h["cl"][hh[3]] == cl)
        tot = len(h["hosp"])
        med = statistics.median(vals) if vals else None
        t6_val[(iid, cl)] = (n_h, tot, med)
        t6.append(f'<tr><th scope="row"><a href="../items/{it.get("slug") or it["id"]}.html">'
                  f'{esc(it["name"])}</a></th><td>{esc(cl)}</td>'
                  f'<td class="num">{n_h:,}곳</td><td class="num">{tot:,}곳</td>'
                  f'<td class="num"><b>{twon(med)}</b></td></tr>')

    two_cl = by_id["room_2p"].get("by_cl") or []
    three_cl = by_id["room_3p"].get("by_cl") or []
    if len(two_cl) == 1:
        two_txt = f"종별 ‘{two_cl[0]['cl']}’ 1개 값({won(two_cl[0]['median'])})만 있고"
    elif not two_cl:
        two_txt = "값이 없고"
    else:
        two_txt = f"{len(two_cl)}개 값이 있고"
    three_txt = "값이 없습니다" if not three_cl else f"{len(three_cl)}개 값이 있습니다"

    def _share_txt(n: int, tot: int) -> str:
        return f"{n / tot * 100:.1f}%" if tot else "–"

    r2s = t6_val.get(("room_2p", "요양병원"))
    r3s = t6_val.get(("room_3p", "요양병원"))
    r2_pct = _share_txt(r2s[0], r2s[1]) if r2s else "–"
    r3_pct = _share_txt(r3s[0], r3s[1]) if r3s else "–"
    r1_yo = t6_val.get(("room_1p", "요양병원"))
    r1_han = t6_val.get(("room_1p", "한방병원"))
    r1_jeong = t6_val.get(("room_1p", "정신병원"))
    ch_val = t6_val.get(("chuna", "한방병원"))
    mr_han = t6_val.get(("mri_spine", "한방병원"))
    cr_den = t6_val.get(("crown", "치과병원"))

    rng_txt = ", ".join(f"{esc(nm)} {n / tot * 100:.1f}%({n:,}/{tot:,}건)" for _, nm, n, tot in rng_top)
    imp_txt = (f"임플란트 (1치아)는 {rng_imp[0] * 100:.1f}%({rng_imp[2]:,}/{rng_imp[3]:,}건)"
               if rng_imp else "임플란트 (1치아)")
    mri_txt = (f"MRI (허리·요천추)는 {rng_mri[0] * 100:.1f}%({rng_mri[2]:,}/{rng_mri[3]:,}건)"
               if rng_mri else "MRI (허리·요천추)")
    exact_txt = ", ".join(exact)
    pn_sup_top = pn_top["상급종합"]
    pn_hosp_top = pn_top["병원"]

    extra = f"""<p>표 1~3이 종별·지역 차이의 요약이라면, 아래 9~12절에서는 종별 중간값의 순서가 뒤집히는 항목(표 4), 같은 종별 안에서도 갈리는 가격 폭(표 5), 공개 종별 통계에 없는 4개 종별(표 6), 진료 전에 확인할 체크리스트를 다룹니다.</p>

      <h2 id="s9">9. 종별 순서가 뒤집히는 항목 — {n_ranked}개 항목 전수 비교</h2>
      <p>종별 중간값(코드가 여러 개인 항목은 종별 대표값)이 2개 이상 공개된 {n_with_cl}개 항목 가운데 관리급여로 전환된 도수치료를 뺀 {n_ranked}개 항목을 모두 세어 봤습니다. 상급종합 중간값이 가장 높은 항목은 {len(hi_sup)}개(그중 {len(strict)}개가 상급종합 &gt; 종합병원 &gt; 병원 순)이고, 종별 ‘병원’ 중간값이 가장 높은 항목은 {len(hi_hosp)}개, 종합병원 중간값이 가장 높은 항목은 {len(hi_gen)}개, 두 개 이상 종별이 같은 값으로 가장 높은 항목은 {len(tie_top)}개입니다. 또한 최고와 최저의 차이가 1.05배 이하로 작은 항목이 {len(same)}개 있고, 상급종합 중간값이 가장 낮은 항목도 {len(sup_low)}개 있습니다. 종별 중간값이 정확히 같은 항목은 {esc(exact_txt)}입니다.</p>

      <section aria-labelledby="htp-t4">
        <h3 id="htp-t4">표 4. 종별 ‘병원’ 중간값이 가장 높은 {len(hi_hosp)}개 항목 — 2026년 종별 중간값</h3>
        <p>‘상급종합이 항상 가장 비싸다’는 통념과 순서가 다른 항목들입니다. 신고 기관 수가 적은 종별은 한두 곳의 가격이 중간값을 움직일 수 있어, 아래 항목별 해설에서 신고 기관 수도 함께 확인하세요.</p>
        <p class="table-unit">(단위: 원)</p>
        <div class="table-wrap">
          <table class="htp-table">
            <caption class="sr-only">종별 ‘병원’ 중간값이 가장 높은 비급여 항목 {len(hi_hosp)}개</caption>
            <thead><tr><th scope="col">항목</th><th scope="col">상급종합</th><th scope="col">종합병원</th><th scope="col">병원</th><th scope="col">최고÷최저</th></tr></thead>
            <tbody>{''.join(rows_t4)}</tbody>
          </table>
        </div>
        <p class="table-note">금액은 병원급 이상 의료기관의 신고값 중 중간값(심평원 공개 종별 통계)이며, 코드가 여러 개인 항목은 코드별 중간값의 중앙값(대표값)입니다. 통계 기준일은 항목마다 다릅니다. 최고÷최저는 가장 높은 종별 중간값을 가장 낮은 종별 중간값으로 나눈 값입니다.</p>
      </section>

      <h3>조절성 인공수정체 — 2개 이상 종별이 신고한 코드 {cat_multi_codes}개 중 {cat_cnt['병원']}개에서 ‘병원’ 대표값이 가장 높았습니다</h3>
      <p>2026년 12월 추가된 조절성 인공수정체 (다초점·난시교정 등)는 종별 대표값이 상급종합 {won(cat_cl.get('상급종합'))}, 종합병원 {won(cat_cl.get('종합병원'))}, 병원 {won(cat_cl.get('병원'))}으로, 종별 ‘병원’이 상급종합의 {_ratio(cat_cl['병원'], cat_cl['상급종합'])}입니다. 전체 {len(cat['codes'])}개 제품 코드의 코드별 중간값도 {won(int(cat_cm[0][0]))}부터 {won(int(cat_cm[-1][0]))}까지로 벌어져 있습니다. 2개 이상 종별이 신고한 {cat_multi_codes}개 코드만 놓고 봐도 {cat_cnt['병원']}개 코드에서 종별 ‘병원’ 대표값이 가장 높았습니다(종합병원 {cat_cnt['종합병원']}개, 상급종합 {cat_cnt['상급종합']}개, 같음 {cat_cnt['동일']}개).</p>
      <p>신고 건 중 상위 25% 가격대({won(cat_p75)} 이상) 비중은 상급종합 {cat_share['상급종합'][2]:.1f}%(신고 {cat_hosp['상급종합']}곳), 종합병원 {cat_share['종합병원'][2]:.1f}%(신고 {cat_hosp['종합병원']}곳), 종별 ‘병원’ {cat_share['병원'][2]:.1f}%(신고 {cat_hosp['병원']}곳) 순이었습니다. 종별 ‘병원’은 신고 기관이 {cat_hosp['병원']}곳으로 적어 개별 병원의 가격 책정이 중간값에 미치는 영향이 크고, 취급하는 렌즈 제품 코드의 구성도 함께 반영된 결과로 보입니다. 이 항목은 렌즈(치료재료) 코드이므로 수술 전 검사·수술료·사후 관리가 신고 금액에 포함됐는지는 병원마다 다를 수 있어 <a href="../items/cataract-multifocal.html">항목 페이지</a>와 견적서에서 확인해야 합니다.</p>

      <h3>드림렌즈 — {len(dl['codes'])}개 코드 중 {dl_cnt['병원']}개에서 ‘병원’ 대표값이 가장 높았습니다</h3>
      <p>드림렌즈 (각막교정렌즈)는 상급종합 {won(dl_cl.get('상급종합'))}, 종합병원 {won(dl_cl.get('종합병원'))}, 병원 {won(dl_cl.get('병원'))}으로 상급종합에서 종별 ‘병원’으로 갈수록 대표값이 높아지는 역전 항목입니다. {len(dl['codes'])}개 제품 코드 중 {dl_cnt['병원']}개에서 ‘병원’ 대표값이 가장 높았고 {dl_cnt['동일']}개는 같았습니다. 신고한 기관은 상급종합 {dl_hosp['상급종합']}곳, 종합병원 {dl_hosp['종합병원']}곳, 병원 {dl_hosp['병원']}곳으로 모두 적어, 한두 곳의 신고 가격이 중간값을 움직일 수 있습니다.</p>

      <h3>예방접종 — 같은 백신이라도 제품 코드 구성이 다르면 종별 대표값이 달라집니다</h3>
      <p>A형간염 예방접종의 종별 대표값은 상급종합 {won(ha_cl.get('상급종합'))}, 종합병원 {won(ha_cl.get('종합병원'))}, 병원 {won(ha_cl.get('병원'))}입니다. 이름은 같아도 0.5mL 제품 {len(ha_small)}개 코드(코드별 중간값 {won(int(ha_small[0]))}~{won(int(ha_small[-1]))})와 1.0mL·성인용 제품 {len(ha_large)}개 코드(코드별 중간값 {won(int(ha_large[0]))}~{won(int(ha_large[-1]))})로 나뉩니다. 신고 건 중 0.5mL 제품 비중은 상급종합 {ha_share['상급종합']:.1f}%, 종합병원 {ha_share['종합병원']:.1f}%, 병원 {ha_share['병원']:.1f}%로 종별마다 달랐습니다.</p>
      <p>폐렴구균 예방접종의 종별 대표값(상급종합 {won(pn_cl.get('상급종합'))}, 종합병원 {won(pn_cl.get('종합병원'))}, 병원 {won(pn_cl.get('병원'))})도 {len(pn['codes'])}개 백신 제품의 구성이 다릅니다. 상급종합 신고 건은 {esc(pn_sup_top[0][0])}({pn_sup_top[0][1]:.0f}%)·{esc(pn_sup_top[1][0])}({pn_sup_top[1][1]:.0f}%) 순인 반면, 병원 신고 건은 {esc(pn_hosp_top[0][0])}({pn_hosp_top[0][1]:.0f}%)·{esc(pn_hosp_top[1][0])}({pn_hosp_top[1][1]:.0f}%) 순이었습니다. 같은 제품 코드 안에서도 상급종합 중간값이 더 낮은 경우가 있습니다. 프리베나13주는 상급종합 {won(pn_prev_med[0])}, 병원 {won(pn_prev_med[1])}이고, 박스뉴반스는 상급종합 {won(pn_box_med[0])}, 병원 {won(pn_box_med[1])}입니다.</p>
      <p>이처럼 같은 항목 이름 안에 제품 코드가 여러 개인 백신은 어떤 제품을 비교하는지 맞추지 않으면 종별 차이를 잘못 읽을 수 있습니다. 항목 페이지의 ‘세부 항목’ 필터에서 제품명을 먼저 확인하세요.</p>

      <h3>시력교정술·재활 시술 — 신고 기관이 적은 종별의 중간값은 주의해서 읽어야 합니다</h3>
      <p>라식 (시력교정술)은 상급종합 {won(lk_cl.get('상급종합'))}, 종합병원 {won(lk_cl.get('종합병원'))}, 병원 {won(lk_cl.get('병원'))}인데, 신고 기관은 상급종합 {lk_hosp['상급종합']}곳, 종합병원 {lk_hosp['종합병원']}곳, 병원 {lk_hosp['병원']}곳뿐입니다. 증식치료 (척추부위)는 상급종합 {won(pl_cl.get('상급종합'))}, 종합병원 {won(pl_cl.get('종합병원'))}, 병원 {won(pl_cl.get('병원'))}이고, 신고 기관은 상급종합 {pl_hosp['상급종합']}곳, 종합병원 {pl_hosp['종합병원']}곳, 병원 {pl_hosp['병원']}곳(전체 {len(pl['hosp']):,}곳)입니다. 종별 중간값은 그 종별 신고 기관들의 중앙에 오는 값이라, 신고 기관이 적으면 몇 곳의 가격에 따라 크게 흔들립니다.</p>

      <h2 id="s10">10. 같은 종별 안에서도 가격은 갈린다</h2>
      <p>종별 중간값은 한 줄 요약입니다. 같은 종별·같은 항목 안에서도 병원마다 신고가가 달라, 종별 사이 차이보다 종별 안의 폭이 더 큰 경우가 많습니다.</p>

      <section aria-labelledby="htp-t5">
        <h3 id="htp-t5">표 5. 같은 종별 안의 신고 최저~최고 — 공개 종별 통계(복수 코드는 대표값)</h3>
        <p>종별 중간값과 함께 그 종별의 신고 최저·최고값을 봤습니다. 최고÷최저가 큰 항목일수록 같은 종별 안에서 병원별 신고가가 넓게 퍼져 있습니다.</p>
        <p class="table-unit">(단위: 원)</p>
        <div class="table-wrap">
          <table class="htp-table">
            <caption class="sr-only">MRI·갑상선 초음파·상급병실료·임플란트의 종별 중간값(임플란트는 대표값)과 신고 최저~최고 범위</caption>
            <thead><tr><th scope="col">항목</th><th scope="col">종별</th><th scope="col">중간값</th><th scope="col">신고 최저~최고</th><th scope="col">최고÷최저</th></tr></thead>
            <tbody>{''.join(t5)}</tbody>
          </table>
        </div>
        <p class="table-note">신고 최저·최고는 심평원 공개 종별 통계의 값입니다. 코드가 여러 개인 임플란트의 종별 값은 코드별 중간값의 중앙값(대표값)이며, 신고 최저·최고는 코드별 신고값 전체의 최저·최고입니다. 일부 병원의 매우 낮거나 높은 신고가 포함되어 범위가 넓게 보일 수 있습니다.</p>
      </section>

      <p>MRI (허리·요천추)의 종별 중간값은 {won(mr_cl.get('상급종합'))}과 {won(mr_cl.get('병원'))} 사이 {_ratio(mr_cl['상급종합'], mr_cl['병원'])}(약 {mr_cl['상급종합'] / mr_cl['병원']:.1f}배) 차이이지만, 종별 ‘병원’의 신고 범위는 {won(mr_cl_bw['min'])}~{won(mr_cl_bw['max'])}으로 {_ratio(mr_cl_bw['max'], mr_cl_bw['min'])}입니다. 종합병원 최저 신고가 {won(mr_cl_gn['min'])}은 종별 ‘병원’ 중간값 {won(mr_cl.get('병원'))}보다 낮고, 종별 ‘병원’ 최고 신고가 {won(mr_cl_bw['max'])}은 상급종합 최저 신고가 {won(mr_cl_sup['min'])}보다 높습니다. 종별끼리 가격 범위가 서로 겹칩니다.</p>
      <p><a href="../items/mri-lumbar.html#hosp">MRI (허리·요천추) 병원별 신고 가격 표</a>에서 직접 집계해 보면, 종별 ‘병원’ {len(bw):,}곳 중 {bw_at:,}곳({_share_txt(bw_at, len(bw))})이 종별 중간값 {won(mr_off_med)}으로 신고했고 10~90% 구간은 {won(bw_p10)}~{won(bw_p90)}이었습니다. 종합병원 {len(gn):,}곳 중 {gn_le:,}곳({_share_txt(gn_le, len(gn))})은 종별 ‘병원’ 중간값 이하로 신고했습니다.</p>

      <h3>이유 1 — 같은 이름 안에 제품·재료 코드가 여러 개</h3>
      <p>임플란트 (1치아)는 재료 코드가 {len(imp_cm)}개입니다. 병원별 신고 가격표에서 각 병원의 최저 신고가를 코드별로 모아 중간값을 내면 {won(int(imp_cm[0][0]))}({esc(imp_cm[0][1])})에서 {won(int(imp_cm[-1][0]))}({esc(imp_cm[-1][1])})까지로 {won(int(imp_cm[0][0]))}~{won(int(imp_cm[-1][0]))} 범위입니다. 인레이 (재료별)는 {len(inl_cm)}개 코드 {won(int(inl_cm[0][0]))}~{won(int(inl_cm[-1][0]))}, 독감(인플루엔자) 예방접종은 백신 제품 {len(flu_cm)}개 코드 {won(int(flu_cm[0][0]))}~{won(int(flu_cm[-1][0]))}, 대상포진 예방접종은 {len(shg_cm)}개 코드 {won(int(shg_cm[0][0]))}~{won(int(shg_cm[-1][0]))}, 조절성 인공수정체는 {len(cat_cm)}개 코드 {won(int(cat_cm[0][0]))}~{won(int(cat_cm[-1][0]))}입니다. 이 값들은 병원별 신고 가격표(각 병원 최저 신고가, 0원 제외)에서 직접 집계한 코드별 중간값이므로, 심평원 공개 코드별 통계를 싣는 항목 페이지의 ‘재료별 전국 중간값’ 표와 산출 기준·값이 다를 수 있습니다. 제품이 다른 데서 오는 차이이므로 코드를 맞추지 않은 비교는 의미가 작습니다.</p>

      <h3>이유 2 — 한 병원이 ‘최저~최고’ 범위로 신고하는 경우</h3>
      <p>신고 가격이 하나의 숫자가 아니라 범위로 들어오는 경우도 많습니다. 행 단위로 최저와 최고가 다른 범위 신고는 {rng_txt} 등에서 60% 안팎이었고, {imp_txt}, {mri_txt}였습니다. 같은 병원 안에서도 조건에 따라 금액이 나뉠 수 있다는 뜻이지만, 자료에는 범위가 나뉘는 이유(시간대·옵션·횟수 등)가 표시되지 않으므로 병원 고지에서 확인해야 합니다. 0원으로 신고된 {zero_rows}건은 병원별 표에서 ‘병원 확인 필요’로 표시됩니다.</p>

      <h3>이유 3 — 무엇이 포함된 금액인지 드러나지 않습니다</h3>
      <p>공개 자료에는 신고 가격만 있고, 조영제·진정제·판독료·재료비·마취비·부가세·입원료·식대가 포함됐는지는 담겨 있지 않습니다. 수면 위내시경의 ‘진정관리료’나 조절성 인공수정체처럼 항목 자체가 비용의 일부만 가리키는 경우도 있습니다. 같은 검사·시술이라도 한 병원은 재료비를 따로 받고 다른 병원은 포함해 받을 수 있습니다.</p>
      <p>종별 중간값과 신고 범위는 그 항목의 가격 수준을 가늠하는 참고값입니다. 실제로 낼 금액은 그 병원의 비급여 고지와 견적서에서 같은 코드·같은 포함 범위를 놓고 확인하세요.</p>

      <h2 id="s11">11. 공개 종별 통계에 없는 4개 종별 — 요양병원·치과병원·한방병원·정신병원</h2>
      <p>심평원이 공개하는 종별 통계(표 1~5)는 상급종합·종합병원·병원 3종별이 기준입니다. 반면 항목 페이지의 ‘병원별 신고 가격’ 표에는 병원급 이상 7개 종별(상급종합·종합병원·병원·요양병원·치과병원·한방병원·정신병원)이 모두 담겨 있습니다. 종별 통계에는 잘 드러나지 않는 나머지 4개 종별의 신고 현황을 정리했습니다.</p>

      <section aria-labelledby="htp-t6">
        <h3 id="htp-t6">표 6. 공개 종별 통계 밖 4개 종별이 신고한 항목 — 병원별 신고 표 집계</h3>
        <p class="table-unit">(단위: 원)</p>
        <div class="table-wrap">
          <table class="htp-table">
            <caption class="sr-only">요양병원·한방병원·정신병원·치과병원의 신고 기관 수와 중간값</caption>
            <thead><tr><th scope="col">항목</th><th scope="col">종별</th><th scope="col">신고 기관</th><th scope="col">전체 신고 기관</th><th scope="col">중간값</th></tr></thead>
            <tbody>{''.join(t6)}</tbody>
          </table>
        </div>
        <p class="table-note">항목 페이지의 병원별 신고 가격 표에서 직접 집계했습니다(각 병원의 최저 신고가, 0원 신고 제외). 수집 시점이 공개 종별 통계와 달라 공식 통계와 금액이 조금 다를 수 있습니다.</p>
      </section>

      <p>특히 상급병실료 차액 2·3인실은 공개 종별 통계가 거의 비어 있습니다. 2인실은 {two_txt}, 3인실은 {three_txt}. 병원별 신고 표를 보면 2인실은 전체 {r2s[1]:,}곳 중 {r2s[0]:,}곳({r2_pct}), 3인실은 {r3s[1]:,}곳 중 {r3s[0]:,}곳({r3_pct})이 요양병원입니다. 공개 종별 통계만 보면 요양병원 대부분의 신고가 빠져 보이는 셈입니다.</p>
      <p>MRI (허리·요천추)는 한방병원 {mr_han[0]}곳도 신고했는데, 이들의 중간값 {won(mr_han[2])}은 종별 ‘병원’ {won(mr_cl.get('병원'))}보다 높고 종합병원 {won(mr_cl.get('종합병원'))}보다 낮습니다. 상급병실료 차액(1인실·1일)은 요양병원 {r1_yo[0]}곳({won(r1_yo[2])}), 한방병원 {r1_han[0]}곳({won(r1_han[2])}), 정신병원 {r1_jeong[0]}곳({won(r1_jeong[2])})이 신고해 종별마다 중간값이 달랐고, 치과병원은 크라운 (지르코니아) {cr_den[0]}곳, 한방병원은 추나요법 (복잡추나) {ch_val[0]}곳 등 종별마다 주로 신고하는 항목이 다릅니다.</p>

      <h2 id="s12">12. 진료 전 종별 선택 체크리스트</h2>
      <p>종별 중간값은 진료를 어디서 받을지 정하는 기준이 아니라, 같은 조건의 가격을 견줘 보는 참고값입니다. 진료 전에 아래 순서로 확인해 보세요.</p>
      <h3>1) 이 항목이 비급여인지, 급여인지</h3>
      <p>건강보험이 적용되는 급여 항목은 종별에 따라 본인부담률이 다릅니다. 일반 환자 외래 기준으로 상급종합병원은 진찰료 전액 + 나머지 요양급여비용의 60%, 종합병원은 50%(읍·면 45%), 병원급은 40%(읍·면 35%), 의원은 30%입니다(임신부·1세 미만 영유아 등에는 별도 비율). 비급여 항목은 이 비율과 관계없이 병원이 고지한 금액을 전액 냅니다. 한 진료 안에 급여와 비급여가 섞일 수 있으니 진료비 계산서·영수증에서 구분해 확인하세요.</p>
      <h3>2) 상급종합병원 외래라면 요양급여의뢰서·본인부담</h3>
      <p>상급종합병원 외래는 1단계 요양기관에서 받은 요양급여의뢰서(또는 상급종합병원 진료가 필요하다는 의사소견이 담긴 건강검진 결과서)를 내고 받는 2단계 요양급여입니다. 응급환자, 분만, 치과, 등록 장애인·재활 치료의 재활의학과, 가정의학과, 해당 기관 근무자, 혈우병 환자 등 규칙이 정한 경우를 빼고 이를 내지 않으면 요양급여 절차를 따르지 않은 것으로 보아 진료비 전액을 본인이 부담합니다(국민건강보험 요양급여의 기준에 관한 규칙 제2조, 국민건강보험법 시행규칙 별표 6). 의뢰서를 발급받아 가면 같은 급여 진료의 본인부담이 달라지므로, 상급종합병원을 찾을 때는 먼저 의뢰서가 필요한지 확인하세요.</p>
      <h3>3) 같은 코드·같은 조건인지</h3>
      <p>이름이 같은 검사·시술도 부위(MRI 뇌·목·허리·어깨·무릎), 조영제 사용 여부, 일반·정밀 구분(복부·유방 초음파), 재료(임플란트·인레이 재료), 백신 제품, 1회·묶음 여부에 따라 코드가 다릅니다. 견적을 받을 때는 심평원 항목명과 코드(항목 페이지에 표시)를 함께 적어 두면 같은 조건인지 비교하기 쉽습니다.</p>
      <h3>4) 총액에 무엇이 포함되는지</h3>
      <p>공개 통계의 금액은 병원이 신고한 가격일 뿐, 조영제·진정제·판독료·재료비·마취비·부가세·입원료·식대가 포함됐는지는 항목마다 다릅니다. ‘조영제와 판독료가 포함된 금액인지’, ‘이 금액이 언제부터 적용되는지’를 상담 때 확인하세요.</p>
      <h3>5) 의원급 가격은 심평원에서 확인</h3>
      <p>이 사이트의 통계와 병원별 신고 가격 표에는 병원급 이상 의료기관만 담깁니다. 동네 의원·치과의원·한의원의 가격은 심평원이 2026년 9월 3일부터 공개하는 비급여 진료비용 정보에서 <a href="{NP_PRICE_URL}" target="_blank" rel="noopener noreferrer">‘병·의원으로 조회하기’</a>로 확인할 수 있습니다(전체 74,449개 기관, 753개 항목 공개).</p>
      <h3>6) 내가 볼 병원은 항목 페이지의 병원별 표에서</h3>
      <p><a href="../#compare">가격 비교 화면</a>에서 항목과 지역·종별 중간값을 본 뒤, 항목 페이지 아래의 ‘병원별 신고 가격’ 표(예: <a href="../items/mri-lumbar.html#hosp">MRI (허리·요천추) 병원별 신고 가격</a>)에서 시·도, 종별, 세부 항목, 병원명으로 신고 가격과 병원 고지 링크를 확인할 수 있습니다. 정렬은 가나다순이며 순위·추천이 아닙니다. 신고 후 가격이 바뀔 수 있으므로 방문 전에 그 병원의 비급여 고지로 한 번 더 확인하세요.</p>"""
    return extra


def guide_type_price_blocks(items: list[dict], sidos: list[str], std: str) -> dict[str, str]:
    by_id = {it["id"]: it for it in items}

    # 표 A — 영상검사·재활 항목의 종별 중간값
    rows_a = []
    for iid in ("mri_brain", "mri_spine", "mri_neck", "mra_brain", "us_abdomen",
                "us_breast", "shockwave"):
        it = by_id.get(iid)
        if not it:
            continue
        cl = _cl_prices(it)
        if len(cl) < 2:
            continue
        vals = [cl.get(c) for c in ("상급종합", "종합병원", "병원")]
        nums = [v for v in vals if v]
        ratio = _ratio(max(nums), min(nums)) if nums else "–"
        cells = "".join(f'<td class="num">{twon(v) if v else "–"}</td>' for v in vals)
        rows_a.append(f'<tr><th scope="row"><a href="../items/{it.get("slug") or it["id"]}.html">'
                      f'{esc(it["name"])}</a></th>{cells}<td class="num">{ratio}</td></tr>')

    # 표 B — MRI(허리) 시·도 중간값
    spine = by_id.get("mri_spine") or items[0]
    national = (spine.get("stats") or {}).get("median") or 1
    rows_b = []
    for r in sorted(spine.get("by_sido") or [], key=lambda x: -x["median"]):
        diff = round((r["median"] / national - 1) * 100)
        tone = "mid" if abs(diff) < 3 else ("up" if diff > 0 else "down")
        rows_b.append(f'<tr><th scope="row">{esc(r["sido"])}</th>'
                      f'<td class="num"><b>{twon(r["median"])}</b></td>'
                      f'<td class="num">{twon(r.get("avg"))}</td>'
                      f'<td class="num"><span class="badge {tone}">{pct(r["median"], national)}</span></td></tr>')

    # 표 C — 종별 격차가 큰 항목 (종별 중간값이 2개 이상 공개된 항목 중 관리급여 전환 도수치료 제외 = 38개)
    ranked = []
    for it in items:
        cl = _cl_prices(it)
        if len(cl) < 2 or it["id"] in CONVERTED_INFO:
            continue
        hi_cl, hi = max(cl.items(), key=lambda kv: kv[1])
        lo_cl, lo = min(cl.items(), key=lambda kv: kv[1])
        if not lo:
            continue
        ranked.append((hi / lo, it, hi_cl, hi, lo_cl, lo))
    ranked.sort(key=lambda x: -x[0])
    rows_c = []
    for ratio, it, hi_cl, hi, lo_cl, lo in ranked[:10]:
        rows_c.append(f'<tr><th scope="row"><a href="../items/{it.get("slug") or it["id"]}.html">'
                      f'{esc(it["name"])}</a></th>'
                      f'<td class="num">{esc(lo_cl)} {twon(lo)}</td>'
                      f'<td class="num">{esc(hi_cl)} {twon(hi)}</td>'
                      f'<td class="num"><b>{ratio:.2f}배</b></td></tr>')

    top = ranked[0] if ranked else None
    low_hi = min(ranked, key=lambda x: x[0]) if ranked else None
    # 비교 대상 수 — 종별 중간값이 2개 이상 공개된 항목(39)에서 관리급여 전환 도수치료를 뺀 수(38)
    order_all_base = sum(1 for it in items if len(_cl_prices(it)) >= 2)
    tables = f"""<section aria-labelledby="htp-t1">
        <h3 id="htp-t1">표 1. 같은 항목, 다른 종별 — 2026년 종별 중간값</h3>
        <p>종별 차이가 큰 항목과 작은 항목이 한눈에 보입니다. 마지막 열은 가장 비싼 종별이 가장 싼 종별의 몇 배인지를 나타냅니다.</p>
        <p class="table-unit">(단위: 원)</p>
        <div class="table-wrap">
          <table class="htp-table">
            <caption class="sr-only">영상검사·재활 항목의 상급종합·종합병원·병원 중간값과 격차</caption>
            <thead><tr><th scope="col">항목</th><th scope="col">상급종합</th><th scope="col">종합병원</th><th scope="col">병원</th><th scope="col">최고÷최저</th></tr></thead>
            <tbody>{''.join(rows_a)}</tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="htp-t2">
        <h3 id="htp-t2">표 2. 같은 검사, 다른 지역 — {esc(spine['name'])} 시·도 중간값</h3>
        <p>같은 검사도 지역에 따라 중간값이 달라집니다. 아래는 {len(spine.get('by_sido') or [])}개 시·도의 중간값을 높은 순서로 세운 표입니다.</p>
        <p class="table-unit">(단위: 원)</p>
        <div class="table-wrap">
          <table class="htp-table">
            <caption class="sr-only">{esc(spine['name'])} 시·도별 중간값과 전국 대비</caption>
            <thead><tr><th scope="col">지역</th><th scope="col">중간값</th><th scope="col">평균</th><th scope="col">전국 중간값 대비</th></tr></thead>
            <tbody>{''.join(rows_b)}</tbody>
          </table>
        </div>
        <p class="table-note">지역 중간값은 그 지역 병원들의 신고값을 모은 값입니다. 병원 수가 적은 지역은 몇 곳의 가격이 중간값을 크게 움직일 수 있습니다. ‘전남광주’는 2026년 7월 1일 전남광주통합특별시(약칭 광주특별시) 출범에 따라 전남과 광주가 한 행으로 표시됩니다.</p>
      </section>

      <section aria-labelledby="htp-t3">
        <h3 id="htp-t3">표 3. 종별 격차가 큰 항목 — 비교 가능한 {len(ranked)}개 항목 중 상위 10</h3>
        <p>종별 중간값이 2개 이상 공개된 {order_all_base}개 항목에서 관리급여로 전환된 도수치료를 뺀 {len(ranked)}개 항목이 비교 대상입니다. 이 가운데 종별 격차가 가장 큰 것은 <strong>{esc(top[1]['name']) if top else '–'} {f'{top[0]:.2f}배' if top else ''}</strong>이고, 가장 작은 것은 {esc(low_hi[1]['name']) if low_hi else '–'} {f'{low_hi[0]:.2f}배' if low_hi else ''}입니다. 격차가 크다는 것은 병원 규모에 따라 같은 항목의 부담이 크게 달라진다는 뜻입니다.</p>
        <p class="table-unit">(단위: 원)</p>
        <div class="table-wrap">
          <table class="htp-table">
            <caption class="sr-only">종별 중간값 격차가 큰 비급여 항목 10개</caption>
            <thead><tr><th scope="col">항목</th><th scope="col">가장 낮은 종별</th><th scope="col">가장 높은 종별</th><th scope="col">격차</th></tr></thead>
            <tbody>{''.join(rows_c)}</tbody>
          </table>
        </div>
        <p class="table-note">상급종합병원이 항상 가장 비싼 것은 아닙니다. 표에서 항목별 순서를 확인하세요. 금액은 병원급 이상 신고값의 중간값이며 통계 기준일은 항목마다 다릅니다.</p>
      </section>"""

    # FAQ 3문항 (화면과 JSON-LD 가 같은 문장을 쓴다)
    brain = by_id.get("mri_brain") or spine
    cl_spine = _cl_prices(spine)
    faq = [
        (f"같은 {esc(spine['name'])}인데 왜 병원마다 가격이 "
         f"{f'약 {max(cl_spine.values()) / min(cl_spine.values()):.1f}배' if len(cl_spine) > 1 else '–'}까지 차이 나나요?",
         f"비급여는 병원이 가격을 직접 정합니다. 2026년 심평원 통계에서 {esc(spine['name'])}의 종별 중간값은 "
         f"상급종합 {won(cl_spine.get('상급종합'))}, 종합병원 {won(cl_spine.get('종합병원'))}, "
         f"병원 {won(cl_spine.get('병원'))}으로 최대 "
         f"{f'약 {max(cl_spine.values()) / min(cl_spine.values()):.1f}배' if len(cl_spine) > 1 else '–'} 차이가 납니다. "
         "장비·인력·환자 구성이 다르기 때문입니다."),
        ("우리 지역 중간값은 어디서 볼 수 있나요?",
         f"위 표 2에서 {esc(spine['name'])}의 시·도 중간값을 볼 수 있습니다. 가장 낮은 지역은 "
         f"{esc(min(spine.get('by_sido') or [{'sido': '–', 'median': 0}], key=lambda r: r['median'])['sido'])} "
         f"{won(min((r['median'] for r in (spine.get('by_sido') or [])), default=None))}, 가장 높은 지역은 "
         f"{esc(max(spine.get('by_sido') or [{'sido': '–', 'median': 0}], key=lambda r: r['median'])['sido'])} "
         f"{won(max((r['median'] for r in (spine.get('by_sido') or [])), default=None))}입니다. "
         "항목별 시·도 표는 각 항목 페이지에 있습니다."),
        ("여기 나온 금액을 병원에 제시해도 되나요?",
         "금액은 병원이 신고한 값의 통계이며 고지의 효력이 없습니다. 실제 청구 금액은 그 병원의 비급여 고지가 "
         "우선합니다. 상담할 때 ‘이 항목이 비급여로 얼마인지, 재료비·판독료·마취비가 포함인지’를 확인하는 데 "
         "쓰는 것이 적절합니다."),
    ]
    # 4번째 FAQ — 종별 순서 역전(9절·표 4와 같은 수치)
    order_all = []
    for it in items:
        cl = _cl_prices(it)
        if len(cl) >= 2:
            order_all.append((it, cl, max(cl.values()) / min(cl.values())))
    ranked_all = [r for r in order_all if r[0]["id"] not in CONVERTED_INFO]
    n_hi_sup = sum(1 for _, cl, _ in ranked_all if _top_classes(cl) == ["상급종합"])
    n_hi_hosp = sum(1 for _, cl, _ in ranked_all if _top_classes(cl) == ["병원"])
    cat_cl = _cl_prices(by_id["cataract_iol"]) if "cataract_iol" in by_id else {}
    dl_cl = _cl_prices(by_id["dreamlens"]) if "dreamlens" in by_id else {}
    faq.append((
        "상급종합병원이 항상 가장 비싼가요?",
        f"아닙니다. 종별 중간값이 2개 이상 공개된 {len(order_all)}개 항목 중 관리급여로 전환된 도수치료를 뺀 "
        f"{len(ranked_all)}개를 세어 보면, 상급종합병원 중간값이 가장 높은 항목은 {n_hi_sup}개, "
        f"종별 ‘병원’ 중간값이 가장 높은 항목은 {n_hi_hosp}개입니다. 예를 들어 코드가 여러 개인 항목의 종별 대표값(코드별 중간값의 중앙값)은 조절성 인공수정체 "
        f"상급종합 {won(cat_cl.get('상급종합'))}, 종합병원 {won(cat_cl.get('종합병원'))}, 병원 {won(cat_cl.get('병원'))}이고, "
        f"드림렌즈는 상급종합 {won(dl_cl.get('상급종합'))}, 종합병원 {won(dl_cl.get('종합병원'))}, "
        f"병원 {won(dl_cl.get('병원'))}입니다. 진단서류 4종과 약침술은 종별 중간값이 같았습니다.",
    ))
    faq_html = "".join(f'<details><summary>{q}</summary><p>{a}</p></details>' for q, a in faq)

    # 관련 항목 페이지 (가이드 → 항목 내부 링크) — 고정 목록 대신 분류에서 고른다.
    # 이 가이드는 영상검사·재활 분류를 다루므로 두 분류에서만 고르고, 관리급여로 전환된 도수치료는 뺀다.
    link_ids = [it["id"] for it in items
                if it["category"] in ("영상검사", "재활·물리치료") and it["id"] not in CONVERTED_INFO]
    links = []
    for iid in link_ids:
        it = by_id.get(iid)
        if it:
            links.append(f'<li><a href="../items/{it.get("slug") or it["id"]}.html">{esc(it["name"])}</a>'
                         f'<span>{won((it.get("stats") or {}).get("median"))}</span></li>')
    links_html = '<ul class="htp-links">' + "".join(links) + "</ul>"

    page_url = SITE_URL + "/guides/hospital-type-price.html"
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "홈", "item": SITE_URL + "/"},
                    {"@type": "ListItem", "position": 2, "name": "가이드", "item": SITE_URL + "/guides/"},
                    {"@type": "ListItem", "position": 3, "name": "비급여 진료비, 병원 종별·지역별 차이",
                     "item": page_url},
                ],
            },
            {"@type": "FAQPage",
             "mainEntity": [{"@type": "Question", "name": html.unescape(q),
                             "acceptedAnswer": {"@type": "Answer", "text": html.unescape(a)}}
                            for q, a in faq]},
        ],
    }
    ld_html = ('<script type="application/ld+json">\n'
               + json.dumps(ld, ensure_ascii=False, indent=2) + "\n</script>")
    return {"tables": tables, "extra": guide_type_price_extra(items),
            "faq": faq_html, "links": links_html, "ld": ld_html}


def update_hospital_type_price(items: list[dict], sidos: list[str], std: str) -> None:
    path = SITE / "guides" / "hospital-type-price.html"
    text = path.read_text(encoding="utf-8")
    blocks = guide_type_price_blocks(items, sidos, std)
    for key, value in blocks.items():
        pattern = re.compile(rf"(<!-- HTP_{key.upper()} -->)(.*?)(<!-- /HTP_{key.upper()} -->)", re.S)
        if not pattern.search(text):
            raise SystemExit(f"hospital-type-price.html 에 HTP_{key.upper()} 마커가 없습니다.")
        text = pattern.sub(lambda m: m.group(1) + value + m.group(3), text)
    path.write_text(text, encoding="utf-8")


# ── llms.txt (GEO 보조 파일) ──────────────────────────────────────────
def write_llms_txt(items: list[dict], sidos: list[str], std: str, qrep: dict | None = None) -> None:
    """llms.txt — H1·요약·마크다운 링크 형식을 지킨다(링크 없는 파일은 Lighthouse 감사에서 걸린다)."""
    root = SITE_URL + "/"
    ht = hosp_totals()
    ht["stats_collected"] = stats_collected_date()
    dq_line = ""
    if qrep is not None:
        import quality_report as _qr
        _dq = _qr.dq_values(qrep)
        dq_line = (f"- 데이터 품질({_dq['collected']} 판): 최신 수집·반영일 {_dq['collected']} · 항목 {_dq['items']}개·코드 {_dq['codes']}개 · "
                   f"병원별 신고 {_dq['hosp_rows']}건({_dq['hospitals_global']}곳) · 자동 검증 치명 {_dq['fatal_errors']}건 · "
                   f"검수 후보 {_dq['review_total']}건(비차단) · 상세는 {root}methodology.html#data-quality")
    lines = [
        "# 진료비 지도 (nonpaycheck.com)",
        "",
        "> 건강보험심사평가원이 공개한 2026년 비급여 진료비 통계를 항목·지역(16개 시·도)·병원 종별"
        "(상급종합·종합병원·병원) 중간값(코드가 여러 개인 9개 항목은 코드별 중간값의 중앙값인 대표값)으로 정리한 비교 정보 사이트입니다. 항목 페이지에는 병원급 이상"
        " 의료기관이 신고한 병원별 가격 표도 함께 있으며(순위·추천·최저가 강조 없음), 진료나 보험 가입을"
        " 권유하지 않습니다.",
        "",
        "## 자료 기준",
        "- 출처: 건강보험심사평가원 「비급여진료비정보」, 공공데이터포털 오픈API(15001700)",
        "- 라이선스: 공공누리 제1유형(출처표시)",
        f"- 항목 {len(items)}개 · 시·도 {len(sidos)}개 · 종별 3구분",
        f"- 통계 기준일(stdDate): {min((it.get('standard_date') or '' for it in items), default='')}~"
        f"{max((it.get('standard_date') or '' for it in items), default='')} (항목마다 다름)",
        "- 고시 상한: 제증명수수료 4개 항목(진단서·영문 진단서·상해진단서·채용신체검사서)은 보건복지부고시 제2021-34호의 상한이 있으며, 신고 최고액이 상한을 엄격히 초과(>)할 때만 ‘확인 필요’ 표시",
        "- 반영 방식: 자동 정기 갱신이 아니며, 운영자가 원자료 공개 상황에 맞춰 수동으로 반영(특정 갱신 주기를 단정하지 않음)",
        f"- 병원별 신고 가격: 병원급 이상 {ht['hospitals']:,}곳 · {ht['rows']:,}건({ht['items']}개 항목·{ht['codes']}개 코드), "
        f"신고 가격 적용일 {ht['adt_min']}~{ht['adt_max']} (병원마다 다름), 시·도→시군구→병원명 가나다순·가격순 정렬 없음",
        f"- 수집일: 통계 {ht.get('stats_collected') or ''} · 병원별 신고 가격 {ht.get('collected') or ''}",
        f"- 신고 의료기관 수: 병원급 이상 · 요양기관 식별코드(ykiho) 기준(의원급 제외) · 항목×시·도 표에 표시, "
        f"신고 의료기관 {SMALL_SAMPLE_MAX}곳 이하 지역은 ‘표본 적음’ 표시",
        "- 표시 금액은 고지의 효력이 없으며 실제 진료비는 각 의료기관의 고지가 우선합니다.",
        "- 원자료에 병원급 이상만 있어 의원·치과의원·한의원 가격은 없습니다. 의원급은 심평원 공식 ‘병·의원으로 조회하기’에서 확인합니다.",
        "",
        "## 주요 페이지",
        f"- [홈 — 항목·지역 비교]({root})",
        f"- [의료비 세액공제 계산기 (2026년 귀속)]({root}tools/medical-expense-credit.html): 총급여 3% 문턱·700만 원 한도·실손보험금 차감 반영, 소득세법 제59조의4 제2항 기준",
        f"- [총비용 계산기 — MRI·임플란트·모발이식]({root}tools/total-cost-calculator.html): 심평원 신고 중간값(임플란트는 재료별 중간값)으로 부위·재료·개수별 총비용 계산, 모발이식은 안내받은 견적 항목 합산",
        f"- [항목별 상세 {len(items)}편]({root}#item-pages)",
        f"- [가이드 12편]({root}guides/)",
        f"- [병원 종별·지역별 가격 차이 가이드]({root}guides/hospital-type-price.html)",
        f"- [자료 소개(운영자 소개·고시 상한)]({root}about.html)",
        f"- [산출 기준(검증 방법)]({root}methodology.html)",
        f"- [편집 원칙]({root}editorial-policy.html)",
        f"- [정정 요청]({root}corrections.html)",
        f"- [문의하기]({root}contact.html)",
        f"- [개인정보처리방침]({root}privacy.html)",
        "",
        "## 운영·편집 방침",
        "- 운영: 비의료인(개인)이 운영하는 정보 사이트이며, 의료기관·의료인이 아니고 의료기관·의료인의 검수·감수를 받지 않았습니다.",
        "- 편집 원칙: 공공데이터(건강보험심사평가원 「비급여진료비정보」, 공공데이터포털 오픈API 15001700, 공공누리 제1유형)만 사용하고 추정치·후기를 섞지 않습니다.",
        "- 검증: 배포 전 validate_site.py(금액·표 수치·링크·구조화 데이터·고시 상한 표시 등)와 validate_data.py(치명 5종·검수 후보 9종)를 실행합니다. 이는 의학적 검수가 아닙니다.",
        dq_line,
        f"- 정정: 오류는 [정정 요청]({root}corrections.html) 안내에 따라 이메일 {EMAIL}로 접수하며, 접수 확인은 영업일 3일 이내에 1차 회신합니다.",
        "",
        "## 항목별 전국 중간값(대표값)",
    ]
    for it in items:
        s = it.get("stats") or {}
        if s.get("min") is not None and s.get("max") is not None:
            span = f"전국 신고 최저 {won(s.get('min'))} ~ 전국 신고 최고 {won(s.get('max'))}"
        elif s.get("max") is not None:
            span = f"전국 신고 최고 {won(s.get('max'))} · 전국 신고 최저 미공개"
        else:
            span = "전국 신고 범위 없음"
        url = f"{root}items/{it.get('slug') or it['id']}.html"
        if it["id"] in CONVERTED_INFO:
            lines.append(f"- [{it['name']}]({url}): 2026-07-01 관리급여 전환 — 관리급여 전환 이후에도 심평원 비급여진료비정보에 공개·갱신 중인 비급여 신고 중간값 "
                         f"{won(s.get('median'))} ({span}, 통계 기준일 {it.get('standard_date')})")
            continue
        if (s.get("basis") == "variant_median"):
            lines.append(f"- [{it['name']}]({url}): {won(s.get('median'))} — 전국 대표값(코드별 전국 중간값 "
                         f"{len(it.get('variants') or [])}개의 중앙값) ({span}, 통계 기준일 {it.get('standard_date')})")
            continue
        lines.append(f"- [{it['name']}]({url}): {won(s.get('median'))} ({span}, "
                     f"통계 기준일 {it.get('standard_date')})")
    lines += ["", "## 가이드"]
    for p in sorted((SITE / "guides").glob("*.html")):
        if p.name == "index.html":
            continue
        head_text = p.read_text(encoding="utf-8")
        m = re.search(r"<title>(.*?)</title>", head_text, re.S)
        title = html.unescape(m.group(1).strip()) if m else p.stem
        title = title.split(" | ")[0]
        lines.append(f"- [{title}]({root}guides/{p.name})")
    lines += [
        "",
        "## 인용할 때",
        "- 요약 수치(요약 카드·시·도·종별 표)는 전국·지역·종별 중간값이고, 한 항목에 코드가 여러 개인 9개 항목의 요약 수치는 코드별 중간값의 중앙값(대표값)입니다. 항목 페이지의 ‘병원별 신고 가격’ 표는 개별 병원이 신고한 최저~최고 금액입니다.",
        "- 중간값 기준으로 인용하고, 평균은 비싼 병원의 영향을 받는다는 점을 함께 적어 주세요.",
        f"- 병원별 가격을 지역 통계처럼 일반화하지 말고, 신고 가격 적용일({ht['adt_min']}~{ht['adt_max']}, 병원마다 다름)과 출처(건강보험심사평가원·공공데이터포털)를 함께 밝혀 주세요.",
        "",
    ]
    (SITE / "llms.txt").write_text("\n".join(lines), encoding="utf-8")


# ── 공통 결손 일괄 패치 (P3) ────────────────────────────────────────
OG_BLOCK = (
    f'<meta property="og:image" content="{OG_IMAGE}">\n'
    '<meta property="og:image:width" content="1200">\n'
    '<meta property="og:image:height" content="630">\n'
    '<meta property="og:image:alt" content="진료비 지도 — 2026년 비급여 진료비 지역·종별 중간값 비교">'
)


def _ensure_referrer(text: str) -> str:
    if 'name="referrer"' in text:
        return text
    m = re.search(r'<meta name="viewport"[^>]*>', text)
    if not m:
        m = re.search(r'<meta charset="[^"]*"[^>]*>', text)
    if not m:
        return text
    return text[:m.end()] + '\n<meta name="referrer" content="strict-origin-when-cross-origin">' + text[m.end():]


def _ensure_adsense_meta(text: str) -> str:
    """AdSense 사이트 소유권 확인 메타 태그(2026-12-29) — 모든 HTML <head> 에 한 번만 넣는다."""
    if 'name="google-adsense-account"' in text:
        return text
    m = re.search(r'<meta name="referrer"[^>]*>', text)
    if not m:
        m = re.search(r'<meta name="viewport"[^>]*>', text)
    if not m:
        return text
    return text[:m.end()] + f'\n<meta name="google-adsense-account" content="{ADSENSE_CLIENT}">' + text[m.end():]


def _ensure_footer_contact(text: str, rel: str) -> str:
    """도구 페이지처럼 자체 푸터를 쓰는 페이지에도 문의하기 링크를 넣는다."""
    if 'contact.html">문의하기</a>' in text:
        return text
    prefix = "../" if "/" in rel else ""
    link = f'\n          <a href="{prefix}contact.html">문의하기</a>'
    anchor = f'<a href="{prefix}corrections.html">정정 요청</a>'
    if anchor in text:
        return text.replace(anchor, anchor + link, 1)
    return text


def _ensure_og_image(text: str) -> str:
    marker = "<!-- SEO:OG -->"
    block = marker + "\n" + OG_BLOCK + "\n<!-- /SEO:OG -->"
    if marker in text:
        return re.sub(r"<!-- SEO:OG -->.*?<!-- /SEO:OG -->", lambda m: block, text, flags=re.S)
    m = re.search(r'<meta property="og:url"[^>]*>', text)
    if not m:
        return text
    return text[:m.end()] + "\n" + block + text[m.end():]


def _ensure_favicon_ico(text: str) -> str:
    if 'href="/favicon.ico"' in text:
        return text
    m = re.search(r'<link rel="icon" href="[^"]*favicon\.svg"[^>]*>', text)
    if not m:
        return text
    return text[:m.end()] + '\n<link rel="icon" href="/favicon.ico" sizes="32x32">' + text[m.end():]


def _ensure_twitter_card(text: str) -> str:
    if '<meta name="twitter:card" content="summary_large_image">' in text:
        return text
    if '<meta name="twitter:card" content="summary">' in text:
        return text.replace('<meta name="twitter:card" content="summary">',
                            '<meta name="twitter:card" content="summary_large_image">')
    m = re.search(r'<meta property="og:url"[^>]*>', text)
    if not m:
        return text
    return text[:m.end()] + '\n<meta name="twitter:card" content="summary_large_image">' + text[m.end():]


def _image_node() -> dict:
    return {"@type": "ImageObject", "url": OG_IMAGE, "width": 1200, "height": 630}


def _patch_jsonld(text: str, rel: str) -> str:
    """JSON-LD 에 Organization·Article image·수정일을 채운다(여러 번 돌려도 같은 결과)."""
    pattern = re.compile(r'(<script type="application/ld\+json">)(.*?)(</script>)', re.S)
    blocks = list(pattern.finditer(text))
    if not blocks:
        return text

    has_org = False
    for m in blocks:
        try:
            data = json.loads(m.group(2))
        except json.JSONDecodeError:
            continue
        nodes = data.get("@graph") if isinstance(data, dict) else None
        if nodes is None and isinstance(data, dict):
            nodes = [data]
        if isinstance(nodes, list) and any(isinstance(n, dict) and n.get("@id") == ORG_ID for n in nodes):
            has_org = True

    out = text
    offset = 0
    for index, m in enumerate(blocks):
        body = m.group(2)
        try:
            data = json.loads(body)
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict):
            continue
        if "@graph" in data and isinstance(data["@graph"], list):
            nodes = data["@graph"]
        elif "@context" in data:
            nodes = [{k: v for k, v in data.items() if k != "@context"}]
            data = {"@context": data["@context"], "@graph": nodes}
        else:
            continue

        for node in nodes:
            if not isinstance(node, dict):
                continue
            kind = node.get("@type")
            if kind == "Article":
                node["image"] = [_image_node()]
                node["publisher"] = {"@id": ORG_ID}
                node["author"] = {"@id": ORG_ID}
                node["dateModified"] = rev_for(rel)
                # 기사(가이드)의 mainEntityOfPage 는 홈이 아니라 그 기사 자신의 URL 이어야 한다(P2-01,F-14).
                node["mainEntityOfPage"] = {"@type": "WebPage", "@id": SITE_URL + "/" + rel}
            elif kind == "Organization":
                node["description"] = ORG_DESC
                node["publishingPrinciples"] = EDITORIAL_URL
                node["correctionsPolicy"] = CORRECTIONS_URL
            elif kind in ("WebPage", "AboutPage", "CollectionPage"):
                node["dateModified"] = rev_for(rel)
                if rel.startswith("items/"):
                    node["datePublished"] = ITEMS_PUBLISHED
                elif not rel.startswith("guides/"):
                    node["datePublished"] = node.get("datePublished") or TRUST_PUBLISHED
                node["isPartOf"] = {"@type": "WebSite", "@id": SITE_URL + "/#website",
                                    "name": BRAND, "url": SITE_URL + "/"}
            elif kind == "WebSite":
                node["publisher"] = {"@id": ORG_ID}
            elif kind == "Dataset":
                node["url"] = (SITE_URL + "/" if rel == "index.html"
                               else SITE_URL + "/" + rel)

        if not has_org and index == 0:
            nodes.append(ORGANIZATION)
            has_org = True

        new_body = "\n" + json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        start = m.start(2) + offset
        end = m.end(2) + offset
        out = out[:start] + new_body + out[end:]
        offset += len(new_body) - len(body)
    return out


def _apply_app_shell(rel: str, text: str) -> str:
    """4번 시안 공통 껍데기 — 손으로 쓴 페이지에도 앱 헤더·푸터·하단 탭바·검색 스크립트를 맞춘다."""
    prefix = _prefix_for_rel(rel)
    if '<header class="site-head">' in text:
        text = re.sub(r'<header class="site-head">.*?</header>',
                      lambda m: app_header(prefix, rel).rstrip("\n"), text, count=1, flags=re.S)
    elif not rel.startswith("items/") and '<header class="app-header' in text:
        # 손으로 쓴 페이지(홈·가이드·계산기 등)의 예전 앱 헤더를 새 마크업으로 바꾼다.
        # 항목 페이지는 head() 가 섹션 탭과 함께 헤더를 새로 그리므로 건드리지 않는다.
        # rstrip: app_header 끝 개행을 남기면 빌드다 한 번씩 빈 줄이 늘어난다(2026-12-21 수정).
        text = re.sub(r'<header class="app-header[^"]*">.*?</header>',
                      lambda m: app_header(prefix, rel).rstrip("\n"), text, count=1, flags=re.S)
    text = text.replace('<meta name="theme-color" content="#f8fafc">',
                        '<meta name="theme-color" content="#181E27">')
    if 'pretendardvariable-dynamic-subset' not in text.lower():
        font = ('<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/'
                'dist/web/variable/pretendardvariable-dynamic-subset.min.css">\n')
        text = re.sub(r'(<link rel="stylesheet" href="[^"]*assets/style\.css">)',
                      lambda m: font + m.group(1), text, count=1)
    # 다시 빌드해도 하나만 남도록 기존 탭바·스크립트를 걷어낸 뒤 다시 넣는다.
    text = re.sub(r'\n?<nav class="tabbar".*?</nav>\n?', '\n', text, flags=re.S)
    text = re.sub(r'\n?<script src="[^"]*assets/ui\.js"[^>]*></script>\n?', '\n', text)
    if '<footer class="site-foot">' in text:
        foot = footer_only(prefix)
        text = re.sub(r'<footer class="site-foot">.*?</footer>', lambda m: foot, text, count=1, flags=re.S)
    inject = (bottom_tabbar(prefix, rel) + '\n<script src="' + prefix + 'assets/ui.js" defer></script>\n')
    if '</body>' in text:
        text = text.replace('</body>', inject + '</body>', 1)
    return text


def finalize_pages() -> None:
    """모든 HTML 에 P3 공통 결손(og:image · Organization · Article image · 수정일)을 채운다."""
    for path in sorted(SITE.rglob("*.html")):
        rel = path.relative_to(SITE).as_posix()
        text = path.read_text(encoding="utf-8")
        before = text
        text = _ensure_referrer(text)
        text = _ensure_adsense_meta(text)
        text = _ensure_og_image(text)
        text = _ensure_twitter_card(text)
        text = _ensure_favicon_ico(text)
        text = _ensure_footer_contact(text, rel)
        text = _patch_jsonld(text, rel)
        text = _apply_app_shell(rel, text)
        # 가이드 본문 상단 날짜 줄의 '최근 수정'을 JSON-LD dateModified(REVISION)와 같게 맞춘다(P2-01,F-15).
        # 예전에는 없을 때만 붙여서 표시(12.8~12.20)와 dateModified 가 11/12 어긋났다 — 이제는 다르면 교체한다.
        if rel.startswith("guides/") and rel != "guides/index.html":
            want_changed = dot(rev_for(rel))

            def _fix_guide_meta(m, _want=want_changed):
                inner = m.group(2)
                if "최근 수정" in inner:
                    inner = re.sub(r"최근 수정\s*\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.",
                                   "최근 수정 " + _want, inner, count=1)
                else:
                    inner = inner.rstrip() + " · 최근 수정 " + _want
                return m.group(1) + inner + m.group(3)

            text = re.sub(r'(<p class="meta-line">)([^<]*?)(</p>)', _fix_guide_meta, text, count=1)
        if text != before:
            path.write_text(text, encoding="utf-8")


# ── 통합 검색 · 카테고리 칩 · 섹션 탭 (site/assets/ui.js) ────────────────
# 항목명·동의어로 41개 항목을 클라이언트에서만 찾는다. 입력값은 서버·URL·GA4 로 보내지 않는다.
SEARCH_SYNONYMS: dict[str, str] = {
    # 2026-12-25(9번): 일반 표현·한/영 표기·띄어쓰기 차이를 함께 찾도록 동의어를 보강한다.
    "dose": "도수 도수치료 물리치료 재활 운동치료 도수치료1회 physical therapy physiotherapy manual therapy",
    "shockwave": "체외충격파 충격파 집중형 방사형 재활 체외충격파치료 shockwave eswt",
    "prolo": "증식치료 프롤로 프롤로테라피 척추 주사 증식치료술 prolotherapy",
    "prolo_limb": "증식치료 프롤로 프롤로테라피 사지관절 어깨 무릎 팔꿈치 prolotherapy",
    "mri_brain": "MRI 뇌 머리 뇌MRI 자기공명 영상검사 엠알아이 뇌자기공명 brain brainmri 뇌mri",
    "mri_spine": "MRI 허리 요천추 요추 허리디스크 디스크 척추 자기공명 영상검사 엠알아이 허리mri 요추mri 허리mri검사 lumbar spine mri",
    "mri_neck": "MRI 목 경추 목디스크 거북목 자기공명 영상검사 엠알아이 목mri 경추mri neck cervical spine mri",
    "mri_shoulder": "MRI 어깨 견관절 회전근개 오십견 자기공명 영상검사 엠알아이 어깨mri shoulder mri",
    "mri_knee": "MRI 무릎 슬관절 십자인대 반월상연골 자기공명 영상검사 엠알아이 무릎mri knee mri",
    "mra_brain": "MRA 뇌혈관 뇌MRA 혈관 자기공명 영상검사 엠알에이 뇌mra 뇌혈관mra brain mra",
    "us_abdomen": "초음파 복부 상복부 배 간 담낭 담도 췌장 초음파검사 복부초음파 abdomen abdominal ultrasound usg sonography",
    "us_thyroid": "초음파 갑상선 목초음파 경부 초음파검사 갑상선초음파 thyroid ultrasound",
    "us_breast": "초음파 유방 가슴 액와부 일반 초음파검사 유방초음파 breast ultrasound",
    "us_breast_detail": "초음파 유방 정밀 정밀초음파 가슴 초음파검사 유방정밀초음파 breast ultrasound detail",
    "endo_sedation": "수면내시경 내시경 위내시경 진정 진정관리료 수면 진정내시경 수면위내시경 위내시경검사 endoscopy gastroscopy sedation",
    "implant": "임플란트 치아 치과 뼈이식 보철 임플란트보철 dental implant 임플란트1치아",
    "crown": "크라운 지르코니아 치과 보철 치아 지르코니아크라운 zirconia dental crown 크라운보철",
    "resin_filling": "레진 충전 충치 치과 떼움 레진충전 resin filling",
    "inlay": "인레이 온레이 치과 충치 간접충전 인레이온레이 inlay onlay",
    "room_1p": "1인실 병실 상급병실 상급병실료 입원 차액 1인실병실 hospital room",
    "room_2p": "2인실 병실 상급병실 상급병실료 입원 차액 2인실병실 hospital room",
    "room_3p": "3인실 병실 상급병실 상급병실료 입원 차액 3인실병실 hospital room",
    "shingles": "대상포진 예방접종 백신 싱그릭스 조스타박스 스카이조스터 대상포진백신 shingles vaccine",
    "flu": "독감 인플루엔자 예방접종 백신 독감주사 독감백신 flu influenza vaccine",
    "hpv": "HPV 가다실 가다실9 자궁경부암 예방접종 백신 에이치피브이 hpv백신 가다실9가 gardasil",
    "pneumococcal": "폐렴 폐렴구균 예방접종 백신 프리베나 폐렴구균백신 pneumococcal vaccine",
    "hep_a": "A형간염 간염 예방접종 백신 a형간염백신 hepatitis a vaccine",
    "chickenpox": "수두 예방접종 백신 수두백신 chickenpox varicella vaccine",
    "cert_diagnosis": "진단서 제증명 증명서 서류 진단서발급 medical certificate",
    "cert_en": "영문진단서 영문 진단서 제증명 서류 english medical certificate",
    "cert_injury": "상해진단서 상해 진단서 제증명 교통사고 서류 상해진단서발급 injury certificate",
    "cert_employment": "채용신체검사서 채용 신체검사 검사서 제증명 취업 서류 채용신체검사 employment checkup certificate",
    "chuna": "추나 추나요법 복잡추나 한의원 한방 복잡추나 chuna",
    "chuna_simple": "추나 추나요법 단순추나 한의원 한방 chuna",
    "chuna_special": "추나 추나요법 특수추나 탈구 한의원 한방 chuna",
    "pharmacopuncture": "약침 약침술 경혈 한의원 한방 약침술 pharmacopuncture",
    "lasik": "라식 시력교정 시력교정술 안과 눈 라식수술 레이저시력교정 lasik",
    "lasek": "라섹 시력교정 시력교정술 안과 눈 라섹수술 lasek",
    "dreamlens": "드림렌즈 렌즈 각막교정 각막교정렌즈 안과 소아 근시 dreamlens dream lens",
    "cataract_iol": "백내장 인공수정체 다초점 난시 난시교정 렌즈 안과 조절성 인공수정체 백내장수술 수술 인공수정체렌즈 cataract iol multifocal",
    "hair_transplant": "모발이식 탈모 머리 모발 M자 수술 모발이식수술 hair transplant",
}

UI_JS_TEMPLATE = r"""/* 진료비 지도 — 4번 시안(검색·비교 앱형) 공통 동작
   통합 검색(항목·지역·의료기관·항목+지역) · 카테고리 칩 · 섹션 탭 · 가이드 표 안내.
   · 항목(41)·지역(16) 색인은 내장, 병원 색인은 검색창 포커스·입력 시 1회 지연 로드.
   · 검색어·병원명은 서버·URL·GA4 로 보내지 않는다(조건 연결은 sessionStorage 1회 전달).
   · GA4 는 np_search_use · np_search_click · np_search_empty · np_guide_click 4종, 파라미터는 enum 만.
   · np_search_click 은 페이지 이동으로 유실되지 않게 sessionStorage handoff 의 enum(result_type)만
     넘겨 목적 페이지 로드 뒤 1회 전송한다(검색어·병원명은 GA4 로 보내지 않는다). */
(function () {
  "use strict";

  var INDEX = __INDEX__;
  var REGIONS = __REGIONS__;
  var SGGU = __SGGU__;
  var HOSP_ALIAS = __HOSP_ALIAS__;
  var VERIFY_URL = __VERIFY_URL__;

  function norm(s) {
    return String(s == null ? "" : s).toLowerCase().replace(/\s+/g, "");
  }
  var own = Object.prototype.hasOwnProperty;
  function has(obj, key) { return obj != null && own.call(obj, key); }

  /* ── 통합 검색 ─────────────────────────────────────────── */
  var q = document.getElementById("site-q");
  var dd = document.getElementById("site-q-list");
  var clr = document.getElementById("site-q-clear");
  if (q && dd) {
    var base = q.getAttribute("data-base") || "";
    var hospUrl = q.getAttribute("data-hosp-index") || "";
    var HANDOFF_KEY = "np_search_handoff";
    var HANDOFF_TTL = 120000;

    var prep = INDEX.map(function (it, i) {
      return { name: it[0], slug: it[1], cat: it[2], key: norm(it[3]), nkey: norm(it[0]), idx: i,
               words: String(it[3] || "").toLowerCase().split(/[^a-z0-9]+/) };
    });
    var prepBySlug = Object.create(null);
    prep.forEach(function (p) { prepBySlug[p.slug] = p; });
    var REG = REGIONS.map(function (r) {
      return { name: r[0], aliases: r[1].map(norm) };
    });
    function regIndex(name) {
      for (var i = 0; i < REG.length; i++) if (REG[i].name === name) return i;
      return 99;
    }
    /* 시군구 색인 — [시·도, 시군구 라벨, [별칭...]]. 시·도(16개) 아래 시군구와 흔한 지명 별칭을 함께 찾는다. */
    var SG = SGGU.map(function (r) {
      return { sido: r[0], sg: r[1], aliases: r[2].map(norm) };
    });
    var SG_BY_ALIAS = Object.create(null);
    var SG_ALIASES = [];
    SG.forEach(function (g) {
      g.aliases.forEach(function (a) {
        if (!SG_BY_ALIAS[a]) { SG_BY_ALIAS[a] = []; SG_ALIASES.push(a); }
        if (SG_BY_ALIAS[a].indexOf(g) < 0) SG_BY_ALIAS[a].push(g);
      });
    });
    SG_ALIASES.sort(function (a, b) { return b.length - a.length; });

    /* 수식어(불용어) — 토큰 전체가 이 단어면 검색 조건에서 뺀다. 예: "서울 MRI 비용" → "서울"+"MRI" */
    var STOP_WORDS = { "비용": 1, "가격": 1, "얼마": 1, "얼마나": 1, "얼마예요": 1, "얼마인가요": 1, "얼마죠": 1,
      "조회": 1, "병원비": 1, "견적": 1, "금액": 1, "진료비": 1, "비급여": 1, "비교": 1, "정보": 1, "순위": 1,
      "가격표": 1, "통증": 1, "치료": 1, "시술": 1, "수술": 1, "검사": 1, "추천": 1 };
    /* 한 토큰에 붙여 쓴 수식어 꼬리 — 뗀 나머지가 항목에 걸릴 때만 뗀다. 예: "도수치료비용" → "도수치료" */
    var SUFFIX_WORDS = ["병원비", "진료비", "시술비", "수술비", "비용", "가격", "금액", "견적", "조회", "얼마",
      "이식", "수술", "시술", "치료", "검사"];
    function stripSuffix(tok) {
      for (var i = 0; i < SUFFIX_WORDS.length; i++) {
        var s = SUFFIX_WORDS[i];
        if (tok.length > s.length + 1 && tok.slice(-s.length) === s) {
          var stem = tok.slice(0, tok.length - s.length);
          if (itemLookup(stem).length) return stem;
        }
      }
      return null;
    }

    var hosp = null;          // 지연 로드한 병원 색인 { sido, sggu, cl, items, hosp, _k }
    var hospLoading = null;
    var hospFailed = false;
    var rows = [];
    var active = -1;
    var openHosp = null;      // 병원 결과를 눌러 항목 목록을 펼친 상태
    var lastTracked = "";     // 마지막으로 GA 에 보낸 검색어(메모리에만 둔다)
    var trackTimer = null;

    function trackEvt(name, params) {
      if (typeof window.gtag === "function") window.gtag("event", name, params || {});
    }
    function storeHandoff(payload) {
      try {
        payload.v = 1;
        payload.t = new Date().getTime();
        sessionStorage.setItem(HANDOFF_KEY, JSON.stringify(payload));
      } catch (e) {}
    }

    /* ── 병원 색인 — 포커스·입력 시 1회 지연 로드 ─────────── */
    function loadHosp() {
      if (hosp || hospLoading) return hospLoading;
      hospFailed = false;
      if (typeof window.fetch !== "function" || !hospUrl) {
        hospFailed = true;
        return null;
      }
      hospLoading = fetch(hospUrl, { credentials: "omit" })
        .then(function (res) {
          if (!res.ok) throw new Error("HTTP " + res.status);
          return res.json();
        })
        .then(function (d) {
          if (!d || !d.hosp || !d.sido || !d.sggu || !d.cl || !d.items || !d.hosp.length) throw new Error("index");
          var k = [], len = [];
          for (var i = 0; i < d.hosp.length; i++) {
            var nk = norm(d.hosp[i][0]);
            var sk = nk.replace(/대학교/g, "대").replace(/의과대학/g, "").replace(/학교법인/g, "").replace(/재단법인/g, "");
            k.push({ nk: nk, sk: sk });
            len.push(sk.length);
          }
          d._k = k;
          d._len = len;
          hosp = d;
          hospLoading = null;
          if (q.value.trim() && !dd.hidden) render(q.value);
          if (q.value.trim()) scheduleTrack();
          return hosp;
        })
        .catch(function () {
          hospFailed = true;
          hospLoading = null;
          if (q.value.trim() && !dd.hidden) render(q.value);
          if (q.value.trim()) scheduleTrack();
          return null;
        });
      return hospLoading;
    }

    /* ── 찾기: 항목 ───────────────────────────────────────── */
    /* 3자 이하 라틴 약어(CT 등)는 단어 경계 일치만 허용 — pharmacopuncture·cataract 안의 'ct' 오탐 방지 */
    function isShortLatin(tok) { return /^[a-z0-9]{2,3}$/.test(tok); }
    function itemLookup(tok) {
      var out = [], short = isShortLatin(tok);
      for (var i = 0; i < prep.length; i++) {
        var r = prep[i];
        if (short) {
          if (r.nkey.indexOf(tok) === 0 || r.words.indexOf(tok) >= 0) out.push([0, r]);
          continue;
        }
        if (r.nkey.indexOf(tok) === 0) out.push([0, r]);
        else if (r.nkey.indexOf(tok) >= 0) out.push([1, r]);
        else if (r.key.indexOf(tok) >= 0) out.push([2, r]);
      }
      return out;
    }
    // 토큰 AND — 모든 토큰이 같은 항목에 들어 있어야 한다.
    function itemsMatching(toks) {
      if (!toks.length) return [];
      var cur = Object.create(null), n = 0;
      itemLookup(toks[0]).forEach(function (x) { cur[x[1].slug] = [x[0], x[1]]; n++; });
      if (!n) return [];
      for (var t = 1; t < toks.length; t++) {
        var hits = itemLookup(toks[t]);
        if (!hits.length) return [];
        var next = Object.create(null), m = 0;
        for (var h = 0; h < hits.length; h++) {
          var slug = hits[h][1].slug;
          if (has(cur, slug)) {
            next[slug] = [Math.max(cur[slug][0], hits[h][0]), cur[slug][1]];
            m++;
          }
        }
        cur = next; n = m;
        if (!n) return [];
      }
      var out = [];
      for (var key in cur) if (has(cur, key)) out.push(cur[key]);
      out.sort(function (a, b) { return a[0] - b[0]; });
      return out.map(function (x) { return x[1]; });
    }

    /* ── 찾기: 지역 ───────────────────────────────────────── */
    function regionOf(nt) {
      for (var i = 0; i < REG.length; i++) {
        if (REG[i].aliases.indexOf(nt) >= 0) return REG[i].name;
      }
      return null;
    }
    // 붙여 쓴 "인천mri"·"MRI인천"·"강남mri"·"mri강남" → 지역 + 항목 토큰(나머지가 항목에 걸릴 때만).
    function regionSplit(nt) {
      var i, j, al, rest;
      for (i = 0; i < REG.length; i++) {
        for (j = 0; j < REG[i].aliases.length; j++) {
          al = REG[i].aliases[j];
          if (al.length < 2 || al.length >= nt.length) continue;
          rest = "";
          if (nt.indexOf(al) === 0) rest = nt.slice(al.length);
          else if (nt.lastIndexOf(al) === nt.length - al.length) rest = nt.slice(0, nt.length - al.length);
          if (rest.length >= 2 && itemLookup(rest).length) return { regs: [REG[i].name], sggus: [], rest: rest };
        }
      }
      for (i = 0; i < SG_ALIASES.length; i++) {
        al = SG_ALIASES[i];
        if (al.length < 2 || al.length >= nt.length) continue;
        rest = "";
        if (nt.indexOf(al) === 0) rest = nt.slice(al.length);
        else if (nt.lastIndexOf(al) === nt.length - al.length) rest = nt.slice(0, nt.length - al.length);
        if (rest.length >= 2 && itemLookup(rest).length) return { regs: [], sggus: SG_BY_ALIAS[al], rest: rest };
      }
      return null;
    }

    /* ── 찾기: 의료기관 ───────────────────────────────────── */
    function sgguLabel(H) {
      var sido = hosp.sido[H[1]], sg = hosp.sggu[H[2]];
      if (sg === sido || sg === sido + "시") return sg;
      if (sg.indexOf(sido) === 0) return sg.slice(sido.length);
      return sg;
    }
    function hospRegionText(H) {
      var sido = hosp.sido[H[1]], sggu = sgguLabel(H);
      if (sggu === sido || sggu === sido + "시") return sido;
      if (sggu.indexOf(sido) === 0) return sido + " " + sggu.slice(sido.length);
      return sido + " " + sggu;
    }
    var GENERIC_TOKENS = { "병원": 1, "의원": 1, "대학교": 1, "대학": 1, "학교": 1, "재단": 1, "법인": 1, "의료원": 1, "센터": 1, "클리닉": 1 };
    /* 병원명 약칭 — 토큰을 정규화한 이름 조각으로 바꿔 매칭한다(없는 약칭은 그대로 둔다). */
    function aliasToken(tok) { return has(HOSP_ALIAS, tok) ? HOSP_ALIAS[tok] : tok; }
    /* 순위: 완전 일치(0) → 접두 일치(1) → 전체 토큰 일치(2) → 짧은 이름 순. */
    function hospMatching(toks) {
      if (!hosp || !toks.length) return [];
      var mapped = toks.map(aliasToken);
      var onlyGeneric = true;
      for (var g = 0; g < mapped.length; g++) if (!has(GENERIC_TOKENS, mapped[g])) onlyGeneric = false;
      if (onlyGeneric) return [];
      var joined = mapped.join("");
      var out = [], H = hosp.hosp, K = hosp._k, LEN = hosp._len;
      for (var i = 0; i < H.length; i++) {
        var nk = K[i].nk, sk = K[i].sk, rank = 2;
        if (nk === joined || sk === joined) rank = 0;
        else if (nk.indexOf(joined) === 0 || sk.indexOf(joined) === 0) rank = 1;
        else {
          for (var t = 0; t < mapped.length; t++) {
            var tok = mapped[t];
            if (nk.indexOf(tok) < 0 && sk.indexOf(tok) < 0) { rank = -1; break; }
          }
        }
        if (rank >= 0) out.push([rank, i]);
      }
      out.sort(function (a, b) {
        if (a[0] !== b[0]) return a[0] - b[0];
        if (LEN[a[1]] !== LEN[b[1]]) return LEN[a[1]] - LEN[b[1]];
        return H[a[1]][0] < H[b[1]][0] ? -1 : (H[a[1]][0] > H[b[1]][0] ? 1 : a[1] - b[1]);
      });
      return out;
    }

    /* 입력 해석 — 지역(시·도) · 시군구 · 나머지 토큰(앞뒤 붙여쓴 수식어 제거). */
    function analyze(query) {
      var raw = String(query || "").trim().split(/\s+/);
      var regs = [], sggus = [], tokens = [], stops = [];
      function addReg(r) { if (regs.indexOf(r) < 0) regs.push(r); }
      function addSg(g) { if (sggus.indexOf(g) < 0) sggus.push(g); }
      for (var i = 0; i < raw.length; i++) {
        var nt = norm(raw[i]);
        if (!nt) continue;
        var rg = regionOf(nt);
        if (rg) { addReg(rg); continue; }
        var sgs = SG_BY_ALIAS[nt];
        if (sgs && sgs.length) { sgs.forEach(addSg); continue; }
        var sp = regionSplit(nt);
        if (sp) {
          sp.regs.forEach(addReg);
          sp.sggus.forEach(addSg);
          if (tokens.indexOf(sp.rest) < 0) tokens.push(sp.rest);
          continue;
        }
        if (has(STOP_WORDS, nt)) { stops.push(nt); continue; }
        var t = nt;
        if (!itemLookup(t).length) {
          var st = stripSuffix(t);
          if (st) t = st;
        }
        if (tokens.indexOf(t) < 0) tokens.push(t);
      }
      /* 시·도와 시군구가 서로 다른 시·도면 시군구는 버린다(예: "서울 해운대"). */
      if (regs.length && sggus.length) {
        sggus = sggus.filter(function (g) { return regs.indexOf(g.sido) >= 0; });
      }
      if (sggus.length) {
        sggus.sort(function (x, y) {
          var ix = regIndex(x.sido), iy = regIndex(y.sido);
          if (ix !== iy) return ix - iy;
          return x.sg < y.sg ? -1 : (x.sg > y.sg ? 1 : 0);
        });
        for (var s = 0; s < sggus.length; s++) addReg(sggus[s].sido);
      }
      /* 수식어만 입력했으면(예: "비용") 수식어를 그대로 검색어로 쓴다. */
      if (!tokens.length && stops.length) tokens = stops.slice();
      return { regs: regs, sggus: sggus, tokens: tokens };
    }

    /* 병원명+항목 조합 — 토큰을 '항목 토큰'과 '병원 토큰'으로 나눈다.
       예: "서울대병원 MRI" → 항목 [mri] · 병원 [서울대병원]. */
    function splitTokens(tokens) {
      var n = tokens.length;
      if (n < 2 || n > 6) return null;
      var best = null;
      for (var mask = 1; mask < (1 << n) - 1; mask++) {
        var A = [], B = [];
        for (var i = 0; i < n; i++) { if (mask & (1 << i)) A.push(tokens[i]); else B.push(tokens[i]); }
        var items = itemsMatching(A);
        if (!items.length) continue;
        var hres = hospMatching(B);
        if (!hres.length) continue;
        var score = A.length * 10000 + items.length;
        if (!best || score > best.score) best = { A: A, B: B, items: items, hospitals: hres, score: score };
      }
      return best;
    }
    function hospHasItem(hIdx, it) {
      var p = prepBySlug[it.slug];
      return !!(p && hosp.hosp[hIdx][4].indexOf(p.idx) >= 0);
    }
    function hospInSggu(sggus) {
      if (!hosp || !sggus.length) return [];
      var out = [], list = hosp.hosp;
      for (var i = 0; i < list.length && out.length < 5; i++) {
        var h = list[i], sd = hosp.sido[h[1]], lb = sgguLabel(h);
        for (var j = 0; j < sggus.length; j++) {
          if (sggus[j].sido === sd && sggus[j].sg === lb) { out.push([2, i]); break; }
        }
      }
      return out;
    }

    function buildResults(query) {
      var a = analyze(query);
      var tokens = a.tokens;
      var out = {
        combo: false, regs: a.regs, sggus: a.sggus, tokens: tokens, items: [], hospitals: [],
        hospCombo: null, moreItems: 0, moreHosp: 0, primary: "", total: 0,
        regionText: "", regionSido: "", regionSggu: "", noHospItem: ""
      };
      if (a.sggus.length) {
        var labs = a.sggus.map(function (g) { return g.sido + " " + g.sg; });
        out.regionText = labs.length <= 2 ? labs.join(" · ") : labs.slice(0, 2).join(" · ") + " 외 " + (labs.length - 2) + "곳";
        out.regionSido = a.sggus[0].sido;
        out.regionSggu = a.sggus[0].sg;
      } else if (a.regs.length) {
        out.regionText = a.regs.join(" · ");
        out.regionSido = a.regs[0];
      }
      var itemRes = tokens.length ? itemsMatching(tokens) : [];
      var hospRes = (hosp && tokens.length) ? hospMatching(tokens) : [];
      var split = (hosp && tokens.length >= 2 && !itemRes.length) ? splitTokens(tokens) : null;
      var chosen = null, hlist = [];
      if (split) {
        hlist = split.hospitals.slice();
        if (a.regs.length || a.sggus.length) {
          var filtered = hlist.filter(function (pair) {
            var H = hosp.hosp[pair[1]], sd = hosp.sido[H[1]], lb = sgguLabel(H);
            if (a.sggus.length) {
              for (var i = 0; i < a.sggus.length; i++) if (a.sggus[i].sido === sd && a.sggus[i].sg === lb) return true;
              return false;
            }
            return a.regs.indexOf(sd) >= 0;
          });
          if (filtered.length) hlist = filtered;
        }
        for (var hi = 0; hi < hlist.length && !chosen; hi++) {
          var hIdx = hlist[hi][1];
          var avail = split.items.filter(function (it) { return hospHasItem(hIdx, it); });
          if (avail.length) chosen = { idx: hIdx, H: hosp.hosp[hIdx], items: avail };
        }
      }
      if (chosen) {
        out.hospCombo = chosen;
        out.items = chosen.items.slice(0, 8);
        out.moreItems = Math.max(0, chosen.items.length - 8);
        out.hospitals = hlist.slice(0, 5);
        out.moreHosp = Math.max(0, hlist.length - 5);
        out.primary = "hospital";
      } else if (split && hlist.length) {
        /* 병원은 찾았지만 그 병원의 해당 항목 신고 자료가 없을 때 — 병원 결과를 보여 준다. */
        out.hospitals = hlist.slice(0, 5);
        out.moreHosp = Math.max(0, hlist.length - 5);
        out.noHospItem = tokens.length ? "선택한 병원에는 이 항목의 병원별 신고 자료가 없습니다. 병원을 눌러 조회 가능한 항목을 확인하세요." : "";
        out.primary = "hospital";
      } else if (itemRes.length) {
        out.items = itemRes.slice(0, 8);
        out.moreItems = Math.max(0, itemRes.length - 8);
        out.combo = a.regs.length > 0 || a.sggus.length > 0;
        out.primary = out.combo ? "combo" : "item";
      } else if (hospRes.length) {
        out.hospitals = hospRes.slice(0, 5);
        out.moreHosp = Math.max(0, hospRes.length - 5);
        out.primary = "hospital";
      } else if (a.sggus.length) {
        out.hospitals = hospInSggu(a.sggus);
        out.primary = "region";
      }
      out.total = out.items.length + out.regs.length + out.hospitals.length + out.moreItems;
      return out;
    }

    /* 검색 결과가 없을 때 보여 줄 관련 항목·대체 검색어 (2026-12-25, 9번) */
    var SUGGEST_WORDS = ["허리 MRI", "요추 MRI", "지르코니아", "Zirconia", "임플란트", "도수치료", "MRI", "진단서"];
    function bigrams(s) {
      var b = Object.create(null);
      for (var i = 0; i + 1 < s.length; i++) { var g = s.slice(i, i + 2); b[g] = (b[g] || 0) + 1; }
      return b;
    }
    function suggestItems(query) {
      var toks = String(query || "").toLowerCase().split(/\s+/).map(norm).filter(function (t) { return !!t; });
      var out = [], seen = Object.create(null);
      function add(r) { if (!r || has(seen, r.slug)) return; seen[r.slug] = 1; out.push(r); }
      for (var t = 0; t < toks.length; t++) {
        var hits = itemLookup(toks[t]);
        for (var h = 0; h < hits.length && h < 2; h++) add(hits[h][1]);
      }
      var joined = toks.join("");
      /* 짧은 라틴 약어(CT·snuh 등)는 우연한 글자 겹침으로 무관 항목을 추천하지 않는다. */
      if (out.length < 4 && (/[가-힣]/.test(joined) ? joined.length >= 2 : joined.length >= 4)) {
        var qb = bigrams(joined);
        var scored = [];
        for (var i = 0; i < prep.length; i++) {
          var kb = bigrams(prep[i].key + prep[i].nkey);
          var score = 0;
          for (var g in qb) if (has(qb, g) && has(kb, g)) score += qb[g];
          if (score >= 2) scored.push([score, i]);
        }
        scored.sort(function (a, b) { return b[0] - a[0] || a[1] - b[1]; });
        for (var s = 0; s < scored.length && out.length < 4; s++) add(prep[scored[s][1]]);
      }
      return out.slice(0, 4);
    }

    /* ── 그리기 ───────────────────────────────────────────── */
    function setActive(i) {
      active = i;
      var opts = dd.querySelectorAll(".ah-opt");
      for (var j = 0; j < opts.length; j++) opts[j].classList.toggle("is-act", j === i);
      if (opts[i]) {
        if (opts[i].id) q.setAttribute("aria-activedescendant", opts[i].id);
        if (opts[i].scrollIntoView) opts[i].scrollIntoView({ block: "nearest" });
      }
    }
    function close() {
      dd.hidden = true;
      dd.textContent = "";
      q.setAttribute("aria-expanded", "false");
      q.removeAttribute("aria-activedescendant");
      rows = [];
      active = -1;
      openHosp = null;
    }
    function addGroup(text) {
      var g = document.createElement("div");
      g.className = "ah-grp";
      g.setAttribute("role", "presentation");
      g.textContent = text;
      dd.appendChild(g);
    }
    function addNote(text) {
      var p = document.createElement("p");
      p.className = "ah-note";
      p.textContent = text;
      dd.appendChild(p);
    }
    function optEl(tag, label, sub, href) {
      var el = document.createElement(tag);
      el.className = "ah-opt";
      el.id = "site-q-opt-" + rows.length;
      el.setAttribute("role", "option");
      if (tag === "a") el.href = href; else el.type = "button";
      var sp = document.createElement("span");
      sp.className = "ah-opt-t";
      sp.textContent = label;
      el.appendChild(sp);
      if (sub != null) {
        var sm = document.createElement("small");
        sm.textContent = sub;
        el.appendChild(sm);
      }
      return el;
    }
    function wire(el, desc, parent) {
      el.addEventListener("mousemove", function () { setActive(rows.indexOf(desc)); });
      el.addEventListener("click", function (e) { e.preventDefault(); e.stopPropagation(); pick(desc); });
      rows.push(desc);
      if (parent) parent.appendChild(el); else dd.appendChild(el);
      return el;
    }
    function addItemOpt(it, regionText, sido, sggu) {
      wire(optEl("a", it.name, regionText ? it.cat + " · " + regionText : it.cat, base + "items/" + it.slug + ".html"),
        { kind: "item", slug: it.slug, name: it.name, region: regionText || null,
          sido: sido || null, sggu: sggu || null });
    }
    function addRegionOpt(name) {
      wire(optEl("a", name, "지역별 진료비 비교", base ? base + "#compare" : "#compare"), { kind: "region", name: name });
    }
    function addSgguOpt(g) {
      wire(optEl("a", g.sido + " " + g.sg, "지역별 진료비 비교", base ? base + "#compare" : "#compare"),
        { kind: "region", name: g.sido });
    }
    function addHospComboOpt(idx, it) {
      var H = hosp.hosp[idx];
      wire(optEl("a", it.name, it.cat + " · " + H[0], base + "items/" + it.slug + ".html"),
        { kind: "hitem", slug: it.slug, name: it.name, q: H[0], sido: hosp.sido[H[1]] });
    }
    function addHospitalOpt(idx) {
      var H = hosp.hosp[idx];
      var b = optEl("button", H[0], hospRegionText(H) + " · " + hosp.cl[H[3]], null);
      b.className = "ah-opt ah-opt--hosp";
      wire(b, { kind: "hospital", idx: idx });
    }
    function addHospitalItemOpt(hdesc, it) {
      var H = hosp.hosp[hdesc.idx];
      wire(optEl("a", it.name, it.cat, base + "items/" + it.slug + ".html"),
        { kind: "hitem", slug: it.slug, name: it.name, q: H[0], sido: hosp.sido[H[1]] });
    }
    function renderHospitalPanel(hdesc) {
      var H = hosp.hosp[hdesc.idx];
      var top = document.createElement("div");
      top.className = "ah-hosp-head";
      dd.appendChild(top);
      var back = optEl("button", "← 검색 결과", null, null);
      back.className = "ah-opt ah-back";
      wire(back, { kind: "back" }, top);
      var ttl = document.createElement("strong");
      ttl.className = "ah-hosp-title";
      ttl.textContent = H[0];
      top.appendChild(ttl);

      var meta = document.createElement("p");
      meta.className = "ah-hosp-meta";
      meta.textContent = hospRegionText(H) + " · " + hosp.cl[H[3]] + " · 조회 가능한 비급여 항목 " + H[4].length + "개 (가나다순)";
      dd.appendChild(meta);

      var list = [];
      for (var i = 0; i < H[4].length; i++) {
        var p = prepBySlug[hosp.items[H[4][i]]];
        if (p) list.push(p);
      }
      list.sort(function (a, b) { return a.name < b.name ? -1 : (a.name > b.name ? 1 : 0); });
      if (!list.length) addNote("이 의료기관에서 조회할 수 있는 항목이 색인에 없습니다.");
      for (var j = 0; j < list.length; j++) addHospitalItemOpt(hdesc, list[j]);
    }
    function renderEmpty(query) {
      var box = document.createElement("div");
      box.className = "ah-empty";
      var p = document.createElement("p");
      p.className = "ah-empty-t";
      p.textContent = "‘" + String(query || "").trim().slice(0, 30) + "’에 대한 검색 결과가 없습니다.";
      box.appendChild(p);
      /* 관련 항목 — 검색어의 일부 토큰이나 글자가 겹치는 항목 (입력값은 화면 안에서만 쓴다). */
      var sug = suggestItems(query);
      if (sug.length) {
        var gh = document.createElement("div");
        gh.className = "ah-grp";
        gh.textContent = "관련 항목";
        box.appendChild(gh);
        sug.forEach(function (r) {
          var a = document.createElement("a");
          a.className = "ah-opt ah-sug";
          a.href = base + "items/" + r.slug + ".html";
          var st = document.createElement("span");
          st.className = "ah-opt-t";
          st.textContent = r.name;
          a.appendChild(st);
          var sm = document.createElement("small");
          sm.textContent = r.cat;
          a.appendChild(sm);
          wire(a, { kind: "suggest", slug: r.slug, name: r.name }, box);
        });
      }
      var words = document.createElement("p");
      words.className = "ah-words";
      var wl = document.createElement("span");
      wl.className = "ah-words-l";
      wl.textContent = "이런 검색어로 찾아보세요";
      words.appendChild(wl);
      SUGGEST_WORDS.forEach(function (word) {
        var b = document.createElement("button");
        b.type = "button";
        b.className = "ah-word";
        b.textContent = word;
        b.addEventListener("click", function (e) {
          e.preventDefault();
          e.stopPropagation();
          q.value = word;
          openHosp = null;
          loadHosp();
          render(word);
          scheduleTrack();
          q.focus();
        });
        words.appendChild(b);
      });
      box.appendChild(words);
      var ul = document.createElement("ul");
      ul.className = "ah-tips";
      ["항목명이나 지역명을 줄여서 입력해 보세요. 예: MRI, 인천",
       "띄어쓰기를 빼거나 이름 일부만 입력해 보세요. 예: 서울대병원, 엠알아이",
       "한글·영문 표기 모두 찾습니다. 예: 지르코니아, Zirconia, 요추 MRI, lumbar",
       "병원별 신고 가격은 항목 페이지의 ‘병원별 신고 가격’에서도 확인할 수 있습니다."
      ].forEach(function (t) {
        var li = document.createElement("li");
        li.textContent = t;
        ul.appendChild(li);
      });
      box.appendChild(ul);
      var links = document.createElement("p");
      links.className = "ah-empty-links";
      var a1 = document.createElement("a");
      a1.href = VERIFY_URL;
      a1.target = "_blank";
      a1.rel = "noopener noreferrer";
      a1.textContent = "심평원 ‘병·의원으로 조회하기’ ↗";
      links.appendChild(a1);
      links.appendChild(document.createTextNode(" · "));
      var a2 = document.createElement("a");
      a2.href = base + "#item-pages";
      a2.textContent = "전체 비급여 항목 보기";
      links.appendChild(a2);
      box.appendChild(links);
      if (hospFailed) {
        var w = document.createElement("p");
        w.className = "ah-empty-warn";
        w.textContent = "병원 검색 자료를 지금 불러오지 못했습니다. 잠시 후 다시 입력해 주세요.";
        box.appendChild(w);
      }
      dd.appendChild(box);
    }
    function render(query) {
      dd.textContent = "";
      rows = [];
      active = -1;
      var v = String(query || "").trim();
      if (!v) { dd.hidden = true; q.setAttribute("aria-expanded", "false"); return; }
      if (openHosp && hosp) {
        renderHospitalPanel(openHosp);
        dd.hidden = false;
        q.setAttribute("aria-expanded", "true");
        return;
      }
      var res = buildResults(v);
      if (!res.total) {
        if (!hosp && !hospFailed) {
          addNote("병원 검색 자료를 불러오는 중…");
          dd.hidden = false;
          q.setAttribute("aria-expanded", "true");
          loadHosp();
          return;
        }
        renderEmpty(v);
      } else if (res.hospCombo) {
        /* 병원명+항목 조합 — 해당 병원에서 조회 가능한 항목을 hitem 경로로 바로 연결한다. */
        var hc = res.hospCombo;
        addGroup("비급여 항목 · " + hc.H[0]);
        res.items.forEach(function (it) { addHospComboOpt(hc.idx, it); });
        if (res.moreItems) addNote("항목이 " + res.moreItems + "개 더 있습니다. 검색어를 좁혀 보세요.");
        if (res.hospitals.length > 1) {
          addGroup("의료기관" + (res.moreHosp ? " · " + (res.hospitals.length + res.moreHosp) + "곳 중 " + res.hospitals.length + "곳" : ""));
          res.hospitals.forEach(function (pair) { addHospitalOpt(pair[1]); });
        }
      } else {
        if (res.combo && res.items.length) {
          addGroup("비급여 항목 · " + res.regionText);
          res.items.forEach(function (it) { addItemOpt(it, res.regionText, res.regionSido, res.regionSggu); });
        } else if (res.items.length) {
          addGroup("비급여 항목");
          res.items.forEach(function (it) { addItemOpt(it, null, "", ""); });
        }
        if (res.moreItems) addNote("항목이 " + res.moreItems + "개 더 있습니다. 검색어를 좁혀 보세요.");
        if (res.sggus.length && !res.items.length) {
          addGroup("지역");
          res.sggus.forEach(function (g) { addSgguOpt(g); });
        } else if (res.regs.length) {
          addGroup(res.combo ? "지역 비교" : "지역");
          res.regs.forEach(function (rn) { addRegionOpt(rn); });
        }
        if (res.hospitals.length) {
          if (res.noHospItem) addNote(res.noHospItem);
          addGroup("의료기관" + (res.moreHosp ? " · " + (res.hospitals.length + res.moreHosp) + "곳 중 " + res.hospitals.length + "곳" : ""));
          res.hospitals.forEach(function (pair) { addHospitalOpt(pair[1]); });
          if (res.moreHosp) addNote("병원 이름을 더 입력하면 결과가 좁혀집니다.");
        }
      }
      dd.hidden = false;
      q.setAttribute("aria-expanded", "true");
    }

    /* ── 선택 · 이동 · GA4 이벤트 ─────────────────────────── */
    function flushUse() {
      clearTimeout(trackTimer);
      var v = q.value.trim();
      if (!v || v === lastTracked) return;
      var res = buildResults(v);
      lastTracked = v;
      if (res.total) trackEvt("np_search_use", { result_type: res.primary, source: "header" });
      else trackEvt("np_search_empty", { source: "header" });
    }
    function pick(desc) {
      if (!desc) return;
      if (desc.kind === "back") { openHosp = null; render(q.value); return; }
      if (desc.kind === "hospital") {
        openHosp = desc;
        render(q.value);
        if (rows.length > 1) setActive(1);
        q.focus();
        return;
      }
      flushUse();
      if (desc.kind === "region") {
        /* 홈에서 고른 지역은 같은 페이지에서 바로 반영·전송한다. 다른 페이지에서 고르면 홈으로
           이동하므로 enum result_type 만 handoff 로 넘겨 도착 페이지(app.js)에서 1회 전송한다. */
        if (base === "" && window.NP && typeof window.NP.applyRegion === "function" &&
            window.NP.applyRegion(desc.name)) {
          trackEvt("np_search_click", { result_type: "region", source: "header" });
          close();
          return;
        }
        storeHandoff({ sido: desc.name, result_type: "region" });
        close();
        location.href = (base || "./") + "#compare";
        return;
      }
      var payload, href;
      if (desc.kind === "item") {
        /* 이동 직전에 gtag 를 부르면 배치 전송 전에 페이지가 바뀌어 유실된다(P3-01 A2).
           목적 페이지가 handoff 를 읽은 뒤 np_search_click 을 1회 보낸다. 검색어 값은 싣지 않는다. */
        if (desc.region) {
          payload = desc.sggu ? { slug: desc.slug, sido: desc.sido, sggu: desc.sggu, result_type: "combo" }
                              : { slug: desc.slug, sido: desc.sido || desc.region, result_type: "combo" };
        } else {
          payload = { slug: desc.slug, result_type: "item" };
        }
      } else if (desc.kind === "hitem") {
        payload = { slug: desc.slug, sido: desc.sido, q: desc.q, result_type: "hospital" };
      } else if (desc.kind === "suggest") {
        payload = { slug: desc.slug, result_type: "suggest" };
      } else {
        return;
      }
      storeHandoff(payload);
      href = base + "items/" + desc.slug + ".html";
      close();
      location.href = href;
    }
    function scheduleTrack() {
      clearTimeout(trackTimer);
      trackTimer = setTimeout(runTrack, 700);
    }
    function runTrack() {
      var v = q.value.trim();
      if (!v) { lastTracked = ""; return; }
      if (v === lastTracked) return;
      var res = buildResults(v);
      // 병원 색인 도착 전에는 빈 결과로 단정하지 않는다.
      if (!res.total && !hosp && !hospFailed) return;
      lastTracked = v;
      if (!res.total) trackEvt("np_search_empty", { source: "header" });
      else trackEvt("np_search_use", { result_type: res.primary, source: "header" });
    }

    q.addEventListener("input", function () {
      if (clr) clr.hidden = !q.value;
      loadHosp();
      if (!q.value.trim()) {
        lastTracked = "";
        clearTimeout(trackTimer);
        close();
        return;
      }
      openHosp = null;
      render(q.value);
      scheduleTrack();
    });
    q.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        if (!rows.length && q.value.trim()) render(q.value);
        if (rows.length) setActive((active + 1) % rows.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        if (rows.length) setActive((active - 1 + rows.length) % rows.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        if (!rows.length && q.value.trim()) render(q.value);
        var pickRow = active >= 0 ? rows[active] : rows[0];
        if (pickRow) pick(pickRow);
      } else if (e.key === "Escape") {
        e.preventDefault();
        if (openHosp) { openHosp = null; render(q.value); }
        else close();
      }
    });
    if (clr) clr.addEventListener("click", function () {
      q.value = "";
      clr.hidden = true;
      lastTracked = "";
      clearTimeout(trackTimer);
      close();
      q.focus();
    });
    q.addEventListener("focus", function () {
      loadHosp();
      if (q.value.trim()) render(q.value);
    });
    document.addEventListener("click", function (e) {
      if (!e.target || !e.target.closest || !e.target.closest(".ah-search")) close();
    });
  }

  /* ── 카테고리 칩 ───────────────────────────────────────── */
  var chips = document.querySelectorAll(".cat-chip");
  var isHome = !!document.getElementById("item-pages");

  /* ── 관련 가이드 이동 (np_guide_click) ─────────────────
     가이드 링크를 누르면 곧바로 페이지가 바뀌어 gtag 배치 전송 전에 이벤트가 유실된다.
     클릭 위치(place enum)만 sessionStorage handoff 에 남기고, 도착한 가이드 페이지에서 1회 전송한다.
     가이드 경로·제목·검색어는 전송하지 않는다. */
  var GUIDE_HANDOFF_KEY = "np_guide_handoff";
  var GUIDE_PLACES = { item_p3_card: 1, item_rel: 1, home_card: 1 };
  function gaTrack(name, params) {
    if (typeof window.gtag === "function") window.gtag("event", name, params || {});
  }
  try {
    var guideRaw = sessionStorage.getItem(GUIDE_HANDOFF_KEY);
    if (guideRaw) {
      sessionStorage.removeItem(GUIDE_HANDOFF_KEY);
      var guideH = JSON.parse(guideRaw);
      if (guideH && guideH.v === 1 && typeof guideH.t === "number" &&
          new Date().getTime() - guideH.t <= 120000 && has(GUIDE_PLACES, guideH.place)) {
        gaTrack("np_guide_click", { place: guideH.place });
      }
    }
  } catch (e) {}
  document.addEventListener("click", function (e) {
    var a = e.target && e.target.closest ? e.target.closest('a[href*="guides/"]') : null;
    if (!a) return;
    var place = "";
    if (a.classList.contains("p3-calc-card")) place = "item_p3_card";
    else if (a.classList.contains("ic-rel-link")) place = "item_rel";
    else if (isHome && (a.classList.contains("guide-card") || a.classList.contains("guide-alt") || a.classList.contains("card"))) place = "home_card";
    if (!place) return;
    try {
      sessionStorage.setItem(GUIDE_HANDOFF_KEY, JSON.stringify({ v: 1, t: new Date().getTime(), place: place }));
    } catch (err) {}
  });
  function filterCat(cat) {
    if (!isHome) return;
    for (var i = 0; i < chips.length; i++) {
      chips[i].classList.toggle("is-on", (chips[i].getAttribute("data-cat") || "") === cat);
    }
    var groups = document.querySelectorAll("#item-pages .item-group");
    for (var g = 0; g < groups.length; g++) {
      var h = groups[g].querySelector("h3");
      var gname = h && h.firstChild ? h.firstChild.textContent.trim() : "";
      groups[g].hidden = !!cat && gname !== cat;
    }
    var tbodies = document.querySelectorAll("#all-items tbody");
    for (var t = 0; t < tbodies.length; t++) {
      var th = tbodies[t].querySelector("tr.grp th");
      var tname = th ? th.textContent.trim() : "";
      tbodies[t].hidden = !!cat && tname !== cat;
    }
  }
  if (isHome) {
    var known = {};
    for (var c = 0; c < chips.length; c++) known[chips[c].getAttribute("data-cat") || ""] = true;
    var cat0 = new URLSearchParams(location.search).get("cat") || "";
    if (!own.call(known, cat0)) cat0 = "";
    filterCat(cat0);
    if (cat0 && location.hash === "#item-pages") {
      setTimeout(function () {
        var sec0 = document.getElementById("item-pages");
        if (sec0) sec0.scrollIntoView({ block: "start" });
      }, 60);
    }
    for (var k = 0; k < chips.length; k++) {
      chips[k].addEventListener("click", function (e) {
        e.preventDefault();
        var c2 = this.getAttribute("data-cat") || "";
        filterCat(c2);
        if (c2) {
          var sec = document.getElementById("item-pages");
          if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
        }
      });
    }
  }

  /* ── 항목 페이지 섹션 탭 ───────────────────────────────── */
  var tabs = document.querySelectorAll(".ah-tab");
  if (tabs.length) {
    var targets = [];
    var lockUntil = 0;
    for (var ti = 0; ti < tabs.length; ti++) {
      var id = (tabs[ti].getAttribute("href") || "").replace(/^#/, "");
      var el = id && document.getElementById(id);
      if (el) targets.push({ tab: tabs[ti], el: el });
      tabs[ti].addEventListener("click", function () {
        for (var x = 0; x < tabs.length; x++) tabs[x].classList.remove("is-on");
        this.classList.add("is-on");
        /* 부드러운 스크롤이 끝날 때까지 스크롤 추적이 탭 표시를 되돌리지 않게 잠근다. */
        lockUntil = Date.now() + 1600;
      });
    }
    var spy = function () {
      if (!targets.length || Date.now() < lockUntil) return;
      var bar = document.querySelector(".ah-tabs-bar");
      var line = (bar ? bar.getBoundingClientRect().height : 0) + 40;
      var cur = targets[0];
      for (var i = 0; i < targets.length; i++) {
        if (targets[i].el.getBoundingClientRect().top <= line) cur = targets[i];
      }
      for (var j = 0; j < targets.length; j++) targets[j].tab.classList.toggle("is-on", targets[j] === cur);
    };
    var ticking = false;
    window.addEventListener("scroll", function () {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(function () { ticking = false; spy(); });
    }, { passive: true });
  }

  /* ── 가이드 표 좌우 넘김 안내 ──────────────────────────── */
  function markTables() {
    /* P1-04 F-08: 항목 페이지 병원별 표(.ic-rows)도 넓을 때 좌우 넘김 안내를 붙인다. */
    var wraps = document.querySelectorAll(".prose .table-wrap, .ic-doc .table-wrap, .ic-rows");
    for (var i = 0; i < wraps.length; i++) {
      var w = wraps[i];
      var t = w.querySelector("table");
      if (!t) continue;
      var over = t.scrollWidth > w.clientWidth + 2;
      w.classList.toggle("is-scroll", over);
      var next = w.nextElementSibling;
      var hasHint = !!(next && next.classList && next.classList.contains("tscroll-hint"));
      if (over && !hasHint) {
        var p = document.createElement("p");
        p.className = "tscroll-hint";
        p.textContent = "↔ 표가 화면보다 넓어 좌우로 넘겨 볼 수 있습니다.";
        w.parentNode.insertBefore(p, w.nextSibling);
      } else if (!over && hasHint) {
        next.parentNode.removeChild(next);
      }
    }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", markTables);
  else markTables();
  window.addEventListener("load", function () { setTimeout(markTables, 60); });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(function () { markTables(); });
  }
  var rt = null;
  window.addEventListener("resize", function () {
    clearTimeout(rt);
    rt = setTimeout(markTables, 150);
  });
})();
"""


# 지역 검색 별칭 — 16개 시·도(NP_REGIONS)에 대응하는 약칭·정식 명칭. 전남·광주는
# 사이트 데이터가 '전남광주'로 합쳐 공개되어 두 이름 모두 같은 지역으로 찾는다.
REGION_ALIASES: dict[str, list[str]] = {
    "서울": ["서울", "서울시", "서울특별시"],
    "부산": ["부산", "부산시", "부산광역시"],
    "대구": ["대구", "대구시", "대구광역시"],
    "인천": ["인천", "인천시", "인천광역시"],
    "대전": ["대전", "대전시", "대전광역시"],
    "울산": ["울산", "울산시", "울산광역시"],
    "세종": ["세종", "세종시", "세종특별자치시"],
    "경기": ["경기", "경기도"],
    "강원": ["강원", "강원도", "강원특별자치도"],
    "충북": ["충북", "충청북도"],
    "충남": ["충남", "충청남도"],
    "전북": ["전북", "전라북도", "전북특별자치도"],
    "전남광주": ["전남광주", "광주", "광주시", "전남", "전라남도", "전남광주시", "전남광주통합특별시", "광주특별시", "전남광주특별시"],
    "경북": ["경북", "경상북도"],
    "경남": ["경남", "경상남도"],
    "제주": ["제주", "제주도", "제주특별자치도"],
}

# 병원명 약칭 — 검색 토큰(정규화)을 이름 조각으로 바꿔 매칭한다. 데이터에 있는 이름만 쓴다.
HOSP_SEARCH_ALIASES: dict[str, str] = {
    "snuh": "서울대학교병원",
    "서울대": "서울대학교",
    "서울대병원": "서울대학교병원",
    "아산병원": "서울아산병원",
    "서울아산": "서울아산병원",
    "고대": "고려대학교",
    "고려대": "고려대학교",
    "고대안암": "고려대학교의과대학부속병원",
    "고대구로": "고려대학교의과대학부속구로병원",
    "고대안산": "고려대학교의과대학부속안산병원",
    "신촌세브란스": "연세대학교의과대학세브란스병원",
    "세브란스": "세브란스",
    "이대목동": "이화여자대학교의과대학부속목동병원",
    "이대서울": "이화여자대학교의과대학부속서울병원",
    "서울성모": "가톨릭대학교서울성모병원",
    "여의도성모": "가톨릭대학교여의도성모병원",
    "은평성모": "가톨릭대학교은평성모병원",
    "인천성모": "가톨릭대학교인천성모병원",
    "부천성모": "가톨릭대학교부천성모병원",
    "의정부성모": "가톨릭대학교의정부성모병원",
    "대전성모": "가톨릭대학교대전성모병원",
    "성빈센트": "가톨릭대학교성빈센트병원",
    "용인세브란스": "연세대학교의과대학용인세브란스병원",
    "원주세브란스": "연세대학교원주세브란스기독병원",
    "분당차": "차의과학대학교분당차병원",
    "강남차": "차의과학대학교강남차병원",
}
# 시군구·흔한 지명 별칭 — (시·도, 시군구 원자료 이름). 시군구 이름·접미사 뗀 이름은 자동으로 붙는다.
SGGU_KEYWORDS: dict[str, list[tuple[str, str]]] = {
    "송도": [("인천", "인천연수구")],
    "검단": [("인천", "인천검단구")],
    "부평": [("인천", "인천부평구")],
    "구월": [("인천", "인천남동구")],
    "분당": [("경기", "성남분당구")],
    "판교": [("경기", "성남분당구")],
    "야탑": [("경기", "성남분당구")],
    "일산": [("경기", "고양일산동구"), ("경기", "고양일산서구")],
    "영통": [("경기", "수원영통구")],
    "동탄": [("경기", "화성동탄구")],
    "수지": [("경기", "용인수지구")],
    "평촌": [("경기", "안양동안구")],
    "목동": [("서울", "양천구")],
    "잠실": [("서울", "송파구")],
    "여의도": [("서울", "영등포구")],
    "마곡": [("서울", "강서구")],
    "홍대": [("서울", "마포구")],
    "신촌": [("서울", "서대문구")],
    "건대": [("서울", "광진구")],
    "코엑스": [("서울", "강남구")],
    "서면": [("부산", "부산진구")],
    "센텀": [("부산", "부산해운대구")],
    "수원": [("경기", "수원권선구"), ("경기", "수원영통구"), ("경기", "수원장안구"), ("경기", "수원팔달구")],
    "성남": [("경기", "성남분당구"), ("경기", "성남수정구"), ("경기", "성남중원구")],
    "고양": [("경기", "고양덕양구"), ("경기", "고양일산동구"), ("경기", "고양일산서구")],
    "용인": [("경기", "용인기흥구"), ("경기", "용인수지구"), ("경기", "용인처인구")],
    "안산": [("경기", "안산단원구"), ("경기", "안산상록구")],
    "안양": [("경기", "안양동안구"), ("경기", "안양만안구")],
    "부천": [("경기", "부천소사구"), ("경기", "부천오정구"), ("경기", "부천원미구")],
    "화성": [("경기", "화성동탄구"), ("경기", "화성만세구"), ("경기", "화성병점구"), ("경기", "화성효행구")],
    "포항": [("경북", "포항남구"), ("경북", "포항북구")],
    "천안": [("충남", "천안동남구"), ("충남", "천안서북구")],
    "청주": [("충북", "청주상당구"), ("충북", "청주서원구"), ("충북", "청주청원구"), ("충북", "청주흥덕구")],
    "전주": [("전북", "전주덕진구"), ("전북", "전주완산구")],
    "창원": [("경남", "창원마산합포구"), ("경남", "창원마산회원구"), ("경남", "창원성산구"),
             ("경남", "창원의창구"), ("경남", "창원진해구")],
}

SEARCH_INDEX_DIR = SITE / "data" / "search"
SEARCH_INDEX_PATH = SEARCH_INDEX_DIR / "hospitals.json"
SEARCH_CL_ORDER = ["상급종합", "종합병원", "병원", "요양병원", "치과병원", "한방병원", "정신병원"]


def write_search_index(items: list[dict]) -> None:
    """병원 검색 색인(site/data/search/hospitals.json) — 경량 JSON.

    항목별 병원 슬림 JSON(site/data/hosp/*.json)에서 (병원명, 시·도, 시군구, 종별)
    고유 단위로 기관을 묶고, 그 기관이 신고한 항목 인덱스 목록을 담는다.
    · 항목과 무관하게 고유 기관 전체를 담는다(이름+지역+종별 기준 4,078개 단위).
      원자료의 ykiho 기준 4,079개와 1개 차이는 같은 이름·지역·종별을 쓰는
      '경기 평택시 서울제일병원' ykiho 2개가 한 단위로 묶였기 때문(보유 항목은 합집합).
    · 정렬은 병원명 가나다순 → 시·도 → 시군구 → 종별(중립). 가격·인기 순 없음.
    · 이 파일은 검색창 포커스·입력 시에만 불러온다(초기 로딩에는 내려가지 않는다).
    """
    slugs = [it.get("slug") or it["id"] for it in items]
    slug_idx = {s: i for i, s in enumerate(slugs)}
    rec: dict[tuple[str, str, str, str], set[int]] = {}
    sggu_set: set[str] = set()
    cl_set: set[str] = set()
    for slug in slugs:
        data = load_hosp(slug)
        if not data:
            raise SystemExit(f"[search] 항목별 병원 JSON 이 없습니다: {slug}")
        used = {r[0] for r in data["rows"]}
        for hi, h in enumerate(data["hosp"]):
            if hi not in used:
                continue
            key = (h[0], data["sido"][h[1]], data["sggu"][h[2]], data["cl"][h[3]])
            rec.setdefault(key, set()).add(slug_idx[slug])
            sggu_set.add(key[2])
            cl_set.add(key[3])
        if not data["rows"]:
            raise SystemExit(f"[search] 항목별 병원 JSON 이 비어 있습니다: {slug}")

    sido_names = [s for s in NP_REGIONS if any(k[1] == s for k in rec)]
    sido_names += sorted({k[1] for k in rec} - set(sido_names))
    sggu_names = sorted(sggu_set)
    cl_names = [c for c in SEARCH_CL_ORDER if c in cl_set] + sorted(cl_set - set(SEARCH_CL_ORDER))
    sido_i = {v: i for i, v in enumerate(sido_names)}
    sggu_i = {v: i for i, v in enumerate(sggu_names)}
    cl_i = {v: i for i, v in enumerate(cl_names)}

    hosp_rows = []
    for key in sorted(rec, key=lambda k: (k[0], sido_i[k[1]], sggu_i[k[2]], cl_i[k[3]])):
        name, sido, sggu, cl = key
        hosp_rows.append([name, sido_i[sido], sggu_i[sggu], cl_i[cl], sorted(rec[key])])

    payload = {
        "v": 1,
        "updated": REVISION,
        "items": slugs,
        "sido": sido_names,
        "sggu": sggu_names,
        "cl": cl_names,
        "hosp": hosp_rows,
    }
    SEARCH_INDEX_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    SEARCH_INDEX_PATH.write_text(text, encoding="utf-8")
    print(f"병원 검색 색인 → {SEARCH_INDEX_PATH.relative_to(ROOT)} ({len(text.encode('utf-8')):,}B · "
          f"기관 {len(hosp_rows):,}곳 · 항목 {len(slugs)}개)")


def write_region_counts(items: list[dict]) -> None:
    """홈 시·도별 신고 의료기관 수 — site/data/region_counts.js (window.NP_SIDO_COUNTS).

    항목별 병원 슬림 JSON 의 hosp 배열(ykiho 당 1행)을 시·도별로 센 counts(hosp_sido_counts)를
    그대로 옮긴다. 홈(app.js·static_home.py)이 시·도 행에 ‘N곳’과 ‘표본 적음’(3곳 이하)을 표시하는 데 쓴다.
    값은 [신고 의료기관 수, 신고 건수] 배열이다.
    """
    out: dict[str, dict[str, list[int]]] = {}
    for it in items:
        slug = it.get("slug") or it["id"]
        counts = hosp_sido_counts_cached(slug)
        out[slug] = {s: [c["hospitals"], c["rows"]] for s, c in counts.items() if c["hospitals"] > 0}
    payload = {"v": 1, "updated": REVISION, "smallMax": SMALL_SAMPLE_MAX, "items": out}
    text = ("/* 진료비 지도 — 시·도별 신고 의료기관 수(ykiho 기준). scripts/build_pages.py가 매 빌드 생성. */\n"
            "window.NP_SIDO_COUNTS=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n")
    (SITE / "data" / "region_counts.js").write_text(text, encoding="utf-8")
    n = sum(len(v) for v in out.values())
    print(f"시·도별 의료기관 수 → site/data/region_counts.js ({len(text.encode('utf-8')):,}B · 항목 {len(out)}개 · 항목×시·도 {n}쌍)")


def _sggu_label(sido: str, sg: str) -> str:
    """hosp.js 의 sgguShort 와 같은 라벨 — 시·도 접두를 뗀 시군구 표시 이름."""
    if sg == sido or sg == sido + "시":
        return sg
    if sg.startswith(sido):
        return sg[len(sido):]
    return sg


def _sggu_search_index() -> list[list]:
    """시군구 검색 색인 — [[시·도, 시군구 라벨, [별칭...]], ...] (병원 색인의 시군구 목록에서 만든다)."""
    if not SEARCH_INDEX_PATH.exists():
        return []
    data = json.loads(SEARCH_INDEX_PATH.read_text(encoding="utf-8"))
    sidos = data.get("sido") or []
    sggus = data.get("sggu") or []
    pairs: dict[str, list[str]] = {}
    for h in data.get("hosp") or []:
        sn, gn = sidos[h[1]], sggus[h[2]]
        lst = pairs.setdefault(gn, [])
        if sn not in lst:
            lst.append(sn)
    entries: list[list] = []
    by_key: dict[tuple[str, str], list] = {}

    def norm_alias(a: str) -> str:
        return "".join(str(a).lower().split())

    for gn in sorted(pairs):
        for sn in pairs[gn]:
            lb = _sggu_label(sn, gn)
            aliases: list[str] = []

            def add(a: str) -> None:
                a = norm_alias(a)
                if a and a not in aliases:
                    aliases.append(a)

            add(gn)
            add(lb)
            m = re.match(r"^(.+?)(구|시|군)$", lb)
            if m and len(m.group(1)) >= 2:
                add(m.group(1))
            row = [sn, lb, aliases]
            entries.append(row)
            by_key[(sn, gn)] = row
    for alias, targets in SGGU_KEYWORDS.items():
        for sn, gn in targets:
            row = by_key.get((sn, gn))
            if row is None:
                continue
            a = norm_alias(alias)
            if a not in row[2]:
                row[2].append(a)
    return entries


def write_ui_js(items: list[dict], sidos: list[str] | None = None) -> None:
    """통합 검색 색인(41개 항목 · 16개 지역 · 시군구)과 클라이언트 동작을 site/assets/ui.js 로 쓴다."""
    idx = []
    for it in items:
        slugs = it.get("slug") or it["id"]
        key = " ".join([it["name"], it.get("official_name") or "", it["category"],
                        SEARCH_SYNONYMS.get(it["id"], "")])
        idx.append([it["name"], slugs, it["category"], key])
    regs = [[s, REGION_ALIASES.get(s, [s])] for s in (sidos or NP_REGIONS)]
    sggu = _sggu_search_index()
    js = (UI_JS_TEMPLATE.replace("__INDEX__", json.dumps(idx, ensure_ascii=False))
          .replace("__REGIONS__", json.dumps(regs, ensure_ascii=False))
          .replace("__SGGU__", json.dumps(sggu, ensure_ascii=False, separators=(",", ":")))
          .replace("__HOSP_ALIAS__", json.dumps(HOSP_SEARCH_ALIASES, ensure_ascii=False, separators=(",", ":")))
          .replace("__VERIFY_URL__", json.dumps(HOSP_VERIFY_URL)))
    (SITE / "assets" / "ui.js").write_text(js, encoding="utf-8")


def main() -> int:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    items = data["items"]
    std = data["meta"]["standard_date"]
    sidos = data["meta"].get("sidos") or []
    APP_CATEGORIES[:] = list(data["meta"].get("categories") or [])

    np_check_guide_anchors()
    slugs = [it.get("slug") or it["id"] for it in items]
    if len(EDITORIAL) != len(items) or set(EDITORIAL) != set(slugs):
        raise SystemExit(f"data/editorial.json 키가 항목 {len(items)}개와 일치하지 않습니다")
    np_rows = {}
    for it in items:
        slug = it.get("slug") or it["id"]
        ed = EDITORIAL[slug]
        if ed.get("reviewed") is not True:
            raise SystemExit(f"{slug} 문안이 아직 검수되지 않았습니다(reviewed:false)")
        np_rows[slug] = np_compose(slug, ed, np_stats(it, ed))

    items_dir = SITE / "items"
    items_dir.mkdir(exist_ok=True)
    for old in items_dir.glob("*.html"):
        old.unlink()
    for it in items:
        slug = it.get("slug") or it["id"]
        (items_dir / f"{slug}.html").write_text(item_page(it, items, np_rows[slug]), encoding="utf-8")

    trust = build_trust_pages(std, items, data["meta"])
    for slug, html_text in trust.items():
        (SITE / f"{slug}.html").write_text(html_text, encoding="utf-8")

    import quality_report
    qrep = quality_report.write_quality_report(ROOT, today=rev_for("methodology.html"))

    (SITE / "sitemap.xml").write_text(build_sitemap(items, std), encoding="utf-8")
    update_total_cost_calculator(items)
    update_medical_expense_credit()
    update_home(items)
    statutory_caps.write_client_js()
    update_home_static(items, data["meta"])
    update_about(items, std, data["meta"])
    update_hospital_type_price(items, sidos, std)
    write_llms_txt(items, sidos, std, qrep)
    write_search_index(items)
    write_region_counts(items)
    write_ui_js(items, sidos)
    update_footers()
    finalize_pages()

    print(f"생성 완료 — 항목 페이지 {len(items)}개 · 신뢰 페이지 {len(trust)}개 · 기준일 {std} · 수정일 {REVISION}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
