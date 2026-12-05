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
_icon = _PROJECT / config.APP_ICON
st.set_page_config(page_title=config.APP_SHORT_TITLE, page_icon=str(_icon) if _icon.exists() else None, layout="wide")

from services.error_log import log_error  # noqa: E402  (set_page_config 뒤에 불러오기)
from services.runner import RunnerError, run_pipeline  # noqa: E402
from ui.results import render_result, render_welcome  # noqa: E402
from ui.sidebar import render_sidebar  # noqa: E402
from ui.optimization_view import render_optimization_tab  # noqa: E402
from ui.risk_view import render_risk_tab  # noqa: E402
from ui.lab_view import render_lab_tab  # noqa: E402
from ui.selfcheck_view import render_selfcheck_tab  # noqa: E402
from ui.market_view import render_home, render_stock, render_watch  # noqa: E402
from ui.components import error_state  # noqa: E402
from ui.style import app_bar_html, apply_style, rail_brand, rail_foot  # noqa: E402
from ui.portfolio_view import render_portfolio  # noqa: E402
from ui.guide import compare_popover, tab_intro  # noqa: E402

# ---------------------------------------------------------------------------
# 디자인 적용 (글꼴 · 색 · 카드 모양은 ui/theme.py · ui/style.py 에서 정해요)
# ---------------------------------------------------------------------------
# (설정 칸을 다시 눌러 '선택 안 함'이 돼도 기본값으로 — 위젯을 그리기 전이라 바꿀 수 있음)
if not st.session_state.get("ui_mode"):
    st.session_state["ui_mode"] = "dark"           # 화면: 다크(기본) / 라이트
if not st.session_state.get("ui_colors"):
    st.session_state["ui_colors"] = "kr"           # 등락 색: 한국식(상승 빨강, 기본) / 미국식(상승 초록)
apply_style()

# 숨겨진 컴포넌트 갤러리: 주소 끝에 ?view=gallery
if st.query_params.get("view") == "gallery":
    from ui.gallery import render_gallery  # noqa: E402
    render_gallery()
    st.stop()

# ---------------------------------------------------------------------------
# 화면을 옮겨 다녀도 입력값이 지워지지 않게
# ---------------------------------------------------------------------------
# Streamlit 은 이번에 그리지 않은 입력칸의 값을 지워 버려요. (예: '홈' 에 갔다 오면 백테스트 종목이 초기화)
# 그래서 화면 맨 앞에서 값을 한 번 다시 넣어 '기억'시켜요. 버튼처럼 값을 넣을 수 없는 칸은 빼요.
_KEEP_PREFIXES = (
    "market", "us_ticker", "kr_query", "kr_pick", "start_date", "end_date", "benchmarks", "strategy", "param_",
    "cost_pct", "currency", "convert_fx", "conservative",                      # 시험 조건
    "mk_q", "mk_iv", "mk_auto", "mk_refresh", "mk_tvwidget", "mk_sub",     # 종목 화면
    "lab_how", "lab_tpl", "lab_mode", "lab_p_", "lab_us", "lab_kr",            # 전략 실험실
    "research_page", "opt_mode", "risk_mode", "vt_on",
    "pf_start", "pf_end", "pf_amount", "pf_view", "pf_mc_block", "pf_chart", "pf_hedge_floor",   # 내 자산
    "oc_exp", "oc_view", "oc_strat", "oc_width", "oc_side",                   # 옵션
    "ui_", "home_mv",                                                          # 설정 · 홈
)
for _key in list(st.session_state.keys()):
    if isinstance(_key, str) and _key.startswith(_KEEP_PREFIXES) and not _key.endswith(("_btn", "_run")):
        try:
            st.session_state[_key] = st.session_state[_key]
        except Exception:
            pass                                                              # 값을 넣을 수 없는 칸이면 그냥 둠

# ---------------------------------------------------------------------------
# 머리줄(로고 · 설정) + 메뉴 (컴퓨터: 왼쪽 고정 · 태블릿/폰: 위쪽에 붙는 탭) — 고른 화면만 그려서 빠름
# ---------------------------------------------------------------------------
NAV = ["홈", "관심", "발견", "분석", "내 자산"]
OLD_NAV = {"종목": "발견", "포트폴리오": "내 자산", "투자 연구": "분석"}      # 예전 이름으로 저장된 값 호환
RESEARCH = ["백테스트", "전략 실험실", "최적화", "리스크", "앱 점검"]
if st.session_state.get("nav") in OLD_NAV:
    st.session_state["nav"] = OLD_NAV[st.session_state["nav"]]
# 주소로 화면 열기: ?p=analysis&s=lab → 분석 > 전략 실험실 (새 창 · 새 탭에서 다른 기능을 따로 열 수 있게)
PAGE_SLUG = {"home": "홈", "watch": "관심", "discover": "발견", "analysis": "분석", "assets": "내 자산"}
SUB_SLUG = {"backtest": "백테스트", "lab": "전략 실험실", "optimize": "최적화", "risk": "리스크", "check": "앱 점검"}
if "_url_read" not in st.session_state:                   # 새 창(새 접속)에서 처음 한 번만 주소를 읽음
    st.session_state["_url_read"] = True
    if st.query_params.get("p") in PAGE_SLUG:
        st.session_state["nav"] = PAGE_SLUG[st.query_params["p"]]
    if st.query_params.get("s") in SUB_SLUG:
        st.session_state["research_page"] = SUB_SLUG[st.query_params["s"]]

# 지금 화면을 한 번 더 눌러 '선택 안 함'이 되면 보던 화면 그대로
if st.session_state.get("nav") not in NAV:
    st.session_state["nav"] = st.session_state.get("_last_nav", NAV[0])
if st.session_state.get("research_page") not in RESEARCH:
    st.session_state["research_page"] = st.session_state.get("_last_research", RESEARCH[0])

with st.container(key="appbar"):
    st.markdown(app_bar_html(), unsafe_allow_html=True)
    with st.popover("설정"):
        st.segmented_control("등락 색", ["kr", "us"], key="ui_colors",
                             format_func=lambda v: {"kr": "한국식 · 상승 빨강", "us": "미국식 · 상승 초록"}[v])
        st.segmented_control("화면", ["dark", "light"], key="ui_mode", format_func=lambda v: {"dark": "다크", "light": "라이트"}[v])
        st.caption("바꾸면 바로 적용돼요.")
with st.container(key="navbar"):
    st.markdown(rail_brand(), unsafe_allow_html=True)               # 컴퓨터 왼쪽 메뉴의 로고 (폰에서는 숨김)
    page = st.segmented_control("메뉴", NAV, key="nav", label_visibility="collapsed") or NAV[0]
    st.session_state["_last_nav"] = page
_page_slug = {v: k for k, v in PAGE_SLUG.items()}[page]
if st.query_params.get("p") != _page_slug:                 # 지금 화면을 주소에 적어 둠 (즐겨찾기 · 새로고침해도 그 화면)
    st.query_params["p"] = _page_slug
if page != "분석" and "s" in st.query_params:
    del st.query_params["s"]
    st.markdown(rail_foot(), unsafe_allow_html=True)


def _guard(render, *args, what="화면"):
    """화면 하나를 그리다 문제가 생겨도 앱 전체가 멈추지 않게"""
    try:
        render(*args)
    except Exception:
        log_error(traceback.format_exc())
        error_state(f"{what}을 그리는 중 문제가 생겼어요", "잠시 후 다시 시도해 주세요. 계속되면 분석 > 앱 점검을 눌러 보세요.")


def _run_backtest(settings):
    """'백테스트 실행' 버튼 → 계산 (계산 로직은 services/runner.py 그대로)"""
    if settings is None:
        st.session_state.pop("result", None)
        st.session_state["last_error"] = "종목을 먼저 입력하고 검색 결과에서 선택해 주세요."
        return
    try:
        with st.spinner(f"{settings.name} 데이터를 불러와 계산하는 중…"):
            st.session_state["result"] = run_pipeline(settings)
            st.session_state.pop("last_error", None)
    except RunnerError as error:                     # 예상한 오류 (잘못된 종목, 데이터 없음 등) → 친절한 안내
        st.session_state.pop("result", None)
        st.session_state["last_error"] = str(error)
    except Exception:                                # 예상하지 못한 오류 → 안내 + 기록
        log_error(traceback.format_exc())
        st.session_state.pop("result", None)
        st.session_state["last_error"] = "예상하지 못한 문제가 생겼어요. 잠시 후 다시 시도해 주세요."


def render_backtest(settings, run_clicked):
    if run_clicked:
        _run_backtest(settings)
    if "last_error" in st.session_state:
        error_state("백테스트를 실행하지 못했어요", st.session_state["last_error"])
    result = st.session_state.get("result")
    if result is None:
        if "last_error" not in st.session_state:
            render_welcome()
        return
    if settings is not None and settings != result.settings:
        st.info("시험 조건이 바뀌었어요. '백테스트 실행'을 다시 누르면 새 결과가 나와요.")
    render_result(result)


def render_research():
    """투자 연구: 시험 조건(접는 상자) + 백테스트 · 전략 실험실 · 최적화 · 리스크"""
    with st.container(key="research_nav"):
        sub = st.segmented_control("연구 메뉴", RESEARCH, key="research_page", label_visibility="collapsed") or RESEARCH[0]
    st.session_state["_last_research"] = sub
    sub_slug = {v: k for k, v in SUB_SLUG.items()}[sub]
    if st.query_params.get("s") != sub_slug:
        st.query_params["s"] = sub_slug
    # 다른 기능을 새 창(탭)에서 따로 열기 — 창마다 따로 계산돼서 백테스트와 실험실을 나란히 볼 수 있어요
    links = " · ".join(f"<a href='{config.APP_URL}/?p=analysis&s={slug}' target='_blank' rel='noopener'>{name}</a>"
                       for slug, name in SUB_SLUG.items() if name != sub)
    st.markdown(f"<p class='ds-newwin'>새 창에서 열기: {links}</p>", unsafe_allow_html=True)
    tab_intro({"백테스트": "backtest", "전략 실험실": "lab", "최적화": "optimization", "리스크": "risk",
               "앱 점검": "selfcheck"}[sub])
    if sub == "앱 점검":                                   # 앱 점검은 시험 조건이 필요 없음
        render_selfcheck_tab()
        return
    if sub in ("백테스트", "전략 실험실"):
        compare_popover("backtest" if sub == "백테스트" else "lab")

    # 시험 조건 요약 (상자를 열지 않아도 지금 무엇으로 시험하는지 보이게)
    ss = st.session_state
    target = ss.get("us_ticker") if ss.get("market", "US") == "US" else ss.get("kr_query")
    summary = (f"{target} · {ss.get('start_date')} ~ {ss.get('end_date')}" if target and ss.get("start_date")
               else "종목 · 기간 · 전략 정하기")
    box = st.expander(f"시험 조건 · {summary}", expanded=st.session_state.get("result") is None and sub == "백테스트")
    settings, _ = render_sidebar(container=box, show_run=False)

    if sub == "백테스트":
        clicked = st.button("백테스트 실행", key="run_btn", type="primary", width="stretch")
        render_backtest(settings, clicked)
    elif sub == "전략 실험실":
        render_lab_tab(settings)
    elif sub == "최적화":
        render_optimization_tab(settings)
    else:
        render_risk_tab(settings)


if page == "홈":
    _guard(render_home, what="홈 화면")
elif page == "관심":
    _guard(render_watch, what="관심 종목 화면")
elif page == "발견":
    _guard(render_stock, what="종목 화면")
elif page == "내 자산":
    _guard(render_portfolio, what="내 자산 화면")
else:
    _guard(render_research, what="분석 화면")
