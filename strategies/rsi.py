"""
strategies/rsi.py : RSI 전략 (Relative Strength Index, 상대강도지수)
==========================================================================
원리 (쉽게)
  - RSI 는 최근 N일 동안 '오른 힘'과 '내린 힘'을 비교해 0~100 사이 숫자로 나타낸 지표입니다.
        RSI = 100 − 100 ÷ (1 + RS),   RS = 평균 상승폭 ÷ 평균 하락폭
  - RSI 가 높다(70 이상)  → 최근에 너무 많이 올랐다(과매수) → 곧 쉬어 갈 수 있음 → 매도
  - RSI 가 낮다(30 이하)  → 최근에 너무 많이 빠졌다(과매도) → 반등할 수 있음   → 매수
  - 30~70 사이에서는 새 신호가 없으므로 기존 상태(보유 또는 현금)를 그대로 유지합니다.
  - 이동평균·모멘텀이 '추세를 따라가는' 전략이라면,
    RSI 는 '너무 멀리 간 가격이 되돌아온다'에 거는 역추세(평균회귀) 전략입니다.

계산 방식
  - 창시자 웰레스 와일더(Wilder)의 방식대로 '지수 평활 평균'을 씁니다.
    (최근 값에 조금 더 무게를 주는 평균. 대부분의 증권사 HTS 와 같은 방식)

장단점
  - 장점 : 횡보장(박스권)에서 싸게 사고 비싸게 파는 데 강함
  - 단점 : 강한 상승장에서는 RSI 70 을 넘자마자 팔아 큰 상승을 놓치기 쉬움
"""

import pandas as pd

from strategies.base import check_positive_int, signal_to_position, validate_prices


def calculate_rsi(prices, period: int = 14) -> pd.Series:
    """
    RSI 값(0~100)을 계산하는 함수
    전략뿐 아니라 나중에 차트에 RSI 선을 그릴 때도 쓸 수 있게 따로 분리했습니다.
    """
    prices = validate_prices(prices)
    period = check_positive_int(period, "RSI 기간")

    change = prices.diff()               # 어제 대비 오늘 가격 변화
    gain = change.clip(lower=0)          # 오른 날의 상승폭 (내린 날은 0)
    loss = -change.clip(upper=0)         # 내린 날의 하락폭을 양수로 (오른 날은 0)

    # 와일더 평균 : alpha = 1/period 인 지수 평활 평균. 데이터가 period 개 모이기 전엔 NaN
    avg_gain = gain.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

    rs = avg_gain / avg_loss
    rsi = 100 - 100 / (1 + rs)
    # 하락이 한 번도 없으면(avg_loss = 0) 나눗셈이 안 되므로 RSI 를 100 으로 정함
    rsi = rsi.where(avg_loss != 0, 100.0)
    # 단, 오르지도 내리지도 않았다면(거래정지 등으로 가격이 그대로) '중립'인 50 으로 정함
    # (100 으로 두면 움직임이 없는데도 '과매수 → 매도' 신호가 잘못 나옴)
    rsi = rsi.where(~((avg_gain == 0) & (avg_loss == 0)), 50.0)
    rsi[avg_gain.isna()] = float("nan")  # 계산 준비가 안 된 초반은 빈 값 유지
    rsi.name = "RSI"
    return rsi


def rsi_strategy(prices, period: int = 14, oversold: float = 30, overbought: float = 70) -> pd.Series:
    """
    RSI 전략

    매개변수:
        prices     : 날짜별 가격 (pandas Series)
        period     : RSI 계산 기간 (기본 14일)
        oversold   : 과매도 기준. RSI 가 이 값보다 낮으면 매수 (기본 30)
        overbought : 과매수 기준. RSI 가 이 값보다 높으면 매도 (기본 70)

    돌려주는 값:
        포지션 Series (1=보유, 0=현금). 이미 하루 뒤로 밀려(shift 1) 있음.
    """
    # --- 1) 입력 검사 ---
    if not 0 < oversold < overbought < 100:
        raise ValueError("기준값은 0 < 과매도 기준 < 과매수 기준 < 100 이어야 합니다.")

    # --- 2) RSI 계산 ---
    rsi = calculate_rsi(prices, period)

    # --- 3) 신호 만들기 ---
    # 과매도 → 1(매수), 과매수 → 0(매도), 그 사이 → NaN(기존 상태 유지)
    signal = pd.Series(float("nan"), index=rsi.index)
    signal[rsi < oversold] = 1
    signal[rsi > overbought] = 0

    # --- 4) 포지션으로 변환 (★ shift(1) 포함) ---
    return signal_to_position(signal)
