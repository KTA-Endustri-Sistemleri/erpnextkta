<script setup lang="ts">
import { computed } from "vue";
import type { WipValuationTreeRow } from "../../types";
import { sortItems, type SortDirection } from "../../reports/tableSort";
import {
  formatWipCurrency,
  formatWipQty,
  formatWipUnitRate,
  getTreeParentNodes,
  getVisibleTreeRows,
  isTreeRowTerminalOpenWip,
} from "../../reports/wipValuationFormatters";
import SortableTh from "./SortableTh.vue";
import ReworkBadge from "../rework/ReworkBadge.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const TREE_COLUMNS = [
  { key: "work_order", label: "Work Order / Operation / Material", align: "left" as const },
  { key: "production_item", label: "Item / Material", align: "left" as const },
  { key: "item_name", label: "Item Name", align: "left" as const },
  { key: "wo_status", label: "Work Order Status", align: "left" as const },
  { key: "is_rework", label: "Is Rework", align: "left" as const },
  { key: "rework_scope", label: "Rework Scope", align: "left" as const },
  { key: "rework_reason", label: "Rework Reason", align: "left" as const },
  { key: "parent_work_order", label: "Parent Work Order", align: "left" as const },
  { key: "non_conformance", label: "Non Conformance", align: "left" as const },
  { key: "qty", label: "Qty To Manufacture", align: "right" as const },
  { key: "produced_qty", label: "Produced / Confirmed Qty", align: "right" as const },
  { key: "required_qty", label: "Required Qty", align: "right" as const },
  { key: "consumed_qty", label: "Consumed Qty", align: "right" as const },
  { key: "remaining_qty", label: "Remaining Qty", align: "right" as const },
  { key: "wip_qty", label: "In-WIP Qty", align: "right" as const },
  { key: "uom", label: "UOM", align: "left" as const },
  { key: "unit_rate", label: "Unit Rate", align: "right" as const },
  { key: "consumed_value", label: "Consumed Value", align: "right" as const },
  { key: "fg_transferred_value", label: "FG Transferred Value", align: "right" as const },
  { key: "wip_adjustment_value", label: "WIP Return / Adjustment", align: "right" as const },
  { key: "wip_balance", label: "WIP Balance", align: "right" as const },
  { key: "wip_in_wip_account", label: "WIP Account (151)", align: "right" as const },
  { key: "wip_in_adjustment_account", label: "Adjustment Account (710.20)", align: "right" as const },
  { key: "rework_issue_cost", label: "Rework Issue Cost", align: "right" as const },
  { key: "last_posting_date", label: "Last Posting Date", align: "left" as const },
] as const;

const props = defineProps<{
  rows: WipValuationTreeRow[];
  totalRow?: WipValuationTreeRow | null;
  currency: string;
  showConsumptionDetails: boolean;
  expandedNodes: Record<string, boolean>;
  canNavigateWorkOrder: boolean;
  sortKey: string;
  sortDir: SortDirection;
}>();

const emit = defineEmits<{
  (e: "toggle-node", treeNode: string): void;
  (e: "toggle-expand-all"): void;
  (e: "sort", key: string): void;
  (e: "select-work-order", workOrder: string): void;
}>();

const parentNodes = computed(() => getTreeParentNodes(props.rows));

const allExpanded = computed<boolean>(() => {
  const parents = Array.from(parentNodes.value);
  return parents.length > 0 && parents.every((node) => Boolean(props.expandedNodes[node]));
});

const displayedRows = computed<WipValuationTreeRow[]>(() => {
  if (props.showConsumptionDetails) {
    return getVisibleTreeRows(props.rows, props.expandedNodes, true);
  }
  const l0Rows = props.rows.filter((r) => (r.indent ?? 0) === 0);
  const key = props.sortKey || "work_order";
  return sortItems(
    l0Rows,
    (r) => {
      const val = (r as any)[key];
      return val === null || val === undefined ? "" : val;
    },
    props.sortDir,
    (r) => r.work_order
  );
});

function rowCurrency(row: WipValuationTreeRow): string {
  return row.currency || props.currency || "TRY";
}

function workOrderHref(row: WipValuationTreeRow): string {
  const wo = row.work_order_ref || row.work_order;
  return `/app/work-order/${encodeURIComponent(wo)}`;
}

function itemHref(itemCode: string): string {
  return `/app/item/${encodeURIComponent(itemCode)}`;
}

function ncHref(ncName: string): string {
  return `/app/non-conformance/${encodeURIComponent(ncName)}`;
}
</script>

<template>
  <div class="table-card">
    <div class="table-scroll">
      <table class="wip-table">
        <thead>
          <tr>
            <template v-if="!showConsumptionDetails">
              <SortableTh
                v-for="col in TREE_COLUMNS"
                :key="col.key"
                :label="__(col.label)"
                :sort-key="col.key"
                :active-key="sortKey"
                :sort-dir="sortDir"
                :align="col.align"
                @sort="emit('sort', $event)"
              />
            </template>
            <template v-else>
              <th
                v-for="(col, idx) in TREE_COLUMNS"
                :key="col.key"
                :class="{ 'text-right': col.align === 'right' }"
              >
                <div v-if="idx === 0" class="th-tree-ctrl">
                  <button
                    type="button"
                    class="btn-expand"
                    :title="allExpanded ? __('Collapse All') : __('Expand All')"
                    @click="emit('toggle-expand-all')"
                  >
                    {{ allExpanded ? "▼" : "▶" }}
                  </button>
                  <span>{{ __(col.label) }}</span>
                </div>
                <span v-else>{{ __(col.label) }}</span>
              </th>
            </template>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in displayedRows"
            :key="row.tree_node || `${row.indent}-${row.work_order}`"
            class="wip-row"
            :class="{
              'row-l0': (row.indent ?? 0) === 0,
              'row-l1': row.indent === 1,
              'row-l2': row.indent === 2,
              'row-terminal-wip': isTreeRowTerminalOpenWip(row),
            }"
          >
            <td>
              <div
                class="tree-label-cell"
                :style="{
                  paddingLeft: row.indent === 1 ? '1.5rem' : row.indent === 2 ? '2.75rem' : '0',
                }"
              >
                <button
                  v-if="showConsumptionDetails && row.indent !== 2 && parentNodes.has(row.tree_node)"
                  type="button"
                  class="btn-expand"
                  :aria-expanded="Boolean(expandedNodes[row.tree_node])"
                  @click.stop="emit('toggle-node', row.tree_node)"
                >
                  {{ expandedNodes[row.tree_node] ? "▼" : "▶" }}
                </button>
                <span v-else-if="showConsumptionDetails" class="tree-leaf-spacer" />

                <template v-if="(row.indent ?? 0) === 0">
                  <a :href="workOrderHref(row)" target="_blank" class="cell-link fw-bold" @click.stop>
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
                  <button
                    v-if="canNavigateWorkOrder"
                    type="button"
                    class="btn-jump-wo"
                    :title="__('Open Work Order')"
                    @click.stop="emit('select-work-order', row.work_order_ref || row.work_order)"
                  >
                    →
                  </button>
                </template>
                <span v-else-if="row.indent === 1" class="fw-bold">
                  {{ __(row.operation || row.work_order) }}
                </span>
                <a
                  v-else
                  :href="itemHref(row.material_item || row.production_item || row.work_order)"
                  target="_blank"
                  class="cell-link"
                  @click.stop
                >
                  {{ row.work_order }}
                </a>
              </div>
            </td>
            <td>
              <a
                v-if="row.production_item"
                :href="itemHref(row.production_item)"
                target="_blank"
                class="cell-link"
                @click.stop
              >
                {{ row.production_item }}
              </a>
            </td>
            <td class="item-name-cell" :title="row.item_name || ''">{{ row.item_name || "" }}</td>
            <td>
              <span v-if="row.wo_status && isTreeRowTerminalOpenWip(row)" class="status-pill-danger">
                {{ __(row.wo_status) }}
              </span>
              <span v-else-if="row.wo_status" class="status-pill">
                {{ __(row.wo_status) }}
              </span>
            </td>
            <td>
              <template v-if="(row.indent ?? 0) === 0">
                <ReworkBadge
                  v-if="Number(row.is_rework || 0) === 1"
                  :is-rework="1"
                  :show-details="false"
                  compact
                  use-english-labels
                />
                <span v-else class="status-pill">{{ __("Standard") }}</span>
              </template>
            </td>
            <td>{{ row.rework_scope ? __(row.rework_scope) : "" }}</td>
            <td>{{ row.rework_reason ? __(row.rework_reason) : "" }}</td>
            <td>
              <a
                v-if="row.parent_work_order"
                :href="`/app/work-order/${encodeURIComponent(row.parent_work_order)}`"
                target="_blank"
                class="cell-link"
                @click.stop
              >
                {{ row.parent_work_order }}
              </a>
            </td>
            <td>
              <a
                v-if="row.non_conformance"
                :href="ncHref(row.non_conformance)"
                target="_blank"
                class="cell-link"
                @click.stop
              >
                {{ row.non_conformance }}
              </a>
            </td>
            <td class="text-right num-cell">{{ formatWipQty(row.qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.produced_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.required_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.consumed_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.remaining_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(row.wip_qty) }}</td>
            <td>{{ row.uom || "" }}</td>
            <td class="text-right num-cell">{{ formatWipUnitRate(row.unit_rate, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.consumed_value, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.fg_transferred_value, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wip_adjustment_value, rowCurrency(row)) }}</td>
            <td
              class="text-right num-cell"
              :class="{ 'cell-danger-bold': isTreeRowTerminalOpenWip(row), 'fw-bold': (row.indent ?? 0) === 0 }"
            >
              {{ formatWipCurrency(row.wip_balance, rowCurrency(row)) }}
            </td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wip_in_wip_account, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.wip_in_adjustment_account, rowCurrency(row)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(row.rework_issue_cost, rowCurrency(row)) }}</td>
            <td class="num-cell muted-cell">{{ row.last_posting_date || "" }}</td>
          </tr>
        </tbody>
        <tfoot v-if="totalRow">
          <tr class="total-row">
            <td colspan="9">{{ __(totalRow.work_order || "Total") }}</td>
            <td class="text-right num-cell">{{ formatWipQty(totalRow.qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(totalRow.produced_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(totalRow.required_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(totalRow.consumed_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(totalRow.remaining_qty) }}</td>
            <td class="text-right num-cell">{{ formatWipQty(totalRow.wip_qty) }}</td>
            <td>{{ totalRow.uom || "" }}</td>
            <td class="text-right num-cell">{{ formatWipUnitRate(totalRow.unit_rate, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.consumed_value, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.fg_transferred_value, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.wip_adjustment_value, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.wip_balance, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.wip_in_wip_account, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.wip_in_adjustment_account, rowCurrency(totalRow)) }}</td>
            <td class="text-right num-cell">{{ formatWipCurrency(totalRow.rework_issue_cost, rowCurrency(totalRow)) }}</td>
            <td class="num-cell">{{ totalRow.last_posting_date || "" }}</td>
          </tr>
        </tfoot>
      </table>
    </div>
  </div>
</template>

<style scoped>
.table-card { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.75rem; overflow: hidden; }
[data-theme="dark"] .table-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.1)); }
.table-scroll { overflow-x: auto; max-height: 68vh; overflow-y: auto; }
.wip-table { width: 100%; border-collapse: collapse; font-size: 0.78rem; }
.wip-table th { position: sticky; top: 0; z-index: 3; text-align: left; padding: 0.62rem 0.65rem; background: var(--bg-color, #f8fafc); color: var(--text-muted, #64748b); font-weight: 700; border-bottom: 1px solid var(--border-color, #e2e8f0); white-space: nowrap; }
[data-theme="dark"] .wip-table th { background: #181d23; }
.wip-table :deep(.sortable-th) { position: sticky; top: 0; z-index: 3; padding: 0.62rem 0.65rem; }
[data-theme="dark"] .wip-table :deep(.sortable-th) { background: #181d23; }
.th-tree-ctrl { display: inline-flex; align-items: center; gap: 0.35rem; }
.wip-row td { padding: 0.52rem 0.65rem; border-bottom: 1px solid var(--border-color, #e2e8f0); vertical-align: middle; white-space: nowrap; }
[data-theme="dark"] .wip-row td { border-bottom-color: rgba(255, 255, 255, 0.08); }
.row-l0:hover { background: rgba(37, 99, 235, 0.04); }
.row-l1 { background: rgba(148, 163, 184, 0.06); }
.row-l2 { background: rgba(148, 163, 184, 0.02); font-size: 0.75rem; }
[data-theme="dark"] .row-l1 { background: rgba(255, 255, 255, 0.025); }
.row-terminal-wip { background: rgba(239, 68, 68, 0.08) !important; }
[data-theme="dark"] .row-terminal-wip { background: rgba(239, 68, 68, 0.14) !important; }
.tree-label-cell { display: inline-flex; align-items: center; gap: 0.35rem; }
.btn-expand { background: transparent; border: none; color: var(--text-muted, #64748b); cursor: pointer; font-size: 0.72rem; padding: 0.1rem 0.2rem; line-height: 1; }
.tree-leaf-spacer { display: inline-block; width: 1rem; }
.cell-link { color: #2563eb; text-decoration: none; }
.cell-link:hover { text-decoration: underline; }
[data-theme="dark"] .cell-link { color: #60a5fa; }
.fw-bold { font-weight: 700; }
.btn-jump-wo { margin-left: 0.15rem; padding: 0.1rem 0.36rem; border-radius: 0.3rem; border: 1px solid rgba(37, 99, 235, 0.3); background: rgba(37, 99, 235, 0.08); color: #2563eb; font-size: 0.72rem; font-weight: 800; cursor: pointer; line-height: 1.2; }
.btn-jump-wo:hover { background: #2563eb; color: #ffffff; }
[data-theme="dark"] .btn-jump-wo { color: #93c5fd; border-color: rgba(96, 165, 250, 0.35); }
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
.total-row td { position: sticky; bottom: 0; z-index: 2; padding: 0.62rem 0.65rem; font-weight: 800; background: var(--bg-color, #f8fafc); border-top: 2px solid var(--border-color, #cbd5e1); white-space: nowrap; }
[data-theme="dark"] .total-row td { background: #181d23; border-top-color: rgba(255, 255, 255, 0.2); }
</style>
