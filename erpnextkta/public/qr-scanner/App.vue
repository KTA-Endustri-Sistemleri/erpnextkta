<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useQrScanner } from "./composables/useQrScanner";
import WorkCardStatusBar from "./components/WorkCardStatusBar.vue";
import InputRow from "./components/InputRow.vue";
import QrOverlays from "./components/QrOverlays.vue";
import LockDialog from "./components/LockDialog.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const store = useQrScanner();

const inputRef = ref<InstanceType<typeof InputRow> | null>(null);

const isQrIntegrationEnabled = computed(() => {
  const raw = store.CFG.qr_integration_enabled;
  return raw === true || Number(raw || 0) === 1;
});

function focusInputSoon() {
  inputRef.value?.focusSoon();
}

function onEnter(code: string) {
  store.submitCode(code, focusInputSoon);
}

function onCheckLockStatus() {
  store.checkLockStatus(true, focusInputSoon);
}

watch(
  () => store.state.isLocked,
  (locked, wasLocked) => {
    if (wasLocked && !locked && store.state.routeActive) {
      focusInputSoon();
    }
  },
);

onMounted(async () => {
  await store.init();
  focusInputSoon();
});

onBeforeUnmount(() => store.dispose());
</script>

<template>
  <div class="qr-container">
    <div id="qrCard" class="card qr-card">
      <div
        class="qr-section"
        role="region"
        aria-live="polite"
        aria-atomic="true"
      >
        <div class="qr-title">{{ __("USB / Keyboard Wedge") }}</div>

        <WorkCardStatusBar
          v-if="isQrIntegrationEnabled"
          :status="store.state.workCardStatus"
          :loading="store.state.workCardLoading"
        />

        <InputRow
          ref="inputRef"
          :disabled="
            store.state.inFlight ||
            store.state.isLocked ||
            store.state.mode !== 'none'
          "
          :autofocus="true"
          :autofocusBack="!!store.CFG.autofocus_back"
          @enter="onEnter"
        />

        <div class="qr-help">
          {{
            __(
              "States are displayed as opaque overlays inside the card. On duplicate, scanning is locked until a manager unlocks it remotely.",
            )
          }}
        </div>
      </div>

      <QrOverlays
        :mode="store.state.routeActive ? store.state.mode : 'none'"
        :successName="store.state.successName"
        :warnMsg="store.state.warnMsg"
        :workCard="store.state.lastWorkCard"
      />
    </div>

    <LockDialog
      :show="store.state.isLocked && store.state.routeActive"
      :lockInfo="store.state.lockInfo"
      :checking="store.state.lockCheckBusy"
      :checkNote="store.state.lockCheckNote"
      @check-status="onCheckLockStatus"
    />
  </div>
</template>

<style>
.qr-container {
  width: 100%;
  max-width: 960px;
  margin: 16px auto;
  padding: 0 12px;
  box-sizing: border-box;
}
.qr-card {
  position: relative;
  background: var(--card-bg, #ffffff);
  border: 1px solid var(--border-color, #e2e8f0);
  border-radius: var(--border-radius, 12px);
  color: var(--text-color, #0f172a);
  overflow: hidden;
  box-sizing: border-box;
}
.qr-section {
  padding: 18px;
  box-sizing: border-box;
}
.qr-title {
  font-weight: 700;
  font-size: 1.05rem;
  margin-bottom: 10px;
  color: var(--text-color, #0f172a);
}
.qr-row {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}
.qr-help {
  color: var(--text-muted, #64748b);
  margin-top: 8px;
  font-size: 0.9rem;
  line-height: 1.4;
}
.qr-input {
  flex: 1;
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
  font-size: 1.05rem;
  padding: 12px 14px;
  border-radius: 10px;
  border: 1px solid var(--border-color, #e5e7eb);
  background: var(--control-bg, #ffffff);
  color: var(--text-color, #0f172a);
}
.qr-input:focus {
  outline: none;
  border-color: var(--primary, #2490ef);
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.2);
}
[data-theme="dark"] .qr-input {
  background: var(--control-bg, #0f172a);
  color: var(--text-color, #e5e7eb);
  border-color: var(--border-color, #334155);
}
@media (max-width: 420px) {
  .qr-container {
    margin: 8px auto;
    padding: 0 8px;
  }
  .qr-section {
    padding: 12px;
  }
  .qr-input {
    font-size: 0.95rem;
    padding: 10px 12px;
  }
}
.wc-bar {
  margin-bottom: 14px;
  border-radius: 10px;
  border: 1px solid var(--border-color, #e2e8f0);
  background: var(--control-bg, #f8fafc);
  padding: 12px 14px;
  color: var(--text-color, #0f172a);
  box-sizing: border-box;
  max-width: 100%;
}
.wc-loading {
  font-size: 0.9rem;
  color: var(--text-muted, #64748b);
}
.wc-muted {
  color: var(--text-muted, #64748b);
  font-size: 0.82rem;
}
.wc-mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
.wc-active-wrap {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
.wc-main-row,
.wc-identity,
.wc-meta-row,
.wc-meta-chip,
.wc-upcoming-row,
.wc-upcoming-list,
.wc-upcoming-chip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
}
.wc-main-row {
  justify-content: space-between;
  gap: 10px;
}
.wc-identity {
  gap: 8px;
}
.wc-meta-row {
  gap: 12px;
  font-size: 0.85rem;
}
.wc-meta-chip {
  gap: 4px;
  word-break: break-word;
}
.wc-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 700;
  border: 1px solid transparent;
}
.wc-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: currentColor;
  flex-shrink: 0;
}
.wc-status-pill.is-running {
  background: rgba(16, 185, 129, 0.14);
  color: #047857;
  border-color: rgba(16, 185, 129, 0.35);
}
.wc-status-pill.is-ready {
  background: rgba(59, 130, 246, 0.14);
  color: #1d4ed8;
  border-color: rgba(59, 130, 246, 0.35);
}
.wc-status-pill.is-paused {
  background: rgba(245, 158, 11, 0.16);
  color: #b45309;
  border-color: rgba(245, 158, 11, 0.35);
}
.wc-wo-code {
  font-weight: 700;
  font-size: 0.96rem;
  word-break: break-word;
}
.wc-target-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 0.82rem;
  font-weight: 700;
  background: var(--card-bg, #ffffff);
  border: 1px solid var(--border-color, #cbd5e1);
  color: var(--text-color, #0f172a);
}
.wc-target-pill.is-reached {
  background: #dcfce7;
  border-color: #22c55e;
  color: #166534;
}
.wc-upcoming-row {
  align-items: flex-start;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px dashed var(--border-color, #cbd5e1);
  font-size: 0.8rem;
}
.wc-upcoming-lbl {
  font-weight: 600;
  padding-top: 2px;
}
.wc-upcoming-list {
  gap: 6px;
  flex: 1;
}
.wc-upcoming-chip {
  gap: 4px;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--card-bg, #ffffff);
  border: 1px solid var(--border-color, #cbd5e1);
  color: var(--text-color, #334155);
  max-width: 100%;
  word-break: break-word;
}
.wc-amber-banner {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fffbeb;
  border: 1px solid #fcd34d;
  color: #92400e;
  font-size: 0.88rem;
  font-weight: 600;
  line-height: 1.4;
}
.wc-warn-icon {
  flex-shrink: 0;
  font-size: 1rem;
  line-height: 1.3;
}
[data-theme="dark"] .wc-status-pill.is-running {
  color: #34d399;
}
[data-theme="dark"] .wc-status-pill.is-ready {
  color: #60a5fa;
}
[data-theme="dark"] .wc-status-pill.is-paused {
  color: #fbbf24;
}
[data-theme="dark"] .wc-target-pill.is-reached {
  background: rgba(34, 197, 94, 0.2);
  border-color: rgba(74, 222, 128, 0.45);
  color: #86efac;
}
[data-theme="dark"] .wc-amber-banner {
  background: rgba(245, 158, 11, 0.14);
  border-color: rgba(251, 191, 36, 0.4);
  color: #fde68a;
}
@media (max-width: 420px) {
  .wc-bar {
    padding: 10px;
  }
  .wc-main-row {
    align-items: flex-start;
  }
}
</style>
