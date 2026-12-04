"""
services/portfolio.py : '포트폴리오' 화면 계산 — 내가 가진 종목 · 비중의 위험 분석
==========================================================================
새 계산 공식은 만들지 않고, 이미 검증된 함수들을 그대로 조합해요.
  - 가격 불러오기 · 원/달러 환율         : data/loader.py (get_price, get_usdkrw)
  - 원화 환산 · 휴장일 맞추기             : backtest/engine.py (convert_currency, align_prices)
  - 수익률 지표 (CAGR · MDD · 변동성 · 샤프) : backtest/metrics.py
  - VaR · ES(=CVaR) 95%                  : services/risk.py 의 var_cvar (리스크 탭과 같은 함수)

포트폴리오 수익률 가정
  - 매일 처음 정한 비중을 유지한다고 가정해요 (매일 리밸런싱 · 고정 비중).
    하루 수익률 = Σ (종목 비중 × 그 종목 하루 수익률)
  - 모든 종목을 원화로 바꿔서 계산해요 (미국 주식은 환율 변동까지 반영).
  - 주식이 하나라도 있으면 평일만 써요. 코인의 주말 움직임은 월요일 수익률에 합쳐져요.
    (주말에 주식 가격을 그대로 이어 붙이면 '움직임 0인 날'이 생겨 위험이 작게 보이기 때문)

위험 기여도 (어느 종목이 포트폴리오 흔들림을 얼마나 만드는지)
  기여도_i = 비중_i × 공분산(종목 i, 포트폴리오) ÷ 포트폴리오 분산  → 모두 더하면 100%
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from statistics import NormalDist

import numpy as np
import pandas as pd

import config
from backtest.engine import align_prices, convert_currency
from backtest.metrics import annual_volatility, cagr, drawdown_series, max_drawdown, sharpe_ratio, total_return
from data.loader import get_price, get_usdkrw
from services.risk import var_cvar
from services.runner import RunnerError

TRADING_DAYS = config.TRADING_DAYS_PER_YEAR
MAX_ASSETS = 15


@dataclass
class Holding:
    query: str           # 사용자가 입력한 글자 (예: '삼성전자')
    weight: float        # 비중 (%) 입력값


@dataclass
class PortfolioOutput:
    assets: pd.DataFrame          # 종목별: 이름 · 티커 · 시장 · 비중 · 연수익률 · 변동성 · VaR · 상관 · 위험기여도
    returns: pd.Series            # 포트폴리오 하루 수익률 (첫날 0)
    asset_returns: pd.DataFrame   # 종목별 하루 수익률 (원화 기준)
    value: pd.Series              # 포트폴리오 평가금액 (원)
    drawdown: pd.Series           # 낙폭
    summary: dict                 # 핵심 지표
    var_table: pd.DataFrame       # 신뢰수준 × 방식 VaR · ES 표 (손실을 양수로)
    initial_value: float
    period: tuple
    n_days: int
    warnings: list = field(default_factory=list)


def parametric_var(returns: pd.Series, level: float) -> float:
    """정규분포 가정 VaR (손실 양수). 95% 는 리스크 탭 var_cvar 와 같은 식이고, 99% 비교용으로 z 값만 달라요"""
    r = returns.iloc[1:].dropna()
    if len(r) < 30:
        return float("nan")
    z = NormalDist().inv_cdf(level)
    return float(-(r.mean() - z * r.std(ddof=1)))


def historical_var_es(returns: pd.Series, level: float) -> tuple[float, float]:
    """역사적 VaR · ES (손실 양수). var_cvar 와 같은 방식을 신뢰수준만 바꿔서 사용"""
    out = var_cvar(returns, level)
    return out["VaR"], out["CVaR"]


def resolve_holdings(holdings: list[Holding], search) -> tuple[list[dict], list[str]]:
    """
    입력 글자 → 실제 종목 (search = data.realtime.search_symbols, 첫 번째 후보 사용)
    같은 종목이 두 번 들어오면 비중을 합쳐요. 비중이 0 이하 · 비어 있는 줄은 건너뛰어요.
    """
    resolved, warnings = {}, []
    for h in holdings:
        query = (h.query or "").strip()
        try:
            weight = float(h.weight)
        except (TypeError, ValueError):
            weight = float("nan")
        if not query:
            continue
        if not np.isfinite(weight) or weight <= 0:
            warnings.append(f"'{query}' 의 비중이 0 이하라서 뺐어요.")
            continue
        found = search(query)
        if not found:
            warnings.append(f"'{query}' 를 찾지 못해서 뺐어요.")
            continue
        top = found[0]
        if top["ticker"] in resolved:
            resolved[top["ticker"]]["weight"] += weight
        else:
            resolved[top["ticker"]] = {**top, "query": query, "weight": weight}
    items = list(resolved.values())[:MAX_ASSETS]
    return items, warnings


def normalize_weights(items: list[dict]) -> tuple[list[dict], str | None]:
    """비중 합을 100% 로 맞춤. 합이 100 이 아니었으면 안내 문구를 돌려줌"""
    total = sum(i["weight"] for i in items)
    note = None
    if total <= 0:
        return items, None
    if abs(total - 100) > 0.01:
        note = f"입력한 비중 합이 {total:g}% 라서, 같은 비율로 100% 에 맞췄어요."
    return [{**i, "w": i["weight"] / total} for i in items], note


def portfolio_returns(asset_returns: pd.DataFrame, weights: pd.Series) -> pd.Series:
    """고정 비중 포트폴리오 하루 수익률 = Σ 비중 × 종목 수익률 (첫날 0)"""
    r = asset_returns.mul(weights.reindex(asset_returns.columns), axis=1).sum(axis=1)
    r.iloc[0] = 0.0
    return r


def risk_contribution(asset_returns: pd.DataFrame, weights: pd.Series) -> pd.Series:
    """위험 기여도 (합 = 1): 비중 × 공분산(종목, 포트폴리오) ÷ 포트폴리오 분산"""
    r = asset_returns.iloc[1:]
    w = weights.reindex(r.columns)
    port = r.mul(w, axis=1).sum(axis=1)
    var_p = port.var(ddof=1)
    if not np.isfinite(var_p) or var_p <= 0:
        return pd.Series(np.nan, index=r.columns)
    cov = r.apply(lambda col: col.cov(port))
    return w * cov / var_p


def analyze_returns(asset_returns: pd.DataFrame, weights: pd.Series, initial_value: float) -> dict:
    """
    (가격 불러오기와 분리된) 순수 계산 부분 — 테스트하기 쉽게
      asset_returns : 종목별 하루 수익률 (원화 기준, 첫 줄 0)
    """
    port = portfolio_returns(asset_returns, weights)
    value = initial_value * (1 + port).cumprod()
    rows = []
    for level in (0.95, 0.99):
        h_var, h_es = historical_var_es(port, level)
        rows.append({"신뢰수준": f"{level:.0%}", "역사적 VaR": h_var, "정규분포 VaR": parametric_var(port, level),
                     "Expected Shortfall": h_es})
    var_table = pd.DataFrame(rows).set_index("신뢰수준")
    contrib = risk_contribution(asset_returns, weights)
    per_asset = pd.DataFrame({
        "비중": weights,
        "연수익률(CAGR)": {c: cagr(asset_returns[c]) for c in asset_returns.columns},
        "연변동성": {c: annual_volatility(asset_returns[c]) for c in asset_returns.columns},
        "1일 VaR 95%": {c: var_cvar(asset_returns[c], 0.95)["VaR"] for c in asset_returns.columns},
        "포트폴리오와 상관": asset_returns.iloc[1:].corrwith(port.iloc[1:]),
        "위험 기여도": contrib,
    })
    summary = {
        "평가금액": float(value.iloc[-1]),
        "누적수익률": total_return(port),
        "CAGR": cagr(port),
        "연변동성": annual_volatility(port),
        "샤프지수": sharpe_ratio(port),
        "MDD": max_drawdown(port),
        "VaR95": float(var_table.loc["95%", "역사적 VaR"]),
        "ES95": float(var_table.loc["95%", "Expected Shortfall"]),
        "VaR99": float(var_table.loc["99%", "역사적 VaR"]),
        "ES99": float(var_table.loc["99%", "Expected Shortfall"]),
        "분산 효과": float(1 - annual_volatility(port) / np.nansum(weights * per_asset["연변동성"]))
        if np.nansum(weights * per_asset["연변동성"]) > 0 else float("nan"),
    }
    return {"returns": port, "value": value, "drawdown": drawdown_series(port), "var_table": var_table,
            "per_asset": per_asset, "summary": summary}


def run_portfolio(holdings: list[Holding], start, end, initial_value: float, search) -> PortfolioOutput:
    """
    포트폴리오 분석 실행
      search : data.realtime.search_symbols (한국 이름 · 미국 티커 · 코인 모두 찾는 함수)
    """
    items, warnings = resolve_holdings(holdings, search)
    if not items:
        raise RunnerError("분석할 종목이 없어요. 종목 이름과 비중(0보다 큰 숫자)을 입력해 주세요.")
    items, note = normalize_weights(items)
    if note:
        warnings.append(note)

    fx = None
    prices_krw, meta = {}, {}
    for item in items:
        ticker = item["ticker"]
        data_ticker = f"{ticker.split('-')[1]}-KRW" if item["market"] == "코인" else ticker
        loaded = get_price(data_ticker, start, end)
        if not loaded.ok:
            warnings.append(f"{item['name']}: {loaded.error}")
            continue
        series = loaded.data
        if item["market"] == "미국":
            if fx is None:
                fx_result = get_usdkrw(start - timedelta(days=10), end)
                if not fx_result.ok:
                    raise RunnerError(f"원/달러 환율을 불러오지 못했어요: {fx_result.error}")
                fx = fx_result.data
            series = convert_currency(series, fx)          # 달러 × 환율 = 원화
        label = item["name"] if item["name"] == ticker else f"{item['name']}"
        prices_krw[label] = series
        meta[label] = {"티커": ticker, "시장": item["market"], "입력": item["query"], "w": item["w"]}

    if not prices_krw:
        raise RunnerError("종목 가격을 하나도 불러오지 못했어요. 종목 이름과 인터넷 연결을 확인해 주세요.")
    if len(prices_krw) < len(items):
        loaded_total = sum(m["w"] for m in meta.values())
        for m in meta.values():
            m["w"] = m["w"] / loaded_total                  # 못 불러온 종목을 빼고 남은 비중으로 다시 100%
        warnings.append("불러오지 못한 종목을 빼고, 남은 종목 비중을 100% 로 다시 맞췄어요.")

    table = align_prices(prices_krw)                        # 휴장일 차이 정렬 (가격을 앞 값으로 채움)
    if any(m["시장"] != "코인" for m in meta.values()):
        table = table[table.index.dayofweek < 5]            # 주식이 있으면 평일만
    if len(table) < 60:
        raise RunnerError("겹치는 기간이 너무 짧아요 (60거래일 미만). 기간을 늘려 주세요.")
    asset_returns = table.pct_change().fillna(0.0)
    weights = pd.Series({k: m["w"] for k, m in meta.items()})

    calc = analyze_returns(asset_returns, weights, initial_value)
    assets = calc["per_asset"].copy()
    assets.insert(0, "시장", [meta[k]["시장"] for k in assets.index])
    assets.insert(0, "티커", [meta[k]["티커"] for k in assets.index])
    return PortfolioOutput(
        assets=assets, returns=calc["returns"], asset_returns=asset_returns, value=calc["value"],
        drawdown=calc["drawdown"], summary=calc["summary"], var_table=calc["var_table"],
        initial_value=initial_value, period=(table.index[0].date(), table.index[-1].date()),
        n_days=len(table) - 1, warnings=warnings,
    )
