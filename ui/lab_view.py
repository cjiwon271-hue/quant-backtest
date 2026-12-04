"""
ui/lab_view.py : '전략 실험실' 탭 화면
==========================================================================
화면 구성 (위에서 아래로 따라 하면 되게 단계 번호를 붙였어요)
  맨 위  백테스트 탭과 무엇이 다른지 비교 카드
  ① 출발점 고르기   : 예시 전략(설명 포함) 적용 또는 저장한 JSON 불러오기
  ② 매수 조건       : 조건 하나 = [지표][기간] [크다·작다·돌파] [지표 또는 숫자][기간/값] + 쉬운 문장 풀이
  ③ 매도 조건
  ④ 내 전략 한눈에  : 규칙을 쉬운 문장으로 + JSON 저장
  ⑤ 실행하기        : 지금 '시험 조건' 종목 · 기간 표시 → (가) 기존 전략과 비교  (나) 여러 종목에 한 번에
  결과              : 한 줄 결론 + 근거 문장 → 차트 → 표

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
    DEFAULT_RULES, LEFT_TYPES, LOGICS, MAX_CONDITIONS, OPERANDS, OPS, RIGHT_TYPES,
    LabCompareOutput, LabMultiOutput, condition_to_korean, default_condition, rules_from_json, rules_to_json,
    rules_to_steps, rules_to_text, run_lab_compare, run_lab_multi, validate_rules, verdict,
)
from services.lab_templates import TEMPLATES, build_rules
from ui import theme as T
from ui.guide import section
from services.runner import BacktestSettings, RunnerError
from ui import charts

HOW = ["쉽게 고르기", "직접 만들기"]
MODES = ["한 종목으로 비교", "여러 종목에 한 번에"]
MODE_HELP = {MODES[0]: "'시험 조건'에서 고른 종목 하나로, 내 규칙 vs 기존 전략 3개 vs 그냥 들고 있기를 비교해요.",
             MODES[1]: "같은 규칙을 미국 · 한국 여러 종목에 똑같이 적용해서, 우연이 아니라 꾸준한지 확인해요."}
CARD_CSS = f"""
<style>
  /* 전략 카드: 라디오 버튼을 목록형 카드로 (선택된 카드는 왼쪽 포인트 막대) */
  .st-key-labcards [role="radiogroup"] {{ gap:.45rem; }}
  .st-key-labcards [role="radiogroup"] > label {{
      background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; padding:.8rem .95rem; margin:0;
      width:100%; transition:border-color .12s, background .12s; align-items:flex-start; min-height:64px;
  }}
  .st-key-labcards [role="radiogroup"] > label:hover {{ border-color:{T.MUTED}; }}
  .st-key-labcards [role="radiogroup"] > label:has(input:checked) {{
      border-color:{T.ACCENT}; background:{T.SURFACE_2}; box-shadow:inset 3px 0 0 {T.ACCENT};
  }}
  .st-key-labcards [role="radiogroup"] > label p {{ font-weight:600; font-size:.95rem; color:{T.TEXT}; }}
  .st-key-labcards [data-testid="stCaptionContainer"] p,
  .st-key-labcards [role="radiogroup"] > label small {{ font-weight:400 !important; font-size:.8rem !important; color:{T.MUTED} !important; }}
  @media (min-width: 900px) {{
      .st-key-labcards [role="radiogroup"] {{ display:grid !important; grid-template-columns:1fr 1fr; }}
  }}
  /* 규칙 문장 카드 */
  .rule-card {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS}; padding:1rem 1.1rem;
               line-height:1.65; font-size:.9rem; color:{T.TEXT_2}; }}
  .rule-card .rc-name {{ font-weight:700; font-size:.98rem; color:{T.TEXT}; margin-bottom:.6rem; }}
  .rule-card .rc-row {{ display:flex; gap:.75rem; align-items:flex-start; margin-bottom:.4rem; }}
  .rule-card .rc-row ul {{ margin:.15rem 0 0; padding-left:1.1rem; }}
  .rule-card .rc-tag {{ flex:0 0 52px; text-align:center; font-size:.72rem; font-weight:700; padding:.12rem 0; border-radius:4px;
                       margin-top:.15rem; border:1px solid; }}
  .rule-card .rc-tag.buy {{ color:{T.POS}; border-color:rgba(57,185,138,.45); }}
  .rule-card .rc-tag.sell {{ color:{T.NEG}; border-color:rgba(227,109,117,.45); }}
  .rule-card .rc-foot {{ font-size:.76rem; color:{T.FAINT}; margin-top:.6rem; padding-top:.6rem; border-top:1px solid {T.LINE_SOFT}; }}
  .lab-target {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-radius:{T.RADIUS_SM}; padding:.6rem .9rem;
                font-size:.86rem; color:{T.TEXT_2}; margin-bottom:.5rem; }}
  .lab-target b {{ color:{T.TEXT}; }}
  .lab-verdict {{ background:{T.SURFACE}; border:1px solid {T.LINE}; border-left:3px solid {T.ACCENT}; border-radius:{T.RADIUS_SM};
                 padding:.9rem 1rem; margin:.4rem 0 .8rem; line-height:1.6; }}
  .lab-verdict .h {{ font-weight:700; font-size:.98rem; color:{T.TEXT}; }}
  .lab-verdict ul {{ margin:.35rem 0 0; font-size:.86rem; color:{T.TEXT_2}; }}
</style>
"""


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


def _side_editor(side: str, block: dict, ver: int):
    """매수 또는 매도 규칙 편집기. 돌려주는 값: (새 규칙 블록, 삭제할 조건 번호, 추가 버튼 눌림)"""
    logic = st.radio("조건이 여러 개일 때", list(LOGICS), index=list(LOGICS).index(block["logic"]),
                     format_func=LOGICS.get, horizontal=True, key=f"lab{ver}_{side}_logic",
                     help="모두 만족(AND): 조건이 전부 맞아야 실행 / 하나라도 만족(OR): 하나만 맞아도 실행")
    conditions, delete = [], None
    if not block["conditions"]:
        st.caption("조건이 없어요." + (" 매도 조건이 없으면 '매수 조건이 맞는 동안만' 들고 있다가, 깨지면 팔아요." if side == "sell" else ""))
    for i, cond in enumerate(block["conditions"]):
        prefix = f"lab{ver}_{side}_{i}"
        with st.container(border=True):
            head, delete_col = st.columns([6, 1])
            head.markdown(f"**조건 {i + 1}**")
            if delete_col.button("삭제", key=f"{prefix}_del", help="이 조건 지우기", width="stretch"):
                delete = i
            cols = st.columns([2.2, 1.0, 1.6, 2.2, 1.0])
            left = _operand_widgets(f"{prefix}_L", cond["left"], LEFT_TYPES, cols[0], cols[1], True)
            op = cols[2].selectbox("비교", list(OPS), index=list(OPS).index(cond["op"]), format_func=OPS.get,
                                   key=f"{prefix}_op", help="크다 · 작다: 오늘 값 비교 / 상향돌파: 어제는 아래였는데 오늘 위로 / 하향돌파: 그 반대")
            right = _operand_widgets(f"{prefix}_R", cond["right"], RIGHT_TYPES, cols[3], cols[4], True)
            new_cond = {"left": left, "op": op, "right": right}
            st.caption(f"{condition_to_korean(new_cond)}")
        conditions.append(new_cond)
    add = st.button("+ 조건 추가", key=f"lab{ver}_{side}_add", disabled=len(conditions) >= MAX_CONDITIONS,
                    help=f"조건은 한쪽에 최대 {MAX_CONDITIONS}개까지")
    return {"logic": logic, "conditions": conditions}, delete, add


def _rule_card(clean: dict):
    """규칙을 쉬운 문장 카드로 (사기 / 팔기)"""
    steps = rules_to_steps(clean)
    buy_lines = "".join(f"<li>{t}</li>" for t in steps["buy"]) or "<li>(조건 없음)</li>"
    if steps["sell"]:
        sell_html = f"{steps['sell_join']}<ul>" + "".join(f"<li>{t}</li>" for t in steps["sell"]) + "</ul>"
    else:
        sell_html = "<ul><li>사는 조건이 더 이상 맞지 않을 때</li></ul>"
    st.markdown(
        f"""<div class='rule-card'>
              <div class='rc-name'>{clean['name']}</div>
              <div class='rc-row'><span class='rc-tag buy'>살 때</span><div>{steps['buy_join']}<ul>{buy_lines}</ul></div></div>
              <div class='rc-row'><span class='rc-tag sell'>팔 때</span><div>{sell_html}</div></div>
              <div class='rc-foot'>신호가 나온 다음 날 거래해요 · {rules_to_text(clean)}</div>
            </div>""",
        unsafe_allow_html=True,
    )


def _to_custom(rules: dict):
    """'직접 만들기에서 더 고치기' 버튼: 지금 카드 규칙을 편집기로 옮기고 모드 전환 (콜백이라 위젯보다 먼저 실행)"""
    lab = _state()
    lab["rules"] = copy.deepcopy(rules)
    lab["ver"] += 1
    lab["message"] = ("success", "카드에서 만든 규칙을 가져왔어요. 조건을 마음껏 고쳐 보세요.")
    st.session_state["lab_how"] = HOW[1]


def _render_simple() -> dict:
    """쉽게 고르기: 카드 고르기 → 숫자 조절 → 문장 확인"""
    section(1, "전략 고르기", "카드를 누르면 아래 숫자와 설명이 그 전략으로 바뀌어요.")
    with st.container(key="labcards"):
        tid = st.radio("전략", list(TEMPLATES), key="lab_tpl", label_visibility="collapsed",
                       format_func=lambda t: TEMPLATES[t]["name"],
                       captions=[f"{v['tag']} · {v['summary']}" for v in TEMPLATES.values()])
    spec = TEMPLATES[tid]

    section(2, "숫자 조절", "슬라이더를 움직이면 규칙이 바로 바뀌어요. 잘 모르겠으면 그대로 두세요 (가장 많이 쓰는 값이에요).")
    params = {}
    sliders = [p for p in spec["params"] if p[5] is not None]
    cols = st.columns(min(2, max(1, len(sliders)))) if sliders else []
    for i, (key, label, low, high, default, step, help_text) in enumerate(spec["params"]):
        widget_key = f"lab_p_{tid}_{key}"                          # 카드마다 따로 기억
        if step is None:
            params[key] = st.toggle(label, value=default, key=widget_key, help=help_text)
        else:
            params[key] = cols[i % len(cols)].slider(label, low, high, default, step, key=widget_key, help=help_text)
    rules = build_rules(tid, params)

    section(3, "이렇게 사고팔아요")
    _rule_card(validate_rules(rules)[0])
    st.button("이 규칙을 '직접 만들기'에서 더 고치기", key="lab_to_custom", on_click=_to_custom, args=(rules,),
              help="조건을 추가하거나 다른 지표로 바꾸고 싶을 때")
    return rules


def _render_custom() -> dict:
    """직접 만들기: 살 조건 · 팔 조건을 하나하나 조합"""
    lab = _state()
    ver = lab["ver"]
    with st.expander("저장해 둔 전략 파일(JSON) 불러오기"):
        uploaded = st.file_uploader("JSON 파일", type=["json"], key="lab_upload", label_visibility="collapsed")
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

    rules = lab["rules"]
    section(1, "언제 살까?", "이 조건이 맞은 날의 다음 날 사요.")
    buy, buy_del, buy_add = _side_editor("buy", rules["buy"], ver)
    section(2, "언제 팔까?", "들고 있는 동안 이 조건이 맞으면 다음 날 팔아요. 비워 두면 사는 조건이 깨질 때 팔아요.")
    sell, sell_del, sell_add = _side_editor("sell", rules["sell"], ver)
    section(3, "이렇게 사고팔아요")
    name = st.text_input("전략 이름", value=rules["name"], key=f"lab{ver}_name", max_chars=60)
    new_rules = {"name": name.strip() or "내 전략", "version": 1, "buy": buy, "sell": sell}
    lab["rules"] = new_rules        # 입력칸 값으로 최신화

    # 조건 추가 · 삭제 (칸 개수가 바뀌므로 새로 그리기)
    for side, delete, add in (("buy", buy_del, buy_add), ("sell", sell_del, sell_add)):
        if delete is not None:
            changed = copy.deepcopy(new_rules)
            changed[side]["conditions"].pop(delete)
            _replace_rules(changed)
        if add:
            changed = copy.deepcopy(new_rules)
            changed[side]["conditions"].append(default_condition())
            _replace_rules(changed)

    clean, errors = validate_rules(new_rules)
    if errors:
        st.error(" / ".join(errors))
    else:
        _rule_card(clean)
    st.download_button("이 전략을 파일로 저장", data=rules_to_json(clean), file_name=f"{clean['name']}.json",
                       mime="application/json", key="lab_download", disabled=bool(errors),
                       help="저장해 두면 위의 '불러오기'로 다시 쓸 수 있어요.")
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
    if settings is not None:
        st.markdown(f"<div class='lab-target'>시험할 종목 <b>{settings.name}</b> ({settings.ticker}) · "
                    f"{settings.start} ~ {settings.end} · 거래비용 {settings.cost_rate * 100:.2f}%"
                    f"<div style='color:{T.FAINT};font-size:.76rem;margin-top:.15rem'>바꾸려면 위쪽 '시험 조건' 상자에서</div></div>",
                    unsafe_allow_html=True)
    st.caption("기존 전략 3개는 기본 숫자(이동평균 20/60, 모멘텀 120일, RSI 14)로 함께 돌려서 비교해요.")
    if st.button("▶  이 전략으로 시험하기", key="lab_run", type="primary", width="stretch"):
        if settings is None:
            st.session_state["lab_error"] = "'시험 조건'에서 종목을 먼저 입력해 주세요."
        else:
            _run("lab_result", "lab_error", run_lab_compare, copy.deepcopy(rules), settings)
    if "lab_error" in st.session_state:
        st.error(f"{st.session_state['lab_error']}")
        return
    out: LabCompareOutput | None = st.session_state.get("lab_result")
    if out is None:
        st.info("**이 전략으로 시험하기**를 누르면 결과가 나와요.")
        return
    if (settings is not None and settings != out.settings) or validate_rules(rules)[0] != out.rules:
        st.info("규칙이나 설정이 바뀌었어요. **시험하기**를 다시 누르면 새 결과가 나와요.")
    for message in out.warnings:
        st.warning(message)

    mine, bh = out.results[0].name, out.results[-1].name
    m = out.metrics
    headline, reasons = verdict(m, mine, bh)
    headline = headline.lstrip("👍🙂🛡️🤔 \ufe0f")              # 장식 그림 문자는 빼고 문장만
    st.markdown(f"<div class='lab-verdict'><div class='h'>{headline}</div><ul>"
                + "".join(f"<li>{r}</li>" for r in reasons) + "</ul></div>", unsafe_allow_html=True)
    chip = "" if out.settings.name == out.settings.ticker else f" <span class='ticker-chip'>{out.settings.ticker}</span>"
    st.markdown(f"### {out.settings.name}{chip}", unsafe_allow_html=True)
    st.caption(f"{rules_to_text(out.rules)}  |  {out.prices.index[0].date()} ~ {out.prices.index[-1].date()}  |  "
               f"거래비용 {out.settings.cost_rate * 100:.2f}%")
    cols = st.columns(4)
    for col, name, unit in zip(cols, ["CAGR", "MDD", "샤프지수", "승률"], ["%p", "%p", "", "%p"]):
        value, base = m.loc[name, mine], m.loc[name, bh]
        delta = None
        if name != "승률" and math.isfinite(value) and math.isfinite(base):
            delta = f"{(value - base) * 100:+.2f}%p vs B&H" if unit else f"{value - base:+.2f} vs B&H"
        col.metric(f"{name}", format_metric(name, value), delta=delta, border=True)

    st.markdown("#### 누적수익률 비교 (내 전략 vs 기존 전략 vs Buy & Hold)")
    st.plotly_chart(charts.equity_chart(out.curves, mine, bh), width="stretch")
    st.markdown("#### 내 전략의 매수 · 매도 시점")
    symbol = config.CURRENCY_SYMBOLS["KRW" if out.settings.ticker.endswith((".KS", ".KQ")) else "USD"]
    st.plotly_chart(charts.price_chart(out.prices, out.trade_points, out.indicators, symbol, out.rsi_levels),
                    width="stretch")
    st.markdown("#### 성과 비교")
    table = pd.DataFrame({c: [format_metric(r, m.loc[r, c]) for r in m.index] for c in m.columns}, index=m.index)
    st.dataframe(table, width="stretch")
    best = m.loc["샤프지수"].drop(bh).astype(float).idxmax() if m.loc["샤프지수"].drop(bh).notna().any() else None
    if best:
        st.caption(f"이 종목·기간에서 샤프지수가 가장 높은 전략: **{best}**. 한 종목 결과만으로 판단하지 말고 '여러 종목에 한 번에'로도 확인해 보세요.")


def _render_multi(rules: dict, settings: BacktestSettings | None):
    st.caption("같은 규칙을 미국 · 한국 종목 여러 개에 **똑같이** 적용해요. 기간 · 보수적 체결은 '시험 조건' 설정, "
               "거래비용은 시장별 기본값(미국 0.10%, 한국 0.25%), 수익률은 각 종목의 원래 통화 기준이에요.")
    c1, c2 = st.columns(2)
    us_text = c1.text_input("미국 종목 (티커, 쉼표로 구분)", value="AAPL, MSFT, NVDA, AMZN", key="lab_us")
    kr_text = c2.text_input("한국 종목 (이름 또는 코드, 쉼표로 구분)", value="삼성전자, SK하이닉스, NAVER, 현대자동차", key="lab_kr")
    if st.button("▶  여러 종목에 시험하기", key="lab_multi_run", type="primary", width="stretch"):
        if settings is None:
            st.session_state["lab_multi_error"] = "'시험 조건'의 기간 설정을 먼저 확인해 주세요."
        else:
            _run("lab_multi_result", "lab_multi_error", run_lab_multi, copy.deepcopy(rules),
                 us_text.split(","), kr_text.split(","), settings.start, settings.end, settings.execution_lag)
    if "lab_multi_error" in st.session_state:
        st.error(f"{st.session_state['lab_multi_error']}")
        return
    out: LabMultiOutput | None = st.session_state.get("lab_multi_result")
    if out is None:
        st.info("**여러 종목에 시험하기**를 누르면 결과가 나와요.")
        return
    if validate_rules(rules)[0] != out.rules:
        st.info("규칙이 바뀌었어요. **여러 종목에 시험하기**를 다시 누르면 새 결과가 나와요.")
    for message in out.warnings:
        st.warning(f"건너뛴 종목 → {message}")
    st.caption(f"{rules_to_text(out.rules)}  |  {out.period[0]} ~ {out.period[1]}")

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
    st.markdown(CARD_CSS, unsafe_allow_html=True)
    st.session_state.setdefault("lab_how", HOW[0])
    how = st.segmented_control("만드는 방법", HOW, key="lab_how", label_visibility="collapsed")
    rules = _render_custom() if how == HOW[1] else _render_simple()

    section("▶", "시험하기", "규칙을 과거 데이터로 돌려 봐요. 신호는 다음 날부터 적용돼서 '미래를 미리 보는' 반칙이 없어요.")
    st.session_state.setdefault("lab_mode", MODES[0])
    mode = st.segmented_control("시험 방법", MODES, key="lab_mode", label_visibility="collapsed")
    st.caption(MODE_HELP.get(mode or MODES[0], ""))
    if mode == MODES[1]:
        _render_multi(rules, settings)
    else:
        _render_compare(rules, settings)

    with st.expander("지표 뜻과 결과 보는 법"):
        st.markdown(
            """
            **지표**
            - **이동평균(n)** : 최근 n일 평균 가격. 종가가 위에 있으면 상승 추세로 봐요.
            - **RSI(n)** : 0~100. 30 아래는 많이 빠짐(과매도), 70 위는 많이 오름(과매수).
            - **볼린저 상단 · 중단 · 하단(n)** : 중단 = n일 평균, 상·하단 = 중단 ± 2 × 표준편차. '평소 가격 범위' 예요.
            - **MACD 선 · 시그널** : 12일 · 26일 평균의 차이와 그 9일 평균. MACD 가 시그널을 위로 뚫으면 상승 전환 신호.
            - **거래량 이동평균(n)** : 거래량이 이것보다 크면 평소보다 거래가 활발.

            **결과 보는 법**
            - 한 종목에서만 좋으면 우연일 수 있어요. '여러 종목에 한 번에' 로 꾸준한지 보세요.
            - 조건을 많이 붙일수록 과거엔 잘 맞지만 미래엔 안 맞기 쉬워요 (과최적화).
            - 거래 횟수가 5번 이하면 결과를 믿기 어려워요.
            """
        )
