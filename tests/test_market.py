"""
tests/test_market.py : 시세 탭 계산 검증 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------
  1. 이동평균 · 볼린저 · RSI · MACD 가 공식(손 계산)과 같은지
  2. 긴 기간을 받아서 지표를 계산한 뒤 잘라도, 잘린 첫날부터 이동평균이 바로 있는지
  3. 장 상태 판단 (한국 · 미국, 주말, 서머타임)
  4. 봉 데이터 정리 (0 이하 값 제거, 현지 시각 변환, yf.download 형식)
  5. 일봉 → 주봉 · 월봉 묶기
  6. 여러 종목 현재가 · 등락률 (쉬는 날이 달라도 각자 마지막 두 날로 계산)
  7. 관심종목 추가 · 삭제 · 중복 · 저장 글자
  8. 숫자 표시 (원 · 달러 · 조 · 억 · 만, 상승 빨강 · 하락 파랑)
  9. 뉴스 두 가지 형식 모두 읽기
결과는 logs/test_market_result.txt 에 저장됩니다.
"""

import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from data import realtime  # noqa: E402
from services import market  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_market_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    print(text)
    lines.append(str(text))


def run_test(title, func):
    log(f"\n=== {title} ===")
    try:
        summary.append(("✅" if func() else "❌", title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


def make_candles(n=300, seed=1, freq="B"):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.015, n)))
    open_ = close * (1 + rng.normal(0, 0.005, n))
    high = np.maximum(open_, close) * (1 + abs(rng.normal(0, 0.004, n)))
    low = np.minimum(open_, close) * (1 - abs(rng.normal(0, 0.004, n)))
    idx = pd.date_range("2024-01-01", periods=n, freq=freq)
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close,
                         "Volume": rng.integers(1000, 9000, n).astype(float)}, index=idx)


def close_enough(a, b, tol=1e-9):
    return abs(a - b) < tol


# 1) 지표 공식
def test_indicators():
    df = make_candles()
    out = market.add_indicators(df, mas=[5, 20], bollinger=True, rsi=True, macd=True)
    c = df["Close"].to_numpy()
    i = 250
    ma5 = c[i - 4:i + 1].mean()
    window = c[i - 19:i + 1]
    upper = window.mean() + 2 * window.std(ddof=0)
    # MACD 손 계산 (지수이동평균: 오늘 = 어제 + α × (오늘 값 − 어제), α = 2/(n+1))
    def ema(values, span):
        a, e = 2 / (span + 1), values[0]
        for v in values[1:]:
            e = e + a * (v - e)
        return e
    macd_hand = ema(c[:i + 1], 12) - ema(c[:i + 1], 26)
    # RSI 손 계산 (와일더 방식: α = 1/14 지수이동평균, 첫 값은 첫 번째 변화로 시작)
    diff = np.diff(c[:i + 1])
    gain, loss = np.clip(diff, 0, None), np.clip(-diff, 0, None)
    ag, al = gain[0], loss[0]
    for g, l in zip(gain[1:], loss[1:]):
        ag += (g - ag) / 14
        al += (l - al) / 14
    rsi_hand = 100 - 100 / (1 + ag / al)
    checks = {
        "5선": close_enough(out["MA5"].iloc[i], ma5),
        "볼린저 상단": close_enough(out["BB_upper"].iloc[i], upper),
        "MACD": close_enough(out["MACD"].iloc[i], macd_hand, 1e-8),
        "RSI": abs(out["RSI"].iloc[i] - rsi_hand) < 0.5,
        "히스토그램 = MACD − 시그널": close_enough(out["MACD_hist"].iloc[i], out["MACD"].iloc[i] - out["MACD_signal"].iloc[i]),
    }
    log(f"  RSI 앱 {out['RSI'].iloc[i]:.3f} / 손 계산 {rsi_hand:.3f}")
    for k, v in checks.items():
        log(f"  {k}: {'✅' if v else '❌'}")
    return all(checks.values())


# 2) 길게 받아 계산한 뒤 자르기
def test_trim():
    df = make_candles(n=400)
    out = market.add_indicators(df, mas=[120])
    shown = market.trim_to_window(out, pd.DateOffset(months=3))
    span = (shown.index[-1] - shown.index[0]).days
    ok = shown["MA120"].notna().all() and 85 <= span <= 92 and shown.index[-1] == df.index[-1]
    log(f"  보여주는 봉 {len(shown)}개, {span}일, 첫날부터 120선 있음: {shown['MA120'].notna().all()}")
    ok &= market.trim_to_window(out, None) is out
    return ok


# 3) 장 상태
def test_market_status():
    cases = [
        ("KR", "2026-12-03 05:00", "장중"),         # UTC 05:00 = 서울 14:00 (목)
        ("KR", "2026-12-03 07:00", "장 마감"),       # 서울 16:00
        ("KR", "2026-12-02 23:30", "장 시작 전"),    # 서울 12/03 08:30
        ("KR", "2026-12-05 03:00", "휴장(주말)"),    # 토요일
        ("US", "2026-12-03 15:00", "장중"),         # 겨울: 뉴욕 10:00 (UTC−5)
        ("US", "2026-12-03 14:00", "장 시작 전"),    # 뉴욕 09:00
        ("US", "2026-07-01 13:45", "장중"),         # 여름(서머타임): 뉴욕 09:45 (UTC−4)
        ("US", "2026-07-01 20:30", "장 마감"),       # 뉴욕 16:30
    ]
    ok = True
    for mkt, utc, expected in cases:
        got = realtime.market_status(mkt, pd.Timestamp(utc, tz="UTC"))["state"]
        ok &= got == expected
        log(f"  {mkt} UTC {utc} → {got} (예상 {expected}) {'✅' if got == expected else '❌'}")
    return ok


# 4) 봉 정리
def test_clean():
    idx = pd.date_range("2026-12-03 14:30", periods=4, freq="1min", tz="UTC")   # 뉴욕 09:30~
    raw = pd.DataFrame({"Open": [10, 11, 0, 12], "High": [11, 12, 1, 13], "Low": [9, 10, 0, 11],
                        "Close": [10.5, 11.5, 0.5, 12.5], "Volume": [100, None, 5, 300],
                        "Dividends": 0, "Stock Splits": 0}, index=idx)
    df = realtime.clean_candles(raw, "US")
    ok = len(df) == 3 and df.index[0] == pd.Timestamp("2026-12-03 09:30") and df.index.tz is None
    ok &= list(df.columns) == ["Open", "High", "Low", "Close", "Volume"] and df["Volume"].iloc[1] == 0
    multi = raw.copy()
    multi.columns = pd.MultiIndex.from_product([multi.columns, ["AAPL"]])
    ok &= realtime.clean_candles(multi, "US").equals(df)
    ok &= realtime.clean_candles(pd.DataFrame(), "US").empty
    log(f"  0 가격 봉 제거 → {len(df)}개, 첫 봉 현지시각 {df.index[0]}")
    return ok


# 5) 주봉 · 월봉
def test_resample():
    df = make_candles(n=30)
    week = realtime.resample_candles(df, "W-FRI")
    first = df[df.index <= week.index[0]]
    ok = (week["Open"].iloc[0] == first["Open"].iloc[0] and week["Close"].iloc[0] == first["Close"].iloc[-1]
          and close_enough(week["High"].iloc[0], first["High"].max())
          and close_enough(week["Volume"].iloc[0], first["Volume"].sum()))
    month = realtime.resample_candles(df, "ME")
    ok &= close_enough(month["Volume"].sum(), df["Volume"].sum())
    log(f"  일봉 30개 → 주봉 {len(week)}개, 월봉 {len(month)}개")
    return ok


# 6) 여러 종목 현재가
def test_snapshot():
    idx = pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03"])
    closes = pd.DataFrame({"AAPL": [100, 102, np.nan],          # 미국은 아직 12/03 장이 안 열림
                           "005930.KS": [70000, 70000, 71400],
                           "BAD": [np.nan, np.nan, 5]}, index=idx)
    snap = realtime.snapshot_from_closes(closes)
    ok = (close_enough(snap.loc["AAPL", "change_pct"], 0.02) and close_enough(snap.loc["005930.KS", "change"], 1400)
          and pd.isna(snap.loc["BAD", "price"]))
    ok &= realtime.market_of("035720.KQ") == "KR" and realtime.market_of("tsla") == "US"
    log(f"  AAPL {snap.loc['AAPL', 'change_pct']:+.2%}, 삼성전자 {snap.loc['005930.KS', 'change']:+,.0f}원, 자료 부족 종목은 빈칸")
    return ok


# 7) 관심종목
def test_watchlist():
    items = market.parse_watchlist(" aapl, 005930.ks ,AAPL,, tsla")
    ok = items == ["AAPL", "005930.KS", "TSLA"]
    ok &= market.add_to_watchlist(items, "nvda") == items + ["NVDA"]
    ok &= market.add_to_watchlist(items, "aapl") == items                 # 중복은 안 넣음
    ok &= market.remove_from_watchlist(items, "005930.ks") == ["AAPL", "TSLA"]
    ok &= market.parse_watchlist(market.watchlist_to_text(items)) == items
    ok &= market.parse_watchlist(None) == [] and len(market.parse_watchlist(",".join(f"T{i}" for i in range(30)))) == 20
    log(f"  정리 결과 {items}")
    return ok


# 8) 숫자 표시
def test_format():
    checks = {
        "원": market.format_price(72300, "KRW") == "72,300원",
        "달러": market.format_price(185.234, "USD") == "$185.23",
        "전일대비 상승": market.format_change(1200, 0.0169, "KRW") == "▲ 1,200 (+1.69%)",
        "전일대비 하락": market.format_change(-2.1, -0.0112, "USD") == "▼ 2.10 (-1.12%)",
        "조원": market.format_big(4.31e14, "KRW") == "431.0조원",
        "억원": market.format_big(5.5e10, "KRW") == "550억원",
        "T달러": market.format_big(3.2e12, "USD") == "$3.20T",
        "거래량 만": market.format_volume(12_345_678) == "1,235만",
        "상승 빨강 · 하락 파랑": market.change_color(1) == "#F04452" and market.change_color(-1) == "#3182F6",
        "빈 값": market.format_price(None, "KRW") == "-" and market.format_change(None, None, "USD") == "-",
    }
    for k, v in checks.items():
        log(f"  {k}: {'✅' if v else '❌'}")
    return all(checks.values())


# 9) 뉴스
def test_news():
    old = [{"title": "Apple hits record", "link": "https://x.com/a", "publisher": "Reuters",
            "providerPublishTime": 1796300000}]
    new = [{"id": "1", "content": {"title": "Nvidia earnings", "pubDate": "2026-12-03T01:00:00Z",
                                   "provider": {"displayName": "Yahoo Finance"},
                                   "canonicalUrl": {"url": "https://y.com/b"}}},
           {"id": "2", "content": {"title": None}}]                                  # 제목 없는 건 버림
    parsed = realtime.parse_news(old) + realtime.parse_news(new)
    ok = len(parsed) == 2 and parsed[1]["time"] == "12/03 10:00" and parsed[0]["publisher"] == "Reuters"
    log(f"  {[(n['title'], n['time']) for n in parsed]}")
    return ok


run_test("1. 보조지표 공식 (이동평균 · 볼린저 · RSI · MACD)", test_indicators)
run_test("2. 길게 받아 계산 후 자르기", test_trim)
run_test("3. 장 상태 (한국 · 미국 · 주말 · 서머타임)", test_market_status)
run_test("4. 봉 데이터 정리", test_clean)
run_test("5. 주봉 · 월봉 묶기", test_resample)
run_test("6. 여러 종목 현재가 · 등락률", test_snapshot)
run_test("7. 관심종목", test_watchlist)
run_test("8. 숫자 표시", test_format)
run_test("9. 뉴스 형식", test_news)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
