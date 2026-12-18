<script setup lang="ts">
import { computed, ref } from "vue";
import type {
  LabelReprintBoxInput,
  LabelReprintLookupResult,
  LabelReprintResponse,
  PrintableBoxRow,
} from "../types";
import BarcodeScannerBar from "../../line-replenishment-pda/components/BarcodeScannerBar.vue";
import { playBeep } from "../../line-replenishment-pda/utils/audio";
import LabelReprintBoxRow from "../components/LabelReprintBoxRow.vue";
import LabelReprintConfirmModal from "../components/LabelReprintConfirmModal.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const emit = defineEmits<{
  (e: "open-settings"): void;
}>();

const scannerBarRef = ref<InstanceType<typeof BarcodeScannerBar> | null>(null);
const loading = ref(false);
const submitting = ref(false);
const result = ref<LabelReprintLookupResult | null>(null);
const filterText = ref("");
const selectedKeys = ref<string[]>([]);
const pendingPrintBoxes = ref<PrintableBoxRow[]>([]);
const lastPrintResult = ref<LabelReprintResponse | null>(null);
const feedbackMsg = ref("");
const feedbackType = ref<"success" | "error" | "">("");

function boxKey(box: Pick<PrintableBoxRow, "batch_no" | "warehouse">): string {
  return `${box.batch_no}::${box.warehouse}`;
}

const selectedKeysSet = computed(() => new Set(selectedKeys.value));

const scopeLabel = computed(() => {
  switch (result.value?.scope) {
    case "warehouse":
      return __("Depo / Raf");
    case "item":
      return __("Malzeme");
    case "base_lot":
      return __("Ana Lot");
    case "batch":
      return __("Koli / Parti");
    default:
      return "";
  }
});

const filteredBoxes = computed(() => {
  const boxes = result.value?.boxes || [];
  const q = filterText.value.trim().toLowerCase();
  if (!q) return boxes;
  return boxes.filter((box) =>
    [box.item_code, box.item_name || "", box.batch_no, box.warehouse].some((val) =>
      val.toLowerCase().includes(q),
    ),
  );
});

const visibleKeys = computed(() => filteredBoxes.value.map(boxKey));

const allVisibleSelected = computed(
  () =>
    filteredBoxes.value.length > 0 &&
    visibleKeys.value.every((k) => selectedKeysSet.value.has(k)),
);

const selectedBoxes = computed(() =>
  (result.value?.boxes || []).filter((b) => selectedKeysSet.value.has(boxKey(b))),
);

function isSelected(box: PrintableBoxRow): boolean {
  return selectedKeysSet.value.has(boxKey(box));
}

function toggleBoxSelection(box: PrintableBoxRow) {
  const key = boxKey(box);
  if (selectedKeysSet.value.has(key)) {
    selectedKeys.value = selectedKeys.value.filter((k) => k !== key);
  } else {
    selectedKeys.value = [...selectedKeys.value, key];
  }
}

function toggleSelectAllVisible() {
  const visibleSet = new Set(visibleKeys.value);
  if (visibleSet.size === 0) return;
  if (allVisibleSelected.value) {
    selectedKeys.value = selectedKeys.value.filter((k) => !visibleSet.has(k));
    return;
  }
  const next = new Set(selectedKeys.value);
  for (const k of visibleSet) next.add(k);
  selectedKeys.value = Array.from(next);
}

function clearSelection() {
  selectedKeys.value = [];
}

function clearFeedback() {
  feedbackMsg.value = "";
  feedbackType.value = "";
}

function openConfirmModal(boxes: PrintableBoxRow[]) {
  if (submitting.value || boxes.length === 0) return;
  pendingPrintBoxes.value = [...boxes];
}

function closeConfirmModal() {
  if (submitting.value) return;
  pendingPrintBoxes.value = [];
}

async function onScanLookup(code: string) {
  const cleanCode = code.trim();
  if (!cleanCode || loading.value || submitting.value) return;

  loading.value = true;
  clearFeedback();
  try {
    const res = await window.frappe.call({
      method: "erpnextkta.kta_stock.services.pda_service.pda_list_printable_boxes",
      type: "GET",
      args: { barcode: cleanCode },
      quiet: true,
    });
    const payload = res?.message as LabelReprintLookupResult | undefined;
    if (!payload || !payload.scope) {
      playBeep(false);
      result.value = null;
      filterText.value = "";
      selectedKeys.value = [];
      lastPrintResult.value = null;
      pendingPrintBoxes.value = [];
      feedbackMsg.value = __("Okutulan barkod için kayıt bulunamadı.");
      feedbackType.value = "error";
      return;
    }

    result.value = payload;
    filterText.value = "";
    selectedKeys.value = [];
    lastPrintResult.value = null;
    pendingPrintBoxes.value = [];
    playBeep(true);
    feedbackMsg.value =
      payload.boxes.length > 0
        ? __("Yazdırılabilir koliler listelendi.")
        : __("Sorgu sonuçları yüklendi.");
    feedbackType.value = "success";
  } catch (err: any) {
    playBeep(false);
    result.value = null;
    filterText.value = "";
    selectedKeys.value = [];
    lastPrintResult.value = null;
    pendingPrintBoxes.value = [];
    feedbackMsg.value = err?.message || __("Koli listesi alınamadı.");
    feedbackType.value = "error";
  } finally {
    loading.value = false;
    scannerBarRef.value?.focusInput?.(true);
  }
}

async function confirmReprint() {
  if (submitting.value || pendingPrintBoxes.value.length === 0) return;

  submitting.value = true;
  clearFeedback();
  const targetBoxes = [...pendingPrintBoxes.value];
  const boxesPayload: LabelReprintBoxInput[] = targetBoxes.map((b) => ({
    item_code: b.item_code,
    batch_no: b.batch_no,
    warehouse: b.warehouse,
  }));

  try {
    const res = await window.frappe.call({
      method: "erpnextkta.kta_stock.services.pda_service.pda_reprint_box_labels",
      args: { boxes: boxesPayload },
      freeze: true,
      freeze_message: __("Etiketler Yazıcı Kuyruğuna Gönderiliyor..."),
      quiet: true,
    });
    const printRes = res?.message as LabelReprintResponse;
    lastPrintResult.value = printRes;

    if (result.value) {
      const printedMap = new Map(
        (printRes?.printed_boxes || []).map((pb) => [boxKey(pb), pb]),
      );
      const targetKeySet = new Set(targetBoxes.map(boxKey));
      result.value = {
        ...result.value,
        boxes: result.value.boxes.map((box) => {
          const key = boxKey(box);
          const pb = printedMap.get(key);
          if (!pb && !targetKeySet.has(key)) return box;
          return {
            ...box,
            print_count: Number(box.print_count || 0) + 1,
            has_label_record: true,
            label_name: pb?.label_name ?? box.label_name,
            label_type: pb?.label_type ?? box.label_type,
          };
        }),
      };
    }

    const printedKeys = new Set(targetBoxes.map(boxKey));
    selectedKeys.value = selectedKeys.value.filter((k) => !printedKeys.has(k));
    pendingPrintBoxes.value = [];
    playBeep(true);
    window.frappe.show_alert?.({
      message: __("{0} etiket Zebra yazıcı kuyruğuna gönderildi.", [
        printRes?.queued_count ?? targetBoxes.length,
      ]),
      indicator: "green",
    });
  } catch (err: any) {
    pendingPrintBoxes.value = [];
    playBeep(false);
    feedbackMsg.value = err?.message || __("Etiket yazdırma işlemi başarısız oldu.");
    feedbackType.value = "error";
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <div class="pda-module-page">
    <BarcodeScannerBar
      ref="scannerBarRef"
      :disabled="loading || submitting"
      :feedback-msg="feedbackMsg"
      :feedback-type="feedbackType"
      @scan="onScanLookup"
      @clear="clearFeedback"
    />

    <div
      v-if="result && !result.printer_configured"
      class="no-printer-banner"
      data-testid="reprint-no-printer-banner"
    >
      <div class="no-printer-text">
        ⚠️ {{ __("Aktif Zebra yazıcı tanımlı değil. Etiket basmak için Ayarlar bölümünden yazıcı seçin.") }}
      </div>
      <button
        type="button"
        class="no-printer-btn"
        data-testid="reprint-open-settings-btn"
        @click="emit('open-settings')"
      >
        {{ __("Ayarları Aç") }}
      </button>
    </div>

    <div
      v-if="lastPrintResult"
      class="reprint-success-banner"
      data-testid="reprint-success-banner"
    >
      <div class="success-banner-title">
        ✅ {{ __("{0} etiket Zebra yazıcı kuyruğuna gönderildi.", [lastPrintResult.queued_count]) }}
      </div>
      <div v-if="lastPrintResult.printed_boxes?.length" class="printed-summary-list">
        <span
          v-for="pb in lastPrintResult.printed_boxes"
          :key="`${pb.batch_no}::${pb.warehouse}`"
          class="printed-chip"
        >
          {{ pb.batch_no }} ({{ pb.qty }}) · {{ pb.label_name }}
        </span>
      </div>
    </div>

    <section v-if="result" class="pda-module-card" data-testid="reprint-results-card">
      <div class="reprint-head">
        <div class="reprint-head-main">
          <span class="scope-pill" :class="`scope-${result.scope}`">{{ scopeLabel }}</span>
          <h3 class="pda-empty-title">{{ result.title }}</h3>
          <p v-if="result.subtitle" class="pda-empty-desc">{{ result.subtitle }}</p>
        </div>
        <div class="reprint-head-right">
          <span class="box-total-pill">{{ __("{0} Koli", [result.boxes.length]) }}</span>
          <span v-if="result.printer_configured && result.printer_name" class="printer-pill">
            🖨️ {{ result.printer_name }}
          </span>
        </div>
      </div>

      <div v-if="result.boxes.length > 1" class="filter-wrap">
        <input
          v-model="filterText"
          type="text"
          class="pda-control-input reprint-filter-input"
          data-testid="reprint-filter-input"
          :placeholder="__('Ürün veya parti kodu ile filtrele...')"
          autocomplete="off"
          autocapitalize="off"
          autocorrect="off"
          spellcheck="false"
        />
      </div>

      <div v-if="result.boxes.length > 0" class="reprint-bulk-bar" data-testid="reprint-bulk-bar">
        <button
          type="button"
          class="pda-btn-outline bulk-toggle-btn"
          data-testid="reprint-select-all-btn"
          :disabled="filteredBoxes.length === 0 || submitting"
          @click="toggleSelectAllVisible"
        >
          {{
            allVisibleSelected
              ? __("Seçimi Temizle")
              : __("Tümünü Seç ({0})", [filteredBoxes.length])
          }}
        </button>
        <span class="selected-count-pill" data-testid="reprint-selected-count">
          {{ __("Seçili: {0} Koli", [selectedBoxes.length]) }}
        </span>
      </div>

      <div v-if="result.boxes.length === 0" class="empty-rows">
        {{ __("Basılabilir partili koli bulunamadı.") }}
      </div>
      <div v-else-if="filteredBoxes.length === 0" class="empty-rows">
        {{ __("Filtre ile eşleşen koli bulunamadı.") }}
      </div>
      <div v-else class="reprint-box-list">
        <LabelReprintBoxRow
          v-for="(box, idx) in filteredBoxes"
          :key="boxKey(box)"
          :box="box"
          :index="idx"
          :selected="isSelected(box)"
          :show-warehouse="result.scope !== 'warehouse'"
          :disabled="submitting"
          @toggle="toggleBoxSelection(box)"
          @reprint="openConfirmModal([box])"
        />
      </div>

      <div v-if="selectedBoxes.length > 0" class="reprint-bulk-footer" data-testid="reprint-bulk-footer">
        <button
          type="button"
          class="pda-btn-outline"
          data-testid="reprint-clear-selection-btn"
          :disabled="submitting"
          @click="clearSelection"
        >
          {{ __("Seçimi Temizle") }}
        </button>
        <button
          type="button"
          class="pda-btn-primary-lg reprint-bulk-submit-btn"
          data-testid="reprint-bulk-submit-btn"
          :disabled="submitting"
          @click="openConfirmModal(selectedBoxes)"
        >
          🖨️ {{ __("Seçili {0} Koliyi Yazdır", [selectedBoxes.length]) }}
        </button>
      </div>

      <div
        v-if="result.non_batch_items.length > 0"
        class="non-batch-section"
        data-testid="reprint-non-batch-section"
      >
        <div class="non-batch-head">
          <div class="non-batch-title">ℹ️ {{ __("Partisiz Ürünler") }}</div>
          <div class="non-batch-note">
            {{ __("Parti takibi olmayan ürünler için koli etiketi basılamaz.") }}
          </div>
        </div>
        <div
          v-for="item in result.non_batch_items"
          :key="`${item.item_code}::${item.warehouse}`"
          class="non-batch-row"
        >
          <div class="non-batch-info">
            <strong>{{ item.item_code }}</strong>
            <span v-if="item.item_name" class="non-batch-sub">{{ item.item_name }}</span>
            <span class="non-batch-sub">{{ item.warehouse }}</span>
          </div>
          <strong class="qty-chip">{{ item.qty }} {{ item.stock_uom || "" }}</strong>
        </div>
      </div>
    </section>

    <div v-else class="pda-empty-hint-card" data-testid="reprint-empty-hint">
      <div class="pda-empty-icon">🖨️</div>
      <div class="pda-empty-title">{{ __("Raf, Ürün veya Parti Okutun") }}</div>
      <p class="pda-empty-desc">
        {{ __("Raf, ürün, ana lot veya koli barkodu okutarak yeniden basılacak etiketleri seçin.") }}
      </p>
    </div>

    <LabelReprintConfirmModal
      :boxes="pendingPrintBoxes"
      :printer-name="result?.printer_name ?? null"
      :submitting="submitting"
      @cancel="closeConfirmModal"
      @confirm="confirmReprint"
    />
  </div>
</template>

<style scoped>
.no-printer-banner { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; padding: 10px 12px; border-radius: 12px; background: rgba(245, 158, 11, 0.14); border: 1px solid rgba(245, 158, 11, 0.42); color: #92400e; }
[data-theme="dark"] .no-printer-banner { color: #fcd34d; border-color: rgba(251, 191, 36, 0.45); }
.no-printer-text { flex: 1 1 190px; min-width: 0; font-size: 0.84rem; font-weight: 700; line-height: 1.35; }
.no-printer-btn { flex-shrink: 0; min-height: 38px; padding: 6px 12px; border: none; border-radius: 8px; background: #d97706; color: #ffffff; font-size: 0.82rem; font-weight: 800; cursor: pointer; white-space: nowrap; }
.reprint-success-banner { padding: 10px 12px; border-radius: 12px; background: rgba(22, 163, 74, 0.14); border: 1px solid rgba(22, 163, 74, 0.35); color: var(--pda-success); display: flex; flex-direction: column; gap: 6px; }
.success-banner-title { font-size: 0.9rem; font-weight: 800; }
.printed-summary-list { display: flex; flex-wrap: wrap; gap: 6px; }
.printed-chip { padding: 2px 8px; border-radius: 999px; background: rgba(22, 163, 74, 0.14); font-size: 0.76rem; font-weight: 700; word-break: break-word; }
.reprint-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; flex-wrap: wrap; }
.reprint-head-main { min-width: 0; flex: 1 1 180px; }
.reprint-head-right { display: flex; flex-direction: column; align-items: flex-end; gap: 4px; flex-shrink: 0; }
.scope-pill { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.72rem; font-weight: 800; margin-bottom: 4px; }
.scope-warehouse { background: rgba(22, 163, 74, 0.14); color: var(--pda-success); }
.scope-item { background: rgba(99, 102, 241, 0.16); color: #4f46e5; }
.scope-base_lot { background: rgba(147, 51, 234, 0.14); color: #7e22ce; }
.scope-batch { background: rgba(13, 148, 136, 0.16); color: #0f766e; }
[data-theme="dark"] .scope-item { color: #a5b4fc; }
[data-theme="dark"] .scope-base_lot { color: #d8b4fe; }
[data-theme="dark"] .scope-batch { color: #2dd4bf; }
.box-total-pill { padding: 3px 10px; border-radius: 999px; background: rgba(13, 148, 136, 0.16); color: #0f766e; font-size: 0.8rem; font-weight: 800; white-space: nowrap; }
[data-theme="dark"] .box-total-pill { color: #2dd4bf; }
.printer-pill { font-size: 0.74rem; font-weight: 700; color: var(--text-muted); word-break: break-word; }
.filter-wrap { min-width: 0; }
.reprint-filter-input { min-height: 42px; font-size: 0.92rem; }
.reprint-bulk-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.bulk-toggle-btn { min-height: 40px; padding: 6px 12px; font-size: 0.84rem; }
.selected-count-pill { padding: 4px 10px; border-radius: 999px; background: var(--pda-surface-alt); border: 1px solid var(--border-color); font-size: 0.8rem; font-weight: 800; color: var(--pda-primary); white-space: nowrap; }
.empty-rows { font-size: 0.85rem; color: var(--text-muted); padding: 8px 0; }
.reprint-box-list { display: flex; flex-direction: column; gap: 8px; }
.qty-chip { font-size: 0.88rem; font-weight: 800; color: var(--pda-primary); white-space: nowrap; }
.reprint-bulk-footer { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-top: 4px; }
.reprint-bulk-submit-btn { background: #0d9488; min-width: 0; white-space: normal; word-break: break-word; }
.non-batch-section { display: flex; flex-direction: column; gap: 6px; padding-top: 10px; border-top: 1px dashed var(--border-color); }
.non-batch-head { display: flex; flex-direction: column; gap: 2px; }
.non-batch-title { font-size: 0.82rem; font-weight: 800; color: var(--text-color); }
.non-batch-note { font-size: 0.76rem; color: var(--text-muted); }
.non-batch-row { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; padding: 8px 10px; border-radius: 10px; background: var(--pda-surface-alt); border: 1px solid var(--border-color); min-width: 0; }
.non-batch-info { display: flex; flex-direction: column; gap: 2px; min-width: 0; flex: 1 1 160px; font-size: 0.82rem; word-break: break-word; }
.non-batch-sub { font-size: 0.75rem; color: var(--text-muted); }
@media (max-width: 360px) {
  .reprint-head-right { align-items: flex-start; }
  .reprint-bulk-footer { flex-direction: column-reverse; }
  .reprint-bulk-footer > button { width: 100%; }
}
</style>
