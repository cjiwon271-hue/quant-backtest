"""
ui/results.py : 백테스트 결과 화면 (지표 카드, 차트 배치, 표)
==========================================================================
화면 순서
  0. 제목 줄 (종목 · 기간 · 전략 요약)
  1. 핵심 지표 카드 4개 (누적수익률, CAGR, MDD, 샤프지수) + Buy & Hold 대비 차이
  2. 누적수익률 비교 차트
  3. 주가 + 매수/매도 시점 차트
  4. 낙폭 차트
  5. 성과지표 비교 표 (+ 거래 내역)
"""

import math

import pandas as pd
import streamlit as st

import config
from backtest import format_metric
from services.runner import RunOutput
from strategies import STRATEGIES
from ui import charts


def _fmt_pct(value: float) -> str:
    return "-" if value is None or not math.isfinite(value) else f"{value * 100:+,.2f}%"


def render_header(out: RunOutput):
    """결과 맨 위 요약 줄"""
    s = out.settings
    spec = STRATEGIES[s.strategy]
    param_text = " · ".join(f"{p.label.split(' (')[0]} {s.param_dict[p.name]}" for p in spec.params)
    # 미국 종목은 이름과 티커가 같으므로(AAPL) 티커 표시를 한 번만
    chip = "" if s.name == s.ticker else f" <span class='ticker-chip'>{s.ticker}</span>"
    st.markdown(f"### {s.name}{chip}", unsafe_allow_html=True)
    st.caption(
        f"{out.prices.index[0].date()} ~ {out.prices.index[-1].date()} ({len(out.prices):,}거래일)"
        f"  |  {spec.name} ({param_text})"
        f"  |  거래비용 {s.cost_rate * 100:.2f}%"
        f"  |  {'다음 날 종가 체결(보수적)' if s.execution_lag > 1 else '신호일 종가 체결'}"
        f"  |  {config.CURRENCY_NAMES[s.currency]}{' · 환율 반영' if out.converted else ''}"
    )
    for message in out.warnings:
        st.warning(message)


def render_metric_cards(out: RunOutput):
    """핵심 지표 카드 4개. 아래 작은 글씨 = Buy & Hold 대비 차이"""
    strat, bh = out.metrics[out.strategy.name], out.metrics[out.buy_hold.name]
    cards = [
        ("누적수익률", "%p", "기간 전체 수익률"),
        ("CAGR", "%p", "연평균 복리 수익률"),
        ("MDD", "%p", "최고점 대비 최대 낙폭 (0에 가까울수록 좋음)"),
        ("샤프지수", "", "위험 대비 수익 (1 이상이면 양호)"),
    ]
    columns = st.columns(4)
    for col, (name, unit, help_text) in zip(columns, cards):
        value, base = strat[name], bh[name]
        delta = None
        if math.isfinite(value) and math.isfinite(base):
            diff = value - base
            delta = f"{diff * 100:+.2f}%p vs B&H" if unit else f"{diff:+.2f} vs B&H"
        col.metric(name, format_metric(name, value), delta=delta, help=help_text, border=True)


def render_metrics_table(out: RunOutput):
    """성과지표 비교 표 (모든 값을 보기 좋은 글자로 바꿔서 표시)"""
    raw = out.metrics
    table = pd.DataFrame(
        {col: [format_metric(metric, raw.loc[metric, col]) for metric in raw.index] for col in raw.columns},
        index=raw.index,
    )
    symbol = config.CURRENCY_SYMBOLS[out.settings.currency]
    table = table.rename(index={"최종 금액": f"최종 금액 ({symbol}{config.INITIAL_CAPITAL_BY_CURRENCY[out.settings.currency]:,} 투자 시)"})
    st.dataframe(table, width="stretch")
    st.caption("※ 벤치마크(지수)는 직접 거래할 수 없어 거래비용 없이 계산했어요. 승률은 '매수→매도' 한 번을 1건으로 셉니다.")


def render_cautions():
    """결과를 해석할 때 꼭 알아야 할 백테스트의 한계 (퀀트 면접 단골 질문이기도 해요)"""
    with st.expander("결과 해석 시 주의할 점 (백테스트의 한계)"):
        st.markdown(
            """
            - **과최적화(Overfitting)** : 슬라이더를 돌려 이 기간에 가장 좋은 숫자를 찾으면, 과거에만 딱 맞고
              미래에는 안 맞을 가능성이 커요. 찾은 설정을 **다른 기간·다른 종목**에서도 확인해 보세요.
            - **생존 편향 · 사후 선택** : 종목 검색에는 지금 상장된 회사만 나와요. 상장폐지된 회사는 빠져 있고,
              오늘 잘 알려진 종목(AAPL, 삼성전자)은 이미 '살아남아 성공한' 회사라 과거 성과가 좋아 보이기 쉬워요.
            - **배당 차이** : 종목은 배당이 반영된 수정주가, 벤치마크 지수(^GSPC, ^KS11 등)는 배당이 빠진
              가격지수예요. 그래서 종목 쪽이 연 1~2% 정도 유리하게 보일 수 있어요.
            - **체결 가정** : 기본은 '신호가 나온 날 종가에 체결'이에요. '시험 조건'의 **보수적 체결**로 하루 늦춰도
              결과가 비슷한지 확인하면 더 믿을 만해요. 호가 차이·세금은 거래비용 하나로 단순화했어요.
            - **샤프지수** : 무위험수익률을 0%로 가정해서 실제보다 조금 높게 나와요.
            """
        )


def render_trades(out: RunOutput):
    """거래 내역 (접었다 펴는 상자)"""
    trades = out.strategy.trades
    with st.expander(f"거래 내역 보기 ({len(trades)}건)"):
        if trades.empty:
            st.info("이 기간에는 매매가 한 번도 없었어요.")
            return
        view = trades.copy()
        view["매수일"] = pd.to_datetime(view["매수일"]).dt.date
        view["매도일"] = view["매도일"].apply(lambda d: "보유 중" if d is None or pd.isna(d) else pd.Timestamp(d).date())
        view["수익률"] = view["수익률"].map(_fmt_pct)
        st.dataframe(view.drop(columns=["보유중"]), width="stretch", hide_index=True)


def render_result(out: RunOutput):
    """결과 화면 전체"""
    render_header(out)
    render_metric_cards(out)

    st.markdown("#### 누적수익률 비교")
    st.plotly_chart(charts.equity_chart(out.curves, out.strategy.name, out.buy_hold.name), width="stretch")

    st.markdown("#### 주가와 매수 · 매도 시점")
    s = out.settings
    rsi_levels = (s.param_dict["oversold"], s.param_dict["overbought"]) if s.strategy == "rsi" else None
    st.plotly_chart(
        charts.price_chart(out.prices, out.trade_points, out.indicators,
                           config.CURRENCY_SYMBOLS[out.price_currency], rsi_levels),
        width="stretch",
    )

    st.markdown("#### 낙폭 (Drawdown)")
    st.plotly_chart(charts.drawdown_chart([out.strategy, out.buy_hold]), width="stretch")

    st.markdown("#### 성과지표 비교")
    render_metrics_table(out)
    render_trades(out)
    render_cautions()


def render_welcome():
    """아직 실행하기 전 첫 화면 (빈 상태): 무엇을 하면 되는지 3단계로"""
    from ui.components import empty_state
    empty_state("아직 실행한 백테스트가 없어요",
                "위쪽 '시험 조건' 상자에서 종목 · 기간 · 전략을 확인하고 <b>백테스트 실행</b>을 눌러 주세요.")
    cols = st.columns(3)
    guides = [
        ("01  종목 고르기", "미국은 티커(AAPL), 한국은 종목명(삼성전자)으로 검색해요."),
        ("02  전략 고르기", "이동평균 교차 · 모멘텀 · RSI 중 하나를 고르고 슬라이더로 숫자를 바꿔 보세요."),
        ("03  결과 보기", "수익률 · 낙폭 · 매매 시점을 Buy & Hold, 시장 지수와 비교해요."),
    ]
    for col, (title, text) in zip(cols, guides):
        with col.container(border=True):
            st.markdown(f"**{title}**")
            st.caption(text)