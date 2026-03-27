<template>
  <div class="kline-view">
    <div class="panel" style="padding:12px 16px;">
      <a-space wrap>
        <a-select
          v-model:value="selectedCode"
          :options="codeOptions"
          placeholder="选择股票"
          style="width:200px;"
          size="small"
          show-search
          :filter-option="filterOption"
        />
        <a-input
          v-model:value="customCode"
          placeholder="或输入代码"
          style="width:120px;"
          size="small"
          @press-enter="loadCustom"
        />
        <a-segmented v-model:value="period" :options="periodOptions" size="small" @change="loadData" />
        <a-button type="primary" size="small" :loading="loading" @click="loadData">
          <ReloadOutlined /> 加载
        </a-button>
        <a-button size="small" @click="forceReload" title="清除缓存并重新加载">
          <ClearOutlined /> 刷新数据
        </a-button>
        <a-tag v-if="cacheHit" color="cyan" style="margin-left:4px;">缓存</a-tag>
        <span v-if="activeStockName" class="active-stock-label">
          {{ activeCode }} {{ activeStockName }}
        </span>
      </a-space>
    </div>

    <a-row :gutter="16">
      <a-col :xs="24" :lg="18">
        <div class="panel" style="padding:12px;">
          <KLinePanel :data="klineData" />
        </div>
      </a-col>
      <a-col :xs="24" :lg="6">
        <div class="panel">
          <div class="panel-title">股票信息</div>
          <div class="info-item"><span>代码</span><b>{{ activeCode }}</b></div>
          <div class="info-item"><span>名称</span><b>{{ activeStockName || '--' }}</b></div>
          <div class="info-item"><span>周期</span><b>{{ periodLabel }}</b></div>
          <div class="info-item"><span>数据量</span><b>{{ klineData.length }} 条</b></div>
        </div>
        <div class="panel" v-if="stockScore">
          <div class="panel-title">五维评分</div>
          <div class="score-list">
            <div v-for="dim in dims" :key="dim.key" class="score-row">
              <span>{{ dim.label }}</span>
              <a-progress
                :percent="stockScore[dim.key] || 0"
                :stroke-color="scoreColor(stockScore[dim.key])"
                :show-info="true"
                size="small"
              />
            </div>
            <div class="score-total">
              综合: <b :style="{ color: scoreColor(stockScore.total) }">{{ stockScore.total }}</b>分
            </div>
          </div>
        </div>
      </a-col>
    </a-row>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { ReloadOutlined, ClearOutlined } from '@ant-design/icons-vue'
import { useTradingStore } from '../stores/trading'
import { fetchKLine, fetchStockNames } from '../api/data'
import KLinePanel from '../components/charts/KLinePanel.vue'

const route = useRoute()

const store = useTradingStore()

const selectedCode = ref('')
const customCode = ref('')
const period = ref('daily')
const loading = ref(false)
const klineData = ref([])
const activeStockName = ref('')
const stockNameMap = reactive({})
const cacheHit = ref(false)

const CACHE_MAX = 50
const klineCache = new Map()

const periodOptions = [
  { label: '日K', value: 'daily' },
  { label: '5分', value: '5' },
  { label: '15分', value: '15' },
  { label: '30分', value: '30' },
  { label: '60分', value: '60' },
]

const periodLabel = computed(() => periodOptions.find(p => p.value === period.value)?.label || period.value)

const codeOptions = computed(() => {
  const codes = new Set([...(store.stockCodes || []), ...Object.keys(store.positions || {})])
  return [...codes].map(c => ({
    label: stockNameMap[c] ? `${c} ${stockNameMap[c]}` : c,
    value: c,
  }))
})

const activeCode = computed(() => selectedCode.value || customCode.value || '')

const stockScore = computed(() => {
  if (!activeCode.value || !store.decisions?.stock_scores) return null
  return store.decisions.stock_scores[activeCode.value]
})

const dims = [
  { key: 'trend', label: '趋势' },
  { key: 'momentum', label: '动量' },
  { key: 'volume', label: '量价' },
  { key: 'volatility', label: '波动' },
  { key: 'pattern', label: '形态' },
]

function scoreColor(v) {
  if (v >= 70) return '#f44336'
  if (v >= 50) return '#ff9800'
  return '#4caf50'
}

function filterOption(input, option) {
  return option.label.toLowerCase().includes(input.toLowerCase())
}

function loadCustom() {
  if (customCode.value.trim()) {
    selectedCode.value = customCode.value.trim()
    loadData()
  }
}

async function loadData(skipCache = false) {
  const code = activeCode.value
  if (!code) return
  const cacheKey = `${code}_${period.value}`

  if (!skipCache && klineCache.has(cacheKey)) {
    const cached = klineCache.get(cacheKey)
    klineData.value = cached.data
    activeStockName.value = cached.name || stockNameMap[code] || ''
    cacheHit.value = true
    return
  }

  cacheHit.value = false
  loading.value = true
  try {
    const res = await fetchKLine(code, period.value)
    const data = res.data || []
    klineData.value = data
    if (res.name) {
      activeStockName.value = res.name
      stockNameMap[code] = res.name
    }
    if (klineCache.size >= CACHE_MAX) {
      klineCache.delete(klineCache.keys().next().value)
    }
    klineCache.set(cacheKey, { data, name: res.name || '' })
  } catch (e) {
    console.error('K线加载失败:', e)
  } finally {
    loading.value = false
  }
}

function forceReload() {
  const code = activeCode.value
  if (!code) return
  const cacheKey = `${code}_${period.value}`
  klineCache.delete(cacheKey)
  loadData(true)
}

async function loadStockNames() {
  try {
    const codes = [...new Set([...(store.stockCodes || []), ...Object.keys(store.positions || {})])]
    if (!codes.length) return
    const names = await fetchStockNames(codes)
    Object.assign(stockNameMap, names)
  } catch (e) {
    console.error('加载股票名称失败:', e)
  }
}

watch(selectedCode, (code) => {
  if (code) {
    activeStockName.value = stockNameMap[code] || ''
    loadData()
  }
})

onMounted(async () => {
  await store.fetchAll()
  store.fetchDecisionsData()
  await loadStockNames()

  const queryCode = route.query.code
  if (queryCode) {
    selectedCode.value = String(queryCode)
  } else if (codeOptions.value.length) {
    selectedCode.value = codeOptions.value[0].value
  }
})
</script>

<style scoped>
.active-stock-label { color: #ffd700; font-size: 14px; font-weight: 600; margin-left: 8px; }
.info-item { display: flex; justify-content: space-between; padding: 6px 0; font-size: 12px; color: #888; border-bottom: 1px solid #2a2a4a; }
.info-item b { color: #e0e0e0; }
.score-list { margin-top: 8px; }
.score-row { margin-bottom: 8px; font-size: 12px; color: #888; }
.score-total { text-align: center; margin-top: 12px; font-size: 16px; color: #888; }
.score-total b { font-size: 24px; }
</style>
