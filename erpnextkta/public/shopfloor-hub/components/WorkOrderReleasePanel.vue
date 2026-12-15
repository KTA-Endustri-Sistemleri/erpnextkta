<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted } from "vue";
import type {
  MaterialAvailabilityItem,
  MaterialAvailabilityResponse,
  WorkOrderContext,
} from "../types";
import { callFrappe, extractFrappeError } from "../utils/reworkHelpers";
import ItemAlternativesModal from "./ItemAlternativesModal.vue";
import WorkOrderReleaseSummary from "./release/WorkOrderReleaseSummary.vue";
import WorkOrderMaterialMatrix from "./release/WorkOrderMaterialMatrix.vue";
import WorkOrderShortageModal from "./release/WorkOrderShortageModal.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    workOrder: string;
    context: WorkOrderContext | null;
    loadingContext?: boolean;
  }>(),
  { loadingContext: false }
);

const emit = defineEmits<{
  (e: "released", workOrderName: string): void;
  (e: "switch-to-operations", workOrderName: string): void;
  (e: "refresh"): void;
  (e: "qty-updated", qty: number): void;
  (e: "open-line-transfers", targetWarehouse: string): void;
}>();

const loading = ref(false);
const releasing = ref(false);
const error = ref<string | null>(null);
const releaseError = ref<string | null>(null);
const justReleased = ref(false);
const availability = ref<MaterialAvailabilityResponse | null>(null);
const showShortageModal = ref(false);
const showAlternativesModal = ref(false);
const activeAltItem = ref<MaterialAvailabilityItem | null>(null);
let latestRequestId = 0;

const matchingContext = computed<WorkOrderContext | null>(() =>
  props.context?.work_order === props.workOrder ? props.context : null
);

const isDraft = computed(() => {
  if (!matchingContext.value) return false;
  if (typeof matchingContext.value.docstatus === "number") {
    return matchingContext.value.docstatus === 0;
  }
  return matchingContext.value.status === "Draft";
});

const isStoppedOrClosed = computed(
  () =>
    matchingContext.value?.status === "Stopped" ||
    matchingContext.value?.status === "Closed"
);

const isCancelled = computed(
  () =>
    matchingContext.value?.docstatus === 2 ||
    matchingContext.value?.status === "Cancelled"
);

const isReleased = computed(() => {
  if (!matchingContext.value || isDraft.value || isStoppedOrClosed.value || isCancelled.value) {
    return false;
  }
  if (typeof matchingContext.value.docstatus === "number") {
    return matchingContext.value.docstatus === 1;
  }
  return true;
});

const isWipRework = computed(
  () =>
    Number(matchingContext.value?.custom_is_rework || 0) === 1 &&
    matchingContext.value?.custom_rework_scope === "In-Process (WIP)"
);

const items = computed<MaterialAvailabilityItem[]>(() => availability.value?.items || []);

const shortageItems = computed<MaterialAvailabilityItem[]>(() =>
  items.value.filter(
    (item) => Number(item.shortage_qty || 0) > 0 || Number(item.coverage_percent || 0) < 100
  )
);

const shortageCount = computed(() =>
  typeof availability.value?.shortage_count === "number"
    ? availability.value.shortage_count
    : shortageItems.value.length
);

const hasShortage = computed(
  () => Boolean(availability.value) && (Boolean(availability.value?.has_shortage) || shortageCount.value > 0)
);

const hasLineShortage = computed(() => {
  if (!availability.value) return false;
  return typeof availability.value.has_line_shortage === "boolean"
    ? availability.value.has_line_shortage
    : hasShortage.value;
});

const hasCriticalShortage = computed(() => {
  if (!availability.value) return false;
  if (typeof availability.value.has_critical_shortage === "boolean") {
    return availability.value.has_critical_shortage;
  }
  return items.value.some((item) => item.availability_status === "critical_shortage");
});

const canFulfillViaTransfer = computed(() => {
  if (!availability.value) return false;
  return typeof availability.value.can_fulfill_via_transfer === "boolean"
    ? availability.value.can_fulfill_via_transfer
    : hasLineShortage.value && !hasCriticalShortage.value;
});

const criticalShortageCount = computed(() => {
  if (typeof availability.value?.critical_shortage_count === "number") {
    return availability.value.critical_shortage_count;
  }
  return items.value.filter((item) => item.availability_status === "critical_shortage").length;
});

const readinessPercent = computed(() => {
  if (!availability.value) return 0;
  const raw = Number(availability.value.overall_readiness_percent ?? 0);
  return Math.max(0, Math.min(100, Math.round(raw * 10) / 10));
});

const isFullyReady = computed(
  () => Boolean(availability.value) && !hasShortage.value && readinessPercent.value >= 100
);

async function fetchAvailability() {
  if (!props.workOrder) {
    availability.value = null;
    return;
  }
  const requestId = ++latestRequestId;
  loading.value = true;
  error.value = null;
  try {
    const res = await callFrappe<MaterialAvailabilityResponse>(
      "erpnextkta.kta_shopfloor.api.check_material_availability",
      { work_order: props.workOrder }
    );
    if (requestId === latestRequestId) availability.value = res || null;
  } catch (err: any) {
    if (requestId !== latestRequestId) return;
    console.error("check_material_availability error:", err);
    error.value = extractFrappeError(err, __("Hammadde uygunluk bilgileri alınamadı."));
    availability.value = null;
  } finally {
    if (requestId === latestRequestId) loading.value = false;
  }
}

async function performRelease(allowShortage: 0 | 1) {
  const targetWo = props.workOrder;
  if (releasing.value || !targetWo) return;
  releasing.value = true;
  releaseError.value = null;
  try {
    await callFrappe("erpnextkta.kta_shopfloor.api.release_work_order", {
      work_order: targetWo,
      allow_shortage: allowShortage,
    });
    showShortageModal.value = false;
    (window as any).frappe?.show_alert?.({
      message: __("İş emri başarıyla serbest bırakıldı"),
      indicator: "green",
    });
    if (props.workOrder === targetWo) {
      justReleased.value = true;
      await fetchAvailability();
    }
    emit("released", targetWo);
  } catch (err: any) {
    console.error("release_work_order error:", err);
    releaseError.value = extractFrappeError(
      err,
      __("İş emri serbest bırakılırken bir hata oluştu.")
    );
  } finally {
    releasing.value = false;
  }
}

function handleReleaseClick() {
  if (!props.workOrder || !isDraft.value || releasing.value || loading.value) return;
  releaseError.value = null;
  if (hasShortage.value) {
    showShortageModal.value = true;
    return;
  }
  const confirmMsg = __(
    '"{0}" numaralı iş emrini üretime serbest bırakmak istediğinize emin misiniz?',
    [props.workOrder]
  );
  if ((window as any).frappe?.confirm) {
    (window as any).frappe.confirm(confirmMsg, () => performRelease(0));
  } else if (window.confirm(confirmMsg)) {
    performRelease(0);
  }
}

function openAlternativesModal(item: MaterialAvailabilityItem) {
  activeAltItem.value = item;
  showAlternativesModal.value = true;
}

function closeAlternativesModal() {
  showAlternativesModal.value = false;
  activeAltItem.value = null;
}

function handleAlternativeApplied(updatedAvailability?: any) {
  closeAlternativesModal();
  emit("refresh");
  if (updatedAvailability?.items) availability.value = updatedAvailability;
  else fetchAvailability();
}

async function restoreDirectly(item: MaterialAvailabilityItem) {
  if (releasing.value || loading.value) return;
  const targetWo = props.workOrder;
  const rowName = item.row_name || item.item_code;
  const origItem = item.custom_original_item || "";
  const confirmMsg = __(
    '"{0}" satırındaki muadil hammadde yerine orijinal "{1}" koduna dönmek istediğinize emin misiniz?',
    [item.item_code, origItem]
  );
  const doRestore = async () => {
    loading.value = true;
    try {
      const res = await callFrappe<MaterialAvailabilityResponse>(
        "erpnextkta.kta_shopfloor.api.restore_work_order_original",
        { work_order: targetWo, row_name: rowName }
      );
      (window as any).frappe?.show_alert?.({
        message: __("Orijinal reçete hammaddesi ({0}) geri yüklendi.", [origItem]),
        indicator: "green",
      });
      emit("refresh");
      if (res?.items) availability.value = res;
      else await fetchAvailability();
    } catch (err: any) {
      console.error("restore_work_order_original error:", err);
      releaseError.value = extractFrappeError(
        err,
        __("Orijinal hammaddeye dönülürken bir hata oluştu.")
      );
    } finally {
      loading.value = false;
    }
  };
  if ((window as any).frappe?.confirm) (window as any).frappe.confirm(confirmMsg, doRestore);
  else if (window.confirm(confirmMsg)) doRestore();
}

function handleGlobalKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && showShortageModal.value && !releasing.value) {
    e.preventDefault();
    showShortageModal.value = false;
  }
}

watch(
  () => props.workOrder,
  (newWo, oldWo) => {
    if (newWo !== oldWo) {
      justReleased.value = false;
      releaseError.value = null;
      showShortageModal.value = false;
      showAlternativesModal.value = false;
      activeAltItem.value = null;
    }
    fetchAvailability();
  }
);

onMounted(() => {
  window.addEventListener("keydown", handleGlobalKeydown);
  fetchAvailability();
});
onUnmounted(() => window.removeEventListener("keydown", handleGlobalKeydown));
</script>

<template>
  <div class="release-panel">
    <div v-if="releaseError" class="panel-alert panel-alert-danger" role="alert">
      <div class="alert-left">
        <span aria-hidden="true">⚠️</span>
        <span>{{ releaseError }}</span>
      </div>
      <button type="button" class="alert-dismiss" @click="releaseError = null">✕</button>
    </div>

    <WorkOrderReleaseSummary
      :work-order="workOrder"
      :matching-context="matchingContext"
      :loading-context="loadingContext"
      :availability="availability"
      :loading="loading"
      :is-released="isReleased"
      :readiness-percent="readinessPercent"
      :is-fully-ready="isFullyReady"
      :has-shortage="hasShortage"
      :shortage-count="shortageCount"
      :has-critical-shortage="hasCriticalShortage"
      :critical-shortage-count="criticalShortageCount"
      :can-fulfill-via-transfer="canFulfillViaTransfer"
      @refresh-availability="fetchAvailability"
      @refresh-context="emit('refresh')"
      @qty-updated="emit('qty-updated', $event)"
      @availability-updated="availability = $event"
    />

    <section v-if="matchingContext" class="panel-card action-card">
      <div v-if="isStoppedOrClosed" class="stopped-banner">
        <div class="released-info">
          <span class="released-icon" aria-hidden="true">⛔</span>
          <div>
            <strong class="stopped-title">
              {{ __("Bu iş emri {0} durumundadır.", [__(matchingContext.status)]) }}
            </strong>
            <p class="released-sub">
              {{
                __(
                  "Durdurulmuş veya kapatılmış iş emirleri için serbest bırakma veya operasyon teyidi yapılamaz."
                )
              }}
            </p>
          </div>
        </div>
      </div>

      <div v-else-if="isCancelled" class="stopped-banner">
        <div class="released-info">
          <span class="released-icon" aria-hidden="true">🚫</span>
          <div>
            <strong class="stopped-title">{{ __("Bu iş emri iptal edilmiştir.") }}</strong>
          </div>
        </div>
      </div>

      <div v-else-if="isReleased" class="released-banner">
        <div class="released-info">
          <span class="released-icon" aria-hidden="true">✅</span>
          <div>
            <div class="released-title-row">
              <strong class="released-title">
                {{ __("Bu iş emri üretime serbest bırakılmıştır.") }}
              </strong>
              <span v-if="matchingContext.custom_released_with_shortage" class="shortage-release-tag">
                ⚠️ {{ __("Eksik Hammadde ile Serbest Bırakıldı") }}
              </span>
            </div>
            <p v-if="justReleased" class="released-sub">
              {{
                __(
                  "İş emri durumu güncellendi. Operasyon teyitlerini başlatmak için geçiş yapabilirsiniz."
                )
              }}
            </p>
          </div>
        </div>
        <button type="button" class="btn-switch-ops" @click="emit('switch-to-operations', workOrder)">
          📋 {{ __("Operasyon Teyidine Geç") }}
        </button>
      </div>

      <div v-else-if="isDraft" class="draft-release-bar">
        <div class="draft-info">
          <span class="draft-badge">{{ __("Taslak İş Emri") }}</span>
          <p class="draft-hint">
            {{
              hasShortage
                ? __(
                    "Eksik hammadde bulunuyor. İsterseniz uyarıyı onaylayarak serbest bırakabilirsiniz."
                  )
                : __(
                    "Tüm bileşen stokları uygun. İş emrini üretime serbest bırakabilirsiniz."
                  )
            }}
          </p>
        </div>
        <button
          type="button"
          class="btn-release-primary"
          :disabled="loading || releasing || !availability"
          @click="handleReleaseClick"
        >
          <span v-if="releasing" class="btn-spinner" aria-hidden="true" />
          <span v-else aria-hidden="true">🚀</span>
          <span>
            {{ releasing ? __("Serbest Bırakılıyor…") : __("İş Emrini Serbest Bırak (Release)") }}
          </span>
        </button>
      </div>
    </section>

    <WorkOrderMaterialMatrix
      :items="items"
      :availability="availability"
      :loading="loading"
      :error="error"
      :is-released="isReleased"
      :is-draft="isDraft"
      :is-wip-rework="isWipRework"
      @retry="fetchAvailability"
      @open-alternatives="openAlternativesModal"
      @restore-original="restoreDirectly"
      @open-line-transfers="emit('open-line-transfers', $event)"
    />

    <WorkOrderShortageModal
      :show="showShortageModal"
      :releasing="releasing"
      :release-error="releaseError"
      :shortage-items="shortageItems"
      :can-fulfill-via-transfer="canFulfillViaTransfer"
      @close="showShortageModal = false"
      @force-release="performRelease(1)"
      @clear-error="releaseError = null"
    />

    <ItemAlternativesModal
      :show="showAlternativesModal"
      :work-order="workOrder"
      :row-name="activeAltItem?.row_name || activeAltItem?.item_code || ''"
      :item-code="activeAltItem?.item_code || ''"
      :item-name="activeAltItem?.item_name || ''"
      :custom-original-item="activeAltItem?.custom_original_item || null"
      :is-alternative="Boolean(activeAltItem?.is_alternative)"
      :can-swap="activeAltItem?.can_swap ?? true"
      @close="closeAlternativesModal"
      @applied="handleAlternativeApplied"
    />
  </div>
</template>

<style scoped>
.release-panel { display: flex; flex-direction: column; gap: 1.15rem; }
.panel-card { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; padding: 1.25rem 1.35rem; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04); }
[data-theme="dark"] .panel-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.panel-alert { display: flex; justify-content: space-between; align-items: center; padding: 0.85rem 1.1rem; border-radius: 0.65rem; font-size: 0.85rem; font-weight: 600; }
.panel-alert-danger { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
[data-theme="dark"] .panel-alert-danger { background: rgba(239, 68, 68, 0.15); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.alert-left { display: flex; align-items: center; gap: 0.6rem; }
.alert-dismiss { background: none; border: none; color: inherit; cursor: pointer; font-size: 1rem; opacity: 0.7; }
.action-card { padding: 1rem 1.35rem; }
.released-banner, .draft-release-bar, .stopped-banner { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 1rem; }
.released-info { display: flex; align-items: center; gap: 0.75rem; }
.released-icon { font-size: 1.4rem; }
.released-title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem; }
.released-title { display: block; font-size: 0.92rem; color: #15803d; }
[data-theme="dark"] .released-title { color: #4ade80; }
.shortage-release-tag { font-size: 0.72rem; font-weight: 700; padding: 0.14rem 0.55rem; border-radius: 9999px; background: #fef3c7; color: #b45309; }
[data-theme="dark"] .shortage-release-tag { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
.stopped-title { display: block; font-size: 0.92rem; color: #b91c1c; }
[data-theme="dark"] .stopped-title { color: #fca5a5; }
.released-sub { margin: 0.15rem 0 0; font-size: 0.8rem; color: var(--text-muted, #64748b); }
.btn-switch-ops { padding: 0.6rem 1.15rem; background: #2563eb; color: #ffffff; border: none; border-radius: 0.5rem; font-size: 0.86rem; font-weight: 700; cursor: pointer; }
.draft-info { display: flex; flex-direction: column; gap: 0.2rem; }
.draft-badge { align-self: flex-start; font-size: 0.7rem; font-weight: 700; text-transform: uppercase; padding: 0.12rem 0.5rem; border-radius: 0.35rem; background: #fef3c7; color: #b45309; }
[data-theme="dark"] .draft-badge { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
.draft-hint { margin: 0; font-size: 0.82rem; color: var(--text-muted, #64748b); }
.btn-release-primary { display: inline-flex; align-items: center; gap: 0.5rem; padding: 0.65rem 1.25rem; background: #16a34a; color: #ffffff; border: none; border-radius: 0.55rem; font-size: 0.88rem; font-weight: 700; cursor: pointer; }
.btn-release-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-spinner { width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.35); border-top-color: #ffffff; border-radius: 50%; animation: spin 0.75s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
