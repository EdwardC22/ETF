<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { apiRequest } from "@shared/api.js";

const props = defineProps({
  autoRefresh: { type: Boolean, default: false },
});

const emit = defineEmits(["select", "update:autoRefresh", "refresh"]);

const query = ref("");
const suggestions = ref([]);
const activeIdx = ref(-1);
const dropdownOpen = ref(false);
const wrapRef = ref(null);
let searchTimer = null;
let searchSeq = 0;

async function triggerSearch(kw) {
  const seq = ++searchSeq;
  try {
    const res = await apiRequest(`/api/search?q=${encodeURIComponent(kw)}&limit=10`);
    if (seq !== searchSeq || query.value.trim() !== kw) return;
    suggestions.value = res.items || [];
    activeIdx.value = -1;
    dropdownOpen.value = suggestions.value.length > 0;
  } catch (_) {}
}

function hideDropdown() {
  clearTimeout(searchTimer);
  searchSeq++;
  suggestions.value = [];
  activeIdx.value = -1;
  dropdownOpen.value = false;
}

function onInput() {
  const kw = query.value.trim();
  clearTimeout(searchTimer);
  if (!kw) {
    hideDropdown();
    return;
  }
  searchTimer = setTimeout(() => triggerSearch(kw), 180);
}

function onFocus() {
  const kw = query.value.trim();
  if (kw) triggerSearch(kw);
}

function pickSuggestion(item) {
  if (!item) return;
  query.value = item.code || item.symbol;
  hideDropdown();
  emit("select", item.symbol);
}

function onKeydown(e) {
  if (!suggestions.value.length) return;
  if (e.key === "ArrowDown") {
    e.preventDefault();
    activeIdx.value = Math.min(suggestions.value.length - 1, activeIdx.value + 1);
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    activeIdx.value = Math.max(-1, activeIdx.value - 1);
  } else if (e.key === "Escape") {
    hideDropdown();
  } else if (e.key === "Enter" && activeIdx.value >= 0) {
    e.preventDefault();
    pickSuggestion(suggestions.value[activeIdx.value]);
  }
}

function onSubmit() {
  const val = query.value.trim();
  if (!val) return;
  hideDropdown();
  emit("select", val);
}

function onDocClick(e) {
  if (wrapRef.value && !wrapRef.value.contains(e.target)) {
    hideDropdown();
  }
}

onMounted(() => {
  document.addEventListener("click", onDocClick);
});

onBeforeUnmount(() => {
  clearTimeout(searchTimer);
  document.removeEventListener("click", onDocClick);
});
</script>

<template>
  <header class="topbar">
    <div class="brand">
      <div class="brand-dot"></div>
      <div>
        <h1>个股行情实时查询终端</h1>
        <p class="subtitle">支持 A 股 / 北交所 / 场内 ETF / 港股 / 美股 · 分时、K 线与主力散户资金流向</p>
      </div>
    </div>

    <form ref="wrapRef" class="search-wrap" autocomplete="off" @submit.prevent="onSubmit">
      <input
        v-model="query"
        type="search"
        placeholder="输入代码、中文简称或拼音（如 600519、贵州茅台、00700、NVDA）"
        aria-label="查询单个股票"
        @input="onInput"
        @focus="onFocus"
        @keydown="onKeydown"
      />
      <button type="submit" class="btn-primary">查询</button>

      <div v-if="dropdownOpen && suggestions.length" class="search-dropdown">
        <div
          v-for="(item, idx) in suggestions"
          :key="item.symbol"
          class="search-item"
          :class="{ active: idx === activeIdx }"
          @click="pickSuggestion(item)"
        >
          <div class="search-item-left">
            <span class="market-tag">{{ item.market_label || item.market }}</span>
            <strong>{{ item.code }}</strong>
            <span class="search-item-name">{{ item.name }}</span>
          </div>
          <span class="muted-text">{{ item.sec_type || "" }}</span>
        </div>
      </div>
    </form>

    <div class="topbar-controls">
      <label class="chk">
        <input
          type="checkbox"
          :checked="autoRefresh"
          @change="emit('update:autoRefresh', $event.target.checked)"
        />
        10s 自动刷新
      </label>
      <button type="button" class="btn-secondary" @click="emit('refresh')">立即刷新</button>
    </div>
  </header>
</template>
