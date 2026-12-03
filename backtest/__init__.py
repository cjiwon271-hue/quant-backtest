"""
backtest 폴더 : 전략대로 과거에 투자했다면 어땠을지 '계산'하는 일을 담당합니다.
    engine.py  → 일별 수익률, 거래비용, 누적수익률, Buy & Hold, 날짜 정렬, 환율 환산
    metrics.py → 누적수익률, CAGR, MDD, 변동성, 샤프지수, 승률, 거래 횟수

사용 예
    from strategies import run_strategy
    from backtest import run_backtest, run_buy_and_hold, compare_metrics

    position = run_strategy("ma_cross", prices)
    strategy = run_backtest(prices, position, market="KR")   # 한국 거래비용 0.25%
    benchmark = run_buy_and_hold(prices, market="KR")
    table = compare_metrics([strategy, benchmark])
"""

from backtest.engine import (
    BacktestResult,
    align_curves,
    align_prices,
    convert_currency,
    get_cost_rate,
    run_backtest,
    run_buy_and_hold,
)
from backtest.metrics import compare_metrics, compute_metrics, drawdown_series, format_metric

__all__ = [
    "BacktestResult", "run_backtest", "run_buy_and_hold", "get_cost_rate",
    "align_prices", "align_curves", "convert_currency",
    "compute_metrics", "compare_metrics", "drawdown_series", "format_metric",
]
