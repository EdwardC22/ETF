<script setup>
import { computed } from "vue";
import { clsSign, fmtFlowWan, fmtNum, fmtVol } from "@shared/format.js";

const props = defineProps({
  kline: { type: Object, default: null },
  flowByDate: { type: Object, default: () => new Map() },
  fundFlowToday: { type: Object, default: null },
  lastHistFlowDate: { type: String, default: "" },
});

const summaryMeta = computed(() => {
  const bars = (props.kline && props.kline.bars) || [];
  const s = (props.kline && props.kline.summary) || {};
  if (!bars.length) return "暂无数据";
  return `${s.first_date} ~ ${s.latest_date} · 共 ${s.count} 根 · 区间涨跌 ${fmtNum(s.period_return_pct, 2, true)}%`;
});

const recentRows = computed(() => {
  const bars = (props.kline && props.kline.bars) || [];
  const recent = bars.slice(-30).reverse();
  return recent.map((b, idx) => {
    let flow = props.flowByDate && props.flowByDate.get(b.date);
    if (!flow && idx === 0 && props.fundFlowToday) {
      const t = props.fundFlowToday;
      if (t.date && (!props.lastHistFlowDate || t.date > props.lastHistFlowDate)) {
        flow = {
          main_net_wan: t.main ? t.main.net_wan : null,
          retail_net_wan: t.retail ? t.retail.net_wan : null,
        };
      }
    }
    return {
      ...b,
      main_net_wan: flow ? flow.main_net_wan : null,
      retail_net_wan: flow ? flow.retail_net_wan : null,
    };
  });
});
</script>

<template>
  <div class="card kline-table-card">
    <div class="card-head">
      <h3>近期交易明细（最近 30 条）</h3>
      <span class="muted-text">{{ summaryMeta }}</span>
    </div>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th class="num">开盘</th>
            <th class="num">收盘</th>
            <th class="num">最高</th>
            <th class="num">最低</th>
            <th class="num">涨跌幅</th>
            <th class="num">振幅</th>
            <th class="num">成交量</th>
            <th class="num">主力净额</th>
            <th class="num">散户净额</th>
            <th class="num">MA5</th>
            <th class="num">MA20</th>
            <th class="num">RSI14</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!recentRows.length">
            <td colspan="13" class="muted-text">暂无历史交易明细</td>
          </tr>
          <tr v-for="b in recentRows" :key="b.date">
            <td>{{ b.date }}</td>
            <td class="num">{{ fmtNum(b.open, 2) }}</td>
            <td class="num" :class="clsSign(b.pct_change)">{{ fmtNum(b.close, 2) }}</td>
            <td class="num">{{ fmtNum(b.high, 2) }}</td>
            <td class="num">{{ fmtNum(b.low, 2) }}</td>
            <td class="num" :class="clsSign(b.pct_change)">
              {{ b.pct_change === null ? "--" : `${fmtNum(b.pct_change, 2, true)}%` }}
            </td>
            <td class="num">{{ b.amplitude === null ? "--" : `${fmtNum(b.amplitude, 2)}%` }}</td>
            <td class="num">{{ fmtVol(b.volume) }}</td>
            <td class="num" :class="clsSign(b.main_net_wan)">{{ fmtFlowWan(b.main_net_wan, true) }}</td>
            <td class="num" :class="clsSign(b.retail_net_wan)">{{ fmtFlowWan(b.retail_net_wan, true) }}</td>
            <td class="num">{{ fmtNum(b.ma5, 2) }}</td>
            <td class="num">{{ fmtNum(b.ma20, 2) }}</td>
            <td class="num">{{ fmtNum(b.rsi14, 1) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
