# KTA PDA Device Registry & PIN Session Desk Isolation Implementation Plan

> **For agentic workers:** Executed via Coordinator orchestration (`kta-stock`, `overrides-hooks`, `frontend-public`, `docs-i18n`).

**Goal:** Replace silent automatic PDA device cookies with an explicit, revocable `KTA PDA Device` registry (managed by `System Manager` password sessions) and isolate PIN-authenticated sessions from ERPNext Desk.

**Architecture:** DB-backed `KTA PDA Device` stores SHA-256 token hashes with an `enabled` kill-switch. `pda_session_guard.py` enforces `before_request` route/API isolation for `pda_pin_only` sessions. Personal devices never receive device cookies and log out to `/login?redirect-to=/pda`.

**Tech Stack:** Frappe Framework v15, Python, Redis, Vue 3, TypeScript, Vitest.

**Spec:** `docs/superpowers/specs/2026-12-11-pda-device-registry-design.md`

## Tasks
- [x] **Task 1 (`kta-stock`):** Create `KTA PDA Device` DocType (`erpnextkta/kta_stock/doctype/kta_pda_device/`), create `pda_session_guard.py`, update `pda_service.py`, and update/add backend tests (`test_kta_pda_device.py`, `test_pda_portal.py`, `test_pda_service.py`, `test_pda_settings.py`).
- [x] **Task 2 (`overrides-hooks`):** Register `before_request`, `on_session_creation`, and `on_logout` hooks in `erpnextkta/hooks.py`.
- [x] **Task 3 (`frontend-public`):** Update `types.ts`, create `PdaDeviceSettingsCard.vue`, update `PdaSettingsView.vue` and `PdaHubApp.vue` (`<= 500` lines), update `PdaHubApp.spec.ts` and `PdaSettingsView.spec.ts`, and run Vitest.
- [x] **Task 4 (`docs-i18n`):** Update `erpnextkta/www/pda.py` (remove auto-cookie, clear invalid cookies), add TR/EN/DE translations, and update `pda-kilavuzu.html`, `stok-lojistik.html`, and `docs/kta_stok_lojistik_kilavuzu.md`.
- [x] **Task 5 (Coordinator):** Run `bench migrate`, Ruff check/format, Vitest, `bench build --app erpnextkta --production`, targeted backend tests, `bench restart`, and `clear-cache`.
