"""
strategies/momentum.py : 모멘텀 전략 (Time-Series Momentum, 절대 모멘텀)
==========================================================================
원리 (쉽게)
  - 모멘텀 = '관성'. 굴러가던 공은 계속 굴러가려고 하듯,
    최근에 오르던 자산은 당분간 더 오르는 경향이 있다는 아이디어입니다.
  - 매일 "최근 N일 동안 올랐나?"를 확인합니다.
        N일 수익률 = 오늘 종가 ÷ N일 전 종가 − 1
        수익률 > 0  →  상승 추세  →  주식 보유
        수익률 ≤ 0  →  하락 추세  →  현금으로 피신
  - 기본값 N = 120일 (약 6개월). 퀀트 연구에서 많이 쓰는 6~12개월 구간입니다.

장단점
  - 장점 : 2008년, 2022년 같은 긴 하락장에서 현금으로 빠져 큰 손실을 피하기 쉬움
  - 단점 : 추세가 갑자기 뒤집히는 V자 반등 때는 늦게 따라가 수익을 놓칠 수 있음
"""

import pandas as pd

from strategies.base import check_positive_int, signal_to_position, validate_prices


def momentum(prices, lookback: int = 120) -> pd.Series:
    """
    모멘텀 전략

    매개변수:
        prices   : 날짜별 가격 (pandas Series)
        lookback : 수익률을 볼 기간 N (기본 120 거래일 ≈ 6개월)

    돌려주는 값:
        포지션 Series (1=보유, 0=현금). 이미 하루 뒤로 밀려(shift 1) 있음.
    """
    # --- 1) 입력 검사 ---
    prices = validate_prices(prices)
    lookback = check_positive_int(lookback, "모멘텀 기간")

    # --- 2) 최근 N일 수익률 ---
    # pct_change(N) = 오늘 가격 / N일 전 가격 - 1   (처음 N일은 비교 대상이 없어 NaN)
    past_return = prices.pct_change(lookback)

    # --- 3) 신호 만들기 ---
    # 수익률이 양수면 1, 아니면 0. 계산이 안 되는 처음 N일은 NaN 으로 두어 '현금'에서 시작
    signal = (past_return > 0).astype(float)
    signal[past_return.isna()] = float("nan")

    # --- 4) 포지션으로 변환 (★ shift(1) 포함) ---
    return signal_to_position(signal)
