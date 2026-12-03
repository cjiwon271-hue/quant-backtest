"""
strategies/moving_average.py : 이동평균 교차 전략 (Moving Average Crossover)
==========================================================================
원리 (쉽게)
  - 이동평균(MA) = 최근 N일 종가의 평균. 들쭉날쭉한 주가를 부드럽게 만든 '추세선'입니다.
  - 단기 MA(예: 20일)는 최근 흐름에 빠르게 반응하고, 장기 MA(예: 60일)는 천천히 움직입니다.
  - 골든크로스 : 단기 MA 가 장기 MA 를 '아래에서 위로' 뚫음 → 상승 추세 시작 → 매수
  - 데드크로스 : 단기 MA 가 장기 MA 를 '위에서 아래로' 뚫음 → 하락 추세 시작 → 매도

        가격
         │        단기MA ╱╲
         │   ────────╳────╲─────  장기MA
         │         ╱  ↑    ╲
         │            골든   ╲╳ ← 데드크로스
         └──────────────────────── 시간

장단점
  - 장점 : 큰 추세(상승장/하락장)를 잘 따라감
  - 단점 : 옆으로 기는 횡보장에서는 매수/매도가 잦아 손해(속임수 신호)가 쌓일 수 있음
"""

import pandas as pd

from strategies.base import check_positive_int, signal_to_position, validate_prices


def moving_average_cross(prices, short_window: int = 20, long_window: int = 60) -> pd.Series:
    """
    이동평균 교차 전략

    매개변수:
        prices       : 날짜별 가격 (pandas Series)
        short_window : 단기 이동평균 기간 (기본 20일 ≈ 1개월)
        long_window  : 장기 이동평균 기간 (기본 60일 ≈ 3개월)

    돌려주는 값:
        포지션 Series (1=보유, 0=현금). 이미 하루 뒤로 밀려(shift 1) 있음.
    """
    # --- 1) 입력 검사 ---
    prices = validate_prices(prices)
    short_window = check_positive_int(short_window, "단기 이동평균 기간")
    long_window = check_positive_int(long_window, "장기 이동평균 기간")
    if short_window >= long_window:
        raise ValueError("단기 이동평균 기간은 장기 기간보다 짧아야 합니다.")

    # --- 2) 이동평균 계산 ---
    # rolling(N).mean() : 최근 N일 평균. 데이터가 N일 모이기 전에는 NaN(빈 값)
    short_ma = prices.rolling(short_window).mean()
    long_ma = prices.rolling(long_window).mean()

    # --- 3) 교차 지점 찾기 ---
    above = short_ma > long_ma                 # 오늘 단기선이 장기선 위에 있나? (True/False)
    above_yesterday = above.shift(1, fill_value=False)  # 어제는 위에 있었나?
    ready = long_ma.notna() & long_ma.shift(1).notna()  # 오늘·어제 모두 장기 MA 가 계산된 날만 판단

    golden_cross = ready & above & ~above_yesterday   # 어제는 아래, 오늘은 위 → 상향 돌파
    dead_cross = ready & ~above & above_yesterday     # 어제는 위, 오늘은 아래 → 하향 돌파

    # --- 4) 신호 만들기 ---
    # 교차가 일어난 날에만 신호를 적고(1 또는 0), 나머지 날은 NaN(= 이전 상태 유지)
    signal = pd.Series(float("nan"), index=prices.index)
    signal[golden_cross] = 1
    signal[dead_cross] = 0

    # --- 5) 포지션으로 변환 (★ shift(1) 포함) ---
    return signal_to_position(signal)
