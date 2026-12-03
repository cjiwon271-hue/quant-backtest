"""
ui/style.py : 앱 전체 디자인 (글꼴 · 색 · 카드 · 버튼 · 탭 모양)
==========================================================================
토스 · 증권 앱처럼 '연한 회색 바탕 + 흰 카드' 구조로 만들어 읽기 쉽게 했어요.

디자인 규칙 (여기 숫자만 바꾸면 앱 전체가 같이 바뀌어요)
    글꼴      : Pretendard (한국 앱에서 가장 많이 쓰는 무료 글꼴, 숫자 폭이 일정해서 가격 읽기 좋음)
    바탕      : #F2F4F6 (연한 회색)   카드 : #FFFFFF (흰색)
    글자      : #191F28 (진한 글자)   보조 글자 : #6B7684 (회색)
    강조      : #3182F6 (파랑, 버튼 · 선택된 탭)
    상승/하락 : #F04452 (빨강) / #3182F6 (파랑)  ← 한국 증권 앱 관례
    모서리    : 카드 16px, 버튼 · 입력칸 12px
CSS 란? 웹페이지의 글꼴 · 색 · 간격을 정하는 언어예요. Streamlit 화면도 웹페이지라서 CSS 로 꾸밀 수 있어요.
"""

import streamlit as st

import config

COLORS = {
    "bg": "#F2F4F6", "card": "#FFFFFF", "text": "#191F28", "sub": "#6B7684", "line": "#E5E8EB",
    "primary": "#3182F6", "up": "#F04452", "down": "#3182F6",
}
FONT = ("'Pretendard Variable', Pretendard, -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', "
        "'Malgun Gothic', 'Noto Sans KR', sans-serif")

GLOBAL_CSS = f"""
<style>
  /* 글꼴: Pretendard (화면에 쓰인 글자만 골라 받는 가벼운 버전) */
  @import url("https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css");

  html, body, .stApp, .stApp p, .stApp div, .stApp label, .stApp li, .stApp button, .stApp input,
  .stApp textarea, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6,
  .stApp span:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) {{
      font-family: {FONT} !important;
      letter-spacing: -0.01em;
  }}
  .stApp {{ background: {COLORS['bg']}; color: {COLORS['text']}; }}

  /* Streamlit 기본 장식 숨기기 (맨 위 색 띠, 아래 꼬리말) */
  [data-testid="stDecoration"], footer {{ display: none !important; }}
  [data-testid="stHeader"] {{ background: rgba(242,244,246,.88); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); }}

  /* 본문 폭 · 여백 (폰에서는 좁게) */
  .block-container, [data-testid="stMainBlockContainer"] {{
      max-width: 1120px; padding-top: 3.2rem !important; padding-bottom: 4rem !important;
  }}
  @media (max-width: 640px) {{
      .block-container, [data-testid="stMainBlockContainer"] {{
          padding-left: .85rem !important; padding-right: .85rem !important; padding-top: 2.6rem !important;
      }}
  }}

  /* 맨 위 앱 이름 줄 */
  .app-bar {{ display:flex; align-items:center; gap:.7rem; margin:.2rem 0 1rem; }}
  .app-bar .logo {{ width:40px; height:40px; border-radius:12px; display:flex; align-items:center; justify-content:center;
                    background:linear-gradient(135deg, #3182F6, #6B5CF6); color:#fff; font-weight:800; font-size:1.15rem; }}
  .app-bar .t {{ font-size:1.25rem; font-weight:800; color:{COLORS['text']}; line-height:1.2; }}
  .app-bar .s {{ font-size:.8rem; color:{COLORS['sub']}; }}

  /* 탭: 알약 모양 버튼 (폰에서는 옆으로 밀어서 넘김)
     Streamlit 1.6x 는 탭을 role="tablist" / data-testid="stTab" 으로 그려요 (옛 버전 이름도 같이 적어 둠) */
  .stTabs [role="tablist"], .stTabs [data-baseweb="tab-list"] {{
      gap:4px; background:{COLORS['card']}; padding:5px; border-radius:14px; overflow-x:auto;
      scrollbar-width:none; border:none !important; box-shadow:0 1px 2px rgba(0,0,0,.04);
  }}
  .stTabs [role="tablist"]::-webkit-scrollbar {{ display:none; }}
  .stTabs [role="tablist"]::after, .stTabs [role="tablist"]::before {{ display:none !important; }}
  .stTabs [data-testid="stTab"], .stTabs [data-baseweb="tab"] {{
      height:38px; padding:0 14px; border-radius:10px; white-space:nowrap; background:transparent;
      display:flex; align-items:center; border:none !important;
  }}
  .stTabs [data-testid="stTab"] p, .stTabs [data-baseweb="tab"] p {{
      font-size:.92rem; font-weight:600; color:{COLORS['sub']} !important; margin:0;
  }}
  .stTabs [data-testid="stTab"][aria-selected="true"], .stTabs [data-baseweb="tab"][aria-selected="true"] {{
      background:{COLORS['text']} !important;
  }}
  .stTabs [aria-selected="true"] p {{ color:#fff !important; }}
  .stTabs .react-aria-SelectionIndicator, .stTabs [data-baseweb="tab-highlight"],
  .stTabs [data-baseweb="tab-border"] {{ display:none !important; }}
  .stTabs [role="tabpanel"] {{ padding-top:.9rem; }}

  /* 카드: 테두리 있는 상자 · 지표 카드 · 펼치기 상자 · 차트 · 표 */
  [data-testid="stVerticalBlockBorderWrapper"] {{ border-radius:16px; }}
  [data-testid="stMetric"] {{
      background:{COLORS['card']}; border:1px solid {COLORS['line']} !important; border-radius:16px; padding:.85rem 1rem;
  }}
  [data-testid="stMetricLabel"] p {{ color:{COLORS['sub']}; font-weight:600; font-size:.82rem; }}
  [data-testid="stMetricValue"] {{ font-size:1.55rem; font-weight:800; }}
  [data-testid="stExpander"] details {{ background:{COLORS['card']}; border:1px solid {COLORS['line']}; border-radius:14px; }}
  [data-testid="stPlotlyChart"] {{
      background:{COLORS['card']}; border:1px solid {COLORS['line']}; border-radius:16px; padding:.5rem .4rem; overflow:hidden;
  }}
  [data-testid="stDataFrame"], [data-testid="stTable"] {{ border-radius:14px; overflow:hidden; }}
  [data-testid="stAlert"] {{ border-radius:14px; }}

  /* 제목 글씨 */
  .stApp h1 {{ font-weight:800; }}
  .stApp h4 {{ font-size:1.05rem !important; font-weight:700 !important; margin:1.4rem 0 .5rem !important; }}

  /* 버튼 · 입력칸 */
  .stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {{
      border-radius:12px; min-height:44px; font-weight:700; border:1px solid {COLORS['line']};
  }}
  .stButton > button[kind="primary"], [data-testid="stBaseButton-primary"] {{
      background:{COLORS['primary']}; border:none; color:#fff;
  }}
  .stTextInput input, .stNumberInput input, .stDateInput input, [data-baseweb="select"] > div {{ border-radius:12px !important; }}
  [data-testid="stWidgetLabel"] p {{ font-weight:600; color:#4E5968; font-size:.85rem; }}

  /* 알약(pills) · 구간 선택(segmented) 버튼 */
  [data-testid="stButtonGroup"] button {{ border-radius:999px !important; font-weight:600; }}
  @media (max-width: 640px) {{
      /* 폰: 버튼 묶음을 한 줄로, 넘치면 옆으로 밀어서 보기 */
      [data-testid="stButtonGroup"] > div {{ flex-wrap:nowrap !important; overflow-x:auto; scrollbar-width:none; }}
      [data-testid="stButtonGroup"] > div::-webkit-scrollbar {{ display:none; }}
      [data-testid="stButtonGroup"] button {{ flex:0 0 auto; padding:.25rem .8rem !important; min-height:34px; }}
  }}

  /* 사이드바 (백테스트 설정) */
  [data-testid="stSidebar"] {{ background:{COLORS['card']}; border-right:1px solid {COLORS['line']}; }}
  .sidebar-section {{ margin:1.2rem 0 .35rem; font-size:.8rem; font-weight:700; color:{COLORS['sub']}; letter-spacing:.02em; }}
  .ticker-chip {{ font-size:.78rem; font-weight:700; color:{COLORS['primary']}; background:#E8F3FF;
                  padding:.15rem .55rem; border-radius:999px; vertical-align:middle; }}
  .app-subtitle {{ color:{COLORS['sub']}; margin-top:-.6rem; margin-bottom:1.2rem; }}

  /* 숫자는 폭이 일정하게 (가격이 바뀌어도 글자가 흔들리지 않음) */
  .stApp {{ font-variant-numeric: tabular-nums; }}
</style>
"""


def apply_style():
    """앱 전체 디자인 적용 (app.py 맨 위에서 한 번 호출)"""
    st.markdown(GLOBAL_CSS, unsafe_allow_html=True)


def render_app_bar():
    """맨 위 앱 이름 줄 (큰 제목 대신 앱처럼 작고 깔끔하게)"""
    st.markdown(
        f"""<div class='app-bar'>
              <div class='logo'>Q</div>
              <div><div class='t'>{config.APP_TITLE}</div>
                   <div class='s'>시세 · 백테스트 · 전략 검증</div></div>
            </div>""",
        unsafe_allow_html=True,
    )
