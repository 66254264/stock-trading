<template>
  <div class="dim-row">
    <span class="dim-label">{{ label }}</span>
    <div class="dim-bar-bg">
      <div class="dim-bar-center" />
      <div class="dim-bar-fill" :style="barStyle" />
    </div>
    <span class="dim-val" :style="{ color: valColor }">{{ formatted }}</span>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  label: String,
  value: { type: Number, default: 0 },
})

const pct = computed(() => ((props.value + 1) / 2) * 100)
const barStyle = computed(() => {
  const mid = 50
  if (props.value >= 0) {
    return { left: mid + '%', width: (pct.value - mid) + '%', background: '#f44336' }
  }
  return { left: pct.value + '%', width: (mid - pct.value) + '%', background: '#4caf50' }
})
const formatted = computed(() => (props.value >= 0 ? '+' : '') + props.value.toFixed(2))
const valColor = computed(() => props.value > 0.1 ? '#f44336' : props.value < -0.1 ? '#4caf50' : '#888')
</script>

<style scoped>
.dim-row { display: flex; align-items: center; gap: 10px; }
.dim-label { width: 50px; font-size: 12px; color: #8888aa; text-align: right; flex-shrink: 0; }
.dim-bar-bg { flex: 1; height: 8px; background: #0f0f23; border-radius: 4px; position: relative; overflow: hidden; }
.dim-bar-center { position: absolute; left: 50%; top: 0; bottom: 0; width: 1px; background: #444; }
.dim-bar-fill { position: absolute; top: 0; bottom: 0; border-radius: 4px; transition: left 0.5s, width 0.5s; }
.dim-val { width: 48px; font-size: 12px; font-weight: 600; text-align: left; flex-shrink: 0; }
</style>
