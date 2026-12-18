<script setup lang="ts">
import type { PrintableBoxRow } from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

withDefaults(
  defineProps<{
    box: PrintableBoxRow;
    index: number;
    selected: boolean;
    showWarehouse: boolean;
    disabled?: boolean;
  }>(),
  { disabled: false },
);

const emit = defineEmits<{
  (e: "toggle"): void;
  (e: "reprint"): void;
}>();
</script>

<template>
  <div
    class="reprint-box-row"
    :class="{ 'is-selected': selected }"
    :data-testid="`reprint-box-row-${index}`"
  >
    <label class="box-check-wrap">
      <input
        type="checkbox"
        class="box-checkbox"
        :data-testid="`reprint-checkbox-${index}`"
        :checked="selected"
        :disabled="disabled"
        :aria-label="box.batch_no"
        @change="emit('toggle')"
      />
    </label>

    <div class="box-row-main">
      <div class="box-row-top">
        <strong class="box-batch-no">{{ box.batch_no }}</strong>
        <span class="label-type-badge">{{ __(box.label_type) }}</span>
        <span v-if="!box.has_label_record" class="new-record-badge">
          {{ __("Yeni Kayıt") }}
        </span>
      </div>
      <div class="box-item-line">
        <span>{{ box.item_code }}</span>
        <span v-if="box.item_name"> · {{ box.item_name }}</span>
      </div>
      <div class="box-meta-line">
        <span v-if="showWarehouse" class="meta-chip">{{ box.warehouse }}</span>
        <strong class="qty-chip">{{ box.qty }} {{ box.stock_uom || "" }}</strong>
        <span v-if="box.expiry_date" class="meta-chip">
          {{ __("SKT") }}: {{ box.expiry_date }}
        </span>
        <span v-if="box.print_count > 0" class="print-count-chip">
          {{ __("{0} kez basıldı", [box.print_count]) }}
        </span>
      </div>
    </div>

    <button
      type="button"
      class="pda-btn-outline reprint-single-btn"
      :data-testid="`reprint-single-btn-${index}`"
      :disabled="disabled"
      @click="emit('reprint')"
    >
      🖨️ {{ __("Bas") }}
    </button>
  </div>
</template>

<style scoped>
.reprint-box-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 10px;
  border-radius: 10px;
  background: var(--pda-surface-alt);
  border: 1.5px solid var(--border-color);
  transition: border-color 0.15s ease;
}
.reprint-box-row.is-selected {
  border-color: #0d9488;
  background: rgba(13, 148, 136, 0.08);
}
[data-theme="dark"] .reprint-box-row.is-selected {
  background: rgba(45, 212, 191, 0.12);
}
.box-check-wrap {
  flex: 0 0 42px;
  min-width: 42px;
  min-height: 42px;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  margin: 0;
}
.box-checkbox {
  width: 22px;
  height: 22px;
  accent-color: #0d9488;
  cursor: pointer;
}
.box-row-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.box-row-top,
.box-meta-line {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}
.box-batch-no {
  font-size: 0.92rem;
  word-break: break-word;
}
.label-type-badge,
.new-record-badge,
.print-count-chip {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 0.72rem;
  font-weight: 700;
  white-space: nowrap;
}
.label-type-badge {
  background: rgba(37, 99, 235, 0.12);
  color: var(--pda-primary);
}
.new-record-badge {
  background: rgba(217, 119, 6, 0.16);
  color: #b45309;
}
[data-theme="dark"] .new-record-badge {
  color: #fbbf24;
}
.print-count-chip {
  background: rgba(22, 163, 74, 0.14);
  color: var(--pda-success);
}
.box-item-line {
  font-size: 0.8rem;
  color: var(--text-muted);
  word-break: break-word;
}
.meta-chip {
  font-size: 0.76rem;
  color: var(--text-muted);
  word-break: break-word;
}
.qty-chip {
  font-size: 0.88rem;
  font-weight: 800;
  color: var(--pda-primary);
  white-space: nowrap;
}
.reprint-single-btn {
  flex-shrink: 0;
  min-height: 40px;
  padding: 6px 10px;
  font-size: 0.82rem;
  white-space: nowrap;
}
@media (max-width: 360px) {
  .reprint-box-row {
    padding: 8px;
    gap: 6px;
  }
  .reprint-single-btn {
    padding: 6px 8px;
    font-size: 0.78rem;
  }
}
</style>
