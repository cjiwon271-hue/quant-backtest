"""
ui/style.py : 앱 전체 공통 CSS (디자인 시스템 적용)
==========================================================================
색 · 글꼴 · 모서리 값은 전부 ui/theme.py 에서 가져와요. (여기에 색 숫자를 직접 쓰지 않음)

구성
  1) 기본: 글꼴 · 바탕 · 숫자 정렬 · Streamlit 기본 장식 숨기기 · 사이드바 숨기기
  2) 앱 머리줄 · 메뉴(폰: 화면 아래 고정 탭바 / 컴퓨터: 위쪽)
  3) 공통 부품 .ds-… (화면 제목 · 소제목 · 숫자 격자 · 빈 상태 · 오류 상태)
  4) Streamlit 위젯 다듬기 (버튼 · 입력칸 · 구간 선택 · 지표 카드 · 펼침 상자 · 표 · 차트 틀)
CSS 란? 웹페이지의 글꼴 · 색 · 간격을 정하는 언어예요. Streamlit 화면도 웹페이지라서 CSS 로 꾸밀 수 있어요.
"""

import streamlit as st

import config
from ui import theme as T

GLOBAL_CSS = f"""
<style>
  @import url("{T.FONT_URL}");
  @import url("{T.FONT_URL_INTER}");

  /* ---------- 1) 기본 ---------- */
  html, body, .stApp, .stApp p, .stApp div, .stApp label, .stApp li, .stApp button, .stApp input,
  .stApp textarea, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6, .stApp td, .stApp th,
  .stApp span:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) {{
      font-family: {T.FONT} !important;
  }}
  .stApp {{ background:{T.BG}; color:{T.TEXT}; font-variant-numeric: tabular-nums; font-feature-settings:"tnum" 1, "cv11" 1; }}
  .stApp p, .stApp li {{ color:{T.TEXT_2}; line-height:1.6; }}
  .stApp a {{ color:{T.ACCENT}; text-decoration:none; }}
  .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{ color:{T.TEXT}; letter-spacing:-0.015em; }}
  .stApp h3 {{ font-size:1.15rem !important; font-weight:700 !important; }}
  .stApp h4 {{ font-size:.98rem !important; font-weight:700 !important; margin:1.6rem 0 .6rem !important; }}
  hr {{ border-color:{T.LINE} !important; }}
  ::selection {{ background:{T.ACCENT_SOFT}; }}

  [data-testid="stDecoration"], footer, [data-testid="stHeader"] {{ display:none !important; }}
  /* 사이드바 대신 '투자 연구' 화면 안의 '시험 조건' 상자를 써요 */
  [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"],
  [data-testid="collapsedControl"] {{ display:none !important; }}

  .block-container, [data-testid="stMainBlockContainer"] {{
      max-width:1080px; padding-top:1.1rem !important; padding-bottom:3rem !important;
  }}
  @media (max-width: 640px) {{
      .block-container, [data-testid="stMainBlockContainer"] {{
          padding-left:1rem !important; padding-right:1rem !important; padding-top:.7rem !important;
          padding-bottom:6.5rem !important;            /* 아래 고정 메뉴에 가리지 않게 */
      }}
  }}

  /* ---------- 2) 머리줄 · 메뉴 ---------- */
  .app-bar {{ display:flex; align-items:center; justify-content:space-between; margin:0 0 .9rem; }}
  .app-bar .brand {{ display:flex; align-items:center; gap:.6rem; }}
  .app-bar .mark {{ width:26px; height:26px; border-radius:{T.RADIUS_SM}; background:{T.ACCENT};
                    display:flex; align-items:center; justify-content:center; color:{T.BG}; font-weight:800; font-size:.85rem; }}
  .app-bar .t {{ font-size:1.02rem; font-weight:700; color:{T.TEXT}; letter-spacing:-0.01em; }}
  .app-bar .s {{ font-size:.74rem; color:{T.FAINT}; }}

  /* 메뉴: 컴퓨터에서는 머리줄 아래 밑줄 탭, 폰에서는 화면 아래 고정 탭바 */
  .st-key-navbar {{ border-bottom:1px solid {T.LINE}; margin-bottom:1.2rem; }}
  .st-key-navbar [data-testid="stButtonGroup"] > div {{ gap:0 !important; flex-wrap:nowrap !important; }}
  .st-key-navbar [data-testid="stButtonGroup"] button {{
      background:transparent !important; border:none !important; border-radius:0 !important; box-shadow:none !important;
      color:{T.MUTED} !important; font-weight:600 !important; padding:.55rem 1rem !important; min-height:44px;
      border-bottom:2px solid transparent !important; margin-bottom:-1px;
  }}
  .st-key-navbar [data-testid="stButtonGroup"] button[kind$="Active"],
  .st-key-navbar [data-testid="stButtonGroup"] button[aria-checked="true"],
  .st-key-navbar [data-testid="stButtonGroup"] button[aria-pressed="true"] {{
      color:{T.TEXT} !important; border-bottom-color:{T.ACCENT} !important;
  }}
  .rail-brand {{ display:none; }}
  /* 데스크톱(1024px 이상): 왼쪽 고정 메뉴 (전문 분석 도구 스타일) */
  @media (min-width: 1024px) {{
      .app-bar {{ display:none; }}
      [data-testid="stMain"], section.stMain {{ padding-left:224px !important; }}
      .st-key-navbar {{
          position:fixed; top:0; left:0; bottom:0; width:224px; z-index:999; margin:0; border-bottom:none;
          background:{T.BG_2}; border-right:1px solid {T.LINE}; padding:{T.SPACE * 3}px {T.SPACE * 1.5}px;
      }}
      .rail-brand {{ display:flex; align-items:center; gap:.6rem; padding:0 .5rem {T.SPACE * 3}px; }}
      .rail-brand .mark {{ width:24px; height:24px; border-radius:{T.RADIUS_XS}; background:{T.ACCENT}; color:{T.BG};
                          display:flex; align-items:center; justify-content:center; font-weight:800; font-size:.8rem; }}
      .rail-brand .t {{ font-size:.92rem; font-weight:700; color:{T.TEXT}; }}
      .rail-brand .s {{ font-size:.7rem; color:{T.FAINT}; }}
      .rail-foot {{ position:absolute; bottom:{T.SPACE * 2}px; left:{T.SPACE * 2.5}px; right:{T.SPACE * 2}px;
                    font-size:.7rem; color:{T.FAINT}; line-height:1.5; }}
      .st-key-navbar [data-testid="stButtonGroup"] > div {{ flex-direction:column !important; align-items:stretch !important; gap:2px !important; }}
      .st-key-navbar [data-testid="stButtonGroup"] button {{
          justify-content:flex-start !important; border-radius:{T.RADIUS_SM} !important; border-bottom:none !important;
          padding:.5rem .75rem !important; min-height:38px; margin:0; font-size:.88rem !important;
      }}
      .st-key-navbar [data-testid="stButtonGroup"] button:hover {{ background:{T.SURFACE} !important; color:{T.TEXT} !important; }}
      .st-key-navbar [data-testid="stButtonGroup"] button[kind$="Active"],
      .st-key-navbar [data-testid="stButtonGroup"] button[aria-checked="true"],
      .st-key-navbar [data-testid="stButtonGroup"] button[aria-pressed="true"] {{
          background:{T.SURFACE} !important; box-shadow:inset 2px 0 0 {T.ACCENT} !important;
      }}
  }}
  @media (min-width: 641px) and (max-width: 1023px) {{ .rail-foot {{ display:none; }} }}
  @media (max-width: 640px) {{
      .rail-foot {{ display:none; }}
      .st-key-navbar {{
          position:fixed; left:0; right:0; bottom:0; z-index:999; margin:0; border-bottom:none;
          background:rgba(13,20,34,.97); backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px);
          border-top:1px solid {T.LINE}; padding:.25rem .5rem calc(.35rem + env(safe-area-inset-bottom));
      }}
      .st-key-navbar [data-testid="stButtonGroup"], .st-key-navbar [data-testid="stButtonGroup"] > div {{ width:100%; }}
      .st-key-navbar [data-testid="stButtonGroup"] button {{ flex:1 1 0 !important; border-bottom:none !important;
          border-top:2px solid transparent !important; margin:0; min-height:52px; font-size:.82rem !important; }}
      .st-key-navbar [data-testid="stButtonGroup"] button[kind$="Active"],
      .st-key-navbar [data-testid="stButtonGroup"] button[aria-checked="true"],
      .st-key-navbar [data-testid="stButtonGroup"] button[aria-pressed="true"] {{ border-top-color:{T.ACCENT} !important; }}
  }}

  /* ---------- 3) 공통 부품 ---------- */
  .ds-page {{ margin:.2rem 0 1rem; }}
  .ds-page-t {{ font-size:1.4rem; font-weight:700; color:{T.TEXT}; letter-spacing:-0.02em; }}
  .ds-page-d {{ font-size:.88rem; color:{T.MUTED}; margin-top:.25rem; line-height:1.55; max-width:720px; }}
  .ds-sec {{ display:flex; justify-content:space-between; align-items:baseline; margin:1.6rem 0 .55rem;
             font-size:.8rem; font-weight:700; color:{T.MUTED}; letter-spacing:.06em; text-transform:uppercase; }}
  .ds-sec-r {{ font-weight:500; letter-spacing:0; text-transform:none; color:{T.FAINT}; }}
  @media (max-width: 640px) {{ .ds-sec {{ flex-direction:column; align-items:flex-start; gap:2px; }} }}
  .ds-sec-d {{ font-size:.84rem; color:{T.FAINT}; margin:-.25rem 0 .7rem; }}
  .ds-card {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; padding:1rem 1.1rem; }}
  .ds-stats {{ display:grid; grid-template-columns:repeat(auto-fit, minmax(118px, 1fr)); border-top:1px solid {T.LINE};
               margin-top:.9rem; }}
  .ds-stat {{ padding:.6rem 0; border-bottom:1px solid {T.LINE_SOFT}; }}
  .ds-stat .k {{ font-size:.74rem; color:{T.MUTED}; }}
  .ds-stat .v {{ font-size:.95rem; font-weight:600; color:{T.TEXT}; margin-top:.1rem; }}
  .ds-empty {{ border:1px dashed {T.LINE}; border-radius:{T.RADIUS}; padding:1.6rem 1.2rem; text-align:center; margin:.6rem 0; }}
  .ds-empty .t {{ color:{T.TEXT}; font-weight:600; font-size:.95rem; }}
  .ds-empty .d {{ color:{T.MUTED}; font-size:.85rem; margin-top:.3rem; line-height:1.55; }}
  .ds-error {{ background:rgba(227,109,117,0.08); border:1px solid rgba(227,109,117,0.35); border-left:3px solid {T.NEG};
               border-radius:{T.RADIUS_SM}; padding:.8rem 1rem; margin:.6rem 0; }}
  .ds-error .t {{ color:{T.TEXT}; font-weight:600; font-size:.92rem; }}
  .ds-error .d {{ color:{T.TEXT_2}; font-size:.85rem; margin-top:.2rem; }}
  .num {{ font-variant-numeric: tabular-nums; }}
  .ds-badge {{ display:inline-block; font-size:.68rem; font-weight:600; letter-spacing:.04em; padding:.05rem .4rem;
               border-radius:{T.RADIUS_XS}; border:1px solid {T.LINE}; color:{T.TEXT_2}; vertical-align:middle; margin-left:.4rem; }}
  .ds-badge.demo {{ color:{T.WARN}; border-color:rgba(217,164,65,.45); }}
  .ds-badge.live {{ color:{T.POS}; border-color:rgba(54,185,138,.45); }}

  /* 핵심 지표 (KPI): 큰 숫자 + 의미 · 측정 기준을 작은 글씨로 */
  .ds-kpis {{ display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); border:1px solid {T.LINE}; border-radius:{T.RADIUS};
              background:{T.SURFACE}; overflow:hidden; animation:dsfade {T.MOTION} ease; }}
  .ds-kpi {{ padding:{T.SPACE * 2}px {T.SPACE * 2.5}px; border-right:1px solid {T.LINE_SOFT}; min-width:0; }}
  .ds-kpi:last-child {{ border-right:none; }}
  .ds-kpi .l {{ font-size:.74rem; font-weight:600; color:{T.TEXT_2}; display:flex; justify-content:space-between; gap:.5rem; }}
  .ds-kpi .v {{ font-size:1.45rem; font-weight:600; color:{T.TEXT}; letter-spacing:-0.02em; margin-top:{T.SPACE}px; line-height:1.15; }}
  .ds-kpi.key .v {{ color:{T.NEG}; }}
  .ds-kpi .u {{ font-size:.85rem; font-weight:500; color:{T.TEXT_2}; margin-left:.2rem; }}
  .ds-kpi .s {{ font-size:.76rem; color:{T.TEXT_2}; margin-top:.3rem; }}
  .ds-kpi .m {{ font-size:.7rem; color:{T.FAINT}; margin-top:.45rem; line-height:1.45; }}
  @media (max-width: 1023px) {{ .ds-kpis {{ grid-template-columns:repeat(2, minmax(0,1fr)); }}
      .ds-kpi:nth-child(2n) {{ border-right:none; }} .ds-kpi:nth-child(-n+2) {{ border-bottom:1px solid {T.LINE_SOFT}; }} }}
  @media (max-width: 640px) {{ .ds-kpi {{ padding:{T.SPACE * 1.5}px {T.SPACE * 2}px; }} .ds-kpi .v {{ font-size:1.2rem; }} }}

  /* 로딩 스켈레톤 */
  .ds-skel {{ border:1px solid {T.LINE}; border-radius:{T.RADIUS}; background:{T.SURFACE}; padding:{T.SPACE * 2}px; }}
  .ds-skel i {{ display:block; height:12px; border-radius:3px; margin:{T.SPACE}px 0;
               background:linear-gradient(90deg, {T.SURFACE_2} 0%, #22304A 50%, {T.SURFACE_2} 100%); background-size:200% 100%;
               animation:dsshim 1.2s ease-in-out infinite; }}
  .ds-skel i.big {{ height:28px; width:40%; }}
  .ds-skel i.chart {{ height:180px; }}
  @keyframes dsshim {{ 0% {{ background-position:200% 0; }} 100% {{ background-position:-200% 0; }} }}
  @keyframes dsfade {{ from {{ opacity:0; transform:translateY(4px); }} to {{ opacity:1; transform:none; }} }}
  .ds-page, .mk-card, .ds-card {{ animation:dsfade {T.MOTION} ease; }}

  /* 예전 화면들이 쓰는 클래스 (같은 모양으로) */
  .sidebar-section {{ margin:1.1rem 0 .4rem; font-size:.74rem; font-weight:700; color:{T.MUTED};
                      letter-spacing:.06em; text-transform:uppercase; }}
  .ticker-chip {{ font-size:.72rem; font-weight:600; color:{T.MUTED}; border:1px solid {T.LINE};
                  padding:.1rem .45rem; border-radius:4px; vertical-align:middle; }}
  .app-subtitle {{ color:{T.MUTED}; margin-top:-.6rem; margin-bottom:1.2rem; }}

  /* ---------- 4) 위젯 ---------- */
  .stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button, [data-testid="stPopover"] button {{
      border-radius:{T.RADIUS_SM}; min-height:42px; font-weight:600; background:{T.SURFACE};
      border:1px solid {T.LINE}; color:{T.TEXT};
  }}
  .stButton > button, .stDownloadButton > button, [data-testid="stButtonGroup"] button, [data-testid="stExpander"] summary {{
      transition:background-color {T.MOTION} ease, border-color {T.MOTION} ease, color {T.MOTION} ease, transform 120ms ease;
  }}
  .stButton > button:hover, .stDownloadButton > button:hover {{ border-color:{T.FAINT}; color:{T.TEXT}; background:{T.SURFACE_2}; }}
  .stButton > button:active, .stDownloadButton > button:active {{ transform:translateY(1px); }}
  .stButton > button:focus-visible, [data-testid="stButtonGroup"] button:focus-visible {{
      outline:2px solid {T.ACCENT} !important; outline-offset:2px;
  }}
  .stButton > button[kind="primary"], [data-testid="stBaseButton-primary"] {{
      background:{T.ACCENT} !important; border:1px solid {T.ACCENT} !important; color:{T.BG} !important;
  }}
  .stButton > button[kind="primary"]:hover {{ background:#7A9CFF !important; }}
  .stButton > button[kind="primary"] p {{ color:{T.BG} !important; font-weight:700; }}
  .stButton > button:disabled {{ opacity:.45; }}

  .stTextInput input, .stNumberInput input, .stDateInput input, [data-baseweb="select"] > div, .stTextArea textarea {{
      border-radius:{T.RADIUS_SM} !important; background:{T.SURFACE} !important; border-color:{T.LINE} !important;
      color:{T.TEXT} !important;
  }}
  .stTextInput input:focus, .stNumberInput input:focus, .stTextArea textarea:focus, [data-baseweb="select"] > div:focus-within {{
      border-color:{T.ACCENT} !important; box-shadow:0 0 0 3px {T.ACCENT_SOFT} !important;
  }}
  [data-testid="stWidgetLabel"] p {{ font-weight:600; color:{T.TEXT_2}; font-size:.78rem; }}

  /* 구간 선택 · 알약: 각진 세그먼트 */
  [data-testid="stButtonGroup"] button {{ border-radius:{T.RADIUS_SM} !important; font-weight:600; }}
  @media (max-width: 640px) {{
      [data-testid="stButtonGroup"] > div {{ flex-wrap:nowrap !important; overflow-x:auto; scrollbar-width:none; }}
      [data-testid="stButtonGroup"] > div::-webkit-scrollbar {{ display:none; }}
      [data-testid="stButtonGroup"] button {{ flex:0 0 auto; min-height:38px; }}
  }}

  /* 지표 카드 (st.metric) */
  [data-testid="stMetric"] {{ background:{T.SURFACE}; border:1px solid {T.LINE} !important; border-radius:{T.RADIUS};
                              padding:.85rem 1rem; }}
  [data-testid="stMetricLabel"] p {{ color:{T.MUTED}; font-weight:600; font-size:.78rem; }}
  [data-testid="stMetricValue"] {{ font-size:1.45rem; font-weight:700; color:{T.TEXT}; }}

  /* 펼침 상자 · 팝오버 · 테두리 상자 */
  [data-testid="stExpander"] details {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; }}
  [data-testid="stExpander"] summary p {{ color:{T.TEXT}; font-weight:600; font-size:.9rem; }}
  [data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:{T.RADIUS}; }}
  [data-testid="stPopoverBody"] {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; }}

  /* 표 · 차트 틀 · 알림 */
  [data-testid="stDataFrame"], [data-testid="stTable"] {{ border:1px solid {T.LINE}; border-radius:{T.RADIUS}; overflow:hidden; }}
  [data-testid="stTable"] table {{ font-variant-numeric: tabular-nums; }}
  [data-testid="stTable"] th {{ color:{T.MUTED} !important; font-weight:600 !important; background:{T.SURFACE} !important; }}
  [data-testid="stTable"] td {{ color:{T.TEXT} !important; border-color:{T.LINE_SOFT} !important; }}
  [data-testid="stPlotlyChart"] {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS};
                                   padding:.4rem .3rem; overflow:hidden; }}
  [data-testid="stAlert"] {{ border-radius:{T.RADIUS_SM}; }}
  [data-testid="stCaptionContainer"] p {{ color:{T.FAINT} !important; font-size:.8rem; }}
  [data-testid="stSpinner"] p {{ color:{T.MUTED}; }}
</style>
"""


def apply_style():
    """앱 전체 디자인 적용 (app.py 맨 위에서 한 번 호출)"""
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)


def rail_brand() -> str:
    """데스크톱 왼쪽 메뉴 맨 위 로고 (폰 · 태블릿에서는 숨김)"""
    return (f"<div class='rail-brand'><div class='mark'>Q</div><div><div class='t'>{config.APP_TITLE}</div>"
            f"<div class='s'>Market · Portfolio Risk · Research</div></div></div>")


def rail_foot() -> str:
    return ("<div class='rail-foot'>데이터: Yahoo Finance · Upbit · KRX<br>주식 시세는 지연 시세예요. "
            "투자 권유가 아닌 분석 도구예요.</div>")


def render_app_bar():
    """맨 위 머리줄: 작은 로고 + 앱 이름 (장식 최소화)"""
    st.markdown(
        f"""<div class='app-bar'><div class='brand'><div class='mark'>Q</div>
              <div><div class='t'>{config.APP_TITLE}</div><div class='s'>Market · Portfolio Risk · Research</div></div>
            </div></div>""",
        unsafe_allow_html=True,
    )
