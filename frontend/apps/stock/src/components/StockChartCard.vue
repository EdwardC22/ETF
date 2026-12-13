<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { clsSign, fmtFlowWan, fmtNum, fmtVol } from "@shared/format.js";

const props = defineProps({
  symbol: { type: String, default: "" },
  chartMode: { type: String, default: "day" },
  adjust: { type: String, default: "qfq" },
  count: { type: Number, default: 250 },
  subIndicator: { type: String, default: "vol" },
  showMa5: { type: Boolean, default: true },
  showMa10: { type: Boolean, default: true },
  showMa20: { type: Boolean, default: true },
  showMa60: { type: Boolean, default: false },
  bars: { type: Array, default: () => [] },
  intraday: { type: Object, default: null },
  flowByDate: { type: Object, default: () => new Map() },
  fundFlowToday: { type: Object, default: null },
  lastHistFlowDate: { type: String, default: "" },
});

const emit = defineEmits([
  "update:chartMode",
  "update:adjust",
  "update:count",
  "update:subIndicator",
  "update:showMa5",
  "update:showMa10",
  "update:showMa20",
  "update:showMa60",
]);

const CHART_MODES = [
  { value: "intraday", label: "分时" },
  { value: "day", label: "日K" },
  { value: "week", label: "周K" },
  { value: "month", label: "月K" },
];
const ADJUSTS = [
  { value: "qfq", label: "前复权" },
  { value: "hfq", label: "后复权" },
  { value: "none", label: "不复权" },
];
const COUNTS = [60, 120, 250, 500];
const SUB_INDS = [
  { value: "vol", label: "成交量" },
  { value: "macd", label: "MACD" },
  { value: "rsi", label: "RSI" },
  { value: "flow", label: "主力/散户" },
];

const stageRef = ref(null);
const canvasRef = ref(null);
const tooltipRef = ref(null);

const viewStart = ref(0);
const viewEnd = ref(0);
const hoverIdx = ref(-1);
let dragging = false;
let dragStartX = 0;
let dragStartView = 0;
let resizeObserver = null;
let needsReset = true;
let lastLen = 0;

const tooltip = reactive({
  visible: false,
  left: 0,
  top: 0,
  mode: "kline",
  intradayPt: null,
  tradeDate: "",
  prevClose: null,
  bar: null,
  flow: null,
});

const isIntraday = computed(() => props.chartMode === "intraday");

function activeLen() {
  if (isIntraday.value) {
    return ((props.intraday && props.intraday.points) || []).length;
  }
  return (props.bars || []).length;
}

function getFlowForBar(dateStr, isLastBar = false) {
  if (!dateStr) return null;
  if (props.flowByDate && props.flowByDate.has(dateStr)) {
    return props.flowByDate.get(dateStr);
  }
  if (isLastBar && props.fundFlowToday) {
    const t = props.fundFlowToday;
    if (t.date && (!props.lastHistFlowDate || t.date > props.lastHistFlowDate)) {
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

function resetZoom() {
  const len = activeLen();
  viewStart.value = 0;
  viewEnd.value = Math.max(0, len - 1);
  lastLen = len;
  hoverIdx.value = -1;
  tooltip.visible = false;
  draw();
}

async function updateTooltip(mx, my, width, height) {
  if (isIntraday.value) {
    const pts = (props.intraday && props.intraday.points) || [];
    const pt = pts[hoverIdx.value];
    if (!pt) {
      tooltip.visible = false;
      return;
    }
    tooltip.mode = "intraday";
    tooltip.intradayPt = pt;
    tooltip.tradeDate = props.intraday?.trade_date || "";
    tooltip.prevClose = props.intraday?.prev_close ?? null;
    tooltip.bar = null;
    tooltip.flow = null;
  } else {
    const b = props.bars[hoverIdx.value];
    if (!b) {
      tooltip.visible = false;
      return;
    }
    tooltip.mode = "kline";
    tooltip.bar = b;
    tooltip.flow = getFlowForBar(b.date, hoverIdx.value === props.bars.length - 1);
    tooltip.intradayPt = null;
  }

  tooltip.visible = true;
  await nextTick();
  const el = tooltipRef.value;
  const tw = el ? el.offsetWidth : 220;
  const th = el ? el.offsetHeight : 110;
  tooltip.left = mx + 14 + tw > width ? Math.max(8, mx - tw - 14) : mx + 14;
  tooltip.top = my + 14 + th > height ? Math.max(8, height - th - 8) : Math.max(8, my - 10);
}

const intradayPct = computed(() => {
  const pt = tooltip.intradayPt;
  const pre = tooltip.prevClose;
  if (!pt || !pre || pre <= 0) return null;
  return ((pt.price - pre) / pre) * 100;
});

function draw() {
  const stage = stageRef.value;
  const canvas = canvasRef.value;
  if (!stage || !canvas) return;
  const W = stage.clientWidth;
  const H = stage.clientHeight;
  if (W <= 10 || H <= 10) return;

  const dpr = window.devicePixelRatio || 1;
  const targetW = Math.floor(W * dpr);
  const targetH = Math.floor(H * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  if (isIntraday.value) {
    drawIntraday(ctx, W, H);
  } else {
    drawKline(ctx, W, H);
  }
}

function drawIntraday(ctx, W, H) {
  const pts = (props.intraday && props.intraday.points) || [];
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

  const pre = props.intraday.prev_close;
  const allPrices = [];
  pts.forEach((p) => {
    allPrices.push(p.price);
    if (p.avg_price !== null && p.avg_price !== undefined) allPrices.push(p.avg_price);
  });
  let minTop;
  let maxTop;
  if (pre && pre > 0) {
    const maxDev = Math.max(pre * 0.005, ...allPrices.map((v) => Math.abs(v - pre)));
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
  ctx.fillText(`分时走势 (${props.intraday.trade_date || "--"}) · 蓝=现价 黄=均价`, padL + 4, padT - 5);
  ctx.fillText("成交量", padL + 4, botTop - 5);

  if (hoverIdx.value >= 0 && hoverIdx.value < pts.length) {
    const hx = xFor(hoverIdx.value);
    const hy = yTop(pts[hoverIdx.value].price);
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

function drawKline(ctx, W, H) {
  const bars = props.bars || [];
  if (!bars.length) {
    ctx.fillStyle = "#9ca3af";
    ctx.font = "13px sans-serif";
    ctx.fillText("暂无 K 线数据", W / 2 - 42, H / 2);
    return;
  }

  const slice = bars.slice(viewStart.value, viewEnd.value + 1);
  if (!slice.length) return;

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
    if (props.showMa5 && b.ma5 !== null) allTopVals.push(b.ma5);
    if (props.showMa10 && b.ma10 !== null) allTopVals.push(b.ma10);
    if (props.showMa20 && b.ma20 !== null) allTopVals.push(b.ma20);
    if (props.showMa60 && b.ma60 !== null) allTopVals.push(b.ma60);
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

  const maConfigs = [
    { enabled: props.showMa5, key: "ma5", color: "#f59e0b" },
    { enabled: props.showMa10, key: "ma10", color: "#38bdf8" },
    { enabled: props.showMa20, key: "ma20", color: "#c084fc" },
    { enabled: props.showMa60, key: "ma60", color: "#fb7185" },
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

  let botLabel = "成交量";
  if (props.subIndicator === "vol") {
    const maxVol = Math.max(1, ...slice.map((b) => b.volume || 0));
    slice.forEach((b, i) => {
      const h = ((b.volume || 0) / maxVol) * (botH - 4);
      ctx.fillStyle = b.close >= b.open ? "rgba(244, 63, 94, 0.8)" : "rgba(16, 185, 129, 0.8)";
      ctx.fillRect(xFor(i) - candleW / 2, botTop + botH - h, candleW, Math.max(1, h));
    });
    ctx.fillStyle = "#9ca3af";
    ctx.fillText(fmtVol(maxVol), padL + plotW + 6, botTop + 10);
    ctx.fillText("0", padL + plotW + 6, botTop + botH);
  } else if (props.subIndicator === "macd") {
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
  } else if (props.subIndicator === "flow") {
    botLabel = "主力/散户净流 · 柱=主力 蓝线=散户";
    const flowItems = slice.map((b, i) =>
      getFlowForBar(b.date, viewStart.value + i === bars.length - 1)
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
    props.chartMode === "week" ? "周K" : props.chartMode === "month" ? "月K" : "日K";
  ctx.fillText(`${periodName} (${props.adjust.toUpperCase()})`, padL + 4, padT - 5);
  ctx.fillText(botLabel, padL + 4, botTop - 5);

  if (hoverIdx.value >= viewStart.value && hoverIdx.value <= viewEnd.value) {
    const li = hoverIdx.value - viewStart.value;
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

function onMouseMove(e) {
  const len = activeLen();
  const canvas = canvasRef.value;
  if (!len || !canvas) return;
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const y = e.clientY - rect.top;

  if (dragging && !isIntraday.value) {
    const span = viewEnd.value - viewStart.value;
    const plotW = Math.max(100, rect.width - 80);
    const dx = e.clientX - dragStartX;
    const shift = Math.round((-dx / plotW) * (span + 1));
    const ns = Math.max(0, Math.min(len - 1 - span, dragStartView + shift));
    viewStart.value = ns;
    viewEnd.value = ns + span;
    draw();
    return;
  }

  const padLeft = 14;
  const padRight = 66;
  const plotW = rect.width - padLeft - padRight;
  const visibleCount = viewEnd.value - viewStart.value + 1;
  if (x < padLeft || x > rect.width - padRight || visibleCount <= 0) {
    hoverIdx.value = -1;
    tooltip.visible = false;
    draw();
    return;
  }
  const rel = (x - padLeft) / plotW;
  const localIdx = Math.max(
    0,
    Math.min(visibleCount - 1, Math.round(rel * Math.max(1, visibleCount - 1)))
  );
  hoverIdx.value = viewStart.value + localIdx;
  updateTooltip(x, y, rect.width, rect.height);
  draw();
}

function onMouseLeave() {
  dragging = false;
  hoverIdx.value = -1;
  tooltip.visible = false;
  draw();
}

function onMouseDown(e) {
  if (isIntraday.value || !props.bars.length) return;
  dragging = true;
  dragStartX = e.clientX;
  dragStartView = viewStart.value;
}

function onMouseUp() {
  dragging = false;
}

function onWheel(e) {
  if (isIntraday.value || props.bars.length < 15) return;
  const span = viewEnd.value - viewStart.value + 1;
  const factor = e.deltaY > 0 ? 1.2 : 0.8;
  const newSpan = Math.max(15, Math.min(props.bars.length, Math.round(span * factor)));
  const anchor =
    hoverIdx.value >= 0 ? hoverIdx.value : Math.floor((viewStart.value + viewEnd.value) / 2);
  const ratio = (anchor - viewStart.value) / Math.max(1, span - 1);
  let ns = Math.round(anchor - ratio * (newSpan - 1));
  ns = Math.max(0, Math.min(props.bars.length - newSpan, ns));
  viewStart.value = ns;
  viewEnd.value = ns + newSpan - 1;
  draw();
}

watch(
  () => [props.symbol, props.chartMode, props.adjust, props.count],
  () => {
    needsReset = true;
    resetZoom();
  }
);

watch(
  () => [props.bars, props.intraday],
  () => {
    const newLen = activeLen();
    if (needsReset || isIntraday.value || lastLen === 0) {
      resetZoom();
      if (newLen > 0) needsReset = false;
      return;
    }
    if (newLen === 0) {
      resetZoom();
      return;
    }
    const wasFull = viewStart.value === 0 && viewEnd.value >= Math.max(0, lastLen - 1);
    if (wasFull) {
      viewStart.value = 0;
      viewEnd.value = newLen - 1;
    } else {
      const span = Math.max(0, viewEnd.value - viewStart.value);
      if (newLen > lastLen && viewEnd.value === lastLen - 1) {
        const shift = newLen - lastLen;
        viewStart.value = Math.min(Math.max(0, newLen - 1 - span), viewStart.value + shift);
        viewEnd.value = Math.min(newLen - 1, viewStart.value + span);
      } else {
        viewEnd.value = Math.min(newLen - 1, viewEnd.value);
        viewStart.value = Math.max(0, Math.min(viewStart.value, viewEnd.value));
      }
    }
    if (hoverIdx.value >= newLen) {
      hoverIdx.value = -1;
      tooltip.visible = false;
    }
    lastLen = newLen;
    draw();
  }
);
watch(
  () => [
    props.subIndicator,
    props.showMa5,
    props.showMa10,
    props.showMa20,
    props.showMa60,
    props.flowByDate,
    props.fundFlowToday,
  ],
  () => draw()
);

onMounted(() => {
  resetZoom();
  if (stageRef.value && typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(() => draw());
    resizeObserver.observe(stageRef.value);
  }
  window.addEventListener("mouseup", onMouseUp);
});

onBeforeUnmount(() => {
  if (resizeObserver) resizeObserver.disconnect();
  window.removeEventListener("mouseup", onMouseUp);
});
</script>

<template>
  <div class="card chart-card">
    <div class="chart-toolbar">
      <div class="pill-group">
        <button
          v-for="m in CHART_MODES"
          :key="m.value"
          type="button"
          class="pill"
          :class="{ active: chartMode === m.value }"
          @click="emit('update:chartMode', m.value)"
        >
          {{ m.label }}
        </button>
      </div>

      <div v-if="!isIntraday" class="kline-controls">
        <div class="pill-group">
          <button
            v-for="a in ADJUSTS"
            :key="a.value"
            type="button"
            class="pill"
            :class="{ active: adjust === a.value }"
            @click="emit('update:adjust', a.value)"
          >
            {{ a.label }}
          </button>
        </div>

        <div class="pill-group">
          <button
            v-for="c in COUNTS"
            :key="c"
            type="button"
            class="pill"
            :class="{ active: count === c }"
            @click="emit('update:count', c)"
          >
            {{ c }}
          </button>
        </div>

        <div class="pill-group">
          <button
            v-for="s in SUB_INDS"
            :key="s.value"
            type="button"
            class="pill"
            :class="{ active: subIndicator === s.value }"
            @click="emit('update:subIndicator', s.value)"
          >
            {{ s.label }}
          </button>
        </div>

        <div class="ma-toggles">
          <label class="chk">
            <input type="checkbox" :checked="showMa5" @change="emit('update:showMa5', $event.target.checked)" />
            MA5
          </label>
          <label class="chk">
            <input type="checkbox" :checked="showMa10" @change="emit('update:showMa10', $event.target.checked)" />
            MA10
          </label>
          <label class="chk">
            <input type="checkbox" :checked="showMa20" @change="emit('update:showMa20', $event.target.checked)" />
            MA20
          </label>
          <label class="chk">
            <input type="checkbox" :checked="showMa60" @change="emit('update:showMa60', $event.target.checked)" />
            MA60
          </label>
        </div>
      </div>
    </div>

    <div ref="stageRef" class="canvas-stage">
      <canvas
        ref="canvasRef"
        @mousemove="onMouseMove"
        @mouseleave="onMouseLeave"
        @mousedown="onMouseDown"
        @wheel.prevent="onWheel"
        @dblclick="resetZoom"
      ></canvas>
      <div
        v-if="tooltip.visible"
        ref="tooltipRef"
        class="chart-tooltip"
        :style="{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }"
      >
        <template v-if="tooltip.mode === 'intraday' && tooltip.intradayPt">
          <div><strong>{{ tooltip.tradeDate }} {{ tooltip.intradayPt.time }}</strong></div>
          <div>
            价格：<strong>{{ fmtNum(tooltip.intradayPt.price, 2) }}</strong>
            <span v-if="intradayPct !== null" :class="clsSign(intradayPct)">
              ({{ fmtNum(intradayPct, 2, true) }}%)
            </span>
          </div>
          <div>均价：{{ fmtNum(tooltip.intradayPt.avg_price, 2) }}</div>
          <div>分时量：{{ fmtNum(tooltip.intradayPt.volume, 0) }}</div>
        </template>
        <template v-else-if="tooltip.bar">
          <div><strong>{{ tooltip.bar.date }}</strong></div>
          <div>
            开 {{ fmtNum(tooltip.bar.open, 2) }} / 高 {{ fmtNum(tooltip.bar.high, 2) }} /
            低 {{ fmtNum(tooltip.bar.low, 2) }} / 收 <strong>{{ fmtNum(tooltip.bar.close, 2) }}</strong>
          </div>
          <div>
            涨跌幅：<span :class="clsSign(tooltip.bar.pct_change)"><strong>{{ tooltip.bar.pct_change === null ? "--" : `${fmtNum(tooltip.bar.pct_change, 2, true)}%` }}</strong></span>
            · 振幅 {{ tooltip.bar.amplitude === null ? "--" : `${fmtNum(tooltip.bar.amplitude, 2)}%` }}
          </div>
          <div>成交量：{{ fmtVol(tooltip.bar.volume) }}</div>
          <div>
            MA5 {{ fmtNum(tooltip.bar.ma5, 2) }} / MA10 {{ fmtNum(tooltip.bar.ma10, 2) }} / MA20 {{ fmtNum(tooltip.bar.ma20, 2) }}
          </div>
          <div>
            MACD({{ fmtNum(tooltip.bar.macd_dif, 2) }}, {{ fmtNum(tooltip.bar.macd_dea, 2) }}) · RSI14 {{ fmtNum(tooltip.bar.rsi14, 1) }}
          </div>
          <div
            v-if="tooltip.flow && (tooltip.flow.main_net_wan !== null || tooltip.flow.retail_net_wan !== null)"
          >
            主力净流 <span :class="clsSign(tooltip.flow.main_net_wan)"><strong>{{ fmtFlowWan(tooltip.flow.main_net_wan, true) }}</strong></span>
            · 散户净流 <span :class="clsSign(tooltip.flow.retail_net_wan)"><strong>{{ fmtFlowWan(tooltip.flow.retail_net_wan, true) }}</strong></span>
          </div>
        </template>
      </div>
    </div>
    <div class="chart-hint">提示：鼠标悬停查看十字线明细，滚轮缩放区间，按住拖拽平移，双击恢复全区间</div>
  </div>
</template>
