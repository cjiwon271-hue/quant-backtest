"""
services/lab_templates.py : 전략 실험실 '쉽게 고르기' 의 전략 카드 6개
==========================================================================
조건을 하나하나 만들지 않아도, 카드를 고르고 숫자(슬라이더)만 움직이면 규칙이 완성돼요.
카드 하나 = 이름 · 한 줄 설명 · 조절할 숫자들 · 숫자로 규칙을 만드는 함수(build)

만들어진 규칙은 '직접 만들기' 와 똑같은 형식이라서, 같은 엔진(services/lab.py)으로 실행돼요.
"""

from __future__ import annotations


def _c(left, op, right):
    return {"left": left, "op": op, "right": right}


def _rules(name, buy, sell, buy_logic="AND", sell_logic="OR"):
    return {"name": name, "version": 1,
            "buy": {"logic": buy_logic, "conditions": buy},
            "sell": {"logic": sell_logic, "conditions": sell}}


# ---------------------------------------------------------------------------
# 카드마다 규칙 만드는 함수 (p = 슬라이더 값 사전)
# ---------------------------------------------------------------------------
def _dip(p):
    rsi = {"type": "rsi", "period": 14}
    trend = {"type": "ma", "period": int(p["trend"])}
    return _rules(f"눌림목 매수 (RSI {p['buy_rsi']}/{p['sell_rsi']}, {p['trend']}일선)",
                  [_c(rsi, "<", {"type": "value", "value": float(p["buy_rsi"])}), _c({"type": "close"}, ">", trend)],
                  [_c(rsi, ">", {"type": "value", "value": float(p["sell_rsi"])}), _c({"type": "close"}, "cross_down", trend)])


def _golden(p):
    short, long = int(p["short"]), int(p["long"])
    if short >= long:                                   # 짧은 선이 긴 선보다 길면 의미가 없어서 자동으로 맞춤
        long = short + 5
    s, l = {"type": "ma", "period": short}, {"type": "ma", "period": long}
    return _rules(f"골든크로스 ({short}/{long}일)", [_c(s, "cross_up", l)], [_c(s, "cross_down", l)])


def _bb_bounce(p):
    n = int(p["period"])
    return _rules(f"볼린저 반등 ({n}일)",
                  [_c({"type": "close"}, "cross_up", {"type": "bb_lower", "period": n})],
                  [_c({"type": "close"}, ">", {"type": "bb_middle", "period": n})])


def _breakout(p):
    n, exit_n = int(p["period"]), int(p["exit"])
    return _rules(f"돌파 매수 ({n}일 밴드, {exit_n}일선 이탈 시 매도)",
                  [_c({"type": "close"}, "cross_up", {"type": "bb_upper", "period": n})],
                  [_c({"type": "close"}, "cross_down", {"type": "ma", "period": exit_n})])


def _macd(p):
    buy = [_c({"type": "macd"}, "cross_up", {"type": "macd_signal"})]
    if p["volume"]:
        buy.append(_c({"type": "volume"}, ">", {"type": "volume_ma", "period": 20}))
    return _rules("MACD 상승 전환" + (" + 거래량" if p["volume"] else ""),
                  buy, [_c({"type": "macd"}, "cross_down", {"type": "macd_signal"})])


def _rsi_simple(p):
    rsi = {"type": "rsi", "period": int(p["period"])}
    return _rules(f"RSI 역추세 ({p['period']}일, {p['buy_rsi']}/{p['sell_rsi']})",
                  [_c(rsi, "<", {"type": "value", "value": float(p["buy_rsi"])})],
                  [_c(rsi, ">", {"type": "value", "value": float(p["sell_rsi"])})])


# ---------------------------------------------------------------------------
# 카드 목록
#   params: (키, 화면 이름, 최소, 최대, 기본, 간격, 설명)  ← 간격이 None 이면 켜기/끄기 스위치
# ---------------------------------------------------------------------------
TEMPLATES = {
    "dip": {
        "emoji": "🛒", "name": "눌림목 매수", "tag": "추세 + 저가 매수",
        "summary": "길게 보면 오르는 종목이 잠깐 많이 빠졌을 때 사요.",
        "params": [
            ("buy_rsi", "얼마나 빠지면 살까? (RSI)", 10, 45, 30, 1, "RSI 가 이 숫자보다 낮으면 '많이 빠짐'. 낮출수록 더 많이 빠져야 사요 (거래 줄어듦)."),
            ("sell_rsi", "얼마나 오르면 팔까? (RSI)", 55, 90, 70, 1, "RSI 가 이 숫자보다 높으면 '많이 오름' 으로 보고 팔아요."),
            ("trend", "추세선 (이동평균 일수)", 50, 300, 200, 10, "종가가 이 이동평균선 위에 있을 때만 사요. 200일선은 '장기 상승 중' 의 대표 기준이에요."),
        ],
        "build": _dip,
    },
    "golden": {
        "emoji": "✨", "name": "골든크로스", "tag": "추세 따라가기",
        "summary": "짧은 평균선이 긴 평균선을 위로 뚫으면 사고, 아래로 뚫으면 팔아요.",
        "params": [
            ("short", "짧은 선 (일)", 5, 60, 20, 1, "최근 흐름을 보는 선. 짧을수록 빨리 반응하지만 헛신호도 많아요."),
            ("long", "긴 선 (일)", 20, 250, 60, 5, "큰 흐름을 보는 선. 짧은 선보다 길어야 해요."),
        ],
        "build": _golden,
    },
    "bb_bounce": {
        "emoji": "🎯", "name": "볼린저 반등", "tag": "평균으로 돌아오기",
        "summary": "가격이 평소 범위 아래로 빠졌다가 다시 올라오면 사고, 평균에 닿으면 팔아요.",
        "params": [
            ("period", "평소 범위 계산 기간 (일)", 10, 60, 20, 1, "이 기간 평균 ± 2 표준편차를 '평소 범위(볼린저 띠)' 로 봐요."),
        ],
        "build": _bb_bounce,
    },
    "breakout": {
        "emoji": "🚀", "name": "돌파 매수", "tag": "강한 상승 올라타기",
        "summary": "가격이 평소 범위 위로 힘차게 뚫고 나가면 사고, 평균선 아래로 꺾이면 팔아요.",
        "params": [
            ("period", "평소 범위 계산 기간 (일)", 10, 60, 20, 1, "이 기간 볼린저 띠 상단을 뚫으면 '강한 상승' 으로 봐요."),
            ("exit", "팔 때 기준선 (이동평균 일수)", 5, 60, 20, 1, "종가가 이 이동평균선 아래로 내려가면 팔아요. 짧을수록 빨리 팔아요."),
        ],
        "build": _breakout,
    },
    "macd": {
        "emoji": "📈", "name": "MACD 상승 전환", "tag": "힘이 바뀌는 순간",
        "summary": "하락하던 힘이 상승으로 바뀌는 순간(MACD 골든크로스)에 사고, 다시 꺾이면 팔아요.",
        "params": [
            ("volume", "거래량이 평소보다 많을 때만 사기", None, None, True, None, "켜 두면 거래가 활발할 때만 사서 헛신호가 줄어요."),
        ],
        "build": _macd,
    },
    "rsi_simple": {
        "emoji": "🔄", "name": "RSI 역추세", "tag": "많이 빠지면 사고, 많이 오르면 팔기",
        "summary": "추세와 상관없이 RSI 만 보고, 과매도에서 사고 과매수에서 팔아요.",
        "params": [
            ("buy_rsi", "살 때 RSI", 10, 45, 30, 1, "이 숫자보다 낮으면 사요."),
            ("sell_rsi", "팔 때 RSI", 55, 90, 70, 1, "이 숫자보다 높으면 팔아요."),
            ("period", "RSI 계산 기간 (일)", 7, 28, 14, 1, "보통 14일. 짧을수록 더 자주 움직여요."),
        ],
        "build": _rsi_simple,
    },
}
DEFAULT_TEMPLATE = "dip"


def default_params(template_id: str) -> dict:
    return {key: default for key, _, _, _, default, _, _ in TEMPLATES[template_id]["params"]}


def build_rules(template_id: str, params: dict | None = None) -> dict:
    """카드 + 숫자 → 규칙 (빠진 숫자는 기본값, 범위를 벗어난 숫자는 범위 안으로)"""
    spec = TEMPLATES[template_id]
    values = default_params(template_id)
    for key, _, low, high, default, step, _ in spec["params"]:
        if params and key in params:
            v = params[key]
            if step is None:
                values[key] = bool(v)
            else:
                values[key] = type(default)(min(max(v, low), high))
    return spec["build"](values)
