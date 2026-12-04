"""
tests/test_app.py : 웹앱을 '자동으로 클릭'해 보는 테스트 (Streamlit 공식 AppTest 사용)
------------------------------------------------------------------------------------
사람이 브라우저에서 하는 일을 코드로 그대로 따라 합니다.
  1. 앱 첫 화면이 오류 없이 뜨는지
  2. 미국 → AAPL → 백테스트 실행 → 지표 카드 · 차트 · 표가 나오는지
  3. 한국 → 삼성전자 검색 → 실행 (거래비용 0.25%, 원화 자동 변경 확인)
  4. 전략을 모멘텀 / RSI 로 바꿔서 실행
  5. 미국 주식을 '원화 기준 환산'으로 실행
  6. 없는 티커 → 앱이 멈추지 않고 친절한 안내가 나오는지
결과는 logs/test_app_result.txt 에 저장됩니다. (실제 인터넷 데이터 사용)
"""

import sys
import traceback
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

LOG_PATH = PROJECT_ROOT / "logs" / "test_app_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines, summary = [], []


def log(text=""):
    """화면에 출력하고 기록 목록에도 추가"""
    print(text)
    lines.append(str(text))


def problems(at) -> list:
    """화면에 생긴 오류(파이썬 예외, 빨간 오류 상자)를 모아서 돌려줌"""
    found = [f"예외: {e.value}" for e in at.exception]
    found += [f"오류 상자: {e.value}" for e in at.error]
    return found


def describe(at):
    """지표 카드, 차트 개수, 경고를 출력"""
    for m in at.metric:
        log(f"    {m.label:8s} {m.value:>12s}   ({m.delta})")
    log(f"    차트 {len(at.get('plotly_chart'))}개, 표 {len(at.dataframe)}개")
    for w in at.warning:
        log(f"    ⚠️ {w.value}")


def run_case(title, func):
    """테스트 하나를 실행하고 예상 못 한 오류가 나도 다음 테스트를 계속 진행"""
    log(f"\n=== {title} ===")
    try:
        ok = func()
        summary.append(("✅" if ok else "❌", title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


at = AppTest.from_file(str(PROJECT_ROOT / "app.py"), default_timeout=180)


def go(sub=None, page="투자 연구"):
    """아래 메뉴로 화면 이동 (투자 연구면 그 안의 백테스트 · 전략 실험실 · 최적화 · 리스크까지)"""
    at.segmented_control(key="nav").set_value(page)
    at.run()
    if sub:
        at.segmented_control(key="research_page").set_value(sub)
        at.run()


def case_first_screen():
    """홈 · 종목 · 투자 연구 화면이 모두 오류 없이 뜨는지"""
    at.run()
    issues = problems(at)
    log(f"  홈 화면 문제: {issues or '없음'}")
    go(page="종목")
    stock_issues = problems(at)
    log(f"  종목 화면 문제: {stock_issues or '없음'}")
    go("백테스트")
    research_issues = problems(at)
    log(f"  투자 연구 화면 문제: {research_issues or '없음'}")
    return not issues and not stock_issues and not research_issues


def set_period(start=date(2020, 1, 1), end=date(2024, 12, 31)):
    """사이드바의 시작일 · 종료일 입력"""
    at.date_input(key="start_date").set_value(start)
    at.date_input(key="end_date").set_value(end)


def run_and_check(expect_cards=4):
    """백테스트 실행 버튼을 누르고 카드 4개 · 차트 3개가 나오는지 확인"""
    at.button(key="run_btn").click()
    at.run()
    issues = problems(at)
    describe(at)
    if issues:
        log(f"  문제: {issues}")
    return not issues and len(at.metric) == expect_cards and len(at.get("plotly_chart")) == 3


def case_aapl():
    """미국 AAPL 로 백테스트"""
    go("백테스트")
    at.radio(key="market").set_value("US")
    at.run()
    at.text_input(key="us_ticker").input("AAPL")
    set_period()
    at.selectbox(key="strategy").set_value("ma_cross")
    ok = run_and_check()
    result = at.session_state["result"]
    log(f"  통화 {result.settings.currency}, 거래비용 {result.settings.cost_rate:.2%}, 벤치마크 {list(result.benchmarks)}")
    return ok


def case_samsung():
    """한국 삼성전자 검색 → 백테스트 (통화 · 거래비용 자동 변경 확인)"""
    go("백테스트")
    at.radio(key="market").set_value("KR")
    at.run()                                   # 시장 변경 → 통화·비용·벤치마크 자동 변경
    at.text_input(key="kr_query").input("삼성전자")
    at.run()
    log(f"  검색 결과 첫 항목: {at.selectbox(key='kr_pick').value}")
    log(f"  자동 변경 → 통화 {at.session_state['currency']}, 거래비용 {at.session_state['cost_pct']:.2f}%, "
        f"벤치마크 {at.session_state['benchmarks']}")
    auto_ok = at.session_state["currency"] == "KRW" and abs(at.session_state["cost_pct"] - 0.25) < 1e-9
    ok = run_and_check()
    result = at.session_state["result"]
    log(f"  티커 {result.settings.ticker}")
    return ok and auto_ok and result.settings.ticker == "005930.KS"


def case_other_strategies():
    """모멘텀 · RSI 전략으로 바꿔서 실행"""
    go("백테스트")
    at.radio(key="market").set_value("US")
    at.run()
    at.text_input(key="us_ticker").input("AAPL")
    ok = True
    for key in ["momentum", "rsi"]:
        at.selectbox(key="strategy").set_value(key)
        at.run()
        log(f"  [{key}]")
        ok &= run_and_check()
    return ok


def case_krw_conversion():
    """미국 주식을 원화 기준으로 환산해 실행"""
    go("백테스트")
    at.selectbox(key="strategy").set_value("ma_cross")
    at.radio(key="currency").set_value("KRW")
    at.run()
    at.checkbox(key="convert_fx").check()
    ok = run_and_check()
    result = at.session_state["result"]
    log(f"  환산 적용: {result.converted}, 주가 차트 통화: {result.price_currency}")
    at.checkbox(key="convert_fx").uncheck()
    at.radio(key="currency").set_value("USD")
    at.run()
    return ok and result.converted and result.price_currency == "KRW"


def case_conservative():
    """보수적 체결(하루 늦게) 옵션 실행"""
    go("백테스트")
    at.radio(key="market").set_value("US")
    at.run()
    at.text_input(key="us_ticker").input("AAPL")
    at.selectbox(key="strategy").set_value("ma_cross")
    at.checkbox(key="conservative").check()
    ok = run_and_check()
    lag = at.session_state["result"].settings.execution_lag
    log(f"  체결 지연 설정값: {lag} (2 = 다음 날 종가 체결)")
    at.checkbox(key="conservative").uncheck()
    at.run()
    return ok and lag == 2


def case_validation_tab():
    """최적화 탭 ① 학습/검증 분리를 전략 3종으로 실행"""
    go("최적화")
    at.radio(key="market").set_value("US")
    at.run()
    at.text_input(key="us_ticker").input("AAPL")
    set_period(date(2015, 1, 1), date(2024, 12, 31))
    ok = True
    for key in ["ma_cross", "momentum", "rsi"]:
        at.selectbox(key="strategy").set_value(key)
        at.button(key="validate_btn").click()
        at.run()
        v = at.session_state["validation"] if "validation" in at.session_state else None
        issues = problems(at)
        if v is None or issues:
            log(f"  [{key}] 실패: {issues}")
            ok = False
            continue
        log(f"  [{key}] 분할일 {v.split_date.date()}, 조합 {v.n_combos}개, 학습 최고 {v.best_params}, 위험 {v.risk_level}, "
            f"차트 {len(at.get('plotly_chart'))}개")
    return ok


def case_walk_forward_and_markets():
    """최적화 탭 ② 워크포워드 · ③ 시장 비교 실행"""
    go("최적화")
    at.selectbox(key="strategy").set_value("ma_cross")
    at.run()
    at.radio(key="opt_mode").set_value("② 워크포워드")
    at.run()
    at.button(key="wf_btn").click()
    at.run()
    issues = problems(at)
    w = at.session_state["wf_result"] if "wf_result" in at.session_state else None
    ok = w is not None and not issues
    if w is not None:
        log(f"  [워크포워드] {len(w.folds)}회차, 효율 {w.efficiency:.0%}, 샤프 " +
            ", ".join(f"{c.split(' (')[0]} {v:.2f}" for c, v in w.metrics.loc['샤프지수'].items()))
    at.radio(key="opt_mode").set_value("③ 시장 비교 (나스닥 vs 코스피)")
    at.run()
    at.button(key="mc_btn").click()
    at.run()
    issues += problems(at)
    m = at.session_state["mc_result"] if "mc_result" in at.session_state else None
    ok &= m is not None and not issues
    if m is not None:
        log(f"  [시장 비교] 최적 파라미터 {m.best[m.markets[0]]} vs {m.best[m.markets[1]]}, 히트맵 유사도 {m.landscape_corr:.2f}")
    if issues:
        log(f"  문제: {issues}")
    at.radio(key="opt_mode").set_value("① 학습/검증 분리")
    at.run()
    return ok


def case_risk_tab():
    """리스크 탭: 위험 지표 · 몬테카를로 · 변동성 타겟팅 · 상관관계 실행"""
    go("리스크")
    at.radio(key="market").set_value("US")
    at.run()
    at.text_input(key="us_ticker").input("AAPL")
    at.selectbox(key="strategy").set_value("ma_cross")
    at.checkbox(key="vt_on").check()
    at.run()
    at.button(key="risk_btn").click()
    at.run()
    issues = problems(at)
    r = at.session_state["risk_result"] if "risk_result" in at.session_state else None
    ok = r is not None and not issues
    if r is not None:
        log("  [위험 지표] VaR: " + ", ".join(f"{n.split(' (')[0]} {r.table.loc['VaR 95% (하루)', n]:.2%}" for n in r.table.columns))
        sc = r.mc["scenarios"]
        log(f"  [몬테카를로] 최악 {sc['최악 (하위 5%)']:+.1%} / 중간 {sc['중간 (50%)']:+.1%} / 최선 {sc['최선 (상위 5%)']:+.1%}")
    at.checkbox(key="vt_on").uncheck()
    at.radio(key="risk_mode").set_value("② 한·미 포트폴리오 상관관계")
    at.run()
    at.button(key="corr_btn").click()
    at.run()
    issues += problems(at)
    c = at.session_state["corr_result"] if "corr_result" in at.session_state else None
    ok &= c is not None and not problems(at)
    if c is not None:
        log(f"  [상관관계] 종목 {list(c.corr.columns)}, 미국-한국 평균 상관(원화) {c.stats['미국-한국 평균 상관 (원화 기준)']:.2f}")
    if issues:
        log(f"  문제: {issues}")
    at.radio(key="risk_mode").set_value("① 위험 지표 · 몬테카를로")
    at.run()
    return ok


def case_lab_tab():
    """전략 실험실: 카드 고르기 · 숫자 조절 · 실행 → 직접 만들기로 옮겨 조건 추가 → 여러 종목 실행"""
    go("전략 실험실")
    at.radio(key="market").set_value("US")
    at.run()
    at.text_input(key="us_ticker").input("AAPL")
    at.run()
    ok = True
    # 1) 쉽게 고르기: 기본 카드(눌림목 매수)로 기존 전략과 비교
    at.button(key="lab_run").click()
    at.run()
    out = at.session_state["lab_result"] if "lab_result" in at.session_state else None
    issues = problems(at)
    ok &= out is not None and not issues
    if out is not None:
        log(f"  [비교] {list(out.metrics.columns)}")
        log("  [비교] 샤프: " + ", ".join(f"{c.split(' (')[0]} {v:.2f}" for c, v in out.metrics.loc['샤프지수'].items()))
    # 2) 다른 카드 + 슬라이더 → 직접 만들기로 옮겨 조건 추가
    at.radio(key="lab_tpl").set_value("golden")
    at.run()
    at.slider(key="lab_p_golden_short").set_value(10)
    at.run()
    at.button(key="lab_to_custom").click()
    at.run()
    ver = at.session_state["lab"]["ver"]
    rules = at.session_state["lab"]["rules"]
    ok &= rules["buy"]["conditions"][0]["left"]["period"] == 10
    at.button(key=f"lab{ver}_buy_add").click()
    at.run()
    n_buy = len(at.session_state["lab"]["rules"]["buy"]["conditions"])
    log(f"  골든크로스 10일 → 직접 만들기로 옮겨 조건 추가 → 매수 조건 {n_buy}개")
    ok &= n_buy == 2 and not problems(at)
    # 3) 여러 종목
    at.segmented_control(key="lab_mode").set_value("여러 종목에 한 번에")
    at.run()
    at.button(key="lab_multi_run").click()
    at.run()
    multi = at.session_state["lab_multi_result"] if "lab_multi_result" in at.session_state else None
    issues += problems(at)
    ok &= multi is not None and not problems(at)
    if multi is not None:
        log(f"  [여러 종목] {list(multi.table['종목'])}, 건너뜀 {len(multi.warnings)}개")
    if issues:
        log(f"  문제: {issues}")
    at.segmented_control(key="lab_mode").set_value("한 종목으로 비교")
    at.segmented_control(key="lab_how").set_value("쉽게 고르기")
    at.run()
    return ok


def case_portfolio():
    """포트폴리오: 예시 구성으로 위험 분석 실행 → VaR · ES 가 나오는지"""
    go(page="포트폴리오")
    at.button(key="pf_run").click()
    at.run()
    out = at.session_state["pf_result"][0] if "pf_result" in at.session_state else None
    issues = problems(at)
    if out is not None:
        log(f"  VaR95 {out.summary['VaR95']:.2%} · ES95 {out.summary['ES95']:.2%} · 종목 {list(out.assets.index)}")
    log(f"  문제: {issues or '없음'}")
    return out is not None and not issues and out.summary["ES95"] >= out.summary["VaR95"]


def case_portfolio_views():
    """포트폴리오 고급 분석 4가지 화면 + '최소 분산 적용' 버튼"""
    ok = True
    for view in ("최적 비중", "스트레스 테스트", "VaR 검증", "1년 시뮬레이션", "대시보드"):
        at.session_state["pf_view"] = view
        at.run()
        issues = problems(at)
        log(f"  {view}: 차트 {len(at.get('plotly_chart'))}개 · 문제 {issues or '없음'}")
        ok &= not issues
    at.session_state["pf_view"] = "최적 비중"
    at.run()
    before = at.session_state["pf_result"][0].assets["비중"].round(3).to_dict()
    at.button(key="pf_apply_최소 분산").click()
    at.run()
    after = at.session_state["pf_result"][0].assets["비중"].round(3).to_dict()
    log(f"  적용 전 {before}\n  적용 후 {after}")
    ok &= before != after and not problems(at) and at.session_state["pf_view"] == "대시보드"
    return ok


def case_bad_ticker():
    """없는 티커를 넣어도 앱이 멈추지 않고 안내 문구가 나오는지"""
    go("백테스트")
    at.text_input(key="us_ticker").input("ZZZZZ123")
    at.button(key="run_btn").click()
    at.run()
    errors = [e.value for e in at.error]
    log(f"  안내 메시지: {errors}")
    log(f"  파이썬 예외: {[e.value for e in at.exception] or '없음'}")
    return not at.exception and any("ZZZZZ123" in e for e in errors)


run_case("1. 첫 화면", case_first_screen)
run_case("2. 미국 AAPL · 이동평균 교차 (2020~2024)", case_aapl)
run_case("3. 한국 삼성전자 · 이동평균 교차 (2020~2024)", case_samsung)
run_case("4. 모멘텀 · RSI 전략", case_other_strategies)
run_case("5. 원화 기준 환산", case_krw_conversion)
run_case("6. 보수적 체결 옵션", case_conservative)
run_case("7. 최적화 탭: 학습/검증 분리 (전략 3종, 2015~2024)", case_validation_tab)
run_case("8. 최적화 탭: 워크포워드 · 시장 비교", case_walk_forward_and_markets)
run_case("9. 리스크 탭: VaR · 몬테카를로 · 변동성 타겟팅 · 상관관계", case_risk_tab)
run_case("10-1. 포트폴리오 위험 분석", case_portfolio)
run_case("10-2. 포트폴리오 고급 분석", case_portfolio_views)
run_case("10. 전략 실험실: 규칙 실행 · 예시 · 조건 추가 · 여러 종목", case_lab_tab)
run_case("11. 없는 티커 → 친절한 안내", case_bad_ticker)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")
LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
