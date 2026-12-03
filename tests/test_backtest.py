"""
tests/test_backtest.py : 백테스트 엔진과 성과지표 검증
------------------------------------------------------------------------
'정답을 손으로 계산할 수 있는' 가짜 데이터를 넣어서, 엔진 결과가 정답과 같은지 확인합니다.
  1. 매일 1%씩 오르는 주가 → Buy & Hold 누적수익률 = 1.01^(일수) − 1
  2. 같은 데이터 + 거래비용 → 매수 비용 1번만 빠졌는지
  3. 중간에 사고파는 전략 → 보유한 날 수익 + 비용 2번이 정확한지
  4. 매일 1%씩 내리는 주가 → MDD, 승률
  5. 손으로 계산 가능한 MDD 예제
  6. 샤프지수 · 변동성 → numpy 로 직접 계산한 값과 비교
  7. 한국·미국 휴장일이 다른 데이터의 날짜 정렬
  8. 전략 → 백테스트 연결 (엔진이 shift 를 또 하지 않는지)
결과는 화면과 logs/test_backtest_result.txt 에 저장됩니다.
"""

import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backtest import (  # noqa: E402
    align_curves, align_prices, compare_metrics, compute_metrics, convert_currency,
    format_metric, run_backtest, run_buy_and_hold,
)
from backtest.metrics import max_drawdown  # noqa: E402
from strategies import run_strategy  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_backtest_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    print(text)
    lines.append(str(text))


def close(a, b, tol=1e-9):
    """두 숫자가 (컴퓨터 계산 오차 범위 안에서) 같은지"""
    return abs(a - b) <= tol * max(1.0, abs(b))


def check(label, actual, expected, fmt="{:.6%}"):
    """실제 값과 정답을 나란히 출력하고 같은지 돌려줌"""
    ok = close(actual, expected)
    log(f"  {label:18s} 계산 {fmt.format(actual):>16s} | 정답 {fmt.format(expected):>16s} {'✅' if ok else '❌'}")
    return ok


def run_test(title, func):
    log(f"\n=== {title} ===")
    try:
        summary.append(("✅" if func() else "❌", title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


def steady_prices(daily_rate, n_days, start="2024-01-02"):
    """매일 같은 비율로 변하는 가짜 주가 (100에서 출발, 평일만)"""
    index = pd.bdate_range(start, periods=n_days)
    return pd.Series(100 * (1 + daily_rate) ** np.arange(n_days), index=index)


N = 253   # 가격 253일 = 수익이 생기는 날 252일 (= 1년치 거래일)


# 1) 매일 +1%, 비용 0
def test_bh_up():
    prices = steady_prices(0.01, N)
    bh = run_buy_and_hold(prices, cost_rate=0)
    m = compute_metrics(bh)
    years = (prices.index[-1] - prices.index[0]).days / 365.25
    expected_total = 1.01 ** (N - 1) - 1
    log(f"  가격 {N}일: {prices.iloc[0]:.2f} → {prices.iloc[-1]:,.2f}  (수익이 생기는 날 {N - 1}일)")
    ok = check("누적수익률", m["누적수익률"], expected_total)
    ok &= check("CAGR", m["CAGR"], (1 + expected_total) ** (1 / years) - 1)
    ok &= check("MDD", m["MDD"], 0.0)
    ok &= check("연환산 변동성", m["연환산 변동성"], 0.0)
    ok &= check("최종 금액", m["최종 금액"], 10_000_000 * 1.01 ** (N - 1), "{:,.0f}")
    log(f"  샤프지수: {format_metric('샤프지수', m['샤프지수'])}  (흔들림이 0이라 나눌 수 없어 '계산 불가'가 정상)")
    log(f"  승률 {format_metric('승률', m['승률'])}, 총 거래 {m['총 거래 횟수']}회 (첫날 매수 1회)")
    ok &= m["총 거래 횟수"] == 1 and m["승률"] == 1.0 and np.isnan(m["샤프지수"])
    # 누적수익률 곡선이 날마다 정확한지도 확인
    expected_curve = 1.01 ** np.arange(N) - 1
    ok &= np.allclose(bh.cumulative.values, expected_curve, rtol=1e-12, atol=1e-12)
    log(f"  날짜별 누적수익률 {N}개 전부 일치: {'✅' if ok else '❌'}")
    return ok


# 2) 같은 데이터 + 거래비용 (미국 0.1%, 한국 0.25%)
def test_bh_cost():
    prices = steady_prices(0.01, N)
    ok = True
    for market, rate in [("US", 0.001), ("KR", 0.0025)]:
        bh = run_buy_and_hold(prices, market=market)
        log(f"  [{market}] 거래비용률 {bh.cost_rate:.2%} 자동 적용")
        ok &= close(bh.cost_rate, rate)
        ok &= check("누적수익률", compute_metrics(bh)["누적수익률"], (1 - rate) * 1.01 ** (N - 1) - 1)
    custom = run_buy_and_hold(prices, cost_rate=0.005)
    ok &= check("직접 지정 0.5%", compute_metrics(custom)["누적수익률"], 0.995 * 1.01 ** (N - 1) - 1)
    return ok


# 3) 중간에 사고파는 전략
def test_round_trip():
    prices = steady_prices(0.01, 30)
    position = pd.Series(0, index=prices.index)
    position.iloc[5:15] = 1        # 6번째 날부터 10일 보유 → 16번째 날 현금
    c = 0.001
    res = run_backtest(prices, position, cost_rate=c)
    m = compute_metrics(res)
    expected = (1 - c) * 1.01 ** 10 * (1 - c) - 1   # 매수 비용 × 10일 수익 × 매도 비용
    ok = check("누적수익률", m["누적수익률"], expected)
    ok &= check("거래 1건 수익률", res.trades["수익률"].iloc[0], expected)
    log(f"  총 거래 {m['총 거래 횟수']}회(매수1+매도1), 왕복 {m['왕복 거래 수']}건, 승률 {format_metric('승률', m['승률'])}")
    log(f"  보유 비율 {format_metric('보유 비율', m['보유 비율'])} (30일 중 10일)")
    ok &= m["총 거래 횟수"] == 2 and m["왕복 거래 수"] == 1 and m["승률"] == 1.0
    ok &= close(m["보유 비율"], 10 / 30)
    return ok


# 4) 매일 -1%
def test_bh_down():
    prices = steady_prices(-0.01, N)
    m = compute_metrics(run_buy_and_hold(prices, cost_rate=0))
    expected = 0.99 ** (N - 1) - 1
    ok = check("누적수익률", m["누적수익률"], expected)
    ok &= check("MDD", m["MDD"], expected)     # 계속 내리기만 했으니 MDD = 전체 손실
    log(f"  승률 {format_metric('승률', m['승률'])}")
    return ok and m["승률"] == 0.0


# 5) MDD 손 계산 예제 : 100 → 120 → 90 → 110  (120에서 90 = -25%)
def test_mdd():
    prices = pd.Series([100, 120, 90, 110], index=pd.bdate_range("2024-01-01", periods=4), dtype=float)
    return check("MDD", max_drawdown(prices.pct_change().fillna(0)), -0.25)


# 6) 샤프 · 변동성
def test_sharpe():
    rng = np.random.default_rng(7)
    daily = rng.normal(0.0005, 0.015, 500)
    prices = pd.Series(100 * np.cumprod(1 + np.r_[0, daily]), index=pd.bdate_range("2022-01-03", periods=501))
    m = compute_metrics(run_buy_and_hold(prices, cost_rate=0))
    ok = check("연환산 변동성", m["연환산 변동성"], daily.std(ddof=1) * np.sqrt(252))
    ok &= check("샤프지수", m["샤프지수"], daily.mean() / daily.std(ddof=1) * np.sqrt(252), "{:.6f}")
    return ok


# 7) 한국·미국 날짜 정렬
def test_alignment():
    days = pd.bdate_range("2024-09-09", periods=10)
    us = pd.Series(np.arange(100, 110, dtype=float), index=days).drop(days[[3]])        # 미국 휴장 1일
    kr = pd.Series(np.arange(200, 210, dtype=float), index=days).drop(days[[0, 5, 6]])  # 한국: 첫날 데이터 없음 + 추석 2일
    table = align_prices({"US": us, "KR": kr})
    log(f"  미국 {len(us)}일, 한국 {len(kr)}일 → 정렬 후 {len(table)}일, 빈 칸 {int(table.isna().sum().sum())}개")
    ok = table.isna().sum().sum() == 0
    ok &= table.index[0] == days[1]                       # 둘 다 데이터가 있는 첫날부터 시작
    ok &= table.loc[days[3], "US"] == us.loc[days[2]]     # 미국 휴장일 = 직전 종가
    ok &= table.loc[days[5], "KR"] == kr.loc[days[4]]     # 한국 추석 = 직전 종가
    log(f"  미국 휴장일 → 직전 종가로 채움, 수익률 0: {'✅' if ok else '❌'}")
    curves = align_curves({"US": us, "KR": kr})
    ok &= bool((curves.iloc[0] == 1.0).all())
    log(f"  비교 곡선 출발선 1.0 통일: {'✅' if (curves.iloc[0] == 1.0).all() else '❌'}")
    fx = pd.Series(1300.0, index=days).drop(days[[2]])    # 환율도 하루 빠짐
    krw = convert_currency(us, fx)
    ok &= len(krw) == len(us) and close(krw.iloc[0], us.iloc[0] * 1300)
    log(f"  달러→원화 환산: {us.iloc[0]:.0f}달러 × 1,300원 = {krw.iloc[0]:,.0f}원, 주가 거래일 {len(krw)}일 유지")
    return ok


# 8) 전략 → 백테스트 연결
def test_with_strategy():
    rng = np.random.default_rng(3)
    prices = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, 800))),
                       index=pd.bdate_range("2020-01-01", periods=800))
    pos = run_strategy("momentum", prices, lookback=60)
    res = run_backtest(prices, pos, cost_rate=0, name="모멘텀")
    # 비용 0 이면: 전략 수익률[t] == 포지션[t] × 주가 수익률[t]  (엔진이 shift 를 또 하지 않음)
    manual = pos * prices.pct_change().fillna(0)
    ok = np.allclose(res.returns.values, manual.values)
    log(f"  엔진 결과 = 포지션 × 당일 주가수익률 (추가 shift 없음): {'✅' if ok else '❌'}")
    table = compare_metrics([res, run_buy_and_hold(prices, cost_rate=0)])
    log("  지표 비교표 (가짜 주가):")
    for name, row in table.iterrows():
        log(f"    {name:10s} " + " | ".join(f"{col}: {format_metric(name, row[col])}" for col in table.columns))
    return ok


run_test("1. 매일 +1% 상승 → Buy & Hold", test_bh_up)
run_test("2. 거래비용 (미국 0.1% / 한국 0.25% / 직접 지정)", test_bh_cost)
run_test("3. 중간에 사고파는 전략", test_round_trip)
run_test("4. 매일 -1% 하락", test_bh_down)
run_test("5. MDD 손 계산 예제", test_mdd)
run_test("6. 변동성 · 샤프지수", test_sharpe)
run_test("7. 한국·미국 휴장일 날짜 정렬", test_alignment)
run_test("8. 전략 → 백테스트 연결", test_with_strategy)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
