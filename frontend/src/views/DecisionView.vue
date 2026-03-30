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

    <div v-if="!decisions || !decisions.timestamp" class="panel" style="padding:40px 16px;text-align:center;">
      <a-empty description="暂无决策数据">
        <template #description>
          <div style="color:#888;">
            <p style="margin-bottom:4px;">决策数据在引擎运行并接收到实时行情后自动生成</p>
            <p style="font-size:12px;">若长时间无数据，请检查：1) 当前是否为交易时段 2) 数据源是否正常连接 3) 引擎是否处于暂停状态</p>
          </div>
        </template>
        <a-button type="primary" size="small" :loading="loading" @click="refresh">
          <ReloadOutlined /> 重新获取
        </a-button>
      </a-empty>
    </div>

    <template v-else>
    <StockScorePanel
      :scores="decisions?.stock_scores || {}"
      :mode="decisions?.mode || 'range'"
      :threshold="decisions?.buy_threshold || 70"
      :active-code="selectedCode"
      @select="(code) => selectedCode = code"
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
      >
        <template #bodyCell="{ column, record }">
          <template v-if="column.key === 'partial_exit_count'">
            <a-tag :color="record.partial_exit_count > 0 ? 'orange' : 'default'" size="small">
              第{{ record.partial_exit_count }}档
            </a-tag>
          </template>
          <template v-if="column.key === 'trailing_active'">
            {{ record.trailing_active ? '已激活' : '未激活' }}
          </template>
          <template v-if="column.key === 'stop_loss'">
            <span v-if="record.stop_loss" style="color:#f44336;">{{ record.stop_loss }}%</span>
            <span v-else style="color:#666;">-</span>
          </template>
          <template v-if="column.key === 'take_profit'">
            <span v-if="record.take_profit" style="color:#4caf50;">{{ record.take_profit }}%</span>
            <span v-else style="color:#666;">-</span>
          </template>
        </template>
      </a-table>
    </div>

    <a-row :gutter="16">
      <a-col :xs="24" :lg="12">
        <div class="panel" v-if="Object.keys(decisions?.position_plans || {}).length">
          <div class="panel-title">仓位计划</div>
          <a-table
            :columns="positionColumns"
            :data-source="positionList"
            :pagination="false"
            size="small"
            row-key="code"
          >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'target_ratio'">
                <a-progress
                  :percent="Math.round(record.target_ratio * 100)"
                  :stroke-color="record.target_ratio > 0.2 ? '#f44336' : '#6c63ff'"
                  size="small"
                  :show-info="true"
                />
              </template>
              <template v-if="column.key === 'add_count'">
                <a-tag color="blue" size="small">{{ record.add_count }}次</a-tag>
              </template>
            </template>
          </a-table>
        </div>
      </a-col>
      <a-col :xs="24" :lg="12">
        <div class="panel" v-if="Object.keys(decisions?.t_trade_states || {}).length">
          <div class="panel-title">做T监控</div>
          <a-table
            :columns="tTradeColumns"
            :data-source="tTradeList"
            :pagination="false"
            size="small"
            row-key="code"
          >
            <template #bodyCell="{ column, record }">
              <template v-if="column.key === 'status'">
                <a-tag :color="tTradeColor(record.status)" size="small">{{ tTradeLabel(record.status) }}</a-tag>
              </template>
            </template>
          </a-table>
        </div>
      </a-col>
    </a-row>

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
    </template>
  </div>
</template>

<script setup>
import { ref, computed, watch, onMounted } from 'vue'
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
  Object.entries(decisions.value?.stock_scores || {})
    .sort(([, a], [, b]) => (b.total || 0) - (a.total || 0))
    .map(([c, s]) => ({
      label: s.name ? `${c} ${s.name}` : c,
      value: c,
    }))
)

watch(codeOptions, (opts) => {
  if (opts.length && !selectedCode.value) {
    selectedCode.value = opts[0].value
  }
}, { immediate: true })

const exitList = computed(() => {
  const exits = decisions.value?.exit_states || {}
  const plans = decisions.value?.position_plans || {}
  return Object.entries(exits).map(([code, s]) => ({
    code, ...s,
    stop_loss: plans[code] ? (plans[code].stop_loss_pct * 100).toFixed(1) : null,
    take_profit: plans[code] ? (plans[code].take_profit_pct * 100).toFixed(1) : null,
  }))
})

const exitColumns = [
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '成本价', dataIndex: 'cost', width: 80, align: 'right' },
  { title: '最高价', dataIndex: 'highest', width: 80, align: 'right' },
  { title: '持仓天数', dataIndex: 'holding_days', width: 70, align: 'center' },
  { title: '止盈档位', key: 'partial_exit_count', width: 80, align: 'center' },
  { title: '止损线', key: 'stop_loss', width: 70, align: 'center' },
  { title: '止盈线', key: 'take_profit', width: 70, align: 'center' },
  { title: '追踪止盈', key: 'trailing_active', width: 80, align: 'center' },
  { title: '追踪价', dataIndex: 'trailing_stop', width: 80, align: 'right' },
]

const positionList = computed(() =>
  Object.entries(decisions.value?.position_plans || {}).map(([code, p]) => ({ code, ...p }))
)

const positionColumns = [
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '目标仓位', key: 'target_ratio', width: 120 },
  { title: '入场评分', dataIndex: 'entry_score', width: 80, align: 'center' },
  { title: '已加仓', key: 'add_count', width: 70, align: 'center' },
  { title: '止损%', dataIndex: 'stop_loss_pct', width: 70, align: 'right', customRender: ({ text }) => text != null ? (text * 100).toFixed(1) + '%' : '-' },
  { title: '止盈%', dataIndex: 'take_profit_pct', width: 70, align: 'right', customRender: ({ text }) => text != null ? (text * 100).toFixed(1) + '%' : '-' },
]

const tTradeList = computed(() =>
  Object.entries(decisions.value?.t_trade_states || {}).map(([code, t]) => ({
    code,
    status: t.status,
    rebuy_price: t.pending_rebuy?.sell_price ?? '-',
    rebuy_shares: t.pending_rebuy?.shares ?? '-',
    high_price: t.pending_rebuy?.high_price ?? '-',
  }))
)

const tTradeColumns = [
  { title: '代码', dataIndex: 'code', width: 80 },
  { title: '操作状态', key: 'status', width: 100, align: 'center' },
  { title: '卖出价', dataIndex: 'rebuy_price', width: 80, align: 'right' },
  { title: '待回买股数', dataIndex: 'rebuy_shares', width: 90, align: 'right' },
  { title: '盘中高点', dataIndex: 'high_price', width: 80, align: 'right' },
]

function tTradeLabel(status) {
  return { forward_bought: '正T买入', reverse_sold: '反T卖出', rebuy_done: '回买完成', rebuy_timeout: '超时放弃' }[status] || status
}

function tTradeColor(status) {
  return { forward_bought: 'blue', reverse_sold: 'orange', rebuy_done: 'green', rebuy_timeout: 'red' }[status] || 'default'
}

async function refresh() {
  loading.value = true
  await Promise.all([store.fetchDecisionsData(), store.fetchDecisionHistoryData()])
  loading.value = false
}

onMounted(refresh)
</script>
