# PDA iPhone PWA Safe-Area & Integrated Dark Topbar Design

**Date:** 2026-12-10  
**Status:** Approved

## Intent
Prevent the iOS status bar (clock, Dynamic Island/notch, signal/battery indicators) from overlapping the KTA PDA top menu, subbar, navigation drawer header, PIN lock screen, and toast notifications when launched as an iPhone Home Screen PWA (`display: standalone`), while preserving full readability in both Light and Dark themes.

## Approaches Considered
1. **Option A — Edge-to-Edge Integrated Dark Topbar + Centralized Safe-Area Tokens (Selected):** Keep `viewport-fit=cover` and `apple-mobile-web-app-status-bar-style="black-translucent"` in `erpnextkta/www/pda.html`. Style `.pda-topbar` and `.pda-drawer-head` with a dark slate (`#1e293b`) surface extending behind the iOS status bar and apply centralized `--pda-safe-*` (`env(safe-area-inset-*, 0px)`) padding/offsets across all top surfaces and sticky headers. Guarantees white status bar text is always high-contrast regardless of phone theme or app Light/Dark mode, and collapses cleanly to `0px` on Android/desktop.
2. **Option B — iOS System Status Bar (`default` + dynamic `theme-color`):** Rejected because mismatches between iOS system Dark Mode and PDA Light Mode can produce a stark split bar and inconsistent PWA reload updates.
3. **Option C — Remove `viewport-fit=cover`:** Rejected because it zeroes `env(safe-area-inset-bottom)` and breaks bottom safe-area padding on `TransferFooter.vue`.

## Design Details
- **Centralized CSS Tokens (`erpnextkta/public/pda-hub/pda-hub.bundle.css`):** Define `--pda-safe-top/right/bottom/left` and `--pda-topbar-*` tokens on `:root`; add safe-area right/bottom/left padding to `.pda-module-page`.
- **Hub Shell & Sticky Chain (`PdaHubApp.vue`, `PickingModuleView.vue`):** Extend `.pda-topbar` height and top padding by `var(--pda-safe-top, 0px)` with `#1e293b` background and high-contrast child controls; offset `.pda-subbar` and `--pda-sticky-top` (`calc(100px + var(--pda-safe-top, 0px))` / `calc(56px + var(--pda-safe-top, 0px))`).
- **Supporting Top Surfaces:** Apply `--pda-safe-top` and dark status-bar contrast backing to `PdaMenuDrawer.vue` (`.pda-drawer-head`), `PinLockScreen.vue` (`.pin-lock-screen::before`), `PdaOverlays.vue` (`.pda-toast-stack`), `line-replenishment-pda/PdaApp.vue`, and `erpnextkta/www/pda-sw.js` (`OFFLINE_HTML`).

## Non-Goals
- No backend Python/API changes.
- No removal of `viewport-fit=cover` or `black-translucent` in `erpnextkta/www/pda.html`.

## Verification
- Vitest unit suite (`erpnextkta/public/pda-hub`)
- Production asset build (`bench build --app erpnextkta --production`)
- Backend portal tests (`erpnextkta.kta_stock.tests.test_pda_portal`)
