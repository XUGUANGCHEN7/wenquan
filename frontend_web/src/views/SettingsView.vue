<script setup lang="ts">
import { onMounted, ref } from "vue"
import { api } from "../api"
import { ApiError } from "../api/client"
import { formatMoney, parseYuanToCents } from "../utils/format"
import { configLabel, configLabels, configUpdatePayload, isMoneyConfig, isVisiblePriceConfig, type Config } from "./priceConfig"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"

interface BusinessHours { opens_at: string; closes_at: string; rest_today: boolean; business_date: string }
const businessHours = ref<BusinessHours | null>(null)
const contactText = ref("")
const contactVersion = ref(0)
const contactSaving = ref(false)
const contactError = ref("")
const contactNotice = ref("")
const configs = ref<Config[]>([])
const configDrafts = ref<Record<string, string>>({})
const configErrors = ref<Record<string, string>>({})
const configSaving = ref<Record<string, boolean>>({})
const loading = ref(true)
const error = ref("")
const notice = ref("")
const visitDate = ref(new Date(Date.now() + 86400000).toISOString().slice(0, 10))
const adultYuan = ref("29.00")
const childYuan = ref("29.00")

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
    const contact = configsData.find(item => item.key === "business_contact")
    contactText.value = contact?.description ?? ""
    contactVersion.value = contact?.value ?? 0
    contactError.value = ""
    contactNotice.value = ""
    const configOrder = Object.keys(configLabels)
    configs.value = configsData
      .filter(isVisiblePriceConfig)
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

async function saveContact() {
  if (contactSaving.value) return
  contactSaving.value = true
  contactError.value = ""
  contactNotice.value = ""
  try {
    const saved = await api.put<{ text: string; version: number }>("/admin/contact", {
      text: contactText.value, version: contactVersion.value,
    })
    contactText.value = saved.text
    contactVersion.value = saved.version
    contactNotice.value = saved.text ? "已保存，两个小程序下次打开“联系客服”时显示新内容。" : "已恢复两个小程序各自的默认说明。"
  } catch (cause) {
    contactError.value = cause instanceof Error ? cause.message : "客服内容保存失败"
  } finally {
    contactSaving.value = false
  }
}

async function saveConfig(item: Config) {
  const key = item.key
  if (configSaving.value[key]) return
  configSaving.value[key] = true
  configErrors.value[key] = ""
  notice.value = ""
  try {
    const payload = configUpdatePayload(item, configDrafts.value[key] ?? "")
    const saved = await api.post<Config>(`/admin/config/${key}`, payload)
    item.value = saved.value
    item.description = saved.description
    configDrafts.value[key] = isMoneyConfig(item) ? formatMoney(saved.value) : String(saved.value)
    notice.value = `${configLabel(item)}已更新并写入审计`
  } catch (cause) {
    if (cause instanceof ApiError && cause.code === "VALIDATION_ERROR") {
      configErrors.value[key] = "配置校验失败，请核对金额和配置说明"
    } else {
      configErrors.value[key] = cause instanceof Error ? cause.message : "保存失败，请重试"
    }
  } finally {
    configSaving.value[key] = false
  }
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
        <form class="form-stack contact-settings" @submit.prevent="saveContact">
          <label>联系客服
            <textarea v-model="contactText" rows="5" maxlength="1000" :disabled="contactSaving"
              placeholder="可填写客服电话、服务时间和咨询说明" @input="contactNotice = ''"></textarea>
          </label>
          <p class="hint">购票和点餐小程序共用此内容，支持换行，最多 1000 字。留空保存可恢复默认说明。</p>
          <button class="button secondary" :disabled="contactSaving">{{ contactSaving ? "正在保存…" : "保存客服内容" }}</button>
          <p v-if="contactError" class="form-error" role="alert">{{ contactError }}</p>
          <p v-if="contactNotice" class="success-note" role="status">{{ contactNotice }}</p>
        </form>
      </section>
      <section class="panel"><div class="panel-head"><h2>基础价格与时长</h2></div>
        <div v-for="item in configs" :key="item.key" class="config-row">
          <div>
            <strong>{{ configLabel(item) }}</strong>
            <small v-if="!configLabels[item.key]">未登记说明的配置项，请核对后再修改。</small>
          </div>
          <input v-if="isMoneyConfig(item)" v-model="configDrafts[item.key]" type="text" inputmode="decimal"
            placeholder="0.00" :aria-label="configLabel(item) + '（元）'" :disabled="configSaving[item.key]"
            @blur="normalizeConfigDraft(item)" @input="configErrors[item.key] = ''" />
          <input v-else v-model="configDrafts[item.key]" type="number" min="0" step="1" :aria-label="configLabel(item)"
            :disabled="configSaving[item.key]" @input="configErrors[item.key] = ''" />
          <button class="mini-button" :disabled="configSaving[item.key]" @click="saveConfig(item)">保存</button>
          <p v-if="configErrors[item.key]" class="form-error" role="alert">{{ configErrors[item.key] }}</p>
        </div>
      </section>
      <section class="panel"><div class="panel-head"><h2>节假日日历与旧版日期票价</h2></div>
        <p class="hint">此处登记节假日日期。新购公共票使用上方配置的四项票价。单独日期的价格用于原按日期购票订单。</p>
        <form class="form-stack" @submit.prevent="savePrice"><label>日期<input v-model="visitDate" type="date" /></label><div class="form-row"><label>成人票价（元）<input v-model="adultYuan" type="text" inputmode="decimal" placeholder="0.00" @blur="adultYuan = normalizeYuan(adultYuan)" /></label><label>儿童、老人票价（元）<input v-model="childYuan" type="text" inputmode="decimal" placeholder="0.00" @blur="childYuan = normalizeYuan(childYuan)" /></label></div><button class="button secondary">保存当日规则</button></form>
      </section>
    </div>
  </DataState>
</template>

<style scoped>
.config-row .form-error { grid-column: 1 / -1; margin: 0; }
.contact-settings { margin-top: var(--space-6); padding-top: var(--space-5); border-top: 1px solid var(--line); }
.contact-settings textarea { font-size: 14px; line-height: 1.6; }
.contact-settings p { margin: 0; }
</style>
