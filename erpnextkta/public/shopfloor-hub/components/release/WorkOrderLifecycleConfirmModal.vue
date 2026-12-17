<script setup lang="ts">
import { computed, onMounted, onUnmounted } from "vue";
import type { WorkOrderLifecycleState } from "../../types";
import ReworkBadge from "../rework/ReworkBadge.vue";

const __ = (...args: any[]) => (window as any).__(...args);

export type LifecycleModalMode = "cancel" | "delete" | "cancel_and_delete";

const props = withDefaults(
  defineProps<{
    show: boolean;
    mode: LifecycleModalMode;
    workOrder: string;
    isRework?: boolean;
    lifecycle?: WorkOrderLifecycleState | null;
    submitting?: boolean;
    error?: string | null;
  }>(),
  {
    isRework: false,
    lifecycle: null,
    submitting: false,
    error: null,
  }
);

const emit = defineEmits<{
  (e: "close"): void;
  (e: "confirm"): void;
}>();

const title = computed(() => {
  if (props.mode === "cancel") return __("İş Emrini İptal Et");
  if (props.mode === "cancel_and_delete") return __("İş Emrini İptal Et ve Sil");
  return __("İş Emrini Kalıcı Olarak Sil");
});

const confirmButtonLabel = computed(() => {
  if (props.submitting) {
    if (props.mode === "cancel") return __("İptal Ediliyor…");
    if (props.mode === "cancel_and_delete") return __("İptal Ediliyor ve Siliniyor…");
    return __("Siliniyor…");
  }
  if (props.mode === "cancel") return __("İptal Et");
  if (props.mode === "cancel_and_delete") return __("İptal Et ve Sil");
  return __("Kalıcı Olarak Sil");
});

const untouchedJobCards = computed(() => Number(props.lifecycle?.untouched_job_cards_count || 0));
const unusedBatches = computed(() => Number(props.lifecycle?.unused_batches_count || 0));
const unusedSerialNos = computed(() => Number(props.lifecycle?.unused_serial_nos_count || 0));
const hasCleanupCounts = computed(
  () =>
    props.mode !== "cancel" &&
    (untouchedJobCards.value > 0 || unusedBatches.value > 0 || unusedSerialNos.value > 0)
);

function handleClose() {
  if (!props.submitting) emit("close");
}

function handleKeydown(e: KeyboardEvent) {
  if (e.key === "Escape" && props.show && !props.submitting) {
    e.preventDefault();
    emit("close");
  }
}

onMounted(() => window.addEventListener("keydown", handleKeydown));
onUnmounted(() => window.removeEventListener("keydown", handleKeydown));
</script>

<template>
  <Teleport to="body">
    <div v-if="show" class="lc-modal-backdrop" @click.self="handleClose">
      <div class="lc-modal" role="dialog" aria-modal="true" :aria-label="title">
        <header class="lc-modal-header" :class="{ 'is-danger': mode !== 'cancel' }">
          <div class="lc-header-title-wrap">
            <span aria-hidden="true">{{ mode === "cancel" ? "🚫" : "🗑️" }}</span>
            <h3 class="lc-modal-title">{{ title }}</h3>
          </div>
          <button
            type="button"
            class="lc-btn-close"
            :disabled="submitting"
            :title="__('Kapat')"
            @click="handleClose"
          >
            ✕
          </button>
        </header>

        <div class="lc-modal-body">
          <div class="lc-wo-summary">
            <span class="lc-wo-label">{{ __("İş Emri") }}</span>
            <div class="lc-wo-badges">
              <strong class="lc-wo-name">{{ workOrder }}</strong>
              <ReworkBadge v-if="isRework" :is-rework="1" compact />
            </div>
          </div>

          <p v-if="mode === 'cancel'" class="lc-desc">
            {{ __("İş emri iptal edilecek ve durumu İptal Edildi olacaktır.") }}
          </p>
          <p v-else-if="mode === 'delete'" class="lc-desc">
            {{ __("İş emri kalıcı olarak silinecektir.") }}
          </p>
          <p v-else class="lc-desc">
            {{ __("İş emri tek adımda önce iptal edilip ardından kalıcı olarak silinecektir.") }}
          </p>

          <div v-if="hasCleanupCounts" class="lc-cleanup-box">
            <p v-if="untouchedJobCards > 0" class="lc-cleanup-item">
              {{ __("Bağlı {0} adet işlem görmemiş taslak iş kartı da temizlenecektir.", [untouchedJobCards]) }}
            </p>
            <p v-if="unusedBatches > 0" class="lc-cleanup-item">
              {{ __("Bağlı {0} adet kullanılmamış parti kaydı da temizlenecektir.", [unusedBatches]) }}
            </p>
            <p v-if="unusedSerialNos > 0" class="lc-cleanup-item">
              {{ __("Bağlı {0} adet kullanılmamış seri numarası kaydı da temizlenecektir.", [unusedSerialNos]) }}
            </p>
          </div>

          <div v-if="error" class="lc-error-box" role="alert">
            <span aria-hidden="true">⚠️</span>
            <span>{{ error }}</span>
          </div>
        </div>

        <footer class="lc-modal-footer">
          <button
            type="button"
            class="lc-btn lc-btn-cancel"
            :disabled="submitting"
            @click="handleClose"
          >
            {{ __("Vazgeç") }}
          </button>
          <button
            type="button"
            class="lc-btn"
            :class="mode === 'cancel' ? 'lc-btn-warning' : 'lc-btn-danger'"
            :disabled="submitting"
            @click="emit('confirm')"
          >
            <span v-if="submitting" class="lc-spinner" aria-hidden="true" />
            <span>{{ confirmButtonLabel }}</span>
          </button>
        </footer>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.lc-modal-backdrop { position: fixed; inset: 0; z-index: 1065; background: rgba(15, 23, 42, 0.62); backdrop-filter: blur(4px); display: flex; align-items: center; justify-content: center; padding: 0.85rem; }
.lc-modal { width: 100%; max-width: 500px; max-height: 90vh; display: flex; flex-direction: column; background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; box-shadow: 0 24px 50px rgba(15, 23, 42, 0.28); overflow: hidden; }
[data-theme="dark"] .lc-modal { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.14)); color: #f8fafc; }
.lc-modal-header { display: flex; justify-content: space-between; align-items: center; gap: 0.6rem; padding: 0.95rem 1.15rem; background: #fffbeb; border-bottom: 1px solid #fde68a; color: #b45309; }
.lc-modal-header.is-danger { background: #fef2f2; border-bottom-color: #fecaca; color: #b91c1c; }
[data-theme="dark"] .lc-modal-header { background: rgba(245, 158, 11, 0.16); border-bottom-color: rgba(251, 191, 36, 0.3); color: #fcd34d; }
[data-theme="dark"] .lc-modal-header.is-danger { background: rgba(239, 68, 68, 0.18); border-bottom-color: rgba(248, 113, 113, 0.32); color: #fca5a5; }
.lc-header-title-wrap { display: flex; align-items: center; gap: 0.5rem; min-width: 0; }
.lc-modal-title { margin: 0; font-size: 0.98rem; font-weight: 800; }
.lc-btn-close { background: transparent; border: none; color: inherit; font-size: 1.1rem; cursor: pointer; padding: 0.15rem 0.3rem; }
.lc-btn-close:disabled { opacity: 0.5; cursor: not-allowed; }
.lc-modal-body { padding: 1.1rem 1.15rem; overflow-y: auto; display: flex; flex-direction: column; gap: 0.85rem; }
.lc-wo-summary { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem; padding: 0.65rem 0.85rem; border-radius: 0.55rem; background: var(--bg-color, #f8fafc); border: 1px solid var(--border-color, #e2e8f0); }
[data-theme="dark"] .lc-wo-summary { background: rgba(255, 255, 255, 0.04); border-color: rgba(255, 255, 255, 0.12); }
.lc-wo-label { font-size: 0.72rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted, #64748b); }
.lc-wo-badges { display: flex; align-items: center; flex-wrap: wrap; gap: 0.45rem; }
.lc-wo-name { font-size: 0.92rem; font-weight: 800; color: #2563eb; }
[data-theme="dark"] .lc-wo-name { color: #60a5fa; }
.lc-desc { margin: 0; font-size: 0.88rem; line-height: 1.5; }
.lc-cleanup-box { display: flex; flex-direction: column; gap: 0.3rem; padding: 0.7rem 0.85rem; border-radius: 0.5rem; background: #fffbeb; border: 1px solid #fde68a; color: #92400e; font-size: 0.8rem; }
[data-theme="dark"] .lc-cleanup-box { background: rgba(245, 158, 11, 0.14); border-color: rgba(251, 191, 36, 0.3); color: #fcd34d; }
.lc-cleanup-item { margin: 0; }
.lc-error-box { display: flex; align-items: flex-start; gap: 0.45rem; padding: 0.7rem 0.85rem; border-radius: 0.5rem; background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c; font-size: 0.82rem; font-weight: 600; }
[data-theme="dark"] .lc-error-box { background: rgba(239, 68, 68, 0.16); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.lc-modal-footer { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 0.6rem; padding: 0.85rem 1.15rem; border-top: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); }
[data-theme="dark"] .lc-modal-footer { background: rgba(255, 255, 255, 0.03); border-top-color: rgba(255, 255, 255, 0.1); }
.lc-btn { display: inline-flex; align-items: center; justify-content: center; gap: 0.4rem; padding: 0.52rem 1rem; border-radius: 0.5rem; font-size: 0.84rem; font-weight: 700; cursor: pointer; border: none; }
.lc-btn:disabled { opacity: 0.55; cursor: not-allowed; }
.lc-btn-cancel { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1); color: var(--text-muted, #475569); }
[data-theme="dark"] .lc-btn-cancel { background: #14181d; border-color: rgba(255, 255, 255, 0.18); color: #cbd5e1; }
.lc-btn-warning { background: #d97706; color: #ffffff; }
.lc-btn-warning:hover:not(:disabled) { background: #b45309; }
.lc-btn-danger { background: #dc2626; color: #ffffff; }
.lc-btn-danger:hover:not(:disabled) { background: #b91c1c; }
.lc-spinner { width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.35); border-top-color: #ffffff; border-radius: 50%; animation: spin 0.75s linear infinite; }
@media (max-width: 420px) { .lc-modal-footer .lc-btn { flex: 1 1 100%; } }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
