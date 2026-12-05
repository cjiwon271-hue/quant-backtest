"""
ui/linecharts.py : 시간에 따라 변하는 선 그래프를 '주식 차트처럼' 확대 · 이동되게 그리기
==========================================================================
누적수익률 비교 · 낙폭 · 학습/검증 누적수익률 · 롤링 지표 · 평가금액 추이를
트레이딩뷰 엔진(components/tvchart, 선 그래프 모드)으로 그려요.
  - 확대 + · 축소 − 버튼, 기간 버튼(1개월 ~ 전체), 두 손가락 벌리기 · 마우스 휠, 좌우로 끌어 이동
  - 확대한 구간에 맞춰 세로축이 저절로 맞춰져요 (Plotly 는 안 됨)
  - 누르고 있으면(마우스를 올리면) 그날의 모든 선 값이 위에 나와요
계산은 하지 않고, 이미 계산된 곡선 · 시리즈를 받아 모양만 정해요. (색은 ui/theme.py)
"""

from __future__ import annotations

import pandas as pd

from backtest import drawdown_series
from ui import theme as T
from ui.tvchart import tv_lines


def _key(prefix: str, *series) -> str:
    """데이터가 바뀌면 차트를 새로 그리도록: 길이 · 처음 · 마지막 값 + 화면 설정"""
    bits = []
    for s in series:
        s = pd.Series(s).dropna()
        bits.append(f"{len(s)}:{s.index[0] if len(s) else ''}:{float(s.iloc[-1]) if len(s) else 0:.6g}")
    return f"{prefix}|{'|'.join(bits)}|{T.mode()}|{T.colors_style()}"


def _bench(i: int) -> str:
    s = T.SERIES
    return [s[1], s[4], s[3], s[5], s[6]][i % 5]


def equity(curves: pd.DataFrame, strategy_name: str, buy_hold_name: str, key: str, title: str = "누적수익률 비교"):
    """전략 · Buy & Hold · 벤치마크 누적수익률(%) — 출발선 1.0 곡선을 받아 (곡선 − 1) × 100 으로"""
    lines, bench_i = [], 0
    for name in curves.columns:
        pct = (curves[name] - 1) * 100
        if name == strategy_name:
            style = {"color": T.ACCENT, "width": 3}
        elif name == buy_hold_name:
            style = {"color": T.TEXT_2, "width": 2, "dash": True}
        else:
            style = {"color": _bench(bench_i), "width": 2}
            bench_i += 1
        lines.append({"name": name, "values": pct, **style})
    order = sorted(range(len(lines)), key=lambda i: lines[i]["name"] != strategy_name)   # 전략을 맨 앞(오른쪽 축 값 표시)
    lines = [lines[i] for i in order]
    tv_lines(lines, _key(key, *[ln["values"] for ln in lines]), title, fmt="pct", base=0.0, key=key)


def drawdown(results: list, key: str, title: str = "최고점 대비 낙폭"):
    """BacktestResult 목록 (첫 번째 = 전략, 두 번째 = Buy & Hold) → 낙폭(%)"""
    lines = []
    for i, result in enumerate(results):
        dd = drawdown_series(result.returns) * 100
        lines.append({"name": result.name, "values": dd, "color": T.ACCENT if i == 0 else T.TEXT_2,
                      "width": 2 if i == 0 else 1.5, "dash": i > 0})
    tv_lines(lines, _key(key, *[ln["values"] for ln in lines]), title, fmt="pct", base=0.0, height=280, key=key)


def split_equity(curves: pd.DataFrame, split_date, key: str, title: str = "학습 · 검증 누적수익률"):
    """학습/검증 경계 날짜 위에 표시"""
    palette = [T.ACCENT, T.SERIES[1], T.TEXT_2]
    lines = []
    for i, name in enumerate(curves.columns):
        lines.append({"name": name, "values": (curves[name] - 1) * 100, "color": palette[i % 3],
                      "width": 3 if i == 0 else 2, "dash": name == "Buy & Hold"})
    tv_lines(lines, _key(key, *[ln["values"] for ln in lines]), title, fmt="pct", base=0.0,
             marker={"date": split_date, "text": "여기부터 검증"}, key=key)


def rolling(rolling_tables: dict, column: str, title: str, key: str, percent: bool = False, hline: float | None = None,
            hline_text: str = ""):
    """롤링 지표 (전략 / 변동성 타겟팅 / Buy & Hold)"""
    colors = [T.ACCENT, T.SERIES[4], T.TEXT_2]
    lines = []
    for i, (name, table) in enumerate(rolling_tables.items()):
        s = table[column].dropna()
        lines.append({"name": name, "values": s * 100 if percent else s, "color": colors[i % 3],
                      "width": 2 if i == 0 else 1.5, "dash": "Buy & Hold" in name})
    base = None if hline is None else (hline * 100 if percent else hline)
    tv_lines(lines, _key(key, *[ln["values"] for ln in lines]), title, fmt="pct_plain" if percent else "num",
             base=base, base_label=hline_text, height=300, key=key)


def portfolio_value(value: pd.Series, initial: float, key: str = "pf_value_chart"):
    tv_lines([{"name": "평가금액", "values": value, "color": T.ACCENT, "width": 2, "area": True}],
             _key(key, value), "평가금액", fmt="won", base=float(initial), base_label="시작 금액", key=key)


def portfolio_drawdown(dd: pd.Series, key: str = "pf_dd_chart"):
    tv_lines([{"name": "낙폭", "values": dd * 100, "color": T.DOWN, "width": 1.5}],
             _key(key, dd), "최고점 대비 낙폭", fmt="pct", base=0.0, height=280, key=key)
