"""
services/options.py : 옵션 분석 계산 (화면과 분리된 순수 계산)
==========================================================================
옵션 = '정해진 날(만기)에 정해진 가격(행사가)으로 사거나(콜) 팔(풋) 수 있는 권리'.
1계약 = 주식 100주.

1) 블랙-숄즈 공식: 이론 가격 · 그릭스(가격이 무엇에 얼마나 민감한지)
     델타 : 주가가 1달러 오를 때 옵션 가격 변화 (≈ 만기에 행사될 확률의 대략적인 값)
     감마 : 주가가 1달러 오를 때 델타 변화
     세타 : 하루 지날 때 옵션 가격 변화 (시간 가치 감소)
     베가 : 변동성이 1%p 오를 때 옵션 가격 변화
2) 내재변동성(IV): 시장 가격을 거꾸로 넣어 '시장이 예상하는 변동성'을 찾음 (이분법)
3) 체인 요약: 예상 변동폭(ATM 스트래들) · 풋콜 비율 · 맥스페인 · 스큐(25델타 풋 IV − 콜 IV)
4) 전략 손익: 콜 매수 · 풋 매수 · 커버드 콜 · 보호 풋 · 스프레드 · 스트래들 · 아이언 콘도르
     만기 손익 곡선, 손익분기점, 최대 이익 · 손실, 이익 확률(로그정규 가정, IV 사용)
5) 보호 풋 헤지: 보유 종목을 '−5% 아래로는 안 잃게' 보험 드는 비용

가정 · 한계 (화면에도 안내)
  - 무위험 이자율 연 4% (미국 단기 국채 수준 가정), 배당은 0으로 둠
  - 미국식 옵션(만기 전 행사 가능)이지만 유럽식 공식으로 근사 → 배당 없는 콜은 같고, 풋은 조금 낮게 나올 수 있음
  - 무료 데이터(야후)는 15분 이상 늦고 호가가 비어 있는 행사가가 많음 → 호가가 없으면 마지막 체결가 사용
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

RISK_FREE = 0.04
MULTIPLIER = 100            # 1계약 = 100주
DAYS_PER_YEAR = 365.0


# ---------------------------------------------------------------------------
# 1) 블랙-숄즈
# ---------------------------------------------------------------------------
def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _npdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def _d1d2(S, K, T, r, sigma, q=0.0):
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    return d1, d1 - sigma * math.sqrt(T)


def bs_price(S: float, K: float, T: float, r: float, sigma: float, kind: str, q: float = 0.0) -> float:
    """이론 가격 (kind = 'call' | 'put'). T 는 년 단위, sigma 는 연 변동성(0.3 = 30%)"""
    if T <= 0 or sigma <= 0:
        return max(S - K, 0.0) if kind == "call" else max(K - S, 0.0)
    d1, d2 = _d1d2(S, K, T, r, sigma, q)
    if kind == "call":
        return S * math.exp(-q * T) * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2)
    return K * math.exp(-r * T) * _ncdf(-d2) - S * math.exp(-q * T) * _ncdf(-d1)


def bs_greeks(S: float, K: float, T: float, r: float, sigma: float, kind: str, q: float = 0.0) -> dict:
    """델타 · 감마 · 세타(하루) · 베가(1%p) · 로(1%p)"""
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        itm = (S > K) if kind == "call" else (S < K)
        return {"delta": (1.0 if itm else 0.0) * (1 if kind == "call" else -1), "gamma": 0.0, "theta": 0.0, "vega": 0.0, "rho": 0.0}
    d1, d2 = _d1d2(S, K, T, r, sigma, q)
    sqrt_t = math.sqrt(T)
    disc_q, disc_r = math.exp(-q * T), math.exp(-r * T)
    gamma = disc_q * _npdf(d1) / (S * sigma * sqrt_t)
    vega = S * disc_q * _npdf(d1) * sqrt_t / 100
    common = -S * disc_q * _npdf(d1) * sigma / (2 * sqrt_t)
    if kind == "call":
        delta = disc_q * _ncdf(d1)
        theta = common - r * K * disc_r * _ncdf(d2) + q * S * disc_q * _ncdf(d1)
        rho = K * T * disc_r * _ncdf(d2) / 100
    else:
        delta = -disc_q * _ncdf(-d1)
        theta = common + r * K * disc_r * _ncdf(-d2) - q * S * disc_q * _ncdf(-d1)
        rho = -K * T * disc_r * _ncdf(-d2) / 100
    return {"delta": delta, "gamma": gamma, "theta": theta / DAYS_PER_YEAR, "vega": vega, "rho": rho}


def implied_vol(price: float, S: float, K: float, T: float, r: float, kind: str, q: float = 0.0,
                lo: float = 1e-4, hi: float = 5.0) -> float:
    """시장 가격 → 내재변동성 (이분법). 가격이 이론상 가능한 범위 밖이면 NaN"""
    if not (price and price > 0 and S > 0 and K > 0 and T > 0):
        return float("nan")
    low_bound = max(S * math.exp(-q * T) - K * math.exp(-r * T), 0.0) if kind == "call" else \
        max(K * math.exp(-r * T) - S * math.exp(-q * T), 0.0)
    high_bound = S * math.exp(-q * T) if kind == "call" else K * math.exp(-r * T)
    if price <= low_bound + 1e-9 or price >= high_bound:
        return float("nan")
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        if bs_price(S, K, T, r, mid, kind, q) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-6:
            break
    return 0.5 * (lo + hi)


def year_fraction(expiry: date | str, now: datetime | None = None) -> float:
    """만기까지 남은 기간(년). 만기일 미국 장 마감(한국 시각 다음날 새벽 ≈ UTC 21시)을 기준으로, 최소 1시간"""
    exp = pd.Timestamp(expiry).normalize() + pd.Timedelta(hours=21)
    now = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC").tz_localize(None)
    if now.tzinfo is not None:
        now = now.tz_convert("UTC").tz_localize(None)
    return max((exp - now).total_seconds() / (DAYS_PER_YEAR * 86400), 1 / (DAYS_PER_YEAR * 24))


def days_left(expiry: date | str, today: date | None = None) -> int:
    today = today or date.today()
    return (pd.Timestamp(expiry).date() - today).days


# ---------------------------------------------------------------------------
# 2) 체인 정리
# ---------------------------------------------------------------------------
def _num(series, default=np.nan) -> pd.Series:
    return pd.to_numeric(series, errors="coerce").fillna(default) if series is not None else default


def clean_chain(calls: pd.DataFrame, puts: pd.DataFrame, S: float, T: float, r: float = RISK_FREE) -> pd.DataFrame:
    """
    야후 옵션 체인(콜 · 풋 표) → 한 표로 정리 + 우리 계산(중간가 · IV · 그릭스)
      열: kind, strike, bid, ask, last, mid, iv, volume, oi, delta, gamma, theta, vega, itm, moneyness
    IV 는 중간가로 직접 계산하고, 계산이 안 되면 야후 값을 써요.
    """
    frames = []
    for kind, df in (("call", calls), ("put", puts)):
        if df is None or len(df) == 0:
            continue
        d = pd.DataFrame({
            "kind": kind,
            "strike": _num(df.get("strike")),
            "bid": _num(df.get("bid"), 0.0),
            "ask": _num(df.get("ask"), 0.0),
            "last": _num(df.get("lastPrice"), 0.0),
            "volume": _num(df.get("volume"), 0.0),
            "oi": _num(df.get("openInterest"), 0.0),
            "yahoo_iv": _num(df.get("impliedVolatility")),
        })
        frames.append(d)
    if not frames:
        return pd.DataFrame(columns=["kind", "strike", "bid", "ask", "last", "mid", "iv", "volume", "oi",
                                     "delta", "gamma", "theta", "vega", "itm", "moneyness"])
    chain = pd.concat(frames, ignore_index=True).dropna(subset=["strike"])
    both = (chain["bid"] > 0) & (chain["ask"] > 0) & (chain["ask"] >= chain["bid"])
    chain["mid"] = np.where(both, (chain["bid"] + chain["ask"]) / 2, chain["last"])
    ivs, greeks = [], []
    for row in chain.itertuples():
        iv = implied_vol(row.mid, S, row.strike, T, r, row.kind)
        if not math.isfinite(iv) and math.isfinite(row.yahoo_iv) and 0.01 < row.yahoo_iv < 5:
            iv = float(row.yahoo_iv)
        ivs.append(iv)
        greeks.append(bs_greeks(S, row.strike, T, r, iv, row.kind) if math.isfinite(iv) else
                      {"delta": np.nan, "gamma": np.nan, "theta": np.nan, "vega": np.nan, "rho": np.nan})
    chain["iv"] = ivs
    g = pd.DataFrame(greeks)
    for col in ("delta", "gamma", "theta", "vega"):
        chain[col] = g[col].values
    chain["itm"] = np.where(chain["kind"] == "call", chain["strike"] < S, chain["strike"] > S)
    chain["moneyness"] = chain["strike"] / S - 1
    return chain.drop(columns="yahoo_iv").sort_values(["kind", "strike"]).reset_index(drop=True)


def atm_strike(chain: pd.DataFrame, S: float) -> float:
    strikes = chain["strike"].unique()
    return float(strikes[np.argmin(np.abs(strikes - S))])


def near_strikes(chain: pd.DataFrame, S: float, n: int = 8) -> pd.DataFrame:
    """현재가 위아래로 n 개씩 행사가만 (화면 표 · 차트용)"""
    strikes = np.sort(chain["strike"].unique())
    if len(strikes) == 0:
        return chain
    center = int(np.argmin(np.abs(strikes - S)))
    keep = strikes[max(0, center - n): center + n + 1]
    return chain[chain["strike"].isin(keep)]


# ---------------------------------------------------------------------------
# 3) 체인 요약
# ---------------------------------------------------------------------------
def expected_move(chain: pd.DataFrame, S: float, T: float) -> dict:
    """
    시장이 예상하는 만기까지 움직임
      스트래들 방식: ATM 콜 + ATM 풋 가격 (그만큼 움직여야 본전 → 시장이 매긴 '예상 폭')
      IV 방식     : 현재가 × ATM IV × √T (1 표준편차, 약 68% 확률 범위)
    """
    k = atm_strike(chain, S)
    at = chain[chain["strike"] == k].set_index("kind")
    call_mid = float(at.loc["call", "mid"]) if "call" in at.index else float("nan")
    put_mid = float(at.loc["put", "mid"]) if "put" in at.index else float("nan")
    straddle = call_mid + put_mid
    ivs = [float(at.loc[x, "iv"]) for x in ("call", "put") if x in at.index and math.isfinite(at.loc[x, "iv"])]
    atm_iv = float(np.mean(ivs)) if ivs else float("nan")
    iv_move = S * atm_iv * math.sqrt(T) if math.isfinite(atm_iv) else float("nan")
    return {"atm_strike": k, "straddle": straddle, "move_pct": straddle / S, "atm_iv": atm_iv,
            "iv_move": iv_move, "iv_move_pct": iv_move / S, "low": S - straddle, "high": S + straddle}


def put_call_ratio(chain: pd.DataFrame) -> dict:
    """풋콜 비율: 1 보다 크면 하락에 대비하는 사람이 더 많음 (거래량 · 미결제약정 기준)"""
    calls, puts = chain[chain["kind"] == "call"], chain[chain["kind"] == "put"]
    def ratio(col):
        c = calls[col].sum()
        return float(puts[col].sum() / c) if c > 0 else float("nan")
    return {"volume": ratio("volume"), "oi": ratio("oi")}


def max_pain(chain: pd.DataFrame) -> float:
    """맥스페인: 만기에 이 가격이면 옵션 산 사람들이 받을 돈(=판 사람이 줄 돈)이 가장 적음"""
    calls = chain[chain["kind"] == "call"][["strike", "oi"]].values
    puts = chain[chain["kind"] == "put"][["strike", "oi"]].values
    strikes = np.sort(chain["strike"].unique())
    if len(strikes) == 0:
        return float("nan")
    pain = []
    for s in strikes:
        paid = sum(oi * max(s - k, 0) for k, oi in calls) + sum(oi * max(k - s, 0) for k, oi in puts)
        pain.append(paid)
    return float(strikes[int(np.argmin(pain))])


def skew_25d(chain: pd.DataFrame) -> float:
    """25델타 풋 IV − 25델타 콜 IV. 양수면 '하락 보험'이 더 비쌈 (주식은 보통 양수)"""
    def iv_at(kind, target):
        d = chain[(chain["kind"] == kind) & chain["delta"].notna() & chain["iv"].notna()]
        if d.empty:
            return float("nan")
        return float(d.iloc[(d["delta"] - target).abs().argsort().iloc[0]]["iv"])
    return iv_at("put", -0.25) - iv_at("call", 0.25)


def oi_by_strike(chain: pd.DataFrame) -> pd.DataFrame:
    """행사가별 콜 · 풋 미결제약정 (지지 · 저항으로 보는 사람도 있음)"""
    p = chain.pivot_table(index="strike", columns="kind", values="oi", aggfunc="sum").fillna(0)
    for k in ("call", "put"):
        if k not in p.columns:
            p[k] = 0.0
    return p[["call", "put"]]


# ---------------------------------------------------------------------------
# 4) 전략 손익
# ---------------------------------------------------------------------------
@dataclass
class Leg:
    kind: str           # 'call' | 'put' | 'stock'
    qty: int            # + 매수 · − 매도 (옵션은 계약 수, 주식은 100주 단위 1 = 100주)
    strike: float = 0.0
    premium: float = 0.0   # 1주당 가격 (주식이면 매수 가격)
    iv: float = float("nan")

    def label(self) -> str:
        side = "매수" if self.qty > 0 else "매도"
        if self.kind == "stock":
            return f"주식 {abs(self.qty) * MULTIPLIER}주 {side}"
        name = "콜" if self.kind == "call" else "풋"
        return f"{name} {self.strike:g} {side}" + (f" × {abs(self.qty)}" if abs(self.qty) > 1 else "")


# 전략: (설명, 시장 전망, 다리 만들기 규칙[(종류, 수량, 행사가 = 현재가 × 배율)])
STRATEGIES = {
    "콜 매수": ("오를 거라 볼 때. 잃는 돈은 낸 가격까지, 이익은 제한 없음", "상승",
              [("call", 1, 1.00)]),
    "풋 매수": ("내릴 거라 볼 때. 잃는 돈은 낸 가격까지", "하락",
              [("put", 1, 1.00)]),
    "커버드 콜": ("가진 주식에 콜을 팔아 용돈 받기. 대신 크게 오르면 이익이 묶임", "횡보 · 약간 상승",
               [("stock", 1, None), ("call", -1, 1.05)]),
    "보호 풋": ("가진 주식에 보험 들기. 아무리 떨어져도 손실이 정해짐", "상승 기대 + 하락 대비",
              [("stock", 1, None), ("put", 1, 0.95)]),
    "강세 콜 스프레드": ("싼값에 상승 베팅. 이익과 손실 모두 정해짐", "약간 상승",
                   [("call", 1, 1.00), ("call", -1, 1.05)]),
    "약세 풋 스프레드": ("싼값에 하락 베팅. 이익과 손실 모두 정해짐", "약간 하락",
                   [("put", 1, 1.00), ("put", -1, 0.95)]),
    "스트래들 매수": ("어느 쪽이든 크게 움직일 거라 볼 때 (실적 발표 전 등)", "큰 변동",
                 [("call", 1, 1.00), ("put", 1, 1.00)]),
    "아이언 콘도르": ("범위 안에서만 움직일 거라 볼 때. 옵션을 팔아 돈을 먼저 받음", "횡보",
                [("put", 1, 0.90), ("put", -1, 0.95), ("call", -1, 1.05), ("call", 1, 1.10)]),
}


def _pick(chain: pd.DataFrame, kind: str, target: float) -> pd.Series | None:
    d = chain[(chain["kind"] == kind) & (chain["mid"] > 0)]
    if d.empty:
        return None
    return d.iloc[(d["strike"] - target).abs().argsort().iloc[0]]


def build_legs(name: str, chain: pd.DataFrame, S: float, width: float = 1.0) -> list[Leg]:
    """
    전략 이름 → 실제 행사가 · 가격으로 다리 만들기 (가장 가까운 행사가)
      width : 행사가 간격 배율 (1 = 기본 5%, 2 = 10%)
    """
    legs = []
    for kind, qty, mult in STRATEGIES[name][2]:
        if kind == "stock":
            legs.append(Leg("stock", qty, 0.0, S))
            continue
        target = S * (1 + (mult - 1) * width)
        row = _pick(chain, kind, target)
        if row is None:
            raise ValueError(f"{'콜' if kind == 'call' else '풋'} 가격이 없는 만기예요.")
        legs.append(Leg(kind, qty, float(row["strike"]), float(row["mid"]), float(row["iv"])))
    # 같은 행사가가 겹쳐 스프레드가 사라지면(행사가 간격이 넓은 종목) 한 칸 바깥으로
    opts = [l for l in legs if l.kind != "stock"]
    if len(opts) >= 2 and len({(l.kind, l.strike) for l in opts}) < len(opts):
        strikes = np.sort(chain["strike"].unique())
        seen = set()
        for l in opts:
            if (l.kind, l.strike) in seen:
                i = int(np.searchsorted(strikes, l.strike))
                step = 1 if l.strike >= S else -1
                j = min(max(i + step, 0), len(strikes) - 1)
                row = chain[(chain["kind"] == l.kind) & (chain["strike"] == strikes[j])]
                if not row.empty:
                    l.strike, l.premium, l.iv = float(strikes[j]), float(row.iloc[0]["mid"]), float(row.iloc[0]["iv"])
            seen.add((l.kind, l.strike))
    return legs


def payoff(legs: list[Leg], prices: np.ndarray) -> np.ndarray:
    """만기 손익 (1주 기준 × 100 = 1계약 기준 달러). 주식 다리는 매수가 대비 손익"""
    total = np.zeros_like(prices, dtype=float)
    for l in legs:
        if l.kind == "stock":
            value = prices - l.premium
        elif l.kind == "call":
            value = np.maximum(prices - l.strike, 0) - l.premium
        else:
            value = np.maximum(l.strike - prices, 0) - l.premium
        total += l.qty * value
    return total * MULTIPLIER


def value_today(legs: list[Leg], prices: np.ndarray, T: float, r: float = RISK_FREE, fallback_iv: float = 0.3) -> np.ndarray:
    """지금 당장 주가가 바뀌면 손익 (만기 전, 블랙-숄즈 · 각 다리의 IV)"""
    total = np.zeros_like(prices, dtype=float)
    for l in legs:
        if l.kind == "stock":
            total += l.qty * (prices - l.premium)
            continue
        iv = l.iv if math.isfinite(l.iv) and l.iv > 0 else fallback_iv
        theo = np.array([bs_price(p, l.strike, T, r, iv, l.kind) for p in prices])
        total += l.qty * (theo - l.premium)
    return total * MULTIPLIER


def net_premium(legs: list[Leg]) -> float:
    """처음에 내는 돈(+) 또는 받는 돈(−), 1계약(100주) 기준 달러. 주식 매수 금액은 빼고 옵션만"""
    return sum(l.qty * l.premium for l in legs if l.kind != "stock") * MULTIPLIER


def analyze_strategy(legs: list[Leg], S: float, T: float, sigma: float, r: float = RISK_FREE) -> dict:
    """
    손익 요약
      grid · pnl · today : 차트용 (주가 → 만기 손익 · 오늘 손익)
      max_profit / max_loss : 무제한이면 inf
      breakevens : 손익이 0 이 되는 주가들
      pop : 만기에 이익일 확률 (주가가 로그정규분포, 변동성 = sigma 라고 가정)
    """
    strikes = [l.strike for l in legs if l.kind != "stock"] or [S]
    lo = max(min(min(strikes), S) * 0.6, 0.01)
    hi = max(max(strikes), S) * 1.4
    grid = np.linspace(lo, hi, 600)
    pnl = payoff(legs, grid)
    # 양 끝 기울기로 무제한 여부 판단 (주가 0 쪽은 실제로 0까지 계산)
    slope_up = sum(l.qty * (1 if l.kind in ("stock", "call") else 0) for l in legs)
    at_zero = float(payoff(legs, np.array([0.0]))[0])
    max_profit = math.inf if slope_up > 0 else float(max(pnl.max(), at_zero))
    max_loss = -math.inf if slope_up < 0 else float(min(pnl.min(), at_zero))
    signs = np.sign(pnl)
    be = []
    for i in np.where(np.diff(signs) != 0)[0]:
        x0, x1, y0, y1 = grid[i], grid[i + 1], pnl[i], pnl[i + 1]
        be.append(float(x0 - y0 * (x1 - x0) / (y1 - y0)) if y1 != y0 else float(x0))
    pop = prob_profit(legs, S, T, sigma, r)
    return {"grid": grid, "pnl": pnl, "today": value_today(legs, grid, T, r, sigma), "max_profit": max_profit,
            "max_loss": max_loss, "breakevens": be, "pop": pop, "net": net_premium(legs)}


def prob_profit(legs: list[Leg], S: float, T: float, sigma: float, r: float = RISK_FREE, n: int = 4000) -> float:
    """만기 주가 ~ 로그정규(위험중립: 기대 성장률 r) 일 때 손익 > 0 일 확률 (격자 적분)"""
    if not (sigma and sigma > 0 and T > 0):
        return float("nan")
    z = np.linspace(-6, 6, n)
    prices = S * np.exp((r - 0.5 * sigma ** 2) * T + sigma * math.sqrt(T) * z)
    w = np.exp(-0.5 * z ** 2)
    w = w / w.sum()
    return float(w[payoff(legs, prices) > 0].sum())


def strategy_greeks(legs: list[Leg], S: float, T: float, r: float = RISK_FREE) -> dict:
    """전략 전체 그릭스 (1계약 = 100주 기준)"""
    total = {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    for l in legs:
        if l.kind == "stock":
            total["delta"] += l.qty * 1.0 * MULTIPLIER
            continue
        if not (math.isfinite(l.iv) and l.iv > 0):
            continue
        g = bs_greeks(S, l.strike, T, r, l.iv, l.kind)
        for k in total:
            total[k] += l.qty * g[k] * MULTIPLIER
    return total


# ---------------------------------------------------------------------------
# 5) 보호 풋 헤지 (내 자산)
# ---------------------------------------------------------------------------
def pick_expiry(expirations: list[str], target_days: int = 30, min_days: int = 14, today: date | None = None) -> str | None:
    """만기 목록에서 target_days 에 가장 가까운 것 (min_days 보다 짧은 건 제외)"""
    today = today or date.today()
    cands = [(abs(days_left(e, today) - target_days), e) for e in expirations if days_left(e, today) >= min_days]
    if not cands:
        cands = [(abs(days_left(e, today) - target_days), e) for e in expirations if days_left(e, today) >= 1]
    return min(cands)[1] if cands else None


def protective_put(chain: pd.DataFrame, S: float, floor: float = 0.95) -> dict | None:
    """
    현재가 × floor 근처 풋을 사서 보험 들기
      cost_pct  : 보험료 / 현재가
      max_loss  : 만기까지 최악의 손실(보험료 포함) = (행사가 − 보험료) / 현재가 − 1
    """
    row = _pick(chain, "put", S * floor)
    if row is None:
        return None
    k, prem = float(row["strike"]), float(row["mid"])
    return {"strike": k, "premium": prem, "cost_pct": prem / S, "max_loss": (k - prem) / S - 1, "iv": float(row["iv"])}


__all__ = [
    "RISK_FREE", "MULTIPLIER", "bs_price", "bs_greeks", "implied_vol", "year_fraction", "days_left", "clean_chain",
    "atm_strike", "near_strikes", "expected_move", "put_call_ratio", "max_pain", "skew_25d", "oi_by_strike", "Leg",
    "STRATEGIES", "build_legs", "payoff", "value_today", "net_premium", "analyze_strategy", "prob_profit",
    "strategy_greeks", "pick_expiry", "protective_put",
]
