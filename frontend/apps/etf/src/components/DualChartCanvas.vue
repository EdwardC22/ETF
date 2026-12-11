<script setup>
import { nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { fmtDate } from "@shared/format.js";

const props = defineProps({
  series: { type: Array, default: () => [] },
  topTitle: { type: String, required: true },
  botTitle: { type: String, required: true },
  getLineValue: { type: Function, required: true },
  getBarValue: { type: Function, required: true },
  getExtraLines: { type: Function, default: () => [] },
  stageClass: { type: String, default: "" },
  watchKey: { type: [String, Number, Boolean], default: 0 },
});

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

const tooltip = reactive({
  visible: false,
  left: 0,
  top: 0,
  item: null,
});

function resetZoom() {
  const list = props.series || [];
  viewStart.value = 0;
  viewEnd.value = Math.max(0, list.length - 1);
  hoverIdx.value = -1;
  tooltip.visible = false;
  tooltip.item = null;
  draw();
}

async function updateTooltip(mx, my, width, height) {
  const list = props.series || [];
  const item = list[hoverIdx.value];
  if (!item) {
    tooltip.visible = false;
    tooltip.item = null;
    return;
  }
  tooltip.item = item;
  tooltip.visible = true;
  await nextTick();
  const el = tooltipRef.value;
  const tw = el ? el.offsetWidth : 220;
  const th = el ? el.offsetHeight : 90;
  tooltip.left = mx + 14 + tw > width ? Math.max(8, mx - tw - 14) : mx + 14;
  tooltip.top = my + 14 + th > height ? Math.max(8, height - th - 8) : Math.max(8, my - 10);
}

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

  const list = props.series || [];
  if (!list.length) {
    ctx.fillStyle = "#9ca3af";
    ctx.font = "13px sans-serif";
    ctx.fillText("暂无图表数据", W / 2 - 40, H / 2);
    return;
  }

  const slice = list.slice(viewStart.value, viewEnd.value + 1);
  if (!slice.length) return;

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

  const lineVals = slice.map((d) => props.getLineValue(d));
  const allTopVals = [...lineVals];
  for (const extra of props.getExtraLines(slice)) {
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

  for (const extra of props.getExtraLines(slice)) {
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

  const barVals = slice.map((d) => props.getBarValue(d) || 0);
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

  ctx.fillStyle = "#cbd5e1";
  ctx.fillText(props.topTitle, padL + 4, padT - 4);
  ctx.fillText(props.botTitle, padL + 4, botTop - 5);

  if (hoverIdx.value >= viewStart.value && hoverIdx.value <= viewEnd.value) {
    const li = hoverIdx.value - viewStart.value;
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

function onMouseMove(e) {
  const list = props.series || [];
  const canvas = canvasRef.value;
  if (!list.length || !canvas) return;
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const y = e.clientY - rect.top;

  if (dragging) {
    const span = viewEnd.value - viewStart.value;
    const plotW = Math.max(100, rect.width - 78);
    const dx = e.clientX - dragStartX;
    const shift = Math.round((-dx / plotW) * (span + 1));
    const ns = Math.max(0, Math.min(list.length - 1 - span, dragStartView + shift));
    viewStart.value = ns;
    viewEnd.value = ns + span;
    draw();
    return;
  }

  const padLeft = 14;
  const padRight = 64;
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
  if (!(props.series || []).length) return;
  dragging = true;
  dragStartX = e.clientX;
  dragStartView = viewStart.value;
}

function onMouseUp() {
  dragging = false;
}

function onWheel(e) {
  const list = props.series || [];
  if (list.length < 15) return;
  const span = viewEnd.value - viewStart.value + 1;
  const factor = e.deltaY > 0 ? 1.2 : 0.8;
  const newSpan = Math.max(15, Math.min(list.length, Math.round(span * factor)));
  const anchor =
    hoverIdx.value >= 0 ? hoverIdx.value : Math.floor((viewStart.value + viewEnd.value) / 2);
  const ratio = (anchor - viewStart.value) / Math.max(1, span - 1);
  let ns = Math.round(anchor - ratio * (newSpan - 1));
  ns = Math.max(0, Math.min(list.length - newSpan, ns));
  viewStart.value = ns;
  viewEnd.value = ns + newSpan - 1;
  draw();
}

watch(() => props.series, resetZoom);
watch(() => props.watchKey, () => draw());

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

defineExpose({ draw, resetZoom });
</script>

<template>
  <div ref="stageRef" class="canvas-stage" :class="stageClass">
    <canvas
      ref="canvasRef"
      @mousemove="onMouseMove"
      @mouseleave="onMouseLeave"
      @mousedown="onMouseDown"
      @wheel.prevent="onWheel"
      @dblclick="resetZoom"
    ></canvas>
    <div
      v-if="tooltip.visible && tooltip.item"
      ref="tooltipRef"
      class="chart-tooltip"
      :style="{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }"
    >
      <slot name="tooltip" :item="tooltip.item" />
    </div>
  </div>
</template>
