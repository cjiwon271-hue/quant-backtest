"""
tests/test_review.py : 코드 검토에서 고친 문제들이 다시 생기지 않는지 지키는 '회귀 테스트'
------------------------------------------------------------------------------------
회귀 테스트 = 한 번 고친 버그가 나중에 코드를 바꾸다가 '되돌아오지(회귀)' 않는지 확인하는 테스트.
인터넷 없이 가짜 데이터로만 실행됩니다. (데이터 함수를 가짜로 바꿔 끼워서 실행)
결과는 logs/test_review_result.txt 에 저장됩니다.
"""

import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import services.runner as runner  # noqa: E402
from data import loader  # noqa: E402
from data.loader import LoadResult, check_price_quality  # noqa: E402
from services.runner import BacktestSettings, run_pipeline  # noqa: E402
from strategies.rsi import calculate_rsi, rsi_strategy  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_review_result.txt"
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


# ---------------------------------------------------------------------------
# 가짜 데이터 : 실제 인터넷 대신 이 함수들이 가격을 돌려주도록 바꿔 끼움
# ---------------------------------------------------------------------------
def fake_series(seed, start="2018-01-01", end="2024-12-31", base=100.0, vol=0.02):
    index = pd.bdate_range(start, end)
    rng = np.random.default_rng(seed)
    return pd.Series(base * np.exp(np.cumsum(rng.normal(0.0004, vol, len(index)))), index=index)


FAKE = {
    "AAPL": fake_series(1),
    "^GSPC": fake_series(2),
    "^KS11": fake_series(3, base=2500),
    "USDKRW=X": fake_series(4, base=1300, vol=0.004),
    "NEWIPO": fake_series(5, start="2020-01-01"),       # 시작일에 막 상장한 종목
}


def fake_get_price(ticker, start, end):
    s = FAKE[ticker]
    s = s[(s.index >= pd.Timestamp(start)) & (s.index <= pd.Timestamp(end))]
    return LoadResult(data=s, source="yfinance")


runner.get_price = fake_get_price
runner.get_usdkrw = lambda start, end: fake_get_price("USDKRW=X", start, end)
runner.get_benchmark = lambda name, start, end: fake_get_price(loader.config.BENCHMARKS[name], start, end)


def settings(**changes):
    base = dict(market="US", ticker="AAPL", name="AAPL", start=date(2020, 1, 1), end=date(2024, 12, 31),
                benchmarks=("S&P500",), strategy="ma_cross",
                params=(("short_window", 20), ("long_window", 60)),
                cost_rate=0.001, currency="USD", convert_fx=False)
    base.update(changes)
    return BacktestSettings(**base)


# ---------------------------------------------------------------------------
def test_rsi_flat():
    flat = pd.Series(100.0, index=pd.bdate_range("2024-01-01", periods=40))
    values = calculate_rsi(flat, 14).dropna().unique()
    log(f"  가격 변동 0 → RSI {values} (중립 50 이어야 함), 매수/매도 신호 없음: {rsi_strategy(flat).sum() == 0}")
    return list(values) == [50.0]


def test_quality_check():
    normal = fake_series(9)
    split = normal.copy()
    split.iloc[300:] = split.iloc[300:] / 50          # 50:1 액면분할이 반영 안 된 상황 흉내
    w_normal = check_price_quality(normal, "005930.KS", "yfinance")
    w_split_kr = check_price_quality(split, "005930.KS", "yfinance")
    w_split_us = check_price_quality(split, "AAPL", "yfinance")
    w_fdr = check_price_quality(normal, "005930.KS", "FinanceDataReader")
    log(f"  정상 데이터 경고: {len(w_normal)}개")
    log(f"  분할 미반영(한국): {w_split_kr[0][:60]}...")
    log(f"  분할 미반영(미국): {'감지' if w_split_us else '미감지'}")
    log(f"  한국 + 백업데이터: {'안내함' if w_fdr else '안내 안 함'}")
    bad = pd.Series([100.0, 0.0, -5.0, 101.0], index=pd.bdate_range("2024-01-01", periods=4))
    cleaned = loader._clean_series(bad, "X")
    log(f"  0 이하 가격 제거: {len(bad)}개 → {len(cleaned)}개")
    return not w_normal and w_split_kr and w_split_us and w_fdr and len(cleaned) == 2


def test_curve_start():
    out = run_pipeline(settings(cost_rate=0.01, strategy="momentum", params=(("lookback", 60),)))
    first = out.curves.iloc[0]
    log(f"  거래비용 1% → Buy & Hold 곡선 첫 값 {first[out.buy_hold.name]:.4f} (0.99 이어야 함), "
        f"벤치마크 첫 값 {first['S&P500']:.4f}")
    last_curve = out.curves[out.buy_hold.name].iloc[-1] - 1
    last_metric = out.metrics.loc["누적수익률", out.buy_hold.name]
    log(f"  차트 마지막 값 {last_curve:.4%} = 지표표 누적수익률 {last_metric:.4%}")
    return abs(first[out.buy_hold.name] - 0.99) < 1e-12 and abs(last_curve - last_metric) < 1e-9


def test_currency_warning():
    plain = run_pipeline(settings(currency="KRW", convert_fx=False))
    conv = run_pipeline(settings(currency="KRW", convert_fx=True))
    has_plain = any("환율 미반영" in w for w in plain.warnings)
    has_conv = any("환율 미반영" in w for w in conv.warnings)
    log(f"  원화 표시 · 환산 안 함 → 경고 {'있음' if has_plain else '없음'}")
    log(f"  원화 표시 · 환산 함   → 경고 {'있음' if has_conv else '없음'}, 환산 적용 {conv.converted}")
    return has_plain and not has_conv and conv.converted


def test_execution_lag():
    normal = run_pipeline(settings())
    late = run_pipeline(settings(execution_lag=2))
    expected = normal.strategy.position.shift(1).fillna(0)
    # 첫날은 시작일 이전 신호가 들어오므로 둘째 날부터 비교
    same = (late.strategy.position.iloc[1:].values == expected.iloc[1:].values).all()
    log(f"  보수적 체결 = 기본 포지션을 하루 더 늦춘 것: {'✅' if same else '❌'}")
    log(f"  누적수익률 기본 {normal.metrics.iloc[0, 0]:+.2%} → 보수적 {late.metrics.iloc[0, 0]:+.2%}")
    return bool(same)


def test_warmup_warning():
    ipo = run_pipeline(settings(ticker="NEWIPO", name="NEWIPO"))
    old = run_pipeline(settings())
    w_ipo = any("시작일 이전 데이터" in w for w in ipo.warnings)
    w_old = any("시작일 이전 데이터" in w for w in old.warnings)
    log(f"  시작일에 상장한 종목 → 경고 {'있음' if w_ipo else '없음'} / 오래된 종목 → 경고 {'있음' if w_old else '없음'}")
    return w_ipo and not w_old


def test_pipeline_lookahead():
    """전체 흐름에서도 미래 가격을 바꾸면 과거 수익률이 그대로인지 (끝에서 끝까지 확인)"""
    base = run_pipeline(settings())
    cut = pd.Timestamp("2023-06-01")
    original = FAKE["AAPL"].copy()
    FAKE["AAPL"] = original.where(original.index < cut, original * 1.7)   # 2023-06 이후 가격 급등으로 조작
    try:
        changed = run_pipeline(settings())
    finally:
        FAKE["AAPL"] = original
    before = base.strategy.returns[base.strategy.returns.index < cut]
    after = changed.strategy.returns[changed.strategy.returns.index < cut]
    same = np.allclose(before.values, after.values)
    log(f"  2023-06 이후 가격을 조작해도 그 이전 전략 수익률 불변: {'✅' if same else '❌'}")
    return same


run_test("1. RSI: 가격이 안 움직이면 중립(50)", test_rsi_flat)
run_test("2. 데이터 품질 검사 (액면분할 미반영 · 0 이하 가격 · 백업 데이터)", test_quality_check)
run_test("3. 비교 차트가 첫 매수 비용부터 반영", test_curve_start)
run_test("4. 통화 미환산 경고", test_currency_warning)
run_test("5. 보수적 체결 옵션", test_execution_lag)
run_test("6. 준비 기간 부족 경고", test_warmup_warning)
run_test("7. 전체 흐름 미래 엿보기 없음", test_pipeline_lookahead)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
