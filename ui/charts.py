"""
ui/charts.py : plotly 차트 그리기
==========================================================================
  1. equity_chart   : 누적수익률 비교 (전략 vs Buy & Hold vs 벤치마크)
  2. price_chart    : 주가 + 매수/매도 시점 (+ 이동평균선, RSI)
  3. drawdown_chart : 낙폭(최고점 대비 하락률)

plotly 란?
  - 마우스를 올리면 값이 보이고, 드래그로 확대·더블클릭으로 원상복구되는 '움직이는' 차트 도구
  - go.Figure() 로 빈 도화지를 만들고, add_trace() 로 선이나 점을 하나씩 얹는 방식
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from backtest import drawdown_series
from ui import theme as T

# 색깔 정리 (전부 디자인 시스템 ui/theme.py 에서, 그릴 때마다 지금 설정의 색으로):
#   전략 = 포인트 색, Buy & Hold = 보조 글자색, 벤치마크 = 채도 낮은 계열색, 매수/매도 = 상승/하락 색
def _bench_colors():
    s = T.SERIES
    return [s[1], s[4], s[3], s[5], s[6]]


def _base_layout(fig: go.Figure, height: int = 420, y_title: str = "") -> go.Figure:
    """
    모든 차트에 공통으로 적용하는 모양 (금융 분석 소프트웨어 스타일)
      - 카드와 같은 어두운 바탕, 세로 격자 없음, 가로 격자는 아주 옅게
      - 축 글자는 회색 작은 글씨, 단위는 축 제목으로, 범례는 위쪽 한 줄
    """
    fig.update_layout(
        template="plotly_dark" if T.mode() == "dark" else "plotly_white",
        height=height,
        margin=dict(l=8, r=8, t=36, b=8),
        hovermode="x unified",               # 마우스를 올리면 같은 날짜의 모든 값을 한 번에 표시
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, bgcolor="rgba(0,0,0,0)",
                    font=dict(size=12, color=T.TEXT_2)),
        font=dict(family=T.FONT, size=12, color=T.TEXT_2),
        paper_bgcolor=T.SURFACE, plot_bgcolor=T.SURFACE,
        hoverlabel=dict(bgcolor=T.SURFACE_2, font_color=T.TEXT, bordercolor=T.SURFACE_2, font_family=T.FONT, font_size=12),
        yaxis_title=y_title,
    )
    fig.update_xaxes(showgrid=False, showline=False, ticks="", tickfont=dict(size=12, color=T.TEXT_2),
                     title_font=dict(size=12, color=T.TEXT_2))
    fig.update_yaxes(gridcolor=T.LINE, gridwidth=1, zeroline=True, zerolinecolor=T.LINE, zerolinewidth=1,
                     showline=False, tickfont=dict(size=12, color=T.TEXT_2), title_font=dict(size=12, color=T.TEXT_2))
    return fig


# ---------------------------------------------------------------------------
# 1) 누적수익률 비교
# ---------------------------------------------------------------------------
def equity_chart(curves: pd.DataFrame, strategy_name: str, buy_hold_name: str) -> go.Figure:
    """
    curves : 출발선 1.0 으로 맞춘 곡선 표 (열 = 이름)
    화면에는 (곡선 − 1) × 100 = 누적수익률(%) 로 표시
    """
    fig = go.Figure()
    bench_i = 0
    for name in curves.columns:
        pct = (curves[name] - 1) * 100
        if name == strategy_name:
            style = dict(color=T.ACCENT, width=3)
        elif name == buy_hold_name:
            style = dict(color=T.TEXT_2, width=2, dash="dash")
        else:
            style = dict(color=_bench_colors()[bench_i % len(_bench_colors())], width=1.6)
            bench_i += 1
        fig.add_trace(go.Scatter(
            x=pct.index, y=pct, name=name, mode="lines", line=style,
            hovertemplate="%{y:+.2f}%",
        ))
    fig.add_hline(y=0, line_width=1, line_color=T.LINE)
    return _base_layout(fig, 440, "누적수익률 (%)")


# ---------------------------------------------------------------------------
# 2) 주가 + 매수/매도
# ---------------------------------------------------------------------------
def price_chart(prices: pd.Series, trades: pd.DataFrame, indicators: dict,
                currency_symbol: str, rsi_levels: tuple | None = None) -> go.Figure:
    """
    prices      : 주가
    trades      : 매수/매도 시점 표 (date, price, type)
    indicators  : {"20일 이동평균": Series, "RSI": Series, ...}
    rsi_levels  : (과매도, 과매수) — RSI 전략일 때 아래쪽에 RSI 그래프를 함께 그림
    """
    has_rsi = "RSI" in indicators
    if has_rsi:
        # 위(주가) 70%, 아래(RSI) 30% 로 나눈 2층 차트
        fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.7, 0.3], vertical_spacing=0.04)
    else:
        fig = make_subplots(rows=1, cols=1)

    # 주가 선
    fig.add_trace(go.Scatter(
        x=prices.index, y=prices, name="주가", mode="lines",
        line=dict(color=T.TEXT_2, width=1.5),
        hovertemplate=f"{currency_symbol}%{{y:,.2f}}",
    ), row=1, col=1)

    # 이동평균선
    ma_colors = [T.SERIES[1], T.SERIES[3]]
    ma_names = [k for k in indicators if k != "RSI"]
    for i, name in enumerate(ma_names):
        fig.add_trace(go.Scatter(
            x=indicators[name].index, y=indicators[name], name=name, mode="lines",
            line=dict(color=ma_colors[i % 2], width=1.3), hovertemplate=f"{currency_symbol}%{{y:,.2f}}",
        ), row=1, col=1)

    # 매수(▲ 초록) / 매도(▼ 빨강) 표시
    for kind, symbol, color in [("매수", "triangle-up", T.UP), ("매도", "triangle-down", T.DOWN)]:
        points = trades[trades["type"] == kind]
        if points.empty:
            continue
        fig.add_trace(go.Scatter(
            x=points["date"], y=points["price"], name=kind, mode="markers",
            marker=dict(symbol=symbol, size=12, color=color, line=dict(color=T.SURFACE, width=1)),
            hovertemplate=f"{kind} {currency_symbol}%{{y:,.2f}}<extra></extra>",
        ), row=1, col=1)

    # RSI (아래층)
    if has_rsi:
        rsi = indicators["RSI"]
        fig.add_trace(go.Scatter(x=rsi.index, y=rsi, name="RSI", mode="lines",
                                 line=dict(color=T.SERIES[3], width=1.3), hovertemplate="%{y:.1f}"), row=2, col=1)
        low, high = rsi_levels or (30, 70)
        fig.add_hline(y=low, line_dash="dot", line_color=T.UP, row=2, col=1)
        fig.add_hline(y=high, line_dash="dot", line_color=T.DOWN, row=2, col=1)
        fig.update_yaxes(range=[0, 100], title_text="RSI", row=2, col=1)

    fig = _base_layout(fig, 520 if has_rsi else 440)
    fig.update_yaxes(title_text=f"주가 ({currency_symbol})", row=1, col=1)
    return fig


# ---------------------------------------------------------------------------
# 3) 낙폭
# ---------------------------------------------------------------------------
def drawdown_chart(results: list) -> go.Figure:
    """
    results : BacktestResult 목록 (첫 번째 = 전략, 두 번째 = Buy & Hold)
    0% = 최고점, -20% = 최고점보다 20% 낮은 상태
    """
    fig = go.Figure()
    styles = [
        dict(color=T.ACCENT, fill="tozeroy", fillcolor="rgba(98,140,255,0.18)"),
        dict(color=T.TEXT_2, fill=None, fillcolor=None),
    ]
    for result, style in zip(results, styles):
        dd = drawdown_series(result.returns) * 100
        fig.add_trace(go.Scatter(
            x=dd.index, y=dd, name=result.name, mode="lines",
            line=dict(color=style["color"], width=1.6), fill=style["fill"], fillcolor=style["fillcolor"],
            hovertemplate="%{y:.2f}%",
        ))
    return _base_layout(fig, 300, "낙폭 (%)")


# ---------------------------------------------------------------------------
# 4) 과최적화 검증용 차트
# ---------------------------------------------------------------------------
def heatmap_chart(grid: pd.DataFrame, x_label: str, y_label: str, title: str,
                  best: tuple, current: tuple, value_format: str = ".2f",
                  zrange: tuple | None = None, best_label: str = "학습 최고 조합") -> go.Figure:
    """
    파라미터 민감도 히트맵 : 조합마다 성과를 색으로 칠한 지도
      grid    : 행 = y 값, 열 = x 값, 칸 = 성과
      best    : (x, y) 학습 구간 최고 조합 → ★ 표시
      current : (x, y) 현재 시험 조건 → ○ 표시
      zrange  : 색 범위 (학습·검증 두 지도의 색 기준을 똑같이 맞추기 위해 사용)
    빨강 = 나쁨, 노랑 = 보통, 초록 = 좋음.
    빈칸 = 불가능한 조합 (예: 단기 ≥ 장기) 이거나, 매매가 한 번도 없어 지표를 계산할 수 없는 조합
    """
    x = [str(v) for v in grid.columns]
    y = [str(v) for v in grid.index]
    z = grid.values.astype(float)
    text = [[("" if np.isnan(v) else format(v, value_format)) for v in row] for row in z]
    fig = go.Figure(go.Heatmap(
        x=x, y=y, z=z, text=text, texttemplate="%{text}", textfont=dict(size=12, color=T.TEXT),
        colorscale=[[0, T.NEG], [0.5, T.SURFACE_2], [1, T.POS]], zmid=0,
        zmin=zrange[0] if zrange else None, zmax=zrange[1] if zrange else None,
        hovertemplate=f"{x_label}: %{{x}}<br>{y_label}: %{{y}}<br>값: %{{z:{value_format}}}<extra></extra>",
        colorbar=dict(thickness=12),
    ))
    # ★ 학습 최고 조합, ○ 현재 설정
    fig.add_trace(go.Scatter(x=[str(best[0])], y=[str(best[1])], mode="markers", name=best_label,
                             marker=dict(symbol="star", size=22, color="rgba(0,0,0,0)",
                                         line=dict(color=T.TEXT_2, width=2)), hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=[str(current[0])], y=[str(current[1])], mode="markers", name="현재 설정",
                             marker=dict(symbol="circle-open", size=26, color=T.ACCENT,
                                         line=dict(width=3)), hoverinfo="skip"))
    fig = _base_layout(fig, 420)
    fig.update_layout(title=dict(text=title, x=0, font=dict(size=15)), hovermode="closest",
                      margin=dict(l=10, r=10, t=60, b=10),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=1))
    fig.update_xaxes(title_text=x_label, type="category", showgrid=False)
    fig.update_yaxes(title_text=y_label, type="category", showgrid=False)
    return fig


def sensitivity_bar_chart(train: pd.Series, test: pd.Series, x_label: str, metric_name: str,
                          best_x, current_x) -> go.Figure:
    """
    파라미터가 하나뿐인 전략(모멘텀)용 민감도 막대그래프
    학습(회색)과 검증(파랑)을 나란히 그려, 같은 값에서 둘이 비슷하게 높은지 비교
    """
    x = [str(v) for v in train.index]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=x, y=train.values, name="학습 구간", marker_color=T.FAINT,
                         hovertemplate="%{y:.2f}"))
    fig.add_trace(go.Bar(x=x, y=test.values, name="검증 구간", marker_color=T.ACCENT,
                         hovertemplate="%{y:.2f}"))
    fig.add_annotation(x=str(best_x), y=float(train[best_x]), text="★ 학습 최고", showarrow=True,
                       arrowhead=2, yshift=10, font=dict(size=12))
    if str(current_x) != str(best_x):
        fig.add_annotation(x=str(current_x), y=float(max(train[current_x], test[current_x], 0)),
                           text="○ 현재 설정", showarrow=True, arrowhead=2, yshift=10, ay=-50,
                           font=dict(size=12, color=T.ACCENT))
    fig.add_hline(y=0, line_width=1, line_color=T.LINE)
    fig = _base_layout(fig, 400, metric_name)
    fig.update_layout(barmode="group", hovermode="x unified")
    fig.update_xaxes(title_text=x_label, type="category")
    return fig


def split_equity_chart(curves: pd.DataFrame, split_date) -> go.Figure:
    """
    전체 기간 누적수익률 + 학습/검증 경계선
    오른쪽 파란 배경 = 검증 구간 (학습 때 한 번도 보지 않은 기간)
    """
    fig = go.Figure()
    palette = [T.ACCENT, T.SERIES[1], T.TEXT_2]
    for i, name in enumerate(curves.columns):
        pct = (curves[name] - 1) * 100
        style = dict(color=palette[i % len(palette)], width=2.6 if i == 0 else 1.8)
        if name == "Buy & Hold":
            style.update(dash="dash", width=1.8)
        fig.add_trace(go.Scatter(x=pct.index, y=pct, name=name, mode="lines", line=style,
                                 hovertemplate="%{y:+.2f}%"))
    fig.add_vrect(x0=split_date, x1=curves.index[-1], fillcolor="rgba(98,140,255,0.07)", line_width=0,
                  annotation_text="검증 구간", annotation_position="top left")
    fig.add_vline(x=split_date, line_width=1.5, line_dash="dot", line_color=T.MUTED)
    fig.add_annotation(x=split_date, y=1, yref="paper", text="◀ 학습 구간", showarrow=False,
                       xanchor="right", yanchor="top", xshift=-8, font=dict(color=T.MUTED))
    fig.add_hline(y=0, line_width=1, line_color=T.LINE)
    return _base_layout(fig, 420, "누적수익률 (%)")


def param_path_chart(path: pd.DataFrame, x_label: str, y_label: str | None) -> go.Figure:
    """
    워크포워드 회차마다 고른 파라미터의 변화 (계단 모양 선)
    선이 자주 크게 오르내리면 → 최적값이 불안정 (그때그때 우연히 맞은 숫자일 가능성)
    """
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=path.index, y=path["x"].astype(float), name=x_label, mode="lines+markers",
                             line=dict(shape="hv", color=T.ACCENT, width=2)))
    if y_label is not None and "y" in path:
        fig.add_trace(go.Scatter(x=path.index, y=path["y"].astype(float), name=y_label, mode="lines+markers",
                                 line=dict(shape="hv", color=T.SERIES[1], width=2)))
    return _base_layout(fig, 300, "고른 값")


def compare_bar_chart(series: dict, x_label: str, metric_name: str, best: dict) -> go.Figure:
    """
    파라미터가 하나뿐인 전략(모멘텀)의 시장 비교 막대그래프
    series : {시장 이름: 파라미터 값별 성과 Series},  best : {시장 이름: 최적 x 값}
    """
    colors = [T.ACCENT, T.SERIES[1]]
    fig = go.Figure()
    for i, (name, values) in enumerate(series.items()):
        fig.add_trace(go.Bar(x=[str(v) for v in values.index], y=values.values, name=name,
                             marker_color=colors[i % 2], hovertemplate="%{y:.2f}"))
        bx = best[name]
        fig.add_annotation(x=str(bx), y=float(values[bx]), text=f"★ {name}", showarrow=True, arrowhead=2,
                           ay=-30 - 25 * i, font=dict(size=12, color=colors[i % 2]))
    fig.add_hline(y=0, line_width=1, line_color=T.LINE)
    fig = _base_layout(fig, 400, metric_name)
    fig.update_layout(barmode="group", hovermode="x unified")
    fig.update_xaxes(title_text=x_label, type="category")
    return fig


# ---------------------------------------------------------------------------
# 5) 리스크 탭용 차트
# ---------------------------------------------------------------------------
def _risk_colors():
    return [T.ACCENT, T.SERIES[4], T.TEXT_2]


def rolling_chart(rolling: dict, column: str, y_title: str, percent: bool = False,
                  hline: float | None = None, hline_text: str = "") -> go.Figure:
    """
    롤링 지표 선 그래프 (전략 / 변동성 타겟팅 / Buy & Hold)
    rolling : {이름: 롤링 지표 표},  column : "변동성" 또는 "샤프지수"
    """
    fig = go.Figure()
    for i, (name, table) in enumerate(rolling.items()):
        series = table[column].dropna()
        y = series * 100 if percent else series
        dash = "dash" if "Buy & Hold" in name else None
        fig.add_trace(go.Scatter(x=series.index, y=y, name=name, mode="lines",
                                 line=dict(color=_risk_colors()[i % 3], width=2 if i == 0 else 1.6, dash=dash),
                                 hovertemplate="%{y:.1f}%" if percent else "%{y:.2f}"))
    if hline is not None:
        fig.add_hline(y=hline * 100 if percent else hline, line_dash="dot", line_color=T.NEG,
                      annotation_text=hline_text, annotation_position="top left")
    fig.add_hline(y=0, line_width=1, line_color=T.LINE)
    return _base_layout(fig, 340, y_title)


def mc_histogram_chart(final, scenarios: dict) -> go.Figure:
    """
    몬테카를로 1년 뒤 수익률 분포 (막대 = 시뮬레이션 개수)
    빨강 점선 = 최악(하위 5%), 회색 = 중간, 초록 = 최선(상위 5%)
    """
    fig = go.Figure(go.Histogram(x=np.asarray(final) * 100, nbinsx=50, marker_color="rgba(98,140,255,0.55)",
                                 hovertemplate="수익률 %{x:.1f}%<br>시뮬레이션 %{y}개<extra></extra>", name="분포"))
    marks = [("최악 (하위 5%)", T.NEG), ("중간 (50%)", T.MUTED), ("최선 (상위 5%)", T.POS)]
    for i, (key, color) in enumerate(marks):
        fig.add_vline(x=scenarios[key] * 100, line_dash="dash", line_color=color, line_width=2)
        fig.add_annotation(x=scenarios[key] * 100, y=1, yref="paper", yanchor="bottom",
                           text=f"{key.split(' ')[0]} {scenarios[key] * 100:+.1f}%",
                           showarrow=False, font=dict(color=color, size=12), yshift=4 + 14 * (i % 2))
    fig.add_vline(x=0, line_width=1, line_color=T.TEXT_2)
    fig = _base_layout(fig, 360, "시뮬레이션 수")
    fig.update_layout(hovermode="closest", showlegend=False, margin=dict(l=10, r=10, t=50, b=10))
    fig.update_xaxes(title_text="1년 뒤 누적수익률 (%)")
    return fig


def mc_fan_chart(bands: pd.DataFrame, samples: pd.DataFrame) -> go.Figure:
    """
    몬테카를로 경로 부채꼴 차트
      연한 띠 = 5~95% 범위, 진한 띠 = 25~75% 범위, 굵은 선 = 중간(50%) 경로, 가는 회색 선 = 예시 경로들
    """
    fig = go.Figure()
    for col in samples.columns:                            # 예시 경로 (흐리게)
        fig.add_trace(go.Scatter(x=samples.index, y=samples[col] * 100, mode="lines", showlegend=False,
                                 line=dict(color="rgba(146,159,178,0.22)", width=1), hoverinfo="skip"))
    x = bands.index
    for low, high, alpha, label in [("p5", "p95", 0.15, "5~95% 범위"), ("p25", "p75", 0.30, "25~75% 범위")]:
        fig.add_trace(go.Scatter(x=x, y=bands[high] * 100, mode="lines", line=dict(width=0), showlegend=False,
                                 hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=x, y=bands[low] * 100, mode="lines", line=dict(width=0), fill="tonexty",
                                 fillcolor=f"rgba(98,140,255,{alpha})", name=label, hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=x, y=bands["p50"] * 100, mode="lines", name="중간 경로 (50%)",
                             line=dict(color=T.ACCENT, width=2.5), hovertemplate="%{y:+.1f}%"))
    fig.add_hline(y=0, line_width=1, line_color=T.TEXT_2)
    fig = _base_layout(fig, 380, "누적수익률 (%)")
    fig.update_xaxes(title_text="앞으로의 거래일 (252일 ≈ 1년)")
    return fig


def correlation_heatmap(corr: pd.DataFrame) -> go.Figure:
    """
    상관계수 히트맵 : 1 = 완전히 같이 움직임, 0 = 무관, -1 = 정반대로 움직임
    파랑(낮음) → 빨강(높음). 낮을수록 섞었을 때 분산 효과가 큼
    """
    z = corr.values
    text = [[f"{v:.2f}" for v in row] for row in z]
    fig = go.Figure(go.Heatmap(
        z=z, x=list(corr.columns), y=list(corr.index), text=text, texttemplate="%{text}", textfont=dict(color=T.TEXT),
        colorscale=[[0, T.ACCENT], [0.5, T.SURFACE_2], [1, T.NEG]], zmin=-1, zmax=1, colorbar=dict(thickness=10, outlinewidth=0),
        hovertemplate="%{y} ↔ %{x}<br>상관계수 %{z:.2f}<extra></extra>",
    ))
    fig = _base_layout(fig, max(360, 60 * len(corr) + 120))
    fig.update_layout(hovermode="closest", margin=dict(l=10, r=10, t=20, b=10))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(showgrid=False, tickangle=-30)
    return fig


# ---------------------------------------------------------------------------
# 6) 전략 실험실용 차트
# ---------------------------------------------------------------------------
def lab_multi_chart(table: pd.DataFrame) -> go.Figure:
    """
    여러 종목에 같은 전략을 돌린 결과 : 종목별 '내 전략 CAGR' vs 'Buy & Hold CAGR' 막대
    막대 위 색 띠로 시장(미국/한국)을 구분
    """
    labels = [f"{n} ({m})" for n, m in zip(table["종목"], table["시장"])]
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=table["전략 CAGR"] * 100, name="내 전략", marker_color=T.ACCENT,
                         hovertemplate="%{y:+.2f}%"))
    fig.add_trace(go.Bar(x=labels, y=table["B&H CAGR"] * 100, name="Buy & Hold", marker_color=T.FAINT,
                         hovertemplate="%{y:+.2f}%"))
    fig.add_hline(y=0, line_width=1, line_color=T.TEXT_2)
    fig = _base_layout(fig, 380, "CAGR (%)")
    fig.update_layout(barmode="group", hovermode="x unified")
    fig.update_xaxes(type="category")
    return fig


# ---------------------------------------------------------------------------
# 시세 탭: 증권 앱 스타일 주가 차트 (캔들 + 거래량 + 보조지표)
# ---------------------------------------------------------------------------
UP_COLOR, DOWN_COLOR = T.POS, T.NEG              # 상승 초록 · 하락 빨강 (디자인 시스템)


def stock_chart(df: pd.DataFrame, date_format: str, chart_type: str = "캔들", mas=(),
                show_bb: bool = False, show_rsi: bool = False, show_macd: bool = False,
                prev_close: float | None = None, currency: str = "USD") -> go.Figure:
    """
    증권 앱처럼 생긴 주가 차트
      df          : Open·High·Low·Close·Volume (+ services.market.add_indicators 가 붙인 지표 열)
      date_format : x축 글자 형식 ("%H:%M" 이면 시:분)
      chart_type  : "캔들" (봉 차트) 또는 "라인" (종가 선)
      prev_close  : 1일 차트에 '전일 종가' 점선을 그릴 때
    x축은 '날짜 순번'으로 그려서 장이 쉬는 밤 · 주말 · 공휴일의 빈 공간이 생기지 않게 했어요. (증권 앱과 같은 방식)
    """
    rows = ["price", "volume"] + (["rsi"] if show_rsi else []) + (["macd"] if show_macd else [])
    heights = {"price": 0.58, "volume": 0.16, "rsi": 0.13, "macd": 0.13}
    total = sum(heights[r] for r in rows)
    fig = make_subplots(rows=len(rows), cols=1, shared_xaxes=True, vertical_spacing=0.025,
                        row_heights=[heights[r] / total for r in rows])
    row_of = {name: i + 1 for i, name in enumerate(rows)}
    x = df.index.strftime(date_format)
    price_fmt = ",.0f" if currency == "KRW" else ",.2f"

    # 1) 주가
    if chart_type == "캔들":
        fig.add_trace(go.Candlestick(
            x=x, open=df["Open"], high=df["High"], low=df["Low"], close=df["Close"], name="주가",
            increasing=dict(line=dict(color=UP_COLOR, width=1), fillcolor=UP_COLOR),
            decreasing=dict(line=dict(color=DOWN_COLOR, width=1), fillcolor=DOWN_COLOR),
            showlegend=False), row=1, col=1)
    else:
        first, last = df["Close"].iloc[0], df["Close"].iloc[-1]
        color = UP_COLOR if last >= (prev_close or first) else DOWN_COLOR
        fig.add_trace(go.Scatter(x=x, y=df["Close"], name="종가", mode="lines",
                                 line=dict(color=color, width=2), showlegend=False,
                                 hovertemplate=f"%{{y:{price_fmt}}}<extra>종가</extra>"), row=1, col=1)

    for n in mas:
        col = f"MA{n}"
        if col in df:
            from services.market import MA_COLORS
            fig.add_trace(go.Scatter(x=x, y=df[col], name=f"{n}선", mode="lines",
                                     line=dict(color=MA_COLORS.get(n, "#999"), width=1.3),
                                     hovertemplate=f"%{{y:{price_fmt}}}<extra>{n}선</extra>"), row=1, col=1)
    if show_bb and "BB_upper" in df:
        for col, label in (("BB_upper", "볼린저 상단"), ("BB_lower", "볼린저 하단")):
            fig.add_trace(go.Scatter(x=x, y=df[col], name=label, mode="lines",
                                     line=dict(color=T.SERIES[3], width=1, dash="dot"),
                                     fill="tonexty" if col == "BB_lower" else None,
                                     fillcolor="rgba(179,140,255,0.08)",
                                     hovertemplate=f"%{{y:{price_fmt}}}<extra>{label}</extra>"), row=1, col=1)
    if prev_close:
        fig.add_hline(y=prev_close, line=dict(color=T.MUTED, width=1, dash="dash"),
                      annotation_text="전일 종가", annotation_position="top left",
                      annotation_font=dict(size=12, color=T.MUTED), row=1, col=1)

    # 2) 거래량 (그 봉이 올랐으면 빨강, 내렸으면 파랑)
    up = df["Close"] >= df["Open"]
    fig.add_trace(go.Bar(x=x, y=df["Volume"], name="거래량", showlegend=False,
                         marker_color=np.where(up, UP_COLOR, DOWN_COLOR), opacity=0.55,
                         hovertemplate="%{y:,.0f}<extra>거래량</extra>"), row=row_of["volume"], col=1)

    # 3) RSI
    if show_rsi and "RSI" in df:
        r = row_of["rsi"]
        fig.add_trace(go.Scatter(x=x, y=df["RSI"], name="RSI", mode="lines", showlegend=False,
                                 line=dict(color=T.SERIES[3], width=1.3),
                                 hovertemplate="%{y:.1f}<extra>RSI</extra>"), row=r, col=1)
        for level in (70, 30):
            fig.add_hline(y=level, line=dict(color=T.LINE, width=1, dash="dot"), row=r, col=1)
        fig.update_yaxes(range=[0, 100], tickvals=[30, 70], row=r, col=1)

    # 4) MACD
    if show_macd and "MACD" in df:
        r = row_of["macd"]
        fig.add_trace(go.Bar(x=x, y=df["MACD_hist"], name="MACD 히스토그램", showlegend=False,
                             marker_color=np.where(df["MACD_hist"] >= 0, UP_COLOR, DOWN_COLOR), opacity=0.45,
                             hovertemplate="%{y:.2f}<extra>히스토그램</extra>"), row=r, col=1)
        fig.add_trace(go.Scatter(x=x, y=df["MACD"], name="MACD", mode="lines", showlegend=False,
                                 line=dict(color=T.ACCENT, width=1.2),
                                 hovertemplate="%{y:.2f}<extra>MACD</extra>"), row=r, col=1)
        fig.add_trace(go.Scatter(x=x, y=df["MACD_signal"], name="시그널", mode="lines", showlegend=False,
                                 line=dict(color=T.SERIES[1], width=1.2),
                                 hovertemplate="%{y:.2f}<extra>시그널</extra>"), row=r, col=1)

    # 오른쪽 위 이름표 (보조지표 칸이 무엇인지)
    for name, label in (("volume", "거래량"), ("rsi", "RSI(14)"), ("macd", "MACD(12,26,9)")):
        if name in row_of:
            axis = "y domain" if row_of[name] == 1 else f"y{row_of[name]} domain"
            fig.add_annotation(text=label, xref="paper", yref=axis, x=0.005, y=0.98, showarrow=False,
                               xanchor="left", yanchor="top", font=dict(size=12, color=T.MUTED))

    height = 420 + 110 * (len(rows) - 2)
    _base_layout(fig, height=height)
    fig.update_layout(xaxis_rangeslider_visible=False, dragmode=False, bargap=0.15, legend_traceorder="normal",
                      margin=dict(l=6, r=6, t=26, b=6))
    fig.update_xaxes(type="category", nticks=6, showspikes=True, spikemode="across",
                     spikethickness=1, spikecolor=T.MUTED, spikedash="dot")
    fig.update_yaxes(side="right", tickformat=price_fmt, row=1, col=1)
    fig.update_yaxes(side="right", showticklabels=False, row=row_of["volume"], col=1)
    for name in ("rsi", "macd"):
        if name in row_of:
            fig.update_yaxes(side="right", row=row_of[name], col=1)
    return fig


# ---------------------------------------------------------------------------
# 포트폴리오 위험 대시보드 차트 (계산 결과를 '보여주기만' 함 — 계산은 services/portfolio.py)
# ---------------------------------------------------------------------------
def _won_axis(fig, title="원"):
    fig.update_yaxes(tickformat=",.0f", title_text=title)


def portfolio_value_chart(value: pd.Series, initial: float) -> go.Figure:
    """평가금액 추이 (시작 금액 점선 기준)"""
    fig = go.Figure(go.Scatter(
        x=value.index, y=value.values, name="평가금액", mode="lines", line=dict(color=T.ACCENT, width=1.8),
        fill="tozeroy", fillcolor="rgba(99,139,255,0.06)",
        hovertemplate="%{x|%Y-%m-%d}<br>%{y:,.0f}원<extra></extra>",
    ))
    fig.add_hline(y=initial, line=dict(color=T.FAINT, width=1, dash="dot"),
                  annotation_text="시작 금액", annotation_position="top left", annotation_font=dict(size=12, color=T.FAINT))
    fig = _base_layout(fig, 300)
    _won_axis(fig, "평가금액 (원)")
    lo, hi = float(value.min()), float(value.max())
    pad = (hi - lo) * 0.08 or hi * 0.05
    fig.update_yaxes(range=[lo - pad, hi + pad])                      # 0 부터 그리지 않고 움직임이 보이게
    fig.update_layout(showlegend=False, hovermode="x")
    return fig


def return_histogram(returns: pd.Series, var95: float, es95: float, var99: float) -> go.Figure:
    """
    하루 수익률 분포 + VaR · ES 표시
      VaR 95% 보다 나쁜 날(꼬리) 막대만 빨간색 → ES 는 그 꼬리 날들의 평균 손실
    """
    r = returns.iloc[1:].dropna() * 100
    bins = np.linspace(r.min(), r.max(), 61)
    counts, edges = np.histogram(r, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    colors = [T.NEG if c <= -var95 * 100 else "rgba(160,174,192,0.45)" for c in centers]
    fig = go.Figure(go.Bar(x=centers, y=counts, marker_color=colors, marker_line_width=0, width=(edges[1] - edges[0]) * 0.92,
                           hovertemplate="하루 수익률 %{x:.2f}%<br>%{y}일<extra></extra>", name="일수"))
    for x, label, dash in ((-var95 * 100, f"VaR 95%  −{var95:.2%}", "dash"), (-es95 * 100, f"ES 95%  −{es95:.2%}", "solid"),
                           (-var99 * 100, f"VaR 99%  −{var99:.2%}", "dot")):
        fig.add_vline(x=x, line=dict(color=T.TEXT_2 if dash != "solid" else T.NEG, width=1, dash=dash))
        fig.add_annotation(x=x, y=1, yref="paper", text=label, showarrow=False, xanchor="right", yanchor="top",
                           textangle=-90, font=dict(size=12, color=T.TEXT_2), xshift=-3)
    fig = _base_layout(fig, 300)
    fig.update_xaxes(title_text="하루 수익률 (%)", ticksuffix="%", zeroline=False)
    fig.update_yaxes(title_text="일수")
    fig.update_layout(showlegend=False, hovermode="closest", bargap=0)
    return fig


def var_comparison_chart(var_table: pd.DataFrame) -> go.Figure:
    """신뢰수준(95% · 99%) × 방식(역사적 · 정규분포 · ES) 1일 예상 손실 비교"""
    colors = {"역사적 VaR": T.ACCENT, "정규분포 VaR": T.FAINT, "Expected Shortfall": T.NEG}
    fig = go.Figure()
    for col in ["역사적 VaR", "정규분포 VaR", "Expected Shortfall"]:
        fig.add_trace(go.Bar(
            y=[f"신뢰수준 {i}" for i in var_table.index], x=var_table[col] * 100, name=col, orientation="h",
            marker_color=colors[col], text=[f"{v:.2%}" for v in var_table[col]], textposition="outside",
            textfont=dict(size=12, color=T.TEXT_2), hovertemplate=f"{col} %{{x:.2f}}%<extra></extra>",
        ))
    fig = _base_layout(fig, 260)
    fig.update_xaxes(title_text="1일 예상 손실 (%)", ticksuffix="%", rangemode="tozero")
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(barmode="group", hovermode="closest", bargap=0.35, bargroupgap=0.12)
    return fig


def portfolio_drawdown_chart(drawdown: pd.Series) -> go.Figure:
    """최고점 대비 하락률 (0% 가 최고점)"""
    fig = go.Figure(go.Scatter(x=drawdown.index, y=drawdown.values * 100, mode="lines", fill="tozeroy",
                               line=dict(color=T.NEG, width=1.2), fillcolor="rgba(225,109,121,0.14)",
                               hovertemplate="%{x|%Y-%m-%d}<br>%{y:.2f}%<extra></extra>"))
    fig = _base_layout(fig, 220)
    fig.update_yaxes(title_text="낙폭 (%)", ticksuffix="%")
    fig.update_layout(showlegend=False, hovermode="x")
    return fig


def allocation_chart(weights: pd.Series, contribution: pd.Series) -> go.Figure:
    """
    자산 배분: 비중 vs 위험 기여도 (같은 축, 막대 길이 = 실제 비율 → 왜곡 없음)
    위험 기여도가 비중보다 길면 그 종목이 '비중보다 많은 위험'을 만들고 있다는 뜻
    """
    order = weights.sort_values().index
    fig = go.Figure()
    fig.add_trace(go.Bar(y=list(order), x=weights[order] * 100, name="비중", orientation="h", marker_color=T.ACCENT,
                         hovertemplate="비중 %{x:.1f}%<extra></extra>"))
    fig.add_trace(go.Bar(y=list(order), x=contribution.reindex(order) * 100, name="위험 기여도", orientation="h",
                         marker_color=T.ACCENT_2, hovertemplate="위험 기여도 %{x:.1f}%<extra></extra>"))
    fig = _base_layout(fig, max(220, 44 * len(order) + 90))
    fig.update_xaxes(title_text="비율 (%)", ticksuffix="%", zeroline=True)
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)")
    fig.update_layout(barmode="group", hovermode="closest", bargap=0.3)
    return fig


def frontier_chart(cloud: pd.DataFrame, special: dict) -> go.Figure:
    """효율적 투자선: 무작위 포트폴리오 점(색 = 샤프지수) + 특별한 포트폴리오 표시"""
    fig = go.Figure(go.Scattergl(
        x=cloud["vol"] * 100, y=cloud["ret"] * 100, mode="markers", name="무작위 비중",
        marker=dict(size=4, color=cloud["sharpe"], colorscale=[[0, T.SURFACE_2], [1, T.ACCENT_2]], opacity=0.55,
                    colorbar=dict(title=dict(text="샤프", font=dict(size=12, color=T.MUTED)), thickness=8, outlinewidth=0,
                                  tickfont=dict(size=12, color=T.MUTED))),
        hovertemplate="변동성 %{x:.1f}% · 기대수익 %{y:.1f}%<extra>무작위 비중</extra>",
    ))
    style = {"현재 비중": (T.TEXT, "circle-open", 13), "동일 비중": (T.MUTED, "square", 10),
             "최소 분산": (T.POS, "diamond", 12), "최대 샤프": (T.WARN, "star", 15), "위험 균형": (T.ACCENT, "triangle-up", 12)}
    for name, item in special.items():
        color, symbol, size = style.get(name, (T.TEXT, "circle", 10))
        fig.add_trace(go.Scatter(
            x=[item["vol"] * 100], y=[item["ret"] * 100], mode="markers+text", name=name, text=[name],
            textposition="top center", textfont=dict(size=12, color=color),
            marker=dict(size=size, color=color, symbol=symbol, line=dict(width=1.5, color=color)),
            hovertemplate=f"{name}<br>변동성 %{{x:.1f}}% · 기대수익 %{{y:.1f}}% · 샤프 {item['sharpe']:.2f}<extra></extra>",
        ))
    fig = _base_layout(fig, 400)
    fig.update_xaxes(title_text="연변동성 (%)", ticksuffix="%")
    fig.update_yaxes(title_text="연 기대수익 (%, 과거 평균)", ticksuffix="%")
    fig.update_layout(hovermode="closest", showlegend=False)
    return fig


def weights_compare_chart(special: dict) -> go.Figure:
    """포트폴리오별 비중 (같은 종목 = 같은 색, 가로 막대를 쌓아 100%)"""
    names = list(special)
    assets = list(next(iter(special.values()))["weights"].index)
    fig = go.Figure()
    for i, a in enumerate(assets):
        fig.add_trace(go.Bar(y=names, x=[special[n]["weights"][a] * 100 for n in names], name=a, orientation="h",
                             marker_color=T.SERIES[i % len(T.SERIES)],
                             hovertemplate=f"{a} %{{x:.1f}}%<extra>%{{y}}</extra>"))
    fig = _base_layout(fig, 60 + 46 * len(names))
    fig.update_xaxes(title_text="비중 (%)", ticksuffix="%", range=[0, 100])
    fig.update_yaxes(autorange="reversed", gridcolor="rgba(0,0,0,0)")
    fig.update_layout(barmode="stack", hovermode="closest", bargap=0.35)
    return fig


def stress_chart(df: pd.DataFrame) -> go.Figure:
    """시나리오별 포트폴리오 손익 (가로 막대, 손실 빨강 · 이익 초록)"""
    d = df.iloc[::-1]
    labels = [f"{r['시나리오']}" for _, r in d.iterrows()]
    vals = d["포트폴리오"] * 100
    fig = go.Figure(go.Bar(
        y=labels, x=vals, orientation="h", marker_color=[T.NEG if v < 0 else T.POS for v in vals],
        text=[f"{v:+.1f}%" for v in vals], textposition="outside", textfont=dict(size=12, color=T.TEXT_2),
        customdata=[f"{r['시작']} ~ {r['끝']} · {r['일수']}거래일" for _, r in d.iterrows()],
        hovertemplate="%{y}<br>%{customdata}<br>%{x:+.2f}%<extra></extra>",
    ))
    fig = _base_layout(fig, 70 + 44 * len(d))
    fig.update_xaxes(title_text="그 구간 포트폴리오 손익 (%)", ticksuffix="%")
    fig.update_yaxes(gridcolor="rgba(0,0,0,0)")
    fig.update_layout(showlegend=False, hovermode="closest")
    return fig


def var_backtest_chart(series: pd.DataFrame, level: float) -> go.Figure:
    """하루 수익률(점) vs 그날의 VaR 선, VaR 를 넘은 날은 빨간 점"""
    s = series
    ok, br = s[~s["초과"]], s[s["초과"]]
    fig = go.Figure()
    fig.add_trace(go.Scattergl(x=ok.index, y=ok["수익률"] * 100, mode="markers", name="하루 수익률",
                               marker=dict(size=3, color="rgba(160,174,192,0.45)"),
                               hovertemplate="%{x|%Y-%m-%d}<br>%{y:+.2f}%<extra></extra>"))
    fig.add_trace(go.Scattergl(x=br.index, y=br["수익률"] * 100, mode="markers", name="VaR 초과",
                               marker=dict(size=5, color=T.NEG),
                               hovertemplate="%{x|%Y-%m-%d}<br>%{y:+.2f}% (VaR 초과)<extra></extra>"))
    fig.add_trace(go.Scatter(x=s.index, y=-s["VaR"] * 100, mode="lines", name=f"VaR {level:.0%} (직전 250일)",
                             line=dict(color=T.ACCENT, width=1.4),
                             hovertemplate="%{x|%Y-%m-%d}<br>VaR −%{customdata:.2f}%<extra></extra>",
                             customdata=s["VaR"] * 100))
    fig = _base_layout(fig, 340)
    fig.update_yaxes(title_text="하루 수익률 (%)", ticksuffix="%")
    fig.update_layout(hovermode="closest")
    return fig


# ---------------------------------------------------------------------------
# 옵션 차트
# ---------------------------------------------------------------------------
def iv_smile_chart(chain: pd.DataFrame, spot: float) -> go.Figure:
    """변동성 스마일: 행사가별 내재변동성 (콜 · 풋), 세로 점선 = 현재가"""
    fig = go.Figure()
    for kind, name, color in (("call", "콜", T.SERIES[2]), ("put", "풋", T.SERIES[1])):
        d = chain[(chain["kind"] == kind) & chain["iv"].notna()]
        fig.add_trace(go.Scatter(x=d["strike"], y=d["iv"] * 100, mode="lines+markers", name=name,
                                 line=dict(color=color, width=2), marker=dict(size=5, color=color),
                                 hovertemplate=f"{name} 행사가 %{{x:g}}<br>IV %{{y:.1f}}%<extra></extra>"))
    fig.add_vline(x=spot, line=dict(color=T.TEXT_2, width=1, dash="dot"))
    fig = _base_layout(fig, 300)
    fig.update_xaxes(title_text="행사가 ($)")
    fig.update_yaxes(title_text="내재변동성 (%)", ticksuffix="%")
    return fig


def oi_chart(oi: pd.DataFrame, spot: float, pain: float | None = None) -> go.Figure:
    """행사가별 미결제약정 (콜 위 · 풋 아래로 마주 보는 막대)"""
    fig = go.Figure()
    fig.add_trace(go.Bar(x=oi.index, y=oi["call"], name="콜", marker_color=T.SERIES[2],
                         hovertemplate="콜 %{x:g}<br>%{y:,.0f}계약<extra></extra>"))
    fig.add_trace(go.Bar(x=oi.index, y=-oi["put"], name="풋", marker_color=T.SERIES[1],
                         customdata=oi["put"], hovertemplate="풋 %{x:g}<br>%{customdata:,.0f}계약<extra></extra>"))
    fig.add_vline(x=spot, line=dict(color=T.TEXT_2, width=1, dash="dot"))
    if pain is not None and pain == pain:
        fig.add_vline(x=pain, line=dict(color=T.ACCENT, width=1.5),
                      annotation_text=f"맥스페인 {pain:g}", annotation_font=dict(size=12, color=T.ACCENT))
    fig = _base_layout(fig, 280)
    fig.update_layout(barmode="relative", bargap=0.25)
    fig.update_xaxes(title_text="행사가 ($)")
    fig.update_yaxes(title_text="미결제약정 (계약)", tickformat=",.0f")
    return fig


def payoff_chart(result: dict, spot: float) -> go.Figure:
    """전략 손익: 만기 손익(굵은 선, 이익 영역 · 손실 영역 색) + 오늘 손익(점선)"""
    x, y = result["grid"], result["pnl"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=x, y=np.where(y > 0, y, 0), fill="tozeroy", mode="none", fillcolor=T.UP_SOFT,
                             hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=np.where(y < 0, y, 0), fill="tozeroy", mode="none", fillcolor=T.DOWN_SOFT,
                             hoverinfo="skip", showlegend=False))
    fig.add_trace(go.Scatter(x=x, y=result["today"], mode="lines", name="오늘 기준", line=dict(color=T.TEXT_2, width=1.5, dash="dot"),
                             hovertemplate="주가 $%{x:,.2f}<br>오늘 손익 $%{y:,.0f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=x, y=y, mode="lines", name="만기 손익", line=dict(color=T.ACCENT, width=2.5),
                             hovertemplate="주가 $%{x:,.2f}<br>만기 손익 $%{y:,.0f}<extra></extra>"))
    fig.add_vline(x=spot, line=dict(color=T.TEXT_2, width=1, dash="dot"), annotation_text="현재가",
                  annotation_font=dict(size=12, color=T.TEXT_2))
    for be in result["breakevens"]:
        fig.add_vline(x=be, line=dict(color=T.LINE, width=1))
    fig = _base_layout(fig, 340)
    fig.update_xaxes(title_text="만기 주가 ($)", tickprefix="$")
    fig.update_yaxes(title_text="손익 ($, 1계약)", tickprefix="$", tickformat=",.0f")
    return fig
