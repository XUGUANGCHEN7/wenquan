<script setup lang="ts">
import { onMounted, ref } from "vue"
import { api } from "../api"
import { formatMoney, parseYuanToCents } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"

interface Config { key: string; value: number; description: string }
interface BusinessHours { opens_at: string; closes_at: string; rest_today: boolean; business_date: string }
const businessHours = ref<BusinessHours | null>(null)
interface ConfigMeta { label: string; description: string; money: boolean }
const configMeta: Record<string, ConfigMeta> = {
  deposit_amount_cents: { label: "手牌押金", description: "", money: true },
  private_slot_price_cents: { label: "私汤基础价", description: "", money: true },
  ticket_weekday_cents: { label: "工作日成人票", description: "", money: true },
  ticket_weekday_child_cents: { label: "工作日儿童票", description: "", money: true },
  ticket_weekend_cents: { label: "节假日成人票", description: "", money: true },
  ticket_holiday_child_cents: { label: "节假日儿童票", description: "", money: true },
}
const hiddenConfigKeys = new Set(["extension_price_cents", "extension_minutes", "ticket_child_cents"])
const configs = ref<Config[]>([])
const configDrafts = ref<Record<string, string>>({})
const loading = ref(true)
const error = ref("")
const notice = ref("")
const visitDate = ref(new Date(Date.now() + 86400000).toISOString().slice(0, 10))
const adultYuan = ref("29.00")
const childYuan = ref("29.00")

function isMoneyConfig(item: Config) {
  return item.key.endsWith("_cents") || configMeta[item.key]?.money === true
}
function configLabel(item: Config) {
  return configMeta[item.key]?.label ?? "其他配置项"
}
function configDescription(item: Config) {
  return configMeta[item.key]?.description ?? "未登记说明的配置项，请核对后再修改。"
}
function syncConfigDrafts() {
  configDrafts.value = Object.fromEntries(configs.value.map((item) => [
    item.key, isMoneyConfig(item) ? formatMoney(item.value) : String(item.value),
  ]))
}
function normalizeYuan(value: string) {
  const cents = parseYuanToCents(value)
  return cents === null ? value : formatMoney(cents)
}
function normalizeConfigDraft(item: Config) {
  configDrafts.value[item.key] = normalizeYuan(configDrafts.value[item.key] ?? "")
}

async function load() {
  loading.value = true; error.value = ""
  try {
    const [configsData, hoursData] = await Promise.all([
      api.get<Config[]>("/admin/config"),
      api.get<BusinessHours>("/catalog/business-hours"),
    ])
    businessHours.value = hoursData
    const configOrder = Object.keys(configMeta)
    configs.value = configsData
      .filter((item) => !item.key.startsWith("business_") && !hiddenConfigKeys.has(item.key))
      .sort((a, b) => {
        const aOrder = configOrder.indexOf(a.key)
        const bOrder = configOrder.indexOf(b.key)
        return (aOrder < 0 ? configOrder.length : aOrder) - (bOrder < 0 ? configOrder.length : bOrder)
      })
    syncConfigDrafts()
  } catch (cause) { error.value = cause instanceof Error ? cause.message : "配置读取失败" }
  finally { loading.value = false }
}

function showError(cause: unknown, fallback = "保存失败") {
  error.value = cause instanceof Error ? cause.message : fallback
}

async function saveBusinessHours() {
  if (!businessHours.value) return
  error.value = ""; notice.value = ""
  try {
    businessHours.value = await api.post<BusinessHours>("/admin/business-hours", businessHours.value)
    notice.value = "营业时间与今日休息设置已保存，小程序首页将在一分钟内同步"
  } catch (cause) { showError(cause) }
}

async function saveConfig(item: Config) {
  error.value = ""; notice.value = ""
  const cents = isMoneyConfig(item) ? parseYuanToCents(configDrafts.value[item.key] ?? "") : null
  const minutes = isMoneyConfig(item) ? null : Number(configDrafts.value[item.key])
  if (isMoneyConfig(item) && cents === null) { error.value = `${configLabel(item)}金额格式不正确，请输入元，最多两位小数`; return }
  if (!isMoneyConfig(item) && (!Number.isInteger(minutes) || (minutes ?? 0) < 0)) { error.value = `${configLabel(item)}必须是非负整数`; return }
  const value = isMoneyConfig(item) ? cents! : minutes!
  try {
    await api.post(`/admin/config/${item.key}`, { value, description: configDescription(item) })
    item.value = value
    configDrafts.value[item.key] = isMoneyConfig(item) ? formatMoney(value) : String(value)
    notice.value = `${configLabel(item)}已更新并写入审计`
  } catch (cause) { showError(cause) }
}
async function savePrice() {
  error.value = ""; notice.value = ""
  const adultCents = parseYuanToCents(adultYuan.value)
  const childCents = parseYuanToCents(childYuan.value)
  if (adultCents === null || childCents === null) { error.value = "票价格式不正确，请输入元，最多两位小数"; return }
  try {
    await api.post(`/admin/ticket-prices/${visitDate.value}`, { adult_cents: adultCents, child_cents: childCents, is_holiday: true, note: "管理员手工维护节假日价格" })
    notice.value = "票种价格已更新"
  } catch (cause) { showError(cause) }
}

onMounted(load)
</script>

<template>
  <PageHeader eyebrow="管理员专用 · 服务端统一规则" title="价格配置" description="维护营业时间、基础价格与时长、节假日票价；金额以元录入并保留两位小数。" />
  <p v-if="notice" class="success-note">{{ notice }}</p>
  <DataState :loading="loading" :error="error" :empty="false" @retry="load">
    <div class="settings-grid">
      <section v-if="businessHours" class="panel"><div class="panel-head"><h2>温泉营业时间</h2></div>
        <form class="form-stack" @submit.prevent="saveBusinessHours">
          <div class="form-row"><label>开始时间（北京时间）<input v-model="businessHours.opens_at" type="time" required /></label><label>结束时间（北京时间）<input v-model="businessHours.closes_at" type="time" required /></label></div>
          <label class="check-row"><input v-model="businessHours.rest_today" type="checkbox" />今日休息（{{ businessHours.business_date }}）</label>
          <p class="hint">休息设置仅当天有效，次日自动恢复按营业时间判断；结束时间须晚于开始时间。</p>
          <button class="button secondary">保存营业设置</button>
        </form>
      </section>
      <section class="panel"><div class="panel-head"><h2>基础价格与时长</h2></div>
        <div v-for="item in configs" :key="item.key" class="config-row"><div><strong>{{ configLabel(item) }}</strong><small>{{ configDescription(item) }}</small></div><input v-if="isMoneyConfig(item)" v-model="configDrafts[item.key]" type="text" inputmode="decimal" placeholder="0.00" aria-label="金额（元）" @blur="normalizeConfigDraft(item)" /><input v-else v-model="configDrafts[item.key]" type="number" min="0" step="1" aria-label="整数" /><button class="mini-button" @click="saveConfig(item)">保存</button></div>
      </section>
      <section class="panel"><div class="panel-head"><h2>节假日日历与旧版日期票价</h2></div>
        <p class="hint">此处登记节假日日期。新购公共票使用上方工作日、节假日成人及儿童四项票价；单独日期的价格用于原按日期购票订单。</p>
        <form class="form-stack" @submit.prevent="savePrice"><label>日期<input v-model="visitDate" type="date" /></label><div class="form-row"><label>成人票价（元）<input v-model="adultYuan" type="text" inputmode="decimal" placeholder="0.00" @blur="adultYuan = normalizeYuan(adultYuan)" /></label><label>儿童票价（元）<input v-model="childYuan" type="text" inputmode="decimal" placeholder="0.00" @blur="childYuan = normalizeYuan(childYuan)" /></label></div><button class="button secondary">保存当日规则</button></form>
      </section>
    </div>
  </DataState>
</template>
