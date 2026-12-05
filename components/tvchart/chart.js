/*
  components/tvchart/chart.js : 트레이딩뷰 엔진(Lightweight Charts™ v5)으로 증권 앱 차트를 그리는 코드
  ==========================================================================
  하는 일
    1) Streamlit(파이썬)이 보내 준 봉 데이터로 캔들 · 거래량 · 보조지표를 그림
    2) 같은 종목 · 같은 기간 데이터가 다시 오면 '마지막 봉만' 고쳐서 확대 · 위치가 그대로 유지됨
    3) 코인이면 업비트 공개 웹소켓에 직접 연결해 체결될 때마다 마지막 봉을 실시간으로 움직임
    4) 위쪽 도구막대: 차트 모양 · 이동평균선 · 볼린저 · RSI · MACD · 거래량 켜고 끄기 + 기능 설명

  시간 이야기
    차트 엔진은 시간을 'UTC' 로만 그려요. 그래서 파이썬에서 현지 시각(서울 · 뉴욕) 숫자를
    그대로 UTC 인 척 보내 줘요. 그러면 차트 눈금에 현지 시각이 그대로 찍혀요.
    업비트 실시간 체결은 진짜 UTC 시각으로 오므로 9시간(한국)을 더해서 맞춰요.
*/

// ---------------------------------------------------------------------------
// 0) 보조지표 계산 (파이썬 services/market.py 와 똑같은 공식 — tests/test_tvchart.js 로 비교 검증)
// ---------------------------------------------------------------------------
function sma(values, n) {
  const out = new Array(values.length).fill(null);
  let sum = 0;
  for (let i = 0; i < values.length; i++) {
    sum += values[i];
    if (i >= n) sum -= values[i - n];
    if (i >= n - 1) out[i] = sum / n;
  }
  return out;
}

function bollinger(values, n = 20, k = 2) {
  // 중단 = n개 평균, 상단/하단 = 중단 ± k × 표준편차(모집단 표준편차, ddof=0)
  const mid = sma(values, n), up = [], low = [];
  for (let i = 0; i < values.length; i++) {
    if (mid[i] === null) { up.push(null); low.push(null); continue; }
    let s = 0;
    for (let j = i - n + 1; j <= i; j++) s += (values[j] - mid[i]) ** 2;
    const sd = Math.sqrt(s / n);
    up.push(mid[i] + k * sd); low.push(mid[i] - k * sd);
  }
  return { mid, up, low };
}

function ema(values, span) {
  // 지수이동평균 (pandas ewm(span, adjust=False) 와 같음: 첫 값에서 시작)
  const a = 2 / (span + 1), out = [];
  let e = null;
  for (const v of values) { e = e === null ? v : e + a * (v - e); out.push(e); }
  return out;
}

function rsi(values, n = 14) {
  // 와일더 RSI (strategies/rsi.py 의 calculate_rsi 와 같음)
  const out = new Array(values.length).fill(null);
  let ag = null, al = null, count = 0;
  for (let i = 1; i < values.length; i++) {
    const d = values[i] - values[i - 1];
    const g = Math.max(d, 0), l = Math.max(-d, 0);
    if (ag === null) { ag = g; al = l; } else { ag += (g - ag) / n; al += (l - al) / n; }
    count++;
    if (count >= n) {
      if (ag === 0 && al === 0) out[i] = 50;          // 가격 변화가 전혀 없으면 중립 50
      else if (al === 0) out[i] = 100;
      else out[i] = 100 - 100 / (1 + ag / al);
    }
  }
  return out;
}

function macd(values, fast = 12, slow = 26, signal = 9) {
  const f = ema(values, fast), s = ema(values, slow);
  const line = f.map((v, i) => v - s[i]);
  const sig = ema(line, signal);
  return { line, sig, hist: line.map((v, i) => v - sig[i]) };
}

if (typeof module !== "undefined") {            // node 로 테스트할 때만 사용
  module.exports = { sma, bollinger, ema, rsi, macd };
}

// ---------------------------------------------------------------------------
// 아래부터는 브라우저(앱 화면)에서만 실행
// ---------------------------------------------------------------------------
if (typeof window !== "undefined") (function () {
  // 색: 파이썬(ui/theme.py)이 보내 주는 theme 값을 쓰고, 없으면 아래 기본값 (둘은 같은 색)
  let TH = { bg: "#17181B", bg2: "#202226", text: "#8B8F98", grid: "#2A2C31", line: "#2A2C31", up: "#EF5B5F", down: "#5B8DEF",
             accent: "#8B7CFF", strong: "#ECEDEF", ma: { 5: "#E0A93B", 20: "#4FB6C9", 60: "#C27BD6", 120: "#8B8F98" } };
  let UP = TH.up, DOWN = TH.down, MA_COLORS = TH.ma;
  function useTheme(t) {
    if (!t) return;
    TH = Object.assign({}, TH, t);
    UP = TH.up; DOWN = TH.down; MA_COLORS = TH.ma || MA_COLORS;
    // 화면 색(CSS 변수)도 앱 설정(다크/라이트 · 등락 색)에 맞춤
    const root = document.documentElement.style;
    [["--bg", TH.bg], ["--bg2", TH.bg2], ["--text", TH.strong], ["--sub", TH.text], ["--faint", TH.text], ["--line", TH.line],
     ["--line2", TH.line], ["--up", TH.up], ["--down", TH.down], ["--accent", TH.accent]].forEach(([k, v]) => { if (v) root.setProperty(k, v); });
  }
  function rgba(hex, a) {
    const n = parseInt(hex.replace("#", ""), 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }
  const HELP = [
    ["캔들 · 라인 · 영역", "차트 모양이에요. 캔들(봉)은 한 칸마다 시가·고가·저가·종가를 보여 주고, 봉 색은 앱 설정의 등락 색을 따라요 (한국식: 상승 빨강 · 하락 파랑)."],
    ["5선 · 20선 · 60선 · 120선 (이동평균선)", "최근 N개 봉 종가의 평균선이에요. 짧은 선이 긴 선을 위로 뚫으면 '골든크로스'(상승 신호), 아래로 뚫으면 '데드크로스'라고 불러요."],
    ["볼린저", "20개 봉 평균 ± 2 표준편차의 띠예요. 가격이 띠 위쪽에 닿으면 과열, 아래쪽에 닿으면 과매도로 보는 경우가 많아요."],
    ["RSI", "0~100 사이 힘의 세기예요. 70 이상은 많이 올라서 과열(과매수), 30 이하는 많이 내려서 과매도로 봐요."],
    ["MACD", "짧은 평균(12)과 긴 평균(26)의 차이예요. MACD 선이 시그널 선을 위로 뚫으면 상승 힘이 세지는 신호로 봐요."],
    ["거래량", "그 봉 동안 거래된 주식(코인) 수예요. 가격이 움직일 때 거래량이 크면 그 움직임을 더 믿을 만하다고 봐요."],
    ["확대 + · 축소 − · 최근으로 · 전체", "최신 봉을 붙잡은 채로 가까이 · 멀리 봐요. '최근으로'는 처음 화면, '전체'는 받아 둔 봉 전부예요."],
    ["시간", "분봉 · 시봉의 시간은 한국 시간이에요. 미국 주식도 한국 시간으로 바꿔서 그려요."],
    ["조작법", "손가락(마우스)으로 좌우로 끌면 과거로 이동, 두 손가락 벌리기(휠)로 확대, 누르고 있으면 십자선으로 그 시점의 값이 왼쪽 위에 보여요. 화면을 위아래로 쓸면 페이지가 스크롤돼요."],
    ["실시간 · 지연", "'실시간' 표시는 체결될 때마다 바로 움직이는 시세(코인), '지연' 표시는 무료 데이터라 몇 분 늦은 시세(주식)예요."],
  ];

  const S = {
    chart: null, series: {}, key: null, bars: [], meta: {}, ui: null,
    ws: null, wsTimer: null, live: null, dirty: false, prevClose: null, priceLine: null,
  };
  const $ = (id) => document.getElementById(id);

  // --- Streamlit 과 대화하는 방법 (postMessage) ---
  function send(type, extra) {
    window.parent.postMessage(Object.assign({ isStreamlitMessage: true, type }, extra || {}), "*");
  }
  function setHeight() { send("streamlit:setFrameHeight", { height: document.body.scrollHeight + 2 }); }

  // --- 차트 엔진 불러오기 (CDN 두 곳 중 되는 곳) ---
  function loadLib(urls, done) {
    if (window.LightweightCharts) return done(true);
    if (!urls.length) return done(false);
    const s = document.createElement("script");
    s.src = urls[0];
    s.onload = () => done(!!window.LightweightCharts);
    s.onerror = () => loadLib(urls.slice(1), done);
    document.head.appendChild(s);
  }

  // --- 숫자 · 시간 표시 ---
  function fmtPrice(v) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    const d = S.meta.decimals ?? 2;
    return v.toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function fmtVol(v) {
    if (!v && v !== 0) return "-";
    if (v >= 1e8) return (v / 1e8).toFixed(1) + "억";
    if (v >= 1e4) return Math.round(v / 1e4).toLocaleString("ko-KR") + "만";
    return (Math.round(v * 1000) / 1000).toLocaleString("ko-KR");
  }
  function fmtTime(t) {
    const d = new Date(t * 1000), p = (n) => String(n).padStart(2, "0");
    const date = `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}`;
    return S.meta.intraday ? `${p(d.getUTCMonth() + 1)}/${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}` : date;
  }

  // --- 도구막대 ---
  function button(label, on, title, onclick, plain) {
    const b = document.createElement("button");
    b.className = "btn" + (on ? " on" : "") + (plain ? " plain" : "");
    b.textContent = label; b.title = title; b.onclick = onclick;
    return b;
  }
  function group(items) { const g = document.createElement("div"); g.className = "grp"; items.forEach((i) => g.appendChild(i)); return g; }
  function sep() { const s = document.createElement("div"); s.className = "sep"; return s; }

  // 확대 · 축소: 오른쪽 끝(최신 봉)을 붙잡은 채로 보이는 봉 개수를 줄이거나 늘림
  function zoom(f) {
    if (!S.chart || !S.bars.length) return;
    const ts = S.chart.timeScale(), r = ts.getVisibleLogicalRange();
    if (!r) return;
    const width = Math.max(8, Math.min((r.to - r.from) * f, S.bars.length + 8));
    ts.setVisibleLogicalRange({ from: r.to - width, to: r.to });
  }
  function showRecent() {
    if (!S.chart) return;
    const n = S.bars.length, vis = S.meta.visibleBars;
    if (vis && vis < n) S.chart.timeScale().setVisibleLogicalRange({ from: n - vis - 0.5, to: n + 3 });
    else S.chart.timeScale().fitContent();
  }

  // 도구막대: 줄마다 이름표(모양 · 확대 · 이동평균 · 보조지표) + 글자 버튼 → 무엇을 누르는지 바로 보이게
  function row(label, items) {
    const r = document.createElement("div"); r.className = "row";
    const l = document.createElement("span"); l.className = "lbl"; l.textContent = label;
    r.appendChild(l);
    items.forEach((i) => r.appendChild(i));
    return r;
  }
  function drawToolbar() {
    const tb = $("toolbar"); tb.innerHTML = "";
    const u = S.ui;
    const setType = (t) => () => { u.type = t; rebuild(false); drawToolbar(); };
    const flag = (name, label, title) => button(label, u[name], title, () => { u[name] = !u[name]; rebuild(false); drawToolbar(); });
    tb.appendChild(row("모양", [group([
      button("캔들", u.type === "candle", "봉 차트: 시가·고가·저가·종가를 한 칸에", setType("candle")),
      button("라인", u.type === "line", "종가를 이은 선", setType("line")),
      button("영역", u.type === "area", "종가 선 아래를 칠한 차트", setType("area")),
    ])]));
    tb.appendChild(row("확대", [group([
      button("축소 −", false, "더 넓은 기간 보기", () => zoom(1.6)),
      button("확대 +", false, "더 가까이 보기", () => zoom(0.6)),
      button("최근으로", false, "처음 화면(최근 봉)으로", showRecent),
      button("전체", false, "받은 봉 전체 보기", () => S.chart && S.chart.timeScale().fitContent()),
    ])]));
    tb.appendChild(row("이동평균", [group([5, 20, 60, 120].map((n) => button(`${n}선`, u.mas.includes(n), `최근 ${n}개 봉 종가 평균선`, () => {
      u.mas = u.mas.includes(n) ? u.mas.filter((m) => m !== n) : u.mas.concat([n]).sort((a, b) => a - b);
      rebuild(false); drawToolbar();
    })))]));
    tb.appendChild(row("보조지표", [group([
      flag("vol", "거래량", "거래량 막대"),
      flag("bb", "볼린저", "볼린저밴드 (20, 2)"),
      flag("rsi", "RSI", "RSI (14): 70 이상 과매수 · 30 이하 과매도"),
      flag("macd", "MACD", "MACD (12, 26, 9)"),
    ]), button("설명 보기", $("help").style.display === "block", "버튼과 지표 설명", () => {
      const h = $("help"); h.style.display = h.style.display === "block" ? "none" : "block"; drawToolbar(); setHeight();
    }, true)]));
  }

  function drawHelp() {
    $("help").innerHTML = HELP.map(([k, v]) => `<div class="item"><b>${k}</b> — ${v}</div>`).join("") +
      `<div class="item">차트 엔진: TradingView Lightweight Charts™ (무료 오픈소스)</div>`;
  }

  // --- 차트 만들기 ---
  function chartHeight() {
    const base = window.innerWidth < 500 ? 360 : 440;   // 핸드폰 화면 높이의 40% 이상
    return base + (S.ui.rsi ? 110 : 0) + (S.ui.macd ? 110 : 0);
  }

  function createChart() {
    const L = window.LightweightCharts;
    S.chart = L.createChart($("chart"), {
      height: chartHeight(),
      autoSize: false,
      width: $("chart").clientWidth || window.innerWidth,
      layout: {
        background: { type: "solid", color: TH.bg }, textColor: TH.text, fontSize: 12,
        fontFamily: TH.font || "'Inter Variable', Inter, 'Pretendard Variable', Pretendard, -apple-system, sans-serif",
        attributionLogo: true,                                   // 무료 사용 조건: TradingView 출처 표시
        panes: { separatorColor: TH.line, separatorHoverColor: rgba(TH.accent, 0.25), enableResize: true },
      },
      grid: { vertLines: { visible: false }, horzLines: { color: TH.grid } },      // 세로 격자 없음, 가로만 옅게
      crosshair: {
        mode: L.CrosshairMode ? L.CrosshairMode.Normal : 0,
        vertLine: { color: rgba(TH.text, 0.5), labelBackgroundColor: TH.line },
        horzLine: { color: rgba(TH.text, 0.5), labelBackgroundColor: TH.line },
      },
      rightPriceScale: { borderVisible: false, borderColor: TH.line, scaleMargins: { top: 0.12, bottom: 0.08 } },
      timeScale: { borderVisible: false, borderColor: TH.line, rightOffset: 4, timeVisible: !!S.meta.intraday, secondsVisible: false },
      handleScroll: { vertTouchDrag: false },                    // 폰에서 위아래로 쓸면 페이지가 스크롤되게
      localization: { locale: "ko-KR", priceFormatter: fmtPrice, timeFormatter: fmtTime },
    });
    S.chart.subscribeCrosshairMove((param) => drawLegend(param && param.time !== undefined ? param.time : null));
    window.addEventListener("resize", () => { if (S.chart) S.chart.applyOptions({ width: $("chart").clientWidth }); });
  }

  function removeAllSeries() {
    for (const k of Object.keys(S.series)) { try { S.chart.removeSeries(S.series[k]); } catch (e) { /* 이미 없음 */ } }
    S.series = {}; S.priceLine = null;
  }

  function lineOpts(color, width, extra) {
    return Object.assign({ color, lineWidth: width || 1, priceLineVisible: false, lastValueVisible: false,
      crosshairMarkerVisible: false }, extra || {});
  }

  // 지표까지 전부 다시 만들기 (토글을 바꾸거나 새 종목일 때)
  function rebuild(fit) {
    const L = window.LightweightCharts;
    if (!S.chart) createChart();
    $("chart").style.height = chartHeight() + "px";            // 차트 칸 높이를 확실히 잡아 둠
    S.chart.applyOptions({ height: chartHeight(), timeScale: { timeVisible: !!S.meta.intraday } });
    removeAllSeries();
    const u = S.ui, prec = S.meta.decimals ?? 2;
    const priceFormat = { type: "price", precision: prec, minMove: 1 / Math.pow(10, prec) };

    if (u.type === "candle") {
      S.series.main = S.chart.addSeries(L.CandlestickSeries, {
        upColor: UP, downColor: DOWN, borderVisible: false, wickUpColor: UP, wickDownColor: DOWN, priceFormat,
      });
    } else if (u.type === "line") {
      S.series.main = S.chart.addSeries(L.LineSeries, { color: TH.accent, lineWidth: 2, priceFormat });
    } else {
      S.series.main = S.chart.addSeries(L.AreaSeries, {
        lineColor: TH.accent, topColor: rgba(TH.accent, 0.22), bottomColor: rgba(TH.accent, 0.0), lineWidth: 2, priceFormat,
      });
    }
    if (u.vol) {
      S.series.vol = S.chart.addSeries(L.HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol",
        priceLineVisible: false, lastValueVisible: false });
      S.chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    }
    for (const n of u.mas) S.series["ma" + n] = S.chart.addSeries(L.LineSeries, lineOpts(MA_COLORS[n] || "#999", 1.3));
    if (u.bb) {
      S.series.bbU = S.chart.addSeries(L.LineSeries, lineOpts(rgba(TH.text, 0.7), 1, { lineStyle: 2 }));
      S.series.bbM = S.chart.addSeries(L.LineSeries, lineOpts(rgba(TH.text, 0.45), 1));
      S.series.bbL = S.chart.addSeries(L.LineSeries, lineOpts(rgba(TH.text, 0.7), 1, { lineStyle: 2 }));
    }
    let pane = 1;
    if (u.rsi) {
      S.series.rsi = S.chart.addSeries(L.LineSeries, lineOpts(TH.accent, 1.4, { lastValueVisible: true, priceFormat: { type: "price", precision: 1, minMove: 0.1 } }), pane);
      for (const lv of [70, 30]) S.series.rsi.createPriceLine({ price: lv, color: TH.line, lineWidth: 1, lineStyle: 2, axisLabelVisible: true });
      S.rsiPane = pane++;
    }
    if (u.macd) {
      const pf = { type: "price", precision: 2, minMove: 0.01 };
      S.series.macdH = S.chart.addSeries(L.HistogramSeries, { priceFormat: pf, priceLineVisible: false, lastValueVisible: false }, pane);
      S.series.macd = S.chart.addSeries(L.LineSeries, lineOpts(TH.accent, 1.2, { priceFormat: pf }), pane);
      S.series.macdS = S.chart.addSeries(L.LineSeries, lineOpts(MA_COLORS[5] || "#D9A441", 1.2, { priceFormat: pf }), pane);
      S.macdPane = pane++;
    }
    // 아래쪽 지표 칸은 가격 칸보다 작게 (가격 3 : 지표 1)
    try {
      const panes = S.chart.panes();
      panes.forEach((p, i) => p.setStretchFactor && p.setStretchFactor(i === 0 ? 3 : 1));
    } catch (e) { /* 옛 버전이면 기본 비율 */ }

    applyAll();
    drawPrevClose();
    if (fit) {
      S.chart.timeScale().fitContent();
      // 처음엔 고른 기간만 보이게 (그 앞 봉들은 왼쪽으로 끌면 보임)
      const n = S.bars.length, vis = S.meta.visibleBars;
      if (vis && vis < n) S.chart.timeScale().setVisibleLogicalRange({ from: n - vis - 0.5, to: n + 3 });
    }
    drawLegend(null);
    setHeight();
  }

  // --- 데이터 → 차트 ---
  function mainPoint(b) {
    return S.ui.type === "candle" ? { time: b.time, open: b.open, high: b.high, low: b.low, close: b.close } : { time: b.time, value: b.close };
  }
  function volPoint(b) {
    return { time: b.time, value: b.volume, color: b.close >= b.open ? rgba(UP, 0.4) : rgba(DOWN, 0.4) };
  }
  function indicatorArrays() {
    const c = S.bars.map((b) => b.close), out = {};
    for (const n of S.ui.mas) out["ma" + n] = sma(c, n);
    if (S.ui.bb) { const b = bollinger(c, 20, 2); out.bbU = b.up; out.bbM = b.mid; out.bbL = b.low; }
    if (S.ui.rsi) out.rsi = rsi(c, 14);
    if (S.ui.macd) { const m = macd(c); out.macd = m.line; out.macdS = m.sig; out.macdH = m.hist; }
    return out;
  }
  function linePoints(arr, mapper) {
    const pts = [];
    arr.forEach((v, i) => { if (v !== null && !isNaN(v)) pts.push(mapper ? mapper(v, i) : { time: S.bars[i].time, value: v }); });
    return pts;
  }
  function histColor(v, i) {
    return { time: S.bars[i].time, value: v, color: v >= 0 ? rgba(UP, 0.5) : rgba(DOWN, 0.5) };
  }

  // 전체 데이터를 한 번에 넣기 (새로 만들 때)
  function applyAll() {
    S.series.main.setData(S.bars.map(mainPoint));
    if (S.series.vol) S.series.vol.setData(S.bars.map(volPoint));
    const ind = indicatorArrays();
    for (const [k, arr] of Object.entries(ind)) {
      if (!S.series[k]) continue;
      S.series[k].setData(linePoints(arr, k === "macdH" ? histColor : null));
    }
  }

  // 끝부분만 고치기 (실시간 갱신: 확대 · 위치 유지)
  function applyTail(fromIdx) {
    const start = Math.max(0, fromIdx);
    for (let i = start; i < S.bars.length; i++) {
      S.series.main.update(mainPoint(S.bars[i]));
      if (S.series.vol) S.series.vol.update(volPoint(S.bars[i]));
    }
    const ind = indicatorArrays();
    for (const [k, arr] of Object.entries(ind)) {
      const s = S.series[k]; if (!s) continue;
      for (let i = start; i < S.bars.length; i++) {
        const v = arr[i]; if (v === null || isNaN(v)) continue;
        s.update(k === "macdH" ? histColor(v, i) : { time: S.bars[i].time, value: v });
      }
    }
    drawLegend(null);
  }

  function drawPrevClose() {
    if (!S.series.main) return;
    if (S.prevClose) {
      S.priceLine = S.series.main.createPriceLine({ price: S.prevClose, color: rgba(TH.text, 0.7), lineWidth: 1, lineStyle: 2,
        axisLabelVisible: true, title: "전일" });
    }
  }

  // --- 왼쪽 위 범례 (TradingView 처럼 십자선 위치의 값) ---
  function drawLegend(time) {
    if (!S.bars.length) { $("legend").innerHTML = ""; return; }
    let idx = S.bars.length - 1;
    if (time !== null && time !== undefined) {
      const t = typeof time === "object" ? Date.UTC(time.year, time.month - 1, time.day) / 1000 : time;
      const found = S.index.get(t);
      if (found !== undefined) idx = found;
    }
    const b = S.bars[idx], prev = idx > 0 ? S.bars[idx - 1].close : b.open;
    const ch = b.close - prev, pct = prev ? (ch / prev) * 100 : 0;
    const col = ch > 0 ? UP : ch < 0 ? DOWN : TH.text;
    const badge = S.live ? `<span id="badge" class="live"><span class="dot"></span>실시간</span>`
                         : `<span id="badge" class="delay"><span class="dot"></span>${S.meta.delayLabel || "지연"}</span>`;
    const ind = indicatorArrays();
    const indText = S.ui.mas.map((n) => ind["ma" + n] && ind["ma" + n][idx] !== null
      ? `<span style="color:${MA_COLORS[n]}">MA${n} ${fmtPrice(ind["ma" + n][idx])}</span>` : "").join("") +
      (S.ui.rsi && ind.rsi[idx] !== null ? `<span style="color:${TH.accent}">RSI ${ind.rsi[idx].toFixed(1)}</span>` : "");
    $("legend").innerHTML =
      `<div class="row1">${S.meta.title || ""} <span style="color:${col}">${fmtPrice(b.close)} ${ch >= 0 ? "+" : ""}${pct.toFixed(2)}%</span>${badge}</div>` +
      `<div class="ohlc"><span><span class="k">시</span>${fmtPrice(b.open)}</span><span><span class="k">고</span>${fmtPrice(b.high)}</span>` +
      `<span><span class="k">저</span>${fmtPrice(b.low)}</span><span><span class="k">종</span>${fmtPrice(b.close)}</span>` +
      `<span><span class="k">거래량</span>${fmtVol(b.volume)}</span><span class="k">${fmtTime(b.time)}</span></div>` +
      `<div class="ind">${indText}</div>`;
  }

  function reindex() { S.index = new Map(S.bars.map((b, i) => [b.time, i])); }

  // --- 업비트 실시간 (코인) ---
  function stopLive() {
    if (S.ws) { try { S.ws.onclose = null; S.ws.close(); } catch (e) {} }
    S.ws = null; clearTimeout(S.wsTimer); S.live = null;
  }

  function startLive(live) {
    stopLive();
    if (!live || live.type !== "upbit" || typeof WebSocket === "undefined") return;
    S.live = live;
    const ws = new WebSocket("wss://api.upbit.com/websocket/v1");
    ws.binaryType = "blob";
    S.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify([{ ticket: "quant-" + Date.now() }, { type: "trade", codes: [live.code] }, { format: "DEFAULT" }]));
    ws.onmessage = async (ev) => {
      try {
        const text = typeof ev.data === "string" ? ev.data : await ev.data.text();
        onTrade(JSON.parse(text));
      } catch (e) { /* 잘못된 메시지는 무시 */ }
    };
    ws.onclose = () => { if (S.live === live) S.wsTimer = setTimeout(() => startLive(live), 3000); };   // 끊기면 3초 뒤 다시 연결
    ws.onerror = () => { try { ws.close(); } catch (e) {} };
  }

  // 체결 하나가 오면 마지막 봉을 고치거나 새 봉을 만듦
  function onTrade(m) {
    if (!m || m.trade_price === undefined || !S.bars.length) return;
    const t = Math.floor(m.trade_timestamp / 1000) + (S.live.tzOffset || 0);
    const p = Number(m.trade_price), v = Number(m.trade_volume) || 0, step = S.live.interval;
    const last = S.bars[S.bars.length - 1];
    if (t < last.time) return;                                   // 이미 지난 봉의 체결(지연 도착)은 무시
    if (t >= last.time + step) {
      const newTime = last.time + step * Math.floor((t - last.time) / step);
      S.bars.push({ time: newTime, open: p, high: p, low: p, close: p, volume: v });
      S.index.set(newTime, S.bars.length - 1);
    } else {
      last.high = Math.max(last.high, p); last.low = Math.min(last.low, p); last.close = p; last.volume += v;
    }
    if (!S.dirty) {                                               // 너무 자주 다시 그리지 않게 (초당 최대 약 4번)
      S.dirty = true;
      setTimeout(() => { S.dirty = false; applyTail(S.bars.length - 2); }, 250);
    }
  }

  // --- Streamlit 이 새 데이터를 보낼 때마다 ---

  // =====================================================================
  // 선 그래프 모드 (누적수익률 비교 · 평가금액 · 낙폭 등): 주식 차트처럼 확대 · 이동
  //   파이썬 ui/tvchart.py 의 tv_lines() 가 {mode: "lines", lines: [...]} 로 보냄
  // =====================================================================
  const LS = { chart: null, series: [], key: null, d: null };
  function dateStr(t) {
    const d = new Date(t * 1000), p = (n) => String(n).padStart(2, "0");
    return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}`;
  }
  function fmtLine(v) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    const f = LS.d ? LS.d.fmt : "num";
    if (f === "pct") return (v > 0 ? "+" : "") + v.toFixed(2) + "%";
    if (f === "pct_plain") return v.toFixed(1) + "%";
    if (f === "won") return Math.round(v).toLocaleString("ko-KR") + "원";
    return v.toFixed(2);
  }
  function lineLegend(time) {
    const d = LS.d;
    const parts = d.lines.map((ln, i) => {
      const pts = ln.points;
      let v = null;
      if (time === null) v = pts.length ? pts[pts.length - 1][1] : null;
      else v = valueAt(pts, time);
      return `<span style="white-space:nowrap;margin-right:12px"><span style="color:${ln.color}">● </span><span class="k">${ln.name}</span> <span style="color:var(--text)">${fmtLine(v)}</span></span>`;
    });
    const when = time === null ? "마지막 날" : dateStr(time);
    $("legend").innerHTML = `<div class="row1">${d.title || ""} <span class="k">· ${when}</span></div><div class="ind">${parts.join(" ")}</div>`;
  }
  function valueAt(pts, t) {            // 그 시각 이하의 마지막 값 (이분 탐색)
    let lo = 0, hi = pts.length - 1, ans = null;
    while (lo <= hi) { const m = (lo + hi) >> 1; if (pts[m][0] <= t) { ans = pts[m][1]; lo = m + 1; } else hi = m - 1; }
    return ans;
  }
  function lineZoom(f) {
    if (!LS.chart) return;
    const ts = LS.chart.timeScale(), r = ts.getVisibleLogicalRange();
    if (!r) return;
    const n = Math.max(...LS.d.lines.map((l) => l.points.length));
    const width = Math.max(10, Math.min((r.to - r.from) * f, n + 5));
    const mid = (r.from + r.to) / 2;
    ts.setVisibleLogicalRange({ from: mid - width / 2, to: mid + width / 2 });
  }
  function lineRange(days) {
    if (!LS.chart) return;
    const pts = LS.d.lines[0].points;
    if (!pts.length) return;
    const last = pts[pts.length - 1][0];
    if (!days) { LS.chart.timeScale().fitContent(); return; }
    LS.chart.timeScale().setVisibleRange({ from: Math.max(pts[0][0], last - days * 86400), to: last });
  }
  function drawLineToolbar() {
    const tb = $("toolbar"); tb.innerHTML = "";
    const periods = [["1개월", 31], ["3개월", 92], ["6개월", 183], ["1년", 365], ["3년", 1096], ["전체", 0]];
    tb.appendChild(row("기간", [group(periods.map(([label, days]) => button(label, false, `최근 ${label}`, () => lineRange(days))))]));
    tb.appendChild(row("확대", [group([
      button("축소 −", false, "더 넓게", () => lineZoom(1.6)),
      button("확대 +", false, "더 가까이", () => lineZoom(0.6)),
    ])]));
  }
  function renderLines(d) {
    LS.d = d;
    useTheme(d.theme);
    const L = window.LightweightCharts;
    $("msg").style.display = "none";
    if (d.key === LS.key && LS.chart) { setHeight(); return; }
    LS.key = d.key;
    if (LS.chart) { try { LS.chart.remove(); } catch (e) { /* 없음 */ } LS.chart = null; }
    $("chart").innerHTML = "";
    const h = d.height || (window.innerWidth < 500 ? 300 : 380);
    $("chart").style.height = h + "px";
    LS.chart = L.createChart($("chart"), {
      height: h, width: $("chart").clientWidth || window.innerWidth,
      layout: { background: { type: "solid", color: TH.bg }, textColor: TH.text, fontSize: 12,
                fontFamily: TH.font || "'Pretendard Variable', Pretendard, sans-serif", attributionLogo: true },
      grid: { vertLines: { visible: false }, horzLines: { color: TH.grid } },
      crosshair: { mode: L.CrosshairMode ? L.CrosshairMode.Normal : 0,
                   vertLine: { color: rgba(TH.text, 0.5), labelBackgroundColor: TH.line },
                   horzLine: { color: rgba(TH.text, 0.5), labelBackgroundColor: TH.line } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.18, bottom: 0.08 } },
      timeScale: { borderVisible: false, rightOffset: 2, timeVisible: false },
      handleScroll: { vertTouchDrag: false },                    // 폰에서 위아래로 쓸면 페이지가 스크롤되게
      localization: { locale: "ko-KR", priceFormatter: fmtLine, timeFormatter: dateStr },
    });
    LS.series = d.lines.map((ln, i) => {
      const opt = { color: ln.color, lineWidth: ln.width || 2, lineStyle: ln.dash ? 2 : 0, priceLineVisible: false,
                    lastValueVisible: i === 0, crosshairMarkerVisible: true };
      const s = ln.area
        ? LS.chart.addSeries(L.AreaSeries, Object.assign({ lineColor: ln.color, topColor: rgba(ln.color, 0.2), bottomColor: rgba(ln.color, 0.0) }, opt))
        : LS.chart.addSeries(L.LineSeries, opt);
      s.setData(ln.points.map((p) => ({ time: p[0], value: p[1] })));
      return s;
    });
    if (d.base !== null && d.base !== undefined && LS.series[0]) {
      LS.series[0].createPriceLine({ price: d.base, color: rgba(TH.text, 0.6), lineWidth: 1, lineStyle: 2,
                                     axisLabelVisible: false, title: d.baseLabel || "" });
    }
    if (d.marker && LS.series[0] && L.createSeriesMarkers) {
      try { L.createSeriesMarkers(LS.series[0], [{ time: d.marker.time, position: "aboveBar", color: TH.text, shape: "arrowDown", text: d.marker.text }]); }
      catch (e) { /* 표시 실패해도 차트는 그대로 */ }
    }
    LS.chart.subscribeCrosshairMove((p) => lineLegend(p && p.time !== undefined ? p.time : null));
    LS.chart.timeScale().fitContent();
    drawLineToolbar();
    lineLegend(null);
    window.addEventListener("resize", () => { if (LS.chart) LS.chart.applyOptions({ width: $("chart").clientWidth }); });
    setHeight();
  }

  function onRender(args) {
    if ((args.data || {}).mode === "lines") return renderLines(args.data);
    return onRenderCandles(args);
  }

  function onRenderCandles(args) {
    const d = args.data || {};
    S.meta = d;
    useTheme(d.theme);
    if (!S.ui) S.ui = Object.assign({ type: "candle", mas: [5, 20], bb: false, vol: true, rsi: false, macd: false }, d.ui || {});
    const bars = (d.candles || []).map((r) => ({ time: r[0], open: r[1], high: r[2], low: r[3], close: r[4], volume: r[5] || 0 }));
    $("msg").style.display = bars.length ? "none" : "block";
    $("msg").textContent = bars.length ? "" : "표시할 데이터가 없어요.";

    if (d.key !== S.key || !S.chart) {
      // 새 종목 · 새 기간 → 전부 새로
      S.key = d.key; S.bars = bars; S.prevClose = d.prevClose || null; reindex();
      drawToolbar();
      rebuild(true);
      startLive(d.live);
    } else if (bars.length) {
      // 같은 종목 · 같은 기간 → 끝부분만 고쳐서 확대 · 위치 유지
      const lastShown = S.bars.length ? S.bars[S.bars.length - 1].time : -Infinity;
      if (!S.live) {
        let from = bars.findIndex((b) => b.time >= lastShown);
        S.bars = bars; reindex();
        if (from < 0) from = bars.length - 1;
        applyTail(from);
      }
      if (d.prevClose && d.prevClose !== S.prevClose && S.series.main) {
        if (S.priceLine) S.series.main.removePriceLine(S.priceLine);
        S.prevClose = d.prevClose; drawPrevClose();
      }
    }
    setHeight();
  }

  window.addEventListener("message", (ev) => {
    const m = ev.data;
    if (!m || m.type !== "streamlit:render") return;
    if (window.LightweightCharts) onRender(m.args || {});
    else S.pending = m.args || {};
  });

  drawHelp();
  loadLib(window.LWC_URLS || [], (ok) => {
    if (!ok) {
      $("msg").style.display = "block";
      $("msg").textContent = "차트 엔진을 불러오지 못했어요. 인터넷 연결을 확인하고 새로고침해 주세요.";
      setHeight();
    } else if (S.pending) { onRender(S.pending); S.pending = null; }
    send("streamlit:componentReady", { apiVersion: 1 });
  });
  setHeight();
})();
