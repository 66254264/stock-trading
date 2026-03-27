export async function fetchTradeLogs(dateStr) {
  const res = await fetch(`/api/logs/trades/${dateStr}`)
  return res.json()
}

export async function fetchSignalLogs(dateStr) {
  const res = await fetch(`/api/logs/signals/${dateStr}`)
  return res.json()
}

export async function fetchRiskLogs(dateStr) {
  const res = await fetch(`/api/logs/risk/${dateStr}`)
  return res.json()
}

export async function fetchLogDates() {
  const res = await fetch('/api/logs/dates')
  return res.json()
}
