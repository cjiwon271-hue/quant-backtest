"""
tests/test_chart_time.py : 차트 시간 · 봉 종류 검증 (인터넷 불필요)
  1. 미국 분봉: 뉴욕 시각 → 한국 시각 (겨울 +14시간, 서머타임 +13시간)
  2. 한국 분봉 · 미국 일봉은 그대로
  3. 봉 종류 8개가 주식 · 코인 모두 있고, 야후 무료 한도 안의 기간인지
결과는 logs/test_chart_time_result.txt
"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from data import realtime as rt  # noqa: E402

lines, summary = [], []


def log(t=""):
    print(t); lines.append(str(t))


def check(title, ok):
    summary.append(("✅" if ok else "❌", title)); log(f"{'✅' if ok else '❌'} {title}")


def bars(times):
    idx = pd.DatetimeIndex(pd.to_datetime(times))
    return pd.DataFrame({"Open": 1.0, "High": 1.0, "Low": 1.0, "Close": 1.0, "Volume": 0}, index=idx)


us = rt.to_chart_time(bars(["2026-12-04 09:30", "2026-12-04 15:59"]), "US", "1m")
log(f"미국 겨울 09:30, 15:59 → {list(us.index.strftime('%m/%d %H:%M'))}")
check("미국 겨울: 뉴욕 09:30 → 한국 23:30", list(us.index.strftime("%m/%d %H:%M")) == ["12/04 23:30", "12/05 05:59"])
dst = rt.to_chart_time(bars(["2026-07-06 09:30"]), "US", "5m")
check("미국 서머타임: 뉴욕 09:30 → 한국 22:30", dst.index[0].strftime("%H:%M") == "22:30")
kr = rt.to_chart_time(bars(["2026-12-04 09:00"]), "KR", "1m")
check("한국 분봉은 그대로", kr.index[0].strftime("%H:%M") == "09:00")
daily = rt.to_chart_time(bars(["2026-12-04"]), "US", "1d")
check("미국 일봉 날짜는 그대로", daily.index[0] == pd.Timestamp("2026-12-04"))
check("봉 종류: 주식 · 코인 같은 8개", list(rt.CHART_INTERVALS) == list(rt.CRYPTO_INTERVALS) ==
      ["1분", "5분", "15분", "30분", "1시간", "일봉", "주봉", "월봉"])
limits = {"1m": 7, "5m": 60, "15m": 60, "30m": 60, "60m": 730}
days = {"5d": 5, "1mo": 31, "60d": 60, "1y": 365}
check("분봉 · 시봉 기간이 야후 무료 한도 안", all(days[p] <= limits[i] for i, p, _ in rt.CHART_INTERVALS.values() if i in limits))
check("예전 기간 키도 그대로 동작", rt.chart_spec("1년")[0] == "1d" and rt.crypto_spec("1일")[0] == "minutes/5")
log("\n================ 요약 ================")
for m, t in summary:
    log(f"{m} {t}")
(ROOT / "logs").mkdir(exist_ok=True)
(ROOT / "logs" / "test_chart_time_result.txt").write_text("\n".join(lines), encoding="utf-8")
