"""
ui/theme.py : 디자인 토큰의 '단 하나의 출처' (색 · 글자 · 간격 · 모양 · 움직임)
==========================================================================
앱의 모든 화면(CSS) · Plotly 차트 · 트레이딩뷰 엔진 차트가 여기 값만 써요.

색은 '지금 설정'에 따라 바뀌어요
  - 화면 모드   : 다크(기본) / 라이트          → st.session_state["ui_mode"]
  - 등락 색     : 한국식(상승 빨강 · 하락 파랑, 기본) / 미국식(상승 초록 · 하락 빨강) → st.session_state["ui_colors"]
  그래서 T.UP, T.BG 처럼 쓰면 그때그때 지금 설정의 색이 나와요. (아래 __getattr__)
  CSS 에서는 var(--up), var(--bg) 처럼 'CSS 변수'로 써요. css_vars() 가 지금 설정의 값을 :root 에 넣어요.

원칙 (DESIGN_REVIEW.md 참고)
  - 글자 크기는 5단계만: 36 · 20 · 16 · 14 · 12px
  - 간격은 4 · 8 · 12 · 16 · 24 · 32 · 48px 만
  - 모서리: 카드 16 · 버튼/입력 12 · 칩 999(알약). 테두리와 그림자는 쓰지 않고 '표면 밝기'로 층을 나눔
  - 포인트 색은 하나(보라). 선택 · 주요 버튼에만, 한 화면에 1~2곳
  - 대비 4.5:1 이상 (본문 · 보조 글자 · 등락 색 모두 표면 위에서 확인함)
"""

from __future__ import annotations

# --- 색 팔레트 ----------------------------------------------------------------
_BASE = {
    "dark": {
        "BG": "#0E0F11",          # 바탕
        "SURFACE": "#17181B",     # 표면 1 (카드)
        "SURFACE_2": "#202226",   # 표면 2 (입력칸 · 눌림 · 선택)
        "SURFACE_3": "#2A2C31",   # 표면 3 (스켈레톤 반짝임 · 아주 드문 강조)
        "LINE": "#2A2C31",        # 구분선 (목록 행 사이 얇은 선에만)
        "TEXT": "#ECEDEF",        # 본문 글자
        "TEXT_2": "#8B8F98",      # 보조 글자 (표면 위 대비 5.5:1)
        "ACCENT": "#8B7CFF",      # 포인트 (글자 · 선택 표시용, 대비 5.4:1)
        "ACCENT_FILL": "#6A55E8", # 주요 버튼 바탕 (흰 글자 대비 5.2:1)
        "ON_ACCENT": "#FFFFFF",
        "WARN": "#E0A93B",
        "OVERLAY": "rgba(14,15,17,.92)",
    },
    "light": {
        "BG": "#F2F3F5",
        "SURFACE": "#FFFFFF",
        "SURFACE_2": "#E9EBEE",   # 바탕(#F2F3F5) 위에서도 버튼 · 입력칸이 보이게 한 단계 진하게
        "SURFACE_3": "#DDE0E4",
        "LINE": "#E4E6EA",
        "TEXT": "#17181B",
        "TEXT_2": "#62666F",      # 흰 표면 위 대비 5.7:1 · 표면 2 위 4.8:1
        "ACCENT": "#6A55E8",
        "ACCENT_FILL": "#6A55E8",
        "ON_ACCENT": "#FFFFFF",
        "WARN": "#A86F00",
        "OVERLAY": "rgba(242,243,245,.92)",
    },
}
# 등락 색 (모드 × 방식). 채도를 살짝 낮춰 오래 봐도 눈이 덜 피곤하게
_UPDOWN = {
    ("dark", "kr"): ("#EF5B5F", "#5B8DEF"),
    ("dark", "us"): ("#2EBD85", "#EF5B5F"),
    ("light", "kr"): ("#D9333F", "#2B63D9"),
    ("light", "us"): ("#0B7A50", "#D9333F"),
}

# 차트 계열 색: 채도를 낮춰 서로 구분되면서 튀지 않게 (첫 색 = 주인공 데이터 = 포인트 색)
_SERIES = {
    "dark": ["#8B7CFF", "#E0A93B", "#4FB6C9", "#C27BD6", "#7FA36B", "#D98A6C", "#8B8F98"],
    "light": ["#6A55E8", "#B07C10", "#2A8EA1", "#9B4FB0", "#5B8247", "#B8603F", "#6B6F78"],
}

# --- 글자 -----------------------------------------------------------------------
# 무료 웹폰트 Pretendard 하나 (한글 · 영문 · 숫자 모두). 숫자는 tabular-nums 로 자리 폭을 같게
FONT = ("'Pretendard Variable', Pretendard, -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', "
        "'Malgun Gothic', 'Noto Sans KR', 'Noto Sans CJK KR', sans-serif")
FONT_URL = "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css"
# 5단계: (크기 px, 굵기, 자간 px)
TYPE = {
    "display": (36, 700, -0.5),   # 주인공 숫자
    "title": (20, 700, -0.3),     # 화면 · 카드 제목, 지표 숫자
    "body": (16, 500, 0),         # 본문
    "sub": (14, 500, 0),          # 보조 설명 · 목록 보조 정보 (폰 본문 최소)
    "caption": (12, 500, 0),      # 기준 시각 · 출처 · 단위
}
LINE_HEIGHT = 1.5

# --- 간격 · 모양 · 움직임 -------------------------------------------------------
SPACES = (4, 8, 12, 16, 24, 32, 48)
SPACE = 8                           # 기본 단위 (예전 코드 호환: T.SPACE * 2 = 16px)
RADIUS_CARD = "16px"
RADIUS_CONTROL = "12px"
RADIUS_PILL = "999px"
MOTION = "200ms"
EASE = "cubic-bezier(.2,.8,.2,1)"   # ease-out
# 예전 이름 호환 (다른 파일이 쓰던 이름)
RADIUS, RADIUS_SM, RADIUS_XS = RADIUS_CARD, RADIUS_CONTROL, "8px"


# --- 지금 설정 읽기 -------------------------------------------------------------
def mode() -> str:
    """'dark' | 'light'"""
    try:
        import streamlit as st
        return "light" if st.session_state.get("ui_mode") == "light" else "dark"
    except Exception:
        return "dark"


def colors_style() -> str:
    """'kr' (상승 빨강) | 'us' (상승 초록)"""
    try:
        import streamlit as st
        return "us" if st.session_state.get("ui_colors") == "us" else "kr"
    except Exception:
        return "kr"


def palette() -> dict:
    m = mode()
    p = dict(_BASE[m])
    up, down = _UPDOWN[(m, colors_style())]
    p.update({
        "UP": up, "DOWN": down, "POS": up, "NEG": down,   # POS/NEG = 예전 이름 (상승/하락 · 이익/손실)
        "NEUTRAL": p["TEXT_2"], "MUTED": p["TEXT_2"], "FAINT": p["TEXT_2"], "BG_2": p["BG"], "LINE_SOFT": p["LINE"],
        "ACCENT_2": _SERIES[m][2], "ACCENT_SOFT": _soft(p["ACCENT"], 0.16),
        "UP_SOFT": _soft(up, 0.12), "DOWN_SOFT": _soft(down, 0.12),
        "SERIES": list(_SERIES[m]),
        "MA_COLORS": {5: _SERIES[m][1], 20: _SERIES[m][2], 60: _SERIES[m][3], 120: _SERIES[m][6]},
    })
    return p


def _soft(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def __getattr__(name: str):
    """T.UP · T.BG 처럼 쓰면 지금 설정의 색을 돌려줘요"""
    p = palette()
    if name in p:
        return p[name]
    raise AttributeError(name)


# --- 도우미 ---------------------------------------------------------------------
def change_color(value) -> str:
    """수치 부호 → 색 (상승 · 하락 · 0/없음 보조 글자색)"""
    p = palette()
    try:
        if value is None or value != value or value == 0:   # value != value → NaN
            return p["TEXT_2"]
    except Exception:
        return p["TEXT_2"]
    return p["UP"] if value > 0 else p["DOWN"]


def tone(value) -> str:
    """수치 부호 → 'up' | 'down' | 'flat' (CSS 클래스 이름용)"""
    try:
        if value is None or value != value or value == 0:
            return "flat"
    except Exception:
        return "flat"
    return "up" if value > 0 else "down"


def css_vars() -> str:
    """지금 설정의 색을 CSS 변수로 (:root { --bg: … })"""
    p = palette()
    names = ["BG", "SURFACE", "SURFACE_2", "SURFACE_3", "LINE", "TEXT", "TEXT_2", "ACCENT", "ACCENT_FILL", "ON_ACCENT",
             "WARN", "OVERLAY", "UP", "DOWN", "UP_SOFT", "DOWN_SOFT", "ACCENT_SOFT"]
    body = "".join(f"--{n.lower().replace('_', '-')}:{p[n]};" for n in names)
    body += f"--font:{FONT};--r-card:{RADIUS_CARD};--r-ctl:{RADIUS_CONTROL};--r-pill:{RADIUS_PILL};"
    body += f"--motion:{MOTION};--ease:{EASE};"
    for key, (size, weight, track) in TYPE.items():
        body += f"--fs-{key}:{size}px;--fw-{key}:{weight};--ls-{key}:{track}px;"
    return f":root{{{body}color-scheme:{mode()};}}"


def js_theme() -> dict:
    """트레이딩뷰 엔진 차트(chart.js)에 넘겨줄 색"""
    p = palette()
    return {"bg": p["SURFACE"], "bg2": p["SURFACE_2"], "text": p["TEXT_2"], "grid": p["LINE"], "line": p["LINE"], "up": p["UP"], "down": p["DOWN"],
            "accent": p["ACCENT"], "accent2": p["ACCENT_2"], "strong": p["TEXT"],
            "ma": {str(k): v for k, v in p["MA_COLORS"].items()}, "font": FONT, "mode": mode()}
