<template>
  <div class="panel">
    <div class="panel-title">权益走势</div>
    <div ref="chartRef" style="height: 280px;" />
    <a-empty v-if="!data.length" description="暂无权益历史数据" />
  </div>
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  data: { type: Array, default: () => [] },
})

const chartRef = ref(null)
let chart = null

async function render() {
  if (!chartRef.value || !props.data.length) return
  const { Area } = await import('@antv/g2plot')
  if (chart) { chart.destroy(); chart = null }
  chart = new Area(chartRef.value, {
    data: props.data.map(d => ({ date: d.date, value: d.total })),
    xField: 'date',
    yField: 'value',
    smooth: true,
    color: '#6c63ff',
    areaStyle: { fill: 'l(270) 0:rgba(108,99,255,0) 1:rgba(108,99,255,0.15)' },
    xAxis: { label: { style: { fill: '#555' } } },
    yAxis: { label: { style: { fill: '#555' }, formatter: v => '¥' + (v / 10000).toFixed(1) + 'w' } },
    theme: { background: 'transparent' },
    tooltip: { formatter: d => ({ name: '总资产', value: '¥' + d.value.toLocaleString() }) },
  })
  chart.render()
}

watch(() => props.data, render, { deep: true })
onMounted(render)
onUnmounted(() => { if (chart) chart.destroy() })
</script>
