<template>
  <div class="log-view">
    <div class="panel">
      <div class="panel-title">交易日志查询</div>
      <a-space wrap>
        <a-date-picker v-model:value="logDate" size="small" />
        <a-button type="primary" size="small" :loading="loading && logType === 'trades'" @click="loadTrades">交易记录</a-button>
        <a-button size="small" style="background:#ff9800;border-color:#ff9800;" :loading="loading && logType === 'signals'" @click="loadSignals">信号记录</a-button>
        <a-button size="small" style="background:#4caf50;border-color:#4caf50;" :loading="loading && logType === 'risk'" @click="loadRisk">风控事件</a-button>
        <a-tag color="blue">{{ logRows.length }} 条</a-tag>
      </a-space>
    </div>

    <div class="panel">
      <div class="panel-title">{{ logTitle }}</div>
      <a-table
        v-if="logRows.length"
        :columns="columns"
        :dataSource="logRows"
        :loading="loading"
        :scroll="{ y: 520 }"
        :pagination="{ pageSize: 100, showSizeChanger: true, pageSizeOptions: ['50','100','200','500'], showTotal: (t) => `共 ${t} 条` }"
        size="small"
        row-key="__idx"
        bordered
      >
        <template #bodyCell="{ column, text }">
          <template v-if="column.dataIndex === '__detail'">
            <a-typography-paragraph
              :ellipsis="{ rows: 2, expandable: true }"
              :content="text"
              style="font-size:11px; margin:0;"
            />
          </template>
          <template v-else>
            <span style="font-size:11px;">{{ text }}</span>
          </template>
        </template>
      </a-table>
      <a-empty v-else-if="!loading" description="选择日期并点击查询按钮" />
    </div>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import dayjs from 'dayjs'
import { fetchTradeLogs, fetchSignalLogs, fetchRiskLogs } from '../api/logs'

const logDate = ref(dayjs())
const logTitle = ref('日志内容')
const logType = ref('')
const logRows = ref([])
const loading = ref(false)

function dateStr() {
  return logDate.value ? logDate.value.format('YYYY-MM-DD') : dayjs().format('YYYY-MM-DD')
}

const tradeColumns = [
  { title: '时间', dataIndex: 'time', width: 100, ellipsis: true },
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '名称', dataIndex: 'name', width: 80 },
  { title: '方向', dataIndex: 'action', width: 60 },
  { title: '价格', dataIndex: 'price', width: 80 },
  { title: '数量', dataIndex: 'quantity', width: 70 },
  { title: '金额', dataIndex: 'amount', width: 90 },
  { title: '详情', dataIndex: '__detail', ellipsis: true },
]

const signalColumns = [
  { title: '时间', dataIndex: 'time', width: 100, ellipsis: true },
  { title: '策略', dataIndex: 'strategy', width: 100 },
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '方向', dataIndex: 'action', width: 60 },
  { title: '强度', dataIndex: 'strength', width: 60 },
  { title: '详情', dataIndex: '__detail', ellipsis: true },
]

const riskColumns = [
  { title: '时间', dataIndex: 'time', width: 100, ellipsis: true },
  { title: '事件类型', dataIndex: 'event_type', width: 100 },
  { title: '详情', dataIndex: '__detail', ellipsis: true },
]

const columns = computed(() => {
  if (logType.value === 'trades') return tradeColumns
  if (logType.value === 'signals') return signalColumns
  if (logType.value === 'risk') return riskColumns
  return tradeColumns
})

function flattenRow(obj, idx) {
  if (typeof obj !== 'object' || obj === null) {
    return { __idx: idx, __detail: String(obj) }
  }
  const row = { __idx: idx }
  const detailParts = []
  for (const [k, v] of Object.entries(obj)) {
    if (typeof v === 'object' && v !== null) {
      detailParts.push(`${k}: ${JSON.stringify(v)}`)
    } else {
      row[k] = v
    }
  }
  if (detailParts.length) {
    row.__detail = detailParts.join(' | ')
  }
  return row
}

function parseRows(arr) {
  if (!Array.isArray(arr)) return []
  return arr.map((item, i) => flattenRow(item, i))
}

async function loadTrades() {
  loading.value = true
  logType.value = 'trades'
  logTitle.value = '交易记录 - ' + dateStr()
  try {
    const data = await fetchTradeLogs(dateStr())
    logRows.value = parseRows(data.trades || [])
  } catch (e) { logRows.value = [{ __idx: 0, __detail: '查询失败: ' + e.message }] }
  finally { loading.value = false }
}

async function loadSignals() {
  loading.value = true
  logType.value = 'signals'
  logTitle.value = '信号记录 - ' + dateStr()
  try {
    const data = await fetchSignalLogs(dateStr())
    logRows.value = parseRows(data.signals || [])
  } catch (e) { logRows.value = [{ __idx: 0, __detail: '查询失败: ' + e.message }] }
  finally { loading.value = false }
}

async function loadRisk() {
  loading.value = true
  logType.value = 'risk'
  logTitle.value = '风控事件 - ' + dateStr()
  try {
    const data = await fetchRiskLogs(dateStr())
    logRows.value = parseRows(data.events || [])
  } catch (e) { logRows.value = [{ __idx: 0, __detail: '查询失败: ' + e.message }] }
  finally { loading.value = false }
}
</script>

<style scoped>
:deep(.ant-table) {
  background: #0f0f23 !important;
  font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
}
:deep(.ant-table-thead > tr > th) {
  background: #1a1a3e !important;
  color: #ddd !important;
  font-size: 11px;
  padding: 6px 8px !important;
}
:deep(.ant-table-tbody > tr > td) {
  background: #0f0f23 !important;
  color: #bbb !important;
  padding: 4px 8px !important;
  border-bottom: 1px solid #1a1a3e !important;
}
:deep(.ant-table-tbody > tr:hover > td) {
  background: #16213e !important;
}
</style>
