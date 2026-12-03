"""
services/validation.py : 과최적화 검증 (학습 구간 / 검증 구간 분리 + 파라미터 민감도)
==========================================================================
과최적화(Overfitting)란?
  - 시험 문제를 미리 보고 답만 외운 학생과 같습니다. 그 시험(과거)에서는 100점이지만
    새 시험(미래)에서는 점수가 뚝 떨어지죠.
  - 백테스트에서 파라미터를 이리저리 바꿔 '과거에 가장 잘 맞는 숫자'를 찾으면 똑같은 일이 생깁니다.

검증 방법 (퀀트 실무의 기본기)
  1. 기간을 앞쪽 '학습 구간'(예: 70%)과 뒤쪽 '검증 구간'(30%)으로 나눕니다.
  2. 학습 구간에서만 여러 파라미터 조합을 시험해 가장 좋은 조합을 고릅니다.
     → 이때 검증 구간의 데이터는 절대 보지 않습니다.
  3. 고른 조합을 '한 번도 본 적 없는' 검증 구간에 적용해 성과를 확인합니다.
     → 학습 때만큼 잘 나오면 믿을 만한 전략, 크게 떨어지면 과최적화 의심.
  4. 민감도 히트맵 : 조합마다 성과를 색으로 칠한 지도.
     → 좋은 색이 '넓은 지역'에 퍼져 있으면 견고한 전략,
        '한 칸'만 튀면 우연히 맞은 숫자일 가능성이 큽니다.

미래 엿보기 방지
  - 검증 구간의 포지션도 '그날 이전 데이터'로만 계산됩니다 (전략 함수의 shift(1) 그대로).
  - 최적 조합 선택에는 학습 구간 성과만 사용합니다.
"""

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

import config
from backtest import run_backtest, run_buy_and_hold
from backtest.metrics import cagr, max_drawdown, sharpe_ratio
from data.loader import check_price_quality, get_price
from services.runner import BacktestSettings, RunnerError
from strategies import STRATEGIES, run_strategy

# ---------------------------------------------------------------------------
# 1) 전략별로 '어떤 파라미터를 어떤 값들로' 시험할지 (격자 = grid)
#    x, y 두 개면 히트맵(2차원), x 하나면 막대그래프(1차원)
#    새 전략을 추가하면 여기에도 한 줄 추가하면 됩니다.
# ---------------------------------------------------------------------------
GRIDS = {
    "ma_cross": {
        "x": ("short_window", [5, 10, 15, 20, 30, 40, 50]),
        "y": ("long_window", [40, 60, 80, 100, 120, 150, 200]),
    },
    "momentum": {
        "x": ("lookback", [20, 40, 60, 90, 120, 150, 200, 250]),
    },
    "rsi": {
        "x": ("oversold", [20, 25, 30, 35, 40]),
        "y": ("overbought", [60, 65, 70, 75, 80]),
    },
}

# 최적 조합을 고를 때 기준이 되는 지표
OPTIMIZE_METRICS = {
    "샤프지수": sharpe_ratio,   # 위험 대비 수익 (실무에서 가장 많이 쓰는 기준)
    "CAGR": cagr,              # 연평균 수익률
}

WINDOW_PARAMS = ("short_window", "long_window", "lookback", "period")


# ---------------------------------------------------------------------------
# 2) 결과 상자
# ---------------------------------------------------------------------------
@dataclass
class ValidationOutput:
    settings: BacktestSettings
    metric_name: str
    train_ratio: float
    split_date: pd.Timestamp            # 검증 구간이 시작되는 날
    train_range: tuple                  # (학습 시작일, 학습 종료일)
    test_range: tuple                   # (검증 시작일, 검증 종료일)
    x_name: str
    x_label: str
    y_name: str | None
    y_label: str | None
    grid_train: pd.DataFrame            # 학습 구간 성과 (행=y 값, 열=x 값). 1차원이면 행 1개
    grid_test: pd.DataFrame             # 검증 구간 성과 (같은 모양)
    best_params: dict                   # 학습 구간 최고 조합
    current_params: dict                # 사이드바에서 고른 조합
    summary: pd.DataFrame               # 학습/검증 성과 비교 표
    curves: pd.DataFrame                # 전체 기간 곡선 (학습 최고 조합 / 현재 설정 / Buy & Hold)
    rank_corr: float                    # 학습 성과 순위 vs 검증 성과 순위의 상관 (-1 ~ 1)
    retention: float                    # 검증 성과 ÷ 학습 성과 (성과 유지율)
    risk_level: str                     # "낮음" / "보통" / "높음"
    risk_message: str
    n_combos: int
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# 3) 도우미
# ---------------------------------------------------------------------------
def _label(strategy: str, param: str) -> str:
    """파라미터 이름 → 화면용 이름 (등록부의 label 사용)"""
    for p in STRATEGIES[strategy].params:
        if p.name == param:
            return p.label
    return param


def _params_text(strategy: str, params: dict) -> str:
    """예) {'short_window': 10, 'long_window': 80} → '10 / 80'"""
    grid = GRIDS[strategy]
    keys = [grid["x"][0]] + ([grid["y"][0]] if "y" in grid else [])
    return " / ".join(str(params[k]) for k in keys)


def _segment_metrics(returns: pd.Series) -> dict:
    """한 구간의 핵심 지표"""
    return {"CAGR": cagr(returns), "샤프지수": sharpe_ratio(returns), "MDD": max_drawdown(returns)}


def _rank_corr(a: pd.Series, b: pd.Series) -> float:
    """
    순위 상관계수 (스피어만) : 두 성적표의 '등수'가 얼마나 비슷한지 (-1 ~ 1)
    1 에 가까우면 → 학습 때 잘한 조합이 검증 때도 잘함 (견고)
    0 근처면     → 학습 등수와 검증 등수가 무관 (학습 결과를 믿기 어려움)
    """
    both = pd.concat([a, b], axis=1).dropna()
    if len(both) < 3:
        return float("nan")
    return float(both.iloc[:, 0].rank().corr(both.iloc[:, 1].rank()))


def _judge_risk(train_best: float, test_best: float, rank_corr: float, metric_name: str,
                positive_share: float | None = None):
    """
    학습 → 검증 성과 변화를 보고 과최적화 위험을 판정
      - 성과 유지율 = 검증 성과 ÷ 학습 성과 (최고 조합 기준)
      - 순위 상관   = 학습 등수와 검증 등수가 비슷한지 (전체 조합 기준)
    둘 중 하나라도 나쁘면 위험을 높게 봅니다.
    예외: 순위는 뒤섞였지만 검증 구간에서 대부분의 조합(positive_share ≥ 70%)이 플러스라면
          '숫자를 잘못 고른' 게 아니라 '어떤 숫자를 골라도 비슷한' 경우 → 보통으로 봅니다.
    돌려주는 값: (유지율, 위험 등급, 설명 문장)
    """
    if not (np.isfinite(train_best) and np.isfinite(test_best)) or train_best <= 0:
        return float("nan"), "판단 어려움", (
            "학습 구간에서도 성과가 0 이하라 과최적화 여부를 판단하기 어려워요. "
            "이 종목·기간에는 전략 자체가 잘 맞지 않아요."
        )
    retention = test_best / train_best
    corr_ok = np.isfinite(rank_corr)

    # 이유 1 : 최고 조합의 성과가 어떻게 변했나
    if test_best <= 0:
        reasons = [f"학습 구간 최고 조합의 {metric_name}가 검증 구간에서 0 이하로 뒤집혔어요."]
    elif retention >= 1:
        reasons = [f"학습 구간 최고 조합이 검증 구간에서 오히려 더 좋았어요 (유지율 {retention:.0%})."]
    else:
        reasons = [f"학습 구간 최고 조합의 {metric_name}가 검증 구간에서 {retention:.0%} 수준으로 유지됐어요."]

    # 이유 2 : 조합들의 등수가 유지됐나
    first_is_good = test_best > 0 and retention >= 0.5
    if corr_ok and rank_corr < 0.2:
        joiner = "그런데" if first_is_good else "또한"   # 앞 문장이 좋은 소식이면 '그런데', 나쁜 소식이면 '또한'
        reasons.append(f"{joiner} 학습 때 잘한 조합과 검증 때 잘한 조합이 거의 달라요 (순위 상관 {round(rank_corr, 2) + 0.0:.2f}) "
                       "→ 최고 조합이 우연히 맞았을 수 있어요.")
    elif corr_ok:
        reasons.append(f"조합들의 성과 순위도 비슷하게 유지됐어요 (순위 상관 {round(rank_corr, 2) + 0.0:.2f}).")

    broad = positive_share is not None and positive_share >= 0.7
    if retention >= 0.8 and test_best > 0 and corr_ok and rank_corr < 0.2 and broad:
        reasons[-1] = (f"학습 때와 검증 때의 조합 순위는 뒤섞였지만 (순위 상관 {round(rank_corr, 2) + 0.0:.2f}), "
                       f"검증 구간에서도 조합의 {positive_share:.0%}가 플러스예요.")
        level, advice = "보통", ("특정 숫자가 특별한 게 아니라 이 기간에 전략 자체가 통한 거예요. "
                                 "'최고 숫자'를 고르는 의미는 작으니 무난한 중간값을 쓰는 게 좋아요.")
    elif retention < 0.5 or (corr_ok and rank_corr < 0.2):
        level, advice = "높음", "과거에만 잘 맞는 숫자를 골랐을 가능성이 높아요."
    elif retention < 0.8 or (corr_ok and rank_corr < 0.5):
        level, advice = "보통", "어느 정도 통하지만 다른 종목·기간에서도 확인해 보세요."
    else:
        level, advice = "낮음", "처음 보는 기간에도 비슷하게 동작해서 비교적 믿을 만해요."
    return retention, level, " ".join(reasons + [advice])


# ---------------------------------------------------------------------------
# 4) 검증 실행 (★)
# ---------------------------------------------------------------------------
def run_validation(s: BacktestSettings, train_ratio: float = 0.7, metric_name: str = "샤프지수") -> ValidationOutput:
    """사이드바 설정 + 학습 비율 + 기준 지표 → 과최적화 검증 결과"""
    if s.strategy not in GRIDS:
        raise RunnerError("이 전략은 아직 과최적화 검증을 지원하지 않아요.")
    if not 0.5 <= train_ratio <= 0.9:
        raise RunnerError("학습 구간 비율은 50% ~ 90% 사이로 정해 주세요.")
    metric_func = OPTIMIZE_METRICS[metric_name]
    grid = GRIDS[s.strategy]
    x_name, x_values = grid["x"]
    y_name, y_values = grid.get("y", (None, ["-"]))   # 1차원이면 행 이름을 "-" 하나로
    base = s.param_dict

    # --- 1) 데이터: 시험할 조합 중 가장 긴 기간까지 고려해 준비 기간 확보 ---
    windows = [int(v) for k, v in base.items() if k in WINDOW_PARAMS]
    for name, values in [(x_name, x_values), (y_name, y_values)]:
        if name in WINDOW_PARAMS:
            windows += [int(v) for v in values]
    warmup = max(max(windows) * 2 + 20, config.MIN_WARMUP_DAYS)   # 최소 300거래일 (탭 간 결과 일치)
    fetch_start = s.start - timedelta(days=int(warmup * 1.5) + 10)
    loaded = get_price(s.ticker, fetch_start, s.end)
    if not loaded.ok:
        raise RunnerError(loaded.error)
    prices = loaded.data
    in_range = prices[prices.index >= pd.Timestamp(s.start)]
    if len(in_range) < 250:
        raise RunnerError(
            f"검증하려면 기간이 최소 1년(약 250거래일)은 필요해요. 지금은 {len(in_range)}거래일이에요. 시작일을 앞당겨 주세요."
        )

    # --- 2) 학습 / 검증 구간 나누기 (거래일 수 기준) ---
    split = int(len(in_range) * train_ratio)
    train_idx, test_idx = in_range.index[:split], in_range.index[split:]
    split_date = test_idx[0]

    def evaluate(params: dict):
        """조합 하나를 학습·검증 구간에서 각각 백테스트"""
        position = run_strategy(s.strategy, prices, **params)
        if s.execution_lag > 1:
            position = position.shift(s.execution_lag - 1).fillna(0)
        train = run_backtest(prices.loc[train_idx], position.reindex(train_idx), cost_rate=s.cost_rate, initial_capital=1)
        test = run_backtest(prices.loc[test_idx], position.reindex(test_idx), cost_rate=s.cost_rate, initial_capital=1)
        return train, test, position

    # --- 3) 모든 조합 시험 ---
    grid_train = pd.DataFrame(np.nan, index=y_values, columns=x_values, dtype=float)
    grid_test = grid_train.copy()
    for y in y_values:
        for x in x_values:
            params = {**base, x_name: x}
            if y_name:
                params[y_name] = y
            try:
                train, test, _ = evaluate(params)
            except ValueError:
                continue                     # 예: 단기 ≥ 장기 같은 불가능한 조합은 빈칸
            grid_train.loc[y, x] = metric_func(train.returns)
            grid_test.loc[y, x] = metric_func(test.returns)

    if grid_train.isna().all().all():
        raise RunnerError("시험할 수 있는 파라미터 조합이 없어요. 기간을 늘려 보세요.")

    # --- 4) 학습 구간 최고 조합 (검증 구간 성과는 보지 않고 고름!) ---
    best_y, best_x = grid_train.stack().idxmax()
    best_params = {**base, x_name: int(best_x)}       # numpy 정수 → 일반 정수 (화면 표시용)
    if y_name:
        best_params[y_name] = int(best_y)

    # --- 5) 비교 표: 학습 최고 조합 / 현재 설정 / Buy & Hold ---
    rows = {}
    curves = {}
    candidates = [(f"학습 최고 조합 ({_params_text(s.strategy, best_params)})", best_params),
                  (f"현재 설정 ({_params_text(s.strategy, base)})", base)]
    for name, params in candidates:
        if name in rows:
            continue
        train, test, position = evaluate(params)
        rows[name] = {**{f"학습 {k}": v for k, v in _segment_metrics(train.returns).items()},
                      **{f"검증 {k}": v for k, v in _segment_metrics(test.returns).items()}}
        full = run_backtest(in_range, position.reindex(in_range.index), cost_rate=s.cost_rate, initial_capital=1)
        curves[name] = full.equity
    bh_train = run_buy_and_hold(prices.loc[train_idx], cost_rate=s.cost_rate, initial_capital=1)
    bh_test = run_buy_and_hold(prices.loc[test_idx], cost_rate=s.cost_rate, initial_capital=1)
    rows["Buy & Hold"] = {**{f"학습 {k}": v for k, v in _segment_metrics(bh_train.returns).items()},
                          **{f"검증 {k}": v for k, v in _segment_metrics(bh_test.returns).items()}}
    curves["Buy & Hold"] = run_buy_and_hold(in_range, cost_rate=s.cost_rate, initial_capital=1).equity
    summary = pd.DataFrame(rows)

    # --- 6) 견고성 판정 ---
    rank_corr = _rank_corr(grid_train.stack(), grid_test.stack())
    train_best = grid_train.loc[best_y, best_x]
    test_best = grid_test.loc[best_y, best_x]
    test_values = grid_test.stack().dropna()
    positive_share = float((test_values > 0).mean()) if len(test_values) else None
    retention, level, message = _judge_risk(train_best, test_best, rank_corr, metric_name, positive_share)

    return ValidationOutput(
        settings=s,
        metric_name=metric_name,
        train_ratio=train_ratio,
        split_date=split_date,
        train_range=(train_idx[0], train_idx[-1]),
        test_range=(test_idx[0], test_idx[-1]),
        x_name=x_name,
        x_label=_label(s.strategy, x_name),
        y_name=y_name,
        y_label=_label(s.strategy, y_name) if y_name else None,
        grid_train=grid_train,
        grid_test=grid_test,
        best_params=best_params,
        current_params=dict(base),
        summary=summary,
        curves=pd.DataFrame(curves),
        rank_corr=rank_corr,
        retention=retention,
        risk_level=level,
        risk_message=message,
        n_combos=int(grid_train.notna().sum().sum()),
        warnings=check_price_quality(in_range, s.ticker, loaded.source),
    )
