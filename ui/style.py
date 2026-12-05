"""
ui/style.py : 앱 전체 공통 CSS (디자인 시스템 적용)
==========================================================================
색은 전부 CSS 변수(var(--bg) 등)로 써요. 실제 값은 ui/theme.py 의 css_vars() 가 지금 설정(다크/라이트 · 한국식/미국식)에 맞춰 넣어요.
그래서 이 파일에는 색 숫자가 없어요.

구성
  1) 기본: 글꼴 · 바탕 · 글자 5단계 · Streamlit 기본 장식 숨기기
  2) 머리줄 · 메뉴 (컴퓨터: 왼쪽 고정 / 태블릿 · 핸드폰: 위쪽에 붙는 탭)
  3) 디자인 시스템 부품 .ds-…
  4) Streamlit 위젯 다듬기 (버튼 · 입력칸 · 세그먼트 · 칩 · 펼침 상자 · 표 · 차트 틀 · 알림)
"""

import streamlit as st

import config
from ui import icons
from ui import theme as T

NAV_ICONS = ["home", "star", "search", "chart", "wallet"]     # app.py 의 NAV 순서와 같게


def _nav_icon_css() -> str:
    rules = []
    for i, name in enumerate(NAV_ICONS, start=1):
        url = icons.mask_url(name)
        rules.append(f".st-key-navbar [data-testid='stButtonGroup'] button:nth-of-type({i})::before"
                     f"{{-webkit-mask-image:{url};mask-image:{url};}}")
    return "\n".join(rules)


BASE_CSS = """
  @import url("__FONT_URL__");

  /* ---------- 1) 기본 ---------- */
  html, body, .stApp, .stApp p, .stApp div, .stApp label, .stApp li, .stApp button, .stApp input,
  .stApp textarea, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp td, .stApp th,
  .stApp span:not([data-testid="stIconMaterial"]):not(.material-symbols-rounded) { font-family: var(--font) !important; }
  .stApp { background:var(--bg); color:var(--text); font-size:var(--fs-body); line-height:1.5;
           font-variant-numeric: tabular-nums; font-feature-settings:"tnum" 1; -webkit-font-smoothing:antialiased; }
  .stApp p, .stApp li { color:var(--text); line-height:1.5; }
  .stApp a { color:var(--accent); text-decoration:none; }
  .stApp h1, .stApp h2, .stApp h3, .stApp h4 { color:var(--text); letter-spacing:var(--ls-title); margin:0; padding:0; }
  .stApp h1, .stApp h2 { font-size:var(--fs-title) !important; font-weight:700 !important; line-height:1.4 !important; }
  .stApp h3, .stApp h4 { font-size:var(--fs-body) !important; font-weight:700 !important; line-height:1.5 !important; }
  .stApp h1 a, .stApp h2 a, .stApp h3 a { display:none !important; }            /* 제목 옆 링크 아이콘 숨김 */
  hr { border-color:var(--line) !important; }
  ::selection { background:var(--accent-soft); }
  .num { font-variant-numeric: tabular-nums; }

  [data-testid="stDecoration"], footer, [data-testid="stHeader"], [data-testid="stToolbar"] { display:none !important; }
  [data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], [data-testid="stExpandSidebarButton"],
  [data-testid="collapsedControl"] { display:none !important; }

  .block-container, [data-testid="stMainBlockContainer"] {
      max-width:1040px; padding:24px 32px 48px !important;
  }
  @media (max-width: 640px) {
      .block-container, [data-testid="stMainBlockContainer"] {
          padding:0 16px calc(96px + env(safe-area-inset-bottom)) !important;   /* 아래 안전 영역 + 'Manage app' 버튼 자리 */
      }
  }
  .stVerticalBlock, [data-testid="stVerticalBlock"] { gap:16px; }

  /* ---------- 2) 머리줄 · 메뉴 ---------- */
  .st-key-appbar { flex-direction:row !important; align-items:center; justify-content:space-between; gap:8px;
                   min-height:56px; }
  .st-key-appbar > div { width:auto !important; flex:0 0 auto; }
  .app-bar { display:flex; align-items:center; gap:12px; }
  .app-bar .mark, .rail-brand .mark { width:32px; height:32px; border-radius:10px; background:var(--accent-fill); color:var(--on-accent);
        display:flex; align-items:center; justify-content:center; font-weight:700; font-size:var(--fs-sub); }
  .app-bar .t, .rail-brand .t { font-size:var(--fs-body); font-weight:700; color:var(--text); }
  .st-key-appbar [data-testid="stPopover"] button, .st-key-appbar [data-testid="stPopoverButton"] {
      min-height:40px !important; border-radius:var(--r-pill) !important; background:var(--surface) !important; padding:0 16px !important; }

  /* 메뉴 공통: 버튼 그룹을 앱 탭처럼 */
  .st-key-navbar [data-testid="stButtonGroup"] div:has(> button) { gap:4px !important; flex-wrap:nowrap !important; }
  .st-key-navbar [data-testid="stButtonGroup"] button {
      background:transparent !important; border:none !important; box-shadow:none !important; border-radius:var(--r-ctl) !important;
      color:var(--text-2) !important; min-height:44px; display:flex !important; align-items:center; gap:12px;
      transition:background-color var(--motion) var(--ease), color var(--motion) var(--ease);
  }
  .st-key-navbar [data-testid="stButtonGroup"] button p { font-size:var(--fs-body) !important; font-weight:600 !important; color:inherit !important; }
  .st-key-navbar [data-testid="stButtonGroup"] button::before {
      content:""; width:20px; height:20px; flex:0 0 20px; background:currentColor;
      -webkit-mask-size:contain; mask-size:contain; -webkit-mask-repeat:no-repeat; mask-repeat:no-repeat;
  }
  .st-key-navbar [data-testid="stButtonGroup"] button[kind$="Active"],
  .st-key-navbar [data-testid="stButtonGroup"] button[aria-checked="true"],
  .st-key-navbar [data-testid="stButtonGroup"] button[aria-pressed="true"] { color:var(--text) !important; background:var(--surface-2) !important; }
  .st-key-navbar [data-testid="stButtonGroup"] button:hover { color:var(--text) !important; }
  .st-key-navbar [data-testid="stButtonGroup"] div:has(> button) { background:transparent !important; padding:0 !important; border-radius:0 !important; }
  .rail-brand, .rail-foot { display:none; }

  /* 컴퓨터(1024px 이상): 왼쪽 고정 메뉴 · 설정은 오른쪽 위에 떠 있게 (내용이 맨 위부터 시작) */
  @media (min-width: 1024px) {
      .st-key-appbar { position:absolute !important; top:16px; right:32px; z-index:10; min-height:0; width:auto !important; }
      .st-key-appbar .app-bar { display:none; }
      .block-container, [data-testid="stMainBlockContainer"] { position:relative; }
      [data-testid="stMain"], section.stMain { padding-left:240px !important; }
      .st-key-navbar { position:fixed; top:0; left:0; bottom:0; width:240px; z-index:999; margin:0;
                       background:var(--surface); padding:24px 16px; gap:24px !important; }
      .rail-brand { display:flex; align-items:center; gap:12px; padding:0 8px; }
      .rail-foot { display:block; position:absolute; bottom:24px; left:24px; right:16px; font-size:var(--fs-caption); color:var(--text-2); line-height:1.5; }
      .st-key-navbar [data-testid="stButtonGroup"] div:has(> button) { flex-direction:column !important; align-items:stretch !important; }
      .st-key-navbar [data-testid="stButtonGroup"] button { justify-content:flex-start !important; padding:0 12px !important; width:100%; }
      .st-key-navbar [data-testid="stButtonGroup"] button:hover { background:var(--surface-2) !important; }
  }
  /* 메뉴 버튼이 몇 겹 안에 있든 줄 전체를 쓰게 (실제 Streamlit 은 버튼을 한 겹 더 감싸서, 예전엔 왼쪽에 몰려 붙었음) */
  .st-key-navbar [data-testid="stButtonGroup"], .st-key-navbar [data-testid="stButtonGroup"] div:has(button) {
      width:100% !important; max-width:none !important; }
  .st-key-navbar [data-testid="stButtonGroup"] button { min-width:0 !important; }
  /* 태블릿 · 핸드폰: 위쪽에 붙어 따라오는 탭 (아래 고정 탭바는 Streamlit Cloud 의 'Manage app' 버튼이 가려서 쓰지 않음) */
  @media (max-width: 1023px) {
      .st-key-navbar { position:sticky; top:0; z-index:999; margin:0 -32px; padding:4px 24px;
                       background:var(--overlay); backdrop-filter:blur(16px); -webkit-backdrop-filter:blur(16px); }
      .st-key-navbar [data-testid="stButtonGroup"], .st-key-navbar [data-testid="stButtonGroup"] div:has(> button) { width:100%; }
      .st-key-navbar [data-testid="stButtonGroup"] div:has(> button) { display:flex !important; flex-wrap:nowrap !important; gap:8px !important; }
      .st-key-navbar [data-testid="stButtonGroup"] button { flex:1 1 0 !important; justify-content:center !important; padding:0 8px !important; }
  }
  @media (max-width: 640px) {
      .st-key-navbar { margin:0 -16px; padding:4px 8px; }
      .st-key-navbar [data-testid="stButtonGroup"] div:has(> button) { gap:4px !important; justify-content:space-between; }
      .st-key-navbar [data-testid="stButtonGroup"] button { flex-direction:column !important; gap:4px; min-height:60px; padding:8px 0 !important; }
      .st-key-navbar [data-testid="stButtonGroup"] button p { font-size:var(--fs-caption) !important; }
      .st-key-navbar [data-testid="stButtonGroup"] button[kind$="Active"],
      .st-key-navbar [data-testid="stButtonGroup"] button[aria-checked="true"],
      .st-key-navbar [data-testid="stButtonGroup"] button[aria-pressed="true"] { background:transparent !important; }
  }

  /* ---------- 3) 디자인 시스템 부품 ---------- */
  .ds-page { margin:8px 0 0; }
  .ds-page-t { font-size:var(--fs-title) !important; font-weight:700 !important; letter-spacing:var(--ls-title); }
  .ds-page-d { font-size:var(--fs-sub) !important; color:var(--text-2) !important; margin:4px 0 0 !important; max-width:640px; }
  .ds-tx2 { color:var(--text-2); }
  .ds-code { font-size:var(--fs-caption); color:var(--text-2); margin-left:8px; font-weight:500; }
  .mk-name { font-size:var(--fs-body); font-weight:700; color:var(--text) !important; }
  .ds-t-up { color:var(--up); } .ds-t-down { color:var(--down); } .ds-t-flat { color:var(--text-2); }

  .ds-sec { display:flex; justify-content:space-between; align-items:center; gap:8px; margin:16px 0 0; min-height:44px; }
  .ds-sec h2 { font-size:var(--fs-body) !important; font-weight:700 !important; letter-spacing:0; }
  .ds-sec-r { font-size:var(--fs-caption); color:var(--text-2); text-align:right; }
  .ds-sec-d { font-size:var(--fs-sub) !important; color:var(--text-2) !important; margin:-8px 0 0 !important; }
  [class*="st-key-sechead_"] { flex-direction:row !important; justify-content:space-between; align-items:center; margin-top:16px; }
  [class*="st-key-sechead_"] > div { width:auto !important; }
  [class*="st-key-sechead_"] .ds-sec { margin:0; }

  .ds-card, [class*="st-key-card_"] { background:var(--surface); border-radius:var(--r-card); padding:24px; }
  [class*="st-key-card_"] { gap:16px; }
  @media (max-width: 640px) { .ds-card, [class*="st-key-card_"] { padding:16px; } }

  /* 주인공 숫자 */
  .ds-hero { padding:8px 0 0; }
  .ds-hero-l { font-size:var(--fs-sub); color:var(--text-2); display:flex; align-items:center; gap:8px; }
  .ds-hero-v { font-size:var(--fs-display); font-weight:700; letter-spacing:var(--ls-display); line-height:1.25; color:var(--text); margin-top:4px; }
  .ds-hero-v .u { font-size:var(--fs-title); font-weight:700; color:var(--text-2); margin-left:4px; letter-spacing:0; }
  .ds-hero-c { display:flex; align-items:center; gap:8px; margin-top:8px; flex-wrap:wrap; }
  .ds-hero-s { font-size:var(--fs-sub); color:var(--text-2); }
  .ds-hero-m { display:flex; align-items:center; gap:4px; font-size:var(--fs-caption); color:var(--text-2); margin-top:12px; }

  /* 등락 배지 · 상태 배지 */
  .ds-chg { display:inline-flex; align-items:center; font-size:var(--fs-sub); font-weight:600; padding:4px 8px; border-radius:8px; white-space:nowrap; }
  .ds-chg.up { color:var(--up); background:var(--up-soft); }
  .ds-chg.down { color:var(--down); background:var(--down-soft); }
  .ds-chg.flat { color:var(--text-2); background:var(--surface-2); }
  .ds-badge { display:inline-flex; align-items:center; font-size:var(--fs-caption); font-weight:600; padding:4px 8px; border-radius:var(--r-pill);
              background:var(--surface-2); color:var(--text-2); vertical-align:middle; margin-left:8px; white-space:nowrap; }
  .ds-badge.demo { color:var(--warn); }
  .ds-badge.live { color:var(--up); background:var(--up-soft); }

  /* 핵심 지표: 한 카드 안에서 칸은 여백으로만 구분 */
  .ds-kpis { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:24px; background:var(--surface);
             border-radius:var(--r-card); padding:24px; }
  .ds-kpis.n2 { grid-template-columns:repeat(2, minmax(0,1fr)); } .ds-kpis.n3 { grid-template-columns:repeat(3, minmax(0,1fr)); }
  .ds-kpi { min-width:0; }
  .ds-kpi .l { font-size:var(--fs-sub); color:var(--text-2); }
  .ds-kpi .v { font-size:var(--fs-title); font-weight:700; color:var(--text); letter-spacing:var(--ls-title); margin-top:4px; line-height:1.4; }
  .ds-kpi.key .v { color:var(--down); }
  .ds-kpi .u { font-size:var(--fs-sub); font-weight:500; color:var(--text-2); margin-left:2px; }
  .ds-kpi .s { font-size:var(--fs-sub); color:var(--text-2); margin-top:4px; }
  .ds-kpi .m { font-size:var(--fs-caption); color:var(--text-2); margin-top:4px; }
  @media (max-width: 1023px) { .ds-kpis, .ds-kpis.n3 { grid-template-columns:repeat(2, minmax(0,1fr)); } }
  @media (max-width: 640px) { .ds-kpis { padding:16px; gap:16px; } .ds-kpi .m { display:none; } }

  /* 목록 행 */
  .ds-list, [class*="st-key-lst_"] { background:var(--surface); border-radius:var(--r-card); padding:4px 0; gap:0 !important; overflow:hidden; }
  .ds-row { display:flex; align-items:center; gap:12px; padding:12px 24px; min-height:64px; position:relative;
            transition:background-color var(--motion) var(--ease); }
  .ds-row:not(.first)::before { content:""; position:absolute; top:0; left:76px; right:24px; height:1px; background:var(--line); }
  .ds-av { display:inline-flex; align-items:center; justify-content:center; border-radius:50%; flex:0 0 auto;
           font-size:var(--fs-sub); font-weight:700; }
  .ds-row-main { flex:1 1 auto; min-width:0; }
  .ds-row-t { font-size:var(--fs-body); font-weight:600; color:var(--text); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .ds-row-s { font-size:var(--fs-sub); color:var(--text-2); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .ds-row-r { display:flex; flex-direction:column; align-items:flex-end; gap:4px; flex:0 0 auto; }
  .ds-row-v { font-size:var(--fs-body); font-weight:600; color:var(--text); }
  .ds-row-r .ds-chg { padding:4px 8px; font-size:var(--fs-caption); line-height:1; }
  .ds-row-rs { font-size:var(--fs-sub); color:var(--text-2); }
  @media (max-width: 640px) { .ds-row { padding:12px 16px; } .ds-row:not(.first)::before { left:68px; right:16px; } }
  [class*="st-key-lr_"] { position:relative; gap:0 !important; }
  [class*="st-key-lr_"] > div, [class*="st-key-lr_"] [data-testid="stElementContainer"] { margin:0 !important; }
  [class*="st-key-lrb_"] { position:absolute !important; inset:0; z-index:2; margin:0 !important; }
  [class*="st-key-lrb_"] .stButton, [class*="st-key-lrb_"] button { width:100% !important; height:100% !important; opacity:0 !important; cursor:pointer; }
  [class*="st-key-lr_"]:hover .ds-row, [class*="st-key-lr_"]:active .ds-row { background:var(--surface-2); }

  /* 2열 정보 목록 */
  .ds-info { display:grid; column-gap:32px; }
  .ds-info.c2 { grid-template-columns:repeat(2, minmax(0,1fr)); }
  .ds-info.c1 { grid-template-columns:minmax(0,1fr); }
  .ds-info-i.wide { grid-column:1 / -1; }
  .ds-info-i { display:flex; justify-content:space-between; align-items:baseline; gap:12px; padding:8px 0; min-width:0; }
  .ds-info-i .k { font-size:var(--fs-sub); color:var(--text-2); white-space:nowrap; }
  .ds-info-i .v { font-size:var(--fs-sub); font-weight:600; color:var(--text); text-align:right; min-width:0; overflow:hidden; text-overflow:ellipsis; }
  @media (max-width: 640px) { .ds-info.c2 { column-gap:16px; } }
  @media (min-width: 1024px) { .ds-card > .ds-info.c2 { grid-template-columns:repeat(3, minmax(0,1fr)); column-gap:48px; } }

  /* 넓은 표: 컴퓨터는 표, 핸드폰은 카드 목록 */
  .ds-dt { padding:8px 24px; }
  .ds-table-wrap { overflow-x:auto; }
  .ds-table { width:100%; border-collapse:collapse; font-size:var(--fs-sub); }
  .ds-table th { color:var(--text-2); font-weight:500; text-align:right; padding:12px 8px; white-space:nowrap; }
  .ds-table td { color:var(--text); text-align:right; padding:12px 8px; border-top:1px solid var(--line); white-space:nowrap; }
  .ds-table .l { text-align:left; }
  .ds-table td:first-child { font-weight:600; }
  .ds-mlist { display:none; }
  @media (max-width: 640px) {
      .ds-dt { padding:4px 16px; }
      .ds-table-wrap { display:none; } .ds-mlist { display:block; }
      .ds-mrow { padding:12px 0; } .ds-mrow:not(.first) { border-top:1px solid var(--line); }
      .ds-mrow-t { font-size:var(--fs-body); font-weight:700; color:var(--text); margin-bottom:4px; }
      .ds-mrow .ds-info-i { padding:4px 0; }
  }

  /* 구성 비중 막대 (내 자산) */
  .pf-bar { display:flex; gap:2px; height:8px; border-radius:var(--r-pill); overflow:hidden; margin:-4px 0 0; }
  .pf-bar i { display:block; height:100%; min-width:4px; }
  .pf-dot { display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:8px; vertical-align:middle; }
  .st-key-pf_view [data-testid="stButtonGroup"] div:has(> button) { flex-wrap:nowrap !important; overflow-x:auto; scrollbar-width:none; }

  /* 내 자산 구성 입력: 한 줄 = [종목 | 비중 % | 빼기] */
  .pf-head { display:flex; gap:8px; font-size:var(--fs-caption); color:var(--text-2); padding:0 4px; margin-bottom:-8px; }
  .pf-head span:nth-child(1) { flex:1 1 auto; } .pf-head span:nth-child(2) { flex:0 0 104px; text-align:right; padding-right:8px; }
  .pf-head span:nth-child(3) { flex:0 0 52px; }
  [class*="st-key-pfrow_"] { flex-direction:row !important; align-items:center; gap:8px !important; }
  [class*="st-key-pfrow_"] > div, [class*="st-key-pfrow_"] [data-testid="stElementContainer"] { width:auto !important; margin:0 !important; }
  [class*="st-key-pfrow_"] [class*="st-key-pf_n_"] { flex:1 1 0 !important; min-width:0; }
  [class*="st-key-pfrow_"] [class*="st-key-pf_w_"] { flex:0 0 104px !important; }
  [class*="st-key-pfrow_"] [class*="st-key-pf_del_"] { flex:0 0 52px !important; }
  [class*="st-key-pf_w_"] input { text-align:right; font-variant-numeric:tabular-nums; }
  [class*="st-key-pf_w_"] [data-testid="stNumberInputStepUp"], [class*="st-key-pf_w_"] [data-testid="stNumberInputStepDown"],
  [class*="st-key-pf_w_"] .fake-step { display:none !important; }
  [class*="st-key-pf_del_"] button { min-height:48px !important; width:100%; }
  .pf-bar-in { margin:0; }
  .st-key-pf_rowsbox { gap:8px !important; }
  .pf-sum { font-size:var(--fs-sub) !important; color:var(--text-2) !important; margin:8px 0 0 !important; }
  .pf-sum b { font-weight:600; } .pf-sum b.ok { color:var(--text); } .pf-sum b.warn { color:var(--warn); }
  .st-key-pf_tools { flex-direction:row !important; flex-wrap:wrap; gap:8px !important; align-items:center; }
  .st-key-pf_tools > div, .st-key-pf_tools [data-testid="stElementContainer"] { width:auto !important; }
  .st-key-pf_tools .stButton > button { min-height:44px; }

  /* 결론 배너 */
  .ds-banner { display:flex; gap:12px; align-items:flex-start; background:var(--surface); border-radius:var(--r-card); padding:16px 24px;
               font-size:var(--fs-body); font-weight:600; color:var(--text); line-height:1.5; }
  .ds-banner .ds-ic { flex:0 0 auto; margin-top:2px; color:var(--text-2); }
  .ds-banner.up .ds-ic { color:var(--up); } .ds-banner.down .ds-ic { color:var(--down); } .ds-banner.warn .ds-ic { color:var(--warn); }
  .ds-banner b { font-weight:700; }
  .ds-banner-s { display:block; font-size:var(--fs-sub); font-weight:500; color:var(--text-2); margin-top:4px; }
  @media (max-width: 640px) { .ds-banner { padding:16px; } }

  /* 빈 상태 · 오류 */
  .ds-empty { background:var(--surface); border-radius:var(--r-card); padding:32px 24px; text-align:center; color:var(--text-2); }
  .ds-empty .ds-ic { color:var(--text-2); }
  .ds-empty .t { color:var(--text); font-weight:700; font-size:var(--fs-body); margin-top:12px; }
  .ds-empty .d { color:var(--text-2); font-size:var(--fs-sub); margin-top:4px; }
  .ds-error { display:flex; gap:12px; align-items:flex-start; background:var(--surface); border-radius:var(--r-card); padding:16px 24px; }
  .ds-error .ds-ic { color:var(--warn); flex:0 0 auto; }
  .ds-error .t { color:var(--text); font-weight:700; font-size:var(--fs-body); }
  .ds-error .d { color:var(--text-2); font-size:var(--fs-sub); margin-top:4px; }

  /* 스켈레톤 */
  .ds-skel { background:var(--surface); border-radius:var(--r-card); padding:24px; }
  .ds-skel i, .ds-skel b { display:block; height:12px; border-radius:6px; margin:8px 0;
      background:linear-gradient(90deg, var(--surface-2) 0%, var(--surface-3) 50%, var(--surface-2) 100%); background-size:200% 100%;
      animation:dsshim 1.4s ease-in-out infinite; }
  .ds-skel i.big { height:36px; width:45%; } .ds-skel i.chart { height:200px; margin-top:16px; }
  .ds-skel .sk-row { display:flex; gap:12px; align-items:center; padding:8px 0; } .ds-skel .sk-row b { width:40px; height:40px; border-radius:50%; margin:0; }
  .ds-skel .sk-row div { flex:1; }
  @keyframes dsshim { 0% { background-position:200% 0; } 100% { background-position:-200% 0; } }
  @keyframes dsfade { from { opacity:0; } to { opacity:1; } }
  .ds-page, .ds-hero, .ds-card, .ds-kpis { animation:dsfade var(--motion) var(--ease); }

  /* 스파크라인 */
  .ds-spark { display:block; width:100%; height:32px; }
  .ds-spark.up polyline { stroke:var(--up); } .ds-spark.down polyline { stroke:var(--down); } .ds-spark.flat polyline { stroke:var(--text-2); }

  /* 예전 화면들이 쓰는 클래스 (같은 모양으로) */
  .sidebar-section { margin:16px 0 4px; font-size:var(--fs-sub); font-weight:700; color:var(--text-2); }
  .ticker-chip { font-size:var(--fs-caption); font-weight:600; color:var(--text-2); background:var(--surface-2); padding:2px 8px;
                 border-radius:var(--r-pill); vertical-align:middle; }
  .app-subtitle { color:var(--text-2); }

  /* ---------- 4) 위젯 ---------- */
  .stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button, [data-testid="stPopoverButton"],
  .stLinkButton > a {
      border-radius:var(--r-ctl) !important; min-height:48px; font-weight:600 !important; background:var(--surface-2) !important;
      border:none !important; color:var(--text) !important; box-shadow:none !important; padding:0 16px !important;
      transition:background-color var(--motion) var(--ease), opacity var(--motion) var(--ease);
  }
  .stButton > button p, .stDownloadButton > button p, [data-testid="stPopoverButton"] p { font-size:var(--fs-body) !important; font-weight:600 !important; color:inherit !important; }
  .stButton > button:hover, .stDownloadButton > button:hover, [data-testid="stPopoverButton"]:hover { background:var(--surface-3) !important; }
  .stButton > button:active { opacity:.8; }
  .stButton > button:focus-visible, [data-testid="stButtonGroup"] button:focus-visible, [data-testid="stPopoverButton"]:focus-visible {
      outline:2px solid var(--accent) !important; outline-offset:2px; }
  .stButton > button[kind="primary"], [data-testid="stBaseButton-primary"], [data-testid="stFormSubmitButton"] > button {
      background:var(--accent-fill) !important; color:var(--on-accent) !important; }
  .stButton > button[kind="primary"]:hover { opacity:.9; }
  .stButton > button[kind="tertiary"], [data-testid="stBaseButton-tertiary"] {
      background:transparent !important; min-height:44px; padding:0 4px !important; color:var(--text-2) !important; }
  .stButton > button[kind="tertiary"] p { font-size:var(--fs-sub) !important; font-weight:500 !important; }
  .stButton > button[kind="tertiary"]:hover { color:var(--text) !important; background:transparent !important; }
  .stButton > button:disabled { opacity:.4; }

  .stTextInput input, .stNumberInput input, .stDateInput input, .stTextArea textarea {
      color:var(--text) !important; font-size:var(--fs-body) !important; }
  .stTextInput [data-baseweb="input"], .stNumberInput [data-baseweb="input"], .stDateInput [data-baseweb="input"],
  [data-baseweb="select"] > div, .stTextArea textarea {
      border-radius:var(--r-ctl) !important; background:var(--surface-2) !important; border:none !important; min-height:48px;
      box-shadow:none !important; transition:box-shadow var(--motion) var(--ease);
  }
  .stTextInput [data-baseweb="input"] > div, .stNumberInput [data-baseweb="input"] > div, .stDateInput [data-baseweb="input"] > div { background:transparent !important; }
  .stTextInput [data-baseweb="input"]:focus-within, .stNumberInput [data-baseweb="input"]:focus-within,
  [data-baseweb="select"] > div:focus-within, .stTextArea textarea:focus { box-shadow:0 0 0 2px var(--accent) !important; }
  .stNumberInput button { background:transparent !important; color:var(--text-2) !important; border:none !important; }
  [data-baseweb="tag"] { background:var(--surface-3) !important; color:var(--text) !important; border-radius:8px !important; }
  [data-testid="stWidgetLabel"] p, [data-testid="stWidgetLabel"] label { font-weight:500 !important; color:var(--text-2) !important; font-size:var(--fs-sub) !important; }
  [data-baseweb="popover"] ul, [data-baseweb="menu"] { background:var(--surface-2) !important; border-radius:var(--r-ctl) !important; }

  /* 세그먼트 (구간 선택): 회색 트랙 + 선택된 칸만 밝게 */
  [data-testid="stButtonGroup"] { max-width:100%; }
  [data-testid="stButtonGroup"] div:has(> button[kind^="segmented"]) {
      display:inline-flex !important; gap:4px !important; padding:4px; background:var(--surface-2); border-radius:var(--r-ctl);
      flex-wrap:nowrap !important; overflow-x:auto; scrollbar-width:none; max-width:100%; }
  [data-testid="stButtonGroup"] button[kind^="segmented"] {
      border:none !important; border-radius:8px !important; background:transparent !important; color:var(--text-2) !important;
      min-height:40px; padding:0 16px !important; margin:0 !important; box-shadow:none !important; flex:0 0 auto;
      transition:background-color var(--motion) var(--ease), color var(--motion) var(--ease); }
  [data-testid="stButtonGroup"] button[kind^="segmented"] p { font-size:var(--fs-sub) !important; font-weight:600 !important; color:inherit !important; white-space:nowrap; }
  [data-testid="stButtonGroup"] button[kind="segmented_controlActive"] { background:var(--seg-on) !important; color:var(--text) !important; }
  /* 글자가 '…' 로 잘리지 않게: 버튼이 글자 길이만큼 넓어지고, 글자는 줄이지 않음 */
  [data-testid="stButtonGroup"] button { max-width:none !important; min-width:fit-content !important; }
  [data-testid="stButtonGroup"] button p, [data-testid="stButtonGroup"] button div {
      overflow:visible !important; text-overflow:clip !important; max-width:none !important; }
  /* 분석 메뉴(5개): 핸드폰에서는 3칸 × 2줄 격자로 전부 보이게 */
  @media (max-width: 640px) {
    .st-key-research_nav [data-testid="stButtonGroup"] div:has(> button) { display:grid !important; grid-template-columns:repeat(3, 1fr);
        width:100%; overflow:visible; }
    .st-key-research_nav [data-testid="stButtonGroup"] button { padding:0 4px !important; min-width:0 !important; }
  }
  @media (min-width: 641px) {
    .st-key-research_nav [data-testid="stButtonGroup"] div:has(> button) { display:flex !important; width:100%; }
    .st-key-research_nav [data-testid="stButtonGroup"] button { flex:1 1 auto !important; }
  }
  /* 2~4개짜리 선택 칸: 핸드폰에서는 같은 너비로 꽉 채워 글자가 다 보이게 */
  @media (max-width: 640px) {
    .st-key-lab_how [data-testid="stButtonGroup"] div:has(> button), .st-key-lab_mode [data-testid="stButtonGroup"] div:has(> button), .st-key-home_mv [data-testid="stButtonGroup"] div:has(> button), .st-key-oc_view [data-testid="stButtonGroup"] div:has(> button), .st-key-oc_side [data-testid="stButtonGroup"] div:has(> button), .st-key-oc_width [data-testid="stButtonGroup"] div:has(> button), .st-key-pf_chart [data-testid="stButtonGroup"] div:has(> button), .st-key-pf_mc_block [data-testid="stButtonGroup"] div:has(> button), .st-key-pf_hedge_floor [data-testid="stButtonGroup"] div:has(> button) { display:grid !important; grid-auto-flow:column; grid-auto-columns:1fr; width:100%; overflow:visible; }
    .st-key-lab_how [data-testid="stButtonGroup"] button, .st-key-lab_mode [data-testid="stButtonGroup"] button, .st-key-home_mv [data-testid="stButtonGroup"] button, .st-key-oc_view [data-testid="stButtonGroup"] button, .st-key-oc_side [data-testid="stButtonGroup"] button, .st-key-oc_width [data-testid="stButtonGroup"] button, .st-key-pf_chart [data-testid="stButtonGroup"] button, .st-key-pf_mc_block [data-testid="stButtonGroup"] button, .st-key-pf_hedge_floor [data-testid="stButtonGroup"] button { padding:0 4px !important; min-width:0 !important; }
  }
  .ds-newwin { font-size:var(--fs-caption) !important; color:var(--text-2) !important; margin:-8px 0 0 !important; }
  .ds-newwin a { color:var(--text-2) !important; text-decoration:underline !important; text-underline-offset:3px; }
  .ds-newwin a:hover { color:var(--text) !important; }
  /* 칩 (알약) */
  [data-testid="stButtonGroup"] button[kind^="pills"] {
      border:none !important; border-radius:var(--r-pill) !important; background:var(--surface-2) !important; color:var(--text) !important;
      min-height:36px; padding:0 16px !important; box-shadow:none !important; }
  [data-testid="stButtonGroup"] button[kind^="pills"] { flex:0 0 auto !important; }
  [data-testid="stButtonGroup"] button[kind^="pills"] p { font-size:var(--fs-sub) !important; font-weight:500 !important; color:inherit !important; white-space:nowrap; }
  /* 밑줄 탭: 화면 안의 '보기 전환' (종목 상세 시세·정보·뉴스·분석 / 내 자산 분석 보기) */
  .st-key-mk_sub [data-testid="stButtonGroup"] div:has(> button) {
      background:transparent !important; padding:0 !important; border-radius:0 !important; gap:24px !important;
      box-shadow:inset 0 -1px 0 var(--line); display:flex !important; width:100%; }
  .st-key-mk_sub [data-testid="stButtonGroup"] button {
      padding:0 !important; border-radius:0 !important; min-height:44px; background:transparent !important; }
  .st-key-mk_sub [data-testid="stButtonGroup"] button { flex:1 1 0 !important; }
  .st-key-mk_sub [data-testid="stButtonGroup"] button p { font-size:var(--fs-body) !important; }
  .st-key-mk_sub [data-testid="stButtonGroup"] button[kind$="Active"] {
      background:transparent !important; box-shadow:inset 0 -2px 0 var(--text) !important; }
  [data-testid="stButtonGroup"] button[kind="pillsActive"] { background:var(--text) !important; color:var(--bg) !important; }
  @media (max-width: 640px) {
      [data-testid="stButtonGroup"] div:has(> button) { flex-wrap:nowrap !important; overflow-x:auto; scrollbar-width:none; }
      [data-testid="stButtonGroup"] div:has(> button)::-webkit-scrollbar { display:none; }
  }
  /* 탭 (st.tabs) */
  [data-testid="stTabs"] [role="tablist"] { gap:24px; border-bottom:1px solid var(--line); }
  [data-testid="stTab"], [data-testid="stTabs"] [role="tab"] { min-height:44px; color:var(--text-2) !important; }
  [data-testid="stTab"] p, [data-testid="stTabs"] [role="tab"] p { font-size:var(--fs-body) !important; font-weight:600 !important; }
  [data-testid="stTab"][aria-selected="true"], [data-testid="stTabs"] [role="tab"][aria-selected="true"] { color:var(--text) !important; }
  [data-baseweb="tab-highlight"] { background:var(--text) !important; }
  [data-baseweb="tab-border"] { display:none; }

  /* 지표 카드 (st.metric) */
  [data-testid="stMetric"] { background:var(--surface); border:none !important; border-radius:var(--r-card); padding:16px 24px; }
  [data-testid="stMetricLabel"] p { color:var(--text-2) !important; font-weight:500 !important; font-size:var(--fs-sub) !important; }
  [data-testid="stMetricValue"], [data-testid="stMetricValue"] div { font-size:var(--fs-title) !important; font-weight:700 !important; color:var(--text) !important; }
  [data-testid="stMetricDelta"] { font-size:var(--fs-sub) !important; }

  /* 펼침 상자 · 팝오버 · 테두리 상자 */
  [data-testid="stExpander"] details { background:var(--surface); border:none !important; border-radius:var(--r-card); }
  [data-testid="stExpander"] summary { min-height:56px; padding:0 24px !important; }
  [data-testid="stExpander"] summary p { color:var(--text); font-weight:600; font-size:var(--fs-body) !important; }
  [data-testid="stExpander"] summary:hover p, [data-testid="stExpander"] summary:hover svg { color:var(--text) !important; fill:var(--text-2); }
  [data-testid="stExpanderDetails"] { padding:0 24px 24px !important; }
  @media (max-width: 640px) { [data-testid="stExpander"] summary { padding:0 16px !important; } [data-testid="stExpanderDetails"] { padding:0 16px 16px !important; } }
  [data-testid="stVerticalBlockBorderWrapper"] { border-radius:var(--r-card); }
  [data-testid="stPopoverBody"] { background:var(--surface-2) !important; border:none !important; border-radius:var(--r-card) !important; padding:16px !important; }

  /* 표 · 차트 틀 · 알림 · 캡션 */
  [data-testid="stDataFrame"], [data-testid="stTable"] { border-radius:var(--r-ctl); overflow:hidden; }
  [data-testid="stTable"] table { font-variant-numeric: tabular-nums; }
  [data-testid="stTable"] th { color:var(--text-2) !important; font-weight:500 !important; background:transparent !important; border:none !important; }
  [data-testid="stTable"] td { color:var(--text) !important; border-color:var(--line) !important; border-left:none !important; border-right:none !important; }
  [data-testid="stPlotlyChart"] { background:var(--surface); border-radius:var(--r-card); padding:8px; overflow:hidden; }
  [data-testid="stAlert"] > div, [data-testid="stAlert"] [role="alert"] { border-radius:var(--r-ctl) !important; background:var(--surface-2) !important; color:var(--text) !important; border:none !important; }
  [data-testid="stAlert"] p { color:var(--text) !important; font-size:var(--fs-sub) !important; }
  [data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p { color:var(--text-2) !important; font-size:var(--fs-caption) !important; line-height:1.5; }
  [data-testid="stSpinner"] p { color:var(--text-2); }
  [data-testid="stCustomComponentV1"], iframe { border-radius:var(--r-card); }

  /* 파일 올리기: 한국어 문구 */
  [data-testid="stFileUploaderDropzone"] { background:var(--surface-2) !important; border:none !important; border-radius:var(--r-ctl) !important; }
  [data-testid="stFileUploaderDropzoneInstructions"] span, [data-testid="stFileUploaderDropzoneInstructions"] small,
  [data-testid="stFileUploaderDropzone"] .fake-up-t, [data-testid="stFileUploaderDropzone"] .fake-up-s { display:none; }
  [data-testid="stFileUploaderDropzoneInstructions"] > div::before, [data-testid="stFileUploaderDropzone"] > div::before {
      content:"파일을 끌어다 놓거나 눌러서 올려요"; color:var(--text); font-size:var(--fs-sub); }
  [data-testid="stFileUploaderDropzone"] button { font-size:0 !important; border:none !important; background:var(--surface-3) !important;
      border-radius:var(--r-ctl) !important; min-height:44px; color:var(--text) !important; }
  [data-testid="stFileUploaderDropzone"] button::after { content:"파일 고르기"; font-size:var(--fs-sub); }

  /* 토글 · 슬라이더 · 체크 · 라디오 글자 */
  [data-testid="stCheckbox"] p, .stRadio p, [data-testid="stRadio"] p { font-size:var(--fs-body) !important; color:var(--text) !important; }
  [data-testid="stSliderTickBarMin"], [data-testid="stSliderTickBarMax"] { color:var(--text-2) !important; font-size:var(--fs-caption) !important; }
"""


def build_css() -> str:
    """지금 설정(다크/라이트 · 한국식/미국식)의 색 변수 + 공통 CSS"""
    light = T.mode() == "light"
    extra = f":root{{--seg-on:{T.SURFACE if light else T.SURFACE_3};}}"
    if light:
        # 표 위젯은 Streamlit 이 그리는 그림(canvas)이라 CSS 로 색을 못 바꿔요 → 라이트 모드에서는 색을 뒤집어 밝게
        extra += ("[data-testid='stDataFrame'] { filter:invert(1) hue-rotate(180deg); }"
                  ".stApp, [data-testid='stMain'] { color-scheme:light; }")
    return ("<style>" + T.css_vars() + extra + BASE_CSS.replace("__FONT_URL__", T.FONT_URL) + _nav_icon_css() + "</style>")


def apply_style():
    """앱 전체 디자인 적용 (app.py 맨 위에서 한 번 호출)"""
    st.markdown(build_css(), unsafe_allow_html=True)


def rail_brand() -> str:
    """컴퓨터 왼쪽 메뉴 맨 위 로고 (핸드폰 · 태블릿에서는 숨김)"""
    return f"<div class='rail-brand'><div class='mark'>Q</div><div class='t'>{config.APP_SHORT_TITLE}</div></div>"


def rail_foot() -> str:
    return "<div class='rail-foot'>주식은 지연 시세, 코인은 실시간이에요.<br>투자 권유가 아닌 분석 도구예요.</div>"


def app_bar_html() -> str:
    """맨 위 머리줄의 로고 + 앱 이름 (오른쪽 '설정' 버튼은 app.py 에서)"""
    return f"<div class='app-bar'><div class='mark'>Q</div><div class='t'>{config.APP_SHORT_TITLE}</div></div>"


def render_app_bar():
    """예전 이름 호환"""
    st.markdown(app_bar_html(), unsafe_allow_html=True)
