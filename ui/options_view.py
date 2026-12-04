"""
ui/options_view.py : 종목 상세 > '옵션' 탭 (계산: services/options.py, 데이터: 야후 파이낸스 옵션 체인)
==========================================================================
  맨 위 결론 한 줄 : "시장은 ○월 ○일까지 ±5.7% 움직임을 예상해요" (ATM 스트래들)
  핵심 숫자       : 예상 변동폭 · ATM 내재변동성 · 풋콜 비율 · 맥스페인
  보기 전환       : 전략 손익 (8가지 전략 손익 곡선 · 이익 확률) / 옵션 체인 / 변동성 · 미결제약정
미국 주식 · ETF 만 지원해요 (국내 개별 주식 옵션 · 코인 옵션은 무료 데이터가 없음).
"""

from __future__ import annotations

import math
from datetime import date

import pandas as pd
import streamlit as st

from data.realtime import get_option_chain, get_option_expirations, options_supported
from services import options as op
from ui import charts
from ui.components import banner, data_table, empty_state, error_state, info_list, kpi_grid, section_title

VIEWS = ["전략 손익", "옵션 체인", "변동성 · 미결제"]
OPTION_TICKERS = ["AAPL", "NVDA", "TSLA", "SPY", "QQQ"]


def _try_ticker(ticker: str):
    st.session_state["mk_q"] = ticker
    st.session_state.pop("mk_pick", None)
    st.session_state["mk_sub"] = "옵션"


def _exp_label(expiry: str) -> str:
    d = pd.Timestamp(expiry)
    left = op.days_left(expiry)
    return f"{d.month}월 {d.day}일 · {left}일 남음" if left > 0 else f"{d.month}월 {d.day}일 · 오늘 만기"


def _money(v: float, signed: bool = False) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    if math.isinf(v):
        return "제한 없음"
    sign = ("+" if v > 0 else "-" if v < 0 else "") if signed else ("-" if v < 0 else "")
    return f"{sign}${abs(v):,.0f}"


def _summary(chain: pd.DataFrame, spot: float, T: float, expiry: str):
    em = op.expected_move(chain, spot, T)
    pcr = op.put_call_ratio(chain)
    pain = op.max_pain(chain)
    d = pd.Timestamp(expiry)
    if math.isfinite(em["move_pct"]):
        banner(f"시장은 {d.month}월 {d.day}일까지 <b>±{em['move_pct']:.1%}</b> 정도 움직일 거라 보고 있어요",
               tone="info", icon="trend",
               sub=f"${em['low']:,.2f} ~ ${em['high']:,.2f} · 현재가 근처 콜 + 풋 가격(스트래들) 기준")
    mood = "-" if not math.isfinite(pcr["oi"]) else ("하락 대비가 많아요" if pcr["oi"] > 1 else "상승 기대가 많아요")
    kpi_grid([
        {"label": "예상 변동폭", "value": "-" if not math.isfinite(em["move_pct"]) else f"±{em['move_pct'] * 100:.1f}", "unit": "%",
         "sub": f"±${em['straddle']:,.2f}" if math.isfinite(em["straddle"]) else "-", "meta": f"ATM 행사가 ${em['atm_strike']:g}"},
        {"label": "내재변동성 (ATM)", "value": "-" if not math.isfinite(em["atm_iv"]) else f"{em['atm_iv'] * 100:.1f}", "unit": "%",
         "sub": "시장이 예상하는 연 변동성", "meta": "가격을 거꾸로 넣어 계산"},
        {"label": "풋콜 비율", "value": "-" if not math.isfinite(pcr["oi"]) else f"{pcr['oi']:.2f}", "unit": "",
         "sub": mood, "meta": f"미결제약정 기준 · 거래량 기준 {pcr['volume']:.2f}" if math.isfinite(pcr["volume"]) else "미결제약정 기준"},
        {"label": "맥스페인", "value": "-" if not math.isfinite(pain) else f"${pain:g}", "unit": "",
         "sub": f"현재가 대비 {pain / spot - 1:+.1%}" if math.isfinite(pain) else "-", "meta": "옵션 매수자 이익이 가장 작은 만기 가격"},
    ])


def _strategy_view(chain: pd.DataFrame, spot: float, T: float, atm_iv: float):
    names = list(op.STRATEGIES)
    st.session_state.setdefault("oc_strat", names[0])
    name = st.pills("전략", names, key="oc_strat", label_visibility="collapsed") or names[0]
    desc, outlook, _ = op.STRATEGIES[name]
    st.session_state.setdefault("oc_width", "5% 간격")
    width_label = st.session_state.get("oc_width") or "5% 간격"
    try:
        legs = op.build_legs(name, chain, spot, width=2.0 if width_label == "10% 간격" else 1.0)
    except ValueError as error:
        error_state("이 만기로는 전략을 만들 수 없어요", str(error))
        return
    sigma = atm_iv if math.isfinite(atm_iv) and atm_iv > 0 else 0.3
    res = op.analyze_strategy(legs, spot, T, sigma)
    net = res["net"]
    banner(f"{name} <span class='ds-tx2'>· {outlook}</span>", tone="info", icon="info", sub=desc)
    kpi_grid([
        {"label": "처음 내는 돈" if net >= 0 else "처음 받는 돈", "value": _money(abs(net)), "unit": "",
         "sub": "1계약 · 100주 기준", "meta": "옵션 값만 (주식 매수 금액은 빼고)"},
        {"label": "최대 이익", "value": _money(res["max_profit"]), "unit": "", "sub": "만기 기준",
         "meta": "오를수록 계속 이익" if math.isinf(res["max_profit"]) else "이보다 더 벌 수는 없어요"},
        {"label": "최대 손실", "value": _money(res["max_loss"]), "unit": "", "key": True, "sub": "만기 기준",
         "meta": "이론상 끝없이 잃을 수 있어요" if math.isinf(res["max_loss"]) else "이보다 더 잃지는 않아요"},
        {"label": "이익 확률", "value": "-" if not math.isfinite(res["pop"]) else f"{res['pop'] * 100:.0f}", "unit": "%",
         "sub": "만기에 이익일 확률", "meta": f"주가 분포 가정 · 변동성 {sigma:.0%}"},
    ])
    section_title("손익 그래프", right="굵은 선 = 만기 · 점선 = 오늘 주가가 바뀐다면")
    st.plotly_chart(charts.payoff_chart(res, spot), width="stretch", config={"displayModeBar": False})
    bes = " · ".join(f"${b:,.2f} ({b / spot - 1:+.1%})" for b in res["breakevens"]) or "없음"
    c1, c2 = st.columns(2)
    with c1:
        section_title("구성")
        st.segmented_control("행사가 간격", ["5% 간격", "10% 간격"], key="oc_width", label_visibility="collapsed")
        info_list([(l.label(), f"${l.premium:,.2f}" if l.kind != "stock" else f"매수가 ${l.premium:,.2f}") for l in legs]
                  + [("손익분기점", bes)], cols=1)
    with c2:
        g = op.strategy_greeks(legs, spot, T)
        section_title("민감도 (그릭스)")
        info_list([("델타 · 주가 $1 오르면", _money(g["delta"], True)), ("감마 · 델타 변화", f"{g['gamma']:+.2f}"),
                   ("세타 · 하루 지나면", _money(g["theta"], True)), ("베가 · 변동성 1%p 오르면", _money(g["vega"], True))], cols=1)


def _chain_view(chain: pd.DataFrame, spot: float):
    st.session_state.setdefault("oc_side", "콜")
    side = st.segmented_control("종류", ["콜", "풋"], key="oc_side", label_visibility="collapsed") or "콜"
    kind = "call" if side == "콜" else "put"
    d = op.near_strikes(chain, spot, 8)
    d = d[d["kind"] == kind].sort_values("strike")
    if d.empty:
        empty_state("이 만기에는 표시할 옵션이 없어요", "다른 만기를 골라 보세요.")
        return
    atm = op.atm_strike(chain, spot)
    view = pd.DataFrame({
        "행사가": [f"${k:g}" + (" · 현재가 근처" if k == atm else "") for k in d["strike"]],
        "가격(중간)": d["mid"].map(lambda v: f"${v:,.2f}"),
        "매수 · 매도 호가": [f"${b:,.2f} / ${a:,.2f}" if a > 0 else "-" for b, a in zip(d["bid"], d["ask"])],
        "IV": d["iv"].map(lambda v: "-" if not math.isfinite(v) else f"{v:.1%}"),
        "델타": d["delta"].map(lambda v: "-" if not math.isfinite(v) else f"{v:+.2f}"),
        "거래량": d["volume"].map(lambda v: f"{v:,.0f}"),
        "미결제": d["oi"].map(lambda v: f"{v:,.0f}"),
    })
    data_table(view, title_col="행사가", mobile_cols=["가격(중간)", "IV", "델타", "미결제"])
    st.caption(f"현재가 ${spot:,.2f} 위아래 행사가만 보여요. {'행사가가 현재가보다 낮은 콜' if kind == 'call' else '행사가가 현재가보다 높은 풋'}은 "
               "지금 행사하면 이익인 '내가격' 옵션이에요. 델타는 대략 만기에 행사될 확률로 읽어도 돼요.")


def _vol_view(chain: pd.DataFrame, spot: float):
    d = op.near_strikes(chain, spot, 12)
    section_title("변동성 스마일", right="점선 = 현재가")
    st.plotly_chart(charts.iv_smile_chart(d, spot), width="stretch", config={"displayModeBar": False})
    skew = op.skew_25d(chain)
    if math.isfinite(skew):
        st.caption(f"25델타 풋 IV − 콜 IV = {skew * 100:+.1f}%p. 양수면 하락 보험(풋)이 더 비싸게 거래돼요. 주식은 보통 양수예요.")
    section_title("행사가별 미결제약정", right="위 = 콜 · 아래 = 풋")
    st.plotly_chart(charts.oi_chart(op.oi_by_strike(d), spot, op.max_pain(chain)), width="stretch", config={"displayModeBar": False})
    st.caption("미결제약정이 몰린 행사가를 지지 · 저항으로 보는 사람도 있어요. 맥스페인은 참고용이에요.")


def render_options(symbol: dict, spot: float | None):
    ticker = symbol["ticker"]
    if not options_supported(ticker):
        empty_state("옵션은 미국 주식 · ETF 에서 볼 수 있어요",
                    "국내 개별 주식과 코인 옵션은 무료 데이터가 없어요. 미국 종목으로 먼저 살펴보세요.", icon="info")
        c = st.columns(len(OPTION_TICKERS))
        for col, t in zip(c, OPTION_TICKERS):
            col.button(t, key=f"oc_try_{t}", on_click=_try_ticker, args=(t,), width="stretch")
        return
    if not spot:
        empty_state("현재가를 불러오는 중이에요", "")
        return
    exps = get_option_expirations(ticker)
    if not exps.ok:
        error_state("옵션 만기를 불러오지 못했어요", exps.error, icon="wifi-off")
        return
    expirations = exps.data[:24]
    if st.session_state.get("oc_exp") not in expirations or st.session_state.get("_oc_ticker") != ticker:
        st.session_state["oc_exp"] = op.pick_expiry(expirations, 30, 7) or expirations[0]
        st.session_state["_oc_ticker"] = ticker
    expiry = st.selectbox("만기", expirations, key="oc_exp", format_func=_exp_label)
    result = get_option_chain(ticker, expiry)
    if not result.ok:
        error_state("옵션 체인을 불러오지 못했어요", result.error, icon="wifi-off")
        return
    T = op.year_fraction(expiry)
    chain = op.clean_chain(*result.data, spot, T)
    if chain.empty or chain["mid"].le(0).all():
        empty_state("이 만기는 가격이 비어 있어요", "장이 닫혀 있거나 거래가 적은 만기예요. 다른 만기를 골라 보세요.")
        return
    _summary(chain, spot, T, expiry)
    st.session_state.setdefault("oc_view", VIEWS[0])
    view = st.segmented_control("옵션 보기", VIEWS, key="oc_view", label_visibility="collapsed") or VIEWS[0]
    if view == "옵션 체인":
        _chain_view(chain, spot)
    elif view == "변동성 · 미결제":
        _vol_view(chain, spot)
    else:
        _strategy_view(chain, spot, T, op.expected_move(chain, spot, T)["atm_iv"])
    st.caption("야후 파이낸스 무료 데이터라 15분 이상 늦어요. 이자율 연 4% · 배당 0 가정, 유럽식 공식으로 근사한 값이에요. "
               "투자 권유가 아닌 학습용 분석이에요.")
