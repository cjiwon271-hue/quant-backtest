"""
ui/sidebar.py : 왼쪽 사이드바 (입력 화면)
==========================================================================
사용자가 고르는 것
  ① 시장 (미국/한국)  ② 종목  ③ 기간  ④ 벤치마크
  ⑤ 전략 + 파라미터 슬라이더  ⑥ 거래비용  ⑦ 통화  ⑧ 실행 버튼

Streamlit 의 작동 방식 (알아 두면 좋아요)
  - 위젯(입력칸)을 하나 바꿀 때마다 app.py 전체가 위에서부터 다시 실행됩니다.
  - 그래서 값을 기억해 두는 곳이 필요한데, 그게 st.session_state(세션 상태)입니다.
  - 위젯에 key="market" 처럼 이름을 붙이면, 그 값이 st.session_state["market"] 에 저장됩니다.
"""

from datetime import date

import streamlit as st

import config
from backtest import get_cost_rate
from data.loader import search_korea_stock
from services.runner import BacktestSettings
from strategies import STRATEGIES


# ---------------------------------------------------------------------------
# 1) 처음 한 번만 기본값 넣기
# ---------------------------------------------------------------------------
def _init_state():
    """
    세션 상태에 기본값을 넣어 두는 함수 (이미 값이 있으면 건드리지 않음)
    위젯에 value= 를 직접 주지 않고 여기서 기본값을 넣는 이유:
    두 군데서 값을 정하면 Streamlit 이 경고를 띄우기 때문입니다.
    """
    defaults = {
        "market": "US",
        "us_ticker": config.DEFAULT_US_TICKER,
        "kr_query": config.DEFAULT_KR_QUERY,
        "start_date": date.fromisoformat(config.DEFAULT_START_DATE),
        "end_date": date.today(),
        "benchmarks": list(config.DEFAULT_BENCHMARKS["US"]),
        "strategy": "ma_cross",
        "cost_pct": config.COST_RATES["US"] * 100,
        "currency": "USD",
        "convert_fx": False,
        "conservative": False,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    # 전략별 파라미터 기본값
    for strategy_key, spec in STRATEGIES.items():
        for p in spec.params:
            st.session_state.setdefault(f"param_{strategy_key}_{p.name}", p.default)


def _on_market_change():
    """시장을 바꾸면 통화 · 거래비용 · 벤치마크 기본값도 그 시장에 맞게 자동 변경"""
    market = st.session_state["market"]
    st.session_state["currency"] = config.MARKET_CURRENCY[market]
    st.session_state["cost_pct"] = get_cost_rate(market) * 100
    st.session_state["benchmarks"] = list(config.DEFAULT_BENCHMARKS[market])


def _section(title: str):
    """사이드바 소제목"""
    st.markdown(f"<div class='sidebar-section'>{title}</div>", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# 2) 종목 입력
# ---------------------------------------------------------------------------
def _stock_input(market: str):
    """
    종목 입력칸. 돌려주는 값: (티커, 표시 이름) 또는 (None, None)
      - 미국 : 티커를 그대로 입력 (AAPL, MSFT, NVDA ...)
      - 한국 : 종목명을 검색 → 후보 중에서 선택
    """
    if market == "US":
        ticker = st.text_input(
            "티커", key="us_ticker", placeholder="예: AAPL, MSFT, NVDA",
            help="미국 주식의 영문 약자(티커)를 입력하세요. 나스닥·S&P500 종목 모두 가능해요.",
        ).strip().upper()
        if not ticker:
            st.warning("티커를 입력해 주세요.")
            return None, None
        return ticker, ticker

    query = st.text_input("종목명 검색", key="kr_query", placeholder="예: 삼성전자, 카카오, 005930")
    if not query.strip():
        st.warning("종목명을 입력해 주세요.")
        return None, None
    with st.spinner("한국 종목 목록에서 찾는 중..."):
        found = search_korea_stock(query, limit=10)
    if not found.ok:
        st.error(found.error)
        return None, None

    market_names = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}
    labels = [f"{r['name']} · {r['code']} ({market_names[r['market']]})" for r in found.data]
    picked = st.selectbox("검색 결과", labels, key="kr_pick")
    chosen = found.data[labels.index(picked)]
    st.caption(f"야후 티커: `{chosen['ticker']}`")
    return chosen["ticker"], chosen["name"]


# ---------------------------------------------------------------------------
# 3) 사이드바 전체
# ---------------------------------------------------------------------------
def render_sidebar(container=None, show_run: bool = True):
    """
    시험 조건(종목 · 기간 · 전략 · 비용) 입력칸을 그리고 (설정, 실행버튼_눌림여부) 를 돌려줌
      container : 입력칸을 그릴 곳 (없으면 왼쪽 사이드바). '투자 연구' 화면에서는 접는 상자 안에 그려요.
      show_run  : '백테스트 실행' 버튼을 여기에 그릴지
    설정을 만들 수 없는 상태(종목 미입력 등)면 설정 자리에 None
    """
    _init_state()

    with (container if container is not None else st.sidebar):
        if container is None:
            st.markdown("## 백테스트 설정")

        # ① 시장
        _section("① 시장 · 종목")
        market = st.radio(
            "시장", ["US", "KR"], key="market", horizontal=True,
            format_func=lambda m: config.MARKETS[m], on_change=_on_market_change,
            label_visibility="collapsed",
        )
        ticker, name = _stock_input(market)

        # ② 기간
        _section("② 기간")
        col1, col2 = st.columns(2)
        start = col1.date_input("시작일", key="start_date", min_value=date(1990, 1, 1), max_value=date.today())
        end = col2.date_input("종료일", key="end_date", min_value=date(1990, 1, 1), max_value=date.today())
        if start >= end:
            st.error("시작일은 종료일보다 앞이어야 해요.")

        # ③ 벤치마크
        _section("③ 비교할 벤치마크")
        benchmarks = st.multiselect(
            "벤치마크", list(config.BENCHMARKS), key="benchmarks",
            label_visibility="collapsed", placeholder="비교할 지수를 고르세요",
        )

        # ④ 전략
        _section("④ 전략")
        strategy = st.selectbox(
            "전략", list(STRATEGIES), key="strategy",
            format_func=lambda k: STRATEGIES[k].name, label_visibility="collapsed",
        )
        spec = STRATEGIES[strategy]
        st.caption(spec.description)
        params = []
        for p in spec.params:   # 등록부(ParamSpec)를 보고 슬라이더를 자동으로 만듦
            value = st.slider(
                p.label, min_value=p.min_value, max_value=p.max_value, step=p.step,
                key=f"param_{strategy}_{p.name}", help=p.help or None,
            )
            params.append((p.name, value))
        param_dict = dict(params)
        if strategy == "ma_cross" and param_dict["short_window"] >= param_dict["long_window"]:
            st.error("단기 이동평균은 장기보다 짧아야 해요.")
        if strategy == "rsi" and param_dict["oversold"] >= param_dict["overbought"]:
            st.error("과매도 기준은 과매수 기준보다 작아야 해요.")

        # ⑤ 거래비용 · 통화
        _section("⑤ 거래비용 · 통화")
        cost_pct = st.number_input(
            "거래비용 (%)", key="cost_pct", min_value=0.0, max_value=5.0, step=0.01, format="%.2f",
            help="사고팔 때마다 빠지는 비용. 기본값: 한국 0.25% (매도 세금 포함), 미국 0.10%",
        )
        currency = st.radio(
            "표시 통화", ["KRW", "USD"], key="currency", horizontal=True,
            format_func=lambda c: config.CURRENCY_NAMES[c],
        )
        convert_label = "원화 기준 환산" if currency == "KRW" else "달러 기준 환산"
        convert_fx = st.checkbox(
            convert_label, key="convert_fx",
            help="체크하면 다른 통화의 자산(예: 미국 주식)을 원/달러 환율로 환산해 환율 변동까지 반영합니다. "
                 "체크하지 않으면 각 자산의 원래 통화 기준 수익률로 비교해요.",
        )

        conservative = st.checkbox(
            "보수적 체결 (하루 늦게 사고팔기)", key="conservative",
            help="기본: 신호가 나온 날 종가에 바로 주문했다고 가정 (장 마감 직전 주문). "
                 "체크하면 다음 날 종가에 주문했다고 가정해요. 결과가 크게 나빠지면 "
                 "전략이 '타이밍 운'에 많이 기대고 있다는 뜻이에요.",
        )

        clicked = False
        if show_run:
            st.markdown("")
            clicked = st.button("백테스트 실행", key="run_btn", type="primary", width="stretch")

    if ticker is None:
        return None, clicked

    settings = BacktestSettings(
        market=market,
        ticker=ticker,
        name=name,
        start=start,
        end=end,
        benchmarks=tuple(benchmarks),
        strategy=strategy,
        params=tuple(params),
        cost_rate=round(cost_pct / 100, 6),
        currency=currency,
        convert_fx=convert_fx,
        execution_lag=2 if conservative else 1,
    )
    return settings, clicked
