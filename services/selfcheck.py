"""
services/selfcheck.py : 앱 자가 진단 (실제 인터넷 데이터로 전체 점검)
==========================================================================
'🩺 자가 진단' 탭의 버튼을 누르면 실행됩니다. 결과는 logs/selfcheck_result.txt 에도 저장됩니다.

점검 분류
  0. 환경     : 필요한 라이브러리가 모두 설치됐는지 → "환경 준비 완료"
  1. 데이터   : 앱이 받은 주가 = yfinance 에서 직접 받은 주가, 종목 코드 규칙, 한국 종목 검색, 벤치마크, 환율, 캐싱
  2. 계산     : 앱의 수익률 · CAGR · MDD · 샤프 · 승률 · 거래 횟수 = 독립 계산기(verification/independent.py) 결과
                (AAPL · 삼성전자 × 전략 3종 + Buy & Hold, 그리고 '매일 1% 상승' 정답 비교)
  3. 퀀트     : 미래 엿보기 없음, 거래비용 반영, 한국·미국 휴장일 정렬, 원화 환산
  4. 예외     : 잘못된 종목, 너무 짧은 기간, 데이터가 없는 날짜, 시작일 ≥ 종료일 → 앱이 멈추지 않고 안내
"""

import importlib
import importlib.metadata
import math
import time
import traceback
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

import config
from backtest import align_prices, compute_metrics, get_cost_rate, run_backtest, run_buy_and_hold
from data import loader
from services.runner import BacktestSettings, RunnerError, run_pipeline
from strategies import STRATEGIES, run_strategy
from verification import independent as ind

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "selfcheck_result.txt"
START = date(2020, 1, 1)
TARGETS = [("US", "AAPL", "AAPL"), ("KR", "005930.KS", "삼성전자")]
METRIC_KEYS = ["누적수익률", "CAGR", "MDD", "샤프지수", "승률", "총 거래 횟수"]


# ---------------------------------------------------------------------------
# 결과 기록 도우미
# ---------------------------------------------------------------------------
class Checker:
    """점검 결과를 한 줄씩 모으는 상자"""

    def __init__(self):
        self.rows = []

    def add(self, category, item, ok, detail=""):
        self.rows.append({"분류": category, "항목": item, "결과": "✅ 통과" if ok else "❌ 실패", "내용": detail})

    def run(self, category, item, func):
        """func() → (통과 여부, 설명). 예상 못 한 오류가 나도 멈추지 않고 '실패'로 기록"""
        try:
            ok, detail = func()
        except Exception as error:
            ok, detail = False, f"예상하지 못한 오류: {type(error).__name__}: {error}"
            traceback.print_exc()
        self.add(category, item, ok, detail)


def _same(a, b, tol=1e-9) -> bool:
    """두 숫자가 같은지 (둘 다 계산 불가 NaN 이어도 같다고 봄)"""
    if (a is None or (isinstance(a, float) and math.isnan(a))) and (b is None or (isinstance(b, float) and math.isnan(b))):
        return True
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


def _settings(market, ticker, name, strategy="ma_cross", params=None, cost=None, currency=None,
              convert=False, start=START, end=None, benchmarks=(), lag=1) -> BacktestSettings:
    params = params if params is not None else STRATEGIES[strategy].default_params()
    return BacktestSettings(
        market=market, ticker=ticker, name=name, start=start, end=end or date.today(),
        benchmarks=tuple(benchmarks), strategy=strategy, params=tuple(params.items()),
        cost_rate=get_cost_rate(market) if cost is None else cost,
        currency=currency or config.MARKET_CURRENCY[market], convert_fx=convert, execution_lag=lag,
    )


# ---------------------------------------------------------------------------
# 0) 환경
# ---------------------------------------------------------------------------
def check_environment() -> pd.DataFrame:
    """필요한 라이브러리를 불러와 보고 버전을 표로 돌려줌 (1단계의 '환경 준비 완료' 화면)"""
    rows = []
    for import_name, package_name in config.REQUIRED_LIBRARIES.items():
        try:
            importlib.import_module(import_name)
            rows.append({"라이브러리": import_name, "버전": importlib.metadata.version(package_name), "상태": "✅ 정상"})
        except Exception as error:
            if import_name in config.OPTIONAL_LIBRARIES:
                # 예비용 라이브러리라 없어도 앱은 정상 동작 → 실패로 치지 않음
                rows.append({"라이브러리": import_name, "버전": "-", "상태": "⚪ 선택 항목 (없어도 정상 동작)"})
            else:
                rows.append({"라이브러리": import_name, "버전": "-", "상태": f"❌ {error}"})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 1) 데이터
# ---------------------------------------------------------------------------
def _independent_download(ticker, start, end) -> pd.Series:
    """앱의 data/loader.py 를 거치지 않고 yfinance 에서 직접 수정종가를 받음"""
    import yfinance as yf
    df = yf.Ticker(ticker).history(start=start, end=end + timedelta(days=1), auto_adjust=True)
    s = df["Close"].copy()
    s.index = pd.to_datetime(s.index)
    if s.index.tz is not None:
        s.index = s.index.tz_localize(None)
    s.index = s.index.normalize()
    return s[~s.index.duplicated(keep="last")].dropna()


def check_data(c: Checker):
    cat = "1. 데이터"
    for market, ticker, name in TARGETS:
        def same_prices(ticker=ticker, name=name):
            start, end = date(2023, 1, 1), date(2023, 12, 31)
            app = loader.get_price(ticker, start, end)
            if not app.ok:
                return False, app.error
            direct = _independent_download(ticker, start, end)
            common = app.data.index.intersection(direct.index)
            diff = float((app.data.loc[common] / direct.loc[common] - 1).abs().max())
            # yfinance 로 받았으면 완전히 같아야 하고(1e-9), yfinance 가 잠깐 응답하지 않아 백업(FinanceDataReader)으로
            # 받았다면 출처가 달라 소수점 끝자리가 조금 다를 수 있으므로 0.01% 이내면 정상으로 봄
            limit = 1e-9 if app.source == "yfinance" else 1e-4
            ok = len(common) >= 0.98 * len(direct) and diff < limit
            note = "" if app.source == "yfinance" else " → yfinance 가 잠깐 응답하지 않아 백업으로 자동 전환했고, 값은 0.01% 이내로 같음"
            return ok, (f"{name} 2023년: 앱 {len(app.data)}일 / 직접 받은 데이터 {len(direct)}일, 겹치는 {len(common)}일의 "
                        f"최대 차이 {diff:.1e} (출처 {app.source}){note}")
        c.run(cat, f"앱이 받은 주가 = yfinance 직접 다운로드 ({name})", same_prices)

    def code_rules():
        cases = [(("aapl", "US"), "AAPL"), (("005930", "KOSPI"), "005930.KS"),
                 (("263750", "KOSDAQ"), "263750.KQ"), (("5930", "KOSPI"), "005930.KS")]
        got = [(args, loader.build_ticker(*args), exp) for args, exp in cases]
        ok = all(g == e for _, g, e in got)
        return ok, ", ".join(f"{a[0]}({a[1]})→{g}" for a, g, _ in got)
    c.run(cat, "종목 코드 규칙 (미국 그대로 · 코스피 .KS · 코스닥 .KQ)", code_rules)

    def search():
        cases = [("삼성전자", "005930.KS", "KOSPI"), ("펄어비스", "263750.KQ", "KOSDAQ"), ("현대차", "005380.KS", "KOSPI")]
        out, ok = [], True
        for q, exp_t, exp_m in cases:
            r = loader.resolve_ticker("KR", q)
            good = r.ok and r.data["ticker"] == exp_t and r.data["market"] == exp_m
            ok &= good
            out.append(f"{q}→{r.data['ticker'] + '(' + r.data['market'] + ')' if r.ok else r.error}")
        listing = loader.get_korea_listing()
        out.append(f"목록 출처: {listing.source}")
        return ok, ", ".join(out)
    c.run(cat, "한국 종목명 검색 · 코스피/코스닥 자동 판별", search)

    def benchmarks():
        results = {n: loader.get_benchmark(n, date(2024, 1, 1), date(2024, 12, 31)) for n in config.BENCHMARKS}
        ok = all(r.ok and len(r.data) > 200 for r in results.values())
        return ok, ", ".join(f"{n} {len(r.data) if r.ok else '실패'}일" for n, r in results.items())
    c.run(cat, "벤치마크 5개 (나스닥 · 나스닥100 · S&P500 · 코스피 · 코스닥)", benchmarks)

    def fx():
        r = loader.get_usdkrw(date(2024, 1, 1), date(2024, 12, 31))
        ok = r.ok and 900 < r.data.min() and r.data.max() < 2000
        return ok, f"원/달러 {r.data.min():,.0f} ~ {r.data.max():,.0f}원, {len(r.data)}일" if r.ok else r.error
    c.run(cat, "원/달러 환율 (USDKRW=X)", fx)

    def cache():
        loader.get_price("AAPL", date(2022, 1, 1), date(2022, 12, 31))
        t0 = time.time()
        loader.get_price("AAPL", date(2022, 1, 1), date(2022, 12, 31))
        elapsed = time.time() - t0
        return elapsed < 0.3, f"같은 요청 두 번째 호출 {elapsed:.3f}초 (다시 다운로드하지 않음)"
    c.run(cat, "캐싱 (st.cache_data)", cache)


# ---------------------------------------------------------------------------
# 2) 계산 — 앱 vs 독립 계산기
# ---------------------------------------------------------------------------
def check_calculations(c: Checker):
    cat = "2. 계산 (독립 검증)"

    def one_percent():
        idx = pd.bdate_range("2024-01-02", periods=253)
        prices = pd.Series(100 * 1.01 ** np.arange(253), index=idx)
        app = compute_metrics(run_buy_and_hold(prices, cost_rate=0))
        mine = ind.backtest(list(prices.values), [1] * 253, list(idx), 0.0)
        exact = 1.01 ** 252 - 1
        ok = _same(app["누적수익률"], exact) and _same(mine["누적수익률"], exact) and _same(app["CAGR"], mine["CAGR"])
        return ok, f"매일 +1% × 252일: 앱 {app['누적수익률']:.6%} / 독립 {mine['누적수익률']:.6%} / 정답 {exact:.6%}"
    c.run(cat, "매일 1% 상승 Buy & Hold = 정답 (1.01^252 − 1)", one_percent)

    for market, ticker, name in TARGETS:
        for key, spec in STRATEGIES.items():
            def compare(market=market, ticker=ticker, name=name, key=key, spec=spec):
                s = _settings(market, ticker, name, strategy=key)
                out = run_pipeline(s)
                app_m = out.metrics[out.strategy.name]
                full = out.full_prices
                params = spec.default_params()
                pos_full = ind.POSITION_FUNCS[key](list(full.values), **params)
                pos_map = dict(zip(full.index, pos_full))
                dates = list(out.prices.index)
                pos = [pos_map[d] for d in dates]
                same_pos = pos == [int(p) for p in out.strategy.position.values]
                mine = ind.backtest(list(out.prices.values), pos, dates, s.cost_rate)
                diffs = {k: abs(float(app_m[k]) - float(mine[k])) if not (math.isnan(float(app_m[k])) and math.isnan(float(mine[k]))) else 0.0
                         for k in METRIC_KEYS}
                ok = same_pos and all(_same(app_m[k], mine[k]) for k in METRIC_KEYS)
                return ok, (f"포지션 {'일치' if same_pos else '불일치'} | 앱 누적 {app_m['누적수익률']:+.4%} · CAGR {app_m['CAGR']:+.4%} · "
                            f"MDD {app_m['MDD']:+.4%} · 샤프 {app_m['샤프지수']:.4f} · 승률 {app_m['승률']:.2%} · 거래 {int(app_m['총 거래 횟수'])}회 "
                            f"| 독립 누적 {mine['누적수익률']:+.4%} · CAGR {mine['CAGR']:+.4%} · MDD {mine['MDD']:+.4%} · 샤프 {mine['샤프지수']:.4f} "
                            f"| 최대 차이 {max(diffs.values()):.1e}")
            c.run(cat, f"{name} · {spec.name} (기본값, {START}~오늘)", compare)

        def bh(market=market, ticker=ticker, name=name):
            s = _settings(market, ticker, name)
            out = run_pipeline(s)
            app_m = out.metrics[out.buy_hold.name]
            mine = ind.backtest(list(out.prices.values), [1] * len(out.prices), list(out.prices.index), s.cost_rate)
            ok = all(_same(app_m[k], mine[k]) for k in ["누적수익률", "CAGR", "MDD", "샤프지수"])
            return ok, (f"앱 누적 {app_m['누적수익률']:+.4%} · CAGR {app_m['CAGR']:+.4%} · MDD {app_m['MDD']:+.4%} · 샤프 {app_m['샤프지수']:.4f} "
                        f"| 독립 누적 {mine['누적수익률']:+.4%} · CAGR {mine['CAGR']:+.4%} · MDD {mine['MDD']:+.4%} · 샤프 {mine['샤프지수']:.4f}")
        c.run(cat, f"{name} · Buy & Hold", bh)


# ---------------------------------------------------------------------------
# 3) 퀀트
# ---------------------------------------------------------------------------
def check_quant(c: Checker):
    cat = "3. 퀀트"
    out = run_pipeline(_settings("US", "AAPL", "AAPL"))
    full = out.full_prices

    def lookahead():
        rng = np.random.default_rng(0)
        results = []
        for key in STRATEGIES:
            base = run_strategy(key, full)
            ok = True
            for k in rng.integers(400, len(full) - 1, 8):
                cut = run_strategy(key, full.iloc[:k + 1])                 # k 일까지만 있는 데이터
                bumped = full.copy()
                bumped.iloc[k] *= 1.5                                       # k 일 가격만 50% 조작
                same_cut = base.iloc[:k + 1].equals(cut)
                same_bump = base.iloc[:k + 1].equals(run_strategy(key, bumped).iloc[:k + 1])
                ok &= same_cut and same_bump
            results.append((STRATEGIES[key].name, ok))
        return all(ok for _, ok in results), ("AAPL 실데이터, 전략별 무작위 날짜 8개: 그날 이후 데이터를 잘라내거나 그날 가격을 바꿔도 "
                                              "그날까지 포지션 불변 → " + ", ".join(f"{n} {'✅' if ok else '❌'}" for n, ok in results))
    c.run(cat, "미래 엿보기 없음 (look-ahead bias)", lookahead)

    def costs():
        c1 = 0.001
        free = run_pipeline(_settings("US", "AAPL", "AAPL", cost=0.0))
        paid = run_pipeline(_settings("US", "AAPL", "AAPL", cost=c1))
        pos = list(free.strategy.position.values)
        factor, prev = 1.0, 0
        for p in pos:                                                       # 포지션이 바뀔 때마다 (1 − 비용)
            factor *= 1 - c1 * abs(p - prev)
            prev = p
        expected = (1 + free.metrics.iloc[:, 0]["누적수익률"]) * factor - 1
        got = paid.metrics.iloc[:, 0]["누적수익률"]
        kr = run_pipeline(_settings("KR", "005930.KS", "삼성전자"))
        ok = _same(got, expected) and kr.strategy.cost_rate == 0.0025 and paid.strategy.cost_rate == c1
        trades = int(paid.metrics.iloc[:, 0]["총 거래 횟수"])
        return ok, (f"AAPL 비용 0% → 0.1%: 거래 {trades}회 × 0.1% 반영 예상 {expected:+.4%} = 앱 {got:+.4%} | "
                    f"한국 기본 거래비용 {kr.strategy.cost_rate:.2%}, 미국 {get_cost_rate('US'):.2%}")
    c.run(cat, "거래비용 반영 (포지션이 바뀔 때마다 차감, 한국 0.25% · 미국 0.1%)", costs)

    def holidays():
        a = loader.get_price("AAPL", date(2023, 1, 1), date(2024, 12, 31)).data
        k = loader.get_price("005930.KS", date(2023, 1, 1), date(2024, 12, 31)).data
        us_only = a.index.difference(k.index)
        kr_only = k.index.difference(a.index)
        table = align_prices({"AAPL": a, "삼성전자": k})
        no_nan = int(table.isna().sum().sum()) == 0
        d = us_only[us_only > k.index[0]][0]                               # 한국만 쉰 날 하나
        prev_kr = k[k.index < d].iloc[-1]
        filled_ok = table.loc[d, "삼성전자"] == prev_kr
        out_kr = run_pipeline(_settings("KR", "005930.KS", "삼성전자", benchmarks=("나스닥 종합", "S&P500", "코스피")))
        curves_ok = int(out_kr.curves.isna().sum().sum()) == 0
        own_calendar = out_kr.strategy.returns.index.equals(out_kr.prices.index)
        ok = no_nan and filled_ok and curves_ok and own_calendar and len(us_only) > 0 and len(kr_only) > 0
        return ok, (f"2023~2024: 미국만 연 날 {len(us_only)}일, 한국만 연 날 {len(kr_only)}일 → 정렬 후 빈칸 {int(table.isna().sum().sum())}개, "
                    f"한국 휴장일({d.date()}) 값 = 직전 종가 {prev_kr:,.0f} {'✅' if filled_ok else '❌'}, "
                    f"삼성전자+나스닥·S&P500·코스피 비교 곡선 빈칸 {int(out_kr.curves.isna().sum().sum())}개, "
                    f"지표는 종목 자체 거래일 기준 {'✅' if own_calendar else '❌'}")
    c.run(cat, "한국 · 미국 휴장일 정렬", holidays)

    def fx_conversion():
        conv = run_pipeline(_settings("US", "AAPL", "AAPL", currency="KRW", convert=True))
        # 환산 '계산'만 정확히 보려고, 앱이 같은 설정에서 실제로 쓴 달러 가격을 그대로 사용
        # (야후는 받는 기간에 따라 수정주가를 1e-7 수준으로 다르게 반올림해 보내므로, 따로 받은 데이터와 비교하면 그 차이가 섞임)
        usd = run_pipeline(_settings("US", "AAPL", "AAPL", currency="USD", convert=False)).prices
        fx = loader.get_usdkrw(START - timedelta(days=30), date.today()).data
        checks, notes = [], []
        for d in conv.prices.index[[0, 100, 500, 1000, -1]]:
            fx_day = fx[fx.index <= d]
            rate = fx_day.iloc[-1]                                          # 그날(또는 직전) 환율
            expected = usd.loc[d] * rate
            good = _same(conv.prices.loc[d], expected, 1e-9)
            checks.append(good)
            if not good:
                notes.append(f"{d.date()}: 앱 {conv.prices.loc[d]:,.4f} vs 기대 {expected:,.4f} "
                             f"(주가 {usd.loc[d]:.4f}, 환율 {rate:,.4f} @ {fx_day.index[-1].date()}, "
                             f"차이 {conv.prices.loc[d] / expected - 1:+.2e})")
        p0, p1 = conv.prices.index[0], conv.prices.index[-1]
        f0, f1 = fx[fx.index <= p0].iloc[-1], fx[fx.index <= p1].iloc[-1]
        expected_growth = (usd.loc[p1] / usd.loc[p0]) * (f1 / f0)
        got_growth = conv.prices.loc[p1] / conv.prices.loc[p0]
        ok = all(checks) and conv.converted and conv.price_currency == "KRW" and _same(got_growth, expected_growth)
        return ok, (f"AAPL 원화 가격 = 달러 가격 × 그날 환율 (날짜 5개) {'✅' if all(checks) else '❌'} | "
                    f"기간 상승 배수 {got_growth:.6f} vs 주가 {usd.loc[p1] / usd.loc[p0]:.6f} × 환율 {f1 / f0:.6f} = {expected_growth:.6f}"
                    + (" | 불일치: " + " / ".join(notes) if notes else ""))
    c.run(cat, "원화 환산 (미국 주식 × 원/달러 환율)", fx_conversion)


# ---------------------------------------------------------------------------
# 4) 예외 상황
# ---------------------------------------------------------------------------
def check_errors(c: Checker):
    cat = "4. 예외"
    from services.lab import DEFAULT_RULES, run_lab_compare, run_lab_multi
    from services.optimization import run_market_compare, run_walk_forward
    from services.risk import VolTargetConfig, run_portfolio_correlation, run_risk
    from services.validation import run_validation

    today = date.today()
    cases = [
        ("잘못된 종목 코드 (백테스트)", lambda: run_pipeline(_settings("US", "ZZZZZ123", "ZZZZZ123"))),
        ("너무 짧은 기간 (7일)", lambda: run_pipeline(_settings("US", "AAPL", "AAPL", start=today - timedelta(days=7)))),
        ("데이터가 없는 날짜 (삼성전자 1995년)", lambda: run_pipeline(_settings("KR", "005930.KS", "삼성전자",
                                                                    start=date(1995, 1, 1), end=date(1995, 12, 31)))),
        ("주말 · 공휴일만 있는 기간 (2024-12-28~29)", lambda: run_pipeline(_settings("US", "AAPL", "AAPL",
                                                                        start=date(2024, 12, 28), end=date(2024, 12, 29)))),
        ("시작일 ≥ 종료일", lambda: run_pipeline(_settings("US", "AAPL", "AAPL", start=date(2024, 6, 1), end=date(2024, 1, 1)))),
        ("잘못된 종목 (전략 실험실)", lambda: run_lab_compare(DEFAULT_RULES, _settings("US", "ZZZZZ123", "ZZZZZ123"))),
        ("모든 종목이 잘못됨 (실험실 여러 종목)", lambda: run_lab_multi(DEFAULT_RULES, ["ZZZZZ123"], ["없는회사이름"], START, today)),
        ("잘못된 종목 (리스크)", lambda: run_risk(_settings("US", "ZZZZZ123", "ZZZZZ123"), VolTargetConfig())),
        ("종목 1개뿐 (상관관계)", lambda: run_portfolio_correlation(["AAPL"], ["없는회사이름"], START, today)),
        ("너무 짧은 기간 (학습/검증)", lambda: run_validation(_settings("US", "AAPL", "AAPL", start=today - timedelta(days=200)))),
        ("너무 짧은 기간 (워크포워드)", lambda: run_walk_forward(_settings("US", "AAPL", "AAPL", start=today - timedelta(days=700)))),
        ("같은 시장 선택 (시장 비교)", lambda: run_market_compare(_settings("US", "AAPL", "AAPL"), "코스피", "코스피")),
    ]
    for title, call in cases:
        def expect_friendly(call=call):
            try:
                call()
                return False, "오류 안내 없이 그냥 실행됨"
            except RunnerError as error:            # 우리가 만든 '친절한 오류' → 화면에 안내 문구로 표시됨
                return True, f"안내: {error}"
        c.run(cat, title, expect_friendly)

    def unknown_name():
        r = loader.search_korea_stock("없는회사이름")
        return (not r.ok and "찾지 못했" in r.error), f"안내: {r.error}"
    c.run(cat, "없는 한국 종목명 검색", unknown_name)


# ---------------------------------------------------------------------------
# 전체 실행
# ---------------------------------------------------------------------------
def run_selfcheck() -> pd.DataFrame:
    c = Checker()
    env = check_environment()
    c.add("0. 환경", "필요한 라이브러리 설치", (~env["상태"].str.startswith("❌")).all(),
          ", ".join(f"{r.라이브러리} {r.버전}" for r in env.itertuples()))
    for step in (check_data, check_calculations, check_quant, check_errors):
        try:
            step(c)
        except Exception as error:
            c.add(step.__name__, "단계 전체", False, f"예상하지 못한 오류: {type(error).__name__}: {error}")
    table = pd.DataFrame(c.rows)
    LOG_PATH.parent.mkdir(exist_ok=True)
    passed = int((table["결과"] == "✅ 통과").sum())
    text = [f"자가 진단 {datetime.now():%Y-%m-%d %H:%M:%S} — {passed}/{len(table)} 통과", ""]
    for row in table.itertuples():
        text.append(f"[{row.분류}] {row.결과} {row.항목}\n    {row.내용}")
    LOG_PATH.write_text("\n".join(text), encoding="utf-8")
    return table
