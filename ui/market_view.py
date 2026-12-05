"""
ui/market_view.py : 홈 · 관심 · 발견(종목 상세) 화면
==========================================================================
  홈   : 맨 위 '오늘 시장 결론 한 줄' → 시장 지수 → 관심 종목(일부) · 오늘의 움직임 → 뉴스 · 바로 가기
  관심 : 관심 종목 전체 목록 + 추가하기 · 편집하기
  발견 : 검색 → 종목명·코드 → 현재가(주인공 숫자) → 등락 배지 → 기준 시각 → 차트 + 기간 칩 → 시세 · 정보 · 뉴스 · 분석

자동 새로고침
    장이 열려 있을 때만 현재가 · 차트 부분이 정해진 초마다 저절로 다시 그려져요. (st.fragment 기능)
이 화면들은 '분석'의 시험 조건과 따로 움직여요. (발견 → 분석 탭의 '이 종목으로 백테스트하기'를 누를 때만 넘겨줘요)
"""

from __future__ import annotations

import traceback

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from data.realtime import (
    CHART_INTERVALS, CRYPTO_INTERVALS, _download_candles, _download_quote, _download_snapshot,
    _download_upbit_candles, _download_upbit_ticker, display_name, get_candles, get_crypto_candles,
    get_crypto_quote, get_market_overview, get_news, get_profile, get_quote, get_snapshot, market_of, market_status,
    search_symbols, yahoo_symbol,
)
from services.error_log import log_error
from services.market import (
    DEFAULT_WATCHLIST, add_to_watchlist, format_big, format_price, format_volume, parse_watchlist,
    remove_from_watchlist, watchlist_to_text,
)
from ui import icons
from ui import theme as T
from ui.components import (
    avatar, card, change_badge, empty_state, error_state, esc, hero_html, info_list, list_rows, page_header,
    section_title, sparkline,
)
from ui.options_view import render_options
from ui.tvchart import tv_chart

DELAY_NOTE = {"KR": "약 20분 지연", "US": "최대 15분 지연", "CRYPTO": "실시간"}
REFRESH_CHOICES = {"5초": 5, "10초": 10, "30초": 30, "1분": 60}
OPEN_STATES = {"장중", "24시간 거래"}
QUICK = ["삼성전자", "SK하이닉스", "AAPL", "NVDA", "TSLA", "비트코인"]     # 검색창 아래 '많이 찾는 종목'
STOCK_TABS = ["시세", "정보", "뉴스", "옵션", "분석"]

# 기능 설명 (발견 화면 맨 아래 '기능 설명 보기')
FEATURE_HELP = [
    ("검색", "삼성전자 · 005930 · AAPL · 비트코인을 한 칸에 입력해요."),
    ("색", "한국식은 상승 빨강 · 하락 파랑이에요. 오른쪽 위 '설정'에서 미국식으로 바꿀 수 있어요."),
    ("실시간 · 지연", "코인은 업비트 체결마다 바로 움직여요. 주식은 무료 데이터라 한국 약 20분, 미국 최대 15분 늦어요."),
    ("봉 종류", "1분 · 5분 · 15분 · 30분 · 1시간 · 일봉 · 주봉 · 월봉 중에 골라요. 왼쪽으로 끌면 더 예전 봉도 보여요."),
    ("확대", "차트 위 '확대 +' · '축소 −' 버튼, 두 손가락 벌리기, 마우스 휠로 확대해요. '최근으로'를 누르면 처음 화면으로 돌아가요."),
    ("시간", "분봉 · 시봉 시간은 모두 한국 시간이에요. 미국 주식도 한국 시간으로 바꿔서 보여줘요."),
    ("차트 버튼", "모양(캔들 · 라인 · 영역), 이동평균선, 보조지표(볼린저 · 거래량 · RSI · MACD)를 버튼으로 켜고 꺼요. '설명 보기'에 지표 뜻이 있어요."),
    ("차트 설정", "자동 새로고침 간격과 트레이딩뷰 원본 차트(추세선 그리기)를 켜고 꺼요."),
    ("옵션", "미국 주식 · ETF 의 옵션 체인, 시장이 예상하는 변동폭, 전략 8가지의 손익 그래프와 이익 확률을 봐요."),
    ("관심 추가하기", "담은 종목은 '관심' 화면과 홈에 모여요."),
]

CSS = """
<style>
  /* 시장 지수: 한 카드 안에서 칸은 여백으로만 구분, 핸드폰에서는 옆으로 밀어서 봄 */
  .mk-idx-wrap { background:var(--surface); border-radius:var(--r-card); padding:16px 8px; display:flex; overflow-x:auto; scrollbar-width:none; }
  .mk-idx-wrap::-webkit-scrollbar { display:none; }
  .mk-idx { flex:1 0 136px; padding:0 16px; min-width:0; }
  .mk-idx .n { font-size:var(--fs-sub); color:var(--text-2); }
  .mk-idx .v { font-size:var(--fs-body); font-weight:700; color:var(--text); margin-top:4px; }
  .mk-idx .c { font-size:var(--fs-sub); font-weight:600; }
  .mk-idx .ds-spark { margin-top:8px; }

  /* 종목 상세 머리 */
  .ds-code { font-size:var(--fs-caption); color:var(--text-2); margin-left:8px; font-weight:500; }
  .mk-name { font-size:var(--fs-body); font-weight:700; color:var(--text) !important; }
  .st-key-stocktop { flex-direction:row !important; align-items:center; justify-content:space-between; gap:8px; }
  .st-key-stocktop > div { width:auto !important; flex:0 0 auto; }
  .st-key-stocktop .mk-crumb { font-size:var(--fs-sub); color:var(--text-2); display:flex; align-items:center; gap:8px; }
  .st-key-stockact { flex-direction:row !important; gap:8px; }
  .st-key-stockact > div { width:auto !important; }
  .st-key-stockact .stButton > button, .st-key-stockact [data-testid="stPopoverButton"] {
      min-height:40px; border-radius:var(--r-pill) !important; padding:0 16px !important; }
  .st-key-oc_strat [data-testid="stButtonGroup"] div:has(> button) { flex-wrap:wrap !important; }
  /* 봉 종류 8개: 핸드폰에서는 4칸 × 2줄로 전부 보이게 (옆으로 밀지 않아도) */
  @media (max-width: 640px) {
    .st-key-mk_iv [data-testid="stButtonGroup"] div:has(> button) { display:grid !important; grid-template-columns:repeat(4, 1fr);
        width:100%; overflow:visible; }
    .st-key-mk_iv [data-testid="stButtonGroup"] button { padding:0 4px !important; }
  }
  .st-key-stockact .stButton > button p, .st-key-stockact [data-testid="stPopoverButton"] p { font-size:var(--fs-sub) !important; }

  /* 뉴스: 줄 목록 (제목은 두 줄까지만) */
  .mk-news { display:block; padding:16px 0; text-decoration:none !important; }
  .mk-news:not(.first) { border-top:1px solid var(--line); }
  .mk-news .t { font-size:var(--fs-body); font-weight:500; color:var(--text); line-height:1.5;
                display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
  .mk-news:hover .t { color:var(--accent); }
  .mk-news .s { font-size:var(--fs-caption); color:var(--text-2); margin-top:4px; }
  .mk-news-card { background:var(--surface); border-radius:var(--r-card); padding:0 24px; }
  @media (max-width: 640px) { .mk-news-card { padding:0 16px; } }

  /* 관심 추가 줄: 입력칸 + 버튼 한 줄 */
  .st-key-addrow { flex-direction:row !important; gap:8px; align-items:flex-end; }
  .st-key-addrow > div:first-child { flex:1 1 auto; width:auto !important; }
  .st-key-addrow > div:last-child { flex:0 0 auto; width:auto !important; }
  .ds-lead-ic { width:40px; height:40px; border-radius:50%; background:var(--surface-2); color:var(--text);
                display:inline-flex; align-items:center; justify-content:center; flex:0 0 auto; }
</style>
"""


# ---------------------------------------------------------------------------
# 0) 공통
# ---------------------------------------------------------------------------
def _init_state():
    defaults = {"mk_q": "삼성전자", "mk_iv": "1분", "mk_auto": True, "mk_refresh": "10초", "mk_tvwidget": False,
                "mk_sub": "시세", "home_mv": "오른 종목"}
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    if st.session_state.get("mk_sub") not in STOCK_TABS:            # 예전 값(뉴스 · 기업 정보) → 새 탭 이름
        st.session_state["mk_sub"] = "정보" if st.session_state.get("mk_sub") == "기업 정보" else "시세"
    if "mk_watch" not in st.session_state:
        saved = parse_watchlist(st.query_params.get("watch"))        # 주소창 ?watch=... 에 저장된 목록
        st.session_state["mk_watch"] = saved or list(DEFAULT_WATCHLIST)


def _save_watchlist(items: list[str]):
    st.session_state["mk_watch"] = items
    st.query_params["watch"] = watchlist_to_text(items)


def _show_ticker(ticker: str):
    """목록 행을 누르면 그 종목 화면으로 (콜백이라 위젯보다 먼저 실행됨)"""
    query = ticker.split(".")[0] if market_of(ticker) == "KR" else ticker    # 한국은 6자리 코드로 넣으면 정확히 찾아짐
    st.session_state["mk_q"] = query
    st.session_state.pop("mk_pick", None)
    st.session_state["nav"] = "발견"


def _go(page: str, sub: str | None = None):
    st.session_state["nav"] = page
    if sub:
        st.session_state["research_page"] = sub


def _on_quick():
    picked = st.session_state.get("mk_quick")
    if picked:
        st.session_state["mk_q"] = picked
        st.session_state.pop("mk_pick", None)
    st.session_state["mk_quick"] = None


def _currency(ticker: str) -> str:
    return "USD" if market_of(ticker) == "US" else "KRW"


def _ticker_rows(tickers: list, snap: pd.DataFrame) -> list[dict]:
    """종목 코드들 → 목록 행 (이름 · 시장 / 가격 · 등락 배지)"""
    market_label = {"KR": "국내", "US": "해외", "CRYPTO": "코인"}
    rows = []
    for t in tickers:
        row = {"name": display_name(t), "sub": market_label.get(market_of(t), ""), "args": (t,)}
        if t in snap.index and pd.notna(snap.loc[t, "price"]):
            row["value"] = format_price(snap.loc[t, "price"], _currency(t))
            row["change"] = snap.loc[t, "change_pct"]
        else:
            row["right_sub"] = "시세 없음"
        rows.append(row)
    return rows


def _news_html(items: list[dict]) -> str:
    return "".join(
        f"<a class='mk-news{' first' if i == 0 else ''}' href='{esc(n['link'])}' target='_blank' rel='noopener'>"
        f"<div class='t'>{esc(n['title'])}</div><div class='s'>{esc(n['publisher'])} · {esc(n['time'])}</div></a>"
        for i, n in enumerate(items)
    )


# ---------------------------------------------------------------------------
# 화면 1: 홈
# ---------------------------------------------------------------------------
def _direction(pcts: list) -> str:
    vals = [p for p in pcts if p is not None and p == p]
    if not vals:
        return "확인 중이에요"
    avg = sum(vals) / len(vals)
    return "올랐어요" if avg > 0.001 else ("내렸어요" if avg < -0.001 else "보합이에요")


def _home_header(overview: pd.DataFrame | None):
    """맨 위 결론 한 줄: '오늘 국내 시장은 올랐어요, 미국은 내렸어요'"""
    if overview is None:
        page_header("오늘 시장", "시세를 잠시 불러오지 못했어요.")
        return
    pct = overview["change_pct"].to_dict()
    kr = _direction([pct.get("코스피"), pct.get("코스닥")])
    us = _direction([pct.get("나스닥"), pct.get("S&P500")])
    stem = {"올랐어요": "올랐고", "내렸어요": "내렸고", "보합이에요": "보합이고"}
    if kr == us:
        title = f"오늘 국내 · 미국 시장 모두 {us}"
    elif kr in stem:
        title = f"오늘 국내 시장은 {stem[kr]}, 미국은 {us}"
    else:
        title = f"오늘 미국 시장은 {us}"
    bits = [f"{n} {change_badge(pct[n], f'{pct[n]:+.2%}', arrow=False)}" for n in ("코스피", "나스닥") if n in pct]
    page_header(title, " · ".join(bits))


def _overview_strip(overview: pd.DataFrame | None):
    if overview is None:
        error_state("시장 지수를 불러오지 못했어요", "잠시 후 다시 열어 보세요.", icon="wifi-off")
        return
    cells = []
    for name, row in overview.iterrows():
        if row["price"] is None or pd.isna(row["price"]):
            continue
        digits = 0 if row["price"] >= 100_000 else 2
        value = f"{row['price']:,.{digits}f}" + ("원" if name in ("원/달러", "비트코인") else "")
        t = T.tone(row["change"])
        cells.append(f"<div class='mk-idx'><div class='n'>{name}</div><div class='v num'>{value}</div>"
                     f"<div class='c num ds-t-{t}'>{row['change_pct']:+.2%}</div>{sparkline(row.get('trend') or [], t)}</div>")
    st.markdown(f"<div class='mk-idx-wrap'>{''.join(cells)}</div>", unsafe_allow_html=True)


# 홈 '오늘의 움직임' 에서 살펴볼 주요 종목 (한국 · 미국 대형주)
POPULAR = ["005930.KS", "000660.KS", "373220.KS", "005380.KS", "035420.KS", "035720.KS", "068270.KS",
           "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD", "AVGO"]


def _watch_preview():
    items = st.session_state["mk_watch"]
    section_title("관심 종목", action=("전체 보기", "home_watch_all", _go, ("관심",)))
    if not items:
        empty_state("관심 종목을 추가하면 여기서 한눈에 볼 수 있어요", "",
                    action=("종목 찾아보기", "home_watch_find", _go, ("발견",)), icon="star")
        return
    result = get_snapshot(items[:4])
    snap = result.data if result.ok else pd.DataFrame()
    list_rows(_ticker_rows(items[:4], snap), "homewatch", on_click=_show_ticker)


def _movers():
    section_title("오늘의 움직임", right="국내 · 미국 대형주 16개")
    result = get_snapshot(POPULAR)
    if not result.ok or result.data.empty:
        error_state("오늘의 움직임을 불러오지 못했어요", "잠시 후 다시 열어 보세요.", icon="wifi-off")
        return
    which = st.segmented_control("움직임", ["오른 종목", "내린 종목"], key="home_mv", label_visibility="collapsed") or "오른 종목"
    snap = result.data.dropna(subset=["change_pct"])
    ranked = snap.sort_values("change_pct", ascending=(which == "내린 종목"))
    picks = [t for t in ranked.index[:4] if (ranked.loc[t, "change_pct"] > 0) == (which == "오른 종목")]
    if not picks:
        empty_state(f"오늘 {which[:2]} 종목이 없어요", "")
        return
    list_rows(_ticker_rows(picks, snap), "movers", on_click=_show_ticker)


def _market_news():
    section_title("시장 뉴스", right="Yahoo Finance · 영어 기사")
    result = get_news("SPY", limit=4)
    if not result.ok or not result.data:
        error_state("시장 뉴스를 불러오지 못했어요", "잠시 후 다시 열어 보세요.", icon="wifi-off")
        return
    st.markdown(f"<div class='mk-news-card'>{_news_html(result.data)}</div>", unsafe_allow_html=True)


def _shortcuts():
    section_title("더 깊이 보기")
    lead = lambda name: f"<span class='ds-lead-ic'>{icons.svg(name, 20)}</span>"   # noqa: E731
    rows = [
        {"name": "내 포트폴리오 위험 보기", "sub": "하루에 얼마까지 잃을 수 있는지", "lead": lead("shield"), "args": ("내 자산",)},
        {"name": "나만의 전략 시험하기", "sub": "전략 카드를 골라 과거로 시험", "lead": lead("flask"), "args": ("분석", "전략 실험실")},
        {"name": "기본 전략 백테스트", "sub": "이동평균 · 모멘텀 · RSI", "lead": lead("chart"), "args": ("분석", "백테스트")},
    ]
    for r in rows:
        r["value"] = icons.svg("chevron-right", 20)
    list_rows(rows, "shortcuts", on_click=_go)


def render_home():
    st.markdown(CSS, unsafe_allow_html=True)
    _init_state()
    result = get_market_overview()
    overview = result.data if result.ok and not result.data.empty else None
    _home_header(overview)
    _overview_strip(overview)
    left, right = st.columns(2, gap="medium")
    with left:
        _watch_preview()
    with right:
        _movers()
    _market_news()
    _shortcuts()
    st.caption("주식은 무료 지연 시세(한국 약 20분 · 미국 최대 15분), 코인은 실시간이에요.")


# ---------------------------------------------------------------------------
# 화면 2: 관심
# ---------------------------------------------------------------------------
def _add_from_search():
    query = (st.session_state.get("wl_q") or "").strip()
    if not query:
        return
    found = search_symbols(query)
    if not found:
        st.session_state["wl_msg"] = f"'{query}'을(를) 찾지 못했어요. 이름 · 코드 · 티커로 다시 찾아보세요."
        return
    ticker = found[0]["ticker"]
    _save_watchlist(add_to_watchlist(st.session_state["mk_watch"], ticker))
    st.session_state["wl_msg"] = f"{found[0]['name']}을(를) 추가했어요."
    st.session_state["wl_q"] = ""


def _reset_watchlist():
    _save_watchlist(list(DEFAULT_WATCHLIST))
    st.session_state.pop("wl_edit", None)


def render_watch():
    st.markdown(CSS, unsafe_allow_html=True)
    _init_state()
    items = st.session_state["mk_watch"]
    result = get_snapshot(items) if items else None
    snap = result.data if (result is not None and result.ok) else pd.DataFrame()
    ups = int((snap["change_pct"] > 0).sum()) if not snap.empty else 0
    desc = f"{len(items)}개 중 {ups}개가 올랐어요" if items and not snap.empty else "누르면 종목 화면으로 가요"
    page_header("관심 종목", desc)

    with st.container(key="addrow"):
        st.text_input("종목 추가", key="wl_q", placeholder="종목 이름, 코드, 티커로 추가하기", label_visibility="collapsed")
        st.button("추가하기", key="wl_add", on_click=_add_from_search, type="primary")
    if st.session_state.get("wl_msg"):
        st.caption(st.session_state.pop("wl_msg"))

    if not items:
        empty_state("관심 종목을 추가하면 여기서 한눈에 볼 수 있어요", "위 칸에 이름을 넣거나 기본 목록으로 시작해 보세요.",
                    action=("기본 목록으로 시작하기", "wl_start", _reset_watchlist, ()), icon="star")
        return
    if result is not None and not result.ok:
        error_state("시세를 잠시 불러오지 못했어요", "목록은 그대로예요. 잠시 후 다시 열어 보세요.", icon="wifi-off")
    list_rows(_ticker_rows(items, snap), "watch", on_click=_show_ticker)

    with st.expander("편집하기"):
        keep = st.multiselect("남길 종목", items, default=items, format_func=display_name, key="wl_edit",
                              help="X 를 눌러 빼고 싶은 종목을 지워요.")
        c1, c2 = st.columns(2)
        if c1.button("저장하기", key="wl_save", width="stretch", type="primary"):
            _save_watchlist(list(keep))
            st.rerun()
        c2.button("기본 목록으로 되돌리기", key="wl_reset", width="stretch", on_click=_reset_watchlist)
    st.caption("목록은 주소에 저장돼요. 그 주소를 즐겨찾기하면 다음에도 그대로예요.")


# ---------------------------------------------------------------------------
# 화면 3: 발견 (검색 → 종목 상세)
# ---------------------------------------------------------------------------
def _search_box() -> dict | None:
    query = st.text_input("종목 검색", key="mk_q", placeholder="종목 이름, 코드, 티커로 찾기",
                          label_visibility="collapsed")
    st.pills("많이 찾는 종목", QUICK, key="mk_quick", on_change=_on_quick, label_visibility="collapsed")
    if not query.strip():
        empty_state("찾고 싶은 종목을 입력해 보세요", "삼성전자 · 005930 · AAPL · 비트코인처럼 찾을 수 있어요.", icon="search")
        return None
    found = search_symbols(query)
    if not found:
        empty_state("검색 결과가 없어요", "한국 종목은 이름이나 6자리 코드, 미국 종목은 티커(AAPL), 코인은 이름으로 찾아보세요.",
                    icon="search")
        return None
    if len(found) > 1:
        labels = [f"{f['name']} · {f['market']} ({f['ticker']})" for f in found]
        picked = st.selectbox("검색 결과", labels, key="mk_pick", label_visibility="collapsed")
        return found[labels.index(picked)] if picked in labels else found[0]
    return found[0]


def _price_parts(value, currency: str) -> tuple[str, str]:
    """71200 → ('71,200', '원') / 232.4 → ('$232.40', '')"""
    text = format_price(value, currency)
    return (text[:-1], "원") if text.endswith("원") else (text, "")


def _stock_hero(symbol: dict, quote, status: dict) -> str:
    market = market_of(symbol["ticker"])
    code = symbol["ticker"].split(".")[0] if market == "KR" else symbol["ticker"]
    code_html = "" if symbol["name"] == code else f"<span class='ds-code'>{esc(code)}</span>"
    value, unit = _price_parts(quote.price, quote.currency)
    amount = (f"{abs(quote.change):,.0f}원" if quote.currency == "KRW" else f"${abs(quote.change):,.2f}")
    sign = "+" if quote.change > 0 else ("-" if quote.change < 0 else "")
    change_text = f"{sign}{amount} ({quote.change_pct:+.2%})"
    now = pd.Timestamp.now(tz="Asia/Seoul").strftime("%H:%M")
    state = status["state"]
    meta = f"{status['tz_name']} {state} · {now} 기준 · {DELAY_NOTE[market]}"
    return hero_html(f"<span class='mk-name'>{esc(symbol['name'])}</span>{code_html}", value, unit,
                     change=quote.change, change_text=change_text, meta=meta)


def _quote_info(quote, profile: dict | None) -> list[tuple[str, str]]:
    cur, prev = quote.currency, quote.prev_close

    def colored(value):                         # 시가 · 고가 · 저가는 전일 종가보다 높으면 상승색
        if value is None:
            return "-"
        return f"<span class='ds-t-{T.tone(value - prev)}'>{format_price(value, cur)}</span>"

    yr = "-" if quote.year_low is None or quote.year_high is None else \
        f"{format_price(quote.year_low, cur)} ~ {format_price(quote.year_high, cur)}"
    items = [
        ("시가", colored(quote.open)), ("전일 종가", format_price(prev, cur)),
        ("고가", colored(quote.high)), ("저가", colored(quote.low)),
        ("거래량" + (" (24시간)" if quote.ticker.upper().startswith("KRW-") else ""), format_volume(quote.volume)),
        ("시가총액", format_big(quote.market_cap, cur)),
    ]
    if profile:
        p = profile
        items += [("PER", "-" if p.get("per") is None else f"{p['per']:,.2f}배"),
                  ("PBR", "-" if p.get("pbr") is None else f"{p['pbr']:,.2f}배"),
                  ("배당수익률", "-" if p.get("dividend_yield") is None else f"{p['dividend_yield']:.2%}")]
    items.append(("52주 범위", yr))
    return items


def _live_section(symbol: dict, profile: dict | None):
    """현재가 + 기간 칩 + 차트 (장중엔 이 부분만 저절로 새로고침)"""
    try:
        ticker = symbol["ticker"]
        market = market_of(ticker)
        status = market_status(market)
        quote_result = get_crypto_quote(ticker) if market == "CRYPTO" else get_quote(ticker)
        if not quote_result.ok:
            error_state("시세를 불러오지 못했어요", quote_result.error, icon="wifi-off")
            return
        quote = quote_result.data
        if profile and profile.get("name") and market == "US":
            symbol = {**symbol, "name": profile["name"]}
        st.markdown(_stock_hero(symbol, quote, status), unsafe_allow_html=True)
        st.segmented_control("봉 종류", list(CHART_INTERVALS), key="mk_iv", label_visibility="collapsed",
                             help="봉 하나가 몇 분 · 하루 · 1주 · 1달인지 골라요")
        _chart(symbol, quote)
        st.session_state["_mk_quote"] = quote
    except Exception:
        log_error(traceback.format_exc())
        error_state("시세 화면을 그리는 중 문제가 생겼어요", "잠시 후 다시 시도해 주세요.")


def _chart(symbol: dict, quote):
    """트레이딩뷰 엔진 차트. 같은 종목 · 봉 종류면 끝부분만 고쳐져서 확대가 유지돼요"""
    iv_key = st.session_state.get("mk_iv") or "1분"
    ticker = symbol["ticker"]
    market = market_of(ticker)
    if market == "CRYPTO":
        _, _, visible, interval_sec = CRYPTO_INTERVALS[iv_key]
        result = get_crypto_candles(ticker, iv_key)
        intraday = interval_sec < 86400
        live = ({"type": "upbit", "code": ticker, "interval": interval_sec, "tzOffset": 9 * 3600}
                if result.ok and result.source == "업비트" else None)
    else:
        interval, _, visible = CHART_INTERVALS[iv_key]
        result = get_candles(ticker, iv_key)
        intraday = interval in ("1m", "5m", "15m", "30m", "60m")
        live = None
    if not result.ok:
        error_state("차트 데이터를 불러오지 못했어요", result.error, icon="wifi-off")
        return
    df = result.data
    delay = "실시간" if live else ("약 20분 지연" if market == "KR" else "최대 15분 지연")
    tv_chart(
        df, data_key=f"{ticker}|{iv_key}|{T.mode()}|{T.colors_style()}", title=f"{symbol['name']} · {iv_key}",
        decimals=0 if quote.currency == "KRW" else 2, intraday=intraday,
        prev_close=quote.prev_close if iv_key in ("1분", "5분") else None, live=live,
        delay_label=delay + (" · 한국 시간" if intraday else ""),
        visible_bars=visible, key="mk_tvchart",
    )
    if not df.empty:
        last = pd.Timestamp(df.index[-1])
        when = last.strftime("%m/%d %H:%M") if intraday else last.strftime("%Y-%m-%d")
        st.caption(f"마지막 봉 {when}" + (" (한국 시간)" if intraday else "") +
                   ("" if live else " · 무료 데이터라 장중에도 몇 분 늦게 따라와요"))


def _tradingview_widget(symbol: dict):
    """트레이딩뷰 공식 무료 차트 위젯 (그리기 도구 · 지표 100개+). 한국 종목은 트레이딩뷰가 위젯에 제공하지 않음"""
    market = market_of(symbol["ticker"])
    if market == "KR":
        empty_state("이 종목은 트레이딩뷰 원본 차트가 없어요", "트레이딩뷰 무료 차트는 국내 종목을 지원하지 않아요. 해외 주식이나 코인에서 써 보세요.")
        return
    tv_symbol = f"UPBIT:{symbol['ticker'].split('-')[1]}KRW" if market == "CRYPTO" else symbol["ticker"]
    config_json = (
        '{"autosize": true, "symbol": "%s", "interval": "D", "timezone": "Asia/Seoul", "theme": "%s", "backgroundColor": "%s", '
        '"gridColor": "%s", "style": "1", "locale": "kr", "allow_symbol_change": true, "hide_side_toolbar": false, '
        '"withdateranges": true, "support_host": "https://www.tradingview.com"}' % (tv_symbol, T.mode(), T.SURFACE, T.LINE)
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
    st.caption("왼쪽 연필로 추세선을 긋고, 위쪽 'fx 지표'로 지표를 더해요. 주식은 트레이딩뷰도 지연 시세예요.")


def _refresh_interval(market: str) -> int | None:
    """자동 새로고침 간격(초). 꺼져 있거나 장이 닫혀 있으면 None"""
    if not st.session_state.get("mk_auto") or market_status(market)["state"] not in OPEN_STATES:
        return None
    return REFRESH_CHOICES.get(st.session_state.get("mk_refresh"), 10)


def _clear_quotes():
    for cached in (_download_quote, _download_candles, _download_snapshot, _download_upbit_candles, _download_upbit_ticker):
        cached.clear()


def _stock_top(symbol: dict, market: str):
    """맨 위 줄: 왼쪽 시장 표시 / 오른쪽 관심 추가 · 차트 설정"""
    items = st.session_state["mk_watch"]
    in_list = symbol["ticker"].upper() in items
    with st.container(key="stocktop"):
        label = {"KR": "국내 주식", "US": "해외 주식", "CRYPTO": "코인 · 업비트"}[market]
        st.markdown(f"<div class='mk-crumb'>{label}</div>", unsafe_allow_html=True)
        with st.container(key="stockact"):
            if st.button("관심 해제하기" if in_list else "관심 추가하기", key="mk_watch_toggle"):
                _save_watchlist(remove_from_watchlist(items, symbol["ticker"]) if in_list
                                else add_to_watchlist(items, symbol["ticker"]))
                st.rerun()
            with st.popover("차트 설정"):
                auto = st.toggle("자동 새로고침", key="mk_auto",
                                 help="장이 열려 있을 때만 정한 간격마다 현재가와 차트를 다시 받아요. 코인 차트는 늘 실시간이에요.")
                st.segmented_control("간격", list(REFRESH_CHOICES), key="mk_refresh", disabled=not auto)
                if auto and market_status(market)["state"] not in OPEN_STATES:
                    st.caption("지금은 장이 닫혀 있어서 쉬고 있어요.")
                st.toggle("트레이딩뷰 원본 차트 보기", key="mk_tvwidget",
                          help="추세선 그리기와 지표 100개 이상을 쓸 수 있는 공식 무료 차트예요. (해외 · 코인만)")
                if st.button("지금 새로고침하기", key="mk_reload", width="stretch"):
                    _clear_quotes()
                    st.rerun()


def _to_backtest(symbol: dict, research_page: str):
    """발견 → 분석: 이 종목을 시험 조건에 넣고 이동"""
    ss = st.session_state
    market = market_of(symbol["ticker"])
    if market == "US":
        ss["market"] = "US"
        ss["us_ticker"] = symbol["ticker"]
    elif market == "KR":
        ss["market"] = "KR"
        ss["kr_query"] = symbol["name"]
        ss.pop("kr_pick", None)
    ss["nav"] = "분석"
    ss["research_page"] = research_page


def _analysis_tab(symbol: dict, market: str):
    if market == "CRYPTO":
        empty_state("코인은 아직 분석 기능을 지원하지 않아요", "포트폴리오 위험 분석에서는 비트코인 · 이더리움을 넣을 수 있어요.",
                    action=("포트폴리오에서 보기", "mk_to_pf", _go, ("내 자산",)), icon="info")
        return
    lead = lambda name: f"<span class='ds-lead-ic'>{icons.svg(name, 20)}</span>"   # noqa: E731
    rows = [
        {"name": "이 종목으로 백테스트하기", "sub": "기본 전략 3개로 과거 성과 확인", "lead": lead("chart"),
         "value": icons.svg("chevron-right", 20), "args": (symbol, "백테스트")},
        {"name": "전략 실험실에서 시험하기", "sub": "전략 카드를 골라 숫자만 바꿔 시험", "lead": lead("flask"),
         "value": icons.svg("chevron-right", 20), "args": (symbol, "전략 실험실")},
        {"name": "위험 지표 보기", "sub": "하루 최악 손실 · 1년 시나리오", "lead": lead("shield"),
         "value": icons.svg("chevron-right", 20), "args": (symbol, "리스크")},
    ]
    list_rows(rows, "stockgo", on_click=_to_backtest)


def _news_tab(ticker: str):
    result = get_news(ticker)
    if not result.ok:
        error_state("뉴스를 불러오지 못했어요", result.error, icon="wifi-off")
        return
    if not result.data:
        empty_state("최근 뉴스가 없어요", "야후 파이낸스는 국내 종목 뉴스가 적은 편이에요.", icon="newspaper")
        return
    st.markdown(f"<div class='mk-news-card'>{_news_html(result.data)}</div>", unsafe_allow_html=True)
    st.caption("야후 파이낸스 뉴스예요. 대부분 영어 기사예요.")


def _profile_tab(profile: dict | None, currency: str):
    if not profile:
        empty_state("기업 정보가 없어요", st.session_state.get("mk_profile_error") or "잠시 후 다시 열어 보세요.", icon="info")
        return
    recommendation = {"strong_buy": "적극 매수", "buy": "매수", "hold": "보유", "underperform": "비중 축소",
                      "sell": "매도"}.get(profile.get("recommendation") or "", "-")
    rows = [
        ("회사 이름", esc(profile.get("name") or "-")), ("업종", esc(profile.get("sector") or "-")),
        ("세부 업종", esc(profile.get("industry") or "-")),
        ("주당순이익 (EPS)", "-" if profile.get("eps") is None else format_price(profile["eps"], currency)),
        ("예상 PER", "-" if profile.get("forward_per") is None else f"{profile['forward_per']:,.2f}배"),
        ("베타 (시장 대비 변동)", "-" if profile.get("beta") is None else f"{profile['beta']:.2f}"),
        ("직원 수", "-" if profile.get("employees") is None else f"{profile['employees']:,.0f}명"),
        ("애널리스트 목표가", "-" if profile.get("target_price") is None else format_price(profile["target_price"], currency)),
        ("애널리스트 의견", recommendation),
    ]
    info_list(rows, cols=1)
    if profile.get("summary"):
        with st.expander("사업 소개 보기 (영어 원문)"):
            st.write(profile["summary"])
            if profile.get("website"):
                st.markdown(f"[회사 홈페이지 열기]({profile['website']})")


def render_stock():
    st.markdown(CSS, unsafe_allow_html=True)
    _init_state()
    symbol = _search_box()
    if symbol is None:
        return
    ticker = symbol["ticker"]
    market = market_of(ticker)
    if market == "CRYPTO":
        profile = None
        st.session_state["mk_profile_error"] = "코인은 회사가 아니라서 PER · PBR 같은 기업 정보가 없어요."
    else:
        profile_result = get_profile(ticker)
        profile = profile_result.data if profile_result.ok else None
        st.session_state["mk_profile_error"] = None if profile_result.ok else profile_result.error

    _stock_top(symbol, market)
    st.fragment(run_every=_refresh_interval(market))(_live_section)(symbol, profile)
    if st.session_state.get("mk_tvwidget"):
        _tradingview_widget(symbol)

    sub = st.segmented_control("더 보기", STOCK_TABS, key="mk_sub", label_visibility="collapsed") or "시세"
    if sub == "시세":
        quote = st.session_state.get("_mk_quote")
        if quote is not None and quote.ticker == ticker:
            info_list(_quote_info(quote, profile), cols=2)
        else:
            empty_state("시세를 불러오는 중이에요", "")
    elif sub == "정보":
        _profile_tab(profile, "KRW" if market == "KR" else "USD")
    elif sub == "뉴스":
        _news_tab(yahoo_symbol(ticker))
    elif sub == "옵션":
        quote = st.session_state.get("_mk_quote")
        spot = quote.price if (quote is not None and quote.ticker == ticker) else None
        render_options(symbol, spot)
    else:
        _analysis_tab(symbol, market)

    with st.expander("기능 설명 보기"):
        for title, text in FEATURE_HELP:
            st.markdown(f"**{title}** · {text}")
    st.caption("호가 · 주식 실시간 체결 · 주문은 증권사 계좌가 필요해서 넣지 않았어요.")


def render_market_tab():
    """예전 이름 호환용"""
    render_home()
    render_stock()


__all__ = ["render_home", "render_watch", "render_stock", "render_market_tab", "avatar", "card"]
