"""
services/market.py : 시세 탭 차트에 얹는 보조지표 계산 + 관심종목 목록 관리
==========================================================================
보조지표 (증권 앱에서 가장 많이 쓰는 것들)
    이동평균선 : 최근 N개 봉 종가의 평균 (5 · 20 · 60 · 120)
    볼린저밴드 : 20개 봉 이동평균 ± 2 × 표준편차 (주가가 띠 밖으로 나가면 '과열/과매도' 신호로 봄)
    RSI        : 14개 봉 기준 0~100, 70 이상 과매수 · 30 이하 과매도
    MACD       : 12개 봉 지수이동평균 − 26개 봉 지수이동평균, 시그널 = MACD 의 9개 봉 지수이동평균
    → 볼린저 · MACD 는 전략 실험실과, RSI 는 RSI 전략과 똑같은 공식을 써요.

관심종목
    "AAPL,005930.KS" 같은 쉼표로 이어진 글자로 저장합니다.
    (주소창 끝 ?watch=... 에도 같이 저장돼서, 그 주소를 즐겨찾기하면 목록이 유지돼요)
"""

from __future__ import annotations

import pandas as pd

from services.lab import BOLLINGER_K, MACD_FAST, MACD_SIGNAL, MACD_SLOW
from strategies.rsi import calculate_rsi

MA_CHOICES = [5, 20, 60, 120]                  # 고를 수 있는 이동평균선
MA_COLORS = {5: "#D9A441", 20: "#4FC1D6", 60: "#B38CFF", 120: "#8A97AB"}   # ui/theme.py 와 같은 색
BB_PERIOD, RSI_PERIOD = 20, 14
DEFAULT_WATCHLIST = ["AAPL", "NVDA", "TSLA", "005930.KS", "000660.KS"]
MAX_WATCHLIST = 20


def add_indicators(df: pd.DataFrame, mas=(), bollinger=False, rsi=False, macd=False) -> pd.DataFrame:
    """
    봉 데이터(Open·High·Low·Close·Volume)에 보조지표 열을 붙여서 돌려줌
      MA5, MA20 ... / BB_upper, BB_middle, BB_lower / RSI / MACD, MACD_signal, MACD_hist
    """
    out = df.copy()
    close = out["Close"]
    for n in mas:
        out[f"MA{n}"] = close.rolling(n).mean()
    if bollinger:
        middle = close.rolling(BB_PERIOD).mean()
        width = BOLLINGER_K * close.rolling(BB_PERIOD).std(ddof=0)
        out["BB_upper"], out["BB_middle"], out["BB_lower"] = middle + width, middle, middle - width
    if rsi:
        out["RSI"] = calculate_rsi(close, RSI_PERIOD)
    if macd:
        line = close.ewm(span=MACD_FAST, adjust=False).mean() - close.ewm(span=MACD_SLOW, adjust=False).mean()
        signal = line.ewm(span=MACD_SIGNAL, adjust=False).mean()
        out["MACD"], out["MACD_signal"], out["MACD_hist"] = line, signal, line - signal
    return out


def trim_to_window(df: pd.DataFrame, window) -> pd.DataFrame:
    """
    화면에 보여줄 기간만 남김 (지표는 그 전 데이터까지 써서 이미 계산된 상태)
      window : pd.DateOffset (예: 3개월) 또는 None(전부 보여줌)
    """
    if window is None or df.empty:
        return df
    start = df.index[-1] - window
    return df[df.index > start]


# ---------------------------------------------------------------------------
# 관심종목
# ---------------------------------------------------------------------------
def parse_watchlist(text: str | None) -> list[str]:
    """'aapl, 005930.ks' → ['AAPL', '005930.KS'] (빈칸 · 중복 제거, 최대 20개)"""
    if not text:
        return []
    items = [t.strip().upper() for t in str(text).split(",")]
    return list(dict.fromkeys(t for t in items if t))[:MAX_WATCHLIST]


def watchlist_to_text(items: list[str]) -> str:
    return ",".join(items)


def add_to_watchlist(items: list[str], ticker: str) -> list[str]:
    ticker = ticker.upper()
    if ticker in items or len(items) >= MAX_WATCHLIST:
        return list(items)
    return list(items) + [ticker]


def remove_from_watchlist(items: list[str], ticker: str) -> list[str]:
    return [t for t in items if t != ticker.upper()]


# ---------------------------------------------------------------------------
# 숫자 보기 좋게
# ---------------------------------------------------------------------------
def format_price(value, currency: str) -> str:
    """72300 → '72,300원', 185.234 → '$185.23'"""
    if value is None or pd.isna(value):
        return "-"
    return f"{value:,.0f}원" if currency == "KRW" else f"${value:,.2f}"


def format_change(change, pct, currency: str) -> str:
    """전일대비: ▲ 1,200 (+1.69%) / ▼ $2.10 (-1.12%)"""
    if change is None or pd.isna(change):
        return "-"
    arrow = "▲" if change > 0 else ("▼" if change < 0 else "-")
    amount = f"{abs(change):,.0f}" if currency == "KRW" else f"{abs(change):,.2f}"
    return f"{arrow} {amount} ({pct:+.2%})"


def format_big(value, currency: str) -> str:
    """시가총액 같은 큰 숫자: 4,123,000,000,000 → '4.1조원', 3.2e12 → '$3.20T'"""
    if value is None or pd.isna(value):
        return "-"
    if currency == "KRW":
        if value >= 1e12:
            return f"{value / 1e12:,.1f}조원"
        if value >= 1e8:
            return f"{value / 1e8:,.0f}억원"
        return f"{value:,.0f}원"
    for unit, size in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if value >= size:
            return f"${value / size:,.2f}{unit}"
    return f"${value:,.0f}"


def format_volume(value) -> str:
    """거래량: 12,345,678 → '1,235만', 2.3e9 → '23.0억'"""
    if value is None or pd.isna(value):
        return "-"
    if value >= 1e8:
        return f"{value / 1e8:,.1f}억"
    if value >= 1e4:
        return f"{value / 1e4:,.0f}만"
    return f"{value:,.0f}"


def change_color(change) -> str:
    """오르면 초록, 내리면 빨강, 그대로면 회색 (디자인 시스템 ui/theme.py 의 POS · NEG · MUTED 와 같은 색)"""
    if change is None or pd.isna(change) or change == 0:
        return "#929FB2"
    return "#39B98A" if change > 0 else "#E36D75"
