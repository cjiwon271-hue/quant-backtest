"""
ui/selfcheck_view.py : '🩺 자가 진단' 탭 화면
==========================================================================
  1. 환경 점검 (탭을 열면 바로) : 라이브러리 설치 상태 → "✅ 환경 준비 완료"
  2. 전체 점검 (버튼) : 실제 데이터로 데이터 · 계산(독립 검증) · 퀀트 · 예외 상황을 한 번에 점검
     결과는 logs/selfcheck_result.txt 에도 저장
"""

import traceback

import streamlit as st

from services.error_log import log_error
from services.selfcheck import check_environment, run_selfcheck


def render_selfcheck_tab():
    st.markdown("앱이 **제대로 계산하고 있는지** 스스로 점검해요. 수익률 · CAGR · MDD · 샤프지수는 앱 코드와 "
                "**완전히 따로 짠 계산기**(verification/independent.py)로 다시 계산해서 비교해요.")

    # --- 1) 환경 점검 ---
    env = check_environment()
    # '✅ 정상' 이거나 '⚪ 선택 항목'(없어도 되는 예비 라이브러리)이면 문제없음
    if (~env["상태"].str.startswith("❌")).all():
        st.success("### ✅ 환경 준비 완료\n필요한 라이브러리가 모두 정상적으로 설치되어 있어요.")
    else:
        st.error("### ❌ 일부 라이브러리에 문제가 있어요\n설치하기.bat 을 다시 실행해 주세요.")
    with st.expander("📦 라이브러리 버전 보기"):
        st.dataframe(env, width="stretch", hide_index=True)

    # --- 2) 전체 점검 ---
    st.markdown("#### 🩺 전체 점검")
    st.caption("AAPL · 삼성전자 실제 데이터로 ① 데이터 ② 계산(독립 검증) ③ 퀀트(미래 엿보기 · 거래비용 · 휴장일 · 원화 환산) "
               "④ 예외 상황(잘못된 종목 · 짧은 기간 · 데이터 없는 날짜)을 점검해요. 1~2분 걸려요.")
    if st.button("🩺 전체 점검 실행", key="selfcheck_btn", type="primary"):
        try:
            with st.spinner("점검하는 중... (실제 데이터를 받아서 하나씩 확인해요)"):
                st.session_state["selfcheck_result"] = run_selfcheck()
                st.session_state.pop("selfcheck_error", None)
        except Exception:
            log_error(traceback.format_exc())
            st.session_state["selfcheck_error"] = "점검 도중 예상하지 못한 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)"
    if "selfcheck_error" in st.session_state:
        st.error(st.session_state["selfcheck_error"])
        return
    table = st.session_state.get("selfcheck_result")
    if table is None:
        st.info("👆 **🩺 전체 점검 실행**을 누르면 결과가 나와요.")
        return

    passed = int((table["결과"] == "✅ 통과").sum())
    total = len(table)
    c1, c2, c3 = st.columns(3)
    c1.metric("전체 항목", f"{total}개", border=True)
    c2.metric("통과", f"{passed}개", border=True)
    c3.metric("실패", f"{total - passed}개", border=True)
    (st.success if passed == total else st.error)(
        "🎉 모든 항목을 통과했어요!" if passed == total else f"❌ {total - passed}개 항목이 실패했어요. 아래 표의 '내용'을 확인하세요.")
    for category, part in table.groupby("분류", sort=True):
        ok = int((part["결과"] == "✅ 통과").sum())
        with st.expander(f"{category} — {ok}/{len(part)} 통과", expanded=ok < len(part)):
            st.dataframe(part.drop(columns="분류"), width="stretch", hide_index=True)
    st.caption("※ 결과는 logs/selfcheck_result.txt 에도 저장돼요.")
