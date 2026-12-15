<script setup lang="ts">
import { ref, computed, watch, onUnmounted } from "vue";
import type {
  ReworkSourceStockResponse,
  ReworkWarehouseOption,
} from "../../types";
import {
  formatQtyDisplay,
  searchDocLink,
  type LinkSearchOption,
} from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  warehouses: ReworkWarehouseOption[];
  itemCode: string;
  itemName: string;
  stockUom: string;
  qty: number;
  sourceWarehouse: string;
  sourceBatch: string;
  fgWarehouse: string;
  sourceStock: ReworkSourceStockResponse | null;
  loadingStock: boolean;
  loadingItemMeta: boolean;
  disabled: boolean;
}>();

const emit = defineEmits<{
  (e: "select-item", opt: LinkSearchOption): void;
  (e: "clear-item"): void;
  (e: "update:qty", val: number): void;
  (e: "update:sourceWarehouse", val: string): void;
  (e: "update:sourceBatch", val: string): void;
  (e: "update:fgWarehouse", val: string): void;
}>();

type DropdownType = "item" | "source_wh" | "fg_wh" | null;

const activeDropdown = ref<DropdownType>(null);
const searchingItem = ref(false);
const itemQuery = ref(props.itemCode);
const itemResults = ref<LinkSearchOption[]>([]);
let timer: ReturnType<typeof setTimeout> | null = null;
let itemSearchReqId = 0;
let skipNextEmptyPropSync = false;

watch(
  () => props.itemCode,
  (val) => {
    if (val) {
      skipNextEmptyPropSync = false;
      itemQuery.value = val;
    } else if (skipNextEmptyPropSync) {
      skipNextEmptyPropSync = false;
    } else {
      itemQuery.value = "";
    }
  }
);

const filteredSourceWarehouses = computed(() =>
  filterWarehouses(props.sourceWarehouse)
);
const filteredFgWarehouses = computed(() =>
  filterWarehouses(props.fgWarehouse)
);
const batchesList = computed(() => props.sourceStock?.batches || []);
const hasSufficientStock = computed(() => {
  if (!props.sourceStock) return true;
  return Number(props.sourceStock.actual_qty || 0) >= Number(props.qty || 0);
});

function filterWarehouses(query: string): ReworkWarehouseOption[] {
  const q = (query || "").trim().toLowerCase();
  const list = props.warehouses || [];
  if (!q) return list.slice(0, 25);
  return list
    .filter(
      (w) =>
        w.name.toLowerCase().includes(q) ||
        (w.warehouse_name || "").toLowerCase().includes(q)
    )
    .slice(0, 25);
}

async function runItemSearch(txt: string) {
  const reqId = ++itemSearchReqId;
  searchingItem.value = true;
  try {
    const res = await searchDocLink(
      "Item",
      txt,
      { disabled: 0, has_variants: 0 },
      15
    );
    if (reqId !== itemSearchReqId) return;
    itemResults.value = res;
  } catch (err) {
    if (reqId !== itemSearchReqId) return;
    console.error("search item error:", err);
    itemResults.value = [];
  } finally {
    if (reqId === itemSearchReqId) searchingItem.value = false;
  }
}

function triggerItemSearch(txt: string, immediate = false) {
  activeDropdown.value = "item";
  if (timer) clearTimeout(timer);
  ++itemSearchReqId;
  if (immediate) runItemSearch(txt);
  else timer = setTimeout(() => runItemSearch(txt), 200);
}

function onItemInput() {
  if (props.itemCode && itemQuery.value.trim() !== props.itemCode) {
    skipNextEmptyPropSync = true;
    emit("clear-item");
  }
  triggerItemSearch(itemQuery.value);
}

function selectItemOption(opt: LinkSearchOption) {
  ++itemSearchReqId;
  if (timer) clearTimeout(timer);
  searchingItem.value = false;
  skipNextEmptyPropSync = false;
  itemQuery.value = opt.value;
  activeDropdown.value = null;
  emit("select-item", opt);
}

function clearItemInput() {
  ++itemSearchReqId;
  if (timer) clearTimeout(timer);
  searchingItem.value = false;
  skipNextEmptyPropSync = false;
  itemQuery.value = "";
  itemResults.value = [];
  activeDropdown.value = null;
  emit("clear-item");
}

function handleBlur(kind: DropdownType) {
  setTimeout(() => {
    if (activeDropdown.value === kind) activeDropdown.value = null;
  }, 150);
}

function inputVal(e: Event): string {
  return (e.target as HTMLInputElement | null)?.value || "";
}

function onQtyInput(e: Event) {
  emit("update:qty", Number(inputVal(e)));
}

function onSourceWarehouseInput(e: Event) {
  activeDropdown.value = "source_wh";
  emit("update:sourceWarehouse", inputVal(e));
}

function onSourceBatchChange(e: Event) {
  emit("update:sourceBatch", (e.target as HTMLSelectElement | null)?.value || "");
}

function onFgWarehouseInput(e: Event) {
  activeDropdown.value = "fg_wh";
  emit("update:fgWarehouse", inputVal(e));
}

onUnmounted(() => {
  if (timer) clearTimeout(timer);
});
</script>

<template>
  <section class="rwk-section-card">
    <div class="rwk-grid-2">
      <div class="rwk-field">
        <label for="rwk-item-input" class="rwk-label">
          {{ __("Mamul") }} <span class="rwk-req">*</span>
        </label>
        <div class="rwk-ac-wrap">
          <div class="rwk-input-box">
            <input
              id="rwk-item-input"
              v-model="itemQuery"
              type="text"
              class="rwk-input has-clear"
              :placeholder="__('Mamul kodu veya adı ile arayın...')"
              autocomplete="off"
              :disabled="disabled"
              @focus="triggerItemSearch(itemQuery, true)"
              @input="onItemInput"
              @blur="handleBlur('item')"
            />
            <button
              v-if="itemQuery && !disabled"
              type="button"
              class="rwk-clear-btn"
              :title="__('Temizle')"
              @mousedown.prevent="clearItemInput"
            >
              ×
            </button>
          </div>
          <div v-if="activeDropdown === 'item'" class="rwk-dropdown">
            <div v-if="searchingItem" class="rwk-dd-status">{{ __("Aranıyor...") }}</div>
            <div v-else-if="itemResults.length === 0" class="rwk-dd-status">
              {{ __("Eşleşen mamul bulunamadı") }}
            </div>
            <button
              v-for="opt in itemResults"
              v-else
              :key="opt.value"
              type="button"
              class="rwk-dd-item"
              @mousedown.prevent="selectItemOption(opt)"
            >
              <span class="rwk-opt-val">{{ opt.value }}</span>
              <span v-if="opt.label || opt.description" class="rwk-opt-desc">
                {{ opt.label || opt.description }}
              </span>
            </button>
          </div>
        </div>
        <div v-if="itemCode || loadingItemMeta" class="rwk-meta-line">
          <span v-if="loadingItemMeta" class="rwk-muted">{{ __("Yükleniyor...") }}</span>
          <span v-else-if="itemName" class="rwk-muted">{{ itemName }}</span>
        </div>
      </div>

      <div class="rwk-field">
        <label for="rwk-fg-qty" class="rwk-label">
          {{ __("Miktar") }} <span class="rwk-req">*</span>
        </label>
        <div class="rwk-qty-box">
          <input
            id="rwk-fg-qty"
            :value="qty"
            type="number"
            min="0.001"
            step="any"
            class="rwk-input rwk-qty-num"
            :disabled="disabled"
            required
            @input="onQtyInput($event)"
          />
          <span v-if="stockUom" class="rwk-uom">{{ stockUom }}</span>
        </div>
      </div>
    </div>

    <div class="rwk-grid-2">
      <div class="rwk-field">
        <label for="rwk-source-wh" class="rwk-label">
          {{ __("Kaynak Depo") }} <span class="rwk-req">*</span>
        </label>
        <div class="rwk-ac-wrap">
          <input
            id="rwk-source-wh"
            :value="sourceWarehouse"
            type="text"
            class="rwk-input"
            :placeholder="__('Örn: 190-01')"
            autocomplete="off"
            :disabled="disabled"
            @focus="activeDropdown = 'source_wh'"
            @input="onSourceWarehouseInput($event)"
            @blur="handleBlur('source_wh')"
          />
          <div
            v-if="activeDropdown === 'source_wh' && filteredSourceWarehouses.length > 0"
            class="rwk-dropdown"
          >
            <button
              v-for="wh in filteredSourceWarehouses"
              :key="wh.name"
              type="button"
              class="rwk-dd-item"
              @mousedown.prevent="
                activeDropdown = null;
                emit('update:sourceWarehouse', wh.name);
              "
            >
              <span class="rwk-opt-val">{{ wh.name }}</span>
              <span v-if="wh.warehouse_name" class="rwk-opt-desc">{{ wh.warehouse_name }}</span>
            </button>
          </div>
        </div>
        <div v-if="itemCode && sourceWarehouse" class="rwk-stock-pill-row">
          <span v-if="loadingStock" class="rwk-stock-pill pill-neutral">
            {{ __("Stok kontrol ediliyor...") }}
          </span>
          <span
            v-else-if="sourceStock"
            class="rwk-stock-pill"
            :class="hasSufficientStock && sourceStock.actual_qty > 0 ? 'pill-ok' : 'pill-warn'"
          >
            {{ __("Mevcut Stok") }}: {{ formatQtyDisplay(sourceStock.actual_qty) }}
            {{ stockUom || __("Adet") }}
          </span>
        </div>
      </div>

      <div class="rwk-field">
        <label for="rwk-source-batch" class="rwk-label">{{ __("Kaynak Parti") }}</label>
        <select
          id="rwk-source-batch"
          :value="sourceBatch"
          class="rwk-input"
          :disabled="disabled || loadingStock || !sourceStock?.has_batch_no"
          @change="onSourceBatchChange($event)"
        >
          <option value="">{{ __("Otomatik FIFO (Seçilmezse)") }}</option>
          <option v-for="b in batchesList" :key="b.batch_no" :value="b.batch_no">
            {{ b.batch_no }} ({{ formatQtyDisplay(b.qty) }} {{ stockUom || ""
            }}{{ b.expiry_date ? ` • ${b.expiry_date}` : "" }})
          </option>
        </select>
      </div>
    </div>

    <div class="rwk-field">
      <label for="rwk-fg-wh" class="rwk-label">
        {{ __("Hedef Depo") }} <span class="rwk-req">*</span>
      </label>
      <div class="rwk-ac-wrap">
        <input
          id="rwk-fg-wh"
          :value="fgWarehouse"
          type="text"
          class="rwk-input"
          :placeholder="__('Örn: 170-1')"
          autocomplete="off"
          :disabled="disabled"
          @focus="activeDropdown = 'fg_wh'"
          @input="onFgWarehouseInput($event)"
          @blur="handleBlur('fg_wh')"
        />
        <div
          v-if="activeDropdown === 'fg_wh' && filteredFgWarehouses.length > 0"
          class="rwk-dropdown"
        >
          <button
            v-for="wh in filteredFgWarehouses"
            :key="wh.name"
            type="button"
            class="rwk-dd-item"
            @mousedown.prevent="
              activeDropdown = null;
              emit('update:fgWarehouse', wh.name);
            "
          >
            <span class="rwk-opt-val">{{ wh.name }}</span>
            <span v-if="wh.warehouse_name" class="rwk-opt-desc">{{ wh.warehouse_name }}</span>
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.rwk-section-card { display: flex; flex-direction: column; gap: 0.85rem; padding: 0.9rem; border-radius: 0.6rem; background: var(--bg-color, #f8fafc); border: 1px solid var(--border-color, #e2e8f0); }
[data-theme="dark"] .rwk-section-card { background: rgba(255, 255, 255, 0.03); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.rwk-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; }
@media (max-width: 600px) { .rwk-grid-2 { grid-template-columns: 1fr; } }
.rwk-field { display: flex; flex-direction: column; gap: 0.3rem; min-width: 0; }
.rwk-label { font-size: 0.78rem; font-weight: 700; color: var(--text-color, #0f172a); }
.rwk-req { color: #ef4444; }
.rwk-ac-wrap { position: relative; width: 100%; }
.rwk-input-box { position: relative; display: flex; align-items: center; width: 100%; }
.rwk-input { width: 100%; height: 36px; padding: 0 0.7rem; font-size: 0.84rem; border-radius: 0.48rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); box-sizing: border-box; outline: none; }
[data-theme="dark"] .rwk-input { background: #14181d; border-color: rgba(255, 255, 255, 0.16); color: #f8fafc; }
.rwk-input:focus { border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.18); }
.rwk-input.has-clear { padding-right: 1.9rem; }
.rwk-clear-btn { position: absolute; right: 0.4rem; background: none; border: none; font-size: 1.05rem; color: var(--text-muted, #64748b); cursor: pointer; }
.rwk-dropdown { position: absolute; left: 0; right: 0; top: calc(100% + 4px); z-index: 40; max-height: 210px; overflow-y: auto; border-radius: 0.5rem; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1); box-shadow: 0 12px 28px rgba(15, 23, 42, 0.18); }
[data-theme="dark"] .rwk-dropdown { background: #1e242c; border-color: rgba(255, 255, 255, 0.16); }
.rwk-dd-status { padding: 0.6rem 0.8rem; font-size: 0.78rem; color: var(--text-muted, #64748b); }
.rwk-dd-item { width: 100%; display: flex; flex-direction: column; align-items: flex-start; gap: 0.1rem; padding: 0.5rem 0.8rem; border: none; border-bottom: 1px solid var(--border-color, #e2e8f0); background: transparent; color: var(--text-color, #0f172a); text-align: left; cursor: pointer; }
.rwk-dd-item:hover { background: rgba(37, 99, 235, 0.1); }
.rwk-opt-val { font-size: 0.82rem; font-weight: 700; color: #2563eb; }
[data-theme="dark"] .rwk-opt-val { color: #60a5fa; }
.rwk-opt-desc { font-size: 0.72rem; color: var(--text-muted, #64748b); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rwk-qty-box { display: flex; align-items: center; gap: 0.45rem; }
.rwk-qty-num { font-weight: 700; min-width: 0; flex: 1; }
.rwk-uom { padding: 0.35rem 0.65rem; border-radius: 0.42rem; font-size: 0.75rem; font-weight: 700; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1); color: var(--text-muted, #64748b); white-space: nowrap; }
.rwk-meta-line { display: flex; flex-wrap: wrap; align-items: center; gap: 0.35rem; font-size: 0.74rem; }
.rwk-muted { color: var(--text-muted, #64748b); }
.rwk-stock-pill-row { display: flex; flex-wrap: wrap; gap: 0.35rem; margin-top: 0.1rem; }
.rwk-stock-pill { font-size: 0.72rem; font-weight: 700; padding: 0.14rem 0.5rem; border-radius: 9999px; }
.pill-neutral { background: var(--card-bg, #f1f5f9); color: var(--text-muted, #64748b); }
.pill-ok { background: #dcfce7; color: #15803d; }
.pill-warn { background: #fef2f2; color: #b91c1c; border: 1px solid #fecaca; }
[data-theme="dark"] .pill-ok { background: rgba(34, 197, 94, 0.2); color: #4ade80; }
[data-theme="dark"] .pill-warn { background: rgba(239, 68, 68, 0.18); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
</style>
