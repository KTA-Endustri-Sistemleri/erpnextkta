<template>
  <div class="purchasing-toolbar">
    <div class="pt-row-top">
      <!-- View Mode Switcher -->
      <div class="pt-segmented" role="group" :aria-label="__('Görünüm Modu')">
        <button
          type="button"
          :class="['pt-seg-btn', { active: purchasingViewMode === 'item' }]"
          @click="purchasingViewMode = 'item'"
        >
          <i class="fa fa-list mr-1"></i>{{ __("Kalem Bazlı") }}
        </button>
        <button
          type="button"
          :class="['pt-seg-btn', { active: purchasingViewMode === 'supplier' }]"
          @click="purchasingViewMode = 'supplier'"
        >
          <i class="fa fa-building-o mr-1"></i>{{ __("Tedarikçi Bazlı") }}
        </button>
      </div>

      <!-- Metric Selector -->
      <div class="pt-metric-wrap">
        <label class="pt-metric-label" for="cockpit-metric-select">
          <i class="fa fa-bar-chart mr-1"></i>{{ __("Metrik") }}
        </label>
        <select
          id="cockpit-metric-select"
          v-model="purchasingMetric"
          class="pt-select"
        >
          <option value="order">{{ __("Önerilen Sipariş") }}</option>
          <option value="net">{{ __("Net İhtiyaç") }}</option>
          <option value="gross">{{ __("Brüt Tüketim") }}</option>
          <option value="projected">{{ __("Projeksiyon") }}</option>
        </select>
      </div>

      <!-- Search Box -->
      <div class="pt-search-wrap">
        <i class="fa fa-search pt-search-icon"></i>
        <input
          v-model="filters.search_query"
          type="text"
          class="pt-search-input"
          :placeholder="__('Hammadde, Açıklama Veya Tedarikçi Ara...')"
        />
        <button
          v-if="filters.search_query"
          type="button"
          class="pt-search-clear"
          :title="__('Aramayı Temizle')"
          @click="filters.search_query = ''"
        >
          <i class="fa fa-times"></i>
        </button>
      </div>

      <!-- Exports & Count -->
      <div class="pt-actions-right">
        <span class="pt-count-pill">
          {{ filteredMaterials.length }} {{ __("Kalem") }}
        </span>
        <button
          type="button"
          class="pt-export-btn"
          :title="__('Excel Olarak İndir')"
          @click="exportPurchasingExcel"
        >
          <i class="fa fa-file-excel-o text-success mr-1"></i>{{ __("Excel") }}
        </button>
        <button
          type="button"
          class="pt-export-btn"
          :title="__('CSV Olarak İndir')"
          @click="exportPurchasingCsv"
        >
          <i class="fa fa-file-text-o text-primary mr-1"></i>{{ __("CSV") }}
        </button>
      </div>
    </div>

    <!-- Quick Filter Chips -->
    <div class="pt-chips-row">
      <button
        v-for="chip in quickChips"
        :key="chip.key"
        type="button"
        :class="['pt-chip', chip.toneClass, { active: filters.quick_filter === chip.key }]"
        @click="filters.quick_filter = chip.key"
      >
        <span v-if="chip.dotColor" class="pt-chip-dot" :style="{ backgroundColor: chip.dotColor }"></span>
        <span>{{ chip.label }}</span>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useCockpitState } from "../../composables/useCockpitState";
import { useCockpitExport } from "../../composables/useCockpitExport";
import type { PurchasingQuickFilter } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  purchasingViewMode,
  purchasingMetric,
  filters,
  filteredMaterials,
} = useCockpitState();

const { exportPurchasingExcel, exportPurchasingCsv } = useCockpitExport();

interface ChipDef {
  key: PurchasingQuickFilter;
  label: string;
  toneClass?: string;
  dotColor?: string;
}

const quickChips = computed<ChipDef[]>(() => [
  { key: "all", label: __("Tümü") },
  { key: "order_now", label: __("Bugün Ver!"), toneClass: "is-danger" },
  { key: "urgent", label: __("Acil (< 4 Hafta)"), toneClass: "is-warning" },
  { key: "bonded_rescue", label: __("Antrepoda"), dotColor: "#0284C7" },
  { key: "gumruklemede", label: __("Gümrüklemede"), dotColor: "#C2410C" },
  { key: "yolda", label: __("Yolda"), dotColor: "#D97706" },
  { key: "has_po", label: __("Açık PO"), dotColor: "#4F46E5" },
  { key: "uyusmazlikta", label: __("Uyuşmazlık"), dotColor: "#991B1B" },
  { key: "sufficient", label: __("Arz Yeterli"), toneClass: "is-success" },
]);
</script>

<style scoped>
.purchasing-toolbar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  background: var(--cockpit-card-bg);
  border-bottom: 1px solid var(--cockpit-border);
  flex-shrink: 0;
  min-width: 0;
}

.pt-row-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.pt-segmented {
  display: inline-flex;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 2px;
}

.pt-seg-btn {
  border: none;
  background: transparent;
  color: var(--cockpit-text-muted);
  font-size: 11px;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 5px;
  cursor: pointer;
  white-space: nowrap;
}

.pt-seg-btn.active {
  background: var(--cockpit-card-bg);
  color: var(--cockpit-accent);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}

.pt-metric-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.pt-metric-label {
  margin: 0;
  font-size: 11px;
  font-weight: 600;
  color: var(--cockpit-text-muted);
  white-space: nowrap;
}

.pt-select {
  height: 28px;
  font-size: 12px;
  color: var(--cockpit-text);
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 2px 8px;
  outline: none;
}

.pt-search-wrap {
  position: relative;
  flex: 1 1 180px;
  min-width: 140px;
}

.pt-search-icon {
  position: absolute;
  left: 9px;
  top: 50%;
  transform: translateY(-50%);
  font-size: 12px;
  color: var(--cockpit-text-muted);
  pointer-events: none;
}

.pt-search-input {
  width: 100%;
  height: 28px;
  font-size: 12px;
  padding: 2px 26px 2px 28px;
  color: var(--cockpit-text);
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  outline: none;
}

.pt-search-input:focus {
  border-color: var(--cockpit-accent);
  background: var(--cockpit-card-bg);
}

.pt-search-clear {
  position: absolute;
  right: 6px;
  top: 50%;
  transform: translateY(-50%);
  border: none;
  background: transparent;
  color: var(--cockpit-text-muted);
  cursor: pointer;
  font-size: 11px;
  padding: 2px 4px;
}

.pt-actions-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-left: auto;
}

.pt-count-pill {
  font-size: 11px;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--cockpit-subtle);
  color: var(--cockpit-text-muted);
  border: 1px solid var(--cockpit-border);
  white-space: nowrap;
}

.pt-export-btn {
  height: 28px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  color: var(--cockpit-text);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
}

.pt-export-btn:hover {
  border-color: var(--cockpit-accent);
}

.pt-chips-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pt-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-subtle);
  color: var(--cockpit-text-muted);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.12s ease;
}

.pt-chip:hover {
  color: var(--cockpit-text);
  border-color: var(--cockpit-accent);
}

.pt-chip.active {
  background: var(--cockpit-accent);
  border-color: var(--cockpit-accent);
  color: #ffffff;
}

.pt-chip-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}

.pt-chip.active .pt-chip-dot {
  box-shadow: 0 0 0 1.5px #ffffff;
}
</style>
