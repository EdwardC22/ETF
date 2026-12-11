<script setup>
import { computed } from "vue";
import { clsSign, fmtDate, fmtNum } from "@shared/format.js";
import DualChartCanvas from "./DualChartCanvas.vue";

const props = defineProps({
  etfData: { type: Object, default: null },
  etfError: { type: String, default: "" },
  etfRange: { type: String, default: "1Y" },
  showMa5: { type: Boolean, default: true },
  showMa20: { type: Boolean, default: true },
});

const emit = defineEmits(["update:etfRange", "update:showMa5", "update:showMa20"]);

const RANGES = [
  { value: "1M", label: "1月" },
  { value: "3M", label: "3月" },
  { value: "6M", label: "6月" },
  { value: "1Y", label: "1年" },
  { value: "3Y", label: "3年" },
  { value: "ALL", label: "全部" },
];

const summary = computed(() => props.etfData?.summary || null);

const titleText = computed(() => {
  if (props.etfError) return `加载失败: ${props.etfError}`;
  if (!props.etfData) return "请选择左侧 ETF";
  return `${props.etfData.code} ${props.etfData.name || ""}`;
});

const dateRangeText = computed(() => {
  if (!props.etfData || !summary.value) return "--";
  return `历史范围：${fmtDate(summary.value.first_date)} ~ ${fmtDate(summary.value.latest_date)}（共 ${props.etfData.total_points} 个交易日）`;
});

const getLineValue = (d) => d.shares_yi;
const getBarValue = (d) => d.diff_wan;
const getExtraLines = (slice) => {
  const out = [];
  if (props.showMa5) out.push({ color: "#f59e0b", values: slice.map((d) => d.ma5_yi) });
  if (props.showMa20) out.push({ color: "#c084fc", values: slice.map((d) => d.ma20_yi) });
  return out;
};
</script>

<template>
  <div class="card panel-right">
    <div class="etf-detail-head">
      <div>
        <div class="etf-title-line">
          <span class="market-tag">{{ etfData?.market_label || "--" }}</span>
          <h2>{{ titleText }}</h2>
        </div>
        <p class="muted-text">{{ dateRangeText }}</p>
      </div>

      <div class="chart-controls">
        <div class="pill-group">
          <button
            v-for="r in RANGES"
            :key="r.value"
            type="button"
            class="pill"
            :class="{ active: etfRange === r.value }"
            @click="emit('update:etfRange', r.value)"
          >
            {{ r.label }}
          </button>
        </div>
        <label class="chk">
          <input
            type="checkbox"
            :checked="showMa5"
            @change="emit('update:showMa5', $event.target.checked)"
          />
          MA5
        </label>
        <label class="chk">
          <input
            type="checkbox"
            :checked="showMa20"
            @change="emit('update:showMa20', $event.target.checked)"
          />
          MA20
        </label>
      </div>
    </div>

    <div class="etf-stats-grid">
      <div class="mini-stat">
        <span>最新份额</span>
        <strong>{{ summary ? `${fmtNum(summary.latest_shares_yi, 2)} 亿份` : "--" }}</strong>
      </div>
      <div class="mini-stat">
        <span>1日变动</span>
        <strong :class="clsSign(summary?.diff_1d_wan)">
          {{ summary && summary.diff_1d_wan !== null ? `${fmtNum(summary.diff_1d_wan, 0, true)} 万` : "--" }}
        </strong>
      </div>
      <div class="mini-stat">
        <span>5日变动</span>
        <strong :class="clsSign(summary?.diff_5d_wan)">
          {{ summary && summary.diff_5d_wan !== null ? `${fmtNum(summary.diff_5d_wan, 0, true)} 万` : "--" }}
        </strong>
      </div>
      <div class="mini-stat">
        <span>20日变动</span>
        <strong :class="clsSign(summary?.diff_20d_wan)">
          {{ summary && summary.diff_20d_wan !== null ? `${fmtNum(summary.diff_20d_wan, 0, true)} 万` : "--" }}
        </strong>
      </div>
      <div class="mini-stat">
        <span>近1年分位</span>
        <strong>
          {{ summary ? `${summary.percentile_1y}% (${fmtNum(summary.low_1y_yi, 1)}~${fmtNum(summary.high_1y_yi, 1)}亿)` : "--" }}
        </strong>
      </div>
      <div class="mini-stat">
        <span>净值 / 规模</span>
        <strong>
          {{
            summary
              ? summary.latest_nav !== null
                ? `${fmtNum(summary.latest_nav, 4)} / ${fmtNum(summary.latest_scale_yi, 2)}亿`
                : "仅交易所份额"
              : "--"
          }}
        </strong>
      </div>
    </div>

    <DualChartCanvas
      :series="etfData?.series || []"
      top-title="份额走势 (亿份)"
      bot-title="每日净申赎 (万份)"
      :get-line-value="getLineValue"
      :get-bar-value="getBarValue"
      :get-extra-lines="getExtraLines"
      :watch-key="`${showMa5}-${showMa20}`"
    >
      <template #tooltip="{ item }">
        <div><strong>{{ fmtDate(item.date) }}</strong></div>
        <div>份额：<strong>{{ fmtNum(item.shares_yi, 3) }}</strong> 亿份</div>
        <div>
          当日净申赎：<span :class="clsSign(item.diff_wan)">
            <strong>{{ fmtNum(item.diff_wan, 2, true) }}</strong> 万份
            ({{ item.pct === null ? "--" : `${fmtNum(item.pct, 2, true)}%` }})
          </span>
        </div>
        <div>MA5：{{ fmtNum(item.ma5_yi, 3) }} / MA20：{{ fmtNum(item.ma20_yi, 3) }}</div>
        <div v-if="item.nav !== null">
          单位净值：{{ fmtNum(item.nav, 4) }} / 规模：{{ fmtNum(item.scale_yi, 2) }} 亿元
        </div>
      </template>
    </DualChartCanvas>
    <div class="chart-hint">提示：鼠标悬停查看每日明细，滚轮缩放区间，按住拖拽平移，双击恢复全区间</div>
  </div>
</template>
