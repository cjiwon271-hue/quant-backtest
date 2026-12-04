"""
tests/test_lab.py : 전략 실험실 규칙 엔진 검증 (가짜 데이터, 인터넷 불필요)
------------------------------------------------------------------------
  1. ★ 규칙 엔진으로 만든 '이동평균 교차' · 'RSI' 가 기존 전략과 하루도 빠짐없이 같은 포지션인지
  2. 사용자 예시 "RSI < 30 그리고 종가 > 200일선 이면 매수" 가 손 계산과 같은 날 신호를 내는지
  3. 볼린저밴드 · MACD 계산이 공식과 같은지
  4. 상향돌파 · 하향돌파 · AND/OR · 매도 조건 없음 · 같은 날 매수+매도(매도 우선)
  5. 미래 엿보기 없음 (t 일 이후 가격을 조작해도 t 일까지 포지션 불변)
  6. JSON 저장 → 불러오기 그대로 / 잘못된 파일은 친절한 오류
  7. 기존 전략 비교 · 여러 종목 실행 · 거래량 없는 종목 안내
  8. 규칙을 쉬운 문장으로 풀기 · 결과 한 줄 결론
  9. '쉽게 고르기' 전략 카드 6개 (규칙이 올바른지, 기존 전략과 같은 결과인지)
결과는 logs/test_lab_result.txt 에 저장됩니다.
"""

import sys
import traceback
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import services.lab as lab  # noqa: E402
from data.loader import LoadResult  # noqa: E402
from services.runner import BacktestSettings, RunnerError  # noqa: E402
from strategies.moving_average import moving_average_cross  # noqa: E402
from strategies.rsi import calculate_rsi, rsi_strategy  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_lab_result.txt"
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


def make_data(seed=0, n=1500, volume=True):
    """가짜 종가 + 거래량 데이터 만들기 (seed 가 같으면 항상 같은 데이터)"""
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2015-01-01", periods=n)
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0.0003, 0.02, n))), index=idx)
    vol = pd.Series(rng.integers(1_000_000, 5_000_000, n).astype(float) if volume else np.zeros(n), index=idx)
    return pd.DataFrame({"Close": close, "Volume": vol})


FAKE = {"AAPL": make_data(1), "MSFT": make_data(2), "005930.KS": make_data(3), "^GSPC": make_data(4, volume=False)}


def fake_get_price_volume(ticker, start, end):
    """인터넷 대신 가짜 데이터를 돌려주는 함수"""
    d = FAKE[ticker]
    return LoadResult(data=d[(d.index >= pd.Timestamp(start)) & (d.index <= pd.Timestamp(end))], source="yfinance")


def fake_search(query, limit=10):
    """인터넷 대신 가짜 한국 종목 검색 결과를 돌려주는 함수"""
    if query == "삼성전자":
        return LoadResult(data=[{"name": "삼성전자", "code": "005930", "market": "KOSPI", "ticker": "005930.KS"}])
    return LoadResult(error=f"🔍 '{query}' 와(과) 일치하는 한국 종목을 찾지 못했습니다.")


lab.get_price_volume = fake_get_price_volume
lab.search_korea_stock = fake_search

import services.runner as runner  # noqa: E402
runner.get_price = lambda t, s, e: LoadResult(data=fake_get_price_volume(t, s, e).data["Close"].rename(t), source="yfinance")


def C(left, op, right):
    """조건 하나를 짧게 만드는 도우미"""
    return {"left": left, "op": op, "right": right}


def rules(buy, sell=(), buy_logic="AND", sell_logic="OR", name="테스트"):
    """매수 · 매도 조건 목록으로 규칙(사전)을 만드는 도우미"""
    return {"name": name, "version": 1, "buy": {"logic": buy_logic, "conditions": list(buy)},
            "sell": {"logic": sell_logic, "conditions": list(sell)}}


# ---------------------------------------------------------------------------
def test_matches_builtin():
    """규칙 엔진으로 만든 이동평균 교차 · RSI 가 기존 전략과 같은 포지션인지"""
    ok = True
    for seed in range(5):
        d = make_data(seed)
        for s, l in [(20, 60), (5, 30), (50, 200)]:
            r = rules([C({"type": "ma", "period": s}, "cross_up", {"type": "ma", "period": l})],
                      [C({"type": "ma", "period": s}, "cross_down", {"type": "ma", "period": l})])
            same = lab.custom_position(d, r).equals(moving_average_cross(d["Close"], s, l))
            ok &= same
            if not same:
                log(f"  seed {seed} MA {s}/{l} 불일치 ❌")
        for p, lo, hi in [(14, 30, 70), (7, 20, 80)]:
            r = rules([C({"type": "rsi", "period": p}, "<", {"type": "value", "value": lo})],
                      [C({"type": "rsi", "period": p}, ">", {"type": "value", "value": hi})])
            same = lab.custom_position(d, r).equals(rsi_strategy(d["Close"], p, lo, hi))
            ok &= same
            if not same:
                log(f"  seed {seed} RSI {p}/{lo}/{hi} 불일치 ❌")
    log(f"  가짜 주가 5종 × 이동평균 3설정 + RSI 2설정 : 기존 전략과 포지션 {'완전히 일치 ✅' if ok else '불일치 ❌'}")
    return ok


def test_user_example():
    """사용자 예시 규칙의 매수 신호가 손 계산과 같은지, 다음 날부터 보유하는지"""
    d = make_data(7)
    r = lab.EXAMPLES["RSI 눌림목 + 200일선 위 (추세 속 저가 매수)"]
    rsi = calculate_rsi(d["Close"], 14)
    ma200 = d["Close"].rolling(200).mean()
    expected_buy = (rsi < 30) & (d["Close"] > ma200) & rsi.notna() & ma200.notna()
    got_buy = lab._combine(r["buy"], d)
    same = got_buy.equals(expected_buy)
    log(f"  매수 신호일 {int(got_buy.sum())}일 = 손 계산 {int(expected_buy.sum())}일 {'✅' if same else '❌'}")
    log(f"  규칙 문장: {lab.rules_to_text(r)}")
    pos = lab.custom_position(d, r)
    first_buy = got_buy.idxmax() if got_buy.any() else None
    if first_buy is not None:
        next_day = d.index[d.index.get_loc(first_buy) + 1]
        delay_ok = pos.loc[first_buy] == 0 and pos.loc[next_day] == 1
        log(f"  첫 매수 신호 {first_buy.date()} → 보유 시작 {next_day.date()} (다음 날) {'✅' if delay_ok else '❌'}")
        same &= delay_ok
    return same


def test_indicators():
    """볼린저밴드 · MACD · 거래량 이동평균을 공식대로 직접 계산해 비교"""
    d = make_data(9)
    c = d["Close"]
    mid = c.rolling(20).mean()
    std = c.rolling(20).std(ddof=0)
    t = 500
    manual_std = np.std(c.iloc[t - 19:t + 1].values)                       # 모집단 표준편차
    bb_ok = (np.isclose(lab.compute_operand({"type": "bb_upper", "period": 20}, d).iloc[t], mid.iloc[t] + 2 * manual_std)
             and np.isclose(lab.compute_operand({"type": "bb_lower", "period": 20}, d).iloc[t], mid.iloc[t] - 2 * manual_std))
    # MACD 를 for 문으로 직접 계산
    a12, a26, a9 = 2 / 13, 2 / 27, 2 / 10
    e12 = e26 = c.iloc[0]
    sig = None
    macd_vals, sig_vals = [], []
    for price in c.values:
        e12 = a12 * price + (1 - a12) * e12
        e26 = a26 * price + (1 - a26) * e26
        m = e12 - e26
        sig = m if sig is None else a9 * m + (1 - a9) * sig
        macd_vals.append(m)
        sig_vals.append(sig)
    macd_ok = (np.allclose(lab.compute_operand({"type": "macd"}, d).values, macd_vals)
               and np.allclose(lab.compute_operand({"type": "macd_signal"}, d).values, sig_vals)
               and np.allclose(lab.compute_operand({"type": "macd_hist"}, d).values, np.array(macd_vals) - np.array(sig_vals)))
    vol_ok = np.isclose(lab.compute_operand({"type": "volume_ma", "period": 20}, d).iloc[t], d["Volume"].iloc[t - 19:t + 1].mean())
    log(f"  볼린저밴드(20, 2σ) {'✅' if bb_ok else '❌'}, MACD(12/26/9) 손 계산과 일치 {'✅' if macd_ok else '❌'}, 거래량 이동평균 {'✅' if vol_ok else '❌'}")
    return bb_ok and macd_ok and vol_ok


def test_logic():
    """상향/하향돌파 · AND/OR · 매도 조건 없음 · 매도 우선 규칙을 손으로 만든 데이터로 확인"""
    idx = pd.bdate_range("2024-01-01", periods=8)
    d = pd.DataFrame({"Close": [10, 11, 12, 9, 8, 13, 14, 7.0], "Volume": [1.0] * 8}, index=idx)
    up = lab.evaluate_condition(C({"type": "close"}, "cross_up", {"type": "value", "value": 10.5}), d)
    down = lab.evaluate_condition(C({"type": "close"}, "cross_down", {"type": "value", "value": 10.5}), d)
    cross_ok = list(up) == [False, True, False, False, False, True, False, False] and \
        list(down) == [False, False, False, True, False, False, False, True]
    log(f"  상향돌파 날짜 {[str(x.date()) for x in idx[up]]}, 하향돌파 {[str(x.date()) for x in idx[down]]} {'✅' if cross_ok else '❌'}")
    gt11 = C({"type": "close"}, ">", {"type": "value", "value": 11})
    lt13 = C({"type": "close"}, "<", {"type": "value", "value": 13})
    a = lab._combine({"logic": "AND", "conditions": [gt11, lt13]}, d)
    o = lab._combine({"logic": "OR", "conditions": [gt11, lt13]}, d)
    logic_ok = list(a) == [False, False, True, False, False, False, False, False] and o.all()
    log(f"  AND = 11 < 종가 < 13 인 날만 / OR = 모든 날 {'✅' if logic_ok else '❌'}")
    # 매도 조건 없음 → 매수 조건이 맞는 날(다음 날 적용)만 보유
    hold = lab.custom_position(d, rules([gt11]))
    hold_ok = list(hold) == [0, 0, 0, 1, 0, 0, 1, 1]
    log(f"  매도 조건 없음 → 종가 > 11 인 날의 다음 날만 보유 {list(hold)} {'✅' if hold_ok else '❌'}")
    # 같은 날 매수·매도 → 매도 우선
    both = lab.custom_position(d, rules([gt11], [C({"type": "close"}, ">", {"type": "value", "value": 13})]))
    # 신호: 12(매수) 9 8 13(매수) 14(매수+매도 → 매도 우선) 7  → 포지션은 하루 뒤: 14인 날의 매도는 그다음 날부터
    both_ok = list(both) == [0, 0, 0, 1, 1, 1, 1, 0]
    log(f"  종가 > 11 매수 / 종가 > 13 매도 (14 인 날은 둘 다 → 매도 우선, 다음 날 현금) {list(both)} {'✅' if both_ok else '❌'}")
    return cross_ok and logic_ok and hold_ok and both_ok


def test_no_lookahead():
    """미래 데이터를 바꿔도 과거 포지션이 그대로인지"""
    d = make_data(11)
    ok = True
    rng = np.random.default_rng(1)
    for name, r in lab.EXAMPLES.items():
        base = lab.custom_position(d, r)
        for t in rng.integers(300, len(d) - 1, 10):
            changed = d.copy()
            changed.iloc[t:, 0] *= rng.uniform(0.5, 1.5, len(d) - t)
            changed.iloc[t:, 1] *= rng.uniform(0.1, 5, len(d) - t)
            if not base.iloc[:t + 1].equals(lab.custom_position(changed, r).iloc[:t + 1]):
                ok = False
                log(f"  {name}: {d.index[t].date()} 이후 데이터 조작 시 과거 포지션 바뀜 ❌")
                break
    log(f"  예시 전략 4개 × 무작위 날짜 10개 : 미래 데이터를 바꿔도 과거·당일 포지션 불변 {'✅' if ok else '❌'}")
    return ok


def test_json():
    """JSON 저장 → 불러오기가 원래와 같은지, 잘못된 파일엔 친절한 오류가 나는지"""
    ok = True
    for name, r in lab.EXAMPLES.items():
        back, errors = lab.rules_from_json(lab.rules_to_json(r))
        same = not errors and back == lab.validate_rules(r)[0]
        ok &= same
    log(f"  예시 4개 저장 → 불러오기 결과 동일 {'✅' if ok else '❌'} (한글 그대로 저장: {'RSI 눌림목' in lab.rules_to_json(lab.DEFAULT_RULES)})")
    bad_cases = {
        "JSON 문법 오류": "{ 이건 json 아님",
        "알 수 없는 지표": '{"buy":{"logic":"AND","conditions":[{"left":{"type":"abc"},"op":">","right":{"type":"value","value":1}}]}}',
        "잘못된 비교": '{"buy":{"logic":"AND","conditions":[{"left":{"type":"close"},"op":"==","right":{"type":"value","value":1}}]}}',
        "기간 범위 밖": '{"buy":{"logic":"AND","conditions":[{"left":{"type":"ma","period":1},"op":">","right":{"type":"value","value":1}}]}}',
        "매수 조건 없음": '{"buy":{"logic":"AND","conditions":[]}}',
        "왼쪽에 숫자": '{"buy":{"logic":"AND","conditions":[{"left":{"type":"value","value":3},"op":">","right":{"type":"close"}}]}}',
    }
    for title, text in bad_cases.items():
        _, errors = lab.rules_from_json(text)
        log(f"  {title} → {errors[0] if errors else '오류 없음 ❌'}")
        ok &= bool(errors)
    return ok


def test_runs():
    """기존 전략 비교 · 여러 종목 실행 · 거래량 없는 종목 안내"""
    s = BacktestSettings("US", "AAPL", "AAPL", date(2016, 1, 1), date(2020, 12, 31), (), "ma_cross",
                         (("short_window", 20), ("long_window", 60)), 0.001, "USD", False)
    out = lab.run_lab_compare(lab.EXAMPLES["볼린저 하단 반등 (평균 회귀)"], s)
    names = list(out.metrics.columns)
    log(f"  비교 대상 {len(names)}개: {names}")
    ok = len(names) == 5 and names[0].startswith("🧪") and "볼린저 하단(20)" in out.indicators
    multi = lab.run_lab_multi(lab.EXAMPLES["MACD 골든크로스 + 거래량 증가"], ["AAPL", "MSFT", "^GSPC"], ["삼성전자", "없는회사"],
                              date(2016, 1, 1), date(2020, 12, 31))
    log(f"  여러 종목: {list(multi.table['종목'])}, 시장별 {list(multi.summary.index)}, 건너뜀 {len(multi.warnings)}개")
    for w in multi.warnings:
        log(f"    - {w}")
    ok &= len(multi.table) == 3 and set(multi.summary.index) == {"미국", "한국"} and len(multi.warnings) == 2
    ok &= list(multi.table["거래비용"]) == [0.001, 0.001, 0.0025]
    try:
        lab.run_lab_compare({"name": "x", "buy": {"logic": "AND", "conditions": []}}, s)
        ok = False
    except RunnerError as e:
        log(f"  매수 조건 없이 실행 → {e}")
    return ok


def test_same_as_backtest_tab():
    """같은 종목 · 기간 · 비용이면 백테스트 탭, 실험실의 기존 전략, 실험실의 규칙 버전 결과가 모두 같아야 함"""
    ok = True
    for start in (date(2016, 1, 4), date(2017, 6, 1), date(2019, 3, 15)):
        s = BacktestSettings("US", "AAPL", "AAPL", start, date(2020, 12, 31), (), "ma_cross",
                             (("short_window", 20), ("long_window", 60)), 0.001, "USD", False)
        tab = runner.run_pipeline(s).metrics.iloc[:, 0]["누적수익률"]
        out = lab.run_lab_compare(lab.EXAMPLES["이동평균 교차 20/60 (기존 전략과 똑같이)"], s)
        builtin = out.metrics.loc["누적수익률", "이동평균 교차 (20/60)"]
        rule = out.metrics.loc["누적수익률", out.results[0].name]
        same = abs(tab - builtin) < 1e-12 and abs(tab - rule) < 1e-12
        ok &= same
        log(f"  시작 {start}: 백테스트 탭 {tab:+.4%} / 실험실 기존 전략 {builtin:+.4%} / 실험실 규칙 {rule:+.4%} {'✅' if same else '❌'}")
    return ok


def test_plain_words():
    """규칙 → 쉬운 문장, 결과 → 한 줄 결론"""
    ok = True
    cond = {"left": {"type": "rsi", "period": 14}, "op": "<", "right": {"type": "value", "value": 30}}
    text = lab.condition_to_korean(cond)
    ok &= text == "RSI(14) 값이 30보다 작을 때"
    cross = {"left": {"type": "macd"}, "op": "cross_up", "right": {"type": "macd_signal"}}
    ok &= "위로 올라설 때" in lab.condition_to_korean(cross)
    steps = lab.rules_to_steps(lab.EXAMPLES["RSI 눌림목 + 200일선 위 (추세 속 저가 매수)"])
    ok &= len(steps["buy"]) == 2 and steps["buy_join"].startswith("아래 조건을 모두") and len(steps["sell"]) >= 1
    ok &= all(name in lab.EXAMPLE_NOTES for name in lab.EXAMPLES)          # 예시마다 설명이 있는지
    m = pd.DataFrame({"내 전략": [0.12, -0.15, 1.1, 10], "Buy & Hold": [0.10, -0.30, 0.8, 1]},
                     index=["CAGR", "MDD", "샤프지수", "총 거래 횟수"])
    head, reasons = lab.verdict(m, "내 전략", "Buy & Hold")
    ok &= head.startswith("👍") and len(reasons) == 4 and "2.0%p 높아요" in reasons[0] and "덜 떨어졌어요" in reasons[1]
    m2 = pd.DataFrame({"내 전략": [0.05, -0.10, 0.5, 3], "Buy & Hold": [0.10, -0.30, 0.8, 1]},
                      index=["CAGR", "MDD", "샤프지수", "총 거래 횟수"])
    head2, reasons2 = lab.verdict(m2, "내 전략", "Buy & Hold")
    ok &= head2.startswith("🛡️") and "우연일 수" in reasons2[-1]
    log(f"  {text} / {head[:20]}… / {head2[:20]}…")
    return ok


def test_templates():
    """전략 카드: 모든 카드가 올바른 규칙을 만들고, 골든크로스 카드 = 기존 이동평균 교차 전략"""
    from services.lab_templates import TEMPLATES, build_rules, default_params
    ok = True
    d = make_data(3)
    for tid in TEMPLATES:
        rules = build_rules(tid)
        clean, errors = lab.validate_rules(rules)
        good = not errors
        if d is not None and good:
            pos = lab.custom_position(d, clean)
            good &= set(pos.dropna().unique()) <= {0.0, 1.0}
        ok &= good
        log(f"  {TEMPLATES[tid]['emoji']} {TEMPLATES[tid]['name']}: {lab.rules_to_text(clean) if not errors else errors} {'✅' if good else '❌'}")
    # 기본 '눌림목 매수' 카드 = 예시 전략과 같은 조건
    dip, example = build_rules("dip"), lab.EXAMPLES["RSI 눌림목 + 200일선 위 (추세 속 저가 매수)"]
    ok &= dip["buy"] == example["buy"] and dip["sell"] == example["sell"]
    # 짧은 선이 긴 선보다 길면 자동으로 맞춤, 범위 밖 숫자는 범위 안으로
    g = build_rules("golden", {"short": 50, "long": 30})
    ok &= g["buy"]["conditions"][0]["right"]["period"] == 55
    r = build_rules("rsi_simple", {"buy_rsi": 0, "sell_rsi": 999})
    ok &= r["buy"]["conditions"][0]["right"]["value"] == 10 and r["sell"]["conditions"][0]["right"]["value"] == 90
    m = build_rules("macd", {"volume": False})
    ok &= len(m["buy"]["conditions"]) == 1 and len(build_rules("macd")["buy"]["conditions"]) == 2
    ok &= set(default_params("dip")) == {"buy_rsi", "sell_rsi", "trend"}
    if d is not None:
        same = lab.custom_position(d, lab.validate_rules(build_rules("golden", {"short": 20, "long": 60}))[0]) \
            .equals(moving_average_cross(d["Close"], 20, 60))
        log(f"  골든크로스 카드 20/60 = 백테스트 탭 이동평균 교차: {same}")
        ok &= same
    return ok


run_test("0. 백테스트 탭 = 실험실 (같은 설정 같은 결과)", test_same_as_backtest_tab)
run_test("1. 규칙 엔진 = 기존 전략 (이동평균 교차 · RSI)", test_matches_builtin)
run_test("2. 사용자 예시: RSI < 30 그리고 종가 > 200일선", test_user_example)
run_test("3. 볼린저밴드 · MACD · 거래량 이동평균 계산", test_indicators)
run_test("4. 돌파 · AND/OR · 매도 조건 없음 · 매도 우선", test_logic)
run_test("5. 미래 엿보기 없음", test_no_lookahead)
run_test("6. JSON 저장 · 불러오기 · 잘못된 파일", test_json)
run_test("7. 기존 전략 비교 · 여러 종목 실행", test_runs)
run_test("8. 쉬운 문장 · 결과 한 줄 결론", test_plain_words)
run_test("9. 전략 카드 6개", test_templates)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
