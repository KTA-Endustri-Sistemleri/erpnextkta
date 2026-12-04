<template>
  <div class="cap-table-scroll">
    <div v-if="loading && capacityGroups.length === 0" class="cap-empty">
      <i class="fa fa-spinner fa-spin fa-2x mb-2"></i>
      <div>{{ __("Kapasite Özeti Yükleniyor...") }}</div>
    </div>

    <div v-else-if="capacityGroups.length === 0" class="cap-empty">
      <i class="fa fa-industry fa-2x mb-2"></i>
      <div>{{ __("Gösterilecek Kapasite Planı Verisi Bulunamadı.") }}</div>
    </div>

    <table v-else class="cap-table">
      <thead>
        <tr>
          <th class="cap-th cap-th-name">{{ __("Ürün Grubu / Mamul") }}</th>
          <th class="cap-th cap-th-cap">{{ __("Kapasite / ATP") }}</th>
          <th
            v-for="wk in weeks"
            :key="wk.key"
            :class="['cap-th cap-th-week', { 'is-current': wk.is_current }]"
          >
            {{ wk.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <template v-for="grp in capacityGroups" :key="grp.item_group">
          <tr
            :class="['cap-group-row', { 'is-bottleneck': grp.is_bottleneck }]"
            @click="toggleGroup(grp.item_group)"
          >
            <td class="cap-td cap-td-name">
              <div class="cap-grp-title">
                <i
                  :class="[
                    'fa mr-1',
                    expandedGroups.has(grp.item_group) ? 'fa-chevron-down' : 'fa-chevron-right',
                  ]"
                ></i>
                <strong>{{ __(grp.item_group) }}</strong>
                <span class="cap-count-pill">{{ (grp.items ?? []).length }}</span>
                <span
                  v-if="capacityViewMode === 'leveled' && groupBacklog(grp) > 0"
                  class="cap-carry-chip"
                >
                  {{ __("Devir") }}: {{ formatQty(groupBacklog(grp)) }}
                </span>
              </div>
            </td>
            <td class="cap-td cap-td-cap">
              <div class="cap-limit-text">
                {{ formatQty(grp.group_capacity ?? grp.weekly_capacity ?? 0) }} / {{ __("Hafta") }}
              </div>
            </td>
            <td v-for="wk in weeks" :key="wk.key" class="cap-td cap-td-week">
              <div class="cap-wk-cell">
                <div class="cap-wk-top">
                  <span>{{ formatQty(getGroupWeekQty(grp, wk.key)) }}</span>
                  <span
                    v-if="getGroupUtil(grp, wk.key) > 0"
                    :class="['cap-util-pct', utilClass(getGroupUtil(grp, wk.key))]"
                  >
                    %{{ Math.round(getGroupUtil(grp, wk.key)) }}
                  </span>
                </div>
                <div class="cap-bar-track">
                  <div
                    :class="['cap-bar-fill', utilClass(getGroupUtil(grp, wk.key))]"
                    :style="{ width: `${Math.min(100, getGroupUtil(grp, wk.key))}%` }"
                  ></div>
                </div>
                <span
                  v-if="capacityViewMode === 'leveled' && getGroupCarryOver(grp, wk.key) > 0"
                  class="cap-wk-carry"
                >
                  +{{ formatQty(getGroupCarryOver(grp, wk.key)) }} {{ __("Devir") }}
                </span>
              </div>
            </td>
          </tr>

          <template v-if="expandedGroups.has(grp.item_group)">
            <tr
              v-for="item in grp.items ?? []"
              :key="item.item_code"
              :class="[
                'cap-item-row',
                { 'is-selected': selectedCapacityItemCode === item.item_code },
              ]"
              @click="selectCapacityItem(grp.item_group, item.item_code)"
            >
              <td class="cap-td cap-td-item-name">
                <div class="cap-item-code">{{ item.item_code }}</div>
                <div v-if="item.item_name" class="cap-item-sub">{{ item.item_name }}</div>
              </td>
              <td class="cap-td cap-td-cap">
                <span :class="['cap-atp-pill', atpClass(item.atp_status)]">
                  {{ atpLabel(item.atp_status) }}
                </span>
              </td>
              <td
                v-for="wk in weeks"
                :key="wk.key"
                :class="[
                  'cap-td cap-td-item-week',
                  {
                    'is-active-cell':
                      selectedCapacityItemCode === item.item_code &&
                      selectedCapacityWeekKey === wk.key,
                  },
                ]"
                @click.stop="selectCapacityItem(grp.item_group, item.item_code, wk.key)"
              >
                {{ getItemWeekVal(item, wk.key) > 0 ? formatQty(getItemWeekVal(item, wk.key)) : "-" }}
              </td>
            </tr>
          </template>
        </template>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import { reactive, watch } from "vue";
import { useCockpitState, formatQty, atpLabel, atpClass } from "../../composables/useCockpitState";
import type { CapacityGroupRow, CapacityFinishedItem } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  loading,
  weeks,
  capacityGroups,
  capacityViewMode,
  selectedCapacityGroupName,
  selectedCapacityItemCode,
  selectedCapacityWeekKey,
} = useCockpitState();

const expandedGroups = reactive(new Set<string>());

watch(
  capacityGroups,
  (grps) => {
    if (grps && grps.length > 0 && expandedGroups.size === 0) {
      expandedGroups.add(grps[0].item_group);
    }
  },
  { immediate: true }
);

function toggleGroup(groupName: string) {
  if (expandedGroups.has(groupName)) expandedGroups.delete(groupName);
  else expandedGroups.add(groupName);
}

function selectCapacityItem(groupName: string, itemCode: string, weekKey?: string) {
  selectedCapacityGroupName.value = groupName;
  selectedCapacityItemCode.value = itemCode;
  if (weekKey) selectedCapacityWeekKey.value = weekKey;
}

function groupBacklog(grp: CapacityGroupRow): number {
  if (grp.backlog_qty !== undefined) return grp.backlog_qty;
  const firstWk = weeks.value[0]?.key;
  return firstWk ? (grp.weeks?.[firstWk]?.carry_over ?? 0) : 0;
}

function getGroupCarryOver(grp: CapacityGroupRow, wkKey: string): number {
  const w = grp.weeks?.[wkKey];
  return w?.carry_over ?? w?.carryover_qty ?? 0;
}

function getGroupWeekQty(grp: CapacityGroupRow, wkKey: string): number {
  const w = grp.weeks?.[wkKey];
  if (capacityViewMode.value === "psw") {
    if (w?.psw_qty !== undefined && w?.psw_qty !== null) return w.psw_qty;
    return (grp.items ?? []).reduce((sum, it) => {
      const cell = it.weeks?.[wkKey];
      const raw =
        typeof cell === "object" && cell
          ? (cell.raw_demand ?? 0)
          : (it.psw_weeks?.[wkKey] ?? 0);
      return sum + raw;
    }, 0);
  }
  if (capacityViewMode.value === "ship") return w?.ship_qty ?? 0;
  return w?.planned ?? 0;
}

function getGroupUtil(grp: CapacityGroupRow, wkKey: string): number {
  const w = grp.weeks?.[wkKey];
  if (!w) return 0;
  if (capacityViewMode.value === "leveled") return w.utilization_pct ?? 0;
  const qty = getGroupWeekQty(grp, wkKey);
  const cap = w.capacity || grp.group_capacity || grp.weekly_capacity || 0;
  return cap > 0 ? (qty / cap) * 100 : 0;
}

function getItemWeekVal(item: CapacityFinishedItem, wkKey: string): number {
  const cell = item.weeks?.[wkKey];
  if (capacityViewMode.value === "psw") {
    if (cell && typeof cell === "object") {
      return cell.raw_demand ?? 0;
    }
    return item.psw_weeks?.[wkKey] ?? 0;
  }
  if (capacityViewMode.value === "ship") {
    if (cell && typeof cell === "object") {
      return cell.ship_qty ?? item.ship_weeks?.[wkKey] ?? 0;
    }
    return item.ship_weeks?.[wkKey] ?? 0;
  }
  if (typeof cell === "number") return cell;
  if (cell && typeof cell === "object") return cell.planned ?? 0;
  return 0;
}

function utilClass(pct: number): string {
  if (pct > 100) return "util-over";
  if (pct >= 80) return "util-high";
  return "util-ok";
}
</script>

<style scoped>
.cap-table-scroll { flex: 1 1 0%; overflow: auto; min-height: 0; }
.cap-empty { padding: 36px 16px; text-align: center; color: var(--cockpit-text-muted); font-size: 13px; }
.cap-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 12px; }

.cap-th {
  position: sticky; top: 0; z-index: 4;
  background: var(--cockpit-header-bg); color: var(--cockpit-text-muted);
  font-size: 11px; font-weight: 700; padding: 8px;
  border-bottom: 1px solid var(--cockpit-border); border-right: 1px solid var(--cockpit-border-subtle);
  text-align: left; white-space: nowrap;
}
.cap-th-name { min-width: 210px; }
.cap-th-cap { min-width: 110px; }
.cap-th-week { min-width: 92px; text-align: right; }
.cap-th-week.is-current { background: var(--cockpit-current-week-bg); color: var(--cockpit-accent); }

.cap-group-row { background: var(--cockpit-subtle); cursor: pointer; }
.cap-td {
  padding: 7px 8px; border-bottom: 1px solid var(--cockpit-border-subtle);
  border-right: 1px solid var(--cockpit-border-subtle); color: var(--cockpit-text); vertical-align: middle;
}
.cap-grp-title { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.cap-count-pill {
  font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 999px;
  background: var(--cockpit-card-bg); border: 1px solid var(--cockpit-border); color: var(--cockpit-text-muted);
}
.cap-carry-chip {
  font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 4px;
  background: rgba(217, 119, 6, 0.16); color: #b45309;
}
:global([data-theme="dark"]) .cap-carry-chip,
:global(body.dark) .cap-carry-chip { color: #fcd34d; }

.cap-limit-text { font-size: 11px; color: var(--cockpit-text-muted); white-space: nowrap; }
.cap-wk-cell { display: flex; flex-direction: column; gap: 3px; }
.cap-wk-top { display: flex; justify-content: space-between; align-items: center; gap: 4px; font-size: 11px; font-weight: 600; }
.cap-util-pct { font-size: 10px; font-weight: 700; }
.cap-util-pct.util-over { color: #dc2626; }
.cap-util-pct.util-high { color: #d97706; }
.cap-util-pct.util-ok { color: #15803d; }

:global([data-theme="dark"]) .cap-util-pct.util-over,
:global(body.dark) .cap-util-pct.util-over { color: #fca5a5; }
:global([data-theme="dark"]) .cap-util-pct.util-high,
:global(body.dark) .cap-util-pct.util-high { color: #fcd34d; }
:global([data-theme="dark"]) .cap-util-pct.util-ok,
:global(body.dark) .cap-util-pct.util-ok { color: #86efac; }

.cap-bar-track { height: 5px; border-radius: 999px; background: var(--cockpit-card-bg); overflow: hidden; }
.cap-bar-fill { height: 100%; border-radius: 999px; }
.cap-bar-fill.util-over { background: #dc2626; }
.cap-bar-fill.util-high { background: #d97706; }
.cap-bar-fill.util-ok { background: #16a34a; }
.cap-wk-carry { font-size: 9px; color: #d97706; }

.cap-item-row { cursor: pointer; }
.cap-item-row:hover td { background: var(--cockpit-row-hover); }
.cap-item-row.is-selected td { background: var(--cockpit-row-selected); }
.cap-td-item-name { padding-left: 22px; }
.cap-item-code { font-weight: 700; color: var(--cockpit-accent); }
.cap-item-sub { font-size: 10px; color: var(--cockpit-text-muted); max-width: 220px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.cap-atp-pill { font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 999px; white-space: nowrap; }
.atp-ready { background: rgba(22, 163, 74, 0.14); color: #15803d; }
.atp-transit { background: rgba(2, 132, 199, 0.15); color: #0284c7; }
.atp-shortage { background: rgba(220, 38, 38, 0.14); color: #dc2626; }

:global([data-theme="dark"]) .atp-ready,
:global(body.dark) .atp-ready { color: #86efac; }
:global([data-theme="dark"]) .atp-transit,
:global(body.dark) .atp-transit { color: #7dd3fc; }
:global([data-theme="dark"]) .atp-shortage,
:global(body.dark) .atp-shortage { color: #fca5a5; }

.cap-td-item-week { text-align: right; font-variant-numeric: tabular-nums; }
.cap-td-item-week.is-active-cell { outline: 2px solid var(--cockpit-accent); outline-offset: -2px; font-weight: 700; }

@media (max-width: 992px) {
  .cap-table-scroll { max-height: 420px; }
}
</style>
