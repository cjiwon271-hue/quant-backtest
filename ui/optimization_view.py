"""
ui/optimization_view.py : '🎯 최적화' 탭 화면
==========================================================================
분석 방법 3가지 (탭 안에서 골라서 실행)
  ① 학습/검증 분리 : 그리드 서치 히트맵 + 학습 최적값이 검증 구간에서도 통하는지 (ui/validation_view.py)
  ② 워크포워드     : 일정 기간마다 다시 최적화하며 앞으로 굴려 가는 방식
  ③ 시장 비교      : 같은 전략의 최적 파라미터가 나스닥과 코스피에서 어떻게 다른지

세 가지 모두 사이드바의 종목 · 기간 · 전략 · 거래비용 · 보수적 체결 설정을 그대로 사용합니다.
"""

import math
import traceback

import numpy as np
import pandas as pd
import streamlit as st

import config
from services.error_log import log_error
from services.optimization import (
    MarketCompareOutput, WalkForwardOutput, run_market_compare, run_walk_forward,
)
from services.runner import BacktestSettings, RunnerError
from services.validation import GRIDS, OPTIMIZE_METRICS
from ui import charts
from ui.validation_view import render_validation_tab

MODES = ["① 학습/검증 분리", "② 워크포워드", "③ 시장 비교 (나스닥 vs 코스피)"]

# 결과 해석 방법 (화면에 짧게 안내)
GUIDES = {
    MODES[0]: "🗺️ 히트맵에서 **초록이 넓게** 퍼져 있으면 견고한 전략이에요. **학습 → 검증** 성과가 크게 떨어지면 과최적화를 의심하세요.",
    MODES[1]: "🔁 **워크포워드 곡선**이 실제로 따라 할 수 있는 성과예요. '사후 최적'과의 차이가 작을수록, **효율이 50% 이상**일수록 믿을 만해요.",
    MODES[2]: "🌏 두 시장의 **최적값이 비슷하고 히트맵 모양이 닮았으면** 전략이 시장을 가리지 않아요. 다르면 시장별로 숫자를 따로 정해야 해요.",
}


def _fmt(value, kind="ratio") -> str:
    """숫자 → 보기 좋은 글자"""
    if isinstance(value, str):
        return value
    if value is None or not math.isfinite(value):
        return "-"
    # -0.00 처럼 보이는 '마이너스 0' 방지: 화면에 보이는 자릿수로 반올림한 뒤 0.0 을 더함
    value = round(value, 4 if kind == "pct" else 2) + 0.0
    if kind == "pct":
        return f"{value * 100:+.2f}%"
    if kind == "count":
        return f"{int(value):,}회"
    return f"{value:.2f}"


def _run_safely(state_key: str, error_key: str, func, *args):
    """계산을 실행하고 결과나 오류 메시지를 세션 상태에 저장"""
    try:
        with st.spinner("여러 파라미터 조합을 시험하는 중... (몇 초 걸려요)"):
            st.session_state[state_key] = func(*args)
            st.session_state.pop(error_key, None)
    except RunnerError as error:
        st.session_state[error_key] = str(error)
        st.session_state.pop(state_key, None)
    except Exception:
        log_error(traceback.format_exc())
        st.session_state[error_key] = "예상하지 못한 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)"
        st.session_state.pop(state_key, None)


def _show_state(state_key: str, error_key: str, empty_text: str):
    """오류 또는 '아직 실행 전' 안내를 보여 주고, 결과가 있으면 돌려줌"""
    if error_key in st.session_state:
        st.error(f"😥 {st.session_state[error_key]}")
        return None
    result = st.session_state.get(state_key)
    if result is None:
        st.info(empty_text)
    return result


# ---------------------------------------------------------------------------
# ② 워크포워드
# ---------------------------------------------------------------------------
def _render_walk_forward(settings: BacktestSettings | None):
    st.markdown(
        "**학습 N년 → 실전 M개월**을 한 칸씩 앞으로 밀며 반복해요. 매번 **그 시점까지의 과거로만** 최적 파라미터를 "
        "다시 고르고, 다음 M개월에 적용해요. 실전 구간을 이어 붙인 곡선이 '실제로 따라 했다면'의 성과예요."
    )
    c1, c2, c3, c4 = st.columns([1.3, 1.3, 1.6, 1.2])
    train_years = c1.selectbox("학습 기간", [1, 2, 3, 5], index=2, key="wf_train", format_func=lambda y: f"{y}년")
    test_months = c2.selectbox("실전 기간 (재최적화 주기)", [3, 6, 12], index=1, key="wf_test",
                               format_func=lambda m: f"{m}개월")
    metric_name = c3.selectbox("최고 조합을 고르는 기준", list(OPTIMIZE_METRICS), key="wf_metric")
    c4.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c4.button("🔁 워크포워드 실행", key="wf_btn", type="primary", width="stretch"):
        if settings is None:
            st.session_state["wf_error"] = "사이드바에서 종목을 먼저 입력해 주세요."
        else:
            _run_safely("wf_result", "wf_error", run_walk_forward, settings, train_years, test_months, metric_name)

    w: WalkForwardOutput = _show_state("wf_result", "wf_error", "👆 **🔁 워크포워드 실행**을 누르면 결과가 나와요.")
    if w is None:
        return
    if settings is not None and (settings != w.settings or metric_name != w.metric_name
                                 or (train_years, test_months) != (round(w.train_days / 252),
                                                                   round(w.test_days * 12 / 252))):
        st.info("🔄 설정이 바뀌었어요. **🔁 워크포워드 실행**을 다시 누르면 새 결과가 나와요.")

    st.caption(f"🔢 {len(w.folds)}회차  |  📚 학습 창 {w.train_days}거래일  |  🧪 실전 창 {w.test_days}거래일  |  "
               f"🎯 기준 {w.metric_name}  |  💸 거래비용 {w.settings.cost_rate * 100:.2f}%")
    for message in w.warnings:
        st.warning(message, icon="⚠️")

    names = list(w.metrics.columns)      # [워크포워드, 고정, 사후 최적, Buy & Hold]
    sharpe = w.metrics.loc["샤프지수"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("워크포워드 샤프지수", _fmt(sharpe[names[0]]), border=True,
              delta=None if not np.isfinite(sharpe[names[0]] - sharpe[names[3]])
              else f"{sharpe[names[0]] - sharpe[names[3]]:+.2f} vs B&H",
              help="매번 과거로만 다시 최적화하며 실제로 따라 했을 때의 성과")
    c2.metric("고정 (현재 설정)", _fmt(sharpe[names[1]]), border=True, help="처음부터 끝까지 사이드바 숫자를 그대로 쓴 경우")
    c3.metric("사후 최적 (반칙)", _fmt(sharpe[names[2]]), border=True,
              help="실전 구간 결과를 미리 보고 고른 숫자. 현실에선 불가능한 '천장'")
    c4.metric("워크포워드 효율", "-" if not np.isfinite(w.efficiency) else f"{w.efficiency:.0%}", border=True,
              help="실전 평균 성과 ÷ 학습 평균 성과. 50% 이상이면 양호")
    box = st.success if (np.isfinite(w.efficiency) and w.efficiency >= 0.5) else st.warning
    box(w.message)

    st.markdown("#### 📈 실전 구간 누적수익률")
    st.plotly_chart(charts.equity_chart(w.curves, names[0], names[3]), width="stretch")

    st.markdown("#### 🧭 회차마다 고른 파라미터")
    st.plotly_chart(charts.param_path_chart(w.param_path, w.x_label, w.y_label), width="stretch")

    st.markdown("#### 📋 성과 비교")
    kinds = {"누적수익률": "pct", "CAGR": "pct", "MDD": "pct", "샤프지수": "ratio", "총 거래 횟수": "count"}
    table = pd.DataFrame({c: [_fmt(w.metrics.loc[r, c], kinds[r]) for r in w.metrics.index] for c in names},
                         index=w.metrics.index)
    st.dataframe(table, width="stretch")

    with st.expander(f"📒 회차별 기록 ({len(w.folds)}회)"):
        view = w.folds.copy()
        for col in view.columns:
            if col.startswith(("학습 ", "실전 ")) and col not in ("학습 기간", "실전 기간"):
                view[col] = view[col].map(lambda v: _fmt(v, "pct") if col == "실전 수익률" else _fmt(v))
        st.dataframe(view, width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# ③ 시장 비교
# ---------------------------------------------------------------------------
def _render_market_compare(settings: BacktestSettings | None):
    st.markdown(
        "사이드바의 **전략**을 두 시장 **지수**에 똑같이 적용해, 각 시장에서 가장 좋은 파라미터가 무엇인지 비교해요. "
        "지수는 직접 살 수 없어서 ETF로 거래한다고 보고 각 시장의 기본 거래비용(미국 0.10%, 한국 0.25%)을 적용해요."
    )
    options = list(config.BENCHMARKS)
    c1, c2, c3, c4 = st.columns([1.3, 1.3, 1.6, 1.2])
    market_a = c1.selectbox("시장 A", options, index=options.index("나스닥 종합"), key="mc_a")
    market_b = c2.selectbox("시장 B", options, index=options.index("코스피"), key="mc_b")
    metric_name = c3.selectbox("최고 조합을 고르는 기준", list(OPTIMIZE_METRICS), key="mc_metric")
    c4.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c4.button("🌏 시장 비교 실행", key="mc_btn", type="primary", width="stretch"):
        if settings is None:
            st.session_state["mc_error"] = "사이드바 설정을 먼저 확인해 주세요."
        else:
            _run_safely("mc_result", "mc_error", run_market_compare, settings, market_a, market_b, metric_name)

    m: MarketCompareOutput = _show_state("mc_result", "mc_error", "👆 **🌏 시장 비교 실행**을 누르면 결과가 나와요.")
    if m is None:
        return
    if settings is not None and (settings.strategy != m.settings.strategy or settings.start != m.settings.start
                                 or settings.end != m.settings.end or [market_a, market_b] != m.markets
                                 or metric_name != m.metric_name):
        st.info("🔄 설정이 바뀌었어요. **🌏 시장 비교 실행**을 다시 누르면 새 결과가 나와요.")
    st.caption(f"📅 {m.settings.start} ~ {m.settings.end} 전체 기간으로 최적화  |  🎯 기준 {m.metric_name}  |  "
               f"🗺️ 히트맵 모양 유사도(순위 상관) {_fmt(m.landscape_corr)}")
    for message in m.warnings:
        st.warning(message, icon="⚠️")
    st.info(m.message)

    a, b = m.markets
    x_name = GRIDS[m.settings.strategy]["x"][0]
    y_name = GRIDS[m.settings.strategy].get("y", (None,))[0]
    fmt = ".1%" if m.metric_name == "CAGR" else ".2f"
    if y_name is None:
        series = {name: m.grids[name].iloc[0] for name in (a, b)}
        best = {name: m.best[name][x_name] for name in (a, b)}
        st.plotly_chart(charts.compare_bar_chart(series, m.x_label, m.metric_name, best), width="stretch")
    else:
        values = np.concatenate([m.grids[a].values.ravel(), m.grids[b].values.ravel()])
        values = values[np.isfinite(values)]
        bound = float(np.max(np.abs(values))) if values.size else 1.0
        current = (m.settings.param_dict[x_name], m.settings.param_dict[y_name])
        left, right = st.columns(2)
        for col, name in ((left, a), (right, b)):
            best = (m.best[name][x_name], m.best[name][y_name])
            col.plotly_chart(
                charts.heatmap_chart(m.grids[name], m.x_label, m.y_label, f"{name} {m.metric_name}",
                                     best, current, fmt, (-bound, bound), best_label="최적 조합"),
                width="stretch",
            )
        st.caption("★ = 그 시장의 최적 조합, ○ = 사이드바 현재 설정. 두 지도의 색 기준은 같아요.")

    st.markdown("#### 📋 시장별 요약")
    table = m.table.copy().astype(object)
    for idx in table.index:
        kind = "pct" if (m.metric_name == "CAGR" and idx != "최적 파라미터" and idx != "가정한 거래비용") else "ratio"
        table.loc[idx] = [_fmt(v, kind) for v in m.table.loc[idx]]
    st.dataframe(table, width="stretch")


# ---------------------------------------------------------------------------
# 탭 전체
# ---------------------------------------------------------------------------
def render_optimization_tab(settings: BacktestSettings | None):
    if settings is not None and settings.strategy not in GRIDS:
        st.warning("이 전략은 아직 최적화를 지원하지 않아요.")
        return
    mode = st.radio("분석 방법", MODES, key="opt_mode", horizontal=True, label_visibility="collapsed")
    st.caption(GUIDES[mode])
    with st.expander("📖 결과 해석 방법 자세히 보기"):
        st.markdown(
            """
            **① 학습/검증 분리** — 기간을 앞(학습) · 뒤(검증)로 나눠, 학습에서 고른 최고 숫자가 처음 보는 검증 구간에서도 통하는지 봐요.
            - 히트맵 : 칸마다 그 조합의 성과. 초록이 **한 칸만** 튀면 우연, **넓게** 퍼지면 견고.
            - 순위 상관 : 학습 등수와 검증 등수가 비슷한지 (1에 가까울수록 좋음, 0 근처면 학습 결과를 믿기 어려움).

            **② 워크포워드** — 학습/검증 분리를 시간을 따라 여러 번 반복해요. 실무에서 가장 현실적인 검증이에요.
            - 워크포워드 효율 = 실전 평균 성과 ÷ 학습 평균 성과. **50% 이상이면 양호**, 마이너스면 강한 과최적화 신호.
            - 사후 최적(반칙)과의 차이 = 숫자를 고르며 부풀려지기 쉬운 성과의 크기.
            - 고른 파라미터가 회차마다 크게 오르내리면 최적값이 불안정하다는 뜻.

            **③ 시장 비교** — 같은 전략도 시장마다 잘 맞는 숫자가 다를 수 있어요.
            - '상대 시장 최적값을 옮겨 쓰면'이 자기 최적값과 비슷하면 → 숫자를 시장 구분 없이 써도 됨.
            - 전체 기간으로 최적화한 결과라서 **미래 성과 예측이 아니라 시장 성격 비교**용이에요.
            """
        )
    if mode == MODES[0]:
        render_validation_tab(settings)
    elif mode == MODES[1]:
        _render_walk_forward(settings)
    else:
        _render_market_compare(settings)
