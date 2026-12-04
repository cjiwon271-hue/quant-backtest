"""
ui/components.py : 여러 화면에서 같이 쓰는 작은 화면 부품 (디자인 시스템 컴포넌트)
==========================================================================
  page_header(title, desc)    : 화면 제목 + 한 줄 설명
  section_title(title, desc)  : 화면 안의 소제목
  stat_grid(items)            : '이름 / 값' 칸들을 격자로 (현재가 아래 시가 · 고가 … 같은 곳)
  empty_state(title, desc)    : 아직 결과가 없을 때
  error_state(title, desc)    : 오류가 났을 때 (빨간 막대 + 쉬운 설명)
  delta_text(value)           : +1.23% 처럼 부호 · 색이 붙은 숫자 HTML
모양(색 · 간격)은 ui/style.py 의 공통 CSS 클래스(.ds-…)가 정해요.
"""

from __future__ import annotations

import html

import streamlit as st

from ui import theme


def _md(markup: str):
    st.markdown(markup, unsafe_allow_html=True)


def page_header(title: str, desc: str | None = None):
    _md(f"<div class='ds-page'><div class='ds-page-t'>{html.escape(title)}</div>"
        + (f"<div class='ds-page-d'>{desc}</div>" if desc else "") + "</div>")


def section_title(title: str, desc: str | None = None, right: str | None = None):
    _md(f"<div class='ds-sec'><span>{html.escape(title)}</span>"
        + (f"<span class='ds-sec-r'>{right}</span>" if right else "") + "</div>"
        + (f"<div class='ds-sec-d'>{desc}</div>" if desc else ""))


def stat_grid(items: list[tuple[str, str]]):
    cells = "".join(f"<div class='ds-stat'><div class='k'>{k}</div><div class='v'>{v}</div></div>" for k, v in items)
    _md(f"<div class='ds-stats'>{cells}</div>")


def empty_state(title: str, desc: str = ""):
    _md(f"<div class='ds-empty'><div class='t'>{html.escape(title)}</div><div class='d'>{desc}</div></div>")


def error_state(title: str, desc: str = ""):
    _md(f"<div class='ds-error'><div class='t'>{html.escape(title)}</div><div class='d'>{html.escape(desc)}</div></div>")


def delta_text(value, fmt: str = "{:+.2%}") -> str:
    """부호 있는 수치 → 색 입힌 HTML (양수 초록 · 음수 빨강)"""
    try:
        text = fmt.format(value)
    except Exception:
        return "<span style='color:%s'>-</span>" % theme.MUTED
    return f"<span class='num' style='color:{theme.change_color(value)}'>{text}</span>"
