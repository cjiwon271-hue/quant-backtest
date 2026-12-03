"""
services/risk.py : 리스크(위험) 분석
==========================================================================
수익률만 보면 반쪽짜리입니다. 퀀트는 "얼마나 벌까?"만큼 "얼마나 잃을 수 있나?"를 따집니다.

이 파일이 하는 일
  1. VaR · CVaR (95%)
     - VaR  : "100일 중 95일은 이보다 덜 잃는다"는 하루 손실 한계선
              예) VaR 2% → 하루에 2% 넘게 잃는 날은 100일 중 5일 정도
     - CVaR : 그 최악의 5일 동안 '평균적으로' 얼마나 잃었나 (VaR 보다 항상 크거나 같음)
              금융위기 같은 '꼬리 위험'을 더 잘 보여 줘서 실무에서 점점 더 중요하게 봄
  2. 롤링 샤프지수 · 롤링 변동성 : 최근 N일씩 끊어서 다시 계산 → 성과와 위험이 '언제' 좋았고 나빴는지
  3. 몬테카를로 시뮬레이션 : 과거 일별 수익률을 무작위로 다시 뽑아(리샘플링) 앞으로 1년을 1000번 상상
     → 향후 1년 수익률이 어떤 범위에 퍼져 있는지 (최악 / 중간 / 최선 시나리오)
  4. 변동성 타겟팅 : 시장이 출렁일 땐 비중을 줄이고, 잔잔할 땐 늘려서 위험을 '목표 수준(예: 연 10%)'에 맞춤
  5. 한·미 혼합 포트폴리오 상관관계 (원화 기준) : 종목끼리 같이 움직이는 정도 → 분산투자 효과

미래 엿보기 방지
  - 변동성 타겟팅의 비중은 '어제까지'의 변동성으로 정하고 오늘 적용합니다 (shift(1)).
"""

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

import config
from backtest import BacktestResult, align_prices, compare_metrics, convert_currency, run_backtest
from data.loader import get_price, get_usdkrw, search_korea_stock
from services.runner import BacktestSettings, RunnerError, RunOutput, run_pipeline

TRADING_DAYS = config.TRADING_DAYS_PER_YEAR
Z_95 = 1.6449          # 표준정규분포에서 아래쪽 5% 지점 (정규분포 가정 VaR 계산용)


# ===========================================================================
# 1) VaR · CVaR
# ===========================================================================
def var_cvar(returns: pd.Series, level: float = 0.95) -> dict:
    """
    하루 기준 VaR · CVaR (손실을 양수로 표시. 0.02 = 2% 손실)
      - 역사적 VaR : 실제 과거 수익률을 줄 세워서 아래쪽 5% 지점
      - 정규분포 VaR : 수익률이 종 모양(정규분포)이라고 가정했을 때의 값 (비교용)
        → 역사적 VaR 이 정규분포 VaR 보다 크면 '극단적인 손실이 정규분포보다 자주 났다(두꺼운 꼬리)'는 뜻
    """
    r = returns.iloc[1:].dropna()            # 첫날(출발일, 수익률 0)은 제외
    if len(r) < 30:
        return {"VaR": np.nan, "CVaR": np.nan, "정규분포 VaR": np.nan}
    cutoff = r.quantile(1 - level)           # 아래쪽 5% 지점의 수익률 (음수)
    tail = r[r <= cutoff]                    # 그보다 나쁜 날들
    return {
        "VaR": float(-cutoff),
        "CVaR": float(-tail.mean()),
        "정규분포 VaR": float(-(r.mean() - Z_95 * r.std(ddof=1))),
    }


# ===========================================================================
# 2) 롤링 지표
# ===========================================================================
def rolling_stats(returns: pd.Series, window: int = 126) -> pd.DataFrame:
    """
    최근 window 일씩 끊어서 계산한 연환산 변동성과 샤프지수
    예) window=126(약 6개월) → 매일 '직전 6개월'의 성과를 다시 계산
    """
    r = returns.iloc[1:]
    mean = r.rolling(window).mean()
    std = r.rolling(window).std(ddof=1)
    sharpe = (mean / std.where(std > 1e-12)) * np.sqrt(TRADING_DAYS)   # 흔들림이 0 이면 계산 불가(NaN)
    return pd.DataFrame({"변동성": std * np.sqrt(TRADING_DAYS), "샤프지수": sharpe})


# ===========================================================================
# 3) 변동성 타겟팅
# ===========================================================================
def vol_target_weights(prices: pd.Series, target: float = 0.10, lookback: int = 20,
                       max_weight: float = 1.0, step: float = 0.1) -> pd.Series:
    """
    목표 변동성에 맞춘 투자 비중 (0 ~ max_weight)
      비중 = 목표 변동성 ÷ 최근 lookback 일 실현 변동성
      예) 목표 10%, 최근 변동성 20% → 비중 50% (위험을 절반으로 줄임)
          목표 10%, 최근 변동성 8%  → 비중 125% → 최대 비중(기본 100%)으로 제한

    - shift(1) : 오늘 비중은 '어제까지' 데이터로 계산 (미래 엿보기 방지)
    - step     : 비중을 10% 단위로 반올림 → 매일 조금씩 사고팔며 거래비용이 쌓이는 것을 줄임
    """
    realized = prices.pct_change().rolling(lookback).std(ddof=1) * np.sqrt(TRADING_DAYS)
    weight = (target / realized).clip(upper=max_weight)
    weight = (weight / step).round() * step               # 10% 단위로 반올림
    return weight.shift(1).fillna(0).clip(0, max_weight)


@dataclass
class VolTargetConfig:
    enabled: bool = False
    target: float = 0.10       # 목표 연 변동성 (0.10 = 10%)
    lookback: int = 20         # 실현 변동성을 계산할 최근 거래일 수
    max_weight: float = 1.0    # 최대 비중 (1.0 = 100%, 빚내서 더 사지 않음)


# ===========================================================================
# 4) 몬테카를로 시뮬레이션
# ===========================================================================
def monte_carlo(returns: pd.Series, n_sims: int = 1000, horizon: int = TRADING_DAYS,
                block: int = 1, seed: int = 42) -> dict:
    """
    과거 일별 수익률을 무작위로 다시 뽑아(복원 추출) 앞으로 horizon 일을 n_sims 번 시뮬레이션

    block : 1 이면 하루씩 따로 뽑음 (가장 기본)
            20 이면 '연속된 20일 묶음'으로 뽑음 (블록 부트스트랩)
            → 하락이 며칠씩 이어지는 현실의 특징(변동성 군집)을 더 잘 살림
    seed  : 난수 씨앗. 같은 값이면 매번 같은 결과가 나와 비교하기 쉬움

    돌려주는 값 (사전)
      final       : 각 시뮬레이션의 1년 뒤 누적수익률 (1000개)
      bands       : 날짜별 5/25/50/75/95 백분위 경로 (부채꼴 차트용)
      samples     : 예시 경로 30개
      scenarios   : 최악(하위 5%) / 중간(50%) / 최선(상위 5%) / 가장 나쁜 경우 / 가장 좋은 경우
      prob_loss   : 1년 뒤 손실일 확률
      mdd_median  : 시뮬레이션별 최대 낙폭의 중간값
      mdd_worst5  : 최대 낙폭 하위 5% (나쁜 쪽)
    """
    r = returns.iloc[1:].dropna().to_numpy()
    if len(r) < 60:
        raise RunnerError("몬테카를로에는 최소 60거래일 이상의 수익률이 필요해요.")
    rng = np.random.default_rng(seed)
    if block <= 1:
        picks = rng.integers(0, len(r), size=(n_sims, horizon))
    else:
        n_blocks = int(np.ceil(horizon / block))
        starts = rng.integers(0, len(r) - block + 1, size=(n_sims, n_blocks))
        picks = (starts[:, :, None] + np.arange(block)).reshape(n_sims, -1)[:, :horizon]
    sims = r[picks]                                       # (시뮬레이션 수, 일수) 의 수익률 표
    paths = np.cumprod(1 + sims, axis=1)                  # 1원이 날마다 몇 원이 되었나
    final = paths[:, -1] - 1
    drawdowns = paths / np.maximum.accumulate(paths, axis=1) - 1
    mdd = drawdowns.min(axis=1)

    percentiles = [5, 25, 50, 75, 95]
    bands = pd.DataFrame(np.percentile(paths - 1, percentiles, axis=0).T,
                         columns=[f"p{p}" for p in percentiles], index=np.arange(1, horizon + 1))
    sample_ids = rng.choice(n_sims, size=min(30, n_sims), replace=False)
    return {
        "final": final,
        "bands": bands,
        "samples": pd.DataFrame((paths[sample_ids] - 1).T, index=np.arange(1, horizon + 1)),
        "scenarios": {
            "최악 (하위 5%)": float(np.percentile(final, 5)),
            "중간 (50%)": float(np.percentile(final, 50)),
            "최선 (상위 5%)": float(np.percentile(final, 95)),
            "가장 나쁜 경우": float(final.min()),
            "가장 좋은 경우": float(final.max()),
        },
        "prob_loss": float((final < 0).mean()),
        "mdd_median": float(np.median(mdd)),
        "mdd_worst5": float(np.percentile(mdd, 5)),
        "n_sims": n_sims,
        "horizon": horizon,
        "block": block,
    }


# ===========================================================================
# 5) 리스크 분석 전체 실행 (①)
# ===========================================================================
@dataclass
class RiskOutput:
    settings: BacktestSettings
    vol_config: VolTargetConfig
    window: int
    results: list                      # [전략, (변동성 타겟팅 전략), Buy & Hold]  BacktestResult 목록
    table: pd.DataFrame                # VaR/CVaR/변동성/MDD/샤프 비교 표
    rolling: dict                      # {이름: 롤링 지표 표}
    weights: pd.Series | None          # 변동성 타겟팅 비중 (켰을 때만)
    mc: dict                           # 몬테카를로 결과
    mc_target: str                     # 몬테카를로를 돌린 대상 이름
    currency: str
    capital: float
    warnings: list = field(default_factory=list)


def run_risk(s: BacktestSettings, vol: VolTargetConfig, window: int = 126,
             n_sims: int = 1000, block: int = 1, seed: int = 42) -> RiskOutput:
    """사이드바 설정으로 백테스트 → 위험 지표 · 롤링 · (변동성 타겟팅) · 몬테카를로"""
    base: RunOutput = run_pipeline(s)          # 백테스트 탭과 똑같은 계산 (통화 환산, 보수적 체결 포함)
    strategy, buy_hold = base.strategy, base.buy_hold
    capital = config.INITIAL_CAPITAL_BY_CURRENCY[s.currency]
    results = [strategy]
    weights = None
    if vol.enabled:
        weights_full = vol_target_weights(base.full_prices, vol.target, vol.lookback, vol.max_weight)
        weights = weights_full.reindex(base.prices.index).fillna(0)
        targeted = run_backtest(base.prices, strategy.position * weights, cost_rate=s.cost_rate,
                                initial_capital=capital, name=f"{strategy.name} + 변동성 타겟 {vol.target:.0%}")
        results.append(targeted)
    results.append(buy_hold)

    metrics = compare_metrics(results)
    rows = {}
    for res in results:
        risk = var_cvar(res.returns)
        rows[res.name] = {
            "VaR 95% (하루)": risk["VaR"],
            "CVaR 95% (하루)": risk["CVaR"],
            "정규분포 가정 VaR": risk["정규분포 VaR"],
            f"VaR 금액 ({config.CURRENCY_SYMBOLS[s.currency]}{capital:,.0f} 기준)": risk["VaR"] * capital,
            "연환산 변동성": metrics.loc["연환산 변동성", res.name],
            "MDD": metrics.loc["MDD", res.name],
            "샤프지수": metrics.loc["샤프지수", res.name],
            "누적수익률": metrics.loc["누적수익률", res.name],
            "평균 비중": float(res.position.mean()),
        }
    table = pd.DataFrame(rows)

    target_result = results[1] if vol.enabled else strategy      # 몬테카를로 대상: 타겟팅을 켰으면 타겟팅 전략
    mc = monte_carlo(target_result.returns, n_sims=n_sims, block=block, seed=seed)

    return RiskOutput(
        settings=s, vol_config=vol, window=window, results=results, table=table,
        rolling={res.name: rolling_stats(res.returns, window) for res in results},
        weights=weights, mc=mc, mc_target=target_result.name, currency=s.currency, capital=capital,
        warnings=list(base.warnings),
    )


# ===========================================================================
# 6) 한·미 혼합 포트폴리오 상관관계 (②)
# ===========================================================================
@dataclass
class CorrelationOutput:
    corr: pd.DataFrame                 # 원화 기준 상관계수 표
    corr_local: pd.DataFrame           # 각자 원래 통화 기준 상관계수 표 (환율 효과 비교용)
    groups: dict                       # {이름: 국가}
    freq: str                          # "일간" / "주간"
    stats: dict                        # 그룹별 평균 상관, 포트폴리오 변동성, 분산 효과
    period: tuple
    n_obs: int
    warnings: list = field(default_factory=list)


def _avg_corr(corr: pd.DataFrame, a: list, b: list) -> float:
    """그룹 a 와 그룹 b 사이 상관계수의 평균 (같은 그룹이면 자기 자신과의 1 은 제외)"""
    values = [corr.loc[i, j] for i in a for j in b if i != j]
    return float(np.mean(values)) if values else float("nan")


def run_portfolio_correlation(us_tickers: list, kr_queries: list, start, end, freq: str = "주간") -> CorrelationOutput:
    """
    미국 종목(티커)과 한국 종목(이름 또는 코드)을 섞은 포트폴리오의 상관관계

    원화 기준 : 미국 주식 가격 × 원/달러 환율 → 한국 투자자가 실제로 겪는 수익률
    주간 수익률을 기본으로 쓰는 이유 :
      한국 장은 오후 3시 30분에, 미국 장은 한국 시간 새벽에 끝나서 '같은 날짜'라도 실제 시점이 다릅니다.
      일간 수익률로 비교하면 이 시차 때문에 상관관계가 실제보다 낮게 나오기 쉬워서, 주 단위로 묶어 줄입니다.
    """
    warnings = []
    fx = get_usdkrw(start - timedelta(days=10), end)
    if not fx.ok:
        raise RunnerError(f"원/달러 환율을 불러오지 못했어요: {fx.error}")
    krw_prices, local_prices, groups = {}, {}, {}

    for ticker in [t.strip().upper() for t in us_tickers if t.strip()]:
        loaded = get_price(ticker, start, end)
        if not loaded.ok:
            warnings.append(f"{ticker}: {loaded.error}")
            continue
        name = f"{ticker} (미국)"
        local_prices[name] = loaded.data
        krw_prices[name] = convert_currency(loaded.data, fx.data)       # 달러 × 환율 = 원화
        groups[name] = "미국"

    for query in [q.strip() for q in kr_queries if q.strip()]:
        found = search_korea_stock(query, limit=1)
        if not found.ok:
            warnings.append(f"{query}: {found.error}")
            continue
        item = found.data[0]
        loaded = get_price(item["ticker"], start, end)
        if not loaded.ok:
            warnings.append(f"{item['name']}: {loaded.error}")
            continue
        name = f"{item['name']} (한국)"
        local_prices[name] = krw_prices[name] = loaded.data
        groups[name] = "한국"

    if len(krw_prices) < 2:
        raise RunnerError("상관관계를 보려면 불러온 종목이 2개 이상이어야 해요. 종목 입력을 확인해 주세요.")

    def to_returns(prices: dict) -> pd.DataFrame:
        table = align_prices(prices)                       # 한국·미국 휴장일 차이 정렬
        if freq == "주간":
            table = table.resample("W-FRI").last()         # 매주 금요일 종가로 묶기
        return table.pct_change().dropna()

    # 화면에 보여 줄 '실제' 데이터 기간 (주간으로 묶으면 마지막 주에 아직 오지 않은 금요일 날짜가 붙을 수 있어서 따로 계산)
    daily_table = align_prices(krw_prices)
    returns = to_returns(krw_prices)
    returns_local = to_returns(local_prices).reindex(returns.index).dropna()
    if len(returns) < 20:
        raise RunnerError("겹치는 기간이 너무 짧아요. 기간을 늘려 주세요.")
    corr = returns.corr()
    corr_local = returns_local.corr()

    us = [n for n, g in groups.items() if g == "미국" and n in corr.index]
    kr = [n for n, g in groups.items() if g == "한국" and n in corr.index]
    periods = 52 if freq == "주간" else TRADING_DAYS
    vols = returns.std(ddof=1) * np.sqrt(periods)
    portfolio = returns.mean(axis=1)                       # 모든 종목 같은 비중 (동일가중)
    port_vol = float(portfolio.std(ddof=1) * np.sqrt(periods))
    stats = {
        "미국 종목끼리 평균 상관": _avg_corr(corr, us, us),
        "한국 종목끼리 평균 상관": _avg_corr(corr, kr, kr),
        "미국-한국 평균 상관 (원화 기준)": _avg_corr(corr, us, kr),
        "미국-한국 평균 상관 (각자 통화 기준)": _avg_corr(corr_local, us, kr),
        "종목 평균 변동성": float(vols.mean()),
        "동일가중 포트폴리오 변동성": port_vol,
        "분산 효과 (변동성 감소)": float(1 - port_vol / vols.mean()) if vols.mean() > 0 else float("nan"),
    }
    return CorrelationOutput(
        corr=corr, corr_local=corr_local, groups=groups, freq=freq, stats=stats,
        period=(daily_table.index[0], daily_table.index[-1]), n_obs=len(returns), warnings=warnings,
    )
