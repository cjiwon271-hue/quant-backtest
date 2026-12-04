"""
ui/selfcheck_view.py : '앱 점검' 화면
==========================================================================
  1. 환경 점검 (탭을 열면 바로) : 라이브러리 설치 상태 → '환경 준비 완료'
  2. 전체 점검 (버튼) : 실제 데이터로 데이터 · 계산(독립 검증) · 퀀트 · 예외 상황을 한 번에 점검
     결과는 logs/selfcheck_result.txt 에도 저장
"""

import traceback

import pandas as pd
import streamlit as st

from services.error_log import log_error
from services.selfcheck import check_environment, run_selfcheck
from ui.components import banner, data_table, empty_state, error_state, kpi_grid, section_title


def _plain(df: pd.DataFrame) -> pd.DataFrame:
    """표시용: 상태 글자의 그림 문자(✅ ❌ ⚪)를 빼고 말로만 (계산 결과 자체는 그대로)"""
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].astype(str).str.replace("✅ ", "", regex=False).str.replace("❌ ", "", regex=False) \
                .str.replace("⚪ ", "", regex=False).str.replace(" ✅", " · 통과", regex=False).str.replace(" ❌", " · 실패", regex=False)
    return out


def render_selfcheck_tab():
    # --- 1) 환경 점검 ---
    env = check_environment()
    # '✅ 정상' 이거나 '⚪ 선택 항목'(없어도 되는 예비 라이브러리)이면 문제없음
    env_ok = (~env["상태"].str.startswith("❌")).all()
    if env_ok:
        banner("필요한 라이브러리가 모두 준비됐어요", tone="up", icon="shield")
    else:
        banner("일부 라이브러리에 문제가 있어요", tone="warn", sub="설치하기.bat 을 다시 실행해 주세요.")
    with st.expander("라이브러리 버전 보기"):
        data_table(_plain(env), title_col="라이브러리")

    # --- 2) 전체 점검 ---
    section_title("전체 점검", desc="실제 데이터로 데이터 · 계산 · 퀀트 · 예외 상황을 점검해요. 1~2분 걸려요.")
    if st.button("전체 점검하기", key="selfcheck_btn", type="primary", width="stretch"):
        try:
            with st.spinner("하나씩 확인하는 중이에요"):
                st.session_state["selfcheck_result"] = run_selfcheck()
                st.session_state.pop("selfcheck_error", None)
        except Exception:
            log_error(traceback.format_exc())
            st.session_state["selfcheck_error"] = "점검 중 예상하지 못한 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)"
    if "selfcheck_error" in st.session_state:
        error_state("점검을 마치지 못했어요", st.session_state["selfcheck_error"], retry_key="selfcheck_retry")
        return
    table = st.session_state.get("selfcheck_result")
    if table is None:
        empty_state("전체 점검하기를 누르면 결과가 나와요", "수익률 · CAGR · MDD 를 따로 짠 계산기로 다시 계산해 비교해요.", icon="shield")
        return

    passed = int((table["결과"] == "✅ 통과").sum())
    total = len(table)
    kpi_grid([{"label": "전체 항목", "value": str(total), "unit": "개"},
              {"label": "통과", "value": str(passed), "unit": "개"},
              {"label": "실패", "value": str(total - passed), "unit": "개", "key": passed < total}])
    if passed == total:
        banner("모든 항목을 통과했어요", tone="up", icon="shield")
    else:
        banner(f"{total - passed}개 항목이 실패했어요", tone="warn", sub="아래 표의 '내용'을 확인해 주세요.")
    for category, part in table.groupby("분류", sort=True):
        ok = int((part["결과"] == "✅ 통과").sum())
        with st.expander(f"{category} · {ok}/{len(part)} 통과", expanded=ok < len(part)):
            data_table(_plain(part.drop(columns="분류")), title_col="항목")
    st.caption("결과는 logs/selfcheck_result.txt 에도 저장돼요.")
