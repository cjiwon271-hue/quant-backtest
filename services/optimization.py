"""
services/optimization.py : 워크포워드 분석 + 시장 간 최적 파라미터 비교
==========================================================================
1) 워크포워드 분석 (Walk-forward Analysis)
   - '학습/검증 분리'를 한 번만 하는 대신, 시간을 따라 여러 번 반복합니다.
       [학습 3년] → [실전 6개월]
              [학습 3년] → [실전 6개월]
                     [학습 3년] → [실전 6개월] ...
   - 매번 '그 시점까지의 과거'로만 최적 파라미터를 다시 고르고, 다음 6개월에 적용합니다.
   - 실전 6개월 구간들을 이어 붙인 성과 = 실제로 이 방법을 따라 투자했다면 얻었을 성과.
   - 비교 대상
       · 고정 (현재 설정)        : 처음부터 끝까지 같은 숫자를 쓴 경우
       · 사후 최적 (미래를 본 경우) : 전체 기간 결과를 미리 보고 고른 '반칙' 숫자
         → 워크포워드와의 차이가 곧 '과최적화로 부풀려진 성과'의 크기
       · Buy & Hold

2) 시장 비교 (예: 나스닥 vs 코스피)
   - 같은 전략 · 같은 파라미터 격자를 두 시장 지수에 각각 적용해 최적 파라미터를 비교합니다.
   - 한 시장의 최적 숫자를 다른 시장에 그대로 옮겨 써도 되는지(이식성) 확인합니다.
   - 지수는 직접 살 수 없으므로 'ETF 로 거래한다'고 가정하고 각 시장 기본 거래비용을 적용합니다.
"""

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

import config
from backtest import compare_metrics, get_cost_rate, run_backtest, run_buy_and_hold
from data.loader import check_price_quality, get_price
from services.runner import BacktestSettings, RunnerError
from services.validation import GRIDS, OPTIMIZE_METRICS, WINDOW_PARAMS, _label, _params_text, _rank_corr
from strategies import run_strategy

TRADING_DAYS = config.TRADING_DAYS_PER_YEAR


# ===========================================================================
# 공통 도우미
# ===========================================================================
def _grid_axes(strategy: str):
    """전략의 격자 축 정보: (x 이름, x 값들, y 이름 또는 None, y 값들)"""
    grid = GRIDS[strategy]
    x_name, x_values = grid["x"]
    y_name, y_values = grid.get("y", (None, ["-"]))
    return x_name, x_values, y_name, y_values


def _combos(strategy: str, base: dict):
    """격자의 모든 (x, y, 파라미터) 조합을 하나씩 돌려줌"""
    x_name, x_values, y_name, y_values = _grid_axes(strategy)
    for y in y_values:
        for x in x_values:
            params = {**base, x_name: x}
            if y_name:
                params[y_name] = y
            yield x, y, params


def _load_with_warmup(ticker: str, s: BacktestSettings):
    """격자 중 가장 긴 기간까지 고려한 준비 기간을 붙여서 가격을 불러옴"""
    x_name, x_values, y_name, y_values = _grid_axes(s.strategy)
    windows = [int(v) for k, v in s.param_dict.items() if k in WINDOW_PARAMS]
    for name, values in [(x_name, x_values), (y_name, y_values)]:
        if name in WINDOW_PARAMS:
            windows += [int(v) for v in values]
    warmup = max(max(windows) * 2 + 20, config.MIN_WARMUP_DAYS)   # 최소 300거래일 (탭 간 결과 일치)
    loaded = get_price(ticker, s.start - timedelta(days=int(warmup * 1.5) + 10), s.end)
    if not loaded.ok:
        raise RunnerError(loaded.error)
    prices = loaded.data
    return prices, prices[prices.index >= pd.Timestamp(s.start)], loaded.source


def _position(s: BacktestSettings, prices: pd.Series, params: dict) -> pd.Series:
    """파라미터 하나로 포지션 계산 (보수적 체결 설정 반영)"""
    position = run_strategy(s.strategy, prices, **params)
    if s.execution_lag > 1:
        position = position.shift(s.execution_lag - 1).fillna(0)
    return position


def _to_int_params(params: dict) -> dict:
    """numpy 정수 → 일반 정수 (화면 표시용)"""
    return {k: (int(v) if isinstance(v, (np.integer, int)) else v) for k, v in params.items()}


# ===========================================================================
# 1) 워크포워드 분석
# ===========================================================================
@dataclass
class WalkForwardOutput:
    settings: BacktestSettings
    metric_name: str
    train_days: int
    test_days: int
    folds: pd.DataFrame          # 회차별 기록 (학습 기간, 실전 기간, 고른 파라미터, 학습/실전 성과)
    curves: pd.DataFrame         # 실전 구간 누적 곡선 (워크포워드 / 고정 / 사후 최적 / Buy & Hold)
    metrics: pd.DataFrame        # 위 4가지의 지표 표
    param_path: pd.DataFrame     # 회차마다 고른 파라미터의 변화 (날짜별)
    x_label: str
    y_label: str | None
    efficiency: float            # 워크포워드 효율 = 실전 평균 성과 ÷ 학습 평균 성과
    n_unique: int                # 서로 다른 파라미터가 몇 번 골라졌나
    message: str
    warnings: list = field(default_factory=list)


def run_walk_forward(s: BacktestSettings, train_years: float = 3, test_months: int = 6,
                     metric_name: str = "샤프지수") -> WalkForwardOutput:
    """
    train_years : 학습 창 길이 (년). 예) 3 → 매번 직전 3년으로 최적화
    test_months : 실전 창 길이 (개월). 예) 6 → 고른 숫자를 다음 6개월 동안 사용, 그 뒤 다시 최적화
    """
    if s.strategy not in GRIDS:
        raise RunnerError("이 전략은 아직 최적화를 지원하지 않아요.")
    metric = OPTIMIZE_METRICS[metric_name]
    train_days = int(round(train_years * TRADING_DAYS))
    test_days = int(round(test_months * TRADING_DAYS / 12))
    prices, in_range, source = _load_with_warmup(s.ticker, s)
    need = train_days + test_days * 2
    if len(in_range) < need:
        raise RunnerError(
            f"워크포워드에는 최소 {need / TRADING_DAYS:.1f}년(학습 {train_years}년 + 실전 {test_months}개월 × 2회)이 필요해요. "
            f"지금 기간은 약 {len(in_range) / TRADING_DAYS:.1f}년이에요. 시작일을 앞당기거나 학습 기간을 줄여 주세요."
        )
    idx = in_range.index

    # --- 1) 모든 조합의 일별 수익률을 한 번에 계산해 둠 (회차마다 다시 계산하지 않도록) ---
    combos = []
    for x, y, params in _combos(s.strategy, s.param_dict):
        try:
            pos = _position(s, prices, params)
        except ValueError:
            continue                                      # 불가능한 조합 (단기 ≥ 장기 등)
        returns = run_backtest(in_range, pos.reindex(idx), cost_rate=s.cost_rate, initial_capital=1).returns
        combos.append({"x": x, "y": y, "params": params, "position": pos, "returns": returns})
    if not combos:
        raise RunnerError("시험할 수 있는 파라미터 조합이 없어요.")

    # --- 2) 앞으로 굴려 가며 회차마다 최적화 ---
    rows, segments, path = [], [], []
    start = train_days
    while start < len(idx):
        train_idx = idx[start - train_days:start]            # 직전 N년 (과거만!)
        test_idx = idx[start:start + test_days]              # 그다음 M개월 (미래)
        scores = [metric(c["returns"].loc[train_idx]) for c in combos]
        scores = [sc if np.isfinite(sc) else -np.inf for sc in scores]
        best = combos[int(np.argmax(scores))]
        test_score = metric(best["returns"].loc[test_idx]) if len(test_idx) > 5 else np.nan
        rows.append({
            "회차": len(rows) + 1,
            "학습 기간": f"{train_idx[0]:%Y-%m-%d} ~ {train_idx[-1]:%Y-%m-%d}",
            "실전 기간": f"{test_idx[0]:%Y-%m-%d} ~ {test_idx[-1]:%Y-%m-%d}",
            "고른 파라미터": _params_text(s.strategy, best["params"]),
            f"학습 {metric_name}": max(scores),
            f"실전 {metric_name}": test_score,
            "실전 수익률": float((1 + best["returns"].loc[test_idx]).prod() - 1),
        })
        segments.append(best["position"].reindex(test_idx))
        path.append({"date": test_idx[0], "x": best["x"], "y": best["y"]})
        start += test_days

    # --- 3) 실전 구간들을 이어 붙여 하나의 포지션으로 → 백테스트 (파라미터가 바뀌는 날의 거래비용도 반영) ---
    oos_idx = idx[train_days:]
    wf_position = pd.concat(segments).reindex(oos_idx).fillna(0)
    oos_prices = in_range.loc[oos_idx]
    wf = run_backtest(oos_prices, wf_position, cost_rate=s.cost_rate, initial_capital=1, name="워크포워드")
    fixed = run_backtest(oos_prices, _position(s, prices, s.param_dict).reindex(oos_idx),
                         cost_rate=s.cost_rate, initial_capital=1,
                         name=f"고정 (현재 설정 {_params_text(s.strategy, s.param_dict)})")
    # '반칙' 기준: 실전 구간 전체 결과를 미리 보고 고른 최고 조합
    hindsight_scores = [metric(c["returns"].loc[oos_idx]) for c in combos]
    hindsight_scores = [sc if np.isfinite(sc) else -np.inf for sc in hindsight_scores]
    hs = combos[int(np.argmax(hindsight_scores))]
    hindsight = run_backtest(oos_prices, hs["position"].reindex(oos_idx), cost_rate=s.cost_rate, initial_capital=1,
                             name=f"사후 최적 ({_params_text(s.strategy, hs['params'])}, 미래를 본 경우)")
    bh = run_buy_and_hold(oos_prices, cost_rate=s.cost_rate, initial_capital=1, name="Buy & Hold")

    results = [wf, fixed, hindsight, bh]
    metrics = compare_metrics(results).loc[["누적수익률", "CAGR", "MDD", "샤프지수", "총 거래 횟수"]]
    curves = pd.DataFrame({r.name: r.equity for r in results})

    # --- 4) 해석 지표 ---
    folds = pd.DataFrame(rows)
    train_mean = folds[f"학습 {metric_name}"].replace(-np.inf, np.nan).mean()
    test_mean = folds[f"실전 {metric_name}"].mean()
    efficiency = float(test_mean / train_mean) if np.isfinite(train_mean) and train_mean > 0 else float("nan")
    n_unique = int(folds["고른 파라미터"].nunique())
    message = _walk_forward_message(metrics, wf.name, fixed.name, hindsight.name, efficiency, n_unique, len(folds))

    x_name, _, y_name, _ = _grid_axes(s.strategy)
    path_df = pd.DataFrame(path).set_index("date")
    return WalkForwardOutput(
        settings=s, metric_name=metric_name, train_days=train_days, test_days=test_days,
        folds=folds, curves=curves, metrics=metrics, param_path=path_df,
        x_label=_label(s.strategy, x_name), y_label=_label(s.strategy, y_name) if y_name else None,
        efficiency=efficiency, n_unique=n_unique, message=message,
        warnings=check_price_quality(in_range, s.ticker, source),
    )


def _walk_forward_message(metrics, wf_name, fixed_name, hs_name, efficiency, n_unique, n_folds) -> str:
    """워크포워드 결과 해석 문장"""
    sharpe = metrics.loc["샤프지수"]
    parts = []
    if np.isfinite(efficiency):
        if efficiency >= 0.5:
            parts.append(f"워크포워드 효율 {efficiency:.0%} → 학습 때 성과의 절반 이상이 실전에서도 나왔어요 (보통 50% 이상이면 양호).")
        elif efficiency < 0:
            parts.append(f"워크포워드 효율 {efficiency:.0%} → 학습 구간에서는 좋았던 숫자가 실전 구간에서는 평균적으로 "
                         "오히려 마이너스였어요. 강한 과최적화 신호예요.")
        else:
            parts.append(f"워크포워드 효율 {efficiency:.0%} → 학습 때 성과가 실전에서 많이 줄었어요 (50% 미만은 과최적화 신호).")
    gap = sharpe[hs_name] - sharpe[wf_name]
    if np.isfinite(gap):
        parts.append(f"미래를 미리 본 '사후 최적'과 워크포워드의 샤프지수 차이는 {gap:.2f}예요. "
                     "이 차이만큼은 백테스트에서 숫자를 고르며 부풀려지기 쉬운 성과예요.")
    if np.isfinite(sharpe[wf_name]) and np.isfinite(sharpe[fixed_name]):
        if sharpe[wf_name] > sharpe[fixed_name]:
            parts.append("주기적으로 다시 최적화한 쪽이 숫자를 고정한 쪽보다 나았어요.")
        else:
            parts.append("숫자를 고정한 쪽이 다시 최적화한 쪽보다 나았어요 → 잦은 최적화가 오히려 독이 될 수 있어요.")
    parts.append(f"{n_folds}번의 회차 중 서로 다른 파라미터가 {n_unique}가지 골라졌어요"
                 + (" → 최적값이 자주 바뀌어 불안정해요." if n_unique > n_folds / 2 else " → 비교적 안정적이에요."))
    return " ".join(parts)


# ===========================================================================
# 2) 시장 비교 (나스닥 vs 코스피 등)
# ===========================================================================
@dataclass
class MarketCompareOutput:
    settings: BacktestSettings
    metric_name: str
    markets: list                 # 비교한 두 지수 이름
    grids: dict                   # {지수 이름: 성과 격자}
    best: dict                    # {지수 이름: 최적 파라미터}
    table: pd.DataFrame           # 시장별 요약 (최적 파라미터, 최적 성과, 상대 시장 최적값 이식 시 등)
    landscape_corr: float         # 두 시장 히트맵 모양의 유사도 (순위 상관)
    x_label: str
    y_label: str | None
    message: str
    warnings: list = field(default_factory=list)


def run_market_compare(s: BacktestSettings, market_a: str = "나스닥 종합", market_b: str = "코스피",
                       metric_name: str = "샤프지수") -> MarketCompareOutput:
    """같은 전략 · 같은 격자를 두 시장 지수에 적용해 최적 파라미터를 비교"""
    if s.strategy not in GRIDS:
        raise RunnerError("이 전략은 아직 최적화를 지원하지 않아요.")
    if market_a == market_b:
        raise RunnerError("서로 다른 두 시장을 골라 주세요.")
    metric = OPTIMIZE_METRICS[metric_name]
    x_name, x_values, y_name, y_values = _grid_axes(s.strategy)

    grids, best, positions, data, costs, warnings = {}, {}, {}, {}, {}, []
    for market in (market_a, market_b):
        ticker = config.BENCHMARKS[market]
        prices, in_range, source = _load_with_warmup(ticker, s)
        if len(in_range) < 250:
            raise RunnerError(f"'{market}' 데이터가 1년(250거래일)보다 짧아요. 기간을 늘려 주세요.")
        cost = get_cost_rate("KR" if ticker in config.KRW_INDEXES else "US")   # ETF 거래 가정
        grid = pd.DataFrame(np.nan, index=y_values, columns=x_values, dtype=float)
        pos_by_combo = {}
        for x, y, params in _combos(s.strategy, s.param_dict):
            try:
                pos = _position(s, prices, params)
            except ValueError:
                continue
            res = run_backtest(in_range, pos.reindex(in_range.index), cost_rate=cost, initial_capital=1)
            grid.loc[y, x] = metric(res.returns)
            pos_by_combo[(x, y)] = pos
        by, bx = grid.stack().idxmax()
        params = {**s.param_dict, x_name: bx}
        if y_name:
            params[y_name] = by
        grids[market], best[market] = grid, _to_int_params(params)
        positions[market], data[market], costs[market] = pos_by_combo, (prices, in_range), cost
        warnings += check_price_quality(in_range, ticker, source)

    def score(market, params):
        """market 에서 params 를 썼을 때의 성과"""
        key = (params[x_name], params[y_name] if y_name else "-")
        pos = positions[market].get(key)
        if pos is None:
            return float("nan")
        prices, in_range = data[market]
        res = run_backtest(in_range, pos.reindex(in_range.index), cost_rate=costs[market], initial_capital=1)
        return metric(res.returns)

    rows = {}
    for market, other in ((market_a, market_b), (market_b, market_a)):
        prices, in_range = data[market]
        bh = run_buy_and_hold(in_range, cost_rate=costs[market], initial_capital=1)
        rows[market] = {
            "최적 파라미터": _params_text(s.strategy, best[market]),
            f"최적 {metric_name}": score(market, best[market]),
            f"{other} 최적값을 옮겨 쓰면": score(market, best[other]),
            f"현재 설정({_params_text(s.strategy, s.param_dict)})": score(market, s.param_dict),
            f"Buy & Hold {metric_name}": metric(bh.returns),
            "가정한 거래비용": f"{costs[market] * 100:.2f}%",
        }
    # 열 이름이 시장마다 달라지는 행('…최적값을 옮겨 쓰면')을 하나로 통일
    table = pd.DataFrame({
        m: {("상대 시장 최적값을 옮겨 쓰면" if k.endswith("옮겨 쓰면") else k): v for k, v in r.items()}
        for m, r in rows.items()
    })
    corr = _rank_corr(grids[market_a].stack(), grids[market_b].stack())
    message = _market_message(market_a, market_b, best, table, corr, metric_name, s.strategy)
    return MarketCompareOutput(
        settings=s, metric_name=metric_name, markets=[market_a, market_b], grids=grids, best=best,
        table=table, landscape_corr=corr, x_label=_label(s.strategy, x_name),
        y_label=_label(s.strategy, y_name) if y_name else None, message=message, warnings=warnings,
    )


def _market_message(a, b, best, table, corr, metric_name, strategy) -> str:
    """시장 비교 결과 해석 문장"""
    parts = [f"최적 파라미터: {a} {_params_text(strategy, best[a])}, {b} {_params_text(strategy, best[b])}."]
    if _params_text(strategy, best[a]) == _params_text(strategy, best[b]):
        parts.append("두 시장의 최적값이 같아요.")
    if np.isfinite(corr):
        c = round(corr, 2) + 0.0          # -0.00 처럼 보이는 '마이너스 0' 방지
        if c >= 0.5:
            parts.append(f"두 시장의 히트맵 모양이 비슷해요 (순위 상관 {c:.2f}) → 이 전략은 시장이 달라도 비슷한 숫자대에서 잘 동작해요.")
        elif c >= 0.2:
            parts.append(f"두 시장의 히트맵 모양이 조금 달라요 (순위 상관 {c:.2f}) → 시장마다 잘 맞는 숫자가 어느 정도 달라요.")
        elif c > -0.2:
            parts.append(f"두 시장의 히트맵 모양이 거의 관계가 없어요 (순위 상관 {c:.2f}) → 한 시장에서 좋았던 숫자가 "
                         "다른 시장에서도 좋을지는 알 수 없어요. 시장별로 따로 정하는 게 안전해요.")
        else:
            parts.append(f"두 시장의 히트맵 모양이 반대 경향이에요 (순위 상관 {c:.2f}) → 한 시장의 최적값을 다른 시장에 그대로 쓰면 위험해요.")
    for market in (a, b):
        own = table.loc[f"최적 {metric_name}", market]
        moved = table.loc["상대 시장 최적값을 옮겨 쓰면", market]
        bh = table.loc[f"Buy & Hold {metric_name}", market]
        if np.isfinite(own) and np.isfinite(moved):
            parts.append(f"{market}: 자기 최적값 {own:.2f} → 상대 시장 최적값 {moved:.2f} (Buy & Hold {bh:.2f}).")
    parts.append("추세가 길게 이어지는 시장에서는 이동평균·모멘텀 같은 추세추종이, 박스권이 잦은 시장에서는 "
                 "RSI 같은 역추세 전략이 상대적으로 유리한 경향이 있어요. (전체 기간으로 최적화한 결과라 미래 성과 예측은 아니에요)")
    return " ".join(parts)
