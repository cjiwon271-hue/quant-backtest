"""
tests/test_optimization.py : 워크포워드 분석 · 시장 비교 테스트 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------------------
  1. 전략 3종 워크포워드 실행 · 회차 구성 (학습 창 길이, 실전 창이 겹치지 않고 이어지는지)
  2. ★ 미래 엿보기 없음 : k 번째 회차 이후 가격을 조작해도 그때까지 고른 파라미터와 실전 성과가 그대로인지
  3. 회차마다 고른 파라미터 = 그 학습 창에서 1등인지
  4. 사후 최적(반칙) ≥ 워크포워드 (미래를 본 쪽이 이론상 더 좋아야 정상)
  5. 시장 비교: 최적값 = 격자 1등, 자기 최적값을 옮겨 쓰면 자기 성과와 같음, 시장별 거래비용
  6. 기간 부족 · 같은 시장 선택 → 친절한 오류
결과는 logs/test_optimization_result.txt 에 저장됩니다.
"""

import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import services.optimization as opt  # noqa: E402
from data.loader import LoadResult  # noqa: E402
from services.runner import BacktestSettings, RunnerError  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_optimization_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    """화면에 출력하고 기록 목록에도 추가"""
    print(text)
    lines.append(str(text))


def run_test(title, func):
    """테스트 하나를 실행하고 예상 못 한 오류가 나도 다음 테스트를 계속 진행"""
    log(f"\n=== {title} ===")
    try:
        summary.append(("✅" if func() else "❌", title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


def fake(seed, base=100.0):
    """가짜 가격 만들기 (랜덤워크)"""
    index = pd.bdate_range("2008-01-01", "2024-12-31")
    rng = np.random.default_rng(seed)
    return pd.Series(base * np.exp(np.cumsum(rng.normal(0.0003, 0.015, len(index)))), index=index)


FAKE = {"AAPL": fake(1), "^IXIC": fake(2, 5000), "^KS11": fake(3, 2000), "^NDX": fake(4, 8000)}


def fake_get_price(ticker, start, end):
    """인터넷 대신 가짜 가격을 돌려주는 함수"""
    s = FAKE[ticker]
    return LoadResult(data=s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))], source="yfinance")


opt.get_price = fake_get_price

PARAMS = {
    "ma_cross": (("short_window", 20), ("long_window", 60)),
    "momentum": (("lookback", 120),),
    "rsi": (("period", 14), ("oversold", 30), ("overbought", 70)),
}


def settings(strategy="ma_cross", **changes):
    """사이드바 설정 상자를 짧게 만드는 도우미 (바꿀 값만 넘기면 됨)"""
    base = dict(market="US", ticker="AAPL", name="AAPL", start=date(2012, 1, 1), end=date(2024, 12, 31),
                benchmarks=(), strategy=strategy, params=PARAMS[strategy],
                cost_rate=0.001, currency="USD", convert_fx=False)
    base.update(changes)
    return BacktestSettings(**base)


def _fold_dates(text):
    """"2020-01-01 ~ 2020-06-30" 글자를 시작일 · 종료일로 나누기"""
    a, b = text.split(" ~ ")
    return pd.Timestamp(a), pd.Timestamp(b)


def test_walk_forward_runs():
    """전략 3종 워크포워드 실행 · 실전 구간이 겹치지 않고 이어지는지"""
    ok = True
    for key in PARAMS:
        w = opt.run_walk_forward(settings(key), train_years=3, test_months=6)
        tests = [_fold_dates(t) for t in w.folds["실전 기간"]]
        contiguous = all(tests[i][1] < tests[i + 1][0] for i in range(len(tests) - 1))
        start_ok = _fold_dates(w.folds["학습 기간"].iloc[0])[0] >= pd.Timestamp("2012-01-01")
        log(f"  {key:9s}: {len(w.folds)}회차, 학습 창 {w.train_days}일, 실전 창 {w.test_days}일, "
            f"실전 구간 겹침 없이 이어짐 {'✅' if contiguous else '❌'}, 효율 {w.efficiency:.0%}")
        ok &= contiguous and start_ok and w.train_days == 756 and w.test_days == 126
    return ok


def test_no_lookahead():
    s = settings("ma_cross")
    base = opt.run_walk_forward(s)
    k = 5                                              # 5번째 회차의 실전 시작일 이후 가격을 조작
    cut = _fold_dates(base.folds["실전 기간"].iloc[k - 1])[0]
    original = FAKE["AAPL"].copy()
    rng = np.random.default_rng(7)
    tampered = original.copy()
    later = tampered.index >= cut
    tampered[later] *= np.exp(np.cumsum(rng.normal(0, 0.04, later.sum())))
    FAKE["AAPL"] = tampered
    try:
        changed = opt.run_walk_forward(s)
    finally:
        FAKE["AAPL"] = original
    same_params = base.folds["고른 파라미터"].iloc[:k].tolist() == changed.folds["고른 파라미터"].iloc[:k].tolist()
    wf_name = base.metrics.columns[0]
    before = base.curves[wf_name][base.curves.index < cut]
    after = changed.curves[wf_name][changed.curves.index < cut]
    same_curve = np.allclose(before.values, after.values)
    later_changed = base.folds["고른 파라미터"].tolist() != changed.folds["고른 파라미터"].tolist()
    log(f"  {cut.date()} 이후 가격 조작 → 1~{k}회차 고른 파라미터 불변 {'✅' if same_params else '❌'}, "
        f"그 이전 워크포워드 곡선 불변 {'✅' if same_curve else '❌'}, 이후 회차는 달라짐 {'✅' if later_changed else '(우연히 같음)'}")
    return same_params and same_curve


def test_choice_is_best():
    """회차 1의 학습 창에서 직접 모든 조합을 다시 계산해, 고른 파라미터가 1등인지 확인"""
    s = settings("momentum")
    w = opt.run_walk_forward(s)
    prices, in_range, _ = opt._load_with_warmup("AAPL", s)
    train_start, train_end = _fold_dates(w.folds["학습 기간"].iloc[0])
    scores = {}
    for x, _, params in opt._combos(s.strategy, s.param_dict):
        pos = opt._position(s, prices, params)
        ret = opt.run_backtest(in_range, pos.reindex(in_range.index), cost_rate=s.cost_rate, initial_capital=1).returns
        scores[x] = opt.OPTIMIZE_METRICS["샤프지수"](ret.loc[train_start:train_end])
    best = max(scores, key=lambda k: scores[k] if np.isfinite(scores[k]) else -np.inf)
    chosen = int(w.folds["고른 파라미터"].iloc[0])
    log(f"  1회차 직접 계산 1등 = {best}, 워크포워드가 고른 값 = {chosen} {'✅' if best == chosen else '❌'}")
    return best == chosen


def test_hindsight_ceiling():
    """미래를 본 '사후 최적'이 워크포워드 · 고정보다 좋거나 같은지 (천장 역할)"""
    ok = True
    for key in PARAMS:
        w = opt.run_walk_forward(settings(key))
        sharpe = w.metrics.loc["샤프지수"]
        names = list(w.metrics.columns)
        ceiling = sharpe[names[2]] >= sharpe[names[0]] - 1e-12 and sharpe[names[2]] >= sharpe[names[1]] - 1e-12
        log(f"  {key:9s}: 사후 최적 {sharpe[names[2]]:.2f} ≥ 워크포워드 {sharpe[names[0]]:.2f}, 고정 {sharpe[names[1]]:.2f} "
            f"{'✅' if ceiling else '❌'}")
        ok &= ceiling
    return ok


def test_market_compare():
    """시장 비교: 최적값 = 격자 1등, 시장별 거래비용 적용"""
    ok = True
    for key in PARAMS:
        m = opt.run_market_compare(settings(key), "나스닥 종합", "코스피")
        a, b = m.markets
        own_a = m.table.loc["최적 샤프지수", a]
        grid_max = np.nanmax(m.grids[a].values)
        costs = m.table.loc["가정한 거래비용"].tolist()
        good = np.isclose(own_a, grid_max) and costs == ["0.10%", "0.25%"]
        log(f"  {key:9s}: {a} {m.table.loc['최적 파라미터', a]} / {b} {m.table.loc['최적 파라미터', b]}, "
            f"히트맵 유사도 {m.landscape_corr:.2f}, 최적값=격자1등 {'✅' if np.isclose(own_a, grid_max) else '❌'}, "
            f"거래비용 {costs}")
        ok &= good
    # 같은 시장끼리 비교하면 '옮겨 쓰기' 성과 = 자기 성과 (자기 자신과의 비교)
    m2 = opt.run_market_compare(settings("ma_cross"), "나스닥 종합", "나스닥100")
    log(f"  나스닥 종합 vs 나스닥100 히트맵 유사도 {m2.landscape_corr:.2f}")
    return ok


def test_errors():
    """기간 부족 · 같은 시장 선택 시 친절한 오류"""
    cases = [
        ("기간 부족", lambda: opt.run_walk_forward(settings("ma_cross", start=date(2022, 1, 1)), 3, 6)),
        ("같은 시장", lambda: opt.run_market_compare(settings("ma_cross"), "코스피", "코스피")),
    ]
    ok = True
    for name, call in cases:
        try:
            call()
            log(f"  {name}: 오류가 나야 하는데 안 남 ❌")
            ok = False
        except RunnerError as e:
            log(f"  {name} → {e}")
    return ok


run_test("1. 워크포워드 실행 · 회차 구성", test_walk_forward_runs)
run_test("2. 워크포워드 미래 엿보기 없음", test_no_lookahead)
run_test("3. 회차마다 학습 창 1등을 고르는지", test_choice_is_best)
run_test("4. 사후 최적(반칙)이 천장인지", test_hindsight_ceiling)
run_test("5. 시장 비교 (나스닥 vs 코스피)", test_market_compare)
run_test("6. 친절한 오류", test_errors)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
