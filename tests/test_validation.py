"""
tests/test_validation.py : 과최적화 검증 기능 테스트 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------------
  1. 전략 3종 모두 실행 · 격자 모양 · 불가능한 조합은 빈칸 · 최고 조합 = 학습 성과 1등
  2. ★ 정보 누출 없음 : 검증 구간 가격을 조작해도 학습 구간 결과와 최고 조합이 그대로인지
  3. 구간 나누기 : 학습이 검증보다 앞서고, 겹치지 않고, 비율이 맞는지
  4. 기간이 너무 짧으면 친절한 오류
  5. 위험 판정 규칙
  6. 보수적 체결 설정이 검증에도 반영되는지
결과는 logs/test_validation_result.txt 에 저장됩니다.
"""

import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import services.validation as validation  # noqa: E402
from data.loader import LoadResult  # noqa: E402
from services.runner import BacktestSettings, RunnerError  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_validation_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    print(text)
    lines.append(str(text))


def run_test(title, func):
    log(f"\n=== {title} ===")
    try:
        summary.append(("✅" if func() else "❌", title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


rng = np.random.default_rng(11)
_index = pd.bdate_range("2016-01-01", "2024-12-31")
FAKE = {"AAPL": pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0004, 0.02, len(_index)))), index=_index)}


def fake_get_price(ticker, start, end):
    s = FAKE[ticker]
    return LoadResult(data=s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))], source="yfinance")


validation.get_price = fake_get_price   # 인터넷 대신 가짜 데이터 사용

PARAMS = {
    "ma_cross": (("short_window", 20), ("long_window", 60)),
    "momentum": (("lookback", 120),),
    "rsi": (("period", 14), ("oversold", 30), ("overbought", 70)),
}


def settings(strategy="ma_cross", **changes):
    base = dict(market="US", ticker="AAPL", name="AAPL", start=date(2018, 1, 1), end=date(2024, 12, 31),
                benchmarks=(), strategy=strategy, params=PARAMS[strategy],
                cost_rate=0.001, currency="USD", convert_fx=False)
    base.update(changes)
    return BacktestSettings(**base)


def test_all_strategies():
    ok = True
    for key in PARAMS:
        v = validation.run_validation(settings(key))
        grid = validation.GRIDS[key]
        n_x, n_y = len(grid["x"][1]), len(grid.get("y", (None, [0]))[1])
        shape_ok = v.grid_train.shape == (n_y, n_x)
        by = "-" if v.y_name is None else v.best_params[v.y_name]
        best_is_max = np.isclose(v.grid_train.loc[by, v.best_params[v.x_name]], np.nanmax(v.grid_train.values))
        log(f"  {key:9s}: 격자 {v.grid_train.shape}, 조합 {v.n_combos}개, 최고 {validation._params_text(key, v.best_params)}, "
            f"위험 {v.risk_level} → 모양 {'✅' if shape_ok else '❌'}, 최고=학습1등 {'✅' if best_is_max else '❌'}")
        ok &= shape_ok and best_is_max
    # 이동평균: 단기 ≥ 장기 인 조합은 빈칸이어야 함
    v = validation.run_validation(settings("ma_cross"))
    impossible = sum(1 for y in v.grid_train.index for x in v.grid_train.columns if x >= y)
    blanks = int(v.grid_train.isna().sum().sum())
    log(f"  이동평균 불가능 조합(단기≥장기) {impossible}개 = 빈칸 {blanks}개 {'✅' if impossible == blanks else '❌'}")
    return ok and impossible == blanks


def test_no_leakage():
    before = validation.run_validation(settings("ma_cross"))
    original = FAKE["AAPL"].copy()
    rng2 = np.random.default_rng(99)
    tampered = original.copy()
    after_split = tampered.index >= before.split_date
    tampered[after_split] *= np.exp(np.cumsum(rng2.normal(0, 0.05, after_split.sum())))   # 검증 구간 가격을 마구 조작
    FAKE["AAPL"] = tampered
    try:
        after = validation.run_validation(settings("ma_cross"))
    finally:
        FAKE["AAPL"] = original
    same_train = np.allclose(before.grid_train.values, after.grid_train.values, equal_nan=True)
    same_best = before.best_params == after.best_params
    test_changed = not np.allclose(before.grid_test.values, after.grid_test.values, equal_nan=True)
    log(f"  검증 구간 가격 조작 → 학습 결과 불변 {'✅' if same_train else '❌'}, 최고 조합 불변 {'✅' if same_best else '❌'}, "
        f"검증 결과는 바뀜(조작이 실제로 반영됨) {'✅' if test_changed else '❌'}")
    return same_train and same_best and test_changed


def test_split():
    ok = True
    for ratio in (0.5, 0.7, 0.9):
        v = validation.run_validation(settings("momentum"), train_ratio=ratio)
        total = len(v.curves)
        train_days = int((v.curves.index < v.split_date).sum())
        ordered = v.train_range[1] < v.test_range[0]
        log(f"  비율 {ratio:.0%}: 학습 {v.train_range[0].date()}~{v.train_range[1].date()} / 검증 {v.test_range[0].date()}~"
            f"{v.test_range[1].date()} → 실제 {train_days / total:.1%}, 겹침 없음 {'✅' if ordered else '❌'}")
        ok &= ordered and abs(train_days / total - ratio) < 0.01
    return ok


def test_too_short():
    try:
        validation.run_validation(settings("ma_cross", start=date(2024, 6, 1)))
        log("  오류가 나야 하는데 안 남 ❌")
        return False
    except RunnerError as e:
        log(f"  → {e}")
        return True


def test_judge_rules():
    cases = [
        ((1.0, 0.9, 0.8), "낮음"),
        ((1.0, 0.6, 0.6), "보통"),
        ((1.0, 0.3, 0.8), "높음"),
        ((1.0, 1.2, -0.1), "높음"),     # 최고 조합은 좋았지만 순위가 무관 → 우연 의심
        ((1.0, -0.5, 0.6), "높음"),     # 검증에서 마이너스로 뒤집힘
        ((-0.2, 0.1, 0.5), "판단 어려움"),
        ((1.0, 0.9, -0.2, 0.9), "보통"),   # 순위는 뒤섞였지만 90% 조합이 플러스 → 어떤 숫자든 비슷
        ((1.0, 0.9, -0.2, 0.4), "높음"),   # 순위도 뒤섞이고 플러스 조합도 적음
    ]
    ok = True
    for case, expected in cases:
        train, test, corr = case[:3]
        share = case[3] if len(case) > 3 else None
        _, level, message = validation._judge_risk(train, test, corr, "샤프지수", share)
        good = level == expected
        ok &= good
        share_text = "" if share is None else f", 플러스 조합 {share:.0%}"
        log(f"  학습 {train:+.1f} → 검증 {test:+.1f}, 순위상관 {corr:+.1f}{share_text} ⇒ {level} {'✅' if good else '❌ (예상 ' + expected + ')'}")
    _, _, msg = validation._judge_risk(1.0, -0.5, 0.1, "샤프지수")
    natural = "또한" in msg and "그런데" not in msg
    log(f"  문장 연결어 (나쁜 소식 뒤엔 '또한'): {'✅' if natural else '❌'}")
    return ok and natural


def test_execution_lag():
    a = validation.run_validation(settings("ma_cross"))
    b = validation.run_validation(settings("ma_cross", execution_lag=2))
    differs = not np.allclose(a.grid_train.values, b.grid_train.values, equal_nan=True)
    log(f"  보수적 체결 → 격자 결과가 달라짐 {'✅' if differs else '❌'}")
    return differs


run_test("1. 전략 3종 실행 · 격자 · 최고 조합", test_all_strategies)
run_test("2. 정보 누출 없음 (검증 구간을 몰래 보지 않음)", test_no_leakage)
run_test("3. 학습 / 검증 구간 나누기", test_split)
run_test("4. 기간이 너무 짧으면 안내", test_too_short)
run_test("5. 과최적화 위험 판정 규칙", test_judge_rules)
run_test("6. 보수적 체결 반영", test_execution_lag)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
