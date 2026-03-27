export async function fetchKLine(code, period = 'daily', startDate = '', endDate = '') {
  const params = new URLSearchParams({ period, start_date: startDate, end_date: endDate })
  const res = await fetch(`/api/data/kline/${code}?${params}`)
  return res.json()
}

export async function fetchStockNames(codes = []) {
  const params = codes.length ? `?codes=${codes.join(',')}` : ''
  const res = await fetch(`/api/data/stock_names${params}`)
  return res.json()
}

export async function fetchScreenerResult() {
  const res = await fetch('/api/screener/result')
  return res.json()
}

export async function runScreener(topN = 20) {
  const res = await fetch('/api/screener/run', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ top_n: topN }),
  })
  return res.json()
}

export async function mergeToPool(codes) {
  const res = await fetch('/api/screener/merge', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ codes }),
  })
  return res.json()
}
