"""
tests/test_strategies.py : 전략 3개가 올바르게 동작하는지 검사하는 테스트
------------------------------------------------------------------------
검사 방법
  A. 정답 비교   : for 문으로 '하루씩 차근차근' 계산한 느린 정답과, 실제 전략 함수 결과가 같은지 비교
  B. 미래 엿보기 : 어떤 날 k 이후의 가격을 마구 바꿔도, k 일까지의 포지션이 그대로인지 확인
                  (그대로라면 → k 일의 포지션은 k 일 이후의 정보를 전혀 쓰지 않았다는 증거)
  C. 하루 지연   : 신호가 나온 '다음 날'부터 포지션이 바뀌는지 확인
  D. 입력 검사   : 잘못된 파라미터를 넣으면 친절한 오류가 나는지
  E. 실제 데이터 : AAPL 5년치로 각 전략을 돌려 보유 비율과 매매 횟수 출력 (인터넷 필요, 없으면 건너뜀)

결과는 화면과 logs/test_strategies_result.txt 에 저장됩니다.
"""

import inspect
import sys
import traceback
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from strategies import STRATEGIES, run_strategy  # noqa: E402
from strategies.moving_average import moving_average_cross  # noqa: E402
from strategies.momentum import momentum  # noqa: E402
from strategies.rsi import calculate_rsi, rsi_strategy  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_strategies_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    print(text)
    lines.append(str(text))


def run_test(title, func):
    log(f"\n=== {title} ===")
    try:
        result = func()
        # True → 성공, False → 실패, None → 건너뜀(인터넷/라이브러리 없음)
        mark = "⏭️ (건너뜀)" if result is None else ("✅" if result else "❌")
        summary.append((mark, title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


def make_prices(n=800, seed=0):
    """가짜 주가(랜덤워크) 만들기. 같은 seed 면 항상 같은 가격이 나옴"""
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.0004, 0.02, n)               # 하루 평균 +0.04%, 변동 2%
    index = pd.bdate_range("2020-01-01", periods=n)      # 평일 날짜
    return pd.Series(100 * np.exp(np.cumsum(returns)), index=index)


# ---------------------------------------------------------------------------
# A. 느린 정답 계산기 (하루씩 for 문으로, 그날까지의 데이터만 사용)
# ---------------------------------------------------------------------------
def slow_ma_cross(p, s, l):
    p = p.values
    pos, state, prev_above = np.zeros(len(p), int), 0, None
    for t in range(len(p)):
        if t >= l - 1:
            short_ma, long_ma = p[t - s + 1:t + 1].mean(), p[t - l + 1:t + 1].mean()
            above = short_ma > long_ma
            if prev_above is not None:          # 어제 값과 비교 가능한 날부터 판단
                if above and not prev_above:
                    state = 1                   # 골든크로스
                elif not above and prev_above:
                    state = 0                   # 데드크로스
            prev_above = above
        if t + 1 < len(p):
            pos[t + 1] = state                  # 오늘 결정 → 내일 포지션
    return pos


def slow_momentum(p, n):
    p = p.values
    pos, state = np.zeros(len(p), int), 0
    for t in range(len(p)):
        if t >= n:
            state = 1 if p[t] / p[t - n] - 1 > 0 else 0
        if t + 1 < len(p):
            pos[t + 1] = state
    return pos


def slow_rsi(p, period):
    p = p.values
    a = 1 / period
    rsi = np.full(len(p), np.nan)
    avg_g = avg_l = None
    for t in range(1, len(p)):
        change = p[t] - p[t - 1]
        g, lo = max(change, 0), max(-change, 0)
        avg_g = g if avg_g is None else (1 - a) * avg_g + a * g
        avg_l = lo if avg_l is None else (1 - a) * avg_l + a * lo
        if t >= period:
            if avg_l == 0 and avg_g == 0:
                rsi[t] = 50.0                    # 움직임 없음 → 중립
            elif avg_l == 0:
                rsi[t] = 100.0
            else:
                rsi[t] = 100 - 100 / (1 + avg_g / avg_l)
    return rsi


def slow_rsi_strategy(p, period, lo, hi):
    rsi = slow_rsi(p, period)
    pos, state = np.zeros(len(p), int), 0
    for t in range(len(p)):
        if rsi[t] < lo:
            state = 1
        elif rsi[t] > hi:
            state = 0
        if t + 1 < len(p):
            pos[t + 1] = state
    return pos


def test_correctness():
    ok = True
    for seed in range(5):
        p = make_prices(seed=seed)
        checks = {
            "이동평균(20/60)": (moving_average_cross(p, 20, 60).values, slow_ma_cross(p, 20, 60)),
            "이동평균(5/30)": (moving_average_cross(p, 5, 30).values, slow_ma_cross(p, 5, 30)),
            "모멘텀(120)": (momentum(p, 120).values, slow_momentum(p, 120)),
            "모멘텀(20)": (momentum(p, 20).values, slow_momentum(p, 20)),
            "RSI(14,30,70)": (rsi_strategy(p, 14, 30, 70).values, slow_rsi_strategy(p, 14, 30, 70)),
            "RSI(7,20,80)": (rsi_strategy(p, 7, 20, 80).values, slow_rsi_strategy(p, 7, 20, 80)),
        }
        for name, (fast, slow) in checks.items():
            if not np.array_equal(fast, slow):
                log(f"seed {seed} {name}: 불일치 {int((fast != slow).sum())}일")
                ok = False
        rsi_gap = np.nanmax(np.abs(calculate_rsi(p, 14).values - slow_rsi(p, 14)))
        if rsi_gap > 1e-9:
            log(f"seed {seed} RSI 값 차이 {rsi_gap}")
            ok = False
    log("가짜 주가 5종 × 설정 6개 : 느린 정답과 " + ("모두 일치" if ok else "불일치 있음"))
    return ok


# ---------------------------------------------------------------------------
# B. 미래 엿보기 검사
# ---------------------------------------------------------------------------
def test_no_lookahead():
    p = make_prices(seed=42)
    rng = np.random.default_rng(1)
    ok = True
    for key in STRATEGIES:
        base = run_strategy(key, p)
        for k in rng.integers(150, len(p) - 1, 30):       # 무작위 날짜 30개
            changed = p.copy()
            changed.iloc[k:] *= rng.uniform(0.5, 1.5, len(p) - k)  # k일부터 미래 가격을 마구 변경
            after = run_strategy(key, changed)
            if not base.iloc[:k + 1].equals(after.iloc[:k + 1]):
                log(f"{key}: {p.index[k].date()} 이후 가격을 바꿨더니 그날까지의 포지션이 바뀜 ❌")
                ok = False
                break
        log(f"{STRATEGIES[key].name}: 미래 가격을 바꿔도 과거·당일 포지션 불변 {'✅' if ok else '❌'}")
    return ok


# ---------------------------------------------------------------------------
# C. 하루 지연 검사 (손으로 만든 간단한 가격)
# ---------------------------------------------------------------------------
def test_one_day_delay():
    # 10일 동안 하락 → 10일 동안 급등 : 모멘텀(N=3)이 언제 보유로 바뀌는지 확인
    prices = pd.Series([100 - i for i in range(10)] + [91 + 5 * i for i in range(1, 11)],
                       index=pd.bdate_range("2024-01-01", periods=20), dtype=float)
    pos = momentum(prices, 3)
    signal_day = (prices.pct_change(3) > 0).idxmax()     # 처음으로 3일 수익률이 플러스가 된 날
    first_hold = pos.idxmax()                             # 처음으로 포지션이 1이 된 날
    log(f"첫 매수 신호: {signal_day.date()} / 첫 보유일: {first_hold.date()}")
    expected = prices.index[prices.index.get_loc(signal_day) + 1]
    ok = first_hold == expected and pos.iloc[0] == 0
    log("신호 다음 날부터 보유 시작 " + ("✅" if ok else "❌"))
    return ok


# ---------------------------------------------------------------------------
# D. 입력 검사 / 등록부 검사
# ---------------------------------------------------------------------------
def test_validation():
    p = make_prices()
    bad_cases = [
        ("단기 ≥ 장기", lambda: moving_average_cross(p, 60, 20)),
        ("기간 0", lambda: momentum(p, 0)),
        ("기준 뒤바뀜", lambda: rsi_strategy(p, 14, 70, 30)),
        ("없는 전략", lambda: run_strategy("abc", p)),
        ("빈 데이터", lambda: momentum(pd.Series(dtype=float))),
    ]
    ok = True
    for name, call in bad_cases:
        try:
            call()
            log(f"{name}: 오류가 나야 하는데 안 남 ❌")
            ok = False
        except ValueError as e:
            log(f"{name} → {e}")
    # 등록부 기본값 = 함수 기본값 인지 확인 (둘이 다르면 헷갈리니까)
    for key, spec in STRATEGIES.items():
        sig = inspect.signature(spec.func)
        for param in spec.params:
            if sig.parameters[param.name].default != param.default:
                log(f"{key}.{param.name} 기본값 불일치 ❌")
                ok = False
    log("등록부 기본값과 함수 기본값 일치 " + ("✅" if ok else "❌"))
    # 파라미터 바꿔서 실행되는지
    a = run_strategy("ma_cross", p).sum()
    b = run_strategy("ma_cross", p, short_window=5, long_window=200).sum()
    log(f"이동평균 기본(20/60) 보유일 {a}일 vs (5/200) 보유일 {b}일 → 파라미터 반영 {'✅' if a != b else '❌'}")
    return ok and a != b


# ---------------------------------------------------------------------------
# E. 실제 데이터
# ---------------------------------------------------------------------------
def test_real_data():
    try:
        from data.loader import get_price
    except Exception as e:
        log(f"건너뜀 (데이터 라이브러리 없음: {e})")
        return None
    result = get_price("AAPL", "2020-01-01", "2024-12-31")
    if not result.ok:
        log(f"건너뜀 ({result.error})")
        return None
    prices = result.data
    daily = prices.pct_change().fillna(0)
    log(f"AAPL {prices.index[0].date()} ~ {prices.index[-1].date()} ({len(prices)}일)")
    log(f"  그냥 보유했다면: {(prices.iloc[-1] / prices.iloc[0] - 1) * 100:+.1f}%")
    for key, spec in STRATEGIES.items():
        pos = run_strategy(key, prices)
        trades = int((pos.diff().abs() == 1).sum())        # 0↔1 바뀐 횟수 = 매수+매도 횟수
        total = ((1 + pos * daily).prod() - 1) * 100       # 미리보기용 간단 수익률 (수수료 제외)
        log(f"  {spec.name:8s}: 보유 비율 {pos.mean() * 100:5.1f}% | 매매 {trades:3d}회 | 간단 수익률 {total:+.1f}%")
    return True


run_test("A. 느린 정답과 비교", test_correctness)
run_test("B. 미래 엿보기(look-ahead) 없음", test_no_lookahead)
run_test("C. 신호 다음 날부터 적용", test_one_day_delay)
run_test("D. 입력 검사 · 파라미터 변경", test_validation)
run_test("E. 실제 데이터(AAPL) 실행", test_real_data)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
