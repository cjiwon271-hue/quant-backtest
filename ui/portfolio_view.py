"""
ui/portfolio_view.py : '내 자산' 화면 — 내 종목 · 비중의 위험 대시보드
==========================================================================
화면 구성 (결과가 있으면 위에서 아래로)
  ① 주인공 숫자  : 평가금액 + 누적 손익 배지 + 측정 기간
  ② 결론 한 줄   : "하루에 ○○만 원 넘게 잃을 확률은 5%예요" (VaR 95%)
  ③ 구성 · 기간 바꾸기 (접는 상자) : 종목 · 비중(%) 표 + 기간 + 투자 금액 → [위험 분석하기]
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

from data.realtime import get_option_chain, get_option_expirations, get_quote, search_symbols
from services.error_log import log_error
from services.portfolio import Holding, PortfolioOutput, run_portfolio
from services.portfolio_lab import (
    compare_portfolios, efficient_frontier, holdings_from_text, holdings_to_text, stress_tests, var_backtest,
)
from services import options as opt
from services.risk import monte_carlo
from services.runner import RunnerError
from ui import charts, linecharts
from ui import theme as T
from ui.components import (
    avatar, list_rows, badge, banner, change_badge, data_table, empty_state, error_state, hero, kpi_grid, page_header, section_title, skeleton,
)

EXAMPLE = pd.DataFrame({"종목": ["삼성전자", "SK하이닉스", "AAPL", "NVDA", "비트코인"], "비중(%)": [30.0, 15.0, 25.0, 15.0, 15.0]})


def _pct(v, digits=2, signed=False):
    if v is None or not math.isfinite(v):
        return "-"
    return f"{v * 100:+.{digits}f}" if signed else f"{v * 100:.{digits}f}"


def _won(v):
    if v is None or not math.isfinite(v):
        return "-"
    return f"{v:,.0f}"


# ---------------------------------------------------------------------------
# 구성 입력: 종목 한 줄마다 [종목 이름 | 비중 % | 빼기] (표 위젯 대신 앱처럼)
# ---------------------------------------------------------------------------
def _base_rows() -> list[dict]:
    """처음 줄들: '이 비중 적용'으로 바뀐 구성 → 주소(?pf=)에 저장된 구성 → 예시 순서"""
    ss = st.session_state
    if "pf_base" not in ss:
        saved = holdings_from_text(st.query_params.get("pf"))
        if saved is not None:
            ss["pf_base"] = saved
    base = ss.get("pf_base", EXAMPLE)
    return [{"name": "" if pd.isna(r["종목"]) else str(r["종목"]), "w": float(r["비중(%)"]) if pd.notna(r["비중(%)"]) else 0.0}
            for _, r in base.iterrows()]


def _rows() -> list[dict]:
    """지금 줄 목록 [{id, name, w}] — 다른 화면에 갔다 와도 그대로 (id 는 줄을 빼도 다른 줄 입력칸이 섞이지 않게)"""
    ss = st.session_state
    if "pf_rows" not in ss or ss.get("_pf_rows_ver") != ss.get("pf_ver", 0):
        ss["pf_rows"] = []
        for r in _base_rows():
            ss["pf_next_id"] = ss.get("pf_next_id", 0) + 1
            ss["pf_rows"].append({"id": ss["pf_next_id"], **r})
        ss["_pf_rows_ver"] = ss.get("pf_ver", 0)
    return ss["pf_rows"]


def _sync_rows():
    """입력칸 값 → 줄 목록 (콜백보다 먼저 불러서 최신 값 기준으로 더하기 · 빼기)"""
    ss = st.session_state
    for r in ss.get("pf_rows", []):
        if f"pf_n_{r['id']}" in ss:
            r["name"] = ss[f"pf_n_{r['id']}"]
        if f"pf_w_{r['id']}" in ss:
            r["w"] = float(ss[f"pf_w_{r['id']}"] or 0)


def _add_row():
    ss = st.session_state
    _sync_rows()
    left = max(0.0, 100.0 - sum(r["w"] for r in ss["pf_rows"]))
    ss["pf_next_id"] = ss.get("pf_next_id", 0) + 1
    ss["pf_rows"].append({"id": ss["pf_next_id"], "name": "", "w": round(left, 1)})


def _remove_row(row_id: int):
    ss = st.session_state
    _sync_rows()
    ss["pf_rows"] = [r for r in ss["pf_rows"] if r["id"] != row_id]


def _split_equal():
    ss = st.session_state
    _sync_rows()
    rows = [r for r in ss["pf_rows"] if r["name"].strip()]
    if not rows:
        return
    each = round(100.0 / len(rows), 1)
    for r in ss["pf_rows"]:
        r["w"] = each if r["name"].strip() else 0.0
        ss[f"pf_w_{r['id']}"] = r["w"]


def _reset_example():
    ss = st.session_state
    ss["pf_base"] = EXAMPLE.copy()
    ss["pf_ver"] = ss.get("pf_ver", 0) + 1


def _inputs() -> tuple[list[Holding], date, date, float, bool, bool]:
    """구성 입력 칸. 돌려주는 값: (종목들, 시작일, 종료일, 투자금액, 실행 눌림, 예시 그대로인지)"""
    ss = st.session_state
    rows = _rows()
    st.markdown("<div class='pf-head'><span>종목</span><span>비중 %</span><span></span></div>", unsafe_allow_html=True)
    with st.container(key="pf_rowsbox"):
        for r in rows:
            nk, wk = f"pf_n_{r['id']}", f"pf_w_{r['id']}"
            if nk not in ss:
                ss[nk] = r["name"]
            if wk not in ss:
                ss[wk] = float(r["w"])
            with st.container(key=f"pfrow_{r['id']}"):
                r["name"] = st.text_input("종목", key=nk, placeholder="삼성전자 · AAPL · 비트코인", label_visibility="collapsed")
                r["w"] = float(st.number_input("비중 (%)", key=wk, min_value=0.0, max_value=100.0, step=5.0, format="%.1f",
                                               label_visibility="collapsed") or 0)
                st.button("빼기", key=f"pf_del_{r['id']}", on_click=_remove_row, args=(r["id"],), type="tertiary",
                          help="이 종목 빼기")
    edited = pd.DataFrame({"종목": [r["name"] for r in rows], "비중(%)": [r["w"] for r in rows]})
    filled = edited[edited["종목"].str.strip() != ""]
    total = float(filled["비중(%)"].sum())
    is_example = filled.reset_index(drop=True).equals(EXAMPLE)

    # 입력하는 동안 비중을 한 줄 막대로 미리 보기
    if total > 0:
        series = T.SERIES
        bar = "".join(f"<i style='flex:{w:.4f};background:{series[i % len(series)]}'></i>"
                      for i, w in enumerate(filled["비중(%)"]) if w > 0)
        ok = abs(total - 100) < 0.05
        note = "딱 맞아요" if ok else "분석할 때 같은 비율로 100%에 맞춰요"
        st.markdown(f"<div class='pf-bar pf-bar-in'>{bar}</div><p class='pf-sum'><b class='{'ok' if ok else 'warn'}'>합계 {total:g}%</b>"
                    f" · {note}{' · 지금은 예시 구성이에요' if is_example else ''}</p>", unsafe_allow_html=True)
    with st.container(key="pf_tools"):
        st.button("종목 추가하기", key="pf_add", on_click=_add_row)
        st.button("똑같이 나누기", key="pf_equal", on_click=_split_equal, type="tertiary")
        st.button("예시로 되돌리기", key="pf_reset", on_click=_reset_example, type="tertiary")

    ss.setdefault("pf_start", date.today() - timedelta(days=365 * 3))
    ss.setdefault("pf_end", date.today())
    ss.setdefault("pf_amount", 10_000_000)
    c1, c2 = st.columns(2)
    start = c1.date_input("측정 시작", key="pf_start", min_value=date(2000, 1, 1), max_value=date.today())
    end = c2.date_input("측정 종료", key="pf_end", min_value=date(2000, 1, 1), max_value=date.today())
    amount = st.number_input("투자 금액 (원)", key="pf_amount", min_value=100_000, step=1_000_000, format="%d",
                             help="위험을 원 단위 금액으로도 보여주는 데 써요")
    clicked = st.button("위험 분석하기", key="pf_run", type="primary", width="stretch")
    clicked = clicked or ss.pop("pf_autorun", False)          # '이 비중 적용' 버튼으로 온 경우 바로 다시 분석
    if clicked:
        st.query_params["pf"] = holdings_to_text(filled)      # 구성을 주소에 저장 → 즐겨찾기하면 다음에도 그대로
    holdings = [Holding(str(r["종목"]), r["비중(%)"]) for _, r in filled.iterrows()]
    return holdings, start, end, float(amount), clicked, is_example


def _overview(out: PortfolioOutput, is_example: bool):
    """주인공 숫자(평가금액) + 결론 한 줄"""
    s = out.summary
    pnl = s["평가금액"] - out.initial_value
    tag = badge("예시 구성", "demo") if is_example else ""
    hero(f"내 자산{tag}", _won(s["평가금액"]), "원", change=pnl,
         change_text=f"{'+' if pnl >= 0 else ''}{_won(pnl)}원 ({_pct(s['누적수익률'], 2, True)}%)",
         meta=f"{out.period[0]:%Y.%m.%d} ~ {out.period[1]:%Y.%m.%d} · {out.n_days:,}거래일")
    loss = s["VaR95"] * s["평가금액"]
    banner(f"하루에 <b>{_man(loss)}</b> 넘게 잃을 확률은 5%예요", tone="down", icon="shield",
           sub=f"그런 날엔 평균 {_man(s['ES95'] * s['평가금액'])}을 잃었어요 · 시작 금액 {_man(out.initial_value)}")


def _man(won: float) -> str:
    """금액을 읽기 쉽게: 289,543 → '29만 원', 12,345,678 → '1,235만 원'"""
    if won is None or not math.isfinite(won):
        return "-"
    if abs(won) >= 1e8:
        return f"{won / 1e8:,.1f}억 원"
    if abs(won) >= 1e4:
        return f"{won / 1e4:,.0f}만 원"
    return f"{won:,.0f}원"


def _risk_kpis(out: PortfolioOutput):
    s, v0 = out.summary, out.summary["평가금액"]
    period = f"{out.period[0]}~{out.period[1]} · n={out.n_days:,}"
    section_title("핵심 위험 지표", right="VaR · ES 는 하루 기준")
    kpi_grid([
        {"label": "VaR 95%", "value": _pct(s["VaR95"]), "unit": "%", "key": True,
         "sub": f"≈ {_man(s['VaR95'] * v0)}", "meta": f"하루 최대 예상 손실 · 역사적 방식 · {period}"},
        {"label": "ES 95%", "value": _pct(s["ES95"]), "unit": "%",
         "sub": f"≈ {_man(s['ES95'] * v0)}", "meta": "나쁜 5% 날의 평균 손실 (CVaR)"},
        {"label": "연변동성", "value": _pct(s["연변동성"]), "unit": "%",
         "sub": "1년 흔들림 폭", "meta": "일간 표준편차 × √252"},
        {"label": "최대 낙폭", "value": _pct(s["MDD"]), "unit": "%",
         "sub": "고점 대비 최대 하락", "meta": "MDD · 측정 기간 전체"},
    ])


CHARTS = ["자산 추이", "낙폭", "수익률 분포", "VaR 비교"]


def _composition(out: PortfolioOutput):
    """구성: 한 줄 비중 막대 + 종목 목록 (비중 · 위험 기여 · 연수익률)"""
    a = out.assets.sort_values("비중", ascending=False)
    series = T.SERIES
    bar = "".join(f"<i style='flex:{w:.4f};background:{series[i % len(series)]}'></i>" for i, w in enumerate(a["비중"]))
    rows = []
    for i, (name, r) in enumerate(a.iterrows()):
        risk = r["위험 기여도"]
        heavy = math.isfinite(risk) and risk > r["비중"] + 0.05
        risk_txt = f"위험 기여 {risk * 100:.0f}%" if math.isfinite(risk) else "위험 기여 -"
        rows.append({
            "name": name, "lead": avatar(name, color=series[i % len(series)]),
            "sub": f"{r['시장']} · " + (f"<span style='color:var(--warn)'>{risk_txt}</span>" if heavy else risk_txt),
            "value": f"{r['비중'] * 100:.1f}%",
            "change": r["연수익률(CAGR)"] if math.isfinite(r["연수익률(CAGR)"]) else None,
            "change_text": f"연 {r['연수익률(CAGR)'] * 100:+.1f}%" if math.isfinite(r["연수익률(CAGR)"]) else "-",
        })
    section_title("구성", right=f"{len(a)}개 종목 · 노란 글자 = 비중보다 위험이 큰 종목")
    st.markdown(f"<div class='pf-bar'>{bar}</div>", unsafe_allow_html=True)
    list_rows(rows, "pfcomp")


def _charts(out: PortfolioOutput):
    """차트는 한 번에 하나만 (고르면 바뀜) — 화면이 덜 복잡하게"""
    s = out.summary
    section_title("차트")
    st.session_state.setdefault("pf_chart", CHARTS[0])
    which = st.segmented_control("차트", CHARTS, key="pf_chart", label_visibility="collapsed") or CHARTS[0]
    if which == "낙폭":
        linecharts.portfolio_drawdown(out.drawdown)
        note = "고점에서 얼마나 내려와 있었는지예요. 가장 깊은 곳이 최대 낙폭이에요."
    elif which == "수익률 분포":
        st.plotly_chart(charts.return_histogram(out.returns, s["VaR95"], s["ES95"], s["VaR99"]), width="stretch",
                        config={"displayModeBar": False})
        note = "하루 수익률을 모아 본 그림이에요. 진한 막대가 VaR 보다 나빴던 날이에요."
    elif which == "VaR 비교":
        st.plotly_chart(charts.var_comparison_chart(out.var_table), width="stretch", config={"displayModeBar": False})
        note = "신뢰수준(95 · 99%)과 계산 방식(과거 · 정규분포 · ES)에 따라 위험이 얼마나 달라지는지예요."
    else:
        linecharts.portfolio_value(out.value, out.initial_value)
        note = "시작 금액이 어떻게 바뀌었는지예요. 점선이 시작 금액이에요. 버튼이나 두 손가락으로 확대해요."
    st.caption(note)


def _asset_table(out: PortfolioOutput):
    a = out.assets
    view = pd.DataFrame({
        "종목": a.index, "시장": a["시장"],
        "비중": a["비중"].map(lambda v: f"{v * 100:.1f}%"),
        "위험 기여도": a["위험 기여도"].map(lambda v: f"{v * 100:.1f}%" if math.isfinite(v) else "-"),
        "연수익률": a["연수익률(CAGR)"].map(lambda v: f"{v * 100:+.2f}%" if math.isfinite(v) else "-"),
        "연변동성": a["연변동성"].map(lambda v: f"{v * 100:.2f}%" if math.isfinite(v) else "-"),
        "1일 VaR 95%": a["1일 VaR 95%"].map(lambda v: f"{v * 100:.2f}%" if math.isfinite(v) else "-"),
        "상관계수": a["포트폴리오와 상관"].map(lambda v: f"{v:.2f}" if math.isfinite(v) else "-"),
    })
    with st.expander("종목별 상세 지표 보기"):
        data_table(view, title_col="종목", align_left=("시장",))
        st.plotly_chart(charts.allocation_chart(out.assets["비중"], out.assets["위험 기여도"]), width="stretch",
                        config={"displayModeBar": False})
        st.caption("위험 기여도가 비중보다 크면, 비중에 비해 포트폴리오를 더 많이 흔드는 종목이에요.")


# ---------------------------------------------------------------------------
# 고급 분석 보기 (계산: services/portfolio_lab.py)
# ---------------------------------------------------------------------------
VIEWS = ["요약", "최적 비중", "위기 테스트", "VaR 검증", "1년 전망", "옵션 헤지"]
OLD_VIEWS = {"대시보드": "요약", "스트레스 테스트": "위기 테스트", "1년 시뮬레이션": "1년 전망"}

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
    ss["pf_ver"] = ss.get("pf_ver", 0) + 1
    ss["pf_autorun"] = True
    ss["pf_view"] = "요약"


def _view_optimize(out: PortfolioOutput):
    data = _cached("frontier", out, lambda: efficient_frontier(out.asset_returns, out.assets["비중"]))
    table = _cached("compare", out, lambda: compare_portfolios(out.asset_returns, data["special"], out.initial_value))
    section_title("효율적 투자선", right="점 하나 = 무작위 비중 조합")
    st.plotly_chart(charts.frontier_chart(data["cloud"], data["special"]), width="stretch", config={"displayModeBar": False})
    section_title("포트폴리오 비교", right="과거 수익률로 다시 계산")
    view = pd.DataFrame({
        "포트폴리오": table.index,
        "연수익률": table["CAGR"].map(lambda v: f"{v * 100:+.2f}%"),
        "연변동성": table["연변동성"].map(lambda v: f"{v * 100:.2f}%"),
        "샤프지수": table["샤프지수"].map(lambda v: f"{v:.2f}"),
        "최대 낙폭": table["MDD"].map(lambda v: f"{v * 100:.2f}%"),
        "VaR 95%": table["VaR 95%"].map(lambda v: f"{v * 100:.2f}%"),
        "ES 95%": table["ES 95%"].map(lambda v: f"{v * 100:.2f}%"),
    })
    data_table(view, title_col="포트폴리오")
    section_title("포트폴리오별 비중")
    st.plotly_chart(charts.weights_compare_chart(data["special"]), width="stretch", config={"displayModeBar": False})
    section_title("이 비중으로 다시 분석하기")
    # 표에 다시 넣을 땐 검색이 다시 되는 글자로: 미국은 티커(AAPL), 한국 · 코인은 이름(삼성전자 · 비트코인)
    typed = {a: (out.assets.at[a, "티커"] if "티커" in out.assets.columns and out.assets.at[a, "시장"] == "미국" else a)
             for a in out.assets.index} if "시장" in out.assets.columns else {}
    c1, c2, c3 = st.columns(3)
    for col, name in zip((c1, c2, c3), ("최소 분산", "최대 샤프", "위험 균형")):
        w = data["special"][name]["weights"]
        w = w.rename(index=lambda a: typed.get(a, a))
        col.button(f"{name} 적용하기", key=f"pf_apply_{name}", on_click=_apply_weights, args=(w,), width="stretch")
    st.caption("최소 분산은 가장 덜 흔들리는 조합, 최대 샤프는 위험 대비 수익이 가장 좋았던 조합, 위험 균형은 위험을 똑같이 나눈 조합이에요. "
               "과거 데이터로 찾은 값이라 미래에도 최적이라는 보장은 없어요.")


def _view_stress(out: PortfolioOutput):
    df = _cached("stress", out, lambda: stress_tests(out.asset_returns, out.assets["비중"]))
    if df.empty:
        empty_state("계산할 시나리오가 없어요", "측정 기간을 늘려 보세요.")
        return
    worst = df.loc[df["포트폴리오"].idxmin()]
    v0 = out.summary["평가금액"]
    kpi_grid([
        {"label": "가장 큰 손실 시나리오", "value": _pct(worst["포트폴리오"], 1, True), "unit": "%", "key": True,
         "sub": f"{str(worst['시나리오']).split(' (')[0]} · {_man(abs(worst['포트폴리오'] * v0))} 손실", "meta": f"{worst['시작']} ~ {worst['끝']}"},
        {"label": "최악의 1일", "value": _pct(df.set_index("시나리오").loc["최악의 1일", "포트폴리오"], 2, True)
         if "최악의 1일" in set(df["시나리오"]) else "-", "unit": "%", "sub": "하루 최대 손실",
         "meta": f"VaR 95% 는 {_pct(out.summary['VaR95'])}%"},
        {"label": "과거 위기 시나리오", "value": str(int((df["종류"] == "과거 위기").sum())), "unit": "개",
         "sub": "기간 안의 위기만", "meta": "기간을 늘리면 더 많은 위기가 들어와요"},
        {"label": "평가금액 기준", "value": _man(v0).replace(" 원", ""), "unit": "원", "sub": "손실 금액의 기준", "meta": "현재 평가금액"},
    ])
    section_title("시나리오별 손익", right="그 구간에 지금 비중이었다면")
    st.plotly_chart(charts.stress_chart(df), width="stretch", config={"displayModeBar": False})
    section_title("종목별 손익", right="어떤 종목이 손실을 키웠는지")
    asset_cols = [c for c in df.columns if c not in ("시나리오", "종류", "시작", "끝", "일수", "포트폴리오")]
    view = df[["시나리오", "시작", "끝", "포트폴리오"] + asset_cols].copy()
    for c in ["포트폴리오"] + asset_cols:
        view[c] = view[c].map(lambda v: f"{v * 100:+.1f}%")
    data_table(view, title_col="시나리오", align_left=("시작", "끝"))
    st.caption("과거 위기는 데이터가 70% 이상 있을 때만 계산해요. 2008 금융위기를 보려면 측정 시작을 2008년 이전으로 바꿔 보세요.")


def _view_var_backtest(out: PortfolioOutput):
    bt = _cached("varbt", out, lambda: var_backtest(out.returns, 250, 0.95))
    if bt["n"] == 0:
        empty_state("VaR 를 검증하기엔 기간이 짧아요", bt["verdict"])
        return
    good = bt["pvalue"] >= 0.05
    kpi_grid([
        {"label": "VaR 초과 비율", "value": f"{bt['rate'] * 100:.2f}", "unit": "%", "key": not good,
         "sub": f"기대치 {bt['expected']:.0%} · {bt['breaches']}일 / {bt['n']:,}일", "meta": "1일 · 95% · 직전 250일 역사적 VaR"},
        {"label": "Kupiec p값", "value": f"{bt['pvalue']:.3f}", "unit": "",
         "sub": "0.05 이상이면 적절", "meta": "초과 비율이 기대치와 다른 게 우연일 확률"},
        {"label": "판정", "value": "적절" if good else "재검토", "unit": "", "sub": "Kupiec 검정 · 유의수준 5%",
         "meta": "Kupiec POF 검정"},
        {"label": "검증 기간", "value": f"{bt['n']:,}", "unit": "일",
         "sub": f"{bt['series'].index[0].date()} ~ {bt['series'].index[-1].date()}", "meta": "처음 250일은 VaR 계산용"},
    ])
    banner(bt["verdict"], tone="info" if good else "warn")
    section_title("하루 수익률과 VaR", right="진한 점 = VaR 보다 크게 잃은 날")
    st.plotly_chart(charts.var_backtest_chart(bt["series"], bt["level"]), width="stretch", config={"displayModeBar": False})
    st.caption("매일 그날 전까지의 250일만 보고 VaR 를 재요(미래 엿보기 없음). 95% VaR 라면 100일 중 약 5일은 넘는 게 정상이에요.")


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
         "sub": f"≈ {_man(v0 * (1 + sc['최악 (하위 5%)']))}", "meta": "20번 중 1번은 이보다 나쁨"},
        {"label": "중간 (50%)", "value": _pct(sc["중간 (50%)"], 1, True), "unit": "%",
         "sub": f"≈ {_man(v0 * (1 + sc['중간 (50%)']))}", "meta": "가장 흔한 결과"},
        {"label": "좋은 경우 (상위 5%)", "value": _pct(sc["최선 (상위 5%)"], 1, True), "unit": "%",
         "sub": f"≈ {_man(v0 * (1 + sc['최선 (상위 5%)']))}", "meta": "20번 중 1번은 이보다 좋음"},
    ])
    c1, c2 = st.columns(2)
    with c1:
        section_title("1년 경로 범위", right="진한 띠 25~75% · 옅은 띠 5~95%")
        st.plotly_chart(charts.mc_fan_chart(mc["bands"], mc["samples"]), width="stretch", config={"displayModeBar": False})
    with c2:
        section_title("1년 뒤 수익률 분포")
        st.plotly_chart(charts.mc_histogram_chart(mc["final"], sc), width="stretch", config={"displayModeBar": False})
    st.caption(f"시뮬레이션 최대 낙폭은 중간값 {_pct(mc['mdd_median'], 1)}%, 나쁜 5% {_pct(mc['mdd_worst5'], 1)}%예요. "
               "과거의 하루하루를 다시 섞은 결과라 과거에 없던 충격은 반영되지 않아요.")


def _hedge_quote(ticker: str, spot_usd: float, floor: float) -> dict | None:
    """한 종목의 보호 풋 견적 (약 1달 만기 · 현재가 × floor 행사가)"""
    exps = get_option_expirations(ticker)
    if not exps.ok:
        return {"error": exps.error}
    expiry = opt.pick_expiry(exps.data, 30, 14)
    chain_res = get_option_chain(ticker, expiry)
    if not chain_res.ok:
        return {"error": chain_res.error}
    T = opt.year_fraction(expiry)
    chain = opt.clean_chain(*chain_res.data, spot_usd, T)
    quote = opt.protective_put(chain, spot_usd, floor)
    if quote is None:
        return {"error": "풋 가격이 비어 있어요."}
    return {**quote, "expiry": expiry, "days": opt.days_left(expiry)}


def _view_hedge(out: PortfolioOutput):
    """보호 풋: 미국 종목마다 '이 아래로는 안 잃게' 보험료가 얼마인지"""
    a = out.assets
    us = a[a["시장"] == "미국"]
    st.session_state.setdefault("pf_hedge_floor", "−5% 아래 보호")
    floor_label = st.segmented_control("보험 시작 지점", ["−5% 아래 보호", "−10% 아래 보호"], key="pf_hedge_floor",
                                       label_visibility="collapsed") or "−5% 아래 보호"
    floor = 0.90 if floor_label.startswith("−10") else 0.95
    if us.empty:
        empty_state("미국 종목이 없어서 옵션 헤지를 계산할 수 없어요",
                    "무료 옵션 데이터는 미국 주식 · ETF 만 있어요. 구성에 AAPL · SPY 같은 종목을 넣어 보세요.", icon="shield")
        return
    v0 = out.summary["평가금액"]
    rows, total_cost, covered = [], 0.0, 0.0
    for name, r in us.iterrows():
        q = get_quote(r["티커"])
        if not q.ok:
            rows.append({"종목": name, "보험료": "-", "만기": "-", "행사가": "-", "현재가": "-", "최악 손실": "-", "비고": "현재가 없음"})
            continue
        spot = q.data.price
        h = _cached(f"hedge_{r['티커']}_{floor}", out, lambda t=r["티커"], s=spot: _hedge_quote(t, s, floor))
        if not h or "error" in h:
            rows.append({"종목": name, "보험료": "-", "만기": "-", "행사가": "-", "현재가": "-", "최악 손실": "-",
                         "비고": (h or {}).get("error", "옵션 없음")[:40]})
            continue
        position = v0 * r["비중"]
        cost = position * h["cost_pct"]
        total_cost += cost
        covered += r["비중"]
        rows.append({"종목": name, "보험료": f"{h['cost_pct']:.2%} · {_man(cost)}", "만기": f"{h['days']}일 뒤",
                     "행사가": f"${h['strike']:g}", "현재가": f"${spot:,.2f}", "최악 손실": f"{h['max_loss']:+.1%}",
                     "비고": f"IV {h['iv']:.0%}" if math.isfinite(h["iv"]) else ""})
    if covered > 0:
        banner(f"미국 종목을 한 달간 −{int(round((1 - floor) * 100))}% 아래로 지키려면 <b>{_man(total_cost)}</b>이 들어요",
               tone="info", icon="shield",
               sub=f"평가금액의 {total_cost / v0:.2%} · 보호되는 비중 {covered:.0%} (국내 · 코인은 옵션 데이터가 없어요)")
        kpi_grid([
            {"label": "보험료 합계", "value": _man(total_cost).replace(" 원", ""), "unit": "원", "sub": f"평가금액의 {total_cost / v0:.2%}",
             "meta": "약 1달 만기 풋 중간가 기준"},
            {"label": "보호되는 비중", "value": f"{covered * 100:.0f}", "unit": "%", "sub": "미국 종목 비중", "meta": "나머지는 보호 안 됨"},
            {"label": "1일 VaR 95%", "value": _pct(out.summary["VaR95"]), "unit": "%", "key": True,
             "sub": f"≈ {_man(out.summary['VaR95'] * v0)}", "meta": "헤지 전 하루 위험"},
        ])
    section_title("종목별 보험료", right="보호 풋 = 정한 가격에 팔 수 있는 권리")
    data_table(pd.DataFrame(rows), title_col="종목", align_left=("비고",))
    st.caption("보험료는 원화 평가금액 × 풋 가격 비율로 어림했어요(환율 변화 제외). 최악 손실 = 행사가까지 하락 + 보험료. "
               "야후 무료 옵션 데이터라 15분 이상 늦고, 실제 거래 가격과 다를 수 있어요.")


def _methodology():
    with st.expander("측정 방법과 지표 뜻 보기"):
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
    ss = st.session_state
    top = st.container()                                     # 결과가 있으면 맨 위에 주인공 숫자 · 결론 (계산 뒤에 채움)
    has_result = "pf_result" in ss and "pf_error" not in ss
    with st.expander("구성 · 기간 바꾸기" if has_result else "종목과 비중 입력하기", expanded=not has_result):
        holdings, start, end, amount, clicked, is_example = _inputs()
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

    if "pf_error" in ss or "pf_result" not in ss:
        with top:
            page_header("내 자산", "종목과 비중을 넣으면 하루에 얼마까지 잃을 수 있는지 알려 드려요.")
        if "pf_error" in ss:
            error_state("위험 분석을 하지 못했어요", ss["pf_error"])
        else:
            empty_state("위험 분석하기를 누르면 결과가 여기에 나와요", "예시 구성으로 먼저 눌러 봐도 돼요.", icon="shield")
        _methodology()
        return

    out, was_example = ss["pf_result"]
    with top:
        _overview(out, was_example)
    for message in out.warnings:
        st.caption(f"참고 · {message}")

    if ss.get("pf_view") in OLD_VIEWS:
        ss["pf_view"] = OLD_VIEWS[ss["pf_view"]]
    if ss.get("pf_view") not in VIEWS:
        ss["pf_view"] = ss.get("_pf_last_view", VIEWS[0])
    view = st.pills("분석 보기", VIEWS, key="pf_view", label_visibility="collapsed") or VIEWS[0]
    ss["_pf_last_view"] = view
    if view == "최적 비중":
        _view_optimize(out)
    elif view == "위기 테스트":
        _view_stress(out)
    elif view == "VaR 검증":
        _view_var_backtest(out)
    elif view == "1년 전망":
        _view_simulation(out)
    elif view == "옵션 헤지":
        _view_hedge(out)
    else:
        _risk_kpis(out)
        _composition(out)
        _charts(out)
        _asset_table(out)
    _methodology()
