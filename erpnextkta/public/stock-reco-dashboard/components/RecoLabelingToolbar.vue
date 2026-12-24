<script setup lang="ts">
import { computed } from "vue";
import type { RecoLabelingSortMode } from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    searchQuery: string;
    sortMode: RecoLabelingSortMode;
    visibleCount: number;
    totalCount: number;
    disabled?: boolean;
  }>(),
  { disabled: false }
);

const emit = defineEmits<{
  (e: "update:searchQuery", value: string): void;
  (e: "update:sortMode", value: RecoLabelingSortMode): void;
}>();

const countText = computed(() =>
  props.visibleCount !== props.totalCount
    ? __("{0} / {1} satır gösteriliyor", [props.visibleCount, props.totalCount])
    : __("{0} satır", [props.totalCount])
);

function onSearchInput(event: Event) {
  emit("update:searchQuery", (event.target as HTMLInputElement | null)?.value || "");
}

function clearSearch() {
  emit("update:searchQuery", "");
}

function onSortChange(event: Event) {
  const target = event.target as HTMLSelectElement | null;
  if (target) emit("update:sortMode", target.value as RecoLabelingSortMode);
}
</script>

<template>
  <div class="rlt-bar">
    <div class="rlt-search-wrap">
      <input
        type="text"
        class="rlt-search-input"
        :value="searchQuery"
        :placeholder="__('Ürün Kodu, Adı veya Parti Ara...')"
        :aria-label="__('Ürün Kodu, Adı veya Parti Ara...')"
        :disabled="disabled"
        @input="onSearchInput"
      />
      <button
        v-if="searchQuery"
        type="button"
        class="rlt-clear-btn"
        :title="__('Temizle')"
        :aria-label="__('Temizle')"
        :disabled="disabled"
        @click="clearSearch"
      >
        ✕
      </button>
    </div>

    <div class="rlt-right">
      <label class="rlt-sort-group">
        <span class="rlt-sort-label">{{ __("Sıralama") }}</span>
        <select
          class="rlt-sort-select"
          :value="sortMode"
          :aria-label="__('Sıralama')"
          :disabled="disabled"
          @change="onSortChange"
        >
          <option value="original_item_order">{{ __("Orijinal Sıra (Ürün Kodu)") }}</option>
          <option value="doc_row_idx">{{ __("Belge Satır No (#)") }}</option>
          <option value="status_priority">{{ __("Durum Önceliği") }}</option>
        </select>
      </label>

      <span class="rlt-count">{{ countText }}</span>
    </div>
  </div>
</template>

<style scoped>
.rlt-bar { display: flex; align-items: center; justify-content: space-between; gap: 0.65rem; flex-wrap: wrap; padding: 0.65rem 0.9rem; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.65rem; min-width: 0; }
[data-theme="dark"] .rlt-bar { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.rlt-search-wrap { position: relative; display: flex; align-items: center; flex: 1 1 220px; min-width: 0; max-width: 380px; }
.rlt-search-input { width: 100%; min-width: 0; padding: 0.42rem 2rem 0.42rem 0.72rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-color, #0f172a); font-size: 0.82rem; }
.rlt-search-input:focus { outline: none; border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.15); }
[data-theme="dark"] .rlt-search-input { background: #14181d; border-color: rgba(255, 255, 255, 0.18); color: #f8fafc; }
.rlt-clear-btn { position: absolute; right: 0.35rem; border: none; background: transparent; color: var(--text-muted, #64748b); cursor: pointer; font-size: 0.82rem; font-weight: 700; padding: 0.15rem 0.35rem; border-radius: 0.3rem; }
.rlt-clear-btn:hover:not(:disabled) { color: var(--text-color, #0f172a); background: rgba(148, 163, 184, 0.2); }
[data-theme="dark"] .rlt-clear-btn:hover:not(:disabled) { color: #f8fafc; }
.rlt-right { display: flex; align-items: center; gap: 0.65rem; flex-wrap: wrap; min-width: 0; }
.rlt-sort-group { display: inline-flex; align-items: center; gap: 0.4rem; margin: 0; min-width: 0; max-width: 100%; }
.rlt-sort-label { font-size: 0.76rem; font-weight: 700; color: var(--text-muted, #64748b); white-space: nowrap; }
.rlt-sort-select { min-width: 0; max-width: 100%; padding: 0.38rem 0.6rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-color, #0f172a); font-size: 0.8rem; font-weight: 600; cursor: pointer; }
[data-theme="dark"] .rlt-sort-select { background: #14181d; border-color: rgba(255, 255, 255, 0.18); color: #f8fafc; }
.rlt-count { font-size: 0.76rem; font-weight: 700; color: var(--text-muted, #64748b); white-space: nowrap; font-variant-numeric: tabular-nums; }
@media (max-width: 520px) { .rlt-search-wrap { max-width: 100%; } .rlt-right { width: 100%; justify-content: space-between; } }
</style>
