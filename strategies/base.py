"""
strategies/base.py : 모든 전략이 함께 쓰는 '공통 도구'
==========================================================================
전략 함수의 약속 (새 전략을 만들 때도 이 약속만 지키면 됩니다)
  - 입력 : prices  = 날짜별 가격(pandas Series), 그리고 전략마다 필요한 파라미터
  - 출력 : position = 날짜별 포지션(pandas Series)   1 = 주식 보유,  0 = 현금

[아주 중요] look-ahead bias(미래 엿보기) 방지
  - 신호는 '오늘 장이 끝난 뒤' 종가를 보고서야 알 수 있습니다.
  - 그러니 실제로 사고팔 수 있는 건 빨라야 '내일'입니다.
  - 그래서 모든 전략은 마지막에 shift(1)로 신호를 하루 뒤로 미룹니다.
        position[내일] = signal[오늘]
  - 이렇게 하면 백테스트 엔진에서는 그냥
        전략 수익률[날짜] = position[날짜] × 주가 수익률[날짜]
    로 계산하면 되고, 엔진에서는 shift 를 또 하면 안 됩니다. (두 번 하면 이틀 늦어짐)

  예시)  날짜     종가   신호(그날 종가로 계산)   position(실제 보유)
         1일     100        0                     0
         2일     105        1  ← 매수 신호          0   (신호를 본 건 2일 장 마감 후)
         3일     110        1                     1   ← 3일 수익률(+4.8%)부터 내 것
"""

import pandas as pd


def validate_prices(prices) -> pd.Series:
    """
    가격 데이터가 올바른지 검사하고 깔끔한 Series 로 돌려주는 함수
      - Series 가 아니면 변환
      - 날짜 순서로 정렬, 빈 값 제거
    """
    if isinstance(prices, pd.DataFrame):
        # 표(DataFrame)로 들어오면 'Close' 열이나 첫 번째 열을 사용
        prices = prices["Close"] if "Close" in prices.columns else prices.iloc[:, 0]
    prices = pd.Series(prices).astype(float).sort_index().dropna()
    if prices.empty:
        raise ValueError("가격 데이터가 비어 있습니다.")
    return prices


def check_positive_int(value, name: str) -> int:
    """파라미터가 1 이상의 정수인지 검사 (예: 이동평균 기간)"""
    if int(value) != value or value < 1:
        raise ValueError(f"{name}은(는) 1 이상의 정수여야 합니다. (입력값: {value})")
    return int(value)


def signal_to_position(signal: pd.Series) -> pd.Series:
    """
    '신호'를 '포지션'으로 바꾸는 공통 마무리 함수

    signal 값의 의미:
        1   → 이날 매수(또는 보유) 신호
        0   → 이날 매도(또는 현금) 신호
        NaN → 신호 없음 = 어제 상태를 그대로 유지

    처리 순서:
        1) ffill()   : 신호가 없는 날(NaN)은 직전 신호를 이어서 유지 (사면 팔 때까지 계속 보유)
        2) fillna(0) : 첫 신호가 나오기 전까지는 현금
        3) shift(1)  : ★ 오늘 신호는 내일부터 적용 (미래 엿보기 방지)
        4) 첫날은 shift 때문에 비게 되므로 현금(0)으로 채우고 정수로 변환
    """
    position = signal.ffill().fillna(0).shift(1).fillna(0).astype(int)
    position.name = "position"
    return position
