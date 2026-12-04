"""
services/portfolio_lab.py : 포트폴리오 '고급 분석' 계산 (기존 계산은 그대로 두고 그 위에 추가)
==========================================================================
1) 최적 비중 찾기 (효율적 투자선)
   - 무작위 비중 포트폴리오를 수천 개 만들어 '위험(변동성) vs 기대수익' 점을 찍어요.
   - 그중에서 최소분산(가장 덜 흔들림) · 최대샤프(위험 대비 수익 최고)를 고르고, 근처를 조금씩 바꿔 보며 다듬어요.
   - 위험균형(Risk Parity): 모든 종목이 위험을 똑같이 나눠 갖도록 비중을 맞춰요.
   - 공매도 없음(모든 비중 ≥ 0, 합 100%). 과거 데이터 기준이라 미래 최적을 보장하지 않아요.
2) 스트레스 테스트: 실제 과거 위기 구간에 이 비중이었다면 얼마나 빠졌을지 + 기간 중 최악의 1일 · 1주 · 1달
3) VaR 검증(백테스트): 매일 '직전 250일'로 VaR 를 재고, 다음 날 손실이 VaR 를 넘은 날(초과)을 세요.
   - 95% VaR 이면 초과가 약 5% 여야 정상. Kupiec 검정으로 '우연히 이 정도 차이가 날 확률(p값)'을 계산해요.
4) 포트폴리오 구성 ↔ 주소창 글자 (다음에 열어도 그대로)

모든 수익률은 services/portfolio.py 와 같은 '원화 기준 하루 수익률 표(첫 줄 0)'를 받아요.
"""

from __future__ import annotations

import math
from urllib.parse import quote, unquote

import numpy as np
import pandas as pd

import config
from services.portfolio import analyze_returns, risk_contribution

TRADING_DAYS = config.TRADING_DAYS_PER_YEAR

# 이름 붙은 과거 위기 구간 (데이터 기간 안에 있을 때만 계산)
CRISES = [
    ("2008 글로벌 금융위기", "2008-09-01", "2009-03-09"),
    ("2018 4분기 급락", "2018-10-01", "2018-12-24"),
    ("2020 코로나 폭락", "2020-02-19", "2020-03-23"),
    ("2022 금리 인상 하락장", "2022-01-03", "2022-10-14"),
    ("2024 8월 엔캐리 청산", "2024-07-31", "2024-08-05"),
]


# ---------------------------------------------------------------------------
# 1) 최적 비중
# ---------------------------------------------------------------------------
def _stats(weights: np.ndarray, mean: np.ndarray, cov: np.ndarray) -> tuple[float, float, float]:
    """(연 기대수익, 연변동성, 샤프) — 일간 평균 × 252, 일간 표준편차 × √252, 무위험수익률 0"""
    ret = float(weights @ mean) * TRADING_DAYS
    vol = float(math.sqrt(max(weights @ cov @ weights, 0.0))) * math.sqrt(TRADING_DAYS)
    return ret, vol, (ret / vol if vol > 0 else float("nan"))


def _refine(start: np.ndarray, score, rng, iters: int = 1500, step: float = 0.05) -> np.ndarray:
    """좋은 출발점 근처를 조금씩 바꿔 보며 점수가 좋아지면 받아들이기 (비중 ≥ 0, 합 1 유지)"""
    best, best_score = start.copy(), score(start)
    for i in range(iters):
        size = step * (1 - i / iters) + 0.002
        cand = np.clip(best + rng.normal(0, size, len(best)), 0, None)
        if cand.sum() <= 0:
            continue
        cand = cand / cand.sum()
        s = score(cand)
        if s < best_score:
            best, best_score = cand, s
    return best


def risk_parity_weights(asset_returns: pd.DataFrame, iters: int = 500) -> pd.Series:
    """위험균형: 모든 종목의 위험 기여도가 같아지도록 (1/변동성 에서 출발해 반복 조정)"""
    r = asset_returns.iloc[1:]
    cov = r.cov().to_numpy()
    vol = np.sqrt(np.diag(cov))
    w = np.where(vol > 0, 1 / vol, 0)
    w = w / w.sum()
    for _ in range(iters):
        port_var = w @ cov @ w
        if port_var <= 0:
            break
        rc = w * (cov @ w) / port_var
        w = w * (1 / len(w) / np.maximum(rc, 1e-12)) ** 0.5
        w = w / w.sum()
    return pd.Series(w, index=asset_returns.columns)


def efficient_frontier(asset_returns: pd.DataFrame, current: pd.Series, n: int = 3000, seed: int = 7) -> dict:
    """
    무작위 포트폴리오 n 개 + 특별한 포트폴리오 5개(현재 · 동일비중 · 최소분산 · 최대샤프 · 위험균형)
    돌려주는 값: {"cloud": 점 표(연변동성 · 연기대수익 · 샤프), "special": {이름: {"weights", "ret", "vol", "sharpe"}}}
    """
    r = asset_returns.iloc[1:]
    cols = list(asset_returns.columns)
    mean, cov = r.mean().to_numpy(), r.cov().to_numpy()
    rng = np.random.default_rng(seed)
    k = len(cols)
    if k == 1:
        w = np.array([1.0])
        ret, vol, sh = _stats(w, mean, cov)
        one = {"weights": pd.Series(w, index=cols), "ret": ret, "vol": vol, "sharpe": sh}
        return {"cloud": pd.DataFrame([[vol, ret, sh]], columns=["vol", "ret", "sharpe"]),
                "special": {n_: one for n_ in ("현재 비중", "동일 비중", "최소 분산", "최대 샤프", "위험 균형")}}
    W = rng.dirichlet(np.ones(k) * 0.7, size=n)                   # 0.7 → 한두 종목에 몰린 조합도 골고루
    rets = W @ mean * TRADING_DAYS
    vols = np.sqrt(np.einsum("ij,jk,ik->i", W, cov, W)) * math.sqrt(TRADING_DAYS)
    sharpe = np.where(vols > 0, rets / vols, np.nan)
    cloud = pd.DataFrame({"vol": vols, "ret": rets, "sharpe": sharpe})

    min_var = _refine(W[np.nanargmin(vols)], lambda w: w @ cov @ w, rng)
    max_sh = _refine(W[np.nanargmax(sharpe)], lambda w: -_stats(w, mean, cov)[2], rng)
    special = {}
    for name, w in [("현재 비중", current.reindex(cols).fillna(0).to_numpy()), ("동일 비중", np.ones(k) / k),
                    ("최소 분산", min_var), ("최대 샤프", max_sh),
                    ("위험 균형", risk_parity_weights(asset_returns).to_numpy())]:
        ret, vol, sh = _stats(w, mean, cov)
        special[name] = {"weights": pd.Series(w, index=cols), "ret": ret, "vol": vol, "sharpe": sh}
    return {"cloud": cloud, "special": special}


def compare_portfolios(asset_returns: pd.DataFrame, special: dict, initial_value: float) -> pd.DataFrame:
    """특별한 포트폴리오들을 '실제 과거 수익률'로 다시 계산해 비교 (VaR · ES 는 기존 함수 그대로)"""
    rows = {}
    for name, item in special.items():
        s = analyze_returns(asset_returns, item["weights"], initial_value)["summary"]
        rows[name] = {"CAGR": s["CAGR"], "연변동성": s["연변동성"], "샤프지수": s["샤프지수"], "MDD": s["MDD"],
                      "VaR 95%": s["VaR95"], "ES 95%": s["ES95"]}
    return pd.DataFrame(rows).T


# ---------------------------------------------------------------------------
# 2) 스트레스 테스트
# ---------------------------------------------------------------------------
def stress_tests(asset_returns: pd.DataFrame, weights: pd.Series) -> pd.DataFrame:
    """
    시나리오별 포트폴리오 손익 + 종목별 손익
      - 이름 붙은 과거 위기 (데이터 기간 안에 70% 이상 겹칠 때만)
      - 측정 기간 중 최악의 1일 · 5일(1주) · 21일(1달)
    """
    port = asset_returns.mul(weights.reindex(asset_returns.columns), axis=1).sum(axis=1)
    port.iloc[0] = 0.0
    growth = (1 + port).cumprod()
    asset_growth = (1 + asset_returns).cumprod()
    idx = asset_returns.index
    rows = []

    def window_row(name, start, end, kind):
        a, b = idx.searchsorted(start), idx.searchsorted(end, side="right") - 1
        if b < a:                                   # 구간 안에 거래일이 없으면 건너뜀 (하루짜리는 a == b)
            return
        base_p = growth.iloc[a - 1] if a > 0 else 1.0
        base_a = asset_growth.iloc[a - 1] if a > 0 else pd.Series(1.0, index=asset_returns.columns)
        row = {"시나리오": name, "종류": kind, "시작": idx[a].date(), "끝": idx[b].date(), "일수": b - a + 1,
               "포트폴리오": float(growth.iloc[b] / base_p - 1)}
        row.update({c: float(asset_growth[c].iloc[b] / base_a[c] - 1) for c in asset_returns.columns})
        rows.append(row)

    for name, s, e in CRISES:
        s, e = pd.Timestamp(s), pd.Timestamp(e)
        covered = idx[(idx >= s) & (idx <= e)]
        expected = len(pd.bdate_range(s, e))
        if expected and len(covered) >= 0.7 * expected:
            window_row(name, s, e, "과거 위기")
    for days, label in ((1, "최악의 1일"), (5, "최악의 1주 (5거래일)"), (21, "최악의 1달 (21거래일)")):
        if len(port) <= days + 1:
            continue
        roll = growth / growth.shift(days) - 1
        end = roll.idxmin()
        if pd.isna(end):
            continue
        end_pos = idx.get_loc(end)
        window_row(label, idx[end_pos - days + 1], end, "기간 중 최악")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 3) VaR 검증 (백테스트)
# ---------------------------------------------------------------------------
def kupiec_pvalue(n: int, x: int, p: float) -> float:
    """
    Kupiec POF 검정 p값: '초과 횟수 x / 관측 n' 이 기대 비율 p 와 다른 게 우연일 확률
    p값이 0.05 보다 작으면 'VaR 모형이 위험을 잘못 재고 있다' 고 봐요.
    """
    if n <= 0:
        return float("nan")
    phat = x / n

    def ll(q):
        a = (n - x) * math.log(1 - q) if q < 1 else (0.0 if x == n else -math.inf)
        b = x * math.log(q) if q > 0 else (0.0 if x == 0 else -math.inf)
        return a + b

    lr = -2 * (ll(p) - ll(phat))
    return float(math.erfc(math.sqrt(max(lr, 0) / 2)))          # 자유도 1 카이제곱의 꼬리 확률


def var_backtest(port_returns: pd.Series, window: int = 250, level: float = 0.95) -> dict:
    """
    매일 직전 window 일 수익률로 역사적 VaR 를 재고(오늘 데이터는 안 씀), 오늘 손실이 그보다 컸는지 확인
      돌려주는 값: series(날짜별 수익률 · VaR · 초과 여부), n, breaches, rate, expected, pvalue, verdict
    """
    r = port_returns.iloc[1:].dropna()
    if len(r) <= window + 20:
        return {"series": pd.DataFrame(), "n": 0, "breaches": 0, "rate": float("nan"), "expected": 1 - level,
                "pvalue": float("nan"), "verdict": "기간이 짧아 검증할 수 없어요 (250거래일 + 20일 이상 필요)."}
    var = -r.rolling(window).quantile(1 - level).shift(1)           # 어제까지의 데이터로 잰 VaR (미래 엿보기 없음)
    df = pd.DataFrame({"수익률": r, "VaR": var}).dropna()
    df["초과"] = df["수익률"] < -df["VaR"]
    n, x = len(df), int(df["초과"].sum())
    p = kupiec_pvalue(n, x, 1 - level)
    rate = x / n
    if p >= 0.05:
        verdict = f"적절해요 — 초과 비율 {rate:.1%} 가 기대치 {1 - level:.0%} 와 통계적으로 다르지 않아요 (p={p:.2f})."
    elif rate > 1 - level:
        verdict = f"위험을 작게 재고 있어요 — 초과가 {rate:.1%} 로 기대치 {1 - level:.0%} 보다 많아요 (p={p:.3f})."
    else:
        verdict = f"위험을 크게(보수적으로) 재고 있어요 — 초과가 {rate:.1%} 로 기대치보다 적어요 (p={p:.3f})."
    return {"series": df, "n": n, "breaches": x, "rate": rate, "expected": 1 - level, "pvalue": p, "verdict": verdict,
            "window": window, "level": level}


# ---------------------------------------------------------------------------
# 4) 구성 ↔ 주소창 글자
# ---------------------------------------------------------------------------
def holdings_to_text(df: pd.DataFrame) -> str:
    """종목 · 비중 표 → '삼성전자:30|AAPL:25' (주소창에 넣을 수 있게 인코딩)"""
    parts = []
    for _, row in df.iterrows():
        name = "" if pd.isna(row.iloc[0]) else str(row.iloc[0]).strip()
        try:
            w = float(row.iloc[1])
        except (TypeError, ValueError):
            continue
        if name and math.isfinite(w):
            parts.append(f"{name.replace('|', ' ').replace(':', ' ')}:{w:g}")
    return quote("|".join(parts), safe="")


def holdings_from_text(text: str | None) -> pd.DataFrame | None:
    """주소창 글자 → 종목 · 비중 표 (잘못된 글자면 None)"""
    if not text:
        return None
    rows = []
    for part in unquote(text).split("|")[:15]:
        if ":" not in part:
            continue
        name, w = part.rsplit(":", 1)
        try:
            rows.append((name.strip(), float(w)))
        except ValueError:
            continue
    if not rows:
        return None
    return pd.DataFrame(rows, columns=["종목", "비중(%)"])


__all__ = ["CRISES", "efficient_frontier", "compare_portfolios", "risk_parity_weights", "stress_tests",
           "kupiec_pvalue", "var_backtest", "holdings_to_text", "holdings_from_text", "risk_contribution"]
