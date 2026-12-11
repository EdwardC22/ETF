<script setup>
import { clsSign, fmtNum } from "@shared/format.js";

defineProps({
  summary: { type: Object, default: null },
});
</script>

<template>
  <div v-if="summary" class="card etf-share-card">
    <div class="etf-share-head">
      <strong>本地 ETF 份额联动洞察</strong>
      <span class="muted-text">本地数据库最新交易日: {{ summary.latest_date }}</span>
    </div>
    <div class="etf-share-grid">
      <div class="mini-stat">
        <span>最新份额</span>
        <strong>{{ fmtNum(summary.latest_shares_yi, 3) }} 亿份</strong>
      </div>
      <div class="mini-stat">
        <span>1日净申赎</span>
        <strong :class="clsSign(summary.diff_1d_wan)">
          {{ summary.diff_1d_wan === null || summary.diff_1d_wan === undefined ? "--" : `${fmtNum(summary.diff_1d_wan, 2, true)} 万份 (${fmtNum(summary.pct_1d, 2, true)}%)` }}
        </strong>
      </div>
      <div class="mini-stat">
        <span>连续申赎趋势</span>
        <strong :class="clsSign(summary.streak)">
          {{ summary.streak === 0 ? "持平" : `${summary.streak > 0 ? "连增 +" : "连减 "}${summary.streak} 日` }}
        </strong>
      </div>
      <div class="mini-stat">
        <span>净值 / 估算规模</span>
        <strong>
          {{ summary.nav !== null && summary.nav !== undefined ? `${fmtNum(summary.nav, 4)} / ${fmtNum(summary.scale_yi, 2)} 亿` : "--" }}
        </strong>
      </div>
    </div>
  </div>
</template>
