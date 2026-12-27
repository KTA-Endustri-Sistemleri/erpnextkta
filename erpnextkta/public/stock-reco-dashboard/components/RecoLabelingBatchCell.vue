<script setup lang="ts">
import { computed } from "vue";
import type { StockRecoPreviewRow } from "../types";
import {
  canSplitSiblingBox,
  formatPreviewQty,
  isNonStandardRow,
  previewLabelTypeClass,
  previewStatusClass,
  type RowDraft,
} from "../utils/labelingHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  row: StockRecoPreviewRow;
  draft: RowDraft;
  submitting: boolean;
}>();

const emit = defineEmits<{
  (e: "update:convert-legacy", value: boolean): void;
  (e: "update:split-sibling-box", value: boolean): void;
}>();

const otherWarehousesTitle = computed(() => props.row.other_warehouses?.join(", ") || "");

function statusLabel(status: StockRecoPreviewRow["status"]): string {
  if (status === "valid") return __("Uyumlu");
  if (status === "qty_changed") return __("Miktar Değişti");
  if (status === "missing_label") return __("Etiket Eksik");
  return __("LEGACY / Partisiz");
}

function getLabelTypeDisplay(type: string | null | undefined): string {
  if (!type) return "";
  if (type === "İş Emri Etiketi") return `🏭 ${__("İş Emri")}`;
  if (type === "Depo Giriş Etiketi") return `📦 ${__("Depo")}`;
  return `🏷️ ${__(type)}`;
}

function onConvertLegacyChange(event: Event) {
  emit("update:convert-legacy", Boolean((event.target as HTMLInputElement | null)?.checked));
}

function onSiblingBoxChange(event: Event) {
  emit("update:split-sibling-box", Boolean((event.target as HTMLInputElement | null)?.checked));
}
</script>

<template>
  <div class="rlw-batch-col">
    <div class="rlw-batch-top">
      <span class="rlw-batch-code">{{ row.batch_no || __("Partisiz") }}</span>
      <span
        v-if="row.label_type"
        class="rlw-badge-type"
        :class="previewLabelTypeClass(row.label_type)"
        :title="row.label_type"
      >
        {{ getLabelTypeDisplay(row.label_type) }}
      </span>
      <span class="rlw-badge" :class="previewStatusClass(row.status)">
        {{ statusLabel(row.status) }}
      </span>
    </div>

    <span
      v-if="row.is_multi_warehouse"
      class="rlw-multi-wh-badge"
      :title="otherWarehousesTitle"
    >
      📍 {{ __("{0} lokasyon (Toplam: {1})", [row.warehouse_count || 2, formatPreviewQty(row.total_batch_qty)]) }}
    </span>

    <label v-if="isNonStandardRow(row)" class="rlw-legacy-toggle">
      <input
        :checked="draft.convertLegacy"
        type="checkbox"
        class="rlw-check-sm"
        :disabled="submitting"
        @change="onConvertLegacyChange"
      />
      <span>{{ __("Standart Koliye Çevir") }}</span>
    </label>

    <label v-if="canSplitSiblingBox(row)" class="rlw-sibling-toggle">
      <input
        :checked="draft.splitSiblingBox"
        type="checkbox"
        class="rlw-check-sm"
        :disabled="submitting"
        @change="onSiblingBoxChange"
      />
      <span>{{ __("Kardeş Koliye Ayır") }}</span>
    </label>
  </div>
</template>

<style scoped>
.rlw-batch-col { display: flex; flex-direction: column; gap: 0.22rem; min-width: 0; }
.rlw-batch-top { display: flex; align-items: center; gap: 0.4rem; flex-wrap: wrap; }
.rlw-batch-code { font-family: monospace; font-weight: 700; font-size: 0.8rem; overflow-wrap: anywhere; }
.rlw-badge { display: inline-flex; align-items: center; padding: 0.18rem 0.55rem; border-radius: 9999px; font-size: 0.72rem; font-weight: 700; white-space: nowrap; }
.st-valid { background: #dcfce7; color: #15803d; border: 1px solid #86efac; }
.st-changed { background: #fef3c7; color: #b45309; border: 1px solid #fde68a; }
.st-missing { background: #ffedd5; color: #c2410c; border: 1px solid #fdba74; }
.st-legacy { background: #fee2e2; color: #b91c1c; border: 1px solid #fca5a5; }
[data-theme="dark"] .st-valid { background: rgba(34, 197, 94, 0.2); color: #86efac; border-color: rgba(74, 222, 128, 0.35); }
[data-theme="dark"] .st-changed { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border-color: rgba(251, 191, 36, 0.35); }
[data-theme="dark"] .st-missing { background: rgba(249, 115, 22, 0.2); color: #fdba74; border-color: rgba(251, 146, 60, 0.35); }
[data-theme="dark"] .st-legacy { background: rgba(239, 68, 68, 0.2); color: #fca5a5; border-color: rgba(248, 113, 113, 0.35); }
.rlw-badge-type { display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.12rem 0.45rem; border-radius: 0.35rem; font-size: 0.7rem; font-weight: 700; white-space: nowrap; border: 1px solid var(--border-color, #cbd5e1); }
.rlw-badge-type.lt-work-order { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.rlw-badge-type.lt-warehouse { background: #f0fdf4; color: #166534; border-color: #bbf7d0; }
.rlw-badge-type.lt-default { background: var(--bg-color, #f1f5f9); color: var(--text-muted, #475569); }
[data-theme="dark"] .rlw-badge-type.lt-work-order { background: rgba(59, 130, 246, 0.18); color: #93c5fd; border-color: rgba(96, 165, 250, 0.35); }
[data-theme="dark"] .rlw-badge-type.lt-warehouse { background: rgba(34, 197, 94, 0.18); color: #86efac; border-color: rgba(74, 222, 128, 0.35); }
[data-theme="dark"] .rlw-badge-type.lt-default { background: rgba(255, 255, 255, 0.08); color: #cbd5e1; border-color: rgba(255, 255, 255, 0.16); }
.rlw-multi-wh-badge { display: inline-flex; align-items: center; align-self: flex-start; gap: 0.25rem; padding: 0.12rem 0.48rem; border-radius: 0.38rem; font-size: 0.7rem; font-weight: 700; max-width: 100%; overflow-wrap: anywhere; background: #e0f2fe; color: #0369a1; border: 1px solid #7dd3fc; cursor: help; }
[data-theme="dark"] .rlw-multi-wh-badge { background: rgba(14, 165, 233, 0.2); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.4); }
.rlw-legacy-toggle, .rlw-sibling-toggle { display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.73rem; font-weight: 700; cursor: pointer; margin: 0; }
.rlw-legacy-toggle { color: #b45309; }
[data-theme="dark"] .rlw-legacy-toggle { color: #fcd34d; }
.rlw-sibling-toggle { color: #0369a1; }
[data-theme="dark"] .rlw-sibling-toggle { color: #7dd3fc; }
.rlw-check-sm { accent-color: #2563eb; cursor: pointer; }
</style>
