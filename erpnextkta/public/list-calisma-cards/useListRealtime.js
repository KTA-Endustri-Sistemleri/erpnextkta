export const OPERATOR_DEBOUNCE_MS = 1500;
export const PAGE_ROUTE = "list-calisma-cards";
export const DOCTYPE_NAME = "Calisma Karti";
export const EVENT_LIST_CHANGED = "kta_calisma_karti:list_changed";
export const EVENT_MY_CARDS_CHANGED = "kta_calisma_karti:my_cards_changed";

function getFrappe() {
  return typeof window !== "undefined" ? window.frappe : undefined;
}

function readValue(value) {
  if (typeof value === "function") return value();
  if (value && typeof value === "object" && "value" in value) return value.value;
  return value;
}

export function useListRealtime({
  canViewAll = false,
  listeIntervalSec = 30,
  isBusy = () => false,
  lastRefreshTime = { value: 0 },
  pendingUpdate = { value: false },
  triggerSilentRefresh = () => {},
} = {}) {
  let isActive = false;
  let disposed = false;
  let pendingTimer = null;
  let queuedSilentRefresh = false;
  let routerBound = false;
  let routerUnsubscribe = null;

  const resolveCanViewAll = () => Boolean(readValue(canViewAll));
  const resolveIntervalMs = () => {
    const sec = Number(readValue(listeIntervalSec));
    return (Number.isFinite(sec) && sec > 0 ? sec : 30) * 1000;
  };
  const checkBusy = () => Boolean(isBusy?.());

  function isActiveRoute() {
    return getFrappe()?.get_route?.()?.[0] === PAGE_ROUTE;
  }

  function clearPendingTimer() {
    if (pendingTimer !== null) {
      clearTimeout(pendingTimer);
      pendingTimer = null;
    }
  }

  function subscribeRoom() {
    if (!isActive || disposed || !resolveCanViewAll()) return;
    getFrappe()?.realtime?.doctype_subscribe?.(DOCTYPE_NAME);
  }

  function onConnect() {
    subscribeRoom();
  }

  function queueMidFlightRefresh({ showPending = true } = {}) {
    clearPendingTimer();
    queuedSilentRefresh = true;
    if (showPending) {
      pendingUpdate.value = true;
    }
  }

  function onListChanged() {
    if (!isActive || disposed || !resolveCanViewAll()) return;
    if (checkBusy()) {
      queueMidFlightRefresh({ showPending: true });
      return;
    }

    const now = Date.now();
    const intervalMs = resolveIntervalMs();
    const last = Number(lastRefreshTime?.value ?? 0);
    const timeSinceLast = now - last;

    if (timeSinceLast >= intervalMs) {
      clearPendingTimer();
      queuedSilentRefresh = false;
      pendingUpdate.value = false;
      triggerSilentRefresh();
      return;
    }

    pendingUpdate.value = true;
    clearPendingTimer();
    const delay = Math.max(0, intervalMs - timeSinceLast);
    pendingTimer = setTimeout(() => {
      pendingTimer = null;
      if (!isActive || disposed) return;
      if (checkBusy()) {
        queueMidFlightRefresh({ showPending: true });
        return;
      }
      pendingUpdate.value = false;
      triggerSilentRefresh();
    }, delay);
  }

  function onMyCardsChanged() {
    if (!isActive || disposed || resolveCanViewAll()) return;
    if (checkBusy()) {
      queueMidFlightRefresh({ showPending: true });
      return;
    }

    clearPendingTimer();
    pendingTimer = setTimeout(() => {
      pendingTimer = null;
      if (!isActive || disposed) return;
      if (checkBusy()) {
        queueMidFlightRefresh({ showPending: true });
        return;
      }
      triggerSilentRefresh();
    }, OPERATOR_DEBOUNCE_MS);
  }

  function bindRouter() {
    if (routerBound || disposed) return;
    const router = getFrappe()?.router;
    if (!router?.on) return;
    const res = router.on("change", handleRouteChange);
    routerUnsubscribe = typeof res === "function" ? res : null;
    routerBound = true;
  }

  function unbindRouter() {
    if (!routerBound) return;
    const router = getFrappe()?.router;
    if (typeof routerUnsubscribe === "function") {
      routerUnsubscribe();
    }
    router?.off?.("change", handleRouteChange);
    routerUnsubscribe = null;
    routerBound = false;
  }

  function activate() {
    if (disposed) return;
    bindRouter();
    if (isActive) return;

    isActive = true;
    const rt = getFrappe()?.realtime;

    if (resolveCanViewAll()) {
      subscribeRoom();
      rt?.on?.("connect", onConnect);
      rt?.on?.(EVENT_LIST_CHANGED, onListChanged);
    } else {
      rt?.on?.(EVENT_MY_CARDS_CHANGED, onMyCardsChanged);
    }
  }

  function deactivate() {
    clearPendingTimer();
    queuedSilentRefresh = false;
    pendingUpdate.value = false;

    if (!isActive) return;
    isActive = false;

    const rt = getFrappe()?.realtime;
    if (resolveCanViewAll()) {
      rt?.doctype_unsubscribe?.(DOCTYPE_NAME);
      rt?.off?.("connect", onConnect);
      rt?.off?.(EVENT_LIST_CHANGED, onListChanged);
    } else {
      rt?.off?.(EVENT_MY_CARDS_CHANGED, onMyCardsChanged);
    }
  }

  function handleRouteChange() {
    if (disposed) return;
    const nowActive = isActiveRoute();
    if (isActive && !nowActive) {
      deactivate();
    } else if (!isActive && nowActive) {
      activate();
      if (checkBusy()) {
        queueMidFlightRefresh({ showPending: true });
      } else {
        triggerSilentRefresh();
      }
    }
  }

  function refreshNow() {
    if (disposed) return;
    clearPendingTimer();
    pendingUpdate.value = false;
    if (checkBusy()) {
      queuedSilentRefresh = true;
      return;
    }
    queuedSilentRefresh = false;
    triggerSilentRefresh();
  }

  function flushQueuedIfNeeded() {
    if (!queuedSilentRefresh || !isActive || disposed || checkBusy()) {
      return false;
    }
    queuedSilentRefresh = false;
    clearPendingTimer();
    pendingUpdate.value = false;
    triggerSilentRefresh();
    return true;
  }

  function dispose() {
    if (disposed) return;
    deactivate();
    unbindRouter();
    disposed = true;
  }

  bindRouter();

  return {
    isActiveRoute,
    activate,
    deactivate,
    refreshNow,
    flushQueuedIfNeeded,
    dispose,
  };
}
