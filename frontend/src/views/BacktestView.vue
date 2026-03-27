<template>
  <div class="backtest-view">
    <div class="panel">
      <div class="panel-title">回测配置</div>
      <a-row :gutter="12">
        <a-col :span="10">
          <div class="form-label">股票池（逗号分隔）</div>
          <a-input v-model:value="stocks" placeholder="如: 000001,600519,000858" />
        </a-col>
        <a-col :span="5">
          <div class="form-label">开始日期</div>
          <a-input v-model:value="startDate" placeholder="YYYYMMDD" />
        </a-col>
        <a-col :span="5">
          <div class="form-label">结束日期</div>
          <a-input v-model:value="endDate" placeholder="留空=今天" />
        </a-col>
      </a-row>
      <div style="margin-top:10px;font-size:13px;color:#999;">
        回测策略：<b style="color:#ffd700;">自适应智能策略</b>
      </div>
      <a-space style="margin-top:14px;">
        <a-button type="primary" :loading="running" @click="onBacktest">开始回测</a-button>
        <a-button :loading="wfRunning" @click="onWalkForward">Walk-Forward 检测</a-button>
      </a-space>
    </div>

    <a-alert v-if="error" :message="error" type="error" show-icon closable style="margin-bottom:16px;" @close="error=''" />

    <div v-if="running || wfRunning" style="text-align:center;padding:40px;">
      <a-spin size="large" />
      <div style="color:#666;margin-top:10px;">{{ running ? '回测进行中...' : 'Walk-Forward 分析中...' }}</div>
    </div>

    <!-- 回测结果 -->
    <template v-if="result">
      <a-row :gutter="[10,10]" style="margin-bottom:16px;">
        <a-col :xs="8" :sm="4" v-for="item in summaryItems" :key="item.label">
          <div class="kpi-card">
            <div class="kpi-label">{{ item.label }}</div>
            <div class="kpi-value" :class="item.cls">{{ item.value }}</div>
          </div>
        </a-col>
      </a-row>

      <div v-if="result.rule_stats" class="panel">
        <div class="panel-title">A股规则 + 动态风控</div>
        <a-row :gutter="[10,10]">
          <a-col :xs="8" :sm="4" v-for="item in ruleItems" :key="item.label">
            <div class="kpi-card">
              <div class="kpi-label">{{ item.label }}</div>
              <div class="kpi-value" :style="{ color: item.color, fontSize: '16px' }">{{ item.value }}</div>
            </div>
          </a-col>
        </a-row>
      </div>

      <div class="panel">
        <div class="panel-title">权益曲线 vs 沪深300</div>
        <div ref="equityRef" style="height:360px;width:100%;"></div>
      </div>

      <div v-if="result.trades?.length" class="panel">
        <div class="panel-title">交易记录（最近50条）</div>
        <a-table
          :columns="tradeColumns"
          :data-source="result.trades.slice(-50).reverse()"
          :pagination="false"
          size="small"
          :scroll="{ y: 320 }"
          row-key="(_, i) => i"
        >
          <template #bodyCell="{ column, record }">
            <template v-if="column.key === 'pnl'">
              <span :class="record['盈亏'] >= 0 ? 'profit' : 'loss'">{{ record['盈亏']?.toFixed(2) }}</span>
            </template>
            <template v-if="column.key === 'ret'">
              <span :class="parseFloat(record['收益率']) >= 0 ? 'profit' : 'loss'">{{ record['收益率'] }}</span>
            </template>
          </template>
        </a-table>
      </div>
    </template>

    <!-- Walk-Forward 结果 -->
    <div v-if="wfResult" class="panel">
      <div class="panel-title">Walk-Forward 过拟合检测</div>
      <a-alert
        :message="wfVerdict.text"
        :type="wfVerdict.type"
        show-icon
        style="margin-bottom:12px;"
      />
      <a-row :gutter="[10,10]">
        <a-col :xs="8" :sm="4" v-for="item in wfItems" :key="item.label">
          <div class="kpi-card">
            <div class="kpi-label">{{ item.label }}</div>
            <div class="kpi-value" style="font-size:16px;">{{ item.value }}</div>
          </div>
        </a-col>
      </a-row>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, nextTick } from 'vue'
import { runBacktest, runWalkForward } from '../api/backtest'

const stocks = ref('000001,600519,000858')
const startDate = ref('20230101')
const endDate = ref('')
const running = ref(false)
const wfRunning = ref(false)
const error = ref('')
const result = ref(null)
const wfResult = ref(null)
const equityRef = ref(null)

let equityChart = null

const summaryItems = computed(() => {
  if (!result.value?.summary) return []
  const s = result.value.summary
  return [
    { label: '总收益率', value: s['总收益率'], cls: parseFloat(s['总收益率']) >= 0 ? 'up' : 'down' },
    { label: '年化收益', value: s['年化收益率'], cls: parseFloat(s['年化收益率']) >= 0 ? 'up' : 'down' },
    { label: '夏普比率', value: s['夏普比率'] },
    { label: '最大回撤', value: s['最大回撤'] },
    { label: '胜率', value: s['胜率'] },
    { label: '盈亏比', value: s['盈亏比'] },
    { label: '交易次数', value: s['总交易次数'] },
    { label: '交易天数', value: s['交易天数'] },
  ]
})

const ruleItems = computed(() => {
  const st = result.value?.rule_stats || {}
  return [
    { label: '涨停拒买', value: st.rejected_buys, color: '#ff9800' },
    { label: '跌停拒卖', value: st.rejected_sells, color: '#f44336' },
    { label: '止损触发', value: st.stop_loss_count, color: '#e91e63' },
    { label: '风控阻止', value: st['风控阻止交易'], color: '#9c27b0' },
    { label: '风控等级', value: st['风控等级'], color: '#00bcd4' },
  ].filter(i => i.value !== undefined)
})

const wfVerdict = computed(() => {
  if (!wfResult.value) return {}
  if (!wfResult.value.is_overfit) return { text: 'PASS - 策略稳健，无过拟合', type: 'success' }
  if (wfResult.value.overfit_ratio > 0.7) return { text: 'FAIL - 严重过拟合', type: 'error' }
  return { text: 'CAUTION - 中度过拟合', type: 'warning' }
})

const wfItems = computed(() => {
  if (!wfResult.value) return []
  const d = wfResult.value
  return [
    { label: '综合评分', value: d.overall_score + '/100' },
    { label: '过拟合比例', value: (d.overfit_ratio * 100).toFixed(0) + '%' },
    { label: '稳定性', value: d.stability_score + '/100' },
    { label: '样本外夏普', value: d.oos_sharpe },
    { label: '样本内夏普', value: d.is_sharpe },
    { label: '衰减程度', value: (d.degradation * 100).toFixed(1) + '%' },
  ]
})

const tradeColumns = [
  { title: '代码', dataIndex: '代码', width: 70 },
  { title: '买入日', dataIndex: '买入日期', width: 100 },
  { title: '卖出日', dataIndex: '卖出日期', width: 100 },
  { title: '买入价', dataIndex: '买入价', width: 70, align: 'right' },
  { title: '卖出价', dataIndex: '卖出价', width: 70, align: 'right' },
  { title: '盈亏', key: 'pnl', width: 80, align: 'right' },
  { title: '收益率', key: 'ret', width: 70, align: 'right' },
  { title: '天数', dataIndex: '持仓天数', width: 50, align: 'center' },
  { title: '策略', dataIndex: '策略', width: 100, ellipsis: true },
]

async function onBacktest() {
  running.value = true
  error.value = ''
  result.value = null
  try {
    const data = await runBacktest(stocks.value, '自适应智能策略', startDate.value, endDate.value)
    if (data.error) { error.value = data.error; return }
    result.value = data
    await nextTick()
    await nextTick()
    await renderEquity(data)
  } catch (e) {
    error.value = '请求失败: ' + e.message
  } finally {
    running.value = false
  }
}

async function onWalkForward() {
  wfRunning.value = true
  error.value = ''
  wfResult.value = null
  try {
    const data = await runWalkForward()
    if (data.error) { error.value = data.error; return }
    wfResult.value = data
  } catch (e) {
    error.value = '请求失败: ' + e.message
  } finally {
    wfRunning.value = false
  }
}

async function renderEquity(data) {
  if (!equityRef.value || !data.equity) return

  try {
    const { Line } = await import('@antv/g2plot')

    if (equityChart) {
      try { equityChart.destroy() } catch (_) {}
      equityChart = null
    }

    const eq = data.equity
    const bm = data.benchmark || { dates: [], values: [] }
    if (!eq.dates || !eq.dates.length) return

    const base = eq.values[0] || 1
    const bmBase = bm.values[0] || 1
    const bmMap = {}
    if (bm.dates) {
      bm.dates.forEach((d, i) => { bmMap[d] = +((bm.values[i] / bmBase - 1) * 100).toFixed(2) })
    }

    const chartData = []
    eq.dates.forEach((d, i) => {
      chartData.push({ date: d, value: +((eq.values[i] / base - 1) * 100).toFixed(2), type: '策略收益' })
    })
    eq.dates.forEach((d) => {
      if (bmMap[d] !== undefined) {
        chartData.push({ date: d, value: bmMap[d], type: '沪深300' })
      }
    })

    if (!chartData.length) return

    equityChart = new Line(equityRef.value, {
      data: chartData,
      xField: 'date',
      yField: 'value',
      seriesField: 'type',
      smooth: true,
      color: ['#6c63ff', '#ff9800'],
      lineStyle: { lineWidth: 2 },
      yAxis: {
        label: {
          formatter: (v) => parseFloat(v).toFixed(1) + '%',
          style: { fill: '#888' },
        },
        grid: { line: { style: { stroke: '#2a2a4a', lineWidth: 1 } } },
      },
      xAxis: {
        label: { style: { fill: '#888' }, autoRotate: true },
        tickCount: 8,
      },
      legend: {
        position: 'top-right',
        itemName: { style: { fill: '#ccc' } },
      },
      tooltip: { showMarkers: true, shared: true },
      theme: { background: 'transparent' },
    })
    equityChart.render()
  } catch (e) {
    console.error('权益曲线渲染失败:', e)
  }
}
</script>

<style scoped>
.form-label { font-size: 12px; color: #666; margin-bottom: 4px; }
</style>
