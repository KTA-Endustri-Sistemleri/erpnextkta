# PDA iPhone PWA Safe-Area & Integrated Dark Topbar Implementation Plan

> **For agentic workers:** Executed via Coordinator orchestration (`frontend-public` and `docs-i18n` specialist subagents).

**Goal:** Eliminate iOS status bar overlap in iPhone PWA standalone mode by adding centralized CSS safe-area tokens and an integrated `#1e293b` dark topbar across all PDA top surfaces.

**Architecture:** Retain `viewport-fit=cover` and `black-translucent` in `pda.html`; expose `env(safe-area-inset-*, 0px)` and `--pda-topbar-*` variables in `pda-hub.bundle.css`, propagate them through sticky top calculations (`PdaHubApp.vue`, `PickingModuleView.vue`) and top overlays/drawers/lock/offline screens.

**Tech Stack:** Vue 3, TypeScript, CSS custom properties, Vitest, Frappe Bench.

**Spec:** `docs/superpowers/specs/2026-12-10-pda-ios-safe-area-design.md`

## Tasks
- [x] **Task 1 (`frontend-public`):** Add CSS tokens in `pda-hub.bundle.css` and update `PdaHubApp.vue` (`<= 500` lines), `PickingModuleView.vue`, `PdaMenuDrawer.vue`, `PinLockScreen.vue`, `PdaOverlays.vue`, and `line-replenishment-pda/PdaApp.vue`.
- [x] **Task 2 (`frontend-public`):** Update `PdaHubApp.spec.ts` `--pda-sticky-top` assertions and add safe-area/topbar assertions in `pdaPwa.spec.ts`; run Vitest (`npm install --no-package-lock && ./node_modules/.bin/vitest run`).
- [x] **Task 3 (`docs-i18n`):** Update `erpnextkta/www/pda-sw.js` `OFFLINE_HTML` with `black-translucent` and safe-area padding/status backdrop; review `erpnextkta/www/docs/pda-kilavuzu.html`.
- [x] **Task 4 (Coordinator):** Verify `PdaHubApp.vue <= 500` lines, no `package-lock.json`, run Vitest, `bench build --app erpnextkta --production`, `test_pda_portal`, and `clear-cache`.
