#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
비급여 진료비 수집 스크립트
────────────────────────────────────────────────────────────
공공데이터포털 · 건강보험심사평가원_비급여진료비정보조회서비스 (ID 15001700)에서
비급여 항목별 병원 가격과 지역별·종별 통계를 받아 data/nonpay.json 으로 저장한다.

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
▶ 이 API의 실제 구조 (2026-12-02 실호출로 확인)

1) getNonPaymentItemCodeList  → 54개 코드. divCd1(대분류)+divCd2(세부코드) 구조.
   병원별 가격 공개는 이 54개 항목에만 있고, 요청 파라미터는 itemCd=divCd1+divCd2
   (예: A1100 상급병실 1인실, G1100 MRI 뇌).

2) getNonPaymentItemHospList  → 병원별 행. 필드:
   yadmNm, ykiho, clCdNm, sidoCdNm, sgguCdNm, url,
   prcMin / prcMax (그 병원의 해당 항목 최소·최대), itmCdNm(세부 항목),
   itmPrcMin / itmPrcMax (세부 항목 가격), invtDt(조사일자)

3) getNonPaymentItemClcdList / getNonPaymentItemSidoCdList → 714개 npayCd 통계.
   필드는 middAvg{All,Usgh,Gnhp,Hosp}, prcMin…, prcMax…, middAvg{Sl,Ich,Kyg,…}(17개 시도).
   ※ 2)의 54개 코드와 3)의 714개 npayCd는 코드 체계가 다르다. 그래서 병원별 자료가 없는
     항목은 통계(npayCd)로만 보여 주고, 병원별 자료가 있는 항목은 수집한 병원 행으로
     중간값을 직접 계산한다(같은 병원 집합끼리 비교해야 배지가 어긋나지 않으므로).
   ※ 이 API에 아예 없는 항목(CT 복부, 틀니, 백내장 수술)은 data_level="none" 으로 표시한다.
     없는 자료를 만들지 않는다.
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

OP_ITEM_CODE = "getNonPaymentItemCodeList"      # 비급여 항목 코드 (54개)
OP_HOSP_LIST = "getNonPaymentItemHospList"      # 병원별 가격 (itemCd 필수)
OP_CL_STATS = "getNonPaymentItemClcdList"       # 종별 통계 (714 npayCd)
OP_SIDO_STATS = "getNonPaymentItemSidoCdList"   # 지역별 통계 (714 npayCd)

SOURCE_NAME = "건강보험심사평가원_비급여진료비정보조회서비스"
SOURCE_URL = "https://www.data.go.kr/data/15001700/openapi.do"
LICENSE = "공공누리 제1유형(출처표시)"
SCOPE_NOTE = (
    "건강보험심사평가원이 의료법 제45조의2에 따라 조사·공개한 병원급 이상 "
    "의료기관의 비급여 진료비 자료입니다. 동네 의원·치과의원·한의원은 포함되지 않습니다."
)

KST = timezone(timedelta(hours=9))

# ── 수집 대상 17개 항목 ───────────────────────────────────────────────────
# codes : 병원별 가격이 공개되는 54개 코드 중 이 항목에 해당하는 코드 (divCd1+divCd2)
# stats : 지역·종별 통계(npayCd)에서 찾을 이름. 끝에 "/" 가 있으면 접두어 검색.
# kind  : hospital(병원별+통계) | stats(통계만) | none(원자료에 없음)
CURATED: list[dict] = [
    {
        "id": "dose",
        "name": "도수치료 (1회)",
        "category": "재활·물리치료",
        "unit": "회",
        "kind": "stats",
        "stats": ["이학요법료/도수치료"],
        "note": "보통 1회 기준이며, 10~20회 묶음으로 결제하는 경우가 많습니다. "
                "심평원은 이 항목의 병원별 가격을 공개하지 않고 지역·종별 통계만 공개합니다.",
    },
    {
        "id": "shockwave",
        "name": "체외충격파치료 (1회)",
        "category": "재활·물리치료",
        "unit": "회",
        "kind": "stats",
        "stats": ["처치 및 수술료(근골)/체외충격파치료[근골격계질환]"],
        "note": "어깨·팔꿈치·족저근막 등 부위별로 코드가 나뉘는 경우가 있습니다. "
                "병원별 가격은 공개되지 않고 지역·종별 통계만 있습니다.",
    },
    {
        "id": "mri_brain",
        "name": "MRI (뇌·뇌혈관)",
        "category": "영상검사",
        "unit": "1회",
        "kind": "hospital",
        "codes": ["G1100", "G1200"],
        "stats": ["자기공명영상진단료(MRI-기본검사)/뇌/일반"],
        "note": "조영제 사용 여부에 따라 금액이 달라집니다. 여기 값은 조영제를 쓰지 않는 일반 검사 기준입니다.",
    },
    {
        "id": "mri_spine",
        "name": "MRI (허리·요추)",
        "category": "영상검사",
        "unit": "1회",
        "kind": "hospital",
        "codes": ["G1400"],
        "stats": ["자기공명영상진단료(MRI-기본검사)/척추-요천추/일반"],
        "note": "허리 통증으로 가장 많이 받는 검사입니다. 조영제 여부를 확인하세요.",
    },
    {
        "id": "ct_abdomen",
        "name": "CT (복부·조영제 포함)",
        "category": "영상검사",
        "unit": "1회",
        "kind": "none",
        "stats": [],
        "note": "이 오픈API에는 CT 항목이 없습니다(공개 대상 54개 항목에 미포함). "
                "국민건강보험공단·심평원의 다른 공개 자료를 확인해야 합니다.",
    },
    {
        "id": "ultrasound_abdomen",
        "name": "초음파 (복부)",
        "category": "영상검사",
        "unit": "1회",
        "kind": "hospital",
        "codes": ["B1300"],
        "stats": ["초음파검사료(진단초음파)/복부-복부 초음파/간·담낭·담도·비장·췌장-일반"],
        "note": "상복부·하복부·전체로 나뉘고, 같은 이름이라도 범위가 다를 수 있습니다. 여기 값은 상복부 일반 기준입니다.",
    },
    {
        "id": "endoscopy_sedation",
        "name": "수면 위내시경",
        "category": "내시경·검사",
        "unit": "1회",
        "kind": "hospital",
        "codes": ["K1100", "K1200", "K1300"],
        "stats": ["내시경, 천자 및 생검료 /진정내시경환자관리료"],
        "note": "심평원이 병원별로 공개하는 것은 ‘진정(수면)내시경 환자관리료’입니다. "
                "내시경 검사료 자체는 급여·비급여가 섞여 있어 별도로 확인해야 합니다.",
    },
    {
        "id": "implant",
        "name": "임플란트 (1개)",
        "category": "치과",
        "unit": "1개",
        "kind": "hospital",
        "codes": ["H1100"],
        "stats": ["치과의 보철료/치과임플란트(1치당)/"],
        "note": "픽스처(뼈에 심는 나사)만인지, 보철(치아)까지인지에 따라 크게 달라집니다. "
                "여기 값은 수술료와 보철료를 합친 1치아 묶음 가격입니다.",
    },
    {
        "id": "denture",
        "name": "틀니 (완전틀니·1악)",
        "category": "치과",
        "unit": "1악",
        "kind": "none",
        "stats": [],
        "note": "이 오픈API의 공개 항목에 틀니가 없습니다. 치과병원 홈페이지의 비급여 고지나 원무과에 확인하세요.",
    },
    {
        "id": "cataract",
        "name": "백내장 수술 (단안)",
        "category": "안과",
        "unit": "1안",
        "kind": "none",
        "stats": [],
        "note": "이 오픈API의 공개 항목에 백내장 수술이 없습니다. 인공수정체(렌즈) 종류가 가격을 좌우하므로 병원 상담이 필요합니다.",
    },
    {
        "id": "shingles_vaccine",
        "name": "대상포진 예방접종",
        "category": "예방접종",
        "unit": "1회",
        "kind": "stats",
        "stats": ["예방접종료/대상포진/"],
        "note": "백신 종류(스카이조스터·조스타박스 1회 / 싱그릭스 2회)에 따라 금액과 횟수가 다릅니다. "
                "병원별 가격은 공개되지 않아 백신별 전국·지역 중간값을 보여 줍니다.",
    },
    {
        "id": "flu_vaccine",
        "name": "독감(인플루엔자) 예방접종",
        "category": "예방접종",
        "unit": "1회",
        "kind": "stats",
        "stats": ["예방접종료/인플루엔자(독감)/"],
        "note": "제품(4가·3가)과 국가지원 대상 여부에 따라 다릅니다. "
                "병원별 가격은 공개되지 않아 제품별 전국·지역 중간값을 보여 줍니다.",
    },
    {
        "id": "room_1p",
        "name": "상급병실료 차액 (1인실·1일)",
        "category": "입원·병실",
        "unit": "1일",
        "kind": "hospital",
        "codes": ["A1100"],
        "stats": ["상급병실료/1인실"],
        "note": "건강보험 적용 병실과의 차액입니다. 병실 등급·화장실 유무에 따라 다릅니다.",
    },
    {
        "id": "room_2p",
        "name": "상급병실료 차액 (2인실·1일)",
        "category": "입원·병실",
        "unit": "1일",
        "kind": "hospital",
        "codes": ["A1200"],
        "stats": ["상급병실료/2인실"],
        "note": "입원 기간이 길면 하루 차액이 그대로 누적됩니다.",
    },
    {
        "id": "cert_diagnosis",
        "name": "진단서 (일반)",
        "category": "제증명",
        "unit": "1통",
        "kind": "hospital",
        "codes": ["E1100"],
        "stats": ["제증명수수료/진단서/일반"],
        "note": "영문·상해·후유장애 등 용도별로 수수료가 다릅니다.",
    },
    {
        "id": "cert_opinion",
        "name": "소견서",
        "category": "제증명",
        "unit": "1통",
        "kind": "hospital",
        "codes": ["E2000"],
        "stats": [],
        "note": "공개 항목명은 ‘소견서(보험회사제출용)’입니다. 보험 청구·회사 제출용으로 가장 많이 발급받는 서류입니다.",
    },
    {
        "id": "cert_en",
        "name": "영문 진단서",
        "category": "제증명",
        "unit": "1통",
        "kind": "hospital",
        "codes": ["E1700"],
        "stats": ["제증명수수료/영문진단서/일반"],
        "note": "해외 보험 청구·유학용. 번역 공증은 별도 비용입니다.",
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
CL_ORDER = ["상급종합", "종합병원", "병원", "요양병원", "치과병원", "한방병원", "정신병원"]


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
            req = urllib.request.Request(url, headers={"User-Agent": "nonpay-compare/2.0"})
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


def fetch_all_pages(op: str, params: dict, key: str, *, page_size: int = 500,
                    max_rows: int = 0, label: str = "") -> list[dict]:
    """totalCount 까지 페이지를 넘겨 전부 모은다. max_rows>0 이면 그만큼에서 멈춘다."""
    page, collected = 1, []
    while True:
        params_page = dict(params, pageNo=page, numOfRows=page_size)
        root = call_api(op, params_page, key)
        total, rows = parse_body(root)
        if not rows:
            break
        collected.extend(rows)
        if label:
            print(f"  · {label} p{page}: {len(rows)}건 (누적 {len(collected)}/{total})", file=sys.stderr)
        if len(collected) >= total:
            break
        if max_rows and len(collected) >= max_rows:
            collected = collected[:max_rows]
            break
        page += 1
        if page > 50:                     # 안전장치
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
    """invtDt '15-09-11' → '2015-09-11'."""
    s = (raw or "").strip()
    parts = [p for p in s.replace(".", "-").split("-") if p]
    if len(parts) == 3 and len(parts[0]) == 2:
        return f"20{parts[0]}-{parts[1]}-{parts[2]}"
    if len(parts) == 3 and len(parts[0]) == 4:
        return f"{parts[0]}-{parts[1]}-{parts[2]}"
    return s


def norm_sggu(sido: str, sggu: str) -> str:
    """'인천검단구' → '검단구'. 시·도 이름이 앞에 붙어 오는 경우만 떼어 낸다.

    '제주시'처럼 시·도 이름으로 시작하는 정상 지명이 있으므로, 떼고 나면
    두 글자 이상 남을 때만 뗀다('제주시' → '시' 가 되면 안 된다).
    """
    s = (sggu or "").strip()
    if sido and s.startswith(sido) and len(s) - len(sido) >= 2:
        return s[len(sido):].strip()
    return s


# ── 실제 데이터 수집 ──────────────────────────────────────────────────────


def collect_real(key: str, item_filter: list[str] | None, max_rows_per_item: int) -> dict:
    print("① 비급여 항목 코드 목록을 받습니다", file=sys.stderr)
    codes = fetch_all_pages(OP_ITEM_CODE, {}, key, page_size=1000)
    code_map: dict[str, dict] = {}
    for row in codes:
        c1, c2 = row.get("divCd1", "").strip(), row.get("divCd2", "").strip()
        if not c2:
            continue
        # 코드목록은 divCd2에 이미 대분류 문자를 붙여 준다(A1100). 아닌 경우만 붙인다.
        full = c2 if (c1 and c2.startswith(c1)) else f"{c1}{c2}"
        code_map[full] = row
    print(f"  → 병원별 공개 코드 {len(code_map)}개", file=sys.stderr)

    print("② 종별·지역별 통계를 받습니다 (714개 npayCd × 2)", file=sys.stderr)
    cl_stats = {r.get("npayCd", ""): r for r in
                fetch_all_pages(OP_CL_STATS, {}, key, page_size=500, label="종별통계")}
    sido_stats = {r.get("npayCd", ""): r for r in
                  fetch_all_pages(OP_SIDO_STATS, {}, key, page_size=500, label="지역통계")}
    print(f"  → 종별 {len(cl_stats)}건 · 지역 {len(sido_stats)}건", file=sys.stderr)

    items, hospitals, skipped = [], [], []
    calls = 0

    for spec in CURATED:
        if item_filter and not any(f in spec["name"] or f in spec["id"] for f in item_filter):
            continue

        # ③ 병원별 가격 (이 API가 공개하는 항목만)
        rows, used_codes, raw_count = [], [], 0
        for code in spec.get("codes", []):
            if code not in code_map:
                print(f"  ! {spec['id']}: 코드 {code} 가 코드목록에 없습니다", file=sys.stderr)
                continue
            code_rows = fetch_all_pages(OP_HOSP_LIST, {"itemCd": code}, key,
                                        page_size=500, max_rows=max_rows_per_item,
                                        label=f"{spec['id']}/{code}")
            calls += 1
            raw_count += len(code_rows)
            rows.extend(aggregate_hospitals(spec["id"], code, code_rows))
            used_codes.append(code)
        merged = merge_hospital_rows(rows)

        official = match_stats(spec.get("stats", []), sido_stats, cl_stats)
        if merged:
            level = "hospital"
        elif official["stats"]:
            level = "stats"
        else:
            level = "none"

        official_name = ""
        if used_codes:
            row = code_map[used_codes[0]]
            official_name = f"{row.get('divCd1Nm', '')} · {row.get('divCd2Nm', '')}".strip(" ·")
        elif official["names"]:
            official_name = official["names"][0]

        if level == "none":
            skipped.append({"id": spec["id"], "name": spec["name"],
                            "reason": "심평원 오픈API 공개 항목에 없음"})

        items.append(build_item(spec, used_codes, official_name, merged, official, level))
        hospitals.extend(merged)
        print(f"③ {spec['name']:<28} [{level:<8}] 병원 {len(merged)}곳 · 원본행 {raw_count}건"
              f" (코드 {','.join(used_codes) or '-'})", file=sys.stderr)

    print(f"  → API 호출 {calls + 3}회", file=sys.stderr)
    return finish_payload(items, hospitals, sample_mode=False, skipped=skipped)


def aggregate_hospitals(item_id: str, code: str, rows: list[dict]) -> list[dict]:
    """같은 병원이 여러 세부항목(itmCd)으로 여러 줄 나오므로 ykiho 기준으로 묶는다."""
    agg: dict[str, dict] = {}
    for row in rows:
        lo = to_int(row.get("prcMin"))
        hi = to_int(row.get("prcMax")) or lo
        if not lo:
            continue
        sido = (row.get("sidoCdNm") or "").strip()
        yk = (row.get("ykiho") or "").strip() or \
            f"{row.get('yadmNm', '')}|{sido}|{row.get('sgguCdNm', '')}"
        prev = agg.get(yk)
        if prev is None:
            agg[yk] = {
                "item": item_id,
                "name": (row.get("yadmNm") or "").strip(),
                "cl": (row.get("clCdNm") or "").strip(),
                "sido": sido,
                "sggu": norm_sggu(sido, row.get("sgguCdNm", "")),
                "url": (row.get("url") or "").strip(),
                "min": lo,
                "max": hi or lo,
                "invt": norm_date(row.get("invtDt", "")),
                "lines": 1,
                "code": code,
            }
        else:
            prev["min"] = min(prev["min"], lo)
            prev["max"] = max(prev["max"], hi or lo)
            prev["lines"] += 1
            if norm_date(row.get("invtDt", "")) > prev["invt"]:
                prev["invt"] = norm_date(row.get("invtDt", ""))
    return list(agg.values())


def merge_hospital_rows(rows: list[dict]) -> list[dict]:
    """여러 코드(예: MRI 뇌 + 뇌혈관)에 같은 병원이 나오면 한 줄로 합친다."""
    agg: dict[tuple, dict] = {}
    for row in rows:
        k = (row["name"], row["sido"], row["sggu"])
        prev = agg.get(k)
        if prev is None:
            agg[k] = dict(row)
        else:
            prev["min"] = min(prev["min"], row["min"])
            prev["max"] = max(prev["max"], row["max"])
            prev["lines"] += row["lines"]
            prev["invt"] = max(prev["invt"], row["invt"])
            if row["code"] not in prev["code"].split("+"):
                prev["code"] = prev["code"] + "+" + row["code"]
    out = list(agg.values())
    out.sort(key=lambda h: (h["sido"], h["sggu"], h["name"]))
    return out


def match_stats(patterns: list[str], sido_stats: dict, cl_stats: dict) -> dict:
    """npayCd 통계행을 이름으로 찾는다. 끝이 '/'면 접두어 검색."""
    hits: list[dict] = []
    seen: set[str] = set()
    for pattern in patterns or []:
        if pattern.endswith("/"):
            for code, row in sido_stats.items():
                if row.get("npayKorNm", "").startswith(pattern) and code not in seen:
                    hits.append(row)
                    seen.add(code)
        else:
            for code, row in sido_stats.items():
                if row.get("npayKorNm", "") == pattern and code not in seen:
                    hits.append(row)
                    seen.add(code)

    if not hits:
        return {"stats": None, "by_sido": [], "by_cl": [], "names": []}

    medians = [to_int(r.get("middAvgAll")) for r in hits]
    lows = [to_int(r.get("prcMinAll")) for r in hits]
    highs = [to_int(r.get("prcMaxAll")) for r in hits]

    by_sido = []
    for name, suffix in SIDO:
        meds = [to_int(r.get(f"middAvg{suffix}")) for r in hits]
        lo = [to_int(r.get(f"prcMin{suffix}")) for r in hits]
        hi = [to_int(r.get(f"prcMax{suffix}")) for r in hits]
        if any(meds + lo + hi):
            by_sido.append({"sido": name, "count": None,
                            "min": min([v for v in lo if v]) if any(lo) else None,
                            "median": median(meds),
                            "max": max([v for v in hi if v]) if any(hi) else None})

    by_cl = []
    for cl, suffix in CL_STAT_FIELDS:
        meds = [to_int(r.get(f"middAvg{suffix}")) for r in hits]
        if any(meds):
            by_cl.append({"cl": cl, "count": None, "min": None,
                          "median": median(meds), "max": None})

    return {
        "stats": {
            "count": None,
            "min": min([v for v in lows if v]) if any(lows) else None,
            "median": median(medians),
            "max": max([v for v in highs if v]) if any(highs) else None,
            "median_source": "official" if len(hits) == 1 else "official_aggregate",
            "basis": (f"심평원 통계 1개 항목" if len(hits) == 1
                      else f"심평원 통계 {len(hits)}개 항목의 중간값 중앙"),
        },
        "by_sido": by_sido,
        "by_cl": by_cl,
        "names": [r.get("npayKorNm", "") for r in hits],
    }


def build_item(spec: dict, codes: list[str], official_name: str, rows: list[dict],
               official: dict, level: str) -> dict:
    item = {
        "id": spec["id"],
        "code": "+".join(codes) if codes else "",
        "name": spec["name"],
        "official_name": official_name or spec["name"],
        "category": spec["category"],
        "unit": spec["unit"],
        "note": spec.get("note", ""),
        "data_level": level,
    }

    if level == "hospital":
        mins = [r["min"] for r in rows]
        invts = [r["invt"] for r in rows if r.get("invt")]
        item["stats"] = {
            "count": len(rows),
            "min": min(mins),
            "median": median(mins),
            "max": max(r["max"] for r in rows),
            "median_source": "computed",
            "basis": "공개된 병원 최소가격의 중간값",
        }
        if invts:
            item["price_asof"] = {"from": min(invts), "to": max(invts)}
        item["by_sido"] = []
        for sido in SIDO_NAMES:
            sub = [r for r in rows if r["sido"] == sido]
            if sub:
                item["by_sido"].append({
                    "sido": sido, "count": len(sub),
                    "min": min(r["min"] for r in sub),
                    "median": median([r["min"] for r in sub]),
                    "max": max(r["max"] for r in sub),
                })
        item["by_cl"] = []
        for cl in CL_ORDER:
            sub = [r for r in rows if r["cl"] == cl]
            if sub:
                item["by_cl"].append({
                    "cl": cl, "count": len(sub),
                    "min": min(r["min"] for r in sub),
                    "median": median([r["min"] for r in sub]),
                    "max": max(r["max"] for r in sub),
                })
        # 참고용: 심평원 공개 통계(전국) — 화면 배지에는 쓰지 않는다
        if official.get("stats"):
            item["official_stats"] = {k: official["stats"][k] for k in ("min", "median", "max")}
    elif level == "stats":
        item["stats"] = official["stats"]
        item["by_sido"] = official["by_sido"]
        item["by_cl"] = official["by_cl"]
    else:
        item["stats"] = {"count": None, "min": None, "median": None, "max": None,
                         "median_source": "none", "basis": "자료 없음"}
        item["by_sido"] = []
        item["by_cl"] = []
    return item


# ── 샘플 데이터 (미리보기 전용) ───────────────────────────────────────────

HOSP_BASES = ["한강병원", "새봄병원", "정다운병원", "맑은숲병원", "튼튼병원", "가람병원",
              "늘푸른병원", "다솜병원", "미소병원", "바른병원", "서진병원", "온누리병원"]
CL_MIX = ["상급종합", "종합병원", "병원", "병원", "치과병원", "한방병원", "요양병원", "병원"]


def collect_sample(seed: int = 20261202) -> dict:
    rng = random.Random(seed)
    pool = []
    for sido in SIDO_NAMES:
        n = 8 if sido in ("서울", "경기", "인천") else 4
        for i in range(n):
            cl = CL_MIX[i % len(CL_MIX)] if i else "상급종합"
            sggu = "검단구" if (sido == "인천" and i == 0) else f"{sido}샘플구{i}"
            pool.append({"name": f"샘플{sggu}{HOSP_BASES[i % len(HOSP_BASES)]}",
                         "cl": cl, "sido": sido, "sggu": sggu})
    base_price = {"mri_brain": 620000, "mri_spine": 480000, "ultrasound_abdomen": 130000,
                  "endoscopy_sedation": 70000, "implant": 1300000, "room_1p": 180000,
                  "room_2p": 70000, "cert_diagnosis": 20000, "cert_opinion": 20000,
                  "cert_en": 25000}
    items, hospitals = [], []
    for spec in CURATED:
        level = spec.get("kind", "stats")
        if level == "none":
            level = "none"
        rows = []
        if level == "hospital":
            for h in pool:
                if rng.random() > 0.85:
                    continue
                p = int(round(base_price.get(spec["id"], 100000)
                              * rng.uniform(0.55, 1.8) / 1000)) * 1000
                rows.append({"item": spec["id"], "name": h["name"], "cl": h["cl"],
                             "sido": h["sido"], "sggu": h["sggu"], "url": "",
                             "min": p, "max": int(p * rng.uniform(1.0, 1.3)) // 1000 * 1000,
                             "invt": "2026-03-01", "lines": 1, "code": "SAMPLE"})
            hospitals.extend(rows)
        if level == "hospital":
            mins = [r["min"] for r in rows]
            stats = {"count": len(rows), "min": min(mins) if mins else None,
                     "median": median(mins), "max": max(r["max"] for r in rows) if rows else None,
                     "median_source": "sample", "basis": "샘플 값"}
            by_sido = []
            for sido in SIDO_NAMES:
                sub = [r for r in rows if r["sido"] == sido]
                if sub:
                    by_sido.append({"sido": sido, "count": len(sub),
                                    "min": min(r["min"] for r in sub),
                                    "median": median([r["min"] for r in sub]),
                                    "max": max(r["max"] for r in sub)})
            by_cl = []
            for cl in CL_ORDER:
                sub = [r for r in rows if r["cl"] == cl]
                if sub:
                    by_cl.append({"cl": cl, "count": len(sub),
                                  "min": min(r["min"] for r in sub),
                                  "median": median([r["min"] for r in sub]),
                                  "max": max(r["max"] for r in sub)})
        elif level == "stats":
            m = int(round(base_price.get(spec["id"], 100000) * 1.05 / 1000)) * 1000
            stats = {"count": None, "min": int(m * 0.4), "median": m, "max": int(m * 2.4),
                     "median_source": "sample", "basis": "샘플 값"}
            by_sido = [{"sido": s, "count": None, "min": int(m * 0.5), "median": m,
                        "max": int(m * 2.2)} for s in SIDO_NAMES]
            by_cl = [{"cl": c, "count": None, "min": None,
                      "median": int(m * f), "max": None}
                     for c, f in (("상급종합", 1.4), ("종합병원", 1.1), ("병원", 1.0))]
        else:
            stats = {"count": None, "min": None, "median": None, "max": None,
                     "median_source": "none", "basis": "자료 없음"}
            by_sido, by_cl = [], []
        items.append({
            "id": spec["id"], "code": "SAMPLE-" + spec["id"], "name": spec["name"],
            "official_name": spec["name"], "category": spec["category"],
            "unit": spec["unit"], "note": spec.get("note", ""),
            "data_level": level, "stats": stats, "by_sido": by_sido, "by_cl": by_cl,
        })
    return finish_payload(items, hospitals, sample_mode=True, skipped=[])


# ── 공통 마무리 ──────────────────────────────────────────────────────────


def finish_payload(items: list[dict], hospitals: list[dict], *, sample_mode: bool,
                   skipped: list[dict]) -> dict:
    hospitals.sort(key=lambda h: (h["item"], h["sido"], h["sggu"], h["name"]))
    generated = datetime.now(KST)
    levels = {lvl: sum(1 for it in items if it["data_level"] == lvl)
              for lvl in ("hospital", "stats", "none")}
    payload = {
        "meta": {
            "generated_at": generated.isoformat(timespec="seconds"),
            "generated_date": generated.strftime("%Y-%m-%d"),
            "source": SOURCE_NAME,
            "source_url": SOURCE_URL,
            "license": LICENSE,
            "scope_note": SCOPE_NOTE,
            "sample_mode": sample_mode,
            "item_count": len(items),
            "hospital_row_count": len(hospitals),
            "coverage": levels,
            "unavailable_items": skipped,
            "hospital_price_asof": (
                {"from": min(h["invt"] for h in hospitals if h.get("invt")),
                 "to": max(h["invt"] for h in hospitals if h.get("invt"))}
                if hospitals else None
            ),
            "notice": (
                "샘플 데이터입니다. 실제 병원 가격이 아니며 화면 확인용으로만 쓰세요."
                if sample_mode else
                "건강보험심사평가원이 공개한 자료를 그대로 정리한 것입니다. "
                "항목에 따라 병원별 공개 여부가 다르며, 병원별 자료가 없는 항목은 "
                "심평원의 지역·종별 통계만 표시합니다. 표시 금액은 고지의 효력이 없고, "
                "실제 금액은 해당 병원 고지가 우선합니다."
            ),
        },
        "items": items,
        "hospitals": hospitals,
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
    ap = argparse.ArgumentParser(description="비급여 진료비 데이터 수집")
    ap.add_argument("--key", help="공공데이터포털 인증키 (기본: 환경변수 DATA_GO_KR_KEY)")
    ap.add_argument("--sample", action="store_true", help="인증키가 있어도 샘플 데이터로 만든다")
    ap.add_argument("--items", help="쉼표로 구분한 항목 이름 일부 (예: 도수치료,MRI)")
    ap.add_argument("--max-rows-per-item", type=int, default=5000,
                    help="코드당 최대 수집 행 수 (기본 5000)")
    ap.add_argument("--out", default=str(root / "data" / "nonpay.json"))
    ap.add_argument("--js", default=str(root / "site" / "data" / "nonpay.js"))
    args = ap.parse_args()

    key = (args.key or os.environ.get("DATA_GO_KR_KEY") or "").strip()
    item_filter = [s.strip() for s in args.items.split(",")] if args.items else None

    if key and not args.sample:
        print(f"실제 API 모드 — 인증키 {'*' * 6}{key[-4:]}", file=sys.stderr)
        try:
            payload = collect_real(key, item_filter, args.max_rows_per_item)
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
        f"\n완료 — 항목 {meta['item_count']}개 "
        f"(병원별 {meta['coverage']['hospital']} · 통계만 {meta['coverage']['stats']} · "
        f"자료없음 {meta['coverage']['none']}) · 병원 행 {meta['hospital_row_count']}건 "
        f"· 샘플모드 {meta['sample_mode']}\n  {args.out}\n  {args.js}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
