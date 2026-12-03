"""
tests/test_risk.py : 리스크 탭 계산 검증 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------
  1. VaR · CVaR : 손으로 계산한 정답과 비교 (CVaR ≥ VaR 인지도)
  2. 롤링 지표 : 마지막 구간을 numpy 로 직접 계산한 값과 비교
  3. 변동성 타겟팅 : 미래 엿보기 없음 / 공식대로 비중 계산 / 출렁이는 구간에서 비중이 줄어드는지 / 목표 변동성 근접
  4. 몬테카를로 : 같은 씨앗 = 같은 결과, 매일 +0.1% 고정 수익률이면 모든 시뮬레이션이 정답과 같아야 함, 시나리오 순서
  5. 리스크 분석 전체 흐름 (전략 + 변동성 타겟팅 + Buy & Hold)
  6. 한·미 상관관계 : '미국 주식을 원화로 바꾼 것과 똑같은 한국 종목'은 원화 기준 상관 = 1.0
결과는 logs/test_risk_result.txt 에 저장됩니다.
"""

import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import services.risk as risk  # noqa: E402
import services.runner as runner  # noqa: E402
from data.loader import LoadResult  # noqa: E402
from services.runner import BacktestSettings, RunnerError  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_risk_result.txt"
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


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol * max(1.0, abs(b))


IDX = pd.bdate_range("2016-01-01", "2024-12-31")
rng0 = np.random.default_rng(5)
FAKE = {
    "AAPL": pd.Series(100 * np.exp(np.cumsum(rng0.normal(0.0004, 0.02, len(IDX)))), index=IDX),
    "MSFT": pd.Series(200 * np.exp(np.cumsum(rng0.normal(0.0004, 0.018, len(IDX)))), index=IDX),
    "^GSPC": pd.Series(3000 * np.exp(np.cumsum(rng0.normal(0.0003, 0.012, len(IDX)))), index=IDX),
    "USDKRW=X": pd.Series(1200 * np.exp(np.cumsum(rng0.normal(0, 0.004, len(IDX)))), index=IDX),
}
# '미국 AAPL 을 원화로 바꾼 것'과 똑같이 움직이는 가짜 한국 종목
_kr = FAKE["AAPL"] * FAKE["USDKRW=X"]
FAKE["999999.KS"] = _kr                                  # 휴장일 없음 → 원화 기준 상관이 정확히 1.0 이어야 함
FAKE["999998.KS"] = _kr.drop(_kr.index[::41])            # 한국만 쉬는 날이 있음 → 그날은 가격이 멈춰 상관이 1보다 살짝 낮음


def fake_get_price(ticker, start, end):
    s = FAKE[ticker]
    return LoadResult(data=s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))], source="yfinance")


def fake_search(query, limit=10):
    if query == "가짜원화애플":
        return LoadResult(data=[{"name": "가짜원화애플", "code": "999999", "market": "KOSPI", "ticker": "999999.KS"}])
    if query == "휴장있는원화애플":
        return LoadResult(data=[{"name": "휴장있는원화애플", "code": "999998", "market": "KOSPI", "ticker": "999998.KS"}])
    return LoadResult(error=f"🔍 '{query}' 와(과) 일치하는 한국 종목을 찾지 못했습니다.")


runner.get_price = fake_get_price
runner.get_benchmark = lambda name, start, end: fake_get_price(runner.config.BENCHMARKS[name], start, end)
runner.get_usdkrw = lambda start, end: fake_get_price("USDKRW=X", start, end)
risk.get_price = fake_get_price
risk.get_usdkrw = lambda start, end: fake_get_price("USDKRW=X", start, end)
risk.search_korea_stock = fake_search


def settings(**changes):
    base = dict(market="US", ticker="AAPL", name="AAPL", start=date(2018, 1, 1), end=date(2024, 12, 31),
                benchmarks=("S&P500",), strategy="ma_cross", params=(("short_window", 20), ("long_window", 60)),
                cost_rate=0.001, currency="USD", convert_fx=False)
    base.update(changes)
    return BacktestSettings(**base)


# ---------------------------------------------------------------------------
def test_var_cvar():
    # 수익률 100개: -10%, -9%, ..., +89%  ÷ 100 → 아래쪽 5% 지점과 꼬리 평균을 손으로 계산 가능
    values = np.arange(-10, 90) / 1000
    returns = pd.Series(np.r_[0.0, values], index=pd.bdate_range("2024-01-01", periods=101))
    got = risk.var_cvar(returns)
    q = np.quantile(values, 0.05)                    # numpy 로 직접
    expected_var = -q
    expected_cvar = -values[values <= q].mean()
    expected_normal = -(values.mean() - 1.6449 * values.std(ddof=1))
    ok = close(got["VaR"], expected_var) and close(got["CVaR"], expected_cvar) and close(got["정규분포 VaR"], expected_normal)
    log(f"  VaR {got['VaR']:.4%} (정답 {expected_var:.4%}), CVaR {got['CVaR']:.4%} (정답 {expected_cvar:.4%}), "
        f"정규분포 VaR {got['정규분포 VaR']:.4%} (정답 {expected_normal:.4%}) {'✅' if ok else '❌'}")
    r = FAKE["AAPL"].pct_change().fillna(0)
    real = risk.var_cvar(r)
    ok &= real["CVaR"] >= real["VaR"] > 0
    log(f"  가짜 주가: VaR {real['VaR']:.2%} ≤ CVaR {real['CVaR']:.2%} {'✅' if real['CVaR'] >= real['VaR'] else '❌'}")
    return ok


def test_rolling():
    r = FAKE["AAPL"].pct_change().fillna(0)
    table = risk.rolling_stats(r, 126)
    last = r.iloc[-126:]
    vol = last.std(ddof=1) * np.sqrt(252)
    sharpe = last.mean() / last.std(ddof=1) * np.sqrt(252)
    ok = close(table["변동성"].iloc[-1], vol) and close(table["샤프지수"].iloc[-1], sharpe)
    log(f"  마지막 126일: 변동성 {table['변동성'].iloc[-1]:.4f} (정답 {vol:.4f}), 샤프 {table['샤프지수'].iloc[-1]:.4f} (정답 {sharpe:.4f}) "
        f"{'✅' if ok else '❌'}")
    return ok


def test_vol_target():
    # 앞 절반은 잔잔(연 ~8%), 뒤 절반은 출렁(연 ~48%) → 뒤에서 비중이 줄어야 함
    rng = np.random.default_rng(3)
    idx = pd.bdate_range("2020-01-01", periods=600)
    rets = np.r_[rng.normal(0, 0.005, 300), rng.normal(0, 0.03, 300)]
    prices = pd.Series(100 * np.cumprod(1 + rets), index=idx)
    w = risk.vol_target_weights(prices, target=0.10, lookback=20, max_weight=2.0)
    calm, wild = w.iloc[100:300].mean(), w.iloc[400:600].mean()
    log(f"  잔잔한 구간 평균 비중 {calm:.0%} → 출렁이는 구간 {wild:.0%} {'✅' if calm > wild else '❌'}")
    ok = calm > wild
    # 공식 확인: 오늘 비중 = 반올림(목표 ÷ 어제까지 20일 변동성), 최대 비중 제한
    t = 450
    realized = prices.pct_change().iloc[t - 20:t].std(ddof=1) * np.sqrt(252)
    expected = min(round(0.10 / realized / 0.1) * 0.1, 2.0)
    ok &= close(w.iloc[t], expected, 1e-9)
    log(f"  {idx[t].date()} 비중 {w.iloc[t]:.1f} = 어제까지 변동성으로 계산한 값 {expected:.1f} {'✅' if close(w.iloc[t], expected) else '❌'}")
    # 미래 엿보기: t 일 이후 가격을 조작해도 t 일까지의 비중은 그대로
    changed = prices.copy()
    changed.iloc[t:] *= np.exp(np.cumsum(rng.normal(0, 0.1, len(prices) - t)))
    w2 = risk.vol_target_weights(changed, 0.10, 20, 2.0)
    same = w.iloc[:t + 1].equals(w2.iloc[:t + 1])
    log(f"  {idx[t].date()} 이후 가격 조작 → 그날까지 비중 불변 {'✅' if same else '❌'}")
    # 목표 변동성 근접: 항상 보유(포지션 1) + 비중 적용 시 실현 변동성이 목표 근처인지
    targeted = (w * prices.pct_change().fillna(0)).iloc[40:]
    realized_all = targeted.std(ddof=1) * np.sqrt(252)
    near = 0.07 <= realized_all <= 0.13
    log(f"  비중 적용 후 실현 변동성 {realized_all:.1%} (목표 10% 근처) {'✅' if near else '❌'}")
    return ok and same and near


def test_monte_carlo():
    r = FAKE["AAPL"].pct_change().fillna(0)
    a = risk.monte_carlo(r, n_sims=1000, seed=42)
    b = risk.monte_carlo(r, n_sims=1000, seed=42)
    c = risk.monte_carlo(r, n_sims=1000, seed=7)
    same = np.array_equal(a["final"], b["final"]) and not np.array_equal(a["final"], c["final"])
    log(f"  같은 씨앗 → 같은 결과, 다른 씨앗 → 다른 결과 {'✅' if same else '❌'}")
    sc = a["scenarios"]
    ordered = sc["가장 나쁜 경우"] <= sc["최악 (하위 5%)"] <= sc["중간 (50%)"] <= sc["최선 (상위 5%)"] <= sc["가장 좋은 경우"]
    log(f"  시나리오: 최악 {sc['최악 (하위 5%)']:+.1%} / 중간 {sc['중간 (50%)']:+.1%} / 최선 {sc['최선 (상위 5%)']:+.1%}, "
        f"손실 확률 {a['prob_loss']:.0%} → 순서 {'✅' if ordered else '❌'}, 시뮬레이션 {len(a['final'])}개")
    flat = pd.Series(np.r_[0.0, np.full(300, 0.001)], index=pd.bdate_range("2023-01-02", periods=301))
    f = risk.monte_carlo(flat, n_sims=1000, seed=1)
    exact = np.allclose(f["final"], 1.001 ** 252 - 1)
    log(f"  매일 +0.1% 고정 → 1000개 모두 {1.001 ** 252 - 1:.4%} {'✅' if exact else '❌'}, 손실 확률 {f['prob_loss']:.0%}")
    blk = risk.monte_carlo(r, n_sims=200, block=20, seed=3)
    block_ok = blk["bands"].shape == (252, 5) and len(blk["final"]) == 200
    log(f"  20일 묶음 리샘플링 실행 {'✅' if block_ok else '❌'}")
    return same and ordered and exact and block_ok and len(a["final"]) == 1000


def test_run_risk():
    out = risk.run_risk(settings(), risk.VolTargetConfig(enabled=True, target=0.10), window=126)
    names = list(out.table.columns)
    log(f"  비교 대상: {names}")
    log(f"  VaR: " + ", ".join(f"{n.split(' (')[0]} {out.table.loc['VaR 95% (하루)', n]:.2%}" for n in names))
    log(f"  몬테카를로 대상: {out.mc_target}, 롤링 지표 {len(out.rolling)}개")
    ok = len(names) == 3 and "변동성 타겟" in out.mc_target and out.weights is not None
    ok &= out.table.loc["VaR 95% (하루)", names[1]] < out.table.loc["VaR 95% (하루)", names[0]]
    off = risk.run_risk(settings(), risk.VolTargetConfig(enabled=False))
    ok &= len(off.table.columns) == 2 and off.weights is None
    log(f"  변동성 타겟팅 끄면 비교 대상 {len(off.table.columns)}개 {'✅' if len(off.table.columns) == 2 else '❌'}")
    return ok


def test_correlation():
    out = risk.run_portfolio_correlation(["AAPL", "MSFT"], ["가짜원화애플"], date(2018, 1, 1), date(2024, 12, 31), "주간")
    krw = out.corr.loc["AAPL (미국)", "가짜원화애플 (한국)"]
    local = out.corr_local.loc["AAPL (미국)", "가짜원화애플 (한국)"]
    log(f"  원화로 바꾼 AAPL = 가짜 한국 종목 → 원화 기준 상관 {krw:.4f} (1.0 이어야 함), 각자 통화 기준 {local:.4f}")
    ok = abs(krw - 1) < 1e-9 and local < 0.999
    holiday = risk.run_portfolio_correlation(["AAPL"], ["휴장있는원화애플"], date(2018, 1, 1), date(2024, 12, 31), "주간")
    h = holiday.corr.iloc[0, 1]
    log(f"  한국만 쉬는 날이 있는 경우 → 원화 기준 상관 {h:.4f} (휴장일엔 한국 가격이 멈춰 1보다 살짝 낮은 게 정상, 0.98 이상) "
        f"{'✅' if 0.98 <= h < 1 else '❌'}")
    ok &= 0.98 <= h < 1
    daily = risk.run_portfolio_correlation(["AAPL", "MSFT"], ["가짜원화애플"], date(2018, 1, 1), date(2024, 12, 31), "일간")
    log(f"  일간 {daily.n_obs}개 / 주간 {out.n_obs}개 수익률, 분산 효과 {out.stats['분산 효과 (변동성 감소)']:.0%}")
    ok &= daily.n_obs > out.n_obs
    period_ok = out.period[1] <= pd.Timestamp("2024-12-31")
    log(f"  표시 기간 끝 {out.period[1].date()} ≤ 요청한 종료일 2024-12-31 (주간 묶음의 미래 금요일 날짜가 아님) {'✅' if period_ok else '❌'}")
    ok &= period_ok
    try:
        risk.run_portfolio_correlation(["AAPL"], ["없는회사"], date(2018, 1, 1), date(2024, 12, 31))
        log("  종목 1개뿐인데 오류가 안 남 ❌")
        ok = False
    except RunnerError as e:
        log(f"  불러온 종목 1개 → {e}")
    return ok


run_test("1. VaR · CVaR 정답 비교", test_var_cvar)
run_test("2. 롤링 샤프 · 변동성", test_rolling)
run_test("3. 변동성 타겟팅", test_vol_target)
run_test("4. 몬테카를로 시뮬레이션", test_monte_carlo)
run_test("5. 리스크 분석 전체 흐름", test_run_risk)
run_test("6. 한·미 상관관계 (원화 환산)", test_correlation)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
