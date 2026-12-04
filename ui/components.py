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


def badge(text: str, kind: str = "") -> str:
    """작은 표시 (예: SAMPLE · LIVE · 지연). kind = '' | 'demo' | 'live'"""
    return f"<span class='ds-badge {kind}'>{html.escape(text)}</span>"


def kpi_grid(items: list[dict]):
    """
    핵심 지표 줄 (숫자만 나열하지 않고 의미 · 측정 기준까지)
      items: [{"label": "VaR 95%", "value": "1.93", "unit": "%", "sub": "하루 최대 예상 손실",
               "meta": "1일 · 역사적 방식 · 2023-01-02~2024-12-31", "key": True(가장 중요한 지표 강조)}, ...]
    """
    cells = []
    for it in items:
        unit = f"<span class='u'>{it['unit']}</span>" if it.get("unit") else ""
        right = it.get("right", "")
        cells.append(
            f"<div class='ds-kpi{' key' if it.get('key') else ''}'>"
            f"<div class='l'><span>{it['label']}</span><span>{right}</span></div>"
            f"<div class='v num'>{it['value']}{unit}</div>"
            + (f"<div class='s'>{it['sub']}</div>" if it.get("sub") else "")
            + (f"<div class='m'>{it['meta']}</div>" if it.get("meta") else "")
            + "</div>"
        )
    _md(f"<div class='ds-kpis'>{''.join(cells)}</div>")


def skeleton(kind: str = "dashboard"):
    """계산 · 불러오는 동안 보여줄 회색 자리표시 (끝나면 placeholder.empty() 로 지움)"""
    blocks = {
        "dashboard": "<i class='big'></i><i></i><i style='width:70%'></i><i class='chart'></i>",
        "chart": "<i style='width:30%'></i><i class='chart'></i>",
        "list": "<i></i><i style='width:85%'></i><i style='width:60%'></i><i style='width:75%'></i>",
    }
    _md(f"<div class='ds-skel'>{blocks.get(kind, blocks['list'])}</div>")
