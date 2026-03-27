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
  const wsConnected = ref(false)

  let refreshTimer = null
  let ws = null
  let reconnectTimer = null
  let reconnectDelay = 1000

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

  // ====================== WebSocket 实时推送 ======================

  function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return
    }

    const protocol = location.protocol === 'https:' ? 'wss' : 'ws'
    const url = `${protocol}://${location.host}/ws/trading`

    try {
      ws = new WebSocket(url)
    } catch (e) {
      console.warn('WebSocket 创建失败, 降级轮询:', e)
      _fallbackToPolling()
      return
    }

    ws.onopen = () => {
      wsConnected.value = true
      reconnectDelay = 1000
      if (reconnectTimer) {
        clearTimeout(reconnectTimer)
        reconnectTimer = null
      }
      stopAutoRefresh()
      console.log('[WS] 连接成功，停止 HTTP 轮询')
    }

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data)
        if (msg.type === 'status_update') {
          if (msg.status) status.value = msg.status
          if (msg.trades) todayTrades.value = msg.trades.trades || []
          if (msg.alerts) alerts.value = msg.alerts.alerts || []
        }
      } catch (e) {
        console.warn('[WS] 消息解析失败:', e)
      }
    }

    ws.onclose = () => {
      wsConnected.value = false
      ws = null
      console.log('[WS] 连接断开，降级轮询 + 定时重连')
      _fallbackToPolling()
      reconnectTimer = setTimeout(() => {
        connectWebSocket()
      }, reconnectDelay)
      reconnectDelay = Math.min(reconnectDelay * 2, 30000)
    }

    ws.onerror = () => {
      // onclose 会随后触发，在那里处理重连
    }
  }

  function disconnectWebSocket() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    if (ws) {
      try { ws.close() } catch (_) {}
      ws = null
    }
    wsConnected.value = false
  }

  function _fallbackToPolling() {
    if (!autoRefresh.value && !refreshTimer) {
      startAutoRefresh(8000)
    }
  }

  return {
    status, todayTrades, alerts, decisions, decisionHistory, equityHistory,
    autoRefresh, loading, wsConnected,
    regime, positions, balance, stockCodes,
    fetchAll, fetchDecisionsData, fetchDecisionHistoryData, fetchEquity,
    startAutoRefresh, stopAutoRefresh, toggleAutoRefresh,
    connectWebSocket, disconnectWebSocket,
  }
})
