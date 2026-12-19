<script setup lang="ts">
import { computed, onMounted, ref } from "vue"
import { api } from "../api"
import { formatMoney } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"

interface ReportSummary {
  period: string; period_start: string; period_end: string
  ticket_revenue_cents: number; private_revenue_cents: number; dining_revenue_cents: number
  recharge_principal_cents: number
  recharge_gift_cents: number
}

const period = ref<"day" | "week" | "month" | "year">("day")
const anchor = ref(new Date(Date.now() + 8 * 60 * 60 * 1000).toISOString().slice(0, 10))
const report = ref<ReportSummary | null>(null)
const loading = ref(false)
const error = ref("")
const periodLabel = computed(() => ({ day: "单日", week: "单周", month: "单月", year: "单年" }[period.value]))
const incomeTotal = computed(() => report.value
  ? report.value.ticket_revenue_cents + report.value.private_revenue_cents + report.value.dining_revenue_cents
  : 0)

async function load() {
  loading.value = true; error.value = ""
  try {
    report.value = await api.get<ReportSummary>(`/operations/reports/summary?period=${period.value}&anchor=${anchor.value}`)
  } catch (cause) { error.value = cause instanceof Error ? cause.message : "财务报表读取失败" }
  finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <PageHeader eyebrow="FINANCIAL SUMMARY" title="财务汇总" description="按日、周、月或年查看营业收入、充值本金和赠送金额。">
    <select v-model="period" class="inline-input" @change="load"><option value="day">单日</option><option value="week">单周</option><option value="month">单月</option><option value="year">单年</option></select>
    <input v-model="anchor" type="date" class="inline-input" /><button class="button primary compact" @click="load">查询{{ periodLabel }}</button>
  </PageHeader>
  <DataState :loading="loading" :error="error" :empty="!report" @retry="load">
    <p v-if="report" class="page-note">统计区间：{{ report.period_start }} 至 {{ report.period_end }}</p>
    <section v-if="report" class="panel"><div class="panel-head"><h2>收入财务</h2></div>
      <div class="metric-grid compact-metrics">
        <article class="metric-card"><span>公共浴室票券收入</span><strong>{{ formatMoney(report.ticket_revenue_cents) }}</strong><small>按核销时间逐张计入票价</small></article>
        <article class="metric-card"><span>私汤收入</span><strong>{{ formatMoney(report.private_revenue_cents) }}</strong><small>核销分房成功后计入订单金额</small></article>
        <article class="metric-card"><span>点餐收入</span><strong>{{ formatMoney(report.dining_revenue_cents) }}</strong><small>已支付且可送达订单</small></article>
        <article class="metric-card income-total"><span>收入合计</span><strong>{{ formatMoney(incomeTotal) }}</strong><small>公共浴室票券＋私汤＋点餐</small></article>
      </div>
    </section>
    <section v-if="report" class="panel"><div class="panel-head"><h2>非收入财务</h2></div>
      <div class="metric-grid compact-metrics recharge-metrics">
        <article class="metric-card warning"><span>充值本金</span><strong>{{ formatMoney(report.recharge_principal_cents) }}</strong><small>会员储值负债</small></article>
        <article class="metric-card warning"><span>充值赠送</span><strong>{{ formatMoney(report.recharge_gift_cents) }}</strong><small>与本金分账</small></article>
      </div>
    </section>
    <section v-if="report" class="panel"><div class="panel-head"><h2>口径提示</h2></div>
      <ul class="task-list">
        <li><span>01</span><div><strong>公共票和私汤按核销统计，点餐按付款统计</strong><p>公共票按核销时间逐张计入。私汤按核销分房成功的时间计入整单金额。退款以渠道确认和财务对账为准。</p></div></li>
        <li><span>02</span><div><strong>充值不是收入</strong><p>本金和赠送余额是会员负债，点餐、票券和私汤消费完成后才形成对应收入。</p></div></li>
      </ul>
    </section>
  </DataState>
</template>

<style scoped>
@media (min-width: 521px) {
  .recharge-metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
.income-total { border-color: var(--ink); background: var(--surface-2); }
.income-total strong { color: var(--accent); }
</style>
