<template>
  <div class="panel">
    <div class="panel-title">信号流</div>
    <a-segmented v-model:value="filter" :options="filterOptions" size="small" style="margin-bottom:12px;" />
    <div class="signal-list">
      <div
        v-for="(sig, i) in filteredSignals"
        :key="i"
        class="signal-item"
        :class="sig.direction"
      >
        <div class="sig-header">
          <a-tag :color="sig.direction === 'buy' ? 'red' : 'green'" size="small">
            {{ sig.direction === 'buy' ? '买入' : '卖出' }}
          </a-tag>
          <span class="sig-code">{{ sig.code }}</span>
          <span v-if="sig.name" class="sig-name">{{ sig.name }}</span>
          <span class="sig-strategy">{{ sig.strategy }}</span>
          <a-tag v-if="sig.resonance_count >= 2" color="volcano" size="small" class="resonance-tag">
            共振×{{ sig.resonance_count }}
          </a-tag>
          <span v-if="sig.time" class="sig-time">{{ sig.time }}</span>
        </div>
        <div class="sig-metrics">
          <span>置信度 <b>{{ (sig.confidence * 100).toFixed(0) }}%</b></span>
          <span>权重 <b>{{ sig.weight.toFixed(3) }}</b></span>
        </div>
        <div class="sig-reason">{{ sig.reason }}</div>
      </div>
      <a-empty v-if="!filteredSignals.length" description="暂无信号" />
    </div>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'

const props = defineProps({
  signals: { type: Array, default: () => [] },
})

const filter = ref('all')
const filterOptions = [
  { label: '全部', value: 'all' },
  { label: '买入', value: 'buy' },
  { label: '卖出', value: 'sell' },
]

const filteredSignals = computed(() => {
  if (filter.value === 'all') return props.signals
  return props.signals.filter(s => s.direction === filter.value)
})
</script>

<style scoped>
.signal-list { max-height: 400px; overflow-y: auto; }
.signal-item {
  padding: 10px 14px;
  background: #16213e;
  border-radius: 8px;
  margin-bottom: 6px;
  border-left: 3px solid;
}
.signal-item.buy { border-color: #f44336; }
.signal-item.sell { border-color: #4caf50; }
.sig-header { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
.sig-code { font-weight: 700; font-size: 14px; }
.sig-name { font-size: 13px; color: #ccc; }
.sig-strategy { font-size: 11px; color: #666; margin-left: auto; }
.sig-time { font-size: 11px; color: #888; }
.sig-metrics { font-size: 11px; color: #888; display: flex; gap: 16px; }
.sig-metrics b { color: #e0e0e0; }
.sig-reason { font-size: 11px; color: #6c63ff; margin-top: 4px; }
.resonance-tag { font-size: 10px; animation: pulse 1.5s infinite; }
@keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.6; } }
</style>
