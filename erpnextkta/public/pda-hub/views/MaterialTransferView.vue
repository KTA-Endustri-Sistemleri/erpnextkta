<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import type {
  BoxScanResult,
  MaterialTransferBoxInput,
  MaterialTransferResponse,
} from "../types";
import BarcodeScannerBar from "../../line-replenishment-pda/components/BarcodeScannerBar.vue";
import { playBeep } from "../../line-replenishment-pda/utils/audio";

const __ = (...args: any[]) => (window as any).__(...args);

interface ScannedTransferEntry {
  id: number;
  box: BoxScanResult;
  selectedWarehouse: string;
}

let nextEntryId = 1;

const scannerBarRef = ref<InstanceType<typeof BarcodeScannerBar> | null>(null);
const targetInputRef = ref<HTMLInputElement | null>(null);

const scanning = ref(false);
const submitting = ref(false);
const keepTargetFocus = ref(false);
const scannedBoxes = ref<ScannedTransferEntry[]>([]);
const targetWarehouseBarcode = ref("");
const lastTransfer = ref<MaterialTransferResponse | null>(null);
const feedbackMsg = ref("");
const feedbackType = ref<"success" | "error" | "">("");

function selectedQty(entry: ScannedTransferEntry): number {
  const match = entry.box.balances.find((b) => b.warehouse === entry.selectedWarehouse);
  return Number(match?.qty || 0);
}

const hasDuplicatePair = computed(() => {
  const pairs = new Set<string>();
  for (const entry of scannedBoxes.value) {
    const key = `${entry.box.batch_no}::${entry.selectedWarehouse}`;
    if (pairs.has(key)) return true;
    pairs.add(key);
  }
  return false;
});

const splitItems = computed(() =>
  (lastTransfer.value?.items || []).filter(
    (it) => it.routing === "split" && it.result_batch_no,
  ),
);

const canSubmit = computed(
  () =>
    scannedBoxes.value.length > 0 &&
    !hasDuplicatePair.value &&
    scannedBoxes.value.every((e) => selectedQty(e) > 0) &&
    Boolean(targetWarehouseBarcode.value.trim()) &&
    !submitting.value,
);

function clearFeedback() {
  feedbackMsg.value = "";
  feedbackType.value = "";
}

async function onScanBox(code: string) {
  const cleanCode = code.trim();
  if (!cleanCode || scanning.value) return;

  keepTargetFocus.value = false;
  scanning.value = true;
  clearFeedback();
  try {
    const res = await window.frappe.call({
      method: "erpnextkta.kta_stock.services.pda_service.pda_scan_box",
      type: "GET",
      args: { barcode: cleanCode },
      quiet: true,
    });
    const box = res?.message as BoxScanResult | undefined;
    if (!box || !box.balances?.length) {
      playBeep(false);
      feedbackMsg.value = __("Koli için kullanılabilir stok bakiyesi bulunamadı.");
      feedbackType.value = "error";
      return;
    }

    const availableBalance = box.balances.find(
      (b) =>
        !scannedBoxes.value.some(
          (e) => e.box.batch_no === box.batch_no && e.selectedWarehouse === b.warehouse,
        ),
    );
    if (!availableBalance) {
      playBeep(false);
      feedbackMsg.value = __("Bu koli zaten transfer listesine eklendi.");
      feedbackType.value = "error";
      return;
    }

    scannedBoxes.value.push({
      id: nextEntryId++,
      box,
      selectedWarehouse: availableBalance.warehouse,
    });
    playBeep(true);
    feedbackMsg.value = __(
      "{0}. koli sepete eklendi. Sıradaki koliyi veya hedef rafı okutun.",
      [scannedBoxes.value.length],
    );
    feedbackType.value = "success";
  } catch (err: any) {
    playBeep(false);
    feedbackMsg.value = err?.message || __("Koli barkodu çözümlenemedi.");
    feedbackType.value = "error";
  } finally {
    scanning.value = false;
    scannerBarRef.value?.focusInput?.(true);
  }
}

function removeBox(entryId: number) {
  scannedBoxes.value = scannedBoxes.value.filter((e) => e.id !== entryId);
  if (scannedBoxes.value.length === 0) {
    keepTargetFocus.value = false;
    targetWarehouseBarcode.value = "";
    clearFeedback();
    scannerBarRef.value?.focusInput?.(true);
    return;
  }
  if (!hasDuplicatePair.value && feedbackType.value === "error") {
    clearFeedback();
  }
}

async function submitTransfer() {
  if (!canSubmit.value) return;

  keepTargetFocus.value = false;
  submitting.value = true;
  clearFeedback();
  try {
    const boxes: MaterialTransferBoxInput[] = scannedBoxes.value.map((e) => ({
      item_code: e.box.item_code,
      batch_no: e.box.batch_no,
      source_warehouse: e.selectedWarehouse,
      qty: selectedQty(e),
    }));
    const res = await window.frappe.call({
      method: "erpnextkta.kta_stock.services.pda_service.pda_material_transfer",
      args: {
        boxes,
        target_warehouse_barcode: targetWarehouseBarcode.value.trim(),
      },
      freeze: true,
      freeze_message: __("Malzeme Transfer Ediliyor..."),
      quiet: true,
    });

    const transferRes = res?.message as MaterialTransferResponse;
    const transferredCount =
      transferRes?.transferred_count || scannedBoxes.value.length;
    lastTransfer.value = transferRes;
    scannedBoxes.value = [];
    targetWarehouseBarcode.value = "";
    playBeep(true);
    feedbackMsg.value = __(
      "{0} koli başarıyla transfer edildi. Yeni koliler okutabilirsiniz.",
      [transferredCount],
    );
    feedbackType.value = "success";
    window.frappe.show_alert({
      message: __("Koli transferi başarıyla tamamlandı."),
      indicator: "green",
    });

    await nextTick();
    scannerBarRef.value?.focusInput?.(true);
  } catch (err: any) {
    playBeep(false);
    feedbackMsg.value = err?.message || __("Transfer işlemi tamamlanamadı.");
    feedbackType.value = "error";
    keepTargetFocus.value = true;
  } finally {
    submitting.value = false;
  }

  if (keepTargetFocus.value) {
    await nextTick();
    targetInputRef.value?.focus();
  }
}
</script>

<template>
  <div class="pda-module-page">
    <div
      v-if="lastTransfer"
      class="transfer-success-banner"
      data-testid="transfer-success-banner"
    >
      <div class="banner-title">✅ {{ __("Son Transfer Tamamlandı") }}</div>
      <div class="banner-meta">
        <span>
          {{
            lastTransfer.stock_entries && lastTransfer.stock_entries.length > 1
              ? lastTransfer.stock_entries.join(", ")
              : lastTransfer.stock_entry
          }}
        </span>
        <span>→ {{ lastTransfer.target_warehouse }}</span>
        <span>({{ __("{0} Koli", [lastTransfer.transferred_count || 1]) }})</span>
      </div>
      <div v-if="splitItems.length > 0" class="banner-splits" data-testid="transfer-split-summary">
        <div class="banner-splits-title">🏷️ {{ __("Yeni koli etiketi yazıcıya gönderildi:") }}</div>
        <div class="banner-splits-list">
          <span
            v-for="(it, sIdx) in splitItems"
            :key="`${it.batch_no}-${it.result_batch_no}-${sIdx}`"
            class="banner-split-chip"
          >
            {{ it.batch_no }} → {{ it.result_batch_no }}
          </span>
        </div>
      </div>
    </div>

    <BarcodeScannerBar
      ref="scannerBarRef"
      :disabled="scanning || submitting"
      :auto-focus-on-enable="!keepTargetFocus"
      :feedback-msg="feedbackMsg"
      :feedback-type="feedbackType"
      @scan="onScanBox"
      @clear="clearFeedback"
    />

    <template v-if="scannedBoxes.length > 0">
      <section class="pda-module-card" data-testid="transfer-box-card">
        <div class="pda-box-header transfer-card-header">
          <div class="transfer-header-title">
            <div class="pda-item-code">{{ __("Transfer Sepeti") }}</div>
            <div class="pda-item-name">
              {{ __("{0} Koli Seçildi", [scannedBoxes.length]) }}
            </div>
          </div>
          <span class="rule-badge" data-testid="one-box-one-batch-badge">
            {{ __("1 Kutu = 1 Parti") }}
          </span>
        </div>

        <div class="transfer-list">
          <div
            v-for="(entry, idx) in scannedBoxes"
            :key="entry.id"
            class="transfer-box-row"
            :data-testid="`transfer-box-row-${idx}`"
          >
            <div class="transfer-row-main">
              <div class="transfer-row-top">
                <strong class="transfer-item-code">{{ entry.box.item_code }}</strong>
                <span class="transfer-batch-chip">{{ entry.box.batch_no }}</span>
              </div>
              <div class="transfer-item-name">
                {{ entry.box.item_name || entry.box.item_code }}
              </div>
              <div class="transfer-row-sub">
                <select
                  v-if="entry.box.balances.length > 1"
                  v-model="entry.selectedWarehouse"
                  class="transfer-wh-select"
                  :data-testid="`transfer-source-select-${idx}`"
                  :disabled="submitting"
                >
                  <option v-for="b in entry.box.balances" :key="b.warehouse" :value="b.warehouse">
                    {{ b.warehouse }} ({{ b.qty }} {{ entry.box.stock_uom || "" }})
                  </option>
                </select>
                <span v-else class="transfer-wh-label">{{ entry.selectedWarehouse }}</span>
                <strong class="transfer-row-qty">
                  {{ selectedQty(entry) }} {{ entry.box.stock_uom || "" }}
                </strong>
              </div>
              <div
                v-if="entry.box.balances.length > 1"
                class="transfer-multi-wh-hint"
                data-testid="transfer-multi-wh-hint"
              >
                ⚠️ {{ __("Çoklu depo partisi: Transferde yeni kardeş koli numarası üretilip etiket basılır.") }}
              </div>
            </div>
            <button
              type="button"
              class="pda-btn-outline transfer-remove-btn"
              :data-testid="`transfer-remove-btn-${idx}`"
              :aria-label="__('Kaldır')"
              :disabled="submitting"
              @click="removeBox(entry.id)"
            >
              ✕
            </button>
          </div>
        </div>

        <div v-if="hasDuplicatePair" class="transfer-dup-warning" data-testid="transfer-dup-warning">
          {{ __("Aynı parti ve depo çifti birden fazla satırda seçilemez.") }}
        </div>
      </section>

      <section class="pda-module-card" data-testid="transfer-target-card">
        <div class="pda-field-group">
          <label class="pda-field-label" for="transfer-target-input">
            {{ __("Adım 2: Hedef Raf Barkodu") }}
          </label>
          <input
            id="transfer-target-input"
            ref="targetInputRef"
            v-model="targetWarehouseBarcode"
            type="text"
            class="pda-control-input target-input"
            data-testid="transfer-target-input"
            :placeholder="__('Hedef Raf Barkodu Okutun (Örn: 170-W1F-02-04)...')"
            :disabled="submitting"
            autocomplete="off"
            autocapitalize="off"
            autocorrect="off"
            spellcheck="false"
            @keydown.enter.prevent="submitTransfer"
          />
        </div>

        <button
          type="button"
          class="pda-btn-primary-lg btn-transfer-submit"
          data-testid="transfer-submit-btn"
          :disabled="!canSubmit"
          @click="submitTransfer"
        >
          🔄
          {{
            scannedBoxes.length > 1
              ? __("{0} Koliyi Transfer Et", [scannedBoxes.length])
              : __("Transferi Tamamla")
          }}
        </button>
      </section>
    </template>

    <div v-else class="pda-empty-hint-card" data-testid="transfer-empty-hint">
      <div class="pda-empty-icon">🔄</div>
      <div class="pda-empty-title">{{ __("Adım 1: Kolileri Okutun") }}</div>
      <p class="pda-empty-desc">
        {{
          __(
            "Aynı rafa taşınacak bir veya birden fazla koliyi okutup ardından hedef raf barkodunu okutun.",
          )
        }}
      </p>
    </div>
  </div>
</template>

<style scoped>
.transfer-success-banner {
  padding: 10px 12px;
  border-radius: 12px;
  background: rgba(22, 163, 74, 0.14);
  border: 1px solid rgba(22, 163, 74, 0.35);
  color: var(--pda-success);
}
.banner-title { font-size: 0.9rem; font-weight: 800; }
.banner-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 2px;
  font-size: 0.82rem;
  font-weight: 700;
  word-break: break-word;
}
.banner-splits { margin-top: 6px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.banner-splits-title { font-size: 0.78rem; font-weight: 700; color: var(--text-color); word-break: break-word; }
.banner-splits-list { display: flex; flex-wrap: wrap; gap: 5px; min-width: 0; }
.banner-split-chip {
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(22, 163, 74, 0.16);
  border: 1px solid rgba(22, 163, 74, 0.32);
  color: var(--pda-success);
  font-family: monospace;
  font-size: 0.75rem;
  font-weight: 800;
  word-break: break-word;
}
[data-theme="dark"] .banner-split-chip { background: rgba(34, 197, 94, 0.2); border-color: rgba(74, 222, 128, 0.35); color: #86efac; }
.transfer-card-header { flex-wrap: wrap; }
.transfer-header-title { min-width: 0; }
.rule-badge {
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(217, 119, 6, 0.14);
  color: #d97706;
  font-size: 0.76rem;
  font-weight: 800;
  white-space: nowrap;
}
[data-theme="dark"] .rule-badge { color: #fbbf24; }
.target-input:focus { outline: none; border-color: var(--pda-primary); }
.transfer-dup-warning {
  padding: 9px 12px;
  border-radius: 10px;
  background: rgba(239, 68, 68, 0.12);
  color: var(--pda-danger);
  font-size: 0.84rem;
  font-weight: 700;
}
.btn-transfer-submit {
  width: 100%;
  background: var(--pda-success);
  min-width: 0;
  white-space: normal;
  word-break: break-word;
}
.transfer-list { display: flex; flex-direction: column; gap: 8px; }
.transfer-box-row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  padding: 10px;
  border-radius: 10px;
  background: var(--pda-surface-alt);
  border: 1px solid var(--border-color);
}
.transfer-row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.transfer-row-top,
.transfer-row-sub {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}
.transfer-item-code { font-size: 0.92rem; word-break: break-word; }
.transfer-item-name { font-size: 0.8rem; color: var(--text-muted); word-break: break-word; }
.transfer-batch-chip {
  font-size: 0.74rem;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  background: rgba(37, 99, 235, 0.12);
  color: var(--pda-primary);
  word-break: break-word;
}
.transfer-wh-select {
  flex: 1;
  min-width: 0;
  max-width: 100%;
  padding: 4px 8px;
  border-radius: 8px;
  border: 1px solid var(--border-color);
  background: var(--bg-color);
  color: var(--text-color);
  font-size: 0.82rem;
  font-weight: 600;
}
.transfer-wh-label { font-size: 0.8rem; color: var(--text-muted); word-break: break-word; }
.transfer-row-qty { font-size: 0.9rem; font-weight: 800; color: var(--pda-primary); white-space: nowrap; }
.transfer-multi-wh-hint {
  margin-top: 2px;
  padding: 5px 8px;
  border-radius: 8px;
  background: rgba(217, 119, 6, 0.12);
  border: 1px solid rgba(217, 119, 6, 0.3);
  color: #b45309;
  font-size: 0.75rem;
  font-weight: 700;
  line-height: 1.3;
  min-width: 0;
  word-break: break-word;
}
[data-theme="dark"] .transfer-multi-wh-hint { background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.35); color: #fcd34d; }
.transfer-remove-btn { min-height: 38px; padding: 6px 10px; flex-shrink: 0; }
</style>
