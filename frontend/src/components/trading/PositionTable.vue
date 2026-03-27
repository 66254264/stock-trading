<template>
  <div class="panel">
    <div class="panel-title">当前持仓</div>

    <div v-if="posList.length" class="pos-summary">
      <div class="ps-item"><span class="ps-label">持仓数</span><span class="ps-val" style="color:#6c63ff;">{{ posList.length }}</span></div>
      <div class="ps-item"><span class="ps-label">总成本</span><span class="ps-val">¥{{ totalCost.toLocaleString('zh', { maximumFractionDigits: 0 }) }}</span></div>
      <div class="ps-item"><span class="ps-label">总市值</span><span class="ps-val">¥{{ totalMV.toLocaleString('zh', { maximumFractionDigits: 0 }) }}</span></div>
      <div class="ps-item">
        <span class="ps-label">浮动盈亏</span>
        <span class="ps-val" :style="{ color: totalPnl >= 0 ? '#f44336' : '#4caf50' }">
          {{ (totalPnl >= 0 ? '+' : '') }}¥{{ totalPnl.toLocaleString('zh', { maximumFractionDigits: 0 }) }}
          ({{ totalPnlPct.toFixed(2) }}%)
        </span>
      </div>
    </div>

    <a-table
      v-if="posList.length"
      :columns="columns"
      :data-source="posList"
      :pagination="false"
      size="small"
      row-key="code"
      :scroll="{ x: 900 }"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'code'">
          <div style="font-weight:700;">{{ record.code }}</div>
          <div style="font-size:10px;color:#666;">{{ record.name }}</div>
        </template>
        <template v-if="column.key === 'todayPct'">
          <span :style="{ color: record.today_change_pct > 0 ? '#f44336' : record.today_change_pct < 0 ? '#4caf50' : '#666', fontWeight: 600 }">
            {{ (record.today_change_pct > 0 ? '+' : '') }}{{ (record.today_change_pct || 0).toFixed(2) }}%
          </span>
        </template>
        <template v-if="column.key === 'shares'">
          {{ record.shares }}
          <a-tag v-if="record.frozen_shares > 0" color="orange" style="font-size:10px;">冻结{{ record.frozen_shares }}</a-tag>
        </template>
        <template v-if="column.key === 'pnl'">
          <span :style="{ color: record.pnl >= 0 ? '#f44336' : '#4caf50', fontWeight: 700 }">
            {{ (record.pnl >= 0 ? '+' : '') }}{{ record.pnl?.toFixed(0) }}
          </span>
          <div style="font-size:10px;">{{ ((record.pnl_pct || 0) * 100).toFixed(2) }}%</div>
        </template>
      </template>
    </a-table>

    <a-empty v-else description="当前无持仓" />
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  positions: { type: Object, default: () => ({}) },
})

const posList = computed(() => Object.values(props.positions))
const totalCost = computed(() => posList.value.reduce((s, p) => s + (p.cost_amount || 0), 0))
const totalMV = computed(() => posList.value.reduce((s, p) => s + (p.market_value || 0), 0))
const totalPnl = computed(() => posList.value.reduce((s, p) => s + (p.pnl || 0), 0))
const totalPnlPct = computed(() => totalCost.value > 0 ? (totalPnl.value / totalCost.value * 100) : 0)

const columns = [
  { title: '代码/名称', key: 'code', dataIndex: 'code', width: 110 },
  { title: '今日涨跌', key: 'todayPct', width: 90, align: 'right' },
  { title: '持仓量', key: 'shares', dataIndex: 'shares', width: 100, align: 'right' },
  { title: '成本价', dataIndex: 'avg_cost', width: 80, align: 'right' },
  { title: '现价', dataIndex: 'current_price', width: 80, align: 'right' },
  { title: '市值', dataIndex: 'market_value', width: 100, align: 'right', customRender: ({ text }) => '¥' + (text || 0).toLocaleString() },
  { title: '浮动盈亏', key: 'pnl', width: 110, align: 'right' },
  { title: '持仓', dataIndex: 'holding_days', width: 60, align: 'center', customRender: ({ text }) => (text || 0) + '天' },
  { title: '策略', dataIndex: 'strategy', width: 100, ellipsis: true },
]
</script>

<style scoped>
.pos-summary {
  display: flex;
  gap: 20px;
  flex-wrap: wrap;
  padding: 10px 12px;
  background: #16213e;
  border-radius: 8px;
  margin-bottom: 10px;
  border: 1px solid #2a2a4a;
}
.ps-item { text-align: center; }
.ps-label { font-size: 10px; color: #555; display: block; }
.ps-val { font-size: 15px; font-weight: 700; margin-top: 2px; display: block; }
</style>
