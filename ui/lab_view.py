"""
ui/lab_view.py : '🧪 전략 실험실' 탭 화면
==========================================================================
화면 구성
  0. 예시 불러오기 · JSON 파일 불러오기
  1. 규칙 편집기 : 🟢 매수 규칙 / 🔴 매도 규칙 — 조건 한 줄 = [지표][기간] [크다·작다·돌파] [지표 또는 숫자][기간/값]
  2. 규칙 요약 문장 + JSON 저장 버튼
  3. 실행 : ① 기존 전략과 비교 (사이드바 종목)  ② 나스닥 · 코스피 종목에 한 번에

Streamlit 에서 '늘었다 줄었다 하는 입력칸'을 다루는 방법
  - 규칙 전체를 st.session_state["lab"]["rules"] 에 보관합니다.
  - 매번 화면을 그릴 때 입력칸 값을 읽어서 rules 를 최신으로 갱신합니다.
  - 조건 추가/삭제 · 예시/파일 불러오기처럼 '칸 개수나 내용이 통째로 바뀌는' 경우엔
    입력칸 이름(key)에 붙은 버전 번호(ver)를 올려 새 입력칸으로 다시 그립니다.
"""

import copy
import math
import traceback

import pandas as pd
import streamlit as st

import config
from backtest import format_metric
from services.error_log import log_error
from services.lab import (
    DEFAULT_RULES, EXAMPLES, LEFT_TYPES, LOGICS, MAX_CONDITIONS, OPERANDS, OPS, RIGHT_TYPES,
    LabCompareOutput, LabMultiOutput, default_condition, rules_from_json, rules_to_json, rules_to_text,
    run_lab_compare, run_lab_multi, validate_rules,
)
from services.runner import BacktestSettings, RunnerError
from ui import charts

MODES = ["① 기존 전략과 비교 (사이드바 종목)", "② 나스닥 · 코스피 종목에 한 번에"]


# ---------------------------------------------------------------------------
# 상태 관리
# ---------------------------------------------------------------------------
def _state() -> dict:
    if "lab" not in st.session_state:
        st.session_state["lab"] = {"ver": 0, "rules": copy.deepcopy(DEFAULT_RULES), "loaded_file": None, "message": None}
    return st.session_state["lab"]


def _replace_rules(rules: dict, message: tuple | None = None):
    """규칙을 통째로 바꾸고 입력칸을 새로 그림 (버전 번호 올리기)"""
    lab = _state()
    lab["rules"] = copy.deepcopy(rules)
    lab["ver"] += 1
    lab["message"] = message
    st.rerun()


# ---------------------------------------------------------------------------
# 규칙 편집기
# ---------------------------------------------------------------------------
def _operand_widgets(prefix: str, op: dict, types: list, col_type, col_num, show_label: bool) -> dict:
    """지표 고르기 + 기간(또는 숫자) 입력칸"""
    vis = "visible" if show_label else "collapsed"
    kind = col_type.selectbox("지표", types, index=types.index(op["type"]) if op["type"] in types else 0,
                              format_func=lambda k: OPERANDS[k][0], key=f"{prefix}_type", label_visibility=vis)
    _, needs_period, default_period, _ = OPERANDS[kind]
    # 입력칸 이름에 지표 종류를 붙여서, 지표를 바꾸면 그 지표의 기본값으로 새로 시작하게 함
    if kind == "value":
        start = float(op.get("value", 30)) if op["type"] == "value" else 30.0
        value = col_num.number_input("값", value=start, step=1.0, key=f"{prefix}_value", label_visibility=vis)
        return {"type": "value", "value": float(value)}
    if needs_period:
        start = int(op.get("period") or default_period) if op["type"] == kind else default_period
        period = col_num.number_input("기간(일)", min_value=2, max_value=400, value=start, step=1,
                                      key=f"{prefix}_period_{kind}", label_visibility=vis)
        return {"type": kind, "period": int(period)}
    col_num.text_input("기간(일)", value="—", disabled=True, key=f"{prefix}_none_{kind}", label_visibility=vis)
    return {"type": kind}


def _side_editor(side: str, title: str, block: dict, ver: int):
    """매수 또는 매도 규칙 편집기. 돌려주는 값: (새 규칙 블록, 삭제할 조건 번호, 추가 버튼 눌림)"""
    st.markdown(title)
    logic = st.radio("조건 묶는 방식", list(LOGICS), index=list(LOGICS).index(block["logic"]),
                     format_func=LOGICS.get, horizontal=True, key=f"lab{ver}_{side}_logic")
    conditions, delete = [], None
    if not block["conditions"]:
        st.caption("조건이 없어요." + (" 매도 조건이 없으면 '매수 조건이 맞는 동안만' 보유해요." if side == "sell" else ""))
    for i, cond in enumerate(block["conditions"]):
        prefix = f"lab{ver}_{side}_{i}"
        cols = st.columns([2.2, 1.0, 1.6, 2.2, 1.0, 0.45])
        first = i == 0
        left = _operand_widgets(f"{prefix}_L", cond["left"], LEFT_TYPES, cols[0], cols[1], first)
        op = cols[2].selectbox("조건", list(OPS), index=list(OPS).index(cond["op"]), format_func=OPS.get,
                               key=f"{prefix}_op", label_visibility="visible" if first else "collapsed")
        right = _operand_widgets(f"{prefix}_R", cond["right"], RIGHT_TYPES, cols[3], cols[4], first)
        if first:
            cols[5].markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
        if cols[5].button("✖", key=f"{prefix}_del", help="이 조건 삭제"):
            delete = i
        conditions.append({"left": left, "op": op, "right": right})
    add = st.button("➕ 조건 추가", key=f"lab{ver}_{side}_add", disabled=len(conditions) >= MAX_CONDITIONS)
    return {"logic": logic, "conditions": conditions}, delete, add


def _render_editor() -> dict:
    """규칙 편집 영역 전체. 최신 규칙을 돌려줌"""
    lab = _state()
    ver = lab["ver"]

    # --- 예시 · 파일 불러오기 ---
    c1, c2, c3 = st.columns([2.2, 0.8, 2.4])
    example = c1.selectbox("예시 전략", list(EXAMPLES), key="lab_example")
    c2.markdown("<div style='height:1.75rem'></div>", unsafe_allow_html=True)
    if c2.button("예시 적용", key="lab_example_btn", width="stretch"):
        _replace_rules(EXAMPLES[example], ("success", f"예시 '{example}'를 불러왔어요."))
    uploaded = c3.file_uploader("📂 저장한 전략 불러오기 (JSON)", type=["json"], key="lab_upload")
    if uploaded is not None and uploaded.file_id != lab["loaded_file"]:
        lab["loaded_file"] = uploaded.file_id
        rules, errors = rules_from_json(uploaded.getvalue().decode("utf-8", errors="replace"))
        if errors:
            lab["message"] = ("error", "파일을 불러오지 못했어요 → " + " / ".join(errors))
        else:
            _replace_rules(rules, ("success", f"'{uploaded.name}'에서 전략 '{rules['name']}'을(를) 불러왔어요."))

    if lab["message"]:
        kind, text = lab["message"]
        (st.success if kind == "success" else st.error)(text)
        lab["message"] = None

    # --- 편집기 ---
    rules = lab["rules"]
    name = st.text_input("전략 이름", value=rules["name"], key=f"lab{ver}_name", max_chars=60)
    with st.container(border=True):
        buy, buy_del, buy_add = _side_editor("buy", "🟢 **매수 규칙** — 이 조건이 맞으면 다음 날 매수", rules["buy"], ver)
    with st.container(border=True):
        sell, sell_del, sell_add = _side_editor("sell", "🔴 **매도 규칙** — 이 조건이 맞으면 다음 날 매도", rules["sell"], ver)
    new_rules = {"name": name.strip() or "내 전략", "version": 1, "buy": buy, "sell": sell}
    lab["rules"] = new_rules        # 입력칸 값으로 최신화

    # --- 조건 추가 · 삭제 (칸 개수가 바뀌므로 새로 그리기) ---
    for side, delete, add in (("buy", buy_del, buy_add), ("sell", sell_del, sell_add)):
        if delete is not None:
            changed = copy.deepcopy(new_rules)
            changed[side]["conditions"].pop(delete)
            _replace_rules(changed)
        if add:
            changed = copy.deepcopy(new_rules)
            changed[side]["conditions"].append(default_condition())
            _replace_rules(changed)

    # --- 요약 · 저장 ---
    clean, errors = validate_rules(new_rules)
    c1, c2 = st.columns([4, 1])
    if errors:
        c1.error(" / ".join(errors))
    else:
        c1.info(f"📜 **{clean['name']}** : {rules_to_text(clean)}")
    c2.download_button("💾 전략 저장 (JSON)", data=rules_to_json(clean), file_name=f"{clean['name']}.json",
                       mime="application/json", key="lab_download", width="stretch", disabled=bool(errors))
    return new_rules


# ---------------------------------------------------------------------------
# 결과 화면
# ---------------------------------------------------------------------------
def _run(state_key, error_key, func, *args):
    try:
        with st.spinner("전략을 실행하는 중..."):
            st.session_state[state_key] = func(*args)
            st.session_state.pop(error_key, None)
    except RunnerError as error:
        st.session_state[error_key] = str(error)
        st.session_state.pop(state_key, None)
    except Exception:
        log_error(traceback.format_exc())
        st.session_state[error_key] = "예상하지 못한 문제가 생겼어요. (logs/app_errors.txt 에 기록됨)"
        st.session_state.pop(state_key, None)


def _pct(v, signed=True):
    if v is None or not math.isfinite(v):
        return "-"
    v = round(v, 4) + 0.0
    return f"{v * 100:+.2f}%" if signed else f"{v * 100:.2f}%"


def _render_compare(rules: dict, settings: BacktestSettings | None):
    st.caption("사이드바의 **종목 · 기간 · 거래비용 · 보수적 체결** 설정으로 내 전략과 기존 전략 3개(기본 파라미터), Buy & Hold를 비교해요.")
    if st.button("🧪 실험 실행", key="lab_run", type="primary"):
        if settings is None:
            st.session_state["lab_error"] = "사이드바에서 종목을 먼저 입력해 주세요."
        else:
            _run("lab_result", "lab_error", run_lab_compare, copy.deepcopy(rules), settings)
    if "lab_error" in st.session_state:
        st.error(f"😥 {st.session_state['lab_error']}")
        return
    out: LabCompareOutput | None = st.session_state.get("lab_result")
    if out is None:
        st.info("👆 **🧪 실험 실행**을 누르면 결과가 나와요.")
        return
    if (settings is not None and settings != out.settings) or validate_rules(rules)[0] != out.rules:
        st.info("🔄 규칙이나 설정이 바뀌었어요. **🧪 실험 실행**을 다시 누르면 새 결과가 나와요.")
    for message in out.warnings:
        st.warning(message, icon="⚠️")

    mine, bh = out.results[0].name, out.results[-1].name
    m = out.metrics
    chip = "" if out.settings.name == out.settings.ticker else f" <span class='ticker-chip'>{out.settings.ticker}</span>"
    st.markdown(f"### {out.settings.name}{chip}", unsafe_allow_html=True)
    st.caption(f"📜 {rules_to_text(out.rules)}  |  📅 {out.prices.index[0].date()} ~ {out.prices.index[-1].date()}  |  "
               f"💸 거래비용 {out.settings.cost_rate * 100:.2f}%")
    cols = st.columns(4)
    for col, name, unit in zip(cols, ["CAGR", "MDD", "샤프지수", "승률"], ["%p", "%p", "", "%p"]):
        value, base = m.loc[name, mine], m.loc[name, bh]
        delta = None
        if name != "승률" and math.isfinite(value) and math.isfinite(base):
            delta = f"{(value - base) * 100:+.2f}%p vs B&H" if unit else f"{value - base:+.2f} vs B&H"
        col.metric(f"🧪 {name}", format_metric(name, value), delta=delta, border=True)

    st.markdown("#### 📈 누적수익률 비교 (내 전략 vs 기존 전략 vs Buy & Hold)")
    st.plotly_chart(charts.equity_chart(out.curves, mine, bh), width="stretch")
    st.markdown("#### 🕯️ 내 전략의 매수 · 매도 시점")
    symbol = config.CURRENCY_SYMBOLS["KRW" if out.settings.ticker.endswith((".KS", ".KQ")) else "USD"]
    st.plotly_chart(charts.price_chart(out.prices, out.trade_points, out.indicators, symbol, out.rsi_levels),
                    width="stretch")
    st.markdown("#### 📋 성과 비교")
    table = pd.DataFrame({c: [format_metric(r, m.loc[r, c]) for r in m.index] for c in m.columns}, index=m.index)
    st.dataframe(table, width="stretch")
    best = m.loc["샤프지수"].drop(bh).astype(float).idxmax() if m.loc["샤프지수"].drop(bh).notna().any() else None
    if best:
        st.caption(f"🏆 이 종목·기간에서 샤프지수가 가장 높은 전략: **{best}**. 한 종목 결과만으로 판단하지 말고 ②에서 여러 종목으로도 확인해 보세요.")


def _render_multi(rules: dict, settings: BacktestSettings | None):
    st.caption("같은 규칙을 미국 · 한국 종목 여러 개에 **똑같이** 적용해요. 기간 · 보수적 체결은 사이드바 설정, "
               "거래비용은 시장별 기본값(미국 0.10%, 한국 0.25%), 수익률은 각 종목의 원래 통화 기준이에요.")
    c1, c2 = st.columns(2)
    us_text = c1.text_input("미국 종목 (티커, 쉼표로 구분)", value="AAPL, MSFT, NVDA, AMZN", key="lab_us")
    kr_text = c2.text_input("한국 종목 (이름 또는 코드, 쉼표로 구분)", value="삼성전자, SK하이닉스, NAVER, 현대자동차", key="lab_kr")
    if st.button("🌏 여러 종목 실행", key="lab_multi_run", type="primary"):
        if settings is None:
            st.session_state["lab_multi_error"] = "사이드바의 기간 설정을 먼저 확인해 주세요."
        else:
            _run("lab_multi_result", "lab_multi_error", run_lab_multi, copy.deepcopy(rules),
                 us_text.split(","), kr_text.split(","), settings.start, settings.end, settings.execution_lag)
    if "lab_multi_error" in st.session_state:
        st.error(f"😥 {st.session_state['lab_multi_error']}")
        return
    out: LabMultiOutput | None = st.session_state.get("lab_multi_result")
    if out is None:
        st.info("👆 **🌏 여러 종목 실행**을 누르면 결과가 나와요.")
        return
    if validate_rules(rules)[0] != out.rules:
        st.info("🔄 규칙이 바뀌었어요. **🌏 여러 종목 실행**을 다시 누르면 새 결과가 나와요.")
    for message in out.warnings:
        st.warning(f"건너뛴 종목 → {message}", icon="⚠️")
    st.caption(f"📜 {rules_to_text(out.rules)}  |  📅 {out.period[0]} ~ {out.period[1]}")

    cols = st.columns(max(1, len(out.summary)))
    for col, (market, row) in zip(cols, out.summary.iterrows()):
        col.metric(f"{market} 종목 평균 초과 CAGR", _pct(row["평균_초과_CAGR"]),
                   border=True,
                   help=f"전략 평균 CAGR {_pct(row['평균_전략_CAGR'])} vs Buy & Hold {_pct(row['평균_BH_CAGR'])}")
        col.caption(f"{int(row['종목_수'])}개 종목 중 {int(row['BH보다_샤프_높은_종목'])}개에서 Buy & Hold보다 샤프지수가 높았어요. "
                    f"평균 MDD {_pct(row['평균_전략_MDD'])}, 평균 샤프 {format_metric('샤프지수', row['평균_전략_샤프'])}.")
    st.plotly_chart(charts.lab_multi_chart(out.table), width="stretch")
    t = out.table
    view = pd.DataFrame({
        "시장": t["시장"], "종목": t["종목"], "티커": t["티커"],
        "전략 CAGR": t["전략 CAGR"].map(_pct), "B&H CAGR": t["B&H CAGR"].map(_pct),
        "초과 CAGR": t["초과 CAGR"].map(_pct), "전략 MDD": t["전략 MDD"].map(_pct), "B&H MDD": t["B&H MDD"].map(_pct),
        "전략 샤프": t["전략 샤프"].map(lambda v: format_metric("샤프지수", v)),
        "B&H 샤프": t["B&H 샤프"].map(lambda v: format_metric("샤프지수", v)),
        "승률": t["승률"].map(lambda v: format_metric("승률", v)),
        "거래 횟수": t["총 거래 횟수"].map(lambda v: format_metric("총 거래 횟수", v)),
        "보유 비율": t["보유 비율"].map(lambda v: format_metric("보유 비율", v)),
    })
    st.dataframe(view, width="stretch", hide_index=True)


# ---------------------------------------------------------------------------
# 탭 전체
# ---------------------------------------------------------------------------
def render_lab_tab(settings: BacktestSettings | None):
    st.markdown("지표와 조건을 골라 **나만의 매수 · 매도 규칙**을 만들고, 기존 전략 · 여러 종목과 비교해 보세요.")
    st.caption("🧩 예) **RSI(14) < 30 그리고 종가 > 이동평균(200)** 이면 매수 → 오르는 추세 속에서 잠깐 많이 빠졌을 때 사는 전략. "
               "모든 신호는 다음 날부터 적용돼요 (미래 엿보기 없음).")
    with st.expander("📖 지표 · 조건 설명과 결과 해석 방법"):
        st.markdown(
            """
            **지표**
            - **이동평균(n)** : 최근 n일 평균 가격. 종가가 위에 있으면 상승 추세로 봐요.
            - **RSI(n)** : 0~100. 30 아래는 많이 빠짐(과매도), 70 위는 많이 오름(과매수).
            - **볼린저 상단 · 중단 · 하단(n)** : 중단 = n일 이동평균, 상·하단 = 중단 ± 2 × 표준편차. 하단 아래는 '평소보다 많이 싸짐'.
            - **MACD 선 · 시그널 · 히스토그램** : 12일·26일 지수이동평균의 차이(MACD)와 그 9일 평균(시그널). MACD가 시그널을 상향돌파하면 상승 전환 신호.
            - **거래량 · 거래량 이동평균(n)** : 거래량 > 거래량 이동평균이면 평소보다 거래가 활발.

            **조건** — 크다 · 작다 : 오늘 값 비교 / 상향돌파 : 어제는 아래, 오늘은 위 / 하향돌파 : 어제는 위, 오늘은 아래

            **해석 팁**
            - 한 종목에서만 좋으면 우연일 수 있어요. ②로 여러 종목에서 꾸준한지 보세요.
            - 조건을 많이 붙일수록 과거엔 잘 맞지만 미래엔 안 맞기 쉬워요 (과최적화). 간단하고 이유가 분명한 규칙이 오래가요.
            - 거래 횟수가 너무 적으면(예: 5번 이하) 통계적으로 믿기 어려워요.
            """
        )
    rules = _render_editor()
    st.divider()
    mode = st.radio("실행 방법", MODES, key="lab_mode", horizontal=True, label_visibility="collapsed")
    if mode == MODES[0]:
        _render_compare(rules, settings)
    else:
        _render_multi(rules, settings)
