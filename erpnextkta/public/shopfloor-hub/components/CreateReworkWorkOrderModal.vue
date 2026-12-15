<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import {
  REWORK_SCOPES,
  getReworkReasonLabel,
  getReworkScopeLabel,
} from "../utils/reworkHelpers";
import { useCreateReworkModal } from "../composables/useCreateReworkModal";
import ReworkFinishedGoodSection from "./rework/ReworkFinishedGoodSection.vue";
import ReworkInProcessSection from "./rework/ReworkInProcessSection.vue";
import ReworkOperationsEditor from "./rework/ReworkOperationsEditor.vue";
import ReworkExtraItemsEditor from "./rework/ReworkExtraItemsEditor.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{ show: boolean }>();
const emit = defineEmits<{
  (e: "close"): void;
  (e: "created", workOrderName: string): void;
}>();

const {
  submitting,
  loadingDefaults,
  loadingItemMeta,
  loadingStock,
  errorMessage,
  showDates,
  endDateManuallyEdited,
  company,
  warehouses,
  bomOperations,
  sourceStock,
  ncDropdownOpen,
  searchingNc,
  ncResults,
  ncQuery,
  selectedNcSubject,
  form,
  operations,
  extraItems,
  allowedReasons,
  isNcRequired,
  triggerNcSearch,
  onNcInput,
  selectNc,
  clearNc,
  handleNcBlur,
  handleSelectFgItem,
  handleClearFgItem,
  handleSourceWarehouseChange,
  handleSourceBatchChange,
  handleSelectParentWo,
  handleClearParentWo,
  addBomOp,
  addCustomOp,
  removeOp,
  updateOp,
  addExtraItem,
  removeExtraItem,
  updateExtraItem,
  handleSubmit,
  cleanupTimers,
} = useCreateReworkModal(
  () => props.show,
  __,
  (woName) => emit("created", woName),
  () => emit("close")
);

function closeModal() {
  if (!submitting.value) emit("close");
}

function handleGlobalKeydown(e: KeyboardEvent) {
  if (props.show && e.key === "Escape") {
    e.preventDefault();
    closeModal();
  }
}

onMounted(() => window.addEventListener("keydown", handleGlobalKeydown));
onUnmounted(() => {
  window.removeEventListener("keydown", handleGlobalKeydown);
  cleanupTimers();
});
</script>

<template>
  <Teleport to="body">
    <div
      v-if="show"
      class="rwk-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="rwk-modal-title"
      @click.self="closeModal"
    >
      <div class="rwk-modal">
        <div class="rwk-header">
          <div class="rwk-title-group">
            <span class="rwk-head-icon" aria-hidden="true">🔧</span>
            <div>
              <h2 id="rwk-modal-title" class="rwk-title">
                {{ __("Yeni Rework (Revizyon) İş Emri") }}
              </h2>
              <p class="rwk-subtitle">
                {{ __("RWK-WO serisi ile Stoklaşmış Mamul veya Yarımamul (WIP) revizyonu") }}
              </p>
            </div>
          </div>
          <button
            type="button"
            class="rwk-close"
            :disabled="submitting"
            :aria-label="__('Kapat')"
            @click="closeModal"
          >
            ×
          </button>
        </div>

        <form class="rwk-body" @submit.prevent="handleSubmit">
          <div v-if="errorMessage" class="rwk-error" role="alert">
            <span aria-hidden="true">⚠️</span>
            <span>{{ errorMessage }}</span>
          </div>

          <div class="rwk-field">
            <span class="rwk-label">{{ __("Rework Kapsamı") }} <span class="rwk-req">*</span></span>
            <div class="rwk-scope-grid" role="radiogroup">
              <button
                v-for="sc in REWORK_SCOPES"
                :key="sc"
                type="button"
                class="rwk-scope-btn"
                :class="{ active: form.reworkScope === sc }"
                :disabled="submitting"
                @click="form.reworkScope = sc"
              >
                <strong>{{ getReworkScopeLabel(sc, __) }}</strong>
                <span>
                  {{ sc === "Finished Good" ? __("Depo / Karantina Mamulü") : __("Açık Ana İş Emri İçi") }}
                </span>
              </button>
            </div>
          </div>

          <div class="rwk-grid-2">
            <div class="rwk-field">
              <label for="rwk-reason-select" class="rwk-label">
                {{ __("Revizyon Nedeni") }} <span class="rwk-req">*</span>
              </label>
              <select
                id="rwk-reason-select"
                v-model="form.reworkReason"
                class="rwk-input"
                :disabled="submitting"
              >
                <option v-for="r in allowedReasons" :key="r" :value="r">
                  {{ getReworkReasonLabel(r, __) }}
                </option>
              </select>
            </div>

            <div class="rwk-field">
              <label for="rwk-nc-input" class="rwk-label">
                {{ __("Uygunsuzluk (NC)") }} <span v-if="isNcRequired" class="rwk-req">*</span>
              </label>
              <div class="rwk-ac-wrap">
                <div class="rwk-input-box">
                  <input
                    id="rwk-nc-input"
                    v-model="ncQuery"
                    type="text"
                    class="rwk-input has-clear"
                    :placeholder="__('Açık NC kaydı arayın (QA-NC-...)')"
                    autocomplete="off"
                    :disabled="submitting"
                    @focus="triggerNcSearch(true)"
                    @input="onNcInput"
                    @blur="handleNcBlur"
                  />
                  <button
                    v-if="ncQuery && !submitting"
                    type="button"
                    class="rwk-clear-btn"
                    :title="__('Temizle')"
                    @mousedown.prevent="clearNc"
                  >
                    ×
                  </button>
                </div>
                <div v-if="ncDropdownOpen" class="rwk-dropdown">
                  <div v-if="searchingNc" class="rwk-dd-status">{{ __("Aranıyor...") }}</div>
                  <div v-else-if="ncResults.length === 0" class="rwk-dd-status">
                    {{ __("Açık Uygunsuzluk (NC) kaydı bulunamadı") }}
                  </div>
                  <button
                    v-for="nc in ncResults"
                    v-else
                    :key="nc.name"
                    type="button"
                    class="rwk-dd-item"
                    @mousedown.prevent="selectNc(nc)"
                  >
                    <span class="rwk-opt-val">{{ nc.name }}</span>
                    <span class="rwk-opt-desc">{{ nc.subject || nc.procedure || nc.status }}</span>
                  </button>
                </div>
              </div>
              <span class="rwk-hint">
                {{
                  selectedNcSubject ||
                  (isNcRequired
                    ? __("Kalite Hatası / Tamir modunda zorunludur")
                    : __("Opsiyonel (Yalnızca Open kayıtlar)"))
                }}
              </span>
            </div>
          </div>

          <ReworkFinishedGoodSection
            v-if="form.reworkScope === 'Finished Good'"
            :warehouses="warehouses"
            :item-code="form.itemCode"
            :item-name="form.itemName"
            :stock-uom="form.stockUom"
            :qty="form.qty"
            :source-warehouse="form.sourceWarehouse"
            :source-batch="form.sourceBatch"
            :fg-warehouse="form.fgWarehouse"
            :source-stock="sourceStock"
            :loading-stock="loadingStock"
            :loading-item-meta="loadingItemMeta"
            :disabled="submitting || loadingDefaults"
            @select-item="handleSelectFgItem"
            @clear-item="handleClearFgItem"
            @update:qty="form.qty = $event"
            @update:source-warehouse="handleSourceWarehouseChange"
            @update:source-batch="handleSourceBatchChange"
            @update:fg-warehouse="form.fgWarehouse = $event"
          />

          <ReworkInProcessSection
            v-else
            :company="company"
            :parent-work-order="form.parentWorkOrder"
            :parent-work-order-qty="form.parentWorkOrderQty"
            :item-code="form.itemCode"
            :item-name="form.itemName"
            :stock-uom="form.stockUom"
            :qty="form.qty"
            :disabled="submitting || loadingDefaults"
            @select-parent-wo="handleSelectParentWo"
            @clear-parent-wo="handleClearParentWo"
            @update:qty="form.qty = $event"
          />

          <ReworkOperationsEditor
            :operations="operations"
            :bom-operations="bomOperations"
            :disabled="submitting"
            @add-bom-op="addBomOp"
            @add-custom-op="addCustomOp"
            @remove-op="removeOp"
            @update-op="updateOp"
          />

          <ReworkExtraItemsEditor
            :extra-items="extraItems"
            :operations="operations"
            :warehouses="warehouses"
            :disabled="submitting"
            @add-item="addExtraItem"
            @remove-item="removeExtraItem"
            @update-item="updateExtraItem"
          />

          <div class="rwk-dates-box">
            <button type="button" class="rwk-dates-toggle" @click="showDates = !showDates">
              <span>{{ showDates ? "▾" : "▸" }} {{ __("Planlanan Tarihler") }}</span>
              <span class="rwk-hint">{{ form.plannedStartDate }} → {{ form.plannedEndDate || "—" }}</span>
            </button>
            <div v-show="showDates" class="rwk-grid-2 rwk-dates-body">
              <div class="rwk-field">
                <label for="rwk-start-dt" class="rwk-label">{{ __("Planlanan Başlangıç") }}</label>
                <input id="rwk-start-dt" v-model="form.plannedStartDate" type="date" class="rwk-input" :disabled="submitting" />
              </div>
              <div class="rwk-field">
                <label for="rwk-end-dt" class="rwk-label">{{ __("Planlanan Bitiş") }}</label>
                <input
                  id="rwk-end-dt"
                  v-model="form.plannedEndDate"
                  type="date"
                  class="rwk-input"
                  :disabled="submitting"
                  @input="endDateManuallyEdited = true"
                />
              </div>
            </div>
          </div>

          <div class="rwk-footer">
            <button type="button" class="rwk-btn rwk-btn-cancel" :disabled="submitting" @click="closeModal">
              {{ __("İptal") }}
            </button>
            <button type="submit" class="rwk-btn rwk-btn-submit" :disabled="submitting || loadingItemMeta">
              <span v-if="submitting" class="rwk-spinner" aria-hidden="true" />
              <span>{{ submitting ? __("Oluşturuluyor...") : __("Taslak Rework Oluştur") }}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.rwk-overlay { position: fixed; inset: 0; z-index: 1055; background: rgba(15, 23, 42, 0.58); backdrop-filter: blur(3px); display: flex; align-items: center; justify-content: center; padding: 0.75rem; box-sizing: border-box; }
.rwk-modal { width: 100%; max-width: 760px; max-height: 92vh; overflow-y: auto; background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; box-shadow: 0 24px 50px rgba(15, 23, 42, 0.25); display: flex; flex-direction: column; }
[data-theme="dark"] .rwk-modal { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.14)); }
.rwk-header { display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem; padding: 1rem 1.25rem; border-bottom: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); }
[data-theme="dark"] .rwk-header { background: rgba(255, 255, 255, 0.03); }
.rwk-title-group { display: flex; align-items: center; gap: 0.6rem; min-width: 0; }
.rwk-head-icon { font-size: 1.35rem; }
.rwk-title { margin: 0; font-size: 1.05rem; font-weight: 800; color: var(--text-color, #0f172a); }
.rwk-subtitle { margin: 0.12rem 0 0; font-size: 0.76rem; color: var(--text-muted, #64748b); }
.rwk-close { background: transparent; border: none; font-size: 1.35rem; color: var(--text-muted, #64748b); cursor: pointer; padding: 0.2rem 0.4rem; }
.rwk-body { padding: 1.15rem 1.25rem; display: flex; flex-direction: column; gap: 0.95rem; }
.rwk-error { display: flex; gap: 0.5rem; padding: 0.7rem 0.85rem; border-radius: 0.5rem; background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; font-size: 0.8rem; font-weight: 600; }
[data-theme="dark"] .rwk-error { background: rgba(239, 68, 68, 0.16); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.rwk-scope-grid, .rwk-grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem; }
.rwk-scope-btn { display: flex; flex-direction: column; align-items: flex-start; gap: 0.15rem; padding: 0.65rem 0.85rem; border-radius: 0.55rem; border: 1.5px solid var(--border-color, #cbd5e1); background: var(--bg-color, #f8fafc); color: var(--text-color, #0f172a); text-align: left; cursor: pointer; }
[data-theme="dark"] .rwk-scope-btn { background: rgba(255, 255, 255, 0.03); border-color: rgba(255, 255, 255, 0.15); }
.rwk-scope-btn strong { font-size: 0.84rem; }
.rwk-scope-btn span { font-size: 0.72rem; color: var(--text-muted, #64748b); }
.rwk-scope-btn.active { border-color: #ea580c; background: rgba(234, 88, 12, 0.08); }
.rwk-field { display: flex; flex-direction: column; gap: 0.3rem; min-width: 0; }
.rwk-label { font-size: 0.78rem; font-weight: 700; color: var(--text-color, #0f172a); }
.rwk-req { color: #ef4444; }
.rwk-hint { font-size: 0.7rem; color: var(--text-muted, #64748b); }
.rwk-ac-wrap { position: relative; width: 100%; }
.rwk-input-box { position: relative; display: flex; align-items: center; width: 100%; }
.rwk-input { width: 100%; height: 36px; padding: 0 0.7rem; font-size: 0.84rem; border-radius: 0.48rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); box-sizing: border-box; outline: none; }
[data-theme="dark"] .rwk-input { background: #14181d; border-color: rgba(255, 255, 255, 0.16); color: #f8fafc; }
.rwk-input.has-clear { padding-right: 1.9rem; }
.rwk-clear-btn { position: absolute; right: 0.4rem; background: none; border: none; font-size: 1.05rem; color: var(--text-muted, #64748b); cursor: pointer; }
.rwk-dropdown { position: absolute; left: 0; right: 0; top: calc(100% + 4px); z-index: 40; max-height: 200px; overflow-y: auto; border-radius: 0.5rem; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1); box-shadow: 0 12px 28px rgba(15, 23, 42, 0.18); }
[data-theme="dark"] .rwk-dropdown { background: #1e242c; border-color: rgba(255, 255, 255, 0.16); }
.rwk-dd-status { padding: 0.55rem 0.75rem; font-size: 0.78rem; color: var(--text-muted, #64748b); }
.rwk-dd-item { width: 100%; display: flex; flex-direction: column; align-items: flex-start; padding: 0.5rem 0.75rem; border: none; border-bottom: 1px solid var(--border-color, #e2e8f0); background: transparent; color: var(--text-color, #0f172a); text-align: left; cursor: pointer; }
.rwk-dd-item:hover { background: rgba(37, 99, 235, 0.1); }
.rwk-opt-val { font-size: 0.8rem; font-weight: 700; color: #2563eb; }
[data-theme="dark"] .rwk-opt-val { color: #60a5fa; }
.rwk-opt-desc { font-size: 0.72rem; color: var(--text-muted, #64748b); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rwk-dates-box { border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.55rem; background: var(--bg-color, #f8fafc); }
[data-theme="dark"] .rwk-dates-box { background: rgba(255, 255, 255, 0.02); }
.rwk-dates-toggle { width: 100%; display: flex; flex-wrap: wrap; gap: 0.4rem; justify-content: space-between; align-items: center; padding: 0.6rem 0.85rem; background: transparent; border: none; color: var(--text-color, #0f172a); font-size: 0.8rem; font-weight: 700; cursor: pointer; }
.rwk-dates-body { padding: 0.75rem 0.85rem; border-top: 1px solid var(--border-color, #e2e8f0); }
.rwk-footer { display: flex; justify-content: flex-end; gap: 0.6rem; padding-top: 0.65rem; border-top: 1px solid var(--border-color, #e2e8f0); }
.rwk-btn { display: inline-flex; align-items: center; justify-content: center; gap: 0.45rem; padding: 0.55rem 1rem; border-radius: 0.5rem; font-size: 0.84rem; font-weight: 700; cursor: pointer; }
.rwk-btn:disabled { opacity: 0.6; cursor: not-allowed; }
.rwk-btn-cancel { background: var(--bg-color, #f8fafc); border: 1px solid var(--border-color, #cbd5e1); color: var(--text-muted, #475569); }
.rwk-btn-submit { background: #ea580c; border: 1px solid #ea580c; color: #ffffff; }
.rwk-btn-submit:hover:not(:disabled) { background: #c2410c; }
.rwk-spinner { width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.35); border-top-color: #ffffff; border-radius: 50%; animation: rwk-spin 0.75s linear infinite; }
@keyframes rwk-spin { to { transform: rotate(360deg); } }
@media (max-width: 600px) {
  .rwk-overlay { padding: 0.35rem; }
  .rwk-header, .rwk-body { padding: 0.85rem; }
  .rwk-scope-grid, .rwk-grid-2 { grid-template-columns: 1fr; }
  .rwk-footer { flex-direction: column-reverse; }
  .rwk-btn { width: 100%; }
}
</style>
