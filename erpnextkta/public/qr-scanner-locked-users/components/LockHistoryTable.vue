<script setup lang="ts">
import {
  formatDateTime,
  formatOriginalScan,
  getDuplicateBadgeClass,
  type DuplicateType,
  type LockHistoryRecord,
} from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  records: LockHistoryRecord[];
  isLoading: boolean;
  error: string | null;
}>();

const emit = defineEmits<{
  (e: "retry"): void;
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
      {{ __("Kilit geçmişi yükleniyor...") }}
    </div>

    <div
      v-else-if="error && records.length === 0"
      class="error-state"
      role="alert"
    >
      <div class="error-title">{{ __("Kilit Geçmişi Yüklenemedi") }}</div>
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
      <div class="empty-title">
        {{ __("Henüz kilit geçmişi kaydı bulunmuyor.") }}
      </div>
      <div class="empty-subtitle">
        {{ __("Oluşan kilit ve kilit açma işlemleri burada listelenir.") }}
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
        <div
          v-for="item in records"
          :key="item.name"
          class="lock-card history-card"
        >
          <div class="card-header-row">
            <div class="user-identity">
              <span class="user-fullname">{{
                item.locked_user_full_name || item.locked_user
              }}</span>
              <span class="user-id">({{ item.locked_user }})</span>
            </div>
            <div class="badge-group">
              <span
                class="dup-badge"
                :class="getDuplicateBadgeClass(item.duplicate_type)"
              >
                ● {{ getDuplicateLabel(item.duplicate_type) }}
              </span>
              <span
                class="status-badge"
                :class="
                  item.status === 'Locked' ? 'status-locked' : 'status-unlocked'
                "
              >
                {{ item.status === "Locked" ? __("Locked") : __("Unlocked") }}
              </span>
            </div>
          </div>

          <div class="card-meta-row">
            <span class="meta-item">
              <span class="meta-label">{{ __("QR") }}:</span>
              <span class="mono">{{ item.duplicate_qr_code || "—" }}</span>
            </span>
            <span class="meta-sep" aria-hidden="true">|</span>
            <span class="meta-item">
              <span class="meta-label">{{ __("Kilit") }}:</span>
              <span>{{ formatDateTime(item.locked_at) }}</span>
            </span>
          </div>

          <div class="card-meta-row secondary-meta">
            <span class="meta-item">
              <span class="meta-label">{{ __("İlk Okutma") }}:</span>
              <span>{{ formatOriginalScan(item) }}</span>
            </span>
          </div>

          <div class="card-meta-row secondary-meta">
            <span class="meta-item">
              <span class="meta-label">{{ __("Kilidi Açan") }}:</span>
              <span>{{
                item.unlocked_by_full_name || item.unlocked_by || "—"
              }}</span>
            </span>
            <span class="meta-sep" aria-hidden="true">|</span>
            <span class="meta-item">
              <span class="meta-label">{{ __("Açılma") }}:</span>
              <span>{{ formatDateTime(item.unlocked_at) }}</span>
            </span>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
