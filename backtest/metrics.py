"""
backtest/metrics.py : 성과지표 계산
==========================================================================
지표별 뜻 (쉽게)
  - 누적수익률   : 처음보다 몇 % 늘었나.            예) +50% = 1,000만 원 → 1,500만 원
  - CAGR         : 매년 평균 몇 %씩 불어났나 (연평균 복리 수익률).
                   기간이 다른 전략끼리 공정하게 비교할 때 사용
  - MDD          : 가장 높았던 때보다 최대 몇 % 떨어졌었나 (최대 낙폭).
                   "최악의 순간에 얼마나 아팠나" → 위험의 크기
  - 연환산 변동성 : 수익률이 얼마나 출렁였나를 1년 기준으로 나타낸 값. 클수록 롤러코스터
  - 샤프지수     : 위험(변동성) 1만큼을 견딜 때 수익을 얼마나 얻었나.
                   보통 1 이상이면 좋은 편, 2 이상이면 매우 좋은 편
  - 승률         : 왕복 거래(매수→매도) 중 수익으로 끝난 비율
  - 총 거래 횟수 : 매수와 매도를 각각 1회로 센 횟수

계산 기준
  - 1년 = 252 거래일 (변동성·샤프지수의 연환산에 사용)
  - CAGR 의 '연수'는 달력 날짜로 계산합니다 (마지막 날 − 첫날) ÷ 365.25
    → 한국(연 ~248일)과 미국(연 ~252일)의 거래일 수 차이에 영향을 받지 않음
  - 무위험수익률 = 0 (config.RISK_FREE_RATE 에서 바꿀 수 있음)
"""

import numpy as np
import pandas as pd

import config
from backtest.engine import BacktestResult

TRADING_DAYS = config.TRADING_DAYS_PER_YEAR


# ===========================================================================
# 1) 지표 함수들 : 일별 수익률(Series)을 받아 숫자 하나를 돌려줌
#    returns 의 첫날은 '출발일'(수익률 0)이므로, 흔들림 계산에서는 빼고 씁니다.
# ===========================================================================
def total_return(returns: pd.Series) -> float:
    """누적수익률 = (1+r1) × (1+r2) × ... − 1"""
    return float((1 + returns).prod() - 1)


def cagr(returns: pd.Series) -> float:
    """
    CAGR(연평균 복리 수익률) = (1 + 누적수익률) ^ (1 / 연수) − 1
    연수 = (마지막 날짜 − 첫 날짜) ÷ 365.25일
    """
    years = (returns.index[-1] - returns.index[0]).days / 365.25
    if years <= 0:
        return float("nan")
    growth = 1 + total_return(returns)
    if growth <= 0:          # 원금을 다 잃은 경우
        return -1.0
    return float(growth ** (1 / years) - 1)


def max_drawdown(returns: pd.Series) -> float:
    """
    MDD(최대 낙폭) : 지금까지의 최고점 대비 가장 크게 떨어진 비율 (음수, 예: -0.25 = -25%)
      1) 계좌 곡선을 만든다
      2) 날마다 '지금까지의 최고점'을 기록한다 (cummax)
      3) (오늘 ÷ 최고점 − 1) 중 가장 작은 값
    """
    curve = (1 + returns).cumprod()
    drawdown = curve / curve.cummax() - 1
    return float(drawdown.min())


def drawdown_series(returns: pd.Series) -> pd.Series:
    """날짜별 낙폭 (차트용). 0 이면 최고점, -0.1 이면 최고점 대비 -10%"""
    curve = (1 + returns).cumprod()
    return curve / curve.cummax() - 1


def annual_volatility(returns: pd.Series) -> float:
    """연환산 변동성 = 일별 수익률의 표준편차 × √252"""
    daily = returns.iloc[1:]                 # 출발일 제외
    if len(daily) < 2:
        return float("nan")
    return float(daily.std(ddof=1) * np.sqrt(TRADING_DAYS))


def sharpe_ratio(returns: pd.Series, risk_free_rate: float = config.RISK_FREE_RATE) -> float:
    """
    샤프지수 = (일평균 초과수익률 ÷ 일별 표준편차) × √252
    초과수익률 = 전략 수익률 − 무위험수익률(하루치)
    수익률이 전혀 흔들리지 않으면(표준편차 0) 나눌 수 없으므로 '계산 불가(NaN)'
    """
    daily = returns.iloc[1:] - risk_free_rate / TRADING_DAYS
    std = daily.std(ddof=1)
    if len(daily) < 2 or not np.isfinite(std) or std < 1e-12:
        return float("nan")
    return float(daily.mean() / std * np.sqrt(TRADING_DAYS))


def win_rate(trades: pd.DataFrame) -> float:
    """승률 = 수익으로 끝난 왕복 거래 수 ÷ 전체 왕복 거래 수 (아직 보유 중인 거래는 현재 평가액으로 포함)"""
    if trades is None or trades.empty:
        return float("nan")
    return float((trades["수익률"] > 0).mean())


def trade_count(position: pd.Series) -> int:
    """총 거래 횟수 : 포지션이 바뀐 횟수 (매수 1회 + 매도 1회 = 2회). 첫날 매수도 포함"""
    changes = position.diff().fillna(position.iloc[0]).abs()
    return int((changes > 0).sum())


# ===========================================================================
# 2) 한 번에 모아 계산
# ===========================================================================
def compute_metrics(result: BacktestResult) -> dict:
    """백테스트 결과 하나의 모든 지표를 사전으로 돌려줌"""
    r = result.returns
    return {
        "누적수익률": total_return(r),
        "CAGR": cagr(r),
        "MDD": max_drawdown(r),
        "연환산 변동성": annual_volatility(r),
        "샤프지수": sharpe_ratio(r),
        "승률": win_rate(result.trades),
        "총 거래 횟수": trade_count(result.position),
        "왕복 거래 수": int(len(result.trades)),
        "보유 비율": float(result.position.mean()),
        "최종 금액": float(result.equity.iloc[-1]),
    }


def compare_metrics(results: list[BacktestResult]) -> pd.DataFrame:
    """
    여러 결과(예: 전략 vs Buy & Hold)의 지표를 한 표로 비교
    행 = 지표, 열 = 결과 이름
    """
    return pd.DataFrame({res.name: compute_metrics(res) for res in results})


# 화면에 보기 좋게 표시하는 방법 (지표 이름 → 형식)
PERCENT_METRICS = {"누적수익률", "CAGR", "MDD", "연환산 변동성", "승률", "보유 비율"}


def format_metric(name: str, value) -> str:
    """지표 값을 사람이 읽기 좋은 글자로 (예: 0.1234 → '12.34%')"""
    if value is None or (isinstance(value, float) and not np.isfinite(value)):
        return "-"                                   # 계산 불가
    if name in PERCENT_METRICS:
        return f"{value * 100:,.2f}%"
    if name == "샤프지수":
        return f"{value:.2f}"
    if name == "최종 금액":
        return f"{value:,.0f}"
    if name in ("총 거래 횟수", "왕복 거래 수"):
        # 여러 결과를 한 표로 합치면 정수가 22.0 처럼 바뀔 수 있어서 다시 정수로
        return f"{int(value):,}회"
    return f"{value:,}"
