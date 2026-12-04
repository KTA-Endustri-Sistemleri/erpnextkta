<template>
  <aside
    v-if="isTraceabilityOpen && selectedMaterialCode"
    class="td-drawer"
    :aria-label="__('Geriye İzleme Çekmecesi')"
  >
    <!-- Header -->
    <div class="td-header">
      <div class="td-header-top">
        <div class="td-title-wrap">
          <a
            :href="`/app/item/${encodeURIComponent(selectedMaterialCode)}`"
            target="_blank"
            class="td-item-code"
          >
            {{ selectedMaterialCode }}
          </a>
          <span
            v-if="selectedMaterialObj"
            :class="['td-timing-pill', `tone-${getOrderTimingInfo(selectedMaterialObj).tone}`]"
          >
            {{ getOrderTimingInfo(selectedMaterialObj).label }}
          </span>
        </div>
        <button
          type="button"
          class="td-close-btn"
          :title="__('Kapat')"
          @click="closeTraceabilityDrawer"
        >
          <i class="fa fa-times"></i>
        </button>
      </div>

      <div class="td-item-name">
        {{ traceabilityData?.item_name || selectedMaterialObj?.item_name || "-" }}
      </div>

      <div class="td-meta-pills">
        <span v-if="activeSupplier" class="td-meta-pill">
          <i class="fa fa-building-o mr-1"></i>{{ activeSupplier }}
        </span>
        <span v-if="selectedWeekKey" class="td-meta-pill is-week">
          <i class="fa fa-calendar-o mr-1"></i>{{ __("Hafta") }}: {{ activeWeekLabel }}
        </span>
      </div>
    </div>

    <!-- Body -->
    <div class="td-body">
      <!-- 4 KPI Cards -->
      <div class="td-kpi-grid">
        <div class="td-kpi-box">
          <span class="td-kpi-lbl">{{ __("Serbest Stok") }}</span>
          <strong class="td-kpi-val">
            {{ formatQty(freeStock) }} {{ __(activeUom) }}
          </strong>
          <span class="td-kpi-sub">
            {{ formatQty(actualStock) }} / {{ formatQty(reservedStock) }}
          </span>
        </div>

        <div class="td-kpi-box">
          <span class="td-kpi-lbl">{{ __("Net Eksik / Sipariş") }}</span>
          <strong class="td-kpi-val text-danger">
            {{ formatQty(netTotal) }} / {{ formatQty(plannedOrderTotal) }}
          </strong>
          <span v-if="orderAmount > 0" class="td-kpi-sub">
            {{ formatMoney(orderAmount, activeCurrency) }}
          </span>
        </div>

        <div class="td-kpi-box">
          <span class="td-kpi-lbl">{{ __("Tedarik Boru Hattı") }}</span>
          <strong class="td-kpi-val">
            {{ formatQty(pipelineTotal) }} {{ __(activeUom) }}
          </strong>
          <span class="td-kpi-sub">
            {{ __("LT") }}: {{ __("{0}g", [leadTimeDays]) }} · {{ __("MOQ") }}: {{ formatQty(moqVal) }}
          </span>
        </div>

        <div class="td-kpi-box">
          <span class="td-kpi-lbl">{{ __("İlk Eksik Hafta") }}</span>
          <strong class="td-kpi-val">
            {{ firstShortageWeek || __("Yok") }}
          </strong>
          <span class="td-kpi-sub">
            {{ __("Kapsama") }}: {{ coverageWeeks !== null ? __("{0}h", [coverageWeeks]) : "-" }}
          </span>
        </div>
      </div>

      <!-- Loading / Error -->
      <div v-if="traceabilityLoading" class="td-loading">
        <i class="fa fa-spinner fa-spin mr-2"></i>
        {{ __("İzlenebilirlik Zinciri Yükleniyor...") }}
      </div>

      <div v-else-if="traceabilityError" class="td-error">
        <i class="fa fa-exclamation-triangle mr-2"></i>
        <span>{{ traceabilityError }}</span>
      </div>

      <!-- Traceability Chain & Actions -->
      <TraceabilitySections
        v-else
        :traceability="mergedTraceability"
        :uom="activeUom"
        :submitting="cartSubmitting"
        @add-to-cart="handleAddToCart"
        @create-draft-po="handleDirectCreatePo"
      />
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount } from "vue";
import {
  useCockpitState,
  formatQty,
  formatMoney,
  getOrderTimingInfo,
} from "../../composables/useCockpitState";
import TraceabilitySections from "./TraceabilitySections.vue";
import type { CockpitTraceability } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  weeks,
  isTraceabilityOpen,
  selectedMaterialCode,
  selectedWeekKey,
  selectedMaterialObj,
  traceabilityLoading,
  traceabilityError,
  traceabilityData,
  cartSubmitting,
  closeTraceabilityDrawer,
  addSingleMaterialToCart,
  submitCartOrder,
} = useCockpitState();

const activeUom = computed(
  () => traceabilityData.value?.uom || selectedMaterialObj.value?.uom || "Nos"
);
const activeSupplier = computed(
  () => traceabilityData.value?.supplier || selectedMaterialObj.value?.supplier || ""
);
const activeCurrency = computed(
  () => traceabilityData.value?.currency || selectedMaterialObj.value?.currency || "TRY"
);

const actualStock = computed(
  () => traceabilityData.value?.actual_stock ?? selectedMaterialObj.value?.actual_stock ?? 0
);
const reservedStock = computed(
  () => traceabilityData.value?.reserved_stock ?? selectedMaterialObj.value?.reserved_stock ?? 0
);
const freeStock = computed(
  () => traceabilityData.value?.free_stock ?? selectedMaterialObj.value?.free_stock ?? 0
);
const netTotal = computed(
  () => traceabilityData.value?.net_total ?? selectedMaterialObj.value?.net_total ?? 0
);
const plannedOrderTotal = computed(
  () =>
    traceabilityData.value?.planned_order_total ??
    selectedMaterialObj.value?.planned_order_total ??
    0
);
const orderAmount = computed(
  () => traceabilityData.value?.order_amount ?? selectedMaterialObj.value?.order_amount ?? 0
);
const leadTimeDays = computed(
  () => traceabilityData.value?.lead_time_days ?? selectedMaterialObj.value?.lead_time_days ?? 0
);
const moqVal = computed(
  () => traceabilityData.value?.moq ?? selectedMaterialObj.value?.moq ?? 0
);
const firstShortageWeek = computed(
  () =>
    traceabilityData.value?.first_shortage_week ??
    selectedMaterialObj.value?.first_shortage_week ??
    null
);
const coverageWeeks = computed(
  () =>
    traceabilityData.value?.coverage_weeks ??
    selectedMaterialObj.value?.coverage_weeks ??
    null
);

const pipelineTotal = computed(() => {
  const p = traceabilityData.value?.pipeline;
  const m = selectedMaterialObj.value;
  return (
    (p?.po_kalan_total ?? m?.po_kalan_total ?? 0) +
    (p?.yolda_total ?? m?.yolda_total ?? 0) +
    (p?.gumruklemede_total ?? m?.gumruklemede_total ?? 0) +
    (p?.antrepoda_total ?? m?.antrepoda_total ?? 0)
  );
});

const activeWeekLabel = computed(() => {
  if (!selectedWeekKey.value) return "-";
  const match = weeks.value.find((w) => w.key === selectedWeekKey.value);
  return match?.label || selectedWeekKey.value;
});

const mergedTraceability = computed<CockpitTraceability | null>(() => {
  const m = selectedMaterialObj.value;
  const t = traceabilityData.value;
  if (!t && !m) return null;
  return {
    item_code: t?.item_code || m?.item_code || "",
    item_name: t?.item_name || m?.item_name,
    uom: t?.uom || m?.uom,
    supplier: t?.supplier || m?.supplier,
    actual_stock: t?.actual_stock ?? m?.actual_stock ?? 0,
    reserved_stock: t?.reserved_stock ?? m?.reserved_stock ?? 0,
    free_stock: t?.free_stock ?? m?.free_stock ?? 0,
    net_total: t?.net_total ?? m?.net_total ?? 0,
    planned_order_total: t?.planned_order_total ?? m?.planned_order_total ?? 0,
    order_amount: t?.order_amount ?? m?.order_amount ?? 0,
    currency: t?.currency || m?.currency,
    open_supplies: (t?.open_supplies ?? []).length > 0 ? t?.open_supplies : (m?.open_supplies ?? []),
    suppliers_quota:
      (t?.suppliers_quota ?? []).length > 0 ? t?.suppliers_quota : (m?.suppliers_quota ?? []),
    chain: t?.chain ?? [],
    capacity_context: t?.capacity_context ?? [],
    finished_goods:
      t?.finished_goods ??
      (m?.pegging ?? []).map((p) => ({
        item_code: p.finished_item,
        item_name: p.item_name,
        bom: p.bom,
        customer_group: p.customer_group,
        required_qty: p.total,
      })),
    work_orders: t?.work_orders ?? [],
    at_risk_sales_orders: t?.at_risk_sales_orders ?? [],
  };
});

function handleAddToCart() {
  if (selectedMaterialCode.value) {
    addSingleMaterialToCart(selectedMaterialCode.value);
  }
}

function handleDirectCreatePo() {
  const code = selectedMaterialCode.value;
  if (!code) return;
  const m = selectedMaterialObj.value;
  const qty =
    plannedOrderTotal.value > 0
      ? plannedOrderTotal.value
      : Math.max(moqVal.value || 1, netTotal.value || 1);
  submitCartOrder("Purchase Order", [
    {
      item_code: code,
      item_name: traceabilityData.value?.item_name || m?.item_name || code,
      uom: activeUom.value,
      supplier: activeSupplier.value || __("Tanımsız Tedarikçi"),
      qty,
      unit_price: m?.unit_price ?? 0,
      currency: activeCurrency.value,
      schedule_week: firstShortageWeek.value || weeks.value[0]?.key,
      moq: moqVal.value,
      pack: traceabilityData.value?.pack ?? m?.pack ?? 1,
    },
  ]);
}

function onKeyDown(e: KeyboardEvent) {
  if (e.key === "Escape" && isTraceabilityOpen.value) {
    closeTraceabilityDrawer();
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeyDown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeyDown);
});
</script>

<style scoped>
.td-drawer {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  min-width: 0;
  background: var(--cockpit-card-bg);
  border-left: 1px solid var(--cockpit-border);
  overflow: hidden;
}

.td-header {
  padding: 10px 12px;
  border-bottom: 1px solid var(--cockpit-border);
  background: var(--cockpit-header-bg);
  flex-shrink: 0;
}

.td-header-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.td-title-wrap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.td-item-code {
  font-size: 14px;
  font-weight: 800;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.td-item-code:hover {
  text-decoration: underline;
}

.td-timing-pill {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
}

.tone-danger { background: rgba(220, 38, 38, 0.15); color: #dc2626; }
.tone-warning { background: rgba(217, 119, 6, 0.15); color: #b45309; }
.tone-info { background: rgba(2, 132, 199, 0.15); color: #0284c7; }
.tone-success { background: rgba(22, 163, 74, 0.14); color: #15803d; }
.tone-neutral { background: var(--cockpit-subtle); color: var(--cockpit-text-muted); }

:global([data-theme="dark"]) .tone-danger,
:global(body.dark) .tone-danger { color: #fca5a5; }
:global([data-theme="dark"]) .tone-warning,
:global(body.dark) .tone-warning { color: #fcd34d; }
:global([data-theme="dark"]) .tone-info,
:global(body.dark) .tone-info { color: #7dd3fc; }
:global([data-theme="dark"]) .tone-success,
:global(body.dark) .tone-success { color: #86efac; }

.td-close-btn {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  color: var(--cockpit-text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.td-item-name {
  font-size: 12px;
  color: var(--cockpit-text);
  margin-top: 3px;
  font-weight: 600;
}

.td-meta-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
}

.td-meta-pill {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 5px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text-muted);
}

.td-meta-pill.is-week {
  color: var(--cockpit-accent);
  font-weight: 600;
}

.td-body {
  flex: 1 1 0%;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.td-kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

.td-kpi-box {
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 8px;
  padding: 7px 9px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.td-kpi-lbl {
  font-size: 10px;
  font-weight: 600;
  color: var(--cockpit-text-muted);
}

.td-kpi-val {
  font-size: 13px;
  font-weight: 800;
  color: var(--cockpit-text);
}

.td-kpi-sub {
  font-size: 10px;
  color: var(--cockpit-text-muted);
}

.td-loading,
.td-error {
  padding: 16px;
  border-radius: 8px;
  background: var(--cockpit-subtle);
  font-size: 12px;
  color: var(--cockpit-text-muted);
  text-align: center;
}

.td-error {
  color: #dc2626;
}

@media (max-width: 992px) {
  .td-drawer {
    position: fixed;
    top: var(--navbar-height, 48px);
    right: 0;
    bottom: 0;
    width: min(440px, 100vw);
    height: auto;
    z-index: 1050;
    box-shadow: -6px 0 24px rgba(0, 0, 0, 0.28);
  }
}
</style>
