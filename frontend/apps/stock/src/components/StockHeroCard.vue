<script setup>
import { computed } from "vue";
import { clsSign, fmtNum } from "@shared/format.js";

const props = defineProps({
  quote: { type: Object, default: null },
  canExportKline: { type: Boolean, default: false },
});

const emit = defineEmits(["toggleWatchlist", "exportKline"]);

const signCls = computed(() => (props.quote ? clsSign(props.quote.change) : ""));
const metaText = computed(() => {
  const q = props.quote;
  if (!q) return "--";
  const staleTag = q.stale ? " · 离线缓存" : q.cached ? " · 本地缓存" : "";
  return `代码标识: ${q.symbol} · 更新时间: ${q.timestamp || "--"} · 数据源: ${q.source || "--"}${staleTag}`;
});
</script>

<template>
  <div class="card hero-card">
    <div class="hero-top">
      <div class="hero-identity">
        <div class="hero-title-line">
          <span class="market-tag">{{ quote?.market_label || "--" }}</span>
          <h2>{{ quote ? `${quote.name || "--"} (${quote.code || "--"})` : "正在加载股票数据..." }}</h2>
          <span class="muted-text">{{ quote?.english_name || quote?.industry || "" }}</span>
        </div>
        <div class="muted-text hero-meta">{{ metaText }}</div>
      </div>
      <div class="hero-actions">
        <button
          type="button"
          class="btn-secondary"
          :class="{ 'active-star': Boolean(quote?.in_watchlist) }"
          :disabled="!quote"
          @click="emit('toggleWatchlist')"
        >
          {{ quote?.in_watchlist ? "★ 已加自选" : "☆ 加自选" }}
        </button>
        <button
          type="button"
          class="btn-secondary"
          :disabled="!canExportKline"
          @click="emit('exportKline')"
        >
          导出K线CSV
        </button>
      </div>
    </div>

    <div class="hero-quote-row">
      <div class="hero-price-block">
        <span class="hero-price" :class="signCls">{{ fmtNum(quote?.price, 2) }}</span>
        <div class="hero-delta-col">
          <span class="hero-delta" :class="signCls">{{ fmtNum(quote?.change, 2, true) }}</span>
          <span class="hero-delta" :class="signCls">
            {{ quote?.pct_change === null || quote?.pct_change === undefined ? "--" : `${fmtNum(quote.pct_change, 2, true)}%` }}
          </span>
        </div>
        <span class="currency-pill">{{ quote?.currency || "CNY" }}</span>
      </div>

      <div class="ohlc-strip">
        <div class="ohlc-item"><span>今开</span><strong>{{ fmtNum(quote?.open, 2) }}</strong></div>
        <div class="ohlc-item"><span>昨收</span><strong>{{ fmtNum(quote?.prev_close, 2) }}</strong></div>
        <div class="ohlc-item"><span>最高</span><strong>{{ fmtNum(quote?.high, 2) }}</strong></div>
        <div class="ohlc-item"><span>最低</span><strong>{{ fmtNum(quote?.low, 2) }}</strong></div>
        <div class="ohlc-item">
          <span>涨停</span>
          <strong class="pos">{{ quote?.limit_up === null || quote?.limit_up === undefined ? "--" : fmtNum(quote.limit_up, 2) }}</strong>
        </div>
        <div class="ohlc-item">
          <span>跌停</span>
          <strong class="neg">{{ quote?.limit_down === null || quote?.limit_down === undefined ? "--" : fmtNum(quote.limit_down, 2) }}</strong>
        </div>
      </div>
    </div>
  </div>
</template>
