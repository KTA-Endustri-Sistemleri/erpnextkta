<script setup lang="ts">
import { computed } from "vue";
import type { WorkOrderContext, WorkOrderLifecycleBlocker } from "../../types";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    workOrder: string;
    matchingContext: WorkOrderContext;
    isDraft: boolean;
    isStoppedOrClosed: boolean;
    isCancelled: boolean;
    isCompleted: boolean;
    isReleased: boolean;
    justReleased: boolean;
    hasShortage: boolean;
    availabilityReady: boolean;
    loading: boolean;
    releasing: boolean;
    mutating?: boolean;
  }>(),
  { mutating: false }
);

const emit = defineEmits<{
  (e: "release"): void;
  (e: "switch-to-operations", workOrderName: string): void;
  (e: "open-confirmations", workOrderName: string): void;
  (e: "request-lifecycle-action", mode: "cancel" | "delete" | "cancel_and_delete"): void;
}>();

const permissions = computed(() => props.matchingContext.permissions);
const canSubmit = computed(() => Boolean(permissions.value?.submit));
const canCancel = computed(() => Boolean(permissions.value?.cancel));
const canDelete = computed(() => Boolean(permissions.value?.delete));

const lifecycle = computed(() => props.matchingContext.lifecycle);
const canCancelNow = computed(() => Boolean(lifecycle.value?.can_cancel_now));
const canDeleteNow = computed(() => Boolean(lifecycle.value?.can_delete_now));
const cancelBlockers = computed<WorkOrderLifecycleBlocker[]>(
  () => lifecycle.value?.cancel_blockers || []
);
const deleteBlockers = computed<WorkOrderLifecycleBlocker[]>(
  () => lifecycle.value?.delete_blockers || []
);
const canCancelAndDeleteNow = computed(
  () => canCancelNow.value && deleteBlockers.value.length === 0
);
const activeConfirmationsCount = computed(() =>
  Number(lifecycle.value?.active_confirmations_count || 0)
);

const releasedBlockersToShow = computed<WorkOrderLifecycleBlocker[]>(() => {
  const list: WorkOrderLifecycleBlocker[] = [];
  if (canCancel.value && cancelBlockers.value.length > 0) {
    list.push(...cancelBlockers.value);
  }
  if (
    canCancel.value &&
    canDelete.value &&
    canCancelNow.value &&
    deleteBlockers.value.length > 0
  ) {
    list.push(...deleteBlockers.value);
  }
  return list;
});

const showReleasedBlockerBox = computed(() => releasedBlockersToShow.value.length > 0);
</script>

<template>
  <section class="panel-card action-card">
    <div v-if="isStoppedOrClosed" class="action-row">
      <div class="info-block">
        <span class="action-icon" aria-hidden="true">⛔</span>
        <div class="info-text">
          <strong class="title-danger">
            {{ __("Bu iş emri {0} durumundadır.", [__(matchingContext.status)]) }}
          </strong>
          <p class="sub-text">
            {{
              __(
                "Durdurulmuş veya kapatılmış iş emirleri için serbest bırakma veya operasyon teyidi yapılamaz."
              )
            }}
          </p>
        </div>
      </div>
    </div>

    <div v-else-if="isCancelled" class="action-stack">
      <div class="action-row">
        <div class="info-block">
          <span class="action-icon" aria-hidden="true">🚫</span>
          <div class="info-text">
            <strong class="title-danger">{{ __("Bu iş emri iptal edilmiştir.") }}</strong>
          </div>
        </div>
        <div v-if="canDelete" class="action-buttons">
          <button
            type="button"
            class="btn-danger"
            :disabled="!canDeleteNow || loading || mutating"
            @click="emit('request-lifecycle-action', 'delete')"
          >
            🗑️ {{ __("Sil") }}
          </button>
        </div>
      </div>
      <div v-if="canDelete && !canDeleteNow && deleteBlockers.length > 0" class="muted-blocker-box">
        <p class="blocker-heading">{{ __("Bu iş emri denetim izi nedeniyle kalıcı olarak silinemez:") }}</p>
        <ul class="blocker-list">
          <li v-for="(b, idx) in deleteBlockers" :key="`${b.code}-${idx}`">{{ b.message }}</li>
        </ul>
      </div>
    </div>

    <div v-else-if="isCompleted" class="action-stack">
      <div class="action-row">
        <div class="info-block">
          <span class="action-icon" aria-hidden="true">🏁</span>
          <div class="info-text">
            <strong class="title-success">{{ __("Bu iş emri tamamlanmıştır.") }}</strong>
          </div>
        </div>
      </div>
      <div v-if="canCancel && activeConfirmationsCount > 0" class="warning-blocker-box">
        <div class="warning-blocker-content">
          <span aria-hidden="true">⚠️</span>
          <span>
            {{
              __(
                "Bu iş emrine bağlı {0} aktif üretim teyidi bulunmaktadır.",
                [activeConfirmationsCount]
              )
            }}
          </span>
        </div>
        <button
          type="button"
          class="btn-go-confirmations"
          @click="emit('open-confirmations', workOrder)"
        >
          📋 {{ __("Teyitlere Git") }}
        </button>
      </div>
    </div>

    <div v-else-if="isReleased" class="action-stack">
      <div class="action-row">
        <div class="info-block">
          <span class="action-icon" aria-hidden="true">✅</span>
          <div class="info-text">
            <div class="title-row">
              <strong class="title-success">
                {{ __("Bu iş emri üretime serbest bırakılmıştır.") }}
              </strong>
              <span v-if="matchingContext.custom_released_with_shortage" class="shortage-release-tag">
                ⚠️ {{ __("Eksik Hammadde ile Serbest Bırakıldı") }}
              </span>
            </div>
            <p v-if="justReleased" class="sub-text">
              {{
                __(
                  "İş emri durumu güncellendi. Operasyon teyitlerini başlatmak için geçiş yapabilirsiniz."
                )
              }}
            </p>
          </div>
        </div>
        <div class="action-buttons">
          <button
            type="button"
            class="btn-switch-ops"
            @click="emit('switch-to-operations', workOrder)"
          >
            📋 {{ __("Operasyon Teyidine Geç") }}
          </button>
          <button
            v-if="canCancel"
            type="button"
            class="btn-warning-outline"
            :disabled="!canCancelNow || loading || mutating"
            @click="emit('request-lifecycle-action', 'cancel')"
          >
            🚫 {{ __("İptal Et") }}
          </button>
          <button
            v-if="canCancel && canDelete"
            type="button"
            class="btn-danger"
            :disabled="!canCancelAndDeleteNow || loading || mutating"
            @click="emit('request-lifecycle-action', 'cancel_and_delete')"
          >
            🗑️ {{ __("İptal Et ve Sil") }}
          </button>
        </div>
      </div>

      <div v-if="showReleasedBlockerBox" class="warning-blocker-box">
        <div class="warning-blocker-list-wrap">
          <p class="blocker-heading">
            {{
              canCancelNow
                ? __("Bu iş emri iptal edilebilir ancak kalıcı olarak silinemez:")
                : __("Bu iş emri aşağıdaki engeller nedeniyle iptal edilemez:")
            }}
          </p>
          <ul class="blocker-list">
            <li v-for="(b, idx) in releasedBlockersToShow" :key="`${b.code}-${idx}`">
              {{ b.message }}
            </li>
          </ul>
        </div>
        <button
          v-if="activeConfirmationsCount > 0 && canCancel"
          type="button"
          class="btn-go-confirmations"
          @click="emit('open-confirmations', workOrder)"
        >
          📋 {{ __("Teyitlere Git") }}
        </button>
      </div>
    </div>

    <div v-else-if="isDraft" class="action-stack">
      <div class="action-row">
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
        <div v-if="canSubmit || canDelete" class="action-buttons">
          <button
            v-if="canSubmit"
            type="button"
            class="btn-release-primary"
            :disabled="loading || releasing || mutating || !availabilityReady"
            @click="emit('release')"
          >
            <span v-if="releasing" class="btn-spinner" aria-hidden="true" />
            <span v-else aria-hidden="true">🚀</span>
            <span>
              {{ releasing ? __("Serbest Bırakılıyor…") : __("İş Emrini Serbest Bırak (Release)") }}
            </span>
          </button>
          <button
            v-if="canDelete"
            type="button"
            class="btn-danger"
            :disabled="!canDeleteNow || loading || releasing || mutating"
            @click="emit('request-lifecycle-action', 'delete')"
          >
            🗑️ {{ __("Sil") }}
          </button>
        </div>
        <p v-else class="readonly-note">
          {{ __("Bu iş emri üzerinde işlem yapmak için yetkiniz bulunmamaktadır.") }}
        </p>
      </div>
      <div v-if="canDelete && !canDeleteNow && deleteBlockers.length > 0" class="muted-blocker-box">
        <p class="blocker-heading">{{ __("Bu iş emri aşağıdaki engeller nedeniyle silinemez:") }}</p>
        <ul class="blocker-list">
          <li v-for="(b, idx) in deleteBlockers" :key="`${b.code}-${idx}`">{{ b.message }}</li>
        </ul>
      </div>
    </div>
  </section>
</template>

<style scoped>
.panel-card { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; padding: 1rem 1.35rem; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04); }
[data-theme="dark"] .panel-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.action-stack { display: flex; flex-direction: column; gap: 0.85rem; }
.action-row { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.85rem; min-width: 0; }
.info-block { display: flex; align-items: center; gap: 0.75rem; min-width: 0; flex: 1 1 240px; }
.info-text { min-width: 0; }
.action-icon { font-size: 1.4rem; flex-shrink: 0; }
.title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 0.5rem; }
.title-success { display: block; font-size: 0.92rem; color: #15803d; }
[data-theme="dark"] .title-success { color: #4ade80; }
.title-danger { display: block; font-size: 0.92rem; color: #b91c1c; }
[data-theme="dark"] .title-danger { color: #fca5a5; }
.sub-text { margin: 0.15rem 0 0; font-size: 0.8rem; color: var(--text-muted, #64748b); }
.shortage-release-tag { font-size: 0.72rem; font-weight: 700; padding: 0.14rem 0.55rem; border-radius: 9999px; background: #fef3c7; color: #b45309; }
[data-theme="dark"] .shortage-release-tag { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
.action-buttons { display: flex; align-items: center; flex-wrap: wrap; gap: 0.55rem; }
.btn-switch-ops { padding: 0.58rem 1.05rem; background: #2563eb; color: #ffffff; border: none; border-radius: 0.5rem; font-size: 0.84rem; font-weight: 700; cursor: pointer; }
.btn-switch-ops:hover { background: #1d4ed8; }
.btn-warning-outline { padding: 0.55rem 0.95rem; background: #fffbeb; color: #b45309; border: 1px solid #fcd34d; border-radius: 0.5rem; font-size: 0.84rem; font-weight: 700; cursor: pointer; }
.btn-warning-outline:hover:not(:disabled) { background: #fef3c7; }
[data-theme="dark"] .btn-warning-outline { background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.4); color: #fcd34d; }
.btn-danger { padding: 0.55rem 0.95rem; background: #dc2626; color: #ffffff; border: none; border-radius: 0.5rem; font-size: 0.84rem; font-weight: 700; cursor: pointer; }
.btn-danger:hover:not(:disabled) { background: #b91c1c; }
.btn-warning-outline:disabled, .btn-danger:disabled, .btn-release-primary:disabled { opacity: 0.55; cursor: not-allowed; }
.draft-info { display: flex; flex-direction: column; gap: 0.2rem; min-width: 0; flex: 1 1 220px; }
.draft-badge { align-self: flex-start; font-size: 0.7rem; font-weight: 700; text-transform: uppercase; padding: 0.12rem 0.5rem; border-radius: 0.35rem; background: #fef3c7; color: #b45309; }
[data-theme="dark"] .draft-badge { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
.draft-hint, .readonly-note { margin: 0; font-size: 0.82rem; color: var(--text-muted, #64748b); }
.readonly-note { font-style: italic; }
.btn-release-primary { display: inline-flex; align-items: center; gap: 0.5rem; padding: 0.62rem 1.2rem; background: #16a34a; color: #ffffff; border: none; border-radius: 0.55rem; font-size: 0.86rem; font-weight: 700; cursor: pointer; }
.btn-release-primary:hover:not(:disabled) { background: #15803d; }
.btn-spinner { width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.35); border-top-color: #ffffff; border-radius: 50%; animation: spin 0.75s linear infinite; }
.muted-blocker-box { padding: 0.7rem 0.9rem; border-radius: 0.55rem; background: var(--bg-color, #f8fafc); border: 1px solid var(--border-color, #e2e8f0); color: var(--text-muted, #475569); font-size: 0.8rem; }
[data-theme="dark"] .muted-blocker-box { background: rgba(255, 255, 255, 0.04); border-color: rgba(255, 255, 255, 0.12); color: #cbd5e1; }
.warning-blocker-box { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem; padding: 0.75rem 0.95rem; border-radius: 0.55rem; background: #fffbeb; border: 1px solid #fde68a; color: #92400e; font-size: 0.8rem; }
[data-theme="dark"] .warning-blocker-box { background: rgba(245, 158, 11, 0.14); border-color: rgba(251, 191, 36, 0.32); color: #fcd34d; }
.warning-blocker-content { display: flex; align-items: center; gap: 0.5rem; font-weight: 600; min-width: 0; }
.warning-blocker-list-wrap { flex: 1 1 240px; min-width: 0; }
.blocker-heading { margin: 0 0 0.25rem; font-weight: 700; }
.blocker-list { margin: 0; padding-left: 1.15rem; display: flex; flex-direction: column; gap: 0.18rem; }
.btn-go-confirmations { padding: 0.48rem 0.9rem; border-radius: 0.45rem; border: 1px solid #d97706; background: #d97706; color: #ffffff; font-size: 0.78rem; font-weight: 700; cursor: pointer; white-space: nowrap; }
.btn-go-confirmations:hover { background: #b45309; }
@media (max-width: 480px) { .panel-card { padding: 0.85rem 0.9rem; } .btn-switch-ops, .btn-warning-outline, .btn-danger, .btn-release-primary, .btn-go-confirmations { width: 100%; justify-content: center; } }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
