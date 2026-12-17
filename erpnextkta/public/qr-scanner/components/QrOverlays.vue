<script setup lang="ts">
import type { WorkCardSummary } from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

type Props = {
  mode: "none" | "loading" | "success" | "warning";
  successName?: string | null;
  warnMsg?: string | null;
  workCard?: WorkCardSummary | null;
};

const props = withDefaults(defineProps<Props>(), {
  mode: "none",
  successName: null,
  warnMsg: "",
  workCard: null,
});

function formatQty(val?: number | null): string {
  const num = Number(val ?? 0);
  if (!Number.isFinite(num)) return "0";
  return Number.isInteger(num) ? String(num) : String(Number(num.toFixed(2)));
}
</script>

<template>
  <div
    id="overlayLoading"
    class="qr-overlay loading"
    aria-hidden="true"
    :style="{
      display: props.mode === 'loading' ? 'block' : 'none',
      pointerEvents: props.mode === 'loading' ? 'all' : 'none',
    }"
  >
    <div class="qr-overlay-content" aria-live="polite">
      <div class="qr-spinner" aria-hidden="true"></div>
      <div>{{ __("Processing...") }}</div>
      <div class="qr-overlay-sub">
        {{ __("Submitting record, please wait.") }}
      </div>
    </div>
  </div>

  <div
    id="overlaySuccess"
    class="qr-overlay success"
    aria-hidden="true"
    :style="{
      display: props.mode === 'success' ? 'block' : 'none',
      pointerEvents: props.mode === 'success' ? 'all' : 'none',
    }"
  >
    <div class="qr-overlay-content" aria-live="polite">
      <div class="qr-dot-ok" aria-hidden="true"></div>
      <div>{{ __("Saved") }}</div>
      <div id="successDesc" class="qr-overlay-sub">
        {{
          props.successName
            ? __("Document: {0}", [props.successName])
            : __("Done.")
        }}
      </div>
      <div v-if="props.workCard" class="qr-overlay-workcard">
        <span class="qr-overlay-wc-pill">
          {{ props.workCard.work_order || props.workCard.calisma_karti }}
          <template v-if="props.workCard.wo_target_qty > 0">
            [{{ formatQty(props.workCard.wo_total_qty) }} /
            {{ formatQty(props.workCard.wo_target_qty) }}]
          </template>
          <template v-else>
            ({{ formatQty(props.workCard.wo_total_qty) }})
          </template>
        </span>
        <span v-if="props.workCard.target_reached" class="qr-overlay-wc-done">
          {{ __("Hedef Tamamlandı") }}
        </span>
      </div>
      <div
        v-if="props.workCard?.auto_finished_cards?.length"
        class="qr-overlay-autofinish"
      >
        {{
          __("Otomatik Tamamlanan Kartlar: {0}", [
            props.workCard.auto_finished_cards.join(", "),
          ])
        }}
      </div>
    </div>
  </div>

  <div
    id="overlayWarn"
    class="qr-overlay warning"
    aria-hidden="true"
    :style="{
      display: props.mode === 'warning' ? 'block' : 'none',
      pointerEvents: props.mode === 'warning' ? 'all' : 'none',
    }"
  >
    <div class="qr-overlay-content" aria-live="polite">
      <div class="qr-dot-ok" aria-hidden="true"></div>
      <div>{{ __("Warning") }}</div>
      <div id="warnDesc" class="qr-overlay-sub">
        {{ props.warnMsg }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.qr-overlay {
  position: absolute;
  inset: 0;
  z-index: 2;
  border-radius: inherit;
  display: block;
  pointer-events: none;
}

.qr-overlay .qr-overlay-content {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  text-align: center;
  width: 100%;
  height: 100%;
  gap: 8px;
  font-weight: 600;
  padding: 16px;
  color: inherit;
  box-sizing: border-box;
  word-break: break-word;
}

.qr-overlay-sub {
  color: #ffffff;
  opacity: 0.92;
  font-size: 0.92rem;
  max-width: 100%;
}

.qr-overlay-workcard {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
}

.qr-overlay-wc-pill {
  padding: 3px 10px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.18);
  font-size: 0.84rem;
  font-weight: 700;
}

.qr-overlay-wc-done {
  padding: 3px 10px;
  border-radius: 999px;
  background: #22c55e;
  color: #052e16;
  font-size: 0.8rem;
  font-weight: 700;
}

.qr-overlay-autofinish {
  font-size: 0.82rem;
  opacity: 0.95;
}

.qr-overlay.loading {
  background: #1e40af;
  color: #ffffff;
}

.qr-overlay.loading .qr-spinner {
  width: 18px;
  height: 18px;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #ffffff;
  border-radius: 50%;
  animation: qrs 0.8s linear infinite;
}

.qr-overlay.success {
  background: #166534;
  color: #ffffff;
}

.qr-overlay.warning {
  background: #92400e;
  color: #ffffff;
}

.qr-overlay.success .qr-dot-ok,
.qr-overlay.warning .qr-dot-ok {
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #ffffff;
}

@keyframes qrs {
  to {
    transform: rotate(360deg);
  }
}

[data-theme="dark"] .qr-overlay.loading {
  background: #1e3a8a;
}

[data-theme="dark"] .qr-overlay.success {
  background: #14532d;
}

[data-theme="dark"] .qr-overlay.warning {
  background: #78350f;
}
</style>
