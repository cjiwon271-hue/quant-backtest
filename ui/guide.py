"""
ui/guide.py : 탭마다 맨 위에 보이는 '이 탭은 뭘 하는 곳인지' 안내
==========================================================================
특히 '백테스트' 와 '전략 실험실' 이 헷갈리지 않도록 두 탭에 같은 비교 카드를 보여줘요.
"""

import streamlit as st

INTRO = {
    "market": ("📈 시세", "지금 가격과 차트를 보는 곳이에요. 코인은 실시간, 주식은 몇 분 늦은 무료 시세예요."),
    "backtest": ("📊 백테스트", "이미 만들어 둔 전략 3개(이동평균 교차 · 모멘텀 · RSI) 중 하나를 골라, "
                 "숫자만 바꿔 가며 과거에 얼마나 벌었을지 확인해요."),
    "lab": ("🧪 전략 실험실", "지표와 조건을 직접 조합해 '나만의 매수 · 매도 규칙'을 만들고, "
            "기존 전략 · 여러 종목과 비교해요."),
    "optimization": ("🎯 최적화", "전략 숫자(예: 이동평균 20일/60일)를 여러 개 시험해 어떤 조합이 좋았는지, "
                     "그 결과가 미래에도 통했는지(과최적화 아닌지) 확인해요."),
    "risk": ("⚠️ 리스크", "수익이 아니라 '얼마나 잃을 수 있는지'를 봐요. 하루 최악 손실, 1년 뒤 시나리오, 종목끼리 같이 움직이는 정도를 보여줘요."),
    "selfcheck": ("🩺 자가 진단", "앱이 제대로 계산하는지 버튼 하나로 스스로 점검해요."),
}

CSS = """
<style>
  .tab-intro { background:#fff; border-radius:14px; padding:.75rem 1rem; margin:0 0 .8rem; }
  .tab-intro .t { font-weight:800; font-size:1rem; color:#191F28; }
  .tab-intro .d { font-size:.86rem; color:#4E5968; margin-top:.15rem; line-height:1.5; }
  .vs { display:grid; grid-template-columns:1fr 1fr; gap:.5rem; margin:0 0 1rem; }
  @media (max-width:640px) { .vs { grid-template-columns:1fr; } }
  .vs > div { background:#fff; border-radius:14px; padding:.75rem .9rem; border:2px solid transparent; font-size:.84rem;
              color:#4E5968; line-height:1.55; }
  .vs > div.on { border-color:#3182F6; }
  .vs .h { font-weight:800; color:#191F28; font-size:.95rem; margin-bottom:.25rem; }
  .vs .here { font-size:.7rem; font-weight:700; color:#3182F6; background:#E8F3FF; border-radius:999px; padding:.05rem .45rem;
              margin-left:.3rem; vertical-align:middle; }
  .vs ul { margin:.2rem 0 0; padding-left:1.1rem; }
</style>
"""


def tab_intro(kind: str):
    """탭 맨 위 한 줄 안내 카드"""
    title, text = INTRO[kind]
    st.markdown(CSS + f"<div class='tab-intro'><div class='t'>{title}</div><div class='d'>{text}</div></div>",
                unsafe_allow_html=True)


def backtest_vs_lab(current: str):
    """
    '백테스트' 와 '전략 실험실' 차이를 나란히 보여주는 카드 (current = 'backtest' 또는 'lab', 지금 탭에 파란 테두리)
    """
    here = "<span class='here'>지금 여기</span>"
    st.markdown(
        CSS + f"""<div class='vs'>
          <div class='{"on" if current == "backtest" else ""}'>
            <div class='h'>📊 백테스트 {here if current == "backtest" else ""}</div>
            <b>정해진 전략</b>을 골라 <b>숫자만</b> 바꿔요.
            <ul><li>전략 3개 중 선택 → 왼쪽 사이드바 슬라이더로 기간 숫자 조절</li>
                <li>결과: 수익률 · 낙폭 · 매매 시점 · 시장 지수와 비교</li>
                <li>이럴 때: "20일선/60일선 교차 전략, 삼성전자에서 통했을까?"</li></ul>
          </div>
          <div class='{"on" if current == "lab" else ""}'>
            <div class='h'>🧪 전략 실험실 {here if current == "lab" else ""}</div>
            <b>규칙을 직접</b> 만들어요. 지표 · 조건을 레고처럼 조합해요.
            <ul><li>매수 조건 · 매도 조건을 원하는 만큼 추가 (RSI, 볼린저, MACD, 거래량 …)</li>
                <li>결과: 내 규칙 vs 기존 전략 3개 vs 그냥 들고 있기 + 여러 종목에 한 번에</li>
                <li>이럴 때: "RSI 30 아래 + 200일선 위에서 사면 어떨까?"</li></ul>
          </div>
        </div>
        <div style='font-size:.78rem;color:#8B95A1;margin:-.5rem 0 1rem'>
          두 탭 모두 <b>종목 · 기간 · 거래비용</b>은 왼쪽 사이드바 설정을 같이 써요. (폰에서는 왼쪽 위 » 를 누르면 나와요)
        </div>""",
        unsafe_allow_html=True,
    )
