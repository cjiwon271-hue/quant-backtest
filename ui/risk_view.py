"""
ui/risk_view.py : '⚠️ 리스크' 탭 화면
==========================================================================
분석 방법 2가지
  ① 위험 지표 · 몬테카를로 : 사이드바 백테스트 결과의 VaR/CVaR, 롤링 샤프·변동성, 1년 뒤 시나리오
                             (+ 변동성 타겟팅을 켜면 원래 전략과 나란히 비교)
  ② 한·미 포트폴리오 상관관계 : 나스닥 종목 + 코스피 종목을 섞었을 때 원화 기준으로 얼마나 같이 움직이나
"""

import math
import traceback

import numpy as np
import pandas as pd
import streamlit as st

import config
from services.error_log import log_error
from services.risk import CorrelationOutput, RiskOutput, VolTargetConfig, run_portfolio_correlation, run_risk
from services.runner import BacktestSettings, RunnerError
from ui import charts

MODES = ["① 위험 지표 · 몬테카를로", "② 한·미 포트폴리오 상관관계"]
GUIDES = {
    MODES[0]: "📉 **VaR 95%** = 100일 중 95일은 이보다 덜 잃는 하루 손실선, **CVaR** = 나머지 최악의 5일 평균 손실. "
              "몬테카를로는 과거 수익률을 섞어 만든 '가능한 미래' 1000개예요 (예측이 아니라 범위 감각).",
    MODES[1]: "🔗 상관계수가 **낮을수록(0 근처·파랑)** 섞었을 때 위험이 줄어요. 미국 주식은 **원화 환산** 시 "
              "환율 효과가 더해져 한국 주식과의 상관이 달라질 수 있어요.",
}


def _pct(value, signed=False) -> str:
    if value is None or not math.isfinite(value):
        return "-"
    value = round(value, 4) + 0.0
    return f"{value * 100:+.2f}%" if signed else f"{value * 100:.2f}%"


def _num(value) -> str:
    if value is None or not math.isfinite(value):
        return "-"
    return f"{round(value, 2) + 0.0:.2f}"


def _run(state_key, error_key, func, *args):
    try:
        with st.spinner("계산하는 중... (몇 초 걸려요)"):
            st.session_state[state_key] = func(*args)
            st.session_state.pop(error_key, None)
    except RunnerError as error:
        st.session_state[error_key] = str(error)
        st.session_state.pop(state_key, None)
    except Exception:
        log_error(traceback.format_exc())
        st.session_state[error_key] = "예상하지 못한 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)"
        st.session_state.pop(state_key, None)


# ---------------------------------------------------------------------------
# ① 위험 지표 · 몬테카를로
# ---------------------------------------------------------------------------
def _render_risk(settings: BacktestSettings | None):
    st.markdown("사이드바의 **종목 · 기간 · 전략 · 거래비용 · 통화** 설정으로 백테스트한 결과의 위험을 분석해요.")
    with st.container(border=True):
        st.markdown("**⚖️ 변동성 타겟팅** — 시장이 출렁일 땐 비중을 줄이고 잔잔할 땐 늘려, 위험을 목표 수준에 맞춰요.")
        c1, c2, c3, c4 = st.columns([1.2, 1.4, 1.2, 1.2])
        enabled = c1.checkbox("변동성 타겟팅 사용", key="vt_on", value=False)
        target = c2.slider("목표 변동성 (연)", 5, 30, 10, 1, format="%d%%", key="vt_target", disabled=not enabled)
        lookback = c3.selectbox("변동성 측정 기간", [20, 60], key="vt_lookback", disabled=not enabled,
                                format_func=lambda d: f"최근 {d}거래일")
        max_weight = c4.selectbox("최대 비중", [1.0, 1.5, 2.0], key="vt_max", disabled=not enabled,
                                  format_func=lambda w: f"{w:.0%}" + (" (레버리지)" if w > 1 else ""))
    c1, c2, c3, c4 = st.columns([1.2, 1.4, 1.2, 1.2])
    window = c1.selectbox("롤링 기간", [63, 126, 252], index=1, key="risk_window",
                          format_func=lambda d: {63: "3개월 (63일)", 126: "6개월 (126일)", 252: "1년 (252일)"}[d])
    block = c2.selectbox("몬테카를로 리샘플링 방식", [1, 20], key="mc_block",
                         format_func=lambda b: "하루씩 무작위 (기본)" if b == 1 else "20일 묶음 (변동성 군집 반영)")
    seed = c3.number_input("난수 씨앗", min_value=0, max_value=9999, value=42, step=1, key="mc_seed",
                           help="같은 숫자면 매번 같은 시뮬레이션 결과가 나와요")
    c4.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c4.button("⚠️ 리스크 분석 실행", key="risk_btn", type="primary", width="stretch"):
        if settings is None:
            st.session_state["risk_error"] = "사이드바에서 종목을 먼저 입력해 주세요."
        else:
            vol = VolTargetConfig(enabled=enabled, target=target / 100, lookback=lookback, max_weight=max_weight)
            _run("risk_result", "risk_error", run_risk, settings, vol, window, 1000, block, int(seed))

    if "risk_error" in st.session_state:
        st.error(f"😥 {st.session_state['risk_error']}")
        return
    r: RiskOutput | None = st.session_state.get("risk_result")
    if r is None:
        st.info("👆 **⚠️ 리스크 분석 실행**을 누르면 결과가 나와요.")
        return
    current_vol = VolTargetConfig(enabled=enabled, target=target / 100, lookback=lookback, max_weight=max_weight)
    if settings is not None and (settings != r.settings or current_vol != r.vol_config or window != r.window):
        st.info("🔄 설정이 바뀌었어요. **⚠️ 리스크 분석 실행**을 다시 누르면 새 결과가 나와요.")
    for message in r.warnings:
        st.warning(message, icon="⚠️")

    names = [res.name for res in r.results]
    strat, bh = names[0], names[-1]
    symbol = config.CURRENCY_SYMBOLS[r.currency]

    # --- 카드 ---
    st.markdown("#### 📉 하루 최대 손실 추정 (95%)")
    focus = names[1] if r.vol_config.enabled else strat
    t = r.table
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("VaR 95% (하루)", _pct(t.loc["VaR 95% (하루)", focus]), border=True,
              delta=f"{(t.loc['VaR 95% (하루)', focus] - t.loc['VaR 95% (하루)', bh]) * 100:+.2f}%p vs B&H",
              delta_color="inverse", help="100일 중 95일은 하루 손실이 이보다 작아요")
    c2.metric("CVaR 95% (하루)", _pct(t.loc["CVaR 95% (하루)", focus]), border=True,
              delta=f"{(t.loc['CVaR 95% (하루)', focus] - t.loc['CVaR 95% (하루)', bh]) * 100:+.2f}%p vs B&H",
              delta_color="inverse", help="가장 나쁜 5% 날들의 평균 손실 (꼬리 위험)")
    var_amount = t.loc["VaR 95% (하루)", focus] * r.capital
    c3.metric(f"VaR 금액 ({symbol}{r.capital:,.0f} 기준)", f"{symbol}{var_amount:,.0f}", border=True,
              help="하루에 이 금액 넘게 잃는 날은 100일 중 5일 정도")
    c4.metric("연환산 변동성", _pct(t.loc["연환산 변동성", focus]), border=True,
              delta=f"{(t.loc['연환산 변동성', focus] - t.loc['연환산 변동성', bh]) * 100:+.2f}%p vs B&H",
              delta_color="inverse")
    st.caption(f"카드 기준: **{focus}**. 손실은 양수로 표시해요 (2.00% = 하루 2% 손실). 현금으로 쉬는 날(수익률 0)도 포함한 전체 기간 기준이에요.")

    # --- 비교 표 ---
    percent_rows = {"VaR 95% (하루)", "CVaR 95% (하루)", "정규분포 가정 VaR", "연환산 변동성", "MDD", "누적수익률", "평균 비중"}
    view = pd.DataFrame({
        col: [(_pct(t.loc[row, col], signed=row in ("MDD", "누적수익률")) if row in percent_rows
               else f"{symbol}{t.loc[row, col]:,.0f}" if row.startswith("VaR 금액") else _num(t.loc[row, col]))
              for row in t.index]
        for col in t.columns
    }, index=t.index)
    st.dataframe(view, width="stretch")
    hist_vs_normal = t.loc["VaR 95% (하루)", strat] - t.loc["정규분포 가정 VaR", strat]
    if math.isfinite(hist_vs_normal) and hist_vs_normal > 0:
        st.caption("📌 실제(역사적) VaR 이 정규분포 가정 VaR 보다 커요 → 극단적인 손실이 '종 모양' 가정보다 자주 났다는 뜻 (두꺼운 꼬리).")

    # --- 변동성 타겟팅 비중 ---
    if r.vol_config.enabled and r.weights is not None:
        st.markdown("#### ⚖️ 변동성 타겟팅 비중")
        st.caption(
            f"목표 {r.vol_config.target:.0%} ÷ 최근 {r.vol_config.lookback}거래일 변동성 = 비중 (최대 {r.vol_config.max_weight:.0%}, "
            "10% 단위). 비중은 **어제까지의 데이터**로 정해 오늘 적용해요. 전략이 현금일 땐 비중과 상관없이 0이라 "
            "전체 기간 변동성은 목표보다 낮게 나올 수 있어요."
        )
        weight_view = pd.DataFrame({"변동성 타겟 비중": r.weights, "실제 보유 비중": r.results[1].position})
        st.line_chart(weight_view * 100, height=220, y_label="비중 (%)")

    # --- 롤링 ---
    st.markdown(f"#### 🔄 롤링 지표 (최근 {r.window}거래일씩)")
    left, right = st.columns(2)
    left.plotly_chart(charts.rolling_chart(r.rolling, "샤프지수", "롤링 샤프지수", hline=1.0, hline_text="1.0 (양호 기준)"),
                      width="stretch")
    right.plotly_chart(charts.rolling_chart(r.rolling, "변동성", "롤링 변동성 (%)", percent=True,
                                            hline=r.vol_config.target if r.vol_config.enabled else None,
                                            hline_text="목표 변동성"),
                       width="stretch")

    # --- 몬테카를로 ---
    mc = r.mc
    st.markdown(f"#### 🎲 몬테카를로 시뮬레이션 — 향후 1년 ({mc['n_sims']:,}회)")
    st.caption(f"대상: **{r.mc_target}**. 과거 일별 수익률을 "
               + ("하루씩 무작위로" if mc["block"] == 1 else f"{mc['block']}일 묶음으로")
               + " 다시 뽑아 앞으로 252거래일을 상상했어요. 과거와 비슷한 시장이 이어진다는 가정이라 '예측'이 아니라 '가능한 범위'예요.")
    sc = mc["scenarios"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("😰 최악 시나리오 (하위 5%)", _pct(sc["최악 (하위 5%)"], True), border=True,
              help=f"{symbol}{r.capital:,.0f} → {symbol}{r.capital * (1 + sc['최악 (하위 5%)']):,.0f}")
    c2.metric("😐 중간 시나리오 (50%)", _pct(sc["중간 (50%)"], True), border=True,
              help=f"{symbol}{r.capital:,.0f} → {symbol}{r.capital * (1 + sc['중간 (50%)']):,.0f}")
    c3.metric("😄 최선 시나리오 (상위 5%)", _pct(sc["최선 (상위 5%)"], True), border=True,
              help=f"{symbol}{r.capital:,.0f} → {symbol}{r.capital * (1 + sc['최선 (상위 5%)']):,.0f}")
    c4.metric("1년 뒤 손실 확률", f"{mc['prob_loss']:.0%}", border=True,
              help=f"최대 낙폭 중간값 {_pct(mc['mdd_median'], True)}, 나쁜 쪽 5% {_pct(mc['mdd_worst5'], True)}")
    left, right = st.columns(2)
    left.plotly_chart(charts.mc_histogram_chart(mc["final"], sc), width="stretch")
    right.plotly_chart(charts.mc_fan_chart(mc["bands"], mc["samples"]), width="stretch")
    st.caption(f"가장 나쁜 경우 {_pct(sc['가장 나쁜 경우'], True)} ~ 가장 좋은 경우 {_pct(sc['가장 좋은 경우'], True)}. "
               f"1년 동안 겪을 최대 낙폭은 보통 {_pct(mc['mdd_median'], True)}, 나쁘면 {_pct(mc['mdd_worst5'], True)} 정도예요.")


# ---------------------------------------------------------------------------
# ② 한·미 포트폴리오 상관관계
# ---------------------------------------------------------------------------
def _render_correlation(settings: BacktestSettings | None):
    st.markdown("나스닥(미국) 종목과 코스피(한국) 종목을 섞은 포트폴리오에서 종목들이 **얼마나 같이 움직이는지** 원화 기준으로 봐요. "
                "기간은 사이드바의 시작일 · 종료일을 써요.")
    c1, c2 = st.columns(2)
    us_text = c1.text_input("미국 종목 (티커, 쉼표로 구분)", value="AAPL, MSFT, NVDA", key="corr_us")
    kr_text = c2.text_input("한국 종목 (이름 또는 코드, 쉼표로 구분)", value="삼성전자, SK하이닉스, NAVER", key="corr_kr")
    c1, c2, c3 = st.columns([1.5, 2.5, 1.2])
    freq = c1.radio("수익률 단위", ["주간", "일간"], horizontal=True, key="corr_freq",
                    help="한국 장은 오후 3시 30분, 미국 장은 한국 시간 새벽에 끝나요. 이 시차 때문에 일간 수익률은 "
                         "상관관계가 실제보다 낮게 나오기 쉬워서 주간을 기본으로 해요.")
    c3.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c3.button("🔗 상관관계 분석", key="corr_btn", type="primary", width="stretch"):
        if settings is None:
            st.session_state["corr_error"] = "사이드바의 기간 설정을 먼저 확인해 주세요."
        else:
            _run("corr_result", "corr_error", run_portfolio_correlation,
                 us_text.split(","), kr_text.split(","), settings.start, settings.end, freq)

    if "corr_error" in st.session_state:
        st.error(f"😥 {st.session_state['corr_error']}")
        return
    c: CorrelationOutput | None = st.session_state.get("corr_result")
    if c is None:
        st.info("👆 **🔗 상관관계 분석**을 누르면 결과가 나와요.")
        return
    for message in c.warnings:
        st.warning(f"불러오지 못한 종목 → {message}", icon="⚠️")
    st.caption(f"📅 {c.period[0].date()} ~ {c.period[1].date()}  |  {c.freq} 수익률 {c.n_obs}개  |  💱 미국 종목은 원/달러 환율로 원화 환산")

    s = c.stats
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("미국 종목끼리", _num(s["미국 종목끼리 평균 상관"]), border=True, help="평균 상관계수")
    c2.metric("한국 종목끼리", _num(s["한국 종목끼리 평균 상관"]), border=True, help="평균 상관계수")
    cross, cross_local = s["미국-한국 평균 상관 (원화 기준)"], s["미국-한국 평균 상관 (각자 통화 기준)"]
    c3.metric("미국 ↔ 한국 (원화)", _num(cross), border=True,
              delta=None if not (math.isfinite(cross) and math.isfinite(cross_local)) else f"{cross - cross_local:+.2f} vs 각자 통화",
              delta_color="off", help="원화 환산 기준 vs 각자 통화(달러·원) 기준의 차이 = 환율 효과")
    c4.metric("분산 효과", _pct(s["분산 효과 (변동성 감소)"]), border=True,
              help=f"종목 평균 변동성 {_pct(s['종목 평균 변동성'])} → 동일가중 포트폴리오 {_pct(s['동일가중 포트폴리오 변동성'])}")

    st.plotly_chart(charts.correlation_heatmap(c.corr), width="stretch")
    lines = [f"동일 비중으로 섞으면 변동성이 종목 평균 {_pct(s['종목 평균 변동성'])}에서 "
             f"{_pct(s['동일가중 포트폴리오 변동성'])}로 줄어요 (분산 효과 {_pct(s['분산 효과 (변동성 감소)'])})."]
    if math.isfinite(cross) and math.isfinite(cross_local):
        if cross < cross_local - 0.02:
            lines.append("원화로 환산하면 미국-한국 상관이 낮아져요 → 한국 증시가 약할 때 원화가 약세(달러 강세)가 되는 경향 덕분에 "
                         "미국 주식이 원화 기준으로 손실을 덜어 주는 '자연 헤지' 효과가 있어요.")
        elif cross > cross_local + 0.02:
            lines.append("원화로 환산하면 미국-한국 상관이 오히려 높아졌어요 → 이 기간엔 환율이 분산 효과를 줄였어요.")
        else:
            lines.append("원화 환산 여부에 따른 상관 차이는 크지 않았어요.")
    st.info(" ".join(lines))
    with st.expander("각자 통화 기준 상관계수 보기 (환율 효과 비교용)"):
        st.dataframe(c.corr_local.round(2), width="stretch")


# ---------------------------------------------------------------------------
# 탭 전체
# ---------------------------------------------------------------------------
def render_risk_tab(settings: BacktestSettings | None):
    mode = st.radio("리스크 분석 방법", MODES, key="risk_mode", horizontal=True, label_visibility="collapsed")
    st.caption(GUIDES[mode])
    with st.expander("📖 결과 해석 방법 자세히 보기"):
        st.markdown(
            """
            - **VaR 95%** : 하루 손실이 이 값을 넘는 날은 100일 중 5일 정도. 위험의 '평소 크기'.
            - **CVaR 95%** : 그 최악의 5일의 평균 손실. VaR 보다 꼬리 위험을 잘 보여 줘요. 둘의 차이가 클수록 한 번 터질 때 크게 터져요.
            - **롤링 샤프 · 변동성** : 전체 평균에 가려진 '좋았던 시기 · 나빴던 시기'를 보여 줘요. 롤링 샤프가 자주 0 아래로 내려가면 성과가 꾸준하지 않다는 뜻.
            - **몬테카를로** : 과거 수익률 조각을 섞어 만든 가상의 1년 1000개. 최악(하위 5%) 시나리오에서도 견딜 수 있는 금액만 투자하는 게 원칙이에요.
            - **변동성 타겟팅** : 위험을 일정하게 유지하는 기법. 보통 MDD 와 VaR 이 줄고 샤프지수가 좋아지지만, 상승장에선 수익이 줄 수 있어요.
            - **상관관계** : 1 = 같이 움직임, 0 = 무관, -1 = 반대. 상관이 낮은 자산을 섞을수록 같은 수익에 위험이 줄어요 (분산 효과).
            """
        )
    if mode == MODES[0]:
        _render_risk(settings)
    else:
        _render_correlation(settings)
