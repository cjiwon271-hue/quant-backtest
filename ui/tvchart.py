"""
ui/tvchart.py : 트레이딩뷰 엔진 차트(components/tvchart)를 Streamlit 화면에 붙이는 연결 코드
==========================================================================
파이썬 쪽에서는 '봉 데이터 + 설정'만 넘기면 돼요. 그리기 · 지표 계산 · 실시간 갱신은 브라우저(chart.js)가 해요.

key 이야기
    같은 key 로 다시 그리면 브라우저 쪽 차트가 그대로 살아 있어서
    '마지막 봉만' 고쳐지고 확대 · 위치가 유지돼요. (자동 새로고침해도 화면이 튀지 않음)
    data_key(종목 + 기간)가 바뀌면 차트를 처음부터 다시 그려요.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit.components.v1 as components

from ui import theme

_COMPONENT_DIR = Path(__file__).resolve().parent.parent / "components" / "tvchart"
_tvchart = components.declare_component("tvchart", path=str(_COMPONENT_DIR))


def candles_to_rows(df: pd.DataFrame) -> list[list]:
    """
    봉 표 → [[시간(초), 시가, 고가, 저가, 종가, 거래량], ...]
    시간: 현지 시각(시간대 없는 값)을 그대로 'UTC 인 척' 초로 바꿔요 → 차트에 현지 시각이 그대로 찍힘
    """
    if df is None or df.empty:
        return []
    index = pd.DatetimeIndex(df.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    seconds = index.as_unit("s").asi8.tolist()          # 1970-01-01 부터 흐른 초
    values = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
    values["Volume"] = values["Volume"].fillna(0)            # 빈 거래량은 0 (NaN 은 브라우저로 보낼 수 없음)
    values = values.dropna()                                  # 가격이 빈 봉은 뺌
    keep = df.index.isin(values.index)
    rows = []
    for t, (o, h, l, c, v) in zip([s for s, k in zip(seconds, keep) if k], values.itertuples(index=False)):
        rows.append([int(t), o, h, l, c, v])
    return rows


def tv_chart(df: pd.DataFrame, data_key: str, title: str, decimals: int = 2, intraday: bool = False,
             prev_close: float | None = None, live: dict | None = None, delay_label: str = "지연",
             ui: dict | None = None, visible_bars: int | None = None, key: str = "tvchart"):
    """
    차트 그리기
      df          : Open·High·Low·Close·Volume 봉 표 (현지 시각)
      data_key    : 종목 + 기간 (바뀌면 차트를 새로 그림)
      decimals    : 가격 소수점 자리 (원화 0, 달러 2)
      intraday    : 분봉이면 True (x축에 시:분 표시)
      prev_close  : 전일 종가 점선 (1일 차트)
      live        : 코인 실시간 설정 {"type": "upbit", "code": "KRW-BTC", "interval": 300, "tzOffset": 32400}
      visible_bars: 처음 화면에 보여줄 봉 개수 (나머지 앞쪽 봉은 왼쪽으로 끌면 보임)
      ui          : 처음 켜 둘 지표 {"type": "candle", "mas": [5, 20], "bb": False, "vol": True, "rsi": False, "macd": False}
    """
    data = {
        "candles": candles_to_rows(df), "key": data_key, "title": title, "decimals": decimals,
        "intraday": intraday, "prevClose": prev_close, "live": live, "delayLabel": delay_label, "ui": ui or {},
        "visibleBars": visible_bars, "theme": theme.js_theme(),
    }
    return _tvchart(data=data, key=key, default=None)


# ---------------------------------------------------------------------------
# 선 그래프 (누적수익률 비교 · 평가금액 · 낙폭 · 롤링 지표): 주식 차트와 같은 엔진이라 확대 · 이동이 같아요
# ---------------------------------------------------------------------------
def series_points(values: pd.Series) -> list[list]:
    """날짜 → 값 시리즈를 [[시간(초), 값], ...] 로 (빈 값 · 같은 날짜 중복은 뺌)"""
    s = pd.Series(values).dropna()
    if s.empty:
        return []
    index = pd.DatetimeIndex(s.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    s.index = index
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return [[int(t), float(v)] for t, v in zip(s.index.as_unit("s").asi8.tolist(), s.values)]


def tv_lines(lines: list[dict], data_key: str, title: str, fmt: str = "pct", base: float | None = None,
             base_label: str = "", marker: dict | None = None, height: int | None = None, key: str = "tvlines"):
    """
    여러 선을 한 차트에 (확대 + · 축소 − · 기간 버튼 · 손가락 확대 · 십자선)
      lines  : [{"name", "values"(날짜 → 값 시리즈), "color", "width", "dash", "area"}]
      fmt    : "pct"(+12.34%) · "pct_plain"(12.3%) · "won"(1,234원) · "num"
      base   : 기준 점선 (예: 0%, 시작 금액)
      marker : {"date": 날짜, "text": "학습 ▶ 검증"} — 그 날짜 위에 표시
    """
    payload = []
    for ln in lines:
        payload.append({"name": ln["name"], "color": ln.get("color") or theme.ACCENT, "width": ln.get("width", 2),
                        "dash": bool(ln.get("dash")), "area": bool(ln.get("area")), "points": series_points(ln["values"])})
    mk = None
    if marker is not None:
        ts = pd.Timestamp(marker["date"])
        ts = ts.tz_localize(None) if ts.tzinfo else ts
        mk = {"time": int(ts.value // 10**9), "text": marker.get("text", "")}
    data = {"mode": "lines", "key": data_key, "title": title, "fmt": fmt, "base": base, "baseLabel": base_label,
            "lines": payload, "marker": mk, "height": height, "theme": theme.js_theme()}
    return _tvchart(data=data, key=key, default=None)
