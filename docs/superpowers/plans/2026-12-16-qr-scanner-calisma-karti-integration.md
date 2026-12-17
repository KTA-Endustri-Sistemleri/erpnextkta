# QR Scanner Birleşimi ve Çalışma Kartı Entegrasyonu Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Consolidate the standalone `qr_scanner` Frappe app into `erpnextkta` as a zero-data-loss native `QR Scanner` module (pure Vue 3 without Pinia), and atomically integrate valid QR scans with `Calisma Karti` (inverted card-first product matching, Work Order FIFO & qty limits, state transitions, QC-safe 51st-scan auto-finish, manager-only reversal, and live scanner status bar).

**Architecture:** `erpnextkta/qr_scanner/` preserves all existing DocType, Page, and Workspace names (`QR Scan Record`, `QR Scan Lock Log`, `QR Scan Settings`, `qr_scanner`, `qr_scanner_locked_users`) while transferring `Module Def.app_name` to `erpnextkta` via `[pre_model_sync]` / `[post_model_sync]` patches without running `bench uninstall-app`. Work Card matching, deterministic `Work Order`→`Calisma Karti` `FOR UPDATE` locking, state transitions, savepoint auto-finish, and reversal live in `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py`, called inside `erpnextkta/qr_scanner/api.py:create_scan` under a single DB transaction. Frontend SPAs drop Pinia for a Vue 3 reactive composable (`useQrScanner.ts`), consume `erpnextkta.qr_scanner.api.*`, and listen to Proje 1's `kta_calisma_karti:my_cards_changed` room event.

**Tech Stack:** Python 3.12, Frappe/ERPNext v15 (ORM, `FOR UPDATE`, `frappe.db.savepoint`, `patches.txt` `[pre_model_sync]`/`[post_model_sync]`, `ignore_links_on_delete`, native Socket.IO rooms from Proje 1), Vue 3 (`<script setup>`, TypeScript, Frappe esbuild), `KTABaseTestCase` / `KTATestCase`, `ruff`, `bench build --app erpnextkta --production`.

**Spec:** `docs/superpowers/specs/2026-12-16-qr-scanner-calisma-karti-integration-design.md`

## Global Constraints

- **Hard Prerequisite (Proje 1 First):** Proje 1 (`docs/superpowers/plans/2026-12-16-calisma-karti-realtime-rooms.md`) MUST be implemented, verified, and merged into `main` BEFORE branching for Proje 2. This plan relies directly on `publish_calisma_karti_changed(..., operator=..., include_list=...)`, `doc.flags.kta_defer_realtime`, `kta_calisma_karti:my_cards_changed`, and `boot.kta_can_view_all_cards`.
- **Single Feature Branch (Faz 1 + Faz 2 Together):** Deliver module consolidation and Work Card integration together on one feature branch branched from `main` (post-Proje 1) for end-to-end test-server cutover verification.
- **Zero-Data-Loss Cutover Invariant:** NEVER run `bench uninstall-app qr_scanner` or `bench remove-from-installed-apps` on any site with existing data. Transfer ownership exclusively via `Module Def.app_name = "erpnextkta"` + `apps.txt` / `Installed Application` cleanup.
- **Subagent Folder Locks (`.agents/AGENTS.md`):** Top-level Coordinator MUST NOT directly edit files under `erpnextkta/**`, `frontend/**`, or `docs/**` (outside `docs/superpowers/**`). Before executing Task 2, define specialist subagent `.agents/subagents/qr-scanner.md` owning `erpnextkta/qr_scanner/**` (or register its ownership explicitly), and route every task to its designated specialist subagent (`overrides-hooks`, `erpnextkta-core`, `qr-scanner`, `kta-calisma-karti`, `frontend-public`, `docs-i18n`) with `Workspace="inherit"`.
- **English Naming & Translation Rules:** All new DocType fieldnames strictly English `snake_case`; fixed Select options in English (`End`/`Start`/`Range`, `Item Code`/`Customer Item Code`, `Unlinked`/`Synced`/`Reversed`) localized via `tr.csv`; Vue `<script setup>` keeps `const __ = (...args) => window.__(...args);`; Title Case labels; full sentences.
- **Frontend Theme, Size & Console Rules:** Use Frappe `[data-theme="dark"]` CSS variables (no hardcoded dark/light clashes), `320px+` responsive layouts, zero unprotected `console.log`/`console.debug` in production, and build exclusively via `bench build --app erpnextkta --production`.
- **Commit, Confidentiality & Cache Rules:** Conventional Commits (`<= 100` chars/line), zero customer/vendor names or prices in code/tests/docs/commits, `ruff check` + `ruff format --check` on all modified Python files, and `bench restart` + `bench --site <site> clear-cache` after backend changes.

## Review Focus

1. **`[pre_model_sync]` vs `[post_model_sync]` patch split & clean-install idempotency:** Transferring `Module Def.app_name` MUST run in `[pre_model_sync]` before Frappe syncs `QR Scanner` DocTypes, whereas backfilling `QR Scan Record.qr_sync_status = 'Unlinked'` MUST run in `[post_model_sync]` after the new column exists. Both patches must be no-op safe on fresh sites where `qr_scanner` was never installed. *(Pinned in Task 1: `test_cutover_patches_are_idempotent_on_existing_and_fresh_sites`.)*
2. **Concurrent duplicate QR race after card mutation:** When two requests scan the same new QR concurrently and the second hits `UniqueValidationError` / `DuplicateEntryError` on `QR Scan Record.insert()`, `create_scan` MUST execute `frappe.db.rollback()` BEFORE calling `_handle_duplicate(...)` so the second request's card `+1` / auto-start / auto-finish writes are completely rolled back before locking the operator. *(Pinned in Task 5: `test_duplicate_race_rolls_back_work_card_mutation_before_lock`.)*
3. **Savepoint rollback & clean `reload()` on failed 51st-scan auto-finish:** If auto-finishing previous card `P` throws inside `savepoint("kta_qr_auto_finish")` (e.g. pending sub-op QC), rolling back ONLY to the savepoint leaves dirty in-memory fields on `P`; `P` MUST be re-fetched via `frappe.get_doc("Calisma Karti", P.name, for_update=True)` before appending `auto_pause_durus_nedeni`, and target card `T`'s `+1` must still commit cleanly. *(Pinned in Task 4: `test_auto_finish_savepoint_rollback_reloads_and_falls_back_to_auto_pause`.)*
4. **`Rejected` → `Deleted` double-decrement guard & `LinkExistsError` safety:** Rejecting a synced `QR Scan Record` decrements the Draft card `-1` and sets `qr_sync_status = "Reversed"`; subsequently deleting that same record (even when referenced by `QR Scan Lock Log.duplicate_qr_code`) MUST succeed without `LinkExistsError`, keep the lock log row intact, and MUST NOT decrement the card a second time. *(Pinned in Tasks 1 & 5: `test_delete_rejected_scan_with_lock_log_no_link_error_and_no_double_decrement`.)*
5. **`expected_qr_length = 0` delegation & out-of-bounds `Range` parsing safety:** When `QR Scan Settings.expected_qr_length == 0`, frontend `useQrScanner.ts` must accept any non-empty code without enforcing 33 chars, and `_extract_code_from_qr` must return `None` (never raise `IndexError` or return `""`) if a code is shorter than `qr_item_code_start + qr_item_code_length` or fails `qr_expected_length`. *(Pinned in Tasks 4 & 6.)*

---

## File Map & Ownership

| Task | Owning Subagent | Files |
|---|---|---|
| Task 1 | `overrides-hooks` (+ `erpnextkta-core` for `modules.txt`) | `erpnextkta/modules.txt`, `erpnextkta/hooks.py`, `erpnextkta/patches.txt`, `erpnextkta/patches/v4_17_0/{__init__,transfer_qr_scanner_module_ownership,backfill_qr_scan_sync_status}.py`, `erpnextkta/tests/test_qr_cutover_patches.py` |
| Task 2 | `qr-scanner` | `erpnextkta/qr_scanner/**` (3 DocTypes, 2 Pages, 1 Workspace, `setup.py`, baseline `api.py`, `tests/test_api.py`) |
| Task 3 | `kta-calisma-karti` | `kta_calisma_karti_settings.json`, `kta_calisma_karti_alt_operasyonlari.{json,py}`, `calisma_karti_alt_operasyon_kayitlari.json`, `api_impl/alt_operasyon.py`, `tests/test_qr_subop_rules.py` |
| Task 4 | `kta-calisma-karti` | `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py`, `erpnextkta/kta_calisma_karti/tests/test_qr_sync.py` |
| Task 5 | `qr-scanner` | `erpnextkta/qr_scanner/api.py`, `erpnextkta/qr_scanner/doctype/qr_scan_record/qr_scan_record.py`, `erpnextkta/qr_scanner/tests/test_api.py` |
| Task 6 | `frontend-public` | `erpnextkta/public/qr-scanner/**` (`qr_scanner.bundle.ts`, `App.vue`, `composables/useQrScanner.ts`, `components/WorkCardStatusBar.vue`, `components/QrOverlays.vue`, `components/InputRow.vue`, `components/LockDialog.vue`, `types.ts`, `haptics.ts`, `composables/useDeviceMeta.ts`), `erpnextkta/public/qr-scanner-locked-users/**` |
| Task 7 | `frontend-public` | `erpnextkta/public/view-calisma-karti/views/AltOperasyonView.vue` |
| Task 8 | `docs-i18n` | `erpnextkta/www/docs/calisma-karti-ayarlar.html`, `erpnextkta/www/docs/qr-scanner.html`, `erpnextkta/www/docs/index.html`, `docs/kta_calisma_karti_ayarlar_rehberi.md`, `docs/qr_scanner_cutover_runbook.md`, `erpnextkta/translations/{tr,en,de}.csv` |

---

### Task 1: Module Registration, Hooks Wiring & Zero-Data-Loss Cutover Patches

**Owning Subagent:** `overrides-hooks` *(with 1-line contract handoff to `erpnextkta-core` for `erpnextkta/modules.txt`)*

**Files:**
- Modify (`erpnextkta-core`): `erpnextkta/modules.txt`
- Modify (`overrides-hooks`): `erpnextkta/hooks.py`, `erpnextkta/patches.txt`
- Create (`overrides-hooks`):
  - `erpnextkta/patches/v4_17_0/__init__.py`
  - `erpnextkta/patches/v4_17_0/transfer_qr_scanner_module_ownership.py`
  - `erpnextkta/patches/v4_17_0/backfill_qr_scan_sync_status.py`
  - `erpnextkta/tests/test_qr_cutover_patches.py`

**Interfaces:**
- Consumes: `erpnextkta.qr_scanner.setup.setup` (created in Task 2), `erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update` (created in Task 2).
- Produces:
  - `QR Scanner` registered in `erpnextkta/modules.txt`.
  - `hooks.py` entries:
    - `after_migrate` includes `"erpnextkta.qr_scanner.setup.setup"`
    - `doc_events["QR Scan Settings"]["on_update"] = "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update"`
    - `ignore_links_on_delete = ["KTA Stock Label", "KTA Print Log", "QR Scan Lock Log"]`
  - `[pre_model_sync]` patch `erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership`
  - `[post_model_sync]` patch `erpnextkta.patches.v4_17_0.backfill_qr_scan_sync_status`

- [ ] **Step 1: Write failing patch tests in `erpnextkta/tests/test_qr_cutover_patches.py`**

Create `TestQRCutoverPatches(KTABaseTestCase)`:
1. `test_cutover_patches_are_idempotent_on_existing_and_fresh_sites`:
   - Simulates existing `Module Def` (`name="QR Scanner", app_name="qr_scanner"`) and `Installed Application` (`app_name="qr_scanner"`) rows, executes `transfer_qr_scanner_module_ownership.execute()`, asserts `Module Def.app_name == "erpnextkta"` and `qr_scanner` is absent from `tabInstalled Application` while `tabQR Scan Record` rows remain untouched.
   - Runs `execute()` a second time (and when neither row exists) and asserts zero errors.
   - Inserts a `QR Scan Record` with empty/NULL `qr_sync_status` (if column exists), runs `backfill_qr_scan_sync_status.execute()`, asserts `qr_sync_status == "Unlinked"`, and asserts already `"Synced"` / `"Reversed"` rows are never overwritten.
2. `test_hooks_register_qr_scanner_and_ignore_lock_log_links`: imports `erpnextkta.hooks` and asserts `"erpnextkta.qr_scanner.setup.setup"` in `after_migrate`, `"QR Scan Settings"` in `doc_events`, `"QR Scan Lock Log"` in `ignore_links_on_delete`, and `"QR Scan Record"` NOT in `ignore_links_on_delete`.

- [ ] **Step 2: Run tests to verify failure**

Run: `bench --site <site> run-tests --app erpnextkta --module erpnextkta.tests.test_qr_cutover_patches`
Expected: FAIL (`ModuleNotFoundError` for `v4_17_0` patches and missing `hooks.py` entries).

- [ ] **Step 3: Implement `modules.txt`, `hooks.py`, `patches.txt`, and `v4_17_0` patches**

- `erpnextkta/modules.txt` (`erpnextkta-core`): append `QR Scanner`.
- `erpnextkta/patches/v4_17_0/transfer_qr_scanner_module_ownership.py`:
  - Idempotently updates `tabModule Def` (`SET app_name = 'erpnextkta' WHERE name = 'QR Scanner' AND app_name != 'erpnextkta'`).
  - If `frappe.db.table_exists("Installed Application")`, deletes rows where `app_name = 'qr_scanner'`.
- `erpnextkta/patches/v4_17_0/backfill_qr_scan_sync_status.py`:
  - Guards on `frappe.db.table_exists("QR Scan Record")` and `frappe.db.has_column("QR Scan Record", "qr_sync_status")`.
  - Updates `tabQR Scan Record` setting `qr_sync_status = 'Unlinked'` where `IFNULL(qr_sync_status, '') = ''`.
- `erpnextkta/patches.txt`:
  - Under `[pre_model_sync]`: add `erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership`.
  - Under `[post_model_sync]`: add `erpnextkta.patches.v4_17_0.backfill_qr_scan_sync_status`.
- `erpnextkta/hooks.py`:
  - Add `"erpnextkta.qr_scanner.setup.setup"` to `after_migrate`.
  - Add `"QR Scan Settings": {"on_update": "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update"}` to `doc_events`.
  - Set `ignore_links_on_delete = ["KTA Stock Label", "KTA Print Log", "QR Scan Lock Log"]`.

- [ ] **Step 4: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/hooks.py erpnextkta/patches/v4_17_0/ erpnextkta/tests/test_qr_cutover_patches.py`
- `ruff format --check` on the same files
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.tests.test_qr_cutover_patches`
Expected: PASS.

- [ ] **Step 5: Commit Task 1**

```bash
git add erpnextkta/modules.txt erpnextkta/hooks.py erpnextkta/patches.txt \
  erpnextkta/patches/v4_17_0/ erpnextkta/tests/test_qr_cutover_patches.py
git commit -m "feat(qr-scanner): register module hooks and zero-loss cutover patches"
```

---

### Task 2: Port `QR Scanner` Module Backend, Schemas, Pages & Baseline Tests into `erpnextkta`

**Owning Subagent:** `qr-scanner` *(define `.agents/subagents/qr-scanner.md` owning `erpnextkta/qr_scanner/**` first)*

**Files:**
- Create:
  - `erpnextkta/qr_scanner/__init__.py`
  - `erpnextkta/qr_scanner/setup.py`
  - `erpnextkta/qr_scanner/api.py`
  - `erpnextkta/qr_scanner/doctype/qr_scan_record/{__init__.py,qr_scan_record.json,qr_scan_record.py}`
  - `erpnextkta/qr_scanner/doctype/qr_scan_lock_log/{__init__.py,qr_scan_lock_log.json,qr_scan_lock_log.py}`
  - `erpnextkta/qr_scanner/doctype/qr_scan_settings/{__init__.py,qr_scan_settings.json,qr_scan_settings.py}`
  - `erpnextkta/qr_scanner/page/qr_scanner/{__init__.py,qr_scanner.json,qr_scanner.js,qr_scanner.py}`
  - `erpnextkta/qr_scanner/page/qr_scanner_locked_users/{__init__.py,qr_scanner_locked_users.json,qr_scanner_locked_users.js,qr_scanner_locked_users.py}`
  - `erpnextkta/qr_scanner/workspace/qr_scanner/qr_scanner.json`
  - `erpnextkta/qr_scanner/tests/{__init__.py,test_api.py}`

**Interfaces:**
- Consumes: Source schemas/logic from `/home/antigravity/KTA-Endustri-Sistemleri/qr_scanner/qr_scanner/`.
- Produces:
  - `erpnextkta.qr_scanner.setup.setup()` (idempotent roles, UNIQUE property setter on `QR Scan Record.qr_code`, `QR Scan Settings` defaults including `expected_qr_length: 33`, Workspace import from `frappe.get_app_path("erpnextkta", "qr_scanner", "workspace", "qr_scanner", "qr_scanner.json")`).
  - `QR Scan Record` schema containing all original fields PLUS native Work Card fields: `sec_work_card`, `calisma_karti` (`Link: Calisma Karti`, `read_only: 1`, `in_standard_filter: 1`, `index: 1`), `work_order` (`Link: Work Order`, `read_only: 1`, `in_standard_filter: 1`, `index: 1`), `item_code` (`Link: Item`, `read_only: 1`, `in_standard_filter: 1`), `alt_operasyon` (`Link: KTA Calisma Karti Alt Operasyonlari`, `read_only: 1`), `alt_operasyon_row` (`Data`, `read_only: 1`), `col_work_card_1`, `qr_sync_status` (`Select: Unlinked\nSynced\nReversed`, `default: "Unlinked"`, `read_only: 1`, `in_list_view: 1`, `in_standard_filter: 1`), `reversed_by` (`Link: User`, `read_only: 1`), `reversed_at` (`Datetime`, `read_only: 1`).
  - `QR Scan Settings` schema containing all original fields PLUS `expected_qr_length` (`Int`, `default: "33"`), exposed in `get_cached_settings()`.
  - Baseline `erpnextkta.qr_scanner.api` (`get_client_settings`, `get_lock_status`, `remote_unlock`, `get_locked_users`, `get_lock_history`, `create_scan`).

- [ ] **Step 1: Port DocTypes, Pages, Workspace, `setup.py`, and baseline `api.py` into `erpnextkta/qr_scanner/`**

- Copy and adapt all 3 DocTypes, 2 Pages, and 1 Workspace preserving exact `name`, `module: "QR Scanner"`, and permission rows.
- Add the native Work Card fields to `qr_scan_record.json` and `expected_qr_length` (default `"33"`) to `qr_scan_settings.json` and `qr_scan_settings.py:get_cached_settings()`.
- In `qr_scanner/page/qr_scanner/qr_scanner.js`, wrap the debug `console.log` inside `if (frappe.boot?.developer_mode)` so zero logs emit in production.
- In `erpnextkta/qr_scanner/setup.py`, update `frappe.reload_doc` and `frappe.get_app_path("erpnextkta", ...)` paths, add `"expected_qr_length": 33` to `_ensure_settings_defaults()`, and expose `setup()`.
- In `erpnextkta/qr_scanner/api.py`, update internal imports from `qr_scanner.*` to `erpnextkta.qr_scanner.*`, add `"expected_qr_length": 33` to `_DEFAULT_CLIENT_SETTINGS`, and replace hardcoded `len(qr_code) != 33` with `expected_len = cint(settings.get("expected_qr_length")); if expected_len > 0 and len(qr_code) != expected_len: ...`.

- [ ] **Step 2: Port existing `qr_scanner/tests/test_api.py` to `erpnextkta/qr_scanner/tests/test_api.py`**

Update imports to `erpnextkta.qr_scanner.api`, add a test verifying `expected_qr_length = 0` allows non-33-char codes in standalone mode (`qr_integration_enabled = 0`) and sets `qr_sync_status == "Unlinked"`.

- [ ] **Step 3: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/qr_scanner/`
- `ruff format --check erpnextkta/qr_scanner/`
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.qr_scanner.tests.test_api`
Expected: All existing QR Scanner lock/duplicate/settings tests + new `expected_qr_length` test PASS.

- [ ] **Step 4: Commit Task 2**

```bash
git add erpnextkta/qr_scanner/
git commit -m "feat(qr-scanner): port qr scanner module and schemas into erpnextkta"
```

---

### Task 3: Çalışma Kartı QR Settings, Modular Sub-Operation Rules & Operator Write Guards

**Owning Subagent:** `kta-calisma-karti`

**Files:**
- Modify:
  - `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json`
  - `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_alt_operasyonlari/kta_calisma_karti_alt_operasyonlari.json`
  - `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_alt_operasyonlari/kta_calisma_karti_alt_operasyonlari.py`
  - `erpnextkta/kta_calisma_karti/doctype/calisma_karti_alt_operasyon_kayitlari/calisma_karti_alt_operasyon_kayitlari.json`
  - `erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py`
- Create:
  - `erpnextkta/kta_calisma_karti/tests/test_qr_subop_rules.py`

**Interfaces:**
- Consumes: `erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles`.
- Produces:
  - `KTA Calisma Karti Settings.qr_integration_enabled` (`Check`, default `0`).
  - `KTA Calisma Karti Alt Operasyonlari` fields (all `allow_on_submit: 1`): `sb_qr_rules`, `qr_integration_enabled`, `qr_expected_length` (default `33`), `qr_item_code_position` (`End\nStart\nRange`, default `End`), `qr_item_code_start` (default `0`), `qr_item_code_length` (default `10`), `qr_item_code_source` (`Item Code\nCustomer Item Code`, default `Item Code`), `qr_enforce_target_qty_limit` (default `1`), `qr_auto_finish_on_switch` (default `1`).
  - `KTACalismaKartiAltOperasyonlari` validation (`validate` + `before_update_after_submit`): max 1 active (`is_active=1, docstatus < 2`) `qr_integration_enabled=1` per `parent_operation`; when enabled, `qr_expected_length >= 0`, `qr_item_code_length > 0`, and if `Range`, `qr_item_code_start >= 0`.
  - `Calisma Karti Alt Operasyon Kayitlari.is_qr_synced` (`Check`, default `0`, `read_only: 1`, `allow_on_submit: 1`).
  - Server-side operator guards in `alt_operasyon.py` (`add_alt_operasyon_kaydi`, `update_alt_operasyon_kaydi`, `delete_alt_operasyon_kaydi`).

- [ ] **Step 1: Write failing tests in `erpnextkta/kta_calisma_karti/tests/test_qr_subop_rules.py`**

Create `TestQRSubOpRules(KTATestCase)`:
1. `test_only_one_active_qr_subop_allowed_per_parent_operation`: enabling a second active `qr_integration_enabled=1` sub-op under the same `parent_operation` (both draft and `before_update_after_submit` on submitted sub-ops) raises `frappe.ValidationError`; disabling or cancelling the first allows enabling the second.
2. `test_qr_subop_numeric_bounds_validation`: `qr_item_code_length <= 0`, `qr_expected_length < 0`, or `Range` with `qr_item_code_start < 0` raises `frappe.ValidationError`.
3. `test_operator_cannot_edit_delete_qr_synced_row_or_manual_add_qr_subop`: normal operator gets `PermissionError` / `ValidationError` on `update_alt_operasyon_kaydi`, `delete_alt_operasyon_kaydi` (when `row.is_qr_synced == 1`), and `add_alt_operasyon_kaydi` (when global + sub-op `qr_integration_enabled == 1`), while an `admin_roles` user succeeds.

- [ ] **Step 2: Run tests to verify failure**

Run: `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_qr_subop_rules`
Expected: FAIL (missing fields, no controller validation, no operator guard).

- [ ] **Step 3: Add schema fields, controller validations, and `alt_operasyon.py` guards**

- Update the three DocType JSONs per Spec Sections 5.3, 5.4, 5.5 (ensuring `allow_on_submit: 1` on all 8 QR fields of `kta_calisma_karti_alt_operasyonlari.json` and on `is_qr_synced` of `calisma_karti_alt_operasyon_kayitlari.json`).
- Implement `_validate_qr_rules(self)` in `KTACalismaKartiAltOperasyonlari` called from both `validate()` and `before_update_after_submit()` using defensive `cint()` guards (`(self.field or 0)`).
- In `erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py`:
  - Add `_assert_qr_row_editable(row)` called in `update_alt_operasyon_kaydi` and `delete_alt_operasyon_kaydi` (`if cint(getattr(row, "is_qr_synced", 0)) and not has_admin_roles(): frappe.throw(...)`).
  - Add `_assert_not_qr_managed_subop(alt_operasyon)` called in `add_alt_operasyon_kaydi` (`if global_enabled and subop_enabled and not has_admin_roles(): frappe.throw(...)`).

- [ ] **Step 4: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_alt_operasyonlari/kta_calisma_karti_alt_operasyonlari.py erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py erpnextkta/kta_calisma_karti/tests/test_qr_subop_rules.py`
- `ruff format --check` on the same files
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_qr_subop_rules`
Expected: PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json \
  erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_alt_operasyonlari/ \
  erpnextkta/kta_calisma_karti/doctype/calisma_karti_alt_operasyon_kayitlari/calisma_karti_alt_operasyon_kayitlari.json \
  erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py \
  erpnextkta/kta_calisma_karti/tests/test_qr_subop_rules.py
git commit -m "feat(calisma-karti): add modular qr rules and operator row guards"
```

---

### Task 4: Work Card QR Sync Service (`qr_sync.py`) — Parsing, FIFO, Locking, Auto-Finish & Reversal

**Owning Subagent:** `kta-calisma-karti`

**Files:**
- Create:
  - `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py`
  - `erpnextkta/kta_calisma_karti/tests/test_qr_sync.py`

**Interfaces:**
- Consumes:
  - Proje 1's `publish_calisma_karti_changed(docname, reason, operator=..., include_list=...)` and `doc.flags.kta_defer_realtime`
  - `_helpers.get_my_employee_or_none`, `create.is_work_order_within_tolerance`, `cards._handle_bitis`
- Produces in `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py`:
  - `is_qr_integration_enabled() -> bool`
  - `_extract_code_from_qr(qr_code: str, rule: dict) -> str | None`
  - `_natural_wo_key(wo_name: str | None) -> tuple`
  - `resolve_and_apply_qr_scan(qr_code: str, user: str) -> dict`
    - On failure/warning (NO commit, NO DB mutation): `{"ok": False, "reason": "no_employee" | "no_open_work_card" | "work_order_closed" | "work_order_limit_reached" | "breakdown_locked", "msg": str}`
    - On success (mutated inside caller's transaction, NOT committed yet): `{"ok": True, "calisma_karti": str, "work_order": str | None, "item_code": str, "alt_operasyon": str, "alt_operasyon_title": str, "alt_operasyon_row": str, "card_qty": float, "wo_total_qty": float, "wo_target_qty": float, "target_reached": bool, "card_started": bool, "card_resumed": bool, "auto_finished_cards": list[str], "auto_paused_cards": list[str]}`
  - `reverse_qr_scan_from_card(scan_doc, action: str = "rejected") -> dict` (`{"card_updated": bool, "card_closed": bool}`)
  - `get_operator_qr_work_card_status(user: str | None = None) -> dict` (`{"enabled": bool, "employee": str | None, "active_card": dict | None, "upcoming_cards": list[dict]}`)

- [ ] **Step 1: Write failing unit & integration tests in `erpnextkta/kta_calisma_karti/tests/test_qr_sync.py`**

Create `TestQRSyncParsing(KTAUnitTestCase)` and `TestQRSyncIntegration(KTATestCase)` covering:
1. `test_extract_code_end_start_range_and_bounds`: tests `End`, `Start`, `Range`, `qr_expected_length == 0` vs mismatch, and out-of-bounds/short QR returning `None` cleanly.
2. `test_no_employee_and_no_open_work_card_warnings`: returns `no_employee` / `no_open_work_card` with zero card mutations.
3. `test_customer_item_code_matching`: matches `Item Customer Detail.ref_code` when `qr_item_code_source == "Customer Item Code"`.
4. `test_fifo_oldest_wo_and_spillover_on_limit`: two open cards for same item (`WO-00099` target 2, `WO-00100` target 2); scans 1–2 hit `WO-00099` (scan 2 returns `target_reached=True` and leaves `WO-00099` `Çalışıyor`), scan 3 spills to `WO-00100`, scan 5 returns `work_order_limit_reached`.
5. `test_wo_eligibility_skips_closed_cancelled_expired_allows_stopped_and_tolerant_completed`: verifies `Closed` / `Cancelled` / expired `Completed` WOs are skipped in FIFO (returning `work_order_closed` if none eligible), while `"Stopped"` and within-tolerance `"Completed"` WOs succeed.
6. `test_state_transitions_breakdown_hard_lock_and_realtime_include_list`:
   - `Hazır` → `Çalışıyor` emits `include_list=True`;
   - subsequent `+1` while `Çalışıyor` emits `include_list=False`;
   - `Duruşta` with open `Arıza` under `Katı (Hard)` returns `breakdown_locked` without mutation; non-breakdown pause resumes cleanly (`include_list=True`).
7. `test_mid_shift_approved_subop_qc_row_reused`: with `alt_operasyon_bazli_kalite = 1` and existing `is_qr_synced = 1` row having `quality_inspection` + `"Onaylandı"`, next scan increments the SAME row without creating a second row.
8. `test_51st_scan_classic_qc_gate_and_auto_finish`:
   - Classic (`alt_operasyon_bazli_kalite = 0`) + `kalite_kontrol = "Onay Bekliyor"` at target → switching to next card does NOT submit; falls back to `auto_paused_cards`.
   - Classic + `kalite_kontrol = "Onaylandı"` at target → switching auto-finishes & submits (`docstatus == 1`, listed in `auto_finished_cards`).
9. `test_auto_finish_savepoint_rollback_reloads_and_falls_back_to_auto_pause`: sub-op QC (`alt_operasyon_bazli_kalite = 1`) with pending QC fails `_handle_bitis` inside savepoint, rolls back ONLY savepoint, reloads `P` cleanly (no stale `bitis_saati`), auto-pauses `P`, and still completes `+1` on target card `T`.
10. `test_reverse_qr_scan_draft_vs_submitted`: Draft open card decrements `-1` (removing row at `0` if no QI, keeping `0` if QI attached) and emits `include_list=False`; Submitted/finished card is never mutated and returns `card_closed=True`.

- [ ] **Step 2: Run tests to verify failure**

Run: `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_qr_sync`
Expected: FAIL (`ModuleNotFoundError: erpnextkta.kta_calisma_karti.api_impl.qr_sync`).

- [ ] **Step 3: Implement `erpnextkta/kta_calisma_karti/api_impl/qr_sync.py`**

Implement modular, concise helper functions strictly matching Spec Sections 6.2, 6.3, 7.1, and 8:
- `_get_qr_sub_op_map()`: fetches active `KTA Calisma Karti Alt Operasyonlari` (`is_active=1, docstatus < 2, qr_integration_enabled=1`).
- `_extract_code_from_qr(qr_code, rule)` & `_card_matches_extracted_code(card_item, extracted, source)` (handling `Item Customer Detail.ref_code` lookup).
- `_is_wo_eligible(wo_row)` reusing `create.is_work_order_within_tolerance`.
- `_lock_wo_and_card(candidate)` enforcing strict lock order (`Work Order FOR UPDATE` → `Calisma Karti FOR UPDATE`).
- `_get_wo_subop_total_qty(work_order, alt_operasyon, card_name=None)` excluding cancelled cards (`docstatus != 2`) and rejected QC rows/cards.
- `_handle_other_running_cards(target_doc, employee, qr_sub_op_map, now)` checking classic `kalite_kontrol == "Onaylandı"` gate + DB savepoint `kta_qr_auto_finish` + clean `frappe.get_doc(..., for_update=True)` reload on savepoint rollback before auto-pausing.
- `_increment_subop_row(doc, sub_op_name)` reusing existing non-rejected `is_qr_synced == 1` row (including mid-shift `"Onaylandı"` rows).
- `resolve_and_apply_qr_scan(qr_code, user)`, `reverse_qr_scan_from_card(scan_doc, action)`, and `get_operator_qr_work_card_status(user)`.

- [ ] **Step 4: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/kta_calisma_karti/api_impl/qr_sync.py erpnextkta/kta_calisma_karti/tests/test_qr_sync.py`
- `ruff format --check` on the same files
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_qr_sync`
Expected: PASS.

- [ ] **Step 5: Commit Task 4**

```bash
git add erpnextkta/kta_calisma_karti/api_impl/qr_sync.py \
  erpnextkta/kta_calisma_karti/tests/test_qr_sync.py
git commit -m "feat(calisma-karti): add atomic qr work card sync and reversal service"
```

---

### Task 5: Wire `qr_scanner/api.py` & `QRScanRecord` Controller to `qr_sync.py`

**Owning Subagent:** `qr-scanner`

**Files:**
- Modify:
  - `erpnextkta/qr_scanner/api.py`
  - `erpnextkta/qr_scanner/doctype/qr_scan_record/qr_scan_record.py`
  - `erpnextkta/qr_scanner/tests/test_api.py`

**Interfaces:**
- Consumes: `erpnextkta.kta_calisma_karti.api_impl.qr_sync.{is_qr_integration_enabled, resolve_and_apply_qr_scan, reverse_qr_scan_from_card, get_operator_qr_work_card_status}`.
- Produces:
  - `erpnextkta.qr_scanner.api.get_client_settings()` adding `"qr_integration_enabled": 0 | 1` and `"expected_qr_length": int`.
  - `erpnextkta.qr_scanner.api.get_active_work_card_status()` (`@frappe.whitelist()`, requires `SCANNER_ROLES`).
  - `erpnextkta.qr_scanner.api.create_scan(...)` executing `qr_sync.resolve_and_apply_qr_scan` and `QR Scan Record.insert()` inside one atomic transaction with single `frappe.db.commit()`, full `frappe.db.rollback()` on `UniqueValidationError` / `DuplicateEntryError` before `_handle_duplicate`, and returning `work_card` summary dict on success.
  - `QRScanRecord` lifecycle hooks (`validate`, `on_update`, `on_trash`) enforcing `MANAGER_ROLES` on `Rejected` and deletion, marking `qr_sync_status = "Reversed"`, `reversed_by`, `reversed_at`, and displaying `frappe.msgprint` if linked card is closed/submitted.

- [ ] **Step 1: Add failing end-to-end tests to `erpnextkta/qr_scanner/tests/test_api.py`**

Add `TestQRScannerWorkCardIntegration(KTATestCase)` covering:
1. `test_create_scan_atomic_success_links_record_and_returns_work_card`: with `qr_integration_enabled = 1`, `create_scan` creates `QR Scan Record` with `calisma_karti`, `work_order`, `item_code`, `alt_operasyon`, `alt_operasyon_row`, `qr_sync_status="Synced"`, increments card `+1`, and returns `work_card` payload.
2. `test_duplicate_scan_never_touches_work_card`: scanning an existing QR triggers red lock and leaves card `durum` and `islem_adedi_1` unchanged.
3. `test_no_open_card_returns_warning_without_record_or_lock`: returns `ok=False, created=False, reason="no_open_work_card"`, zero `QR Scan Record`, zero `QR Scan Lock Log`.
4. `test_duplicate_race_rolls_back_work_card_mutation_before_lock`: mocks `QR Scan Record.insert` raising `frappe.UniqueValidationError` after `resolve_and_apply_qr_scan` mutated the card, asserts DB card state was rolled back to pre-scan count and duplicate lock log was created.
5. `test_delete_rejected_scan_with_lock_log_no_link_error_and_no_double_decrement`:
   - Non-manager attempting `status="Rejected"` or `delete()` gets `PermissionError`.
   - Manager sets `status="Rejected"` → Draft card decrements `-1`, `qr_sync_status=="Reversed"`, re-scanning same QR still triggers duplicate lock (creating `QR Scan Lock Log` referencing `duplicate_qr_code`).
   - Manager deletes that `QR Scan Record` → succeeds with zero `LinkExistsError`, `QR Scan Lock Log` row still exists, and Draft card is NOT decremented a second time.
6. `test_get_active_work_card_status_and_client_settings`: verifies `get_client_settings()` returns `qr_integration_enabled` & `expected_qr_length`, and `get_active_work_card_status()` returns active/upcoming card progress.

- [ ] **Step 2: Run tests to verify failure**

Run: `bench --site <site> run-tests --app erpnextkta --module erpnextkta.qr_scanner.tests.test_api`
Expected: FAIL on missing `get_active_work_card_status`, unlinked `create_scan`, and missing `QRScanRecord` reversal hooks.

- [ ] **Step 3: Implement `api.py` integration and `QRScanRecord` controller hooks**

- `erpnextkta/qr_scanner/api.py`:
  - Include `qr_integration_enabled` (read via `is_qr_integration_enabled()`) in `get_client_settings()`.
  - Add `@frappe.whitelist() def get_active_work_card_status() -> dict:` gated by `SCANNER_ROLES`.
  - In `create_scan`: after duplicate short-circuit, if `is_qr_integration_enabled()`: call `sync_res = resolve_and_apply_qr_scan(qr_code, frappe.session.user)`. If `not sync_res.get("ok")`, rollback any open transaction state and return `{"ok": False, "created": False, "reason": sync_res["reason"], "msg": sync_res["msg"]}`. Otherwise populate the 6 Work Card fields (`qr_sync_status="Synced"`) on `QR Scan Record`, `insert(ignore_permissions=True)`, `frappe.db.commit()`, and return `{"ok": True, "created": True, "name": doc.name, "work_card": sync_res}`. On `UniqueValidationError`/`DuplicateEntryError` or generic `Exception`, always `frappe.db.rollback()` before `_handle_duplicate` or returning error.
- `erpnextkta/qr_scanner/doctype/qr_scan_record/qr_scan_record.py`:
  - `validate`: if `self.status == "Rejected"` (and changing to `Rejected` or new with `Rejected`) and `not _has_any_role(MANAGER_ROLES)`, throw `frappe.PermissionError`.
  - `on_update`: if `self.status == "Rejected"` and `self.qr_sync_status == "Synced"`, call `res = reverse_qr_scan_from_card(self, action="rejected")`, `db_set` `qr_sync_status="Reversed"`, `reversed_by=frappe.session.user`, `reversed_at=now_datetime()` (`update_modified=False`); if `res.get("card_closed")`, `frappe.msgprint(...)` warning.
  - `on_trash`: require `_has_any_role(MANAGER_ROLES)` (`PermissionError` otherwise); if `self.qr_sync_status == "Synced"`, call `res = reverse_qr_scan_from_card(self, action="deleted")`; if `res.get("card_closed")`, `frappe.msgprint(...)`.

- [ ] **Step 4: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/qr_scanner/`
- `ruff format --check erpnextkta/qr_scanner/`
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.qr_scanner.tests.test_api`
Expected: PASS.

- [ ] **Step 5: Commit Task 5**

```bash
git add erpnextkta/qr_scanner/api.py \
  erpnextkta/qr_scanner/doctype/qr_scan_record/qr_scan_record.py \
  erpnextkta/qr_scanner/tests/test_api.py
git commit -m "feat(qr-scanner): integrate atomic work card sync and manager reversal"
```

---

### Task 6: Port & Modernize `qr_scanner` & `qr_scanner_locked_users` SPAs (Pure Vue 3, Live Status Bar, Dark Mode)

**Owning Subagent:** `frontend-public`

**Files:**
- Create:
  - `erpnextkta/public/qr-scanner/qr_scanner.bundle.ts`
  - `erpnextkta/public/qr-scanner/App.vue`
  - `erpnextkta/public/qr-scanner/types.ts`
  - `erpnextkta/public/qr-scanner/haptics.ts`
  - `erpnextkta/public/qr-scanner/composables/useDeviceMeta.ts`
  - `erpnextkta/public/qr-scanner/composables/useQrScanner.ts`
  - `erpnextkta/public/qr-scanner/components/InputRow.vue`
  - `erpnextkta/public/qr-scanner/components/LockDialog.vue`
  - `erpnextkta/public/qr-scanner/components/QrOverlays.vue`
  - `erpnextkta/public/qr-scanner/components/WorkCardStatusBar.vue`
  - `erpnextkta/public/qr-scanner-locked-users/qr_scanner_locked_users.bundle.ts`
  - `erpnextkta/public/qr-scanner-locked-users/App.vue` (and split sub-components if needed to respect 500-line invariant)

**Interfaces:**
- Consumes:
  - `erpnextkta.qr_scanner.api.{get_client_settings, get_lock_status, create_scan, get_active_work_card_status, get_locked_users, get_lock_history, remote_unlock}`
  - Realtime events: `qr_unlock_remote`, `qr_lock_updated`, and Proje 1's `kta_calisma_karti:my_cards_changed`.
  - `window.frappe.router.on("change", ...)` and `window.frappe.get_route()`.
- Produces:
  - `window.qrScanner = { mount }` (`qr_scanner.bundle.ts`) and `window.qrScannerLockedUsers = { mount }` (`qr_scanner_locked_users.bundle.ts`), zero Pinia imports.
  - `WorkCardStatusBar.vue` displaying active card state, WO, item, sub-op, `[wo_total / wo_target]` progress (green target-reached pill at 100%), upcoming cards, or amber "no open card" notice (no create button).

- [ ] **Step 1: Port `qr-scanner` composable & types without Pinia**

- Create `erpnextkta/public/qr-scanner/types.ts` adding `expected_qr_length` & `qr_integration_enabled` to `ClientSettings`, adding `WorkCardSummary` & `ActiveWorkCardStatus`, and expanding `CreateScanResponse.reason` union to `'invalid_length' | 'duplicate' | 'already_locked' | 'no_employee' | 'no_open_work_card' | 'work_order_closed' | 'work_order_limit_reached' | 'breakdown_locked' | 'error'` plus `work_card?: WorkCardSummary | null`.
- Create `erpnextkta/public/qr-scanner/composables/useQrScanner.ts` replacing `defineStore('qrScanner', ...)` with a module-scoped singleton Vue 3 `reactive()` composable:
  - Replace all `qr_scanner.api.*` methods with `erpnextkta.qr_scanner.api.*`.
  - Replace hardcoded `trimmed.length !== 33` with `const expectedLen = Number(CFG.expected_qr_length ?? 33); if (expectedLen > 0 && trimmed.length !== expectedLen) { ... }` (when `0`, only block empty input).
  - Handle amber warning reasons (`invalid_length`, `no_open_work_card`, `work_order_closed`, `work_order_limit_reached`, `breakdown_locked`, `no_employee`) by showing `m.msg` in warning overlay + warning beep + refocus after cooldown (NEVER opening `LockDialog`).
  - Update `workCardStatus` immediately from `m.work_card` on success (and call `fetchWorkCardStatus()` on `init()` when `CFG.qr_integration_enabled` is truthy).
  - Bind route-aware (`frappe.get_route()?.[0] === "qr_scanner"`) listener on `kta_calisma_karti:my_cards_changed` with `1000ms` debounce to silently refresh `workCardStatus`, pausing on route-leave and re-binding + refreshing on route-return.
- Create `qr_scanner.bundle.ts` without `createPinia()`, wiring `app.config.globalProperties.__ = window.__ || ((s: string) => s)`.

- [ ] **Step 2: Build `WorkCardStatusBar.vue` and modernize `App.vue`, `QrOverlays.vue`, `InputRow.vue`, `LockDialog.vue`**

- Create `WorkCardStatusBar.vue` (< 250 lines) using Frappe CSS variables (`var(--card-bg)`, `var(--text-color)`, `var(--border-color)`), `[data-theme="dark"]` support, `320px` flex-wrap responsiveness, and `const __ = (...args: any[]) => (window as any).__(...args);`.
- Mount `WorkCardStatusBar` inside `App.vue` above `InputRow` when `!!store.CFG.qr_integration_enabled`.
- Enhance `QrOverlays.vue` to render `workCard` WO + `[wo_total_qty / wo_target_qty]` + auto-finished card note on green success overlay, localize all UI strings with `__()` (Title Case), and replace `@media (prefers-color-scheme: dark)` with `[data-theme="dark"]`.

- [ ] **Step 3: Port `qr-scanner-locked-users` without Pinia and update API paths**

- Create `erpnextkta/public/qr-scanner-locked-users/qr_scanner_locked_users.bundle.ts` without `createPinia()`.
- Port `App.vue` updating `qr_scanner.api.*` → `erpnextkta.qr_scanner.api.*`, wrapping user-facing strings in `__()` (`const __ = ...`), splitting into sub-components (`ActiveLocksTable.vue`, `LockHistoryTable.vue`, `UnlockConfirmModal.vue`) so every `.vue` file stays `<= 500` lines, and aligning dark theme (`[data-theme="dark"]`) + `320px` responsiveness.

- [ ] **Step 4: Static verification & production build**

Run:
- `rg -n "pinia|qr_scanner\.api|console\.(log|debug)" erpnextkta/public/qr-scanner/ erpnextkta/public/qr-scanner-locked-users/` → Expected: 0 matches.
- `wc -l erpnextkta/public/qr-scanner/**/*.vue erpnextkta/public/qr-scanner/*.vue erpnextkta/public/qr-scanner-locked-users/**/*.vue erpnextkta/public/qr-scanner-locked-users/*.vue` → Expected: every `.vue` file `<= 500` lines.
- `bench build --app erpnextkta --production` (on bench) → Expected: exit 0.

- [ ] **Step 5: Commit Task 6**

```bash
git add erpnextkta/public/qr-scanner/ erpnextkta/public/qr-scanner-locked-users/
git commit -m "feat(qr-scanner): port vue 3 spas without pinia and add live card bar"
```

---

### Task 7: `AltOperasyonView.vue` QR Badge & Operator Lock UI

**Owning Subagent:** `frontend-public`

**Files:**
- Modify: `erpnextkta/public/view-calisma-karti/views/AltOperasyonView.vue`

**Interfaces:**
- Consumes:
  - `h.is_qr_synced` (`0 | 1`) on `props.doc.alt_operasyon_kayitlari` rows
  - `window.frappe.boot.kta_can_view_all_cards` (`boolean`, from Proje 1 `boot.py`)
- Produces:
  - `QR` badge next to row title on `is_qr_synced == 1` rows.
  - Read-only `🔒 QR Senkronize` badge hiding `Düzenle`/`Sil` buttons for non-admin operators (`!isAdmin`) while keeping Edit/Delete visible for `admin_roles`.

- [ ] **Step 1: Update `erpnextkta/public/view-calisma-karti/views/AltOperasyonView.vue`**

1. Add `const isAdmin = computed(() => Boolean((window as any)?.frappe?.boot?.kta_can_view_all_cards));` and helper `function isQRSyncedLocked(h: any): boolean { return Boolean(Number(h?.is_qr_synced) === 1 && !isAdmin.value); }`.
2. Next to `<b class="ck-mini-title">` (line 273), add `<span v-if="Number(h.is_qr_synced) === 1" class="ck-qr-pill">QR</span>` styled cleanly with Frappe light/dark theme variables.
3. In `.ck-mini-actions` (lines 328–347), check `isQRSyncedLocked(h)` before rendering `Düzenle`/`Sil` buttons: when locked, show `<span class="ck-badge ck-badge--info ck-badge--small">🔒 {{ __("QR Senkronize") }}</span>`. Keep `AltOperasyonView.vue` under 500 lines (`<= 495`).

- [ ] **Step 2: Verify build & static checks**

Run:
- `wc -l erpnextkta/public/view-calisma-karti/views/AltOperasyonView.vue` → Expected: `<= 500` lines.
- `bench build --app erpnextkta --production` (on bench) → Expected: exit 0.

- [ ] **Step 3: Commit Task 7**

```bash
git add erpnextkta/public/view-calisma-karti/views/AltOperasyonView.vue
git commit -m "feat(view-calisma-karti): show qr badge and lock synced subop rows"
```

---

### Task 8: Portal Docs, Cutover Runbook & TR/EN/DE Translation Sync

**Owning Subagent:** `docs-i18n`

**Files:**
- Modify:
  - `erpnextkta/www/docs/calisma-karti-ayarlar.html`
  - `erpnextkta/www/docs/index.html`
  - `docs/kta_calisma_karti_ayarlar_rehberi.md`
  - `erpnextkta/translations/tr.csv`
  - `erpnextkta/translations/en.csv`
  - `erpnextkta/translations/de.csv`
- Create:
  - `erpnextkta/www/docs/qr-scanner.html`
  - `docs/qr_scanner_cutover_runbook.md`

**Interfaces:**
- Consumes: Final field names, warning messages, reversal workflow, and cutover runbook from Spec Sections 4.3, 5, 6, 7, 8.
- Produces: Synchronized `/docs/qr-scanner` & `/docs/calisma-karti-ayarlar` portal HTML pages, developer guide + cutover runbook, and validated TR/EN/DE translation CSVs.

- [ ] **Step 1: Update Settings Docs and Create Portal Guide + Cutover Runbook**

- Update `erpnextkta/www/docs/calisma-karti-ayarlar.html` and `docs/kta_calisma_karti_ayarlar_rehberi.md` documenting `KTA Calisma Karti Settings.qr_integration_enabled` and all 8 modular QR fields on `KTA Calisma Karti Alt Operasyonlari` (single active rule per parent op, length/position/source, WO qty limit, 51st-scan QC-safe auto-finish).
- Create `erpnextkta/www/docs/qr-scanner.html` (extending `kta_docs_base.html`) and add navigation link in `erpnextkta/www/docs/index.html`: operator scanning flow, live Work Card bar, amber warnings vs. red duplicate lock, and manager-only `Rejected`/delete reversal procedure.
- Create `docs/qr_scanner_cutover_runbook.md` containing the exact zero-data-loss 6-step runbook (backup, maintenance mode, explicit warning NEVER to run `bench uninstall-app qr_scanner`, `apps.txt` edit, `bench migrate` executing `v4_17_0` pre/post patches, `bench build --production`, row-count 1:1 verification queries, maintenance mode off).
- Verify zero customer/vendor names or pricing info appear anywhere.

- [ ] **Step 2: Append all new Title Case & full-sentence strings to `tr.csv`, `en.csv`, `de.csv`**

Check for duplicates first, then append mappings for:
- Field labels & Select options: `Work Card Integration`, `QR Integration Settings`, `QR Integration Enabled`, `QR Scanner Rules`, `QR Synced`, `End` (`Sondan`), `Start` (`Baştan`), `Range` (`Belirli Aralık`), `Item Code` (`Ürün Kodu`), `Customer Item Code` (`Müşteri Referans Kodu`), `Unlinked` (`Bağlantısız`), `Synced` (`Senkronize`), `Reversed` (`Geri Alındı`), `QR Senkronize` (`QR Synced` / `QR-Synchronisiert`).
- UI & warning messages: live status bar strings, `"Hedef Tamamlandı"`, `"Üzerinizde açık QR Çalışma Kartı bulunmuyor..."`, `no_open_work_card`, `work_order_closed`, `work_order_limit_reached`, `breakdown_locked`, `no_employee`, manual edit/add guard messages.

- [ ] **Step 3: Validate CSV integrity & HTML links**

Run:
- `python3 -c 'import csv; [list(csv.reader(open(f))) for f in ["erpnextkta/translations/tr.csv","erpnextkta/translations/en.csv","erpnextkta/translations/de.csv"]]; print("CSV OK")'`
Expected: `CSV OK`.

- [ ] **Step 4: Commit Task 8**

```bash
git add erpnextkta/www/docs/calisma-karti-ayarlar.html \
  erpnextkta/www/docs/qr-scanner.html \
  erpnextkta/www/docs/index.html \
  docs/kta_calisma_karti_ayarlar_rehberi.md \
  docs/qr_scanner_cutover_runbook.md \
  erpnextkta/translations/tr.csv \
  erpnextkta/translations/en.csv \
  erpnextkta/translations/de.csv
git commit -m "docs(qr-scanner): add portal guide, cutover runbook, and translations"
```

---

## Coordinator Final Quality Gate (Before PR / Merge)

Run on Frappe bench (and test-server backup clone) after all 8 tasks complete:
1. `bench build --app erpnextkta --production`
2. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.tests.test_qr_cutover_patches`
3. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.qr_scanner.tests.test_api`
4. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_qr_subop_rules`
5. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_qr_sync`
6. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_api`
7. `/home/frappe/frappe-bench/env/bin/ruff check` & `ruff format --check` on all modified Python files.
8. `bench restart` and `bench --site <site> clear-cache`.
9. Execute `docs/qr_scanner_cutover_runbook.md` on a staging copy of production DB and verify 1:1 row counts for `tabQR Scan Record` and `tabQR Scan Lock Log`.
