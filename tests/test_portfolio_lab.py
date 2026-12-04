"""
tests/test_portfolio_lab.py : 포트폴리오 고급 분석 검증 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------
  1. 최소분산: 서로 관계없는 두 종목이면 손 계산 공식 w1 = σ2² / (σ1² + σ2²) 과 같은지
  2. 최소분산 · 최대샤프가 무작위 포트폴리오들보다 실제로 낫거나 같은지, 비중 ≥ 0 · 합 100%
  3. 위험균형: 모든 종목 위험 기여도가 같아지는지
  4. 비교표의 '현재 비중' 줄 = 대시보드 계산(analyze_returns)과 같은지
  5. 스트레스: 최악의 1일 = 포트폴리오 하루 수익률 최솟값, 코로나 구간 손익 = 손 계산
  6. Kupiec 검정 p값 (손 계산 값과 비교), VaR 백테스트에 미래 엿보기가 없는지
  7. 구성 ↔ 주소창 글자 왕복
결과는 logs/test_portfolio_lab_result.txt 에 저장됩니다.
"""

import math
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services import portfolio as pf  # noqa: E402
from services import portfolio_lab as lab  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_portfolio_lab_result.txt"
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


def make_returns(n=900, seed=1, cols=("A", "B", "C"), vols=(0.012, 0.02, 0.03), start="2019-06-03"):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n)
    r = pd.DataFrame({c: rng.normal(0.0004, v, n) for c, v in zip(cols, vols)}, index=idx)
    r.iloc[0] = 0.0
    return r


def test_minvar_formula():
    rng = np.random.default_rng(3)
    n = 4000
    idx = pd.bdate_range("2015-01-01", periods=n)
    a, b = rng.normal(0, 0.01, n), rng.normal(0, 0.02, n)
    r = pd.DataFrame({"A": a, "B": b}, index=idx)
    r.iloc[0] = 0
    out = lab.efficient_frontier(r, pd.Series({"A": 0.5, "B": 0.5}))
    cov = r.iloc[1:].cov().to_numpy()
    # 상관이 0 이 아닐 수 있으니 일반 공식: w1 = (σ2² − σ12) / (σ1² + σ2² − 2σ12)
    w1 = (cov[1, 1] - cov[0, 1]) / (cov[0, 0] + cov[1, 1] - 2 * cov[0, 1])
    got = out["special"]["최소 분산"]["weights"]["A"]
    log(f"  최소분산 A 비중: 계산 {got:.4f} vs 공식 {w1:.4f}")
    return abs(got - w1) < 0.005


def test_frontier_quality():
    r = make_returns()
    out = lab.efficient_frontier(r, pd.Series({"A": 0.4, "B": 0.4, "C": 0.2}))
    sp, cloud = out["special"], out["cloud"]
    ok = sp["최소 분산"]["vol"] <= cloud["vol"].min() + 1e-12
    ok &= sp["최대 샤프"]["sharpe"] >= cloud["sharpe"].max() - 1e-12
    for name, item in sp.items():
        w = item["weights"]
        ok &= (w >= -1e-12).all() and abs(w.sum() - 1) < 1e-9
    log(f"  최소분산 변동성 {sp['최소 분산']['vol']:.4f} ≤ 무작위 최소 {cloud['vol'].min():.4f}, "
        f"최대샤프 {sp['최대 샤프']['sharpe']:.3f} ≥ 무작위 최대 {cloud['sharpe'].max():.3f}")
    return ok


def test_risk_parity():
    r = make_returns()
    w = lab.risk_parity_weights(r)
    rc = pf.risk_contribution(r, w)
    ok = (rc - 1 / 3).abs().max() < 1e-4 and abs(w.sum() - 1) < 1e-12
    log(f"  비중 {w.round(4).to_dict()} → 위험 기여도 {rc.round(4).to_dict()}")
    return ok


def test_compare_matches_dashboard():
    r = make_returns()
    cur = pd.Series({"A": 0.4, "B": 0.4, "C": 0.2})
    out = lab.efficient_frontier(r, cur)
    table = lab.compare_portfolios(r, out["special"], 1e7)
    dash = pf.analyze_returns(r, cur, 1e7)["summary"]
    ok = abs(table.loc["현재 비중", "VaR 95%"] - dash["VaR95"]) < 1e-15 and abs(table.loc["현재 비중", "CAGR"] - dash["CAGR"]) < 1e-15
    log(f"  현재 비중 VaR95 비교표 {table.loc['현재 비중', 'VaR 95%']:.4%} = 대시보드 {dash['VaR95']:.4%}")
    return ok


def test_stress():
    r = make_returns(n=900, start="2019-06-03")                  # 2019-06 ~ 2022-12 → 코로나 · 2022 구간 포함
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    st_df = lab.stress_tests(r, w).set_index("시나리오")
    port = r.mul(w, axis=1).sum(axis=1)
    port.iloc[0] = 0
    ok = abs(st_df.loc["최악의 1일", "포트폴리오"] - port.min()) < 1e-12
    covid = port[(port.index >= "2020-02-19") & (port.index <= "2020-03-23")]
    ok &= abs(st_df.loc["2020 코로나 폭락", "포트폴리오"] - ((1 + covid).prod() - 1)) < 1e-12
    ok &= "2008 글로벌 금융위기" not in st_df.index                  # 데이터 기간 밖은 빼야 함
    ok &= st_df.loc["최악의 1달 (21거래일)", "일수"] == 21
    log(f"  시나리오 {list(st_df.index)}")
    return ok


def test_var_backtest():
    p = lab.kupiec_pvalue(250, 20, 0.05)
    ok = 0.04 < p < 0.05                                        # 손 계산: LR ≈ 4.04 → p ≈ 0.0445
    ok &= lab.kupiec_pvalue(1000, 50, 0.05) > 0.99
    r = make_returns(n=1500)["A"]
    bt = lab.var_backtest(r, 250, 0.95)
    day = bt["series"].index[10]
    pos = r.index.get_loc(day)
    manual = -r.iloc[1:].iloc[pos - 1 - 250:pos - 1].quantile(0.05)    # 그날 전까지 250일 (첫날 0 제외)
    ok &= abs(bt["series"].loc[day, "VaR"] - manual) < 1e-12
    ok &= 0.03 < bt["rate"] < 0.07
    log(f"  Kupiec(250, 20) p={p:.4f} · 정규분포 데이터 초과 비율 {bt['rate']:.2%} · {bt['verdict']}")
    return ok


def test_url():
    df = pd.DataFrame({"종목": ["삼성전자", "AAPL", "비트코인", None], "비중(%)": [30, 25.5, 15, 10]})
    text = lab.holdings_to_text(df)
    back = lab.holdings_from_text(text)
    ok = back["종목"].tolist() == ["삼성전자", "AAPL", "비트코인"] and back["비중(%)"].tolist() == [30, 25.5, 15]
    ok &= lab.holdings_from_text("") is None and lab.holdings_from_text("garbage") is None
    log(f"  주소 글자: {text}")
    return ok


run_test("1. 최소분산 = 손 계산 공식", test_minvar_formula)
run_test("2. 최소분산 · 최대샤프 품질", test_frontier_quality)
run_test("3. 위험균형 = 기여도 똑같이", test_risk_parity)
run_test("4. 비교표 = 대시보드 계산", test_compare_matches_dashboard)
run_test("5. 스트레스 테스트", test_stress)
run_test("6. Kupiec · VaR 백테스트 (미래 엿보기 없음)", test_var_backtest)
run_test("7. 구성 ↔ 주소창", test_url)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
