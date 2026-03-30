<template>
  <div v-if="!code" style="height:300px;display:flex;align-items:center;justify-content:center;color:#666;font-size:13px;">
    请在上方选择股票查看雷达图
  </div>
  <div v-else ref="chartRef" style="height: 300px;" />
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  scores: { type: Object, default: () => ({}) },
  code: { type: String, default: '' },
})

const chartRef = ref(null)
let chart = null

async function render() {
  if (!chartRef.value || !props.code || !props.scores[props.code]) return
  const s = props.scores[props.code]
  const data = [
    { dim: '趋势', value: s.trend || 0 },
    { dim: '动量', value: s.momentum || 0 },
    { dim: '量价', value: s.volume || 0 },
    { dim: '波动', value: s.volatility || 0 },
    { dim: '形态', value: s.pattern || 0 },
  ]
  const { Radar } = await import('@antv/g2plot')
  if (chart) { chart.destroy(); chart = null }
  chart = new Radar(chartRef.value, {
    data,
    xField: 'dim',
    yField: 'value',
    meta: { value: { min: 0, max: 100 } },
    area: { style: { fillOpacity: 0.15, fill: '#6c63ff' } },
    point: { size: 3, style: { fill: '#6c63ff' } },
    line: { style: { stroke: '#6c63ff', lineWidth: 2 } },
    xAxis: { label: { style: { fill: '#888' } } },
    yAxis: { label: false, grid: { line: { style: { stroke: '#2a2a4a' } } } },
    theme: { background: 'transparent' },
  })
  chart.render()
}

watch(() => [props.code, props.scores], render, { deep: true })
onMounted(render)
onUnmounted(() => { if (chart) chart.destroy() })
</script>
