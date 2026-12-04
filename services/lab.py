"""
services/lab.py : 전략 실험실 — 사용자가 드롭다운으로 만든 매수/매도 규칙을 실행하는 '규칙 엔진'
==========================================================================
전략 규칙의 모양 (JSON 으로 저장·불러오기 하는 형식 그대로)
    {
      "name": "RSI 눌림목 + 200일선 위",
      "version": 1,
      "buy":  {"logic": "AND", "conditions": [
                 {"left": {"type": "rsi", "period": 14}, "op": "<", "right": {"type": "value", "value": 30}},
                 {"left": {"type": "close"}, "op": ">", "right": {"type": "ma", "period": 200}}
              ]},
      "sell": {"logic": "OR",  "conditions": [
                 {"left": {"type": "rsi", "period": 14}, "op": ">", "right": {"type": "value", "value": 70}}
              ]}
    }
    → "RSI(14) < 30 그리고 종가 > 이동평균(200) 이면 매수, RSI(14) > 70 이면 매도"

작동 방식
  1. 조건마다 왼쪽·오른쪽 값을 날짜별로 계산 (예: RSI, 200일 이동평균)
  2. 조건을 비교해 날짜별 참/거짓 (크다 · 작다 · 상향돌파 · 하향돌파)
  3. 매수 조건들을 AND(모두) 또는 OR(하나라도)로 묶어 '매수 신호', 매도도 마찬가지
  4. 매수 신호 → 보유(1), 매도 신호 → 현금(0), 둘 다 아니면 어제 상태 유지
     같은 날 매수·매도 신호가 동시에 나오면 매도 우선 (보수적으로)
     매도 조건이 하나도 없으면 → '매수 조건이 맞는 동안만' 보유
  5. 기존 전략과 똑같이 shift(1) : 오늘 신호는 내일부터 적용 (미래 엿보기 방지)
"""

import json
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd

import config
from backtest import compare_metrics, get_cost_rate, run_backtest, run_buy_and_hold
from data.loader import check_price_quality, get_price_volume, search_korea_stock
from services.runner import BacktestSettings, RunnerError, find_trade_points
from strategies import STRATEGIES, run_strategy
from strategies.base import signal_to_position
from strategies.rsi import calculate_rsi

# ---------------------------------------------------------------------------
# 1) 고를 수 있는 지표 (드롭다운 목록)
#    key: (화면 이름, 기간이 필요한가, 기본 기간, 가격과 같은 단위인가)
# ---------------------------------------------------------------------------
OPERANDS = {
    "close":       ("종가", False, None, True),
    "ma":          ("이동평균", True, 20, True),
    "rsi":         ("RSI", True, 14, False),
    "bb_upper":    ("볼린저 상단", True, 20, True),
    "bb_middle":   ("볼린저 중단", True, 20, True),
    "bb_lower":    ("볼린저 하단", True, 20, True),
    "macd":        ("MACD 선", False, None, False),
    "macd_signal": ("MACD 시그널", False, None, False),
    "macd_hist":   ("MACD 히스토그램", False, None, False),
    "volume":      ("거래량", False, None, False),
    "volume_ma":   ("거래량 이동평균", True, 20, False),
    "value":       ("숫자", False, None, False),
}
LEFT_TYPES = [k for k in OPERANDS if k != "value"]       # 왼쪽에는 숫자를 둘 수 없음
RIGHT_TYPES = list(OPERANDS)

OPS = {
    ">": "크다 (>)",
    "<": "작다 (<)",
    "cross_up": "상향돌파 ↗",
    "cross_down": "하향돌파 ↘",
}
LOGICS = {"AND": "모두 만족 (AND)", "OR": "하나라도 만족 (OR)"}

BOLLINGER_K = 2.0                  # 볼린저밴드 폭: 중단 ± 2 × 표준편차 (가장 흔한 설정)
MACD_FAST, MACD_SLOW, MACD_SIGNAL = 12, 26, 9
MAX_CONDITIONS = 5
MAX_PERIOD = 400


# ---------------------------------------------------------------------------
# 2) 예시 전략 (처음 화면 · '예시 불러오기')
# ---------------------------------------------------------------------------
def _c(left, op, right):
    return {"left": left, "op": op, "right": right}


EXAMPLES = {
    "RSI 눌림목 + 200일선 위 (추세 속 저가 매수)": {
        "name": "RSI 눌림목 + 200일선 위", "version": 1,
        "buy": {"logic": "AND", "conditions": [
            _c({"type": "rsi", "period": 14}, "<", {"type": "value", "value": 30}),
            _c({"type": "close"}, ">", {"type": "ma", "period": 200}),
        ]},
        "sell": {"logic": "OR", "conditions": [
            _c({"type": "rsi", "period": 14}, ">", {"type": "value", "value": 70}),
            _c({"type": "close"}, "cross_down", {"type": "ma", "period": 200}),
        ]},
    },
    "볼린저 하단 반등 (평균 회귀)": {
        "name": "볼린저 하단 반등", "version": 1,
        "buy": {"logic": "AND", "conditions": [
            _c({"type": "close"}, "cross_up", {"type": "bb_lower", "period": 20}),
        ]},
        "sell": {"logic": "OR", "conditions": [
            _c({"type": "close"}, ">", {"type": "bb_middle", "period": 20}),
        ]},
    },
    "MACD 골든크로스 + 거래량 증가": {
        "name": "MACD 골든크로스 + 거래량", "version": 1,
        "buy": {"logic": "AND", "conditions": [
            _c({"type": "macd"}, "cross_up", {"type": "macd_signal"}),
            _c({"type": "volume"}, ">", {"type": "volume_ma", "period": 20}),
        ]},
        "sell": {"logic": "OR", "conditions": [
            _c({"type": "macd"}, "cross_down", {"type": "macd_signal"}),
        ]},
    },
    "이동평균 교차 20/60 (기존 전략과 똑같이)": {
        "name": "이동평균 교차 20/60 (규칙 버전)", "version": 1,
        "buy": {"logic": "AND", "conditions": [
            _c({"type": "ma", "period": 20}, "cross_up", {"type": "ma", "period": 60}),
        ]},
        "sell": {"logic": "OR", "conditions": [
            _c({"type": "ma", "period": 20}, "cross_down", {"type": "ma", "period": 60}),
        ]},
    },
}
DEFAULT_RULES = EXAMPLES["RSI 눌림목 + 200일선 위 (추세 속 저가 매수)"]


def default_condition() -> dict:
    """'조건 추가' 버튼을 누르면 들어가는 기본 조건"""
    return _c({"type": "close"}, ">", {"type": "ma", "period": 20})


# ---------------------------------------------------------------------------
# 3) 규칙 검사 · 글자로 바꾸기 · JSON
# ---------------------------------------------------------------------------
def _check_operand(op: dict, side: str, where: str, errors: list) -> dict:
    """지표 하나가 올바른지 검사하고 깔끔한 모양으로 돌려줌"""
    if not isinstance(op, dict) or op.get("type") not in OPERANDS:
        errors.append(f"{where}: 알 수 없는 지표예요 ({op.get('type') if isinstance(op, dict) else op}).")
        return {"type": "close"}
    kind = op["type"]
    if side == "left" and kind == "value":
        errors.append(f"{where}: 왼쪽에는 숫자를 둘 수 없어요.")
    _, needs_period, default_period, _ = OPERANDS[kind]
    clean = {"type": kind}
    if needs_period:
        period = op.get("period", default_period)
        if not isinstance(period, (int, float)) or int(period) != period or not 2 <= period <= MAX_PERIOD:
            errors.append(f"{where}: 기간은 2 ~ {MAX_PERIOD} 사이 정수여야 해요 (입력값: {period}).")
            period = default_period
        clean["period"] = int(period)
    if kind == "value":
        value = op.get("value")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            errors.append(f"{where}: 숫자 값이 필요해요.")
            value = 0
        clean["value"] = float(value)
    return clean


def validate_rules(data) -> tuple[dict, list]:
    """
    규칙(사전 또는 JSON 에서 읽은 값)이 올바른지 검사
    돌려주는 값: (깔끔하게 정리한 규칙, 오류 문장 목록). 오류가 없으면 목록이 비어 있음
    """
    errors = []
    if not isinstance(data, dict):
        return dict(DEFAULT_RULES), ["전략 파일 형식이 아니에요 (맨 바깥이 { } 사전이어야 해요)."]
    rules = {"name": str(data.get("name") or "내 전략")[:60], "version": 1}
    for side, side_name in (("buy", "매수"), ("sell", "매도")):
        block = data.get(side, {"logic": "AND", "conditions": []})
        if not isinstance(block, dict):
            errors.append(f"{side_name} 규칙 형식이 올바르지 않아요.")
            block = {}
        logic = block.get("logic", "AND")
        if logic not in LOGICS:
            errors.append(f"{side_name} 규칙의 묶는 방식은 AND 또는 OR 이어야 해요 (입력값: {logic}).")
            logic = "AND"
        conditions = block.get("conditions", [])
        if not isinstance(conditions, list):
            errors.append(f"{side_name} 조건 목록 형식이 올바르지 않아요.")
            conditions = []
        if len(conditions) > MAX_CONDITIONS:
            errors.append(f"{side_name} 조건은 최대 {MAX_CONDITIONS}개까지예요.")
            conditions = conditions[:MAX_CONDITIONS]
        clean = []
        for i, cond in enumerate(conditions, start=1):
            where = f"{side_name} 조건 {i}"
            if not isinstance(cond, dict):
                errors.append(f"{where}: 형식이 올바르지 않아요.")
                continue
            if cond.get("op") not in OPS:
                errors.append(f"{where}: 비교 방법은 >, <, cross_up, cross_down 중 하나여야 해요 (입력값: {cond.get('op')}).")
            clean.append({
                "left": _check_operand(cond.get("left"), "left", where, errors),
                "op": cond.get("op") if cond.get("op") in OPS else ">",
                "right": _check_operand(cond.get("right"), "right", where, errors),
            })
        rules[side] = {"logic": logic, "conditions": clean}
    if not rules["buy"]["conditions"]:
        errors.append("매수 조건이 최소 1개는 있어야 해요.")
    return rules, errors


def rules_from_json(text: str) -> tuple[dict, list]:
    """JSON 글자 → 규칙 (파일 불러오기용)"""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        return dict(DEFAULT_RULES), [f"JSON 파일을 읽지 못했어요: {error.msg} ({error.lineno}번째 줄)"]
    return validate_rules(data)


def rules_to_json(rules: dict) -> str:
    """규칙 → 사람이 읽기 좋은 JSON 글자 (파일 저장용, 한글 그대로)"""
    return json.dumps(rules, ensure_ascii=False, indent=2)


def operand_text(op: dict) -> str:
    """지표 → 글자 (예: {'type':'ma','period':200} → '이동평균(200)')"""
    name, needs_period, _, _ = OPERANDS[op["type"]]
    if op["type"] == "value":
        value = op["value"]
        return f"{value:g}"
    return f"{name}({op['period']})" if needs_period else name


def rules_to_text(rules: dict) -> str:
    """규칙 전체 → 한 문장 (예: 'RSI(14) < 30 그리고 종가 > 이동평균(200) 이면 매수, ...')"""
    symbols = {">": ">", "<": "<", "cross_up": "상향돌파", "cross_down": "하향돌파"}

    def side_text(block):
        joiner = " 그리고 " if block["logic"] == "AND" else " 또는 "
        return joiner.join(f"{operand_text(c['left'])} {symbols[c['op']]} {operand_text(c['right'])}"
                           for c in block["conditions"])

    buy = side_text(rules["buy"]) or "(조건 없음)"
    if rules["sell"]["conditions"]:
        return f"{buy} 이면 매수, {side_text(rules['sell'])} 이면 매도"
    return f"{buy} 인 동안 보유 (매도 조건이 없어서 매수 조건이 깨지면 매도)"


# 예시 전략마다 '왜 이렇게 사고파는지' 한 줄 설명 (전략 실험실 ① 단계에 보여줌)
EXAMPLE_NOTES = {
    "RSI 눌림목 + 200일선 위 (추세 속 저가 매수)":
        "길게 보면 오르는 중(200일선 위)인데 잠깐 많이 빠졌을 때(RSI 30 아래) 사서, 많이 올랐을 때(RSI 70 위) 팔아요.",
    "볼린저 하단 반등 (평균 회귀)":
        "가격이 평소 범위(볼린저 띠) 아래로 떨어지면 '너무 싸졌다'고 보고 사서, 평균(중단)으로 돌아오면 팔아요.",
    "MACD 골든크로스 + 거래량 증가":
        "상승 힘이 세지기 시작할 때(MACD 상향돌파) 거래까지 활발하면 사서, 힘이 꺾이면(하향돌파) 팔아요.",
    "이동평균 교차 20/60 (기존 전략과 똑같이)":
        "백테스트 탭의 '이동평균 교차' 전략을 규칙으로 똑같이 만든 거예요. 두 탭 결과가 같은지 확인할 때 써요.",
}


def condition_to_korean(cond: dict) -> str:
    """
    조건 하나 → 쉬운 문장
      {'left': RSI(14), 'op': '<', 'right': 30} → 'RSI(14) 값이 30보다 작을 때'
    (받침에 따라 바뀌는 '이/가' 를 피하려고 '값이' 로 통일)
    """
    left, right = operand_text(cond["left"]), operand_text(cond["right"])
    return {
        ">": f"{left} 값이 {right}보다 클 때",
        "<": f"{left} 값이 {right}보다 작을 때",
        "cross_up": f"{left} 값이 {right} 위로 올라설 때 (상향돌파)",
        "cross_down": f"{left} 값이 {right} 아래로 내려갈 때 (하향돌파)",
    }[cond["op"]]


def rules_to_steps(rules: dict) -> dict:
    """규칙 → {'buy': [문장...], 'sell': [문장...], 'buy_join': '모두' , 'sell_note': ...} (화면의 '한눈에 보기' 용)"""
    def side(block):
        return [condition_to_korean(c) for c in block["conditions"]]
    return {
        "buy": side(rules["buy"]), "buy_join": "아래 조건을 모두 만족하면" if rules["buy"]["logic"] == "AND"
        else "아래 조건 중 하나라도 만족하면",
        "sell": side(rules["sell"]), "sell_join": "아래 조건을 모두 만족하면" if rules["sell"]["logic"] == "AND"
        else "아래 조건 중 하나라도 만족하면",
    }


def verdict(metrics: pd.DataFrame, mine: str, bh: str) -> tuple[str, list[str]]:
    """
    결과를 쉬운 말로 요약 → (한 줄 결론, 근거 문장들)
      metrics : compare_metrics 표 (행 = 지표 이름, 열 = 전략 이름)
    """
    def val(name, col):
        v = metrics.loc[name, col] if name in metrics.index else float("nan")
        return float(v) if v is not None and pd.notna(v) else float("nan")

    c_m, c_b = val("CAGR", mine), val("CAGR", bh)
    d_m, d_b = val("MDD", mine), val("MDD", bh)              # MDD 는 음수 (예: -0.25)
    s_m, s_b = val("샤프지수", mine), val("샤프지수", bh)
    trades = val("총 거래 횟수", mine)
    reasons = []
    if pd.notna(c_m) and pd.notna(c_b):
        word = "높아요" if c_m > c_b else "낮아요"
        reasons.append(f"연평균 수익률(CAGR) {c_m:+.1%} — 그냥 사서 들고 있기(Buy & Hold) {c_b:+.1%}보다 {abs(c_m - c_b) * 100:.1f}%p {word}.")
    if pd.notna(d_m) and pd.notna(d_b):
        word = "덜 떨어졌어요" if d_m > d_b else "더 떨어졌어요"
        reasons.append(f"최대 낙폭(MDD) {d_m:.1%} — Buy & Hold {d_b:.1%}보다 {word}.")
    if pd.notna(s_m) and pd.notna(s_b):
        word = "좋아요" if s_m > s_b else "나빠요"
        reasons.append(f"위험 대비 수익(샤프지수) {s_m:.2f} — Buy & Hold {s_b:.2f}보다 {word}.")
    if pd.notna(trades):
        note = " 거래가 너무 적어서 우연일 수 있어요." if trades <= 5 else ""
        reasons.append(f"매수 · 매도를 모두 합쳐 {int(trades)}번 거래했어요.{note}")

    if pd.isna(s_m) or pd.isna(s_b):
        headline = "🤔 비교할 수 있는 결과가 부족해요. 기간을 늘려 보세요."
    elif s_m > s_b and d_m >= d_b:
        headline = "👍 그냥 들고 있는 것보다 위험 대비 성과가 좋고, 덜 떨어졌어요. '여러 종목에 한 번에'로도 통하는지 확인해 보세요."
    elif s_m > s_b:
        headline = "🙂 위험 대비 성과는 더 좋지만, 크게 떨어진 적도 있어요."
    elif d_m > d_b:
        headline = "🛡️ 수익은 덜하지만 덜 떨어지는 '방어형' 이에요. 큰 손실이 싫다면 의미가 있어요."
    else:
        headline = "🤔 이 종목 · 기간에선 그냥 사서 들고 있는 것보다 나은 점이 뚜렷하지 않아요."
    return headline, reasons


def uses_volume(rules: dict) -> bool:
    """규칙에 거래량 지표가 들어 있는지"""
    return any(side_op["type"] in ("volume", "volume_ma")
               for side in ("buy", "sell") for c in rules[side]["conditions"] for side_op in (c["left"], c["right"]))


def warmup_days(rules: dict) -> int:
    """지표 계산에 필요한 준비 기간 (가장 긴 기간 × 2 + 여유, MACD 는 26일 지수평균 기준)"""
    longest = 0
    for side in ("buy", "sell"):
        for c in rules[side]["conditions"]:
            for op in (c["left"], c["right"]):
                if op["type"].startswith("macd"):
                    longest = max(longest, MACD_SLOW + MACD_SIGNAL)
                longest = max(longest, op.get("period", 0) or 0)
    return max(longest * 2 + 30, config.MIN_WARMUP_DAYS)   # 최소 300거래일 (백테스트 탭과 같은 기준)


# ---------------------------------------------------------------------------
# 4) 지표 계산 · 조건 평가 · 포지션
# ---------------------------------------------------------------------------
def compute_operand(op: dict, data: pd.DataFrame) -> pd.Series:
    """
    지표 하나를 날짜별로 계산
      data : 열이 Close(종가), Volume(거래량) 인 표
    볼린저밴드 : 중단 = n일 이동평균, 상단/하단 = 중단 ± 2 × n일 표준편차 (표본이 아닌 모집단 표준편차, 관례)
    MACD      : 12일 지수이동평균 − 26일 지수이동평균, 시그널 = MACD 의 9일 지수이동평균
    """
    close, kind = data["Close"], op["type"]
    period = op.get("period")
    if kind == "close":
        return close
    if kind == "value":
        return pd.Series(op["value"], index=data.index)
    if kind == "ma":
        return close.rolling(period).mean()
    if kind == "rsi":
        return calculate_rsi(close, period)          # 기존 RSI 전략과 똑같은 계산
    if kind.startswith("bb_"):
        middle = close.rolling(period).mean()
        width = BOLLINGER_K * close.rolling(period).std(ddof=0)
        return {"bb_upper": middle + width, "bb_middle": middle, "bb_lower": middle - width}[kind]
    if kind.startswith("macd"):
        macd = (close.ewm(span=MACD_FAST, adjust=False).mean()
                - close.ewm(span=MACD_SLOW, adjust=False).mean())
        signal = macd.ewm(span=MACD_SIGNAL, adjust=False).mean()
        return {"macd": macd, "macd_signal": signal, "macd_hist": macd - signal}[kind]
    if kind == "volume":
        return data["Volume"]
    if kind == "volume_ma":
        return data["Volume"].rolling(period).mean()
    raise ValueError(f"알 수 없는 지표: {kind}")


def evaluate_condition(cond: dict, data: pd.DataFrame) -> pd.Series:
    """
    조건 하나 → 날짜별 참/거짓
      크다/작다 : 오늘 왼쪽 값과 오른쪽 값을 비교
      상향돌파  : 어제는 왼쪽 ≤ 오른쪽, 오늘은 왼쪽 > 오른쪽 (아래에서 위로 뚫음)
      하향돌파  : 어제는 왼쪽 ≥ 오른쪽, 오늘은 왼쪽 < 오른쪽 (위에서 아래로 뚫음)
    값이 아직 계산되지 않은 날(NaN)은 항상 거짓
    """
    left = compute_operand(cond["left"], data)
    right = compute_operand(cond["right"], data)
    valid = left.notna() & right.notna()
    if cond["op"] == ">":
        return valid & (left > right)
    if cond["op"] == "<":
        return valid & (left < right)
    both_valid = valid & valid.shift(1, fill_value=False)
    above = left > right
    above_yesterday = above.shift(1, fill_value=False)
    if cond["op"] == "cross_up":
        return both_valid & above & ~above_yesterday
    below = left < right
    below_yesterday = below.shift(1, fill_value=False)
    return both_valid & below & ~below_yesterday


def _combine(block: dict, data: pd.DataFrame) -> pd.Series:
    """조건 여러 개를 AND(모두) 또는 OR(하나라도)로 묶기"""
    results = [evaluate_condition(c, data) for c in block["conditions"]]
    if not results:
        return pd.Series(False, index=data.index)
    combined = results[0]
    for r in results[1:]:
        combined = (combined & r) if block["logic"] == "AND" else (combined | r)
    return combined


def custom_position(data: pd.DataFrame, rules: dict) -> pd.Series:
    """규칙 → 날짜별 포지션 (1=보유, 0=현금). 기존 전략과 똑같이 shift(1) 포함"""
    buy = _combine(rules["buy"], data)
    if not rules["sell"]["conditions"]:
        signal = buy.astype(float)                   # 매수 조건이 맞는 날만 보유
    else:
        sell = _combine(rules["sell"], data)
        signal = pd.Series(np.nan, index=data.index)
        signal[buy] = 1
        signal[sell] = 0                              # 같은 날 둘 다면 매도 우선
    return signal_to_position(signal)


# ---------------------------------------------------------------------------
# 5) 데이터 불러오기
# ---------------------------------------------------------------------------
def _load(ticker: str, rules: dict, start, end):
    """준비 기간을 붙여 종가 + 거래량을 불러오고, 거래량이 필요한데 없으면 친절한 오류"""
    loaded = get_price_volume(ticker, start - timedelta(days=int(warmup_days(rules) * 1.5) + 10), end)
    if not loaded.ok:
        raise RunnerError(loaded.error)
    data = loaded.data
    if uses_volume(rules) and (data["Volume"].fillna(0) <= 0).mean() > 0.5:
        raise RunnerError(f"'{ticker}'은(는) 거래량 데이터가 없어서 거래량 조건을 쓸 수 없어요. (지수는 거래량이 없는 경우가 많아요)")
    in_range = data[data.index >= pd.Timestamp(start)]
    if len(in_range) < 60:
        raise RunnerError(f"'{ticker}'의 선택 기간 데이터가 너무 적어요 ({len(in_range)}거래일).")
    return data, in_range, loaded.source


def _lagged(position: pd.Series, lag: int) -> pd.Series:
    """보수적 체결(하루 더 늦게) 설정 반영"""
    return position.shift(lag - 1).fillna(0) if lag > 1 else position


# ---------------------------------------------------------------------------
# 6) ① 기존 전략과 비교 (사이드바 종목)
# ---------------------------------------------------------------------------
@dataclass
class LabCompareOutput:
    rules: dict
    settings: BacktestSettings
    results: list                    # [내 전략, 기존 전략들..., Buy & Hold]
    metrics: pd.DataFrame
    curves: pd.DataFrame
    prices: pd.Series
    trade_points: pd.DataFrame
    indicators: dict                 # 주가 차트에 겹쳐 그릴 지표
    rsi_levels: tuple | None
    warnings: list = field(default_factory=list)


def run_lab_compare(rules: dict, s: BacktestSettings) -> LabCompareOutput:
    rules, errors = validate_rules(rules)
    if errors:
        raise RunnerError(" / ".join(errors))
    data, in_range, source = _load(s.ticker, rules, s.start, s.end)
    idx = in_range.index
    prices = in_range["Close"]
    capital = config.INITIAL_CAPITAL_BY_CURRENCY["KRW" if s.ticker.endswith((".KS", ".KQ")) else "USD"]

    my_position = _lagged(custom_position(data, rules), s.execution_lag).reindex(idx).fillna(0)
    mine = run_backtest(prices, my_position, cost_rate=s.cost_rate, initial_capital=capital,
                        name=f"🧪 {rules['name']}")
    results = [mine]
    for key, spec in STRATEGIES.items():          # 기존 전략은 기본 파라미터로
        pos = _lagged(run_strategy(key, data["Close"]), s.execution_lag).reindex(idx).fillna(0)
        params = "/".join(str(p.default) for p in spec.params)
        results.append(run_backtest(prices, pos, cost_rate=s.cost_rate, initial_capital=capital,
                                    name=f"{spec.name} ({params})"))
    results.append(run_buy_and_hold(prices, cost_rate=s.cost_rate, initial_capital=capital,
                                    name=f"Buy & Hold ({s.name})"))
    metrics = compare_metrics(results)
    curves = pd.DataFrame({r.name: r.equity / capital for r in results})

    # 주가 차트에 겹칠 지표: 가격 단위 지표(이동평균 · 볼린저)와 RSI
    indicators, rsi_levels = {}, None
    for side in ("buy", "sell"):
        for c in rules[side]["conditions"]:
            for op in (c["left"], c["right"]):
                if OPERANDS[op["type"]][3] and op["type"] != "close":
                    indicators[operand_text(op)] = compute_operand(op, data).reindex(idx)
                if op["type"] == "rsi" and "RSI" not in indicators:
                    indicators["RSI"] = compute_operand(op, data).reindex(idx)
                    levels = [c2["right"]["value"] for b in ("buy", "sell") for c2 in rules[b]["conditions"]
                              if c2["left"]["type"] == "rsi" and c2["right"]["type"] == "value"]
                    rsi_levels = (min(levels), max(levels)) if len(levels) >= 2 else (30, 70)

    warnings = check_price_quality(prices, s.ticker, source)
    if mine.position.sum() == 0:
        warnings.append("이 기간에는 매수 조건이 한 번도 맞지 않아 계속 현금이었어요. 조건을 완화해 보세요.")
    return LabCompareOutput(
        rules=rules, settings=s, results=results, metrics=metrics, curves=curves, prices=prices,
        trade_points=find_trade_points(mine.position, prices), indicators=indicators,
        rsi_levels=rsi_levels, warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 7) ② 나스닥 · 코스피 종목에 한 번에
# ---------------------------------------------------------------------------
@dataclass
class LabMultiOutput:
    rules: dict
    table: pd.DataFrame              # 종목별 결과
    summary: pd.DataFrame            # 시장별 평균
    period: tuple
    warnings: list = field(default_factory=list)


def run_lab_multi(rules: dict, us_tickers: list, kr_queries: list, start, end, execution_lag: int = 1) -> LabMultiOutput:
    """
    같은 규칙을 여러 미국 · 한국 종목에 똑같이 적용
    거래비용은 시장별 기본값 (미국 0.10%, 한국 0.25%), 수익률은 각 종목의 원래 통화 기준
    """
    rules, errors = validate_rules(rules)
    if errors:
        raise RunnerError(" / ".join(errors))
    targets, warnings = [], []
    for t in [x.strip().upper() for x in us_tickers if x.strip()]:
        targets.append(("미국", t, t))
    for q in [x.strip() for x in kr_queries if x.strip()]:
        found = search_korea_stock(q, limit=1)
        if not found.ok:
            warnings.append(f"{q}: {found.error}")
            continue
        targets.append(("한국", found.data[0]["ticker"], found.data[0]["name"]))
    if not targets:
        raise RunnerError("실행할 종목이 없어요. 미국 티커나 한국 종목명을 입력해 주세요.")

    rows = []
    for market, ticker, name in targets:
        try:
            data, in_range, _ = _load(ticker, rules, start, end)
        except RunnerError as error:
            warnings.append(f"{name}: {error}")
            continue
        cost = get_cost_rate("KR" if market == "한국" else "US")
        prices = in_range["Close"]
        pos = _lagged(custom_position(data, rules), execution_lag).reindex(in_range.index).fillna(0)
        mine = run_backtest(prices, pos, cost_rate=cost, initial_capital=1, name="내 전략")
        bh = run_buy_and_hold(prices, cost_rate=cost, initial_capital=1, name="Buy & Hold")
        m = compare_metrics([mine, bh])
        rows.append({
            "시장": market, "종목": name, "티커": ticker,
            "전략 CAGR": m.loc["CAGR", "내 전략"], "B&H CAGR": m.loc["CAGR", "Buy & Hold"],
            "초과 CAGR": m.loc["CAGR", "내 전략"] - m.loc["CAGR", "Buy & Hold"],
            "전략 MDD": m.loc["MDD", "내 전략"], "B&H MDD": m.loc["MDD", "Buy & Hold"],
            "전략 샤프": m.loc["샤프지수", "내 전략"], "B&H 샤프": m.loc["샤프지수", "Buy & Hold"],
            "승률": m.loc["승률", "내 전략"], "총 거래 횟수": m.loc["총 거래 횟수", "내 전략"],
            "보유 비율": m.loc["보유 비율", "내 전략"], "거래비용": cost,
        })
    if not rows:
        raise RunnerError("불러온 종목이 없어요. " + " / ".join(warnings))
    table = pd.DataFrame(rows)
    summary = table.groupby("시장").agg(
        종목_수=("종목", "count"),
        평균_전략_CAGR=("전략 CAGR", "mean"),
        평균_BH_CAGR=("B&H CAGR", "mean"),
        평균_초과_CAGR=("초과 CAGR", "mean"),
        평균_전략_샤프=("전략 샤프", "mean"),
        평균_전략_MDD=("전략 MDD", "mean"),
        BH보다_샤프_높은_종목=("전략 샤프", lambda s: int((s > table.loc[s.index, "B&H 샤프"]).sum())),
    )
    return LabMultiOutput(rules=rules, table=table, summary=summary, period=(start, end), warnings=warnings)
