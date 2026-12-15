<script setup lang="ts">
import { computed } from "vue";
import type { WipValuationFlatRow } from "../../types";
import { sortItems, type SortDirection } from "../../reports/tableSort";
import {
  formatWipCurrency,
  formatWipQty,
  isFlatRowTerminalOpenWip,
} from "../../reports/wipValuationFormatters";
import SortableTh from "./SortableTh.vue";
import ReworkBadge from "../rework/ReworkBadge.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const FLAT_COLUMNS = [
  { key: "posting_date", label: "Posting Date", align: "left" as const },
  { key: "work_order", label: "Work Order", align: "left" as const },
  { key: "wo_status", label: "Work Order Status", align: "left" as const },
  { key: "is_rework", label: "Is Rework", align: "left" as const },
  { key: "rework_scope", label: "Rework Scope", align: "left" as const },
  { key: "rework_reason", label: "Rework Reason", align: "left" as const },
  { key: "parent_work_order", label: "Parent Work Order", align: "left" as const },
  { key: "non_conformance", label: "Non Conformance", align: "left" as const },
  { key: "item_code", label: "FG Item Code", align: "left" as const },
  { key: "item_name", label: "FG Item Name", align: "left" as const },
  { key: "planned_qty", label: "Planned Qty", align: "right" as const },
  { key: "wo_confirmed_qty", label: "FG Produced / Confirmed Qty", align: "right" as const },
  { key: "wo_consumed_value", label: "WO Consumed Value", align: "right" as const },
  { key: "wo_fg_output_value", label: "WO FG / Output Value", align: "right" as const },
  { key: "wo_classic_fg_value", label: "WO Classic FG / Output Value", align: "right" as const },
  { key: "wo_scrap_value", label: "WO Scrap Value", align: "right" as const },
  { key: "wo_wip_balance", label: "WO WIP Balance", align: "right" as const },
  { key: "rework_issue_cost", label: "Rework Issue Cost", align: "right" as const },
  { key: "operation", label: "Operation", align: "left" as const },
  { key: "op_sequence", label: "Op Sequence", align: "right" as const },
  { key: "op_confirmed_qty", label: "Op Confirmed Qty", align: "right" as const },
  { key: "op_wip_qty", label: "Op WIP Qty", align: "right" as const },
  { key: "raw_material_code", label: "Raw Material Code", align: "left" as const },
  { key: "raw_material_name", label: "Raw Material Name", align: "left" as const },
  { key: "required_qty", label: "Required Qty", align: "right" as const },
  { key: "consumed_qty", label: "Consumed Qty", align: "right" as const },
  { key: "remaining_qty", label: "Remaining Qty", align: "right" as const },
  { key: "wip_qty", label: "In-WIP Qty", align: "right" as const },
  { key: "stock_uom", label: "UOM", align: "left" as const },
  { key: "raw_material_value", label: "Raw Material Value", align: "right" as const },
  { key: "raw_material_wip_value", label: "Raw Material WIP Value", align: "right" as const },
  { key: "consumption_source", label: "Consumption Source", align: "left" as const },
] as const;

const props = defineProps<{
  rows: WipValuationFlatRow[];
  currency: string;
  sortKey: string;
  sortDir: SortDirection;
}>();

const emit = defineEmits<{
  (e: "sort", key: string): void;
}>();

const sortedRows = computed<WipValuationFlatRow[]>(() => {
  const key = props.sortKey || "work_order";
  return sortItems(
    props.rows,
    (r) => {
      const val = (r as any)[key];
      return val === null || val === undefined ? "" : val;
    },
    props.sortDir,
    (r) => `${r.work_order}::${r.operation || ""}::${r.raw_material_code || ""}`
  );
});

function rowCurrency(row: WipValuationFlatRow): string {
  return row.currency || props.currency || "TRY";
}
</script>

<template>
  <div class="table-card">
    <div class="table-scroll">
      <table class="wip-flat-table">
        <thead>
          <tr>
            <SortableTh
              v-for="col in FLAT_COLUMNS"
              :key="col.key"
              :label="__(col.label)"
              :sort-key="col.key"
              :active-key="sortKey"
              :sort-dir="sortDir"
              :align="col.align"
              @sort="emit('sort', $event)"
            />
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="(row, idx) in sortedRows"
            :key="`${row.work_order}-${row.operation || ''}-${row.raw_material_code || ''}-${idx}`"
            class="wip-row"
            :class="{ 'row-terminal-wip': isFlatRowTerminalOpenWip(row) }"
          >
            <td class="num-cell muted-cell">{{ row.posting_date || "" }}</td>
            <td>
              <div class="wo-link-cell">
                <a
                  :href="`/app/work-order/${encodeURIComponent(row.work_order)}`"
                  target="_blank"
                  class="cell-link fw-bold"
                >
                  {{ row.work_order }}
                </a>
                <ReworkBadge
                  v-if="Number(row.is_rework || 0) === 1"
                  :is-rework="row.is_rework"
                  :scope="row.rework_scope"
                  :reason="row.rework_reason"
                  :show-details="false"
                  compact
                  use-english-labels
                />
              </div>
            </td>
            <td>
              <span v-if="row.wo_status && isFlatRowTerminalOpenWip(row)" class="status-pill-danger">
                {{ __(row.wo_status) }}
              </span>
              <span v-else-if="row.wo_status" class="status-pill">
                {{ __(row.wo_status) }}
              </span>
            </td>
            <td>
              <ReworkBadge
                v-if="Number(row.is_rework || 0) === 1"
                :is-rework="1"
                :show-details="false"
                compact
                use-english-labels
              />
              <span v-else class="status-pill">{{ __("Standard") }}</span>
            </td>
            <td>{{ row.rework_scope ? __(row.rework_scope) : "" }}</td>
            <td>{{ row.rework_reason ? __(row.rework_reason) : "" }}</td>
            <td>
              <a
                v-if="row.parent_work_order"
                :href="`/app/work-order/${encodeURIComponent(row.parent_work_order)}`"
                target="_blank"
                class="cell-link"
              >
                {{ row.parent_work_order }}
              </a>
            </td>
            <td>
              <a
                v-if="row.non_conformance"
                :href="`/app/non-conformance/${encodeURIComponent(row.non_conformance)}`"
                target="_blank"
                class="cell-link"
              >
                {{ row.non_conformance }}
              </a>
            </td>
            <td>
              <a
                v-if="row.item_code"
                :href="`/app/item/${encodeURIComponent(row.item_code)}`"
                target="_blank"
                class="cell-link"
              >
                {{ row.item_code }}
              </a>
            </td>
            <td class="item-name-cell" :title="row.item_name || ''">{{ row.item_name || "" }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.planned_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.wo_confirmed_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wo_consumed_value, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wo_fg_output_value, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wo_classic_fg_value, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wo_scrap_value, rowCurrency(row)) }}</td>
            <td
              class="text-right num-cell fw-bold"
              :class="{ 'cell-danger-bold': isFlatRowTerminalOpenWip(row) }"
            >
              {{ formatWipCurrency(row.wo_wip_balance, rowCurrency(row)) }}
            </td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.rework_issue_cost, rowCurrency(row)) }}</td>
            <td>{{ row.operation ? __(row.operation) : "" }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.op_sequence) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.op_confirmed_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.op_wip_qty) }}</td>
            <td>
              <a
                v-if="row.raw_material_code"
                :href="`/app/item/${encodeURIComponent(row.raw_material_code)}`"
                target="_blank"
                class="cell-link"
              >
                {{ row.raw_material_code }}
              </a>
            </td>
            <td class="item-name-cell" :title="row.raw_material_name || ''">
              {{ row.raw_material_name || "" }}
            </td>
            <td class="text-right num-cell">{{ formatWipQty(row.required_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.consumed_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.remaining_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.wip_qty) }}</td>
            <td>{{ row.stock_uom || "" }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.raw_material_value, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.raw_material_wip_value, rowCurrency(row)) }}</td>
            <td>{{ row.consumption_source ? __(row.consumption_source) : "" }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<style scoped>
.table-card { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.75rem; overflow: hidden; }
[data-theme="dark"] .table-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.1)); }
.table-scroll { overflow-x: auto; max-height: 68vh; overflow-y: auto; }
.wip-flat-table { width: 100%; border-collapse: collapse; font-size: 0.78rem; }
.wip-flat-table :deep(.sortable-th) { position: sticky; top: 0; z-index: 3; padding: 0.62rem 0.65rem; }
[data-theme="dark"] .wip-flat-table :deep(.sortable-th) { background: #181d23; }
.wip-row:hover { background: rgba(37, 99, 235, 0.04); }
.wip-row td { padding: 0.52rem 0.65rem; border-bottom: 1px solid var(--border-color, #e2e8f0); vertical-align: middle; white-space: nowrap; }
[data-theme="dark"] .wip-row td { border-bottom-color: rgba(255, 255, 255, 0.08); }
.row-terminal-wip { background: rgba(239, 68, 68, 0.08) !important; }
[data-theme="dark"] .row-terminal-wip { background: rgba(239, 68, 68, 0.14) !important; }
.cell-link { color: #2563eb; text-decoration: none; }
.cell-link:hover { text-decoration: underline; }
[data-theme="dark"] .cell-link { color: #60a5fa; }
.fw-bold { font-weight: 700; }
.wo-link-cell { display: inline-flex; align-items: center; gap: 0.35rem; }
.item-name-cell { max-width: 210px; overflow: hidden; text-overflow: ellipsis; }
.status-pill { display: inline-block; padding: 0.1rem 0.45rem; border-radius: 9999px; font-size: 0.7rem; font-weight: 700; background: var(--bg-color, #f1f5f9); color: var(--text-muted, #475569); }
[data-theme="dark"] .status-pill { background: rgba(255, 255, 255, 0.08); color: #cbd5e1; }
.status-pill-danger { display: inline-block; padding: 0.12rem 0.5rem; border-radius: 9999px; font-size: 0.7rem; font-weight: 800; background: #fee2e2; color: #b91c1c; }
[data-theme="dark"] .status-pill-danger { background: rgba(239, 68, 68, 0.24); color: #fca5a5; }
.cell-danger-bold { color: #dc2626; font-weight: 800; }
[data-theme="dark"] .cell-danger-bold { color: #f87171; }
.num-cell { font-variant-numeric: tabular-nums; }
.muted-cell { color: var(--text-muted, #64748b); }
.text-right { text-align: right; }
</style>
