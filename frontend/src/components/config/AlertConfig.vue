<template>
  <a-row :gutter="12">
    <a-col :span="11">
      <div class="config-label">
        <a-checkbox v-model:checked="form.enableDingtalk">启用钉钉推送</a-checkbox>
      </div>
      <a-input v-model:value="form.dingtalkWebhook" placeholder="钉钉群机器人 Webhook URL" size="small" />
    </a-col>
    <a-col :span="11">
      <div class="config-label">
        <a-checkbox v-model:checked="form.enableWechat">启用微信推送</a-checkbox>
      </div>
      <a-input v-model:value="form.wechatWebhook" placeholder="企业微信 Webhook / Server酱 URL" size="small" />
    </a-col>
    <a-col :span="2" style="display:flex;align-items:flex-end;">
      <a-button type="primary" size="small" @click="onSave">保存</a-button>
    </a-col>
  </a-row>
</template>

<script setup>
import { reactive } from 'vue'
import { message } from 'ant-design-vue'
import { updateAlertConfig } from '../../api/trading'

const form = reactive({
  enableDingtalk: false,
  dingtalkWebhook: '',
  enableWechat: false,
  wechatWebhook: '',
})

async function onSave() {
  try {
    await updateAlertConfig(form)
    message.success('报警配置已保存')
  } catch (e) { message.error('保存失败') }
}
</script>

<style scoped>
.config-label { font-size: 12px; color: #666; margin-bottom: 6px; }
</style>
