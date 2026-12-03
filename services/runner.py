"""
services/runner.py : 백테스트 '전체 흐름'을 한 번에 실행하는 연결 담당
==========================================================================
흐름
  1. 주가 불러오기     (전략 계산용 '준비 기간'까지 조금 더 앞에서부터)
  2. 전략 실행         → 날짜별 포지션(1/0)
  3. 통화 환산         (선택 시: 달러 ↔ 원화, 환율 반영)
  4. 백테스트          → 전략 / Buy & Hold
  5. 벤치마크          → 지수를 같은 기간 Buy & Hold 한 것으로 비교
  6. 결과 정리         → 비교 곡선, 지표 표, 매수/매도 시점, 차트용 보조지표

[준비 기간(warm-up)이 왜 필요할까?]
  - 60일 이동평균은 데이터가 60일 쌓여야 계산됩니다.
  - 시작일부터 데이터를 받으면 처음 60일은 전략이 '아무것도 못 하고' 현금으로 있게 되어
    시작부터 보유하는 Buy & Hold 와 공정한 비교가 안 됩니다.
  - 그래서 시작일보다 앞선 데이터로 지표를 미리 계산해 두고, 성과는 시작일부터만 셉니다.
  - 시작일 이전 데이터만 쓰므로 미래 엿보기(look-ahead)와는 무관합니다.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

import config
from backtest import (
    BacktestResult, align_prices, compare_metrics, convert_currency,
    run_backtest, run_buy_and_hold,
)
from data.loader import check_price_quality, get_benchmark, get_price, get_usdkrw
from strategies import STRATEGIES, run_strategy
from strategies.rsi import calculate_rsi


class RunnerError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 '친절한' 오류"""


# ===========================================================================
# 1) 설정 상자 : 사이드바에서 고른 값들을 한데 묶음
# ===========================================================================
@dataclass(frozen=True)  # frozen=True : 만든 뒤 바꿀 수 없음 → '설정이 바뀌었는지' 비교하기 쉬움
class BacktestSettings:
    market: str                 # "US" 또는 "KR"
    ticker: str                 # 야후 티커 (예: AAPL, 005930.KS)
    name: str                   # 화면에 보일 종목 이름
    start: date
    end: date
    benchmarks: tuple           # 고른 벤치마크 이름들
    strategy: str               # 전략 key (예: "ma_cross")
    params: tuple               # (("short_window", 20), ("long_window", 60)) 형태
    cost_rate: float            # 거래비용률 (0.001 = 0.1%)
    currency: str               # 표시 통화 "KRW" 또는 "USD"
    convert_fx: bool            # 환율을 반영해 표시 통화로 환산할지
    execution_lag: int = 1      # 체결 시점: 1 = 신호가 나온 날 종가에 체결(기본)
                                #           2 = 하루 더 늦게, 다음 날 종가에 체결(보수적)

    @property
    def param_dict(self) -> dict:
        return dict(self.params)


# ===========================================================================
# 2) 결과 상자
# ===========================================================================
@dataclass
class RunOutput:
    settings: BacktestSettings
    strategy: BacktestResult            # 전략 결과
    buy_hold: BacktestResult            # 같은 종목 Buy & Hold
    benchmarks: dict                    # {이름: BacktestResult}
    curves: pd.DataFrame                # 출발선 1.0 으로 맞춘 비교 곡선
    metrics: pd.DataFrame               # 지표 비교 표 (행=지표, 열=전략/B&H/벤치마크)
    prices: pd.Series                   # 차트용 주가 (기간 안)
    price_currency: str                 # 주가 차트의 통화
    trade_points: pd.DataFrame          # 매수/매도 시점
    indicators: dict = field(default_factory=dict)   # 차트용 보조지표 (이동평균, RSI 등)
    warnings: list = field(default_factory=list)     # 실행은 됐지만 알려 줄 점
    converted: bool = False             # 실제로 환율 환산을 했는지
    data_source: str = ""
    full_prices: pd.Series | None = None    # 준비 기간까지 포함한 가격 (리스크 탭의 변동성 추정용)


# ===========================================================================
# 3) 도우미 함수들
# ===========================================================================
def native_currency(ticker: str) -> str:
    """티커가 원래 어떤 통화로 거래되는지 (한국 종목·지수 → KRW, 나머지 → USD)"""
    if ticker.endswith((".KS", ".KQ")) or ticker in config.KRW_INDEXES:
        return "KRW"
    return "USD"


def convert_to(prices: pd.Series, from_ccy: str, to_ccy: str, usdkrw: pd.Series | None) -> pd.Series:
    """가격을 다른 통화로 환산 (같은 통화면 그대로)"""
    if from_ccy == to_ccy:
        return prices
    if usdkrw is None:
        raise RunnerError("환율 데이터가 없어 통화 환산을 할 수 없습니다.")
    if from_ccy == "USD" and to_ccy == "KRW":
        return convert_currency(prices, usdkrw)        # 달러 × 환율 = 원화
    return convert_currency(prices, 1 / usdkrw)        # 원화 ÷ 환율 = 달러


def longest_window(params: dict) -> int:
    """전략 파라미터 중 가장 긴 기간 (예: 이동평균 20/60 → 60)"""
    windows = [int(v) for k, v in params.items() if k in ("short_window", "long_window", "lookback", "period")]
    return max(windows) if windows else 0


def warmup_trading_days(params: dict) -> int:
    """
    준비 기간 = 가장 긴 기간의 2배 + 여유 20일 (RSI 같은 지수평균이 안정되도록)
    단, 최소 config.MIN_WARMUP_DAYS (300거래일) — 이동평균 교차의 '마지막 교차'를 놓치지 않도록
    """
    return max(longest_window(params) * 2 + 20, config.MIN_WARMUP_DAYS)


def find_trade_points(position: pd.Series, prices: pd.Series) -> pd.DataFrame:
    """
    차트에 표시할 매수/매도 시점 찾기
    포지션은 '신호 다음 날'부터 1 이므로, 실제 주문은 그 전날 종가에 냈다고 보고 전날에 표시합니다.
    (예: 1/16 부터 보유 → 1/15 종가에 매수)
    """
    change = position.diff().fillna(position.iloc[0])
    rows = []
    for i, step in enumerate(change.values):
        if step == 0:
            continue
        signal_i = max(i - 1, 0)          # 주문을 낸 날 = 포지션이 바뀌기 전날
        rows.append({
            "date": prices.index[signal_i],
            "price": float(prices.iloc[signal_i]),
            "type": "매수" if step > 0 else "매도",
        })
    return pd.DataFrame(rows, columns=["date", "price", "type"])


# ===========================================================================
# 4) 전체 실행 (★)
# ===========================================================================
def run_pipeline(s: BacktestSettings) -> RunOutput:
    """사이드바 설정 → 백테스트 결과. 문제가 생기면 RunnerError(친절한 메시지)를 던짐"""
    # --- 0) 입력 검사 ---
    if s.start >= s.end:
        raise RunnerError("시작일은 종료일보다 앞이어야 합니다.")
    if (s.end - s.start).days < 30:
        raise RunnerError("기간이 너무 짧아요. 최소 1개월 이상으로 설정해 주세요.")
    if s.strategy not in STRATEGIES:
        raise RunnerError("전략을 선택해 주세요.")
    spec = STRATEGIES[s.strategy]
    params = s.param_dict
    warnings = []

    # --- 1) 주가 (준비 기간 포함) ---
    warmup_days = warmup_trading_days(params)
    fetch_start = s.start - timedelta(days=int(warmup_days * 1.5) + 10)  # 거래일 → 달력일 대략 환산
    price_result = get_price(s.ticker, fetch_start, s.end)
    if not price_result.ok:
        raise RunnerError(price_result.error)
    full_prices = price_result.data
    in_range = full_prices[full_prices.index >= pd.Timestamp(s.start)]
    if len(in_range) < 20:
        raise RunnerError(f"선택한 기간에 '{s.name}' 거래 데이터가 너무 적습니다 ({len(in_range)}일). 기간을 늘려 주세요.")
    # 시작일 이전 '거래일 수'가 전략의 가장 긴 기간보다 짧으면, 초반에는 지표 계산이 안 돼 현금으로 대기
    days_before_start = int((full_prices.index < pd.Timestamp(s.start)).sum())
    if days_before_start < longest_window(params):
        warnings.append(
            f"시작일 이전 데이터가 {days_before_start}거래일뿐이라(필요: {longest_window(params)}일) "
            "초반에는 전략이 현금으로 대기해요. 상장한 지 오래되지 않은 종목일 수 있어요."
        )
    # 데이터 품질 검사 (액면분할 미반영, 백업 데이터 사용 등)
    warnings.extend(check_price_quality(in_range, s.ticker, price_result.source))

    # --- 2) 전략 → 포지션 (원래 통화 가격으로 판단) ---
    try:
        position_full = run_strategy(s.strategy, full_prices, **params)
    except ValueError as error:
        raise RunnerError(f"전략 설정을 확인해 주세요: {error}") from error
    # 보수적 체결: 전략이 이미 하루 미뤄 둔 포지션을 하루 더 미룸
    #   기본(1) : 오늘 종가로 신호 확인 → 오늘 종가에 주문 (장 마감 동시호가 주문을 가정)
    #   보수(2) : 오늘 종가로 신호 확인 → 내일 종가에 주문 (현실에서 확실히 가능한 방식)
    if s.execution_lag > 1:
        position_full = position_full.shift(s.execution_lag - 1).fillna(0).astype(int)

    # --- 3) 통화 환산 ---
    stock_ccy = native_currency(s.ticker)
    bench_tickers = [config.BENCHMARKS[b] for b in s.benchmarks]
    needs_fx = s.convert_fx and any(
        native_currency(t) != s.currency for t in [s.ticker, *bench_tickers]
    )
    usdkrw = None
    converted = False
    if needs_fx:
        fx_result = get_usdkrw(fetch_start, s.end)
        if fx_result.ok:
            usdkrw = fx_result.data
            converted = True
        else:
            warnings.append(f"환율을 불러오지 못해 환산 없이 계산했습니다. ({fx_result.error})")

    if converted and stock_ccy != s.currency:
        chart_full = convert_to(full_prices, stock_ccy, s.currency, usdkrw)
        price_currency = s.currency
    else:
        chart_full = full_prices
        price_currency = stock_ccy
        if stock_ccy != s.currency:
            # 예: 미국 주식을 '원화'로 표시하지만 환산은 안 한 경우 → 수익률은 달러 기준
            warnings.append(
                f"환율 미반영: 수익률은 {config.CURRENCY_NAMES[stock_ccy]} 기준으로 계산했고 "
                f"금액만 {config.CURRENCY_NAMES[s.currency]}로 표시했어요. "
                f"환율 변동까지 반영하려면 '{'원화' if s.currency == 'KRW' else '달러'} 기준 환산'을 체크하세요."
            )
    bt_prices = chart_full[chart_full.index >= pd.Timestamp(s.start)]
    position = position_full.reindex(bt_prices.index).ffill().fillna(0)

    # --- 4) 백테스트 ---
    capital = config.INITIAL_CAPITAL_BY_CURRENCY[s.currency]
    strategy_result = run_backtest(bt_prices, position, cost_rate=s.cost_rate,
                                   initial_capital=capital, name=f"전략 ({spec.name})")
    buy_hold = run_buy_and_hold(bt_prices, cost_rate=s.cost_rate,
                                initial_capital=capital, name=f"Buy & Hold ({s.name})")

    # --- 5) 벤치마크 (지수는 직접 거래할 수 없으므로 거래비용 0 으로 계산) ---
    bench_results = {}
    for bench_name in s.benchmarks:
        bench = get_benchmark(bench_name, s.start, s.end)
        if not bench.ok:
            warnings.append(f"벤치마크 '{bench_name}'를 불러오지 못했습니다: {bench.error}")
            continue
        series = bench.data
        b_ccy = native_currency(config.BENCHMARKS[bench_name])
        if converted and b_ccy != s.currency:
            series = convert_to(series, b_ccy, s.currency, usdkrw)
        bench_results[bench_name] = run_buy_and_hold(series, cost_rate=0, initial_capital=capital, name=bench_name)

    # --- 6) 결과 정리 ---
    # 비교 곡선 : '처음 투자금 대비 몇 배'로 통일
    #   첫날 매수 비용까지 보이도록 '비용을 뺀 첫날 금액'이 아니라 '처음 투자금'으로 나눔 (예: 0.999 에서 출발)
    curve_inputs = {strategy_result.name: strategy_result.equity / capital,
                    buy_hold.name: buy_hold.equity / capital}
    curve_inputs.update({name: r.equity / capital for name, r in bench_results.items()})
    curves = align_prices(curve_inputs)    # 한국·미국 휴장일 차이 정렬 (쉬는 날은 직전 값 유지)
    # 정렬 때문에 출발일이 하루 이틀 늦어진 곡선은 그날 값으로 다시 맞춰 같은 출발선에 세움
    for name in curves.columns:
        if curves.index[0] != curve_inputs[name].index[0]:
            curves[name] = curves[name] / curves[name].iloc[0]
    metrics = compare_metrics([strategy_result, buy_hold, *bench_results.values()])

    # 차트용 보조지표
    indicators = {}
    if s.strategy == "ma_cross":
        for key in ("short_window", "long_window"):
            window = int(params[key])
            ma = chart_full.rolling(window).mean()
            indicators[f"{window}일 이동평균"] = ma[ma.index >= pd.Timestamp(s.start)]
    if s.strategy == "rsi":
        rsi = calculate_rsi(full_prices, int(params["period"]))
        indicators["RSI"] = rsi[rsi.index >= pd.Timestamp(s.start)]

    return RunOutput(
        settings=s,
        strategy=strategy_result,
        buy_hold=buy_hold,
        benchmarks=bench_results,
        curves=curves,
        metrics=metrics,
        prices=bt_prices,
        price_currency=price_currency,
        trade_points=find_trade_points(strategy_result.position, bt_prices),
        indicators=indicators,
        warnings=warnings,
        converted=converted,
        data_source=price_result.source or "",
        full_prices=chart_full,
    )
