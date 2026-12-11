<script setup>
import { computed } from "vue";
import { clsSign, fmtDate, fmtNum } from "@shared/format.js";

const props = defineProps({
  rankingData: { type: Object, default: null },
});

const kpi = computed(() => props.rankingData?.kpi || null);

const breadthPcts = computed(() => {
  const k = kpi.value;
  if (!k) return { inPct: 0, flatPct: 0, outPct: 0 };
  const tot = Math.max(1, (k.inflow_count || 0) + (k.flat_count || 0) + (k.outflow_count || 0));
  return {
    inPct: ((k.inflow_count || 0) / tot) * 100,
    flatPct: ((k.flat_count || 0) / tot) * 100,
    outPct: ((k.outflow_count || 0) / tot) * 100,
  };
});
</script>

<template>
  <div class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">跟踪 ETF 总数</div>
      <div class="kpi-value">{{ kpi ? `${kpi.total_etfs} 只` : "--" }}</div>
      <div class="kpi-sub">{{ kpi ? `沪 ${kpi.sse_count} / 深 ${kpi.szse_count}` : "沪 -- / 深 --" }}</div>
    </div>

    <div class="kpi-card">
      <div class="kpi-label">全市场总份额</div>
      <div class="kpi-value">{{ kpi ? `${fmtNum(kpi.total_shares_yi, 2)} 亿份` : "--" }}</div>
      <div class="kpi-sub">统计日期 {{ fmtDate(rankingData?.trade_date) }}</div>
    </div>

    <div class="kpi-card">
      <div class="kpi-label">{{ rankingData ? `${rankingData.window}日区间净申赎` : "区间净申赎" }}</div>
      <div class="kpi-value" :class="clsSign(kpi?.total_diff_yi)">
        {{ kpi ? `${fmtNum(kpi.total_diff_yi, 2, true)} 亿份` : "--" }}
      </div>
      <div class="kpi-sub">
        {{ rankingData?.lookback_date ? `基期 ${fmtDate(rankingData.lookback_date)}` : "对比前一交易日" }}
      </div>
    </div>

    <div class="kpi-card">
      <div class="kpi-label">申赎家数分布</div>
      <div class="kpi-value kpi-ratio-text">
        <template v-if="kpi">
          <span class="pos">增 {{ kpi.inflow_count }}</span> /
          <span class="muted-text">平 {{ kpi.flat_count }}</span> /
          <span class="neg">减 {{ kpi.outflow_count }}</span>
        </template>
        <template v-else>--</template>
      </div>
      <div class="breadth-bar">
        <span class="bar-in" :style="{ width: `${breadthPcts.inPct}%` }"></span>
        <span class="bar-flat" :style="{ width: `${breadthPcts.flatPct}%` }"></span>
        <span class="bar-out" :style="{ width: `${breadthPcts.outPct}%` }"></span>
      </div>
    </div>

    <div class="kpi-card">
      <div class="kpi-label">连续申赎动向</div>
      <div class="kpi-value">
        <span v-if="kpi" class="pos">连增≥3日 {{ kpi.streak_in_3plus }} 只</span>
        <template v-else>--</template>
      </div>
      <div class="kpi-sub">{{ kpi ? `连减≥3日 ${kpi.streak_out_3plus} 只` : "连减≥3日 -- 只" }}</div>
    </div>
  </div>
</template>
