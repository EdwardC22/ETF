<script setup>
import { computed, onBeforeUnmount, ref } from "vue";
import { clsSign, fmtNum } from "@shared/format.js";

const props = defineProps({
  windowVal: { type: Number, default: 1 },
  market: { type: String, default: "all" },
  preset: { type: String, default: "all" },
  q: { type: String, default: "" },
  sort: { type: String, default: "diff_wan" },
  order: { type: String, default: "desc" },
  items: { type: Array, default: () => [] },
  totalFiltered: { type: Number, default: 0 },
  selectedEtf: { type: Object, default: () => ({ market: "1", code: "510300" }) },
});

const emit = defineEmits([
  "update:windowVal",
  "update:market",
  "update:preset",
  "update:q",
  "sortChange",
  "selectEtf",
  "exportCsv",
]);

const WINDOWS = [
  { value: 1, label: "1日" },
  { value: 5, label: "5日" },
  { value: 10, label: "10日" },
  { value: 20, label: "20日" },
  { value: 60, label: "60日" },
];
const MARKETS = [
  { value: "all", label: "全部" },
  { value: "1", label: "沪市" },
  { value: "0", label: "深市" },
];
const PRESETS = [
  { value: "all", label: "全部" },
  { value: "inflow", label: "净申购" },
  { value: "outflow", label: "净赎回" },
  { value: "streak_in", label: "连增≥3日" },
  { value: "streak_out", label: "连减≥3日" },
  { value: "large", label: "大份额≥50亿" },
  { value: "mover", label: "异动≥5%" },
];
const COLUMNS = [
  { key: "code", label: "代码 / 简称", cls: "" },
  { key: "shares_yi", label: "最新份额(亿)", cls: "num" },
  { key: "diff_wan", label: "份额变动(万份)", cls: "num" },
  { key: "pct_change", label: "变动率", cls: "num" },
  { key: "streak", label: "连增/减", cls: "num" },
  { key: "scale_yi", label: "估算规模(亿)", cls: "num" },
];

const searchText = ref(props.q);
let searchTimer = null;

function onSearchInput(val) {
  searchText.value = val;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    emit("update:q", val);
  }, 150);
}

const countInfo = computed(
  () => `显示 ${props.items.length} / 匹配 ${props.totalFiltered} 只`
);

function sparklinePoints(values) {
  if (!values || values.length < 2) return "";
  const w = 78;
  const h = 22;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  return values
    .map((v, i) => {
      const x = (i / (values.length - 1)) * (w - 4) + 2;
      const y = h - 3 - ((v - min) / span) * (h - 6);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

function sparklineColor(values) {
  if (!values || values.length < 2) return "#38bdf8";
  return values[values.length - 1] >= values[0] ? "#f43f5e" : "#10b981";
}

onBeforeUnmount(() => {
  clearTimeout(searchTimer);
});
</script>

<template>
  <div class="card panel-left">
    <div class="panel-header">
      <div class="pill-row">
        <span class="pill-title">统计周期</span>
        <div class="pill-group">
          <button
            v-for="w in WINDOWS"
            :key="w.value"
            type="button"
            class="pill"
            :class="{ active: windowVal === w.value }"
            @click="emit('update:windowVal', w.value)"
          >
            {{ w.label }}
          </button>
        </div>

        <span class="pill-title">市场</span>
        <div class="pill-group">
          <button
            v-for="m in MARKETS"
            :key="m.value"
            type="button"
            class="pill"
            :class="{ active: market === m.value }"
            @click="emit('update:market', m.value)"
          >
            {{ m.label }}
          </button>
        </div>
      </div>

      <div class="pill-row">
        <div class="pill-group">
          <button
            v-for="p in PRESETS"
            :key="p.value"
            type="button"
            class="pill"
            :class="{ active: preset === p.value }"
            @click="emit('update:preset', p.value)"
          >
            {{ p.label }}
          </button>
        </div>
      </div>

      <div class="toolbar-row">
        <input
          :value="searchText"
          type="search"
          placeholder="搜索 ETF 代码或简称（如 510300 / 科创 / 半导体）"
          @input="onSearchInput($event.target.value)"
        />
        <span class="muted-text">{{ countInfo }}</span>
        <button type="button" class="btn-secondary" @click="emit('exportCsv')">导出当前CSV</button>
      </div>
    </div>

    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th
              v-for="col in COLUMNS"
              :key="col.key"
              :class="[col.cls, { 'active-sort': sort === col.key }]"
              @click="emit('sortChange', col.key)"
            >
              {{ col.label }}{{ sort === col.key ? (order === "desc" ? " ↓" : " ↑") : "" }}
            </th>
            <th class="center">近20日走势</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!items.length">
            <td colspan="7" class="center muted-text">无符合条件的数据</td>
          </tr>
          <tr
            v-for="r in items"
            :key="`${r.market}-${r.code}`"
            :class="{ selected: selectedEtf?.market === r.market && selectedEtf?.code === r.code }"
            @click="emit('selectEtf', { market: r.market, code: r.code })"
          >
            <td>
              <div class="code-cell">
                <span class="market-tag">{{ r.market_label }}</span>
                <strong>{{ r.code }}</strong>
                <span class="etf-name" :title="r.name">{{ r.name || "--" }}</span>
              </div>
            </td>
            <td class="num">{{ fmtNum(r.shares_yi, 2) }}</td>
            <td class="num" :class="clsSign(r.diff_wan)">{{ fmtNum(r.diff_wan, 2, true) }}</td>
            <td class="num" :class="clsSign(r.pct_change)">
              {{ r.pct_change === null ? "--" : `${fmtNum(r.pct_change, 2, true)}%` }}
            </td>
            <td class="num">
              <span v-if="r.streak > 0" class="streak-badge streak-in">+{{ r.streak }}日</span>
              <span v-else-if="r.streak < 0" class="streak-badge streak-out">{{ r.streak }}日</span>
              <span v-else class="muted-text">0</span>
            </td>
            <td class="num">{{ r.scale_yi === null ? "--" : fmtNum(r.scale_yi, 2) }}</td>
            <td class="center">
              <svg
                v-if="r.sparkline && r.sparkline.length >= 2"
                width="78"
                height="22"
                viewBox="0 0 78 22"
              >
                <polyline
                  fill="none"
                  :stroke="sparklineColor(r.sparkline)"
                  stroke-width="1.5"
                  :points="sparklinePoints(r.sparkline)"
                />
              </svg>
              <span v-else class="muted-text">--</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
