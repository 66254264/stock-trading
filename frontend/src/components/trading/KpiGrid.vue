<template>
  <div class="kpi-section">
    <a-row :gutter="[10, 10]">
      <a-col :xs="12" :sm="6" v-for="item in accountKpis" :key="item.label">
        <div class="kpi-card">
          <div class="kpi-label">{{ item.label }}</div>
          <div class="kpi-value" :class="item.class">{{ item.value }}</div>
        </div>
      </a-col>
    </a-row>
    <a-row :gutter="[10, 10]" style="margin-top: 10px;">
      <a-col :xs="8" :sm="4" v-for="item in riskKpis" :key="item.label">
        <div class="kpi-card">
          <div class="kpi-label">{{ item.label }}</div>
          <div class="kpi-value" :style="{ fontSize: '14px', color: item.color }">{{ item.value }}</div>
        </div>
      </a-col>
    </a-row>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  status: { type: Object, default: () => ({}) },
})

const bal = computed(() => props.status.balance || {})
const risk = computed(() => props.status.risk || {})
const health = computed(() => props.status.health || {})
const df = computed(() => props.status.data_feed || {})

const pnl = computed(() => bal.value.total_pnl || 0)

const accountKpis = computed(() => [
  { label: '总资产', value: '¥' + (bal.value.total || 0).toLocaleString() },
  { label: '可用资金', value: '¥' + (bal.value.available || 0).toLocaleString() },
  { label: '持仓市值', value: '¥' + (bal.value.market_value || 0).toLocaleString() },
  { label: '总盈亏', value: (pnl.value >= 0 ? '+' : '') + '¥' + pnl.value.toLocaleString(), class: pnl.value >= 0 ? 'up' : 'down' },
])

const isPaused = computed(() => health.value.paused)
const engineText = computed(() => isPaused.value ? '已暂停' : props.status.running ? '运行中' : '已停止')
const engineColor = computed(() => isPaused.value ? '#ff9800' : props.status.running ? '#4caf50' : '#f44336')

const riskKpis = computed(() => [
  { label: '引擎状态', value: engineText.value, color: engineColor.value },
  { label: '风控等级', value: risk.value['风控等级'] || '--', color: '#e0e0e0' },
  { label: '当前回撤', value: risk.value['当前回撤'] || '--', color: '#e0e0e0' },
  { label: '今日交易', value: props.status.daily_trades || 0, color: '#6c63ff' },
  { label: '持仓数', value: props.status.position_count || 0, color: '#6c63ff' },
  { label: '数据馈送', value: df.value.running ? '正常' : '停止', color: df.value.running ? '#4caf50' : '#f44336' },
])
</script>
