"""
verification/independent.py : 독립 계산기 (앱 코드와 완전히 별개)
==========================================================================
규칙 : 이 파일은 앱의 backtest/, strategies/ 코드를 절대 불러오지 않습니다.
       pandas 의 rolling · ewm · pct_change 같은 편의 기능도 쓰지 않고,
       공식을 for 문으로 하루씩 그대로 옮겨 계산합니다. (느리지만 읽기 쉽고 실수가 숨기 어려움)

계산하는 것
  - 전략 포지션 : 이동평균 교차, 모멘텀, RSI  (오늘 신호 → 내일 보유)
  - 백테스트   : 날마다 계좌 = 어제 계좌 × (1 + 포지션 × 주가수익률) × (1 − 거래비용 × 포지션 변화량)
  - 성과지표   : 누적수익률, CAGR, MDD, 샤프지수, 승률, 총 거래 횟수
"""

import math

TRADING_DAYS = 252


# ---------------------------------------------------------------------------
# 1) 전략 포지션 (prices: 가격 리스트, 돌려주는 값: 날짜별 0/1 리스트)
# ---------------------------------------------------------------------------
def _mean(values):
    return sum(values) / len(values)


def ma_cross_positions(prices, short_window=20, long_window=60):
    """
    이동평균 교차 : 단기 평균이 장기 평균을 아래→위로 뚫으면 매수, 위→아래로 뚫으면 매도
    t 일 종가로 판단한 결과는 t+1 일 포지션이 됨
    """
    n = len(prices)
    pos = [0] * n
    state, prev_above = 0, None
    for t in range(n):
        if t >= long_window - 1:
            above = _mean(prices[t - short_window + 1:t + 1]) > _mean(prices[t - long_window + 1:t + 1])
            if prev_above is not None:
                if above and not prev_above:
                    state = 1
                elif (not above) and prev_above:
                    state = 0
            prev_above = above
        if t + 1 < n:
            pos[t + 1] = state
    return pos


def momentum_positions(prices, lookback=120):
    """모멘텀 : 최근 N일 수익률 > 0 이면 보유, 아니면 현금"""
    n = len(prices)
    pos = [0] * n
    state = 0
    for t in range(n):
        if t >= lookback:
            state = 1 if prices[t] / prices[t - lookback] - 1 > 0 else 0
        if t + 1 < n:
            pos[t + 1] = state
    return pos


def rsi_values(prices, period=14):
    """
    RSI (와일더 방식 지수평균) : 평균 상승폭 = (1 − 1/n) × 어제 평균 + (1/n) × 오늘 상승폭
    둘 다 0 이면 50(중립), 하락이 0 이면 100
    """
    n = len(prices)
    out = [None] * n
    a = 1 / period
    avg_gain = avg_loss = None
    for t in range(1, n):
        change = prices[t] - prices[t - 1]
        gain, loss = max(change, 0.0), max(-change, 0.0)
        avg_gain = gain if avg_gain is None else (1 - a) * avg_gain + a * gain
        avg_loss = loss if avg_loss is None else (1 - a) * avg_loss + a * loss
        if t >= period:
            if avg_gain == 0 and avg_loss == 0:
                out[t] = 50.0
            elif avg_loss == 0:
                out[t] = 100.0
            else:
                out[t] = 100 - 100 / (1 + avg_gain / avg_loss)
    return out


def rsi_positions(prices, period=14, oversold=30, overbought=70):
    """RSI : 과매도 기준 아래면 매수, 과매수 기준 위면 매도, 그 사이는 유지"""
    rsi = rsi_values(prices, period)
    n = len(prices)
    pos = [0] * n
    state = 0
    for t in range(n):
        if rsi[t] is not None:
            if rsi[t] < oversold:
                state = 1
            elif rsi[t] > overbought:
                state = 0
        if t + 1 < n:
            pos[t + 1] = state
    return pos


POSITION_FUNCS = {"ma_cross": ma_cross_positions, "momentum": momentum_positions, "rsi": rsi_positions}


# ---------------------------------------------------------------------------
# 2) 백테스트 + 성과지표
# ---------------------------------------------------------------------------
def backtest(prices, positions, dates, cost_rate):
    """
    prices, positions, dates : 같은 길이의 리스트 (백테스트 기간만)
    돌려주는 값 : 성과지표 사전
    """
    n = len(prices)
    equity = []
    daily = []                 # 날마다의 전략 수익률 (첫날 포함)
    value, prev_pos = 1.0, 0
    for t in range(n):
        asset_r = 0.0 if t == 0 else prices[t] / prices[t - 1] - 1
        turnover = abs(positions[t] - prev_pos)
        new_value = value * (1 + positions[t] * asset_r) * (1 - cost_rate * turnover)
        daily.append(new_value / value - 1)
        value = new_value
        equity.append(value)
        prev_pos = positions[t]

    total = equity[-1] - 1
    years = (dates[-1] - dates[0]).days / 365.25
    cagr = (1 + total) ** (1 / years) - 1 if years > 0 and 1 + total > 0 else float("nan")

    peak, mdd = equity[0], 0.0
    for v in equity:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)

    r = daily[1:]                                    # 출발일 제외
    mean = sum(r) / len(r)
    var = sum((x - mean) ** 2 for x in r) / (len(r) - 1)
    std = math.sqrt(var)
    sharpe = mean / std * math.sqrt(TRADING_DAYS) if std > 1e-12 else float("nan")

    # 왕복 거래 : 보유가 시작된 날부터 끝난 날까지 + 매도한 날의 비용
    trades = []
    t = 0
    while t < n:
        if positions[t] > 0:
            start = t
            growth = 1.0
            while t < n and positions[t] > 0:
                growth *= 1 + daily[t]
                t += 1
            if t < n:                                # 매도한 날(포지션 0)의 비용까지 포함
                growth *= 1 + daily[t]
            trades.append(growth - 1)
        else:
            t += 1
    win_rate = sum(1 for x in trades if x > 0) / len(trades) if trades else float("nan")

    changes, prev = 0, 0
    for p in positions:
        if p != prev:
            changes += 1
        prev = p

    return {"누적수익률": total, "CAGR": cagr, "MDD": mdd, "샤프지수": sharpe,
            "승률": win_rate, "총 거래 횟수": changes, "equity": equity}
