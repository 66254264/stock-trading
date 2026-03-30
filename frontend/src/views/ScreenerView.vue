<template>
  <div class="screener-view">
    <!-- 顶部操作栏 -->
    <div class="panel" style="padding:12px 16px;">
      <a-row justify="space-between" align="middle">
        <a-col>
          <a-space>
            <ThunderboltOutlined style="font-size:18px; color:#ffd700;" />
            <span class="page-title">智能选股系统</span>
            <a-tag v-if="lastDate" color="blue">{{ lastDate }} {{ lastTime }}</a-tag>
            <a-tag v-else color="default">尚未运行</a-tag>
            <a-tag color="green">{{ stockCount }} 只推荐</a-tag>
          </a-space>
        </a-col>
        <a-col>
          <a-space>
            <span style="color:#8888aa; font-size:12px;">选股数量:</span>
            <a-segmented v-model:value="topN" :options="topNOptions" size="small" />
            <a-button type="primary" :loading="running" @click="doRunScreener">
              <ThunderboltOutlined /> 立即选股
            </a-button>
            <a-button @click="loadResult">
              <ReloadOutlined /> 刷新
            </a-button>
          </a-space>
        </a-col>
      </a-row>
    </div>

    <!-- 评分维度说明 -->
    <div class="panel" style="padding:12px 16px;">
      <div class="panel-title" style="margin-bottom:8px;">评分体系</div>
      <a-row :gutter="12">
        <a-col :span="4" v-for="(label, key) in dimensions" :key="key">
          <div class="dim-card">
            <div class="dim-icon">{{ dimIcon(key) }}</div>
            <div class="dim-name">{{ label }}</div>
            <div class="dim-weight">权重 {{ ((weights[key] || 0) * 100).toFixed(0) }}%</div>
          </div>
        </a-col>
        <a-col :span="4">
          <div class="dim-card total-card">
            <div class="dim-icon">★</div>
            <div class="dim-name">综合评分</div>
            <div class="dim-weight">加权合计</div>
          </div>
        </a-col>
      </a-row>
    </div>

    <!-- 合并操作栏 -->
    <div class="panel merge-bar" v-if="stocks.length">
      <a-space>
        <a-checkbox
          :checked="isAllSelected"
          :indeterminate="isIndeterminate"
          @change="toggleSelectAll"
        >全选</a-checkbox>
        <span class="merge-info">已选 <b>{{ selectedCodes.length }}</b> 只</span>
        <a-button
          type="primary"
          :disabled="!selectedCodes.length"
          :loading="merging"
          @click="doMerge"
        >
          <PlusCircleOutlined /> 加入监控股票池
        </a-button>
        <span v-if="selectedCodes.length" class="merge-hint">
          选中的股票将合并到当前监控池（去重）
        </span>
      </a-space>
    </div>

    <!-- 选股结果表格 -->
    <div class="panel" style="padding:0;">
      <a-table
        :columns="columns"
        :data-source="stocks"
        :pagination="{ pageSize: 25, showSizeChanger: true, pageSizeOptions: ['10','25','50'] }"
        :loading="loading"
        :row-selection="{ selectedRowKeys: selectedCodes, onChange: onSelectChange }"
        row-key="code"
        size="small"
        :scroll="{ x: 1200 }"
        :row-class-name="rowClass"
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'rank'">
            <span :class="['rank-badge', `rank-${record.rank <= 3 ? record.rank : 'normal'}`]">
              {{ record.rank }}
            </span>
          </template>

          <template v-if="column.key === 'name'">
            <div>
              <div class="stock-name">{{ record.name }}</div>
              <div class="stock-code">{{ record.code }}</div>
            </div>
          </template>

          <template v-if="column.key === 'change_pct'">
            <span :style="{ color: record.change_pct >= 0 ? '#f44336' : '#4caf50' }">
              {{ record.change_pct >= 0 ? '+' : '' }}{{ record.change_pct }}%
            </span>
          </template>

          <template v-if="column.key === 'total_score'">
            <div class="score-cell total">
              <a-progress
                :percent="record.total_score"
                :stroke-color="scoreGradient(record.total_score)"
                :show-info="false"
                size="small"
                style="width:80px;"
              />
              <span class="score-val" :style="{ color: scoreColor(record.total_score) }">
                {{ record.total_score }}
              </span>
            </div>
          </template>

          <template v-if="['volume_score','momentum_score','technical_score','valuation_score','activity_score'].includes(column.key)">
            <div class="score-cell">
              <div class="mini-bar" :style="{ width: record[column.key] + '%', background: scoreColor(record[column.key]) }" />
              <span class="score-val-sm">{{ record[column.key] }}</span>
            </div>
          </template>

          <template v-if="column.key === 'amount'">
            {{ record.amount }} 亿
          </template>

          <template v-if="column.key === 'float_mv'">
            {{ record.float_mv }} 亿
          </template>

          <template v-if="column.key === 'action'">
            <a-button size="small" type="link" @click="viewKLine(record.code)">K线</a-button>
          </template>
        </template>
      </a-table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ThunderboltOutlined, ReloadOutlined, PlusCircleOutlined } from '@ant-design/icons-vue'
import { fetchScreenerResult, runScreener as runScreenerApi, mergeToPool } from '../api/data'
import { message } from 'ant-design-vue'

const router = useRouter()
const loading = ref(false)
const running = ref(false)
const merging = ref(false)
const stocks = ref([])
const lastDate = ref('')
const lastTime = ref('')
const stockCount = ref(0)
const dimensions = ref({})
const weights = ref({})
const selectedCodes = ref([])
const topN = ref(20)

const topNOptions = [
  { label: '5只', value: 5 },
  { label: '10只', value: 10 },
  { label: '20只', value: 20 },
  { label: '30只', value: 30 },
]

const isAllSelected = computed(() => stocks.value.length > 0 && selectedCodes.value.length === stocks.value.length)
const isIndeterminate = computed(() => selectedCodes.value.length > 0 && selectedCodes.value.length < stocks.value.length)

const columns = [
  { title: '#', key: 'rank', dataIndex: 'rank', width: 50, fixed: 'left', sorter: (a, b) => a.rank - b.rank },
  { title: '股票', key: 'name', dataIndex: 'name', width: 120, fixed: 'left' },
  { title: '现价', dataIndex: 'price', width: 80, sorter: (a, b) => a.price - b.price },
  { title: '涨跌', key: 'change_pct', dataIndex: 'change_pct', width: 80, sorter: (a, b) => a.change_pct - b.change_pct },
  { title: '成交额', key: 'amount', dataIndex: 'amount', width: 90, sorter: (a, b) => a.amount - b.amount },
  { title: '换手率%', dataIndex: 'turnover_rate', width: 80, sorter: (a, b) => a.turnover_rate - b.turnover_rate },
  { title: '流通市值', key: 'float_mv', dataIndex: 'float_mv', width: 90, sorter: (a, b) => a.float_mv - b.float_mv },
  { title: 'PE', dataIndex: 'pe', width: 70, sorter: (a, b) => a.pe - b.pe },
  { title: '综合', key: 'total_score', dataIndex: 'total_score', width: 140, sorter: (a, b) => a.total_score - b.total_score, defaultSortOrder: 'descend' },
  { title: '量价', key: 'volume_score', dataIndex: 'volume_score', width: 90, sorter: (a, b) => a.volume_score - b.volume_score },
  { title: '动量', key: 'momentum_score', dataIndex: 'momentum_score', width: 90, sorter: (a, b) => a.momentum_score - b.momentum_score },
  { title: '技术', key: 'technical_score', dataIndex: 'technical_score', width: 90, sorter: (a, b) => a.technical_score - b.technical_score },
  { title: '估值', key: 'valuation_score', dataIndex: 'valuation_score', width: 90, sorter: (a, b) => a.valuation_score - b.valuation_score },
  { title: '关注', key: 'activity_score', dataIndex: 'activity_score', width: 90, sorter: (a, b) => a.activity_score - b.activity_score },
  { title: '', key: 'action', width: 60, fixed: 'right' },
]

function dimIcon(key) {
  const icons = { volume: '📊', momentum: '🚀', technical: '📈', valuation: '💎', activity: '🔥' }
  return icons[key] || '📋'
}

function scoreColor(v) {
  if (v >= 75) return '#f44336'
  if (v >= 60) return '#ff9800'
  if (v >= 45) return '#2196f3'
  return '#888'
}

function scoreGradient(v) {
  if (v >= 75) return { '0%': '#ff9800', '100%': '#f44336' }
  if (v >= 60) return { '0%': '#2196f3', '100%': '#ff9800' }
  return { '0%': '#888', '100%': '#2196f3' }
}

function rowClass(record) {
  if (record.rank <= 3) return 'top-row'
  return ''
}

function viewKLine(code) {
  router.push({ name: 'KLine', query: { code } })
}

function onSelectChange(keys) {
  selectedCodes.value = keys
}

function toggleSelectAll(e) {
  if (e.target.checked) {
    selectedCodes.value = stocks.value.map(s => s.code)
  } else {
    selectedCodes.value = []
  }
}

async function loadResult() {
  loading.value = true
  try {
    const res = await fetchScreenerResult()
    stocks.value = res.stocks || []
    lastDate.value = res.date || ''
    lastTime.value = res.time || ''
    stockCount.value = res.count || 0
    dimensions.value = res.dimensions || {}
    weights.value = res.weights || {}
    selectedCodes.value = []
  } catch (e) {
    console.error('加载选股结果失败:', e)
  } finally {
    loading.value = false
  }
}

async function doRunScreener() {
  running.value = true
  message.loading({ content: '正在全市场扫描选股，请稍候...', key: 'screener', duration: 0 })
  try {
    const res = await runScreenerApi(topN.value)
    if (res.success) {
      message.success({ content: `选股完成！共筛出 ${res.count} 只`, key: 'screener' })
      const r = res.result || {}
      stocks.value = r.stocks || []
      lastDate.value = r.date || ''
      lastTime.value = r.time || ''
      stockCount.value = r.count || 0
      dimensions.value = r.dimensions || {}
      weights.value = r.weights || {}
      selectedCodes.value = []
    } else {
      message.error({ content: `选股失败: ${res.error}`, key: 'screener' })
    }
  } catch (e) {
    message.error({ content: '选股请求失败', key: 'screener' })
  } finally {
    running.value = false
  }
}

async function doMerge() {
  if (!selectedCodes.value.length) return
  merging.value = true
  try {
    const res = await mergeToPool(selectedCodes.value)
    if (res.success) {
      if (res.added_count > 0) {
        message.success(`已加入 ${res.added_count} 只新股票到监控池，当前共 ${res.total_count} 只`)
      } else {
        message.info('所选股票已在监控池中，无需重复添加')
      }
      selectedCodes.value = []
    } else {
      message.error(res.error || '合并失败')
    }
  } catch (e) {
    message.error('合并请求失败')
  } finally {
    merging.value = false
  }
}

onMounted(loadResult)
</script>

<style scoped>
.page-title { font-size: 16px; font-weight: 700; color: #e0e0e0; }

.merge-bar {
  padding: 10px 16px !important;
  display: flex;
  align-items: center;
  border-left: 3px solid #6c63ff;
}
.merge-info { color: #e0e0e0; font-size: 13px; }
.merge-info b { color: #ffd700; font-size: 15px; }
.merge-hint { color: #8888aa; font-size: 11px; margin-left: 8px; }

.dim-card {
  background: #1a1a2e;
  border: 1px solid #2a2a4a;
  border-radius: 8px;
  padding: 10px;
  text-align: center;
  transition: border-color 0.2s;
}
.dim-card:hover { border-color: #6c63ff; }
.total-card { border-color: #ffd700; background: rgba(255,215,0,0.05); }
.dim-icon { font-size: 22px; margin-bottom: 4px; }
.dim-name { font-size: 13px; color: #e0e0e0; font-weight: 600; }
.dim-weight { font-size: 11px; color: #8888aa; margin-top: 2px; }

.rank-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px; height: 24px;
  border-radius: 50%;
  font-size: 12px;
  font-weight: 700;
  background: #2a2a4a;
  color: #888;
}
.rank-1 { background: linear-gradient(135deg, #ffd700, #ffaa00); color: #000; }
.rank-2 { background: linear-gradient(135deg, #c0c0c0, #a0a0a0); color: #000; }
.rank-3 { background: linear-gradient(135deg, #cd7f32, #b06a2a); color: #fff; }

.stock-name { font-size: 13px; color: #e0e0e0; font-weight: 600; line-height: 1.3; }
.stock-code { font-size: 11px; color: #6c63ff; }

.score-cell { display: flex; align-items: center; gap: 6px; }
.score-cell.total { gap: 8px; }
.score-val { font-size: 14px; font-weight: 700; min-width: 30px; }
.score-val-sm { font-size: 12px; color: #aaa; min-width: 26px; }

.mini-bar {
  height: 6px;
  border-radius: 3px;
  max-width: 50px;
  transition: width 0.3s;
}

:deep(.top-row) td { background: rgba(108, 99, 255, 0.04) !important; }
</style>
