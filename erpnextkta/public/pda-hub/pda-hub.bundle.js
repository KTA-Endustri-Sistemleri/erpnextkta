// Copyright (c) 2026, KTA and Contributors
// See license.txt

import { createApp } from "vue";
import PdaHubApp from "./PdaHubApp.vue";
import { initFrappeShim } from "./utils/frappeShim";

initFrappeShim();

export function mountPdaHub(targetSelector = "#pda-app") {
  const el =
    typeof targetSelector === "string"
      ? document.querySelector(targetSelector)
      : targetSelector;
  if (!el) return null;
  const app = createApp(PdaHubApp);
  app.mount(el);
  return app;
}

export function registerPdaServiceWorker(
  nav = typeof navigator !== "undefined" ? navigator : null
) {
  if (
    !nav ||
    !("serviceWorker" in nav) ||
    typeof nav.serviceWorker?.register !== "function"
  ) {
    return null;
  }
  return nav.serviceWorker
    .register("/pda-sw.js", { scope: "/pda" })
    .catch(() => null);
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => {
      mountPdaHub("#pda-app");
    });
  } else {
    mountPdaHub("#pda-app");
  }

  if (document.readyState === "complete") {
    registerPdaServiceWorker();
  } else if (typeof window !== "undefined") {
    window.addEventListener("load", () => {
      registerPdaServiceWorker();
    });
  }
}
