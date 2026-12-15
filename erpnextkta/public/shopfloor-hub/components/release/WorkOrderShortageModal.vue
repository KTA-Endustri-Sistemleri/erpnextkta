<script setup lang="ts">
import type { MaterialAvailabilityItem } from "../../types";
import { formatQtyDisplay } from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  show: boolean;
  releasing: boolean;
  releaseError: string | null;
  shortageItems: MaterialAvailabilityItem[];
  canFulfillViaTransfer: boolean;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "force-release"): void;
  (e: "clear-error"): void;
}>();
</script>

<template>
  <Teleport to="body">
    <div
      v-if="show"
      class="shortage-modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="shortage-modal-title"
      @click.self="!releasing && emit('close')"
    >
      <div class="shortage-modal">
        <div class="shortage-modal-header">
          <h2 id="shortage-modal-title" class="shortage-modal-title">
            ⚠️ {{ __("Eksik Hammadde Uyarısı") }}
          </h2>
          <button
            type="button"
            class="modal-close-btn"
            :disabled="releasing"
            :aria-label="__('Kapat')"
            @click="emit('close')"
          >
            ×
          </button>
        </div>

        <div class="shortage-modal-body">
          <div v-if="releaseError" class="panel-alert panel-alert-danger" role="alert">
            <div class="alert-left">
              <span aria-hidden="true">⚠️</span>
              <span>{{ releaseError }}</span>
            </div>
            <button type="button" class="alert-dismiss" @click="emit('clear-error')">✕</button>
          </div>

          <p class="shortage-modal-message">
            {{
              __("Bu iş emrinde {0} adet bileşende hammadde eksiktir.", [
                shortageItems.length,
              ])
            }}
          </p>
          <p v-if="canFulfillViaTransfer" class="shortage-modal-transfer-note">
            ℹ️
            {{
              __(
                "Hatta eksik olan malzemeler Merkez/Diğer depolarda mevcuttur."
              )
            }}
          </p>

          <div class="shortage-list-wrap">
            <table class="shortage-list-table">
              <thead>
                <tr>
                  <th>{{ __("Bileşen") }}</th>
                  <th class="text-right">{{ __("İhtiyaç") }}</th>
                  <th class="text-right">{{ __("Hatta Mevcut") }}</th>
                  <th class="text-right">{{ __("Eksik") }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="s in shortageItems" :key="s.item_code">
                  <td>
                    <div class="shortage-item-info">
                      <span class="shortage-item-code">{{ s.item_code }}</span>
                      <span
                        v-if="s.item_name && s.item_name !== s.item_code"
                        class="shortage-item-name"
                      >
                        {{ s.item_name }}
                      </span>
                    </div>
                  </td>
                  <td class="text-right num-cell">
                    {{ formatQtyDisplay(s.required_qty) }} {{ s.stock_uom || s.uom || "" }}
                  </td>
                  <td class="text-right num-cell">
                    {{ formatQtyDisplay(s.line_available_qty ?? s.available_qty) }}
                    {{ s.stock_uom || s.uom || "" }}
                  </td>
                  <td class="text-right">
                    <span class="shortage-badge-red">
                      -{{ formatQtyDisplay(s.shortage_qty) }} {{ s.stock_uom || s.uom || "" }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="shortage-modal-footer">
          <button
            type="button"
            class="btn-modal-cancel"
            :disabled="releasing"
            @click="emit('close')"
          >
            {{ __("Vazgeç") }}
          </button>
          <button
            type="button"
            class="btn-modal-force"
            :disabled="releasing"
            @click="emit('force-release')"
          >
            <span v-if="releasing" class="btn-spinner" aria-hidden="true" />
            <span>
              {{
                releasing
                  ? __("Serbest Bırakılıyor…")
                  : __("Yine de Serbest Bırak (Force Release)")
              }}
            </span>
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.panel-alert { display: flex; justify-content: space-between; align-items: center; padding: 0.85rem 1.1rem; border-radius: 0.65rem; font-size: 0.85rem; font-weight: 600; }
.panel-alert-danger { background: #fef2f2; border: 1px solid #fecaca; color: #991b1b; }
[data-theme="dark"] .panel-alert-danger { background: rgba(239, 68, 68, 0.15); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.alert-left { display: flex; align-items: center; gap: 0.6rem; }
.alert-dismiss { background: none; border: none; color: inherit; cursor: pointer; font-size: 1rem; opacity: 0.7; }
.shortage-modal-overlay { position: fixed; inset: 0; z-index: 1060; background: rgba(15, 23, 42, 0.6); backdrop-filter: blur(3px); display: flex; align-items: center; justify-content: center; padding: 1rem; }
.shortage-modal { width: 100%; max-width: 640px; max-height: 88vh; display: flex; flex-direction: column; background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; box-shadow: 0 24px 48px rgba(15, 23, 42, 0.24); overflow: hidden; }
[data-theme="dark"] .shortage-modal { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.14)); }
.shortage-modal-header { display: flex; justify-content: space-between; align-items: center; padding: 1rem 1.25rem; background: #fef2f2; border-bottom: 1px solid #fecaca; }
[data-theme="dark"] .shortage-modal-header { background: rgba(239, 68, 68, 0.16); border-bottom-color: rgba(248, 113, 113, 0.3); }
.shortage-modal-title { margin: 0; font-size: 1.05rem; font-weight: 800; color: #991b1b; }
[data-theme="dark"] .shortage-modal-title { color: #fca5a5; }
.modal-close-btn { background: transparent; border: none; font-size: 1.35rem; line-height: 1; color: inherit; cursor: pointer; padding: 0.2rem 0.4rem; }
.shortage-modal-body { padding: 1.2rem 1.25rem; overflow-y: auto; display: flex; flex-direction: column; gap: 0.9rem; }
.shortage-modal-message { margin: 0; font-size: 0.88rem; font-weight: 600; color: var(--text-color, #0f172a); }
.shortage-modal-transfer-note { margin: -0.35rem 0 0; font-size: 0.82rem; font-weight: 600; color: #b45309; }
[data-theme="dark"] .shortage-modal-transfer-note { color: #fbbf24; }
.shortage-list-wrap { border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.6rem; overflow-x: auto; }
.shortage-list-table { width: 100%; border-collapse: collapse; font-size: 0.8rem; }
.shortage-list-table th { text-align: left; padding: 0.55rem 0.75rem; font-size: 0.7rem; font-weight: 700; text-transform: uppercase; background: var(--bg-color, #f8fafc); color: var(--text-muted, #64748b); border-bottom: 1px solid var(--border-color, #e2e8f0); }
.shortage-list-table td { padding: 0.6rem 0.75rem; border-bottom: 1px solid var(--border-color, #e2e8f0); }
.shortage-list-table tbody tr:last-child td { border-bottom: none; }
.text-right { text-align: right; }
.num-cell { font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }
.shortage-item-info { display: flex; flex-direction: column; }
.shortage-item-code { font-weight: 700; color: var(--text-color, #0f172a); }
.shortage-item-name { font-size: 0.74rem; color: var(--text-muted, #64748b); }
.shortage-badge-red { display: inline-block; padding: 0.15rem 0.5rem; border-radius: 9999px; background: #fef2f2; border: 1px solid #fecaca; color: #dc2626; font-weight: 800; font-size: 0.76rem; }
[data-theme="dark"] .shortage-badge-red { background: rgba(239, 68, 68, 0.2); border-color: rgba(248, 113, 113, 0.35); color: #fca5a5; }
.shortage-modal-footer { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 0.65rem; padding: 0.95rem 1.25rem; border-top: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); }
[data-theme="dark"] .shortage-modal-footer { background: rgba(255, 255, 255, 0.03); }
.btn-modal-cancel { padding: 0.55rem 1rem; border-radius: 0.5rem; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #cbd5e1); color: var(--text-muted, #475569); font-size: 0.84rem; font-weight: 700; cursor: pointer; }
.btn-modal-force { display: inline-flex; align-items: center; gap: 0.45rem; padding: 0.55rem 1.05rem; border-radius: 0.5rem; background: #dc2626; border: 1px solid #dc2626; color: #ffffff; font-size: 0.84rem; font-weight: 700; cursor: pointer; }
.btn-modal-force:hover:not(:disabled) { background: #b91c1c; }
.btn-modal-force:disabled, .btn-modal-cancel:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-spinner { width: 14px; height: 14px; border: 2px solid rgba(255, 255, 255, 0.35); border-top-color: #ffffff; border-radius: 50%; animation: spin 0.75s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
