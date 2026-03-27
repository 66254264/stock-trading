import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    redirect: '/monitor',
  },
  {
    path: '/monitor',
    name: 'Monitor',
    component: () => import('../views/MonitorView.vue'),
    meta: { title: '实时监控', icon: 'DashboardOutlined' },
  },
  {
    path: '/decision',
    name: 'Decision',
    component: () => import('../views/DecisionView.vue'),
    meta: { title: '决策透明', icon: 'AimOutlined' },
  },
  {
    path: '/screener',
    name: 'Screener',
    component: () => import('../views/ScreenerView.vue'),
    meta: { title: '智能选股', icon: 'ThunderboltOutlined' },
  },
  {
    path: '/kline',
    name: 'KLine',
    component: () => import('../views/KLineView.vue'),
    meta: { title: 'K线分析', icon: 'StockOutlined' },
  },
  {
    path: '/backtest',
    name: 'Backtest',
    component: () => import('../views/BacktestView.vue'),
    meta: { title: '回测分析', icon: 'ExperimentOutlined' },
  },
  {
    path: '/logs',
    name: 'Logs',
    component: () => import('../views/LogView.vue'),
    meta: { title: '交易日志', icon: 'FileTextOutlined' },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

export default router
