<script setup lang="ts">
import { computed } from "vue";
import type { RecoDocLabelHealthFilter, StockRecoListRow } from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  docs: StockRecoListRow[];
  selectedDocName: string | null;
  loading: boolean;
  statusFilter: string;
  labelHealthFilter: RecoDocLabelHealthFilter;
  search: string;
  bulkSelectedNames: string[];
  bulkPrinting: boolean;
}>();

const emit = defineEmits<{
  (e: "select-doc", docName: string): void;
  (e: "update:statusFilter", value: string): void;
  (e: "update:labelHealthFilter", value: RecoDocLabelHealthFilter): void;
  (e: "update:search", value: string): void;
  (e: "refresh"): void;
  (e: "toggle-bulk-select", docName: string): void;
  (e: "toggle-bulk-select-all", docNames: string[]): void;
  (e: "clear-bulk-selection"): void;
  (e: "bulk-print-drafts"): void;
}>();

const draftDocNames = computed(() =>
  props.docs.filter((d) => d.docstatus === 0).map((d) => d.name)
);

const bulkSelectedSet = computed(() => new Set(props.bulkSelectedNames));

const selectedDraftCount = computed(() =>
  draftDocNames.value.filter((name) => bulkSelectedSet.value.has(name)).length
);

const isAllDraftsSelected = computed(
  () => draftDocNames.value.length > 0 && selectedDraftCount.value === draftDocNames.value.length
);

const isSomeDraftsSelected = computed(
  () => selectedDraftCount.value > 0 && selectedDraftCount.value < draftDocNames.value.length
);

const selectedPositiveItemsTotal = computed(() =>
  props.docs
    .filter((d) => d.docstatus === 0 && bulkSelectedSet.value.has(d.name))
    .reduce((sum, d) => sum + (Number(d.positive_item_count) || 0), 0)
);

const statusPills = [
  { value: "all", label: "Tümü" },
  { value: "draft", label: "Taslak" },
  { value: "submitted", label: "Onaylı" },
];

function onSearchInput(event: Event) {
  const target = event.target as HTMLInputElement | null;
  emit("update:search", target ? target.value : "");
}

function selectFilter(value: string) {
  if (props.statusFilter === value) return;
  emit("update:statusFilter", value);
}

function toggleNonValidFilter() {
  emit("update:labelHealthFilter", props.labelHealthFilter === "non_valid" ? "all" : "non_valid");
}

function getHealthTooltip(doc: StockRecoListRow): string {
  const parts: string[] = [];
  if ((doc.legacy_count || 0) > 0) parts.push(`LEGACY: ${doc.legacy_count}`);
  if ((doc.missing_label_count || 0) > 0) parts.push(`${__("Eksik")}: ${doc.missing_label_count}`);
  if ((doc.qty_changed_count || 0) > 0) parts.push(`${__("Değişen")}: ${doc.qty_changed_count}`);
  return parts.join(" · ");
}
</script>

<template>
  <aside class="rdl-card">
    <div class="rdl-head">
      <h3 class="rdl-title">📋 {{ __("Sayım Belgeleri") }}</h3>
      <button
        type="button"
        class="rdl-refresh-btn"
        :disabled="loading"
        :title="__('Belgeleri Yenile')"
        @click="emit('refresh')"
      >
        <span :class="{ spinning: loading }">🔄</span>
      </button>
    </div>

    <div class="rdl-filters">
      <div class="rdl-pills" role="tablist">
        <button
          v-for="pill in statusPills"
          :key="pill.value"
          type="button"
          class="rdl-pill"
          :class="{ active: statusFilter === pill.value }"
          @click="selectFilter(pill.value)"
        >
          {{ __(pill.label) }}
        </button>
      </div>

      <button
        type="button"
        class="rdl-health-toggle"
        :class="{ active: labelHealthFilter === 'non_valid' }"
        :aria-pressed="labelHealthFilter === 'non_valid'"
        @click="toggleNonValidFilter"
      >
        ⚠️ {{ __("Sadece Uyumsuz Belgeler") }}
      </button>

      <div class="rdl-search-wrap">
        <input
          type="text"
          class="rdl-search-input"
          :value="search"
          :placeholder="__('Belge No veya Depo Ara...')"
          @input="onSearchInput"
        />
        <button
          v-if="search"
          type="button"
          class="rdl-clear-btn"
          :title="__('Temizle')"
          @click="emit('update:search', '')"
        >
          ✕
        </button>
      </div>
    </div>

    <div v-if="draftDocNames.length > 0" class="rdl-bulk-select-bar">
      <label class="rdl-bulk-select-label">
        <input
          type="checkbox"
          class="rdl-bulk-checkbox"
          :checked="isAllDraftsSelected"
          :indeterminate.prop="isSomeDraftsSelected"
          :disabled="bulkPrinting"
          @change="emit('toggle-bulk-select-all', draftDocNames)"
        />
        <span>{{ __("Tüm Taslakları Seç ({0})", [draftDocNames.length]) }}</span>
      </label>
    </div>

    <div class="rdl-list-wrap">
      <div v-if="loading && docs.length === 0" class="rdl-empty">
        <div class="rdl-spinner">⏳</div>
        <span>{{ __("Sayım belgeleri yükleniyor...") }}</span>
      </div>

      <div v-else-if="docs.length === 0" class="rdl-empty">
        <span>📭</span>
        <span>{{ __("Eşleşen sayım belgesi bulunamadı.") }}</span>
      </div>

      <div
        v-for="doc in docs"
        v-else
        :key="doc.name"
        role="button"
        tabindex="0"
        class="rdl-row"
        :class="{
          active: selectedDocName === doc.name,
          'is-bulk-selected': bulkSelectedSet.has(doc.name),
        }"
        @click="emit('select-doc', doc.name)"
        @keydown.enter.self="emit('select-doc', doc.name)"
        @keydown.space.prevent.self="emit('select-doc', doc.name)"
      >
        <div class="rdl-row-top">
          <div class="rdl-row-title-group">
            <input
              v-if="doc.docstatus === 0"
              type="checkbox"
              class="rdl-bulk-checkbox"
              :checked="bulkSelectedSet.has(doc.name)"
              :disabled="bulkPrinting"
              :aria-label="__('Toplu basım için seç: {0}', [doc.name])"
              @click.stop
              @change="emit('toggle-bulk-select', doc.name)"
            />
            <span class="rdl-doc-name">{{ doc.name }}</span>
          </div>
          <span
            class="rdl-status-pill"
            :class="doc.docstatus === 0 ? 'status-draft' : 'status-submitted'"
          >
            {{ doc.docstatus === 0 ? __("Taslak") : __("Onaylı") }}
          </span>
        </div>

        <div class="rdl-row-wh">
          🏢 {{ doc.set_warehouse || __("Çoklu Depo") }}
        </div>

        <div class="rdl-row-bottom">
          <span class="rdl-date">📅 {{ doc.posting_date }}</span>
          <div class="rdl-row-badges">
            <span
              v-if="(doc.non_valid_count || 0) > 0"
              class="rdl-health-pill is-non-valid"
              :title="getHealthTooltip(doc)"
            >
              ⚠️ {{ __("{0} Uyumsuz", [doc.non_valid_count]) }}
            </span>
            <span
              v-else-if="doc.label_health === 'valid'"
              class="rdl-health-pill is-valid"
            >
              ✓ {{ __("Uyumlu") }}
            </span>
            <span class="rdl-count-badge">
              {{ doc.positive_item_count }} / {{ doc.item_count }} {{ __("Kalem") }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <div v-if="bulkSelectedNames.length > 0" class="rdl-bulk-footer">
      <div class="rdl-bulk-footer-info">
        {{ __("{0} taslak · ~{1} pozitif kalem", [bulkSelectedNames.length, selectedPositiveItemsTotal]) }}
      </div>
      <div class="rdl-bulk-footer-actions">
        <button
          type="button"
          class="rdl-bulk-clear-btn"
          :disabled="bulkPrinting"
          @click="emit('clear-bulk-selection')"
        >
          {{ __("Temizle") }}
        </button>
        <button
          type="button"
          class="rdl-bulk-print-btn"
          :disabled="bulkPrinting"
          @click="emit('bulk-print-drafts')"
        >
          🖨️ {{ bulkPrinting ? __("İşleniyor...") : __("Seçili {0} Taslağı Kaydet & Bas", [bulkSelectedNames.length]) }}
        </button>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.rdl-card { display: flex; flex-direction: column; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.75rem; overflow: hidden; box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04); height: 100%; min-height: 480px; max-height: calc(100vh - 210px); }
[data-theme="dark"] .rdl-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.rdl-head { display: flex; justify-content: space-between; align-items: center; padding: 0.85rem 1rem; border-bottom: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); }
[data-theme="dark"] .rdl-head { background: rgba(255, 255, 255, 0.03); }
.rdl-title { margin: 0; font-size: 0.94rem; font-weight: 800; color: var(--text-color, #0f172a); }
.rdl-refresh-btn { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1); border-radius: 0.4rem; padding: 0.3rem 0.5rem; cursor: pointer; font-size: 0.85rem; }
[data-theme="dark"] .rdl-refresh-btn { background: rgba(255, 255, 255, 0.06); border-color: rgba(255, 255, 255, 0.16); color: #f8fafc; }
.rdl-refresh-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.spinning { display: inline-block; animation: rdl-spin 1s linear infinite; }
@keyframes rdl-spin { to { transform: rotate(360deg); } }
.rdl-filters { padding: 0.75rem 0.9rem; display: flex; flex-direction: column; gap: 0.6rem; border-bottom: 1px solid var(--border-color, #e2e8f0); }
.rdl-pills { display: flex; gap: 0.35rem; }
.rdl-pill { flex: 1; padding: 0.35rem 0.5rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-muted, #64748b); font-size: 0.76rem; font-weight: 700; cursor: pointer; transition: all 0.15s; }
[data-theme="dark"] .rdl-pill { background: rgba(255, 255, 255, 0.04); border-color: rgba(255, 255, 255, 0.14); color: #94a3b8; }
.rdl-pill.active { background: #2563eb; border-color: #2563eb; color: #ffffff; }
.rdl-health-toggle { width: 100%; padding: 0.38rem 0.65rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-muted, #475569); font-size: 0.76rem; font-weight: 700; cursor: pointer; text-align: center; transition: all 0.15s; }
.rdl-health-toggle:hover { border-color: #fda4af; color: #9f1239; background: #fff1f2; }
.rdl-health-toggle.active { background: #ffe4e6; border-color: #e11d48; color: #9f1239; box-shadow: 0 0 0 1px rgba(225, 29, 72, 0.2); }
[data-theme="dark"] .rdl-health-toggle { background: rgba(255, 255, 255, 0.04); border-color: rgba(255, 255, 255, 0.14); color: #cbd5e1; }
[data-theme="dark"] .rdl-health-toggle:hover { background: rgba(244, 63, 94, 0.14); border-color: rgba(251, 113, 133, 0.45); color: #fda4af; }
[data-theme="dark"] .rdl-health-toggle.active { background: rgba(244, 63, 94, 0.22); border-color: #fb7185; color: #fecdd3; box-shadow: 0 0 0 1px rgba(251, 113, 133, 0.25); }
.rdl-search-wrap { position: relative; display: flex; align-items: center; }
.rdl-search-input { width: 100%; padding: 0.42rem 1.75rem 0.42rem 0.65rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); font-size: 0.8rem; box-sizing: border-box; }
[data-theme="dark"] .rdl-search-input { background: #14181d; border-color: rgba(255, 255, 255, 0.16); color: #f8fafc; }
.rdl-clear-btn { position: absolute; right: 0.45rem; background: transparent; border: none; color: var(--text-muted, #64748b); cursor: pointer; font-size: 0.8rem; }
.rdl-list-wrap { flex: 1; overflow-y: auto; display: flex; flex-direction: column; }
.rdl-empty { padding: 2.5rem 1rem; text-align: center; display: flex; flex-direction: column; align-items: center; gap: 0.4rem; font-size: 0.82rem; color: var(--text-muted, #64748b); }
.rdl-spinner { font-size: 1.5rem; }
.rdl-row { width: 100%; min-width: 0; text-align: left; background: transparent; border: none; border-bottom: 1px solid var(--border-color, #e2e8f0); padding: 0.75rem 0.95rem; cursor: pointer; display: flex; flex-direction: column; gap: 0.3rem; transition: background-color 0.15s; color: inherit; }
.rdl-row:hover { background: rgba(37, 99, 235, 0.05); }
.rdl-row:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.rdl-row.is-bulk-selected { background: rgba(245, 158, 11, 0.08); }
[data-theme="dark"] .rdl-row.is-bulk-selected { background: rgba(245, 158, 11, 0.12); }
.rdl-row.active { background: rgba(37, 99, 235, 0.1); border-left: 3px solid #2563eb; padding-left: calc(0.95rem - 3px); }
.rdl-row-top { display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; flex-wrap: wrap; min-width: 0; }
.rdl-row-title-group { display: flex; align-items: center; gap: 0.45rem; min-width: 0; flex: 1 1 auto; }
.rdl-doc-name { font-family: monospace; font-size: 0.84rem; font-weight: 800; color: var(--text-color, #0f172a); min-width: 0; overflow-wrap: anywhere; }
.rdl-status-pill { padding: 0.15rem 0.5rem; border-radius: 9999px; font-size: 0.7rem; font-weight: 700; white-space: nowrap; }
.status-draft { background: #fef3c7; color: #b45309; border: 1px solid #fde68a; }
.status-submitted { background: #dcfce7; color: #15803d; border: 1px solid #86efac; }
[data-theme="dark"] .status-draft { background: rgba(245, 158, 11, 0.2); border-color: rgba(251, 191, 36, 0.35); color: #fcd34d; }
[data-theme="dark"] .status-submitted { background: rgba(34, 197, 94, 0.2); border-color: rgba(74, 222, 128, 0.35); color: #86efac; }
.rdl-row-wh { font-size: 0.78rem; color: var(--text-muted, #475569); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.rdl-row-bottom { display: flex; justify-content: space-between; align-items: center; gap: 0.4rem; flex-wrap: wrap; font-size: 0.73rem; color: var(--text-muted, #64748b); }
.rdl-row-badges { display: flex; align-items: center; gap: 0.35rem; flex-wrap: wrap; min-width: 0; }
.rdl-health-pill { display: inline-flex; align-items: center; padding: 0.1rem 0.45rem; border-radius: 9999px; font-size: 0.69rem; font-weight: 700; white-space: nowrap; }
.rdl-health-pill.is-non-valid { background: #ffe4e6; color: #9f1239; border: 1px solid #fda4af; }
.rdl-health-pill.is-valid { background: #dcfce7; color: #15803d; border: 1px solid #86efac; }
[data-theme="dark"] .rdl-health-pill.is-non-valid { background: rgba(244, 63, 94, 0.2); color: #fda4af; border-color: rgba(251, 113, 133, 0.4); }
[data-theme="dark"] .rdl-health-pill.is-valid { background: rgba(34, 197, 94, 0.18); color: #86efac; border-color: rgba(74, 222, 128, 0.35); }
.rdl-count-badge { font-weight: 700; background: var(--bg-color, #f1f5f9); padding: 0.1rem 0.45rem; border-radius: 0.35rem; white-space: nowrap; }
[data-theme="dark"] .rdl-count-badge { background: rgba(255, 255, 255, 0.08); }
.rdl-bulk-select-bar { padding: 0.5rem 0.95rem; border-bottom: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); flex-shrink: 0; }
[data-theme="dark"] .rdl-bulk-select-bar { background: rgba(255, 255, 255, 0.03); border-bottom-color: rgba(255, 255, 255, 0.12); }
.rdl-bulk-select-label { display: inline-flex; align-items: center; gap: 0.5rem; margin: 0; font-size: 0.78rem; font-weight: 700; color: var(--text-color, #0f172a); cursor: pointer; user-select: none; min-width: 0; }
.rdl-bulk-checkbox { width: 1rem; height: 1rem; margin: 0; flex-shrink: 0; accent-color: #2563eb; cursor: pointer; }
.rdl-bulk-checkbox:disabled { cursor: not-allowed; opacity: 0.55; }
.rdl-bulk-footer { position: sticky; bottom: 0; z-index: 2; flex-shrink: 0; display: flex; flex-direction: column; gap: 0.5rem; padding: 0.7rem 0.85rem; border-top: 1px solid var(--border-color, #e2e8f0); background: var(--card-bg, #ffffff); box-shadow: 0 -4px 12px rgba(15, 23, 42, 0.08); }
[data-theme="dark"] .rdl-bulk-footer { background: var(--ck-glass-bg, #1c2127); border-top-color: rgba(255, 255, 255, 0.14); box-shadow: 0 -4px 12px rgba(0, 0, 0, 0.35); }
.rdl-bulk-footer-info { font-size: 0.76rem; font-weight: 700; color: var(--text-muted, #475569); min-width: 0; }
[data-theme="dark"] .rdl-bulk-footer-info { color: #cbd5e1; }
.rdl-bulk-footer-actions { display: flex; gap: 0.45rem; flex-wrap: wrap; min-width: 0; }
.rdl-bulk-clear-btn { padding: 0.42rem 0.7rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-color, #0f172a); font-size: 0.76rem; font-weight: 700; cursor: pointer; }
[data-theme="dark"] .rdl-bulk-clear-btn { background: rgba(255, 255, 255, 0.06); border-color: rgba(255, 255, 255, 0.16); color: #f8fafc; }
.rdl-bulk-print-btn { flex: 1 1 160px; min-width: 0; padding: 0.45rem 0.7rem; border-radius: 0.45rem; border: none; background: #2563eb; color: #ffffff; font-size: 0.76rem; font-weight: 700; cursor: pointer; text-align: center; }
.rdl-bulk-print-btn:hover:not(:disabled) { background: #1d4ed8; }
.rdl-bulk-clear-btn:disabled, .rdl-bulk-print-btn:disabled { opacity: 0.55; cursor: not-allowed; }
@media (max-width: 480px) { .rdl-card { min-height: 360px; } .rdl-head, .rdl-filters, .rdl-bulk-select-bar, .rdl-row, .rdl-bulk-footer { padding-left: 0.7rem; padding-right: 0.7rem; } }
</style>
