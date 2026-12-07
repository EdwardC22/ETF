(function () {
  "use strict";

  const state = {
    meta: null,
    tradeDate: null,
    window: 1,
    market: "all",
    preset: "all",
    q: "",
    sort: "diff_wan",
    order: "desc",
    rankingItems: [],
    selectedEtf: { market: "1", code: "510300" },
    etfData: null,
    etfRange: "1Y",
    showMa5: true,
    showMa20: true,
    marketRange: "1Y",
    marketSeries: "total",
    marketTrendData: null,
    syncPollTimer: null,
  };

  const els = {
    tradeDateSelect: document.getElementById("tradeDateSelect"),
    mainTabs: document.getElementById("mainTabs"),
    syncBtn: document.getElementById("syncBtn"),
    syncStatusBadge: document.getElementById("syncStatusBadge"),
    windowPills: document.getElementById("windowPills"),
    marketPills: document.getElementById("marketPills"),
    presetPills: document.getElementById("presetPills"),
    searchInput: document.getElementById("searchInput"),
    tableCountInfo: document.getElementById("tableCountInfo"),
    exportCsvBtn: document.getElementById("exportCsvBtn"),
    rankingTable: document.getElementById("rankingTable"),
    rankingTbody: document.getElementById("rankingTbody"),
    etfBadge: document.getElementById("etfBadge"),
    etfTitle: document.getElementById("etfTitle"),
    etfDateRange: document.getElementById("etfDateRange"),
    etfRangePills: document.getElementById("etfRangePills"),
    toggleMa5: document.getElementById("toggleMa5"),
    toggleMa20: document.getElementById("toggleMa20"),
    etfCanvas: document.getElementById("etfCanvas"),
    etfCanvasStage: document.getElementById("etfCanvasStage"),
    etfTooltip: document.getElementById("etfTooltip"),
    marketSeriesPills: document.getElementById("marketSeriesPills"),
    marketRangePills: document.getElementById("marketRangePills"),
    marketCanvas: document.getElementById("marketCanvas"),
    marketCanvasStage: document.getElementById("marketCanvasStage"),
    marketTooltip: document.getElementById("marketTooltip"),
    topInflowBars: document.getElementById("topInflowBars"),
    topOutflowBars: document.getElementById("topOutflowBars"),
    refreshStatusBtn: document.getElementById("refreshStatusBtn"),
    dbOverviewBox: document.getElementById("dbOverviewBox"),
    syncRunsTbody: document.getElementById("syncRunsTbody"),
    logViewer: document.getElementById("logViewer"),
  };

  function fmtDate(yyyymmdd) {
    if (!yyyymmdd || yyyymmdd.length !== 8) return yyyymmdd || "--";
    return `${yyyymmdd.slice(0, 4)}-${yyyymmdd.slice(4, 6)}-${yyyymmdd.slice(6, 8)}`;
  }

  function fmtNum(v, digits = 2, signed = false) {
    if (v === null || v === undefined || Number.isNaN(v)) return "--";
    const s = Number(v).toLocaleString("zh-CN", {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    });
    if (signed && Number(v) > 0) return "+" + s;
    return s;
  }

  function clsSign(v) {
    if (v === null || v === undefined || v === 0) return "";
    return v > 0 ? "pos" : "neg";
  }

  async function apiGet(url) {
    const resp = await fetch(url);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }

  function buildSparklineSvg(values) {
    if (!values || values.length < 2) return '<span class="muted-text">--</span>';
    const w = 78;
    const h = 22;
    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min || 1;
    const pts = values.map((v, i) => {
      const x = (i / (values.length - 1)) * (w - 4) + 2;
      const y = h - 3 - ((v - min) / span) * (h - 6);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    });
    const up = values[values.length - 1] >= values[0];
    const color = up ? "#f43f5e" : "#10b981";
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}"><polyline fill="none" stroke="${color}" stroke-width="1.5" points="${pts.join(" ")}" /></svg>`;
  }

  function renderKpis(data) {
    const k = data.kpi;
    document.getElementById("kpiTotalEtfs").textContent = `${k.total_etfs} 只`;
    document.getElementById("kpiMarketSplit").textContent = `沪 ${k.sse_count} / 深 ${k.szse_count}`;
    document.getElementById("kpiTotalShares").textContent = `${fmtNum(k.total_shares_yi, 2)} 亿份`;
    document.getElementById("kpiDateSub").textContent = `统计日期 ${fmtDate(data.trade_date)}`;
    document.getElementById("kpiDiffLabel").textContent = `${data.window}日区间净申赎`;

    const diffEl = document.getElementById("kpiTotalDiff");
    diffEl.textContent = `${fmtNum(k.total_diff_yi, 2, true)} 亿份`;
    diffEl.className = `kpi-value ${clsSign(k.total_diff_yi)}`;
    document.getElementById("kpiLookbackSub").textContent = data.lookback_date
      ? `基期 ${fmtDate(data.lookback_date)}`
      : "对比前一交易日";

    document.getElementById("kpiBreadth").innerHTML =
      `<span class="pos">增 ${k.inflow_count}</span> / <span class="muted-text">平 ${k.flat_count}</span> / <span class="neg">减 ${k.outflow_count}</span>`;
    const tot = Math.max(1, k.inflow_count + k.flat_count + k.outflow_count);
    document.getElementById("barInflow").style.width = `${(k.inflow_count / tot) * 100}%`;
    document.getElementById("barFlat").style.width = `${(k.flat_count / tot) * 100}%`;
    document.getElementById("barOutflow").style.width = `${(k.outflow_count / tot) * 100}%`;

    document.getElementById("kpiStreakIn").innerHTML =
      `<span class="pos">连增≥3日 ${k.streak_in_3plus} 只</span>`;
    document.getElementById("kpiStreakOut").textContent = `连减≥3日 ${k.streak_out_3plus} 只`;
  }

  function renderRankingTable(data) {
    state.rankingItems = data.items;
    els.tableCountInfo.textContent = `显示 ${data.items.length} / 匹配 ${data.total_filtered} 只`;

    const rowsHtml = data.items
      .map((r) => {
        const isSel =
          state.selectedEtf &&
          state.selectedEtf.market === r.market &&
          state.selectedEtf.code === r.code;
        let streakHtml = '<span class="muted-text">0</span>';
        if (r.streak > 0) {
          streakHtml = `<span class="streak-badge streak-in">+${r.streak}日</span>`;
        } else if (r.streak < 0) {
          streakHtml = `<span class="streak-badge streak-out">${r.streak}日</span>`;
        }
        return `
          <tr class="${isSel ? "selected" : ""}" data-market="${r.market}" data-code="${r.code}">
            <td>
              <div class="code-cell">
                <span class="market-tag">${r.market_label}</span>
                <strong>${r.code}</strong>
                <span class="etf-name" title="${r.name}">${r.name || "--"}</span>
              </div>
            </td>
            <td class="num">${fmtNum(r.shares_yi, 2)}</td>
            <td class="num ${clsSign(r.diff_wan)}">${fmtNum(r.diff_wan, 2, true)}</td>
            <td class="num ${clsSign(r.pct_change)}">${r.pct_change === null ? "--" : fmtNum(r.pct_change, 2, true) + "%"}</td>
            <td class="num">${streakHtml}</td>
            <td class="num">${r.scale_yi === null ? "--" : fmtNum(r.scale_yi, 2)}</td>
            <td class="center">${buildSparklineSvg(r.sparkline)}</td>
          </tr>
        `;
      })
      .join("");
    els.rankingTbody.innerHTML = rowsHtml || '<tr><td colspan="7" class="center muted-text">无符合条件的数据</td></tr>';
  }

  function renderTopMovers(data) {
    function buildBars(list, isInflow) {
      if (!list || !list.length) return '<div class="muted-text">暂无数据</div>';
      const maxVal = Math.max(...list.map((x) => Math.abs(x.diff_wan))) || 1;
      return list
        .map((x) => {
          const pctWidth = Math.max(4, (Math.abs(x.diff_wan) / maxVal) * 100);
          return `
            <div class="hbar-item" data-market="${x.market}" data-code="${x.code}">
              <div class="hbar-label"><span class="market-tag">${x.market_label}</span> <strong>${x.code}</strong> ${x.name || ""}</div>
              <div class="hbar-track"><div class="${isInflow ? "hbar-fill-in" : "hbar-fill-out"}" style="width:${pctWidth.toFixed(1)}%"></div></div>
              <div class="hbar-val ${isInflow ? "pos" : "neg"}">${fmtNum(x.diff_wan, 0, true)} 万</div>
            </div>
          `;
        })
        .join("");
    }
    els.topInflowBars.innerHTML = buildBars(data.top_inflows, true);
    els.topOutflowBars.innerHTML = buildBars(data.top_outflows, false);
  }

  class DualChartController {
    constructor(canvas, stage, tooltip, config) {
      this.canvas = canvas;
      this.stage = stage;
      this.tooltip = tooltip;
      this.config = config;
      this.series = [];
      this.viewStart = 0;
      this.viewEnd = 0;
      this.hoverIdx = -1;
      this.dragging = false;
      this.dragStartX = 0;
      this.dragStartView = 0;

      this._bindEvents();
    }

    setData(series) {
      this.series = series || [];
      this.viewStart = 0;
      this.viewEnd = Math.max(0, this.series.length - 1);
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

        if (this.dragging) {
          const span = this.viewEnd - this.viewStart;
          const plotW = Math.max(100, rect.width - 78);
          const dx = e.clientX - this.dragStartX;
          const shift = Math.round((-dx / plotW) * (span + 1));
          let ns = Math.max(0, Math.min(this.series.length - 1 - span, this.dragStartView + shift));
          this.viewStart = ns;
          this.viewEnd = ns + span;
          this.draw();
          return;
        }

        const padLeft = 14;
        const padRight = 64;
        const plotW = rect.width - padLeft - padRight;
        const visibleCount = this.viewEnd - this.viewStart + 1;
        if (x < padLeft || x > rect.width - padRight || visibleCount <= 0) {
          this.hoverIdx = -1;
          this.tooltip.classList.add("hidden");
          this.draw();
          return;
        }
        const rel = (x - padLeft) / plotW;
        const localIdx = Math.max(0, Math.min(visibleCount - 1, Math.round(rel * Math.max(1, visibleCount - 1))));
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
        if (!this.series.length) return;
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
          if (this.series.length < 15) return;
          e.preventDefault();
          const span = this.viewEnd - this.viewStart + 1;
          const factor = e.deltaY > 0 ? 1.2 : 0.8;
          const newSpan = Math.max(15, Math.min(this.series.length, Math.round(span * factor)));
          const anchor = this.hoverIdx >= 0 ? this.hoverIdx : Math.floor((this.viewStart + this.viewEnd) / 2);
          const ratio = (anchor - this.viewStart) / Math.max(1, span - 1);
          let ns = Math.round(anchor - ratio * (newSpan - 1));
          ns = Math.max(0, Math.min(this.series.length - newSpan, ns));
          this.viewStart = ns;
          this.viewEnd = ns + newSpan - 1;
          this.draw();
        },
        { passive: false }
      );

      this.canvas.addEventListener("dblclick", () => {
        if (!this.series.length) return;
        this.viewStart = 0;
        this.viewEnd = this.series.length - 1;
        this.draw();
      });

      window.addEventListener("resize", () => this.draw());
    }

    _showTooltip(mx, my, width, height) {
      const item = this.series[this.hoverIdx];
      if (!item) return;
      this.tooltip.innerHTML = this.config.renderTooltip(item);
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
        ctx.fillText("暂无图表数据", W / 2 - 40, H / 2);
        return;
      }

      const slice = this.series.slice(this.viewStart, this.viewEnd + 1);
      const padL = 14;
      const padR = 64;
      const padT = 18;
      const padB = 24;
      const plotW = W - padL - padR;
      const topH = Math.floor((H - padT - padB - 20) * 0.62);
      const botTop = padT + topH + 20;
      const botH = H - botTop - padB;

      const xFor = (i) =>
        slice.length === 1 ? padL + plotW / 2 : padL + (i / (slice.length - 1)) * plotW;

      // Top pane values
      const lineVals = slice.map((d) => this.config.getLineValue(d));
      const allTopVals = [...lineVals];
      for (const extra of this.config.getExtraLines(slice)) {
        for (const v of extra.values) {
          if (v !== null && v !== undefined) allTopVals.push(v);
        }
      }
      let minTop = Math.min(...allTopVals);
      let maxTop = Math.max(...allTopVals);
      const spanTop = maxTop - minTop || Math.max(1, maxTop * 0.05);
      minTop -= spanTop * 0.08;
      maxTop += spanTop * 0.08;
      const yTop = (v) => padT + topH - ((v - minTop) / (maxTop - minTop)) * topH;

      // Grid lines top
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

      // Area fill
      ctx.beginPath();
      slice.forEach((_, i) => {
        const x = xFor(i);
        const y = yTop(lineVals[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.lineTo(xFor(slice.length - 1), padT + topH);
      ctx.lineTo(xFor(0), padT + topH);
      ctx.closePath();
      const grad = ctx.createLinearGradient(0, padT, 0, padT + topH);
      grad.addColorStop(0, "rgba(56, 189, 248, 0.25)");
      grad.addColorStop(1, "rgba(56, 189, 248, 0.01)");
      ctx.fillStyle = grad;
      ctx.fill();

      // Main line
      ctx.beginPath();
      ctx.strokeStyle = "#38bdf8";
      ctx.lineWidth = 2;
      slice.forEach((_, i) => {
        const x = xFor(i);
        const y = yTop(lineVals[i]);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      // Extra MA lines
      for (const extra of this.config.getExtraLines(slice)) {
        ctx.beginPath();
        ctx.strokeStyle = extra.color;
        ctx.lineWidth = 1.3;
        let started = false;
        extra.values.forEach((v, i) => {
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
      }

      // Bottom pane bars
      const barVals = slice.map((d) => this.config.getBarValue(d) || 0);
      const maxAbsBar = Math.max(1e-6, ...barVals.map((v) => Math.abs(v)));
      const zeroY = botTop + botH / 2;

      ctx.strokeStyle = "#2b384e";
      ctx.beginPath();
      ctx.moveTo(padL, zeroY);
      ctx.lineTo(padL + plotW, zeroY);
      ctx.stroke();

      ctx.fillStyle = "#9ca3af";
      ctx.fillText(`+${maxAbsBar.toFixed(1)}`, padL + plotW + 6, botTop + 10);
      ctx.fillText("0", padL + plotW + 6, zeroY + 4);
      ctx.fillText(`-${maxAbsBar.toFixed(1)}`, padL + plotW + 6, botTop + botH);

      const barW = Math.max(1.5, Math.min(12, (plotW / Math.max(1, slice.length)) * 0.72));
      barVals.forEach((v, i) => {
        const x = xFor(i) - barW / 2;
        const h = (Math.abs(v) / maxAbsBar) * (botH / 2 - 2);
        ctx.fillStyle = v >= 0 ? "rgba(244, 63, 94, 0.85)" : "rgba(16, 185, 129, 0.85)";
        if (v >= 0) ctx.fillRect(x, zeroY - h, barW, Math.max(1, h));
        else ctx.fillRect(x, zeroY, barW, Math.max(1, h));
      });

      // Bottom date ticks
      ctx.fillStyle = "#9ca3af";
      const ticks = [0, Math.floor((slice.length - 1) / 2), slice.length - 1];
      const usedX = new Set();
      ticks.forEach((ti) => {
        if (ti < 0 || ti >= slice.length || usedX.has(ti)) return;
        usedX.add(ti);
        const label = fmtDate(slice[ti].date);
        const tx = Math.min(padL + plotW - 72, Math.max(padL, xFor(ti) - 32));
        ctx.fillText(label, tx, H - 6);
      });

      // Pane labels
      ctx.fillStyle = "#cbd5e1";
      ctx.fillText(this.config.topTitle, padL + 4, padT - 4);
      ctx.fillText(this.config.botTitle, padL + 4, botTop - 5);

      // Hover crosshair
      if (this.hoverIdx >= this.viewStart && this.hoverIdx <= this.viewEnd) {
        const li = this.hoverIdx - this.viewStart;
        const hx = xFor(li);
        const hy = yTop(lineVals[li]);
        ctx.save();
        ctx.strokeStyle = "rgba(148, 163, 184, 0.55)";
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        ctx.moveTo(hx, padT);
        ctx.lineTo(hx, H - padB);
        ctx.stroke();
        ctx.restore();

        ctx.fillStyle = "#38bdf8";
        ctx.beginPath();
        ctx.arc(hx, hy, 4, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  const etfChart = new DualChartController(els.etfCanvas, els.etfCanvasStage, els.etfTooltip, {
    topTitle: "份额走势 (亿份)",
    botTitle: "每日净申赎 (万份)",
    getLineValue: (d) => d.shares_yi,
    getBarValue: (d) => d.diff_wan,
    getExtraLines: (slice) => {
      const out = [];
      if (state.showMa5) out.push({ color: "#f59e0b", values: slice.map((d) => d.ma5_yi) });
      if (state.showMa20) out.push({ color: "#c084fc", values: slice.map((d) => d.ma20_yi) });
      return out;
    },
    renderTooltip: (d) => {
      const diffCls = clsSign(d.diff_wan);
      const navLine = d.nav !== null ? `<div>单位净值：${fmtNum(d.nav, 4)} / 规模：${fmtNum(d.scale_yi, 2)} 亿元</div>` : "";
      return `
        <div><strong>${fmtDate(d.date)}</strong></div>
        <div>份额：<strong>${fmtNum(d.shares_yi, 3)}</strong> 亿份</div>
        <div>当日净申赎：<span class="${diffCls}"><strong>${fmtNum(d.diff_wan, 2, true)}</strong> 万份 (${d.pct === null ? "--" : fmtNum(d.pct, 2, true) + "%"})</span></div>
        <div>MA5：${fmtNum(d.ma5_yi, 3)} / MA20：${fmtNum(d.ma20_yi, 3)}</div>
        ${navLine}
      `;
    },
  });

  const marketChart = new DualChartController(els.marketCanvas, els.marketCanvasStage, els.marketTooltip, {
    topTitle: "总份额 (亿份)",
    botTitle: "日净申赎 (亿份)",
    getLineValue: (d) => {
      if (state.marketSeries === "sse") return d.sse_yi;
      if (state.marketSeries === "szse") return d.szse_yi;
      return d.total_yi;
    },
    getBarValue: (d) => {
      if (state.marketSeries === "sse") return d.sse_diff_yi;
      if (state.marketSeries === "szse") return d.szse_diff_yi;
      return d.total_diff_yi;
    },
    getExtraLines: () => [],
    renderTooltip: (d) => {
      const sVal = state.marketSeries === "sse" ? d.sse_yi : state.marketSeries === "szse" ? d.szse_yi : d.total_yi;
      const dVal = state.marketSeries === "sse" ? d.sse_diff_yi : state.marketSeries === "szse" ? d.szse_diff_yi : d.total_diff_yi;
      return `
        <div><strong>${fmtDate(d.date)}</strong></div>
        <div>总份额：<strong>${fmtNum(sVal, 2)}</strong> 亿份（沪 ${fmtNum(d.sse_yi, 2)} / 深 ${fmtNum(d.szse_yi, 2)}）</div>
        <div>当日净申赎：<span class="${clsSign(dVal)}"><strong>${fmtNum(dVal, 2, true)}</strong> 亿份</span></div>
        <div>统计 ETF 数：${d.total_count}（沪 ${d.sse_count} / 深 ${d.szse_count}）</div>
      `;
    },
  });

  async function loadRanking() {
    const qs = new URLSearchParams({
      date: state.tradeDate || "",
      window: String(state.window),
      market: state.market,
      preset: state.preset,
      q: state.q,
      sort: state.sort,
      order: state.order,
      limit: "300",
    });
    const data = await apiGet(`/api/ranking?${qs.toString()}`);
    renderKpis(data);
    renderRankingTable(data);
    renderTopMovers(data);
  }

  async function loadSelectedEtf() {
    if (!state.selectedEtf) return;
    const { market, code } = state.selectedEtf;
    try {
      const data = await apiGet(`/api/etf?market=${market}&code=${code}&range=${state.etfRange}`);
      state.etfData = data;
      const s = data.summary;
      els.etfBadge.textContent = data.market_label;
      els.etfTitle.textContent = `${data.code} ${data.name || ""}`;
      els.etfDateRange.textContent = `历史范围：${fmtDate(s.first_date)} ~ ${fmtDate(s.latest_date)}（共 ${data.total_points} 个交易日）`;

      document.getElementById("stLatestShares").textContent = `${fmtNum(s.latest_shares_yi, 2)} 亿份`;
      const d1El = document.getElementById("stDiff1d");
      d1El.textContent = s.diff_1d_wan === null ? "--" : `${fmtNum(s.diff_1d_wan, 0, true)} 万`;
      d1El.className = clsSign(s.diff_1d_wan);

      const d5El = document.getElementById("stDiff5d");
      d5El.textContent = s.diff_5d_wan === null ? "--" : `${fmtNum(s.diff_5d_wan, 0, true)} 万`;
      d5El.className = clsSign(s.diff_5d_wan);

      const d20El = document.getElementById("stDiff20d");
      d20El.textContent = s.diff_20d_wan === null ? "--" : `${fmtNum(s.diff_20d_wan, 0, true)} 万`;
      d20El.className = clsSign(s.diff_20d_wan);

      document.getElementById("stPercentile").textContent = `${s.percentile_1y}% (${fmtNum(s.low_1y_yi, 1)}~${fmtNum(s.high_1y_yi, 1)}亿)`;
      document.getElementById("stNavScale").textContent =
        s.latest_nav !== null ? `${fmtNum(s.latest_nav, 4)} / ${fmtNum(s.latest_scale_yi, 2)}亿` : "仅交易所份额";

      etfChart.setData(data.series);
    } catch (err) {
      els.etfTitle.textContent = `加载失败: ${err.message}`;
    }
  }

  async function loadMarketTrend() {
    const data = await apiGet(`/api/market-trend?range=${state.marketRange}`);
    state.marketTrendData = data;
    marketChart.setData(data.series);
  }

  async function loadStatus() {
    const data = await apiGet("/api/status");
    const m = data.meta;
    const sz = m.markets["0"] || {};
    const sh = m.markets["1"] || {};
    els.dbOverviewBox.innerHTML = `
      <div class="kv-item"><span>数据库路径</span><strong>${data.db_path}</strong></div>
      <div class="kv-item"><span>总记录数 / 唯一 ETF</span><strong>${Number(m.total_rows).toLocaleString()} / ${m.unique_etfs} 只</strong></div>
      <div class="kv-item"><span>沪市 (1)</span><strong>${Number(sh.rows || 0).toLocaleString()} 条 · ${sh.unique_etfs || 0} 只 (${fmtDate(sh.min_date)} ~ ${fmtDate(sh.max_date)})</strong></div>
      <div class="kv-item"><span>深市 (0)</span><strong>${Number(sz.rows || 0).toLocaleString()} 条 · ${sz.unique_etfs || 0} 只 (${fmtDate(sz.min_date)} ~ ${fmtDate(sz.max_date)})</strong></div>
    `;
    els.syncRunsTbody.innerHTML = (data.sync_runs || [])
      .map(
        (r) => `
        <tr>
          <td>${r.run_at}</td>
          <td>${r.mode}</td>
          <td>${fmtDate(r.sse_date)} (${r.sse_count})</td>
          <td>${fmtDate(r.szse_date)} (${r.szse_count})</td>
          <td>${r.status}</td>
        </tr>
      `
      )
      .join("");
    els.logViewer.textContent = (data.log_lines || []).join("\n") || "暂无日志";
  }

  function exportCurrentCsv() {
    if (!state.rankingItems.length) return;
    const headers = ["交易日", "市场", "ETF代码", "ETF简称", "最新份额(亿份)", "份额变动(万份)", "变动率(%)", "连增减天数", "单位净值", "估算规模(亿元)"];
    const lines = [headers.join(",")];
    for (const r of state.rankingItems) {
      lines.push(
        [
          state.tradeDate || "",
          r.market_label,
          r.code,
          `"${(r.name || "").replace(/"/g, '""')}"`,
          r.shares_yi,
          r.diff_wan ?? "",
          r.pct_change ?? "",
          r.streak,
          r.nav ?? "",
          r.scale_yi ?? "",
        ].join(",")
      );
    }
    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `etf_ranking_${state.tradeDate || "latest"}_${state.window}d.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  function setupEvents() {
    els.mainTabs.addEventListener("click", (e) => {
      const btn = e.target.closest(".tab-btn");
      if (!btn) return;
      const tab = btn.dataset.tab;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab}`));
      if (tab === "overview") etfChart.draw();
      if (tab === "market") {
        loadMarketTrend().then(() => marketChart.draw());
      }
      if (tab === "status") loadStatus();
    });

    els.tradeDateSelect.addEventListener("change", () => {
      state.tradeDate = els.tradeDateSelect.value;
      loadRanking();
    });

    function bindPillGroup(container, attr, onChange) {
      container.addEventListener("click", (e) => {
        const btn = e.target.closest(".pill");
        if (!btn) return;
        container.querySelectorAll(".pill").forEach((b) => b.classList.toggle("active", b === btn));
        onChange(btn.dataset[attr]);
      });
    }

    bindPillGroup(els.windowPills, "window", (v) => {
      state.window = Number(v);
      loadRanking();
    });
    bindPillGroup(els.marketPills, "market", (v) => {
      state.market = v;
      loadRanking();
    });
    bindPillGroup(els.presetPills, "preset", (v) => {
      state.preset = v;
      loadRanking();
    });
    bindPillGroup(els.etfRangePills, "range", (v) => {
      state.etfRange = v;
      loadSelectedEtf();
    });
    bindPillGroup(els.marketSeriesPills, "series", (v) => {
      state.marketSeries = v;
      marketChart.draw();
    });
    bindPillGroup(els.marketRangePills, "range", (v) => {
      state.marketRange = v;
      loadMarketTrend();
    });

    let searchTimer = null;
    els.searchInput.addEventListener("input", () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.q = els.searchInput.value;
        loadRanking();
      }, 150);
    });

    els.rankingTable.querySelector("thead").addEventListener("click", (e) => {
      const th = e.target.closest("th[data-sort]");
      if (!th) return;
      const col = th.dataset.sort;
      if (state.sort === col) {
        state.order = state.order === "desc" ? "asc" : "desc";
      } else {
        state.sort = col;
        state.order = col === "code" ? "asc" : "desc";
      }
      els.rankingTable.querySelectorAll("thead th").forEach((h) => {
        h.classList.remove("active-sort");
        h.textContent = h.textContent.replace(/ [↑↓]$/, "");
      });
      th.classList.add("active-sort");
      th.textContent += state.order === "desc" ? " ↓" : " ↑";
      loadRanking();
    });

    els.rankingTbody.addEventListener("click", (e) => {
      const tr = e.target.closest("tr[data-code]");
      if (!tr) return;
      state.selectedEtf = { market: tr.dataset.market, code: tr.dataset.code };
      els.rankingTbody.querySelectorAll("tr").forEach((r) => r.classList.toggle("selected", r === tr));
      loadSelectedEtf();
    });

    function jumpToEtf(e) {
      const item = e.target.closest(".hbar-item[data-code]");
      if (!item) return;
      state.selectedEtf = { market: item.dataset.market, code: item.dataset.code };
      document.querySelector('.tab-btn[data-tab="overview"]').click();
      loadSelectedEtf();
      loadRanking();
    }
    els.topInflowBars.addEventListener("click", jumpToEtf);
    els.topOutflowBars.addEventListener("click", jumpToEtf);

    els.toggleMa5.addEventListener("change", () => {
      state.showMa5 = els.toggleMa5.checked;
      etfChart.draw();
    });
    els.toggleMa20.addEventListener("change", () => {
      state.showMa20 = els.toggleMa20.checked;
      etfChart.draw();
    });

    els.exportCsvBtn.addEventListener("click", exportCurrentCsv);
    els.refreshStatusBtn.addEventListener("click", loadStatus);

    els.syncBtn.addEventListener("click", async () => {
      els.syncBtn.disabled = true;
      els.syncStatusBadge.className = "sync-badge running";
      els.syncStatusBadge.textContent = "同步中...";
      try {
        const resp = await fetch("/api/sync", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ catchup: true }),
        });
        const data = await resp.json();
        els.syncStatusBadge.textContent = data.message || "同步进行中";
        startSyncPolling();
      } catch (err) {
        els.syncBtn.disabled = false;
        els.syncStatusBadge.className = "sync-badge error";
        els.syncStatusBadge.textContent = err.message;
      }
    });
  }

  function startSyncPolling() {
    clearInterval(state.syncPollTimer);
    state.syncPollTimer = setInterval(async () => {
      try {
        const s = await apiGet("/api/sync/status");
        els.syncStatusBadge.className = `sync-badge ${s.state}`;
        els.syncStatusBadge.textContent = s.state === "running" ? "同步中..." : s.message;
        if (s.state !== "running") {
          clearInterval(state.syncPollTimer);
          els.syncBtn.disabled = false;
          await bootstrapData();
        }
      } catch (_) {}
    }, 1500);
  }

  async function bootstrapData() {
    const meta = await apiGet("/api/meta");
    state.meta = meta;
    state.tradeDate = meta.latest_date;

    const recentDates = meta.dates.slice(0, 120);
    els.tradeDateSelect.innerHTML = recentDates
      .map((d) => `<option value="${d}">${fmtDate(d)}</option>`)
      .join("");
    els.tradeDateSelect.value = state.tradeDate;

    await Promise.all([loadRanking(), loadSelectedEtf()]);
  }

  setupEvents();
  bootstrapData().catch((err) => {
    alert("看板初始化失败: " + err.message);
  });
})();
