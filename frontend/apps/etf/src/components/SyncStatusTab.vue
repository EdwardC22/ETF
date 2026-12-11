<script setup>
import { computed } from "vue";
import { fmtDate } from "@shared/format.js";

const props = defineProps({
  statusData: { type: Object, default: null },
});

const emit = defineEmits(["refresh"]);

const shInfo = computed(() => props.statusData?.meta?.markets?.["1"] || {});
const szInfo = computed(() => props.statusData?.meta?.markets?.["0"] || {});
const syncRuns = computed(() => props.statusData?.sync_runs || []);
const logText = computed(() => {
  const lines = props.statusData?.log_lines || [];
  return lines.length ? lines.join("\n") : "暂无日志";
});
</script>

<template>
  <div>
    <div class="status-grid">
      <div class="card">
        <div class="etf-detail-head">
          <h3>本地数据库概览</h3>
          <button type="button" class="btn-secondary" @click="emit('refresh')">刷新状态</button>
        </div>
        <div class="kv-list">
          <div class="kv-item">
            <span>数据库路径</span>
            <strong>{{ statusData?.db_path || "--" }}</strong>
          </div>
          <div class="kv-item">
            <span>总记录数 / 唯一 ETF</span>
            <strong>
              {{ statusData?.meta ? `${Number(statusData.meta.total_rows).toLocaleString()} / ${statusData.meta.unique_etfs} 只` : "--" }}
            </strong>
          </div>
          <div class="kv-item">
            <span>沪市 (1)</span>
            <strong>
              {{ Number(shInfo.rows || 0).toLocaleString() }} 条 · {{ shInfo.unique_etfs || 0 }} 只
              ({{ fmtDate(shInfo.min_date) }} ~ {{ fmtDate(shInfo.max_date) }})
            </strong>
          </div>
          <div class="kv-item">
            <span>深市 (0)</span>
            <strong>
              {{ Number(szInfo.rows || 0).toLocaleString() }} 条 · {{ szInfo.unique_etfs || 0 }} 只
              ({{ fmtDate(szInfo.min_date) }} ~ {{ fmtDate(szInfo.max_date) }})
            </strong>
          </div>
        </div>
      </div>

      <div class="card">
        <h3>最近同步记录</h3>
        <div class="table-wrap small-table">
          <table>
            <thead>
              <tr>
                <th>运行时间</th>
                <th>模式</th>
                <th>沪市日期(条数)</th>
                <th>深市日期(条数)</th>
                <th>状态</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(r, idx) in syncRuns" :key="`${r.run_at}-${idx}`">
                <td>{{ r.run_at }}</td>
                <td>{{ r.mode }}</td>
                <td>{{ fmtDate(r.sse_date) }} ({{ r.sse_count }})</td>
                <td>{{ fmtDate(r.szse_date) }} ({{ r.szse_count }})</td>
                <td>{{ r.status }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card" style="margin-top: 16px">
      <h3>近期运行日志（logs/etf_updater.log 末尾 40 行）</h3>
      <pre class="log-viewer">{{ logText }}</pre>
    </div>
  </div>
</template>
