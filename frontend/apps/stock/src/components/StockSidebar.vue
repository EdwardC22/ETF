<script setup>
import { clsSign, fmtNum } from "@shared/format.js";

defineProps({
  watchlist: { type: Array, default: () => [] },
  history: { type: Array, default: () => [] },
  popular: { type: Array, default: () => [] },
  currentSymbol: { type: String, default: null },
});

const emit = defineEmits(["select", "removeWatchlist", "clearHistory"]);
</script>

<template>
  <aside class="sidebar">
    <div class="card sidebar-card">
      <div class="card-head">
        <h3>我的自选</h3>
        <span class="muted-text">点击切换</span>
      </div>
      <div class="sidebar-list">
        <div v-if="!watchlist.length" class="muted-text empty-tip">
          暂无自选股，点击右上角 ☆ 加自选
        </div>
        <div
          v-for="item in watchlist"
          :key="item.symbol"
          class="sidebar-item"
          :class="{ active: currentSymbol === item.symbol }"
          @click="emit('select', item.symbol)"
        >
          <div class="sidebar-item-main">
            <div class="sidebar-item-title">
              <span class="market-tag">{{ item.market_label || item.market }}</span>
              <span>{{ item.name || item.code }}</span>
            </div>
            <span class="sidebar-item-sub">{{ item.code }}</span>
          </div>
          <div class="sidebar-item-right">
            <div style="text-align: right">
              <div v-if="item.price !== null && item.price !== undefined">
                {{ fmtNum(item.price, 2) }}
              </div>
              <div
                v-if="item.pct_change !== null && item.pct_change !== undefined"
                style="font-size: 11px"
                :class="clsSign(item.pct_change)"
              >
                {{ fmtNum(item.pct_change, 2, true) }}%
              </div>
            </div>
            <button
              type="button"
              class="del-btn"
              title="移除自选"
              @click.stop="emit('removeWatchlist', item.symbol)"
            >
              ×
            </button>
          </div>
        </div>
      </div>
    </div>

    <div class="card sidebar-card">
      <div class="card-head">
        <h3>最近查询</h3>
        <button type="button" class="link-btn" @click="emit('clearHistory')">清空</button>
      </div>
      <div class="sidebar-list">
        <div v-if="!history.length" class="muted-text empty-tip">暂无查询记录</div>
        <div
          v-for="item in history"
          :key="item.symbol"
          class="sidebar-item"
          :class="{ active: currentSymbol === item.symbol }"
          @click="emit('select', item.symbol)"
        >
          <div class="sidebar-item-main">
            <div class="sidebar-item-title">
              <span class="market-tag">{{ item.market_label || item.market }}</span>
              <span>{{ item.name || item.code }}</span>
            </div>
            <span class="sidebar-item-sub">{{ item.code }}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="card sidebar-card">
      <div class="card-head">
        <h3>热门速查</h3>
      </div>
      <div class="chip-grid">
        <button
          v-for="item in popular"
          :key="item.symbol"
          type="button"
          class="stock-chip"
          @click="emit('select', item.symbol)"
        >
          {{ item.name }} <span class="muted-text">{{ item.code }}</span>
        </button>
      </div>
    </div>
  </aside>
</template>
