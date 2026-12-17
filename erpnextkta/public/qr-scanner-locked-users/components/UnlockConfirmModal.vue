<script setup lang="ts">
import { formatDateTime, type LockedUserRecord } from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  record: LockedUserRecord | null;
  busy: boolean;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "confirm"): void;
}>();
</script>

<template>
  <Teleport to="body">
    <div
      v-if="record"
      class="lu-modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="unlockConfirmTitle"
      @click.self="emit('close')"
    >
      <div class="lu-confirm-modal">
        <div class="lu-confirm-header">
          <span class="lu-dup-badge"> ● {{ __("Geçmiş Kayıt Tekrarı") }} </span>
          <h3 id="unlockConfirmTitle" class="lu-confirm-title">
            {{ __("Kilidi Kaldırma Onayı") }}
          </h3>
        </div>

        <p class="lu-confirm-desc">
          {{
            __(
              "Bu barkod daha önce farklı bir zamanda veya başka bir operatör tarafından okutulmuş. Kilidi kaldırmadan önce ilk okutma bilgilerini doğrulayın:",
            )
          }}
        </p>

        <div class="lu-confirm-details">
          <div class="lu-confirm-row">
            <span class="lu-confirm-label">{{ __("Kullanıcı") }}:</span>
            <span class="lu-confirm-value">
              {{ record.locked_user_full_name || record.locked_user }} ({{
                record.locked_user
              }})
            </span>
          </div>
          <div class="lu-confirm-row">
            <span class="lu-confirm-label">{{ __("Barkod (QR)") }}:</span>
            <span class="lu-confirm-value lu-mono">{{
              record.duplicate_qr_code || "—"
            }}</span>
          </div>
          <div class="lu-confirm-row">
            <span class="lu-confirm-label">
              {{ __("İlk Okutma Zamanı") }}:
            </span>
            <span class="lu-confirm-value">{{
              formatDateTime(record.original_scan_time)
            }}</span>
          </div>
          <div class="lu-confirm-row">
            <span class="lu-confirm-label">{{ __("İlk Okutan") }}:</span>
            <span class="lu-confirm-value">{{
              record.original_scanned_by_full_name ||
              record.original_scanned_by ||
              "—"
            }}</span>
          </div>
        </div>

        <div class="lu-confirm-actions">
          <button
            type="button"
            class="lu-btn-secondary"
            :disabled="busy"
            @click="emit('close')"
          >
            {{ __("Vazgeç") }}
          </button>
          <button
            type="button"
            class="lu-btn-danger"
            :disabled="busy"
            @click="emit('confirm')"
          >
            {{ busy ? __("Açılıyor...") : __("Onayla ve Kilidi Kaldır") }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.lu-modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.58);
  z-index: 1050;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
  box-sizing: border-box;
}
.lu-confirm-modal {
  width: min(500px, 100%);
  background: var(--card-bg, #ffffff);
  color: var(--text-color, #0f172a);
  border: 1px solid var(--border-color, #e2e8f0);
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 20px 50px rgba(0, 0, 0, 0.25);
  display: flex;
  flex-direction: column;
  gap: 14px;
  box-sizing: border-box;
}
.lu-confirm-header {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}
.lu-dup-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  background: #fee2e2;
  color: #991b1b;
  border: 1px solid #ef4444;
}
.lu-confirm-title {
  margin: 0;
  font-size: 17px;
  font-weight: 700;
  color: var(--text-color, #0f172a);
}
.lu-confirm-desc {
  margin: 0;
  font-size: 13.5px;
  color: var(--text-muted, #64748b);
  line-height: 1.45;
}
.lu-confirm-details {
  background: var(--control-bg, #f8fafc);
  border: 1px solid var(--border-color, #e2e8f0);
  border-radius: 8px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.lu-confirm-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 13px;
}
.lu-confirm-label {
  color: var(--text-muted, #64748b);
  font-weight: 600;
  white-space: nowrap;
}
.lu-confirm-value {
  color: var(--text-color, #0f172a);
  font-weight: 600;
  text-align: right;
  min-width: 0;
  word-break: break-word;
  overflow-wrap: anywhere;
}
.lu-mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.lu-confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  flex-wrap: wrap;
}
.lu-btn-danger {
  background-color: var(--red-500, #dc3545);
  color: #ffffff;
  border: none;
  border-radius: 6px;
  padding: 8px 14px;
  font-weight: 600;
  cursor: pointer;
}
.lu-btn-danger:disabled,
.lu-btn-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.lu-btn-secondary {
  background: var(--control-bg, #f1f5f9);
  color: var(--text-color, #0f172a);
  border: 1px solid var(--border-color, #cbd5e1);
  border-radius: 6px;
  padding: 8px 14px;
  font-weight: 600;
  cursor: pointer;
}
[data-theme="dark"] .lu-confirm-modal {
  background: var(--card-bg, #1e293b);
}
[data-theme="dark"] .lu-dup-badge {
  background: rgba(239, 68, 68, 0.2);
  color: #fca5a5;
  border-color: rgba(248, 113, 113, 0.45);
}
@media (max-width: 420px) {
  .lu-confirm-modal {
    padding: 16px;
  }
  .lu-confirm-row {
    flex-direction: column;
    gap: 2px;
  }
  .lu-confirm-value {
    text-align: left;
  }
  .lu-confirm-actions {
    flex-direction: column-reverse;
  }
  .lu-confirm-actions button {
    width: 100%;
  }
}
</style>
