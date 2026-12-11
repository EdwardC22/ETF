<script setup>
import { computed } from "vue";
import { clsSign, fmtNum, fmtVol } from "@shared/format.js";

const props = defineProps({
  quote: { type: Object, default: null },
  klineSummary: { type: Object, default: null },
});

const asksReversed = computed(() => [...(props.quote?.asks || [])].reverse());
const bids = computed(() => props.quote?.bids || []);
const hasOrderBook = computed(() => asksReversed.value.length > 0 || bids.value.length > 0);

const maxBookVol = computed(() => {
  const vols = [...asksReversed.value, ...bids.value].map((x) => x.volume || 0);
  return Math.max(1, ...vols);
});

const outerPct = computed(() => {
  const outV = props.quote?.outer_vol || 0;
  const inV = props.quote?.inner_vol || 0;
  const tot = Math.max(1, outV + inV);
  return (outV / tot) * 100;
});

const innerPct = computed(() => {
  const outV = props.quote?.outer_vol || 0;
  const inV = props.quote?.inner_vol || 0;
  const tot = Math.max(1, outV + inV);
  return (inV / tot) * 100;
});

const low52 = computed(() => props.quote?.low_52w ?? props.klineSummary?.low_52w ?? null);
const high52 = computed(() => props.quote?.high_52w ?? props.klineSummary?.high_52w ?? null);
const pct52 = computed(() => {
  if (props.klineSummary?.percentile_52w !== undefined && props.klineSummary?.percentile_52w !== null) {
    return props.klineSummary.percentile_52w;
  }
  if (low52.value !== null && high52.value !== null && high52.value > low52.value && props.quote?.price !== null && props.quote?.price !== undefined) {
    return Math.max(0, Math.min(100, ((props.quote.price - low52.value) / (high52.value - low52.value)) * 100));
  }
  return null;
});
</script>

<template>
  <div class="card side-card">
    <div class="card-head">
      <h3>{{ hasOrderBook ? "五档盘口与内外盘" : "区间统计与 52 周分位" }}</h3>
    </div>

    <div class="side-info-body">
      <div v-if="!quote" class="muted-text">加载中...</div>

      <template v-else-if="hasOrderBook">
        <div class="book-section">
          <div v-if="!asksReversed.length" class="muted-text">暂无卖盘</div>
          <div v-for="r in asksReversed" :key="`a-${r.level}`" class="book-row">
            <div
              class="book-bar ask"
              :style="{ width: `${Math.max(4, ((r.volume || 0) / maxBookVol) * 100).toFixed(1)}%` }"
            ></div>
            <span class="muted-text">卖{{ r.level }}</span>
            <span class="neg">{{ fmtNum(r.price, 2) }}</span>
            <span style="text-align: right">{{ fmtNum(r.volume, 0) }}</span>
          </div>
        </div>

        <div class="book-divider"></div>

        <div class="book-section">
          <div v-if="!bids.length" class="muted-text">暂无买盘</div>
          <div v-for="r in bids" :key="`b-${r.level}`" class="book-row">
            <div
              class="book-bar bid"
              :style="{ width: `${Math.max(4, ((r.volume || 0) / maxBookVol) * 100).toFixed(1)}%` }"
            ></div>
            <span class="muted-text">买{{ r.level }}</span>
            <span class="pos">{{ fmtNum(r.price, 2) }}</span>
            <span style="text-align: right">{{ fmtNum(r.volume, 0) }}</span>
          </div>
        </div>

        <div class="oi-summary">
          <div class="muted-text">主动买(外盘) vs 主动卖(内盘)</div>
          <div class="oi-bar">
            <span class="oi-outer" :style="{ width: `${outerPct.toFixed(1)}%` }"></span>
            <span class="oi-inner" :style="{ width: `${innerPct.toFixed(1)}%` }"></span>
          </div>
          <div class="oi-labels">
            <span class="pos">外盘 {{ fmtVol(quote.outer_vol) }}</span>
            <span class="neg">内盘 {{ fmtVol(quote.inner_vol) }}</span>
          </div>
        </div>
      </template>

      <div v-else class="range-stat-list">
        <div class="range-stat-row">
          <span class="muted-text">K线区间</span>
          <strong>{{ klineSummary?.first_date || "--" }} ~ {{ klineSummary?.latest_date || "--" }}</strong>
        </div>
        <div class="range-stat-row">
          <span class="muted-text">区间涨跌幅</span>
          <strong :class="clsSign(klineSummary?.period_return_pct)">
            {{ klineSummary?.period_return_pct === null || klineSummary?.period_return_pct === undefined ? "--" : `${fmtNum(klineSummary.period_return_pct, 2, true)}%` }}
          </strong>
        </div>
        <div class="range-stat-row">
          <span class="muted-text">区间最高 / 最低</span>
          <strong>{{ fmtNum(klineSummary?.period_high, 2) }} / {{ fmtNum(klineSummary?.period_low, 2) }}</strong>
        </div>
        <div class="range-stat-row">
          <span class="muted-text">日均成交量</span>
          <strong>{{ fmtVol(klineSummary?.avg_volume) }}</strong>
        </div>
        <div class="range-stat-row" style="flex-direction: column; align-items: stretch">
          <div style="display: flex; justify-content: space-between">
            <span class="muted-text">52周价格分位</span>
            <strong>{{ pct52 === null || pct52 === undefined ? "--" : `${fmtNum(pct52, 1)}%` }}</strong>
          </div>
          <div class="pct-track">
            <div
              class="pct-fill"
              :style="{ width: `${Math.max(0, Math.min(100, pct52 || 0)).toFixed(1)}%` }"
            ></div>
          </div>
          <div
            style="display: flex; justify-content: space-between; font-size: 11px; margin-top: 4px"
            class="muted-text"
          >
            <span>低 {{ fmtNum(low52, 2) }}</span>
            <span>高 {{ fmtNum(high52, 2) }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
