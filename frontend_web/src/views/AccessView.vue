<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { api } from "../api"
import type { AccessOverview } from "../api/types"
import { formatDateTime, statusText } from "../utils/format"
import PageHeader from "../components/PageHeader.vue"
import DataState from "../components/DataState.vue"
import StatusBadge from "../components/StatusBadge.vue"
import { createLockerList } from "./lockerList"
const data = ref<AccessOverview | null>(null)
const loading = ref(true), error = ref(""), actionError = ref(""), notice = ref(""), busy = ref(false)
const zone = ref("MALE"), total = ref(0)
const editing = ref(false)
const zoneTotal = computed(() => data.value?.lockers.filter(row => row.zone === zone.value).length || 0)
watch([zone, zoneTotal], () => { total.value = zoneTotal.value }, { immediate: true })
const zoneName = (value: string) => ({MALE:"男柜区",FEMALE:"女柜区"}[value] || value)
const list = createLockerList(() => data.value?.lockers || [], zone)
const { state: listState, filtered, visible: lockers, currentPage, pageCount } = list
const jumpPage = ref(1)
watch(currentPage, value => { jumpPage.value = value })
onBeforeUnmount(list.dispose)
interface LockerUseRecord { id: string; ticket_no: string; order_no: string; status: string; started_at: string; ended_at: string | null }
interface LockerHistory { locker_id: string; number: string; zone: string; uses: LockerUseRecord[] }
const historyOpen = ref(false), historyLoading = ref(false), historyError = ref("")
const historyLocker = ref<{ number: string; zone: string } | null>(null)
const historyUses = ref<LockerUseRecord[]>([])
const historyStatusLabel = (status: string) => status === "ACTIVE" ? "使用中" : "已结束"
async function openHistory(locker: AccessOverview["lockers"][number]) {
  historyOpen.value = true; historyLocker.value = { number: locker.number, zone: locker.zone }
  historyLoading.value = true; historyError.value = ""; historyUses.value = []
  try { historyUses.value = (await api.get<LockerHistory>(`/operations/lockers/${locker.id}/uses`)).uses }
  catch (cause) { historyError.value = cause instanceof Error ? cause.message : "读取使用记录失败" }
  finally { historyLoading.value = false }
}
function closeHistory() { historyOpen.value = false }
function jump() { listState.page = Math.min(pageCount.value, Math.max(1, Math.trunc(Number(jumpPage.value)) || 1)); jumpPage.value = currentPage.value }
const tasks = computed(() => data.value?.device_tasks.filter(task => data.value?.lockers.some(row => row.id === task.locker_id && row.zone === zone.value)) || [])
async function load() {
  loading.value=true; error.value=""
  try {data.value=await api.get<AccessOverview>("/operations/access/overview")}
  catch(cause){error.value=cause instanceof Error ? cause.message : "读取失败"}
  finally{loading.value=false}
}
async function action(run: () => Promise<unknown>, message: string) {
  if(busy.value)return
  busy.value=true; actionError.value=""; notice.value=""
  try {await run(); await load(); notice.value=message}
  catch(cause){actionError.value=cause instanceof Error ? cause.message : "操作失败"}
  finally{busy.value=false}
}
function saveTotal() {
  if (total.value < zoneTotal.value && !window.confirm(`将${zoneName(zone.value)}柜号调整为 1 至 ${total.value}（共 ${total.value} 个）？范围外柜位会移除，历史使用记录会保留。`)) return
  const target = total.value
  return action(() => api.put("/operations/lockers/total", { zone: zone.value, total: target }), `柜号总数量已调整为 ${target} 个`)
}
function finish(id:string, useId:string | null){return action(()=>api.post(`/operations/lockers/${id}/finish`,{reason:"前台人工确认柜位使用结束",manual_use_id:useId}),"柜位已恢复空闲")}
function setEnabled(id: string, enabled: boolean) {
  return action(() => api.put(`/operations/lockers/${id}/enabled`, { enabled }), enabled ? "柜位已启用，恢复空闲" : "柜位已停用，不再参与分配")
}
function removeLocker(id: string, number: string) {
  if (!window.confirm(`确定删除 ${number} 号柜？删除后将不再参与分配，历史使用记录会保留。`)) return
  return action(() => api.delete(`/operations/lockers/${id}`), `已删除 ${number} 号柜`)
}
function move(id:string,event:Event){const value=(event.target as HTMLSelectElement).value; return action(()=>api.put(`/operations/lockers/${id}/zone`,{zone:value}),"柜区已调整")}
onMounted(load)
</script>
<template>
  <PageHeader eyebrow="LOCKER MANAGEMENT" title="手牌柜位" />
  <p v-if="notice" class="success-note">{{ notice }}</p><p v-if="actionError" class="form-error">{{ actionError }}</p>
  <DataState :loading="loading" :error="error" :empty="!data" @retry="load">
    <section class="panel">
      <div class="panel-head"><h2>柜位与设备任务</h2><button type="button" class="button" :class="editing ? 'primary' : 'secondary'" :disabled="busy" :aria-pressed="editing" @click="editing = !editing">{{ editing ? '完成编辑' : '编辑' }}</button></div>
      <div class="zone-tabs"><button v-for="value in ['MALE','FEMALE']" :key="value" class="button" :class="zone===value?'primary':'secondary'" @click="zone=value">{{ zoneName(value) }}（{{ data?.lockers.filter(row=>row.zone===value).length }}）</button></div>
      <div v-if="editing" class="total-settings"><div class="expand-row"><label>柜号总数量<input v-model.number="total" type="number" min="0" max="5000" /></label><button class="button primary" :disabled="busy || !Number.isInteger(total) || total<0 || total>5000" @click="saveTotal">保存{{ zoneName(zone) }}总数量</button></div></div>
      <div class="locker-filters">
        <label>查找柜号<input v-model="listState.query" type="search" autocomplete="off" /></label>
        <label>柜位状态<select v-model="listState.status"><option value="ALL">全部状态</option><option value="FREE">空闲</option><option value="IN_USE">使用中</option><option value="DISABLED">停用</option><option value="RESERVED">已预占</option></select></label>
        <button type="button" class="button secondary compact" @click="list.clear">清除筛选</button>
      </div>
      <div class="locker-pagination" aria-label="柜位分页">
        <label>每页<select v-model.number="listState.pageSize"><option :value="20">20 个</option><option :value="50">50 个</option><option :value="100">100 个</option></select></label>
        <button type="button" class="button secondary compact" :disabled="currentPage <= 1" @click="listState.page = currentPage - 1">上一页</button>
        <span>第 {{ currentPage }} / {{ pageCount }} 页</span>
        <button type="button" class="button secondary compact" :disabled="currentPage >= pageCount" @click="listState.page = currentPage + 1">下一页</button>
        <form class="locker-jump" @submit.prevent="jump"><label>跳至第<input v-model.number="jumpPage" type="number" min="1" :max="pageCount" aria-label="跳转页码" />页</label><button type="submit" class="button secondary compact">跳转</button></form>
      </div>
      <div class="table-wrap locker-table"><table><thead><tr><th>柜号</th><th>状态</th><th>票券号</th><th>所属区域</th><th>使用记录</th><th v-if="editing">操作</th></tr></thead><tbody>
        <tr v-for="locker in lockers" :key="locker.id">
          <td>{{ locker.number }}</td><td><StatusBadge class="locker-status" :status="locker.status" /></td><td>{{ locker.ticket_no || '—' }}</td>
          <td><select v-if="editing" :value="locker.zone" :aria-label="locker.number + ' 所属区域'" :disabled="busy || locker.status!=='FREE'" @change="move(locker.id,$event)"><option v-for="value in ['MALE','FEMALE']" :key="value" :value="value">{{ zoneName(value) }}</option></select><span v-else>{{ zoneName(locker.zone) }}</span></td>
          <td><button type="button" class="button secondary compact" :disabled="busy" @click="openHistory(locker)">查看记录</button></td>
          <td v-if="editing"><div class="locker-actions">
            <button v-if="locker.status==='IN_USE' && locker.ticket_no" class="button secondary compact" :disabled="busy" @click="finish(locker.id,locker.manual_use_id)">结束 / 取消使用</button>
            <button type="button" class="button secondary compact" :disabled="busy || !['FREE','DISABLED'].includes(locker.status)" :aria-label="(locker.status === 'DISABLED' ? '启用柜位 ' : '停用柜位 ') + locker.number" @click="setEnabled(locker.id,locker.status === 'DISABLED')">{{ locker.status === 'DISABLED' ? '启用' : '停用' }}</button>
            <button type="button" class="button secondary compact delete-locker" :disabled="busy || !['FREE','DISABLED'].includes(locker.status)" :aria-label="'删除柜位 ' + locker.number" :title="['FREE','DISABLED'].includes(locker.status) ? '删除柜位' : '请先结束柜位使用'" @click="removeLocker(locker.id,locker.number)">删除柜位</button>
          </div></td>
        </tr>
      </tbody></table></div><p v-if="!lockers.length" class="hint">{{ listState.query || listState.status !== 'ALL' ? '没有符合条件的柜位，请检查柜号、切换柜区或清除筛选。' : '该区域暂无柜号，可点击编辑设置柜号总数量或调整现有柜号区域。' }}</p>
      <h3>本区设备任务</h3><p class="hint">人工分柜不会生成设备任务；这里保留已有设备任务记录。</p><div v-for="task in tasks" :key="task.id" class="simple-row"><span>{{ task.task_type }}</span><span>{{ statusText(task.status) }}</span><small>{{ task.raw_error || task.task_no }}</small></div>
    </section>
  </DataState>
  <div v-if="historyOpen" class="modal-backdrop" @click.self="closeHistory">
    <div class="modal-card" role="dialog" aria-modal="true" :aria-label="`${historyLocker?.number ?? ''} 号柜使用记录`">
      <div class="modal-head">
        <div>
          <h2>{{ historyLocker?.number }} 号柜使用记录</h2>
          <p class="hint">{{ historyLocker ? zoneName(historyLocker.zone) : '' }} · 共 {{ historyUses.length }} 次</p>
        </div>
        <button type="button" class="button secondary compact" @click="closeHistory">关闭</button>
      </div>
      <p v-if="historyLoading" class="hint">正在读取使用记录…</p>
      <p v-else-if="historyError" class="form-error">{{ historyError }}</p>
      <p v-else-if="!historyUses.length" class="hint">该柜位暂无使用记录。</p>
      <div v-else class="table-wrap history-table">
        <table>
          <thead><tr><th>票券号</th><th>订单号</th><th>开始时间</th><th>结束时间</th><th>状态</th></tr></thead>
          <tbody>
            <tr v-for="use in historyUses" :key="use.id">
              <td class="mono">{{ use.ticket_no }}</td>
              <td class="mono">{{ use.order_no }}</td>
              <td>{{ formatDateTime(use.started_at) }}</td>
              <td>{{ use.ended_at ? formatDateTime(use.ended_at) : '—' }}</td>
              <td><span class="history-status" :data-status="use.status">{{ historyStatusLabel(use.status) }}</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
<style scoped>
.zone-tabs,.expand-row{display:flex;align-items:end;gap: var(--space-3);flex-wrap:wrap;margin-bottom: var(--space-6)}
.expand-row label,.locker-filters label{display:grid;gap: var(--space-2)}
.expand-row input{width:160px}
.total-settings{margin-bottom: var(--space-6)}.total-settings .expand-row{margin-bottom: var(--space-2)}
.locker-filters{display:flex;align-items:end;gap: var(--space-3);flex-wrap:wrap;padding-top: var(--space-4);border-top:1px solid var(--line);margin-bottom: var(--space-4)}
.locker-filters input{width:280px;max-width:100%}
.locker-filters select{min-width:140px}
.locker-pagination{display:flex;align-items:center;gap: var(--space-3);flex-wrap:wrap;margin-bottom: var(--space-4);font-size:13px;color:var(--muted)}
.locker-pagination label,.locker-jump{display:flex;align-items:center;gap: var(--space-2)}
.locker-pagination select{width:95px;padding: var(--space-2)}
.locker-jump input{width:70px;padding: var(--space-2)}
.locker-table{max-height:55vh;overflow:auto}
.locker-table thead th{position:sticky;top:0;background:var(--surface);z-index:1}
.locker-actions{display:flex;gap: var(--space-2);flex-wrap:wrap}
.delete-locker{color:var(--danger)}
.locker-status{min-width:64px;justify-content:center;padding: var(--space-1) var(--space-3);border-radius:6px;font-size:12px;font-weight:600;color:var(--neutral);background:var(--neutral-soft)}
.locker-status[data-status="FREE"]{color:var(--success);background:var(--success-soft)}
.locker-status[data-status="IN_USE"]{color:var(--info);background:var(--info-soft)}
.locker-status[data-status="RESERVED"]{color:var(--warn);background:var(--warn-soft)}
.locker-status[data-status="UNKNOWN"],.locker-status[data-status="CLEAR_FAILED"]{color:var(--danger);background:var(--danger-soft)}
h3{margin-top: var(--space-8)}
.modal-backdrop{position:fixed;inset:0;z-index:50;display:flex;align-items:center;justify-content:center;padding:24px;background:rgba(24,20,14,.45)}
.modal-card{width:min(880px,100%);max-height:86vh;overflow:auto;background:var(--surface);border-radius:14px;box-shadow:0 24px 60px rgba(0,0,0,.22);padding:24px}
.modal-head{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;margin-bottom:16px}
.modal-head h2{margin:0;font-size:18px}
.modal-head .hint{margin:6px 0 0}
.history-table{max-height:56vh;overflow:auto}
.history-table td{font-size:13px}
.history-status{display:inline-block;padding: var(--space-1) var(--space-3);border-radius:6px;font-size:12px;font-weight:600;color:var(--neutral);background:var(--neutral-soft)}
.history-status[data-status="ACTIVE"]{color:var(--info);background:var(--info-soft)}
@media(max-width:700px){.locker-filters input{width:100%}.locker-filters label:first-child{width:100%}}
</style>
