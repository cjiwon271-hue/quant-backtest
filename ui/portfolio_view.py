"""
ui/portfolio_view.py : '포트폴리오' 화면 — 내 종목 · 비중의 위험 대시보드
==========================================================================
화면 구성
  ① 구성 입력    : 종목 · 비중(%) 표 + 기간 + 투자 금액 → [위험 분석 실행]
  ② 개요         : 평가금액 · 누적수익률 · 기간 · 종목 수
  ③ 핵심 위험 지표: VaR 95% (가장 강조) · Expected Shortfall 95% · 연변동성 · 최대 낙폭
                   → 숫자마다 '의미 · 측정 기준(1일, 신뢰수준, 방식, 기간)' 을 함께 표시
  ④ 차트         : 평가금액 추이 · 수익률 분포(VaR · ES 표시) · VaR 비교 · 낙폭 · 비중 vs 위험 기여도
  ⑤ 종목별 표 · 측정 방법 설명
계산은 services/portfolio.py (VaR · ES 는 리스크 탭과 같은 함수). 이 파일은 보여주기만 해요.
"""

from __future__ import annotations

import math
import traceback
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from data.realtime import search_symbols
from services.error_log import log_error
from services.portfolio import Holding, PortfolioOutput, run_portfolio
from services.runner import RunnerError
from ui import charts
from ui import theme as T
from ui.components import badge, empty_state, error_state, kpi_grid, page_header, section_title, skeleton

EXAMPLE = pd.DataFrame({"종목": ["삼성전자", "SK하이닉스", "AAPL", "NVDA", "비트코인"], "비중(%)": [30.0, 15.0, 25.0, 15.0, 15.0]})


def _pct(v, digits=2, signed=False):
    if v is None or not math.isfinite(v):
        return "-"
    return f"{v * 100:+.{digits}f}" if signed else f"{v * 100:.{digits}f}"


def _won(v):
    if v is None or not math.isfinite(v):
        return "-"
    return f"{v:,.0f}"


def _inputs() -> tuple[list[Holding], date, date, float, bool, bool]:
    """구성 입력 칸. 돌려주는 값: (종목들, 시작일, 종료일, 투자금액, 실행 눌림, 예시 그대로인지)"""
    ss = st.session_state
    # 다른 화면에 갔다 오면 표 입력칸이 초기화되므로, 마지막으로 고친 표를 새 출발점으로
    if "pf_editor" not in ss and "pf_last" in ss:
        ss["pf_base"] = ss["pf_last"]
    base = ss.get("pf_base", EXAMPLE)

    section_title("구성", right="종목 이름 · 티커 · 코인 이름 아무거나")
    edited = st.data_editor(
        base, key="pf_editor", num_rows="dynamic", hide_index=True, width="stretch",
        column_config={
            "종목": st.column_config.TextColumn("종목", help="삼성전자 · 005930 · AAPL · 비트코인 처럼 입력", required=True),
            "비중(%)": st.column_config.NumberColumn("비중 (%)", min_value=0.0, max_value=100.0, step=1.0, format="%.1f",
                                                    help="합이 100이 아니면 같은 비율로 100%에 맞춰요"),
        },
    )
    ss["pf_last"] = edited
    is_example = edited.reset_index(drop=True).equals(EXAMPLE)
    total = pd.to_numeric(edited["비중(%)"], errors="coerce").fillna(0).sum()
    st.caption(f"비중 합계 {total:g}%" + ("" if abs(total - 100) < 0.01 else " · 분석할 때 100%로 맞춰요")
               + ("  ·  지금은 예시 구성이에요. 내 종목으로 바꿔 보세요." if is_example else ""))

    c1, c2, c3 = st.columns([1, 1, 1.2])
    ss.setdefault("pf_start", date.today() - timedelta(days=365 * 3))
    ss.setdefault("pf_end", date.today())
    ss.setdefault("pf_amount", 10_000_000)
    start = c1.date_input("측정 시작", key="pf_start", min_value=date(2000, 1, 1), max_value=date.today())
    end = c2.date_input("측정 종료", key="pf_end", min_value=date(2000, 1, 1), max_value=date.today())
    amount = c3.number_input("투자 금액 (원)", key="pf_amount", min_value=100_000, step=1_000_000, format="%d",
                             help="VaR · ES 를 원 단위 금액으로도 보여주는 데 써요")
    clicked = st.button("위험 분석 실행", key="pf_run", type="primary", width="stretch")
    holdings = [Holding("" if pd.isna(r["종목"]) else str(r["종목"]), r["비중(%)"]) for _, r in edited.iterrows()]
    return holdings, start, end, float(amount), clicked, is_example


def _overview(out: PortfolioOutput, is_example: bool):
    s = out.summary
    tag = badge("예시 구성", "demo") if is_example else ""
    pnl = s["평가금액"] - out.initial_value
    color = T.change_color(pnl)
    st.markdown(
        f"""<div class='ds-card' style='margin-top:{T.SPACE * 3}px'>
              <div style='display:flex;justify-content:space-between;flex-wrap:wrap;gap:{T.SPACE * 2}px;align-items:flex-end'>
                <div><div style='font-size:.74rem;color:{T.TEXT_2};font-weight:600'>평가금액 {tag}</div>
                     <div class='num' style='font-size:1.9rem;font-weight:600;color:{T.TEXT};letter-spacing:-0.02em;margin-top:4px'>
                       {_won(s['평가금액'])}<span style='font-size:.95rem;color:{T.TEXT_2};margin-left:4px'>원</span></div>
                     <div class='num' style='font-size:.85rem;color:{color};margin-top:2px'>
                       {'+' if pnl >= 0 else ''}{_won(pnl)}원 ({_pct(s['누적수익률'], 2, True)}%)</div></div>
                <div class='num' style='display:grid;grid-template-columns:repeat(3,auto);gap:4px 28px;font-size:.78rem;color:{T.TEXT_2}'>
                  <span>CAGR</span><span>샤프지수</span><span>분산 효과</span>
                  <b style='color:{T.TEXT};font-weight:600'>{_pct(s['CAGR'], 2, True)}%</b>
                  <b style='color:{T.TEXT};font-weight:600'>{s['샤프지수']:.2f}</b>
                  <b style='color:{T.TEXT};font-weight:600'>{_pct(s['분산 효과'], 1)}%</b>
                </div>
              </div>
              <div style='font-size:.72rem;color:{T.FAINT};margin-top:{T.SPACE * 1.5}px'>
                {out.period[0]} ~ {out.period[1]} · {out.n_days:,}거래일 · 종목 {len(out.assets)}개 · 원화 기준 · 매일 같은 비중 유지 가정 · 시작 금액 {_won(out.initial_value)}원
              </div>
            </div>""",
        unsafe_allow_html=True,
    )


def _risk_kpis(out: PortfolioOutput):
    s, v0 = out.summary, out.summary["평가금액"]
    period = f"{out.period[0]}~{out.period[1]} · n={out.n_days:,}"
    section_title("핵심 위험 지표", right="1일 기준 · 손실은 양수로 표시")
    kpi_grid([
        {"label": "VaR 95%", "value": _pct(s["VaR95"]), "unit": "%", "key": True, "right": badge("핵심"),
         "sub": f"≈ {_won(s['VaR95'] * v0)}원 · 100일 중 95일은 하루 손실이 이보다 작음",
         "meta": f"1일 · 신뢰수준 95% · 역사적 방식 · {period}"},
        {"label": "Expected Shortfall 95%", "value": _pct(s["ES95"]), "unit": "%",
         "sub": f"≈ {_won(s['ES95'] * v0)}원 · 가장 나쁜 5% 날들의 평균 손실",
         "meta": f"1일 · 신뢰수준 95% · 역사적 방식 (CVaR) · {period}"},
        {"label": "연변동성", "value": _pct(s["연변동성"]), "unit": "%",
         "sub": "1년 동안 수익률이 흔들리는 정도", "meta": "일간 표준편차 × √252"},
        {"label": "최대 낙폭 (MDD)", "value": _pct(s["MDD"]), "unit": "%",
         "sub": "고점에서 가장 크게 떨어진 정도", "meta": f"측정 기간 전체 · {out.period[0]}~{out.period[1]}"},
    ])


def _charts(out: PortfolioOutput):
    s = out.summary
    c1, c2 = st.columns(2)
    with c1:
        section_title("평가금액 추이")
        st.plotly_chart(charts.portfolio_value_chart(out.value, out.initial_value), width="stretch",
                        config={"displayModeBar": False})
    with c2:
        section_title("하루 수익률 분포", right="빨간 막대 = VaR 95% 보다 나쁜 날")
        st.plotly_chart(charts.return_histogram(out.returns, s["VaR95"], s["ES95"], s["VaR99"]), width="stretch",
                        config={"displayModeBar": False})
    c3, c4 = st.columns(2)
    with c3:
        section_title("VaR · ES 비교", right="신뢰수준 × 측정 방식")
        st.plotly_chart(charts.var_comparison_chart(out.var_table), width="stretch", config={"displayModeBar": False})
    with c4:
        section_title("낙폭 (Drawdown)")
        st.plotly_chart(charts.portfolio_drawdown_chart(out.drawdown), width="stretch", config={"displayModeBar": False})
    section_title("자산 배분 · 위험 기여도", right="기여도 > 비중 이면 비중보다 많은 위험을 만드는 종목")
    st.plotly_chart(charts.allocation_chart(out.assets["비중"], out.assets["위험 기여도"]), width="stretch",
                    config={"displayModeBar": False})


def _asset_table(out: PortfolioOutput):
    section_title("종목별 지표", right="원화 기준 · 측정 기간 동일")
    a = out.assets
    view = pd.DataFrame({
        "종목": a.index, "티커": a["티커"], "시장": a["시장"],
        "비중": a["비중"].map(lambda v: f"{v * 100:.1f}%"),
        "위험 기여도": a["위험 기여도"].map(lambda v: f"{v * 100:.1f}%" if math.isfinite(v) else "-"),
        "연수익률": a["연수익률(CAGR)"].map(lambda v: f"{v * 100:+.2f}%" if math.isfinite(v) else "-"),
        "연변동성": a["연변동성"].map(lambda v: f"{v * 100:.2f}%" if math.isfinite(v) else "-"),
        "1일 VaR 95%": a["1일 VaR 95%"].map(lambda v: f"{v * 100:.2f}%" if math.isfinite(v) else "-"),
        "포트폴리오와 상관": a["포트폴리오와 상관"].map(lambda v: f"{v:.2f}" if math.isfinite(v) else "-"),
    })
    st.dataframe(view, hide_index=True, width="stretch")


def _methodology():
    with st.expander("측정 방법과 지표 뜻"):
        st.markdown(
            """
            - **VaR (Value at Risk) 95%** : 과거 하루 수익률을 나쁜 순서로 줄 세웠을 때 아래쪽 5% 지점의 손실이에요.
              '100일 중 95일은 하루 손실이 이 정도보다 작았다'는 뜻이고, 나머지 5일은 더 클 수 있어요.
            - **Expected Shortfall (ES) 95%** : VaR 보다 나빴던 그 5% 날들의 평균 손실이에요. 꼬리 위험을 더 잘 보여줘요.
            - **역사적 방식 vs 정규분포 방식** : 역사적 방식은 실제 과거 분포를, 정규분포 방식은 '종 모양' 가정을 써요.
              역사적 VaR 이 더 크면 극단적인 손실이 종 모양 가정보다 자주 났다는 뜻(두꺼운 꼬리)이에요.
            - **위험 기여도** : 비중 × 공분산(종목, 포트폴리오) ÷ 포트폴리오 분산. 모두 더하면 100% 예요.
            - **가정** : 모든 종목을 원화로 환산하고, 매일 처음 비중을 유지한다고 가정해요. 주식이 섞여 있으면 평일만 써요.
            - 과거 데이터로 잰 값이라 미래 손실을 보장하지 않아요. 투자 권유가 아닌 위험 측정 도구예요.
            """
        )


def render_portfolio():
    page_header("포트폴리오 위험", "보유 종목과 비중을 입력하면, 하루에 얼마까지 잃을 수 있는지(VaR · ES)와 "
                "어느 종목이 위험을 만드는지 측정해요.")
    holdings, start, end, amount, clicked, is_example = _inputs()
    ss = st.session_state
    if clicked:
        if start >= end:
            ss["pf_error"] = "측정 시작일은 종료일보다 앞이어야 해요."
            ss.pop("pf_result", None)
        else:
            placeholder = st.empty()
            with placeholder.container():
                skeleton("dashboard")
            try:
                ss["pf_result"] = (run_portfolio(holdings, start, end, amount, search_symbols), is_example)
                ss.pop("pf_error", None)
            except RunnerError as error:
                ss["pf_error"] = str(error)
                ss.pop("pf_result", None)
            except Exception:
                log_error(traceback.format_exc())
                ss["pf_error"] = "예상하지 못한 문제가 생겼어요. 잠시 후 다시 시도해 주세요."
                ss.pop("pf_result", None)
            placeholder.empty()

    if "pf_error" in ss:
        error_state("위험 분석을 하지 못했어요", ss["pf_error"])
        return
    if "pf_result" not in ss:
        empty_state("아직 분석 결과가 없어요", "구성을 확인하고 <b>위험 분석 실행</b>을 누르면 대시보드가 나타나요. "
                    "예시 구성으로 먼저 눌러 봐도 돼요.")
        _methodology()
        return
    out, was_example = ss["pf_result"]
    for message in out.warnings:
        st.caption(f"참고 · {message}")
    _overview(out, was_example)
    _risk_kpis(out)
    _charts(out)
    _asset_table(out)
    _methodology()
