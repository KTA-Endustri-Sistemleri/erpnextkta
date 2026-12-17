<script setup lang="ts">
import {
  formatDateTime,
  formatOriginalScan,
  getDuplicateBadgeClass,
  type DuplicateType,
  type LockedUserRecord,
} from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  records: LockedUserRecord[];
  isLoading: boolean;
  error: string | null;
  isUnlocking: Record<string, boolean>;
}>();

const emit = defineEmits<{
  (e: "retry"): void;
  (e: "unlock", record: LockedUserRecord): void;
}>();

function getDuplicateLabel(type?: DuplicateType | null): string {
  if (type === "Consecutive") return __("Arka Arkaya Okutma");
  if (type === "Historical") return __("Geçmiş Kayıt Tekrarı");
  if (type === "Legacy") return __("Eski Kilit");
  return type ? __(type) : __("Bilinmiyor");
}
</script>

<template>
  <div>
    <div v-if="isLoading" class="loading-state">
      {{ __("Kilitli kullanıcılar yükleniyor...") }}
    </div>

    <div
      v-else-if="error && records.length === 0"
      class="error-state"
      role="alert"
    >
      <div class="error-title">
        {{ __("Kilitli Kullanıcılar Yüklenemedi") }}
      </div>
      <div class="error-subtitle">{{ error }}</div>
      <button
        type="button"
        class="btn btn-secondary btn-sm retry-btn"
        @click="emit('retry')"
      >
        {{ __("Tekrar Dene") }}
      </button>
    </div>

    <div v-else-if="records.length === 0" class="empty-state">
      <svg
        width="48"
        height="48"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.5"
        stroke-linecap="round"
        stroke-linejoin="round"
        class="empty-icon"
        aria-hidden="true"
      >
        <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
        <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
      </svg>
      <div class="empty-title">
        {{ __("Harika! Kilitli hiçbir kullanıcı yok.") }}
      </div>
      <div class="empty-subtitle">
        {{ __("Saha operasyonu kesintisiz devam ediyor.") }}
      </div>
    </div>

    <template v-else>
      <div v-if="error" class="refresh-warning-banner" role="alert">
        <span>{{ __("Son yenileme başarısız oldu: {0}", [error]) }}</span>
        <button type="button" class="btn-link-retry" @click="emit('retry')">
          {{ __("Tekrar Dene") }}
        </button>
      </div>

      <div class="card-list">
        <div v-for="record in records" :key="record.name" class="lock-card">
          <div class="card-header-row">
            <div class="user-identity">
              <span class="user-fullname">{{
                record.locked_user_full_name || record.locked_user
              }}</span>
              <span class="user-id">({{ record.locked_user }})</span>
            </div>
            <span
              class="dup-badge"
              :class="getDuplicateBadgeClass(record.duplicate_type)"
            >
              ● {{ getDuplicateLabel(record.duplicate_type) }}
            </span>
          </div>

          <div class="card-meta-row">
            <span class="meta-item">
              <span class="meta-label">{{ __("QR") }}:</span>
              <span class="mono">{{ record.duplicate_qr_code || "—" }}</span>
            </span>
            <span class="meta-sep" aria-hidden="true">|</span>
            <span class="meta-item">
              <span class="meta-label">{{ __("Kilit") }}:</span>
              <span>{{ formatDateTime(record.locked_at) }}</span>
            </span>
          </div>

          <div class="card-footer-row">
            <div class="original-scan-info">
              <span class="meta-label">{{ __("İlk Okutma") }}:</span>
              <span>{{ formatOriginalScan(record) }}</span>
            </div>

            <button
              type="button"
              class="btn btn-danger btn-sm unlock-btn"
              :disabled="Boolean(isUnlocking[record.locked_user])"
              @click="emit('unlock', record)"
            >
              <svg
                v-if="isUnlocking[record.locked_user]"
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                class="spin-anim"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <line x1="12" y1="2" x2="12" y2="6"></line>
                <line x1="12" y1="18" x2="12" y2="22"></line>
                <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
                <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
                <line x1="2" y1="12" x2="6" y2="12"></line>
                <line x1="18" y1="12" x2="22" y2="12"></line>
                <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"></line>
                <line x1="16.24" y1="4.93" x2="19.07" y2="7.76"></line>
              </svg>
              <svg
                v-else
                width="14"
                height="14"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2"
                stroke-linecap="round"
                stroke-linejoin="round"
                aria-hidden="true"
              >
                <rect x="3" y="11" width="18" height="11" rx="2" ry="2"></rect>
                <path d="M7 11V7a5 5 0 0 1 9.9-1"></path>
              </svg>
              {{
                isUnlocking[record.locked_user]
                  ? __("Açılıyor...")
                  : __("Kilidi Kaldır")
              }}
            </button>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
