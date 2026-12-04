"""
tests/test_options.py : 옵션 계산 검증 (인터넷 불필요)
------------------------------------------------------------------------
  1. 블랙-숄즈 가격 · 그릭스 = 교과서 값 (S=K=100, T=1, r=5%, σ=20%) + 풋콜 패리티
  2. 내재변동성: 가격 → IV → 가격 왕복, 불가능한 가격은 NaN
  3. 체인 정리: 공식으로 만든 가짜 체인에서 IV 를 다시 찾아내는지
  4. 예상 변동폭 · 풋콜 비율 · 맥스페인 (손 계산)
  5. 전략 손익: 스프레드 최대 이익/손실, 아이언 콘도르 = 받은 돈, 손익분기점
  6. 이익 확률: 콜 매수 = N(d2) at (행사가 + 프리미엄)
  7. 보호 풋 · 만기 고르기
결과는 logs/test_options_result.txt 에 저장됩니다.
"""

import math
import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from services import options as op  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_options_result.txt"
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


def close(a, b, tol):
    return abs(a - b) < tol


def fake_chain(S=100.0, T=30 / 365, r=op.RISK_FREE, strikes=range(80, 121, 5), smile=True):
    rows = {"call": [], "put": []}
    for k in strikes:
        iv = 0.25 + (0.10 * (S / k - 1) ** 2 * 10 if smile else 0) + (0.03 if k < S else 0)
        for kind in ("call", "put"):
            p = op.bs_price(S, k, T, r, iv, kind)
            rows[kind].append({"strike": float(k), "bid": round(p * 0.98, 4), "ask": round(p * 1.02, 4), "lastPrice": p,
                               "volume": 100 + k, "openInterest": 1000 if kind == "call" else 1500, "impliedVolatility": iv,
                               "_true_iv": iv})
    return pd.DataFrame(rows["call"]), pd.DataFrame(rows["put"])


def test_bs():
    c = op.bs_price(100, 100, 1, 0.05, 0.2, "call")
    p = op.bs_price(100, 100, 1, 0.05, 0.2, "put")
    g = op.bs_greeks(100, 100, 1, 0.05, 0.2, "call")
    ok = close(c, 10.4506, 1e-3) and close(p, 5.5735, 1e-3)
    ok &= close(c - p, 100 - 100 * math.exp(-0.05), 1e-9)                 # 풋콜 패리티
    ok &= close(g["delta"], 0.6368, 1e-3) and close(g["gamma"], 0.018762, 1e-5)
    ok &= close(g["vega"], 0.37524, 1e-4) and close(g["theta"] * 365, -6.414, 1e-2)
    # 그릭스 = 수치 미분
    h = 0.01
    num_delta = (op.bs_price(100 + h, 100, 1, 0.05, 0.2, "put") - op.bs_price(100 - h, 100, 1, 0.05, 0.2, "put")) / (2 * h)
    ok &= close(op.bs_greeks(100, 100, 1, 0.05, 0.2, "put")["delta"], num_delta, 1e-5)
    log(f"  콜 {c:.4f} · 풋 {p:.4f} · 델타 {g['delta']:.4f} · 감마 {g['gamma']:.5f} · 베가 {g['vega']:.4f} · 세타/년 {g['theta'] * 365:.3f}")
    return ok


def test_iv():
    ok = True
    for kind in ("call", "put"):
        for sigma in (0.12, 0.35, 0.9):
            price = op.bs_price(250, 230, 45 / 365, 0.04, sigma, kind)
            ok &= close(op.implied_vol(price, 250, 230, 45 / 365, 0.04, kind), sigma, 1e-4)
    ok &= math.isnan(op.implied_vol(0.01, 100, 50, 0.5, 0.04, "call"))     # 내재가치보다 싼 가격
    ok &= math.isnan(op.implied_vol(150, 100, 100, 0.5, 0.04, "call"))     # 주가보다 비싼 콜
    log(f"  왕복 오차 1e-4 이내 · 불가능한 가격은 NaN → {ok}")
    return ok


def test_chain():
    S, T = 100.0, 30 / 365
    calls, puts = fake_chain(S, T)
    chain = op.clean_chain(calls, puts, S, T)
    true = pd.concat([calls.assign(kind="call"), puts.assign(kind="put")]).set_index(["kind", "strike"])["_true_iv"]
    err = (chain.set_index(["kind", "strike"])["iv"] - true).abs().max()
    ok = err < 2e-3 and len(chain) == 18 and chain["delta"].notna().all()
    ok &= chain.loc[(chain.kind == "call") & (chain.strike == 90), "itm"].iloc[0]
    log(f"  가짜 체인 18개에서 IV 최대 오차 {err:.5f}")
    return ok


def test_summary():
    S, T = 100.0, 30 / 365
    calls, puts = fake_chain(S, T)
    chain = op.clean_chain(calls, puts, S, T)
    em = op.expected_move(chain, S, T)
    at = chain[chain.strike == 100].set_index("kind")["mid"]
    ok = em["atm_strike"] == 100 and close(em["straddle"], at["call"] + at["put"], 1e-12)
    ok &= close(em["iv_move"], S * em["atm_iv"] * math.sqrt(T), 1e-9)
    pcr = op.put_call_ratio(chain)
    ok &= close(pcr["oi"], 1.5, 1e-12)
    # 맥스페인 손 계산: 콜 OI 90행사가 100계약, 풋 OI 110행사가 300계약
    #   만기 90 → 0 + 300×20 = 6000 / 100 → 100×10 + 300×10 = 4000 / 110 → 100×20 + 0 = 2000 → 110 이 최소
    mp_chain = pd.DataFrame({"kind": ["call", "call", "call", "put", "put", "put"], "strike": [90, 100, 110, 90, 100, 110],
                             "oi": [100, 0, 0, 0, 0, 300]})
    ok &= op.max_pain(mp_chain) == 110.0
    log(f"  예상 변동폭 ±{em['move_pct']:.2%} (IV 방식 ±{em['iv_move_pct']:.2%}) · 풋콜 OI {pcr['oi']:.2f} · 맥스페인 {op.max_pain(mp_chain)}")
    return ok


def test_strategies():
    S, T = 100.0, 30 / 365
    calls, puts = fake_chain(S, T)
    chain = op.clean_chain(calls, puts, S, T)
    ok = True
    bull = op.build_legs("강세 콜 스프레드", chain, S)
    a = op.analyze_strategy(bull, S, T, 0.25)
    debit = (bull[0].premium - bull[1].premium) * 100
    ok &= close(a["max_loss"], -debit, 1e-6) and close(a["max_profit"], (bull[1].strike - bull[0].strike) * 100 - debit, 1e-6)
    ok &= len(a["breakevens"]) == 1 and close(a["breakevens"][0], bull[0].strike + debit / 100, 0.05)
    condor = op.build_legs("아이언 콘도르", chain, S)
    c = op.analyze_strategy(condor, S, T, 0.25)
    ok &= c["net"] < 0 and close(c["max_profit"], -c["net"], 1e-6) and len(c["breakevens"]) == 2
    long_call = op.analyze_strategy(op.build_legs("콜 매수", chain, S), S, T, 0.25)
    ok &= long_call["max_profit"] == math.inf
    short = [op.Leg("call", -1, 105, 1.0, 0.25)]
    ok &= op.analyze_strategy(short, S, T, 0.25)["max_loss"] == -math.inf
    pp = op.analyze_strategy(op.build_legs("보호 풋", chain, S), S, T, 0.25)
    leg = op.build_legs("보호 풋", chain, S)[1]
    ok &= close(pp["max_loss"], ((leg.strike - S) - leg.premium) * 100, 1e-6)
    for name in op.STRATEGIES:
        op.analyze_strategy(op.build_legs(name, chain, S), S, T, 0.25)
    log(f"  강세 스프레드 최대 이익 {a['max_profit']:.1f} · 손실 {a['max_loss']:.1f} · 분기점 {a['breakevens'][0]:.2f} / "
        f"콘도르 받은 돈 {-c['net']:.1f} · 분기점 {[round(x, 2) for x in c['breakevens']]}")
    return ok


def test_pop():
    S, T, r, sigma = 100.0, 60 / 365, op.RISK_FREE, 0.3
    leg = op.Leg("call", 1, 100, op.bs_price(S, 100, T, r, sigma, "call"), sigma)
    pop = op.prob_profit([leg], S, T, sigma, r)
    be = 100 + leg.premium
    _, d2 = op._d1d2(S, be, T, r, sigma)
    ok = close(pop, op._ncdf(d2), 2e-3)
    log(f"  콜 매수 이익 확률 {pop:.4f} vs 공식 N(d2) {op._ncdf(d2):.4f}")
    return ok


def test_hedge():
    S, T = 100.0, 30 / 365
    calls, puts = fake_chain(S, T)
    chain = op.clean_chain(calls, puts, S, T)
    h = op.protective_put(chain, S, 0.95)
    ok = h["strike"] == 95 and close(h["max_loss"], (95 - h["premium"]) / 100 - 1, 1e-12) and 0 < h["cost_pct"] < 0.05
    today = date(2026, 12, 4)
    exps = ["2026-12-05", "2026-12-12", "2026-12-26", "2027-01-08", "2027-01-15", "2027-03-19"]
    ok &= op.pick_expiry(exps, 30, 14, today) == "2027-01-02" or op.pick_expiry(exps, 30, 14, today) == "2027-01-08"
    ok &= op.pick_expiry(["2026-12-05"], 30, 14, today) == "2026-12-05"
    ok &= op.pick_expiry([], 30, 14, today) is None
    log(f"  보호 풋 95: 보험료 {h['cost_pct']:.2%} · 최악 손실 {h['max_loss']:.2%} · 30일 만기 → {op.pick_expiry(exps, 30, 14, today)}")
    return ok


run_test("1. 블랙-숄즈 가격 · 그릭스", test_bs)
run_test("2. 내재변동성", test_iv)
run_test("3. 체인 정리", test_chain)
run_test("4. 예상 변동폭 · 풋콜 비율 · 맥스페인", test_summary)
run_test("5. 전략 손익", test_strategies)
run_test("6. 이익 확률", test_pop)
run_test("7. 보호 풋 · 만기 고르기", test_hedge)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
