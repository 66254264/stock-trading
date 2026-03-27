<template>
  <div class="panel">
    <div class="panel-title">{{ title }}</div>
    <a-table
      v-if="trades.length"
      :columns="columns"
      :data-source="displayTrades"
      :pagination="false"
      size="small"
      row-key="(_, i) => i"
      :scroll="{ y: 320 }"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'side'">
          <a-tag :color="record.side === 'buy' ? 'red' : 'green'">
            {{ record.side === 'buy' ? '买入' : '卖出' }}
          </a-tag>
        </template>
        <template v-if="column.key === 'status'">
          {{ statusCN[record.status] || record.status }}
        </template>
      </template>
    </a-table>
    <a-empty v-else description="暂无交易" />
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  trades: { type: Array, default: () => [] },
  title: { type: String, default: '今日交易记录' },
})

const statusCN = { filled: '已成交', rejected: '已拒绝', cancelled: '已撤销' }
const displayTrades = computed(() => [...props.trades].reverse())

const columns = [
  { title: '时间', dataIndex: 'timestamp', width: 80, customRender: ({ text }) => (text || '').substring(11, 19) },
  { title: '方向', key: 'side', width: 60 },
  { title: '代码', dataIndex: 'code', width: 70 },
  { title: '名称', dataIndex: 'name', width: 80, ellipsis: true },
  { title: '价格', dataIndex: 'executed_price', width: 70, align: 'right' },
  { title: '数量', dataIndex: 'executed_shares', width: 60, align: 'right' },
  { title: '策略', dataIndex: 'strategy', width: 100, ellipsis: true },
  { title: '状态', key: 'status', width: 70 },
]
</script>
