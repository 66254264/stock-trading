<template>
  <a-layout-sider
    :collapsed="collapsed"
    :trigger="null"
    collapsible
    :width="220"
    :collapsed-width="64"
    class="sidebar"
  >
    <div class="logo" @click="$emit('toggle')">
      <span class="logo-icon">Q</span>
      <span v-if="!collapsed" class="logo-text">智能量化</span>
    </div>
    <a-menu
      mode="inline"
      :selected-keys="[currentRoute]"
      class="sidebar-menu"
      @click="onMenuClick"
    >
      <a-menu-item key="monitor">
        <template #icon><DashboardOutlined /></template>
        <span>实时监控</span>
      </a-menu-item>
      <a-menu-item key="screener">
        <template #icon><ThunderboltOutlined /></template>
        <span>智能选股</span>
      </a-menu-item>
      <a-menu-item key="decision">
        <template #icon><AimOutlined /></template>
        <span>决策透明</span>
      </a-menu-item>
      <a-menu-item key="kline">
        <template #icon><StockOutlined /></template>
        <span>K线分析</span>
      </a-menu-item>
      <a-menu-item key="backtest">
        <template #icon><ExperimentOutlined /></template>
        <span>回测分析</span>
      </a-menu-item>
      <a-menu-item key="logs">
        <template #icon><FileTextOutlined /></template>
        <span>交易日志</span>
      </a-menu-item>
    </a-menu>
  </a-layout-sider>
</template>

<script setup>
import { computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  DashboardOutlined,
  ThunderboltOutlined,
  AimOutlined,
  StockOutlined,
  ExperimentOutlined,
  FileTextOutlined,
} from '@ant-design/icons-vue'

defineProps({ collapsed: Boolean })
defineEmits(['toggle'])

const router = useRouter()
const route = useRoute()
const menuKeyMap = { Monitor: 'monitor', Screener: 'screener', Decision: 'decision', KLine: 'kline', Backtest: 'backtest', Logs: 'logs' }
const currentRoute = computed(() => menuKeyMap[route.name] || 'monitor')

const routeNameMap = {
  monitor: 'Monitor',
  screener: 'Screener',
  decision: 'Decision',
  kline: 'KLine',
  backtest: 'Backtest',
  logs: 'Logs',
}

function onMenuClick({ key }) {
  router.push({ name: routeNameMap[key] || key })
}
</script>

<style scoped>
.sidebar {
  background: #0d0d1f !important;
  border-right: 1px solid #2a2a4a;
}
.sidebar :deep(.ant-layout-sider-children) {
  display: flex;
  flex-direction: column;
}
.logo {
  height: 52px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  cursor: pointer;
  border-bottom: 1px solid #2a2a4a;
  flex-shrink: 0;
}
.logo-icon {
  width: 32px;
  height: 32px;
  background: linear-gradient(135deg, #6c63ff, #4a3f8a);
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 900;
  font-size: 18px;
  color: #fff;
}
.logo-text {
  font-size: 16px;
  font-weight: 700;
  color: #ffd700;
  letter-spacing: 1px;
}
.sidebar-menu {
  background: transparent !important;
  border-right: none !important;
  flex: 1;
}
.sidebar-menu :deep(.ant-menu-item) {
  margin: 4px 8px;
  border-radius: 8px;
  color: #8888aa;
}
.sidebar-menu :deep(.ant-menu-item-selected) {
  background: rgba(108, 99, 255, 0.15) !important;
  color: #6c63ff !important;
}
.sidebar-menu :deep(.ant-menu-item:hover) {
  color: #e0e0e0 !important;
}
</style>
