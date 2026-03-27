<template>
  <div class="regime-card" :class="cardClass">
    <div class="regime-body">
      <div class="regime-left">
        <div class="regime-label">市场环境研判</div>
        <div class="regime-name">{{ regime.regime || '--' }}</div>
        <div class="regime-score" :style="{ color: scoreColor }">
          {{ scoreText }}
        </div>
        <div class="regime-hint">综合评分 (-1 ~ +1)</div>
      </div>
      <div class="regime-right">
        <DimensionBar label="趋势" :value="regime.trend || 0" />
        <DimensionBar label="动量" :value="regime.momentum || 0" />
        <DimensionBar label="波动" :value="regime.volatility || 0" />
        <DimensionBar label="资金" :value="regime.volume || 0" />
        <DimensionBar label="位置" :value="regime.position || 0" />
      </div>
    </div>
    <div class="regime-footer">
      <div class="rf-item">运行模式<b>{{ modeCN }}</b></div>
      <div class="rf-item">当前策略<b>{{ strategyNames }}</b></div>
      <div class="rf-item">仓位上限<b>{{ maxPos }}</b></div>
      <div class="rf-item">买入阈值<b>{{ buyThreshold }}</b></div>
      <div class="rf-item">引擎状态<b :style="{ color: engineColor }">{{ engineText }}</b></div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import DimensionBar from './DimensionBar.vue'

const props = defineProps({
  regime: { type: Object, default: () => ({}) },
  status: { type: Object, default: () => ({}) },
})

const score = computed(() => props.regime.score || 0)
const scoreText = computed(() => (score.value >= 0 ? '+' : '') + score.value.toFixed(3))
const scoreColor = computed(() => score.value > 0.15 ? '#f44336' : score.value < -0.15 ? '#4caf50' : '#ff9800')
const cardClass = computed(() => score.value > 0.15 ? 'regime-bull' : score.value < -0.15 ? 'regime-bear' : 'regime-range')

const modeCN = computed(() => ({ paper: '模拟盘', live: '实盘' }[props.status.mode] || props.status.mode || '--'))
const strategyNames = computed(() => (props.status.strategy_names || []).join(', ') || '--')
const maxPos = computed(() => props.regime.max_position ? (props.regime.max_position * 100).toFixed(0) + '%' : '--')
const buyThreshold = computed(() => props.regime.buy_threshold ? props.regime.buy_threshold.toFixed(0) + '分' : '--')

const isPaused = computed(() => props.status.health?.paused)
const engineText = computed(() => isPaused.value ? '已暂停' : props.status.running ? '运行中' : '已停止')
const engineColor = computed(() => isPaused.value ? '#ff9800' : props.status.running ? '#4caf50' : '#f44336')
</script>

<style scoped>
.regime-card {
  border-radius: 12px;
  padding: 24px;
  margin-bottom: 16px;
  border: 1px solid #2a2a4a;
  transition: background 0.5s;
}
.regime-bull { background: linear-gradient(135deg, #3d1111 0%, #1a1a2e 60%); }
.regime-range { background: linear-gradient(135deg, #3d3311 0%, #1a1a2e 60%); }
.regime-bear { background: linear-gradient(135deg, #113d11 0%, #1a1a2e 60%); }

.regime-body { display: flex; gap: 30px; align-items: stretch; }
.regime-left { flex: 0 0 260px; display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center; }
.regime-label { font-size: 12px; color: #8888aa; letter-spacing: 1px; margin-bottom: 6px; }
.regime-name { font-size: 26px; font-weight: 800; margin-bottom: 4px; }
.regime-score { font-size: 40px; font-weight: 900; line-height: 1; }
.regime-hint { font-size: 11px; color: #555; margin-top: 4px; }
.regime-right { flex: 1; display: flex; flex-direction: column; gap: 10px; justify-content: center; }

.regime-footer { display: flex; gap: 20px; flex-wrap: wrap; margin-top: 16px; padding-top: 14px; border-top: 1px solid #2a2a4a; }
.rf-item { font-size: 12px; color: #8888aa; }
.rf-item b { color: #e0e0e0; font-size: 13px; margin-left: 4px; }

@media (max-width: 900px) { .regime-body { flex-direction: column; } }
</style>
