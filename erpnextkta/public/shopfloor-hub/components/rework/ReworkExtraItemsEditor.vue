<script setup lang="ts">
import { ref, onUnmounted } from "vue";
import type { ReworkWarehouseOption } from "../../types";
import {
  callFrappe,
  searchDocLink,
  type EditableReworkExtraItem,
  type EditableReworkOperation,
  type LinkSearchOption,
} from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  extraItems: EditableReworkExtraItem[];
  operations: EditableReworkOperation[];
  warehouses: ReworkWarehouseOption[];
  disabled: boolean;
}>();

const emit = defineEmits<{
  (e: "add-item"): void;
  (e: "remove-item", id: string): void;
  (e: "update-item", id: string, patch: Partial<EditableReworkExtraItem>): void;
}>();

type ActiveDd = { id: string; field: "item" | "warehouse" } | null;

const activeDd = ref<ActiveDd>(null);
const searching = ref(false);
const itemResults = ref<LinkSearchOption[]>([]);
let timer: ReturnType<typeof setTimeout> | null = null;
let itemSearchReqId = 0;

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

async function runItemSearch(id: string, txt: string) {
  const reqId = ++itemSearchReqId;
  searching.value = true;
  try {
    const rows = await searchDocLink(
      "Item",
      txt,
      { disabled: 0, has_variants: 0 },
      15
    );
    if (reqId !== itemSearchReqId) return;
    itemResults.value = rows;
  } catch (err) {
    if (reqId !== itemSearchReqId) return;
    console.error("extra item search error:", err);
    itemResults.value = [];
  } finally {
    if (
      reqId === itemSearchReqId &&
      activeDd.value?.id === id &&
      activeDd.value?.field === "item"
    ) {
      searching.value = false;
    }
  }
}

function triggerItemSearch(id: string, txt: string, immediate = false) {
  activeDd.value = { id, field: "item" };
  if (timer) clearTimeout(timer);
  itemSearchReqId++;
  if (immediate) runItemSearch(id, txt);
  else timer = setTimeout(() => runItemSearch(id, txt), 200);
}

async function selectItem(id: string, opt: LinkSearchOption) {
  activeDd.value = null;
  if (timer) clearTimeout(timer);
  itemSearchReqId++;
  emit("update-item", id, {
    item_code: opt.value,
    item_name: opt.label || opt.description || "",
    stock_uom: "",
  });
  try {
    const meta = await callFrappe<{ item_name?: string; stock_uom?: string }>(
      "frappe.client.get_value",
      {
        doctype: "Item",
        filters: { name: opt.value },
        fieldname: ["item_name", "stock_uom"],
      }
    );
    const currentRow = props.extraItems.find((row) => row.id === id);
    if (!currentRow || currentRow.item_code !== opt.value) return;
    if (meta) {
      emit("update-item", id, {
        item_name: meta.item_name || opt.label || opt.description || "",
        stock_uom: meta.stock_uom || "",
      });
    }
  } catch {
    /* keep initial option metadata */
  }
}

function handleBlur(id: string, field: "item" | "warehouse") {
  setTimeout(() => {
    if (activeDd.value?.id === id && activeDd.value?.field === field) {
      activeDd.value = null;
    }
  }, 150);
}

function inputVal(e: Event): string {
  return (e.target as HTMLInputElement | null)?.value || "";
}

function onItemCodeInput(id: string, e: Event) {
  const val = inputVal(e);
  emit("update-item", id, { item_code: val, item_name: "", stock_uom: "" });
  triggerItemSearch(id, val);
}

function onQtyInput(id: string, e: Event) {
  emit("update-item", id, { qty: Number(inputVal(e)) });
}

function onWarehouseInput(id: string, e: Event) {
  activeDd.value = { id, field: "warehouse" };
  emit("update-item", id, { source_warehouse: inputVal(e) });
}

function selectWarehouse(id: string, warehouse: string) {
  activeDd.value = null;
  emit("update-item", id, { source_warehouse: warehouse });
}

function onOperationChange(id: string, e: Event) {
  emit("update-item", id, {
    operation: (e.target as HTMLSelectElement | null)?.value || "",
  });
}

onUnmounted(() => {
  if (timer) clearTimeout(timer);
});
</script>

<template>
  <section class="rwk-items-card">
    <div class="rwk-items-head">
      <div>
        <h3 class="rwk-items-title">
          {{ __("İlave Kullanılacak Hammaddeler") }}
          <span class="rwk-opt-tag">{{ __("Opsiyonel") }}</span>
        </h3>
        <p class="rwk-items-sub">
          {{ __("Boş bırakılırsa yalnızca işçilik / yeniden işlem kaydı oluşturulur.") }}
        </p>
      </div>
      <button
        type="button"
        class="rwk-btn-add"
        :disabled="disabled"
        @click="emit('add-item')"
      >
        + {{ __("Hammadde Ekle") }}
      </button>
    </div>

    <div v-if="extraItems.length === 0" class="rwk-items-empty">
      {{ __("Ek hammadde satırı yok (yalnızca işçilikli rework).") }}
    </div>

    <div v-else class="rwk-items-list">
      <div v-for="row in extraItems" :key="row.id" class="rwk-item-row">
        <div class="rwk-col">
          <label class="rwk-mini-lbl">{{ __("Hammadde") }} *</label>
          <div class="rwk-ac-wrap">
            <input
              :value="row.item_code"
              type="text"
              class="rwk-input"
              :placeholder="__('Hammadde kodu veya adı...')"
              autocomplete="off"
              :disabled="disabled"
              @focus="triggerItemSearch(row.id, row.item_code, true)"
              @input="onItemCodeInput(row.id, $event)"
              @blur="handleBlur(row.id, 'item')"
            />
            <div
              v-if="activeDd?.id === row.id && activeDd?.field === 'item'"
              class="rwk-dropdown"
            >
              <div v-if="searching" class="rwk-dd-status">{{ __("Aranıyor...") }}</div>
              <div v-else-if="itemResults.length === 0" class="rwk-dd-status">
                {{ __("Eşleşen hammadde bulunamadı") }}
              </div>
              <button
                v-for="opt in itemResults"
                v-else
                :key="opt.value"
                type="button"
                class="rwk-dd-item"
                @mousedown.prevent="selectItem(row.id, opt)"
              >
                <span class="rwk-opt-val">{{ opt.value }}</span>
                <span v-if="opt.label || opt.description" class="rwk-opt-desc">
                  {{ opt.label || opt.description }}
                </span>
              </button>
            </div>
          </div>
          <span v-if="row.item_name" class="rwk-item-name" :title="row.item_name">
            {{ row.item_name }}
          </span>
        </div>

        <div class="rwk-col">
          <label class="rwk-mini-lbl">
            {{ __("Miktar") }} * {{ row.stock_uom ? `(${row.stock_uom})` : "" }}
          </label>
          <input
            :value="row.qty"
            type="number"
            min="0.001"
            step="any"
            class="rwk-input"
            :disabled="disabled"
            @input="onQtyInput(row.id, $event)"
          />
        </div>

        <div class="rwk-col">
          <label class="rwk-mini-lbl">{{ __("Kaynak Depo") }} *</label>
          <div class="rwk-ac-wrap">
            <input
              :value="row.source_warehouse"
              type="text"
              class="rwk-input"
              :placeholder="__('Depo seçin...')"
              autocomplete="off"
              :disabled="disabled"
              @focus="activeDd = { id: row.id, field: 'warehouse' }"
              @input="onWarehouseInput(row.id, $event)"
              @blur="handleBlur(row.id, 'warehouse')"
            />
            <div
              v-if="
                activeDd?.id === row.id &&
                activeDd?.field === 'warehouse' &&
                filterWarehouses(row.source_warehouse).length > 0
              "
              class="rwk-dropdown"
            >
              <button
                v-for="wh in filterWarehouses(row.source_warehouse)"
                :key="wh.name"
                type="button"
                class="rwk-dd-item"
                @mousedown.prevent="selectWarehouse(row.id, wh.name)"
              >
                <span class="rwk-opt-val">{{ wh.name }}</span>
                <span v-if="wh.warehouse_name" class="rwk-opt-desc">
                  {{ wh.warehouse_name }}
                </span>
              </button>
            </div>
          </div>
        </div>

        <div class="rwk-col">
          <label class="rwk-mini-lbl">{{ __("Operasyon") }}</label>
          <select
            :value="row.operation"
            class="rwk-input"
            :disabled="disabled"
            @change="onOperationChange(row.id, $event)"
          >
            <option
              v-for="op in operations"
              :key="op.id"
              :value="op.operation"
            >
              {{ __(op.operation) }}
            </option>
          </select>
        </div>

        <div class="rwk-del-wrap">
          <button
            type="button"
            class="rwk-btn-del"
            :title="__('Satırı Sil')"
            :disabled="disabled"
            @click="emit('remove-item', row.id)"
          >
            ×
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.rwk-items-card {
  display: flex; flex-direction: column; gap: 0.7rem; padding: 0.9rem;
  border-radius: 0.6rem; background: var(--bg-color, #f8fafc);
  border: 1px solid var(--border-color, #e2e8f0);
}
[data-theme="dark"] .rwk-items-card {
  background: rgba(255, 255, 255, 0.03);
  border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12));
}
.rwk-items-head { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 0.5rem; }
.rwk-items-title { margin: 0; font-size: 0.84rem; font-weight: 800; color: var(--text-color, #0f172a); display: flex; align-items: center; gap: 0.4rem; flex-wrap: wrap; }
.rwk-opt-tag {
  font-size: 0.68rem; font-weight: 700; padding: 0.1rem 0.45rem; border-radius: 9999px;
  background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1);
  color: var(--text-muted, #64748b);
}
.rwk-items-sub { margin: 0.12rem 0 0; font-size: 0.72rem; color: var(--text-muted, #64748b); }
.rwk-btn-add {
  padding: 0.34rem 0.68rem; border-radius: 0.42rem; font-size: 0.75rem; font-weight: 700;
  border: 1px solid rgba(37, 99, 235, 0.3); background: rgba(37, 99, 235, 0.08);
  color: #2563eb; cursor: pointer; white-space: nowrap;
}
[data-theme="dark"] .rwk-btn-add { color: #93c5fd; border-color: rgba(96, 165, 250, 0.35); }
.rwk-btn-add:disabled { opacity: 0.5; cursor: not-allowed; }
.rwk-items-empty {
  padding: 0.65rem 0.75rem; border-radius: 0.45rem; font-size: 0.76rem;
  color: var(--text-muted, #64748b); border: 1px dashed var(--border-color, #cbd5e1);
  text-align: center;
}
.rwk-items-list { display: flex; flex-direction: column; gap: 0.55rem; }
.rwk-item-row {
  display: grid; grid-template-columns: 1.5fr 0.7fr 1.3fr 1fr auto; gap: 0.5rem; align-items: start;
  padding: 0.55rem; border-radius: 0.48rem; background: var(--card-bg, #ffffff);
  border: 1px solid var(--border-color, #e2e8f0);
}
[data-theme="dark"] .rwk-item-row { background: rgba(255, 255, 255, 0.02); border-color: rgba(255, 255, 255, 0.1); }
@media (max-width: 680px) {
  .rwk-item-row { grid-template-columns: 1fr; }
  .rwk-del-wrap { display: flex; justify-content: flex-end; }
}
.rwk-col { display: flex; flex-direction: column; gap: 0.2rem; min-width: 0; }
.rwk-mini-lbl { font-size: 0.68rem; font-weight: 700; color: var(--text-muted, #64748b); }
.rwk-ac-wrap { position: relative; }
.rwk-input {
  width: 100%; height: 34px; padding: 0 0.6rem; font-size: 0.8rem;
  border-radius: 0.42rem; border: 1px solid var(--border-color, #cbd5e1);
  background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a);
  box-sizing: border-box; outline: none;
}
[data-theme="dark"] .rwk-input {
  background: #14181d; border-color: rgba(255, 255, 255, 0.16); color: #f8fafc;
}
.rwk-input:focus { border-color: #2563eb; }
.rwk-item-name {
  font-size: 0.7rem; color: var(--text-muted, #64748b);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.rwk-dropdown {
  position: absolute; left: 0; right: 0; top: calc(100% + 3px); z-index: 40;
  max-height: 180px; overflow-y: auto; border-radius: 0.45rem;
  background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1);
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.18);
}
[data-theme="dark"] .rwk-dropdown { background: #1e242c; border-color: rgba(255, 255, 255, 0.16); }
.rwk-dd-status { padding: 0.5rem 0.7rem; font-size: 0.75rem; color: var(--text-muted, #64748b); }
.rwk-dd-item {
  width: 100%; display: flex; flex-direction: column; align-items: flex-start;
  padding: 0.45rem 0.7rem; border: none; border-bottom: 1px solid var(--border-color, #e2e8f0);
  background: transparent; color: var(--text-color, #0f172a); text-align: left; cursor: pointer;
}
.rwk-dd-item:hover { background: rgba(37, 99, 235, 0.1); }
.rwk-opt-val { font-size: 0.78rem; font-weight: 700; color: #2563eb; }
[data-theme="dark"] .rwk-opt-val { color: #60a5fa; }
.rwk-opt-desc { font-size: 0.7rem; color: var(--text-muted, #64748b); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rwk-del-wrap { padding-top: 1.15rem; }
@media (max-width: 680px) { .rwk-del-wrap { padding-top: 0; } }
.rwk-btn-del {
  width: 32px; height: 34px; border-radius: 0.42rem; border: 1px solid #fecaca;
  background: #fef2f2; color: #dc2626; font-size: 1rem; font-weight: 700; cursor: pointer;
}
[data-theme="dark"] .rwk-btn-del {
  background: rgba(239, 68, 68, 0.15); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5;
}
</style>
