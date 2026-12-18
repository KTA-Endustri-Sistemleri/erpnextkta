# PDA "Koli Etiketi Basımı" (Single & Bulk Box Label Reprint) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a dedicated `"Koli Etiketi Basımı"` (`reprint`) module to the `/pda` Warehouse Hub so operators can scan a warehouse/shelf, item, base lot, or box barcode and reprint lost physical box labels individually or in bulk via checkboxes without creating any Stock Entry.

**Architecture:** Backend endpoints in `erpnextkta/kta_stock/services/pda_service.py` resolve locations/items/lots/batches into active ledger-backed box records, validate live stock and active Zebra printer config atomically, sync/upsert `KTA Stock Label` records (`qty`, `target_warehouse`) while preserving origin references, and enqueue a single batch Zebra print job. Frontend `LabelReprintView.vue` connects via `PdaHubApp.vue` and `types.ts` using existing `BarcodeScannerBar` and `playBeep` utilities.

**Tech Stack:** Frappe v15 / Python 3.12 (`pda_service.py`, `relabeling_service.py`, `label_manager.py`), Vue 3 + TypeScript + Vitest, Frappe Portal Docs + CSV i18n (`tr`/`en`/`de`).

**Spec:** [2026-12-18-pda-box-label-reprint-design.md](../specs/2026-12-18-pda-box-label-reprint-design.md)

## Global Constraints

- Follow `.agents/AGENTS.md` Coordinator vs. Specialist Subagent routing: `kta-stock`, `frontend-public`, and `docs-i18n` own their respective directories.
- No Stock Entry (`Material Transfer`, `Repack`, etc.) or new `Batch` records may be created during label reprint.
- Parameterized SQL / Frappe ORM only; guard numeric fields with `flt()` / `cint()`.
- Vue component `LabelReprintView.vue` must stay `<= 500` lines, support Light & Dark theme via CSS variables, and avoid horizontal overflow down to 320px width.
- Every `_("...")` and `__("...")` user-facing string must remain whole-sentence, follow Title Case on labels/buttons/titles, and be synced across `tr.csv`, `en.csv`, and `de.csv`.
- Zero commercial/confidential vendor names, customer names, or prices in code, tests, or documentation.

## Review Focus

- **Work Order (`İş Emri Etiketi`) vs Classic (`Depo Giriş Etiketi`) label resolution:** When looking up a batch, exact `sut_barcode = batch_no` must take precedence over `batch = batch_no`, and a 7-char `base_lot` lookup must never mistakenly match a Work Order child box label whose `sut_barcode` points to a different `Batch`.
- **Missing Zebra printer guard:** Calling `pda_reprint_box_labels` when `ZebraPrinterManager.get_printer_for_user(user=user)` returns `None` must raise `ValidationError` *before* mutating or creating any `KTA Stock Label` record.
- **Duplicate batch rejection in bulk print:** Duplicate `(batch_no, warehouse)` or the same `batch_no` across multiple entries in one payload must be rejected cleanly before printing.
- **Zero-balance & non-batch protection:** Zero-stock batches/lots cannot be reprinted; non-batch items (`has_batch_no = 0`) appear in `non_batch_items` with an informational notice rather than selectable print rows.
- **Filtered bulk selection preservation & error recovery:** Filtering visible rows must not drop previously checked boxes, and failed reprint requests must preserve checkbox selections so the operator does not have to re-select them.

---

### Task 1: Backend API & Registry (`kta-stock`)

**Files:**
- Modify: `erpnextkta/kta_stock/services/pda_service.py`
- Modify: `erpnextkta/kta_stock/tests/test_pda_service.py`

**Interfaces:**
- Consumes: `upsert_box_label`, `resolve_item_default_label_type`, `extract_base_lot`, `is_standard_kta_box_batch`, `get_batch_ledger_balances` (`relabeling_service.py`); `enqueue_print_labels_by_names` (`label_manager.py`); `ZebraPrinterManager.get_printer_for_user` (`kta_system_utils`).
- Produces:
  - `PDA_MODULE_REGISTRY` 6th item `key="reprint"`, `title="Koli Etiketi Basımı"`, `icon="🖨️"`, `accent="accent-teal"`.
  - `@frappe.whitelist() def pda_list_printable_boxes(barcode: str) -> dict`
  - `@frappe.whitelist(methods=["POST"]) def pda_reprint_box_labels(boxes: list[dict] | str) -> dict`

- [ ] **Step 1:** Update existing 5-item menu registry assertions in `test_pda_service.py` to expect 6 items including `"reprint"`, and add failing unit/integration tests for `pda_list_printable_boxes` and `pda_reprint_box_labels` (including all 5 Review Focus cases).
- [ ] **Step 2:** Implement `PDA_MODULE_REGISTRY` `"reprint"` entry, `_MAX_REPRINT_BATCH_SIZE = 100`, helper functions (`_get_user_printer_summary`, `_get_warehouse_batch_balances`, `_find_box_label_for_batch`, `_enrich_printable_boxes`, `_get_warehouse_non_batch_items`, `_parse_reprint_boxes`), `pda_list_printable_boxes`, and `pda_reprint_box_labels` in `pda_service.py`.
- [ ] **Step 3:** Verify with `/opt/pipx/bin/ruff check`, `/opt/pipx/bin/ruff format --check`, and `python3 -m py_compile`.

---

### Task 2: Frontend PDA View & Tests (`frontend-public`)

**Files:**
- Modify: `erpnextkta/public/pda-hub/types.ts`
- Modify: `erpnextkta/public/pda-hub/components/LauncherHome.vue`
- Create: `erpnextkta/public/pda-hub/views/LabelReprintView.vue`
- Modify: `erpnextkta/public/pda-hub/PdaHubApp.vue`
- Modify: `erpnextkta/public/pda-hub/__tests__/PdaHubApp.spec.ts`
- Modify: `erpnextkta/public/pda-hub/__tests__/PinLockAndLauncher.spec.ts`
- Modify: `erpnextkta/public/pda-hub/__tests__/WarehouseModules.spec.ts`
- Create: `erpnextkta/public/pda-hub/__tests__/LabelReprintView.spec.ts`

**Interfaces:**
- Consumes: `pda_list_printable_boxes`, `pda_reprint_box_labels` (`pda_service.py`); `BarcodeScannerBar.vue`; `playBeep` (`audio.ts`).
- Produces: `LabelReprintView.vue` (`<= 500` lines, emits `open-settings`), `PdaScreenKey` `"reprint"`, TypeScript contracts, and Vitest specs.

- [ ] **Step 1:** Update `types.ts`, `LauncherHome.vue` (`.accent-teal`), and `PdaHubApp.vue` (`LabelReprintView` route + breadcrumb title `"Koli Etiketi Basımı"`).
- [ ] **Step 2:** Create `LabelReprintView.vue` with scan input, quick filter, single-row `Bas`, checkbox bulk selection + `Tümünü Seç` / `Seçimi Temizle`, confirmation modal (`<Teleport to="body">`), missing printer warning + `Ayarları Aç`, non-batch notice, and error recovery preserving selection.
- [ ] **Step 3:** Update existing Vitest menu fixtures (`PdaHubApp.spec.ts`, `PinLockAndLauncher.spec.ts`, `WarehouseModules.spec.ts`), write `LabelReprintView.spec.ts`, and run `npx vitest run`.

---

### Task 3: Portal Docs, Technical Guide & Translations (`docs-i18n`)

**Files:**
- Modify: `erpnextkta/www/docs/stok-lojistik.html`
- Modify: `erpnextkta/www/docs/pda-kilavuzu.html`
- Modify: `docs/kta_stok_lojistik_kilavuzu.md`
- Modify: `erpnextkta/translations/tr.csv`
- Modify: `erpnextkta/translations/en.csv`
- Modify: `erpnextkta/translations/de.csv`

- [ ] **Step 1:** Update portal docs (`stok-lojistik.html`, `pda-kilavuzu.html`) and technical guide (`kta_stok_lojistik_kilavuzu.md`) from 5 to 6 modules, documenting `Koli Etiketi Basımı` and both API endpoints.
- [ ] **Step 2:** Extract all new `_("...")` and `__("...")` strings from `pda_service.py`, `PdaHubApp.vue`, and `LabelReprintView.vue` and add missing translations to `tr.csv`, `en.csv`, and `de.csv`.

---

### Task 4: Final Quality Gate (Coordinator)

- [ ] Run ruff lint/format & `py_compile` on Python files.
- [ ] Run Vitest (`npx vitest run`) and verify `LabelReprintView.vue <= 500` lines.
- [ ] Validate translation CSV parsing and zero confidential data.
- [ ] Report Frappe bench commands (`bench build --app erpnextkta --production`, `run-tests`, `bench restart`, `clear-cache`) to execute on the bench server.
