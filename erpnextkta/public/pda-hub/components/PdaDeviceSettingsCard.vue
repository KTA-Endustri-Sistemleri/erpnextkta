<script setup lang="ts">
import { ref } from "vue";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  canManageDevices: boolean;
  isDeviceAdminRole: boolean;
  isPdaPinSession: boolean;
  isRegisteredDevice: boolean;
  deviceName: string | null;
  authorizedBy: string | null;
  authorizedOn: string | null;
}>();

const emit = defineEmits<{
  (e: "device-updated", payload: { is_registered_device: boolean; device_name: string | null }): void;
}>();

const deviceNameInput = ref("");
const notesInput = ref("");
const saving = ref(false);
const errorMsg = ref("");

async function registerDevice() {
  if (saving.value || !props.canManageDevices) return;
  errorMsg.value = "";

  const cleanName = deviceNameInput.value.trim();
  if (!cleanName) {
    errorMsg.value = __("Cihaz adı zorunludur.");
    return;
  }

  saving.value = true;
  try {
    const cleanNotes = notesInput.value.trim();
    const res = await window.frappe.call({
      method: "erpnextkta.kta_stock.services.pda_service.pda_register_current_device",
      args: {
        device_name: cleanName,
        notes: cleanNotes || null,
      },
      quiet: true,
    });
    const registeredName = res?.message?.device_name || cleanName;
    deviceNameInput.value = "";
    notesInput.value = "";
    window.frappe.show_alert({
      message: __("Cihaz paylaşımlı terminal olarak kaydedildi."),
      indicator: "green",
    });
    emit("device-updated", {
      is_registered_device: true,
      device_name: registeredName,
    });
  } catch (err: any) {
    errorMsg.value = err?.message || __("Cihaz paylaşımlı terminal olarak kaydedilemedi.");
  } finally {
    saving.value = false;
  }
}

async function executeRevokeDevice() {
  if (saving.value || !props.canManageDevices) return;
  errorMsg.value = "";
  saving.value = true;
  try {
    await window.frappe.call({
      method: "erpnextkta.kta_stock.services.pda_service.pda_revoke_current_device",
      quiet: true,
    });
    window.frappe.show_alert({
      message: __("Cihazın paylaşımlı terminal yetkisi kaldırıldı."),
      indicator: "green",
    });
    emit("device-updated", {
      is_registered_device: false,
      device_name: null,
    });
  } catch (err: any) {
    errorMsg.value = err?.message || __("Cihazın yetkisi kaldırılamadı.");
  } finally {
    saving.value = false;
  }
}

function requestRevokeDevice() {
  if (saving.value || !props.canManageDevices) return;
  errorMsg.value = "";
  window.frappe.confirm(
    __("Bu cihazın paylaşımlı terminal yetkisini kaldırmak istediğinizden emin misiniz?"),
    () => {
      void executeRevokeDevice();
    },
  );
}
</script>

<template>
  <section v-if="isDeviceAdminRole" class="pda-module-card" data-testid="device-settings-card">
    <div class="settings-card-head">
      <h3 class="settings-card-title">📱 {{ __("Paylaşımlı Terminal Yönetimi") }}</h3>
    </div>

    <p v-if="isPdaPinSession && !canManageDevices" class="settings-info-box" data-testid="device-pin-session-hint">
      {{ __("Paylaşımlı terminal kaydı veya yetki iptali için ERPNext parolanızla giriş yapmalısınız.") }}
    </p>

    <div v-else-if="canManageDevices && !isRegisteredDevice" class="settings-form-stack">
      <div class="pda-field-group">
        <label class="pda-field-label" for="pda-device-name">{{ __("Cihaz Adı") }}</label>
        <input
          id="pda-device-name"
          v-model="deviceNameInput"
          type="text"
          class="pda-control-input"
          :placeholder="__('AMBAR-ZEBRA-01')"
          data-testid="device-name-input"
          autocomplete="off"
        />
      </div>

      <div class="pda-field-group">
        <label class="pda-field-label" for="pda-device-notes">{{ __("Notlar") }}</label>
        <input
          id="pda-device-notes"
          v-model="notesInput"
          type="text"
          class="pda-control-input"
          :placeholder="__('Opsiyonel konum veya cihaz açıklaması')"
          data-testid="device-notes-input"
          autocomplete="off"
        />
      </div>

      <div v-if="errorMsg" class="settings-error-box">{{ errorMsg }}</div>

      <button
        type="button"
        class="pda-btn-primary-lg"
        data-testid="register-device-btn"
        :disabled="saving"
        @click="registerDevice"
      >
        {{ __("Bu Cihazı Paylaşımlı Terminal Olarak Kaydet") }}
      </button>
    </div>

    <div v-else-if="canManageDevices && isRegisteredDevice" class="settings-form-stack">
      <div class="device-meta-box" data-testid="registered-device-info">
        <div class="device-meta-row">
          <span class="device-meta-label">{{ __("Kayıtlı Cihaz") }}:</span>
          <strong class="device-meta-val">{{ deviceName || "—" }}</strong>
        </div>
        <div v-if="authorizedBy" class="device-meta-row">
          <span class="device-meta-label">{{ __("Yetkilendiren") }}:</span>
          <span class="device-meta-val">{{ authorizedBy }}</span>
        </div>
        <div v-if="authorizedOn" class="device-meta-row">
          <span class="device-meta-label">{{ __("Yetkilendirme Tarihi") }}:</span>
          <span class="device-meta-val">{{ authorizedOn }}</span>
        </div>
      </div>

      <div v-if="errorMsg" class="settings-error-box">{{ errorMsg }}</div>

      <button
        type="button"
        class="pda-btn-danger-lg"
        data-testid="revoke-device-btn"
        :disabled="saving"
        @click="requestRevokeDevice"
      >
        {{ __("Bu Cihazın Yetkisini Kaldır") }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.settings-form-stack { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.settings-card-title { margin: 0; font-size: 1.02rem; font-weight: 800; }
.settings-info-box {
  margin: 0; padding: 10px 12px; border-radius: 10px; background: var(--pda-surface-alt);
  border: 1px solid var(--border-color); color: var(--text-muted); font-size: 0.85rem; line-height: 1.4;
}
.settings-error-box {
  padding: 9px 12px; border-radius: 10px; background: rgba(239, 68, 68, 0.12);
  color: var(--pda-danger); font-size: 0.85rem; font-weight: 700;
}
.device-meta-box {
  display: flex; flex-direction: column; gap: 6px; padding: 10px 12px; border-radius: 10px;
  background: var(--pda-surface-alt); border: 1px solid var(--border-color); font-size: 0.86rem; min-width: 0;
}
.device-meta-row { display: flex; flex-wrap: wrap; gap: 6px; align-items: baseline; min-width: 0; }
.device-meta-label { color: var(--text-muted); font-weight: 600; }
.device-meta-val { color: var(--text-color); word-break: break-word; }
.pda-btn-danger-lg {
  width: 100%; min-height: 46px; padding: 10px 14px; border-radius: 10px;
  border: 1px solid rgba(239, 68, 68, 0.45); background: rgba(239, 68, 68, 0.14);
  color: var(--pda-danger); font-size: 0.92rem; font-weight: 800; cursor: pointer;
}
.pda-btn-danger-lg:disabled { opacity: 0.6; cursor: not-allowed; }
</style>
