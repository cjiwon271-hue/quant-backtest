"""
ui/gallery.py : 숨겨진 '컴포넌트 갤러리' (주소 끝에 ?view=gallery)
==========================================================================
화면에 쓰는 모든 부품을 한곳에 모아 보여줘요. 디자인을 고칠 때 여기서 먼저 확인하고 화면에 적용해요.
메뉴에는 나오지 않아요.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import streamlit as st

from ui import charts
from ui import theme as T
from ui.components import (
    banner, data_table, empty_state, error_state, hero, info_list, kpi_grid, list_rows, page_header, section_title,
    skeleton, sparkline,
)
from ui.tvchart import tv_chart


def _noop(*_):
    pass


def _sample_candles(n: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    idx = pd.bdate_range("2024-06-03", periods=n)
    close = 70000 * np.exp(np.cumsum(rng.normal(0.0005, 0.015, n)))
    open_ = np.r_[close[0], close[:-1]]
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) * 1.01, "Low": np.minimum(open_, close) * 0.99,
                         "Close": close, "Volume": rng.integers(5e6, 2e7, n)}, index=idx)


def render_gallery():
    page_header("컴포넌트 갤러리", "앱의 모든 부품을 한곳에서 확인해요. 메뉴에는 나오지 않는 화면이에요.")

    section_title("글자 5단계")
    st.markdown(
        "<div class='ds-card'>"
        "<div style='font-size:var(--fs-display);font-weight:700;letter-spacing:var(--ls-display)'>Display 36 · 71,200원</div>"
        "<div style='font-size:var(--fs-title);font-weight:700;letter-spacing:var(--ls-title);margin-top:8px'>Title 20 · 화면과 카드 제목</div>"
        "<div style='font-size:var(--fs-body);margin-top:8px'>Body 16 · 본문은 해요체로 짧고 쉽게 써요.</div>"
        "<div style='font-size:var(--fs-sub);color:var(--text-2);margin-top:8px'>Sub 14 · 보조 설명과 목록의 보조 정보</div>"
        "<div style='font-size:var(--fs-caption);color:var(--text-2);margin-top:8px'>Caption 12 · 기준 시각 · 출처 · 단위</div>"
        "</div>", unsafe_allow_html=True)

    section_title("색", right=f"지금: {'다크' if T.mode() == 'dark' else '라이트'} · {'한국식' if T.colors_style() == 'kr' else '미국식'}")
    names = ["BG", "SURFACE", "SURFACE_2", "LINE", "TEXT", "TEXT_2", "ACCENT", "UP", "DOWN"]
    chips = "".join(
        f"<div style='display:flex;flex-direction:column;gap:4px'><span style='height:48px;border-radius:12px;background:{getattr(T, n)}'></span>"
        f"<span style='font-size:var(--fs-caption);color:var(--text-2)'>{n.lower()}<br>{getattr(T, n)}</span></div>" for n in names)
    st.markdown(f"<div class='ds-card' style='display:grid;grid-template-columns:repeat(auto-fill,minmax(88px,1fr));gap:12px'>{chips}</div>",
                unsafe_allow_html=True)

    section_title("주인공 숫자 블록")
    hero("<span class='mk-name'>삼성전자</span><span class='ds-code'>005930</span>", "71,200", "원", change=886,
         change_text="+886원 (+1.26%)", meta="한국 장중 · 14:32 기준 · 약 20분 지연")
    hero("내 자산", "19,022,238", "원", change=-120000, change_text="-120,000원 (-0.63%)", meta="2023-01-02 ~ 2024-12-31")

    section_title("목록 행", action=("전체 보기", "gal_all", _noop, ()))
    list_rows([
        {"name": "삼성전자", "sub": "국내", "value": "71,200원", "change": 0.0126},
        {"name": "NVDA", "sub": "해외", "value": "$138.90", "change": 0.0412},
        {"name": "TSLA", "sub": "해외", "value": "$341.00", "change": -0.0356},
        {"name": "비트코인", "sub": "코인", "value": "143,250,000원", "change": 0.0},
    ], "gallery", on_click=_noop)

    section_title("2열 정보 목록")
    info_list([("시가", "70,455원"), ("전일 종가", "70,314원"), ("고가", "71,770원"), ("저가", "69,892원"),
               ("거래량", "1,235만"), ("시가총액", "420.1조원"), ("52주 범위", "52,688원 ~ 86,152원"), ("PER", "13.42배")])

    section_title("카드 · 결론 배너")
    banner("하루에 <b>29만 원</b> 넘게 잃을 확률은 5%예요", tone="down", icon="shield")
    banner("오늘 관심 종목 5개 중 3개가 올랐어요", tone="up")
    st.markdown("<div class='ds-card'><div style='font-weight:700'>카드</div>"
                "<div style='color:var(--text-2);font-size:var(--fs-sub);margin-top:4px'>테두리와 그림자 없이 표면 밝기로만 구분해요.</div></div>",
                unsafe_allow_html=True)

    section_title("핵심 지표")
    kpi_grid([
        {"label": "VaR 95%", "value": "1.52", "unit": "%", "key": True, "sub": "하루 최대 예상 손실 · 29만 원", "meta": "역사적 방식"},
        {"label": "ES 95%", "value": "1.87", "unit": "%", "sub": "나쁜 5% 날의 평균 손실", "meta": "CVaR"},
        {"label": "연변동성", "value": "15.99", "unit": "%", "sub": "1년 동안 흔들리는 정도", "meta": "일간 × √252"},
        {"label": "최대 낙폭", "value": "-15.34", "unit": "%", "sub": "고점에서 가장 크게 빠진 폭", "meta": "MDD"},
    ])

    section_title("버튼")
    c1, c2, c3 = st.columns(3)
    c1.button("분석하기", key="gal_b1", type="primary", width="stretch")
    c2.button("다시 시도", key="gal_b2", width="stretch")
    c3.button("전체 보기", key="gal_b3", type="tertiary")

    section_title("칩 · 세그먼트 · 탭")
    st.pills("칩", ["삼성전자", "SK하이닉스", "AAPL", "NVDA"], key="gal_pills", default="AAPL", label_visibility="collapsed")
    st.segmented_control("세그먼트", ["1일", "1주", "1개월", "3개월", "1년", "5년"], key="gal_seg", default="1개월",
                         label_visibility="collapsed")
    t1, t2, t3 = st.tabs(["차트", "정보", "뉴스"])
    t1.caption("탭 내용이 여기에 나와요.")

    section_title("입력")
    c1, c2 = st.columns(2)
    c1.selectbox("선택 상자", ["이동평균 교차", "모멘텀", "RSI"], key="gal_sel")
    c2.text_input("입력칸", key="gal_text", placeholder="종목 이름, 코드, 티커로 찾기")
    st.slider("슬라이더", 5, 60, 20, key="gal_slider")
    st.toggle("토글 · 자동 새로고침", key="gal_toggle", value=True)
    st.file_uploader("파일 올리기", key="gal_file", type=["json"])

    section_title("차트")
    tv_chart(_sample_candles(), data_key=f"gallery|{T.mode()}|{T.colors_style()}", title="샘플", decimals=0,
             delay_label="샘플 데이터", key="gal_tv")
    value = pd.Series(10_000_000 * np.exp(np.cumsum(np.random.default_rng(3).normal(0.0006, 0.012, 300))),
                      index=pd.bdate_range("2023-01-02", periods=300))
    st.plotly_chart(charts.portfolio_value_chart(value, 10_000_000), width="stretch", config={"displayModeBar": False})
    vals = list(np.cumsum(np.random.default_rng(1).normal(0, 1, 22)))
    st.markdown(f"<div class='ds-card' style='display:grid;grid-template-columns:repeat(3,1fr);gap:24px'>"
                f"<div>{sparkline(vals, 'up')}</div><div>{sparkline(vals[::-1], 'down')}</div><div>{sparkline(vals, 'flat')}</div></div>",
                unsafe_allow_html=True)

    section_title("넓은 표 (핸드폰에서는 카드 목록)")
    data_table(pd.DataFrame({"종목": ["삼성전자", "AAPL", "비트코인"], "비중": ["30.0%", "25.0%", "15.0%"],
                             "위험 기여도": ["23.2%", "12.0%", "22.7%"], "연수익률": ["+29.15%", "+29.60%", "+31.70%"],
                             "1일 VaR 95%": ["2.52%", "2.47%", "4.92%"]}), title_col="종목")

    section_title("상태")
    empty_state("관심 종목을 추가하면 여기서 한눈에 볼 수 있어요", "종목 화면에서 관심 추가하기를 눌러 보세요.",
                action=("종목 찾아보기", "gal_empty", _noop, ()), icon="star")
    error_state("시세를 불러오지 못했어요", "인터넷 연결이 잠시 끊긴 것 같아요.", retry_key="gal_retry", icon="wifi-off")
    skeleton("list")
    skeleton("dashboard")
