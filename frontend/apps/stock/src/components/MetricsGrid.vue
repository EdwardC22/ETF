<script setup>
import { computed } from "vue";
import { fmtAmountWan, fmtNum, fmtVol } from "@shared/format.js";

const props = defineProps({
  quote: { type: Object, default: null },
  klineSummary: { type: Object, default: null },
});

const range52wText = computed(() => {
  const q = props.quote;
  if (q && q.low_52w !== null && q.low_52w !== undefined && q.high_52w !== null && q.high_52w !== undefined) {
    return `${fmtNum(q.low_52w, 2)} ~ ${fmtNum(q.high_52w, 2)}`;
  }
  const s = props.klineSummary;
  if (s && s.low_52w !== null && s.low_52w !== undefined && s.high_52w !== null && s.high_52w !== undefined) {
    return `${fmtNum(s.low_52w, 2)} ~ ${fmtNum(s.high_52w, 2)}`;
  }
  return "--";
});
</script>

<template>
  <div class="metrics-grid">
    <div class="mini-stat"><span>成交量</span><strong>{{ fmtVol(quote?.volume, quote?.volume_unit || "") }}</strong></div>
    <div class="mini-stat"><span>成交额</span><strong>{{ fmtAmountWan(quote?.amount_wan) }}</strong></div>
    <div class="mini-stat">
      <span>换手率</span>
      <strong>{{ quote?.turnover_rate === null || quote?.turnover_rate === undefined ? "--" : `${fmtNum(quote.turnover_rate, 2)}%` }}</strong>
    </div>
    <div class="mini-stat">
      <span>振幅</span>
      <strong>{{ quote?.amplitude === null || quote?.amplitude === undefined ? "--" : `${fmtNum(quote.amplitude, 2)}%` }}</strong>
    </div>
    <div class="mini-stat"><span>量比</span><strong>{{ fmtNum(quote?.vol_ratio, 2) }}</strong></div>
    <div class="mini-stat"><span>市盈率 PE(TTM)</span><strong>{{ fmtNum(quote?.pe_ttm, 2) }}</strong></div>
    <div class="mini-stat"><span>市净率 PB</span><strong>{{ fmtNum(quote?.pb, 2) }}</strong></div>
    <div class="mini-stat">
      <span>总市值</span>
      <strong>{{ quote?.total_mv_yi === null || quote?.total_mv_yi === undefined ? "--" : `${fmtNum(quote.total_mv_yi, 2)} 亿` }}</strong>
    </div>
    <div class="mini-stat">
      <span>流通市值</span>
      <strong>{{ quote?.circ_mv_yi === null || quote?.circ_mv_yi === undefined ? "--" : `${fmtNum(quote.circ_mv_yi, 2)} 亿` }}</strong>
    </div>
    <div class="mini-stat"><span>52周区间</span><strong>{{ range52wText }}</strong></div>
  </div>
</template>
