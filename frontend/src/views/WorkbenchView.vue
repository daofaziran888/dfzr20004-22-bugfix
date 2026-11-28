<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <!-- 航线模块：按指定过航时刻研判安全原因单 -->
    <section v-if="meta.key === 'route'" class="safety-panel" data-testid="safety-panel">
      <h3>航线安全原因单（按过航时刻研判）</h3>
      <form class="filter-bar" @submit.prevent="loadSafety">
        <label class="filter-item">
          <span>航线ID</span>
          <input v-model="safetyForm.routeId" data-testid="safety-route-id" placeholder="如 1" required />
        </label>
        <label class="filter-item">
          <span>过航时刻</span>
          <input v-model="safetyForm.moment" data-testid="safety-moment" placeholder="2026-03-03T08:00" required />
        </label>
        <button class="btn" data-testid="safety-query" type="submit">研判查询</button>
        <button class="btn ghost" type="button" @click="issueReceipt">出具原因单</button>
        <button class="btn ghost" type="button" @click="loadHistory">查到期历史</button>
      </form>
      <p v-if="safetyMessage" class="error-text" data-testid="safety-message">{{ safetyMessage }}</p>
      <article v-if="safetyResult" class="safety-result" data-testid="safety-result">
        <p>
          研判时刻：{{ safetyResult.moment }}｜
          <strong :class="safetyResult.decision === '可通行' ? 'pass' : 'block'">
            通行判断：{{ safetyResult.decision }}
          </strong>
          ｜风险标记：{{ safetyResult.risk_flag }}｜依据批次：{{ safetyResult.basis_batch }}
        </p>
        <ul class="reason-list">
          <li v-for="(reason, index) in safetyResult.warnings" :key="index">{{ reason }}</li>
          <li v-if="!safetyResult.warnings.length" class="pass">无禁限航及其他安全风险，可通行</li>
        </ul>
        <p class="ban-buckets">
          生效中 {{ safetyResult.active_bans.length }} 条 ｜
          已到期（仅历史）{{ safetyResult.expired_bans.length }} 条 ｜
          未生效 {{ safetyResult.upcoming_bans.length }} 条
        </p>
      </article>
    </section>

    <!-- 出发时段模块：查占用与候补能否办理 -->
    <section v-if="meta.key === 'departure_slot'" class="safety-panel" data-testid="slot-panel">
      <h3>出发时段占用与候补查询</h3>
      <form class="filter-bar" @submit.prevent="loadOccupancy">
        <label class="filter-item">
          <span>时段名称</span>
          <input v-model="slotQuery" data-testid="slot-query" placeholder="如 SLOT-X" required />
        </label>
        <button class="btn" type="submit">查询占用</button>
      </form>
      <article v-if="occupancyResult" class="safety-result" data-testid="slot-result">
        <p>{{ occupancyResult.message }}</p>
        <p>
          占用：{{ occupancyResult.occupied ? '是' : '否' }} ｜
          候补数量：{{ occupancyResult.waiting_count }} ｜
          候补船能否办理：{{ occupancyResult.standby_can_apply ? '可以' : '暂不可以' }}
        </p>
      </article>
    </section>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <!-- 跨模块引用字段输入 -->
        <label v-for="ref in refFields" :key="ref" class="create-field">
          <span>{{ ref }}</span>
          <input v-model="createValues[ref]" :data-testid="`create-${ref}`" :placeholder="`关联${ref}`" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import {
  fetchBanHistory,
  fetchRouteSafety,
  fetchSlotOccupancy,
  issueSafetyReceipt,
} from '@/api/safety-service'
import type { EntryRow } from '@/data/types'

type SafetyResult = {
  moment: string
  decision: string
  risk_flag: string
  basis_batch: string
  warnings: string[]
  active_bans: EntryRow[]
  expired_bans: EntryRow[]
  upcoming_bans: EntryRow[]
}

type OccupancyResult = {
  slot_name: string
  occupied: boolean
  waiting_count: number
  standby_can_apply: boolean
  message: string
}

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

// 跨模块引用字段（从模块配置读取）
const refFieldMap: Record<string, string[]> = {
  vessel: [],
  crew: ['vessel_id'],
  route: [],
  voyage: ['vessel_id', 'route_id'],
  lock_booking: ['voyage_id'],
  cargo_manifest: ['voyage_id'],
  load_plan: ['voyage_id', 'cargo_manifest_id'],
  fuel_supply: ['vessel_id', 'voyage_id'],
  port_berth: ['vessel_id', 'voyage_id'],
  water_gauge: ['route_id'],
  weather_alert: ['route_id'],
  cargo_damage: ['voyage_id', 'cargo_manifest_id'],
  maintenance: ['vessel_id'],
  toll_fee: ['voyage_id', 'vessel_id'],
  ais_track: ['voyage_id', 'vessel_id'],
  incident_log: ['voyage_id', 'route_id'],
  discharge: ['voyage_id', 'cargo_manifest_id'],
  season_ban: ['route_id'],
  ban_review: ['route_id', 'voyage_id'],
  departure_slot: ['voyage_id'],
}
const refFields = computed(() => refFieldMap[meta.key] ?? [])

// 航线安全原因单面板状态
const safetyForm = ref({ routeId: '', moment: '' })
const safetyResult = ref<SafetyResult | null>(null)
const safetyMessage = ref('')

// 出发时段占用查询状态
const slotQuery = ref('')
const occupancyResult = ref<OccupancyResult | null>(null)

async function loadSafety() {
  safetyMessage.value = ''
  try {
    safetyResult.value = await fetchRouteSafety(Number(safetyForm.value.routeId), safetyForm.value.moment)
  } catch (error) {
    safetyResult.value = null
    safetyMessage.value = error instanceof Error ? error.message : '研判失败'
  }
}

async function issueReceipt() {
  safetyMessage.value = ''
  try {
    const receipt = await issueSafetyReceipt(
      Number(safetyForm.value.routeId),
      safetyForm.value.moment,
    )
    safetyResult.value = receipt
    safetyMessage.value = `已出具安全原因单 ${receipt['研判编号']}，通行判断：${receipt.decision}`
    await reload()
  } catch (error) {
    safetyMessage.value = error instanceof Error ? error.message : '出具原因单失败'
  }
}

async function loadHistory() {
  safetyMessage.value = ''
  try {
    const history = await fetchBanHistory(
      Number(safetyForm.value.routeId),
      safetyForm.value.moment,
    )
    safetyMessage.value = `已到期禁令 ${history.expired_bans.length} 条（仅历史回查，不构成阻断）；生效中 ${history.active_bans.length} 条`
  } catch (error) {
    safetyMessage.value = error instanceof Error ? error.message : '历史查询失败'
  }
}

async function loadOccupancy() {
  try {
    occupancyResult.value = await fetchSlotOccupancy(slotQuery.value)
  } catch (error) {
    occupancyResult.value = null
    errorMessage.value = error instanceof Error ? error.message : '占用查询失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>

<style scoped>
.safety-panel {
  border: 1px solid var(--border-color, #d0d7de);
  border-radius: 8px;
  padding: 12px 16px;
  margin-bottom: 16px;
  background: #f8fafc;
}

.safety-result {
  margin-top: 8px;
  padding: 8px 12px;
  background: #fff;
  border-radius: 6px;
}

.reason-list {
  margin: 8px 0;
  padding-left: 18px;
}

.pass {
  color: #1a7f37;
}

.block {
  color: #cf222e;
}

.ban-buckets {
  color: #57606a;
  font-size: 13px;
}
</style>
