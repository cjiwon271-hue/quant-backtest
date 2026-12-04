"""
data/realtime.py : '시세' 탭에서 쓰는 현재가 · 분봉/일봉 · 기업정보 · 뉴스 데이터
==========================================================================
증권 앱의 '현재가 화면'에 필요한 데이터를 야후 파이낸스(yfinance)에서 가져옵니다.

⚠️ 주식은 실시간이 아니라 '지연 시세' 예요 (무료 데이터의 한계)
    - 미국 주식 : 보통 몇 초 ~ 15분 지연
    - 한국 주식 : 약 20분 지연 (한국거래소 규정상 무료 실시간 시세는 제공되지 않음)
    진짜 실시간 시세 · 호가창 · 주문은 증권사 계좌 + 증권사 API 키가 있어야 해요.
✅ 코인은 업비트 공개 시세(무료, 가입 필요 없음)를 써서 진짜 실시간이에요.
    - 과거 봉 · 현재가 : 이 파일에서 업비트 REST API 로 받음 (안 되면 야후 BTC-KRW 로 대신)
    - 체결 실시간 : 브라우저가 업비트 웹소켓에 직접 연결 (components/tvchart/chart.js)

캐시(cache) 시간
    같은 데이터를 너무 자주 받으면 야후 서버가 막을 수 있어서 짧게 저장해 둡니다.
    - 현재가 · 분봉 : 15초
    - 시장 지수 · 관심종목 : 30초
    - 기업 정보 : 1시간, 뉴스 : 10분
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time

import pandas as pd
import streamlit as st

from data.loader import LoadResult, get_korea_listing

# ---------------------------------------------------------------------------
# 1) 기본 설정
# ---------------------------------------------------------------------------
# 차트 기간 버튼 → (야후에 요청할 기간, 봉 하나의 길이, x축 날짜 표시 형식, 화면에 보여줄 길이)
#   1m = 1분봉, 5m = 5분봉, 30m = 30분봉, 1d = 일봉, 1wk = 주봉, 1mo = 월봉
#   일봉 이상은 '보여줄 길이'보다 길게 받아요. 120일 이동평균선처럼 긴 선도
#   차트 첫날부터 바로 그려지게 하려고요. (받은 뒤 화면에는 보여줄 길이만큼만 표시)
CHART_PERIODS = {
    "1일": ("1d", "1m", "%H:%M", None),
    "1주": ("5d", "5m", "%m/%d %H:%M", None),
    "1개월": ("1mo", "30m", "%m/%d %H:%M", None),
    "3개월": ("1y", "1d", "%Y-%m-%d", pd.DateOffset(months=3)),
    "1년": ("2y", "1d", "%Y-%m-%d", pd.DateOffset(years=1)),
    "5년": ("10y", "1wk", "%Y-%m-%d", pd.DateOffset(years=5)),
    "전체": ("max", "1mo", "%Y-%m", None),
}
INTRADAY_INTERVALS = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h"}       # 하루 안의 봉 (분봉 · 시봉)

# 봉 종류(차트 위 칩) → (야후 봉, 받아 둘 기간, 처음 보여줄 봉 개수)
#   야후 무료 한도: 1분봉 최근 7일 · 15/30분봉 최근 60일 · 1시간봉 최근 2년 → 그 안에서 넉넉히 받아 두고,
#   처음엔 최근 일부만 보여줘요 (왼쪽으로 끌면 더 예전 봉)
CHART_INTERVALS = {
    "1분": ("1m", "5d", 390),        # 처음엔 약 하루치 (정규장 390분)
    "5분": ("5m", "1mo", 160),       # 약 2일
    "15분": ("15m", "60d", 130),     # 약 5일
    "30분": ("30m", "60d", 130),     # 약 10일
    "1시간": ("60m", "1y", 140),     # 약 1달
    "일봉": ("1d", "10y", 130),      # 약 6개월
    "주봉": ("1wk", "max", 104),     # 약 2년
    "월봉": ("1mo", "max", None),    # 전체
}
# 코인(업비트) 봉 종류 → (업비트 봉, 받을 개수, 처음 보여줄 개수, 봉 길이(초))
CRYPTO_INTERVALS = {
    "1분": ("minutes/1", 600, 240, 60),
    "5분": ("minutes/5", 600, 288, 300),
    "15분": ("minutes/15", 600, 192, 900),
    "30분": ("minutes/30", 600, 192, 1800),
    "1시간": ("minutes/60", 600, 168, 3600),
    "일봉": ("days", 600, 180, 86400),
    "주봉": ("weeks", 400, 104, 604800),
    "월봉": ("months", 200, None, 2592000),
}
CHART_TZ = "Asia/Seoul"      # 분봉 · 시봉 차트 시간은 모두 한국 시간으로 (미국 주식도)

# 시장별 시간대와 정규장 시간
MARKET_HOURS = {
    "KR": {"tz": "Asia/Seoul", "open": time(9, 0), "close": time(15, 30), "name": "한국"},
    "US": {"tz": "America/New_York", "open": time(9, 30), "close": time(16, 0), "name": "미국"},
}

# 시세 탭 맨 위 '시장 지수' 띠에 보여줄 항목 (표시 이름 → 야후 티커)
OVERVIEW_TICKERS = {
    "코스피": "^KS11",
    "코스닥": "^KQ11",
    "나스닥": "^IXIC",
    "S&P500": "^GSPC",
    "원/달러": "KRW=X",
    "비트코인": "BTC-KRW",
}


# 코인 (업비트 원화 마켓 코드 → 한글 이름)
CRYPTO_NAMES = {
    "KRW-BTC": "비트코인", "KRW-ETH": "이더리움", "KRW-XRP": "리플", "KRW-SOL": "솔라나",
    "KRW-DOGE": "도지코인", "KRW-ADA": "에이다", "KRW-TRX": "트론", "KRW-LINK": "체인링크",
}

# 코인 차트 기간 → (업비트 봉 종류, 받을 봉 개수, 화면에 보여줄 봉 개수, 봉 하나의 길이(초), x축 형식)
CRYPTO_PERIODS = {
    "1일": ("minutes/5", 400, 288, 300, "%H:%M"),
    "1주": ("minutes/30", 400, 336, 1800, "%m/%d %H:%M"),
    "1개월": ("minutes/240", 300, 186, 14400, "%m/%d %H:%M"),
    "3개월": ("days", 400, 92, 86400, "%Y-%m-%d"),
    "1년": ("days", 600, 365, 86400, "%Y-%m-%d"),
    "5년": ("weeks", 400, 260, 604800, "%Y-%m-%d"),
    "전체": ("months", 200, None, 2592000, "%Y-%m"),
}
UPBIT = "https://api.upbit.com/v1"


def market_of(ticker: str) -> str:
    """티커로 시장 구분: 005930.KS / 035720.KQ → 'KR', KRW-BTC → 'CRYPTO', 나머지 → 'US'"""
    t = ticker.upper()
    if t.startswith("KRW-"):
        return "CRYPTO"
    return "KR" if t.endswith((".KS", ".KQ")) else "US"


def currency_of(ticker: str) -> str:
    return "USD" if market_of(ticker) == "US" else "KRW"


def yahoo_symbol(ticker: str) -> str:
    """업비트 코드 → 야후 코드 (예비용): KRW-BTC → BTC-KRW"""
    if market_of(ticker) == "CRYPTO":
        return f"{ticker.split('-')[1]}-KRW"
    return ticker


# ---------------------------------------------------------------------------
# 2) 장 상태 (장중 / 장 시작 전 / 장 마감)
# ---------------------------------------------------------------------------
def market_status(market: str, now: datetime | None = None) -> dict:
    """
    지금 그 시장이 열려 있는지 알려 줌
    돌려주는 값: {"state": "장중"|"장 시작 전"|"장 마감"|"휴장(주말)", "local_time": "15:02", "tz_name": "한국"}
    ※ 공휴일은 따로 알 수 없어서 평일이면 정규장 시간으로만 판단해요.
    """
    local = pd.Timestamp(now) if now is not None else pd.Timestamp.now(tz="UTC")
    if market == "CRYPTO":                         # 코인은 쉬는 날 없이 24시간 거래
        if local.tzinfo is None:
            local = local.tz_localize("UTC")
        return {"state": "24시간 거래", "local_time": local.tz_convert("Asia/Seoul").strftime("%m/%d %H:%M"),
                "tz_name": "코인"}
    info = MARKET_HOURS[market]
    if local.tzinfo is None:
        local = local.tz_localize("UTC")
    local = local.tz_convert(info["tz"])

    if local.weekday() >= 5:                       # 토(5) · 일(6)
        state = "휴장(주말)"
    elif local.time() < info["open"]:
        state = "장 시작 전"
    elif local.time() < info["close"]:
        state = "장중"
    else:
        state = "장 마감"
    return {"state": state, "local_time": local.strftime("%m/%d %H:%M"), "tz_name": info["name"]}


# ---------------------------------------------------------------------------
# 3) 차트용 봉 데이터 (시가 · 고가 · 저가 · 종가 · 거래량)
# ---------------------------------------------------------------------------
def _to_local_naive(index: pd.Index, market: str) -> pd.DatetimeIndex:
    """야후가 준 시간(시간대 포함)을 그 시장의 현지 시각으로 바꾸고 시간대 표시는 뗌"""
    index = pd.DatetimeIndex(index)
    if index.tz is not None:
        tz = "Asia/Seoul" if market == "CRYPTO" else MARKET_HOURS[market]["tz"]
        index = index.tz_convert(tz).tz_localize(None)
    return index


def clean_candles(raw: pd.DataFrame, market: str) -> pd.DataFrame:
    """
    받은 봉 데이터를 정리
      - 필요한 5개 열만 남김, 값이 비었거나 0 이하인 봉은 제거 (거래 정지 · 오류 값)
      - 시간을 현지 시각으로 맞춤
    """
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    df = raw.copy()
    if isinstance(df.columns, pd.MultiIndex):        # yf.download 형식이면 한 단계 펴기
        df.columns = df.columns.get_level_values(0)
    df = df[["Open", "High", "Low", "Close", "Volume"]].apply(pd.to_numeric, errors="coerce")
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    df = df[(df[["Open", "High", "Low", "Close"]] > 0).all(axis=1)]
    df["Volume"] = df["Volume"].fillna(0)
    df.index = _to_local_naive(df.index, market)
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


@st.cache_data(ttl=15, show_spinner=False)
def _download_candles(ticker: str, period: str, interval: str) -> pd.DataFrame:
    import yfinance as yf
    raw = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)
    df = clean_candles(raw, market_of(ticker))
    if df.empty:
        raise ValueError("데이터 없음")              # 오류는 캐시에 저장되지 않음 → 다음에 다시 시도
    return df


def to_chart_time(df: pd.DataFrame, market: str, interval: str) -> pd.DataFrame:
    """
    분봉 · 시봉 시간을 한국 시간으로 (미국 주식은 뉴욕 시간 → 한국 시간, 서머타임 자동 반영)
    일봉 이상은 날짜만 의미가 있어서 거래소 날짜 그대로 둬요.
    ※ 예전에는 미국 분봉이 뉴욕 시각으로 그려져서 화면의 '한국 시각 기준'과 13~14시간 어긋나 보였어요.
    """
    if df.empty or interval not in INTRADAY_INTERVALS or market != "US":
        return df
    out = df.copy()
    idx = pd.DatetimeIndex(out.index)
    if idx.tz is None:
        idx = idx.tz_localize(MARKET_HOURS["US"]["tz"], ambiguous="NaT", nonexistent="shift_forward")
    out.index = idx.tz_convert(CHART_TZ).tz_localize(None)
    return out[out.index.notna()]


def chart_spec(key: str) -> tuple[str, str, int | None]:
    """봉 종류 키(1분 · 일봉 …) 또는 예전 기간 키(1일 · 1년 …) → (야후 봉, 받을 기간, 처음 보여줄 봉 개수)"""
    if key in CHART_INTERVALS:
        return CHART_INTERVALS[key]
    period, interval, _, _ = CHART_PERIODS[key]
    return interval, period, None


def get_candles(ticker: str, period_key: str) -> LoadResult:
    """
    차트용 봉 데이터
      period_key : 봉 종류 CHART_INTERVALS 의 키 ("1분", "5분", … "월봉") 또는 예전 기간 키 ("1일" … "전체")
    분봉 · 시봉 시간은 한국 시간이에요. 장 시작 전에 열면 직전 거래일 분봉이 나와요.
    """
    interval, period, _ = chart_spec(period_key)
    try:
        df = to_chart_time(_download_candles(ticker, period, interval), market_of(ticker), interval)
        return LoadResult(data=df, source="yfinance")
    except Exception as error:
        # 일봉 이상은 FinanceDataReader 로 한 번 더 시도 (분봉은 예비 출처가 없음)
        if interval not in INTRADAY_INTERVALS:
            backup = _candles_from_fdr(ticker, period, interval)
            if backup is not None:
                return LoadResult(data=backup, source="FinanceDataReader")
        return LoadResult(error=_friendly(ticker, error, "차트"))


def _candles_from_fdr(ticker: str, period: str, interval: str) -> pd.DataFrame | None:
    """예비: FinanceDataReader 일봉 (야후가 잠깐 응답하지 않을 때)"""
    try:
        import FinanceDataReader as fdr
        from data.loader import _to_fdr_symbol
        days = {"1y": 370, "2y": 735, "10y": 3660, "max": 365 * 40}.get(period, 3660)
        start = (pd.Timestamp.today() - pd.Timedelta(days=days)).date()
        df = clean_candles(fdr.DataReader(_to_fdr_symbol(ticker), start), market_of(ticker))
        if interval in ("1wk", "1mo"):               # 일봉 → 주봉/월봉으로 묶기
            df = resample_candles(df, "W-FRI" if interval == "1wk" else "ME")
        return df if not df.empty else None
    except Exception:
        return None


def resample_candles(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """일봉을 주봉(W-FRI) · 월봉(ME)으로 묶기: 시가=첫날 시가, 고가=최고, 저가=최저, 종가=마지막날 종가, 거래량=합계"""
    out = df.resample(rule).agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return out.dropna(subset=["Close"])


# ---------------------------------------------------------------------------
# 4) 현재가 (호가창 대신 쓰는 '시세 요약')
# ---------------------------------------------------------------------------
@dataclass
class Quote:
    ticker: str
    price: float                      # 현재가 (마지막 체결가)
    prev_close: float                 # 전일 종가
    open: float | None = None         # 시가
    high: float | None = None         # 고가
    low: float | None = None          # 저가
    volume: float | None = None       # 거래량
    year_high: float | None = None    # 52주 최고
    year_low: float | None = None     # 52주 최저
    market_cap: float | None = None   # 시가총액
    currency: str = "USD"
    extra: dict = field(default_factory=dict)

    @property
    def change(self) -> float:
        """전일 대비 (원 · 달러)"""
        return self.price - self.prev_close

    @property
    def change_pct(self) -> float:
        """전일 대비 등락률 (0.0123 = +1.23%)"""
        return self.price / self.prev_close - 1 if self.prev_close else 0.0


def _safe(getter):
    """값을 읽다 오류가 나면 None (야후가 일부 항목을 안 줄 때가 있음)"""
    try:
        value = getter()
        if value is None or pd.isna(value):
            return None
        return float(value)
    except Exception:
        return None


@st.cache_data(ttl=15, show_spinner=False)
def _download_quote(ticker: str) -> dict:
    import yfinance as yf
    t = yf.Ticker(ticker)
    fi = t.fast_info
    data = {
        "price": _safe(lambda: fi["last_price"]),
        "prev_close": _safe(lambda: fi["previous_close"]),
        "open": _safe(lambda: fi["open"]),
        "high": _safe(lambda: fi["day_high"]),
        "low": _safe(lambda: fi["day_low"]),
        "volume": _safe(lambda: fi["last_volume"]),
        "year_high": _safe(lambda: fi["year_high"]),
        "year_low": _safe(lambda: fi["year_low"]),
        "market_cap": _safe(lambda: fi["market_cap"]),
    }
    # 핵심 값(현재가 · 전일 종가)이 없으면 최근 일봉으로 직접 계산
    if data["price"] is None or data["prev_close"] is None:
        daily = clean_candles(t.history(period="5d", interval="1d", auto_adjust=False), market_of(ticker))
        if len(daily) < 2:
            raise ValueError("현재가 없음")
        last, prev = daily.iloc[-1], daily.iloc[-2]
        data.update(price=float(last["Close"]), prev_close=float(prev["Close"]),
                    open=float(last["Open"]), high=float(last["High"]),
                    low=float(last["Low"]), volume=float(last["Volume"]))
    return data


def get_quote(ticker: str) -> LoadResult:
    """현재가 · 전일대비 · 시가/고가/저가 · 거래량 · 52주 최고/최저 · 시가총액"""
    try:
        data = _download_quote(ticker)
        return LoadResult(data=Quote(ticker=ticker, currency=currency_of(ticker), **data), source="yfinance")
    except Exception as error:
        return LoadResult(error=_friendly(ticker, error, "현재가"))


# ---------------------------------------------------------------------------
# 5) 여러 종목 한 번에 (시장 지수 띠 · 관심종목 표)
# ---------------------------------------------------------------------------
def snapshot_from_closes(closes: pd.DataFrame) -> pd.DataFrame:
    """
    종목별 일봉 종가 표 → 현재가 · 전일대비 · 등락률 · 최근 한 달 추이
      closes : 열 = 티커, 행 = 날짜 (시장마다 쉬는 날이 달라 빈칸이 있을 수 있음)
    """
    rows = []
    for ticker in closes.columns:
        s = closes[ticker].dropna()
        s = s[s > 0]
        if len(s) < 2:
            rows.append({"ticker": ticker, "price": None, "change": None, "change_pct": None, "trend": []})
            continue
        price, prev = float(s.iloc[-1]), float(s.iloc[-2])
        rows.append({"ticker": ticker, "price": price, "change": price - prev,
                     "change_pct": price / prev - 1, "trend": [float(v) for v in s.tail(22)]})
    return pd.DataFrame(rows).set_index("ticker")


@st.cache_data(ttl=30, show_spinner=False)
def _download_snapshot(tickers: tuple) -> pd.DataFrame:
    import yfinance as yf
    raw = yf.download(list(tickers), period="2mo", interval="1d", auto_adjust=False,
                      progress=False, group_by="column", threads=True)
    if raw is None or raw.empty:
        raise ValueError("데이터 없음")
    close = raw["Close"]
    if isinstance(close, pd.Series):                 # 종목이 하나면 Series 로 옴
        close = close.to_frame(tickers[0])
    close = close.reindex(columns=list(tickers))
    return snapshot_from_closes(close)


def get_snapshot(tickers) -> LoadResult:
    """여러 종목의 현재가 · 등락률 (관심종목 표, 시장 지수 띠)"""
    tickers = tuple(dict.fromkeys(t for t in tickers if t))     # 중복 제거, 순서 유지
    if not tickers:
        return LoadResult(data=pd.DataFrame())
    try:
        # 코인(KRW-BTC)은 야후 이름(BTC-KRW)으로 받고, 표의 이름표는 원래 코드로 되돌림
        yahoo = tuple(yahoo_symbol(t) for t in tickers)
        snap = _download_snapshot(yahoo).copy()
        snap.index = [tickers[yahoo.index(y)] for y in snap.index]
        return LoadResult(data=snap, source="yfinance")
    except Exception as error:
        return LoadResult(error=_friendly(", ".join(tickers), error, "시세"))


def get_market_overview() -> LoadResult:
    """코스피 · 코스닥 · 나스닥 · S&P500 · 원/달러 환율"""
    result = get_snapshot(OVERVIEW_TICKERS.values())
    if result.ok:
        names = {v: k for k, v in OVERVIEW_TICKERS.items()}
        result.data.index = [names[t] for t in result.data.index]
    return result


# ---------------------------------------------------------------------------
# 6) 기업 정보 · 뉴스
# ---------------------------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def _download_profile(ticker: str) -> dict:
    import yfinance as yf
    info = yf.Ticker(ticker).info or {}
    # 야후가 막혔을 때는 오류 대신 거의 빈 정보를 주기도 해서, 핵심 항목이 하나도 없으면 실패로 봄
    # (실패는 캐시에 저장되지 않아서 다음에 다시 시도해요)
    if not any(info.get(k) for k in ("longName", "shortName", "marketCap", "trailingPE", "sector")):
        raise ValueError("기업 정보가 비어 있음 (야후 일시 제한)")
    return info


def get_profile(ticker: str) -> LoadResult:
    """
    기업 정보: 업종, PER, PBR, 배당수익률, 베타, 사업 소개 등
    (야후가 한국 종목은 일부 항목을 비워 두는 경우가 많아요)
    """
    try:
        info = _download_profile(ticker)
    except Exception as error:
        return LoadResult(error=_friendly(ticker, error, "기업 정보"))

    def num(key):
        return _safe(lambda: info.get(key))

    dividend = num("dividendYield")
    # 요즘 yfinance 는 배당수익률을 '퍼센트 숫자'로 줌 (0.45 = 0.45%) → 소수(0.0045)로 바꿔 둠
    if dividend is not None:
        dividend = dividend / 100
    profile = {
        "name": info.get("longName") or info.get("shortName") or ticker,
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "per": num("trailingPE"),
        "forward_per": num("forwardPE"),
        "pbr": num("priceToBook"),
        "eps": num("trailingEps"),
        "dividend_yield": dividend,
        "beta": num("beta"),
        "employees": num("fullTimeEmployees"),
        "website": info.get("website"),
        "summary": info.get("longBusinessSummary"),
        "target_price": num("targetMeanPrice"),
        "recommendation": info.get("recommendationKey"),
    }
    return LoadResult(data=profile, source="yfinance")


def parse_news(items: list) -> list[dict]:
    """
    야후 뉴스 목록을 {제목, 링크, 언론사, 시각} 으로 정리
    yfinance 버전에 따라 두 가지 형식이 있어서 둘 다 처리해요.
      옛 형식 : {"title", "link", "publisher", "providerPublishTime"(초)}
      새 형식 : {"content": {"title", "canonicalUrl": {"url"}, "provider": {"displayName"}, "pubDate"}}
    """
    news = []
    for item in items or []:
        content = item.get("content") if isinstance(item.get("content"), dict) else None
        if content:
            title = content.get("title")
            link = (content.get("canonicalUrl") or {}).get("url") or (content.get("clickThroughUrl") or {}).get("url")
            publisher = (content.get("provider") or {}).get("displayName")
            when = pd.to_datetime(content.get("pubDate"), errors="coerce", utc=True)
        else:
            title, link, publisher = item.get("title"), item.get("link"), item.get("publisher")
            stamp = item.get("providerPublishTime")
            when = pd.to_datetime(stamp, unit="s", utc=True, errors="coerce") if stamp else pd.NaT
        if title and link:
            news.append({"title": title, "link": link, "publisher": publisher or "",
                         "time": when.tz_convert("Asia/Seoul").strftime("%m/%d %H:%M") if pd.notna(when) else ""})
    return news


@st.cache_data(ttl=600, show_spinner=False)
def _download_news(ticker: str) -> list:
    import yfinance as yf
    return yf.Ticker(ticker).news or []


def get_news(ticker: str, limit: int = 10) -> LoadResult:
    try:
        return LoadResult(data=parse_news(_download_news(ticker))[:limit], source="yfinance")
    except Exception as error:
        return LoadResult(error=_friendly(ticker, error, "뉴스"))



# ---------------------------------------------------------------------------
# 6-2) 코인 (업비트 공개 시세 · 무료 · 가입 필요 없음)
# ---------------------------------------------------------------------------
def parse_upbit_candles(items: list) -> pd.DataFrame:
    """
    업비트 봉 응답 → Open·High·Low·Close·Volume 표 (한국 시각, 오래된 순)
    업비트는 최신 봉이 먼저 오고, 시각은 candle_date_time_kst (예: '2026-12-04T10:05:00')
    """
    if not items:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    df = pd.DataFrame({
        "Open": [i["opening_price"] for i in items], "High": [i["high_price"] for i in items],
        "Low": [i["low_price"] for i in items], "Close": [i["trade_price"] for i in items],
        "Volume": [i.get("candle_acc_trade_volume", 0) for i in items],
    }, index=pd.to_datetime([i["candle_date_time_kst"] for i in items]))
    return clean_candles(df, "CRYPTO")


def _upbit_get(path: str, params: dict):
    import requests
    response = requests.get(f"{UPBIT}/{path}", params=params, timeout=6, headers={"accept": "application/json"})
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=15, show_spinner=False)
def _download_upbit_candles(code: str, unit: str, count: int) -> pd.DataFrame:
    """업비트는 한 번에 200개까지라서, 더 필요하면 '이 시각 이전' 으로 여러 번 나눠 받음"""
    items, to = [], None
    while len(items) < count:
        params = {"market": code, "count": min(200, count - len(items))}
        if to:
            params["to"] = to
        page = _upbit_get(f"candles/{unit}", params)
        if not page:
            break
        items.extend(page)
        to = page[-1]["candle_date_time_utc"] + "Z"            # 가장 오래된 봉 시각 이전부터 다음 묶음
        if len(page) < params["count"]:
            break
    df = parse_upbit_candles(items)
    if df.empty:
        raise ValueError("데이터 없음")
    return df


def crypto_spec(key: str) -> tuple[str, int, int | None, int]:
    """코인 봉 종류 키 또는 예전 기간 키 → (업비트 봉, 받을 개수, 처음 보여줄 개수, 봉 길이(초))"""
    if key in CRYPTO_INTERVALS:
        return CRYPTO_INTERVALS[key]
    unit, count, visible, sec, _ = CRYPTO_PERIODS[key]
    return unit, count, visible, sec


def get_crypto_candles(code: str, period_key: str) -> LoadResult:
    """코인 봉: 업비트 → 안 되면 야후(BTC-KRW 등). period_key = 봉 종류(1분 … 월봉) 또는 예전 기간 키"""
    unit, count, _, _ = crypto_spec(period_key)
    try:
        return LoadResult(data=_download_upbit_candles(code, unit, count), source="업비트")
    except Exception:
        pass
    backup = get_candles(yahoo_symbol(code), period_key)
    if backup.ok:
        backup.source = "yfinance (업비트 연결 실패로 대신)"
    return backup


def parse_upbit_ticker(item: dict) -> dict:
    """업비트 현재가 응답 → Quote 에 넣을 값"""
    return {
        "price": float(item["trade_price"]), "prev_close": float(item["prev_closing_price"]),
        "open": item.get("opening_price"), "high": item.get("high_price"), "low": item.get("low_price"),
        "volume": item.get("acc_trade_volume_24h"), "year_high": item.get("highest_52_week_price"),
        "year_low": item.get("lowest_52_week_price"), "market_cap": None,
    }


@st.cache_data(ttl=5, show_spinner=False)
def _download_upbit_ticker(code: str) -> dict:
    data = _upbit_get("ticker", {"markets": code})
    if not data:
        raise ValueError("현재가 없음")
    return parse_upbit_ticker(data[0])


def get_crypto_quote(code: str) -> LoadResult:
    try:
        data = _download_upbit_ticker(code)
        return LoadResult(data=Quote(ticker=code, currency="KRW", **data), source="업비트")
    except Exception:
        backup = get_quote(yahoo_symbol(code))
        if backup.ok:
            backup.data.ticker = code
            backup.data.currency = "KRW"
        return backup

# ---------------------------------------------------------------------------
# 6-3) 통합 검색 (한 칸에 '삼성전자' · 'AAPL' · '비트코인' 아무거나)
# ---------------------------------------------------------------------------
COIN_ALIASES = {"BTC": "KRW-BTC", "ETH": "KRW-ETH", "XRP": "KRW-XRP", "SOL": "KRW-SOL", "DOGE": "KRW-DOGE",
                "ADA": "KRW-ADA", "TRX": "KRW-TRX", "LINK": "KRW-LINK", "이더": "KRW-ETH", "도지": "KRW-DOGE",
                "비트": "KRW-BTC", "코인": "KRW-BTC"}


def _has_hangul(text: str) -> bool:
    return any("가" <= ch <= "힣" for ch in text)


def search_symbols(query: str, limit: int = 8) -> list[dict]:
    """
    검색어 → 후보 목록 [{"ticker", "name", "market"}]
      'KRW-BTC' · '비트코인' · '비트'   → 코인
      '삼성전자' · '005930' (한글/숫자 6자리) → 한국 종목 (종목 목록에서 검색)
      'aapl' (영문)                     → 미국 티커 (대문자로) — 'BTC' 처럼 코인 약자면 코인도 함께
    """
    q = (query or "").strip()
    if not q:
        return []
    upper = q.upper()
    found: list[dict] = []

    def add(ticker, name, market):
        if all(f["ticker"] != ticker for f in found):
            found.append({"ticker": ticker, "name": name, "market": market})

    # 코인
    if upper.startswith("KRW-") and len(upper) > 4:
        add(upper, CRYPTO_NAMES.get(upper, upper), "코인")
    for code, name in CRYPTO_NAMES.items():
        if q in name:
            add(code, name, "코인")
    if upper in COIN_ALIASES or q in COIN_ALIASES:
        code = COIN_ALIASES.get(upper) or COIN_ALIASES[q]
        add(code, CRYPTO_NAMES.get(code, code), "코인")

    # 한국 종목
    if _has_hangul(q) or (q.isdigit() and len(q) == 6):
        from data.loader import search_korea_stock
        result = search_korea_stock(q, limit=limit)
        if result.ok:
            for r in result.data:
                add(r["ticker"], r["name"], "한국")
    # 미국 티커 (영문 · 숫자 · 점 · 하이픈만)
    elif all(ch.isalnum() or ch in ".-^" for ch in upper) and not upper.startswith("KRW-"):
        add(upper, upper, "미국")
    return found[:limit]


# ---------------------------------------------------------------------------
# 7) 이름 찾기 · 오류 문구
# ---------------------------------------------------------------------------
def display_name(ticker: str) -> str:
    """005930.KS → '삼성전자', KRW-BTC → '비트코인', AAPL → 'AAPL' (한국 종목은 종목 목록에서 이름을 찾음)"""
    if market_of(ticker) == "CRYPTO":
        return CRYPTO_NAMES.get(ticker.upper(), ticker.upper())
    if market_of(ticker) != "KR":
        return ticker.upper()
    listing = get_korea_listing()
    if listing.ok:
        code = ticker.split(".")[0]
        hit = listing.data[listing.data["Code"] == code]
        if not hit.empty:
            return str(hit.iloc[0]["Name"])
    return ticker


def _friendly(ticker: str, error: Exception, what: str) -> str:
    text = f"{type(error).__name__}: {error}"
    if any(k in text for k in ("Timeout", "Connection", "resolve", "Max retries", "SSL")):
        return f"인터넷 연결 문제로 '{ticker}' {what}을(를) 불러오지 못했어요. 잠시 후 다시 시도해 주세요."
    if "Rate" in text or "Too Many" in text:
        return f"요청이 많아 야후가 잠시 막았어요. 1분쯤 뒤에 다시 시도해 주세요. ({what})"
    if "비어 있음" in text:
        return f"야후가 지금 '{ticker}' {what}을(를) 주지 않고 있어요. 잠시 후 다시 열면 보일 수 있어요."
    return f"'{ticker}' {what}을(를) 불러오지 못했어요. 티커가 맞는지 확인해 주세요."


# ---------------------------------------------------------------------------
# 옵션 체인 (야후 파이낸스 · 미국 주식/ETF 만, 무료라 15분 이상 지연)
# ---------------------------------------------------------------------------
@st.cache_data(ttl=600, show_spinner=False)
def _download_option_expirations(ticker: str) -> list:
    import yfinance as yf
    return list(yf.Ticker(ticker).options or [])


@st.cache_data(ttl=180, show_spinner=False)
def _download_option_chain(ticker: str, expiry: str) -> tuple:
    import yfinance as yf
    chain = yf.Ticker(ticker).option_chain(expiry)
    return chain.calls.copy(), chain.puts.copy()


def options_supported(ticker: str) -> bool:
    return market_of(ticker) == "US"


def get_option_expirations(ticker: str) -> LoadResult:
    """만기일 목록 (가까운 순, 'YYYY-MM-DD')"""
    if not options_supported(ticker):
        return LoadResult(error="옵션 데이터는 미국 주식 · ETF 만 무료로 받을 수 있어요.")
    try:
        exps = _download_option_expirations(ticker)
        if not exps:
            return LoadResult(error=f"{ticker} 는 상장된 옵션이 없어요.")
        return LoadResult(data=exps, source="yfinance")
    except Exception as error:
        return LoadResult(error=_friendly(ticker, error, "옵션 만기"))


def get_option_chain(ticker: str, expiry: str) -> LoadResult:
    """(콜 표, 풋 표) — 열: strike · bid · ask · lastPrice · volume · openInterest · impliedVolatility"""
    try:
        calls, puts = _download_option_chain(ticker, expiry)
        if len(calls) == 0 and len(puts) == 0:
            return LoadResult(error="이 만기는 옵션 호가가 비어 있어요. 다른 만기를 골라 보세요.")
        return LoadResult(data=(calls, puts), source="yfinance")
    except Exception as error:
        return LoadResult(error=_friendly(ticker, error, "옵션 체인"))
