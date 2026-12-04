"""
tests/test_portfolio.py : 포트폴리오 위험 분석 검증 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------
  1. 입력 정리: 같은 종목 비중 합치기 · 0 비중/못 찾은 종목 빼기 · 합 100% 맞추기
  2. 포트폴리오 수익률 = Σ 비중 × 종목 수익률 (손 계산과 비교)
  3. ★ VaR · ES 95% 가 리스크 탭과 '같은 함수'(var_cvar)로 계산되는지 + 99% 는 더 큰지
  4. 정규분포 VaR 95% = 리스크 탭 정규분포 VaR (z 값 반올림 차이만)
  5. 위험 기여도 합 = 100%, 한 종목만 있으면 그 종목이 100%
  6. 전체 실행: 미국 종목 원화 환산 · 코인 주말 처리(평일만) · 못 불러온 종목 빼고 다시 100%
결과는 logs/test_portfolio_result.txt 에 저장됩니다.
"""

import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from data.loader import LoadResult  # noqa: E402
from services import portfolio as pf  # noqa: E402
from services.risk import var_cvar  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_portfolio_result.txt"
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


def fake_search(q):
    table = {"삼성전자": ("005930.KS", "삼성전자", "한국"), "AAPL": ("AAPL", "AAPL", "미국"),
             "비트코인": ("KRW-BTC", "비트코인", "코인"), "005930": ("005930.KS", "삼성전자", "한국")}
    if q in table:
        t, n, m = table[q]
        return [{"ticker": t, "name": n, "market": m}]
    return []


def make_returns(n=500, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2023-01-02", periods=n)
    r = pd.DataFrame({"A": rng.normal(0.0004, 0.015, n), "B": rng.normal(0.0002, 0.025, n),
                      "C": rng.normal(0.0001, 0.010, n)}, index=idx)
    r.iloc[0] = 0.0
    return r


def test_resolve():
    hs = [pf.Holding("삼성전자", 30), pf.Holding("005930", 10), pf.Holding("AAPL", 0), pf.Holding("없는종목", 20),
          pf.Holding("비트코인", 60), pf.Holding("", 50)]
    items, warns = pf.resolve_holdings(hs, fake_search)
    tickers = {i["ticker"]: i["weight"] for i in items}
    ok = tickers == {"005930.KS": 40, "KRW-BTC": 60} and len(warns) == 2
    norm, note = pf.normalize_weights(items)
    ok &= abs(sum(i["w"] for i in norm) - 1) < 1e-12 and note is None
    norm2, note2 = pf.normalize_weights([{"weight": 30}, {"weight": 20}])
    ok &= abs(norm2[0]["w"] - 0.6) < 1e-12 and "50%" in note2
    log(f"  정리 결과 {tickers}, 안내 {warns}")
    return ok


def test_port_returns():
    r = make_returns()
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    port = pf.portfolio_returns(r, w)
    hand = 0.5 * r["A"].iloc[100] + 0.3 * r["B"].iloc[100] + 0.2 * r["C"].iloc[100]
    ok = abs(port.iloc[100] - hand) < 1e-15 and port.iloc[0] == 0
    log(f"  100번째 날 {port.iloc[100]:.6f} = 손 계산 {hand:.6f}")
    return ok


def test_var_es_same_function():
    r = make_returns()
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    calc = pf.analyze_returns(r, w, 10_000_000)
    direct = var_cvar(calc["returns"], 0.95)
    s = calc["summary"]
    ok = s["VaR95"] == direct["VaR"] and s["ES95"] == direct["CVaR"]
    ok &= s["VaR99"] > s["VaR95"] and s["ES99"] >= s["VaR99"] and s["ES95"] >= s["VaR95"]
    ok &= abs(calc["value"].iloc[-1] - 10_000_000 * (1 + calc["returns"]).prod()) < 1e-6
    log(f"  VaR95 {s['VaR95']:.4%} (= var_cvar {direct['VaR']:.4%}), ES95 {s['ES95']:.4%}, VaR99 {s['VaR99']:.4%}")
    return ok


def test_parametric():
    r = make_returns()["A"]
    mine = pf.parametric_var(r, 0.95)
    risk_tab = var_cvar(r, 0.95)["정규분포 VaR"]
    ok = abs(mine - risk_tab) < 1e-5 and pf.parametric_var(r, 0.99) > mine
    log(f"  정규분포 VaR95 포트폴리오 {mine:.6f} vs 리스크 탭 {risk_tab:.6f}")
    return ok


def test_contribution():
    r = make_returns()
    w = pd.Series({"A": 0.5, "B": 0.3, "C": 0.2})
    c = pf.risk_contribution(r, w)
    ok = abs(c.sum() - 1) < 1e-9 and c["B"] > w["B"]            # 가장 출렁이는 B 는 비중보다 기여도가 큼
    single = pf.risk_contribution(r[["A"]], pd.Series({"A": 1.0}))
    ok &= abs(single["A"] - 1) < 1e-12
    log(f"  기여도 {c.round(3).to_dict()} (합 {c.sum():.6f})")
    return ok


def test_run_all():
    days = pd.date_range("2023-01-01", "2024-12-31", freq="D")             # 주말 포함 (코인)
    bdays = days[days.dayofweek < 5]
    rng = np.random.default_rng(5)
    prices = {
        "005930.KS": pd.Series(70000 * np.exp(np.cumsum(rng.normal(0, 0.015, len(bdays)))), index=bdays),
        "AAPL": pd.Series(150 * np.exp(np.cumsum(rng.normal(0, 0.015, len(bdays)))), index=bdays),
        "BTC-KRW": pd.Series(5e7 * np.exp(np.cumsum(rng.normal(0, 0.03, len(days)))), index=days),
    }
    fx = pd.Series(1300.0, index=days)

    def fake_get_price(t, s, e):
        if t in prices:
            return LoadResult(data=prices[t], source="fake")
        return LoadResult(error="없음")

    orig_price, orig_fx = pf.get_price, pf.get_usdkrw
    pf.get_price = fake_get_price
    pf.get_usdkrw = lambda s, e: LoadResult(data=fx, source="fake")
    try:
        out = pf.run_portfolio([pf.Holding("삼성전자", 40), pf.Holding("AAPL", 30), pf.Holding("비트코인", 30)],
                               date(2023, 1, 1), date(2024, 12, 31), 10_000_000, fake_search)
        ok = (out.asset_returns.index.dayofweek < 5).all()                   # 평일만
        ok &= abs(out.assets["비중"].sum() - 1) < 1e-12 and abs(out.assets["위험 기여도"].sum() - 1) < 1e-9
        # AAPL 원화 환산: 환율이 고정(1300)이면 수익률은 달러 기준과 같아야 함
        aapl = prices["AAPL"].pct_change().reindex(out.asset_returns.index).iloc[1:]
        ok &= np.allclose(out.asset_returns["AAPL"].iloc[1:], aapl.fillna(0), atol=1e-12)
        log(f"  {out.period}, {out.n_days}일, VaR95 {out.summary['VaR95']:.2%}, ES95 {out.summary['ES95']:.2%}, 경고 {out.warnings}")
        # 못 불러온 종목 → 빼고 다시 100%
        prices.pop("AAPL")
        out2 = pf.run_portfolio([pf.Holding("삼성전자", 40), pf.Holding("AAPL", 30), pf.Holding("비트코인", 30)],
                                date(2023, 1, 1), date(2024, 12, 31), 10_000_000, fake_search)
        ok &= abs(out2.assets["비중"].sum() - 1) < 1e-12 and len(out2.assets) == 2
        ok &= abs(out2.assets.loc["삼성전자", "비중"] - 40 / 70) < 1e-12
        log(f"  AAPL 못 불러옴 → 남은 비중 {out2.assets['비중'].round(4).to_dict()}")
        # 아무것도 못 찾으면 친절한 오류
        try:
            pf.run_portfolio([pf.Holding("없는종목", 10)], date(2023, 1, 1), date(2024, 12, 31), 1e7, fake_search)
            ok = False
        except pf.RunnerError as error:
            log(f"  빈 포트폴리오 안내: {error}")
    finally:
        pf.get_price, pf.get_usdkrw = orig_price, orig_fx
    return ok


run_test("1. 입력 정리 · 비중 100% 맞추기", test_resolve)
run_test("2. 포트폴리오 수익률 = Σ 비중 × 수익률", test_port_returns)
run_test("3. VaR · ES 95% = 리스크 탭과 같은 함수", test_var_es_same_function)
run_test("4. 정규분포 VaR 95% = 리스크 탭", test_parametric)
run_test("5. 위험 기여도 합 100%", test_contribution)
run_test("6. 전체 실행 (원화 환산 · 코인 주말 · 못 불러온 종목)", test_run_all)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
