<script setup lang="ts">
import { ref, watch, onUnmounted } from "vue";
import type { ActiveParentWorkOrderOption } from "../../types";
import { callFrappe, formatQtyDisplay } from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  company: string;
  parentWorkOrder: string;
  parentWorkOrderQty: number | null;
  itemCode: string;
  itemName: string;
  stockUom: string;
  qty: number;
  disabled: boolean;
}>();

const emit = defineEmits<{
  (e: "select-parent-wo", wo: ActiveParentWorkOrderOption): void;
  (e: "clear-parent-wo"): void;
  (e: "update:qty", val: number): void;
}>();

const dropdownOpen = ref(false);
const searching = ref(false);
const parentQuery = ref(props.parentWorkOrder);
const parentResults = ref<ActiveParentWorkOrderOption[]>([]);
let timer: ReturnType<typeof setTimeout> | null = null;
let parentSearchReqId = 0;
let skipNextEmptyPropSync = false;

watch(
  () => props.parentWorkOrder,
  (val) => {
    if (val) {
      skipNextEmptyPropSync = false;
      parentQuery.value = val;
    } else if (skipNextEmptyPropSync) {
      skipNextEmptyPropSync = false;
    } else {
      parentQuery.value = "";
    }
  }
);

async function runSearch(txt: string) {
  const reqId = ++parentSearchReqId;
  searching.value = true;
  try {
    const res = await callFrappe<ActiveParentWorkOrderOption[]>(
      "erpnextkta.kta_shopfloor.api.search_active_parent_work_orders",
      {
        query: txt || "",
        company: props.company || undefined,
        limit: 20,
      }
    );
    if (reqId !== parentSearchReqId) return;
    parentResults.value = Array.isArray(res) ? res : [];
  } catch (err) {
    if (reqId !== parentSearchReqId) return;
    console.error("search_active_parent_work_orders error:", err);
    parentResults.value = [];
  } finally {
    if (reqId === parentSearchReqId) searching.value = false;
  }
}

function triggerSearch(txt: string, immediate = false) {
  dropdownOpen.value = true;
  if (timer) clearTimeout(timer);
  ++parentSearchReqId;
  if (immediate) runSearch(txt);
  else timer = setTimeout(() => runSearch(txt), 200);
}

function onParentInput() {
  if (props.parentWorkOrder && parentQuery.value.trim() !== props.parentWorkOrder) {
    skipNextEmptyPropSync = true;
    emit("clear-parent-wo");
  }
  triggerSearch(parentQuery.value);
}

function selectParentOption(wo: ActiveParentWorkOrderOption) {
  ++parentSearchReqId;
  if (timer) clearTimeout(timer);
  searching.value = false;
  skipNextEmptyPropSync = false;
  parentQuery.value = wo.name;
  dropdownOpen.value = false;
  emit("select-parent-wo", wo);
}

function clearParentInput() {
  ++parentSearchReqId;
  if (timer) clearTimeout(timer);
  searching.value = false;
  skipNextEmptyPropSync = false;
  parentQuery.value = "";
  parentResults.value = [];
  dropdownOpen.value = false;
  emit("clear-parent-wo");
}

function handleBlur() {
  setTimeout(() => {
    dropdownOpen.value = false;
  }, 150);
}

function onQtyInput(e: Event) {
  emit("update:qty", Number((e.target as HTMLInputElement | null)?.value || 0));
}

onUnmounted(() => {
  if (timer) clearTimeout(timer);
});
</script>

<template>
  <section class="rwk-section-card">
    <div class="rwk-grid-2">
      <div class="rwk-field">
        <label for="rwk-parent-wo" class="rwk-label">
          {{ __("Ana İş Emri") }} <span class="rwk-req">*</span>
        </label>
        <div class="rwk-ac-wrap">
          <div class="rwk-input-box">
            <input
              id="rwk-parent-wo"
              v-model="parentQuery"
              type="text"
              class="rwk-input has-clear"
              :placeholder="__('Aktif standart İş Emri arayın...')"
              autocomplete="off"
              :disabled="disabled"
              @focus="triggerSearch(parentQuery, true)"
              @input="onParentInput"
              @blur="handleBlur"
            />
            <button
              v-if="parentQuery && !disabled"
              type="button"
              class="rwk-clear-btn"
              :title="__('Temizle')"
              @mousedown.prevent="clearParentInput"
            >
              ×
            </button>
          </div>
          <div v-if="dropdownOpen" class="rwk-dropdown">
            <div v-if="searching" class="rwk-dd-status">{{ __("Aranıyor...") }}</div>
            <div v-else-if="parentResults.length === 0" class="rwk-dd-status">
              {{ __("Uygun aktif İş Emri bulunamadı") }}
            </div>
            <button
              v-for="wo in parentResults"
              v-else
              :key="wo.name"
              type="button"
              class="rwk-dd-item"
              @mousedown.prevent="selectParentOption(wo)"
            >
              <span class="rwk-opt-val">{{ wo.name }} ({{ __(wo.status) }})</span>
              <span class="rwk-opt-desc">
                {{ wo.production_item }}{{ wo.item_name ? ` — ${wo.item_name}` : "" }} •
                {{ formatQtyDisplay(wo.produced_qty) }} / {{ formatQtyDisplay(wo.qty) }}
              </span>
            </button>
          </div>
        </div>
        <div v-if="parentWorkOrder && itemCode" class="rwk-meta-line">
          <span class="rwk-item-tag">{{ itemCode }}</span>
          <span v-if="itemName" class="rwk-muted">{{ itemName }}</span>
        </div>
      </div>

      <div class="rwk-field">
        <label for="rwk-wip-qty" class="rwk-label">
          {{ __("Miktar") }} <span class="rwk-req">*</span>
        </label>
        <div class="rwk-qty-box">
          <input
            id="rwk-wip-qty"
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
        <div v-if="parentWorkOrderQty" class="rwk-meta-line">
          <span class="rwk-muted">
            {{ __("Ana İş Emri Miktarı") }}: {{ formatQtyDisplay(parentWorkOrderQty) }}
            {{ stockUom }}
          </span>
        </div>
      </div>
    </div>

    <div class="rwk-wip-notice" role="note">
      <span aria-hidden="true">ℹ️</span>
      <span>
        {{
          __(
            "Yarımamul (WIP) Rework: Mamul stok girişi yapılmaz; yalnızca ek tüketim ve işçilik kaydedilir."
          )
        }}
      </span>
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
.rwk-item-tag { padding: 0.1rem 0.42rem; border-radius: 0.32rem; font-weight: 700; background: rgba(37, 99, 235, 0.12); color: #2563eb; }
[data-theme="dark"] .rwk-item-tag { color: #60a5fa; }
.rwk-wip-notice { display: flex; align-items: flex-start; gap: 0.5rem; padding: 0.65rem 0.85rem; border-radius: 0.5rem; font-size: 0.78rem; font-weight: 600; background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; }
[data-theme="dark"] .rwk-wip-notice { background: rgba(59, 130, 246, 0.15); border-color: rgba(96, 165, 250, 0.32); color: #93c5fd; }
</style>
