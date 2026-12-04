"""
ui/guide.py : 탭마다 맨 위에 보이는 '이 탭은 뭘 하는 곳인지' 안내
==========================================================================
특히 '백테스트' 와 '전략 실험실' 이 헷갈리지 않도록 두 탭에 같은 비교 카드를 보여줘요.
"""

import streamlit as st

from ui import theme as T

INTRO = {
    "market": ("시세", "지금 가격과 차트를 봐요. 코인은 실시간, 주식은 지연 시세예요."),
    "backtest": ("백테스트", "기본 전략 3개로 과거에 얼마나 벌었을지 확인해요."),
    "lab": ("전략 실험실", "전략 카드를 고르고 숫자만 바꿔 나만의 규칙을 시험해요."),
    "optimization": ("최적화", "전략 숫자를 여러 개 시험하고, 미래에도 통했는지 확인해요."),
    "risk": ("리스크", "얼마나 벌지가 아니라 얼마나 잃을 수 있는지 봐요."),
    "selfcheck": ("앱 점검", "앱이 제대로 계산하는지 버튼 하나로 점검해요."),
}

CSS = f"""
<style>
  .tab-intro {{ margin:0 0 16px; }}
  .tab-intro .t {{ font-weight:700; font-size:20px; color:var(--text); letter-spacing:-0.02em; }}
  .tab-intro .d {{ font-size:14px; color:var(--text-2); margin-top:4px; line-height:1.55; max-width:720px; }}
  .sec {{ display:flex; align-items:center; gap:8px; margin:24px 0 4px; }}
  .sec .num {{ min-width:22px; height:22px; padding:0 4px; border-radius:8px; background:var(--surface-2); color:var(--text);
              font-size:12px; font-weight:700; display:flex; align-items:center; justify-content:center; flex:0 0 auto; }}
  .sec .tt {{ font-size:16px; font-weight:700; color:var(--text); letter-spacing:-0.01em; }}
  .sec-d {{ font-size:14px; color:var(--text-2); margin:0 0 12px 32px; line-height:1.5; }}
  .vs {{ display:grid; grid-template-columns:1fr 1fr; gap:8px; margin:0 0 16px; }}
  @media (max-width:640px) {{ .vs {{ grid-template-columns:1fr; }} }}
  .vs > div {{ background:var(--surface); border-radius:var(--r-card); padding:12px 16px;  font-size:14px;
              color:var(--text-2); line-height:1.6; }}
  .vs > div.on {{  }}
  .vs .h {{ font-weight:700; color:var(--text); font-size:16px; margin-bottom:4px; }}
  .vs .here {{ font-size:12px; font-weight:600; color:var(--text-2); background:var(--surface-2); border-radius:999px;
              padding:0 4px; margin-left:4px; vertical-align:middle; }}
  .vs ul {{ margin:4px 0 0; padding-left:16px; }}
  .vs b {{ color:var(--text); }}
</style>
"""


def tab_intro(kind: str):
    """화면 맨 위 제목 + 한 줄 설명 (모든 화면이 같은 모양: ui/components.page_header)"""
    from ui.components import page_header
    title, text = INTRO[kind]
    st.markdown(CSS, unsafe_allow_html=True)
    page_header(title, text)


def section(num, title: str, desc: str | None = None):
    """번호 동그라미가 붙은 단계 제목 (예: ① 전략 고르기)"""
    html = f"<div class='sec'><span class='num'>{num}</span><span class='tt'>{title}</span></div>"
    if desc:
        html += f"<div class='sec-d'>{desc}</div>"
    st.markdown(CSS + html, unsafe_allow_html=True)


def compare_popover(current: str):
    """'백테스트와 뭐가 달라요?' 작은 버튼 → 누르면 두 탭 비교 카드 (화면을 차지하지 않게)"""
    other = "전략 실험실" if current == "backtest" else "백테스트"
    with st.popover(f"{other} 탭과 뭐가 달라요?"):
        backtest_vs_lab(current)


def backtest_vs_lab(current: str):
    """
    '백테스트' 와 '전략 실험실' 차이를 나란히 보여주는 카드 (current = 'backtest' 또는 'lab', 지금 탭에 파란 테두리)
    """
    here = "<span class='here'>지금 여기</span>"
    st.markdown(
        CSS + f"""<div class='vs'>
          <div class='{"on" if current == "backtest" else ""}'>
            <div class='h'>백테스트 {here if current == "backtest" else ""}</div>
            <b>정해진 전략</b>을 골라 <b>숫자만</b> 바꿔요.
            <ul><li>전략 3개 중 선택 → '시험 조건' 상자의 슬라이더로 숫자 조절</li>
                <li>결과: 수익률 · 낙폭 · 매매 시점 · 시장 지수와 비교</li>
                <li>이럴 때: "20일선/60일선 교차 전략, 삼성전자에서 통했을까?"</li></ul>
          </div>
          <div class='{"on" if current == "lab" else ""}'>
            <div class='h'>전략 실험실 {here if current == "lab" else ""}</div>
            <b>규칙을 직접</b> 만들어요. 지표 · 조건을 레고처럼 조합해요.
            <ul><li>매수 조건 · 매도 조건을 원하는 만큼 추가 (RSI, 볼린저, MACD, 거래량 …)</li>
                <li>결과: 내 규칙 vs 기존 전략 3개 vs 그냥 들고 있기 + 여러 종목에 한 번에</li>
                <li>이럴 때: "RSI 30 아래 + 200일선 위에서 사면 어떨까?"</li></ul>
          </div>
        </div>
        <div style='font-size:12px;color:var(--text-2);margin:-8px 0 8px'>
          두 화면 모두 위쪽 <b>'시험 조건'</b> 상자의 종목 · 기간 · 거래비용을 같이 써요.
        </div>""",
        unsafe_allow_html=True,
    )
