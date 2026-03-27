export async function runBacktest(stocks, strategies, startDate, endDate) {
  const fd = new FormData()
  fd.append('stocks', stocks)
  fd.append('strategies', strategies)
  fd.append('start_date', startDate)
  fd.append('end_date', endDate || '')
  const res = await fetch('/api/backtest', { method: 'POST', body: fd })
  return res.json()
}

export async function runWalkForward() {
  const res = await fetch('/api/walkforward', { method: 'POST' })
  return res.json()
}
