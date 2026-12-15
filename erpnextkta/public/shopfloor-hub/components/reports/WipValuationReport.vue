<script setup lang="ts">
import { ref, reactive, computed, watch, onMounted, onUnmounted } from "vue";
import type {
  WipValuationFiltersState,
  WipValuationFlatRow,
  WipValuationReportResponse,
  WipValuationSummaryItem,
  WipValuationTreeRow,
  WipValuationViewMode,
} from "../../types";
import { formatCsvToday } from "../../reports/csvExport";
import { toggleSortState, type SortDirection } from "../../reports/tableSort";
import {
  canAccessManufacturingHub,
  exportWip2dExcel,
  exportWipFlatToCsv,
  exportWipTreeToCsv,
  formatWipCurrency,
  getTreeParentNodes,
} from "../../reports/wipValuationFormatters";
import WipValuationFilters from "./WipValuationFilters.vue";
import WipValuationFlatTable from "./WipValuationFlatTable.vue";
import WipValuationTreeTable from "./WipValuationTreeTable.vue";

const __ = (...args: any[]) => (window as any).__(...args);
const emit = defineEmits<{ (e: "select-work-order", workOrder: string): void }>();

const todayStr = formatCsvToday();
const canNavigateWorkOrder = canAccessManufacturingHub();

const filters = reactive<WipValuationFiltersState>({
  company: "",
  as_of_date: todayStr,
  work_order: "",
  wo_status: "",
  rework_filter: "All",
  only_open_wip: true,
  show_consumption_details: true,
  include_classic_manufacture: true,
  view_mode: "Tree View",
  search: "",
});

const defaultCompany = ref<string>("");
const loading = ref<boolean>(false);
const errorMessage = ref<string | null>(null);
const reportData = ref<WipValuationReportResponse | null>(null);
const expandedNodes = ref<Record<string, boolean>>({});
const treeSortKey = ref<string>("work_order");
const treeSortDir = ref<SortDirection>("asc");
const flatSortKey = ref<string>("work_order");
const flatSortDir = ref<SortDirection>("asc");

let latestRequestId = 0;
let debounceTimer: ReturnType<typeof setTimeout> | null = null;
let lastFetchedTextKey = "|";

const isFlat2d = computed(() => filters.view_mode === "Flat 2D (Pivot)");
const currency = computed(() => reportData.value?.currency || "TRY");
const summaryItems = computed<WipValuationSummaryItem[]>(() => reportData.value?.summary || []);
const filterOptions = computed(
  () => reportData.value?.filter_options || { companies: [], work_orders: [] }
);
const treeRows = computed<WipValuationTreeRow[]>(() =>
  isFlat2d.value
    ? []
    : ((reportData.value?.rows || []) as WipValuationTreeRow[]).filter((r) => r.row_type !== "total")
);
const treeTotalRow = computed<WipValuationTreeRow | null>(() => {
  if (isFlat2d.value) return null;
  if (reportData.value?.total_row) return reportData.value.total_row;
  const raw = (reportData.value?.rows || []) as WipValuationTreeRow[];
  return raw.find((r) => r.row_type === "total") || null;
});
const flatRows = computed<WipValuationFlatRow[]>(() =>
  isFlat2d.value ? ((reportData.value?.rows || []) as WipValuationFlatRow[]) : []
);
const hasData = computed(() => (isFlat2d.value ? flatRows.value.length > 0 : treeRows.value.length > 0));
const hasActiveFilters = computed(() =>
  Boolean(
    filters.work_order.trim() ||
      filters.wo_status ||
      filters.rework_filter !== "All" ||
      filters.search.trim() ||
      !filters.only_open_wip ||
      !filters.show_consumption_details ||
      !filters.include_classic_manufacture ||
      (defaultCompany.value && filters.company !== defaultCompany.value) ||
      (filters.as_of_date && filters.as_of_date !== todayStr)
  )
);

function buildApiFilters() {
  return {
    company: filters.company || undefined,
    as_of_date: filters.as_of_date || todayStr,
    work_order: filters.work_order.trim() || undefined,
    wo_status: filters.wo_status || undefined,
    rework_filter: filters.rework_filter,
    only_open_wip: filters.only_open_wip ? 1 : 0,
    show_consumption_details: isFlat2d.value || filters.show_consumption_details ? 1 : 0,
    include_classic_manufacture: filters.include_classic_manufacture ? 1 : 0,
    view_mode: filters.view_mode,
    search: filters.search.trim() || undefined,
  };
}

async function fetchReport() {
  if (debounceTimer) { clearTimeout(debounceTimer); debounceTimer = null; }
  lastFetchedTextKey = `${filters.search}|${filters.work_order}`;
  const reqId = ++latestRequestId;
  loading.value = true;
  errorMessage.value = null;

  try {
    const res = await new Promise<WipValuationReportResponse>((resolve, reject) => {
      frappe.call({
        method: "erpnextkta.kta_shopfloor.api.get_wip_valuation_report",
        args: { filters: JSON.stringify(buildApiFilters()) },
        quiet: true,
        callback: (r: { message?: WipValuationReportResponse }) => {
          if ((window as any).frappe) (window as any).frappe.messages = [];
          resolve(r.message as WipValuationReportResponse);
        },
        error: (err: any) => {
          if ((window as any).frappe) (window as any).frappe.messages = [];
          reject(err);
        },
      });
    });
    if (reqId !== latestRequestId) return;
    reportData.value = res || {
      company: filters.company, as_of_date: filters.as_of_date, currency: "TRY",
      view_mode: filters.view_mode, columns: [], rows: [], total_row: null,
      summary: [], filter_options: { companies: [], work_orders: [] },
    };
    if (!defaultCompany.value && res?.company) defaultCompany.value = res.company;
    if (!filters.company && res?.company) filters.company = res.company;
    if (!filters.as_of_date && res?.as_of_date) filters.as_of_date = res.as_of_date;
    expandedNodes.value = {};
  } catch (err: any) {
    if (reqId !== latestRequestId) return;
    errorMessage.value = err?.message || err?._server_messages || __("Failed To Load WIP Valuation Report.");
  } finally {
    if (reqId === latestRequestId) loading.value = false;
  }
}

function setViewMode(mode: WipValuationViewMode) {
  if (filters.view_mode === mode) return;
  filters.view_mode = mode;
  fetchReport();
}

function clearFilters() {
  filters.company = defaultCompany.value || "";
  filters.as_of_date = todayStr;
  filters.work_order = "";
  filters.wo_status = "";
  filters.rework_filter = "All";
  filters.only_open_wip = true;
  filters.show_consumption_details = true;
  filters.include_classic_manufacture = true;
  filters.search = "";
  fetchReport();
}

function toggleNode(treeNode: string) {
  expandedNodes.value[treeNode] = !expandedNodes.value[treeNode];
}

function toggleExpandAll() {
  const parents = Array.from(getTreeParentNodes(treeRows.value));
  const shouldExpand = parents.some((node) => !expandedNodes.value[node]);
  const next: Record<string, boolean> = {};
  if (shouldExpand) {
    for (const node of parents) next[node] = true;
  }
  expandedNodes.value = next;
}

function handleTreeSort(key: string) {
  const next = toggleSortState(treeSortKey.value, treeSortDir.value, key);
  treeSortKey.value = next.key;
  treeSortDir.value = next.dir;
}

function handleFlatSort(key: string) {
  const next = toggleSortState(flatSortKey.value, flatSortDir.value, key);
  flatSortKey.value = next.key;
  flatSortDir.value = next.dir;
}

function handleExportCsv() {
  if (isFlat2d.value) exportWipFlatToCsv(flatRows.value, __);
  else exportWipTreeToCsv(treeRows.value, treeTotalRow.value, __);
}

function formatSummaryValue(item: WipValuationSummaryItem): string {
  if (item.datatype === "Currency") {
    return formatWipCurrency(item.value, item.currency || currency.value);
  }
  return String(Math.round(Number(item.value) || 0));
}

function kpiIndicatorClass(indicator?: string): string {
  const norm = (indicator || "").toLowerCase();
  if (norm === "blue") return "kpi-blue";
  if (norm === "green") return "kpi-green";
  if (norm === "orange") return "kpi-orange";
  if (norm === "red") return "kpi-red";
  return "kpi-grey";
}

watch([() => filters.search, () => filters.work_order], () => {
  const currentKey = `${filters.search}|${filters.work_order}`;
  if (currentKey === lastFetchedTextKey) return;
  if (debounceTimer) clearTimeout(debounceTimer);
  debounceTimer = setTimeout(() => fetchReport(), 300);
});

onMounted(() => fetchReport());
onUnmounted(() => { if (debounceTimer) clearTimeout(debounceTimer); });
</script>

<template>
  <div class="wip-report-root">
    <div class="report-toolbar">
      <div class="view-pills" role="tablist">
        <button
          type="button" role="tab" :aria-selected="!isFlat2d"
          class="view-pill-btn" :class="{ active: !isFlat2d }"
          @click="setViewMode('Tree View')"
        >
          {{ __("Tree View") }}
        </button>
        <button
          type="button" role="tab" :aria-selected="isFlat2d"
          class="view-pill-btn" :class="{ active: isFlat2d }"
          @click="setViewMode('Flat 2D (Pivot)')"
        >
          {{ __("Flat 2D (Pivot)") }}
        </button>
      </div>

      <div class="toolbar-actions">
        <button type="button" class="btn-tool" :disabled="loading" @click="fetchReport()">
          <span :class="{ spinning: loading }">↻</span> {{ __("Refresh") }}
        </button>
        <button type="button" class="btn-tool btn-excel" :disabled="loading || !hasData" @click="exportWip2dExcel(buildApiFilters())">
          📊 {{ __("Export 2D Excel") }}
        </button>
        <button type="button" class="btn-tool btn-export" :disabled="loading || !hasData" @click="handleExportCsv">
          ⬇ {{ __("Export CSV") }}
        </button>
      </div>
    </div>

    <div v-if="summaryItems.length" class="kpi-strip">
      <div v-for="(item, idx) in summaryItems" :key="item.key || idx" class="kpi-box" :class="kpiIndicatorClass(item.indicator)">
        <span class="kpi-lbl">{{ __(item.label) }}</span>
        <strong class="kpi-val">{{ formatSummaryValue(item) }}</strong>
      </div>
    </div>

    <WipValuationFilters
      v-model:company="filters.company"
      v-model:as-of-date="filters.as_of_date"
      v-model:work-order="filters.work_order"
      v-model:wo-status="filters.wo_status"
      v-model:rework-filter="filters.rework_filter"
      v-model:only-open-wip="filters.only_open_wip"
      v-model:show-consumption-details="filters.show_consumption_details"
      v-model:include-classic-manufacture="filters.include_classic_manufacture"
      v-model:search="filters.search"
      :is-flat-2d="isFlat2d"
      :filter-options="filterOptions"
      :has-active-filters="hasActiveFilters"
      @change="fetchReport()"
      @clear="clearFilters"
    />

    <div v-if="errorMessage" class="report-state report-error">
      <span>⚠️ {{ errorMessage }}</span>
      <button type="button" class="btn-tool" @click="fetchReport()">{{ __("Retry") }}</button>
    </div>

    <div v-else-if="loading && !reportData" class="report-state">
      <div class="report-spinner" aria-hidden="true" />
      <span>{{ __("Loading WIP Valuation Report...") }}</span>
    </div>

    <div v-else-if="!hasData" class="report-state">
      <span class="empty-emoji">📭</span>
      <strong>{{ __("No Records Found") }}</strong>
      <span class="empty-sub">{{ __("No Work Order WIP records match the selected filters.") }}</span>
    </div>

    <WipValuationFlatTable
      v-else-if="isFlat2d"
      :rows="flatRows" :currency="currency" :sort-key="flatSortKey" :sort-dir="flatSortDir"
      @sort="handleFlatSort"
    />

    <WipValuationTreeTable
      v-else
      :rows="treeRows" :total-row="treeTotalRow" :currency="currency"
      :show-consumption-details="filters.show_consumption_details" :expanded-nodes="expandedNodes"
      :can-navigate-work-order="canNavigateWorkOrder" :sort-key="treeSortKey" :sort-dir="treeSortDir"
      @toggle-node="toggleNode" @toggle-expand-all="toggleExpandAll"
      @sort="handleTreeSort" @select-work-order="emit('select-work-order', $event)"
    />
  </div>
</template>

<style scoped>
.wip-report-root { display: flex; flex-direction: column; gap: 1rem; color: var(--text-color, #0f172a); }
.report-toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem; }
.view-pills { display: inline-flex; flex-wrap: wrap; gap: 0.45rem; }
.view-pill-btn { display: inline-flex; align-items: center; padding: 0.42rem 0.9rem; border-radius: 9999px; border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff); color: var(--text-muted, #64748b); font-size: 0.8rem; font-weight: 700; cursor: pointer; transition: all 0.15s; }
[data-theme="dark"] .view-pill-btn { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.view-pill-btn.active { background: #2563eb; border-color: #2563eb; color: #ffffff; }
.toolbar-actions { display: inline-flex; gap: 0.5rem; flex-wrap: wrap; }
.btn-tool { display: inline-flex; align-items: center; gap: 0.35rem; padding: 0.42rem 0.8rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff); color: var(--text-color, #334155); font-size: 0.8rem; font-weight: 700; cursor: pointer; }
[data-theme="dark"] .btn-tool { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.14)); color: var(--text-color, #e2e8f0); }
.btn-tool:disabled { opacity: 0.55; cursor: not-allowed; }
.btn-export { background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; }
[data-theme="dark"] .btn-export { background: rgba(59, 130, 246, 0.16); border-color: rgba(96, 165, 250, 0.35); color: #93c5fd; }
.btn-excel { background: #ecfdf5; border-color: #a7f3d0; color: #047857; }
[data-theme="dark"] .btn-excel { background: rgba(16, 185, 129, 0.16); border-color: rgba(52, 211, 153, 0.35); color: #6ee7b7; }
.kpi-strip { display: grid; grid-template-columns: repeat(5, minmax(140px, 1fr)); gap: 0.75rem; }
@media (max-width: 1024px) { .kpi-strip { grid-template-columns: repeat(2, 1fr); } }
.kpi-box { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.65rem; padding: 0.75rem 1rem; display: flex; flex-direction: column; gap: 0.25rem; }
[data-theme="dark"] .kpi-box { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.1)); }
.kpi-lbl { font-size: 0.72rem; font-weight: 700; color: var(--text-muted, #64748b); }
.kpi-val { font-size: 1.2rem; font-weight: 800; font-variant-numeric: tabular-nums; }
.kpi-blue .kpi-val { color: #2563eb; }
[data-theme="dark"] .kpi-blue .kpi-val { color: #60a5fa; }
.kpi-green .kpi-val { color: #16a34a; }
[data-theme="dark"] .kpi-green .kpi-val { color: #4ade80; }
.kpi-orange .kpi-val { color: #d97706; }
[data-theme="dark"] .kpi-orange .kpi-val { color: #fbbf24; }
.kpi-grey .kpi-val { color: #475569; }
[data-theme="dark"] .kpi-grey .kpi-val { color: #cbd5e1; }
.kpi-red .kpi-val { color: #dc2626; }
[data-theme="dark"] .kpi-red .kpi-val { color: #f87171; }
.report-state { padding: 3rem 1rem; text-align: center; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.75rem; display: flex; flex-direction: column; align-items: center; gap: 0.5rem; color: var(--text-muted, #64748b); font-size: 0.85rem; }
[data-theme="dark"] .report-state { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.1)); }
.report-error { color: #b91c1c; }
[data-theme="dark"] .report-error { color: #fca5a5; }
.report-spinner { width: 26px; height: 26px; border: 3px solid rgba(37, 99, 235, 0.2); border-top-color: #2563eb; border-radius: 50%; animation: spin 0.8s linear infinite; }
.spinning { display: inline-block; animation: spin 0.8s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
.empty-emoji { font-size: 2rem; }
.empty-sub { font-size: 0.78rem; color: var(--text-muted, #64748b); }
</style>
