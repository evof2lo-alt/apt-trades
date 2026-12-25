"""국토부 아파트 매매 실거래가(상세)를 받아 data/trades.csv 로 저장한다.

- 최근 MONTHS개월 전체를 매번 새로 받는다(늦은 신고와 계약 해제 반영).
- 하나라도 실패하면 기존 CSV를 건드리지 않고 종료한다.
- 인증키가 로그에 남지 않도록 오류 메시지에 요청 주소를 넣지 않는다.
"""
import csv
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
MONTHS = 3
PAGE_SIZE = 1000
OUT = Path("data/trades.csv")

# 법정동코드 앞 5자리. 새 지역은 여기에 한 줄 추가한다.
DISTRICTS = {
    "41111": "수원시 장안구",
    "41115": "수원시 팔달구",
    "41117": "수원시 영통구",
    "41220": "평택시",
    "41173": "안양시 동안구",
    "41465": "용인시 수지구",
}
COLUMNS = ["district", "dong", "apt", "area_m2", "contract_date", "floor",
           "price_manwon", "deal_type", "canceled", "cancel_date"]


def recent_months(n):
    now = datetime.now(timezone(timedelta(hours=9)))
    y, m = now.year, now.month
    result = []
    for _ in range(n):
        result.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return result


def request_page(key, code, month, page):
    params = {"serviceKey": key, "LAWD_CD": code, "DEAL_YMD": month,
              "pageNo": page, "numOfRows": PAGE_SIZE}
    problem = ""
    for attempt in range(3):
        if attempt:
            time.sleep(5 * attempt)
        try:
            r = requests.get(URL, params=params, timeout=30)
        except requests.RequestException as e:
            problem = f"연결 실패({type(e).__name__})"
            continue
        if r.status_code != 200:
            problem = f"HTTP {r.status_code}"
            continue
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            problem = "XML이 아닌 응답"
            continue
        result = root.findtext(".//resultCode")
        if result in ("00", "000"):
            return root
        reason = (root.findtext(".//returnAuthMsg")
                  or root.findtext(".//resultMsg") or "알 수 없음")
        problem = f"API 오류: {reason}"
    sys.exit(f"[실패] {DISTRICTS[code]} {month}: {problem}")


def fetch(key, code, month):
    rows, page, seen = [], 1, 0
    while True:
        root = request_page(key, code, month, page)
        items = root.findall(".//item")
        seen += len(items)
        for it in items:
            def get(tag):
                return (it.findtext(tag) or "").strip()
            rows.append({
                "district": DISTRICTS[code],
                "dong": get("umdNm"),
                "apt": get("aptNm"),
                "area_m2": get("excluUseAr"),
                "contract_date": f"{int(get('dealYear'))}-{int(get('dealMonth')):02d}-{int(get('dealDay')):02d}",
                "floor": get("floor"),
                "price_manwon": get("dealAmount").replace(",", ""),
                "deal_type": get("dealingGbn"),
                "canceled": get("cdealType"),
                "cancel_date": get("cdealDay"),
            })
        if not items or seen >= int(root.findtext(".//totalCount") or 0):
            return rows
        page += 1


def main():
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    if not key:
        sys.exit("DATA_GO_KR_KEY 가 비어 있습니다. GitHub Secrets를 확인하세요.")
    rows = []
    for code in DISTRICTS:
        for month in recent_months(MONTHS):
            got = fetch(key, code, month)
            print(f"{DISTRICTS[code]} {month}: {len(got)}건")
            rows += got
            time.sleep(0.3)
    if not rows:
        sys.exit("[실패] 받은 거래가 0건이라 저장하지 않습니다.")
    rows.sort(key=lambda r: tuple(r[c] for c in COLUMNS))
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    Path("data/updated_at.txt").write_text(
        datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds") + "\n")
    print(f"저장 완료: {len(rows)}건")


if __name__ == "__main__":
    main()
