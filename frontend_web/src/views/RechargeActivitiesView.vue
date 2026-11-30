<script setup lang="ts">
import { onMounted, ref } from "vue"
import { api } from "../api"
import { formatMoney, parseYuanToCents } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"

interface Activity { id: string; name: string; principal_cents: number; gift_cents: number; active?: boolean; starts_on?: string | null; ends_on?: string | null }
const activities = ref<Activity[]>([])
const loading = ref(true), saving = ref(false)
const error = ref(""), formError = ref(""), notice = ref("")
const selectedActivityId = ref("")
const activityForm = ref({ id: "", name: "", principalYuan: "200.00", giftYuan: "20.00", active: true, startsOn: "", endsOn: "" })

function normalizeYuan(value: string) {
  const cents = parseYuanToCents(value)
  return cents === null ? value : formatMoney(cents)
}
function activityWindow(item: Activity) {
  if (!item.starts_on) return ""
  return ` · ${item.starts_on} 至 ${item.ends_on ?? "不设结束"}`
}
async function load() {
  loading.value = true; error.value = ""
  try { activities.value = await api.get<Activity[]>("/catalog/recharge-activities") }
  catch (cause) { error.value = cause instanceof Error ? cause.message : "充值活动读取失败" }
  finally { loading.value = false }
}
function selectActivity(id: string) {
  selectedActivityId.value = id
  formError.value = ""; notice.value = ""
  const found = activities.value.find(item => item.id === id)
  activityForm.value = found ? {
    id: found.id, name: found.name, principalYuan: formatMoney(found.principal_cents),
    giftYuan: formatMoney(found.gift_cents), active: found.active ?? true,
    startsOn: found.starts_on ?? "", endsOn: found.ends_on ?? "",
  } : { id: "", name: "", principalYuan: "200.00", giftYuan: "20.00", active: true, startsOn: "", endsOn: "" }
}
async function saveActivity() {
  if (saving.value) return
  formError.value = ""; notice.value = ""
  const principalCents = parseYuanToCents(activityForm.value.principalYuan)
  const giftCents = parseYuanToCents(activityForm.value.giftYuan)
  if (!activityForm.value.name.trim()) { formError.value = "请填写活动名称"; return }
  if (principalCents === null || giftCents === null) { formError.value = "充值金额格式不正确，请输入元，最多两位小数"; return }
  if (principalCents <= 0) { formError.value = "充值本金必须大于 0 元"; return }
  saving.value = true
  try {
    const result = await api.post<Activity>("/admin/recharge-activities", {
      id: activityForm.value.id || null, name: activityForm.value.name.trim(),
      principal_cents: principalCents, gift_cents: giftCents, active: activityForm.value.active,
      starts_on: activityForm.value.startsOn || null, ends_on: activityForm.value.endsOn || null,
    })
    await load()
    // Keep the saved activity selected even if it is no longer in the public list.
    if (!activities.value.some(item => item.id === result.id)) activities.value.push(result)
    selectActivity(result.id)
    notice.value = `充值活动 ${result.name} 已保存`
  } catch (cause) { formError.value = cause instanceof Error ? cause.message : "保存失败" }
  finally { saving.value = false }
}
onMounted(load)
</script>

<template>
  <PageHeader eyebrow="管理员专用 · 会员充值规则" title="充值活动" description="独立维护充值本金、赠送余额、活动有效期与启用状态；金额以元录入并保留两位小数。" />
  <p v-if="notice" class="success-note">{{ notice }}</p>
  <DataState :loading="loading" :error="error" :empty="false" @retry="load">
    <div class="settings-grid recharge-settings">
      <section class="panel"><div class="panel-head"><h2>充值活动（充本金赠余额）</h2></div>
        <label>选择活动<select :value="selectedActivityId" :disabled="saving" @change="selectActivity(($event.target as HTMLSelectElement).value)"><option value="">新建活动</option><option v-for="item in activities" :key="item.id" :value="item.id">{{ item.name }} · 本金 ¥{{ formatMoney(item.principal_cents) }}，赠 ¥{{ formatMoney(item.gift_cents) }}{{ activityWindow(item) }}</option></select></label>
        <form class="form-stack compact-form" @submit.prevent="saveActivity">
          <fieldset class="activity-fields" :disabled="saving">
            <label>活动名称<input v-model="activityForm.name" /></label>
            <div class="form-row"><label>本金（元）<input v-model="activityForm.principalYuan" type="text" inputmode="decimal" placeholder="0.00" @blur="activityForm.principalYuan = normalizeYuan(activityForm.principalYuan)" /></label><label>赠送余额（元）<input v-model="activityForm.giftYuan" type="text" inputmode="decimal" placeholder="0.00" @blur="activityForm.giftYuan = normalizeYuan(activityForm.giftYuan)" /></label></div>
            <div class="form-row"><label>开始日期（可选）<input v-model="activityForm.startsOn" type="date" /></label><label>结束日期（可选）<input v-model="activityForm.endsOn" type="date" /></label></div>
            <label class="check-row"><input v-model="activityForm.active" type="checkbox" />启用活动</label>
            <p v-if="formError" class="form-error" role="alert">{{ formError }}</p>
            <button class="button primary" type="submit">{{ saving ? '正在保存…' : '保存充值活动' }}</button>
          </fieldset>
        </form>
      </section>
    </div>
  </DataState>
</template>

<style scoped>
.recharge-settings{grid-template-columns:minmax(0,1fr);max-width:1000px}
.activity-fields{border:0;padding:0;margin:0;min-width:0;display:grid;gap:16px}
</style>
