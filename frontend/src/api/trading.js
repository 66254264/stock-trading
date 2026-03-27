const BASE = '/api'

export async function fetchStatus() {
  const res = await fetch(`${BASE}/trading/status`)
  return res.json()
}

export async function fetchTodayTrades() {
  const res = await fetch(`${BASE}/trading/today_trades`)
  return res.json()
}

export async function fetchAlerts() {
  const res = await fetch(`${BASE}/trading/alerts`)
  return res.json()
}

export async function fetchDecisions() {
  const res = await fetch(`${BASE}/trading/decisions`)
  return res.json()
}

export async function fetchDecisionHistory() {
  const res = await fetch(`${BASE}/trading/decision_history`)
  return res.json()
}

export async function fetchEquityHistory() {
  const res = await fetch(`${BASE}/trading/equity_history`)
  return res.json()
}

export async function pauseEngine(reason = 'Web手动暂停') {
  const fd = new FormData()
  fd.append('reason', reason)
  const res = await fetch(`${BASE}/trading/pause`, { method: 'POST', body: fd })
  return res.json()
}

export async function resumeEngine() {
  const res = await fetch(`${BASE}/trading/resume`, { method: 'POST' })
  return res.json()
}

export async function forceSellAll() {
  const res = await fetch(`${BASE}/trading/force_sell_all`, { method: 'POST' })
  return res.json()
}

export async function resetAccount() {
  const res = await fetch(`${BASE}/trading/reset_account`, { method: 'POST' })
  return res.json()
}

export async function updateStocks(stocks) {
  const fd = new FormData()
  fd.append('stocks', stocks)
  const res = await fetch(`${BASE}/trading/update_stocks`, { method: 'POST', body: fd })
  return res.json()
}

export async function updateAlertConfig(cfg) {
  const fd = new FormData()
  fd.append('enable_dingtalk', cfg.enableDingtalk ? 'true' : 'false')
  fd.append('dingtalk_webhook', cfg.dingtalkWebhook || '')
  fd.append('enable_wechat', cfg.enableWechat ? 'true' : 'false')
  fd.append('wechat_webhook', cfg.wechatWebhook || '')
  const res = await fetch(`${BASE}/trading/update_alert`, { method: 'POST', body: fd })
  return res.json()
}
