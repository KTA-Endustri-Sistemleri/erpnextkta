import { reactive } from "vue";
import { beep as hwBeep, vibrate as hwVibrate } from "../haptics";
import { collectClientMeta, ensureBackgroundModel } from "./useDeviceMeta";
import type {
  ActiveWorkCardStatus,
  ClientSettings,
  CreateScanResponse,
  LockInfo,
  LockStatusResponse,
  WorkCardCardStatus,
  WorkCardSummary,
} from "../types";

type Mode = "none" | "loading" | "success" | "warning";

const PAGE_ROUTE = "qr_scanner";
const EVENT_MY_CARDS_CHANGED = "kta_calisma_karti:my_cards_changed";
const EVENT_REMOTE_UNLOCK = "qr_unlock_remote";
const MY_CARDS_DEBOUNCE_MS = 1000;

const AMBER_WARNING_REASONS = new Set([
  "invalid_length",
  "no_employee",
  "no_open_work_card",
  "work_order_closed",
  "work_order_limit_reached",
  "breakdown_locked",
]);

function getFrappe(): any {
  if (typeof window !== "undefined" && (window as any).frappe) {
    return (window as any).frappe;
  }
  return typeof globalThis !== "undefined" && (globalThis as any).frappe
    ? (globalThis as any).frappe
    : undefined;
}

function getStorage(): Storage | undefined {
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      return window.localStorage;
    }
    if (typeof localStorage !== "undefined") {
      return localStorage;
    }
  } catch {
    return undefined;
  }
  return undefined;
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

function extractServerError(res: any, fallback: string): string {
  if (res?._server_messages) {
    try {
      const parsed = JSON.parse(res._server_messages);
      if (Array.isArray(parsed) && parsed.length > 0) {
        const msgs = parsed
          .map((item) => {
            if (typeof item === "string") {
              try {
                const inner = JSON.parse(item);
                return inner?.message || item;
              } catch {
                return item;
              }
            }
            return item?.message || String(item);
          })
          .filter(Boolean);
        if (msgs.length > 0) return msgs.join(" ");
      }
    } catch {
      // Fallback to generic error message
    }
  }
  return fallback;
}

export function createQrScanner() {
  const CFG = reactive<Record<string, any>>({
    success_toast_ms: 1500,
    beep_enabled: 1,
    vibrate_enabled: 1,
    debounce_ms: 800,
    autofocus_back: 1,
    silence_ms: 120,
    lock_on_duplicate: 1,
    consecutive_window_sec: 60,
    loading_enabled: 1,
    ui_cooldown_ms: 1000,
    expected_qr_length: 33,
    qr_integration_enabled: 0,
  });

  const state = reactive({
    inFlight: false,
    isLocked: false,
    routeActive: isQrScannerRoute(),
    mode: "none" as Mode,
    successName: null as string | null,
    lastWorkCard: null as WorkCardSummary | null,
    warnMsg: "",
    lockInfo: null as LockInfo | null,
    lockCheckBusy: false,
    lockCheckNote: null as string | null,
    workCardStatus: null as ActiveWorkCardStatus | null,
    workCardLoading: false,
  });

  let lastCode = "";
  let lastTime = 0;
  let cooldownEndsAt = 0;
  let toSuccessTimer: ReturnType<typeof setTimeout> | null = null;
  let successHideTimer: ReturnType<typeof setTimeout> | null = null;
  let lockPollTimer: ReturnType<typeof setInterval> | null = null;
  let workCardRefreshTimer: ReturnType<typeof setTimeout> | null = null;
  let lockCheckInFlight = false;
  let cachedModel: string | null = null;
  let statusSeq = 0;
  let routerBound = false;
  let routerUnsubscribe: (() => void) | null = null;
  let disposed = false;

  function now(): number {
    return Date.now();
  }

  function isQrIntegrationEnabled(): boolean {
    const raw = CFG.qr_integration_enabled;
    return raw === true || Number(raw || 0) === 1;
  }

  function resolveExpectedQrLength(): number {
    const raw = CFG.expected_qr_length;
    if (raw === undefined || raw === null || raw === "") {
      return 33;
    }
    const parsed = Number(raw);
    return Number.isNaN(parsed) ? 33 : parsed;
  }

  function resolveNumber(val: unknown, fallback: number): number {
    if (val === undefined || val === null || val === "") {
      return fallback;
    }
    const parsed = Number(val);
    return Number.isNaN(parsed) ? fallback : parsed;
  }

  function isQrScannerRoute(): boolean {
    return getFrappe()?.get_route?.()?.[0] === PAGE_ROUTE;
  }

  function hBeep(freq = 880, ms = 110): void {
    if (CFG.beep_enabled) {
      try {
        hwBeep(freq, ms);
      } catch {
        // Ignore audio errors
      }
    }
  }

  function hVibrate(ms = 60): void {
    if (CFG.vibrate_enabled) {
      try {
        hwVibrate(ms);
      } catch {
        // Ignore vibration errors
      }
    }
  }

  function clearTimers(): void {
    if (toSuccessTimer) {
      clearTimeout(toSuccessTimer);
      toSuccessTimer = null;
    }
    if (successHideTimer) {
      clearTimeout(successHideTimer);
      successHideTimer = null;
    }
  }

  function clearWorkCardRefreshTimer(): void {
    if (workCardRefreshTimer) {
      clearTimeout(workCardRefreshTimer);
      workCardRefreshTimer = null;
    }
  }

  function stopLockPolling(): void {
    if (lockPollTimer) {
      clearInterval(lockPollTimer);
      lockPollTimer = null;
    }
  }

  function startLockPolling(): void {
    if (lockPollTimer || disposed) return;
    lockPollTimer = setInterval(() => {
      if (state.isLocked && !disposed) {
        void checkLockStatus(false);
      } else {
        stopLockPolling();
      }
    }, 5000);
  }

  function abortToIdle(): void {
    clearTimers();
    state.mode = "none";
    state.inFlight = false;
    state.successName = null;
    state.lastWorkCard = null;
    cooldownEndsAt = 0;
  }

  function startCooldown(ms?: number): void {
    state.inFlight = true;
    if (!CFG.loading_enabled) {
      cooldownEndsAt = 0;
      return;
    }
    const dur = resolveNumber(ms, resolveNumber(CFG.ui_cooldown_ms, 1000));
    if (dur <= 0) {
      cooldownEndsAt = 0;
      return;
    }
    state.mode = "loading";
    cooldownEndsAt = now() + dur;
  }

  function scheduleWarningAfterCooldown(
    msg: string,
    onDone?: () => void,
  ): void {
    const remaining = Math.max(0, cooldownEndsAt - now());
    if (toSuccessTimer) clearTimeout(toSuccessTimer);
    toSuccessTimer = setTimeout(() => {
      toSuccessTimer = null;
      state.warnMsg = msg;
      state.mode = "warning";
      const dur = resolveNumber(CFG.success_toast_ms, 1500);
      if (successHideTimer) clearTimeout(successHideTimer);
      successHideTimer = setTimeout(() => {
        successHideTimer = null;
        state.mode = "none";
        state.inFlight = false;
        onDone?.();
      }, dur);
    }, remaining);
  }

  function scheduleSuccess(
    name?: string | null,
    workCard?: WorkCardSummary | null,
    onDone?: () => void,
  ): void {
    const remaining = Math.max(0, cooldownEndsAt - now());
    if (toSuccessTimer) clearTimeout(toSuccessTimer);
    toSuccessTimer = setTimeout(() => {
      toSuccessTimer = null;
      state.successName = name || null;
      state.lastWorkCard = workCard || null;
      state.mode = "success";
      const successMs = resolveNumber(CFG.success_toast_ms, 1500);
      if (successHideTimer) clearTimeout(successHideTimer);
      successHideTimer = setTimeout(() => {
        successHideTimer = null;
        state.mode = "none";
        state.inFlight = false;
        state.successName = null;
        state.lastWorkCard = null;
        onDone?.();
      }, successMs);
    }, remaining);
  }

  function applyWorkCardSummary(wc: WorkCardSummary): void {
    statusSeq += 1;
    state.workCardLoading = false;
    const prev = state.workCardStatus;
    const prevActive = prev?.active_card || null;
    const prevUpcoming = prev?.upcoming_cards || [];
    const knownCards = [...(prevActive ? [prevActive] : []), ...prevUpcoming];
    const existingTarget = knownCards.find(
      (c) =>
        c.calisma_karti === wc.calisma_karti || c.name === wc.calisma_karti,
    );

    const newActive: WorkCardCardStatus = {
      calisma_karti: wc.calisma_karti,
      name: wc.calisma_karti,
      work_order: wc.work_order ?? null,
      item_code: wc.item_code ?? existingTarget?.item_code ?? null,
      operasyon: existingTarget?.operasyon ?? null,
      alt_operasyon: wc.alt_operasyon,
      alt_operasyon_title: wc.alt_operasyon_title || wc.alt_operasyon,
      durum: "Çalışıyor",
      card_qty: Number(wc.card_qty ?? 0),
      wo_total_qty: Number(wc.wo_total_qty ?? 0),
      wo_target_qty: Number(wc.wo_target_qty ?? 0),
      target_reached: Boolean(wc.target_reached),
      enforce_target_qty_limit:
        existingTarget?.enforce_target_qty_limit ?? false,
    };

    const autoFinished = new Set(wc.auto_finished_cards || []);
    const autoPaused = new Set(wc.auto_paused_cards || []);

    const updateCardEntry = (card: WorkCardCardStatus): WorkCardCardStatus => {
      const next: WorkCardCardStatus = { ...card };
      if (autoPaused.has(card.calisma_karti)) {
        next.durum = "Duruşta";
      }
      if (
        wc.work_order &&
        card.work_order === wc.work_order &&
        card.alt_operasyon === wc.alt_operasyon
      ) {
        next.wo_total_qty = newActive.wo_total_qty;
        next.wo_target_qty = newActive.wo_target_qty;
        next.target_reached = newActive.target_reached;
      }
      return next;
    };

    const nextUpcoming: WorkCardCardStatus[] = [];
    for (const card of prevUpcoming) {
      if (card.calisma_karti === wc.calisma_karti) continue;
      if (autoFinished.has(card.calisma_karti)) continue;
      nextUpcoming.push(updateCardEntry(card));
    }

    if (
      prevActive &&
      prevActive.calisma_karti !== wc.calisma_karti &&
      !autoFinished.has(prevActive.calisma_karti) &&
      !nextUpcoming.some((c) => c.calisma_karti === prevActive.calisma_karti)
    ) {
      nextUpcoming.push(updateCardEntry(prevActive));
    }

    state.workCardStatus = {
      enabled: true,
      employee: prev?.employee ?? null,
      active_card: newActive,
      upcoming_cards: nextUpcoming,
    };
  }

  async function fetchWorkCardStatus(): Promise<void> {
    if (!isQrIntegrationEnabled() || disposed) return;
    const f = getFrappe();
    if (!f?.call) return;

    const seq = ++statusSeq;
    if (!state.workCardStatus) {
      state.workCardLoading = true;
    }

    try {
      const r = await f.call({
        method: "erpnextkta.qr_scanner.api.get_active_work_card_status",
      });
      if (disposed || seq !== statusSeq) return;
      const payload = r?.message as ActiveWorkCardStatus | undefined;
      if (payload) {
        state.workCardStatus = payload;
      }
    } catch (err) {
      if (disposed || seq !== statusSeq) return;
      console.error(
        "[qr-scanner] Failed to fetch active work card status:",
        err,
      );
    } finally {
      if (seq === statusSeq) {
        state.workCardLoading = false;
      }
    }
  }

  function engageLock(
    info?: LockInfo | null,
    _reason?: "duplicate" | string,
  ): void {
    abortToIdle();
    state.isLocked = true;
    state.lockInfo = info ?? null;
    state.lockCheckNote = null;
    if (state.routeActive) {
      startLockPolling();
    }
  }

  function releaseLock(): void {
    stopLockPolling();
    state.isLocked = false;
    state.lockInfo = null;
    state.lockCheckBusy = false;
    state.lockCheckNote = null;
    lastCode = "";
    lastTime = 0;
    state.inFlight = false;
    state.mode = "none";
  }

  function onRemoteUnlock(data: any): void {
    if (data && data.status === "unlocked" && state.isLocked) {
      releaseLock();
      hBeep(880, 110);
      hVibrate(40);
      getFrappe()?.show_alert?.({
        message: __("Kilit yönetici tarafından kaldırıldı."),
        indicator: "green",
      });
    }
  }

  function onMyCardsChanged(): void {
    if (disposed || !isQrIntegrationEnabled() || !isQrScannerRoute()) return;
    clearWorkCardRefreshTimer();
    workCardRefreshTimer = setTimeout(() => {
      workCardRefreshTimer = null;
      if (disposed || !isQrIntegrationEnabled() || !isQrScannerRoute()) return;
      void fetchWorkCardStatus();
    }, MY_CARDS_DEBOUNCE_MS);
  }

  function attachRealtimeListeners(): void {
    if (disposed || !isQrScannerRoute()) return;
    const rt = getFrappe()?.realtime;
    if (!rt) return;

    rt.off?.(EVENT_REMOTE_UNLOCK, onRemoteUnlock);
    rt.on?.(EVENT_REMOTE_UNLOCK, onRemoteUnlock);

    rt.off?.(EVENT_MY_CARDS_CHANGED, onMyCardsChanged);
    if (isQrIntegrationEnabled()) {
      rt.on?.(EVENT_MY_CARDS_CHANGED, onMyCardsChanged);
    }
  }

  function detachRealtimeListeners(): void {
    const rt = getFrappe()?.realtime;
    if (!rt) return;
    rt.off?.(EVENT_REMOTE_UNLOCK, onRemoteUnlock);
    rt.off?.(EVENT_MY_CARDS_CHANGED, onMyCardsChanged);
  }

  function onRouteChange(): void {
    if (disposed) return;
    const nowOnRoute = isQrScannerRoute();
    if (state.routeActive && !nowOnRoute) {
      state.routeActive = false;
      abortToIdle();
      clearWorkCardRefreshTimer();
      stopLockPolling();
      detachRealtimeListeners();
    } else if (!state.routeActive && nowOnRoute) {
      state.routeActive = true;
      attachRealtimeListeners();
      if (state.isLocked) {
        startLockPolling();
        void checkLockStatus(false);
      }
      if (isQrIntegrationEnabled()) {
        void fetchWorkCardStatus();
      }
    }
  }

  function bindRouter(): void {
    if (routerBound || disposed) return;
    const router = getFrappe()?.router;
    if (!router?.on) return;
    const res = router.on("change", onRouteChange);
    routerUnsubscribe = typeof res === "function" ? res : null;
    routerBound = true;
  }

  function unbindRouter(): void {
    if (!routerBound) return;
    const router = getFrappe()?.router;
    if (typeof routerUnsubscribe === "function") {
      routerUnsubscribe();
    }
    router?.off?.("change", onRouteChange);
    routerUnsubscribe = null;
    routerBound = false;
  }

  async function checkLockStatus(
    manual = false,
    afterReleaseFocus?: () => void,
  ): Promise<void> {
    if (!state.isLocked) {
      stopLockPolling();
      return;
    }
    if (manual && state.lockCheckBusy) return;
    if (!manual && (state.lockCheckBusy || lockCheckInFlight)) return;

    const f = getFrappe();
    if (!f?.call) return;

    lockCheckInFlight = true;
    if (manual) state.lockCheckBusy = true;

    try {
      const r = await f.call({
        method: "erpnextkta.qr_scanner.api.get_lock_status",
      });
      const m = (r?.message || {}) as Partial<LockStatusResponse>;
      if (m.locked === false) {
        releaseLock();
        hBeep(880, 110);
        hVibrate(40);
        afterReleaseFocus?.();
      } else if (m.locked === true) {
        if (m.lock_info) state.lockInfo = m.lock_info;
        if (manual) {
          state.lockCheckNote = __(
            "Kilit hâlâ aktif — yönetici onayı bekleniyor.",
          );
        }
      } else if (manual) {
        state.lockCheckNote = __(
          "Sunucudan geçersiz yanıt alındı. Lütfen tekrar deneyin.",
        );
      }
    } catch {
      if (manual) {
        state.lockCheckNote = __(
          "Sunucuya ulaşılamadı. Lütfen tekrar deneyin.",
        );
      }
    } finally {
      lockCheckInFlight = false;
      if (manual) state.lockCheckBusy = false;
    }
  }

  async function init(): Promise<void> {
    disposed = false;
    state.routeActive = isQrScannerRoute();
    abortToIdle();
    lastCode = "";
    lastTime = 0;
    state.isLocked = false;
    state.lockInfo = null;
    state.lockCheckBusy = false;
    state.lockCheckNote = null;

    const f = getFrappe();
    let serverLocked = false;
    let serverLockInfo: LockInfo | null = null;
    try {
      const r = await f?.call?.({
        method: "erpnextkta.qr_scanner.api.get_client_settings",
      });
      if (disposed) return;
      const msg = r?.message as ClientSettings | undefined;
      if (msg) {
        Object.assign(CFG, msg);
        if (msg.server_locked) {
          serverLocked = true;
          serverLockInfo = msg.lock_info ?? null;
        }
      }
    } catch (err) {
      if (disposed) return;
      console.error("[qr-scanner] Failed to load client settings:", err);
    }

    try {
      const saved = getStorage()?.getItem("qr_device_model_he");
      if (saved) cachedModel = saved;
    } catch {
      // Ignore storage read failure
    }

    ensureBackgroundModel()
      .then((m) => {
        if (m && !disposed) cachedModel = m;
      })
      .catch(() => {});

    state.routeActive = isQrScannerRoute();
    bindRouter();
    if (state.routeActive) {
      attachRealtimeListeners();
    }

    if (serverLocked) {
      engageLock(serverLockInfo, "duplicate");
      if (!state.routeActive) {
        stopLockPolling();
      }
    }

    if (isQrIntegrationEnabled()) {
      await fetchWorkCardStatus();
    } else {
      state.workCardStatus = null;
    }
  }

  function canSubmit(): boolean {
    return !state.isLocked && !state.inFlight;
  }

  async function submitCode(
    raw: string,
    afterIdleFocus?: () => void,
  ): Promise<void> {
    if (!canSubmit()) return;

    const trimmed = (raw ?? "").trim();
    if (!trimmed) return;

    const t = now();
    const debounceMs = resolveNumber(CFG.debounce_ms, 800);
    if (trimmed === lastCode && debounceMs > 0 && t - lastTime < debounceMs) {
      return;
    }
    lastCode = trimmed;
    lastTime = t;

    const expectedLen = resolveExpectedQrLength();
    if (expectedLen > 0 && trimmed.length !== expectedLen) {
      startCooldown(CFG.ui_cooldown_ms);
      hBeep(300, 140);
      hVibrate(90);
      scheduleWarningAfterCooldown(
        __("QR code must be exactly {0} characters. Please rescan.", [
          expectedLen,
        ]),
        afterIdleFocus,
      );
      return;
    }

    startCooldown(CFG.ui_cooldown_ms);

    const f = getFrappe();
    try {
      const r = await f.call({
        method: "erpnextkta.qr_scanner.api.create_scan",
        args: {
          qr_code: trimmed,
          scanned_via: "USB Scanner",
          client_meta: collectClientMeta(cachedModel),
        },
      });
      if (disposed) return;

      const m = (r?.message || {}) as CreateScanResponse;
      if (m.created) {
        if (m.work_card) {
          applyWorkCardSummary(m.work_card);
        }
        hBeep(900, 110);
        hVibrate(40);
        scheduleSuccess(m.name, m.work_card ?? null, afterIdleFocus);
      } else if (m.reason && AMBER_WARNING_REASONS.has(m.reason)) {
        const fallbackMsg =
          m.reason === "invalid_length"
            ? __("QR code must be exactly {0} characters. Please rescan.", [
                expectedLen,
              ])
            : __("Cannot process scan. Please check your active Work Card.");
        hBeep(300, 140);
        hVibrate(90);
        scheduleWarningAfterCooldown(m.msg || fallbackMsg, afterIdleFocus);
      } else if (m.reason === "duplicate") {
        const shouldLock = m.locked ?? !!CFG.lock_on_duplicate;
        if (shouldLock) {
          engageLock(m.lock_info ?? null, "duplicate");
        } else {
          f?.show_alert?.({
            message: m.msg || __("Duplicate: already scanned."),
            indicator: "red",
          });
          abortToIdle();
          afterIdleFocus?.();
        }
        hBeep(220, 160);
        hVibrate(90);
      } else if (m.reason === "already_locked") {
        engageLock(m.lock_info ?? null, "duplicate");
        hBeep(220, 160);
        hVibrate(90);
      } else {
        const serverMsg = extractServerError(
          r,
          m.msg || __("Operation failed."),
        );
        f?.show_alert?.({
          message: m.msg || serverMsg,
          indicator: "red",
        });
        abortToIdle();
        afterIdleFocus?.();
        hBeep(220, 160);
        hVibrate(90);
      }
    } catch {
      if (disposed) return;
      f?.show_alert?.({
        message: __("Server unreachable."),
        indicator: "red",
      });
      abortToIdle();
      afterIdleFocus?.();
      hBeep(220, 160);
      hVibrate(90);
    }
  }

  function dispose(): void {
    disposed = true;
    state.routeActive = false;
    clearTimers();
    clearWorkCardRefreshTimer();
    stopLockPolling();
    detachRealtimeListeners();
    unbindRouter();
  }

  return {
    CFG,
    state,
    init,
    dispose,
    submitCode,
    fetchWorkCardStatus,
    engageLock,
    releaseLock,
    checkLockStatus,
  };
}

let singletonScanner: ReturnType<typeof createQrScanner> | null = null;

export function useQrScanner() {
  if (!singletonScanner) {
    singletonScanner = createQrScanner();
  }
  return singletonScanner;
}
