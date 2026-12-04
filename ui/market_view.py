"""
ui/market_view.py : '시세' 탭 화면 (증권 앱의 현재가 · 차트 화면)
==========================================================================
화면 구성 (위에서 아래로)
    ① 시장 지수 띠   : 코스피 · 코스닥 · 나스닥 · S&P500 · 원/달러
    ② 종목 고르기    : 미국은 티커, 한국은 종목명 검색
    ③ 현재가        : 현재가 · 전일대비 · 장 상태 + 시가/고가/저가/거래량/52주/시가총액/PER/PBR/배당
    ④ 차트          : 기간(1일~전체) · 캔들/라인 · 이동평균선 · 볼린저 · RSI · MACD · 거래량
    ⑤ 아래 탭       : 관심종목 / 뉴스 / 기업 정보

자동 새로고침
    장이 열려 있을 때만 ③·④ 부분이 정해진 초마다 저절로 다시 그려져요. (st.fragment 기능)
    화면 전체가 아니라 그 부분만 바뀌어서 깜빡임이 적어요.

이 탭은 투자 연구의 '시험 조건'와 따로 움직여요. 여기서 고른 종목은 백테스트에 영향을 주지 않아요.
"""

from __future__ import annotations

import traceback
import pandas as pd
import streamlit as st

from data.realtime import (
    CHART_PERIODS, CRYPTO_PERIODS, _download_candles, _download_quote, _download_snapshot,
    _download_upbit_candles, _download_upbit_ticker, display_name, get_candles, get_crypto_candles,
    get_crypto_quote, get_market_overview, get_news, get_profile, get_quote, get_snapshot, market_of, market_status,
    search_symbols, yahoo_symbol,
)
from services.error_log import log_error
import streamlit.components.v1 as components

from services.market import (
    DEFAULT_WATCHLIST, add_to_watchlist, change_color, format_big, format_change, format_price,
    format_volume, parse_watchlist, remove_from_watchlist, trim_to_window, watchlist_to_text,
)
from ui import theme as T
from ui.components import empty_state, error_state, page_header, section_title
from ui.tvchart import tv_chart

DELAY_NOTE = {"KR": "약 20분 지연 시세", "US": "최대 15분 지연 시세", "CRYPTO": "업비트 실시간 시세"}
REFRESH_CHOICES = {"5초": 5, "10초": 10, "30초": 30, "1분": 60}
OPEN_STATES = {"장중", "24시간 거래"}

# 기능 설명 (화면 아래 '시세 탭 기능 설명' 에 나와요)
FEATURE_HELP = [
    ("시장 지수 띠", "맨 위 카드들. 코스피 · 코스닥 · 나스닥 · S&P500 · 환율 · 비트코인이 오늘 얼마나 올랐는지 한눈에 봐요."),
    ("검색", "한 칸에 삼성전자 · 005930 · AAPL · 비트코인 아무거나 입력해요. 아래 '많이 찾는 종목' 을 눌러도 돼요."),
    ("현재가 카드", "지금 가격과 전일 대비 등락이에요. 빨강은 상승, 파랑은 하락. 시가 · 고가 · 저가도 전일 종가보다 높으면 빨강이에요."),
    ("실시간 · 지연", "코인은 업비트 체결이 들어올 때마다 차트가 바로 움직여요(실시간). 주식은 무료 데이터라 한국 약 20분, 미국 최대 15분 늦어요."),
    ("기간 버튼", "1일(분봉)부터 전체(월봉)까지. 차트를 왼쪽으로 끌면 더 예전 봉도 볼 수 있어요."),
    ("차트 도구막대", "차트 위 버튼으로 캔들/라인/영역, 이동평균선(5·20·60·120), 볼린저 · 거래량 · RSI · MACD 를 켜고 꺼요. '? 설명' 을 누르면 지표 뜻이 나와요."),
    ("자동 새로고침", "장이 열려 있을 때 정한 간격(5초~1분)마다 현재가와 차트를 다시 받아요. 확대해 둔 화면은 그대로 유지돼요."),
    ("트레이딩뷰 원본 차트", "트레이딩뷰 공식 무료 차트예요. 추세선 그리기 · 지표 100개 이상을 쓸 수 있어요. (한국 종목은 트레이딩뷰가 무료 차트에 제공하지 않아 미국 · 코인만 가능)"),
    ("관심종목", "☆ 버튼으로 담으면 홈 화면 목록에 나와요. 홈에서 줄을 누르면 바로 그 종목으로 와요."),
    ("뉴스 · 기업 정보", "야후 파이낸스의 최신 기사와 PER · PBR · 업종 같은 회사 정보예요."),
]

CSS = f"""
<style>
  /* 시장 지수: 얇은 테두리 칸이 가로로 (폰에서는 옆으로 밀어서 봄) */
  .mk-strip {{ display:flex; gap:0; margin:.1rem 0 1rem; overflow-x:auto; scrollbar-width:none;
              border:1px solid {T.LINE}; border-radius:{T.RADIUS}; background:{T.SURFACE}; }}
  .mk-strip::-webkit-scrollbar {{ display:none; }}
  .mk-idx {{ flex:1 0 128px; padding:.7rem .9rem; border-right:1px solid {T.LINE_SOFT}; }}
  .mk-idx:last-child {{ border-right:none; }}
  .mk-idx .n {{ font-size:.74rem; color:{T.MUTED}; font-weight:500; }}
  .mk-idx .v {{ font-size:1rem; font-weight:600; color:{T.TEXT}; margin-top:.15rem; }}
  .mk-idx .c {{ font-size:.78rem; font-weight:600; margin-top:.05rem; }}

  /* 현재가 카드 */
  .mk-card {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; padding:1.1rem 1.2rem .4rem;
             margin:.5rem 0 .7rem; }}
  .mk-head .name {{ font-size:.98rem; font-weight:600; color:{T.TEXT}; }}
  .mk-head .chip {{ font-size:.72rem; color:{T.MUTED}; border:1px solid {T.LINE}; padding:.05rem .4rem; border-radius:4px;
                   margin-left:.45rem; vertical-align:middle; font-weight:500; }}
  .mk-head .price {{ font-size:2.1rem; font-weight:700; line-height:1.2; margin-top:.3rem; letter-spacing:-0.02em; color:{T.TEXT}; }}
  .mk-head .chg {{ font-size:.98rem; font-weight:600; margin-top:.1rem; }}
  .mk-head .meta {{ font-size:.75rem; color:{T.FAINT}; margin-top:.5rem; }}
  .mk-head .dot {{ display:inline-block; width:6px; height:6px; border-radius:50%; margin-right:.35rem; vertical-align:middle; }}
  .mk-grid {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(118px, 1fr)); margin-top:1rem;
             border-top:1px solid {T.LINE}; }}
  .mk-grid > div {{ padding:.6rem 0; border-bottom:1px solid {T.LINE_SOFT}; }}
  .mk-grid .k {{ font-size:.74rem; color:{T.MUTED}; }}
  .mk-grid .v {{ font-size:.94rem; font-weight:600; color:{T.TEXT}; margin-top:.1rem; }}

  /* 화면 소제목 */
  .pg-title {{ display:flex; justify-content:space-between; align-items:baseline; font-size:.8rem; font-weight:700;
              color:{T.MUTED}; letter-spacing:.06em; text-transform:uppercase; margin:.3rem 0 .55rem; }}

  /* 홈 관심종목: 버튼을 표의 줄처럼 (이름 왼쪽 · 가격 · 등락률) */
  .st-key-watchrows {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; padding:.15rem 0; gap:0 !important; }}
  .st-key-watchrows [data-testid="stElementContainer"] {{ margin:0; }}
  .st-key-watchrows .stButton > button {{
      background:transparent; border:none; border-bottom:1px solid {T.LINE_SOFT}; border-radius:0; justify-content:flex-start;
      text-align:left; min-height:56px; padding:.45rem 1rem; font-weight:500;
  }}
  .st-key-watchrows [data-testid="stElementContainer"]:last-child .stButton > button {{ border-bottom:none; }}
  .st-key-watchrows .stButton > button:hover {{ background:{T.SURFACE_2}; }}
  .st-key-watchrows .stButton > button p {{ font-size:.95rem; color:{T.TEXT}; }}

  .mk-idx .spark {{ display:block; width:100%; height:26px; margin-top:.4rem; }}
  .mv-h {{ font-size:.76rem; color:{T.TEXT_2}; font-weight:600; margin:.2rem 0 .4rem; }}
  .st-key-mvuprows, .st-key-mvdnrows {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS};
                                       padding:.15rem 0; gap:0 !important; margin-bottom:{T.SPACE * 1.5}px; }}
  .st-key-mvuprows [data-testid="stElementContainer"], .st-key-mvdnrows [data-testid="stElementContainer"] {{ margin:0; }}
  .st-key-mvuprows .stButton > button, .st-key-mvdnrows .stButton > button {{
      background:transparent; border:none; border-bottom:1px solid {T.LINE_SOFT}; border-radius:0; justify-content:flex-start;
      text-align:left; min-height:50px; padding:.4rem 1rem; font-weight:500;
  }}
  .st-key-mvuprows .stButton > button:hover, .st-key-mvdnrows .stButton > button:hover {{ background:{T.SURFACE_2}; }}
  .st-key-mvuprows [data-testid="stElementContainer"]:last-child .stButton > button,
  .st-key-mvdnrows [data-testid="stElementContainer"]:last-child .stButton > button {{ border-bottom:none; }}

  /* 뉴스: 줄 목록 */
  .mk-news {{ border-bottom:1px solid {T.LINE_SOFT}; padding:.8rem 0; }}
  .mk-news:last-child {{ border-bottom:none; }}
  .mk-news a {{ font-weight:500; color:{T.TEXT}; text-decoration:none; line-height:1.5; font-size:.92rem; }}
  .mk-news a:hover {{ color:{T.ACCENT}; }}
  .mk-news .s {{ font-size:.74rem; color:{T.FAINT}; margin-top:.25rem; }}
</style>
"""


# ---------------------------------------------------------------------------
# 0) 처음 한 번 기본값 넣기
# ---------------------------------------------------------------------------
QUICK = ["삼성전자", "SK하이닉스", "AAPL", "NVDA", "TSLA", "비트코인"]     # 검색창 아래 '많이 찾는 종목'


def _init_state():
    defaults = {"mk_q": "삼성전자", "mk_period": "1일", "mk_auto": True, "mk_refresh": "10초", "mk_tvwidget": False,
                "mk_sub": "뉴스"}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    if "mk_watch" not in st.session_state:
        # 주소창 ?watch=... 에 저장된 목록이 있으면 그걸 쓰고, 없으면 기본 목록
        saved = parse_watchlist(st.query_params.get("watch"))
        st.session_state["mk_watch"] = saved or list(DEFAULT_WATCHLIST)


def _save_watchlist(items: list[str]):
    st.session_state["mk_watch"] = items
    st.query_params["watch"] = watchlist_to_text(items)


def _show_ticker(ticker: str):
    """홈의 관심종목 · 바로가기를 누르면 그 종목 화면으로 (콜백이라 위젯보다 먼저 실행됨)"""
    query = ticker.split(".")[0] if market_of(ticker) == "KR" else ticker    # 한국은 6자리 코드로 넣으면 정확히 찾아짐
    st.session_state["mk_q"] = query
    st.session_state.pop("mk_pick", None)
    st.session_state["nav"] = "종목"


def _on_quick():
    picked = st.session_state.get("mk_quick")
    if picked:
        st.session_state["mk_q"] = picked
        st.session_state.pop("mk_pick", None)
    st.session_state["mk_quick"] = None


# ---------------------------------------------------------------------------
# ① 시장 지수 띠
# ---------------------------------------------------------------------------
def _overview_strip():
    result = get_market_overview()
    if not result.ok:
        st.caption("시장 지수를 잠시 불러오지 못했어요.")
        return
    cards = []
    for name, row in result.data.iterrows():
        if row["price"] is None or pd.isna(row["price"]):
            continue
        digits = 0 if row["price"] >= 100_000 else 2                 # 비트코인처럼 큰 숫자는 소수점 없이
        value = f"{row['price']:,.{digits}f}" + ("원" if name in ("원/달러", "비트코인") else "")
        color = change_color(row["change"])
        cards.append(f"<div class='mk-idx'><div class='n'>{name}</div><div class='v'>{value}</div>"
                     f"<div class='c' style='color:{color}'>{row['change_pct']:+.2%}</div>"
                     f"{sparkline(row.get('trend') or [], color)}</div>")
    st.markdown(f"<div class='mk-strip'>{''.join(cards)}</div>", unsafe_allow_html=True)


def sparkline(values: list, color: str, width: int = 110, height: int = 26) -> str:
    """최근 한 달 종가로 그린 아주 작은 선 그래프 (SVG). 값이 2개 미만이면 빈 칸"""
    vals = [float(v) for v in values if v is not None and v == v]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = width / (len(vals) - 1)
    pts = " ".join(f"{i * step:.1f},{height - 2 - (v - lo) / span * (height - 4):.1f}" for i, v in enumerate(vals))
    return (f"<svg class='spark' viewBox='0 0 {width} {height}' preserveAspectRatio='none' aria-hidden='true'>"
            f"<polyline points='{pts}' fill='none' stroke='{color}' stroke-width='1.4' vector-effect='non-scaling-stroke'/></svg>")


# 홈 '오늘의 움직임' 에서 살펴볼 주요 종목 (한국 · 미국 대형주)
POPULAR = ["005930.KS", "000660.KS", "373220.KS", "005380.KS", "035420.KS", "035720.KS", "068270.KS",
           "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD", "AVGO"]


def _mover_rows(snap: pd.DataFrame, tickers: list, key_prefix: str):
    """종목 줄 버튼 목록 (누르면 그 종목 화면으로). 관심종목 목록과 같은 모양"""
    with st.container(key=f"{key_prefix}rows"):
        for t in tickers:
            price = format_price(snap.loc[t, "price"], "USD" if market_of(t) == "US" else "KRW")
            pct = snap.loc[t, "change_pct"]
            tone = "green" if pct > 0 else ("red" if pct < 0 else "gray")
            st.button(f"**{display_name(t)}**　　{price}　:{tone}[{pct:+.2%}]", key=f"{key_prefix}_{t}",
                      on_click=_show_ticker, args=(t,), width="stretch")


def _movers():
    """주요 종목 중 오늘 많이 오른 3개 · 많이 내린 3개 (실제 시세)"""
    result = get_snapshot(POPULAR)
    if not result.ok or result.data.empty:
        empty_state("오늘의 움직임을 불러오지 못했어요", "잠시 후 다시 열어 보세요.")
        return
    snap = result.data.dropna(subset=["change_pct"])
    ranked = snap.sort_values("change_pct", ascending=False)
    up = [t for t in ranked.index[:3] if ranked.loc[t, "change_pct"] > 0]
    down = [t for t in ranked.index[::-1][:3] if ranked.loc[t, "change_pct"] < 0]
    st.markdown(f"<div class='mv-h'>많이 오른 종목</div>", unsafe_allow_html=True)
    if up:
        _mover_rows(snap, up, "mvup")
    else:
        st.caption("오늘 오른 종목이 없어요.")
    st.markdown(f"<div class='mv-h'>많이 내린 종목</div>", unsafe_allow_html=True)
    if down:
        _mover_rows(snap, down, "mvdn")
    else:
        st.caption("오늘 내린 종목이 없어요.")
    st.caption(f"한국 · 미국 대형주 {len(snap)}개 기준 · 전일 대비")


def _market_news():
    result = get_news("SPY", limit=6)
    if not result.ok or not result.data:
        empty_state("시장 뉴스를 불러오지 못했어요", "잠시 후 다시 열어 보세요.")
        return
    html = "".join(
        f"<div class='mk-news'><a href='{n['link']}' target='_blank'>{n['title']}</a>"
        f"<div class='s'>{n['publisher']} · {n['time']}</div></div>" for n in result.data
    )
    st.markdown(f"<div class='ds-card' style='padding:.2rem 1.1rem'>{html}</div>", unsafe_allow_html=True)


def _go(page: str, sub: str | None = None):
    st.session_state["nav"] = page
    if sub:
        st.session_state["research_page"] = sub


def _shortcuts():
    """다른 기능으로 바로 가기 (실제로 그 화면으로 이동)"""
    c1, c2, c3 = st.columns(3)
    c1.button("포트폴리오 위험 분석  →", key="go_pf", on_click=_go, args=("포트폴리오",), width="stretch",
              help="내 종목 · 비중으로 VaR · ES 측정")
    c2.button("전략 실험실  →", key="go_lab", on_click=_go, args=("투자 연구", "전략 실험실"), width="stretch",
              help="카드를 골라 매매 규칙을 과거 데이터로 시험")
    c3.button("백테스트  →", key="go_bt", on_click=_go, args=("투자 연구", "백테스트"), width="stretch",
              help="기본 전략 3개로 과거 성과 확인")


# ---------------------------------------------------------------------------
# ② 종목 검색 (한 칸에 아무거나)
# ---------------------------------------------------------------------------
def _search_box() -> dict | None:
    query = st.text_input("종목 검색", key="mk_q", placeholder="삼성전자, AAPL, 비트코인 …",
                          label_visibility="collapsed")
    st.pills("많이 찾는 종목", QUICK, key="mk_quick", on_change=_on_quick, label_visibility="collapsed")
    if not query.strip():
        return None
    found = search_symbols(query)
    if not found:
        empty_state("검색 결과가 없어요", "한국 종목은 이름(삼성전자)이나 6자리 코드, 미국 종목은 티커(AAPL), 코인은 이름(비트코인)으로 찾아보세요.")
        return None
    if len(found) > 1:
        labels = [f"{f['name']} · {f['market']} ({f['ticker']})" for f in found]
        picked = st.selectbox("검색 결과", labels, key="mk_pick", label_visibility="collapsed")
        return found[labels.index(picked)] if picked in labels else found[0]
    return found[0]


# ---------------------------------------------------------------------------
# ③ 현재가 머리 부분 + 세부 시세
# ---------------------------------------------------------------------------
def _quote_header(symbol: dict, quote, status: dict) -> str:
    """현재가 부분 HTML (아래 세부 시세와 한 카드로 묶어서 그려요)"""
    color = change_color(quote.change)
    state = status["state"]
    state_color = T.POS if state in OPEN_STATES else T.FAINT
    market = market_of(symbol["ticker"])
    chip = "" if symbol["name"] == symbol["ticker"] else f"<span class='chip'>{symbol['ticker']}</span>"
    return (
        f"""<div class='mk-head'>
              <div class='name'>{symbol['name']}{chip}</div>
              <div class='price'>{format_price(quote.price, quote.currency)}</div>
              <div class='chg' style='color:{color}'>{format_change(quote.change, quote.change_pct, quote.currency)}</div>
              <div class='meta'><span class='dot' style='background:{state_color}'></span><b style='color:{state_color}'>{status['tz_name']} {state}</b>
                 · {'한국' if market == 'CRYPTO' else '현지'} {status['local_time']} · {DELAY_NOTE[market]} · 갱신 {pd.Timestamp.now(tz='Asia/Seoul').strftime('%H:%M:%S')} (한국 시각)</div>
            </div>"""
    )


def _detail_grid(quote, profile: dict | None) -> str:
    cur, prev = quote.currency, quote.prev_close

    def colored(value):                         # 시가 · 고가 · 저가는 전일 종가보다 높으면 빨강, 낮으면 파랑
        if value is None:
            return "-"
        return f"<span style='color:{change_color(value - prev)}'>{format_price(value, cur)}</span>"

    def ratio(value, suffix=""):
        return "-" if value is None else f"{value:,.2f}{suffix}"

    p = profile or {}
    items = [
        ("전일 종가", format_price(prev, cur)), ("시가", colored(quote.open)),
        ("고가", colored(quote.high)), ("저가", colored(quote.low)),
        ("거래량(24시간)" if quote.ticker.upper().startswith("KRW-") else "거래량", format_volume(quote.volume)), ("52주 최고", format_price(quote.year_high, cur)),
        ("52주 최저", format_price(quote.year_low, cur)), ("시가총액", format_big(quote.market_cap, cur)),
    ]
    if profile:                                  # 기업 정보를 받았을 때만 투자 지표 칸을 보여줌 (빈칸만 늘어나지 않게)
        items += [
            ("PER", ratio(p.get("per"), "배")), ("PBR", ratio(p.get("pbr"), "배")),
            ("배당수익률", "-" if p.get("dividend_yield") is None else f"{p['dividend_yield']:.2%}"),
        ]
    cells = "".join(f"<div><div class='k'>{k}</div><div class='v'>{v}</div></div>" for k, v in items)
    return f"<div class='mk-grid'>{cells}</div>"


# ---------------------------------------------------------------------------
# ③+④ 저절로 새로고침되는 부분 (현재가 + 차트)
# ---------------------------------------------------------------------------
def _live_section(symbol: dict, profile: dict | None):
    try:
        ticker = symbol["ticker"]
        market = market_of(ticker)
        status = market_status(market)
        quote_result = get_crypto_quote(ticker) if market == "CRYPTO" else get_quote(ticker)
        if not quote_result.ok:
            error_state("시세를 불러오지 못했어요", quote_result.error)
            return
        quote = quote_result.data
        if profile and profile.get("name") and market == "US":
            symbol = {**symbol, "name": profile["name"]}       # 미국 종목은 티커 대신 회사 이름 표시
        card = _quote_header(symbol, quote, status) + _detail_grid(quote, profile)
        st.markdown(f"<div class='mk-card'>{card}</div>", unsafe_allow_html=True)
        # 기간 버튼은 차트 바로 위 (이 부분 안에 있어서 눌러도 현재가 · 차트만 빠르게 다시 그려짐)
        st.segmented_control("기간", list(CHART_PERIODS), key="mk_period", label_visibility="collapsed")
        _chart(symbol, quote)
    except Exception:
        log_error(traceback.format_exc())
        error_state("시세 화면을 그리는 중 문제가 생겼어요", "잠시 후 다시 시도해 주세요.")


def _chart(symbol: dict, quote):
    """트레이딩뷰 엔진 차트 (components/tvchart). 같은 종목 · 기간이면 끝부분만 고쳐져서 확대가 유지돼요"""
    period_key = st.session_state.get("mk_period") or "1일"
    ticker = symbol["ticker"]
    market = market_of(ticker)
    if market == "CRYPTO":
        _, _, visible, interval_sec, _ = CRYPTO_PERIODS[period_key]
        result = get_crypto_candles(ticker, period_key)
        intraday = interval_sec < 86400
        # 업비트에서 받은 봉이면 브라우저가 업비트 웹소켓에 직접 붙어서 체결마다 봉을 움직임
        live = ({"type": "upbit", "code": ticker, "interval": interval_sec, "tzOffset": 9 * 3600}
                if result.ok and result.source == "업비트" else None)
        window = None
    else:
        _, interval, _, window = CHART_PERIODS[period_key]
        result = get_candles(ticker, period_key)
        intraday = interval in ("1m", "5m", "30m")
        live, visible = None, None
    if not result.ok:
        error_state("차트 데이터를 불러오지 못했어요", result.error)
        return
    df = result.data
    if window is not None:
        visible = len(trim_to_window(df, window))        # 앞쪽은 지표 계산용, 화면엔 이 기간만 먼저 보여줌
    tv_chart(
        df, data_key=f"{ticker}|{period_key}", title=symbol["name"],
        decimals=0 if quote.currency == "KRW" else 2, intraday=intraday,
        prev_close=quote.prev_close if period_key == "1일" else None, live=live,
        delay_label="실시간" if live else ("지연 약 20분" if market == "KR" else "지연 최대 15분"),
        visible_bars=visible, key="mk_tvchart",
    )
    unit = "실시간 체결 반영" if live else f"출처 {result.source}"
    note = " · 장 시작 전이면 직전 거래일 모습이에요" if period_key == "1일" and market != "CRYPTO" else ""
    st.caption(f"봉 {len(df):,}개 · {unit}{note} · 차트 위 '? 설명' 을 누르면 버튼 뜻이 나와요")


def _tradingview_widget(symbol: dict):
    """트레이딩뷰 공식 무료 차트 위젯 (그리기 도구 · 지표 100개+). 한국 종목은 트레이딩뷰가 위젯에 제공하지 않음"""
    market = market_of(symbol["ticker"])
    if market == "KR":
        empty_state("이 종목은 트레이딩뷰 원본 차트가 없어요", "트레이딩뷰 무료 차트는 한국거래소 종목을 지원하지 않아요. 미국 주식이나 코인에서 써 보세요.")
        return
    tv_symbol = f"UPBIT:{symbol['ticker'].split('-')[1]}KRW" if market == "CRYPTO" else symbol["ticker"]
    config_json = (
        '{"autosize": true, "symbol": "%s", "interval": "D", "timezone": "Asia/Seoul", "theme": "dark", "backgroundColor": "#131D2D", "gridColor": "rgba(31,43,64,0.5)", '
        '"style": "1", "locale": "kr", "allow_symbol_change": true, "hide_side_toolbar": false, '
        '"withdateranges": true, "support_host": "https://www.tradingview.com"}' % tv_symbol
    )
    components.html(
        f"""<div class="tradingview-widget-container" style="height:560px;width:100%">
              <div class="tradingview-widget-container__widget" style="height:calc(100% - 32px);width:100%"></div>
              <script type="text/javascript" src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" async>
              {config_json}
              </script>
            </div>""",
        height=570,
    )
    st.caption("트레이딩뷰 공식 무료 위젯이에요. 왼쪽 연필 아이콘으로 추세선을 긋고, 위쪽 'fx 지표'로 지표를 더할 수 있어요. "
               "주식 시세는 트레이딩뷰도 지연 시세예요.")


# ---------------------------------------------------------------------------
# ④ 차트 설정 (기간 · 모양 · 지표 · 자동 새로고침)
# ---------------------------------------------------------------------------
def _refresh_interval(market: str) -> int | None:
    """자동 새로고침 간격(초). 꺼져 있거나 장이 닫혀 있으면 None (지난번에 고른 설정값을 읽음)"""
    if not st.session_state.get("mk_auto") or market_status(market)["state"] not in OPEN_STATES:
        return None
    return REFRESH_CHOICES.get(st.session_state.get("mk_refresh"), 10)


def _chart_settings(market: str):
    """차트 아래 설정 상자 (평소엔 접혀 있어 화면이 깔끔). 지표 켜고 끄기는 차트 위 도구막대에서 해요"""
    with st.expander("자동 새로고침 · 트레이딩뷰 원본 차트"):
        c1, c2 = st.columns([1.4, 1])
        auto = c1.toggle("자동 새로고침", key="mk_auto",
                         help="장이 열려 있을 때만 정한 간격마다 현재가와 차트를 다시 받아요. 코인 차트는 이것과 상관없이 늘 실시간이에요.")
        c2.selectbox("간격", list(REFRESH_CHOICES), key="mk_refresh", label_visibility="collapsed", disabled=not auto)
        if auto and market_status(market)["state"] not in OPEN_STATES:
            st.caption("지금은 장이 열려 있지 않아서 자동 새로고침을 쉬고 있어요.")
        st.toggle("트레이딩뷰 원본 차트도 보기", key="mk_tvwidget",
                  help="트레이딩뷰 공식 무료 차트를 아래에 추가로 띄워요. 추세선 그리기와 지표 100개 이상을 쓸 수 있어요. (미국 · 코인만)")
        if st.button("지금 새로고침", key="mk_reload", width="stretch", help="저장해 둔 시세를 지우고 바로 다시 받아요."):
            for cached in (_download_quote, _download_candles, _download_snapshot, _download_upbit_candles,
                           _download_upbit_ticker):
                cached.clear()
            st.rerun()


# ---------------------------------------------------------------------------
# ⑤ 관심종목 (홈 화면의 목록) · 뉴스 · 기업 정보
# ---------------------------------------------------------------------------
def _watch_rows():
    """홈: 관심종목 목록. 줄 하나 = 버튼 (누르면 그 종목 화면으로)"""
    items = st.session_state["mk_watch"]
    if not items:
        empty_state("관심종목이 비어 있어요", "'종목' 화면에서 ☆ 관심종목에 담기를 누르면 여기에 모여요.")
        return
    result = get_snapshot(items)
    snap = result.data if result.ok else pd.DataFrame()
    with st.container(key="watchrows"):
        for t in items:
            name = display_name(t)
            if t in snap.index and pd.notna(snap.loc[t, "price"]):
                price = format_price(snap.loc[t, "price"], "USD" if market_of(t) == "US" else "KRW")
                pct = snap.loc[t, "change_pct"]
                tone = "green" if pct > 0 else ("red" if pct < 0 else "gray")   # 상승 초록 · 하락 빨강
                right = f"{price}　:{tone}[{pct:+.2%}]"
            else:
                right = ":gray[시세 없음]"
            st.button(f"**{name}**　　{right}", key=f"mk_row_{t}", on_click=_show_ticker, args=(t,), width="stretch")
    if not result.ok:
        st.caption("시세를 잠시 불러오지 못했어요.")


def _watch_editor():
    items = st.session_state["mk_watch"]
    with st.expander("관심종목 편집"):
        keep = st.multiselect("남길 종목", items, default=items, format_func=display_name, key="mk_watch_edit",
                              help="X 를 눌러 빼고 싶은 종목을 지워요. 새 종목은 '종목' 화면에서 ☆ 로 담아요.")
        c1, c2 = st.columns(2)
        if c1.button("저장", key="mk_watch_save", width="stretch", type="primary"):
            _save_watchlist(list(keep))
            st.rerun()
        if c2.button("기본 목록으로", key="mk_watch_reset", width="stretch"):
            _save_watchlist(list(DEFAULT_WATCHLIST))
            st.session_state.pop("mk_watch_edit", None)
            st.rerun()
        st.caption("목록은 주소(?watch=...)에 저장돼요. 그 주소를 즐겨찾기하면 다음에도 그대로예요.")


def _star_button(symbol: dict):
    items = st.session_state["mk_watch"]
    in_list = symbol["ticker"].upper() in items
    if st.button("★ 관심종목" if in_list else "☆ 관심종목에 담기", key="mk_watch_toggle",
                 help="담으면 홈 화면 목록에 나와요."):
        _save_watchlist(remove_from_watchlist(items, symbol["ticker"]) if in_list
                        else add_to_watchlist(items, symbol["ticker"]))
        st.rerun()


def _news_section(ticker: str):
    result = get_news(ticker)
    if not result.ok:
        error_state("뉴스를 불러오지 못했어요", result.error)
        return
    if not result.data:
        empty_state("최근 뉴스가 없어요", "야후 파이낸스는 한국 종목 뉴스가 적은 편이에요.")
        return
    html = "".join(
        f"<div class='mk-news'><a href='{n['link']}' target='_blank'>{n['title']}</a>"
        f"<div class='s'>{n['publisher']} · {n['time']}</div></div>"
        for n in result.data
    )
    st.markdown(html, unsafe_allow_html=True)
    st.caption("야후 파이낸스 뉴스 (대부분 영어 기사예요)")


def _profile_section(profile: dict | None, currency: str):
    if not profile:
        empty_state("기업 정보가 없어요", st.session_state.get("mk_profile_error") or "잠시 후 다시 열어 보세요.")
        return
    recommendation = {"strong_buy": "적극 매수", "buy": "매수", "hold": "보유", "underperform": "비중 축소",
                      "sell": "매도"}.get(profile.get("recommendation") or "", "-")
    rows = [
        ("회사 이름", profile.get("name")), ("업종", profile.get("sector")), ("세부 업종", profile.get("industry")),
        ("EPS (주당순이익)", "-" if profile.get("eps") is None else format_price(profile["eps"], currency)),
        ("예상 PER", "-" if profile.get("forward_per") is None else f"{profile['forward_per']:,.2f}배"),
        ("베타 (시장 대비 변동성)", "-" if profile.get("beta") is None else f"{profile['beta']:.2f}"),
        ("직원 수", "-" if profile.get("employees") is None else f"{profile['employees']:,.0f}명"),
        ("애널리스트 평균 목표가", "-" if profile.get("target_price") is None else format_price(profile["target_price"], currency)),
        ("애널리스트 의견", recommendation),
    ]
    st.table(pd.DataFrame(rows, columns=["항목", "내용"]).fillna("-").set_index("항목"))
    if profile.get("website"):
        st.markdown(f"[회사 홈페이지]({profile['website']})")
    if profile.get("summary"):
        with st.expander("사업 소개 (영어 원문)"):
            st.write(profile["summary"])


# ---------------------------------------------------------------------------
# 화면 1: 홈 (시장 지수 + 관심종목)
# ---------------------------------------------------------------------------
def render_home():
    st.markdown(CSS, unsafe_allow_html=True)
    _init_state()
    page_header("홈", "오늘 시장 흐름과 관심종목, 많이 움직인 종목을 한눈에 봐요.")
    section_title("시장 지수", right="전일 대비 · 최근 한 달 추이")
    _overview_strip()
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        section_title("관심종목", right="누르면 종목 화면으로")
        _watch_rows()
        _watch_editor()
    with right:
        section_title("오늘의 움직임")
        _movers()
    section_title("시장 뉴스", right="Yahoo Finance")
    _market_news()
    section_title("바로 가기")
    _shortcuts()
    st.caption("시세는 무료 데이터예요. 주식은 몇 분 늦고(한국 약 20분 · 미국 최대 15분), 코인은 실시간이에요.")


# ---------------------------------------------------------------------------
# 화면 2: 종목 (검색 → 현재가 · 차트 · 뉴스 · 기업 정보)
# ---------------------------------------------------------------------------
def render_stock():
    st.markdown(CSS, unsafe_allow_html=True)
    _init_state()
    symbol = _search_box()
    if symbol is None:
        return
    ticker = symbol["ticker"]
    market = market_of(ticker)

    run_every = _refresh_interval(market)
    if market == "CRYPTO":                               # 코인은 회사가 아니라서 기업 정보가 없음
        profile = None
        st.session_state["mk_profile_error"] = "코인은 회사가 아니라서 PER · PBR 같은 기업 정보가 없어요."
    else:
        profile_result = get_profile(ticker)
        profile = profile_result.data if profile_result.ok else None
        st.session_state["mk_profile_error"] = None if profile_result.ok else profile_result.error

    # 자동 새로고침: 이 부분만 run_every 초마다 다시 실행 (None 이면 한 번만)
    st.fragment(run_every=run_every)(_live_section)(symbol, profile)
    _star_button(symbol)
    _chart_settings(market)
    if st.session_state.get("mk_tvwidget"):
        _tradingview_widget(symbol)

    sub = st.segmented_control("더 보기", ["뉴스", "기업 정보"], key="mk_sub", label_visibility="collapsed")
    if sub == "기업 정보":
        _profile_section(profile, "KRW" if market == "KR" else "USD")
    else:
        _news_section(yahoo_symbol(ticker))

    with st.expander("기능 설명"):
        for title, text in FEATURE_HELP:
            st.markdown(f"**{title}** — {text}")
    st.caption("호가창 · 주식 실시간 체결 · 주문은 증권사 계좌와 API 가 있어야 해서 넣지 않았어요. "
               "투자 판단은 증권사 앱의 실시간 시세로 확인하세요.")


def render_market_tab():
    """예전 이름 호환용: 홈 + 종목을 이어서"""
    render_home()
    render_stock()
