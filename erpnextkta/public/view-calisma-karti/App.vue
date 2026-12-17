<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";

const __ = (...args: any[]) => (window as any).__(...args);

import { useCalismaKarti } from "./composables/useCalismaKarti";
import { useCalismaKartiUi } from "./composables/useCalismaKartiUi";
import { durusFields } from "./composables/prompts";

import CkTopbar from "./components/CkTopbar.vue";
import CkChips from "./components/CkChips.vue";
import CkActionbar from "./components/CkActionbar.vue";
import CkTabs, { type TabKey } from "./components/CkTabs.vue";

import InfoView from "./views/InfoView.vue";
import AltOperasyonView from "./views/AltOperasyonView.vue";
import HurdaView from "./views/HurdaView.vue";
import DurusView from "./views/DurusView.vue";
import KaliteView from "./views/KaliteView.vue";
import BakimView from "./views/BakimView.vue";

import QualityInspectionModal from "./components/QualityInspectionModal.vue";
import AutoPausedModal from "./components/AutoPausedModal.vue";

const tab = ref<TabKey>("info");

// ✅ ROUTE'U REACTIVE YAP
const routeRef = ref<string[]>(frappe.get_route() || []);

function syncRoute() {
  if (!alive) return;
  routeRef.value = frappe.get_route() || [];
}

// Keep router listener cleanup safe across Frappe builds
let unsubscribe: any = null;
let alive = true;

const PAGE = "view-calisma-karti";

const docname = computed(() => {
  const r = routeRef.value || [];

  // Only treat route as "doc route" when we're on this page.
  // Prevent breadcrumb/Home routes from being misread as a docname.
  if (r[0] !== PAGE) return null;

  return r.length > 1 ? r[1] : null;
});

const {
  loading, doc, load, refreshNow, checkActiveCardData, callIslem,
  updateQC, addHurda, updateHurda, deleteHurda,
  addIdcOlcumu, updateIdcOlcumu, deleteIdcOlcumu,
  addKrimpOlcumu, updateKrimpOlcumu, deleteKrimpOlcumu,
  addEnjeksiyonOlcumu, updateEnjeksiyonOlcumu, deleteEnjeksiyonOlcumu,
  addBarkodKaydi, updateBarkodKaydi, deleteBarkodKaydi,
  addAltOperasyon, updateAltOperasyon, deleteAltOperasyon,
  getQcTemplates, getTemplateDetails, submitStandardQC,
  pendingUpdate, showAutoPausedModal, autoPausedCards, checkAutoPausedCards, handleAutoPausedAction
} = useCalismaKarti(docname);

// Reactive now timer for timeout warning (updates every minute)
const nowTime = ref(Date.now());
let timerInterval: any = null;

onMounted(() => {
  alive = true;
  syncRoute();
  unsubscribe = frappe.router?.on?.("change", syncRoute);
  
  // Update time every minute to keep warning reactive
  timerInterval = setInterval(() => {
    nowTime.value = Date.now();
  }, 60000);
});

onUnmounted(() => {
  alive = false;
  if (typeof unsubscribe === "function") unsubscribe();
  if (timerInterval) clearInterval(timerInterval);
});

const {
  state,
  durumLabel,
  statusClass,
  qcLabel,
  qcApproved,
  qcClass,
  qcOptions,
  canEditQC,
  qcFormValue,
  showStart,
  showResume,
  showStop,
  showFinish,
  canEditData,
  qcBypass,
} = useCalismaKartiUi(doc);

const showTimeoutWarning = computed(() => {
  // Yalnızca çalışıyor veya duruşta (henüz bitmemiş, başlatılmış) kartlar için
  if (!doc.value?.baslangic_saati || doc.value?.bitis_saati) return false;
  
  // Süre hesaplama (şimdiki zaman - başlangıç zamanı)
  const startMs = frappe.datetime.str_to_obj(doc.value.baslangic_saati).getTime();
  const diffMinutes = (nowTime.value - startMs) / (1000 * 60);
  
  const warnLimit = doc.value.kart_uyari_suresi_dk || 400;
  return diffMinutes > warnLimit;
});

const qcSaving = ref(false);

const showQcModal = ref(false);
const qcTemplates = ref<any[]>([]);
const qcDefaultTemplate = ref("");
const qcItemCode = ref("");
const qcIntent = ref<"approve" | "reject">("approve");
const qcTargetRow = ref<string | null>(null);

function backToList() {
  frappe.set_route("list-calisma-cards");
}

function openForm() {
  if (!docname.value) return;
  frappe.set_route("Form", "Calisma Karti", docname.value);
}

// --------------------
// Actions (same behavior as your original)
// --------------------
async function onBaslatDevam() {
  // Pre-check: does operator have an incomplete active card?
  try {
    const check = await checkActiveCardData();
    if (check.has_incomplete) {
      const missingLabels = (check.missing || []).map((m: string) => {
        if (m === "tamamlanan_miktar") return "Tamamlanan Miktar";
        if (m === "alt_operasyon") return "Alt Operasyon Kaydı";
        return m;
      });
      const msg =
        `<b>${check.card_name}</b> {{ __('kartınızda eksik veri var:') }}<br>` +
        `<ul>${missingLabels.map((l: string) => `<li>${l}</li>`).join("")}</ul>` +
        `Lütfen önce o kartı tamamlayın.`;

      if (check.mode === "hard") {
        // Hard mode: block and redirect
        frappe.confirm(
          msg + `<br><br>Eski karta gitmek ister misiniz?`,
          () => frappe.set_route("view-calisma-karti", check.card_name),
          () => {} // do nothing on cancel
        );
        return;
      } else {
        // Soft mode: warn but allow continue
        const proceed = await new Promise<boolean>((resolve) => {
          frappe.confirm(
            msg + `<br><br><b>{{ __('Yine de devam etmek istiyor musunuz?') }}</b>`,
            () => resolve(true),
            () => resolve(false)
          );
        });
        if (!proceed) return;
      }
    }
  } catch (e) {
    console.error("[onBaslatDevam] pre-check failed:", e);
    // If the check fails, allow the action to proceed
  }

  const confirmText =
    state.value === "paused"
      ? __("Duruş sonlandırılıp işleme devam edilecek.")
      : __("İşlem başlatılacak.");
  frappe.confirm(confirmText, async () => callIslem("Baslat"));
}

async function onDurus() {
  const reasons = await frappe.db.get_list("KTA Durus Sebebi", { filters: { is_system: 0 }, fields: ["name"], limit: 100 });
  const reasonOptions = reasons.map((r: any) => r.name).join("\n");

  const dialog = frappe.prompt(
    durusFields(reasonOptions),
    async (v: any) => {
      if ((v.durus_nedeni === "Diğer" || v.durus_nedeni === "Diger") && !v.aciklama) {
        frappe.msgprint(__("Duruş nedeni 'Diğer' olduğunda açıklama girmek zorunludur."));
        return;
      }
      callIslem("Durus", v.durus_nedeni, v.aciklama);
    },
    __("Duruş Bilgisi"),
    __("Duruş Başlat")
  );

  if (dialog) {
    const field = dialog.get_field("durus_nedeni");
    if (field) {
      field.df.on_change = () => {
        const val = dialog.get_value("durus_nedeni");
        if (val === "Diğer" || val === "Diger") {
          dialog.set_df_property("aciklama", "reqd", 1);
        } else {
          dialog.set_df_property("aciklama", "reqd", 0);
        }
      };
    }
  }
}

function onBitir() {
  frappe.confirm(__("İşlem bitirilecek. Devam etmek istediğinizden emin misiniz?"), async () => {
    try {
      await callIslem("Bitis", null, null, 0);
      checkAutoPausedCards();
    } catch (e) {
      console.error(e);
    }
  });
}

async function setQC(nextValue: string) {
  if (!canEditQC.value) {
    frappe.msgprint(__("QC güncelleme yetkiniz yok."));
    return;
  }

  const next = (nextValue || "").trim();
  const current = (qcLabel.value || "").trim();

  // Same value: no-op
  if (!next || next === current) {
    qcFormValue.value = current || "Onay Bekliyor";
    return;
  }

  // "Onaylandı" veya "Reddedildi" → önce template'leri kontrol et
  if (next === "Onaylandı" || next === "Reddedildi") {
    const currentDocname = docname.value; // LOCK DOCNAME TO PREVENT STATE LEAKAGE
    try {
      qcSaving.value = true;
      const res = await getQcTemplates();
      
      // ABAORT IF ROUTE CHANGED DURING ASYNC FETCH
      if (docname.value !== currentDocname) return;

      if (res.message && res.message.templates && res.message.templates.length > 0) {
        // Template varsa → modal aç
        qcTemplates.value = res.message.templates;
        qcDefaultTemplate.value = res.message.default_template;
        qcItemCode.value = res.message.item_code;
        qcIntent.value = next === "Reddedildi" ? "reject" : "approve";
        showQcModal.value = true;
        qcFormValue.value = current || "Onay Bekliyor";
        return;
      }
    } catch (e) {
      console.error("QC templates fetch failed", e);
    } finally {
      qcSaving.value = false;
    }

    // Template yoksa: Reddedildi için confirm iste, Onaylandı direkt geç
    if (next === "Reddedildi") {
      const confirmed = await new Promise<boolean>((resolve) => {
        frappe.confirm(
          __("Kalite kontrol belgesi olmadan reddetmek istediğinizden emin misiniz?"),
          () => resolve(true),
          () => resolve(false)
        );
      });
      // ABAORT IF ROUTE CHANGED DURING CONFIRM
      if (docname.value !== currentDocname) return;

      if (!confirmed) {
        qcFormValue.value = current || "Onay Bekliyor";
        return;
      }
    }
    
    // Last safety check
    if (docname.value !== currentDocname) return;
  }

  // Template bulunamadı veya "Onay Bekliyor" → direkt kaydet
  qcFormValue.value = next;
  qcSaving.value = true;

  try {
    await updateQC(next);
    const indicator = next === "Reddedildi" ? "red" : "green";
    frappe.show_alert({ message: __("Kalite durumu güncellendi"), indicator });
    tab.value = "kalite";
  } catch (e) {
    qcFormValue.value = (qcLabel.value || "Onay Bekliyor").trim();
    throw e;
  } finally {
    qcSaving.value = false;
  }
}

async function handleStandardQcSubmit(payload: any) {
    try {
        const fullPayload = { ...payload, intent: qcIntent.value };
        if (qcTargetRow.value) {
            fullPayload.rowname = qcTargetRow.value;
        }
        await submitStandardQC(fullPayload);
        const ok = qcIntent.value === "approve";
        frappe.show_alert({
            message: ok ? __("Kalite belgesi oluşturuldu ve onaylandı") : __("Kalite belgesi oluşturuldu ve reddedildi"),
            indicator: ok ? "green" : "red",
        });
    } catch (e) {
        console.error("Standard QC submission failed", e);
        throw e;
    } finally {
        qcTargetRow.value = null;
    }
}

async function setSubOpQC(rowname: string, item_code: string, intent: "approve" | "reject" = "approve") {
  if (!canEditQC.value) {
    frappe.msgprint(__("QC güncelleme yetkiniz yok."));
    return;
  }

  try {
    qcSaving.value = true;
    const res = await getQcTemplates();
    
    if (res.message && res.message.templates && res.message.templates.length > 0) {
      qcTemplates.value = res.message.templates;
      qcDefaultTemplate.value = res.message.default_template;
      qcItemCode.value = item_code || res.message.item_code;
      qcIntent.value = intent;
      qcTargetRow.value = rowname;
      showQcModal.value = true;
    } else {
      frappe.msgprint(__("Bu operasyon için kalite kontrol şablonu bulunamadı."));
    }
  } catch(e) {
    console.error("SubOp QC templates fetch failed", e);
  } finally {
    qcSaving.value = false;
  }
}

watch(
  docname,
  async (next, prev) => {
    if (!next) {
      doc.value = null;
      return;
    }

    try {
      // if (next !== prev) tab.value = "info";
      await load();
    } catch (e) {
      // Navigation (breadcrumb/home) sırasında request abort / route değişimi gibi durumlarda
      // watcher'ın "Unhandled error" vermesini engelle.
      console.error("[watch docname] load failed during navigation:", e);
      doc.value = null;
    }
  },
  { immediate: true }
);

</script>

<template>
  <div class="ck-page">
    <CkTopbar :onBack="backToList" :onOpenForm="openForm" />

    <Transition name="ck-slide-down">
      <button type="button" v-if="pendingUpdate && !loading" class="ck-pending-floating" :title="__('Şimdi Yenile')" @click="refreshNow">
        <span class="ck-dot"></span>{{ __("Bekleyen güncellemeler var...") }}</button>
    </Transition>

    <div v-if="loading" class="ck-muted">{{ __("Yükleniyor...") }}</div>
    <div v-else-if="!doc" class="ck-empty">{{ __("Kayıt bulunamadı.") }}</div>

    <template v-else>
      <CkChips
        :durumLabel="durumLabel"
        :statusClass="statusClass"
        :qcLabel="qcLabel"
        :qcClass="qcClass"
      />

      <CkActionbar
        :showStart="showStart"
        :showResume="showResume"
        :showStop="showStop"
        :showFinish="showFinish"
        :qcApproved="qcApproved"
        :qcBypass="qcBypass"
        :onBaslatDevam="onBaslatDevam"
        :onDurus="onDurus"
        :onBitir="onBitir"
      />

      <!-- Timeout Banner Uyarısı -->
      <div v-if="showTimeoutWarning" class="ck-timeout-alert text-center margin-bottom">
        <span v-html="__('<b>⚠️ Dikkat:</b> Bu kart <b>{0} dakikayı</b> aştı! Lütfen işlem bittiyse bitirin.', [doc.kart_uyari_suresi_dk || 400])"></span>
      </div>

      <CkTabs :modelValue="tab" :onChange="(t) => (tab = t)" />

      <Transition name="ck-fade" mode="out-in">
        <div :key="tab" class="ck-tab-anim-wrapper">
          <InfoView v-if="tab === 'info'" :doc="doc" />

          <AltOperasyonView
            v-else-if="tab === 'alt_operasyon'"
            :doc="doc"
            :canEditData="canEditData"
            :onAdd="addAltOperasyon"
            :onUpdate="updateAltOperasyon"
            :onDelete="deleteAltOperasyon"
          />

          <HurdaView
            v-else-if="tab === 'hurda'"
            :doc="doc"
            :canEditData="canEditData"
            :onAdd="addHurda"
            :onUpdate="updateHurda"
            :onDelete="deleteHurda"
          />

          <DurusView v-else-if="tab === 'durus'" :doc="doc" />

          <KaliteView
            v-else-if="tab === 'kalite'"
            :doc="doc"
            :qcLabel="qcLabel"
            :qcOptions="qcOptions"
            :qcFormValue="qcFormValue"
            :canEditQC="canEditQC"
            :canEditData="canEditData"
            :qcSaving="qcSaving"
            :onSetQC="setQC"
            :onSetSubOpQC="setSubOpQC"
            :onAddIdc="addIdcOlcumu"
            :onUpdateIdc="updateIdcOlcumu"
            :onDeleteIdc="deleteIdcOlcumu"
            :onAddKrimp="addKrimpOlcumu"
            :onUpdateKrimp="updateKrimpOlcumu"
            :onDeleteKrimp="deleteKrimpOlcumu"
            :onAddEnjeksiyon="addEnjeksiyonOlcumu"
            :onUpdateEnjeksiyon="updateEnjeksiyonOlcumu"
            :onDeleteEnjeksiyon="deleteEnjeksiyonOlcumu"
            :onAddBarkod="addBarkodKaydi"
            :onUpdateBarkod="updateBarkodKaydi"
            :onDeleteBarkod="deleteBarkodKaydi"
            />

          <BakimView
            v-else-if="tab === 'bakim'"
            :doc="doc"
            />
        </div>
      </Transition>
    </template>

    <QualityInspectionModal
        :show="showQcModal"
        :templates="qcTemplates"
        :defaultTemplate="qcDefaultTemplate"
        :itemCode="qcItemCode"
        :intent="qcIntent"
        :onClose="() => { showQcModal = false; qcTargetRow = null; }"
        :onFetchDetails="getTemplateDetails"
        :onSubmit="handleStandardQcSubmit"
    />

    <AutoPausedModal
        :show="showAutoPausedModal"
        :cards="autoPausedCards"
        :operator="doc?.operator"
        :onAction="handleAutoPausedAction"
        :onClose="() => showAutoPausedModal = false"
    />
  </div>
</template>

<style>
/* Pending Update Indicator */
.ck-pending-floating {
  position: fixed; top: 70px; left: 50%; transform: translateX(-50%); z-index: 100;
  display: inline-flex; align-items: center; gap: 8px; width: max-content; max-width: calc(100vw - 24px);
  background: var(--ck-info-bg); color: var(--ck-info); padding: 6px 14px; border-radius: 20px;
  font-family: inherit; font-size: 12px; font-weight: 700; line-height: 1.3; text-align: center;
  border: 1px solid var(--ck-info-border); backdrop-filter: blur(12px);
  box-shadow: 0 4px 12px var(--ck-glass-shadow); cursor: pointer; pointer-events: auto; appearance: none;
  transition: background-color 0.2s ease, box-shadow 0.2s ease, transform 0.15s ease;
}
.ck-pending-floating:hover { background: var(--ck-info-hover-bg); }
.ck-pending-floating:focus-visible { outline: 2px solid var(--ck-info); outline-offset: 2px; }
.ck-pending-floating:active { transform: translateX(-50%) scale(0.98); }

.ck-dot {
  width: 8px; height: 8px; flex-shrink: 0; background: var(--ck-info); border-radius: 50%;
  animation: ck-pulse 1.5s infinite;
}

@keyframes ck-pulse {
  0% { transform: scale(0.95); opacity: 0.5; }
  50% { transform: scale(1.1); opacity: 1; }
  100% { transform: scale(0.95); opacity: 0.5; }
}

/* Transitions */
.ck-slide-down-enter-active, .ck-slide-down-leave-active {
  transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
}
.ck-slide-down-enter-from, .ck-slide-down-leave-to {
  opacity: 0;
  transform: translate(-50%, -20px);
}

:root {
  /* Surfaces */
  --ck-bg: var(--bg-color, #f3f4f6);
  --ck-surface: var(--card-bg, var(--fg-color, #ffffff));

  /* Text */
  --ck-text: var(--text-color, #111827);
  --ck-text-muted: var(--text-muted, rgba(17, 24, 39, 0.65));

  /* Glassmorphism Variables (Light Default) */
  --ck-glass-bg: rgba(0, 0, 0, 0.03);
  --ck-glass-border: rgba(0, 0, 0, 0.08);
  --ck-glass-border-soft: rgba(0, 0, 0, 0.04);
  --ck-glass-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.6);
  --ck-glass-bottom-edge: rgba(0, 0, 0, 0.1);
  --ck-glass-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);

  /* Borders */
  --ck-border: var(--ck-glass-border);
  --ck-border-soft: var(--ck-glass-border-soft);
  --ck-border-strong: rgba(0, 0, 0, 0.16);

  /* Brand */
  --ck-primary: var(--primary, #111);
  --ck-secondary: var(--secondary);
  --ck-primary-contrast: var(--primary-contrast, #fff);

  /* Buttons / misc */
  --ck-ghost-bg: var(--control-bg, rgba(0, 0, 0, .06));
  --ck-focus: var(--primary, #3b82f6);

  /* Semantic colors */
  --ck-danger: var(--danger, #ef4444);
  --ck-warning: var(--warning, #f59e0b);
  --ck-success: var(--success, #22c55e);
  --ck-finished-bg: var(--success, #22c55e);
  --ck-info: var(--info, #3b82f6);
  --ck-cancelled: var(--gray-500, #6b7280);

  /* Badge backgrounds */
  --ck-danger-bg: var(--alert-danger-bg, rgba(239, 68, 68, .14));
  --ck-warning-bg: var(--alert-warning-bg, rgba(245, 158, 11, .16));
  --ck-success-bg: var(--alert-success-bg, rgba(34, 197, 94, .14));
  --ck-info-bg: var(--alert-info-bg, rgba(59, 130, 246, .14));
  --ck-info-hover-bg: rgba(59, 130, 246, .22); --ck-info-border: rgba(59, 130, 246, .3);
}

[data-theme="dark"] {
  --ck-glass-bg: rgba(255, 255, 255, 0.04);
  --ck-glass-border: rgba(255, 255, 255, 0.08);
  --ck-glass-border-soft: rgba(255, 255, 255, 0.04);
  
  --ck-glass-highlight: inset 0 1px 0 rgba(255, 255, 255, 0.12);
  --ck-glass-bottom-edge: rgba(0, 0, 0, 0.3);
  --ck-glass-shadow: 0 8px 32px rgba(0, 0, 0, 0.15);

  --ck-border-strong: rgba(255, 255, 255, 0.15);

  --ck-danger-bg: rgba(239, 68, 68, 0.18);
  --ck-warning-bg: rgba(245, 158, 11, 0.18);
  --ck-success-bg: rgba(34, 197, 94, 0.18);
  --ck-info: var(--info, #60a5fa); --ck-info-bg: rgba(59, 130, 246, 0.18);
  --ck-info-hover-bg: rgba(59, 130, 246, 0.28); --ck-info-border: rgba(96, 165, 250, 0.35);
}

/* =========================
   BASE STYLES
   ========================= */

.ck-page {
  padding: 12px;
  color: var(--ck-text);
}

.ck-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
  border-bottom: solid 2px var(--gray-400);
  padding-bottom: 12px;
}

.ck-topbar-title {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.ck-title {
  font-weight: 700;
  font-size: 15px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ck-timeout-alert {
  background-color: var(--alert-danger-bg, rgba(239, 68, 68, .14));
  color: var(--danger, #ef4444);
  border: 1px solid var(--danger, #ef4444);
  border-radius: 8px;
  padding: 10px;
  font-size: 13px;
  margin-top: -4px;
  margin-bottom: 8px;
}

.ck-btn {
  border: 1px solid var(--ck-glass-border);
  border-bottom: 2px solid var(--ck-glass-bottom-edge);
  border-radius: 12px;
  padding: 12px 14px;
  font-weight: 800;
  box-shadow: var(--ck-glass-shadow), var(--ck-glass-highlight);
  transition: all 0.2s cubic-bezier(0.2, 0.8, 0.2, 1);
  font-size: 14px;
}

.ck-btn:active {
  transform: scale(0.96) translateY(2px);
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.1), inset 0 2px 4px rgba(0, 0, 0, 0.2);
  border-bottom-width: 1px;
}

.ck-btn--wide {
  flex: 1;
}

.ck-btn--secondary {
  background: var(--ck-ghost-bg);
  color: var(--ck-primary-contrast);
}

.ck-btn--success {
  background: var(--ck-success);
  color: var(--ck-primary-contrast);
}

.ck-btn--warning {
  background: var(--ck-warning);
  color: var(--ck-warning-contrast);
}

.ck-btn--danger {
  background: var(--ck-danger);
  color: var(--white);
}

.ck-btn--ghost {
  background: var(--ck-ghost-bg);
  color: var(--ck-text);
}

.ck-actionbar {
  position: sticky;
  top: 0;
  z-index: 5;
  display: flex;
  gap: 8px;
  padding-bottom: 11px;
}

.ck-muted {
  opacity: 1;
  color: var(--ck-text-muted);
  font-size: 12px;
}

.ck-empty {
  opacity: 1;
  color: var(--ck-text-muted);
  padding: 16px 0;
  text-align: center;
}

.ck-card {
  border: 1px solid var(--ck-glass-border);
  border-radius: 16px;
  padding: 12px 6px;
  background: var(--ck-surface);
  box-shadow: var(--ck-glass-shadow);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
}

.ck-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 8px;
  border-bottom: 1px solid var(--ck-glass-border-soft);
  align-items: center;
}

@media (max-width: 320px) {
  .ck-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }
  .ck-row b {
    text-align: left;
  }
}

.ck-row:last-child {
  border-bottom: 0;
}

.ck-row span {
  opacity: 0.8;
  color: var(--ck-text-muted);
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

.ck-row b {
  font-weight: 800;
  font-size: 14px;
  text-align: right;
  color: var(--ck-text);
  word-break: break-word;
}
.ck-tabs {
  display: flex;
  flex-wrap: nowrap;
  gap: 4px;
  padding: 6px;
  background: var(--ck-glass-bg);
  border-radius: 16px;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  scrollbar-width: none;
  border: 1px solid var(--ck-glass-border-soft);
  box-shadow: inset 0 2px 4px rgba(0,0,0,0.02);
  margin-top: 10px;
  margin-bottom: 10px;
}

.ck-tabs::-webkit-scrollbar {
  display: none;
}

.ck-tab {
  flex: 0 0 auto;
  white-space: nowrap;
  border: none;
  border-radius: 12px;
  padding: 10px 16px;
  font-weight: 700;
  background: transparent;
  color: var(--ck-text-muted);
  font-size: 13px;
  transition: all 0.25s ease;
  cursor: pointer;
  text-align: center;
}

.ck-tab:active {
  transform: scale(0.95);
}

.ck-tab.is-active {
  background: var(--ck-surface);
  color: var(--ck-text);
  box-shadow: var(--ck-glass-shadow);
  border: 1px solid var(--ck-glass-border);
}

@media (min-width: 768px) {
  .ck-tab {
    flex: 1;
  }
}


.ck-mini-list {
  display: grid;
  gap: 10px;
}

.ck-mini-item {
  padding: 10px 10px;
  border-bottom: 1px dashed var(--ck-border-soft);
}

.ck-mini-item:last-child {
  border-bottom: 0;
}

/* =========================
   STATES (primarily for global or external use if any)
   ========================= */

/* =========================
   QC segmented toggle
   ========================= */

.ck-qc-toggle {
  padding: 0px 6px;
  width: 100%;
  display: flex;
  gap: 8px;
}

.ck-qc-toggle__btn {
  flex: 1;
  min-width: 0;
  padding: 10px 10px;
  border-radius: 12px;
  border: 1px solid var(--ck-border-strong);
  background: var(--ck-surface);
  font-weight: 800;
  font-size: 13px;
  line-height: 1.1;
  cursor: pointer;
  transition: transform 0.05s ease, background 0.15s ease, border-color 0.15s ease;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--ck-text);
}

.ck-qc-toggle__btn:active {
  transform: scale(0.99);
}

.ck-qc-toggle__btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* text colors */
.ck-qc-toggle__btn.is-pending {
  color: var(--ck-pending-fg);
}
.ck-qc-toggle__btn.is-ok {
  color: var(--ck-running-fg);
}
.ck-qc-toggle__btn.is-reject {
  color: var(--ck-rejected-fg);
}

/* active backgrounds + borders */
.ck-qc-toggle__btn.is-active.is-pending {
  background: var(--blue);
  border-color: var(--blue-800);
  color: var(--white);
}

.ck-qc-toggle__btn.is-active.is-ok {
  background: var(--ck-success);
  border-color: var(--green-700);
  color: var(--white);
}

.ck-qc-toggle__btn.is-active.is-reject {
  background: var(--ck-danger);
  border-color: var(--red-900);
  color: var(--white);
}
.ck-qc-header{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  border-bottom-width: 1px;
  border-bottom-style: solid;
  border-bottom-color: var(--fg-hover-color);
  padding: 14px 6px;
  background: var(--btn-default-bg);
}
@media (max-width: 420px) {
  .ck-qc-toggle {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 8px;
    padding: 0px 6px;
  }

  .ck-qc-toggle__btn {
    width: 100%;
    flex: unset;
  }

  .ck-qc-toggle__btn:nth-child(3) {
    grid-column: 1 / -1;
  }
}

/* =========================
   TAB TRANSITIONS
   ========================= */
.ck-fade-enter-active,
.ck-fade-leave-active {
  transition: opacity 0.12s ease-out, transform 0.12s ease-out;
}
.ck-fade-enter-from,
.ck-fade-leave-to {
  opacity: 0;
  transform: translateY(4px) scale(0.995);
}
</style>
