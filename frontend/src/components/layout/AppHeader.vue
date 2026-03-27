<template>
  <a-layout-header class="app-header">
    <div class="header-left">
      <MenuFoldOutlined
        v-if="!collapsed"
        class="trigger"
        @click="$emit('toggle')"
      />
      <MenuUnfoldOutlined
        v-else
        class="trigger"
        @click="$emit('toggle')"
      />
      <span class="page-title">{{ pageTitle }}</span>
    </div>
    <div class="header-right">
      <a-tag v-if="engineStatus" :color="engineRunning ? 'green' : 'red'">
        {{ engineRunning ? '引擎运行中' : '引擎未启动' }}
      </a-tag>
      <a-tag v-if="mode" color="blue">{{ modeCN }}</a-tag>
      <span class="clock">{{ clock }}</span>
    </div>
  </a-layout-header>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { MenuFoldOutlined, MenuUnfoldOutlined } from '@ant-design/icons-vue'
import { useTradingStore } from '../../stores/trading'

defineProps({ collapsed: Boolean })
defineEmits(['toggle'])

const route = useRoute()
const store = useTradingStore()
const clock = ref('')
let timer = null

const pageTitle = computed(() => route.meta?.title || '实时监控')
const engineStatus = computed(() => store.status)
const engineRunning = computed(() => store.status?.running)
const mode = computed(() => store.status?.mode)
const modeCN = computed(() => ({ paper: '模拟盘', live: '实盘' }[mode.value] || mode.value))

function updateClock() {
  clock.value = new Date().toLocaleString('zh-CN')
}

onMounted(() => {
  updateClock()
  timer = setInterval(updateClock, 1000)
})
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.app-header {
  height: 52px;
  padding: 0 20px;
  background: #0d0d1f !important;
  border-bottom: 1px solid #2a2a4a;
  display: flex;
  align-items: center;
  justify-content: space-between;
  line-height: 52px;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}
.trigger {
  font-size: 18px;
  cursor: pointer;
  color: #8888aa;
  transition: color 0.2s;
}
.trigger:hover { color: #e0e0e0; }
.page-title {
  font-size: 16px;
  font-weight: 600;
  color: #ffd700;
  letter-spacing: 0.5px;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.clock {
  font-size: 12px;
  color: #555;
  font-family: monospace;
}
</style>
