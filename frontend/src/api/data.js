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
