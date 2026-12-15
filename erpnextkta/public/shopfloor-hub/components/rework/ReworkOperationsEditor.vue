<script setup lang="ts">
import { ref, onUnmounted } from "vue";
import type { ReworkOperationInput } from "../../types";
import {
  callFrappe,
  searchDocLink,
  type EditableReworkOperation,
  type LinkSearchOption,
} from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  operations: EditableReworkOperation[];
  bomOperations: ReworkOperationInput[];
  disabled: boolean;
}>();

const emit = defineEmits<{
  (e: "add-bom-op", op: ReworkOperationInput): void;
  (e: "add-custom-op"): void;
  (e: "remove-op", id: string): void;
  (e: "update-op", id: string, patch: Partial<EditableReworkOperation>): void;
}>();

type ActiveOpDd = { id: string; field: "operation" | "workstation" } | null;

const activeDd = ref<ActiveOpDd>(null);
const searching = ref(false);
const options = ref<LinkSearchOption[]>([]);
let timer: ReturnType<typeof setTimeout> | null = null;
let searchReqId = 0;

function isOpAdded(opName: string): boolean {
  return props.operations.some((row) => row.operation.trim() === opName);
}

async function runSearch(id: string, field: "operation" | "workstation", txt: string) {
  const reqId = ++searchReqId;
  searching.value = true;
  try {
    const doctype = field === "operation" ? "Operation" : "Workstation";
    const rows = await searchDocLink(doctype, txt, {}, 15);
    if (reqId !== searchReqId) return;
    options.value = rows;
  } catch (err) {
    if (reqId !== searchReqId) return;
    console.error(`search ${field} error:`, err);
    options.value = [];
  } finally {
    if (
      reqId === searchReqId &&
      activeDd.value?.id === id &&
      activeDd.value?.field === field
    ) {
      searching.value = false;
    }
  }
}

function triggerSearch(
  id: string,
  field: "operation" | "workstation",
  txt: string,
  immediate = false
) {
  activeDd.value = { id, field };
  if (timer) clearTimeout(timer);
  searchReqId++;
  if (immediate) runSearch(id, field, txt);
  else timer = setTimeout(() => runSearch(id, field, txt), 200);
}

async function selectOption(
  id: string,
  field: "operation" | "workstation",
  opt: LinkSearchOption
) {
  activeDd.value = null;
  if (timer) clearTimeout(timer);
  searchReqId++;
  if (field === "workstation") {
    emit("update-op", id, { workstation: opt.value });
    return;
  }
  emit("update-op", id, { operation: opt.value });
  try {
    const meta = await callFrappe<{ workstation?: string }>(
      "frappe.client.get_value",
      {
        doctype: "Operation",
        filters: { name: opt.value },
        fieldname: ["workstation"],
      }
    );
    const currentRow = props.operations.find((row) => row.id === id);
    if (!currentRow || currentRow.operation !== opt.value) return;
    if (meta?.workstation) {
      emit("update-op", id, { workstation: meta.workstation });
    }
  } catch {
    /* keep existing workstation */
  }
}

function handleBlur(id: string, field: "operation" | "workstation") {
  setTimeout(() => {
    if (activeDd.value?.id === id && activeDd.value?.field === field) {
      activeDd.value = null;
    }
  }, 150);
}

function inputVal(e: Event): string {
  return (e.target as HTMLInputElement | null)?.value || "";
}

function onOpFieldInput(id: string, field: "operation" | "workstation", e: Event) {
  const val = inputVal(e);
  emit("update-op", id, field === "operation" ? { operation: val } : { workstation: val });
  triggerSearch(id, field, val);
}

function onTimeInput(id: string, e: Event) {
  emit("update-op", id, { time_in_mins: Number(inputVal(e)) });
}

onUnmounted(() => {
  if (timer) clearTimeout(timer);
});
</script>

<template>
  <section class="rwk-ops-card">
    <div class="rwk-ops-head">
      <div>
        <h3 class="rwk-ops-title">
          {{ __("Operasyonlar") }} <span class="rwk-req">*</span>
        </h3>
        <p class="rwk-ops-sub">
          {{ __("Varsayılan REWORK operasyonu düzenlenebilir veya BOM operasyonu eklenebilir.") }}
        </p>
      </div>
      <button
        type="button"
        class="rwk-btn-add"
        :disabled="disabled"
        @click="emit('add-custom-op')"
      >
        + {{ __("Operasyon Ekle") }}
      </button>
    </div>

    <div v-if="bomOperations.length > 0" class="rwk-bom-chips">
      <span class="rwk-bom-label">{{ __("BOM Operasyonları") }}:</span>
      <button
        v-for="bomOp in bomOperations"
        :key="bomOp.operation"
        type="button"
        class="rwk-bom-chip"
        :class="{ added: isOpAdded(bomOp.operation) }"
        :disabled="disabled || isOpAdded(bomOp.operation)"
        @click="emit('add-bom-op', bomOp)"
      >
        <span>{{ isOpAdded(bomOp.operation) ? "✓" : "+" }}</span>
        <span>{{ __(bomOp.operation) }}</span>
        <span v-if="bomOp.time_in_mins" class="chip-mins">({{ __("{0} dk", [bomOp.time_in_mins]) }})</span>
      </button>
    </div>

    <div class="rwk-ops-list">
      <div v-for="op in operations" :key="op.id" class="rwk-op-row">
        <div class="rwk-op-col rwk-col-op">
          <label class="rwk-mini-lbl">{{ __("Operasyon") }}</label>
          <div class="rwk-ac-wrap">
            <input
              :value="op.operation"
              type="text"
              class="rwk-input"
              :placeholder="__('Operasyon')"
              :disabled="disabled"
              @focus="triggerSearch(op.id, 'operation', op.operation, true)"
              @input="onOpFieldInput(op.id, 'operation', $event)"
              @blur="handleBlur(op.id, 'operation')"
            />
            <div
              v-if="activeDd?.id === op.id && activeDd?.field === 'operation'"
              class="rwk-dropdown"
            >
              <div v-if="searching" class="rwk-dd-status">{{ __("Aranıyor...") }}</div>
              <div v-else-if="options.length === 0" class="rwk-dd-status">
                {{ __("Sonuç bulunamadı") }}
              </div>
              <button
                v-for="opt in options"
                v-else
                :key="opt.value"
                type="button"
                class="rwk-dd-item"
                @mousedown.prevent="selectOption(op.id, 'operation', opt)"
              >
                <span class="rwk-opt-val">{{ opt.value }}</span>
                <span v-if="opt.description" class="rwk-opt-desc">{{ opt.description }}</span>
              </button>
            </div>
          </div>
        </div>

        <div class="rwk-op-col rwk-col-ws">
          <label class="rwk-mini-lbl">{{ __("İş İstasyonu") }}</label>
          <div class="rwk-ac-wrap">
            <input
              :value="op.workstation"
              type="text"
              class="rwk-input"
              :placeholder="__('İş İstasyonu')"
              :disabled="disabled"
              @focus="triggerSearch(op.id, 'workstation', op.workstation || '', true)"
              @input="onOpFieldInput(op.id, 'workstation', $event)"
              @blur="handleBlur(op.id, 'workstation')"
            />
            <div
              v-if="activeDd?.id === op.id && activeDd?.field === 'workstation'"
              class="rwk-dropdown"
            >
              <div v-if="searching" class="rwk-dd-status">{{ __("Aranıyor...") }}</div>
              <div v-else-if="options.length === 0" class="rwk-dd-status">
                {{ __("Sonuç bulunamadı") }}
              </div>
              <button
                v-for="opt in options"
                v-else
                :key="opt.value"
                type="button"
                class="rwk-dd-item"
                @mousedown.prevent="selectOption(op.id, 'workstation', opt)"
              >
                <span class="rwk-opt-val">{{ opt.value }}</span>
                <span v-if="opt.description" class="rwk-opt-desc">{{ opt.description }}</span>
              </button>
            </div>
          </div>
        </div>

        <div class="rwk-op-col rwk-col-mins">
          <label class="rwk-mini-lbl">{{ __("Süre (dk)") }}</label>
          <input
            :value="op.time_in_mins"
            type="number"
            min="0.1"
            step="any"
            class="rwk-input"
            :disabled="disabled"
            @input="onTimeInput(op.id, $event)"
          />
        </div>

        <div class="rwk-op-del-wrap">
          <button
            type="button"
            class="rwk-btn-del"
            :title="__('Satırı Sil')"
            :disabled="disabled || operations.length <= 1"
            @click="emit('remove-op', op.id)"
          >
            ×
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped>
.rwk-ops-card {
  display: flex; flex-direction: column; gap: 0.7rem; padding: 0.9rem;
  border-radius: 0.6rem; background: var(--bg-color, #f8fafc);
  border: 1px solid var(--border-color, #e2e8f0);
}
[data-theme="dark"] .rwk-ops-card {
  background: rgba(255, 255, 255, 0.03);
  border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12));
}
.rwk-ops-head { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 0.5rem; }
.rwk-ops-title { margin: 0; font-size: 0.84rem; font-weight: 800; color: var(--text-color, #0f172a); }
.rwk-req { color: #ef4444; }
.rwk-ops-sub { margin: 0.12rem 0 0; font-size: 0.72rem; color: var(--text-muted, #64748b); }
.rwk-btn-add {
  padding: 0.34rem 0.68rem; border-radius: 0.42rem; font-size: 0.75rem; font-weight: 700;
  border: 1px solid rgba(37, 99, 235, 0.3); background: rgba(37, 99, 235, 0.08);
  color: #2563eb; cursor: pointer; white-space: nowrap;
}
[data-theme="dark"] .rwk-btn-add { color: #93c5fd; border-color: rgba(96, 165, 250, 0.35); }
.rwk-btn-add:disabled { opacity: 0.5; cursor: not-allowed; }
.rwk-bom-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 0.35rem; }
.rwk-bom-label { font-size: 0.72rem; font-weight: 700; color: var(--text-muted, #64748b); }
.rwk-bom-chip {
  display: inline-flex; align-items: center; gap: 0.25rem;
  padding: 0.2rem 0.55rem; border-radius: 9999px; font-size: 0.72rem; font-weight: 700;
  border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff);
  color: var(--text-color, #0f172a); cursor: pointer;
}
[data-theme="dark"] .rwk-bom-chip { background: #14181d; border-color: rgba(255, 255, 255, 0.16); color: #f8fafc; }
.rwk-bom-chip.added {
  background: rgba(22, 163, 74, 0.12); border-color: rgba(22, 163, 74, 0.35);
  color: #15803d; cursor: default;
}
[data-theme="dark"] .rwk-bom-chip.added { color: #4ade80; }
.chip-mins { opacity: 0.75; font-weight: 600; }
.rwk-ops-list { display: flex; flex-direction: column; gap: 0.55rem; }
.rwk-op-row {
  display: grid; grid-template-columns: 1.2fr 1.6fr 0.7fr auto; gap: 0.5rem; align-items: end;
  padding: 0.55rem; border-radius: 0.48rem; background: var(--card-bg, #ffffff);
  border: 1px solid var(--border-color, #e2e8f0);
}
[data-theme="dark"] .rwk-op-row { background: rgba(255, 255, 255, 0.02); border-color: rgba(255, 255, 255, 0.1); }
@media (max-width: 640px) {
  .rwk-op-row { grid-template-columns: 1fr; }
  .rwk-op-del-wrap { display: flex; justify-content: flex-end; }
}
.rwk-op-col { display: flex; flex-direction: column; gap: 0.2rem; min-width: 0; }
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
.rwk-btn-del {
  width: 32px; height: 34px; border-radius: 0.42rem; border: 1px solid #fecaca;
  background: #fef2f2; color: #dc2626; font-size: 1rem; font-weight: 700; cursor: pointer;
}
[data-theme="dark"] .rwk-btn-del {
  background: rgba(239, 68, 68, 0.15); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5;
}
.rwk-btn-del:disabled { opacity: 0.4; cursor: not-allowed; }
</style>
