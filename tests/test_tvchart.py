"""
tests/test_tvchart.py : 트레이딩뷰 엔진 차트 · 코인 실시간 데이터 검증 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------
  1. ★ 차트(브라우저, chart.js)가 계산하는 이동평균 · 볼린저 · RSI · MACD 가
     파이썬(services/market.py) 계산과 똑같은지  ← node 가 설치된 컴퓨터에서만 (없으면 건너뜀)
  2. 봉 표 → 차트로 보내는 숫자 목록 (현지 시각이 그대로 찍히게 'UTC 인 척' 바꾸는지)
  3. 업비트 봉 · 현재가 응답 정리 (최신순 → 오래된순, 한국 시각)
  4. 코인 구분 · 야후 코드 바꾸기 · 24시간 장 상태
결과는 logs/test_tvchart_result.txt 에 저장됩니다.
"""

import json
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from data import realtime  # noqa: E402
from services import market  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_tvchart_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    print(text)
    lines.append(str(text))


def run_test(title, func):
    log(f"\n=== {title} ===")
    try:
        result = func()
        summary.append(("⏭️" if result is None else ("✅" if result else "❌"), title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


def make_closes(n=300, seed=7):
    rng = np.random.default_rng(seed)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    closes[150:160] = closes[149]                       # 가격이 그대로인 구간 (RSI 50 처리 확인)
    return closes


# 1) 브라우저 지표 = 파이썬 지표
def test_js_matches_python():
    node = shutil.which("node")
    if not node:
        log("  node 가 없어서 건너뜀 (브라우저 계산 비교는 개발용 검사)")
        return None
    closes = make_closes()
    df = pd.DataFrame({"Close": closes}, index=pd.date_range("2024-01-01", periods=len(closes), freq="D"))
    py = market.add_indicators(df, mas=[5, 20, 60, 120], bollinger=True, rsi=True, macd=True)
    script = (
        "const m = require(process.argv[1]); const c = JSON.parse(process.argv[2]);"
        "const b = m.bollinger(c, 20, 2), r = m.rsi(c, 14), d = m.macd(c);"
        "console.log(JSON.stringify({ma5: m.sma(c,5), ma20: m.sma(c,20), ma60: m.sma(c,60), ma120: m.sma(c,120),"
        " up: b.up, low: b.low, rsi: r, macd: d.line, sig: d.sig, hist: d.hist}));"
    )
    out = subprocess.run([node, "-e", script, str(PROJECT_ROOT / "components" / "tvchart" / "chart.js"),
                          json.dumps([float(v) for v in closes])], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        log(out.stderr)
        return False
    js = json.loads(out.stdout)
    pairs = {"ma5": "MA5", "ma20": "MA20", "ma60": "MA60", "ma120": "MA120", "up": "BB_upper", "low": "BB_lower",
             "rsi": "RSI", "macd": "MACD", "sig": "MACD_signal", "hist": "MACD_hist"}
    ok = True
    for j, p in pairs.items():
        a = np.array([np.nan if v is None else v for v in js[j]], dtype=float)
        b = py[p].to_numpy(dtype=float)
        same_gaps = np.array_equal(np.isnan(a), np.isnan(b))
        diff = np.nanmax(np.abs(a - b)) if (~np.isnan(a)).any() else 0
        good = same_gaps and diff < 1e-6
        ok &= good
        log(f"  {p:12s} 빈칸 위치 같음 {same_gaps}, 최대 차이 {diff:.2e} {'✅' if good else '❌'}")
    return ok


# 2) 봉 → 차트 숫자
def test_rows():
    from ui.tvchart import candles_to_rows
    idx = pd.to_datetime(["2026-12-03 09:30", "2026-12-03 09:31"])
    df = pd.DataFrame({"Open": [1, 2], "High": [2, 3], "Low": [0.5, 1.5], "Close": [1.5, 2.5], "Volume": [10, None]},
                      index=idx)
    rows = candles_to_rows(df)
    expected_t = int(pd.Timestamp("2026-12-03 09:30", tz="UTC").timestamp())
    ok = rows[0] == [expected_t, 1.0, 2.0, 0.5, 1.5, 10.0] and rows[1][0] - rows[0][0] == 60 and rows[1][5] == 0.0
    ok &= candles_to_rows(pd.DataFrame()) == []
    log(f"  첫 줄 {rows[0]} (09:30 이 그대로 찍히도록)")
    return ok


# 3) 업비트 응답
def test_upbit_parse():
    items = [   # 업비트는 최신 봉이 먼저 옴
        {"candle_date_time_kst": "2026-12-04T10:05:00", "candle_date_time_utc": "2026-12-04T01:05:00",
         "opening_price": 101, "high_price": 103, "low_price": 100, "trade_price": 102, "candle_acc_trade_volume": 1.5},
        {"candle_date_time_kst": "2026-12-04T10:00:00", "candle_date_time_utc": "2026-12-04T01:00:00",
         "opening_price": 100, "high_price": 101, "low_price": 99, "trade_price": 101, "candle_acc_trade_volume": 2.0},
    ]
    df = realtime.parse_upbit_candles(items)
    ok = list(df.index) == [pd.Timestamp("2026-12-04 10:00"), pd.Timestamp("2026-12-04 10:05")]
    ok &= df["Close"].tolist() == [101, 102] and df["Volume"].tolist() == [2.0, 1.5]
    ok &= realtime.parse_upbit_candles([]).empty
    ticker = realtime.parse_upbit_ticker({"trade_price": 140_000_000, "prev_closing_price": 138_000_000,
                                          "opening_price": 138_500_000, "high_price": 141_000_000,
                                          "low_price": 137_900_000, "acc_trade_volume_24h": 2345.6,
                                          "highest_52_week_price": 160_000_000, "lowest_52_week_price": 80_000_000})
    q = realtime.Quote(ticker="KRW-BTC", currency="KRW", **ticker)
    ok &= abs(q.change_pct - (140 / 138 - 1)) < 1e-12 and q.year_high == 160_000_000
    log(f"  봉 순서 {list(df.index.strftime('%H:%M'))}, 비트코인 등락률 {q.change_pct:+.2%}")
    return ok


# 4) 코인 구분
def test_crypto_basics():
    ok = realtime.market_of("krw-btc") == "CRYPTO" and realtime.currency_of("KRW-ETH") == "KRW"
    ok &= realtime.yahoo_symbol("KRW-BTC") == "BTC-KRW" and realtime.yahoo_symbol("AAPL") == "AAPL"
    ok &= realtime.market_status("CRYPTO", pd.Timestamp("2026-12-05 03:00", tz="UTC"))["state"] == "24시간 거래"   # 토요일에도
    ok &= realtime.display_name("KRW-BTC") == "비트코인"
    ok &= set(realtime.CRYPTO_PERIODS) == set(realtime.CHART_PERIODS)
    log(f"  KRW-BTC → {realtime.yahoo_symbol('KRW-BTC')}, 토요일에도 24시간 거래")
    return ok


run_test("1. 차트 지표 계산 = 파이썬 계산", test_js_matches_python)
run_test("2. 봉 → 차트 숫자 (현지 시각 유지)", test_rows)
run_test("3. 업비트 봉 · 현재가 정리", test_upbit_parse)
run_test("4. 코인 구분 · 24시간 장", test_crypto_basics)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
