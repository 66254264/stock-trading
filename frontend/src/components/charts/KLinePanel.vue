<template>
  <div ref="chartRef" class="kline-container" />
</template>

<script setup>
import { ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { init, dispose } from 'klinecharts'

const props = defineProps({
  data: { type: Array, default: () => [] },
  trades: { type: Array, default: () => [] },
})

const chartRef = ref(null)
let chart = null

function renderChart() {
  if (!chartRef.value) return
  try {
    if (chart) { dispose(chartRef.value); chart = null }

    chart = init(chartRef.value, {
      styles: {
        grid: {
          show: true,
          horizontal: { show: true, size: 1, color: '#1e1e3a', style: 'dashed' },
          vertical: { show: true, size: 1, color: '#1e1e3a', style: 'dashed' },
        },
        candle: {
          priceMark: { last: { show: true } },
          bar: {
            upColor: '#f44336',
            downColor: '#4caf50',
            upBorderColor: '#f44336',
            downBorderColor: '#4caf50',
            upWickColor: '#f44336',
            downWickColor: '#4caf50',
          },
        },
        indicator: {
          lastValueMark: { show: true },
        },
        xAxis: { tickText: { color: '#666' } },
        yAxis: { tickText: { color: '#666' } },
        separator: { color: '#2a2a4a' },
        crosshair: {
          horizontal: { line: { color: '#6c63ff', style: 'dashed', dashedValue: [3, 3] } },
          vertical: { line: { color: '#6c63ff', style: 'dashed', dashedValue: [3, 3] } },
        },
      },
    })

    chart.createIndicator('MA', false, { id: 'candle_pane' })
    chart.createIndicator('VOL')
    chart.createIndicator('MACD')

    if (props.data.length) {
      chart.applyNewData(props.data)
    }
  } catch (e) {
    console.error('KLineChart render error:', e)
  }
}

watch(() => props.data, (newVal) => {
  if (chart && newVal?.length) {
    chart.applyNewData(newVal)
  } else {
    nextTick(renderChart)
  }
})

onMounted(() => nextTick(renderChart))
onUnmounted(() => { try { if (chartRef.value) dispose(chartRef.value) } catch(e) {} })
</script>

<style scoped>
.kline-container { width: 100%; height: 560px; background: #0f0f23; border-radius: 8px; }
</style>
