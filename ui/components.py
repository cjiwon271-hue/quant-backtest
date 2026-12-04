"""
ui/components.py : 화면 부품 (디자인 시스템 컴포넌트). 모양은 ui/style.py 의 .ds-… 클래스가 정해요.
==========================================================================
숨겨진 '컴포넌트 갤러리'(주소 끝에 ?view=gallery)에서 모든 부품을 한눈에 볼 수 있어요. (ui/gallery.py)

  글자 · 숫자
    page_header(title, desc)            화면 제목 (Title 20) + 한 줄 설명
    hero(label, value, unit, change…)   주인공 숫자 블록 (Display 36 + 등락 배지 + 기준 시각)
    change_badge(value, text)           등락 배지 (같은 색 12% 바탕 + 진한 글자)
    kpi_grid(items)                     핵심 지표 묶음 (한 카드 안, 칸 사이는 여백으로만 구분)
  목록
    list_rows(rows, key, on_click)      목록 행 (이니셜 아바타 + 이름 · 보조 / 오른쪽 가격 + 배지, 누르면 이동)
    info_list(items, cols)              2열 정보 목록 (라벨 왼쪽 보조색 · 값 오른쪽 정렬)
    data_table(df, …)                   넓은 표: 컴퓨터에서는 표, 핸드폰에서는 카드 목록으로 바뀜
  구조
    section_title(title, right, action) 섹션 제목 + 오른쪽 '전체 보기'
    banner(text, tone)                  결론 한 줄 배너
    card(key)                           카드 상자 (안에 위젯을 넣을 수 있음)
  상태
    empty_state · error_state · skeleton
"""

from __future__ import annotations

import html
import math

import pandas as pd
import streamlit as st

from ui import icons, theme


def _md(markup: str):
    st.markdown(markup, unsafe_allow_html=True)


def esc(text) -> str:
    return html.escape("" if text is None else str(text))


# ---------------------------------------------------------------------------
# 글자 · 숫자
# ---------------------------------------------------------------------------
def page_header(title: str, desc: str | None = None):
    _md(f"<div class='ds-page'><h1 class='ds-page-t'>{esc(title)}</h1>"
        + (f"<p class='ds-page-d'>{desc}</p>" if desc else "") + "</div>")


def change_badge(value, text: str | None = None, arrow: bool = True) -> str:
    """등락 배지 HTML. value 의 부호로 색을 정해요 (한국식: 상승 빨강 · 하락 파랑)"""
    t = theme.tone(value)
    if text is None:
        try:
            text = f"{value:+.2%}"
        except Exception:
            text = "-"
    mark = {"up": "▲ ", "down": "▼ ", "flat": ""}[t] if arrow else ""
    return f"<span class='ds-chg {t} num'>{mark}{esc(text)}</span>"


def hero_html(label: str, value: str, unit: str = "", change=None, change_text: str | None = None,
              meta: str = "", sub: str = "") -> str:
    unit_html = f"<span class='u'>{esc(unit)}</span>" if unit else ""
    chg = change_badge(change, change_text) if (change is not None or change_text) else ""
    return (f"<div class='ds-hero'>"
            + (f"<div class='ds-hero-l'>{label}</div>" if label else "")
            + f"<div class='ds-hero-v num'>{value}{unit_html}</div>"
            + (f"<div class='ds-hero-c'>{chg}{('<span class=ds-hero-s>' + sub + '</span>') if sub else ''}</div>" if (chg or sub) else "")
            + (f"<div class='ds-hero-m'>{icons.svg('clock', 14)}<span>{meta}</span></div>" if meta else "")
            + "</div>")


def hero(*args, **kwargs):
    _md(hero_html(*args, **kwargs))


def kpi_grid(items: list[dict]):
    """
    핵심 지표 (한 카드 안에 2~4칸). 숫자는 Title 20, 단위는 보조색으로 작게.
      items: [{"label": "VaR 95%", "value": "1.93", "unit": "%", "sub": "하루 최대 예상 손실",
               "meta": "1일 · 역사적 방식", "key": True(주인공 지표: 하락색으로 강조)}, ...]
    """
    cells = []
    for it in items:
        unit = f"<span class='u'>{it['unit']}</span>" if it.get("unit") else ""
        cells.append(
            f"<div class='ds-kpi{' key' if it.get('key') else ''}'>"
            f"<div class='l'>{it['label']}</div>"
            f"<div class='v num'>{it['value']}{unit}</div>"
            + (f"<div class='s'>{it['sub']}</div>" if it.get("sub") else "")
            + (f"<div class='m'>{it['meta']}</div>" if it.get("meta") else "")
            + "</div>"
        )
    _md(f"<div class='ds-kpis n{min(len(items), 4)}'>{''.join(cells)}</div>")


def delta_text(value, fmt: str = "{:+.2%}") -> str:
    """부호 있는 수치 → 색 입힌 HTML (배지 없이 글자색만)"""
    try:
        text = fmt.format(value)
    except Exception:
        return "<span class='ds-tx2'>-</span>"
    return f"<span class='num ds-t-{theme.tone(value)}'>{text}</span>"


def badge(text: str, kind: str = "") -> str:
    """작은 상태 표시 (예시 · 실시간 · 지연). kind = '' | 'demo' | 'live'"""
    return f"<span class='ds-badge {kind}'>{esc(text)}</span>"


# ---------------------------------------------------------------------------
# 목록
# ---------------------------------------------------------------------------
def avatar(name: str, size: int = 40, color: str | None = None) -> str:
    """회사 로고 대신 이니셜 원형 아바타 (이름마다 색이 고정)"""
    name = (name or "?").strip()
    if any("가" <= ch <= "힣" for ch in name[:1]):
        initial = name[:1]
    else:
        letters = [c for c in name if c.isalnum()]
        initial = "".join(letters[:2]).upper() or "?"
    series = theme.SERIES
    color = color or series[sum(map(ord, name)) % (len(series) - 1)]
    bg = theme._soft(color, 0.18)
    return (f"<span class='ds-av' style='width:{size}px;height:{size}px;background:{bg};color:{color}'>"
            f"{esc(initial)}</span>")


def row_html(row: dict, first: bool = False) -> str:
    """목록 행 하나. row = {name, sub, value, change(숫자), change_text, right_sub}"""
    right_bottom = ""
    if row.get("change") is not None or row.get("change_text"):
        right_bottom = change_badge(row.get("change"), row.get("change_text"), arrow=False)
    elif row.get("right_sub"):
        right_bottom = f"<span class='ds-row-rs'>{row['right_sub']}</span>"
    lead = row.get("lead") or avatar(row.get("name", ""))
    return (f"<div class='ds-row{' first' if first else ''}'>{lead}"
            f"<div class='ds-row-main'><div class='ds-row-t'>{esc(row.get('name'))}</div>"
            + (f"<div class='ds-row-s'>{row['sub']}</div>" if row.get("sub") else "")
            + "</div><div class='ds-row-r'>"
            + (f"<div class='ds-row-v num'>{row['value']}</div>" if row.get("value") is not None else "")
            + right_bottom + "</div></div>")


def list_rows(rows: list[dict], key: str, on_click=None):
    """
    목록 행들을 한 카드에. on_click 을 주면 행 전체가 눌려요 (투명 버튼을 행 위에 덮음)
      rows: [{"name", "sub", "value", "change", "change_text", "args": (on_click 에 넘길 값,)}]
    """
    if not on_click:
        _md(f"<div class='ds-list'>{''.join(row_html(r, i == 0) for i, r in enumerate(rows))}</div>")
        return
    with st.container(key=f"lst_{key}"):
        for i, r in enumerate(rows):
            with st.container(key=f"lr_{key}_{i}"):
                _md(row_html(r, i == 0))
                st.button(f"{r.get('name')} 열기", key=f"lrb_{key}_{i}", on_click=on_click, args=r.get("args", ()),
                          width="stretch")


def info_list(items: list[tuple[str, str]], cols: int = 2, card: bool = True) -> str:
    """2열 정보 목록: 라벨(보조색) 왼쪽 · 값 오른쪽. card=False 면 HTML 만 돌려줌"""
    def wide(v):                                  # 값이 길면(예: 52주 범위) 한 줄을 통째로 써서 줄바꿈 없이
        import re as _re
        return cols > 1 and len(_re.sub(r"<[^>]+>", "", str(v))) > 14
    cells = "".join(f"<div class='ds-info-i{' wide' if wide(v) else ''}'><span class='k'>{k}</span><span class='v num'>{v}</span></div>"
                    for k, v in items)
    markup = f"<div class='ds-info c{cols}'>{cells}</div>"
    if card:
        _md(f"<div class='ds-card'>{markup}</div>")
    return markup


def stat_grid(items: list[tuple[str, str]]):
    """예전 이름 호환 → 2열 정보 목록"""
    info_list(items, cols=2)


def data_table(df: pd.DataFrame, title_col: str | None = None, align_left: tuple = (), index: bool = False,
               mobile_cols: list | None = None):
    """
    넓은 표를 앱처럼: 컴퓨터(641px 이상)에서는 표, 핸드폰에서는 행마다 카드 + 2열 목록 (잘리지 않게)
      title_col : 핸드폰 카드 제목으로 쓸 열 (없으면 첫 열)
      mobile_cols : 핸드폰에서 보여줄 열 (없으면 전부)
    """
    d = df.reset_index() if index else df.copy()
    cols = list(d.columns)
    title_col = title_col or cols[0]
    left = set(align_left) | {cols[0]}
    head = "".join(f"<th class='{'l' if c in left else ''}'>{esc(c)}</th>" for c in cols)
    body = ""
    for _, r in d.iterrows():
        body += "<tr>" + "".join(f"<td class='{'l' if c in left else ''} num'>{_cell(r[c])}</td>" for c in cols) + "</tr>"
    table = f"<div class='ds-table-wrap'><table class='ds-table'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"
    show = [c for c in (mobile_cols or cols) if c != title_col]
    cards = ""
    for i, (_, r) in enumerate(d.iterrows()):
        items = "".join(f"<div class='ds-info-i'><span class='k'>{esc(c)}</span><span class='v num'>{_cell(r[c])}</span></div>"
                        for c in show)
        cards += (f"<div class='ds-mrow{' first' if i == 0 else ''}'><div class='ds-mrow-t'>{_cell(r[title_col])}</div>"
                  f"<div class='ds-info c2'>{items}</div></div>")
    _md(f"<div class='ds-card ds-dt'>{table}<div class='ds-mlist'>{cards}</div></div>")


def _cell(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "-"
    s = str(v)
    return s if s.startswith("<span") else esc(s)


def sparkline(values: list, tone: str = "flat", width: int = 96, height: int = 32) -> str:
    """아주 작은 선 그래프 (SVG). tone = up / down / flat → 등락 색"""
    vals = [float(v) for v in values if v is not None and v == v]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    step = width / (len(vals) - 1)
    pts = " ".join(f"{i * step:.1f},{height - 2 - (v - lo) / span * (height - 4):.1f}" for i, v in enumerate(vals))
    return (f"<svg class='ds-spark {tone}' viewBox='0 0 {width} {height}' preserveAspectRatio='none' aria-hidden='true'>"
            f"<polyline points='{pts}' fill='none' stroke-width='1.5' vector-effect='non-scaling-stroke'/></svg>")


# ---------------------------------------------------------------------------
# 구조
# ---------------------------------------------------------------------------
def section_title(title: str, desc: str | None = None, right: str | None = None, action: tuple | None = None):
    """
    섹션 제목 + (오른쪽 보조 글자 또는 '전체 보기' 버튼)
      action = (버튼 글자, key, on_click, args)
    """
    if action:
        label, key, on_click, args = action
        with st.container(key=f"sechead_{key}"):
            _md(f"<div class='ds-sec'><h2>{esc(title)}</h2></div>")
            st.button(label, key=key, on_click=on_click, args=args, type="tertiary")
    else:
        _md(f"<div class='ds-sec'><h2>{esc(title)}</h2>" + (f"<span class='ds-sec-r'>{right}</span>" if right else "") + "</div>")
    if desc:
        _md(f"<p class='ds-sec-d'>{desc}</p>")


def banner(text: str, tone: str = "info", icon: str | None = None, sub: str | None = None):
    """결론 한 줄 배너 (화면 맨 위에서 '그래서 뭐가 중요한지'를 한 문장으로) + 보조 한 줄"""
    ic = icon or {"info": "info", "up": "trend", "down": "alert", "warn": "alert"}.get(tone, "info")
    sub_html = f"<span class='ds-banner-s'>{sub}</span>" if sub else ""
    _md(f"<div class='ds-banner {tone}'>{icons.svg(ic, 20)}<span>{text}{sub_html}</span></div>")


def card(key: str):
    """위젯을 담을 수 있는 카드 상자:  with card("pf_inputs"): st.slider(...)"""
    return st.container(key=f"card_{key}")


# ---------------------------------------------------------------------------
# 상태
# ---------------------------------------------------------------------------
def empty_state(title: str, desc: str = "", action: tuple | None = None, icon: str = "inbox"):
    """빈 상태: 아이콘 + 한 줄 + (다음 행동 버튼). action = (버튼 글자, key, on_click, args)"""
    _md(f"<div class='ds-empty'>{icons.svg(icon, 28)}<div class='t'>{esc(title)}</div>"
        + (f"<div class='d'>{desc}</div>" if desc else "") + "</div>")
    if action:
        label, key, on_click, args = action
        st.button(label, key=key, on_click=on_click, args=args, type="primary", width="stretch")


def error_state(title: str, desc: str = "", retry_key: str | None = None, icon: str = "alert") -> bool:
    """오류: 아이콘 + 원인 한 줄 + (다시 시도). retry_key 를 주면 '다시 시도' 버튼이 생기고 눌렸는지 돌려줘요"""
    _md(f"<div class='ds-error'>{icons.svg(icon, 24)}<div><div class='t'>{esc(title)}</div>"
        + (f"<div class='d'>{esc(desc)}</div>" if desc else "") + "</div></div>")
    if retry_key:
        return st.button("다시 시도", key=retry_key)
    return False


def skeleton(kind: str = "dashboard"):
    """불러오는 동안 보여줄 자리표시 (끝나면 placeholder.empty() 로 지움)"""
    blocks = {
        "dashboard": "<i class='big'></i><i style='width:40%'></i><i class='chart'></i>",
        "chart": "<i style='width:30%'></i><i class='chart'></i>",
        "list": "".join("<div class='sk-row'><b></b><div><i style='width:50%'></i><i style='width:30%'></i></div></div>" for _ in range(4)),
    }
    _md(f"<div class='ds-skel'>{blocks.get(kind, blocks['list'])}</div>")
