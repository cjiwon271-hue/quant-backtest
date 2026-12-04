"""
app.py : 앱의 '시작점'(정문). 실행하기.bat 을 더블클릭하면 이 파일이 실행됩니다.
==========================================================================
이 파일은 '조립'만 합니다. 실제 일은 각 폴더가 나눠서 해요.
    ui/sidebar.py          → 왼쪽 입력 화면
    services/runner.py     → 데이터 → 전략 → 백테스트 실행
    services/validation.py → 학습/검증 구간 분리 + 파라미터 민감도 (그리드 서치)
    services/optimization.py → 워크포워드 분석 + 시장 간 최적 파라미터 비교
    ui/results.py          → 백테스트 탭 결과 화면 (지표 카드, 차트, 표)
    ui/optimization_view.py → 최적화 탭 (① 학습/검증 ② 워크포워드 ③ 시장 비교)
    ui/validation_view.py  → 최적화 탭 ① 화면
    services/lab.py        → 전략 실험실 규칙 엔진 (지표 · 조건 조합, JSON 저장/불러오기)
    ui/lab_view.py         → 전략 실험실 탭 화면
    services/risk.py       → VaR·CVaR, 롤링 지표, 몬테카를로, 변동성 타겟팅, 한·미 상관관계
    ui/risk_view.py        → 리스크 탭 화면
    services/selfcheck.py  → 자가 진단 (실제 데이터로 데이터 · 계산 · 퀀트 · 예외 점검)
    verification/          → 앱 코드와 별개로 짠 독립 계산기 (자가 진단에서 비교용)
    ui/selfcheck_view.py   → 자가 진단 탭 화면 (환경 준비 완료 표시 포함)
    data/realtime.py       → 시세 탭 데이터 (현재가 · 분봉/일봉 · 시장 지수 · 기업 정보 · 뉴스)
    services/market.py     → 시세 탭 보조지표 · 관심종목 · 숫자 표시
    ui/market_view.py      → 시세 탭 화면 (증권 앱의 현재가 · 차트 화면)
    ui/charts.py           → plotly 차트

탭 구조
    "시세" · "백테스트" · "전략 실험실" · "최적화" · "리스크" · "자가 진단" 탭. 나중에 탭을 추가하려면
    TABS 목록에 이름을 넣고, 아래 with 블록을 하나 더 만들면 됩니다.

결과 기억하기
    Streamlit 은 슬라이더 하나만 움직여도 이 파일 전체를 다시 실행합니다.
    그때마다 결과가 사라지지 않도록 st.session_state 에 마지막 결과를 저장해 둡니다.
"""

import sys
import traceback
from pathlib import Path

import streamlit as st


# ---------------------------------------------------------------------------
# 코드가 바뀌었으면 예전에 불러 둔 파일을 잊고 새로 불러오기
# ---------------------------------------------------------------------------
# 서버(Streamlit Cloud)는 새 코드를 받아도, 이미 불러 둔 파일을 메모리에 그대로 들고 있을 때가 있어요.
# 그러면 새로 만든 함수를 못 찾아 ImportError 가 나요. 그래서 프로젝트 파일들의 '마지막 수정 시각'을 비교해서
# 바뀐 게 있으면 우리 프로젝트 파일만 메모리에서 지우고 다시 불러오게 해요. (라이브러리는 그대로)
_PROJECT = Path(__file__).resolve().parent
_OUR_PACKAGES = {"config", "ui", "services", "data", "backtest", "strategies", "verification"}


def _code_stamp() -> float:
    """우리 코드 파일들 중 가장 최근 수정 시각 (venv 같은 큰 폴더는 안 봐서 빠름)"""
    files = [_PROJECT / "config.py"]
    for folder in _OUR_PACKAGES - {"config"}:
        if (_PROJECT / folder).is_dir():
            files += list((_PROJECT / folder).rglob("*.py"))
    return max((f.stat().st_mtime for f in files if f.exists()), default=0.0)


_stamp = _code_stamp()
if getattr(st, "_quant_code_stamp", None) != _stamp:
    for _name in [m for m in sys.modules if m.split(".")[0] in _OUR_PACKAGES]:
        del sys.modules[_name]
    st._quant_code_stamp = _stamp

import config  # noqa: E402

# ---------------------------------------------------------------------------
# 페이지 기본 설정 (반드시 다른 st.~ 보다 먼저)
# ---------------------------------------------------------------------------
st.set_page_config(page_title=config.APP_SHORT_TITLE, page_icon=config.APP_ICON, layout="wide")

from services.error_log import log_error  # noqa: E402  (set_page_config 뒤에 불러오기)
from services.runner import RunnerError, run_pipeline  # noqa: E402
from ui.results import render_result, render_welcome  # noqa: E402
from ui.sidebar import render_sidebar  # noqa: E402
from ui.optimization_view import render_optimization_tab  # noqa: E402
from ui.risk_view import render_risk_tab  # noqa: E402
from ui.lab_view import render_lab_tab  # noqa: E402
from ui.selfcheck_view import render_selfcheck_tab  # noqa: E402
from ui.market_view import render_market_tab  # noqa: E402
from ui.style import apply_style, render_app_bar  # noqa: E402
from ui.guide import compare_popover, tab_intro  # noqa: E402

# ---------------------------------------------------------------------------
# 디자인 적용 + 맨 위 앱 이름 줄 (글꼴 · 색 · 카드 모양은 ui/style.py 에서 정해요)
# ---------------------------------------------------------------------------
apply_style()
render_app_bar()

# ---------------------------------------------------------------------------
# 사이드바 → 설정
# ---------------------------------------------------------------------------
settings, run_clicked = render_sidebar()

# ---------------------------------------------------------------------------
# 탭
# ---------------------------------------------------------------------------
TABS = ["시세", "백테스트", "전략 실험실", "최적화", "리스크", "자가 진단"]   # ← 새 탭은 여기에 이름을 추가하고 아래에 with 블록을 하나 더
market_tab, backtest_tab, lab_tab, optimization_tab, risk_tab, selfcheck_tab = st.tabs(TABS)

with market_tab:
    try:
        render_market_tab()
    except Exception:
        log_error(traceback.format_exc())
        st.error("시세 화면을 그리는 중 문제가 생겼어요. 잠시 후 다시 시도해 주세요. (logs/app_errors.txt 에 기록됨)")

with backtest_tab:
    tab_intro("backtest")
    compare_popover("backtest")
    # 1) 버튼을 눌렀으면 실행
    if run_clicked:
        if settings is None:
            st.session_state.pop("result", None)
            st.session_state["last_error"] = "종목을 먼저 입력하고 검색 결과에서 선택해 주세요."
        else:
            try:
                with st.spinner(f"'{settings.name}' 데이터를 불러와 백테스트하는 중..."):
                    st.session_state["result"] = run_pipeline(settings)
                    st.session_state.pop("last_error", None)
            except RunnerError as error:
                # 우리가 예상한 오류 (잘못된 종목, 데이터 없음 등) → 친절한 안내
                st.session_state.pop("result", None)
                st.session_state["last_error"] = str(error)
            except Exception:
                # 예상하지 못한 오류 → 안내 + 기록 남기기
                log_error(traceback.format_exc())
                st.session_state.pop("result", None)
                st.session_state["last_error"] = (
                    "예상하지 못한 문제가 생겼어요. 잠시 후 다시 시도해 주세요. "
                    "(자세한 내용은 logs/app_errors.txt 에 기록됨)"
                )

    # 2) 화면 표시
    if "last_error" in st.session_state:
        st.error(f"😥 {st.session_state['last_error']}")
        st.caption("종목 코드, 기간, 인터넷 연결을 확인해 보세요.")
    result = st.session_state.get("result")
    if result is None:
        if "last_error" not in st.session_state:
            render_welcome()
    else:
        if settings is not None and settings != result.settings:
            st.info("🔄 사이드바 설정이 바뀌었어요. **백테스트 실행**을 다시 누르면 새 결과가 나와요.")
        try:
            render_result(result)
        except Exception:
            log_error(traceback.format_exc())
            st.error("결과 화면을 그리는 중 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)")

with lab_tab:
    render_lab_tab(settings)

with optimization_tab:
    tab_intro("optimization")
    render_optimization_tab(settings)

with risk_tab:
    tab_intro("risk")
    render_risk_tab(settings)

with selfcheck_tab:
    tab_intro("selfcheck")
    render_selfcheck_tab()
