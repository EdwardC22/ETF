(function () {
  "use strict";

  const state = {
    currentSymbol: null,
    quote: null,
    kline: null,
    intraday: null,
    chartMode: "day",
    adjust: "qfq",
    count: 250,
    subIndicator: "vol",
    showMa5: true,
    showMa10: true,
    showMa20: true,
    showMa60: false,
    fundFlow: null,
    flowByDate: new Map(),
    ffChartMode: "daily",
    querySeq: 0,
    watchlist: [],
    history: [],
    popular: [],
    suggestions: [],
    activeSuggestIdx: -1,
    autoRefreshTimer: null,
  };

  const els = {
    searchForm: document.getElementById("searchForm"),
    searchInput: document.getElementById("searchInput"),
    searchDropdown: document.getElementById("searchDropdown"),
    searchSubmitBtn: document.getElementById("searchSubmitBtn"),
    autoRefreshToggle: document.getElementById("autoRefreshToggle"),
    refreshBtn: document.getElementById("refreshBtn"),
    watchlistBox: document.getElementById("watchlistBox"),
    historyBox: document.getElementById("historyBox"),
    clearHistoryBtn: document.getElementById("clearHistoryBtn"),
    popularBox: document.getElementById("popularBox"),
    statusBanner: document.getElementById("statusBanner"),
    qMarketTag: document.getElementById("qMarketTag"),
    qTitle: document.getElementById("qTitle"),
    qSubName: document.getElementById("qSubName"),
    qMeta: document.getElementById("qMeta"),
    watchlistToggleBtn: document.getElementById("watchlistToggleBtn"),
    exportCsvBtn: document.getElementById("exportCsvBtn"),
    qPrice: document.getElementById("qPrice"),
    qChange: document.getElementById("qChange"),
    qPct: document.getElementById("qPct"),
    qCurrency: document.getElementById("qCurrency"),
    qOpen: document.getElementById("qOpen"),
    qPrevClose: document.getElementById("qPrevClose"),
    qHigh: document.getElementById("qHigh"),
    qLow: document.getElementById("qLow"),
    qLimitUp: document.getElementById("qLimitUp"),
    qLimitDown: document.getElementById("qLimitDown"),
    etfShareCard: document.getElementById("etfShareCard"),
    etfShareMeta: document.getElementById("etfShareMeta"),
    etfShareValue: document.getElementById("etfShareValue"),
    etfShareDiff: document.getElementById("etfShareDiff"),
    etfShareStreak: document.getElementById("etfShareStreak"),
    etfShareScale: document.getElementById("etfShareScale"),
    mVolume: document.getElementById("mVolume"),
    mAmount: document.getElementById("mAmount"),
    mTurnover: document.getElementById("mTurnover"),
    mAmplitude: document.getElementById("mAmplitude"),
    mVolRatio: document.getElementById("mVolRatio"),
    mPe: document.getElementById("mPe"),
    mPb: document.getElementById("mPb"),
    mTotalMv: document.getElementById("mTotalMv"),
    mCircMv: document.getElementById("mCircMv"),
    mRange52w: document.getElementById("mRange52w"),
    chartModePills: document.getElementById("chartModePills"),
    klineControls: document.getElementById("klineControls"),
    adjustPills: document.getElementById("adjustPills"),
    countPills: document.getElementById("countPills"),
    subIndPills: document.getElementById("subIndPills"),
    toggleMa5: document.getElementById("toggleMa5"),
    toggleMa10: document.getElementById("toggleMa10"),
    toggleMa20: document.getElementById("toggleMa20"),
    toggleMa60: document.getElementById("toggleMa60"),
    stockCanvasStage: document.getElementById("stockCanvasStage"),
    stockCanvas: document.getElementById("stockCanvas"),
    stockTooltip: document.getElementById("stockTooltip"),
    sideInfoTitle: document.getElementById("sideInfoTitle"),
    sideInfoBody: document.getElementById("sideInfoBody"),
    fundFlowCard: document.getElementById("fundFlowCard"),
    ffMeta: document.getElementById("ffMeta"),
    exportFlowCsvBtn: document.getElementById("exportFlowCsvBtn"),
    ffEmpty: document.getElementById("ffEmpty"),
    ffContent: document.getElementById("ffContent"),
    ffMainNet: document.getElementById("ffMainNet"),
    ffMainNetPct: document.getElementById("ffMainNetPct"),
    ffMainBuyBar: document.getElementById("ffMainBuyBar"),
    ffMainSellBar: document.getElementById("ffMainSellBar"),
    ffMainBuy: document.getElementById("ffMainBuy"),
    ffMainBuyPct: document.getElementById("ffMainBuyPct"),
    ffMainSell: document.getElementById("ffMainSell"),
    ffMainSellPct: document.getElementById("ffMainSellPct"),
    ffRetailNet: document.getElementById("ffRetailNet"),
    ffRetailNetPct: document.getElementById("ffRetailNetPct"),
    ffRetailBuyBar: document.getElementById("ffRetailBuyBar"),
    ffRetailSellBar: document.getElementById("ffRetailSellBar"),
    ffRetailBuy: document.getElementById("ffRetailBuy"),
    ffRetailBuyPct: document.getElementById("ffRetailBuyPct"),
    ffRetailSell: document.getElementById("ffRetailSell"),
    ffRetailSellPct: document.getElementById("ffRetailSellPct"),
    ffTiersList: document.getElementById("ffTiersList"),
    ffSum5d: document.getElementById("ffSum5d"),
    ffSum10d: document.getElementById("ffSum10d"),
    ffSum20d: document.getElementById("ffSum20d"),
    ffStreak: document.getElementById("ffStreak"),
    ffChartModePills: document.getElementById("ffChartModePills"),
    fundFlowStage: document.getElementById("fundFlowStage"),
    fundFlowCanvas: document.getElementById("fundFlowCanvas"),
    fundFlowTooltip: document.getElementById("fundFlowTooltip"),
    klineSummaryMeta: document.getElementById("klineSummaryMeta"),
    klineTbody: document.getElementById("klineTbody"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtNum(v, digits = 2, signed = false) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const num = Number(v);
    const s = num.toLocaleString("zh-CN", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
    if (signed && num > 0) return "+" + s;
    return s;
  }

  function fmtVol(v, unit = "") {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const num = Number(v);
    let text;
    if (num >= 1e8) text = fmtNum(num / 1e8, 2) + "亿";
    else if (num >= 1e4) text = fmtNum(num / 1e4, 2) + "万";
    else text = fmtNum(num, 0);
    return unit ? `${text}${unit}` : text;
  }

  function fmtAmountWan(v) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const num = Number(v);
    if (Math.abs(num) >= 1e4) return `${fmtNum(num / 1e4, 2)} 亿`;
    return `${fmtNum(num, 2)} 万`;
  }

  function fmtFlowWan(v, signed = false) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "--";
    const num = Number(v);
    if (Math.abs(num) >= 1e4) return `${fmtNum(num / 1e4, 2, signed)} 亿`;
    return `${fmtNum(num, 2, signed)} 万`;
  }

  function getFlowForBar(dateStr, isLastBar = false) {
    if (!dateStr) return null;
    if (state.flowByDate && state.flowByDate.has(dateStr)) {
      return state.flowByDate.get(dateStr);
    }
    if (isLastBar && state.fundFlow && state.fundFlow.today) {
      const hist = state.fundFlow.history || [];
      const lastHistDate = hist.length ? hist[hist.length - 1].date : "";
      const t = state.fundFlow.today;
      if (t.date && (!lastHistDate || t.date > lastHistDate)) {
        return {
          date: t.date,
          main_buy_wan: t.main ? t.main.buy_wan : null,
          main_sell_wan: t.main ? t.main.sell_wan : null,
          main_net_wan: t.main ? t.main.net_wan : null,
          main_net_pct: t.main ? t.main.net_pct : null,
          retail_buy_wan: t.retail ? t.retail.buy_wan : null,
          retail_sell_wan: t.retail ? t.retail.sell_wan : null,
          retail_net_wan: t.retail ? t.retail.net_wan : null,
          retail_net_pct: t.retail ? t.retail.net_pct : null,
        };
      }
    }
    return null;
  }

  function clsSign(v) {
    if (v === null || v === undefined || Number(v) === 0) return "";
    return Number(v) > 0 ? "pos" : "neg";
  }

  async function apiRequest(url, options = {}) {
    const resp = await fetch(url, options);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }

  function showBanner(msg, isError = false) {
    if (!msg) {
      els.statusBanner.classList.add("hidden");
      els.statusBanner.textContent = "";
      els.statusBanner.classList.remove("error");
      return;
    }
    els.statusBanner.textContent = msg;
    els.statusBanner.classList.remove("hidden");
    els.statusBanner.classList.toggle("error", isError);
  }

  class StockChartController {
    constructor(canvas, stage, tooltip) {
      this.canvas = canvas;
      this.stage = stage;
      this.tooltip = tooltip;
      this.mode = "kline";
      this.bars = [];
      this.intradayData = null;
      this.viewStart = 0;
      this.viewEnd = 0;
      this.hoverIdx = -1;
      this.dragging = false;
      this.dragStartX = 0;
      this.dragStartView = 0;
      this._bindEvents();
    }

    setKline(bars) {
      this.mode = "kline";
      this.bars = bars || [];
      this.viewStart = 0;
      this.viewEnd = Math.max(0, this.bars.length - 1);
      this.hoverIdx = -1;
      this.tooltip.classList.add("hidden");
      this.draw();
    }

    setIntraday(data) {
      this.mode = "intraday";
      this.intradayData = data || null;
      const pts = (data && data.points) || [];
      this.viewStart = 0;
      this.viewEnd = Math.max(0, pts.length - 1);
      this.hoverIdx = -1;
      this.tooltip.classList.add("hidden");
      this.draw();
    }

    _activeLen() {
      if (this.mode === "intraday") {
        return ((this.intradayData && this.intradayData.points) || []).length;
      }
      return this.bars.length;
    }

    _bindEvents() {
      this.canvas.addEventListener("mousemove", (e) => {
        const len = this._activeLen();
        if (!len) return;
        const rect = this.canvas.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;

        if (this.dragging && this.mode === "kline") {
          const span = this.viewEnd - this.viewStart;
          const plotW = Math.max(100, rect.width - 80);
          const dx = e.clientX - this.dragStartX;
          const shift = Math.round((-dx / plotW) * (span + 1));
          const ns = Math.max(0, Math.min(len - 1 - span, this.dragStartView + shift));
          this.viewStart = ns;
          this.viewEnd = ns + span;
          this.draw();
          return;
        }

        const padLeft = 14;
        const padRight = 66;
        const plotW = rect.width - padLeft - padRight;
        const visibleCount = this.viewEnd - this.viewStart + 1;
        if (x < padLeft || x > rect.width - padRight || visibleCount <= 0) {
          this.hoverIdx = -1;
          this.tooltip.classList.add("hidden");
          this.draw();
          return;
        }
        const rel = (x - padLeft) / plotW;
        const localIdx = Math.max(
          0,
          Math.min(visibleCount - 1, Math.round(rel * Math.max(1, visibleCount - 1)))
        );
        this.hoverIdx = this.viewStart + localIdx;
        this._showTooltip(x, y, rect.width, rect.height);
        this.draw();
      });

      this.canvas.addEventListener("mouseleave", () => {
        this.dragging = false;
        this.hoverIdx = -1;
        this.tooltip.classList.add("hidden");
        this.draw();
      });

      this.canvas.addEventListener("mousedown", (e) => {
        if (this.mode !== "kline" || !this.bars.length) return;
        this.dragging = true;
        this.dragStartX = e.clientX;
        this.dragStartView = this.viewStart;
      });

      window.addEventListener("mouseup", () => {
        this.dragging = false;
      });

      this.canvas.addEventListener(
        "wheel",
        (e) => {
          if (this.mode !== "kline" || this.bars.length < 15) return;
          e.preventDefault();
          const span = this.viewEnd - this.viewStart + 1;
          const factor = e.deltaY > 0 ? 1.2 : 0.8;
          const newSpan = Math.max(15, Math.min(this.bars.length, Math.round(span * factor)));
          const anchor =
            this.hoverIdx >= 0
              ? this.hoverIdx
              : Math.floor((this.viewStart + this.viewEnd) / 2);
          const ratio = (anchor - this.viewStart) / Math.max(1, span - 1);
          let ns = Math.round(anchor - ratio * (newSpan - 1));
          ns = Math.max(0, Math.min(this.bars.length - newSpan, ns));
          this.viewStart = ns;
          this.viewEnd = ns + newSpan - 1;
          this.draw();
        },
        { passive: false }
      );

      this.canvas.addEventListener("dblclick", () => {
        const len = this._activeLen();
        if (!len) return;
        this.viewStart = 0;
        this.viewEnd = len - 1;
        this.draw();
      });

      window.addEventListener("resize", () => this.draw());
    }

    _showTooltip(mx, my, width, height) {
      let html = "";
      if (this.mode === "intraday") {
        const pts = (this.intradayData && this.intradayData.points) || [];
        const pt = pts[this.hoverIdx];
        if (!pt) return;
        const pre = this.intradayData.prev_close;
        const pct = pre && pre > 0 ? ((pt.price - pre) / pre) * 100 : null;
        html = `
          <div><strong>${escapeHtml(this.intradayData.trade_date || "")} ${escapeHtml(pt.time)}</strong></div>
          <div>价格：<strong>${fmtNum(pt.price, 2)}</strong> <span class="${clsSign(pct)}">${pct === null ? "" : `(${fmtNum(pct, 2, true)}%)`}</span></div>
          <div>均价：${fmtNum(pt.avg_price, 2)}</div>
          <div>分时量：${fmtNum(pt.volume, 0)}</div>
        `;
      } else {
        const b = this.bars[this.hoverIdx];
        if (!b) return;
        const flow = getFlowForBar(b.date, this.hoverIdx === this.bars.length - 1);
        const flowLine =
          flow && (flow.main_net_wan !== null || flow.retail_net_wan !== null)
            ? `<div>主力净流 <span class="${clsSign(flow.main_net_wan)}"><strong>${fmtFlowWan(flow.main_net_wan, true)}</strong></span> · 散户净流 <span class="${clsSign(flow.retail_net_wan)}"><strong>${fmtFlowWan(flow.retail_net_wan, true)}</strong></span></div>`
            : "";
        html = `
          <div><strong>${escapeHtml(b.date)}</strong></div>
          <div>开 ${fmtNum(b.open, 2)} / 高 ${fmtNum(b.high, 2)} / 低 ${fmtNum(b.low, 2)} / 收 <strong>${fmtNum(b.close, 2)}</strong></div>
          <div>涨跌幅：<span class="${clsSign(b.pct_change)}"><strong>${b.pct_change === null ? "--" : fmtNum(b.pct_change, 2, true) + "%"}</strong></span> · 振幅 ${b.amplitude === null ? "--" : fmtNum(b.amplitude, 2) + "%"}</div>
          <div>成交量：${fmtVol(b.volume)}</div>
          <div>MA5 ${fmtNum(b.ma5, 2)} / MA10 ${fmtNum(b.ma10, 2)} / MA20 ${fmtNum(b.ma20, 2)}</div>
          <div>MACD(${fmtNum(b.macd_dif, 2)}, ${fmtNum(b.macd_dea, 2)}) · RSI14 ${fmtNum(b.rsi14, 1)}</div>
          ${flowLine}
        `;
      }

      this.tooltip.innerHTML = html;
      this.tooltip.classList.remove("hidden");
      const tw = this.tooltip.offsetWidth;
      const th = this.tooltip.offsetHeight;
      const left = mx + 14 + tw > width ? Math.max(8, mx - tw - 14) : mx + 14;
      const top = my + 14 + th > height ? Math.max(8, height - th - 8) : Math.max(8, my - 10);
      this.tooltip.style.left = `${left}px`;
      this.tooltip.style.top = `${top}px`;
    }

    draw() {
      const W = this.stage.clientWidth;
      const H = this.stage.clientHeight;
      if (W <= 10 || H <= 10) return;
      const dpr = window.devicePixelRatio || 1;
      const targetW = Math.floor(W * dpr);
      const targetH = Math.floor(H * dpr);
      if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
        this.canvas.width = targetW;
        this.canvas.height = targetH;
      }
      const ctx = this.canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);

      if (this.mode === "intraday") {
        this._drawIntraday(ctx, W, H);
      } else {
        this._drawKline(ctx, W, H);
      }
    }

    _drawIntraday(ctx, W, H) {
      const pts = (this.intradayData && this.intradayData.points) || [];
      if (!pts.length) {
        ctx.fillStyle = "#9ca3af";
        ctx.font = "13px sans-serif";
        ctx.fillText("暂无分时数据", W / 2 - 42, H / 2);
        return;
      }

      const padL = 14;
      const padR = 66;
      const padT = 20;
      const padB = 24;
      const plotW = W - padL - padR;
      const topH = Math.floor((H - padT - padB - 22) * 0.68);
      const botTop = padT + topH + 22;
      const botH = H - botTop - padB;

      const xFor = (i) =>
        pts.length === 1 ? padL + plotW / 2 : padL + (i / (pts.length - 1)) * plotW;

      const pre = this.intradayData.prev_close;
      const allPrices = [];
      pts.forEach((p) => {
        allPrices.push(p.price);
        if (p.avg_price !== null && p.avg_price !== undefined) allPrices.push(p.avg_price);
      });
      let minTop;
      let maxTop;
      if (pre && pre > 0) {
        const maxDev = Math.max(
          pre * 0.005,
          ...allPrices.map((v) => Math.abs(v - pre))
        );
        minTop = pre - maxDev * 1.1;
        maxTop = pre + maxDev * 1.1;
      } else {
        minTop = Math.min(...allPrices);
        maxTop = Math.max(...allPrices);
        const span = maxTop - minTop || 1;
        minTop -= span * 0.1;
        maxTop += span * 0.1;
      }
      const yTop = (v) => padT + topH - ((v - minTop) / (maxTop - minTop)) * topH;

      ctx.strokeStyle = "#1f2937";
      ctx.lineWidth = 1;
      ctx.font = "11px Consolas, sans-serif";
      for (let g = 0; g <= 4; g++) {
        const gy = padT + (g / 4) * topH;
        const val = maxTop - (g / 4) * (maxTop - minTop);
        ctx.beginPath();
        ctx.moveTo(padL, gy);
        ctx.lineTo(padL + plotW, gy);
        ctx.stroke();

        ctx.fillStyle = "#9ca3af";
        ctx.fillText(val.toFixed(2), padL + plotW + 6, gy + 4);
      }

      if (pre && pre > 0) {
        const py = yTop(pre);
        ctx.save();
        ctx.strokeStyle = "#64748b";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(padL, py);
        ctx.lineTo(padL + plotW, py);
        ctx.stroke();
        ctx.restore();
      }

      // Price area
      ctx.beginPath();
      pts.forEach((p, i) => {
        const x = xFor(i);
        const y = yTop(p.price);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.lineTo(xFor(pts.length - 1), padT + topH);
      ctx.lineTo(xFor(0), padT + topH);
      ctx.closePath();
      const grad = ctx.createLinearGradient(0, padT, 0, padT + topH);
      grad.addColorStop(0, "rgba(56, 189, 248, 0.25)");
      grad.addColorStop(1, "rgba(56, 189, 248, 0.01)");
      ctx.fillStyle = grad;
      ctx.fill();

      // Price line
      ctx.beginPath();
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 1.8;
      pts.forEach((p, i) => {
        const x = xFor(i);
        const y = yTop(p.price);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      // Avg VWAP line
      ctx.beginPath();
      ctx.strokeStyle = "#f59e0b";
      ctx.lineWidth = 1.2;
      pts.forEach((p, i) => {
        const x = xFor(i);
        const y = yTop(p.avg_price ?? p.price);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      // Bottom volume bars
      const maxVol = Math.max(1, ...pts.map((p) => p.volume || 0));
      const barW = Math.max(1.2, Math.min(8, (plotW / Math.max(1, pts.length)) * 0.72));
      pts.forEach((p, i) => {
        const prevP = i > 0 ? pts[i - 1].price : (pre ?? p.price);
        const h = ((p.volume || 0) / maxVol) * (botH - 4);
        ctx.fillStyle = p.price >= prevP ? "rgba(244, 63, 94, 0.82)" : "rgba(16, 185, 129, 0.82)";
        ctx.fillRect(xFor(i) - barW / 2, botTop + botH - h, barW, Math.max(1, h));
      });

      ctx.fillStyle = "#9ca3af";
      ctx.fillText(fmtVol(maxVol), padL + plotW + 6, botTop + 10);
      ctx.fillText("0", padL + plotW + 6, botTop + botH);

      const ticks = [0, Math.floor((pts.length - 1) / 2), pts.length - 1];
      const used = new Set();
      ticks.forEach((ti) => {
        if (ti < 0 || ti >= pts.length || used.has(ti)) return;
        used.add(ti);
        const tx = Math.min(padL + plotW - 44, Math.max(padL, xFor(ti) - 16));
        ctx.fillText(pts[ti].time, tx, H - 6);
      });

      ctx.fillStyle = "#cbd5e1";
      ctx.fillText(`分时走势 (${this.intradayData.trade_date || "--"}) · 蓝=现价 黄=均价`, padL + 4, padT - 5);
      ctx.fillText("成交量", padL + 4, botTop - 5);

      if (this.hoverIdx >= 0 && this.hoverIdx < pts.length) {
        const hx = xFor(this.hoverIdx);
        const hy = yTop(pts[this.hoverIdx].price);
        ctx.save();
        ctx.strokeStyle = "rgba(148, 163, 184, 0.55)";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(hx, padT);
        ctx.lineTo(hx, H - padB);
        ctx.moveTo(padL, hy);
        ctx.lineTo(padL + plotW, hy);
        ctx.stroke();
        ctx.restore();

        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        ctx.arc(hx, hy, 4, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    _drawKline(ctx, W, H) {
      if (!this.bars.length) {
        ctx.fillStyle = "#9ca3af";
        ctx.font = "13px sans-serif";
        ctx.fillText("暂无 K 线数据", W / 2 - 42, H / 2);
        return;
      }

      const slice = this.bars.slice(this.viewStart, this.viewEnd + 1);
      const padL = 14;
      const padR = 66;
      const padT = 20;
      const padB = 24;
      const plotW = W - padL - padR;
      const topH = Math.floor((H - padT - padB - 22) * 0.65);
      const botTop = padT + topH + 22;
      const botH = H - botTop - padB;

      const xFor = (i) =>
        slice.length === 1 ? padL + plotW / 2 : padL + (i / (slice.length - 1)) * plotW;

      const allTopVals = [];
      slice.forEach((b) => {
        allTopVals.push(b.high, b.low);
        if (state.showMa5 && b.ma5 !== null) allTopVals.push(b.ma5);
        if (state.showMa10 && b.ma10 !== null) allTopVals.push(b.ma10);
        if (state.showMa20 && b.ma20 !== null) allTopVals.push(b.ma20);
        if (state.showMa60 && b.ma60 !== null) allTopVals.push(b.ma60);
      });

      let minTop = Math.min(...allTopVals);
      let maxTop = Math.max(...allTopVals);
      const spanTop = maxTop - minTop || Math.max(0.5, maxTop * 0.04);
      minTop -= spanTop * 0.08;
      maxTop += spanTop * 0.08;
      const yTop = (v) => padT + topH - ((v - minTop) / (maxTop - minTop)) * topH;

      ctx.strokeStyle = "#1f2937";
      ctx.lineWidth = 1;
      ctx.font = "11px Consolas, sans-serif";
      ctx.fillStyle = "#9ca3af";
      for (let g = 0; g <= 4; g++) {
        const gy = padT + (g / 4) * topH;
        const val = maxTop - (g / 4) * (maxTop - minTop);
        ctx.beginPath();
        ctx.moveTo(padL, gy);
        ctx.lineTo(padL + plotW, gy);
        ctx.stroke();
        ctx.fillText(val.toFixed(2), padL + plotW + 6, gy + 4);
      }

      // Candlesticks
      const candleW = Math.max(2, Math.min(12, (plotW / Math.max(1, slice.length)) * 0.66));
      slice.forEach((b, i) => {
        const cx = xFor(i);
        const up = b.close >= b.open;
        const color = up ? "#f43f5e" : "#10b981";
        ctx.strokeStyle = color;
        ctx.fillStyle = color;
        ctx.lineWidth = 1.2;

        ctx.beginPath();
        ctx.moveTo(cx, yTop(b.high));
        ctx.lineTo(cx, yTop(b.low));
        ctx.stroke();

        const yOpen = yTop(b.open);
        const yClose = yTop(b.close);
        const rectTop = Math.min(yOpen, yClose);
        const rectH = Math.max(1.5, Math.abs(yClose - yOpen));
        ctx.fillRect(cx - candleW / 2, rectTop, candleW, rectH);
      });

      // MA overlays
      const maConfigs = [
        { enabled: state.showMa5, key: "ma5", color: "#f59e0b" },
        { enabled: state.showMa10, key: "ma10", color: "#38bdf8" },
        { enabled: state.showMa20, key: "ma20", color: "#c084fc" },
        { enabled: state.showMa60, key: "ma60", color: "#fb7185" },
      ];
      maConfigs.forEach((cfg) => {
        if (!cfg.enabled) return;
        ctx.beginPath();
        ctx.strokeStyle = cfg.color;
        ctx.lineWidth = 1.3;
        let started = false;
        slice.forEach((b, i) => {
          const v = b[cfg.key];
          if (v === null || v === undefined) return;
          const x = xFor(i);
          const y = yTop(v);
          if (!started) {
            ctx.moveTo(x, y);
            started = true;
          } else {
            ctx.lineTo(x, y);
          }
        });
        ctx.stroke();
      });

      // Bottom pane
      let botLabel = "成交量";
      if (state.subIndicator === "vol") {
        const maxVol = Math.max(1, ...slice.map((b) => b.volume || 0));
        slice.forEach((b, i) => {
          const h = ((b.volume || 0) / maxVol) * (botH - 4);
          ctx.fillStyle =
            b.close >= b.open ? "rgba(244, 63, 94, 0.8)" : "rgba(16, 185, 129, 0.8)";
          ctx.fillRect(xFor(i) - candleW / 2, botTop + botH - h, candleW, Math.max(1, h));
        });
        ctx.fillStyle = "#9ca3af";
        ctx.fillText(fmtVol(maxVol), padL + plotW + 6, botTop + 10);
        ctx.fillText("0", padL + plotW + 6, botTop + botH);
      } else if (state.subIndicator === "macd") {
        botLabel = "MACD(12,26,9) · 蓝=DIF 黄=DEA";
        const vals = [];
        slice.forEach((b) => vals.push(b.macd_dif || 0, b.macd_dea || 0, b.macd_hist || 0));
        const maxAbs = Math.max(0.01, ...vals.map((v) => Math.abs(v)));
        const zeroY = botTop + botH / 2;

        ctx.strokeStyle = "#2b384e";
        ctx.beginPath();
        ctx.moveTo(padL, zeroY);
        ctx.lineTo(padL + plotW, zeroY);
        ctx.stroke();

        slice.forEach((b, i) => {
          const hVal = b.macd_hist || 0;
          const barH = (Math.abs(hVal) / maxAbs) * (botH / 2 - 2);
          ctx.fillStyle = hVal >= 0 ? "rgba(244, 63, 94, 0.78)" : "rgba(16, 185, 129, 0.78)";
          if (hVal >= 0) ctx.fillRect(xFor(i) - candleW / 2, zeroY - barH, candleW, Math.max(1, barH));
          else ctx.fillRect(xFor(i) - candleW / 2, zeroY, candleW, Math.max(1, barH));
        });

        [
          { key: "macd_dif", color: "#38bdf8" },
          { key: "macd_dea", color: "#f59e0b" },
        ].forEach((lineCfg) => {
          ctx.beginPath();
          ctx.strokeStyle = lineCfg.color;
          ctx.lineWidth = 1.3;
          slice.forEach((b, i) => {
            const v = b[lineCfg.key] || 0;
            const y = zeroY - (v / maxAbs) * (botH / 2 - 2);
            if (i === 0) ctx.moveTo(xFor(i), y);
            else ctx.lineTo(xFor(i), y);
          });
          ctx.stroke();
        });

        ctx.fillStyle = "#9ca3af";
        ctx.fillText(`+${maxAbs.toFixed(2)}`, padL + plotW + 6, botTop + 10);
        ctx.fillText("0", padL + plotW + 6, zeroY + 4);
        ctx.fillText(`-${maxAbs.toFixed(2)}`, padL + plotW + 6, botTop + botH);
      } else if (state.subIndicator === "flow") {
        botLabel = "主力/散户净流 · 柱=主力 蓝线=散户";
        const flowItems = slice.map((b, i) =>
          getFlowForBar(b.date, this.viewStart + i === this.bars.length - 1)
        );
        const vals = [];
        flowItems.forEach((f) => {
          if (!f) return;
          if (f.main_net_wan !== null && f.main_net_wan !== undefined) vals.push(f.main_net_wan);
          if (f.retail_net_wan !== null && f.retail_net_wan !== undefined) vals.push(f.retail_net_wan);
        });
        if (!vals.length) {
          ctx.fillStyle = "#9ca3af";
          ctx.fillText("暂无对应区间主力/散户资金流向", padL + plotW / 2 - 96, botTop + botH / 2 + 4);
        } else {
          const maxAbs = Math.max(1, ...vals.map((v) => Math.abs(v)));
          const zeroY = botTop + botH / 2;

          ctx.strokeStyle = "#2b384e";
          ctx.beginPath();
          ctx.moveTo(padL, zeroY);
          ctx.lineTo(padL + plotW, zeroY);
          ctx.stroke();

          flowItems.forEach((f, i) => {
            if (!f || f.main_net_wan === null || f.main_net_wan === undefined) return;
            const v = f.main_net_wan;
            const barH = (Math.abs(v) / maxAbs) * (botH / 2 - 3);
            ctx.fillStyle = v >= 0 ? "rgba(244, 63, 94, 0.78)" : "rgba(16, 185, 129, 0.78)";
            if (v >= 0) ctx.fillRect(xFor(i) - candleW / 2, zeroY - barH, candleW, Math.max(1, barH));
            else ctx.fillRect(xFor(i) - candleW / 2, zeroY, candleW, Math.max(1, barH));
          });

          ctx.beginPath();
          ctx.strokeStyle = "#38bdf8";
          ctx.lineWidth = 1.4;
          let started = false;
          flowItems.forEach((f, i) => {
            if (!f || f.retail_net_wan === null || f.retail_net_wan === undefined) {
              started = false;
              return;
            }
            const x = xFor(i);
            const y = zeroY - (f.retail_net_wan / maxAbs) * (botH / 2 - 3);
            if (!started) {
              ctx.moveTo(x, y);
              started = true;
            } else {
              ctx.lineTo(x, y);
            }
          });
          ctx.stroke();

          ctx.fillStyle = "#9ca3af";
          ctx.fillText(`+${fmtFlowWan(maxAbs)}`, padL + plotW + 6, botTop + 10);
          ctx.fillText("0", padL + plotW + 6, zeroY + 4);
          ctx.fillText(`-${fmtFlowWan(maxAbs)}`, padL + plotW + 6, botTop + botH);
        }
      } else {
        botLabel = "RSI(14)";
        const yRsi = (v) => botTop + botH - (v / 100) * botH;
        [30, 70].forEach((lvl) => {
          const gy = yRsi(lvl);
          ctx.save();
          ctx.strokeStyle = "#334155";
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(padL, gy);
          ctx.lineTo(padL + plotW, gy);
          ctx.stroke();
          ctx.restore();
          ctx.fillStyle = "#9ca3af";
          ctx.fillText(String(lvl), padL + plotW + 6, gy + 4);
        });

        ctx.beginPath();
        ctx.strokeStyle = "#c084fc";
        ctx.lineWidth = 1.5;
        let started = false;
        slice.forEach((b, i) => {
          if (b.rsi14 === null || b.rsi14 === undefined) return;
          const x = xFor(i);
          const y = yRsi(b.rsi14);
          if (!started) {
            ctx.moveTo(x, y);
            started = true;
          } else {
            ctx.lineTo(x, y);
          }
        });
        ctx.stroke();
      }

      // Date ticks
      ctx.fillStyle = "#9ca3af";
      const ticks = [0, Math.floor((slice.length - 1) / 2), slice.length - 1];
      const used = new Set();
      ticks.forEach((ti) => {
        if (ti < 0 || ti >= slice.length || used.has(ti)) return;
        used.add(ti);
        const tx = Math.min(padL + plotW - 72, Math.max(padL, xFor(ti) - 32));
        ctx.fillText(slice[ti].date, tx, H - 6);
      });

      ctx.fillStyle = "#cbd5e1";
      const periodName =
        state.chartMode === "week" ? "周K" : state.chartMode === "month" ? "月K" : "日K";
      ctx.fillText(`${periodName} (${state.adjust.toUpperCase()})`, padL + 4, padT - 5);
      ctx.fillText(botLabel, padL + 4, botTop - 5);

      if (this.hoverIdx >= this.viewStart && this.hoverIdx <= this.viewEnd) {
        const li = this.hoverIdx - this.viewStart;
        const hx = xFor(li);
        const hy = yTop(slice[li].close);
        ctx.save();
        ctx.strokeStyle = "rgba(148, 163, 184, 0.55)";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(hx, padT);
        ctx.lineTo(hx, H - padB);
        ctx.moveTo(padL, hy);
        ctx.lineTo(padL + plotW, hy);
        ctx.stroke();
        ctx.restore();
      }
    }
  }

  class FundFlowChartController {
    constructor(canvas, stage, tooltip) {
      this.canvas = canvas;
      this.stage = stage;
      this.tooltip = tooltip;
      this.series = [];
      this.hoverIdx = -1;
      this._bindEvents();
    }

    setData(history, today) {
      const list = (history || []).map((r) => ({ ...r }));
      if (today && today.date && today.main && today.main.net_wan !== null && today.main.net_wan !== undefined) {
        const liveRow = {
          date: today.date,
          close: state.quote ? state.quote.price : null,
          pct_change: state.quote ? state.quote.pct_change : null,
          total_amount_wan: today.total_amount_wan ?? null,
          main_buy_wan: today.main.buy_wan ?? null,
          main_sell_wan: today.main.sell_wan ?? null,
          main_net_wan: today.main.net_wan ?? null,
          main_net_pct: today.main.net_pct ?? null,
          retail_buy_wan: today.retail ? today.retail.buy_wan ?? null : null,
          retail_sell_wan: today.retail ? today.retail.sell_wan ?? null : null,
          retail_net_wan: today.retail ? today.retail.net_wan ?? null : null,
          retail_net_pct: today.retail ? today.retail.net_pct ?? null : null,
          super_large_net_wan: today.tiers?.super_large?.net_wan ?? null,
          large_net_wan: today.tiers?.large?.net_wan ?? null,
          medium_net_wan: today.tiers?.medium?.net_wan ?? null,
          small_net_wan: today.tiers?.small?.net_wan ?? null,
        };
        if (!list.length || today.date > list[list.length - 1].date) {
          list.push(liveRow);
        } else if (today.date === list[list.length - 1].date) {
          list[list.length - 1] = { ...list[list.length - 1], ...liveRow };
        }
      }

      let cumMain = 0;
      let cumRetail = 0;
      this.series = list.map((row) => {
        if (row.main_net_wan !== null && row.main_net_wan !== undefined) {
          cumMain += Number(row.main_net_wan);
        }
        if (row.retail_net_wan !== null && row.retail_net_wan !== undefined) {
          cumRetail += Number(row.retail_net_wan);
        }
        return {
          ...row,
          cum_main_wan: Number(cumMain.toFixed(2)),
          cum_retail_wan: Number(cumRetail.toFixed(2)),
        };
      });
      this.hoverIdx = -1;
      this.tooltip.classList.add("hidden");
      this.draw();
    }

    _bindEvents() {
      this.canvas.addEventListener("mousemove", (e) => {
        if (!this.series.length) return;
        const rect = this.canvas.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;
        const padL = 14;
        const padR = 72;
        const plotW = rect.width - padL - padR;
        if (x < padL || x > rect.width - padR || plotW <= 0) {
          this.hoverIdx = -1;
          this.tooltip.classList.add("hidden");
          this.draw();
          return;
        }
        const rel = (x - padL) / plotW;
        this.hoverIdx = Math.max(
          0,
          Math.min(this.series.length - 1, Math.round(rel * Math.max(1, this.series.length - 1)))
        );
        this._showTooltip(x, y, rect.width, rect.height);
        this.draw();
      });

      this.canvas.addEventListener("mouseleave", () => {
        this.hoverIdx = -1;
        this.tooltip.classList.add("hidden");
        this.draw();
      });

      window.addEventListener("resize", () => this.draw());
    }

    _showTooltip(mx, my, width, height) {
      const r = this.series[this.hoverIdx];
      if (!r) return;
      const closeStr =
        r.close !== null && r.close !== undefined
          ? ` · 收 ${fmtNum(r.close, 2)} (${r.pct_change === null || r.pct_change === undefined ? "--" : fmtNum(r.pct_change, 2, true) + "%"})`
          : "";
      const mainBs =
        r.main_buy_wan !== null && r.main_sell_wan !== null
          ? ` · 买 ${fmtFlowWan(r.main_buy_wan)} / 卖 ${fmtFlowWan(r.main_sell_wan)}`
          : "";
      const retailBs =
        r.retail_buy_wan !== null && r.retail_sell_wan !== null
          ? ` · 买 ${fmtFlowWan(r.retail_buy_wan)} / 卖 ${fmtFlowWan(r.retail_sell_wan)}`
          : "";
      const cumLine =
        state.ffChartMode === "cum"
          ? `<div>累计净流：主力 <span class="${clsSign(r.cum_main_wan)}"><strong>${fmtFlowWan(r.cum_main_wan, true)}</strong></span> · 散户 <span class="${clsSign(r.cum_retail_wan)}"><strong>${fmtFlowWan(r.cum_retail_wan, true)}</strong></span></div>`
          : "";
      const tierLine =
        r.super_large_net_wan !== null && r.super_large_net_wan !== undefined
          ? `<div class="muted-text">超大 ${fmtFlowWan(r.super_large_net_wan, true)} · 大 ${fmtFlowWan(r.large_net_wan, true)} · 中 ${fmtFlowWan(r.medium_net_wan, true)} · 小 ${fmtFlowWan(r.small_net_wan, true)}</div>`
          : "";

      this.tooltip.innerHTML = `
        <div><strong>${escapeHtml(r.date)}</strong>${closeStr}</div>
        <div>主力净流：<span class="${clsSign(r.main_net_wan)}"><strong>${fmtFlowWan(r.main_net_wan, true)}</strong></span> (${r.main_net_pct === null || r.main_net_pct === undefined ? "--" : fmtNum(r.main_net_pct, 2, true) + "%"})${mainBs}</div>
        <div>散户净流：<span class="${clsSign(r.retail_net_wan)}"><strong>${fmtFlowWan(r.retail_net_wan, true)}</strong></span> (${r.retail_net_pct === null || r.retail_net_pct === undefined ? "--" : fmtNum(r.retail_net_pct, 2, true) + "%"})${retailBs}</div>
        ${cumLine}
        ${tierLine}
      `;
      this.tooltip.classList.remove("hidden");
      const tw = this.tooltip.offsetWidth;
      const th = this.tooltip.offsetHeight;
      const left = mx + 14 + tw > width ? Math.max(8, mx - tw - 14) : mx + 14;
      const top = my + 14 + th > height ? Math.max(8, height - th - 8) : Math.max(8, my - 10);
      this.tooltip.style.left = `${left}px`;
      this.tooltip.style.top = `${top}px`;
    }

    draw() {
      const W = this.stage.clientWidth;
      const H = this.stage.clientHeight;
      if (W <= 10 || H <= 10) return;
      const dpr = window.devicePixelRatio || 1;
      const targetW = Math.floor(W * dpr);
      const targetH = Math.floor(H * dpr);
      if (this.canvas.width !== targetW || this.canvas.height !== targetH) {
        this.canvas.width = targetW;
        this.canvas.height = targetH;
      }
      const ctx = this.canvas.getContext("2d");
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, W, H);

      if (!this.series.length) {
        ctx.fillStyle = "#9ca3af";
        ctx.font = "13px sans-serif";
        ctx.fillText("暂无多日主力/散户历史资金流向数据", W / 2 - 115, H / 2);
        return;
      }

      const padL = 14;
      const padR = 72;
      const padT = 22;
      const padB = 24;
      const plotW = W - padL - padR;
      const plotH = H - padT - padB;
      const n = this.series.length;

      const slotW = plotW / Math.max(1, n);
      const xFor = (i) =>
        n === 1 ? padL + plotW / 2 : padL + slotW * 0.5 + (i / (n - 1)) * (plotW - slotW);

      const vals = [];
      this.series.forEach((r) => {
        if (state.ffChartMode === "cum") {
          vals.push(r.cum_main_wan, r.cum_retail_wan);
        } else {
          if (r.main_net_wan !== null && r.main_net_wan !== undefined) vals.push(r.main_net_wan);
          if (r.retail_net_wan !== null && r.retail_net_wan !== undefined) vals.push(r.retail_net_wan);
        }
      });

      const maxAbs = Math.max(1, ...vals.map((v) => Math.abs(v || 0))) * 1.1;
      const zeroY = padT + plotH / 2;
      const yFor = (v) => zeroY - (v / maxAbs) * (plotH / 2 - 4);

      ctx.strokeStyle = "#1f2937";
      ctx.lineWidth = 1;
      ctx.font = "11px Consolas, sans-serif";
      [maxAbs, maxAbs / 2, 0, -maxAbs / 2, -maxAbs].forEach((val) => {
        const gy = yFor(val);
        ctx.beginPath();
        ctx.moveTo(padL, gy);
        ctx.lineTo(padL + plotW, gy);
        ctx.stroke();
        ctx.fillStyle = "#9ca3af";
        const lbl = val === 0 ? "0" : fmtFlowWan(val, val > 0);
        ctx.fillText(lbl, padL + plotW + 6, gy + 4);
      });

      ctx.strokeStyle = "#334155";
      ctx.beginPath();
      ctx.moveTo(padL, zeroY);
      ctx.lineTo(padL + plotW, zeroY);
      ctx.stroke();

      if (state.ffChartMode === "cum") {
        // Cumulative area fill for main force
        ctx.beginPath();
        this.series.forEach((r, i) => {
          const x = xFor(i);
          const y = yFor(r.cum_main_wan);
          if (i === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.lineTo(xFor(n - 1), zeroY);
        ctx.lineTo(xFor(0), zeroY);
        ctx.closePath();
        ctx.fillStyle = "rgba(244, 63, 94, 0.14)";
        ctx.fill();

        [
          { key: "cum_main_wan", color: "#f43f5e" },
          { key: "cum_retail_wan", color: "#38bdf8" },
        ].forEach((cfg) => {
          ctx.beginPath();
          ctx.strokeStyle = cfg.color;
          ctx.lineWidth = 1.9;
          this.series.forEach((r, i) => {
            const x = xFor(i);
            const y = yFor(r[cfg.key]);
            if (i === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
          });
          ctx.stroke();
        });

        ctx.fillStyle = "#cbd5e1";
        ctx.fillText("累计净流入(万) · 红线=主力 蓝线=散户", padL + 4, padT - 6);
      } else {
        const barW = Math.max(2, Math.min(11, slotW * 0.34));
        this.series.forEach((r, i) => {
          const cx = xFor(i);
          const mv = r.main_net_wan || 0;
          const rv = r.retail_net_wan || 0;

          const my = yFor(mv);
          ctx.fillStyle = mv >= 0 ? "rgba(244, 63, 94, 0.88)" : "rgba(16, 185, 129, 0.88)";
          if (mv >= 0) ctx.fillRect(cx - barW - 0.5, my, barW, Math.max(1, zeroY - my));
          else ctx.fillRect(cx - barW - 0.5, zeroY, barW, Math.max(1, my - zeroY));

          const ry = yFor(rv);
          ctx.fillStyle = rv >= 0 ? "rgba(245, 158, 11, 0.82)" : "rgba(56, 189, 248, 0.82)";
          if (rv >= 0) ctx.fillRect(cx + 0.5, ry, barW, Math.max(1, zeroY - ry));
          else ctx.fillRect(cx + 0.5, zeroY, barW, Math.max(1, ry - zeroY));
        });

        ctx.fillStyle = "#cbd5e1";
        ctx.fillText("每日净流入(万) · 左柱=主力(红入/绿出) 右柱=散户(橙入/蓝出)", padL + 4, padT - 6);
      }

      // Date ticks
      ctx.fillStyle = "#9ca3af";
      const ticks = [0, Math.floor((n - 1) / 2), n - 1];
      const used = new Set();
      ticks.forEach((ti) => {
        if (ti < 0 || ti >= n || used.has(ti)) return;
        used.add(ti);
        const tx = Math.min(padL + plotW - 72, Math.max(padL, xFor(ti) - 32));
        ctx.fillText(this.series[ti].date, tx, H - 6);
      });

      if (this.hoverIdx >= 0 && this.hoverIdx < n) {
        const hx = xFor(this.hoverIdx);
        ctx.save();
        ctx.strokeStyle = "rgba(148, 163, 184, 0.55)";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(hx, padT);
        ctx.lineTo(hx, H - padB);
        ctx.stroke();
        ctx.restore();
      }
    }
  }

  const chart = new StockChartController(els.stockCanvas, els.stockCanvasStage, els.stockTooltip);
  const ffChart = new FundFlowChartController(
    els.fundFlowCanvas,
    els.fundFlowStage,
    els.fundFlowTooltip
  );

  function renderQuote(q) {
    state.quote = q;
    els.qMarketTag.textContent = q.market_label || "--";
    els.qTitle.textContent = `${q.name || "--"} (${q.code || "--"})`;
    els.qSubName.textContent = q.english_name || q.industry || "";
    const staleTag = q.stale ? " · 离线缓存" : q.cached ? " · 本地缓存" : "";
    els.qMeta.textContent = `代码标识: ${q.symbol} · 更新时间: ${q.timestamp || "--"} · 数据源: ${q.source || "--"}${staleTag}`;

    const signCls = clsSign(q.change);
    els.qPrice.textContent = fmtNum(q.price, 2);
    els.qPrice.className = `hero-price ${signCls}`;
    els.qChange.textContent = fmtNum(q.change, 2, true);
    els.qChange.className = `hero-delta ${signCls}`;
    els.qPct.textContent = q.pct_change === null ? "--" : `${fmtNum(q.pct_change, 2, true)}%`;
    els.qPct.className = `hero-delta ${signCls}`;
    els.qCurrency.textContent = q.currency || "CNY";

    els.qOpen.textContent = fmtNum(q.open, 2);
    els.qPrevClose.textContent = fmtNum(q.prev_close, 2);
    els.qHigh.textContent = fmtNum(q.high, 2);
    els.qLow.textContent = fmtNum(q.low, 2);
    els.qLimitUp.textContent = q.limit_up === null ? "--" : fmtNum(q.limit_up, 2);
    els.qLimitDown.textContent = q.limit_down === null ? "--" : fmtNum(q.limit_down, 2);

    const inWatch = Boolean(q.in_watchlist);
    els.watchlistToggleBtn.textContent = inWatch ? "★ 已加自选" : "☆ 加自选";
    els.watchlistToggleBtn.classList.toggle("active-star", inWatch);

    els.mVolume.textContent = fmtVol(q.volume, q.volume_unit || "");
    els.mAmount.textContent = fmtAmountWan(q.amount_wan);
    els.mTurnover.textContent = q.turnover_rate === null ? "--" : `${fmtNum(q.turnover_rate, 2)}%`;
    els.mAmplitude.textContent = q.amplitude === null ? "--" : `${fmtNum(q.amplitude, 2)}%`;
    els.mVolRatio.textContent = fmtNum(q.vol_ratio, 2);
    els.mPe.textContent = fmtNum(q.pe_ttm, 2);
    els.mPb.textContent = fmtNum(q.pb, 2);
    els.mTotalMv.textContent = q.total_mv_yi === null ? "--" : `${fmtNum(q.total_mv_yi, 2)} 亿`;
    els.mCircMv.textContent = q.circ_mv_yi === null ? "--" : `${fmtNum(q.circ_mv_yi, 2)} 亿`;

    if (q.low_52w !== null && q.high_52w !== null) {
      els.mRange52w.textContent = `${fmtNum(q.low_52w, 2)} ~ ${fmtNum(q.high_52w, 2)}`;
    } else if (state.kline && state.kline.summary && state.kline.summary.low_52w !== null) {
      const s = state.kline.summary;
      els.mRange52w.textContent = `${fmtNum(s.low_52w, 2)} ~ ${fmtNum(s.high_52w, 2)}`;
    } else {
      els.mRange52w.textContent = "--";
    }

    if (q.etf_shares_summary) {
      const es = q.etf_shares_summary;
      els.etfShareCard.classList.remove("hidden");
      els.etfShareMeta.textContent = `本地数据库最新交易日: ${es.latest_date}`;
      els.etfShareValue.textContent = `${fmtNum(es.latest_shares_yi, 3)} 亿份`;
      els.etfShareDiff.textContent =
        es.diff_1d_wan === null
          ? "--"
          : `${fmtNum(es.diff_1d_wan, 2, true)} 万份 (${fmtNum(es.pct_1d, 2, true)}%)`;
      els.etfShareDiff.className = clsSign(es.diff_1d_wan);
      els.etfShareStreak.textContent = es.streak === 0 ? "持平" : `${es.streak > 0 ? "连增 +" : "连减 "}${es.streak} 日`;
      els.etfShareStreak.className = clsSign(es.streak);
      els.etfShareScale.textContent =
        es.nav !== null ? `${fmtNum(es.nav, 4)} / ${fmtNum(es.scale_yi, 2)} 亿` : "--";
    } else {
      els.etfShareCard.classList.add("hidden");
    }

    if (q.stale) {
      showBanner(`当前无法连接实时行情源，已自动展示 ${q.timestamp || "最近"} 的本地缓存数据。`, false);
    } else {
      showBanner("");
    }

    renderSidePanel();
  }

  function renderSidePanel() {
    const q = state.quote;
    if (!q) return;

    const asks = q.asks || [];
    const bids = q.bids || [];
    if (asks.length || bids.length) {
      els.sideInfoTitle.textContent = "五档盘口与内外盘";
      const allVols = [...asks, ...bids].map((x) => x.volume || 0);
      const maxVol = Math.max(1, ...allVols);

      const askRows = [...asks]
        .reverse()
        .map((r) => {
          const w = Math.max(4, ((r.volume || 0) / maxVol) * 100);
          return `
            <div class="book-row">
              <div class="book-bar ask" style="width:${w.toFixed(1)}%"></div>
              <span class="muted-text">卖${r.level}</span>
              <span class="neg">${fmtNum(r.price, 2)}</span>
              <span style="text-align:right">${fmtNum(r.volume, 0)}</span>
            </div>
          `;
        })
        .join("");

      const bidRows = bids
        .map((r) => {
          const w = Math.max(4, ((r.volume || 0) / maxVol) * 100);
          return `
            <div class="book-row">
              <div class="book-bar bid" style="width:${w.toFixed(1)}%"></div>
              <span class="muted-text">买${r.level}</span>
              <span class="pos">${fmtNum(r.price, 2)}</span>
              <span style="text-align:right">${fmtNum(r.volume, 0)}</span>
            </div>
          `;
        })
        .join("");

      const outV = q.outer_vol || 0;
      const inV = q.inner_vol || 0;
      const tot = Math.max(1, outV + inV);
      const outPct = (outV / tot) * 100;
      const inPct = (inV / tot) * 100;

      els.sideInfoBody.innerHTML = `
        <div class="book-section">${askRows || '<div class="muted-text">暂无卖盘</div>'}</div>
        <div class="book-divider"></div>
        <div class="book-section">${bidRows || '<div class="muted-text">暂无买盘</div>'}</div>
        <div class="oi-summary">
          <div class="muted-text">主动买(外盘) vs 主动卖(内盘)</div>
          <div class="oi-bar">
            <span class="oi-outer" style="width:${outPct.toFixed(1)}%"></span>
            <span class="oi-inner" style="width:${inPct.toFixed(1)}%"></span>
          </div>
          <div class="oi-labels">
            <span class="pos">外盘 ${fmtVol(q.outer_vol)}</span>
            <span class="neg">内盘 ${fmtVol(q.inner_vol)}</span>
          </div>
        </div>
      `;
      return;
    }

    els.sideInfoTitle.textContent = "区间统计与 52 周分位";
    const s = (state.kline && state.kline.summary) || {};
    const low52 = q.low_52w ?? s.low_52w;
    const high52 = q.high_52w ?? s.high_52w;
    let pct52 = s.percentile_52w;
    if (pct52 === undefined || pct52 === null) {
      if (low52 !== null && high52 !== null && high52 > low52 && q.price !== null) {
        pct52 = Math.max(0, Math.min(100, ((q.price - low52) / (high52 - low52)) * 100));
      }
    }

    els.sideInfoBody.innerHTML = `
      <div class="range-stat-list">
        <div class="range-stat-row">
          <span class="muted-text">K线区间</span>
          <strong>${escapeHtml(s.first_date || "--")} ~ ${escapeHtml(s.latest_date || "--")}</strong>
        </div>
        <div class="range-stat-row">
          <span class="muted-text">区间涨跌幅</span>
          <strong class="${clsSign(s.period_return_pct)}">${s.period_return_pct === null || s.period_return_pct === undefined ? "--" : fmtNum(s.period_return_pct, 2, true) + "%"}</strong>
        </div>
        <div class="range-stat-row">
          <span class="muted-text">区间最高 / 最低</span>
          <strong>${fmtNum(s.period_high, 2)} / ${fmtNum(s.period_low, 2)}</strong>
        </div>
        <div class="range-stat-row">
          <span class="muted-text">日均成交量</span>
          <strong>${fmtVol(s.avg_volume)}</strong>
        </div>
        <div class="range-stat-row" style="flex-direction:column; align-items:stretch;">
          <div style="display:flex; justify-content:space-between;">
            <span class="muted-text">52周价格分位</span>
            <strong>${pct52 === null || pct52 === undefined ? "--" : fmtNum(pct52, 1) + "%"}</strong>
          </div>
          <div class="pct-track">
            <div class="pct-fill" style="width:${Math.max(0, Math.min(100, pct52 || 0)).toFixed(1)}%"></div>
          </div>
          <div style="display:flex; justify-content:space-between; font-size:11px; margin-top:4px;" class="muted-text">
            <span>低 ${fmtNum(low52, 2)}</span>
            <span>高 ${fmtNum(high52, 2)}</span>
          </div>
        </div>
      </div>
    `;
  }

  function renderKlineTable(kline) {
    const bars = (kline && kline.bars) || [];
    const s = (kline && kline.summary) || {};
    els.klineSummaryMeta.textContent = bars.length
      ? `${s.first_date} ~ ${s.latest_date} · 共 ${s.count} 根 · 区间涨跌 ${fmtNum(s.period_return_pct, 2, true)}%`
      : "暂无数据";

    const recent = bars.slice(-30).reverse();
    if (!recent.length) {
      els.klineTbody.innerHTML = '<tr><td colspan="13" class="muted-text">暂无历史交易明细</td></tr>';
      return;
    }

    els.klineTbody.innerHTML = recent
      .map((b, idx) => {
        const cls = clsSign(b.pct_change);
        const flow = getFlowForBar(b.date, idx === 0);
        const mNet = flow ? flow.main_net_wan : null;
        const rNet = flow ? flow.retail_net_wan : null;
        return `
          <tr>
            <td>${escapeHtml(b.date)}</td>
            <td class="num">${fmtNum(b.open, 2)}</td>
            <td class="num ${cls}">${fmtNum(b.close, 2)}</td>
            <td class="num">${fmtNum(b.high, 2)}</td>
            <td class="num">${fmtNum(b.low, 2)}</td>
            <td class="num ${cls}">${b.pct_change === null ? "--" : fmtNum(b.pct_change, 2, true) + "%"}</td>
            <td class="num">${b.amplitude === null ? "--" : fmtNum(b.amplitude, 2) + "%"}</td>
            <td class="num">${fmtVol(b.volume)}</td>
            <td class="num ${clsSign(mNet)}">${fmtFlowWan(mNet, true)}</td>
            <td class="num ${clsSign(rNet)}">${fmtFlowWan(rNet, true)}</td>
            <td class="num">${fmtNum(b.ma5, 2)}</td>
            <td class="num">${fmtNum(b.ma20, 2)}</td>
            <td class="num">${fmtNum(b.rsi14, 1)}</td>
          </tr>
        `;
      })
      .join("");
  }

  function buildFlowMap(ff) {
    const map = new Map();
    if (!ff || !ff.available) return map;
    (ff.history || []).forEach((row) => {
      if (row && row.date) map.set(row.date, { ...row });
    });
    const t = ff.today;
    if (t && t.date && t.main && t.main.net_wan !== null && t.main.net_wan !== undefined) {
      const existing = map.get(t.date) || {};
      map.set(t.date, {
        ...existing,
        date: t.date,
        main_buy_wan: t.main.buy_wan ?? existing.main_buy_wan ?? null,
        main_sell_wan: t.main.sell_wan ?? existing.main_sell_wan ?? null,
        main_net_wan: t.main.net_wan ?? existing.main_net_wan ?? null,
        main_net_pct: t.main.net_pct ?? existing.main_net_pct ?? null,
        retail_buy_wan: t.retail ? t.retail.buy_wan ?? existing.retail_buy_wan ?? null : null,
        retail_sell_wan: t.retail ? t.retail.sell_wan ?? existing.retail_sell_wan ?? null : null,
        retail_net_wan: t.retail ? t.retail.net_wan ?? existing.retail_net_wan ?? null : null,
        retail_net_pct: t.retail ? t.retail.net_pct ?? existing.retail_net_pct ?? null : null,
      });
    }
    return map;
  }

  function setActorCard(prefix, actor) {
    const netEl = els[`ff${prefix}Net`];
    const netPctEl = els[`ff${prefix}NetPct`];
    const buyEl = els[`ff${prefix}Buy`];
    const sellEl = els[`ff${prefix}Sell`];
    const buyPctEl = els[`ff${prefix}BuyPct`];
    const sellPctEl = els[`ff${prefix}SellPct`];
    const buyBar = els[`ff${prefix}BuyBar`];
    const sellBar = els[`ff${prefix}SellBar`];

    if (!actor) {
      netEl.textContent = "--";
      netEl.className = "";
      netPctEl.textContent = "--";
      netPctEl.className = "muted-text";
      buyEl.textContent = "--";
      sellEl.textContent = "--";
      buyPctEl.textContent = "--";
      sellPctEl.textContent = "--";
      buyBar.style.width = "50%";
      sellBar.style.width = "50%";
      return;
    }

    netEl.textContent = fmtFlowWan(actor.net_wan, true);
    netEl.className = clsSign(actor.net_wan);
    netPctEl.textContent =
      actor.net_pct === null || actor.net_pct === undefined
        ? "--"
        : `${fmtNum(actor.net_pct, 2, true)}%`;
    netPctEl.className = actor.net_pct === null || actor.net_pct === undefined ? "muted-text" : clsSign(actor.net_pct);

    buyEl.textContent = fmtFlowWan(actor.buy_wan);
    sellEl.textContent = fmtFlowWan(actor.sell_wan);
    buyPctEl.textContent =
      actor.buy_pct === null || actor.buy_pct === undefined ? "--" : `${fmtNum(actor.buy_pct, 1)}%`;
    sellPctEl.textContent =
      actor.sell_pct === null || actor.sell_pct === undefined ? "--" : `${fmtNum(actor.sell_pct, 1)}%`;

    let buyShare = 50;
    if (
      actor.buy_wan !== null &&
      actor.sell_wan !== null &&
      actor.buy_wan !== undefined &&
      actor.sell_wan !== undefined &&
      actor.buy_wan + actor.sell_wan > 0
    ) {
      buyShare = (actor.buy_wan / (actor.buy_wan + actor.sell_wan)) * 100;
    } else if (
      actor.buy_pct !== null &&
      actor.sell_pct !== null &&
      actor.buy_pct !== undefined &&
      actor.sell_pct !== undefined &&
      actor.buy_pct + actor.sell_pct > 0
    ) {
      buyShare = (actor.buy_pct / (actor.buy_pct + actor.sell_pct)) * 100;
    }
    buyBar.style.width = `${buyShare.toFixed(1)}%`;
    sellBar.style.width = `${(100 - buyShare).toFixed(1)}%`;
  }

  function renderFundFlow(ff) {
    if (!ff || !ff.available) {
      els.ffMeta.textContent = (ff && ff.reason) || "暂无资金流向数据";
      els.ffEmpty.textContent = (ff && ff.reason) || "暂无该标的的主力与散户买卖数据";
      els.ffEmpty.classList.remove("hidden");
      els.ffContent.classList.add("hidden");
      ffChart.setData([], null);
      return;
    }

    els.ffEmpty.classList.add("hidden");
    els.ffContent.classList.remove("hidden");

    const staleTag = ff.stale ? " · 离线缓存" : ff.cached ? " · 本地缓存" : "";
    const todayDate = ff.today && ff.today.date ? `日期: ${ff.today.date} · ` : "";
    els.ffMeta.textContent = `${todayDate}数据源: ${ff.source || "--"} · ${ff.methodology || ""}${staleTag}`;

    const today = ff.today || null;
    setActorCard("Main", today ? today.main : null);
    setActorCard("Retail", today ? today.retail : null);

    if (today && today.tiers) {
      const order = ["super_large", "large", "medium", "small"];
      const tierEntries = order.map((k) => today.tiers[k]).filter(Boolean);
      const maxAbsNet = Math.max(
        1,
        ...tierEntries.map((t) => Math.abs(t.net_wan || 0))
      );
      els.ffTiersList.innerHTML = tierEntries
        .map((t) => {
          const hasBs =
            t.buy_wan !== null &&
            t.sell_wan !== null &&
            t.buy_wan !== undefined &&
            t.sell_wan !== undefined &&
            t.buy_wan + t.sell_wan > 0;
          const buyPct = hasBs
            ? (t.buy_wan / (t.buy_wan + t.sell_wan)) * 100
            : t.net_wan >= 0
              ? Math.min(100, (Math.abs(t.net_wan || 0) / maxAbsNet) * 100)
              : 0;
          const sellPct = hasBs
            ? 100 - buyPct
            : t.net_wan < 0
              ? Math.min(100, (Math.abs(t.net_wan || 0) / maxAbsNet) * 100)
              : 0;
          const bsText = hasBs
            ? `<span>买 ${fmtFlowWan(t.buy_wan)}</span><span>卖 ${fmtFlowWan(t.sell_wan)}</span>`
            : `<span>按净流展示</span><span>--</span>`;
          const pctText =
            t.net_pct === null || t.net_pct === undefined ? "--" : `${fmtNum(t.net_pct, 2, true)}%`;
          return `
            <div class="ff-tier-row">
              <span>${escapeHtml(t.label)}</span>
              <div class="ff-tier-bar-wrap">
                <div class="ff-bar-track">
                  <span class="ff-bar-buy" style="width:${buyPct.toFixed(1)}%"></span>
                  <span class="ff-bar-sell" style="width:${sellPct.toFixed(1)}%"></span>
                </div>
                <div class="ff-tier-bs-text">${bsText}</div>
              </div>
              <strong class="${clsSign(t.net_wan)}" style="text-align:right">${fmtFlowWan(t.net_wan, true)}</strong>
              <span class="${clsSign(t.net_pct)}" style="text-align:right">${pctText}</span>
            </div>
          `;
        })
        .join("");
    } else if (today && today.pk_ratios) {
      const pk = today.pk_ratios;
      const rows = [
        { label: "大单(主力)", buy: pk.buy_large_pct, sell: pk.sell_large_pct, actor: today.main },
        { label: "小单(散户)", buy: pk.buy_small_pct, sell: pk.sell_small_pct, actor: today.retail },
      ];
      els.ffTiersList.innerHTML = rows
        .map((r) => {
          const tot = Math.max(0.01, (r.buy || 0) + (r.sell || 0));
          const bp = ((r.buy || 0) / tot) * 100;
          const sp = 100 - bp;
          return `
            <div class="ff-tier-row">
              <span>${escapeHtml(r.label)}</span>
              <div class="ff-tier-bar-wrap">
                <div class="ff-bar-track">
                  <span class="ff-bar-buy" style="width:${bp.toFixed(1)}%"></span>
                  <span class="ff-bar-sell" style="width:${sp.toFixed(1)}%"></span>
                </div>
                <div class="ff-tier-bs-text">
                  <span>买占比 ${fmtNum(r.buy, 1)}%</span>
                  <span>卖占比 ${fmtNum(r.sell, 1)}%</span>
                </div>
              </div>
              <strong class="${clsSign(r.actor?.net_wan)}" style="text-align:right">${fmtFlowWan(r.actor?.net_wan, true)}</strong>
              <span class="${clsSign(r.actor?.net_pct)}" style="text-align:right">${fmtNum(r.actor?.net_pct, 2, true)}%</span>
            </div>
          `;
        })
        .join("");
    } else {
      els.ffTiersList.innerHTML = '<div class="muted-text">暂无分档买卖拆解明细</div>';
    }

    const sum = ff.summary || {};
    els.ffSum5d.textContent = fmtFlowWan(sum.main_net_5d_wan, true);
    els.ffSum5d.className = clsSign(sum.main_net_5d_wan);
    els.ffSum10d.textContent = fmtFlowWan(sum.main_net_10d_wan, true);
    els.ffSum10d.className = clsSign(sum.main_net_10d_wan);
    els.ffSum20d.textContent = fmtFlowWan(sum.main_net_20d_wan, true);
    els.ffSum20d.className = clsSign(sum.main_net_20d_wan);
    const streak = sum.main_streak || 0;
    els.ffStreak.textContent =
      streak === 0 ? "持平" : streak > 0 ? `连入 +${streak} 日` : `连出 ${streak} 日`;
    els.ffStreak.className = clsSign(streak);

    ffChart.setData(ff.history || [], ff.today || null);
  }

  async function loadFundFlow(symbol, forceRefresh = false, seq = state.querySeq) {
    if (!symbol) return;
    try {
      const qs = new URLSearchParams({
        symbol,
        days: "30",
        refresh: forceRefresh ? "1" : "0",
      });
      const data = await apiRequest(`/api/stock/fundflow?${qs.toString()}`);
      if (seq !== state.querySeq) return;
      state.fundFlow = data;
      state.flowByDate = buildFlowMap(data);
      renderFundFlow(data);
      renderKlineTable(state.kline);
      chart.draw();
    } catch (err) {
      if (seq !== state.querySeq) return;
      state.fundFlow = null;
      state.flowByDate = new Map();
      renderFundFlow({ available: false, reason: `资金流向加载失败: ${err.message}` });
      renderKlineTable(state.kline);
      chart.draw();
    }
  }

  function renderWatchlist() {
    if (!state.watchlist.length) {
      els.watchlistBox.innerHTML = '<div class="muted-text empty-tip">暂无自选股，点击右上角 ☆ 加自选</div>';
      return;
    }
    els.watchlistBox.innerHTML = state.watchlist
      .map((item) => {
        const active = state.currentSymbol === item.symbol;
        const pctHtml =
          item.pct_change !== null && item.pct_change !== undefined
            ? `<span class="${clsSign(item.pct_change)}">${fmtNum(item.pct_change, 2, true)}%</span>`
            : "";
        const priceHtml =
          item.price !== null && item.price !== undefined ? fmtNum(item.price, 2) : "";
        return `
          <div class="sidebar-item ${active ? "active" : ""}" data-symbol="${escapeHtml(item.symbol)}">
            <div class="sidebar-item-main">
              <div class="sidebar-item-title">
                <span class="market-tag">${escapeHtml(item.market_label || item.market)}</span>
                <span>${escapeHtml(item.name || item.code)}</span>
              </div>
              <span class="sidebar-item-sub">${escapeHtml(item.code)}</span>
            </div>
            <div class="sidebar-item-right">
              <div style="text-align:right">
                <div>${priceHtml}</div>
                <div style="font-size:11px">${pctHtml}</div>
              </div>
              <button type="button" class="del-btn" data-del-symbol="${escapeHtml(item.symbol)}" title="移除自选">×</button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderHistory() {
    if (!state.history.length) {
      els.historyBox.innerHTML = '<div class="muted-text empty-tip">暂无查询记录</div>';
      return;
    }
    els.historyBox.innerHTML = state.history
      .map((item) => {
        const active = state.currentSymbol === item.symbol;
        return `
          <div class="sidebar-item ${active ? "active" : ""}" data-symbol="${escapeHtml(item.symbol)}">
            <div class="sidebar-item-main">
              <div class="sidebar-item-title">
                <span class="market-tag">${escapeHtml(item.market_label || item.market)}</span>
                <span>${escapeHtml(item.name || item.code)}</span>
              </div>
              <span class="sidebar-item-sub">${escapeHtml(item.code)}</span>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderPopular() {
    els.popularBox.innerHTML = state.popular
      .map(
        (item) =>
          `<button type="button" class="stock-chip" data-symbol="${escapeHtml(item.symbol)}">${escapeHtml(item.name)} <span class="muted-text">${escapeHtml(item.code)}</span></button>`
      )
      .join("");
  }

  function renderDropdown() {
    if (!state.suggestions.length) {
      els.searchDropdown.classList.add("hidden");
      els.searchDropdown.innerHTML = "";
      return;
    }
    els.searchDropdown.innerHTML = state.suggestions
      .map(
        (item, idx) => `
          <div class="search-item ${idx === state.activeSuggestIdx ? "active" : ""}" data-symbol="${escapeHtml(item.symbol)}">
            <div class="search-item-left">
              <span class="market-tag">${escapeHtml(item.market_label || item.market)}</span>
              <strong>${escapeHtml(item.code)}</strong>
              <span class="search-item-name">${escapeHtml(item.name)}</span>
            </div>
            <span class="muted-text">${escapeHtml(item.sec_type || "")}</span>
          </div>
        `
      )
      .join("");
    els.searchDropdown.classList.remove("hidden");
  }

  function hideDropdown() {
    state.suggestions = [];
    state.activeSuggestIdx = -1;
    els.searchDropdown.classList.add("hidden");
  }

  async function refreshSidebars(withQuotes = true) {
    try {
      const [wl, hist] = await Promise.all([
        apiRequest(`/api/watchlist?quotes=${withQuotes ? "1" : "0"}`),
        apiRequest("/api/history?limit=12"),
      ]);
      state.watchlist = wl.items || [];
      state.history = hist.items || [];
      renderWatchlist();
      renderHistory();
    } catch (_) {}
  }

  async function loadChart(forceRefresh = false) {
    if (!state.currentSymbol) return;
    const isIntraday = state.chartMode === "intraday";
    els.klineControls.classList.toggle("hidden", isIntraday);

    try {
      if (isIntraday) {
        const data = await apiRequest(
          `/api/stock/intraday?symbol=${encodeURIComponent(state.currentSymbol)}`
        );
        state.intraday = data;
        chart.setIntraday(data);
      } else {
        const qs = new URLSearchParams({
          symbol: state.currentSymbol,
          period: state.chartMode,
          adjust: state.adjust,
          count: String(state.count),
          refresh: forceRefresh ? "1" : "0",
        });
        const data = await apiRequest(`/api/stock/kline?${qs.toString()}`);
        state.kline = data;
        chart.setKline(data.bars || []);
        renderKlineTable(data);
        renderSidePanel();
        if (
          state.quote &&
          state.quote.low_52w === null &&
          data.summary &&
          data.summary.low_52w !== null
        ) {
          els.mRange52w.textContent = `${fmtNum(data.summary.low_52w, 2)} ~ ${fmtNum(data.summary.high_52w, 2)}`;
        }
      }
    } catch (err) {
      if (isIntraday) {
        chart.setIntraday({ points: [] });
      } else {
        chart.setKline([]);
      }
      showBanner(`图表加载失败: ${err.message}`, true);
    }
  }

  async function queryStock(rawSymbol, forceRefresh = false) {
    const query = (rawSymbol || "").trim();
    if (!query) return;
    hideDropdown();
    const seq = ++state.querySeq;
    try {
      const quote = await apiRequest(
        `/api/stock/quote?symbol=${encodeURIComponent(query)}&refresh=${forceRefresh ? "1" : "0"}`
      );
      if (seq !== state.querySeq) return;
      state.currentSymbol = quote.symbol;
      const url = new URL(window.location.href);
      url.searchParams.set("symbol", quote.symbol);
      window.history.replaceState(null, "", url.toString());

      renderQuote(quote);
      await Promise.all([
        loadChart(forceRefresh),
        loadFundFlow(quote.symbol, forceRefresh, seq),
        refreshSidebars(true),
      ]);
    } catch (err) {
      showBanner(`查询 "${query}" 失败: ${err.message}`, true);
    }
  }

  function exportFundFlowCsv() {
    const rows = (ffChart && ffChart.series) || [];
    if (!rows.length || !state.quote) return;
    const headers = [
      "日期", "代码", "名称", "收盘", "涨跌幅(%)",
      "主力买入(万)", "主力卖出(万)", "主力净流入(万)", "主力净占比(%)",
      "散户买入(万)", "散户卖出(万)", "散户净流入(万)", "散户净占比(%)",
      "超大单净流入(万)", "大单净流入(万)", "中单净流入(万)", "小单净流入(万)",
    ];
    const lines = [headers.join(",")];
    rows.forEach((r) => {
      lines.push(
        [
          r.date,
          state.quote.code,
          `"${(state.quote.name || "").replace(/"/g, '""')}"`,
          r.close ?? "",
          r.pct_change ?? "",
          r.main_buy_wan ?? "",
          r.main_sell_wan ?? "",
          r.main_net_wan ?? "",
          r.main_net_pct ?? "",
          r.retail_buy_wan ?? "",
          r.retail_sell_wan ?? "",
          r.retail_net_wan ?? "",
          r.retail_net_pct ?? "",
          r.super_large_net_wan ?? "",
          r.large_net_wan ?? "",
          r.medium_net_wan ?? "",
          r.small_net_wan ?? "",
        ].join(",")
      );
    });
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.quote.symbol}_fundflow.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function exportKlineCsv() {
    const bars = (state.kline && state.kline.bars) || [];
    if (!bars.length || !state.quote) return;
    const headers = [
      "日期", "代码", "名称", "开盘", "收盘", "最高", "最低",
      "涨跌幅(%)", "振幅(%)", "成交量", "MA5", "MA10", "MA20", "MA60", "RSI14",
    ];
    const lines = [headers.join(",")];
    bars.forEach((b) => {
      lines.push(
        [
          b.date,
          state.quote.code,
          `"${(state.quote.name || "").replace(/"/g, '""')}"`,
          b.open,
          b.close,
          b.high,
          b.low,
          b.pct_change ?? "",
          b.amplitude ?? "",
          b.volume,
          b.ma5 ?? "",
          b.ma10 ?? "",
          b.ma20 ?? "",
          b.ma60 ?? "",
          b.rsi14 ?? "",
        ].join(",")
      );
    });
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], {
      type: "text/csv;charset=utf-8;",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.quote.symbol}_${state.chartMode}_${state.adjust}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function bindPillGroup(container, attr, onChange) {
    container.addEventListener("click", (e) => {
      const btn = e.target.closest(".pill");
      if (!btn) return;
      container.querySelectorAll(".pill").forEach((b) => b.classList.toggle("active", b === btn));
      onChange(btn.dataset[attr]);
    });
  }

  function setupEvents() {
    let searchTimer = null;
    async function triggerSearch(kw) {
      try {
        const res = await apiRequest(`/api/search?q=${encodeURIComponent(kw)}&limit=10`);
        state.suggestions = res.items || [];
        state.activeSuggestIdx = -1;
        renderDropdown();
      } catch (_) {}
    }

    els.searchInput.addEventListener("input", () => {
      const kw = els.searchInput.value.trim();
      clearTimeout(searchTimer);
      if (!kw) {
        hideDropdown();
        return;
      }
      searchTimer = setTimeout(() => triggerSearch(kw), 180);
    });

    els.searchInput.addEventListener("focus", () => {
      const kw = els.searchInput.value.trim();
      if (kw) triggerSearch(kw);
    });

    els.searchInput.addEventListener("keydown", (e) => {
      if (!state.suggestions.length) return;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        state.activeSuggestIdx = Math.min(
          state.suggestions.length - 1,
          state.activeSuggestIdx + 1
        );
        renderDropdown();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        state.activeSuggestIdx = Math.max(-1, state.activeSuggestIdx - 1);
        renderDropdown();
      } else if (e.key === "Escape") {
        hideDropdown();
      } else if (e.key === "Enter" && state.activeSuggestIdx >= 0) {
        e.preventDefault();
        const item = state.suggestions[state.activeSuggestIdx];
        if (item) {
          els.searchInput.value = item.code;
          queryStock(item.symbol);
        }
      }
    });

    els.searchDropdown.addEventListener("click", (e) => {
      const row = e.target.closest(".search-item[data-symbol]");
      if (!row) return;
      const sym = row.dataset.symbol;
      els.searchInput.value = sym;
      queryStock(sym);
    });

    document.addEventListener("click", (e) => {
      if (!e.target.closest(".search-wrap")) {
        hideDropdown();
      }
    });

    els.searchForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = els.searchInput.value.trim();
      if (val) queryStock(val);
    });

    els.refreshBtn.addEventListener("click", () => {
      if (state.currentSymbol) queryStock(state.currentSymbol, true);
    });

    els.autoRefreshToggle.addEventListener("change", () => {
      clearInterval(state.autoRefreshTimer);
      if (els.autoRefreshToggle.checked) {
        state.autoRefreshTimer = setInterval(() => {
          if (state.currentSymbol) queryStock(state.currentSymbol, true);
        }, 10000);
      }
    });

    els.watchlistToggleBtn.addEventListener("click", async () => {
      if (!state.quote) return;
      const sym = state.quote.symbol;
      try {
        if (state.quote.in_watchlist) {
          await apiRequest(`/api/watchlist?symbol=${encodeURIComponent(sym)}`, {
            method: "DELETE",
          });
          state.quote.in_watchlist = false;
        } else {
          await apiRequest("/api/watchlist", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ symbol: sym, name: state.quote.name }),
          });
          state.quote.in_watchlist = true;
        }
        renderQuote(state.quote);
        await refreshSidebars(true);
      } catch (err) {
        showBanner(`自选股操作失败: ${err.message}`, true);
      }
    });

    els.exportCsvBtn.addEventListener("click", exportKlineCsv);
    els.exportFlowCsvBtn.addEventListener("click", exportFundFlowCsv);

    els.watchlistBox.addEventListener("click", async (e) => {
      const delBtn = e.target.closest(".del-btn[data-del-symbol]");
      if (delBtn) {
        e.stopPropagation();
        const delSym = delBtn.dataset.delSymbol;
        await apiRequest(`/api/watchlist?symbol=${encodeURIComponent(delSym)}`, {
          method: "DELETE",
        });
        if (state.quote && state.quote.symbol === delSym) {
          state.quote.in_watchlist = false;
          renderQuote(state.quote);
        }
        await refreshSidebars(true);
        return;
      }
      const item = e.target.closest(".sidebar-item[data-symbol]");
      if (item) queryStock(item.dataset.symbol);
    });

    els.historyBox.addEventListener("click", (e) => {
      const item = e.target.closest(".sidebar-item[data-symbol]");
      if (item) queryStock(item.dataset.symbol);
    });

    els.clearHistoryBtn.addEventListener("click", async () => {
      await apiRequest("/api/history", { method: "DELETE" });
      state.history = [];
      renderHistory();
    });

    els.popularBox.addEventListener("click", (e) => {
      const chip = e.target.closest(".stock-chip[data-symbol]");
      if (chip) queryStock(chip.dataset.symbol);
    });

    bindPillGroup(els.chartModePills, "mode", (v) => {
      state.chartMode = v;
      loadChart(false);
    });
    bindPillGroup(els.adjustPills, "adjust", (v) => {
      state.adjust = v;
      loadChart(false);
    });
    bindPillGroup(els.countPills, "count", (v) => {
      state.count = Number(v);
      loadChart(false);
    });
    bindPillGroup(els.subIndPills, "sub", (v) => {
      state.subIndicator = v;
      chart.draw();
    });
    bindPillGroup(els.ffChartModePills, "ffmode", (v) => {
      state.ffChartMode = v;
      ffChart.draw();
    });

    [
      [els.toggleMa5, "showMa5"],
      [els.toggleMa10, "showMa10"],
      [els.toggleMa20, "showMa20"],
      [els.toggleMa60, "showMa60"],
    ].forEach(([el, key]) => {
      el.addEventListener("change", () => {
        state[key] = el.checked;
        chart.draw();
      });
    });
  }

  async function bootstrap() {
    setupEvents();
    const [popRes, wlRes, histRes] = await Promise.all([
      apiRequest("/api/popular"),
      apiRequest("/api/watchlist?quotes=1"),
      apiRequest("/api/history?limit=12"),
    ]);
    state.popular = popRes.items || [];
    state.watchlist = wlRes.items || [];
    state.history = histRes.items || [];
    renderPopular();
    renderWatchlist();
    renderHistory();

    const params = new URLSearchParams(window.location.search);
    const initialSymbol =
      params.get("symbol") ||
      (state.watchlist.length ? state.watchlist[0].symbol : "sh600519");
    await queryStock(initialSymbol, false);
  }

  bootstrap().catch((err) => {
    showBanner(`应用初始化失败: ${err.message}`, true);
  });
})();
