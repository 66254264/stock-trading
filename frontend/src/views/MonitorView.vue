<template>
  <div class="monitor-view">
    <RegimeCard :regime="store.regime" :status="store.status || {}" />

    <div class="panel">
      <EngineControl @refresh="store.fetchAll()" @toggleAutoRefresh="store.toggleAutoRefresh()" />
      <KpiGrid :status="store.status || {}" />
    </div>

    <PositionTable :positions="store.positions" />

    <a-row :gutter="16">
      <a-col :xs="24" :lg="12">
        <TradeTable :trades="store.todayTrades" />
      </a-col>
      <a-col :xs="24" :lg="12">
        <div class="panel">
          <div class="panel-title">报警记录</div>
          <div v-if="store.alerts.length" class="alerts-scroll">
            <div
              v-for="(a, i) in displayAlerts"
              :key="i"
              class="alert-item"
              :class="a.level || 'info'"
            >
              <div class="alert-time">{{ a.timestamp }}</div>
              <div class="alert-title">{{ a.title }}</div>
              <div class="alert-content">{{ (a.content || '').substring(0, 200) }}</div>
            </div>
          </div>
          <a-empty v-else description="暂无报警" />
        </div>
      </a-col>
    </a-row>

    <div class="panel">
      <div class="panel-title">运行配置</div>
      <StockPoolEditor :stock-codes="store.stockCodes" @updated="store.fetchAll()" />
      <AlertConfig />
    </div>

    <EquityCurve :data="store.equityHistory" />
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useTradingStore } from '../stores/trading'
import RegimeCard from '../components/market/RegimeCard.vue'
import KpiGrid from '../components/trading/KpiGrid.vue'
import EngineControl from '../components/trading/EngineControl.vue'
import PositionTable from '../components/trading/PositionTable.vue'
import TradeTable from '../components/trading/TradeTable.vue'
import StockPoolEditor from '../components/config/StockPoolEditor.vue'
import AlertConfig from '../components/config/AlertConfig.vue'
import EquityCurve from '../components/charts/EquityCurve.vue'

const store = useTradingStore()
const displayAlerts = computed(() => [...(store.alerts || [])].slice(-30).reverse())

onMounted(() => {
  store.fetchAll()
  store.fetchEquity()
  store.connectWebSocket()
})
</script>

<style scoped>
.alerts-scroll { max-height: 360px; overflow-y: auto; }
.alert-item {
  padding: 10px 14px;
  background: #16213e;
  border-radius: 8px;
  margin-bottom: 5px;
  border-left: 3px solid;
}
.alert-item.info { border-color: #2196f3; }
.alert-item.warning { border-color: #ff9800; }
.alert-item.danger { border-color: #f44336; }
.alert-item.critical { border-color: #d50000; background: #2a1010; }
.alert-time { font-size: 10px; color: #555; }
.alert-title { font-size: 12px; font-weight: 700; margin: 3px 0; }
.alert-content { font-size: 11px; color: #888; }
</style>
