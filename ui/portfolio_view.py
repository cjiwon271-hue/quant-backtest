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
from services.portfolio_lab import (
    compare_portfolios, efficient_frontier, holdings_from_text, holdings_to_text, stress_tests, var_backtest,
)
from services.risk import monte_carlo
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
    editor_key = f"pf_editor_{ss.get('pf_ver', 0)}"         # '이 비중 적용' 때마다 새 입력칸 (이전 편집 기록이 섞이지 않게)
    if editor_key not in ss and "pf_last" in ss:
        ss["pf_base"] = ss["pf_last"]
    # 처음 열 때: 주소창(?pf=...)에 저장된 구성이 있으면 그걸로
    if "pf_base" not in ss:
        saved = holdings_from_text(st.query_params.get("pf"))
        if saved is not None:
            ss["pf_base"] = saved
    base = ss.get("pf_base", EXAMPLE)

    section_title("구성", right="종목 이름 · 티커 · 코인 이름 아무거나")
    edited = st.data_editor(
        base, key=editor_key, num_rows="dynamic", hide_index=True, width="stretch",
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
    clicked = clicked or ss.pop("pf_autorun", False)          # '이 비중 적용' 버튼으로 온 경우 바로 다시 분석
    if clicked:
        st.query_params["pf"] = holdings_to_text(edited)      # 구성을 주소에 저장 → 즐겨찾기하면 다음에도 그대로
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


# ---------------------------------------------------------------------------
# 고급 분석 보기 (계산: services/portfolio_lab.py)
# ---------------------------------------------------------------------------
VIEWS = ["대시보드", "최적 비중", "스트레스 테스트", "VaR 검증", "1년 시뮬레이션"]
VIEW_DESC = {
    "대시보드": "지금 구성의 핵심 위험 지표와 차트",
    "최적 비중": "같은 종목으로 비중만 바꾸면 위험 · 수익이 어떻게 달라지는지 (효율적 투자선)",
    "스트레스 테스트": "실제 과거 위기 때 이 구성이었다면 얼마나 빠졌을지",
    "VaR 검증": "VaR 가 실제로 맞았는지 과거로 채점 (백테스트 · Kupiec 검정)",
    "1년 시뮬레이션": "과거 하루 수익률을 무작위로 다시 뽑아 1년 뒤를 1,000번 시뮬레이션",
}


def _cached(name: str, out: PortfolioOutput, fn):
    """분석 결과 하나당 한 번만 계산 (같은 결과에서 보기를 바꿔도 다시 계산하지 않음)"""
    cache = st.session_state.setdefault("pf_cache", {})
    key = (id(out), name)
    if key not in cache:
        cache.clear() if len(cache) > 20 else None
        cache[key] = fn()
    return cache[key]


def _apply_weights(weights: pd.Series):
    """추천 비중을 구성 표에 넣고 바로 다시 분석 (콜백이라 화면 그리기 전에 실행)"""
    ss = st.session_state
    ss["pf_base"] = pd.DataFrame({"종목": list(weights.index), "비중(%)": [round(float(w) * 100, 1) for w in weights]})
    ss.pop("pf_last", None)
    ss["pf_ver"] = ss.get("pf_ver", 0) + 1
    ss["pf_autorun"] = True
    ss["pf_view"] = "대시보드"


def _view_optimize(out: PortfolioOutput):
    data = _cached("frontier", out, lambda: efficient_frontier(out.asset_returns, out.assets["비중"]))
    table = _cached("compare", out, lambda: compare_portfolios(out.asset_returns, data["special"], out.initial_value))
    section_title("효율적 투자선", right="점 하나 = 무작위 비중 조합 · 색이 밝을수록 샤프지수 높음")
    st.plotly_chart(charts.frontier_chart(data["cloud"], data["special"]), width="stretch", config={"displayModeBar": False})
    section_title("포트폴리오 비교", right="실제 과거 수익률로 다시 계산 · VaR · ES 는 1일 95%")
    view = pd.DataFrame({
        "포트폴리오": table.index,
        "연수익률": table["CAGR"].map(lambda v: f"{v * 100:+.2f}%"),
        "연변동성": table["연변동성"].map(lambda v: f"{v * 100:.2f}%"),
        "샤프지수": table["샤프지수"].map(lambda v: f"{v:.2f}"),
        "최대 낙폭": table["MDD"].map(lambda v: f"{v * 100:.2f}%"),
        "VaR 95%": table["VaR 95%"].map(lambda v: f"{v * 100:.2f}%"),
        "ES 95%": table["ES 95%"].map(lambda v: f"{v * 100:.2f}%"),
    })
    st.dataframe(view, hide_index=True, width="stretch")
    section_title("포트폴리오별 비중")
    st.plotly_chart(charts.weights_compare_chart(data["special"]), width="stretch", config={"displayModeBar": False})
    section_title("이 비중으로 다시 분석", right="구성 표가 바뀌고 대시보드가 다시 계산돼요")
    # 표에 다시 넣을 땐 검색이 다시 되는 글자로: 미국은 티커(AAPL), 한국 · 코인은 이름(삼성전자 · 비트코인)
    typed = {a: (out.assets.at[a, "티커"] if "티커" in out.assets.columns and out.assets.at[a, "시장"] == "미국" else a)
             for a in out.assets.index} if "시장" in out.assets.columns else {}
    c1, c2, c3 = st.columns(3)
    for col, name in zip((c1, c2, c3), ("최소 분산", "최대 샤프", "위험 균형")):
        w = data["special"][name]["weights"]
        w = w.rename(index=lambda a: typed.get(a, a))
        col.button(f"{name} 적용", key=f"pf_apply_{name}", on_click=_apply_weights, args=(w,), width="stretch")
    st.caption("최소 분산: 가장 덜 흔들리는 조합 · 최대 샤프: 위험 대비 수익이 가장 높았던 조합 · 위험 균형: 모든 종목이 위험을 똑같이 나눠 가짐. "
               "모두 공매도 없이(비중 ≥ 0) 과거 데이터로 찾은 값이라, 미래에도 최적이라는 보장은 없어요.")


def _view_stress(out: PortfolioOutput):
    df = _cached("stress", out, lambda: stress_tests(out.asset_returns, out.assets["비중"]))
    if df.empty:
        empty_state("계산할 시나리오가 없어요", "측정 기간을 늘려 보세요.")
        return
    worst = df.loc[df["포트폴리오"].idxmin()]
    v0 = out.summary["평가금액"]
    kpi_grid([
        {"label": "가장 큰 손실 시나리오", "value": _pct(worst["포트폴리오"], 1, True), "unit": "%", "key": True,
         "sub": f"{worst['시나리오']} · ≈ {_won(worst['포트폴리오'] * v0)}원", "meta": f"{worst['시작']} ~ {worst['끝']}"},
        {"label": "최악의 1일", "value": _pct(df.set_index("시나리오").loc["최악의 1일", "포트폴리오"], 2, True)
         if "최악의 1일" in set(df["시나리오"]) else "-", "unit": "%", "sub": "측정 기간 중 하루 최대 손실",
         "meta": f"VaR 95% 는 {_pct(out.summary['VaR95'])}%"},
        {"label": "과거 위기 시나리오", "value": str(int((df["종류"] == "과거 위기").sum())), "unit": "개",
         "sub": "측정 기간 안에 있는 위기만 계산", "meta": "기간을 늘리면 더 많은 위기가 들어와요"},
        {"label": "평가금액 기준", "value": _won(v0), "unit": "원", "sub": "손실 금액 계산에 쓴 금액", "meta": "현재 평가금액"},
    ])
    section_title("시나리오별 손익", right="그 구간에 지금 비중이었다면")
    st.plotly_chart(charts.stress_chart(df), width="stretch", config={"displayModeBar": False})
    section_title("종목별 손익", right="어떤 종목이 손실을 키웠는지")
    asset_cols = [c for c in df.columns if c not in ("시나리오", "종류", "시작", "끝", "일수", "포트폴리오")]
    view = df[["시나리오", "시작", "끝", "포트폴리오"] + asset_cols].copy()
    for c in ["포트폴리오"] + asset_cols:
        view[c] = view[c].map(lambda v: f"{v * 100:+.1f}%")
    st.dataframe(view, hide_index=True, width="stretch")
    st.caption("과거 위기 구간은 데이터가 70% 이상 있을 때만 계산해요. 2008 금융위기를 보려면 측정 시작을 2008년 이전으로 바꾸세요. "
               "(그 당시 상장되지 않은 종목이 있으면 겹치는 기간이 짧아져요)")


def _view_var_backtest(out: PortfolioOutput):
    bt = _cached("varbt", out, lambda: var_backtest(out.returns, 250, 0.95))
    if bt["n"] == 0:
        empty_state("VaR 를 검증하기엔 기간이 짧아요", bt["verdict"])
        return
    good = bt["pvalue"] >= 0.05
    kpi_grid([
        {"label": "VaR 초과 비율", "value": f"{bt['rate'] * 100:.2f}", "unit": "%", "key": not good,
         "sub": f"기대치 {bt['expected']:.0%} · {bt['breaches']}일 / {bt['n']:,}일", "meta": "1일 · 95% · 직전 250일 역사적 VaR"},
        {"label": "Kupiec 검정 p값", "value": f"{bt['pvalue']:.3f}", "unit": "",
         "sub": "0.05 이상이면 '모형이 적절' ", "meta": "초과 비율이 기대치와 다른 게 우연일 확률"},
        {"label": "판정", "value": "적절" if good else "재검토", "unit": "", "sub": bt["verdict"].split(" — ")[0],
         "meta": "Kupiec POF 검정 (유의수준 5%)"},
        {"label": "검증 기간", "value": f"{bt['n']:,}", "unit": "일",
         "sub": f"{bt['series'].index[0].date()} ~ {bt['series'].index[-1].date()}", "meta": "처음 250일은 VaR 계산용"},
    ])
    st.markdown(f"<div class='ds-sec-d' style='margin:12px 0 0'>{bt['verdict']}</div>", unsafe_allow_html=True)
    section_title("하루 수익률 vs VaR", right="빨간 점 = 그날 손실이 VaR 보다 컸던 날")
    st.plotly_chart(charts.var_backtest_chart(bt["series"], bt["level"]), width="stretch", config={"displayModeBar": False})
    st.caption("매일 '그날 전까지의 250일' 만 보고 VaR 를 재요 (그날 수익률은 쓰지 않음 → 미래 엿보기 없음). "
               "95% VaR 라면 100일 중 약 5일은 넘는 게 정상이에요. 너무 많이 넘으면 위험을 작게 재고 있다는 뜻이에요.")


def _view_simulation(out: PortfolioOutput):
    block = st.segmented_control("뽑는 방식", ["하루씩", "20일 묶음"], key="pf_mc_block",
                                 help="20일 묶음: 하락이 며칠씩 이어지는 현실의 특징을 더 잘 살려요") or "하루씩"
    b = 20 if block == "20일 묶음" else 1
    mc = _cached(f"mc{b}", out, lambda: monte_carlo(out.returns, n_sims=1000, horizon=252, block=b))
    v0 = out.summary["평가금액"]
    sc = mc["scenarios"]
    kpi_grid([
        {"label": "1년 뒤 손실 확률", "value": f"{mc['prob_loss'] * 100:.1f}", "unit": "%", "key": True,
         "sub": "1,000번 중 원금보다 줄어든 비율", "meta": f"252거래일 · {'블록' if b > 1 else '일별'} 부트스트랩"},
        {"label": "나쁜 경우 (하위 5%)", "value": _pct(sc["최악 (하위 5%)"], 1, True), "unit": "%",
         "sub": f"≈ {_won(v0 * (1 + sc['최악 (하위 5%)']))}원", "meta": "20번 중 1번은 이보다 나쁨"},
        {"label": "중간 (50%)", "value": _pct(sc["중간 (50%)"], 1, True), "unit": "%",
         "sub": f"≈ {_won(v0 * (1 + sc['중간 (50%)']))}원", "meta": "가장 흔한 결과"},
        {"label": "좋은 경우 (상위 5%)", "value": _pct(sc["최선 (상위 5%)"], 1, True), "unit": "%",
         "sub": f"≈ {_won(v0 * (1 + sc['최선 (상위 5%)']))}원", "meta": "20번 중 1번은 이보다 좋음"},
    ])
    c1, c2 = st.columns(2)
    with c1:
        section_title("1년 경로 범위", right="진한 띠 25~75% · 옅은 띠 5~95%")
        st.plotly_chart(charts.mc_fan_chart(mc["bands"], mc["samples"]), width="stretch", config={"displayModeBar": False})
    with c2:
        section_title("1년 뒤 수익률 분포")
        st.plotly_chart(charts.mc_histogram_chart(mc["final"], sc), width="stretch", config={"displayModeBar": False})
    st.caption(f"시뮬레이션 최대 낙폭: 중간값 {_pct(mc['mdd_median'], 1)}% · 나쁜 5% {_pct(mc['mdd_worst5'], 1)}%. "
               "과거에 있었던 하루하루를 다시 섞은 결과라, 과거에 없던 충격은 반영되지 않아요.")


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

    ss.setdefault("pf_view", VIEWS[0])
    view = st.segmented_control("분석 보기", VIEWS, key="pf_view", label_visibility="collapsed") or VIEWS[0]
    st.markdown(f"<div class='ds-sec-d' style='margin:6px 0 4px'>{VIEW_DESC[view]}</div>", unsafe_allow_html=True)
    if view == "최적 비중":
        _view_optimize(out)
    elif view == "스트레스 테스트":
        _view_stress(out)
    elif view == "VaR 검증":
        _view_var_backtest(out)
    elif view == "1년 시뮬레이션":
        _view_simulation(out)
    else:
        _risk_kpis(out)
        _charts(out)
        _asset_table(out)
    _methodology()
