<template>
  <div class="config-row">
    <div class="config-label">监控股票池</div>
    <a-input-group compact>
      <a-input
        v-model:value="stocksText"
        placeholder="如: 000001,600519,000858"
        style="width: calc(100% - 100px);"
      />
      <a-button type="primary" :loading="loading" @click="onUpdate">更新股票池</a-button>
    </a-input-group>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { message } from 'ant-design-vue'
import { updateStocks } from '../../api/trading'

const props = defineProps({
  stockCodes: { type: Array, default: () => [] },
})
const emit = defineEmits(['updated'])

const stocksText = ref('')
const loading = ref(false)

watch(() => props.stockCodes, (codes) => {
  if (codes.length && !stocksText.value) {
    stocksText.value = codes.join(',')
  }
}, { immediate: true })

async function onUpdate() {
  if (!stocksText.value.trim()) { message.warning('股票池不能为空'); return }
  loading.value = true
  try {
    const data = await updateStocks(stocksText.value.trim())
    if (data.error) { message.error(data.error); return }
    message.success('股票池已更新')
    emit('updated')
  } catch (e) { message.error('操作失败') }
  finally { loading.value = false }
}
</script>

<style scoped>
.config-row { margin-bottom: 14px; }
.config-label { font-size: 12px; color: #666; margin-bottom: 6px; letter-spacing: 0.5px; }
</style>
