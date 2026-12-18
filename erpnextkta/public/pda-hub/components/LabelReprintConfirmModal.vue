<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import type { PrintableBoxRow } from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    boxes: PrintableBoxRow[];
    printerName?: string | null;
    submitting?: boolean;
  }>(),
  {
    printerName: null,
    submitting: false,
  },
);

const emit = defineEmits<{
  (e: "cancel"): void;
  (e: "confirm"): void;
}>();

function handleBackdropClick() {
  if (!props.submitting) {
    emit("cancel");
  }
}

function handleEscapeKey(e: KeyboardEvent) {
  if (props.boxes.length > 0 && e.key === "Escape" && !props.submitting) {
    e.preventDefault();
    emit("cancel");
  }
}

onMounted(() => window.addEventListener("keydown", handleEscapeKey));
onUnmounted(() => window.removeEventListener("keydown", handleEscapeKey));
</script>

<template>
  <Teleport to="body">
    <div
      v-if="boxes.length > 0"
      class="reprint-modal-backdrop"
      @click.self="handleBackdropClick"
    >
      <div
        class="reprint-modal"
        role="dialog"
        aria-modal="true"
        data-testid="reprint-confirm-modal"
      >
        <h3 class="reprint-modal-title">🖨️ {{ __("Koli Etiketi Basım Onayı") }}</h3>
        <p class="reprint-modal-desc">
          {{
            __(
              "Aşağıdaki {0} koli için Zebra yazıcıdan güncel etiket basılacaktır. Stok hareketi oluşturulmaz.",
              [boxes.length],
            )
          }}
        </p>

        <div v-if="printerName" class="reprint-modal-printer">
          <span>{{ __("Yazıcı") }}:</span>
          <strong>{{ printerName }}</strong>
        </div>

        <div class="reprint-modal-list">
          <div
            v-for="box in boxes"
            :key="`${box.batch_no}::${box.warehouse}`"
            class="reprint-modal-row"
          >
            <div class="reprint-modal-row-top">
              <strong class="reprint-modal-batch">{{ box.batch_no }}</strong>
              <strong class="reprint-modal-qty">{{ box.qty }} {{ box.stock_uom || "" }}</strong>
            </div>
            <div class="reprint-modal-row-sub">
              <span>{{ box.item_code }}</span>
              <span>{{ box.warehouse }}</span>
            </div>
          </div>
        </div>

        <div class="pda-actions-row reprint-modal-actions">
          <button
            type="button"
            class="pda-btn-outline"
            data-testid="reprint-confirm-cancel-btn"
            :disabled="submitting"
            @click="emit('cancel')"
          >
            {{ __("Vazgeç") }}
          </button>
          <button
            type="button"
            class="pda-btn-primary-lg reprint-confirm-btn"
            data-testid="reprint-confirm-submit-btn"
            :disabled="submitting"
            @click="emit('confirm')"
          >
            {{
              boxes.length > 1
                ? __("Etiketleri Bas ({0})", [boxes.length])
                : __("Etiketi Bas")
            }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.reprint-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1300;
  background: rgba(15, 23, 42, 0.65);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 12px;
}
.reprint-modal {
  width: 100%;
  max-width: 460px;
  max-height: 90vh;
  overflow-y: auto;
  background: var(--card-bg, #ffffff);
  color: var(--text-color, #0f172a);
  border: 1px solid var(--border-color, #e2e8f0);
  border-radius: 16px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  box-shadow: 0 20px 40px rgba(0, 0, 0, 0.35);
}
.reprint-modal-title {
  margin: 0;
  font-size: 1.04rem;
  font-weight: 800;
  color: #0f766e;
}
[data-theme="dark"] .reprint-modal-title {
  color: #2dd4bf;
}
.reprint-modal-desc {
  margin: 0;
  font-size: 0.86rem;
  line-height: 1.4;
  color: var(--text-color);
}
.reprint-modal-printer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border-radius: 10px;
  background: rgba(13, 148, 136, 0.12);
  border: 1px solid rgba(13, 148, 136, 0.3);
  font-size: 0.82rem;
}
[data-theme="dark"] .reprint-modal-printer {
  color: #99f6e4;
}
.reprint-modal-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 240px;
  overflow-y: auto;
}
.reprint-modal-row {
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--pda-surface-alt);
  border: 1px solid var(--border-color);
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.reprint-modal-row-top,
.reprint-modal-row-sub {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}
.reprint-modal-batch {
  font-size: 0.88rem;
  word-break: break-word;
}
.reprint-modal-qty {
  font-size: 0.88rem;
  color: var(--pda-primary);
  white-space: nowrap;
}
.reprint-modal-row-sub {
  font-size: 0.76rem;
  color: var(--text-muted);
  word-break: break-word;
}
.reprint-modal-actions {
  flex-wrap: wrap;
}
.reprint-confirm-btn {
  background: #0d9488;
  min-width: 0;
  white-space: normal;
  word-break: break-word;
}
@media (max-width: 360px) {
  .reprint-modal {
    padding: 12px;
  }
  .reprint-modal-actions {
    flex-direction: column-reverse;
  }
  .reprint-modal-actions > button {
    width: 100%;
  }
}
</style>
