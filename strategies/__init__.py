"""
strategies 폴더 : 언제 사고 언제 팔지 정하는 '전략'을 담당합니다.
==========================================================================
파일 구성
    base.py           → 모든 전략이 함께 쓰는 공통 도구 (shift(1) 처리 등)
    moving_average.py → 이동평균 교차
    momentum.py       → 모멘텀
    rsi.py            → RSI

이 파일(__init__.py)의 역할 = '전략 등록부'
  - 모든 전략을 이름표와 함께 한곳에 모아 둡니다.
  - 화면(사이드바)은 이 등록부만 보고 전략 목록과 파라미터 입력칸을 자동으로 만듭니다.

★ 새 전략을 추가하는 방법 (3단계)
  1) strategies 폴더에 새 파일을 만들고, 가격을 받아 포지션(1/0)을 돌려주는 함수를 작성
     (마지막에 base.signal_to_position 을 쓰면 shift(1)이 자동 처리됨)
  2) 아래 import 줄에 그 함수를 추가
  3) STRATEGIES 사전에 StrategySpec 하나를 추가 → 끝! 화면에 자동으로 나타납니다.

사용 예
    from strategies import STRATEGIES, run_strategy
    position = run_strategy("ma_cross", prices, short_window=10, long_window=50)
"""

from dataclasses import dataclass, field
from typing import Callable

from strategies.momentum import momentum
from strategies.moving_average import moving_average_cross
from strategies.rsi import calculate_rsi, rsi_strategy


@dataclass
class ParamSpec:
    """
    전략 파라미터 하나의 '설명서'
    사이드바가 이 정보를 보고 슬라이더(입력칸)를 자동으로 만듭니다.
    """
    name: str            # 함수 인자 이름 (예: "short_window")
    label: str           # 화면에 보일 이름 (예: "단기 이동평균 (일)")
    default: int | float # 기본값
    min_value: int | float
    max_value: int | float
    step: int | float = 1
    help: str = ""       # 물음표(?)에 마우스를 올리면 나오는 설명


@dataclass
class StrategySpec:
    """전략 하나의 '설명서' : 이름, 실행할 함수, 설명, 파라미터 목록"""
    name: str                      # 화면에 보일 이름
    func: Callable                 # 실제로 실행할 전략 함수
    description: str               # 한 줄 설명
    params: list[ParamSpec] = field(default_factory=list)

    def default_params(self) -> dict:
        """기본 파라미터를 {이름: 값} 사전으로 돌려줌"""
        return {p.name: p.default for p in self.params}


# ---------------------------------------------------------------------------
# 전략 등록부 : key(왼쪽)는 코드 안에서 쓰는 이름, value(오른쪽)는 전략 설명서
# ---------------------------------------------------------------------------
STRATEGIES: dict[str, StrategySpec] = {
    "ma_cross": StrategySpec(
        name="이동평균 교차",
        func=moving_average_cross,
        description="단기 이동평균이 장기 이동평균을 위로 뚫으면 매수, 아래로 뚫으면 매도",
        params=[
            ParamSpec("short_window", "단기 이동평균 (일)", 20, 2, 200,
                      help="최근 흐름을 보는 짧은 평균 기간"),
            ParamSpec("long_window", "장기 이동평균 (일)", 60, 5, 400,
                      help="큰 추세를 보는 긴 평균 기간 (단기보다 길어야 함)"),
        ],
    ),
    "momentum": StrategySpec(
        name="모멘텀",
        func=momentum,
        description="최근 N일 수익률이 플러스면 보유, 마이너스면 현금",
        params=[
            ParamSpec("lookback", "수익률 관찰 기간 N (일)", 120, 5, 500,
                      help="120일 ≈ 6개월, 250일 ≈ 1년"),
        ],
    ),
    "rsi": StrategySpec(
        name="RSI",
        func=rsi_strategy,
        description="RSI가 과매도 기준 아래면 매수, 과매수 기준 위면 매도",
        params=[
            ParamSpec("period", "RSI 계산 기간 (일)", 14, 2, 100),
            ParamSpec("oversold", "과매도 기준 (매수)", 30, 5, 50,
                      help="RSI 가 이 값 아래로 내려가면 매수"),
            ParamSpec("overbought", "과매수 기준 (매도)", 70, 50, 95,
                      help="RSI 가 이 값 위로 올라가면 매도"),
        ],
    ),
}


def run_strategy(key: str, prices, **params):
    """
    전략 이름(key)과 파라미터로 전략을 실행하는 함수
    파라미터를 주지 않은 항목은 기본값을 사용합니다.

    예) run_strategy("momentum", prices, lookback=60)
    """
    if key not in STRATEGIES:
        raise ValueError(f"등록되지 않은 전략입니다: {key} (가능: {', '.join(STRATEGIES)})")
    spec = STRATEGIES[key]
    merged = {**spec.default_params(), **params}   # 기본값 위에 사용자가 준 값을 덮어씀
    return spec.func(prices, **merged)


# 다른 파일에서 "from strategies import *" 할 때 내보낼 이름 목록
__all__ = [
    "STRATEGIES", "StrategySpec", "ParamSpec", "run_strategy",
    "moving_average_cross", "momentum", "rsi_strategy", "calculate_rsi",
]
