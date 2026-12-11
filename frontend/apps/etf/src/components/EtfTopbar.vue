<script setup>
import { fmtDate } from "@shared/format.js";

defineProps({
  dates: { type: Array, default: () => [] },
  tradeDate: { type: String, default: "" },
  activeTab: { type: String, default: "overview" },
  syncState: { type: Object, default: () => ({ state: "idle", message: "就绪" }) },
  syncDisabled: { type: Boolean, default: false },
});

const emit = defineEmits(["update:tradeDate", "update:activeTab", "triggerSync"]);

const TABS = [
  { key: "overview", label: "资金排行与个基走势" },
  { key: "market", label: "全市场趋势" },
  { key: "status", label: "数据与同步状态" },
];
</script>

<template>
  <header class="topbar">
    <div class="brand">
      <div class="brand-dot"></div>
      <div>
        <h1>沪深 ETF 份额与资金流向看板</h1>
        <p class="subtitle">数据源：上交所 / 深交所官方盘后份额 · 本地 SQLite 实时分析</p>
      </div>
    </div>

    <div class="topbar-controls">
      <label class="date-picker-wrap">
        <span>交易日</span>
        <select :value="tradeDate" @change="emit('update:tradeDate', $event.target.value)">
          <option v-for="d in dates" :key="d" :value="d">{{ fmtDate(d) }}</option>
        </select>
      </label>

      <nav class="tabs">
        <button
          v-for="t in TABS"
          :key="t.key"
          type="button"
          class="tab-btn"
          :class="{ active: activeTab === t.key }"
          @click="emit('update:activeTab', t.key)"
        >
          {{ t.label }}
        </button>
      </nav>

      <div class="sync-box">
        <button
          type="button"
          class="btn-primary"
          :disabled="syncDisabled"
          @click="emit('triggerSync')"
        >
          立即同步交易所数据
        </button>
        <span class="sync-badge" :class="syncState.state">
          {{ syncState.state === "running" ? "同步中..." : syncState.message || "就绪" }}
        </span>
      </div>
    </div>
  </header>
</template>
