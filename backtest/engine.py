"""
backtest/engine.py : 백테스트 엔진
==========================================================================
백테스트 = "이 전략대로 과거에 투자했다면 돈이 어떻게 변했을까?"를 계산하는 것

이 파일이 하는 일
  1. run_backtest      : 포지션 + 주가 → 전략의 일별 수익률, 누적수익률, 자산 변화
  2. 거래비용          : 포지션이 바뀔 때마다 비용 차감 (한국 0.25%, 미국 0.1%, 바꿀 수 있음)
  3. run_buy_and_hold  : 처음에 사서 끝까지 들고 있는 '비교 기준' 성과
  4. align_prices      : 한국·미국처럼 쉬는 날이 다른 데이터의 날짜를 맞추기
  5. align_curves      : 여러 자산 곡선을 같은 출발선(1.0)에서 비교할 수 있게 맞추기
  6. convert_currency  : 달러 가격을 원화 가격으로 바꾸기

계산 규칙 (★ 꼭 알아 두기)
  - 주가 수익률[t]   = 종가[t] ÷ 종가[t-1] − 1
  - 전략 수익률[t]   = 포지션[t] × 주가 수익률[t]
  - 포지션은 전략에서 이미 하루 뒤로 밀려(shift 1) 들어옵니다.
    그래서 엔진에서는 shift 를 다시 하지 않습니다. (두 번 하면 이틀 늦게 사고파는 셈)
  - 거래비용[t]      = 거래비용률 × |포지션[t] − 포지션[t-1]|
    포지션이 0→1(매수) 또는 1→0(매도)으로 바뀐 날 비용을 뺍니다.
  - 마지막 날 보유 중이어도 강제로 팔지는 않습니다. (팔 때의 비용은 빼지 않음)
"""

from dataclasses import dataclass

import pandas as pd

import config


# ===========================================================================
# 0) 결과 상자
# ===========================================================================
@dataclass
class BacktestResult:
    """
    백테스트 결과를 담는 상자. 표 하나(daily)에 날짜별 기록이 모두 들어 있습니다.

    daily 의 열:
        price           : 종가
        position        : 그날의 포지션 (1=보유, 0=현금)
        asset_return    : 주가 자체의 일별 수익률
        gross_return    : 비용을 빼기 전 전략 수익률
        cost            : 그날 빠진 거래비용 (비율)
        strategy_return : 비용을 뺀 최종 전략 수익률  ★
        equity          : 내 계좌 금액
        cumulative      : 누적수익률 (0.1 = +10%)
    trades : 매수부터 매도까지 한 번의 '왕복 거래' 목록 (승률 계산용)
    """
    daily: pd.DataFrame
    trades: pd.DataFrame
    cost_rate: float
    initial_capital: float
    name: str = "전략"

    # 자주 쓰는 열을 짧게 꺼내 쓰기 위한 바로가기들
    @property
    def returns(self) -> pd.Series:
        return self.daily["strategy_return"]

    @property
    def equity(self) -> pd.Series:
        return self.daily["equity"]

    @property
    def cumulative(self) -> pd.Series:
        return self.daily["cumulative"]

    @property
    def position(self) -> pd.Series:
        return self.daily["position"]


# ===========================================================================
# 1) 거래비용
# ===========================================================================
def get_cost_rate(market: str) -> float:
    """
    시장 이름으로 기본 거래비용률을 알려 주는 함수
    "KR", "KOSPI", "KOSDAQ" → 한국 0.25%  /  그 외 → 미국 0.1%
    """
    market = str(market).upper()
    if market in ("KR", "KOSPI", "KOSDAQ"):
        return config.COST_RATES["KR"]
    return config.COST_RATES["US"]


# ===========================================================================
# 2) 왕복 거래 추출 (승률 계산용)
# ===========================================================================
def extract_trades(position: pd.Series, strategy_return: pd.Series) -> pd.DataFrame:
    """
    포지션 기록에서 '매수 → 매도' 한 번의 왕복 거래를 하나씩 뽑아내는 함수

    예) 포지션 0 0 1 1 1 0 0 1 1
              └매수──┘매도   └매수(아직 보유 중)
        → 거래 2건 (두 번째는 '보유 중'으로 표시)

    각 거래의 수익률 = 보유 기간 동안 전략 수익률을 복리로 곱한 값 (거래비용 포함)
    """
    holding = position > 0
    # 보유 상태가 바뀔 때마다 번호를 1씩 올려서 '덩어리' 번호를 붙임
    block_id = (holding != holding.shift(fill_value=False)).cumsum()

    rows = []
    for _, block in strategy_return[holding].groupby(block_id[holding]):
        exit_index = position.index.get_loc(block.index[-1]) + 1  # 보유가 끝난 다음 날
        is_open = exit_index >= len(position)                      # 끝까지 보유 중이면 True
        # 매도한 날 빠지는 비용(그날 포지션은 0)도 이 거래에 포함
        sell_cost_day = strategy_return.iloc[exit_index] if not is_open else 0.0
        trade_return = (1 + block).prod() * (1 + sell_cost_day) - 1
        rows.append({
            "매수일": block.index[0],
            "매도일": None if is_open else position.index[exit_index],
            "보유일수": len(block),
            "수익률": trade_return,
            "보유중": is_open,
        })
    return pd.DataFrame(rows, columns=["매수일", "매도일", "보유일수", "수익률", "보유중"])


# ===========================================================================
# 3) 백테스트 실행 (★ 핵심 함수)
# ===========================================================================
def run_backtest(
    prices: pd.Series,
    position: pd.Series,
    cost_rate: float | None = None,
    market: str = "US",
    initial_capital: float = config.INITIAL_CAPITAL,
    name: str = "전략",
) -> BacktestResult:
    """
    포지션과 주가로 전략 성과를 계산하는 함수

    매개변수:
        prices          : 날짜별 종가 (pandas Series)
        position        : 날짜별 포지션 (전략 함수가 돌려준 것, 이미 shift(1) 된 상태)
        cost_rate       : 거래비용률. 비워 두면 market 에 맞는 기본값 (0.001 = 0.1%)
        market          : "US" 또는 "KR"/"KOSPI"/"KOSDAQ" (cost_rate 가 없을 때만 사용)
        initial_capital : 처음 투자금
        name            : 결과 이름표 (표나 차트에 표시)
    """
    # --- 1) 입력 정리 ---
    prices = pd.Series(prices, dtype=float).sort_index().dropna()
    if len(prices) < 2:
        raise ValueError("백테스트에는 최소 2일 이상의 가격이 필요합니다.")
    if cost_rate is None:
        cost_rate = get_cost_rate(market)
    if not 0 <= cost_rate < 1:
        raise ValueError("거래비용률은 0 이상 1 미만이어야 합니다. (예: 0.0025 = 0.25%)")

    # 포지션을 주가 날짜에 맞춤: 빈 날은 직전 포지션 유지, 그래도 없으면 현금(0)
    position = pd.Series(position, dtype=float).reindex(prices.index).ffill().fillna(0)

    # --- 2) 주가 수익률 ---
    asset_return = prices.pct_change().fillna(0)   # 첫날은 비교할 전날이 없어 0

    # --- 3) 비용 전 전략 수익률 ---
    gross_return = position * asset_return

    # --- 4) 거래비용 ---
    # 포지션 변화량. 첫날은 '전날 포지션 = 0(현금)'으로 보고 계산
    turnover = position.diff().fillna(position.iloc[0]).abs()
    cost = cost_rate * turnover
    # 비용은 곱셈으로 반영: (1 + 수익률) × (1 − 비용) − 1
    strategy_return = (1 + gross_return) * (1 - cost) - 1

    # --- 5) 계좌 금액과 누적수익률 ---
    growth = (1 + strategy_return).cumprod()        # 1원이 몇 원이 되었나
    daily = pd.DataFrame({
        "price": prices,
        "position": position,
        "asset_return": asset_return,
        "gross_return": gross_return,
        "cost": cost,
        "strategy_return": strategy_return,
        "equity": initial_capital * growth,
        "cumulative": growth - 1,
    })

    trades = extract_trades(position, strategy_return)
    return BacktestResult(daily=daily, trades=trades, cost_rate=cost_rate,
                          initial_capital=initial_capital, name=name)


def run_buy_and_hold(
    prices: pd.Series,
    cost_rate: float | None = None,
    market: str = "US",
    initial_capital: float = config.INITIAL_CAPITAL,
    name: str = "Buy & Hold",
) -> BacktestResult:
    """
    Buy & Hold(사서 계속 들고 있기) 성과
      - 첫날 종가에 사서(매수 비용 1번) 마지막 날까지 보유
      - 전략이 '그냥 들고 있는 것'보다 나은지 판단하는 가장 기본적인 비교 기준
    """
    prices = pd.Series(prices, dtype=float).sort_index().dropna()
    position = pd.Series(1.0, index=prices.index)   # 모든 날 보유
    return run_backtest(prices, position, cost_rate, market, initial_capital, name)


# ===========================================================================
# 4) 날짜 정렬 : 한국·미국 휴장일 차이 해결
# ===========================================================================
def align_prices(prices: dict[str, pd.Series]) -> pd.DataFrame:
    """
    쉬는 날이 서로 다른 여러 가격 데이터를 같은 날짜 줄에 맞추는 함수

    문제 상황:
        한국은 설날·추석에 쉬고, 미국은 추수감사절·독립기념일에 쉽니다.
        두 데이터를 그냥 붙이면 한쪽만 거래한 날에 빈 칸(NaN)이 생깁니다.

    해결 방법:
        1) 두 데이터의 날짜를 모두 합친 '전체 달력'을 만든다
        2) 쉬는 날의 가격은 '직전 거래일 종가'로 채운다 (ffill)
           → 쉬는 날은 가격 변화가 없으니 수익률 0 으로 계산됨 (실제와 같음)
        3) 모든 자산의 데이터가 시작된 날부터만 남긴다 (앞쪽 빈 칸 제거)

    주의:
        ⚠️ '수익률'이 아니라 '가격'을 채워야 합니다.
        수익률을 채우면 같은 수익을 두 번 세는 실수가 생깁니다.
        ⚠️ 변동성·샤프지수는 각 자산의 '원래 달력'으로 계산하는 게 정확합니다.
        이 함수는 차트나 표에서 '나란히 비교'할 때 사용합니다.

    매개변수:
        prices : {"이름": 가격 Series} 형태의 사전
    돌려주는 값:
        열 = 자산 이름, 행 = 날짜 인 표 (빈 칸 없음)
    """
    if not prices:
        raise ValueError("정렬할 데이터가 없습니다.")
    table = pd.concat(prices, axis=1).sort_index()   # 날짜 합집합으로 나란히 붙이기
    table = table.ffill()                            # 쉬는 날은 직전 종가로
    table = table.dropna()                           # 모든 자산이 시작된 날부터
    if table.empty:
        raise ValueError("겹치는 기간이 없습니다. 기간을 다시 확인해 주세요.")
    return table


def align_curves(curves: dict[str, pd.Series]) -> pd.DataFrame:
    """
    여러 자산 곡선(계좌 금액 또는 가격)을 같은 출발선 1.0 에서 비교할 수 있게 맞추는 함수
    예) 전략 1.35, 나스닥 1.20 → 같은 기간 전략이 35%, 나스닥이 20% 올랐다는 뜻
    """
    table = align_prices(curves)
    return table / table.iloc[0]                     # 첫날 값으로 나눠서 1.0 출발


def convert_currency(prices: pd.Series, fx_rate: pd.Series) -> pd.Series:
    """
    외화 가격을 원화로 바꾸는 함수 (예: 애플 달러 가격 × 원/달러 환율)
    환율과 주가의 휴장일이 달라도 '주가가 있는 날' 기준으로 맞춥니다.
    """
    table = align_prices({"price": prices, "fx": fx_rate})
    table = table.loc[table.index.isin(prices.index)]  # 주가 거래일만 남김
    converted = table["price"] * table["fx"]
    converted.name = f"{prices.name or 'price'}_KRW"
    return converted
