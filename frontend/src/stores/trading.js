import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import * as tradingApi from '../api/trading'

export const useTradingStore = defineStore('trading', () => {
  const status = ref(null)
  const todayTrades = ref([])
  const alerts = ref([])
  const decisions = ref(null)
  const decisionHistory = ref([])
  const equityHistory = ref([])
  const autoRefresh = ref(false)
  const loading = ref(false)

  let refreshTimer = null

  const regime = computed(() => status.value?.market_regime || {})
  const positions = computed(() => status.value?.positions || {})
  const balance = computed(() => status.value?.balance || {})
  const stockCodes = computed(() => status.value?.stock_codes || [])

  async function fetchAll() {
    loading.value = true
    try {
      const [s, t, a] = await Promise.all([
        tradingApi.fetchStatus(),
        tradingApi.fetchTodayTrades(),
        tradingApi.fetchAlerts(),
      ])
      status.value = s
      todayTrades.value = t.trades || []
      alerts.value = a.alerts || []
    } catch (e) {
      console.error('fetchAll failed:', e)
    } finally {
      loading.value = false
    }
  }

  async function fetchDecisionsData() {
    try {
      const d = await tradingApi.fetchDecisions()
      if (!d.error) decisions.value = d
    } catch (e) {
      console.error('fetchDecisions failed:', e)
    }
  }

  async function fetchDecisionHistoryData() {
    try {
      const d = await tradingApi.fetchDecisionHistory()
      decisionHistory.value = d.history || []
    } catch (e) {
      console.error('fetchDecisionHistory failed:', e)
    }
  }

  async function fetchEquity() {
    try {
      const d = await tradingApi.fetchEquityHistory()
      equityHistory.value = d.history || []
    } catch (e) {
      console.error('fetchEquity failed:', e)
    }
  }

  function startAutoRefresh(interval = 8000) {
    stopAutoRefresh()
    autoRefresh.value = true
    refreshTimer = setInterval(fetchAll, interval)
  }

  function stopAutoRefresh() {
    autoRefresh.value = false
    if (refreshTimer) {
      clearInterval(refreshTimer)
      refreshTimer = null
    }
  }

  function toggleAutoRefresh(interval = 8000) {
    if (autoRefresh.value) stopAutoRefresh()
    else startAutoRefresh(interval)
  }

  return {
    status, todayTrades, alerts, decisions, decisionHistory, equityHistory,
    autoRefresh, loading,
    regime, positions, balance, stockCodes,
    fetchAll, fetchDecisionsData, fetchDecisionHistoryData, fetchEquity,
    startAutoRefresh, stopAutoRefresh, toggleAutoRefresh,
  }
})
