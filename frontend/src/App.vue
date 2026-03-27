<template>
  <a-config-provider :theme="themeConfig">
    <a-layout class="app-layout">
      <AppSidebar :collapsed="collapsed" @toggle="collapsed = !collapsed" />
      <a-layout>
        <AppHeader :collapsed="collapsed" @toggle="collapsed = !collapsed" />
        <a-layout-content class="main-content">
          <router-view v-slot="{ Component }">
            <transition name="fade" mode="out-in">
              <component :is="Component" />
            </transition>
          </router-view>
        </a-layout-content>
      </a-layout>
    </a-layout>
  </a-config-provider>
</template>

<script setup>
import { ref } from 'vue'
import { theme } from 'ant-design-vue'
import AppSidebar from './components/layout/AppSidebar.vue'
import AppHeader from './components/layout/AppHeader.vue'

const collapsed = ref(false)

const themeConfig = {
  algorithm: theme.darkAlgorithm,
  token: {
    colorPrimary: '#6c63ff',
    colorBgContainer: '#1a1a2e',
    colorBgElevated: '#16213e',
    colorBgLayout: '#0f0f23',
    colorBorder: '#2a2a4a',
    colorText: '#e0e0e0',
    colorTextSecondary: '#8888aa',
    borderRadius: 8,
    fontSize: 13,
  },
}
</script>

<style scoped>
.app-layout {
  min-height: 100vh;
  background: #0f0f23;
}
.main-content {
  padding: 16px 20px;
  min-height: calc(100vh - 52px);
  overflow-y: auto;
}
</style>
