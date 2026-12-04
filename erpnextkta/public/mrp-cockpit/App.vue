<template>
  <div class="mrp-cockpit-app">
    <CockpitHeader />

    <CockpitKpiStrip />

    <div v-if="error" class="cockpit-error-banner" role="alert">
      <i class="fa fa-exclamation-triangle mr-2"></i>
      <span>{{ error }}</span>
      <button type="button" class="cockpit-retry-btn" @click="fetchCockpitSnapshot">
        {{ __("Tekrar Dene") }}
      </button>
    </div>

    <main class="cockpit-main">
      <PurchasingTab v-if="activeTab === 'purchasing'" />
      <CapacityContextTab v-else-if="activeTab === 'capacity'" />
      <WhatIfTab v-else />
    </main>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onBeforeUnmount } from "vue";
import { useCockpitState } from "./composables/useCockpitState";
import CockpitHeader from "./components/CockpitHeader.vue";
import CockpitKpiStrip from "./components/CockpitKpiStrip.vue";
import PurchasingTab from "./components/purchasing/PurchasingTab.vue";
import CapacityContextTab from "./components/capacity/CapacityContextTab.vue";
import WhatIfTab from "./components/whatif/WhatIfTab.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const { activeTab, error, fetchCockpitSnapshot } = useCockpitState();

const updateFrappeNavbarHeight = () => {
  if (typeof window === "undefined") return;
  const navbar = document.querySelector(".navbar");
  if (navbar) {
    const navH = navbar.getBoundingClientRect().height;
    if (navH > 0) {
      document.documentElement.style.setProperty("--navbar-height", `${Math.round(navH)}px`);
    }
  }
};

onMounted(() => {
  updateFrappeNavbarHeight();
  window.addEventListener("resize", updateFrappeNavbarHeight);
  fetchCockpitSnapshot();
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", updateFrappeNavbarHeight);
});
</script>

<style>
[data-page-route="mrp-cockpit"] .page-head {
  display: none !important;
}

[data-page-route="mrp-cockpit"] .page-toolbar:empty {
  display: none !important;
}

[data-page-route="mrp-cockpit"],
[data-page-route="mrp-cockpit"] .container,
[data-page-route="mrp-cockpit"] .container-fluid,
[data-page-route="mrp-cockpit"] .page-body,
[data-page-route="mrp-cockpit"] .page-body.container,
[data-page-route="mrp-cockpit"] .page-wrapper,
[data-page-route="mrp-cockpit"] .page-content,
[data-page-route="mrp-cockpit"] .layout-main,
[data-page-route="mrp-cockpit"] .layout-main-section-wrapper,
[data-page-route="mrp-cockpit"] .layout-main-section,
#mrp-cockpit-root {
  max-width: 100% !important;
  width: 100% !important;
  margin: 0 !important;
  padding: 0 !important;
  box-shadow: none !important;
  border: none !important;
  border-radius: 0 !important;
  background: transparent !important;
}

body:has([data-page-route="mrp-cockpit"]),
[data-page-route="mrp-cockpit"],
[data-page-route="mrp-cockpit"] .page-container,
[data-page-route="mrp-cockpit"] .page-body,
[data-page-route="mrp-cockpit"] .page-wrapper,
[data-page-route="mrp-cockpit"] .page-content,
[data-page-route="mrp-cockpit"] .layout-main {
  overflow: hidden !important;
  height: calc(100vh - var(--navbar-height, 48px)) !important;
  max-height: calc(100vh - var(--navbar-height, 48px)) !important;
}

[data-page-route="mrp-cockpit"] .layout-main-section-wrapper,
[data-page-route="mrp-cockpit"] .layout-main-section,
#mrp-cockpit-root {
  display: flex !important;
  flex-direction: column !important;
  flex: 1 1 0% !important;
  min-height: 0 !important;
  height: 100% !important;
  max-height: 100% !important;
  overflow: hidden !important;
}

:root,
[data-theme="light"] {
  --cockpit-bg: var(--bg-color, #f1f5f9);
  --cockpit-card-bg: var(--card-bg, #ffffff);
  --cockpit-subtle: var(--control-bg, #f8fafc);
  --cockpit-text: var(--text-color, #171717);
  --cockpit-text-muted: var(--text-muted, #64748b);
  --cockpit-border: var(--border-color, #e2e8f0);
  --cockpit-border-subtle: var(--border-color, #f1f5f9);
  --cockpit-header-bg: var(--control-bg, #f8fafc);
  --cockpit-current-week-bg: #eef2ff;
  --cockpit-row-hover: rgba(79, 70, 229, 0.04);
  --cockpit-row-selected: rgba(79, 70, 229, 0.1);
  --cockpit-accent: #4f46e5;
  --cockpit-shadow: var(--card-shadow, 0 1px 3px rgba(0, 0, 0, 0.08));
}

[data-theme="dark"],
body.dark,
html.dark {
  --cockpit-bg: var(--bg-color, #0c111b);
  --cockpit-card-bg: var(--card-bg, #171717);
  --cockpit-subtle: var(--control-bg, #232323);
  --cockpit-text: var(--text-color, #f8f8f8);
  --cockpit-text-muted: var(--text-muted, #b8c0cc);
  --cockpit-border: var(--border-color, #2d323b);
  --cockpit-border-subtle: var(--border-color, #22262e);
  --cockpit-header-bg: #1e2128;
  --cockpit-current-week-bg: #1f223d;
  --cockpit-row-hover: rgba(129, 140, 248, 0.08);
  --cockpit-row-selected: rgba(129, 140, 248, 0.18);
  --cockpit-accent: #818cf8;
  --cockpit-shadow: var(--card-shadow, 0 4px 6px -1px rgba(0, 0, 0, 0.45));
}

.mrp-cockpit-app {
  height: 100%;
  max-height: 100%;
  display: flex;
  flex-direction: column;
  flex: 1 1 0%;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
  padding: 10px 12px;
  gap: 10px;
  box-sizing: border-box;
  color: var(--cockpit-text);
  background: var(--cockpit-bg);
}

.cockpit-main {
  flex: 1 1 0%;
  min-height: 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.cockpit-error-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: 8px;
  background: rgba(220, 38, 38, 0.14);
  border: 1px solid rgba(220, 38, 38, 0.35);
  color: #dc2626;
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
}

[data-theme="dark"] .cockpit-error-banner,
body.dark .cockpit-error-banner {
  color: #fca5a5;
}

.cockpit-retry-btn {
  margin-left: auto;
  border: 1px solid currentColor;
  background: transparent;
  color: inherit;
  border-radius: 5px;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
}

@media (max-width: 768px) {
  body:has([data-page-route="mrp-cockpit"]),
  [data-page-route="mrp-cockpit"],
  [data-page-route="mrp-cockpit"] .page-container,
  [data-page-route="mrp-cockpit"] .page-body,
  [data-page-route="mrp-cockpit"] .page-wrapper,
  [data-page-route="mrp-cockpit"] .page-content,
  [data-page-route="mrp-cockpit"] .layout-main {
    overflow: auto !important;
    height: auto !important;
    max-height: none !important;
  }

  .mrp-cockpit-app {
    height: auto;
    max-height: none;
    overflow: visible;
    padding: 8px;
  }

  .cockpit-main {
    overflow: visible;
  }
}
</style>
