"""
data/loader.py : 주가 · 지수 · 환율 데이터를 '가져오는' 일만 담당하는 파일
==========================================================================
이 파일이 하는 일
  1. 주가 불러오기   : yfinance 로 일별 '수정종가'를 가져오고, 실패하면 FinanceDataReader 로 자동 재시도
  2. 종목 코드 규칙  : 미국은 티커 그대로(AAPL), 코스피는 .KS, 코스닥은 .KQ 를 붙임
  3. 한국 종목 검색  : "삼성전자" → 005930.KS (코스피/코스닥 자동 판별)
  4. 벤치마크 지수   : 나스닥, 나스닥100, S&P500, 코스피, 코스닥
  5. 환율            : 원/달러 환율(USDKRW=X)
  6. 오류 처리       : 잘못된 코드, 데이터 없음, 네트워크 오류 → 이해하기 쉬운 한국어 메시지로 돌려줌
  7. 캐싱            : 한 번 받은 데이터는 기억해 두고, 같은 요청이 오면 다시 다운로드하지 않음

용어 정리
  - 티커(ticker)  : 주식 이름표. 애플 = AAPL, 삼성전자(야후 기준) = 005930.KS
  - 수정종가      : 배당·액면분할 효과를 반영해 과거 가격을 고친 종가.
                    액면분할(1주를 여러 주로 쪼개기) 때 가격이 '뚝' 떨어진 것처럼 보이는 착시를 없애 줘서
                    백테스트에서는 반드시 수정종가를 씁니다.
  - 캐싱(cache)   : 한 번 계산/다운로드한 결과를 잠깐 저장해 두는 것. 속도가 빨라지고 서버 부담도 줄어듭니다.

다른 파일에서 쓰는 법 (예시)
  from data.loader import get_price, search_korea_stock
  result = get_price("AAPL", "2024-01-01", "2024-12-31")
  if result.ok:
      print(result.data)      # 날짜별 수정종가 (pandas Series)
  else:
      print(result.error)     # 실패 이유 (한국어 문장)
"""

# ---------------------------------------------------------------------------
# 필요한 도구 불러오기
# ---------------------------------------------------------------------------
from dataclasses import dataclass   # 결과를 담는 '상자'를 간단히 만드는 파이썬 기본 도구
from datetime import date, datetime, timedelta  # 날짜 계산 도구
from pathlib import Path            # 파일 경로를 다루는 파이썬 기본 도구

import numpy as np                  # 숫자 계산 도구 (빈 값 NaN 등)
import pandas as pd                 # 표/시계열 데이터 도구
import streamlit as st              # 캐싱(st.cache_data)에 사용

import config                       # 벤치마크 목록 등 공통 설정값

# 야후 파이낸스에서 원/달러 환율을 뜻하는 기호
USDKRW_TICKER = "USDKRW=X"

# 캐시 유지 시간(초). 주가는 하루에 한 번 바뀌므로 1시간이면 충분합니다.
PRICE_CACHE_SECONDS = 60 * 60          # 1시간
LISTING_CACHE_SECONDS = 60 * 60 * 24   # 종목 목록은 자주 안 바뀌니 하루


# ===========================================================================
# 0) 결과 상자 : 모든 함수가 '같은 모양'으로 결과를 돌려주도록 통일
# ===========================================================================
@dataclass
class LoadResult:
    """
    데이터 불러오기 결과를 담는 상자

    data   : 성공했을 때의 데이터 (실패하면 None)
    error  : 실패했을 때의 이유 (성공하면 None)
    source : 데이터를 어디서 가져왔는지 ("yfinance" 또는 "FinanceDataReader")
    """
    data: object = None
    error: str | None = None
    source: str | None = None

    @property
    def ok(self) -> bool:
        """성공 여부. result.ok 처럼 괄호 없이 씁니다."""
        return self.error is None


class DataNotFoundError(Exception):
    """'데이터가 비어 있음'을 뜻하는 우리만의 오류 종류"""


# ===========================================================================
# 1) 종목 코드 규칙
# ===========================================================================
def build_ticker(code: str, market: str) -> str:
    """
    시장 종류에 맞게 야후 파이낸스용 티커를 만들어 주는 함수

    market 값:
        "US"     → 티커 그대로 (대문자로 통일)     예) aapl → AAPL
        "KOSPI"  → 6자리 코드 + ".KS"              예) 005930 → 005930.KS
        "KOSDAQ" → 6자리 코드 + ".KQ"              예) 035720 → 035720.KQ
    """
    code = str(code).strip().upper()   # 앞뒤 공백 제거 + 대문자로

    if market == "KOSPI":
        return f"{code.zfill(6)}.KS"   # zfill(6): 5930 처럼 앞의 0이 빠졌으면 6자리로 채워 줌
    if market == "KOSDAQ":
        return f"{code.zfill(6)}.KQ"
    return code                        # 미국(그 외)은 그대로


def _to_fdr_symbol(ticker: str) -> str:
    """
    야후 형식 티커를 FinanceDataReader(FDR) 형식으로 바꾸는 함수 (백업용)
    함수 이름 앞의 '_' 는 "이 파일 안에서만 쓰는 함수"라는 관례 표시입니다.

    예) 005930.KS → 005930,  ^KS11 → KS11,  USDKRW=X → USD/KRW
    """
    special = {
        "^IXIC": "IXIC",      # 나스닥 종합
        "^NDX": "NDX",        # 나스닥100
        "^GSPC": "US500",     # S&P500 (FDR 에서는 US500 이라고 부름)
        "^KS11": "KS11",      # 코스피
        "^KQ11": "KQ11",      # 코스닥
        USDKRW_TICKER: "USD/KRW",
    }
    if ticker in special:
        return special[ticker]
    if ticker.endswith(".KS") or ticker.endswith(".KQ"):
        return ticker[:-3]    # 뒤의 3글자(.KS / .KQ) 떼기
    return ticker


# ===========================================================================
# 2) 날짜 정리 도우미
# ===========================================================================
def _to_date(value) -> date:
    """문자열("2024-01-01"), datetime, date 무엇이 와도 date 로 통일"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return pd.to_datetime(value).date()


def _clean_series(series: pd.Series, name: str) -> pd.Series:
    """
    받아온 가격 데이터를 깔끔하게 정리하는 함수
      - 시간대 정보 제거 (미국/한국 데이터를 같은 날짜 기준으로 비교하기 위해)
      - 날짜 순서대로 정렬, 중복 날짜 제거, 빈 값 제거
    """
    series = series.copy()
    series.index = pd.to_datetime(series.index)
    if series.index.tz is not None:              # 시간대가 붙어 있으면
        series.index = series.index.tz_localize(None)  # 떼어 냄
    series.index = series.index.normalize()      # 시:분:초를 00:00:00 으로 (날짜만 남김)
    series = series[~series.index.duplicated(keep="last")]  # 같은 날짜가 두 번 있으면 마지막 것만
    series = series.sort_index().dropna().astype(float)
    series = series[series > 0]                  # 0 이하 가격은 데이터 오류 → 제거 (수익률 계산이 망가짐)
    series.index.name = "Date"
    series.name = name
    return series


# ===========================================================================
# 3) 실제 다운로드 함수들
#    _download_yfinance / _download_fdr : 출처 하나씩 받아 오는 함수 (캐시 없음)
#    _download_price                   : 두 출처를 차례로 시도하고, 성공한 결과를 캐시에 저장
#    주의: 실패 결과까지 캐시에 저장되면, 인터넷이 돌아와도 1시간 동안 계속 실패로 보입니다.
#    그래서 실패하면 '오류를 던지고(raise)', 오류는 캐시에 저장되지 않습니다.
# ===========================================================================
def _download_yfinance(ticker: str, start: date, end: date) -> pd.Series:
    """yfinance 로 수정종가 다운로드 (1차 시도)"""
    import yfinance as yf  # 필요할 때만 불러오기 (앱 첫 화면을 빠르게)

    # auto_adjust=True : 'Close' 열이 곧 수정종가가 되도록 함
    # yfinance 의 end 는 '그날은 포함하지 않음' 이라서 하루를 더해 줌
    df = yf.Ticker(ticker).history(
        start=start, end=end + timedelta(days=1), auto_adjust=True
    )
    if df is None or df.empty or "Close" not in df.columns:
        raise DataNotFoundError(f"yfinance 에서 {ticker} 데이터를 받지 못했습니다.")
    return _clean_series(df["Close"], ticker)


def _download_fdr(ticker: str, start: date, end: date) -> pd.Series:
    """FinanceDataReader 로 종가 다운로드 (2차 백업 시도)"""
    import FinanceDataReader as fdr

    symbol = _to_fdr_symbol(ticker)
    df = fdr.DataReader(symbol, start, end)
    if df is None or df.empty:
        raise DataNotFoundError(f"FinanceDataReader 에서 {symbol} 데이터를 받지 못했습니다.")

    # 'Adj Close'(수정종가)가 있으면 그걸, 없으면 'Close'(종가)를 사용
    # 참고: 한국 주식은 FDR 에서 보통 'Close' 만 오며, 수정주가 기준이 아닐 수 있습니다.
    column = "Adj Close" if "Adj Close" in df.columns else "Close"
    if column not in df.columns:
        raise DataNotFoundError(f"{symbol} 데이터에 종가 열이 없습니다.")
    return _clean_series(df[column], ticker)


class PriceDownloadError(Exception):
    """두 출처 모두 실패했을 때, 각각의 실패 이유(errors)를 담아 던지는 오류"""
    def __init__(self, errors: list[Exception]):
        super().__init__(" / ".join(f"{type(e).__name__}: {e}" for e in errors))
        self.errors = errors


@st.cache_data(ttl=PRICE_CACHE_SECONDS, show_spinner=False)
def _download_price(ticker: str, start: date, end: date) -> tuple[pd.Series, str]:
    """
    1차 yfinance → 실패하면 2차 FinanceDataReader. 돌려주는 값: (가격, 출처 이름)
    어느 출처에서 받았든 '성공한 결과'를 캐시에 저장하므로,
    같은 요청이 다시 오면 실패했던 yfinance 를 또 시도하지 않고 바로 돌려줍니다.
    """
    errors = []
    try:
        return _download_yfinance(ticker, start, end), "yfinance"
    except Exception as error:
        errors.append(error)
    try:
        return _download_fdr(ticker, start, end), "FinanceDataReader"
    except Exception as error:
        errors.append(error)
    raise PriceDownloadError(errors)


# ===========================================================================
# 4) 오류 메시지 번역기
# ===========================================================================
def _is_network_error(error: Exception) -> bool:
    """오류 내용을 보고 인터넷 연결 문제인지 추측하는 함수"""
    text = f"{type(error).__name__} {error}".lower()
    keywords = [
        "connection", "timeout", "timed out", "network", "resolve",
        "ssl", "proxy", "unreachable", "max retries", "curl", "ratelimit", "rate limit",
        "too many requests",
    ]
    return any(word in text for word in keywords)


def _friendly_error(ticker: str, errors: list[Exception]) -> str:
    """여러 번 시도한 오류들을 보고, 사람이 이해하기 쉬운 한 문장으로 바꿈"""
    # 라이브러리 자체가 설치되지 않은 경우 (ModuleNotFoundError) → 데이터 문제가 아니라 설치 문제
    missing = [e.name for e in errors if isinstance(e, ModuleNotFoundError)]
    if missing and len(missing) == len(errors):
        return (
            f"📦 설치 오류: {', '.join(missing)} 라이브러리가 설치되지 않았습니다. "
            "설치하기.bat 을 실행해 주세요."
        )
    if errors and all(_is_network_error(e) for e in errors):
        return (
            f"🌐 네트워크 오류: '{ticker}' 데이터를 받아오지 못했습니다. "
            "인터넷 연결을 확인하거나 잠시 후 다시 시도해 주세요."
        )
    return (
        f"🔍 '{ticker}' 데이터가 없습니다. 종목 코드가 올바른지, "
        "선택한 기간에 거래 기록이 있는지 확인해 주세요."
    )


# ===========================================================================
# 5) 주가 불러오기 (★ 다른 파일에서 주로 쓰는 함수)
# ===========================================================================
def get_price(ticker: str, start, end) -> LoadResult:
    """
    일별 수정종가를 불러오는 함수
      1차: yfinance  →  실패하면  2차: FinanceDataReader 로 자동 재시도

    매개변수:
        ticker : 야후 형식 티커 (예: "AAPL", "005930.KS", "^GSPC")
        start  : 시작일 (예: "2024-01-01")
        end    : 종료일 (예: "2024-12-31")

    돌려주는 값:
        LoadResult  (성공 시 .data 에 날짜별 가격 Series)
    """
    # --- 입력값 검사 ---
    ticker = str(ticker).strip().upper()
    if not ticker:
        return LoadResult(error="⚠️ 종목 코드를 입력해 주세요.")
    try:
        start_d, end_d = _to_date(start), _to_date(end)
    except Exception:
        return LoadResult(error="⚠️ 날짜 형식이 올바르지 않습니다. 예) 2024-01-01")
    if start_d >= end_d:
        return LoadResult(error="⚠️ 시작일은 종료일보다 앞이어야 합니다.")

    # --- yfinance → FinanceDataReader 순서로 시도 (성공하면 캐시에 저장) ---
    try:
        series, source = _download_price(ticker, start_d, end_d)
        return LoadResult(data=series, source=source)
    except PriceDownloadError as error:      # 둘 다 실패
        return LoadResult(error=_friendly_error(ticker, error.errors))
    except Exception as error:               # 그 밖의 예상 못 한 오류
        return LoadResult(error=_friendly_error(ticker, [error]))


# ===========================================================================
# 5-1) 종가 + 거래량 (전략 실험실의 '거래량' 조건용)
# ===========================================================================
def _clean_frame(close: pd.Series, volume: pd.Series | None, ticker: str) -> pd.DataFrame:
    """종가와 거래량을 같은 날짜 기준의 표로 정리 (종가는 _clean_series 규칙 그대로)"""
    close = _clean_series(close, ticker)
    if volume is None:
        volume = pd.Series(np.nan, index=close.index)
    volume = volume.copy()
    volume.index = pd.to_datetime(volume.index)
    if volume.index.tz is not None:
        volume.index = volume.index.tz_localize(None)
    volume.index = volume.index.normalize()
    volume = volume[~volume.index.duplicated(keep="last")]
    return pd.DataFrame({"Close": close, "Volume": volume.reindex(close.index).astype(float)})


@st.cache_data(ttl=PRICE_CACHE_SECONDS, show_spinner=False)
def _download_price_volume(ticker: str, start: date, end: date) -> tuple[pd.DataFrame, str]:
    """1차 yfinance → 2차 FinanceDataReader. 돌려주는 값: (Close·Volume 표, 출처)"""
    errors = []
    try:
        import yfinance as yf
        df = yf.Ticker(ticker).history(start=start, end=end + timedelta(days=1), auto_adjust=True)
        if df is None or df.empty or "Close" not in df.columns:
            raise DataNotFoundError(f"yfinance 에서 {ticker} 데이터를 받지 못했습니다.")
        return _clean_frame(df["Close"], df.get("Volume"), ticker), "yfinance"
    except Exception as error:
        errors.append(error)
    try:
        import FinanceDataReader as fdr
        df = fdr.DataReader(_to_fdr_symbol(ticker), start, end)
        if df is None or df.empty:
            raise DataNotFoundError(f"FinanceDataReader 에서 {ticker} 데이터를 받지 못했습니다.")
        column = "Adj Close" if "Adj Close" in df.columns else "Close"
        return _clean_frame(df[column], df.get("Volume"), ticker), "FinanceDataReader"
    except Exception as error:
        errors.append(error)
    raise PriceDownloadError(errors)


def get_price_volume(ticker: str, start, end) -> LoadResult:
    """
    일별 수정종가 + 거래량을 함께 불러오는 함수 (전략 실험실용)
    성공 시 .data = 열이 Close, Volume 인 표 (거래량이 없는 지수 등은 Volume 이 비어 있을 수 있음)
    """
    ticker = str(ticker).strip().upper()
    if not ticker:
        return LoadResult(error="⚠️ 종목 코드를 입력해 주세요.")
    try:
        start_d, end_d = _to_date(start), _to_date(end)
    except Exception:
        return LoadResult(error="⚠️ 날짜 형식이 올바르지 않습니다. 예) 2024-01-01")
    if start_d >= end_d:
        return LoadResult(error="⚠️ 시작일은 종료일보다 앞이어야 합니다.")
    try:
        frame, source = _download_price_volume(ticker, start_d, end_d)
        return LoadResult(data=frame, source=source)
    except PriceDownloadError as error:
        return LoadResult(error=_friendly_error(ticker, error.errors))
    except Exception as error:
        return LoadResult(error=_friendly_error(ticker, [error]))


def check_price_quality(prices: pd.Series, ticker: str, source: str | None = None) -> list[str]:
    """
    데이터 품질 검사 : 백테스트 결과를 망칠 수 있는 '이상한 데이터'를 찾아 경고 문장으로 돌려줌

    왜 필요한가요?
      - 액면분할(예: 삼성전자 2018년 50:1)이 반영되지 않은 가격이 들어오면
        하루에 -98% 폭락한 것처럼 보여, 백테스트 결과가 완전히 틀어집니다.
      - 한국 주식은 하루 가격제한폭이 ±30% 이므로, 그보다 크게 움직인 날은 거의 확실히 데이터 문제입니다.
      - 미국은 가격제한이 없지만 하루 ±50% 이상은 매우 드물어서 확인이 필요합니다.
    """
    warnings = []
    is_korea = ticker.endswith((".KS", ".KQ"))
    limit = 0.305 if is_korea else 0.50          # 한국 ±30% (반올림 오차 여유 0.5%p)
    daily = prices.pct_change().dropna()
    jumps = daily[daily.abs() > limit]
    if not jumps.empty:
        days = ", ".join(f"{d:%Y-%m-%d}({r:+.0%})" for d, r in jumps.head(3).items())
        more = f" 외 {len(jumps) - 3}일" if len(jumps) > 3 else ""
        warnings.append(
            f"데이터 점검: {ticker} 가 하루에 ±{limit:.0%} 넘게 움직인 날이 있어요 → {days}{more}. "
            "액면분할·병합이 반영되지 않은 데이터일 수 있으니 결과를 주의해서 보세요."
        )
    if is_korea and source == "FinanceDataReader":
        warnings.append(
            "데이터 점검: 야후 파이낸스가 응답하지 않아 백업 데이터(FinanceDataReader)를 썼어요. "
            "이 데이터는 배당이 반영된 수정주가가 아닐 수 있어 수익률이 조금 다를 수 있어요."
        )
    return warnings


# ===========================================================================
# 6) 벤치마크 · 환율
# ===========================================================================
def get_benchmark(name: str, start, end) -> LoadResult:
    """
    벤치마크 지수를 불러오는 함수
    name 예) "나스닥 종합", "나스닥100", "S&P500", "코스피", "코스닥"  (config.BENCHMARKS 참고)
    """
    if name not in config.BENCHMARKS:
        choices = ", ".join(config.BENCHMARKS.keys())
        return LoadResult(error=f"⚠️ 지원하지 않는 벤치마크입니다: {name} (가능: {choices})")
    return get_price(config.BENCHMARKS[name], start, end)


def get_usdkrw(start, end) -> LoadResult:
    """
    원/달러 환율을 불러오는 함수 (1달러 = 몇 원)
    미국 주식 수익률을 원화 기준으로 바꿔 한국 주식과 공정하게 비교할 때 사용합니다.
    """
    return get_price(USDKRW_TICKER, start, end)


# ===========================================================================
# 7) 한국 종목 검색
# ===========================================================================
#   한국 종목 목록은 받아올 수 있는 곳이 여러 군데입니다.
#   한 곳이 막혀도 앱이 멈추지 않도록, 아래 순서대로 하나씩 시도합니다.
#     ① 한국거래소 KIND 상장법인 목록 (직접 다운로드, 응답이 늦으면 한 번 더 시도)
#     ② FinanceDataReader (KOSPI / KOSDAQ 목록)
#     ③ FinanceDataReader (KRX-DESC 목록)
#     ④ pykrx
#     ⑤ 마지막으로 성공했을 때 저장해 둔 파일 (data/cache/krx_listing.csv)
#        → 모든 서버가 막혀도 검색은 계속 됩니다 (상장/폐지 반영이 조금 늦을 수 있음)
#   각 함수는 모두 같은 모양의 표(Code, Name, Market)를 돌려줍니다.

LISTING_FILE = Path(__file__).resolve().parent / "cache" / "krx_listing.csv"

def _make_listing(codes, names, market) -> pd.DataFrame:
    """코드/이름/시장을 받아 같은 모양의 표로 만들어 주는 도우미"""
    return pd.DataFrame({
        "Code": pd.Series(codes).astype(str).str.strip().str.zfill(6).values,
        "Name": pd.Series(names).astype(str).str.strip().values,
        "Market": market,   # 어느 목록에서 왔는지로 코스피/코스닥을 자동 판별
    })


def _listing_from_fdr() -> pd.DataFrame:
    """② FinanceDataReader 의 코스피/코스닥 목록"""
    import FinanceDataReader as fdr
    frames = []
    for market in ["KOSPI", "KOSDAQ"]:
        df = fdr.StockListing(market)
        # 버전에 따라 열 이름이 조금씩 달라서 있는 이름을 찾아 씀
        code_col = "Code" if "Code" in df.columns else "Symbol"
        frames.append(_make_listing(df[code_col], df["Name"], market))
    return pd.concat(frames, ignore_index=True)


def _listing_from_kind() -> pd.DataFrame:
    """
    ① 한국거래소 KIND(기업공시 사이트)의 상장법인 목록을 직접 다운로드
       - marketType=stockMkt  → 코스피
       - marketType=kosdaqMkt → 코스닥
       - 응답은 한글 인코딩(EUC-KR) HTML 표라서 pandas.read_html 로 읽음
       - 서버가 가끔 늦게 응답해서, 30초 기다려도 안 되면 한 번 더 시도
    """
    import io
    import requests
    url = "https://kind.krx.co.kr/corpgeneral/corpList.do"
    headers = {"User-Agent": "Mozilla/5.0"}   # 일반 브라우저처럼 보이게 하는 표시
    frames = []
    for market_type, market in [("stockMkt", "KOSPI"), ("kosdaqMkt", "KOSDAQ")]:
        for attempt in range(2):              # 최대 2번 시도
            try:
                response = requests.get(
                    url,
                    params={"method": "download", "marketType": market_type},
                    headers=headers,
                    timeout=30,               # 30초 안에 응답이 없으면 이번 시도는 포기
                )
                break
            except requests.exceptions.RequestException:
                if attempt == 1:              # 두 번째도 실패하면 오류를 그대로 던짐
                    raise
        response.raise_for_status()           # 서버가 오류를 돌려주면 여기서 오류 발생
        response.encoding = "euc-kr"          # 한글이 깨지지 않게 인코딩 지정
        table = pd.read_html(io.StringIO(response.text))[0]
        frames.append(_make_listing(table["종목코드"], table["회사명"], market))
    return pd.concat(frames, ignore_index=True)


def _listing_from_fdr_desc() -> pd.DataFrame:
    """③ FinanceDataReader 의 KRX-DESC 목록 (시장 구분 열이 함께 들어 있음)"""
    import FinanceDataReader as fdr
    df = fdr.StockListing("KRX-DESC")
    frames = []
    for market in ["KOSPI", "KOSDAQ"]:
        part = df[df["Market"].astype(str).str.upper() == market]
        frames.append(_make_listing(part["Code"], part["Name"], market))
    return pd.concat(frames, ignore_index=True)


def _listing_from_pykrx() -> pd.DataFrame:
    """④ pykrx 의 종목 목록"""
    from pykrx import stock
    frames = []
    for market in ["KOSPI", "KOSDAQ"]:
        codes = stock.get_market_ticker_list(market=market)
        names = [stock.get_market_ticker_name(c) for c in codes]
        frames.append(_make_listing(codes, names, market))
    return pd.concat(frames, ignore_index=True)


# (출처 이름, 함수) 목록. 위에서부터 차례대로 시도합니다.
_LISTING_SOURCES = [
    ("KRX KIND", _listing_from_kind),
    ("FinanceDataReader", _listing_from_fdr),
    ("FinanceDataReader KRX-DESC", _listing_from_fdr_desc),
    ("pykrx", _listing_from_pykrx),
]


@st.cache_data(ttl=LISTING_CACHE_SECONDS, show_spinner=False)
def _load_korea_listing() -> tuple[pd.DataFrame, str]:
    """
    코스피 + 코스닥 전 종목 목록을 불러오는 함수
    돌려주는 값: (표, 출처 이름)   표의 열: Code(6자리 코드), Name(종목명), Market(KOSPI/KOSDAQ)
    모든 출처가 실패하면 각 실패 이유를 모아 오류를 던집니다 (오류는 캐시에 저장되지 않음).
    """
    # 인터넷 서버(Streamlit Cloud, 미국에 있음)에서는 한국거래소 사이트가 느리거나 막히는 경우가 많아
    # 함께 올려 둔 종목목록 파일을 먼저 씁니다. (파일이 없을 때만 아래 서버들을 차례로 시도)
    if config.IS_CLOUD and LISTING_FILE.exists():
        listing = pd.read_csv(LISTING_FILE, dtype=str, encoding="utf-8-sig")
        return listing, "함께 올린 종목목록 파일"

    failures = []
    for source_name, loader_func in _LISTING_SOURCES:
        try:
            listing = loader_func()
            listing = listing.dropna().drop_duplicates(subset="Code").reset_index(drop=True)
            # 코스피·코스닥 둘 다 충분히 들어 있어야 정상으로 인정 (반쪽짜리 목록 방지)
            counts = listing["Market"].value_counts()
            if counts.get("KOSPI", 0) < 100 or counts.get("KOSDAQ", 0) < 100:
                raise DataNotFoundError(f"목록이 너무 짧음 {counts.to_dict()}")
            _save_listing_file(listing)       # 다음에 서버가 막힐 때를 대비해 파일로 저장
            return listing, source_name
        except Exception as error:
            failures.append(f"{source_name}: {type(error).__name__}: {error}")

    # 모든 서버가 실패 → 저장해 둔 파일이 있으면 그걸 사용
    if LISTING_FILE.exists():
        listing = pd.read_csv(LISTING_FILE, dtype=str, encoding="utf-8-sig")
        saved_day = datetime.fromtimestamp(LISTING_FILE.stat().st_mtime).date()
        return listing, f"저장된 종목목록 ({saved_day} 기준)"

    # 여기까지 왔다면 모든 출처가 실패
    raise DataNotFoundError(" / ".join(failures))


def _save_listing_file(listing: pd.DataFrame):
    """종목 목록을 CSV 파일로 저장 (저장에 실패해도 앱은 계속 동작)"""
    try:
        LISTING_FILE.parent.mkdir(parents=True, exist_ok=True)
        listing.to_csv(LISTING_FILE, index=False, encoding="utf-8-sig")
    except Exception:
        pass


def get_korea_listing() -> LoadResult:
    """한국 전 종목 목록 (화면의 자동완성 목록 등에 사용)"""
    try:
        listing, source_name = _load_korea_listing()
        return LoadResult(data=listing, source=source_name)
    except Exception as error:
        if isinstance(error, ModuleNotFoundError):
            return LoadResult(error=f"📦 설치 오류: {error.name} 라이브러리가 설치되지 않았습니다. 설치하기.bat 을 실행해 주세요.")
        # 어느 출처가 왜 실패했는지 '상세' 로 함께 보여 줘야 원인을 찾기 쉽습니다
        prefix = "🌐 네트워크 오류" if _is_network_error(error) else "⚠️ 오류"
        return LoadResult(error=f"{prefix}: 한국 종목 목록을 불러오지 못했습니다. (상세: {error})")


# 자주 쓰는 줄임말 → 정식 이름 (띄어쓰기 없이, 영문은 대문자로 적기)
KOREAN_ALIASES = {
    "현대차": "현대자동차",
    "하이닉스": "SK하이닉스",
    "네이버": "NAVER",
    "엘지전자": "LG전자",
    "엘지화학": "LG화학",
    "엘지에너지솔루션": "LG에너지솔루션",
    "엘지엔솔": "LG에너지솔루션",
    "삼전": "삼성전자",
    "포스코": "POSCO홀딩스",
    "카뱅": "카카오뱅크",
    "기아차": "기아",
    "현대모비스": "현대모비스",
}


def search_korea_stock(query: str, limit: int = 10) -> LoadResult:
    """
    종목명(또는 6자리 코드)으로 한국 종목을 찾는 함수

    예) "삼성전자" → [{"name": "삼성전자", "code": "005930", "market": "KOSPI", "ticker": "005930.KS"}, ...]

    찾는 순서: ① 이름이 정확히 같은 종목 → ② 이름에 검색어가 들어간 종목
    결과 .data 는 후보 목록(list). 첫 번째가 가장 정확한 결과입니다.
    """
    query = str(query).strip()
    if not query:
        return LoadResult(error="⚠️ 종목명을 입력해 주세요.")

    listing_result = get_korea_listing()
    if not listing_result.ok:
        return listing_result
    listing = listing_result.data

    # 띄어쓰기와 대소문자 차이는 무시하고 비교 ("삼성 전자" 도 찾도록)
    def normalize(text):
        return text.str.replace(" ", "", regex=False).str.upper()

    names = normalize(listing["Name"])
    key = query.replace(" ", "").upper()
    # 자주 쓰는 줄임말 → 거래소 목록의 정식 이름 (예: '현대차' 로 찾으면 '현대차증권'이 먼저 나오는 문제 방지)
    if key in KOREAN_ALIASES and (names == KOREAN_ALIASES[key]).any():
        key = KOREAN_ALIASES[key]

    if key.isdigit():                                    # 숫자면 코드로 검색
        matched = listing[listing["Code"] == key.zfill(6)]
    else:
        exact = listing[names == key]                    # ① 정확히 일치
        partial = listing[names.str.contains(key, regex=False) & (names != key)]  # ② 포함
        # 포함 검색은 이름이 짧은 순으로 (삼성전자 → 삼성전자우 → ... 순서가 되도록)
        partial = partial.assign(_len=partial["Name"].str.len()).sort_values("_len").drop(columns="_len")
        matched = pd.concat([exact, partial])

    if matched.empty:
        return LoadResult(error=f"🔍 '{query}' 와(과) 일치하는 한국 종목을 찾지 못했습니다.")

    results = [
        {
            "name": row.Name,
            "code": row.Code,
            "market": row.Market,
            "ticker": build_ticker(row.Code, row.Market),  # 코스피 .KS / 코스닥 .KQ 자동
        }
        for row in matched.head(limit).itertuples()
    ]
    return LoadResult(data=results, source=listing_result.source)


# ===========================================================================
# 8) 화면에서 쓰기 편하게 묶은 함수
# ===========================================================================
def resolve_ticker(market: str, user_input: str) -> LoadResult:
    """
    사용자가 입력한 값을 야후 티커로 바꿔 주는 함수
        market="US", user_input="aapl"     → "AAPL"
        market="KR", user_input="삼성전자" → "005930.KS"
    결과 .data 는 {"name", "ticker", "market"} 사전
    """
    user_input = str(user_input).strip()
    if not user_input:
        return LoadResult(error="⚠️ 종목을 입력해 주세요.")

    if market == "US":
        ticker = build_ticker(user_input, "US")
        return LoadResult(data={"name": ticker, "ticker": ticker, "market": "US"})

    found = search_korea_stock(user_input, limit=1)
    if not found.ok:
        return found
    best = found.data[0]
    return LoadResult(
        data={"name": best["name"], "ticker": best["ticker"], "market": best["market"]},
        source=found.source,
    )
