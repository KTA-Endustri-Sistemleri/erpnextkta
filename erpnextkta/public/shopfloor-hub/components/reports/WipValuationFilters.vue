<script setup lang="ts">
import type { WipReworkFilter, WipValuationFilterOptions } from "../../types";

const __ = (...args: any[]) => (window as any).__(...args);

const REWORK_FILTER_OPTIONS: ReadonlyArray<{ value: WipReworkFilter; label: string }> = [
  { value: "All", label: "All" },
  { value: "Standard", label: "Standard" },
  { value: "Rework", label: "Rework" },
];

const WO_STATUS_OPTIONS = [
  { value: "", label: "All" },
  { value: "In Process", label: "In Process" },
  { value: "Not Started", label: "Not Started" },
  { value: "Completed", label: "Completed" },
  { value: "Stopped", label: "Stopped" },
  { value: "Closed", label: "Closed" },
  { value: "Cancelled", label: "Cancelled" },
] as const;

defineProps<{
  company: string;
  asOfDate: string;
  workOrder: string;
  woStatus: string;
  reworkFilter: WipReworkFilter;
  onlyOpenWip: boolean;
  showConsumptionDetails: boolean;
  includeClassicManufacture: boolean;
  search: string;
  isFlat2d: boolean;
  filterOptions: WipValuationFilterOptions;
  hasActiveFilters: boolean;
}>();

const emit = defineEmits<{
  (e: "update:company", value: string): void;
  (e: "update:asOfDate", value: string): void;
  (e: "update:workOrder", value: string): void;
  (e: "update:woStatus", value: string): void;
  (e: "update:reworkFilter", value: WipReworkFilter): void;
  (e: "update:onlyOpenWip", value: boolean): void;
  (e: "update:showConsumptionDetails", value: boolean): void;
  (e: "update:includeClassicManufacture", value: boolean): void;
  (e: "update:search", value: string): void;
  (e: "change"): void;
  (e: "clear"): void;
}>();

function onSelectChange(eventName: "update:company" | "update:woStatus", event: Event) {
  emit(eventName as any, (event.target as HTMLSelectElement).value);
  emit("change");
}

function onDateChange(event: Event) {
  emit("update:asOfDate", (event.target as HTMLInputElement).value);
  emit("change");
}

function onCheckboxChange(
  eventName:
    | "update:onlyOpenWip"
    | "update:showConsumptionDetails"
    | "update:includeClassicManufacture",
  event: Event
) {
  emit(eventName as any, (event.target as HTMLInputElement).checked);
  emit("change");
}

function onTextInput(eventName: "update:workOrder" | "update:search", event: Event) {
  emit(eventName as any, (event.target as HTMLInputElement).value);
}

function clearWorkOrder() {
  emit("update:workOrder", "");
  emit("change");
}

function selectReworkFilter(val: WipReworkFilter) {
  emit("update:reworkFilter", val);
  emit("change");
}
</script>

<template>
  <div class="wip-filter-panel">
    <div class="filter-row">
      <label class="filter-field field-company">
        <span>{{ __("Company") }}</span>
        <select :value="company" class="filter-select" @change="onSelectChange('update:company', $event)">
          <option v-if="!filterOptions.companies.length" value="">{{ __("Default Company") }}</option>
          <option v-for="c in filterOptions.companies" :key="c" :value="c">{{ c }}</option>
        </select>
      </label>

      <label class="filter-field field-date">
        <span>{{ __("As Of Date") }}</span>
        <input :value="asOfDate" type="date" class="filter-input" @change="onDateChange($event)" />
      </label>

      <div class="filter-field field-wo">
        <span>{{ __("Work Order") }}</span>
        <div class="wo-input-wrap">
          <input
            :value="workOrder"
            type="text"
            list="wip-wo-options"
            class="filter-input wo-input"
            :placeholder="__('Select Work Order...')"
            @input="onTextInput('update:workOrder', $event)"
          />
          <button
            v-if="workOrder"
            type="button"
            class="btn-clear-wo"
            :title="__('Clear Work Order')"
            @click="clearWorkOrder"
          >
            ✕
          </button>
          <datalist id="wip-wo-options">
            <option v-for="wo in filterOptions.work_orders" :key="wo.name" :value="wo.name">
              {{ wo.production_item }}{{ wo.item_name ? ` — ${wo.item_name}` : "" }}{{ Number(wo.is_rework || 0) === 1 ? " (REWORK)" : "" }}
            </option>
          </datalist>
        </div>
      </div>

      <label class="filter-field field-status">
        <span>{{ __("Work Order Status") }}</span>
        <select :value="woStatus" class="filter-select" @change="onSelectChange('update:woStatus', $event)">
          <option v-for="opt in WO_STATUS_OPTIONS" :key="opt.value" :value="opt.value">
            {{ __(opt.label) }}
          </option>
        </select>
      </label>

      <label class="filter-field field-search">
        <span>{{ __("Search") }}</span>
        <input
          :value="search"
          type="text"
          class="filter-input"
          :placeholder="__('Work Order, Item, Operation Or Material...')"
          @input="onTextInput('update:search', $event)"
        />
      </label>
    </div>

    <div class="filter-checks-row">
      <div class="checks-group">
        <label class="check-item">
          <input
            type="checkbox"
            :checked="onlyOpenWip"
            @change="onCheckboxChange('update:onlyOpenWip', $event)"
          />
          <span>{{ __("Only Open WIP") }}</span>
        </label>

        <label class="check-item" :class="{ disabled: isFlat2d }">
          <input
            type="checkbox"
            :checked="isFlat2d || showConsumptionDetails"
            :disabled="isFlat2d"
            @change="onCheckboxChange('update:showConsumptionDetails', $event)"
          />
          <span>{{ __("Show Operation & Material Breakdown") }}</span>
        </label>

        <label class="check-item">
          <input
            type="checkbox"
            :checked="includeClassicManufacture"
            @change="onCheckboxChange('update:includeClassicManufacture', $event)"
          />
          <span>{{ __("Include Classic Manufacture") }}</span>
        </label>

        <div class="rework-seg-wrap" role="group" :aria-label="__('Rework Filter')">
          <span class="rework-seg-lbl">{{ __("Rework Filter") }}:</span>
          <div class="rework-seg-group">
            <button
              v-for="opt in REWORK_FILTER_OPTIONS"
              :key="opt.value"
              type="button"
              class="rework-seg-btn"
              :class="{
                active: reworkFilter === opt.value,
                'rework-active': opt.value === 'Rework' && reworkFilter === opt.value,
              }"
              @click="selectReworkFilter(opt.value)"
            >
              {{ __(opt.label) }}
            </button>
          </div>
        </div>
      </div>

      <button v-if="hasActiveFilters" type="button" class="btn-clear-filters" @click="emit('clear')">
        ✕ {{ __("Clear Filters") }}
      </button>
    </div>
  </div>
</template>

<style scoped>
.wip-filter-panel { display: flex; flex-direction: column; gap: 0.7rem; padding: 0.85rem; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.65rem; }
[data-theme="dark"] .wip-filter-panel { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.1)); }
.filter-row { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 0.65rem; }
.filter-field { display: flex; flex-direction: column; gap: 0.22rem; font-size: 0.69rem; font-weight: 700; color: var(--text-muted, #64748b); margin: 0; }
.field-company { flex: 0 1 180px; min-width: 150px; }
.field-date { flex: 0 1 145px; min-width: 135px; }
.field-wo { flex: 1 1 190px; min-width: 170px; }
.field-status { flex: 0 1 155px; min-width: 140px; }
.field-search { flex: 1.4 1 240px; min-width: 200px; }
.filter-input, .filter-select { height: 34px; padding: 0 0.6rem; border-radius: 0.42rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-color, #0f172a); font-size: 0.8rem; outline: none; box-sizing: border-box; width: 100%; }
[data-theme="dark"] .filter-input, [data-theme="dark"] .filter-select { background: #14181d; border-color: rgba(255, 255, 255, 0.18); color: var(--text-color, #f1f5f9); }
.filter-input:focus, .filter-select:focus { border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.15); }
.wo-input-wrap { position: relative; display: flex; align-items: center; }
.wo-input { padding-right: 1.8rem; }
.btn-clear-wo { position: absolute; right: 0.4rem; background: none; border: none; color: var(--text-muted, #94a3b8); font-size: 0.75rem; cursor: pointer; padding: 0.15rem 0.25rem; }
.filter-checks-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 0.6rem; padding-top: 0.25rem; border-top: 1px dashed var(--border-color, #e2e8f0); }
[data-theme="dark"] .filter-checks-row { border-top-color: rgba(255, 255, 255, 0.08); }
.checks-group { display: flex; flex-wrap: wrap; align-items: center; gap: 1rem; }
.check-item { display: inline-flex; align-items: center; gap: 0.4rem; font-size: 0.78rem; font-weight: 600; color: var(--text-color, #334155); cursor: pointer; margin: 0; user-select: none; }
[data-theme="dark"] .check-item { color: var(--text-color, #e2e8f0); }
.check-item.disabled { opacity: 0.58; cursor: not-allowed; }
.check-item input[type="checkbox"] { accent-color: #2563eb; width: 14px; height: 14px; cursor: inherit; }
.btn-clear-filters { height: 30px; padding: 0 0.7rem; border-radius: 0.42rem; border: 1px solid #fecaca; background: #fef2f2; color: #b91c1c; font-size: 0.76rem; font-weight: 700; cursor: pointer; }
[data-theme="dark"] .btn-clear-filters { background: rgba(239, 68, 68, 0.16); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.rework-seg-wrap { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 0.45rem; }
.rework-seg-lbl { font-size: 0.75rem; font-weight: 700; color: var(--text-muted, #64748b); }
.rework-seg-group { display: inline-flex; border: 1px solid var(--border-color, #cbd5e1); border-radius: 0.45rem; overflow: hidden; background: var(--bg-color, #f8fafc); }
[data-theme="dark"] .rework-seg-group { background: #14181d; border-color: rgba(255, 255, 255, 0.16); }
.rework-seg-btn { padding: 0.28rem 0.65rem; border: none; border-right: 1px solid var(--border-color, #cbd5e1); background: transparent; color: var(--text-muted, #64748b); font-size: 0.75rem; font-weight: 700; cursor: pointer; transition: all 0.15s; }
.rework-seg-btn:last-child { border-right: none; }
.rework-seg-btn.active { background: #2563eb; color: #ffffff; }
.rework-seg-btn.rework-active { background: #ea580c; color: #ffffff; }
</style>
