"""
tests/test_data.py : data/loader.py 가 제대로 동작하는지 실제 데이터로 확인하는 테스트
------------------------------------------------------------------------------------
테스트하기.bat 을 더블클릭하면 실행됩니다.
결과는 화면에 출력되고, logs/test_data_result.txt 파일에도 저장됩니다.
(Claude 가 이 파일을 읽어서 문제를 찾고 고칩니다)
"""

import sys
import time
import traceback
import importlib.metadata
from pathlib import Path

# 이 파일은 tests 폴더 안에 있으므로, 한 단계 위(프로젝트 폴더)를 파이썬이 찾을 수 있게 등록
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from data import loader  # noqa: E402  (위에서 경로를 등록한 뒤에 불러와야 해서 순서가 이렇습니다)

LOG_PATH = PROJECT_ROOT / "logs" / "test_data_result.txt"
LOG_PATH.parent.mkdir(exist_ok=True)
lines = []        # 기록할 줄들
summary = []      # 테스트별 성공/실패 요약


def log(text=""):
    """화면에 출력하고 기록 목록에도 추가"""
    print(text)
    lines.append(str(text))


def run_test(title, func):
    """테스트 하나를 실행하고, 예상 못 한 오류가 나도 다음 테스트를 계속 진행"""
    log(f"\n=== {title} ===")
    try:
        passed = func()
        summary.append(("✅" if passed else "❌", title))
    except Exception:
        log("예상하지 못한 오류:\n" + traceback.format_exc())
        summary.append(("❌", title))


def describe_price(result):
    """가격 결과를 사람이 보기 좋게 출력"""
    if not result.ok:
        log(f"실패: {result.error}")
        return False
    s = result.data
    log(f"출처: {result.source} | 행 수: {len(s)}")
    log(f"기간: {s.index[0].date()} ~ {s.index[-1].date()}")
    log(f"첫 가격: {s.iloc[0]:,.2f} | 마지막 가격: {s.iloc[-1]:,.2f}")
    log(f"기간 수익률: {(s.iloc[-1] / s.iloc[0] - 1) * 100:+.2f}%")
    return len(s) > 100


START, END = "2024-01-01", "2024-12-31"

# ---------------------------------------------------------------------------
log("데이터 모듈 테스트 시작")
log(f"파이썬 {sys.version.split()[0]}")
for pkg in ["streamlit", "pandas", "numpy", "yfinance", "finance-datareader", "pykrx"]:
    try:
        log(f"  {pkg}: {importlib.metadata.version(pkg)}")
    except Exception:
        log(f"  {pkg}: 설치 안 됨")


# 1) 미국 주식
def test_aapl():
    return describe_price(loader.get_price("AAPL", START, END))


# 2-0) 한국 전 종목 목록
def test_listing():
    r = loader.get_korea_listing()
    if not r.ok:
        log(f"실패: {r.error}")
        return False
    counts = r.data["Market"].value_counts().to_dict()
    log(f"출처: {r.source} | 종목 수: {counts}")
    return True


# 2) 한국 종목 검색 + 주가
def test_samsung():
    found = loader.search_korea_stock("삼성전자")
    if not found.ok:
        log(f"검색 실패: {found.error}")
        return False
    log("검색 결과 상위 3개: " + ", ".join(f"{r['name']}({r['ticker']})" for r in found.data[:3]))
    best = found.data[0]
    if best["ticker"] != "005930.KS":
        log(f"예상과 다름: {best}")
        return False
    return describe_price(loader.get_price(best["ticker"], START, END))


# 3) 코스닥 자동 판별
def test_kosdaq():
    found = loader.resolve_ticker("KR", "펄어비스")
    log(f"결과: {found.data if found.ok else found.error}")
    return found.ok and found.data["ticker"].endswith(".KQ")


# 3-1) 자주 쓰는 줄임말 (현대차 → 현대자동차, 네이버 → NAVER)
def test_aliases():
    ok = True
    for query, expected in [("현대차", "005380.KS"), ("네이버", "035420.KS"), ("하이닉스", "000660.KS")]:
        found = loader.resolve_ticker("KR", query)
        got = found.data["ticker"] if found.ok else found.error
        log(f"{query} → {found.data['name'] + ' ' + got if found.ok else got} {'✅' if got == expected else '❌ (예상 ' + expected + ')'}")
        ok &= got == expected
    return ok


# 4) 벤치마크 5개
def test_benchmarks():
    all_ok = True
    for name in ["나스닥 종합", "나스닥100", "S&P500", "코스피", "코스닥"]:
        r = loader.get_benchmark(name, START, END)
        if r.ok:
            log(f"{name}: {r.source}, {len(r.data)}행, 마지막 {r.data.iloc[-1]:,.2f}")
        else:
            log(f"{name}: 실패 - {r.error}")
            all_ok = False
    return all_ok


# 5) 환율
def test_fx():
    return describe_price(loader.get_usdkrw(START, END))


# 6) 오류 처리
def test_errors():
    bad = loader.get_price("ZZZZZ123", START, END)
    log(f"잘못된 코드 → {bad.error}")
    wrong_date = loader.get_price("AAPL", END, START)
    log(f"날짜 거꾸로 → {wrong_date.error}")
    no_stock = loader.search_korea_stock("없는회사이름입니다")
    log(f"없는 종목명 → {no_stock.error}")
    return (not bad.ok) and (not wrong_date.ok) and (not no_stock.ok)


# 7) 백업(FinanceDataReader) 단독 동작
def test_fdr_backup():
    ok = True
    for t in ["AAPL", "005930.KS"]:
        try:
            s = loader._download_fdr(t, loader._to_date(START), loader._to_date(END))
            log(f"FDR {t}: {len(s)}행, 마지막 {s.iloc[-1]:,.2f}")
        except Exception as e:
            log(f"FDR {t}: 실패 - {type(e).__name__}: {e}")
            ok = False
    return ok


# 8) 캐싱 (두 번째 호출은 거의 즉시 끝나야 함)
def test_cache():
    t0 = time.time()
    loader.get_price("AAPL", START, END)
    elapsed = time.time() - t0
    log(f"같은 요청 다시 호출: {elapsed:.3f}초")
    return elapsed < 0.5


run_test("1. AAPL 주가 (yfinance)", test_aapl)
run_test("2-0. 한국 전 종목 목록", test_listing)
run_test("2. 삼성전자 검색 → 005930.KS 주가", test_samsung)
run_test("3. 코스닥 자동 판별 (펄어비스 → .KQ)", test_kosdaq)
run_test("3-1. 줄임말 검색 (현대차 · 네이버 · 하이닉스)", test_aliases)
run_test("4. 벤치마크 5개", test_benchmarks)
run_test("5. 원/달러 환율", test_fx)
run_test("6. 오류 메시지", test_errors)
run_test("7. 백업(FinanceDataReader)", test_fdr_backup)
run_test("8. 캐싱", test_cache)

log("\n================ 요약 ================")
for mark, title in summary:
    log(f"{mark} {title}")

LOG_PATH.write_text("\n".join(lines), encoding="utf-8")
print(f"\n결과가 {LOG_PATH} 에 저장되었습니다.")
