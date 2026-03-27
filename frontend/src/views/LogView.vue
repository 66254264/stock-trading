<template>
  <div class="log-view">
    <div class="panel">
      <div class="panel-title">交易日志查询</div>
      <a-space wrap>
        <a-date-picker v-model:value="logDate" size="small" />
        <a-button type="primary" size="small" @click="loadTrades">交易记录</a-button>
        <a-button size="small" style="background:#ff9800;border-color:#ff9800;" @click="loadSignals">信号记录</a-button>
        <a-button size="small" style="background:#4caf50;border-color:#4caf50;" @click="loadRisk">风控事件</a-button>
      </a-space>
    </div>

    <div class="panel">
      <div class="panel-title">{{ logTitle }}</div>
      <a-spin v-if="loading" />
      <pre v-else class="log-content">{{ logContent }}</pre>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import dayjs from 'dayjs'
import { fetchTradeLogs, fetchSignalLogs, fetchRiskLogs } from '../api/logs'

const logDate = ref(dayjs())
const logTitle = ref('日志内容')
const logContent = ref('选择日期并点击查询按钮')
const loading = ref(false)

function dateStr() {
  return logDate.value ? logDate.value.format('YYYY-MM-DD') : dayjs().format('YYYY-MM-DD')
}

async function loadTrades() {
  loading.value = true
  logTitle.value = '交易记录 - ' + dateStr()
  try {
    const data = await fetchTradeLogs(dateStr())
    logContent.value = JSON.stringify(data.trades || [], null, 2)
  } catch (e) { logContent.value = '查询失败: ' + e.message }
  finally { loading.value = false }
}

async function loadSignals() {
  loading.value = true
  logTitle.value = '信号记录 - ' + dateStr()
  try {
    const data = await fetchSignalLogs(dateStr())
    logContent.value = JSON.stringify(data.signals || [], null, 2)
  } catch (e) { logContent.value = '查询失败: ' + e.message }
  finally { loading.value = false }
}

async function loadRisk() {
  loading.value = true
  logTitle.value = '风控事件 - ' + dateStr()
  try {
    const data = await fetchRiskLogs(dateStr())
    logContent.value = JSON.stringify(data.events || [], null, 2)
  } catch (e) { logContent.value = '查询失败: ' + e.message }
  finally { loading.value = false }
}
</script>

<style scoped>
.log-content {
  background: #0f0f23;
  padding: 14px;
  border-radius: 6px;
  font-size: 11px;
  white-space: pre-wrap;
  color: #999;
  max-height: 600px;
  overflow-y: auto;
  font-family: 'Cascadia Code', 'Fira Code', 'Consolas', monospace;
}
</style>
