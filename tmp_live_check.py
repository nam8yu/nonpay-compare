#!/usr/bin/env python3
"""배포 후 라이브 점검 — sitemap 61 URL 상태와 이전 오류 문구 잔존 확인."""
import re
import time
import urllib.request
import urllib.error

BASE = "https://nonpaycheck.com"
UA = {"User-Agent": "Mozilla/5.0 (nonpaycheck deploy check)"}

OLD_PHRASES = [
    "병원에서 들은 그 가격",
    "중간값보다 20% 이상",
    "가격 분포가 넓다",
    "분포가 넓다는",
    "1모당",
    "모수 비례",
    "750모 기준",
    "도수치료, MRI, 상급병실료",
    "모수·추가 비용",
    "병원을 가격순으로 세운 가운데 값</span>\n      </div>",
]


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", "replace")


def main():
    _, sm = get(BASE + "/sitemap.xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", sm)
    print("sitemap urls:", len(locs))
    bad = []
    hits = []
    for i, u in enumerate(locs, 1):
        try:
            code, body = get(u)
        except urllib.error.HTTPError as e:
            code, body = e.code, ""
        except Exception as e:  # noqa: BLE001
            code, body = "ERR", str(e)
        if code != 200:
            bad.append((code, u))
        for ph in OLD_PHRASES:
            if ph in body:
                hits.append((u, ph))
        if i % 10 == 0:
            print("  ...", i)
        time.sleep(0.05)
    print("non-200:", bad)
    print("old phrase hits:", hits)


if __name__ == "__main__":
    main()
