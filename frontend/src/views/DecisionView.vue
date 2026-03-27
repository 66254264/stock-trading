<template>
  <div class="decision-view">
    <a-row :gutter="16" style="margin-bottom:16px;">
      <a-col :span="16">
        <div class="panel" style="padding:12px 16px;">
          <a-space>
            <a-button type="primary" size="small" :loading="loading" @click="refresh">
              <ReloadOutlined /> 刷新决策
            </a-button>
            <template v-if="decisions">
              <a-tag color="blue">{{ decisions.mode_cn || decisions.mode }}</a-tag>
              <a-tag>更新: {{ (decisions.timestamp || '').substring(11, 19) }}</a-tag>
              <a-tag color="gold">买入阈值: {{ decisions.buy_threshold }}分</a-tag>
            </template>
          </a-space>
        </div>
      </a-col>
      <a-col :span="8">
        <div class="panel" style="padding:12px 16px;text-align:center;">
          <span style="color:#888;font-size:12px;">已评估股票</span>
          <div style="font-size:24px;font-weight:700;color:#6c63ff;">{{ stockCount }}</div>
        </div>
      </a-col>
    </a-row>

    <StockScorePanel
      :scores="decisions?.stock_scores || {}"
      :mode="decisions?.mode || 'range'"
      :threshold="decisions?.buy_threshold || 70"
    />

    <a-row :gutter="16">
      <a-col :xs="24" :lg="14">
        <SignalTimeline :signals="decisions?.signals || []" />
      </a-col>
      <a-col :xs="24" :lg="10">
        <div class="panel">
          <div class="panel-title">五维雷达图</div>
          <a-select
            v-model:value="selectedCode"
            :options="codeOptions"
            placeholder="选择股票查看雷达图"
            style="width:100%;margin-bottom:12px;"
            size="small"
          />
          <RadarScore :scores="decisions?.stock_scores || {}" :code="selectedCode" />
        </div>
      </a-col>
    </a-row>

    <div class="panel" v-if="Object.keys(decisions?.exit_states || {}).length">
      <div class="panel-title">出场监控</div>
      <a-table
        :columns="exitColumns"
        :data-source="exitList"
        :pagination="false"
        size="small"
        row-key="code"
      />
    </div>

    <div class="panel" v-if="decisionHistory.length">
      <div class="panel-title">决策历史（最近{{ decisionHistory.length }}条）</div>
      <a-timeline>
        <a-timeline-item
          v-for="(h, i) in decisionHistory.slice().reverse().slice(0, 10)"
          :key="i"
          :color="h.signals?.length ? '#6c63ff' : '#555'"
        >
          <span style="font-size:11px;color:#666;">{{ (h.timestamp || '').substring(11, 19) }}</span>
          <span style="margin-left:8px;">{{ h.mode_cn }} | {{ Object.keys(h.stock_scores || {}).length }}股评分</span>
          <span v-if="h.signals?.length" style="margin-left:8px;color:#ff9800;">{{ h.signals.length }}个信号</span>
        </a-timeline-item>
      </a-timeline>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ReloadOutlined } from '@ant-design/icons-vue'
import { useTradingStore } from '../stores/trading'
import StockScorePanel from '../components/decision/StockScorePanel.vue'
import SignalTimeline from '../components/decision/SignalTimeline.vue'
import RadarScore from '../components/charts/RadarScore.vue'

const store = useTradingStore()
const loading = ref(false)
const selectedCode = ref('')

const decisions = computed(() => store.decisions)
const decisionHistory = computed(() => store.decisionHistory)
const stockCount = computed(() => Object.keys(decisions.value?.stock_scores || {}).length)

const codeOptions = computed(() =>
  Object.keys(decisions.value?.stock_scores || {}).map(c => ({ label: c, value: c }))
)

const exitList = computed(() =>
  Object.entries(decisions.value?.exit_states || {}).map(([code, s]) => ({ code, ...s }))
)

const exitColumns = [
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '成本价', dataIndex: 'cost', width: 80, align: 'right' },
  { title: '最高价', dataIndex: 'highest', width: 80, align: 'right' },
  { title: '持仓天数', dataIndex: 'holding_days', width: 80, align: 'center' },
  { title: '追踪止盈', dataIndex: 'trailing_active', width: 80, align: 'center', customRender: ({ text }) => text ? '已激活' : '未激活' },
  { title: '追踪价', dataIndex: 'trailing_stop', width: 80, align: 'right' },
]

async function refresh() {
  loading.value = true
  await Promise.all([store.fetchDecisionsData(), store.fetchDecisionHistoryData()])
  loading.value = false
}

onMounted(refresh)
</script>
