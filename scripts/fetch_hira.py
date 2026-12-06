#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
비급여 진료비 통계 수집 스크립트 (2026 지역·종별 통계판)
────────────────────────────────────────────────────────────
공공데이터포털 · 건강보험심사평가원_비급여진료비정보조회서비스 (ID 15001700)의
**지역별·종별 통계**(714개 npayCd)만 받아 data/nonpay.json 으로 저장한다.

이 버전에서 바뀐 점
  · 2015~2016년에 공개된 병원별 가격(getNonPaymentItemHospList) 수집을 없앴다.
    10년 전 가격을 지금 가격처럼 보여 주면 오해를 사기 때문에, 화면에서도 뺐다.
  · 대신 심평원이 **매일 갱신**하는 지역(16개 시·도)·종별(상급종합/종합병원/병원)
    통계의 중간값·평균·최소·최대만 쓴다. 기준일(stdDate)은 응답에 들어 있다.
  · 자료가 없는 항목은 목록에 넣지 않는다. 20개 항목 모두 이 API에 통계가 있다.

  · 인증키: 환경변수 DATA_GO_KR_KEY (없으면 내장 샘플 데이터로 동작)
  · 의존성: 표준 라이브러리만 사용 (pip install 불필요)
  · 저작권: 공공누리 제1유형(출처표시) — 출처를 밝히면 상업적 이용 가능

사용 예
    DATA_GO_KR_KEY=발급받은키 python3 scripts/fetch_hira.py
    python3 scripts/fetch_hira.py --sample            # 강제 샘플 모드
    python3 scripts/fetch_hira.py --items 도수치료,MRI # 일부 항목만

결과물
    data/nonpay.json          (원본 JSON)
    site/data/nonpay.js       (같은 내용을 window.NONPAY_DATA 로 감싼 파일 — file:// 로도 열림)

────────────────────────────────────────────────────────────
▶ API 구조 (2026-12-02 실호출로 확인)

1) getNonPaymentItemClcdList → 714개 npayCd. 종별 통계.
   필드: middAvgAll, middAvgUsgh(상급종합), middAvgGnhp(종합병원), middAvgHosp(병원),
         prcAvg·prcMin·prcMax 의 같은 접두어, npayKorNm, stdDate

2) getNonPaymentItemSidoCdList → 같은 714개 npayCd. 지역 통계.
   필드: middAvgSl(서울), Ps(부산), Tg(대구), Ich(인천), Dj(대전), Usn(울산), Sj(세종),
         Kyg(경기), Kaw(강원), Ccb(충북), Ccn(충남), Clb(전북), Cln(전남광주),
         Ksb(경북), Ksn(경남), Chj(제주)

   ※ 2026년 행정구역 개편으로 광주(Kw)가 사라지고 '전남광주'(Cln)로 통합됐다.
   ※ middAvg* 는 중간값, prcAvg* 는 평균, prcMin/PrcMax 는 신고된 최저·최고다.
     한 항목에 코드가 여러 개(제품·재료·부위)면 각 코드의 중간값을 모아
     그 중앙값을 대표값으로 쓴다(단순 평균이 아니라 중앙값 — 이상치에 덜 휘둘린다).
     이런 항목은 variants 에 코드별 값을 함께 남겨 화면에서 근거를 보여 준다.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_URL = "https://apis.data.go.kr/B551182/nonPaymentDamtInfoService"

OP_CL_STATS = "getNonPaymentItemClcdList"       # 종별 통계 (714 npayCd)
OP_SIDO_STATS = "getNonPaymentItemSidoCdList"   # 지역별 통계 (714 npayCd)

SOURCE_NAME = "건강보험심사평가원_비급여진료비정보조회서비스"
SOURCE_URL = "https://www.data.go.kr/data/15001700/openapi.do"
LICENSE = "공공누리 제1유형(출처표시)"
SCOPE_NOTE = (
    "건강보험심사평가원이 의료법 제45조의2에 따라 조사·공개한 병원급 이상 "
    "의료기관의 비급여 진료비 통계입니다. 동네 의원·치과의원·한의원은 포함되지 않습니다."
)
SCHEMA_VERSION = 2

KST = timezone(timedelta(hours=9))

# ── 수집 대상 20개 항목 ───────────────────────────────────────────────────
# codes : 통계(npayCd)에서 이 항목에 해당하는 코드. 여러 개면 제품·재료·부위별 코드다.
# kind  : single(코드 1개) | variants(코드 여러 개 → 중앙값으로 대표)
# note  : 화면에 그대로 나가는 설명. 확인되지 않은 추정은 쓰지 않는다.
CURATED: list[dict] = [
    {
        "id": "dose",
        "slug": "dose-therapy",
        "name": "도수치료 (1회)",
        "category": "재활·물리치료",
        "unit": "1회",
        "codes": ["MX1220000"],
        "note": "손으로 관절을 움직여 치료하는 비급여 항목입니다. 보통 1회씩 결제하고 "
                "10~20회 묶음으로 권유받는 경우가 많습니다. 회차를 늘릴수록 총액이 커지므로 "
                "1회 가격과 묶음 가격을 따로 확인하세요.",
    },
    {
        "id": "shockwave",
        "slug": "shockwave-therapy",
        "name": "체외충격파치료 (1회)",
        "category": "재활·물리치료",
        "unit": "1회",
        "codes": ["SZ0840000"],
        "note": "어깨·팔꿈치·족저근막 등 근골격계 통증에 쓰는 치료입니다. 부위나 장비에 따라 "
                "가격이 갈리고, 도수치료와 함께 묶어 결제하는 경우가 흔합니다.",
    },
    {
        "id": "prolo",
        "slug": "prolotherapy-spine",
        "name": "증식치료 (척추부위)",
        "category": "재활·물리치료",
        "unit": "1회",
        "codes": ["MY1430000"],
        "note": "인대·힘줄에 자극제를 주입해 회복을 유도하는 치료로, 프롤로테라피라고도 부릅니다. "
                "부위별로 코드가 나뉘며 여기 값은 척추부위 1회 기준입니다.",
    },
    {
        "id": "mri_brain",
        "slug": "mri-brain",
        "name": "MRI (뇌)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["HE1010001"],
        "note": "조영제를 쓰지 않는 기본 검사 기준입니다. 조영제를 쓰면 별도 코드가 적용돼 "
                "가격이 더 높아집니다. 두통·어지럼으로 찍는 경우가 많습니다.",
    },
    {
        "id": "mri_spine",
        "slug": "mri-lumbar",
        "name": "MRI (허리·요천추)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["HE1110000"],
        "note": "허리 디스크·협착을 볼 때 가장 많이 찍는 검사입니다. 조영제 사용 여부와 "
                "병원 규모에 따라 금액이 크게 벌어집니다.",
    },
    {
        "id": "mri_neck",
        "slug": "mri-neck",
        "name": "MRI (목·경추)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["HE1090000"],
        "note": "목 디스크·신경 압박을 볼 때 찍습니다. 허리 MRI와 코드가 다르므로 "
                "가격도 따로 확인해야 합니다.",
    },
    {
        "id": "us_abdomen",
        "slug": "ultrasound-abdomen",
        "name": "복부 초음파 (상복부)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["EB4410000"],
        "note": "간·담낭·담도·비장·췌장을 보는 일반 초음파입니다. 건강검진에 포함된 초음파와 "
                "따로 결제하는 비급여 초음파는 범위가 다를 수 있습니다.",
    },
    {
        "id": "us_thyroid",
        "slug": "ultrasound-thyroid",
        "name": "갑상선 초음파",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["EB4140000"],
        "note": "갑상선 결절·염증을 확인하는 검사입니다. 조직검사(세침흡인)를 함께 하면 "
                "그 비용은 별도로 붙습니다.",
    },
    {
        "id": "us_breast",
        "slug": "ultrasound-breast",
        "name": "유방 초음파 (일반)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["EB4210000"],
        "note": "유방·액와부를 보는 일반 초음파입니다. 정밀 초음파나 자동유방초음파는 "
                "다른 코드로 가격이 더 높습니다.",
    },
    {
        "id": "endo_sedation",
        "slug": "endoscopy-sedation",
        "name": "수면 위내시경 (진정관리료)",
        "category": "내시경·검사",
        "unit": "1회",
        "codes": ["EA0030000"],
        "note": "심평원이 통계로 공개하는 것은 ‘진정(수면)내시경 환자관리료’입니다. "
                "내시경 검사료 자체와 마취비는 따로 붙을 수 있어, 병원에 총액을 물어야 합니다. "
                "여기 값은 진정관리료 Ⅲ 기준입니다.",
    },
    {
        "id": "implant",
        "slug": "dental-implant",
        "name": "임플란트 (1치아)",
        "category": "치과",
        "unit": "1개",
        "codes": [
            "UB0010001", "UB0010011", "UB0010012", "UB0010021",
            "UB0010022", "UB0010041", "UB0010051",
        ],
        "note": "수술료와 보철료를 합친 1치아 가격을 재료(보철) 종류별로 공개합니다. "
                "여기 대표값은 7가지 보철 종류의 중간값 가운데 가운데 값입니다. "
                "뼈이식·상악동 거상·발치가 더해지면 총액이 올라갑니다.",
    },
    {
        "id": "crown",
        "slug": "dental-crown",
        "name": "크라운 (지르코니아)",
        "category": "치과",
        "unit": "1개",
        "codes": ["UW609F350"],
        "note": "신경 치료한 치아를 덮는 보철입니다. 재료에 따라 값이 크게 다르고, "
                "여기 값은 지르코니아 1개 기준입니다.",
    },
    {
        "id": "room_1p",
        "slug": "hospital-room-1p",
        "name": "상급병실료 차액 (1인실·1일)",
        "category": "입원·병실",
        "unit": "1일",
        "codes": ["ABZ010001"],
        "note": "건강보험이 적용되는 병실과 1인실의 하루 차액입니다. 입원 기간만큼 그대로 "
                "늘어나므로 총액은 ‘하루 차액 × 입원일수’로 계산하세요.",
    },
    {
        "id": "room_2p",
        "slug": "hospital-room-2p",
        "name": "상급병실료 차액 (2인실·1일)",
        "category": "입원·병실",
        "unit": "1일",
        "codes": ["ABZ020001"],
        "note": "2인실을 쓸 때 하루에 더 내는 금액입니다. 병원에 따라 2인실을 상급병실로 "
                "보지 않아 차액이 없거나 아주 낮은 곳도 있습니다.",
    },
    {
        "id": "shingles",
        "slug": "shingles-vaccine",
        "name": "대상포진 예방접종 (1회)",
        "category": "예방접종",
        "unit": "1회",
        "codes": ["3Z5200301", "3Z5200302", "3Z5200303"],
        "note": "백신 종류에 따라 가격과 접종 횟수가 다릅니다. 스카이조스터·조스타박스는 1회, "
                "싱그릭스는 2회 접종입니다. 여기 대표값은 3개 백신 중간값의 가운데 값입니다.",
    },
    {
        "id": "flu",
        "slug": "flu-vaccine",
        "name": "독감(인플루엔자) 예방접종 (1회)",
        "category": "예방접종",
        "unit": "1회",
        "codes": [
            "3Z5201119", "3Z5201116", "3Z5201115", "3Z5201117", "3Z5201118",
            "3Z5201121", "3Z5201120", "3Z5201123", "3Z5201124", "3Z5201122",
            "3Z5201109", "3Z5201126", "3Z5201114", "3Z5201125",
        ],
        "note": "제품(3가·4가·고용량)에 따라 값이 다릅니다. 여기 대표값은 공개된 14개 제품의 "
                "중간값 가운데 가운데 값입니다. 국가지원 대상이면 접종비가 무료이거나 줄어듭니다.",
    },
    {
        "id": "cert_diagnosis",
        "slug": "medical-certificate",
        "name": "진단서 (일반)",
        "category": "제증명",
        "unit": "1통",
        "codes": ["PDZ010000"],
        "note": "보험 청구·회사 제출에 가장 많이 쓰는 서류입니다. 용도(상해·후유장애·영문 등)에 "
                "따라 수수료가 다르고, 같은 병원에서도 서류 종류별로 금액이 정해져 있습니다.",
    },
    {
        "id": "cert_en",
        "slug": "english-medical-certificate",
        "name": "영문 진단서",
        "category": "제증명",
        "unit": "1통",
        "codes": ["PDE010001"],
        "note": "해외 보험 청구·유학·이민용으로 발급받습니다. 번역 공증이 필요하면 그 비용은 "
                "별도입니다.",
    },
    {
        "id": "chuna",
        "slug": "chuna-complex",
        "name": "추나요법 (복잡추나)",
        "category": "한방",
        "unit": "1회",
        "codes": ["407200000"],
        "note": "한방병원·한의원에서 받는 수기 치료입니다. 단순·복잡·특수로 나뉘고, "
                "여기 값은 복잡추나 1회 기준입니다. 급여 적용 여부는 진료 내용에 따라 다릅니다.",
    },
    {
        "id": "lasik",
        "slug": "lasik",
        "name": "라식 (시력교정술)",
        "category": "안과",
        "unit": "1회",
        "codes": ["2Z9610001"],
        "note": "각막을 깎아 시력을 교정하는 수술입니다. 라섹은 코드가 따로 있고 보통 라식보다 "
                "낮게 공개됩니다. 수술 전 검사비와 재수술 비용은 포함되지 않습니다.",
    },
    {
        "id": "lasek",
        "slug": "lasek",
        "name": "라섹 (시력교정술)",
        "category": "안과",
        "unit": "1회",
        "codes": ["2Z9620001"],
        "note": "각막 표면(상피)을 벗긴 뒤 레이저로 교정하는 수술입니다. 라식과 달리 각막 절편을 "
                "만들지 않아 외상에 강하지만 회복이 느리고 통증이 있을 수 있습니다. 여기 값은 "
                "수술료이며 수술 전 검사비·약제비는 별도입니다.",
    },
    {
        "id": "chuna_simple",
        "slug": "chuna-simple",
        "name": "추나요법 (단순추나)",
        "category": "한방",
        "unit": "1회",
        "codes": ["407100000"],
        "note": "한의원·한방병원에서 받는 단순추나 1회 기준입니다. 추나요법은 진료 내용에 따라 "
                "건강보험이 적용될 수 있고, 급여로 받으면 실제 부담금은 이 비급여 금액보다 낮습니다. "
                "비급여로 받을 때는 여러 회를 묶어 결제하는 경우가 많습니다.",
    },
    {
        "id": "chuna_special",
        "slug": "chuna-special",
        "name": "추나요법 (특수추나·탈구)",
        "category": "한방",
        "unit": "1회",
        "codes": ["407300001"],
        "note": "관절이 어긋난(탈구) 상태를 바로잡을 때 하는 특수추나 1회 기준입니다. 단순·복잡추나와 "
                "코드가 달라 가격도 따로 봐야 합니다. 시술 전 진찰과 영상검사 비용은 별도일 수 있습니다.",
    },
    {
        "id": "pharmacopuncture",
        "slug": "pharmacopuncture",
        "name": "약침술 (경혈)",
        "category": "한방",
        "unit": "1회",
        "codes": ["490100000"],
        "note": "경혈에 약침을 놓는 시술 1회 기준입니다. 약침 종류(자하거·봉독 등)와 자극 부위, "
                "사용량에 따라 실제 비용이 달라질 수 있고, 보통 여러 회를 묶어 받습니다.",
    },
    {
        "id": "prolo_limb",
        "slug": "prolotherapy-limb",
        "name": "증식치료 (사지관절)",
        "category": "재활·물리치료",
        "unit": "1회",
        "codes": ["MY1420000"],
        "note": "무릎·어깨 등 사지 관절 부위에 자극제를 주입하는 증식치료 1회 기준입니다. "
                "척추부위 증식치료와 코드가 달라 가격을 따로 확인해야 합니다.",
    },
    {
        "id": "room_3p",
        "slug": "hospital-room-3p",
        "name": "상급병실료 차액 (3인실·1일)",
        "category": "입원·병실",
        "unit": "1일",
        "codes": ["ABZ030001"],
        "note": "3인실을 상급병실로 운영할 때 하루에 더 내는 금액입니다. 3인실은 기준병실에 가까워 "
                "차액이 없거나 2인실보다 낮은 병원도 있습니다. 이 항목은 종별 구분 없이 전체 값만 "
                "공개되어 종별 표를 제공하지 않습니다.",
    },
    {
        "id": "mri_shoulder",
        "slug": "mri-shoulder",
        "name": "MRI (어깨·견관절)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["HE1150000"],
        "note": "어깨 통증·회전근개 파열을 볼 때 찍는 MRI입니다. 조영제를 쓰지 않는 기본검사 "
                "기준이며, 관절 안에 조영제를 넣는 관절조영 MRI는 더 비쌉니다.",
    },
    {
        "id": "mri_knee",
        "slug": "mri-knee",
        "name": "MRI (무릎·슬관절)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["HE1200000"],
        "note": "무릎 관절·인대·연골 손상을 볼 때 찍는 MRI입니다. 조영제 미사용 기본검사 기준이며, "
                "판독료와 재료비가 포함 여부는 병원마다 다릅니다.",
    },
    {
        "id": "mra_brain",
        "slug": "mra-brain",
        "name": "MRA (뇌혈관)",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["HZ1620000"],
        "note": "뇌혈관을 보는 자기공명혈관조영술입니다. 이 코드는 이 검사를 위해 함께 실시한 MRA를 "
                "포함합니다. 뇌 MRI와 같이 찍는 경우가 많아 실제 총액은 더 커질 수 있습니다.",
    },
    {
        "id": "us_breast_detail",
        "slug": "ultrasound-breast-detail",
        "name": "유방 정밀초음파",
        "category": "영상검사",
        "unit": "1회",
        "codes": ["EB4230000"],
        "note": "유방·액와부를 정밀하게 보는 초음파 1회 기준입니다. 일반 유방초음파보다 범위와 시간이 "
                "넓고, 필요하면 조직검사(세침·맘모톰) 비용이 별도로 붙습니다.",
    },
    {
        "id": "cert_injury",
        "slug": "injury-certificate",
        "name": "상해진단서 (3주 이상)",
        "category": "제증명",
        "unit": "1통",
        "codes": ["PDZ020002"],
        "note": "교통사고·보험 청구에 쓰는 상해진단서 1통 기준입니다. 치료 기간이 3주 미만이면 더 "
                "낮은 코드가 적용되고, 진단서 발급 전 진찰·검사 비용은 따로 듭니다.",
    },
    {
        "id": "cert_employment",
        "slug": "employment-checkup-certificate",
        "name": "채용신체검사서 (일반)",
        "category": "제증명",
        "unit": "1통",
        "codes": ["PDZ010004"],
        "note": "입사·채용에 제출하는 일반 채용신체검사서 1통 기준입니다. 혈액검사·흉부 X선 같은 "
                "검사 항목은 검사료로 따로 붙고, 서류 발급 수수료만 이 금액입니다.",
    },
    {
        "id": "hpv",
        "slug": "hpv-vaccine",
        "name": "HPV 백신 (가다실9·1회)",
        "category": "예방접종",
        "unit": "1회",
        "codes": ["3Z5201003"],
        "note": "가다실9 1회 접종 기준입니다. 접종 완료까지 보통 2~3회가 필요해 총액은 횟수만큼 "
                "늘어납니다. 국가지원 대상이면 접종비가 무료이거나 줄어들 수 있습니다.",
    },
    {
        "id": "pneumococcal",
        "slug": "pneumococcal-vaccine",
        "name": "폐렴구균 예방접종 (1회)",
        "category": "예방접종",
        "unit": "1회",
        "codes": ["3Z5201701", "3Z5201702", "3Z5201703", "3Z5201705"],
        "note": "폐렴구균 백신은 종류(13가·23가 등)에 따라 가격과 접종 대상이 다릅니다. 여기 대표값은 "
                "공개된 4개 제품 중간값의 가운데 값입니다. 65세 이상 등 국가지원 대상은 접종비가 "
                "다를 수 있습니다.",
    },
    {
        "id": "hair_transplant",
        "slug": "hair-transplant",
        "name": "모발이식 (500~1,000모)",
        "category": "수술·시술",
        "unit": "1회",
        "codes": ["1Z9230002"],
        "note": "500모 이상 1,000모 미만을 이식하는 수술 기준입니다. 모수 구간별로 코드가 나뉘어 "
                "이식량이 늘면 가격이 올라갑니다. 여기 값은 수술료이며 검사·약제비는 별도입니다.",
    },
    {
        "id": "resin_filling",
        "slug": "resin-filling",
        "name": "레진 충전 (충치 1면)",
        "category": "치과",
        "unit": "1개",
        "codes": ["U02390000"],
        "note": "충치 1면을 광중합형 복합레진으로 충전할 때 기준입니다. 충치 범위가 넓어 면 수가 "
                "늘면 코드가 올라가고, 신경치료나 크라운이 필요하면 비용이 더 붙습니다.",
    },
    {
        "id": "inlay",
        "slug": "dental-inlay",
        "name": "인레이 (재료별)",
        "category": "치과",
        "unit": "1개",
        "codes": ["UZ0040011", "UZ0040012", "UZ0040013", "UZ0040014"],
        "note": "금·레진·세라믹 등 재료별 인레이 1개 기준입니다. 여기 대표값은 공개된 4개 재료의 "
                "중간값 가운데 가운데 값입니다. 씌우는 범위가 넓은 온레이는 인레이보다 비쌉니다.",
    },
    {
        "id": "dreamlens",
        "slug": "dreamlens",
        "name": "드림렌즈 (각막교정렌즈)",
        "category": "안과",
        "unit": "1개",
        "codes": [
            "4Z0440101", "4Z0440201", "4Z0440301", "4Z0440302", "4Z0440303",
            "4Z0440401", "4Z0440402", "4Z0440601", "4Z0440701", "4Z0440801", "4Z0441001",
        ],
        "note": "밤에 착용해 낮 동안 시력을 교정하는 각막교정(Ortho-K) 렌즈입니다. 제품별로 "
                "코드가 나뉘어 가격이 다르고, 여기 대표값은 공개된 11개 제품 중간값의 가운데 "
                "값입니다. 착용 단위(한쪽·양안)와 검사비 포함 여부는 병원마다 다릅니다.",
    },
    {
        "id": "hep_a",
        "slug": "hepatitis-a-vaccine",
        "name": "A형간염 예방접종 (1회)",
        "category": "예방접종",
        "unit": "1회",
        "codes": [
            "3Z5202001", "3Z5202002", "3Z5202005", "3Z5202006",
            "3Z5202007", "3Z5202008", "3Z5202010", "3Z5202011", "3Z5202012",
        ],
        "note": "A형간염 백신 1회 접종 기준입니다. 성인용과 소아용, 제품에 따라 코드와 가격이 "
                "다르고, 여기 대표값은 공개된 9개 제품 중간값의 가운데 값입니다. 접종 완료까지 "
                "보통 2회가 필요합니다.",
    },
    {
        "id": "chickenpox",
        "slug": "chickenpox-vaccine",
        "name": "수두 예방접종 (1회)",
        "category": "예방접종",
        "unit": "1회",
        "codes": ["3Z5200701", "3Z5200702", "3Z5200703", "3Z5200704"],
        "note": "수두 백신 1회 접종 기준입니다. 공개된 4개 제품의 중간값이 같아 대표값도 같습니다. "
                "국가지원 대상이면 무료로 접종할 수 있고, 대상이 아니면 비급여로 접종합니다.",
    },
]

# 2026년 행정구역 기준. 광주·전남이 '전남광주'(360000)로 통합되어 통계 필드도
# Kw(광주)가 사라지고 Cln(전남광주)만 남았다. 세종은 Sj.
SIDO = [
    ("서울", "Sl"), ("부산", "Ps"), ("대구", "Tg"), ("인천", "Ich"),
    ("대전", "Dj"), ("울산", "Usn"), ("세종", "Sj"), ("경기", "Kyg"), ("강원", "Kaw"),
    ("충북", "Ccb"), ("충남", "Ccn"), ("전북", "Clb"), ("전남광주", "Cln"), ("경북", "Ksb"),
    ("경남", "Ksn"), ("제주", "Chj"),
]
SIDO_NAMES = [s for s, _ in SIDO]

CL_STAT_FIELDS = [("상급종합", "Usgh"), ("종합병원", "Gnhp"), ("병원", "Hosp")]


# ── HTTP / XML ───────────────────────────────────────────────────────────


class ApiError(RuntimeError):
    pass


def normalize_key(raw: str) -> str:
    """공공데이터포털 인증키는 이미 URL 인코딩된 형태로 배포되기도 한다."""
    from urllib.parse import quote, unquote

    key = raw.strip()
    if "%" in key:                      # 이미 인코딩된 키 → 한 번 풀고 다시 인코딩
        key = unquote(key)
    return quote(key, safe="")


def call_api(op: str, params: dict, key: str, timeout: int = 40, retries: int = 3) -> ET.Element:
    query = {k: v for k, v in params.items() if v not in (None, "")}
    url = f"{BASE_URL}/{op}?ServiceKey={normalize_key(key)}&" + urllib.parse.urlencode(
        {k: str(v) for k, v in query.items()}
    )
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "nonpay-compare/3.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            return ET.fromstring(raw)
        except urllib.error.HTTPError as exc:
            # 403 등으로 끊겨도 본문에 인증키 오류 메시지가 담겨 오는 경우가 많다
            body = b""
            try:
                body = exc.read()
            except Exception:
                pass
            try:
                root = ET.fromstring(body)
                if root.tag == "OpenAPI_ServiceResponse":
                    parse_body(root)          # 오류 봉투면 여기서 ApiError
            except ApiError:
                raise
            except Exception:
                pass
            last_err = exc
            wait = 2 * attempt
            print(f"  · 요청 실패({attempt}/{retries}) {exc} — {wait}초 후 재시도", file=sys.stderr)
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, ET.ParseError) as exc:
            last_err = exc
            wait = 2 * attempt
            print(f"  · 요청 실패({attempt}/{retries}) {exc} — {wait}초 후 재시도", file=sys.stderr)
            time.sleep(wait)
    raise ApiError(f"{op} 호출 실패: {last_err}")


def parse_body(root: ET.Element) -> tuple[int, list[dict]]:
    """정상 응답 → (총건수, 항목 dict 목록). 오류 응답은 ApiError."""
    if root.tag == "OpenAPI_ServiceResponse":
        hdr = root.find("cmmMsgHeader")
        code = hdr.findtext("returnReasonCode") if hdr is not None else "?"
        msg = ((hdr.findtext("returnAuthMsg") if hdr is not None else "")
               or (hdr.findtext("errMsg") if hdr is not None else "")
               or "알 수 없는 오류")
        raise ApiError(f"[{code}] {msg}")

    header = root.find("header")
    result_code = (header.findtext("resultCode") if header is not None else "00") or "00"
    if result_code not in ("00", "0"):
        msg = header.findtext("resultMsg") if header is not None else ""
        raise ApiError(f"[{result_code}] {msg}")

    body = root.find("body")
    if body is None:
        return 0, []
    total = int((body.findtext("totalCount") or "0").strip() or 0)
    container = body.find("items")
    rows: list[dict] = []
    if container is not None:
        for node in container.findall("item"):
            rows.append({child.tag: (child.text or "").strip() for child in node})
    else:                                # items 래퍼 없이 바로 item 을 주는 응답
        for node in body.findall("item"):
            rows.append({child.tag: (child.text or "").strip() for child in node})
    return total, rows


def fetch_all_pages(op: str, key: str, *, page_size: int = 500, label: str = "") -> list[dict]:
    """totalCount 까지 페이지를 넘겨 전부 모은다."""
    page, collected = 1, []
    while True:
        root = call_api(op, {"pageNo": page, "numOfRows": page_size}, key, timeout=90, retries=4)
        total, rows = parse_body(root)
        if not rows:
            break
        collected.extend(rows)
        if label:
            print(f"  · {label} p{page}: {len(rows)}건 (누적 {len(collected)}/{total})", file=sys.stderr)
        if len(collected) >= total:
            break
        page += 1
        if page > 20:                     # 안전장치
            break
        time.sleep(0.12)
    return collected


def to_int(value) -> int | None:
    if value in (None, "", "-", "0"):
        return None
    digits = "".join(ch for ch in str(value) if ch.isdigit())
    return int(digits) if digits else None


def median(values) -> int | None:
    clean = [v for v in values if v]
    if not clean:
        return None
    return int(round(statistics.median(clean)))


def norm_date(raw: str) -> str:
    """stdDate '20261202' → '2026-12-02'."""
    s = (raw or "").strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s


# ── 통계 집계 ─────────────────────────────────────────────────────────────


def block(rows: list[dict], prefix: str) -> dict:
    """middAvg/prcAvg/prcMin/prcMax 를 접두어로 받아 대표값을 만든다.

    prefix: 'All' (전국) 또는 'Sl'·'Ich'·… (시·도) 또는 'Usgh'·'Gnhp'·'Hosp' (종별)
    """
    meds = [to_int(r.get(f"middAvg{prefix}")) for r in rows]
    avgs = [to_int(r.get(f"prcAvg{prefix}")) for r in rows]
    mins = [to_int(r.get(f"prcMin{prefix}")) for r in rows]
    maxs = [to_int(r.get(f"prcMax{prefix}")) for r in rows]
    usable = sum(1 for v in meds if v)
    if not usable:
        return {}
    return {
        "median": median(meds),
        "avg": median(avgs),
        "min": min([v for v in mins if v]) if any(mins) else None,
        "max": max([v for v in maxs if v]) if any(maxs) else None,
        "n": usable,
    }


def build_item(spec: dict, cl_stats: dict, sido_stats: dict) -> dict | None:
    codes = [c for c in spec["codes"] if (cl_stats.get(c) or sido_stats.get(c))]
    if not codes:
        return None
    cl_rows = [cl_stats[c] for c in codes if c in cl_stats]
    sd_rows = [sd_stats for sd_stats in (sido_stats.get(c) for c in codes) if sd_stats]

    stats = block(cl_rows, "All")
    if not stats:
        return None
    stats["basis"] = "single" if len(codes) == 1 else "variant_median"
    stats["code_count"] = len(codes)

    by_sido = []
    for name, suffix in SIDO:
        b = block(sd_rows, suffix)
        if b.get("median"):
            by_sido.append({"sido": name, **b})

    by_cl = []
    for name, suffix in CL_STAT_FIELDS:
        b = block(cl_rows, suffix)
        if b.get("median"):
            by_cl.append({"cl": name, **b})

    variants = []
    if len(codes) > 1:
        for code, row in zip(codes, cl_rows):
            med = to_int(row.get("middAvgAll"))
            if not med:
                continue
            official = row.get("npayKorNm", "")
            short = official.split("/")[-1].strip() if "/" in official else official
            variants.append({
                "code": code,
                "name": short,
                "official_name": official,
                "median": med,
                "avg": to_int(row.get("prcAvgAll")),
                "min": to_int(row.get("prcMinAll")),
                "max": to_int(row.get("prcMaxAll")),
            })
        variants.sort(key=lambda v: v["median"])

    std_dates = sorted({norm_date(r.get("stdDate", "")) for r in cl_rows if r.get("stdDate")})
    first = cl_rows[0]
    official_name = first.get("npayKorNm", "")
    if len(codes) > 1:
        # 코드가 여러 개면 첫 코드 이름만 쓰면 오해를 준다. 공통 상위 항목명까지만 쓴다.
        parts = official_name.split("/")
        if len(parts) >= 2:
            official_name = "/".join(parts[:2])

    return {
        "id": spec["id"],
        "slug": spec.get("slug", spec["id"]),
        "name": spec["name"],
        "category": spec["category"],
        "unit": spec["unit"],
        "codes": codes,
        "official_name": official_name,
        "note": spec.get("note", ""),
        "standard_date": std_dates[-1] if std_dates else "",
        "stats": stats,
        "by_sido": by_sido,
        "by_cl": by_cl,
        "variants": variants,
    }


def collect_real(key: str, item_filter: list[str] | None) -> dict:
    print("① 종별 통계를 받습니다 (714개 npayCd)", file=sys.stderr)
    cl_rows = fetch_all_pages(OP_CL_STATS, key, page_size=500, label="종별통계")
    print("② 지역별 통계를 받습니다 (714개 npayCd)", file=sys.stderr)
    sd_rows = fetch_all_pages(OP_SIDO_STATS, key, page_size=500, label="지역통계")

    cl_stats = {r.get("npayCd", ""): r for r in cl_rows}
    sido_stats = {r.get("npayCd", ""): r for r in sd_rows}
    print(f"  → 종별 {len(cl_stats)}건 · 지역 {len(sido_stats)}건 · API 호출 4회", file=sys.stderr)

    items, skipped = [], []
    for spec in CURATED:
        if item_filter and not any(f in spec["name"] or f in spec["id"] for f in item_filter):
            continue
        item = build_item(spec, cl_stats, sido_stats)
        if item is None:
            skipped.append({
                "id": spec["id"], "name": spec["name"],
                "reason": "심평원 통계(npayCd)에 해당 항목이 없음",
            })
            print(f"  ! {spec['name']}: 통계 없음 — 목록에서 제외", file=sys.stderr)
            continue
        if len(item.get("by_sido") or []) < 3:
            skipped.append({
                "id": spec["id"], "name": spec["name"],
                "reason": "지역별 통계(시·도) 응답 미확보 — 지역 표를 만들 수 없어 보류",
            })
            print(f"  ! {spec['name']}: 시·도 통계 없음 — 보류", file=sys.stderr)
            continue
        items.append(item)
        s = item["stats"]
        print(f"③ {item['name']:<26} 중간값 {s['median']:>9,}원 · 시도 {len(item['by_sido'])}개 "
              f"· 종별 {len(item['by_cl'])}개 · 코드 {len(item['codes'])}개", file=sys.stderr)

    return finish_payload(items, sample_mode=False, skipped=skipped)


def collect_cached(cache: Path, item_filter: list[str] | None) -> dict:
    """API가 느리거나 일시 중단일 때, 이미 받아 둔 원본 응답으로 같은 결과를 만든다."""
    import glob

    cl_rows = json.loads((cache / "npay_cl.json").read_text(encoding="utf-8"))
    sd_rows: list[dict] = []
    for f in sorted(glob.glob(str(cache / "sd" / "p*.json"))):
        sd_rows.extend(json.loads(Path(f).read_text(encoding="utf-8")))
    cl_stats = {r.get("npayCd", ""): r for r in cl_rows}
    sido_stats = {r.get("npayCd", ""): r for r in sd_rows}
    print(f"캐시 — 종별 {len(cl_stats)}건 · 지역 {len(sido_stats)}건", file=sys.stderr)

    items, skipped = [], []
    for spec in CURATED:
        if item_filter and not any(f in spec["name"] or f in spec["id"] for f in item_filter):
            continue
        item = build_item(spec, cl_stats, sido_stats)
        if item is None:
            skipped.append({"id": spec["id"], "name": spec["name"],
                            "reason": "심평원 통계(npayCd)에 해당 항목이 없음"})
            continue
        if len(item.get("by_sido") or []) < 3:
            skipped.append({"id": spec["id"], "name": spec["name"],
                            "reason": "지역별 통계(시·도) 응답 미확보 — 지역 표를 만들 수 없어 보류"})
            print(f"  ! {spec['name']}: 시·도 통계 없음 — 보류", file=sys.stderr)
            continue
        items.append(item)
        s = item["stats"]
        print(f"③ {item['name']:<26} 중간값 {s['median']:>9,}원 · 시도 {len(item['by_sido'])}개",
              file=sys.stderr)
    return finish_payload(items, sample_mode=False, skipped=skipped)


# ── 샘플 데이터 (미리보기 전용) ───────────────────────────────────────────

SAMPLE_BASE = {
    "dose": 90000, "shockwave": 90000, "prolo": 76000,
    "mri_brain": 490000, "mri_spine": 480000, "mri_neck": 480000,
    "us_abdomen": 120000, "us_thyroid": 90000, "us_breast": 120000,
    "endo_sedation": 90000, "implant": 1500000, "crown": 550000,
    "room_1p": 180000, "room_2p": 50000, "shingles": 170000, "flu": 35000,
    "cert_diagnosis": 20000, "cert_en": 20000, "chuna": 46000, "lasik": 2500000,
}
SIDO_FACTOR = {
    "서울": 1.12, "부산": 0.98, "대구": 0.98, "인천": 1.02, "대전": 1.0, "울산": 1.0,
    "세종": 1.05, "경기": 1.01, "강원": 0.95, "충북": 0.96, "충남": 0.97, "전북": 0.95,
    "전남광주": 0.97, "경북": 0.94, "경남": 0.96, "제주": 1.08,
}


def collect_sample(seed: int = 20261202) -> dict:
    rng = random.Random(seed)
    items = []
    for spec in CURATED:
        base = SAMPLE_BASE.get(spec["id"], 100000)
        # 100원 단위로 떨어지게
        nat = int(round(base * rng.uniform(0.96, 1.04) / 100)) * 100
        stats = {"median": nat, "avg": int(nat * rng.uniform(1.05, 1.18)),
                 "min": int(nat * 0.3), "max": int(nat * rng.uniform(2.2, 3.2)),
                 "n": 1, "basis": "single", "code_count": 1}
        by_sido = []
        for name, _ in SIDO:
            med = int(round(nat * SIDO_FACTOR[name] * rng.uniform(0.97, 1.03) / 100)) * 100
            by_sido.append({"sido": name, "median": med, "avg": int(med * 1.1),
                            "min": int(med * 0.4), "max": int(med * 2.4), "n": 1})
        by_cl = []
        for name, f in (("상급종합", 1.45), ("종합병원", 1.1), ("병원", 0.95)):
            med = int(round(nat * f / 100)) * 100
            by_cl.append({"cl": name, "median": med, "avg": int(med * 1.08),
                          "min": int(med * 0.5), "max": int(med * 2.2), "n": 1})
        items.append({
            "id": spec["id"], "slug": spec.get("slug", spec["id"]),
            "name": spec["name"], "category": spec["category"],
            "unit": spec["unit"], "codes": ["SAMPLE-" + spec["id"]],
            "official_name": spec["name"], "note": spec.get("note", ""),
            "standard_date": "2026-12-02", "stats": stats,
            "by_sido": by_sido, "by_cl": by_cl, "variants": [],
        })
    return finish_payload(items, sample_mode=True, skipped=[])


# ── 공통 마무리 ──────────────────────────────────────────────────────────


def finish_payload(items: list[dict], *, sample_mode: bool, skipped: list[dict]) -> dict:
    generated = datetime.now(KST)
    std_dates = sorted({it["standard_date"] for it in items if it["standard_date"]})
    sidos = sorted({r["sido"] for it in items for r in it["by_sido"]}, key=SIDO_NAMES.index)
    categories = []
    for it in items:
        if it["category"] not in categories:
            categories.append(it["category"])
    payload = {
        "meta": {
            "schema": SCHEMA_VERSION,
            "generated_at": generated.isoformat(timespec="seconds"),
            "generated_date": generated.strftime("%Y-%m-%d"),
            "source": SOURCE_NAME,
            "source_url": SOURCE_URL,
            "license": LICENSE,
            "scope_note": SCOPE_NOTE,
            "sample_mode": sample_mode,
            "item_count": len(items),
            "category_count": len(categories),
            "categories": categories,
            "sido_count": len(sidos),
            "sidos": sidos,
            "cl_types": [c for c, _ in CL_STAT_FIELDS],
            "standard_date": std_dates[-1] if std_dates else "",
            "standard_dates": std_dates,
            "skipped_items": skipped,
            "method": (
                "심평원이 공개하는 지역·종별 통계의 중간값(middAvg)과 평균(prcAvg), "
                "신고된 최저·최고(prcMin/prcMax)를 그대로 옮겼습니다. 한 항목에 코드가 여러 개"
                "(제품·재료·부위)면 각 코드의 중간값을 모아 그 중앙값을 대표값으로 씁니다."
            ),
            "notice": (
                "샘플 데이터입니다. 실제 병원 가격이 아니며 화면 확인용으로만 쓰세요."
                if sample_mode else
                "건강보험심사평가원이 공개한 최신 통계를 그대로 정리한 것입니다. "
                "금액은 병원급 이상 의료기관이 신고한 값의 중간값·평균이며, "
                "표시 금액은 고지의 효력이 없고 실제 금액은 해당 병원 고지가 우선합니다."
            ),
        },
        "items": items,
    }
    return payload


def write_outputs(payload: dict, out_json: Path, out_js: Path) -> None:
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    out_js.parent.mkdir(parents=True, exist_ok=True)
    out_js.write_text(
        "/* 자동 생성 파일 — 직접 고치지 마세요. scripts/fetch_hira.py 가 만듭니다. */\n"
        "window.NONPAY_DATA = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    ap = argparse.ArgumentParser(description="비급여 진료비 지역·종별 통계 수집")
    ap.add_argument("--key", help="공공데이터포털 인증키 (기본: 환경변수 DATA_GO_KR_KEY)")
    ap.add_argument("--sample", action="store_true", help="인증키가 있어도 샘플 데이터로 만든다")
    ap.add_argument("--items", help="쉼표로 구분한 항목 이름 일부 (예: 도수치료,MRI)")
    ap.add_argument("--from-cache", help="API 대신 캐시 폴더(.cache)의 응답으로 생성")
    ap.add_argument("--out", default=str(root / "data" / "nonpay.json"))
    ap.add_argument("--js", default=str(root / "site" / "data" / "nonpay.js"))
    args = ap.parse_args()

    item_filter = [s.strip() for s in args.items.split(",")] if args.items else None

    if args.from_cache:
        payload = collect_cached(Path(args.from_cache), item_filter)
        write_outputs(payload, Path(args.out), Path(args.js))
        meta = payload["meta"]
        print(
            f"\n캐시로 생성 — 항목 {meta['item_count']}개 · 보류 {len(meta['skipped_items'])}개 · "
            f"기준일 {meta['standard_date']}",
            file=sys.stderr,
        )
        return 0

    key = (args.key or os.environ.get("DATA_GO_KR_KEY") or "").strip()

    if key and not args.sample:
        print(f"실제 API 모드 — 인증키 {'*' * 6}{key[-4:]}", file=sys.stderr)
        try:
            payload = collect_real(key, item_filter)
        except ApiError as exc:
            print(f"\n수집 실패: {exc}", file=sys.stderr)
            print("인증키·활용신청 상태를 확인하거나 --sample 로 화면을 먼저 확인하세요.", file=sys.stderr)
            return 1
    else:
        print("샘플 데이터 모드 (인증키 없음 또는 --sample)", file=sys.stderr)
        payload = collect_sample()

    write_outputs(payload, Path(args.out), Path(args.js))
    meta = payload["meta"]
    print(
        f"\n완료 — 항목 {meta['item_count']}개 · 시·도 {meta['sido_count']}개 · "
        f"기준일 {meta['standard_date'] or '-'} · 샘플모드 {meta['sample_mode']}\n"
        f"  {args.out}\n  {args.js}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
