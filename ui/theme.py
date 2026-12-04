"""
ui/theme.py : 디자인 시스템의 '단 하나의 출처' (색 · 글꼴 · 간격 · 모서리)
==========================================================================
앱의 모든 화면(CSS) · Plotly 차트 · 트레이딩뷰 엔진 차트가 여기 값을 함께 써요.
색 하나를 바꾸고 싶으면 이 파일만 고치면 앱 전체가 같이 바뀌어요.

디자인 원칙
  - 전문성 · 신뢰감 · 절제: 어두운 남색 바탕, 얇은 테두리, 작은 모서리
  - 장식보다 정보: 숫자는 폭이 일정한 글꼴(tabular), 오른쪽 정렬
  - 상승 = 초록 / 하락 = 빨강 (글로벌 금융 앱 관례)
"""

# --- 색 -------------------------------------------------------------------
BG = "#0B1220"            # 메인 배경 (Deep Navy)
SURFACE = "#141E30"       # 카드 배경
SURFACE_2 = "#1A2539"     # 카드 안의 한 단계 위 (입력칸 · 마우스 올림)
LINE = "#223049"          # 얇은 테두리
LINE_SOFT = "#1B2740"     # 아주 옅은 구분선 · 차트 격자
TEXT = "#F5F7FA"          # 주요 텍스트 (Off White)
TEXT_2 = "#C3CCD9"        # 본문 보조
MUTED = "#929FB2"         # 보조 텍스트 (Cool Gray)
FAINT = "#5E6B80"         # 아주 약한 글자 (단위 · 각주)
POS = "#39B98A"           # 긍정 / 상승 (Muted Green)
NEG = "#E36D75"           # 부정 / 하락 (Muted Red)
ACCENT = "#628CFF"        # 포인트 (Subtle Blue)
ACCENT_SOFT = "rgba(98,140,255,0.14)"
WARN = "#D9A441"

# 차트 계열 색 (전략 · 벤치마크 · 지표 선). 채도를 낮춰 서로 구분되면서 튀지 않게
SERIES = ["#628CFF", "#D9A441", "#39B98A", "#B38CFF", "#4FC1D6", "#E39A6D", "#8A97AB"]
MA_COLORS = {5: "#D9A441", 20: "#4FC1D6", 60: "#B38CFF", 120: "#8A97AB"}

# --- 글꼴 · 크기 ---------------------------------------------------------------
FONT = ("'Pretendard Variable', Pretendard, -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', "
        "'Malgun Gothic', 'Noto Sans KR', sans-serif")
FONT_URL = "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css"

# --- 모양 -----------------------------------------------------------------
RADIUS = "8px"            # 카드
RADIUS_SM = "6px"         # 버튼 · 입력칸 · 작은 칩
SPACE = "16px"            # 기본 간격


def change_color(value) -> str:
    """수치 부호 → 색 (양수 초록 · 음수 빨강 · 0/없음 회색)"""
    try:
        if value is None or value != value or value == 0:   # value != value → NaN
            return MUTED
    except Exception:
        return MUTED
    return POS if value > 0 else NEG


def js_theme() -> dict:
    """트레이딩뷰 엔진 차트(chart.js)에 넘겨줄 색"""
    return {"bg": SURFACE, "text": MUTED, "grid": LINE_SOFT, "line": LINE, "up": POS, "down": NEG,
            "accent": ACCENT, "strong": TEXT, "ma": {str(k): v for k, v in MA_COLORS.items()},
            "font": FONT}
