<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { apiRequest } from "@shared/api.js";
import { downloadCsv } from "@shared/format.js";
import TopSearchBar from "./components/TopSearchBar.vue";
import StockSidebar from "./components/StockSidebar.vue";
import StockHeroCard from "./components/StockHeroCard.vue";
import EtfShareBanner from "./components/EtfShareBanner.vue";
import MetricsGrid from "./components/MetricsGrid.vue";
import StockChartCard from "./components/StockChartCard.vue";
import SideInfoPanel from "./components/SideInfoPanel.vue";
import FundFlowCard from "./components/FundFlowCard.vue";
import KlineTableCard from "./components/KlineTableCard.vue";

const currentSymbol = ref(null);
const quote = ref(null);
const kline = ref(null);
const intraday = ref(null);
const fundFlow = ref(null);

const chartMode = ref("day");
const adjust = ref("qfq");
const count = ref(250);
const subIndicator = ref("vol");
const showMa5 = ref(true);
const showMa10 = ref(true);
const showMa20 = ref(true);
const showMa60 = ref(false);

const watchlist = ref([]);
const history = ref([]);
const popular = ref([]);
const autoRefresh = ref(false);
const banner = ref({ msg: "", isError: false });

let querySeq = 0;
let chartSeq = 0;
let autoRefreshTimer = null;

const flowByDate = computed(() => {
  const ff = fundFlow.value;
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
});

const lastHistFlowDate = computed(() => {
  const hist = fundFlow.value?.history || [];
  return hist.length ? hist[hist.length - 1].date : "";
});

function showBanner(msg, isError = false) {
  banner.value = { msg: msg || "", isError: Boolean(isError) };
}

async function refreshSidebars(withQuotes = true) {
  try {
    const [wl, hist] = await Promise.all([
      apiRequest(`/api/watchlist?quotes=${withQuotes ? "1" : "0"}`),
      apiRequest("/api/history?limit=12"),
    ]);
    watchlist.value = wl.items || [];
    history.value = hist.items || [];
  } catch (_) {}
}

async function loadChart(forceRefresh = false, seq = querySeq) {
  if (!currentSymbol.value) return;
  const isIntraday = chartMode.value === "intraday";
  const cSeq = ++chartSeq;
  try {
    if (isIntraday) {
      const data = await apiRequest(
        `/api/stock/intraday?symbol=${encodeURIComponent(currentSymbol.value)}`
      );
      if (seq !== querySeq || cSeq !== chartSeq) return;
      intraday.value = data;
    } else {
      const qs = new URLSearchParams({
        symbol: currentSymbol.value,
        period: chartMode.value,
        adjust: adjust.value,
        count: String(count.value),
        refresh: forceRefresh ? "1" : "0",
      });
      const data = await apiRequest(`/api/stock/kline?${qs.toString()}`);
      if (seq !== querySeq || cSeq !== chartSeq) return;
      kline.value = data;
    }
  } catch (err) {
    if (seq !== querySeq || cSeq !== chartSeq) return;
    if (isIntraday) {
      intraday.value = { points: [] };
    } else {
      kline.value = { bars: [], summary: {} };
    }
    showBanner(`图表加载失败: ${err.message}`, true);
  }
}

async function loadFundFlow(symbol, forceRefresh = false, seq = querySeq) {
  if (!symbol) return;
  try {
    const qs = new URLSearchParams({
      symbol,
      days: "30",
      refresh: forceRefresh ? "1" : "0",
    });
    const data = await apiRequest(`/api/stock/fundflow?${qs.toString()}`);
    if (seq !== querySeq) return;
    fundFlow.value = data;
  } catch (err) {
    if (seq !== querySeq) return;
    fundFlow.value = { available: false, reason: `资金流向加载失败: ${err.message}` };
  }
}

async function queryStock(rawSymbol, forceRefresh = false) {
  const query = (rawSymbol || "").trim();
  if (!query) return;
  const seq = ++querySeq;
  try {
    const q = await apiRequest(
      `/api/stock/quote?symbol=${encodeURIComponent(query)}&refresh=${forceRefresh ? "1" : "0"}`
    );
    if (seq !== querySeq) return;
    currentSymbol.value = q.symbol;
    quote.value = q;
    const url = new URL(window.location.href);
    url.searchParams.set("symbol", q.symbol);
    window.history.replaceState(null, "", url.toString());

    if (q.stale) {
      showBanner(`当前无法连接实时行情源，已自动展示 ${q.timestamp || "最近"} 的本地缓存数据。`, false);
    } else {
      showBanner("");
    }

    await Promise.all([
      loadChart(forceRefresh, seq),
      loadFundFlow(q.symbol, forceRefresh, seq),
      refreshSidebars(true),
    ]);
  } catch (err) {
    if (seq !== querySeq) return;
    showBanner(`查询 "${query}" 失败: ${err.message}`, true);
  }
}

async function toggleWatchlist() {
  const q = quote.value;
  if (!q) return;
  try {
    if (q.in_watchlist) {
      await apiRequest(`/api/watchlist?symbol=${encodeURIComponent(q.symbol)}`, {
        method: "DELETE",
      });
      quote.value = { ...q, in_watchlist: false };
    } else {
      await apiRequest("/api/watchlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: q.symbol, name: q.name }),
      });
      quote.value = { ...q, in_watchlist: true };
    }
    await refreshSidebars(true);
  } catch (err) {
    showBanner(`自选股操作失败: ${err.message}`, true);
  }
}

async function removeWatchlist(sym) {
  try {
    await apiRequest(`/api/watchlist?symbol=${encodeURIComponent(sym)}`, {
      method: "DELETE",
    });
    if (quote.value && quote.value.symbol === sym) {
      quote.value = { ...quote.value, in_watchlist: false };
    }
    await refreshSidebars(true);
  } catch (err) {
    showBanner(`移除自选失败: ${err.message}`, true);
  }
}

async function clearHistory() {
  try {
    await apiRequest("/api/history", { method: "DELETE" });
    history.value = [];
  } catch (err) {
    showBanner(`清空历史失败: ${err.message}`, true);
  }
}

function exportKlineCsv() {
  const bars = (kline.value && kline.value.bars) || [];
  if (!bars.length || !quote.value) return;
  const headers = [
    "日期", "代码", "名称", "开盘", "收盘", "最高", "最低",
    "涨跌幅(%)", "振幅(%)", "成交量", "MA5", "MA10", "MA20", "MA60", "RSI14",
  ];
  const rows = bars.map((b) => [
    b.date,
    quote.value.code,
    `"${(quote.value.name || "").replace(/"/g, '""')}"`,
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
  ]);
  downloadCsv(`${quote.value.symbol}_${chartMode.value}_${adjust.value}.csv`, headers, rows);
}

watch([chartMode, adjust, count], () => {
  if (currentSymbol.value) {
    loadChart(false, querySeq);
  }
});

watch(autoRefresh, (enabled) => {
  clearInterval(autoRefreshTimer);
  if (enabled) {
    autoRefreshTimer = setInterval(() => {
      if (currentSymbol.value) queryStock(currentSymbol.value, true);
    }, 10000);
  }
});

onMounted(async () => {
  try {
    const [popRes, wlRes, histRes] = await Promise.all([
      apiRequest("/api/popular"),
      apiRequest("/api/watchlist?quotes=1"),
      apiRequest("/api/history?limit=12"),
    ]);
    popular.value = popRes.items || [];
    watchlist.value = wlRes.items || [];
    history.value = histRes.items || [];

    const params = new URLSearchParams(window.location.search);
    const initialSymbol =
      params.get("symbol") ||
      (watchlist.value.length ? watchlist.value[0].symbol : "sh600519");
    await queryStock(initialSymbol, false);
  } catch (err) {
    showBanner(`应用初始化失败: ${err.message}`, true);
  }
});

onBeforeUnmount(() => {
  clearInterval(autoRefreshTimer);
});
</script>

<template>
  <TopSearchBar
    v-model:auto-refresh="autoRefresh"
    @select="(sym) => queryStock(sym, false)"
    @refresh="currentSymbol && queryStock(currentSymbol, true)"
  />

  <main class="app-layout">
    <StockSidebar
      :watchlist="watchlist"
      :history="history"
      :popular="popular"
      :current-symbol="currentSymbol"
      @select="(sym) => queryStock(sym, false)"
      @remove-watchlist="removeWatchlist"
      @clear-history="clearHistory"
    />

    <section class="main-stage">
      <div v-if="banner.msg" class="status-banner" :class="{ error: banner.isError }">
        {{ banner.msg }}
      </div>

      <StockHeroCard
        :quote="quote"
        :can-export-kline="Boolean(kline?.bars?.length)"
        @toggle-watchlist="toggleWatchlist"
        @export-kline="exportKlineCsv"
      />

      <EtfShareBanner :summary="quote?.etf_shares_summary || null" />

      <MetricsGrid :quote="quote" :kline-summary="kline?.summary || null" />

      <div class="detail-split">
        <StockChartCard
          :symbol="currentSymbol || ''"
          v-model:chart-mode="chartMode"
          v-model:adjust="adjust"
          v-model:count="count"
          v-model:sub-indicator="subIndicator"
          v-model:show-ma5="showMa5"
          v-model:show-ma10="showMa10"
          v-model:show-ma20="showMa20"
          v-model:show-ma60="showMa60"
          :bars="kline?.bars || []"
          :intraday="intraday"
          :flow-by-date="flowByDate"
          :fund-flow-today="fundFlow?.available ? fundFlow.today : null"
          :last-hist-flow-date="lastHistFlowDate"
        />

        <SideInfoPanel :quote="quote" :kline-summary="kline?.summary || null" />
      </div>

      <FundFlowCard :fund-flow="fundFlow" :quote="quote" />

      <KlineTableCard
        :kline="kline"
        :flow-by-date="flowByDate"
        :fund-flow-today="fundFlow?.available ? fundFlow.today : null"
        :last-hist-flow-date="lastHistFlowDate"
      />
    </section>
  </main>
</template>
