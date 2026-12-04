"""
ui/market_view.py : '📈 시세' 탭 화면 (증권 앱의 현재가 · 차트 화면)
==========================================================================
화면 구성 (위에서 아래로)
    ① 시장 지수 띠   : 코스피 · 코스닥 · 나스닥 · S&P500 · 원/달러
    ② 종목 고르기    : 미국은 티커, 한국은 종목명 검색
    ③ 현재가        : 현재가 · 전일대비 · 장 상태 + 시가/고가/저가/거래량/52주/시가총액/PER/PBR/배당
    ④ 차트          : 기간(1일~전체) · 캔들/라인 · 이동평균선 · 볼린저 · RSI · MACD · 거래량
    ⑤ 아래 탭       : ⭐ 관심종목 / 📰 뉴스 / 🏢 기업 정보

자동 새로고침
    장이 열려 있을 때만 ③·④ 부분이 정해진 초마다 저절로 다시 그려져요. (st.fragment 기능)
    화면 전체가 아니라 그 부분만 바뀌어서 깜빡임이 적어요.

이 탭은 왼쪽 사이드바(백테스트 설정)와 따로 움직여요. 여기서 고른 종목은 백테스트에 영향을 주지 않아요.
"""

from __future__ import annotations

import traceback
import pandas as pd
import streamlit as st

from data.loader import search_korea_stock
from data.realtime import (
    CHART_PERIODS, CRYPTO_NAMES, CRYPTO_PERIODS, _download_candles, _download_quote, _download_snapshot,
    _download_upbit_candles, _download_upbit_ticker, display_name, get_candles, get_crypto_candles,
    get_crypto_quote, get_market_overview, get_news, get_profile, get_quote, get_snapshot, market_of, market_status,
    yahoo_symbol,
)
from services.error_log import log_error
import streamlit.components.v1 as components

from services.market import (
    DEFAULT_WATCHLIST, add_to_watchlist, change_color, format_big, format_change, format_price,
    format_volume, parse_watchlist, remove_from_watchlist, trim_to_window, watchlist_to_text,
)
from ui.tvchart import tv_chart

DELAY_NOTE = {"KR": "약 20분 지연 시세", "US": "최대 15분 지연 시세", "CRYPTO": "업비트 실시간 시세"}
REFRESH_CHOICES = {"5초": 5, "10초": 10, "30초": 30, "1분": 60}
OPEN_STATES = {"장중", "24시간 거래"}

# 기능 설명 (화면 아래 '📖 시세 탭 기능 설명' 에 나와요)
FEATURE_HELP = [
    ("시장 지수 띠", "맨 위 카드들. 코스피 · 코스닥 · 나스닥 · S&P500 · 환율 · 비트코인이 오늘 얼마나 올랐는지 한눈에 봐요."),
    ("시장 고르기", "미국은 티커(AAPL), 한국은 종목명(삼성전자), 코인은 목록에서 골라요."),
    ("현재가 카드", "지금 가격과 전일 대비 등락이에요. 빨강은 상승, 파랑은 하락. 시가 · 고가 · 저가도 전일 종가보다 높으면 빨강이에요."),
    ("실시간 · 지연", "코인은 업비트 체결이 들어올 때마다 차트가 바로 움직여요(실시간). 주식은 무료 데이터라 한국 약 20분, 미국 최대 15분 늦어요."),
    ("기간 버튼", "1일(분봉)부터 전체(월봉)까지. 차트를 왼쪽으로 끌면 더 예전 봉도 볼 수 있어요."),
    ("차트 도구막대", "차트 위 버튼으로 캔들/라인/영역, 이동평균선(5·20·60·120), 볼린저 · 거래량 · RSI · MACD 를 켜고 꺼요. '? 설명' 을 누르면 지표 뜻이 나와요."),
    ("자동 새로고침", "장이 열려 있을 때 정한 간격(5초~1분)마다 현재가와 차트를 다시 받아요. 확대해 둔 화면은 그대로 유지돼요."),
    ("트레이딩뷰 원본 차트", "트레이딩뷰 공식 무료 차트예요. 추세선 그리기 · 지표 100개 이상을 쓸 수 있어요. (한국 종목은 트레이딩뷰가 무료 차트에 제공하지 않아 미국 · 코인만 가능)"),
    ("관심종목", "⭐ 버튼으로 담아 두고, 표에서 줄을 누르면 그 종목으로 이동해요. 한 달 추이 작은 그래프도 보여요."),
    ("뉴스 · 기업 정보", "야후 파이낸스의 최신 기사와 PER · PBR · 업종 같은 회사 정보예요."),
]

CSS = """
<style>
  /* 시장 지수 띠: 흰 카드가 가로로 (폰에서는 옆으로 밀어서 봄) */
  .mk-strip { display:flex; gap:.5rem; margin:.1rem 0 .9rem; overflow-x:auto; scrollbar-width:none; padding-bottom:2px; }
  .mk-strip::-webkit-scrollbar { display:none; }
  .mk-idx { flex:1 0 118px; background:#fff; border-radius:14px; padding:.6rem .8rem; }
  .mk-idx .n { font-size:.75rem; color:#6B7684; font-weight:600; }
  .mk-idx .v { font-size:1.02rem; font-weight:700; color:#191F28; margin-top:.1rem; }
  .mk-idx .c { font-size:.78rem; font-weight:700; }

  /* 현재가 카드 */
  .mk-card { background:#fff; border-radius:18px; padding:1.1rem 1.2rem 1rem; margin:.4rem 0 .6rem; }
  .mk-head .name { font-size:1.05rem; font-weight:700; color:#191F28; }
  .mk-head .chip { font-size:.72rem; color:#6B7684; background:#F2F4F6; padding:.12rem .5rem; border-radius:999px;
                   margin-left:.4rem; vertical-align:middle; font-weight:600; }
  .mk-head .price { font-size:2.2rem; font-weight:800; line-height:1.15; margin-top:.25rem; letter-spacing:-0.02em; }
  .mk-head .chg { font-size:1rem; font-weight:700; margin-top:.1rem; }
  .mk-head .meta { font-size:.76rem; color:#8B95A1; margin-top:.45rem; }
  .mk-head .dot { display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:.3rem; vertical-align:middle; }
  .mk-grid { display:grid; grid-template-columns:repeat(auto-fit, minmax(100px, 1fr)); gap:.75rem 1rem;
             margin-top:1rem; padding-top:1rem; border-top:1px solid #F2F4F6; }
  .mk-grid .k { font-size:.74rem; color:#8B95A1; font-weight:500; }
  .mk-grid .v { font-size:.95rem; font-weight:700; color:#333D4B; margin-top:.1rem; }

  /* 뉴스 */
  .mk-news { background:#fff; border-radius:14px; padding:.8rem 1rem; margin-bottom:.5rem; }
  .mk-news a { font-weight:600; color:#191F28; text-decoration:none; line-height:1.45; }
  .mk-news .s { font-size:.74rem; color:#8B95A1; margin-top:.25rem; }
</style>
"""


# ---------------------------------------------------------------------------
# 0) 처음 한 번 기본값 넣기
# ---------------------------------------------------------------------------
def _init_state():
    defaults = {
        "mk_market": "US", "mk_us": "AAPL", "mk_kr": "삼성전자",
        "mk_coin": "KRW-BTC", "mk_period": "1일", "mk_auto": True, "mk_refresh": "10초", "mk_tvwidget": False,
    }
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
    """관심종목 · 버튼에서 종목을 고르면 위쪽 종목 입력칸을 그 종목으로 바꿈 (콜백이라 위젯보다 먼저 실행됨)"""
    if market_of(ticker) == "CRYPTO":
        st.session_state["mk_market"] = "CRYPTO"
        st.session_state["mk_coin"] = ticker
    elif market_of(ticker) == "KR":
        st.session_state["mk_market"] = "KR"
        st.session_state["mk_kr"] = ticker.split(".")[0]      # 6자리 코드로 넣으면 정확히 그 종목이 찾아짐
        st.session_state.pop("mk_kr_pick", None)
    else:
        st.session_state["mk_market"] = "US"
        st.session_state["mk_us"] = ticker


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
        arrow = "▲" if row["change"] > 0 else ("▼" if row["change"] < 0 else "")
        cards.append(f"<div class='mk-idx'><div class='n'>{name}</div><div class='v'>{value}</div>"
                     f"<div class='c' style='color:{color}'>{arrow} {row['change_pct']:+.2%}</div></div>")
    st.markdown(f"<div class='mk-strip'>{''.join(cards)}</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# ② 종목 고르기
# ---------------------------------------------------------------------------
def _symbol_picker() -> dict | None:
    c1, c2, c3 = st.columns([1.1, 2, 2])
    market = c1.radio("시장", ["US", "KR", "CRYPTO"], key="mk_market", horizontal=True,
                      format_func=lambda m: {"US": "미국", "KR": "한국", "CRYPTO": "코인"}[m],
                      help="코인은 업비트 원화 마켓 시세라서 진짜 실시간으로 움직여요.")
    if market == "CRYPTO":
        code = c2.selectbox("코인", list(CRYPTO_NAMES), key="mk_coin", accept_new_options=True,
                            format_func=lambda c: f"{CRYPTO_NAMES.get(c, c)} ({c})",
                            help="목록에 없으면 업비트 코드를 직접 입력하세요. 예: KRW-SUI")
        code = (code or "KRW-BTC").strip().upper()
        if not code.startswith("KRW-"):
            code = "KRW-" + code
        return {"ticker": code, "name": CRYPTO_NAMES.get(code, code)}
    if market == "US":
        ticker = c2.text_input("티커", key="mk_us", placeholder="예: AAPL, TSLA, NVDA").strip().upper()
        if not ticker:
            st.info("티커를 입력해 주세요.")
            return None
        return {"ticker": ticker, "name": ticker}

    query = c2.text_input("종목명 · 코드", key="mk_kr", placeholder="예: 삼성전자, 카카오, 005930")
    if not query.strip():
        st.info("종목명을 입력해 주세요.")
        return None
    found = search_korea_stock(query, limit=10)
    if not found.ok:
        st.warning(found.error)
        return None
    labels = [f"{r['name']} ({r['code']})" for r in found.data]
    picked = c3.selectbox("검색 결과", labels, key="mk_kr_pick") if len(labels) > 1 else labels[0]
    chosen = found.data[labels.index(picked)]
    return {"ticker": chosen["ticker"], "name": chosen["name"]}


# ---------------------------------------------------------------------------
# ③ 현재가 머리 부분 + 세부 시세
# ---------------------------------------------------------------------------
def _quote_header(symbol: dict, quote, status: dict) -> str:
    """현재가 부분 HTML (아래 세부 시세와 한 카드로 묶어서 그려요)"""
    color = change_color(quote.change)
    state = status["state"]
    state_color = "#00A86B" if state in OPEN_STATES else "#8B95A1"
    market = market_of(symbol["ticker"])
    chip = "" if symbol["name"] == symbol["ticker"] else f"<span class='chip'>{symbol['ticker']}</span>"
    return (
        f"""<div class='mk-head'>
              <div class='name'>{symbol['name']}{chip}</div>
              <div class='price' style='color:{color}'>{format_price(quote.price, quote.currency)}</div>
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
            st.error(quote_result.error)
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
        st.error("시세 화면을 그리는 중 문제가 생겼어요. 잠시 후 다시 시도해 주세요. (logs/app_errors.txt 에 기록됨)")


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
        st.warning(result.error)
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
        st.info("트레이딩뷰 무료 차트는 한국거래소 종목을 지원하지 않아요. 미국 주식이나 코인에서 써 보세요.")
        return
    tv_symbol = f"UPBIT:{symbol['ticker'].split('-')[1]}KRW" if market == "CRYPTO" else symbol["ticker"]
    config_json = (
        '{"autosize": true, "symbol": "%s", "interval": "D", "timezone": "Asia/Seoul", "theme": "light", '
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
    with st.expander("⚙️ 자동 새로고침 · 트레이딩뷰 원본 차트"):
        c1, c2 = st.columns([1.4, 1])
        auto = c1.toggle("자동 새로고침", key="mk_auto",
                         help="장이 열려 있을 때만 정한 간격마다 현재가와 차트를 다시 받아요. 코인 차트는 이것과 상관없이 늘 실시간이에요.")
        c2.selectbox("간격", list(REFRESH_CHOICES), key="mk_refresh", label_visibility="collapsed", disabled=not auto)
        if auto and market_status(market)["state"] not in OPEN_STATES:
            st.caption("⏸️ 지금은 장이 열려 있지 않아서 자동 새로고침을 쉬고 있어요.")
        st.toggle("트레이딩뷰 원본 차트도 보기", key="mk_tvwidget",
                  help="트레이딩뷰 공식 무료 차트를 아래에 추가로 띄워요. 추세선 그리기와 지표 100개 이상을 쓸 수 있어요. (미국 · 코인만)")
        if st.button("🔄 지금 새로고침", key="mk_reload", width="stretch", help="저장해 둔 시세를 지우고 바로 다시 받아요."):
            for cached in (_download_quote, _download_candles, _download_snapshot, _download_upbit_candles,
                           _download_upbit_ticker):
                cached.clear()
            st.rerun()


# ---------------------------------------------------------------------------
# ⑤ 관심종목 · 뉴스 · 기업 정보
# ---------------------------------------------------------------------------
def _on_watch_select():
    """관심종목 표에서 줄을 누르면 그 종목으로 이동"""
    state = st.session_state.get("mk_watch_table")
    rows = state["selection"]["rows"] if state else []
    tickers = st.session_state.get("mk_watch_order", [])
    if rows and rows[0] < len(tickers):
        _show_ticker(tickers[rows[0]])


def _watchlist_section(symbol: dict):
    items = st.session_state["mk_watch"]
    c1, c2 = st.columns(2)
    in_list = symbol["ticker"].upper() in items
    if c1.button("☆ 관심종목 해제" if in_list else "⭐ 관심종목 추가", key="mk_watch_toggle", width="stretch"):
        _save_watchlist(remove_from_watchlist(items, symbol["ticker"]) if in_list
                        else add_to_watchlist(items, symbol["ticker"]))
        st.rerun()
    if c2.button("기본 목록으로", key="mk_watch_reset", width="stretch"):
        _save_watchlist(list(DEFAULT_WATCHLIST))
        st.rerun()

    if not items:
        st.info("관심종목이 비어 있어요. 위의 ⭐ 버튼으로 추가해 보세요.")
        return
    result = get_snapshot(items)
    if not result.ok:
        st.warning(result.error)
        return
    snap = result.data
    table = pd.DataFrame({
        "종목": [display_name(t) for t in items],
        "현재가": [format_price(snap.loc[t, "price"], "USD" if market_of(t) == "US" else "KRW")
                  if t in snap.index else "-" for t in items],
        "등락률": [snap.loc[t, "change_pct"] if t in snap.index else None for t in items],
        "한 달 추이": [snap.loc[t, "trend"] if t in snap.index else [] for t in items],
    })
    st.session_state["mk_watch_order"] = list(items)

    def color(value):
        if value is None or pd.isna(value):
            return ""
        return f"color: {change_color(value)}; font-weight: 600"

    styled = table.style.map(color, subset=["등락률"]).format({"등락률": lambda v: "-" if v is None or pd.isna(v) else f"{v:+.2%}"})
    st.dataframe(
        styled, hide_index=True, width="stretch", key="mk_watch_table",
        on_select=_on_watch_select, selection_mode="single-row",
        column_config={"한 달 추이": st.column_config.LineChartColumn("한 달 추이", width="small")},
    )
    st.caption("줄을 누르면 그 종목 차트로 이동해요. 목록은 이 주소(?watch=...)에 저장되니, 즐겨찾기하면 다음에도 그대로예요.")


def _news_section(ticker: str):
    result = get_news(ticker)
    if not result.ok:
        st.warning(result.error)
        return
    if not result.data:
        st.info("이 종목의 최근 뉴스를 찾지 못했어요. (야후는 한국 종목 뉴스가 적은 편이에요)")
        return
    html = "".join(
        f"<div class='mk-news' style='margin-bottom:.6rem'><a href='{n['link']}' target='_blank'>{n['title']}</a>"
        f"<div class='s'>{n['publisher']} · {n['time']}</div></div>"
        for n in result.data
    )
    st.markdown(html, unsafe_allow_html=True)
    st.caption("야후 파이낸스 뉴스 (대부분 영어 기사예요)")


def _profile_section(profile: dict | None, currency: str):
    if not profile:
        st.info(st.session_state.get("mk_profile_error") or "기업 정보를 불러오지 못했어요.")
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
        st.markdown(f"🔗 [회사 홈페이지]({profile['website']})")
    if profile.get("summary"):
        with st.expander("사업 소개 (영어 원문)"):
            st.write(profile["summary"])


# ---------------------------------------------------------------------------
# 탭 전체
# ---------------------------------------------------------------------------
def render_market_tab():
    st.markdown(CSS, unsafe_allow_html=True)
    _init_state()
    _overview_strip()

    symbol = _symbol_picker()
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
    _chart_settings(market)
    if st.session_state.get("mk_tvwidget"):
        _tradingview_widget(symbol)

    watch_tab, news_tab, info_tab = st.tabs(["⭐ 관심종목", "📰 뉴스", "🏢 기업 정보"])
    with watch_tab:
        _watchlist_section(symbol)
    with news_tab:
        _news_section(yahoo_symbol(ticker))
    with info_tab:
        _profile_section(profile, "KRW" if market == "KR" else "USD")

    with st.expander("📖 시세 탭 기능 설명"):
        for title, text in FEATURE_HELP:
            st.markdown(f"**{title}** — {text}")
    st.caption("ℹ️ 호가창 · 주식 실시간 체결 · 주문 기능은 증권사 계좌와 증권사 API 가 있어야 해서 넣지 않았어요. "
               "시세는 야후 파이낸스의 무료 지연 시세예요. 투자 판단은 증권사 앱의 실시간 시세로 확인하세요.")
