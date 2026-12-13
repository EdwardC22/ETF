<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { apiRequest } from "@shared/api.js";
import { downloadCsv } from "@shared/format.js";
import EtfTopbar from "./components/EtfTopbar.vue";
import KpiGrid from "./components/KpiGrid.vue";
import RankingTableCard from "./components/RankingTableCard.vue";
import EtfDetailCard from "./components/EtfDetailCard.vue";
import MarketTrendTab from "./components/MarketTrendTab.vue";
import SyncStatusTab from "./components/SyncStatusTab.vue";

const meta = ref(null);
const tradeDate = ref("");
const activeTab = ref("overview");

const windowVal = ref(1);
const market = ref("all");
const preset = ref("all");
const q = ref("");
const sort = ref("diff_wan");
const order = ref("desc");
const rankingData = ref(null);

const selectedEtf = ref({ market: "1", code: "510300" });
const etfData = ref(null);
const etfError = ref("");
const etfRange = ref("1Y");
const showMa5 = ref(true);
const showMa20 = ref(true);

const marketRange = ref("1Y");
const marketSeries = ref("total");
const marketTrendData = ref(null);

const statusData = ref(null);
const syncState = ref({ state: "idle", message: "就绪" });
const syncDisabled = ref(false);
let syncPollTimer = null;
let isBootstrapping = false;
let rankingSeq = 0;
let etfSeq = 0;
let marketSeq = 0;

const recentDates = computed(() => (meta.value?.dates || []).slice(0, 120));

async function loadRanking() {
  const seq = ++rankingSeq;
  const qs = new URLSearchParams({
    date: tradeDate.value || "",
    window: String(windowVal.value),
    market: market.value,
    preset: preset.value,
    q: q.value,
    sort: sort.value,
    order: order.value,
    limit: "300",
  });
  const data = await apiRequest(`/api/ranking?${qs.toString()}`);
  if (seq !== rankingSeq) return;
  rankingData.value = data;
}

async function loadSelectedEtf() {
  if (!selectedEtf.value) return;
  const seq = ++etfSeq;
  const { market: mkt, code } = selectedEtf.value;
  etfError.value = "";
  try {
    const data = await apiRequest(
      `/api/etf?market=${mkt}&code=${code}&range=${etfRange.value}`
    );
    if (seq !== etfSeq) return;
    etfData.value = data;
  } catch (err) {
    if (seq !== etfSeq) return;
    etfError.value = err.message;
  }
}

async function loadMarketTrend() {
  const seq = ++marketSeq;
  const data = await apiRequest(`/api/market-trend?range=${marketRange.value}`);
  if (seq !== marketSeq) return;
  marketTrendData.value = data;
}

async function loadStatus() {
  statusData.value = await apiRequest("/api/status");
}

function onSortChange(col) {
  if (sort.value === col) {
    order.value = order.value === "desc" ? "asc" : "desc";
  } else {
    sort.value = col;
    order.value = col === "code" ? "asc" : "desc";
  }
}

function jumpToEtf(target) {
  selectedEtf.value = target;
  activeTab.value = "overview";
}

function exportCurrentCsv() {
  const items = rankingData.value?.items || [];
  if (!items.length) return;
  const headers = [
    "交易日", "市场", "ETF代码", "ETF简称",
    "最新份额(亿份)", "份额变动(万份)", "变动率(%)",
    "连增减天数", "单位净值", "估算规模(亿元)",
  ];
  const rows = items.map((r) => [
    tradeDate.value || "",
    r.market_label,
    r.code,
    `"${(r.name || "").replace(/"/g, '""')}"`,
    r.shares_yi,
    r.diff_wan ?? "",
    r.pct_change ?? "",
    r.streak,
    r.nav ?? "",
    r.scale_yi ?? "",
  ]);
  downloadCsv(
    `etf_ranking_${tradeDate.value || "latest"}_${windowVal.value}d.csv`,
    headers,
    rows
  );
}

async function triggerSync() {
  syncDisabled.value = true;
  syncState.value = { state: "running", message: "同步中..." };
  try {
    const resp = await fetch("/api/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ catchup: true }),
    });
    const data = await resp.json();
    syncState.value = {
      state: "running",
      message: data.message || "同步进行中",
    };
    startSyncPolling();
  } catch (err) {
    syncDisabled.value = false;
    syncState.value = { state: "error", message: err.message };
  }
}

function startSyncPolling() {
  clearInterval(syncPollTimer);
  syncPollTimer = setInterval(async () => {
    try {
      const s = await apiRequest("/api/sync/status");
      syncState.value = {
        state: s.state,
        message: s.state === "running" ? "同步中..." : s.message,
      };
      if (s.state !== "running") {
        clearInterval(syncPollTimer);
        syncDisabled.value = false;
        await bootstrapData();
      }
    } catch (_) {}
  }, 1500);
}

async function bootstrapData() {
  const m = await apiRequest("/api/meta");
  isBootstrapping = true;
  try {
    meta.value = m;
    tradeDate.value = m.latest_date;
    await nextTick();
  } finally {
    isBootstrapping = false;
  }
  await Promise.all([loadRanking(), loadSelectedEtf()]);
}

watch([tradeDate, windowVal, market, preset, q, sort, order], () => {
  if (meta.value && !isBootstrapping) loadRanking();
});

watch([selectedEtf, etfRange], () => {
  if (meta.value && !isBootstrapping) loadSelectedEtf();
});

watch(marketRange, () => {
  if (activeTab.value === "market") loadMarketTrend();
});

watch(activeTab, (tab) => {
  if (tab === "market") loadMarketTrend();
  if (tab === "status") loadStatus();
});

onMounted(async () => {
  try {
    await bootstrapData();
    const s = await apiRequest("/api/sync/status");
    if (s.state === "running") {
      syncDisabled.value = true;
      syncState.value = { state: "running", message: "同步中..." };
      startSyncPolling();
    }
  } catch (err) {
    alert("看板初始化失败: " + err.message);
  }
});

onBeforeUnmount(() => {
  clearInterval(syncPollTimer);
});
</script>

<template>
  <EtfTopbar
    v-model:trade-date="tradeDate"
    v-model:active-tab="activeTab"
    :dates="recentDates"
    :sync-state="syncState"
    :sync-disabled="syncDisabled"
    @trigger-sync="triggerSync"
  />

  <main class="container">
    <section v-show="activeTab === 'overview'" class="tab-panel active">
      <KpiGrid :ranking-data="rankingData" />

      <div class="workspace-split">
        <RankingTableCard
          v-model:window-val="windowVal"
          v-model:market="market"
          v-model:preset="preset"
          v-model:q="q"
          :sort="sort"
          :order="order"
          :items="rankingData?.items || []"
          :total-filtered="rankingData?.total_filtered || 0"
          :selected-etf="selectedEtf"
          @sort-change="onSortChange"
          @select-etf="selectedEtf = $event"
          @export-csv="exportCurrentCsv"
        />

        <EtfDetailCard
          v-model:etf-range="etfRange"
          v-model:show-ma5="showMa5"
          v-model:show-ma20="showMa20"
          :etf-data="etfData"
          :etf-error="etfError"
        />
      </div>
    </section>

    <section v-show="activeTab === 'market'" class="tab-panel active">
      <MarketTrendTab
        v-model:market-series="marketSeries"
        v-model:market-range="marketRange"
        :trend-series="marketTrendData?.series || []"
        :top-inflows="rankingData?.top_inflows || []"
        :top-outflows="rankingData?.top_outflows || []"
        @jump-to-etf="jumpToEtf"
      />
    </section>

    <section v-show="activeTab === 'status'" class="tab-panel active">
      <SyncStatusTab :status-data="statusData" @refresh="loadStatus" />
    </section>
  </main>
</template>
