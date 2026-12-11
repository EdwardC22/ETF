<script setup>
import { computed } from "vue";
import { clsSign, fmtDate, fmtNum } from "@shared/format.js";
import DualChartCanvas from "./DualChartCanvas.vue";

const props = defineProps({
  marketSeries: { type: String, default: "total" },
  marketRange: { type: String, default: "1Y" },
  trendSeries: { type: Array, default: () => [] },
  topInflows: { type: Array, default: () => [] },
  topOutflows: { type: Array, default: () => [] },
});

const emit = defineEmits(["update:marketSeries", "update:marketRange", "jumpToEtf"]);

const SERIES_OPTS = [
  { value: "total", label: "全市场" },
  { value: "sse", label: "仅沪市" },
  { value: "szse", label: "仅深市" },
];
const RANGES = [
  { value: "3M", label: "3月" },
  { value: "6M", label: "6月" },
  { value: "1Y", label: "1年" },
  { value: "3Y", label: "3年" },
  { value: "ALL", label: "全部" },
];

const getLineValue = (d) => {
  if (props.marketSeries === "sse") return d.sse_yi;
  if (props.marketSeries === "szse") return d.szse_yi;
  return d.total_yi;
};
const getBarValue = (d) => {
  if (props.marketSeries === "sse") return d.sse_diff_yi;
  if (props.marketSeries === "szse") return d.szse_diff_yi;
  return d.total_diff_yi;
};
const getExtraLines = () => [];

const maxInflow = computed(() =>
  Math.max(1, ...(props.topInflows || []).map((x) => Math.abs(x.diff_wan)))
);
const maxOutflow = computed(() =>
  Math.max(1, ...(props.topOutflows || []).map((x) => Math.abs(x.diff_wan)))
);
</script>

<template>
  <div>
    <div class="card market-chart-card">
      <div class="etf-detail-head">
        <div>
          <h2>全市场 ETF 总份额与每日净申赎趋势</h2>
          <p class="muted-text">
            沪市自 2018-01-02 起，深市自 2022-01-04 起；已剔除深市历史起点当日跨市场阶跃误差
          </p>
        </div>
        <div class="chart-controls">
          <div class="pill-group">
            <button
              v-for="s in SERIES_OPTS"
              :key="s.value"
              type="button"
              class="pill"
              :class="{ active: marketSeries === s.value }"
              @click="emit('update:marketSeries', s.value)"
            >
              {{ s.label }}
            </button>
          </div>
          <div class="pill-group">
            <button
              v-for="r in RANGES"
              :key="r.value"
              type="button"
              class="pill"
              :class="{ active: marketRange === r.value }"
              @click="emit('update:marketRange', r.value)"
            >
              {{ r.label }}
            </button>
          </div>
        </div>
      </div>

      <DualChartCanvas
        stage-class="market-stage"
        :series="trendSeries"
        top-title="总份额 (亿份)"
        bot-title="日净申赎 (亿份)"
        :get-line-value="getLineValue"
        :get-bar-value="getBarValue"
        :get-extra-lines="getExtraLines"
        :watch-key="marketSeries"
      >
        <template #tooltip="{ item }">
          <div><strong>{{ fmtDate(item.date) }}</strong></div>
          <div>
            总份额：<strong>{{ fmtNum(getLineValue(item), 2) }}</strong> 亿份
            （沪 {{ fmtNum(item.sse_yi, 2) }} / 深 {{ fmtNum(item.szse_yi, 2) }}）
          </div>
          <div>
            当日净申赎：<span :class="clsSign(getBarValue(item))">
              <strong>{{ fmtNum(getBarValue(item), 2, true) }}</strong> 亿份
            </span>
          </div>
          <div>统计 ETF 数：{{ item.total_count }}（沪 {{ item.sse_count }} / 深 {{ item.szse_count }}）</div>
        </template>
      </DualChartCanvas>
    </div>

    <div class="top-movers-grid">
      <div class="card">
        <h3 class="pos">当前日期 净申购 Top 15（点击跳转个基走势）</h3>
        <div class="hbar-list">
          <div v-if="!topInflows.length" class="muted-text">暂无数据</div>
          <div
            v-for="x in topInflows"
            :key="`in-${x.market}-${x.code}`"
            class="hbar-item"
            @click="emit('jumpToEtf', { market: x.market, code: x.code })"
          >
            <div class="hbar-label">
              <span class="market-tag">{{ x.market_label }}</span>
              <strong>{{ x.code }}</strong> {{ x.name || "" }}
            </div>
            <div class="hbar-track">
              <div
                class="hbar-fill-in"
                :style="{ width: `${Math.max(4, (Math.abs(x.diff_wan) / maxInflow) * 100).toFixed(1)}%` }"
              ></div>
            </div>
            <div class="hbar-val pos">{{ fmtNum(x.diff_wan, 0, true) }} 万</div>
          </div>
        </div>
      </div>

      <div class="card">
        <h3 class="neg">当前日期 净赎回 Top 15（点击跳转个基走势）</h3>
        <div class="hbar-list">
          <div v-if="!topOutflows.length" class="muted-text">暂无数据</div>
          <div
            v-for="x in topOutflows"
            :key="`out-${x.market}-${x.code}`"
            class="hbar-item"
            @click="emit('jumpToEtf', { market: x.market, code: x.code })"
          >
            <div class="hbar-label">
              <span class="market-tag">{{ x.market_label }}</span>
              <strong>{{ x.code }}</strong> {{ x.name || "" }}
            </div>
            <div class="hbar-track">
              <div
                class="hbar-fill-out"
                :style="{ width: `${Math.max(4, (Math.abs(x.diff_wan) / maxOutflow) * 100).toFixed(1)}%` }"
              ></div>
            </div>
            <div class="hbar-val neg">{{ fmtNum(x.diff_wan, 0, true) }} 万</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
