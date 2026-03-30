<template>
  <div class="panel">
    <div class="panel-title">
      股票评分矩阵
      <span class="mode-tag">{{ modeCN }} | 买入阈值 {{ threshold }}分</span>
    </div>
    <a-table
      :columns="columns"
      :data-source="scoreList"
      :pagination="false"
      size="small"
      row-key="code"
      :row-class-name="rowClass"
      :custom-row="(record) => ({ onClick: () => emit('select', record.code), style: { cursor: 'pointer' } })"
    >
      <template #bodyCell="{ column, record }">
        <template v-if="column.key === 'total'">
          <span :style="{ color: scoreColor(record.total), fontWeight: 700, fontSize: '15px' }">
            {{ record.total }}
          </span>
        </template>
        <template v-if="['trend','momentum','volume','volatility','pattern'].includes(column.key)">
          <div class="score-cell">
            <div class="score-bar" :style="{ width: record[column.key] + '%', background: barColor(record[column.key]) }" />
            <span class="score-num">{{ record[column.key] }}</span>
          </div>
        </template>
        <template v-if="column.key === 'sector_bonus'">
          <span :style="{ color: record.sector_bonus > 0 ? '#f44336' : record.sector_bonus < 0 ? '#4caf50' : '#888', fontWeight: 600 }">
            {{ record.sector_bonus > 0 ? '+' : '' }}{{ record.sector_bonus }}
          </span>
        </template>
        <template v-if="column.key === 'status'">
          <a-tag :color="record.pass ? 'green' : 'default'">{{ record.pass ? '通过' : '未达标' }}</a-tag>
        </template>
      </template>
    </a-table>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  scores: { type: Object, default: () => ({}) },
  mode: { type: String, default: 'range' },
  threshold: { type: Number, default: 70 },
  activeCode: { type: String, default: '' },
})

const emit = defineEmits(['select'])

const modeCN = computed(() => ({ bull: '进攻模式', range: '均衡模式', bear: '防御模式' }[props.mode] || props.mode))

const scoreList = computed(() =>
  Object.entries(props.scores)
    .map(([code, s]) => ({ code, ...s }))
    .sort((a, b) => b.total - a.total)
)

function scoreColor(v) {
  if (v >= 80) return '#f44336'
  if (v >= 60) return '#ff9800'
  if (v >= 40) return '#e0e0e0'
  return '#4caf50'
}

function barColor(v) {
  if (v >= 70) return '#f44336'
  if (v >= 50) return '#ff9800'
  if (v >= 30) return '#6c63ff'
  return '#4caf50'
}

function rowClass(record) {
  const cls = []
  if (record.pass) cls.push('row-pass')
  if (record.code === props.activeCode) cls.push('row-active')
  return cls.join(' ')
}

const columns = [
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '名称', dataIndex: 'name', width: 90, ellipsis: true },
  { title: '综合分', key: 'total', width: 80, align: 'center' },
  { title: '趋势', key: 'trend', width: 100 },
  { title: '动量', key: 'momentum', width: 100 },
  { title: '量价', key: 'volume', width: 100 },
  { title: '波动', key: 'volatility', width: 100 },
  { title: '形态', key: 'pattern', width: 100 },
  { title: '板块联动', key: 'sector_bonus', width: 80, align: 'center' },
  { title: '状态', key: 'status', width: 80, align: 'center' },
]
</script>

<style scoped>
.mode-tag { font-size: 12px; color: #6c63ff; margin-left: 12px; font-weight: 400; }
.score-cell { position: relative; height: 20px; }
.score-bar { position: absolute; left: 0; top: 4px; height: 12px; border-radius: 3px; opacity: 0.3; transition: width 0.3s; }
.score-num { position: relative; z-index: 1; font-size: 12px; font-weight: 600; }
:deep(.row-pass) { background: rgba(76, 175, 80, 0.05) !important; }
:deep(.row-active) { background: rgba(108, 99, 255, 0.12) !important; }
</style>
