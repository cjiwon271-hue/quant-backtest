"""
ui/validation_view.py : '🔬 과최적화 검증' 탭 화면
==========================================================================
화면 순서
  0. 설명 + 설정 (학습 구간 비율, 최적화 기준 지표) + 실행 버튼
  1. 판정 카드 (학습 최고 조합, 학습 → 검증 성과, 과최적화 위험)
  2. 민감도 히트맵 (학습 | 검증 나란히)  ※ 파라미터 1개 전략은 막대그래프
  3. 전체 기간 곡선 + 학습/검증 경계선
  4. 학습/검증 성과 비교 표
"""

import math
import traceback

import numpy as np
import pandas as pd
import streamlit as st

from services.error_log import log_error
from services.runner import BacktestSettings, RunnerError
from services.validation import GRIDS, OPTIMIZE_METRICS, ValidationOutput, run_validation
from strategies import STRATEGIES
from ui import charts

RISK_STYLE = {      # 위험 등급별 색 아이콘
    "낮음": "🟢 낮음",
    "보통": "🟡 보통",
    "높음": "🔴 높음",
    "판단 어려움": "⚪ 판단 어려움",
}


def _fmt(value, kind: str) -> str:
    if value is None or not math.isfinite(value):
        return "-"
    # -0.00 처럼 보이는 '마이너스 0' 방지: 화면에 보이는 자릿수로 반올림한 뒤 0.0 을 더함
    value = round(value, 4 if kind in ("CAGR", "MDD") else 2) + 0.0
    if kind in ("CAGR", "MDD"):
        return f"{value * 100:+.2f}%"
    return f"{value:.2f}"


def _render_cards(v: ValidationOutput):
    """판정 카드 4개"""
    grid = GRIDS[v.settings.strategy]
    keys = [grid["x"][0]] + ([grid["y"][0]] if "y" in grid else [])
    best_text = " / ".join(str(v.best_params[k]) for k in keys)
    by = "-" if v.y_name is None else v.best_params[v.y_name]
    train_best = v.grid_train.loc[by, v.best_params[v.x_name]]
    test_best = v.grid_test.loc[by, v.best_params[v.x_name]]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("학습 최고 조합", best_text, help=f"학습 구간에서 {v.metric_name}가 가장 높았던 " +
              " / ".join(_short(v, k) for k in keys), border=True)
    c2.metric(f"학습 구간 {v.metric_name}", _fmt(train_best, v.metric_name), border=True,
              help="최고 조합을 '고른' 구간의 성과 (당연히 좋게 나옴)")
    delta = None
    if math.isfinite(train_best) and math.isfinite(test_best):
        delta = (f"{(test_best - train_best) * 100:+.2f}%p vs 학습" if v.metric_name == "CAGR"
                 else f"{test_best - train_best:+.2f} vs 학습")
    c3.metric(f"검증 구간 {v.metric_name}", _fmt(test_best, v.metric_name), delta=delta, border=True,
              help="한 번도 보지 않은 구간에서의 성과 ← 진짜 실력")
    c4.metric("과최적화 위험", RISK_STYLE.get(v.risk_level, v.risk_level), border=True,
              help="성과 유지율(검증 ÷ 학습)과 순위 상관으로 판정")

    box = {"낮음": st.success, "보통": st.warning, "높음": st.error}.get(v.risk_level, st.info)
    box(v.risk_message)


def _short(v: ValidationOutput, key: str) -> str:
    """파라미터 라벨에서 '(일)' 같은 꼬리 떼기"""
    for p in STRATEGIES[v.settings.strategy].params:
        if p.name == key:
            return p.label.split(" (")[0]
    return key


def _render_sensitivity(v: ValidationOutput):
    """민감도 히트맵(2개 파라미터) 또는 막대그래프(1개)"""
    fmt = ".1%" if v.metric_name == "CAGR" else ".2f"
    if v.y_name is None:
        train, test = v.grid_train.iloc[0], v.grid_test.iloc[0]
        st.plotly_chart(
            charts.sensitivity_bar_chart(train, test, v.x_label, v.metric_name,
                                         v.best_params[v.x_name], v.current_params[v.x_name]),
            width="stretch",
        )
        return

    # 두 지도의 색 기준을 똑같이 맞춰야 '색 비교'가 공정함
    values = np.concatenate([v.grid_train.values.ravel(), v.grid_test.values.ravel()])
    values = values[np.isfinite(values)]
    bound = float(np.max(np.abs(values))) if values.size else 1.0
    zrange = (-bound, bound)
    best = (v.best_params[v.x_name], v.best_params[v.y_name])
    current = (v.current_params[v.x_name], v.current_params[v.y_name])

    left, right = st.columns(2)
    left.plotly_chart(charts.heatmap_chart(v.grid_train, v.x_label, v.y_label,
                                           f"학습 구간 {v.metric_name}", best, current, fmt, zrange),
                      width="stretch")
    right.plotly_chart(charts.heatmap_chart(v.grid_test, v.x_label, v.y_label,
                                            f"검증 구간 {v.metric_name}", best, current, fmt, zrange),
                       width="stretch")
    if current not in [(x, y) for y in v.grid_train.index for x in v.grid_train.columns]:
        st.caption("※ 현재 설정이 시험 격자에 없는 값이라 ○ 표시는 생략됐을 수 있어요.")


def _render_summary(v: ValidationOutput):
    """학습/검증 성과 비교 표"""
    table = pd.DataFrame(
        {col: [_fmt(v.summary.loc[row, col], row.split(" ")[-1]) for row in v.summary.index]
         for col in v.summary.columns},
        index=v.summary.index,
    )
    st.dataframe(table, width="stretch")


def render_result(v: ValidationOutput):
    s = v.settings
    st.caption(
        f"📚 학습 구간 {v.train_range[0].date()} ~ {v.train_range[1].date()}  |  "
        f"🧪 검증 구간 {v.test_range[0].date()} ~ {v.test_range[1].date()}  |  "
        f"🔢 시험한 조합 {v.n_combos}개  |  🎯 기준 {v.metric_name}  |  💸 거래비용 {s.cost_rate * 100:.2f}%"
    )
    for message in v.warnings:
        st.warning(message, icon="⚠️")

    _render_cards(v)

    st.markdown("#### 🗺️ 파라미터 민감도")
    st.caption("★ = 학습 구간 최고 조합, ○ = 사이드바 현재 설정. 초록이 넓게 퍼져 있을수록 숫자 선택에 덜 민감한 '견고한' 전략이에요. "
               "빈칸은 불가능한 조합(예: 단기 ≥ 장기)이거나 그 구간에 매매가 한 번도 없어 계산할 수 없는 조합이에요.")
    _render_sensitivity(v)

    st.markdown("#### 📈 학습 구간 → 검증 구간 성과")
    st.plotly_chart(charts.split_equity_chart(v.curves, v.split_date), width="stretch")

    st.markdown("#### 📋 구간별 성과 비교")
    _render_summary(v)
    st.caption("※ 검증 구간 포지션도 그날 이전 데이터로만 계산되며, 최고 조합 선택에는 학습 구간 성과만 사용했어요. "
               "통화 환산 없이 종목의 원래 통화 기준으로 계산해요.")


def render_validation_tab(settings: BacktestSettings | None):
    """탭 전체"""
    st.markdown(
        "과거 기간을 **학습 구간**과 **검증 구간**으로 나눠, 학습 구간에서 고른 최고의 파라미터가 "
        "**처음 보는 기간에도 통하는지** 확인해요. 사이드바의 종목 · 기간 · 전략 · 거래비용 설정을 그대로 사용해요."
    )
    col1, col2, col3 = st.columns([2, 2, 1.2])
    ratio = col1.slider("학습 구간 비율", min_value=50, max_value=90, value=70, step=5, format="%d%%",
                        key="val_ratio", help="앞쪽 몇 %를 학습에 쓸지. 나머지 뒤쪽이 검증 구간이에요.")
    metric_name = col2.selectbox("최고 조합을 고르는 기준", list(OPTIMIZE_METRICS), key="val_metric",
                                 help="샤프지수 = 위험 대비 수익 (실무 기본), CAGR = 연평균 수익률")
    col3.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    clicked = col3.button("🔬 검증 실행", key="validate_btn", type="primary", width="stretch")

    if clicked:
        if settings is None:
            st.session_state["val_error"] = "사이드바에서 종목을 먼저 입력해 주세요."
            st.session_state.pop("validation", None)
        else:
            try:
                with st.spinner("여러 파라미터 조합을 학습·검증 구간에서 시험하는 중..."):
                    st.session_state["validation"] = run_validation(settings, ratio / 100, metric_name)
                    st.session_state.pop("val_error", None)
            except RunnerError as error:
                st.session_state["val_error"] = str(error)
                st.session_state.pop("validation", None)
            except Exception:
                log_error(traceback.format_exc())
                st.session_state["val_error"] = "예상하지 못한 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)"
                st.session_state.pop("validation", None)

    if "val_error" in st.session_state:
        st.error(f"😥 {st.session_state['val_error']}")
    v = st.session_state.get("validation")
    if v is None:
        if "val_error" not in st.session_state:
            st.info("👆 **🔬 검증 실행**을 누르면 결과가 나와요. (조합 수십 개를 시험해서 몇 초 걸려요)")
        return
    if settings is not None and (settings != v.settings or abs(ratio / 100 - v.train_ratio) > 1e-9
                                 or metric_name != v.metric_name):
        st.info("🔄 설정이 바뀌었어요. **🔬 검증 실행**을 다시 누르면 새 결과가 나와요.")
    try:
        render_result(v)
    except Exception:
        log_error(traceback.format_exc())
        st.error("검증 결과를 그리는 중 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)")
