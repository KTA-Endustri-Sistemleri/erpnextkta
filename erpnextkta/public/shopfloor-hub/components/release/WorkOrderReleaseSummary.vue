<script setup lang="ts">
import { ref, computed, nextTick, watch } from "vue";
import type { MaterialAvailabilityResponse, WorkOrderContext } from "../../types";
import {
  callFrappe,
  extractFrappeError,
  formatQtyDisplay,
  getReworkReasonLabel,
  getReworkScopeLabel,
} from "../../utils/reworkHelpers";
import WorkOrderPrintButton from "../WorkOrderPrintButton.vue";
import ReworkBadge from "../rework/ReworkBadge.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    workOrder: string;
    matchingContext: WorkOrderContext | null;
    loadingContext: boolean;
    availability: MaterialAvailabilityResponse | null;
    loading: boolean;
    isReleased: boolean;
    readinessPercent: number;
    isFullyReady: boolean;
    hasShortage: boolean;
    shortageCount: number;
    hasCriticalShortage: boolean;
    criticalShortageCount: number;
    canFulfillViaTransfer: boolean;
    canWrite?: boolean;
  }>(),
  { canWrite: true }
);

const emit = defineEmits<{
  (e: "refresh-availability"): void;
  (e: "refresh-context"): void;
  (e: "qty-updated", qty: number): void;
  (e: "availability-updated", res: MaterialAvailabilityResponse): void;
}>();

const copied = ref(false);
const editingQty = ref(false);
const tempQty = ref(0);
const savingQty = ref(false);
const qtyInputRef = ref<HTMLInputElement | null>(null);

const statusLabel = computed(() => props.matchingContext?.status || "");
const statusClass = computed(() => `status-${statusLabel.value.toLowerCase().replace(/\s+/g, "-")}`);
const targetQty = computed(() => Number(props.matchingContext?.qty ?? 0));
const targetUom = computed(() => props.matchingContext?.stock_uom || __("Adet"));
const isRework = computed(() => Number(props.matchingContext?.custom_is_rework || 0) === 1);

watch(
  () => props.workOrder,
  () => {
    editingQty.value = false;
  }
);

function copyWorkOrderNumber() {
  if (!props.workOrder) return;
  navigator.clipboard?.writeText(props.workOrder);
  copied.value = true;
  setTimeout(() => {
    copied.value = false;
  }, 1800);
}

function startEditQty() {
  tempQty.value = targetQty.value;
  editingQty.value = true;
  nextTick(() => {
    qtyInputRef.value?.focus();
    qtyInputRef.value?.select();
  });
}

function cancelEditQty() {
  editingQty.value = false;
}

async function saveQty() {
  if (!tempQty.value || tempQty.value <= 0 || savingQty.value) return;
  savingQty.value = true;
  try {
    const res = await callFrappe<MaterialAvailabilityResponse>(
      "erpnextkta.kta_shopfloor.api.update_work_order_quantity",
      { work_order: props.workOrder, qty: tempQty.value }
    );
    (window as any).frappe?.show_alert?.({
      message: __("Hedef miktar güncellendi: {0}", [tempQty.value]),
      indicator: "green",
    });
    editingQty.value = false;
    if (res && res.items) emit("availability-updated", res);
    emit("refresh-context");
    emit("qty-updated", tempQty.value);
  } catch (err: any) {
    console.error("update_work_order_quantity error:", err);
    (window as any).frappe?.show_alert?.({
      message: extractFrappeError(err, __("Hedef miktar güncellenirken bir hata oluştu.")),
      indicator: "red",
    });
  } finally {
    savingQty.value = false;
  }
}
</script>

<template>
  <section class="panel-card summary-banner">
    <div class="summary-top">
      <div class="wo-identity">
        <div class="wo-chip-wrapper">
          <a
            :href="`/app/work-order/${workOrder}`"
            target="_blank"
            class="wo-badge-link"
            :title="__('İş Emrini Yeni Sekmede Aç')"
          >
            <span class="wo-icon" aria-hidden="true">⚡</span>
            <span class="wo-text">{{ workOrder }}</span>
            <span class="external-icon" aria-hidden="true">↗</span>
          </a>
          <button
            type="button"
            class="btn-copy-chip"
            :title="__('Numarayı Kopyala')"
            @click="copyWorkOrderNumber"
          >
            <span v-if="copied" class="copied-text">{{ __("Kopyalandı!") }}</span>
            <span v-else aria-hidden="true">📋</span>
          </button>
        </div>

        <span v-if="matchingContext && statusLabel" class="status-pill" :class="statusClass">
          <span class="status-dot" />
          {{ __(statusLabel) }}
        </span>
        <span v-else-if="loadingContext" class="skeleton-pill" aria-hidden="true" />

        <ReworkBadge
          v-if="isRework && matchingContext"
          :is-rework="matchingContext.custom_is_rework"
          :scope="matchingContext.custom_rework_scope"
          :reason="matchingContext.custom_rework_reason"
          :show-details="true"
        />
      </div>

      <div class="summary-actions">
        <WorkOrderPrintButton v-if="workOrder" :work-order="workOrder" />
        <button
          type="button"
          class="btn-refresh-matrix"
          :disabled="loading"
          :title="__('Stok Durumunu Yenile')"
          @click="emit('refresh-availability')"
        >
          <span :class="{ spinning: loading }">↻</span>
          <span>{{ __("Stok Yenile") }}</span>
        </button>
      </div>
    </div>

    <div v-if="isRework && matchingContext" class="rework-meta-grid">
      <div class="rework-meta-item">
        <span class="meta-lbl">{{ __("Rework Kapsamı") }}</span>
        <strong>{{ getReworkScopeLabel(matchingContext.custom_rework_scope, __) }}</strong>
      </div>
      <div class="rework-meta-item">
        <span class="meta-lbl">{{ __("Revizyon Nedeni") }}</span>
        <strong>{{ getReworkReasonLabel(matchingContext.custom_rework_reason, __) }}</strong>
      </div>
      <div v-if="matchingContext.custom_non_conformance" class="rework-meta-item">
        <span class="meta-lbl">{{ __("Uygunsuzluk (NC)") }}</span>
        <a
          :href="`/app/non-conformance/${encodeURIComponent(matchingContext.custom_non_conformance)}`"
          target="_blank"
          class="meta-link"
        >
          {{ matchingContext.custom_non_conformance }} ↗
        </a>
      </div>
      <div v-if="matchingContext.custom_parent_work_order" class="rework-meta-item">
        <span class="meta-lbl">{{ __("Ana İş Emri") }}</span>
        <a
          :href="`/app/work-order/${encodeURIComponent(matchingContext.custom_parent_work_order)}`"
          target="_blank"
          class="meta-link"
        >
          {{ matchingContext.custom_parent_work_order }} ↗
        </a>
      </div>
      <div
        v-if="matchingContext.custom_rework_scope === 'Finished Good'"
        class="rework-meta-item"
      >
        <span class="meta-lbl">{{ __("Kaynak Depo / Parti") }}</span>
        <strong>
          {{ matchingContext.custom_rework_source_warehouse || "—" }}
          ({{ matchingContext.custom_rework_source_batch || __("Otomatik FIFO") }})
        </strong>
      </div>
    </div>

    <div
      v-else-if="matchingContext?.open_linked_rework_wos?.length"
      class="linked-rework-banner"
      role="status"
    >
      <span>⚠️</span>
      <span>
        {{
          __(
            "Bu İş Emrine bağlı açık Yarımamul (WIP) Rework İş Emirleri bulunmaktadır: {0}",
            [matchingContext.open_linked_rework_wos.join(", ")]
          )
        }}
      </span>
    </div>

    <div class="summary-details">
      <div class="detail-item detail-product">
        <span class="detail-label">{{ __("Üretilecek Mamul") }}</span>
        <div v-if="matchingContext" class="detail-product-val">
          <span class="product-code">{{ matchingContext.item_code || "—" }}</span>
          <span
            v-if="matchingContext.item_name && matchingContext.item_name !== matchingContext.item_code"
            class="product-name"
          >
            {{ matchingContext.item_name }}
          </span>
        </div>
        <div v-else-if="loadingContext" class="skeleton-stack" aria-hidden="true">
          <span class="skeleton-line skeleton-w-md" />
          <span class="skeleton-line skeleton-w-lg" />
        </div>
        <div v-else class="detail-product-val"><span class="product-code">—</span></div>
      </div>

      <div class="detail-item detail-qty">
        <span class="detail-label">{{ __("Hedef Miktar") }}</span>
        <div v-if="matchingContext" class="detail-qty-val">
          <div v-if="editingQty" class="qty-edit-inline">
            <input
              ref="qtyInputRef"
              v-model.number="tempQty"
              type="number"
              min="1"
              step="any"
              class="qty-edit-input"
              :disabled="savingQty"
              @keydown.enter.prevent="saveQty"
              @keydown.esc.prevent="cancelEditQty"
            />
            <span class="uom-chip">{{ targetUom }}</span>
            <button
              type="button"
              class="btn-qty-save"
              :disabled="savingQty || !tempQty || tempQty <= 0"
              :title="__('Kaydet')"
              @click="saveQty"
            >
              <span v-if="savingQty" class="btn-spinner-xs" aria-hidden="true" />
              <span v-else aria-hidden="true">✓</span>
            </button>
            <button
              type="button"
              class="btn-qty-cancel"
              :disabled="savingQty"
              :title="__('İptal')"
              @click="cancelEditQty"
            >
              ✕
            </button>
          </div>
          <template v-else>
            <strong>{{ formatQtyDisplay(targetQty) }}</strong>
            <span class="uom-chip">{{ targetUom }}</span>
            <button
              v-if="!isReleased && matchingContext.docstatus === 0 && canWrite"
              type="button"
              class="btn-edit-qty"
              :title="__('Hedef Miktarı Düzenle')"
              @click="startEditQty"
            >
              ✏️
            </button>
          </template>
        </div>
        <div v-else-if="loadingContext" class="skeleton-qty" aria-hidden="true">
          <span class="skeleton-line skeleton-w-sm" />
        </div>
        <div v-else class="detail-qty-val"><strong>—</strong></div>
      </div>
    </div>

    <div class="readiness-box">
      <div class="readiness-header">
        <span class="readiness-title">{{ __("Genel Hammadde Hazırlık Durumu") }}</span>
        <span v-if="loading && !availability" class="readiness-badge badge-neutral">
          {{ __("Kontrol Ediliyor…") }}
        </span>
        <span v-else-if="isFullyReady" class="readiness-badge badge-ready">
          {{ __("%{0} Hazır (Tüm bileşenler mevcut)", [readinessPercent]) }}
        </span>
        <span v-else-if="availability" class="readiness-badge badge-shortage">
          ⚠️ {{ __("%{0} Hazır ({1} Kalem Eksik)", [readinessPercent, shortageCount]) }}
        </span>
      </div>
      <div class="readiness-track">
        <div
          class="readiness-fill"
          :class="{
            'fill-ready': isFullyReady,
            'fill-warning': hasShortage && readinessPercent >= 50,
            'fill-danger': hasShortage && readinessPercent < 50,
          }"
          :style="{ width: (availability ? readinessPercent : 0) + '%' }"
        />
      </div>
    </div>

    <div
      v-if="availability && !loading"
      class="availability-banner"
      :class="{
        'banner-critical': hasCriticalShortage,
        'banner-transfer': !hasCriticalShortage && canFulfillViaTransfer,
        'banner-ready': !hasCriticalShortage && !canFulfillViaTransfer,
      }"
      role="status"
    >
      <div v-if="hasCriticalShortage" class="banner-content">
        <span class="banner-icon" aria-hidden="true">⚠️</span>
        <span>
          {{
            __(
              "Kritik hammadde eksikliği mevcut. {0} kalem fabrika genelinde temin edilememiştir.",
              [criticalShortageCount]
            )
          }}
        </span>
      </div>
      <div v-else-if="canFulfillViaTransfer" class="banner-content">
        <span class="banner-icon" aria-hidden="true">ℹ️</span>
        <span>
          {{
            __(
              "Hatta eksik olan malzemeler Merkez/Diğer depolarda mevcuttur. Hat transferi yapılarak üretime hazır hale getirilebilir."
            )
          }}
        </span>
      </div>
      <div v-else class="banner-content">
        <span class="banner-icon" aria-hidden="true">✅</span>
        <span>{{ __("Tüm hammaddeler hatta kullanıma hazır.") }}</span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.panel-card { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; padding: 1.25rem 1.35rem; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04); }
[data-theme="dark"] .panel-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.summary-banner { display: flex; flex-direction: column; gap: 1rem; }
.summary-top { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem; }
.wo-identity, .summary-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 0.6rem; }
.wo-chip-wrapper { display: inline-flex; align-items: center; background: rgba(37, 99, 235, 0.08); border: 1px solid rgba(37, 99, 235, 0.22); border-radius: 0.6rem; padding: 0.2rem 0.4rem 0.2rem 0.75rem; gap: 0.4rem; }
.wo-badge-link { display: inline-flex; align-items: center; gap: 0.4rem; font-size: 1.05rem; font-weight: 800; color: #2563eb; text-decoration: none; }
[data-theme="dark"] .wo-badge-link { color: #60a5fa; }
.external-icon { font-size: 0.8rem; opacity: 0.7; }
.btn-copy-chip { background: transparent; border: none; cursor: pointer; padding: 0.25rem 0.4rem; border-radius: 0.35rem; color: #2563eb; font-size: 0.85rem; }
.copied-text { font-size: 0.72rem; font-weight: 700; color: #16a34a; }
.status-pill { display: inline-flex; align-items: center; gap: 0.4rem; padding: 0.26rem 0.75rem; border-radius: 9999px; font-size: 0.73rem; font-weight: 700; text-transform: uppercase; }
.status-dot { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.status-draft { background: #fef3c7; color: #b45309; }
.status-not-started { background: #f1f5f9; color: #475569; }
.status-in-process { background: #dbeafe; color: #1d4ed8; }
.status-completed { background: #dcfce7; color: #15803d; }
.status-stopped, .status-closed, .status-cancelled { background: #fee2e2; color: #b91c1c; }
[data-theme="dark"] .status-draft { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
[data-theme="dark"] .status-not-started { background: rgba(148, 163, 184, 0.2); color: #cbd5e1; }
[data-theme="dark"] .status-in-process { background: rgba(59, 130, 246, 0.2); color: #93c5fd; }
[data-theme="dark"] .status-completed { background: rgba(34, 197, 94, 0.2); color: #4ade80; }
[data-theme="dark"] .status-stopped, [data-theme="dark"] .status-closed, [data-theme="dark"] .status-cancelled { background: rgba(239, 68, 68, 0.2); color: #fca5a5; }
.btn-refresh-matrix { display: inline-flex; align-items: center; gap: 0.35rem; padding: 0.4rem 0.75rem; background: var(--bg-color, #f8fafc); border: 1px solid var(--border-color, #cbd5e1); border-radius: 0.45rem; font-size: 0.78rem; font-weight: 700; color: var(--text-muted, #475569); cursor: pointer; }
.spinning { display: inline-block; animation: spin 0.8s linear infinite; }
.rework-meta-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 0.65rem; padding: 0.7rem 0.9rem; border-radius: 0.6rem; background: rgba(234, 88, 12, 0.06); border: 1px solid rgba(234, 88, 12, 0.25); }
[data-theme="dark"] .rework-meta-grid { background: rgba(249, 115, 22, 0.12); border-color: rgba(251, 146, 60, 0.3); }
.rework-meta-item { display: flex; flex-direction: column; gap: 0.15rem; font-size: 0.8rem; min-width: 0; }
.meta-lbl { font-size: 0.68rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted, #64748b); }
.meta-link { font-weight: 700; color: #2563eb; text-decoration: none; }
.meta-link:hover { text-decoration: underline; }
[data-theme="dark"] .meta-link { color: #60a5fa; }
.linked-rework-banner { display: flex; align-items: center; gap: 0.55rem; padding: 0.65rem 0.9rem; border-radius: 0.55rem; background: #fffbeb; border: 1px solid #fde68a; color: #92400e; font-size: 0.8rem; font-weight: 600; }
[data-theme="dark"] .linked-rework-banner { background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.32); color: #fcd34d; }
.summary-details { display: flex; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; gap: 1rem; padding: 0.75rem 1rem; background: var(--bg-color, #f8fafc); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.65rem; }
[data-theme="dark"] .summary-details { background: rgba(255, 255, 255, 0.03); }
.detail-item { display: flex; flex-direction: column; gap: 0.2rem; }
.detail-label { font-size: 0.72rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted, #64748b); }
.detail-product-val { display: flex; flex-direction: column; gap: 0.1rem; }
.product-code { font-size: 1rem; font-weight: 800; color: var(--text-color, #0f172a); }
.product-name { font-size: 0.84rem; color: var(--text-muted, #64748b); }
.detail-qty-val { display: flex; align-items: center; gap: 0.45rem; font-size: 1.25rem; font-weight: 800; color: var(--text-color, #0f172a); }
.uom-chip { font-size: 0.74rem; font-weight: 700; padding: 0.15rem 0.5rem; border-radius: 0.35rem; background: rgba(37, 99, 235, 0.1); color: #2563eb; }
.btn-edit-qty { background: transparent; border: none; font-size: 0.9rem; cursor: pointer; opacity: 0.75; }
.qty-edit-inline { display: inline-flex; align-items: center; gap: 0.4rem; }
.qty-edit-input { width: 90px; padding: 0.25rem 0.5rem; font-size: 1rem; font-weight: 700; color: var(--text-color, #0f172a); background: var(--card-bg, #ffffff); border: 1.5px solid #2563eb; border-radius: 0.4rem; }
.btn-qty-save, .btn-qty-cancel { width: 28px; height: 28px; border-radius: 0.4rem; font-size: 0.85rem; font-weight: 700; cursor: pointer; border: none; }
.btn-qty-save { background: #16a34a; color: #ffffff; }
.btn-qty-cancel { background: var(--bg-color, #f1f5f9); color: var(--text-muted, #64748b); border: 1px solid var(--border-color, #cbd5e1); }
.btn-spinner-xs { width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.3); border-top-color: #ffffff; border-radius: 50%; animation: spin 0.8s linear infinite; display: inline-block; }
.readiness-box { display: flex; flex-direction: column; gap: 0.5rem; }
.readiness-header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem; }
.readiness-title { font-size: 0.78rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted, #64748b); }
.readiness-badge { font-size: 0.78rem; font-weight: 700; padding: 0.2rem 0.65rem; border-radius: 9999px; }
.badge-neutral { background: var(--bg-color, #f1f5f9); color: var(--text-muted, #475569); }
.badge-ready { background: #dcfce7; color: #15803d; }
.badge-shortage { background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; }
[data-theme="dark"] .badge-ready { background: rgba(34, 197, 94, 0.2); color: #4ade80; }
[data-theme="dark"] .badge-shortage { background: rgba(239, 68, 68, 0.2); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.readiness-track { height: 10px; background: #e2e8f0; border-radius: 9999px; overflow: hidden; }
[data-theme="dark"] .readiness-track { background: rgba(255, 255, 255, 0.1); }
.readiness-fill { height: 100%; border-radius: 9999px; transition: width 0.35s ease; }
.fill-ready { background: linear-gradient(90deg, #16a34a 0%, #22c55e 100%); }
.fill-warning { background: linear-gradient(90deg, #d97706 0%, #f59e0b 100%); }
.fill-danger { background: linear-gradient(90deg, #dc2626 0%, #ef4444 100%); }
.availability-banner { display: flex; align-items: center; padding: 0.85rem 1.1rem; border-radius: 0.65rem; font-size: 0.84rem; font-weight: 600; }
.banner-content { display: flex; align-items: center; gap: 0.6rem; }
.banner-ready { background: #f0fdf4; border: 1px solid #bbf7d0; color: #166534; }
.banner-transfer { background: #fffbeb; border: 1px solid #fde68a; color: #92400e; }
.banner-critical { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
[data-theme="dark"] .banner-ready { background: rgba(34, 197, 94, 0.16); border-color: rgba(74, 222, 128, 0.3); color: #86efac; }
[data-theme="dark"] .banner-transfer { background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.3); color: #fcd34d; }
[data-theme="dark"] .banner-critical { background: rgba(239, 68, 68, 0.16); border-color: rgba(248, 113, 113, 0.3); color: #fca5a5; }
.skeleton-pill, .skeleton-line { display: inline-block; border-radius: 9999px; background: rgba(148, 163, 184, 0.22); }
.skeleton-pill { width: 88px; height: 24px; }
.skeleton-stack { display: flex; flex-direction: column; gap: 0.35rem; }
.skeleton-line { height: 14px; border-radius: 0.35rem; }
.skeleton-w-sm { width: 72px; height: 20px; }
.skeleton-w-md { width: 140px; }
.skeleton-w-lg { width: 210px; height: 12px; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
