<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { clsSign, downloadCsv, fmtFlowWan, fmtNum } from "@shared/format.js";

const props = defineProps({
  fundFlow: { type: Object, default: null },
  quote: { type: Object, default: null },
});

const chartMode = ref("daily");
const stageRef = ref(null);
const canvasRef = ref(null);
const tooltipRef = ref(null);
const hoverIdx = ref(-1);
let resizeObserver = null;

const tooltip = reactive({
  visible: false,
  left: 0,
  top: 0,
  row: null,
});

const series = computed(() => {
  const ff = props.fundFlow;
  if (!ff || !ff.available) return [];
  const list = (ff.history || []).map((r) => ({ ...r }));
  const t = ff.today;
  if (t && t.date && t.main && t.main.net_wan !== null && t.main.net_wan !== undefined) {
    const liveRow = {
      date: t.date,
      close: props.quote ? props.quote.price : null,
      pct_change: props.quote ? props.quote.pct_change : null,
      total_amount_wan: t.total_amount_wan ?? null,
      main_buy_wan: t.main.buy_wan ?? null,
      main_sell_wan: t.main.sell_wan ?? null,
      main_net_wan: t.main.net_wan ?? null,
      main_net_pct: t.main.net_pct ?? null,
      retail_buy_wan: t.retail ? t.retail.buy_wan ?? null : null,
      retail_sell_wan: t.retail ? t.retail.sell_wan ?? null : null,
      retail_net_wan: t.retail ? t.retail.net_wan ?? null : null,
      retail_net_pct: t.retail ? t.retail.net_pct ?? null : null,
      super_large_net_wan: t.tiers?.super_large?.net_wan ?? null,
      large_net_wan: t.tiers?.large?.net_wan ?? null,
      medium_net_wan: t.tiers?.medium?.net_wan ?? null,
      small_net_wan: t.tiers?.small?.net_wan ?? null,
    };
    if (!list.length || t.date > list[list.length - 1].date) {
      list.push(liveRow);
    } else if (t.date === list[list.length - 1].date) {
      list[list.length - 1] = { ...list[list.length - 1], ...liveRow };
    }
  }
  let cumMain = 0;
  let cumRetail = 0;
  return list.map((row) => {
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
});

const metaText = computed(() => {
  const ff = props.fundFlow;
  if (!ff || !ff.available) return (ff && ff.reason) || "暂无资金流向数据";
  const staleTag = ff.stale ? " · 离线缓存" : ff.cached ? " · 本地缓存" : "";
  const todayDate = ff.today && ff.today.date ? `日期: ${ff.today.date} · ` : "";
  const sum = ff.summary;
  const asOfNote =
    sum && sum.as_of_date
      ? ` · 统计截至 ${sum.as_of_date}${sum.includes_today ? "（含当日）" : ""}`
      : "";
  return `${todayDate}数据源: ${ff.source || "--"} · ${ff.methodology || ""}${asOfNote}${staleTag}`;
});

function calcActorBars(actor) {
  if (!actor) return { buyPct: 50, sellPct: 50 };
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
  return { buyPct: buyShare, sellPct: 100 - buyShare };
}

const mainActor = computed(() => props.fundFlow?.today?.main || null);
const retailActor = computed(() => props.fundFlow?.today?.retail || null);
const mainBars = computed(() => calcActorBars(mainActor.value));
const retailBars = computed(() => calcActorBars(retailActor.value));

const tierRows = computed(() => {
  const today = props.fundFlow?.today;
  if (!today) return [];
  if (today.tiers) {
    const order = ["super_large", "large", "medium", "small"];
    const entries = order.map((k) => today.tiers[k]).filter(Boolean);
    const maxAbsNet = Math.max(1, ...entries.map((t) => Math.abs(t.net_wan || 0)));
    return entries.map((t) => {
      const hasBs =
        t.buy_wan !== null &&
        t.sell_wan !== null &&
        t.buy_wan !== undefined &&
        t.sell_wan !== undefined &&
        t.buy_wan + t.sell_wan > 0;
      const buyPct = hasBs
        ? (t.buy_wan / (t.buy_wan + t.sell_wan)) * 100
        : (t.net_wan || 0) >= 0
          ? Math.min(100, (Math.abs(t.net_wan || 0) / maxAbsNet) * 100)
          : 0;
      const sellPct = hasBs
        ? 100 - buyPct
        : (t.net_wan || 0) < 0
          ? Math.min(100, (Math.abs(t.net_wan || 0) / maxAbsNet) * 100)
          : 0;
      return {
        label: t.label,
        buyPct,
        sellPct,
        leftText: hasBs ? `买 ${fmtFlowWan(t.buy_wan)}` : "按净流展示",
        rightText: hasBs ? `卖 ${fmtFlowWan(t.sell_wan)}` : "--",
        netWan: t.net_wan,
        netPct: t.net_pct,
      };
    });
  }
  if (today.pk_ratios) {
    const pk = today.pk_ratios;
    return [
      { label: "大单(主力)", buy: pk.buy_large_pct, sell: pk.sell_large_pct, actor: today.main },
      { label: "小单(散户)", buy: pk.buy_small_pct, sell: pk.sell_small_pct, actor: today.retail },
    ].map((r) => {
      const tot = Math.max(0.01, (r.buy || 0) + (r.sell || 0));
      const bp = ((r.buy || 0) / tot) * 100;
      return {
        label: r.label,
        buyPct: bp,
        sellPct: 100 - bp,
        leftText: `买占比 ${fmtNum(r.buy, 1)}%`,
        rightText: `卖占比 ${fmtNum(r.sell, 1)}%`,
        netWan: r.actor?.net_wan ?? null,
        netPct: r.actor?.net_pct ?? null,
      };
    });
  }
  return [];
});

const streakText = computed(() => {
  const s = props.fundFlow?.summary?.main_streak || 0;
  if (s === 0) return "持平";
  return s > 0 ? `连入 +${s} 日` : `连出 ${s} 日`;
});

function exportFlowCsv() {
  if (!series.value.length || !props.quote) return;
  const headers = [
    "日期", "代码", "名称", "收盘", "涨跌幅(%)",
    "主力买入(万)", "主力卖出(万)", "主力净流入(万)", "主力净占比(%)",
    "散户买入(万)", "散户卖出(万)", "散户净流入(万)", "散户净占比(%)",
    "超大单净流入(万)", "大单净流入(万)", "中单净流入(万)", "小单净流入(万)",
  ];
  const rows = series.value.map((r) => [
    r.date,
    props.quote.code,
    `"${(props.quote.name || "").replace(/"/g, '""')}"`,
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
  ]);
  downloadCsv(`${props.quote.symbol}_fundflow.csv`, headers, rows);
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

  const list = series.value;
  if (!list.length) {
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
  const n = list.length;

  const slotW = plotW / Math.max(1, n);
  const xFor = (i) =>
    n === 1 ? padL + plotW / 2 : padL + slotW * 0.5 + (i / (n - 1)) * (plotW - slotW);

  const vals = [];
  list.forEach((r) => {
    if (chartMode.value === "cum") {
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
    ctx.fillText(val === 0 ? "0" : fmtFlowWan(val, val > 0), padL + plotW + 6, gy + 4);
  });

  ctx.strokeStyle = "#334155";
  ctx.beginPath();
  ctx.moveTo(padL, zeroY);
  ctx.lineTo(padL + plotW, zeroY);
  ctx.stroke();

  if (chartMode.value === "cum") {
    ctx.beginPath();
    list.forEach((r, i) => {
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
      list.forEach((r, i) => {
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
    list.forEach((r, i) => {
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

  ctx.fillStyle = "#9ca3af";
  const ticks = [0, Math.floor((n - 1) / 2), n - 1];
  const used = new Set();
  ticks.forEach((ti) => {
    if (ti < 0 || ti >= n || used.has(ti)) return;
    used.add(ti);
    const tx = Math.min(padL + plotW - 72, Math.max(padL, xFor(ti) - 32));
    ctx.fillText(list[ti].date, tx, H - 6);
  });

  if (hoverIdx.value >= 0 && hoverIdx.value < n) {
    const hx = xFor(hoverIdx.value);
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

async function onMouseMove(e) {
  const canvas = canvasRef.value;
  if (!canvas || !series.value.length) return;
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const y = e.clientY - rect.top;
  const padL = 14;
  const padR = 72;
  const plotW = rect.width - padL - padR;
  if (x < padL || x > rect.width - padR || plotW <= 0) {
    hoverIdx.value = -1;
    tooltip.visible = false;
    draw();
    return;
  }
  const rel = (x - padL) / plotW;
  hoverIdx.value = Math.max(
    0,
    Math.min(series.value.length - 1, Math.round(rel * Math.max(1, series.value.length - 1)))
  );
  tooltip.row = series.value[hoverIdx.value] || null;
  tooltip.visible = Boolean(tooltip.row);
  draw();
  if (tooltip.visible) {
    await nextTick();
    const el = tooltipRef.value;
    const tw = el ? el.offsetWidth : 240;
    const th = el ? el.offsetHeight : 100;
    tooltip.left = x + 14 + tw > rect.width ? Math.max(8, x - tw - 14) : x + 14;
    tooltip.top = y + 14 + th > rect.height ? Math.max(8, rect.height - th - 8) : Math.max(8, y - 10);
  }
}

function onMouseLeave() {
  hoverIdx.value = -1;
  tooltip.visible = false;
  draw();
}

watch([series, chartMode], async () => {
  hoverIdx.value = -1;
  tooltip.visible = false;
  await nextTick();
  draw();
});

onMounted(() => {
  draw();
  if (stageRef.value && typeof ResizeObserver !== "undefined") {
    resizeObserver = new ResizeObserver(() => draw());
    resizeObserver.observe(stageRef.value);
  }
});

onBeforeUnmount(() => {
  if (resizeObserver) resizeObserver.disconnect();
});
</script>

<template>
  <div class="card fundflow-card">
    <div class="card-head">
      <div>
        <h3>主力与散户买卖（资金流向）</h3>
      </div>
      <div class="ff-card-head-right">
        <span class="muted-text">{{ metaText }}</span>
        <button
          type="button"
          class="btn-secondary"
          :disabled="!series.length"
          @click="exportFlowCsv"
        >
          导出资金CSV
        </button>
      </div>
    </div>

    <div v-if="!fundFlow || !fundFlow.available" class="ff-empty muted-text">
      {{ (fundFlow && fundFlow.reason) || "暂无该标的的主力与散户买卖数据" }}
    </div>

    <div v-else class="ff-content">
      <div class="ff-split">
        <div class="ff-today-panel">
          <div class="ff-vs-grid">
            <div class="ff-actor-card">
              <div class="ff-actor-head">
                <strong>主力资金</strong>
                <span class="muted-text">超大单 + 大单</span>
              </div>
              <div class="ff-actor-net">
                <span :class="clsSign(mainActor?.net_wan)">{{ fmtFlowWan(mainActor?.net_wan, true) }}</span>
                <span :class="mainActor?.net_pct !== null && mainActor?.net_pct !== undefined ? clsSign(mainActor.net_pct) : 'muted-text'">
                  {{ mainActor?.net_pct === null || mainActor?.net_pct === undefined ? "--" : `${fmtNum(mainActor.net_pct, 2, true)}%` }}
                </span>
              </div>
              <div class="ff-bar-track">
                <span class="ff-bar-buy" :style="{ width: `${mainBars.buyPct.toFixed(1)}%` }"></span>
                <span class="ff-bar-sell" :style="{ width: `${mainBars.sellPct.toFixed(1)}%` }"></span>
              </div>
              <div class="ff-actor-bs">
                <span>
                  买 <strong class="pos">{{ fmtFlowWan(mainActor?.buy_wan) }}</strong>
                  ({{ mainActor?.buy_pct === null || mainActor?.buy_pct === undefined ? "--" : `${fmtNum(mainActor.buy_pct, 1)}%` }})
                </span>
                <span>
                  卖 <strong class="neg">{{ fmtFlowWan(mainActor?.sell_wan) }}</strong>
                  ({{ mainActor?.sell_pct === null || mainActor?.sell_pct === undefined ? "--" : `${fmtNum(mainActor.sell_pct, 1)}%` }})
                </span>
              </div>
            </div>

            <div class="ff-actor-card">
              <div class="ff-actor-head">
                <strong>散户资金</strong>
                <span class="muted-text">中单 + 小单</span>
              </div>
              <div class="ff-actor-net">
                <span :class="clsSign(retailActor?.net_wan)">{{ fmtFlowWan(retailActor?.net_wan, true) }}</span>
                <span :class="retailActor?.net_pct !== null && retailActor?.net_pct !== undefined ? clsSign(retailActor.net_pct) : 'muted-text'">
                  {{ retailActor?.net_pct === null || retailActor?.net_pct === undefined ? "--" : `${fmtNum(retailActor.net_pct, 2, true)}%` }}
                </span>
              </div>
              <div class="ff-bar-track">
                <span class="ff-bar-buy" :style="{ width: `${retailBars.buyPct.toFixed(1)}%` }"></span>
                <span class="ff-bar-sell" :style="{ width: `${retailBars.sellPct.toFixed(1)}%` }"></span>
              </div>
              <div class="ff-actor-bs">
                <span>
                  买 <strong class="pos">{{ fmtFlowWan(retailActor?.buy_wan) }}</strong>
                  ({{ retailActor?.buy_pct === null || retailActor?.buy_pct === undefined ? "--" : `${fmtNum(retailActor.buy_pct, 1)}%` }})
                </span>
                <span>
                  卖 <strong class="neg">{{ fmtFlowWan(retailActor?.sell_wan) }}</strong>
                  ({{ retailActor?.sell_pct === null || retailActor?.sell_pct === undefined ? "--" : `${fmtNum(retailActor.sell_pct, 1)}%` }})
                </span>
              </div>
            </div>
          </div>

          <div class="ff-tiers-box">
            <div class="card-head" style="margin-bottom: 4px">
              <strong style="font-size: 12px">分档资金买卖拆解</strong>
              <span class="muted-text" style="font-size: 11px">买 / 卖 · 净流(占比)</span>
            </div>
            <div class="ff-tiers-list">
              <div v-if="!tierRows.length" class="muted-text">暂无分档买卖拆解明细</div>
              <div v-for="t in tierRows" :key="t.label" class="ff-tier-row">
                <span>{{ t.label }}</span>
                <div class="ff-tier-bar-wrap">
                  <div class="ff-bar-track">
                    <span class="ff-bar-buy" :style="{ width: `${t.buyPct.toFixed(1)}%` }"></span>
                    <span class="ff-bar-sell" :style="{ width: `${t.sellPct.toFixed(1)}%` }"></span>
                  </div>
                  <div class="ff-tier-bs-text">
                    <span>{{ t.leftText }}</span>
                    <span>{{ t.rightText }}</span>
                  </div>
                </div>
                <strong :class="clsSign(t.netWan)" style="text-align: right">{{ fmtFlowWan(t.netWan, true) }}</strong>
                <span :class="clsSign(t.netPct)" style="text-align: right">
                  {{ t.netPct === null || t.netPct === undefined ? "--" : `${fmtNum(t.netPct, 2, true)}%` }}
                </span>
              </div>
            </div>
          </div>
        </div>

        <div class="ff-chart-panel">
          <div class="ff-chart-head">
            <div class="ff-summary-strip">
              <div class="ff-sum-pill">
                <span>5日主力净流</span>
                <strong :class="clsSign(fundFlow.summary?.main_net_5d_wan)">{{ fmtFlowWan(fundFlow.summary?.main_net_5d_wan, true) }}</strong>
              </div>
              <div class="ff-sum-pill">
                <span>10日主力净流</span>
                <strong :class="clsSign(fundFlow.summary?.main_net_10d_wan)">{{ fmtFlowWan(fundFlow.summary?.main_net_10d_wan, true) }}</strong>
              </div>
              <div class="ff-sum-pill">
                <span>20日主力净流</span>
                <strong :class="clsSign(fundFlow.summary?.main_net_20d_wan)">{{ fmtFlowWan(fundFlow.summary?.main_net_20d_wan, true) }}</strong>
              </div>
              <div class="ff-sum-pill">
                <span>主力连续动向</span>
                <strong :class="clsSign(fundFlow.summary?.main_streak)">{{ streakText }}</strong>
              </div>
            </div>

            <div class="pill-group">
              <button
                type="button"
                class="pill"
                :class="{ active: chartMode === 'daily' }"
                @click="chartMode = 'daily'"
              >
                每日净流
              </button>
              <button
                type="button"
                class="pill"
                :class="{ active: chartMode === 'cum' }"
                @click="chartMode = 'cum'"
              >
                累计净流
              </button>
            </div>
          </div>

          <div ref="stageRef" class="ff-canvas-stage">
            <canvas ref="canvasRef" @mousemove="onMouseMove" @mouseleave="onMouseLeave"></canvas>
            <div
              v-if="tooltip.visible && tooltip.row"
              ref="tooltipRef"
              class="chart-tooltip"
              :style="{ left: `${tooltip.left}px`, top: `${tooltip.top}px` }"
            >
              <div>
                <strong>{{ tooltip.row.date }}</strong>
                <template v-if="tooltip.row.close !== null && tooltip.row.close !== undefined">
                  · 收 {{ fmtNum(tooltip.row.close, 2) }}
                  ({{ tooltip.row.pct_change === null || tooltip.row.pct_change === undefined ? "--" : `${fmtNum(tooltip.row.pct_change, 2, true)}%` }})
                </template>
              </div>
              <div>
                主力净流：<span :class="clsSign(tooltip.row.main_net_wan)"><strong>{{ fmtFlowWan(tooltip.row.main_net_wan, true) }}</strong></span>
                ({{ tooltip.row.main_net_pct === null || tooltip.row.main_net_pct === undefined ? "--" : `${fmtNum(tooltip.row.main_net_pct, 2, true)}%` }})
                <template v-if="tooltip.row.main_buy_wan !== null && tooltip.row.main_sell_wan !== null">
                  · 买 {{ fmtFlowWan(tooltip.row.main_buy_wan) }} / 卖 {{ fmtFlowWan(tooltip.row.main_sell_wan) }}
                </template>
              </div>
              <div>
                散户净流：<span :class="clsSign(tooltip.row.retail_net_wan)"><strong>{{ fmtFlowWan(tooltip.row.retail_net_wan, true) }}</strong></span>
                ({{ tooltip.row.retail_net_pct === null || tooltip.row.retail_net_pct === undefined ? "--" : `${fmtNum(tooltip.row.retail_net_pct, 2, true)}%` }})
                <template v-if="tooltip.row.retail_buy_wan !== null && tooltip.row.retail_sell_wan !== null">
                  · 买 {{ fmtFlowWan(tooltip.row.retail_buy_wan) }} / 卖 {{ fmtFlowWan(tooltip.row.retail_sell_wan) }}
                </template>
              </div>
              <div v-if="chartMode === 'cum'">
                累计净流：主力 <span :class="clsSign(tooltip.row.cum_main_wan)"><strong>{{ fmtFlowWan(tooltip.row.cum_main_wan, true) }}</strong></span>
                · 散户 <span :class="clsSign(tooltip.row.cum_retail_wan)"><strong>{{ fmtFlowWan(tooltip.row.cum_retail_wan, true) }}</strong></span>
              </div>
              <div
                v-if="tooltip.row.super_large_net_wan !== null && tooltip.row.super_large_net_wan !== undefined"
                class="muted-text"
              >
                超大 {{ fmtFlowWan(tooltip.row.super_large_net_wan, true) }}
                · 大 {{ fmtFlowWan(tooltip.row.large_net_wan, true) }}
                · 中 {{ fmtFlowWan(tooltip.row.medium_net_wan, true) }}
                · 小 {{ fmtFlowWan(tooltip.row.small_net_wan, true) }}
              </div>
            </div>
          </div>
          <div class="chart-hint">提示：红/绿柱=主力净流入/流出，橙/蓝柱=散户净流入/流出；鼠标悬停查看每日明细</div>
        </div>
      </div>
    </div>
  </div>
</template>
