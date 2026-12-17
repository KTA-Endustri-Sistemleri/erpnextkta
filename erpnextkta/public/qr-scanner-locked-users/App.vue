<script setup lang="ts">
import { onMounted, onUnmounted } from "vue";
import { useLockedUsers } from "./composables/useLockedUsers";
import ActiveLocksTable from "./components/ActiveLocksTable.vue";
import LockHistoryTable from "./components/LockHistoryTable.vue";
import UnlockConfirmModal from "./components/UnlockConfirmModal.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  activeTab,
  lockedUsers,
  historyRecords,
  isLoading,
  isHistoryLoading,
  lockedError,
  historyError,
  isUnlocking,
  pendingConfirmRecord,
  retryLockedUsers,
  retryHistory,
  switchTab,
  handleUnlockClick,
  closeConfirmModal,
  confirmHistoricalUnlock,
  mount,
  dispose,
} = useLockedUsers();

onMounted(() => mount());
onUnmounted(() => dispose());
</script>

<template>
  <div class="locked-users-container">
    <div class="dashboard-topbar">
      <div
        class="tab-bar"
        role="tablist"
        :aria-label="__('Kilit Yönetimi Sekmeleri')"
      >
        <button
          type="button"
          role="tab"
          class="tab-btn"
          :class="{ active: activeTab === 'active' }"
          :aria-selected="activeTab === 'active'"
          @click="switchTab('active')"
        >
          {{ __("Aktif Kilitliler ({0})", [lockedUsers.length]) }}
        </button>
        <button
          type="button"
          role="tab"
          class="tab-btn"
          :class="{ active: activeTab === 'history' }"
          :aria-selected="activeTab === 'history'"
          @click="switchTab('history')"
        >
          {{ __("Kilit Geçmişi") }}
        </button>
      </div>

      <a href="/app/qr-scan-lock-log" class="all-records-link">
        {{ __("Tüm Kayıtlar") }} ↗
      </a>
    </div>

    <ActiveLocksTable
      v-if="activeTab === 'active'"
      :records="lockedUsers"
      :is-loading="isLoading"
      :error="lockedError"
      :is-unlocking="isUnlocking"
      @retry="retryLockedUsers"
      @unlock="handleUnlockClick"
    />

    <LockHistoryTable
      v-else
      :records="historyRecords"
      :is-loading="isHistoryLoading"
      :error="historyError"
      @retry="retryHistory"
    />

    <UnlockConfirmModal
      :record="pendingConfirmRecord"
      :busy="
        Boolean(
          pendingConfirmRecord && isUnlocking[pendingConfirmRecord.locked_user],
        )
      "
      @close="closeConfirmModal"
      @confirm="confirmHistoricalUnlock"
    />
  </div>
</template>

<style>
.locked-users-container {
  max-width: 880px;
  margin: 0 auto;
  padding: 20px;
  box-sizing: border-box;
}
.locked-users-container .dashboard-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-bottom: 14px;
  margin-bottom: 18px;
  border-bottom: 1px solid var(--border-color);
}
.locked-users-container .tab-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.locked-users-container .tab-btn {
  border: 1px solid var(--border-color);
  background: var(--control-bg);
  color: var(--text-muted);
  border-radius: 8px;
  padding: 8px 14px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: all 0.15s ease;
}
.locked-users-container .tab-btn:hover {
  color: var(--text-color);
  border-color: var(--text-muted);
}
.locked-users-container .tab-btn.active {
  background: var(--primary, #2490ef);
  border-color: var(--primary, #2490ef);
  color: #ffffff;
}
.locked-users-container .all-records-link {
  font-size: 13px;
  font-weight: 600;
  color: var(--primary, #2490ef);
  text-decoration: none;
  padding: 6px 10px;
  border-radius: 6px;
}
.locked-users-container .all-records-link:hover {
  background: var(--control-bg);
  text-decoration: underline;
}
.locked-users-container .loading-state {
  text-align: center;
  padding: 40px 20px;
  color: var(--text-muted);
}
.locked-users-container .empty-state {
  text-align: center;
  padding: 48px 18px;
  background: var(--control-bg);
  border-radius: 10px;
  border: 1px solid var(--border-color);
}
.locked-users-container .empty-icon {
  opacity: 0.4;
  margin-bottom: 12px;
}
.locked-users-container .empty-title {
  font-size: 1.05rem;
  color: var(--text-muted);
  font-weight: 600;
}
.locked-users-container .empty-subtitle {
  font-size: 0.9rem;
  color: var(--text-light);
  margin-top: 4px;
}
.locked-users-container .error-state {
  text-align: center;
  padding: 36px 18px;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 10px;
  color: #991b1b;
}
.locked-users-container .error-title {
  font-size: 1.05rem;
  font-weight: 700;
}
.locked-users-container .error-subtitle {
  font-size: 0.9rem;
  margin-top: 6px;
  color: #7f1d1d;
}
.locked-users-container .retry-btn {
  margin-top: 14px;
  font-weight: 600;
}
.locked-users-container .refresh-warning-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 14px;
  margin-bottom: 12px;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 8px;
  color: #92400e;
  font-size: 13px;
}
.locked-users-container .btn-link-retry {
  background: none;
  border: none;
  padding: 0;
  color: inherit;
  font-weight: 700;
  text-decoration: underline;
  cursor: pointer;
}
.locked-users-container .card-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.locked-users-container .lock-card {
  background: var(--card-bg);
  border: 1px solid var(--border-color);
  border-radius: 10px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  transition: border-color 0.15s ease;
}
.locked-users-container .lock-card:hover {
  border-color: var(--text-light);
}
.locked-users-container .card-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.locked-users-container .user-identity {
  display: flex;
  align-items: baseline;
  gap: 6px;
  flex-wrap: wrap;
  min-width: 0;
}
.locked-users-container .user-fullname {
  font-weight: 700;
  font-size: 15px;
  color: var(--text-color);
  word-break: break-word;
}
.locked-users-container .user-id {
  font-size: 12.5px;
  color: var(--text-muted);
  word-break: break-all;
}
.locked-users-container .badge-group {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.locked-users-container .dup-badge,
.locked-users-container .status-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
}
.locked-users-container .badge-consecutive {
  background: #fef3c7;
  color: #92400e;
  border: 1px solid #f59e0b;
}
.locked-users-container .badge-historical {
  background: #fee2e2;
  color: #991b1b;
  border: 1px solid #ef4444;
}
.locked-users-container .badge-legacy {
  background: #e5e7eb;
  color: #374151;
  border: 1px solid #9ca3af;
}
.locked-users-container .status-locked {
  background: #fee2e2;
  color: #991b1b;
}
.locked-users-container .status-unlocked {
  background: #dcfce7;
  color: #166534;
}
.locked-users-container .card-meta-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  font-size: 13px;
  color: var(--text-color);
}
.locked-users-container .secondary-meta {
  color: var(--text-muted);
  font-size: 12.5px;
}
.locked-users-container .meta-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
  min-width: 0;
}
.locked-users-container .meta-label {
  color: var(--text-muted);
  font-weight: 600;
}
.locked-users-container .meta-sep {
  color: var(--text-light);
}
.locked-users-container .mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  word-break: break-all;
}
.locked-users-container .card-footer-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 6px;
  border-top: 1px dashed var(--border-color);
}
.locked-users-container .original-scan-info {
  font-size: 13px;
  color: var(--text-color);
  display: flex;
  align-items: center;
  gap: 5px;
  flex-wrap: wrap;
  min-width: 0;
}
.locked-users-container .unlock-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
}
.locked-users-container .btn-danger {
  background-color: var(--red-500, #dc3545);
  color: #ffffff;
  border: none;
  border-radius: 6px;
  padding: 6px 14px;
  cursor: pointer;
  transition: opacity 0.2s;
}
.locked-users-container .btn-danger:hover:not(:disabled) {
  opacity: 0.9;
}
.locked-users-container .btn-danger:disabled,
.locked-users-container .btn-secondary:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.locked-users-container .btn-secondary {
  background: var(--control-bg);
  color: var(--text-color);
  border: 1px solid var(--border-color);
  border-radius: 6px;
  padding: 6px 14px;
  cursor: pointer;
}
.locked-users-container .spin-anim {
  animation: lu-spin 1s linear infinite;
}
@keyframes lu-spin {
  100% {
    transform: rotate(360deg);
  }
}
[data-theme="dark"] .locked-users-container .error-state {
  background: rgba(239, 68, 68, 0.14);
  border-color: rgba(248, 113, 113, 0.35);
  color: #fca5a5;
}
[data-theme="dark"] .locked-users-container .error-subtitle {
  color: #fecaca;
}
[data-theme="dark"] .locked-users-container .refresh-warning-banner {
  background: rgba(245, 158, 11, 0.14);
  border-color: rgba(251, 191, 36, 0.4);
  color: #fde68a;
}
[data-theme="dark"] .locked-users-container .badge-consecutive {
  background: rgba(245, 158, 11, 0.2);
  color: #fde68a;
  border-color: rgba(251, 191, 36, 0.45);
}
[data-theme="dark"] .locked-users-container .badge-historical,
[data-theme="dark"] .locked-users-container .status-locked {
  background: rgba(239, 68, 68, 0.2);
  color: #fca5a5;
  border-color: rgba(248, 113, 113, 0.45);
}
[data-theme="dark"] .locked-users-container .badge-legacy {
  background: rgba(148, 163, 184, 0.2);
  color: #e2e8f0;
  border-color: rgba(148, 163, 184, 0.4);
}
[data-theme="dark"] .locked-users-container .status-unlocked {
  background: rgba(34, 197, 94, 0.2);
  color: #86efac;
}
@media (max-width: 420px) {
  .locked-users-container {
    padding: 10px;
  }
  .locked-users-container .tab-btn {
    padding: 7px 10px;
    font-size: 12.5px;
  }
  .locked-users-container .meta-sep {
    display: none;
  }
  .locked-users-container .card-meta-row {
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }
  .locked-users-container .card-footer-row {
    flex-direction: column;
    align-items: stretch;
  }
  .locked-users-container .unlock-btn {
    width: 100%;
    justify-content: center;
    padding: 10px;
  }
}
</style>
