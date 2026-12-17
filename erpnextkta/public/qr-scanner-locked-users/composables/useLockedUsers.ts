import { ref } from "vue";
import type {
  DashboardTab,
  LockHistoryRecord,
  LockedUserRecord,
} from "../types";

const PAGE_ROUTE = "qr_scanner_locked_users";
const LOCK_LOG_DOCTYPE = "QR Scan Lock Log";

function getFrappe(): any {
  if (typeof window !== "undefined" && (window as any).frappe) {
    return (window as any).frappe;
  }
  return typeof globalThis !== "undefined" && (globalThis as any).frappe
    ? (globalThis as any).frappe
    : undefined;
}

function __(msg: string, replace?: any[]): string {
  const fn =
    (typeof window !== "undefined" && (window as any).__) ||
    (typeof globalThis !== "undefined" && (globalThis as any).__);
  if (typeof fn === "function") {
    return fn(msg, replace);
  }
  if (Array.isArray(replace)) {
    return replace.reduce(
      (acc, val, idx) =>
        acc.replace(new RegExp(`\\{${idx}\\}`, "g"), String(val ?? "")),
      msg,
    );
  }
  return msg;
}

function extractErrorMessage(err: any, fallback: string): string {
  const msg = err?.message;
  if (
    typeof msg === "string" &&
    msg.trim() &&
    msg.trim() !== "Invalid response"
  ) {
    return msg.trim();
  }
  return fallback;
}

export function useLockedUsers() {
  const activeTab = ref<DashboardTab>("active");
  const lockedUsers = ref<LockedUserRecord[]>([]);
  const historyRecords = ref<LockHistoryRecord[]>([]);
  const isLoading = ref(true);
  const isHistoryLoading = ref(false);
  const hasLoadedHistory = ref(false);
  const lockedError = ref<string | null>(null);
  const historyError = ref<string | null>(null);
  const isUnlocking = ref<Record<string, boolean>>({});
  const pendingConfirmRecord = ref<LockedUserRecord | null>(null);

  let pollInterval: ReturnType<typeof setInterval> | null = null;
  let routerUnsubscribe: (() => void) | null = null;
  let routeActive = false;
  let disposed = false;

  function isPageRoute(): boolean {
    const route = getFrappe()?.get_route?.();
    if (!Array.isArray(route) || route.length === 0) return true;
    return route[0] === PAGE_ROUTE;
  }

  async function fetchLockedUsers(): Promise<void> {
    const f = getFrappe();
    if (!f?.call || disposed) return;
    try {
      const res = await f.call({
        method: "erpnextkta.qr_scanner.api.get_locked_users",
      });
      if (disposed) return;
      if (!Array.isArray(res?.message)) {
        throw new Error("Invalid response");
      }
      const rows: LockedUserRecord[] = res.message;
      lockedUsers.value = rows;
      lockedError.value = null;

      if (pendingConfirmRecord.value) {
        const stillActive = rows.find(
          (r) => r.name === pendingConfirmRecord.value?.name,
        );
        if (!stillActive) {
          pendingConfirmRecord.value = null;
        }
      }
    } catch (err) {
      if (disposed) return;
      console.error("Failed to fetch locked users", err);
      lockedError.value = extractErrorMessage(
        err,
        __(
          "Kilitli kullanıcılar alınamadı. Bağlantınızı veya oturumunuzu kontrol edin.",
        ),
      );
    } finally {
      if (!disposed) {
        isLoading.value = false;
      }
    }
  }

  async function fetchHistory(): Promise<void> {
    const f = getFrappe();
    if (!f?.call || disposed) return;
    if (!hasLoadedHistory.value && !historyError.value) {
      isHistoryLoading.value = true;
    }
    try {
      const res = await f.call({
        method: "erpnextkta.qr_scanner.api.get_lock_history",
        args: { limit: 50 },
      });
      if (disposed) return;
      if (!Array.isArray(res?.message)) {
        throw new Error("Invalid response");
      }
      historyRecords.value = res.message;
      hasLoadedHistory.value = true;
      historyError.value = null;
    } catch (err) {
      if (disposed) return;
      console.error("Failed to fetch lock history", err);
      historyError.value = extractErrorMessage(
        err,
        __(
          "Kilit geçmişi alınamadı. Bağlantınızı veya oturumunuzu kontrol edin.",
        ),
      );
    } finally {
      if (!disposed) {
        isHistoryLoading.value = false;
      }
    }
  }

  async function retryLockedUsers(): Promise<void> {
    if (lockedUsers.value.length === 0) {
      isLoading.value = true;
    }
    await fetchLockedUsers();
  }

  async function retryHistory(): Promise<void> {
    if (historyRecords.value.length === 0) {
      isHistoryLoading.value = true;
    }
    await fetchHistory();
  }

  function switchTab(tab: DashboardTab): void {
    activeTab.value = tab;
    if (tab === "history") {
      void fetchHistory();
    } else {
      void fetchLockedUsers();
    }
  }

  async function unlockRecord(record: LockedUserRecord): Promise<void> {
    const targetUser = record.locked_user;
    if (!targetUser || isUnlocking.value[targetUser]) return;
    const f = getFrappe();
    if (!f?.call) return;

    isUnlocking.value[targetUser] = true;
    try {
      const res = await f.call({
        method: "erpnextkta.qr_scanner.api.remote_unlock",
        args: { target_user: targetUser, lock_name: record.name },
      });

      if (res?.message?.ok) {
        f.show_alert?.({
          message: __("Kullanıcının kilidi kaldırıldı."),
          indicator: "green",
        });
        lockedUsers.value = lockedUsers.value.filter(
          (u) => u.locked_user !== targetUser,
        );
        if (pendingConfirmRecord.value?.locked_user === targetUser) {
          pendingConfirmRecord.value = null;
        }
        await fetchLockedUsers();
        if (hasLoadedHistory.value || activeTab.value === "history") {
          await fetchHistory();
        }
      } else {
        f.show_alert?.({
          message: res?.message?.msg || __("Kilit kaldırılamadı."),
          indicator: "red",
        });
        await fetchLockedUsers();
      }
    } catch (err) {
      console.error("Failed to unlock user", err);
      f.show_alert?.({
        message: __("Kilit kaldırılırken bir hata oluştu."),
        indicator: "red",
      });
    } finally {
      isUnlocking.value[targetUser] = false;
    }
  }

  function handleUnlockClick(record: LockedUserRecord): void {
    if (record.duplicate_type === "Historical") {
      pendingConfirmRecord.value = record;
      return;
    }
    void unlockRecord(record);
  }

  function closeConfirmModal(): void {
    if (
      pendingConfirmRecord.value &&
      isUnlocking.value[pendingConfirmRecord.value.locked_user]
    ) {
      return;
    }
    pendingConfirmRecord.value = null;
  }

  async function confirmHistoricalUnlock(): Promise<void> {
    if (!pendingConfirmRecord.value) return;
    await unlockRecord(pendingConfirmRecord.value);
  }

  function refreshCurrentView(): void {
    void fetchLockedUsers();
    if (activeTab.value === "history") {
      void fetchHistory();
    }
  }

  function subscribeLockLogRoom(): void {
    const rt = getFrappe()?.realtime;
    if (rt?.socket) {
      rt.doctype_subscribe?.(LOCK_LOG_DOCTYPE);
    }
  }

  function onLockUpdated(): void {
    void fetchLockedUsers();
    if (activeTab.value === "history" || hasLoadedHistory.value) {
      void fetchHistory();
    }
  }

  function onKeydown(ev: KeyboardEvent): void {
    if (ev.key === "Escape" && pendingConfirmRecord.value) {
      closeConfirmModal();
    }
  }

  function startActiveListeners(): void {
    if (pollInterval) clearInterval(pollInterval);
    pollInterval = setInterval(refreshCurrentView, 5000);
    const rt = getFrappe()?.realtime;
    if (rt?.socket) {
      subscribeLockLogRoom();
      rt.off?.("connect", subscribeLockLogRoom);
      rt.on?.("connect", subscribeLockLogRoom);
      rt.off?.("qr_lock_updated", onLockUpdated);
      rt.on?.("qr_lock_updated", onLockUpdated);
    }
  }

  function stopActiveListeners(): void {
    if (pollInterval) {
      clearInterval(pollInterval);
      pollInterval = null;
    }
    const rt = getFrappe()?.realtime;
    if (rt?.socket) {
      rt.doctype_unsubscribe?.(LOCK_LOG_DOCTYPE);
    }
    rt?.off?.("connect", subscribeLockLogRoom);
    rt?.off?.("qr_lock_updated", onLockUpdated);
  }

  function handleRouteChange(): void {
    if (disposed) return;
    const nowActive = isPageRoute();
    if (routeActive && !nowActive) {
      routeActive = false;
      stopActiveListeners();
    } else if (!routeActive && nowActive) {
      routeActive = true;
      startActiveListeners();
      refreshCurrentView();
    }
  }

  function mount(): void {
    disposed = false;
    routeActive = isPageRoute();
    if (routeActive) {
      void fetchLockedUsers();
      startActiveListeners();
    }
    const router = getFrappe()?.router;
    if (router?.on) {
      const unsub = router.on("change", handleRouteChange);
      routerUnsubscribe = typeof unsub === "function" ? unsub : null;
    }
    if (typeof window !== "undefined") {
      window.addEventListener("keydown", onKeydown);
    }
  }

  function dispose(): void {
    disposed = true;
    routeActive = false;
    stopActiveListeners();
    if (typeof routerUnsubscribe === "function") {
      routerUnsubscribe();
    }
    getFrappe()?.router?.off?.("change", handleRouteChange);
    routerUnsubscribe = null;
    if (typeof window !== "undefined") {
      window.removeEventListener("keydown", onKeydown);
    }
  }

  return {
    activeTab,
    lockedUsers,
    historyRecords,
    isLoading,
    isHistoryLoading,
    lockedError,
    historyError,
    isUnlocking,
    pendingConfirmRecord,
    fetchLockedUsers,
    fetchHistory,
    retryLockedUsers,
    retryHistory,
    switchTab,
    handleUnlockClick,
    closeConfirmModal,
    confirmHistoricalUnlock,
    mount,
    dispose,
  };
}
