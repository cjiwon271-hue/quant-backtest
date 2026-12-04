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
BG = "#080D18"            # 메인 배경
BG_2 = "#0D1422"          # 보조 배경 (데스크톱 왼쪽 메뉴 · 아래 메뉴)
SURFACE = "#131D2D"       # 카드 배경
SURFACE_2 = "#192438"     # 한 단계 위 (입력칸 · 마우스 올림 · 선택됨)
LINE = "#1F2B40"          # 얇은 테두리
LINE_SOFT = "#172133"     # 아주 옅은 구분선 · 차트 격자
TEXT = "#F4F6FA"          # 주요 텍스트
TEXT_2 = "#A0AEC0"        # 보조 텍스트 (설명 · 라벨)
MUTED = "#A0AEC0"         # 라벨 · 축 글자 (보조 텍스트와 같은 단계)
FAINT = "#69778B"         # 약한 텍스트 (단위 · 각주 · 측정 기준)
POS = "#36B98A"           # 긍정 / 상승
NEG = "#E16D79"           # 부정 / 하락 · 손실
NEUTRAL = "#A0AEC0"       # 중립
ACCENT = "#638BFF"        # 포인트 (Primary Blue) — 중요한 데이터 · 선택 상태에만
ACCENT_2 = "#50B8D4"      # 보조 포인트 (Secondary Cyan)
ACCENT_SOFT = "rgba(99,139,255,0.16)"
WARN = "#D9A441"

# 차트 계열 색: 채도를 낮춰 서로 구분되면서 튀지 않게 (첫 색 = 주인공 데이터)
SERIES = ["#638BFF", "#D9A441", "#50B8D4", "#B38CFF", "#36B98A", "#E39A6D", "#8A97AB"]
MA_COLORS = {5: "#D9A441", 20: "#50B8D4", 60: "#B38CFF", 120: "#8A97AB"}

# --- 글꼴 · 크기 ---------------------------------------------------------------
# 영문 · 숫자는 Inter, 한글은 Pretendard (Inter 에 없는 한글 글자는 자동으로 Pretendard 로)
FONT = ("'Inter Variable', Inter, 'Pretendard Variable', Pretendard, -apple-system, BlinkMacSystemFont, "
        "'Apple SD Gothic Neo', 'Malgun Gothic', 'Noto Sans KR', sans-serif")
FONT_URL = "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css"
FONT_URL_INTER = "https://cdn.jsdelivr.net/npm/@fontsource-variable/inter@5/index.css"

# --- 모양 · 간격 (8px 기준) ---------------------------------------------------
RADIUS = "8px"            # 카드
RADIUS_SM = "6px"         # 버튼 · 입력칸
RADIUS_XS = "4px"         # 작은 칩 · 배지
SPACE = 8                 # 기본 간격 단위 (px). 간격은 8의 배수로: 8 · 16 · 24 · 32
MOTION = "180ms"          # 애니메이션 기본 길이 (150~250ms)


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
            "accent": ACCENT, "accent2": ACCENT_2, "strong": TEXT, "ma": {str(k): v for k, v in MA_COLORS.items()},
            "font": FONT}
