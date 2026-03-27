<template>
  <div class="engine-controls">
    <a-space wrap>
      <a-button type="primary" size="small" @click="$emit('refresh')">
        <ReloadOutlined /> 刷新状态
      </a-button>
      <a-button size="small" style="background: #ff9800; border-color: #ff9800;" @click="onPause">
        <PauseCircleOutlined /> 暂停交易
      </a-button>
      <a-button size="small" style="background: #4caf50; border-color: #4caf50;" @click="onResume">
        <PlayCircleOutlined /> 恢复交易
      </a-button>
      <a-popconfirm title="确认一键清仓所有持仓？" @confirm="onSellAll" ok-text="确认" cancel-text="取消">
        <a-button danger size="small"><ClearOutlined /> 一键清仓</a-button>
      </a-popconfirm>
      <a-popconfirm title="确认重置模拟账户？所有数据将清零！" @confirm="onReset" ok-text="确认" cancel-text="取消">
        <a-button size="small"><UndoOutlined /> 重置账户</a-button>
      </a-popconfirm>
      <a-switch
        v-model:checked="autoRefreshOn"
        checked-children="自动刷新"
        un-checked-children="手动"
        @change="$emit('toggleAutoRefresh')"
      />
      <a-tag :color="store.wsConnected ? 'green' : 'red'">
        {{ store.wsConnected ? 'WS 实时' : 'HTTP 轮询' }}
      </a-tag>
    </a-space>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { message } from 'ant-design-vue'
import {
  ReloadOutlined, PauseCircleOutlined, PlayCircleOutlined,
  ClearOutlined, UndoOutlined,
} from '@ant-design/icons-vue'
import * as api from '../../api/trading'
import { useTradingStore } from '../../stores/trading'

const store = useTradingStore()

const emit = defineEmits(['refresh', 'toggleAutoRefresh'])
const autoRefreshOn = ref(false)

async function onPause() {
  await api.pauseEngine()
  message.success('交易已暂停')
  emit('refresh')
}
async function onResume() {
  await api.resumeEngine()
  message.success('交易已恢复')
  emit('refresh')
}
async function onSellAll() {
  const data = await api.forceSellAll()
  message.success(`清仓完成，卖出 ${data.sold || 0} 只`)
  emit('refresh')
}
async function onReset() {
  const data = await api.resetAccount()
  if (data.error) { message.error(data.error); return }
  message.success('账户已重置')
  emit('refresh')
}
</script>

<style scoped>
.engine-controls { margin-bottom: 14px; }
</style>
