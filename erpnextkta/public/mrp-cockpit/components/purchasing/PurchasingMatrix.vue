<template>
  <div class="pm-wrapper">
    <div v-if="loading && filteredMaterials.length === 0" class="pm-empty-state">
      <i class="fa fa-spinner fa-spin fa-2x mb-2"></i>
      <div>{{ __("MRP Verileri Hesaplanıyor...") }}</div>
    </div>

    <div v-else-if="filteredMaterials.length === 0" class="pm-empty-state">
      <i class="fa fa-inbox fa-2x mb-2"></i>
      <div>{{ __("Seçili Filtrelere Uygun Hammadde Bulunamadı.") }}</div>
    </div>

    <div v-else class="pm-table-scroll">
      <table class="pm-table">
        <thead>
          <tr>
            <th class="pm-th pm-th-check">
              <input
                type="checkbox"
                :checked="allVisibleSelected"
                :title="__('Sipariş İhtiyacı Olanları Seç')"
                @change="toggleAllVisible($event)"
              />
            </th>
            <th class="pm-th pm-th-item">{{ __("Hammadde & Tedarikçi") }}</th>
            <th class="pm-th pm-th-timing">{{ __("Sipariş Zamanı") }}</th>
            <th class="pm-th pm-th-stock">{{ __("Stok (Fiziksel / WO Rez.)") }}</th>
            <th
              v-for="wk in weeks"
              :key="wk.key"
              :class="['pm-th pm-th-week', { 'is-current': wk.is_current }]"
            >
              <div>{{ wk.label }}</div>
              <div v-if="wk.is_current" class="pm-current-dot">{{ __("Bu Hafta") }}</div>
            </th>
          </tr>
        </thead>

        <tbody v-if="purchasingViewMode === 'item'">
          <PurchasingMatrixRow
            v-for="mat in filteredMaterials"
            :key="mat.item_code"
            :material="mat"
            :weeks="weeks"
            :metric="purchasingMetric"
            :is-selected="selectedMaterialCode === mat.item_code && isTraceabilityOpen"
            :is-checked="selectedCartCodes.has(mat.item_code)"
            :show-supplier="true"
            @open-drawer="openTraceabilityDrawer"
            @toggle-cart="toggleCartSelection"
          />
        </tbody>

        <tbody v-else>
          <template v-for="grp in supplierGroups" :key="grp.supplier">
            <tr class="pm-group-row" @click="toggleSupplierExpand(grp.supplier)">
              <td class="pm-td pm-td-check" @click.stop>
                <input
                  type="checkbox"
                  :checked="isSupplierAllSelected(grp.items)"
                  :title="__('Tedarikçi Kalemlerini Seç')"
                  :aria-label="__('Tedarikçi Kalemlerini Seç')"
                  @change="toggleSupplierCart(grp.items, $event)"
                />
              </td>
              <td :colspan="3 + weeks.length" class="pm-group-cell">
                <div class="pm-group-header">
                  <i
                    :class="[
                      'fa',
                      collapsedSuppliers.has(grp.supplier) ? 'fa-chevron-right' : 'fa-chevron-down',
                    ]"
                  ></i>
                  <span class="pm-group-name">{{ grp.supplier }}</span>
                  <span class="pm-group-count">{{ grp.items.length }} {{ __("Kalem") }}</span>
                  <span v-if="grp.totalAmount > 0" class="pm-group-amount">
                    {{ formatMoney(grp.totalAmount, grp.currency) }}
                  </span>
                </div>
              </td>
            </tr>
            <template v-if="!collapsedSuppliers.has(grp.supplier)">
              <PurchasingMatrixRow
                v-for="mat in grp.items"
                :key="mat.item_code"
                :material="mat"
                :weeks="weeks"
                :metric="purchasingMetric"
                :is-selected="selectedMaterialCode === mat.item_code && isTraceabilityOpen"
                :is-checked="selectedCartCodes.has(mat.item_code)"
                :show-supplier="false"
                @open-drawer="openTraceabilityDrawer"
                @toggle-cart="toggleCartSelection"
              />
            </template>
          </template>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, reactive } from "vue";
import { useCockpitState, formatMoney } from "../../composables/useCockpitState";
import PurchasingMatrixRow from "./PurchasingMatrixRow.vue";
import type { CockpitMaterialItem } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  loading,
  weeks,
  filteredMaterials,
  purchasingViewMode,
  purchasingMetric,
  selectedMaterialCode,
  isTraceabilityOpen,
  selectedCartCodes,
  openTraceabilityDrawer,
  toggleCartSelection,
  selectAllVisibleForCart,
} = useCockpitState();

const collapsedSuppliers = reactive(new Set<string>());

const allVisibleSelected = computed(() => {
  const candidates = filteredMaterials.value.filter(
    (m) => (m.planned_order_total ?? 0) > 0 || (m.net_total ?? 0) > 0
  );
  if (candidates.length === 0) return false;
  return candidates.every((m) => selectedCartCodes.has(m.item_code));
});

function toggleAllVisible(e: Event) {
  const checked = (e.target as HTMLInputElement)?.checked ?? false;
  selectAllVisibleForCart(checked);
}

const supplierGroups = computed(() => {
  const map = new Map<string, CockpitMaterialItem[]>();
  filteredMaterials.value.forEach((m) => {
    const sup = m.supplier || __("Tanımsız Tedarikçi");
    if (!map.has(sup)) map.set(sup, []);
    map.get(sup)!.push(m);
  });
  return Array.from(map.entries()).map(([supplier, items]) => ({
    supplier,
    items,
    totalAmount: items.reduce((acc, it) => acc + (it.order_amount ?? 0), 0),
    currency: items.find((it) => it.currency)?.currency || "TRY",
  }));
});

function toggleSupplierExpand(supplier: string) {
  if (collapsedSuppliers.has(supplier)) {
    collapsedSuppliers.delete(supplier);
  } else {
    collapsedSuppliers.add(supplier);
  }
}

function isSupplierAllSelected(items: CockpitMaterialItem[]): boolean {
  if (!items.length) return false;
  return items.every((m) => selectedCartCodes.has(m.item_code));
}

function toggleSupplierCart(items: CockpitMaterialItem[], e: Event) {
  const checked = (e.target as HTMLInputElement)?.checked ?? false;
  items.forEach((m) => {
    if (checked) selectedCartCodes.add(m.item_code);
    else selectedCartCodes.delete(m.item_code);
  });
}
</script>

<style scoped>
.pm-wrapper {
  flex: 1 1 0%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--cockpit-card-bg);
}

.pm-empty-state {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 36px 16px;
  color: var(--cockpit-text-muted);
  font-size: 13px;
}

.pm-table-scroll {
  flex: 1 1 0%;
  overflow: auto;
  min-height: 0;
}

.pm-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  font-size: 12px;
}

.pm-th {
  position: sticky;
  top: 0;
  z-index: 5;
  background: var(--cockpit-header-bg);
  color: var(--cockpit-text-muted);
  font-size: 11px;
  font-weight: 700;
  padding: 8px;
  border-bottom: 1px solid var(--cockpit-border);
  border-right: 1px solid var(--cockpit-border-subtle);
  white-space: nowrap;
  text-align: left;
}

.pm-th-check { width: 34px; text-align: center; }
.pm-th-item { min-width: 240px; }
.pm-th-timing { min-width: 115px; }
.pm-th-stock { min-width: 125px; text-align: right; }
.pm-th-week { min-width: 78px; text-align: right; }

.pm-th-week.is-current {
  background: var(--cockpit-current-week-bg);
  color: var(--cockpit-accent);
}

.pm-current-dot {
  font-size: 9px;
  font-weight: 700;
}

.pm-group-row {
  background: var(--cockpit-subtle);
  cursor: pointer;
}

.pm-td-check {
  text-align: center;
  vertical-align: middle;
  border-bottom: 1px solid var(--cockpit-border-subtle);
  border-right: 1px solid var(--cockpit-border-subtle);
}

.pm-group-cell {
  padding: 7px 10px;
  border-bottom: 1px solid var(--cockpit-border);
  font-weight: 700;
  color: var(--cockpit-text);
}

.pm-group-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.pm-group-count,
.pm-group-amount {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text-muted);
}
</style>
