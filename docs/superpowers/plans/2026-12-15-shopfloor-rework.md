# KTA Shopfloor Rework (Phase 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build Phase 1 of the native `Work Order`-based Shopfloor Rework (`RWK-WO-.YYYY.-`) flow supporting `Finished Good` and `In-Process (WIP)` scopes across 4 Scope × Reason scenarios, TDHP 7/A `Stock Entry Type` trio accounting, MRP/capacity integration, and Shopfloor Hub UI.

**Architecture:** Extend `KTAWorkOrder`, `ConfirmationService`, `BackflushService`, and `ReversalService` with scope-driven (`custom_rework_scope`) and reason-driven (`custom_rework_reason`) routing instead of introducing a wrapper DocType. All `Quality Defect / Repair` and `Operational Shortage / Missing Component` extra materials post across all operations (`idx = 1, 2, ...`) via `Rework Material Issue` (`710/730`) without touching `151.01.002 (WIP)`, while `In-Process (WIP)` skips finished-goods manufacture even when a BOM final operation is attached.

**Tech Stack:** Frappe Framework / ERPNext v15, Python 3.11+ (`unittest` / `FrappeTestCase`, `ruff`), Vue 3 `<script setup lang="ts">` (`shopfloor-hub`), MySQL / MariaDB.

**Spec:** [docs/superpowers/specs/2026-12-15-shopfloor-rework-design.md](file:///home/frappe/frappe-bench/apps/erpnextkta/docs/superpowers/specs/2026-12-15-shopfloor-rework-design.md)

## Global Constraints

- **Target Branch & Core Boundary:** Implement on `feat/shopfloor-rework` (target `main`); zero modifications under `apps/erpnext/**`.
- **Naming Series & Field Language:** Rework Work Orders use `RWK-WO-.YYYY.-`; all DocType/Custom Field names and option values must be strictly English (`snake_case` / Title Case).
- **Custom `Stock Entry Type` Preservation:** Never call `se.set_stock_entry_type()` when creating `Rework Material Consumption`, `Rework Material Issue`, or `Rework Manufacture` entries (`Return from Production Supply` pattern).
- **i18n, UI Copy & Confidentiality:** Wrap all user-facing strings whole in `_()` (Python) or `__()` (Vue with lazy `const __ = (...args) => window.__(...args)`); Title Case UI labels; never include customer/vendor company names or unit prices in code, docs, or commits.
- **Tooling & Verification:** Use `/home/frappe/frappe-bench/env/bin/ruff check` + `ruff format --check` on changed Python files, `bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module ...` for tests, `bench build --app erpnextkta --production` for frontend changes, and `bench restart && bench --site old.kta-endustri.com.tr clear-cache` after backend edits.
- **Subagent Ownership:** Dispatch via `.agents/AGENTS.md` domain boundaries (`overrides-hooks`, `erpnextkta-core`, `kta-mrp`, `frontend-public`, `docs-i18n`).

## Review Focus

1. **CORS Rollback of `Rework Material Issue` (`work_order=None`):** Cancelling a confirmation whose stock entry is a `Rework Material Issue` (`work_order=None`, `custom_rework_work_order=wo.name`) must still decrement `Work Order Item.consumed_qty` and revert `Work Order.status` -> pinned in Task 4 (`test_cors_reversal_rolls_back_rework_issue_and_consumed_qty`).
2. **NC Transition to `Resolved` After Rework WO Submission:** Strict `status == "Open"` validation on `custom_non_conformance` must block new/draft creation and submission when NC is `Resolved`/`Cancelled`, but MUST NOT break `validate()` when an already-submitted Rework WO is later updated or closed after Quality resolves the NC -> pinned in Task 2 (`test_submitted_rework_wo_survives_nc_marked_resolved`).
3. **Custom `Stock Entry Type` Overwrite Guard:** All 3 custom types (`Rework Material Consumption`, `Rework Material Issue`, `Rework Manufacture`) must retain their exact `stock_entry_type` on submitted Stock Entries instead of reverting to core purpose names -> pinned in Task 4 (`test_custom_stock_entry_types_preserved_on_submit`).
4. **Multi-Op Expense Routing & Scope-Strict No-FG Invariant:** On multi-operation Rework WOs (`idx=1, 2`), `idx=1` `Quality Defect` / `Operational Shortage` materials must post to `Rework Material Issue` (`710/730`) rather than leaking into `151.01.002 (WIP)`, and adding a BOM's final operation to an `In-Process (WIP)` Rework WO must never trigger `Rework Manufacture` -> pinned in Task 4 (`test_multi_op_issue_and_in_process_bom_final_op_no_fg`).
5. **Concurrent Sales Order + Rework WO in MRP:** A `Finished Good` Rework WO active alongside a Sales Order in the same week must include extra component `Bin.reserved_qty_for_production`, exclude `In-Process (WIP)` from `capacity_planning_report`, and neither cause spurious full-BOM explosion nor suppress the Sales Order's BOM explosion in `material_requirement.py` -> pinned in Task 5 (`test_material_requirement_excludes_rework_wo_from_wo_plan_deduction`).

---

### Task 1: Schema, Master Data (`50-0000` / `REWORK` / 3 `Stock Entry Type`s) & Company Validation

**Files:**
- Create: `erpnextkta/patches/v4_16/__init__.py`
- Create: `erpnextkta/patches/v4_16/setup_shopfloor_rework.py`
- Modify: `erpnextkta/patches.txt`
- Modify: `erpnextkta/fixtures/custom_field.json`
- Modify: `erpnextkta/hooks.py`
- Modify: `erpnextkta/overrides/company_wip_validation.py`
- Test: `erpnextkta/kta_shopfloor/tests/test_rework_setup_and_company.py`

**Interfaces:**
- Consumes: `erpnextkta.overrides.company_wip_validation._fetch_wip_account_details`, `_is_valid_wip_account`
- Produces:
  - `erpnextkta.patches.v4_16.setup_shopfloor_rework.execute() -> None` (idempotent setup helper callable from tests & migrations)
  - `erpnextkta.overrides.company_wip_validation.validate_rework_accounts(doc, method=None) -> None`
  - `erpnextkta.overrides.company_wip_validation.get_validated_rework_expense_account(company: str | None, rework_reason: str | None = None) -> str`
  - Constants & Master Data: `Workstation` `"50-0000 Rework / Tamir İstasyonu"`, `Operation` `"REWORK"` (`workstation="50-0000 Rework / Tamir İstasyonu"`), `DEFAULT_REWORK_OPERATION_TIME_MINS = 15` (applied to `Work Order Operation.time_in_mins` via `rework_service`), `Work Order-naming_series-options` = `"MFG-WO-.YYYY.-\nRWK-WO-.YYYY.-"`, 3 `Stock Entry Type` records (`"Rework Material Consumption"`, `"Rework Material Issue"`, `"Rework Manufacture"` with `custom_etiket_basilabilir=1`, `custom_etiket_sablonu="İş Emri Etiketi"`).

- [ ] **Step 1: Write failing tests in `erpnextkta/kta_shopfloor/tests/test_rework_setup_and_company.py`**

```python
def test_setup_creates_master_data_and_custom_fields_idempotently(self):
    # Call execute() twice; assert Work Order naming_series options contain RWK-WO-.YYYY.-,
    # Workstation '50-0000 Rework / Tamir İstasyonu' exists, Operation 'REWORK' exists with default workstation,
    # 3 Stock Entry Types exist with exact purposes and custom_etiket_basilabilir flags,
    # and all Work Order / Work Order Item / Company / Stock Entry custom fields exist in meta.

def test_company_validates_rework_expense_and_shortage_accounts(self):
    # Reject Stock-type, group, or cross-company accounts for both custom_rework_expense_account
    # and custom_rework_shortage_account; accept valid non-group Expense accounts.

def test_get_validated_rework_expense_account_resolution_and_fallback(self):
    # Operational Shortage uses custom_rework_shortage_account if set, else falls back to custom_rework_expense_account.
    # Missing required expense account raises frappe.ValidationError (never falls back to 620.01/710.20).
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_setup_and_company`
Expected: FAIL (`ModuleNotFoundError` / missing module).

- [ ] **Step 3: Implement schema, patch, fixtures, and `company_wip_validation.py` extensions**

- Add `erpnextkta/patches/v4_16/__init__.py` and `setup_shopfloor_rework.py`:
  - `execute()` creates:
    - Custom Fields via `create_custom_fields(..., ignore_validate=True)` matching Spec Sections 5.2–5.5:
      - `Company`: `custom_rework_expense_account` (Link `Account`, `insert_after: "custom_wip_consumption_account"`), `custom_rework_shortage_account` (Link `Account`, `insert_after: "custom_rework_expense_account"`).
      - `Work Order`: `custom_is_rework` (Check, default `0`), `custom_rework_scope` (Select `\nFinished Good\nIn-Process (WIP)`), `custom_rework_reason` (Select `\nCustomer / ECO Revision\nQuality Defect / Repair\nOperational Shortage / Missing Component`), `custom_non_conformance` (Link `Non Conformance`), `custom_parent_work_order` (Link `Work Order`), `custom_rework_source_warehouse` (Link `Warehouse`), `custom_rework_source_batch` (Link `Batch`).
      - `Work Order Item`: `custom_is_rework_base_item` (Check, default `0`), `custom_source_batch` (Link `Batch`).
      - `Stock Entry`: `custom_rework_work_order` (Link `Work Order`, `read_only: 1`).
    - Property Setter `Work Order-naming_series-options` = `"MFG-WO-.YYYY.-\nRWK-WO-.YYYY.-"`.
    - `Workstation` `"50-0000 Rework / Tamir İstasyonu"` and `Operation` `"REWORK"` (`workstation="50-0000 Rework / Tamir İstasyonu"`).
    - 3 `Stock Entry Type` records (`Rework Material Consumption`, `Rework Material Issue`, `Rework Manufacture`).
- Register `erpnextkta.patches.v4_16.setup_shopfloor_rework` in `erpnextkta/patches.txt`.
- Add the new Custom Fields and `Work Order-naming_series-options` Property Setter to `erpnextkta/fixtures/custom_field.json` and `erpnextkta/hooks.py` fixture filters.
- In `erpnextkta/overrides/company_wip_validation.py`, implement `validate_rework_accounts(doc, method=None)` (using `_is_valid_wip_account` helper pattern) and `get_validated_rework_expense_account(company: str | None, rework_reason: str | None = None) -> str` (throws `frappe.ValidationError` if unconfigured or invalid). Hook `validate_rework_accounts` in `hooks.py` alongside `validate_wip_consumption_account` under `Company.validate`.

- [ ] **Step 4: Run setup test + ruff checks**

Run:
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_setup_and_company`
`/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/patches/v4_16/setup_shopfloor_rework.py erpnextkta/overrides/company_wip_validation.py erpnextkta/kta_shopfloor/tests/test_rework_setup_and_company.py`
Expected: PASS (3 tests), ruff clean.

- [ ] **Step 5: Commit**

```bash
git add erpnextkta/patches/v4_16/__init__.py erpnextkta/patches/v4_16/setup_shopfloor_rework.py erpnextkta/patches.txt erpnextkta/fixtures/custom_field.json erpnextkta/hooks.py erpnextkta/overrides/company_wip_validation.py erpnextkta/kta_shopfloor/tests/test_rework_setup_and_company.py
git commit -m "feat(shopfloor): add rework schema, master data, and company account guards"
```

---

### Task 2: `KTAWorkOrder` Rework Validation, Stock Sufficiency & Parent WO Lifecycle

**Files:**
- Modify: `erpnextkta/overrides/work_order.py`
- Test: `erpnextkta/kta_shopfloor/tests/test_rework_work_order.py`

**Interfaces:**
- Consumes: `erpnextkta.overrides.company_wip_validation.get_validated_rework_expense_account`
- Produces:
  - `KTAWorkOrder.validate()` (rework Scope × Reason validation, NC `Open` guard on create/submit, source stock sufficiency check, parent WO validation)
  - `KTAWorkOrder.on_submit()` (re-verify source stock sufficiency for `Finished Good`)
  - `KTAWorkOrder.before_cancel()` (blocks cancelling parent WO while submitted linked Rework WOs exist)
  - `KTAWorkOrder.set_required_items(reset_only_qty=False)` (preserves manual/rework `required_items` when `custom_is_rework=1`)
  - `erpnextkta.overrides.work_order.get_open_linked_rework_work_orders(parent_work_order: str) -> list[str]`

- [ ] **Step 1: Write failing tests in `erpnextkta/kta_shopfloor/tests/test_rework_work_order.py`**

```python
def test_scope_reason_matrix_and_required_fields(self):
    # In-Process + Customer / ECO -> ValidationError
    # Finished Good + Operational Shortage -> ValidationError
    # Quality Defect without NC -> ValidationError; Operational Shortage without NC -> passes
    # Finished Good with custom_parent_work_order -> ValidationError

def test_non_conformance_must_be_open_on_create_and_submit_only(self):
    # Review Focus #2: Draft/submit with Resolved or Cancelled NC raises ValidationError.
    # After submit with Open NC, changing NC status to Resolved and saving/completing submitted WO succeeds.

def test_finished_good_requires_sufficient_source_warehouse_and_batch_stock(self):
    # Creating/submitting Finished Good Rework exceeding Bin or specified Batch qty raises ValidationError.
    # Selecting an alternative non-group company warehouse with stock succeeds.

def test_multiple_in_process_reworks_and_parent_cancel_block(self):
    # Linking 2 submitted In-Process Rework WOs to one active parent WO succeeds.
    # Attempting parent_wo.cancel() raises ValidationError until linked Rework WOs are cancelled.

def test_set_required_items_preserves_rework_rows_on_qty_update(self):
    # Submitting/rescaling a custom_is_rework=1 WO does not re-explode standard BOM rows.
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_work_order`
Expected: FAIL (`ValidationError` not raised / missing rework logic).

- [ ] **Step 3: Implement rework validation and lifecycle methods in `erpnextkta/overrides/work_order.py`**

- Enforce exact valid Scope × Reason pairs:
  - `"Finished Good"`: `{"Customer / ECO Revision", "Quality Defect / Repair"}`
  - `"In-Process (WIP)"`: `{"Quality Defect / Repair", "Operational Shortage / Missing Component"}`
- Enforce `custom_non_conformance`: mandatory when `custom_rework_reason == "Quality Defect / Repair"`; if `self.docstatus == 0` or `self._action == "submit"` and `custom_non_conformance` is set, require `frappe.db.get_value("Non Conformance", nc, "status") == "Open"`. Skip `Open` check on post-submit status updates when `custom_non_conformance` has not changed.
- Enforce `custom_parent_work_order`: mandatory when `In-Process (WIP)`, forbidden when `Finished Good`; parent must be submitted (`docstatus=1`), non-rework (`custom_is_rework=0`), and `status in ("Not Started", "In Process")`.
- Enforce `custom_rework_source_warehouse` stock sufficiency (plus `custom_rework_source_batch` balance via `erpnext.stock.doctype.batch.batch.get_batch_qty` when set) on `validate` (when `docstatus == 0` / `_action == "submit"`) and `on_submit`.
- Validate `get_validated_rework_expense_account(self.company, self.custom_rework_reason)` for `Quality Defect / Repair` and `Operational Shortage / Missing Component` so missing company account settings fail loudly at WO creation rather than mid-confirmation.
- Override `before_cancel()` for non-rework WOs to block cancellation if any submitted Rework WO (`docstatus = 1`, `custom_parent_work_order = self.name`) exists.
- Implement `set_required_items(self, reset_only_qty=False)` preserving `custom_is_rework=1` items, and export `get_open_linked_rework_work_orders(parent_work_order: str) -> list[str]`.

- [ ] **Step 4: Run tests + ruff checks**

Run:
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_work_order`
`/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/overrides/work_order.py erpnextkta/kta_shopfloor/tests/test_rework_work_order.py`
Expected: PASS (5 tests), ruff clean.

- [ ] **Step 5: Commit**

```bash
git add erpnextkta/overrides/work_order.py erpnextkta/kta_shopfloor/tests/test_rework_work_order.py
git commit -m "feat(shopfloor): enforce rework validation and parent WO lifecycle in KTAWorkOrder"
```

---

### Task 3: Rework Service & Whitelisted Shopfloor Hub API

**Files:**
- Create: `erpnextkta/kta_shopfloor/services/rework_service.py`
- Modify: `erpnextkta/kta_shopfloor/services/__init__.py`
- Modify: `erpnextkta/kta_shopfloor/api.py`
- Test: `erpnextkta/kta_shopfloor/tests/test_rework_service.py`

**Interfaces:**
- Consumes: `KTAWorkOrder` (`Task 2`), `setup_shopfloor_rework` master data (`REWORK` op / `50-0000` workstation)
- Produces:
  - `erpnextkta.kta_shopfloor.services.rework_service`:
    - `create_rework_work_order(rework_scope: str, rework_reason: str, qty: float, item_code: str | None = None, parent_work_order: str | None = None, non_conformance: str | None = None, source_warehouse: str | None = None, source_batch: str | None = None, fg_warehouse: str | None = None, operations: list[dict] | None = None, extra_items: list[dict] | None = None, planned_start_date: str | None = None, planned_end_date: str | None = None, company: str | None = None) -> dict`
    - `get_rework_source_stock(item_code: str, warehouse: str, batch_no: str | None = None) -> dict` (returns `actual_qty`, `batches: list[{batch_no, qty, expiry_date}]`)
    - `search_open_non_conformances(query: str = "") -> list[dict]`
    - `search_active_parent_work_orders(query: str = "", company: str | None = None) -> list[dict]`
    - `get_rework_defaults(item_code: str | None = None, company: str | None = None) -> dict`
  - Whitelisted `erpnextkta.kta_shopfloor.api` endpoints wrapping the above + `rework_filter: str = "all"` (`all` / `standard` / `rework`) and rework fields (`custom_is_rework`, `custom_rework_scope`, `custom_rework_reason`, `custom_non_conformance`, `custom_parent_work_order`) in `get_active_work_orders(...)` and `get_shopfloor_hub_context(...)`.

- [ ] **Step 1: Write failing tests in `erpnextkta/kta_shopfloor/tests/test_rework_service.py`**

```python
def test_create_finished_good_rework_wo_with_base_item_and_extra_items(self):
    # Creates draft RWK-WO-.YYYY.- with custom_is_rework=1, skip_transfer=1,
    # base row custom_is_rework_base_item=1 (source_warehouse='190-01'), extra row custom_is_rework_base_item=0,
    # default REWORK operation on '50-0000 Rework / Tamir İstasyonu' (15 min).

def test_create_labor_only_rework_wo_in_both_scopes(self):
    # Passing extra_items=[] succeeds for both Finished Good (keeps base item only) and In-Process (empty required_items).

def test_lookups_return_only_open_ncs_and_active_standard_parent_wos(self):
    # search_open_non_conformances excludes Resolved/Cancelled;
    # search_active_parent_work_orders excludes custom_is_rework=1 and Completed/Cancelled WOs.

def test_get_active_work_orders_rework_filter_and_fields(self):
    # rework_filter='standard' excludes RWK-WO; rework_filter='rework' excludes MFG-WO; response carries rework fields.
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_service`
Expected: FAIL (`ModuleNotFoundError: No module named 'erpnextkta.kta_shopfloor.services.rework_service'`).

- [ ] **Step 3: Implement `rework_service.py` and expose endpoints in `api.py`**

- Enforce `frappe.has_permission("Work Order", "create")` / `"read"` in service/API entrypoints.
- Set `naming_series = "RWK-WO-.YYYY.-"`, `custom_is_rework = 1`, `skip_transfer = 1`, `bom_no = _resolve_default_bom(item_code)`.
- Default `source_warehouse = "190-01 ÜRÜN - KTA"` (resolved by prefix/company if named differently) and `fg_warehouse` via `_resolve_default_warehouse(..., "170-1")`, overridable by caller.
- Default `operations` to `[{"operation": "REWORK", "workstation": "50-0000 Rework / Tamir İstasyonu", "time_in_mins": 15}]` when omitted; support adding active BOM operations (e.g. `OP10`).
- Expose `get_open_linked_rework_work_orders(parent_wo)` flag (`open_linked_rework_wos`) in `get_active_work_orders` / hub context so UI can warn non-blockingly before parent WO completion.

- [ ] **Step 4: Run tests + ruff checks**

Run:
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_service`
`/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/kta_shopfloor/services/rework_service.py erpnextkta/kta_shopfloor/services/__init__.py erpnextkta/kta_shopfloor/api.py erpnextkta/kta_shopfloor/tests/test_rework_service.py`
Expected: PASS (4 tests), ruff clean.

- [ ] **Step 5: Commit**

```bash
git add erpnextkta/kta_shopfloor/services/rework_service.py erpnextkta/kta_shopfloor/services/__init__.py erpnextkta/kta_shopfloor/api.py erpnextkta/kta_shopfloor/tests/test_rework_service.py
git commit -m "feat(shopfloor): add rework_service and whitelisted Hub APIs"
```

---

### Task 4: Rework Backflush, Confirmation, Multi-Op 7/A Accounting & CORS Reversal

**Files:**
- Modify: `erpnextkta/kta_shopfloor/services/backflush_service.py`
- Modify: `erpnextkta/kta_shopfloor/services/confirmation_service.py`
- Modify: `erpnextkta/kta_shopfloor/services/reversal_service.py`
- Test: `erpnextkta/kta_shopfloor/tests/test_rework_accounting_and_backflush.py`

**Interfaces:**
- Consumes: `get_validated_rework_expense_account` (`Task 1`), `get_open_linked_rework_work_orders` (`Task 2`), `create_rework_work_order` (`Task 3`)
- Produces:
  - `BackflushService.create_rework_issue_entry(work_order, operation: str, yield_qty: float, is_final: bool = False, confirmation_name: str | None = None, target_op_qty: float | None = None) -> str | None`
  - `BackflushService` partition of rework `required_items` across **all** operations (`idx = 1, 2, ...`):
    - `Customer / ECO`: base FG + extra items -> `"Rework Material Consumption"` (`151.01.002 WIP`)
    - `Quality Defect / Repair`: base FG -> `"Rework Material Consumption"` (`151.01.002 WIP`), extra items -> `"Rework Material Issue"` (`custom_rework_expense_account`)
    - `Operational Shortage / Missing Component`: extra items -> `"Rework Material Issue"` (`custom_rework_shortage_account` or `custom_rework_expense_account`)
  - Hybrid batch allocation (`custom_source_batch` / `wo.custom_rework_source_batch` explicit lock OR ERPNext FIFO `Serial and Batch Bundle`) on `Finished Good` base FG consumption.
  - Scope-gated `"Rework Manufacture"` FG receipt (`custom_is_rework=1` requires `custom_rework_scope == "Finished Good"`; `"In-Process (WIP)"` always skips `create_finished_goods_entry()` even if BOM final op is added, while updating `Work Order Operation` & `Work Order.produced_qty` so status hits `Completed`).
  - `ConfirmationService.confirm_operation()` returns `warnings: list[str]` (non-blocking warning when confirming final op on standard parent WO with open linked Rework WOs).
  - `ReversalService` rolls back `Work Order Item.consumed_qty` for cancelled `Rework Material Issue` (`custom_rework_work_order == wo_name`) alongside consumption/manufacture entries.

- [ ] **Step 1: Write failing tests in `erpnextkta/kta_shopfloor/tests/test_rework_accounting_and_backflush.py`**

```python
def test_finished_good_customer_eco_fifo_and_wip_zero_balance(self):
    # Consumes oldest FIFO batch from 190-01 + extra component into 151.01.002 via 'Rework Material Consumption',
    # creates new batch into 170-1 via 'Rework Manufacture', leaves WO WIP balance at 0.00.

def test_finished_good_quality_defect_explicit_batch_splits_wip_and_expense(self):
    # Consumes specified batch into WIP; extra component posts to 710/730 via 'Rework Material Issue' (work_order=None, custom_rework_work_order=wo.name);
    # Rework Manufacture transfers only base FG cost to 152.01.

def test_multi_op_issue_and_in_process_bom_final_op_no_fg(self):
    # Review Focus #4:
    # 1) Finished Good Quality Defect with Op1=REWORK (extra part A) + Op2=Test (extra part B): confirming Op1 uses Rework Material Issue (0 WIP leak).
    # 2) In-Process (WIP) Rework with BOM final op added executes zero Rework Manufacture, produces zero Batch, and marks Rework WO 'Completed'.

def test_in_process_operational_shortage_account_and_labor_only_zero_se(self):
    # Operational Shortage posts to custom_rework_shortage_account (and falls back when empty).
    # Labor-only In-Process confirmation produces 0 Stock Entries and closes WO Completed.

def test_custom_stock_entry_types_preserved_on_submit(self):
    # Review Focus #3: DB rows for submitted Stock Entries keep exact stock_entry_type strings.

def test_cors_reversal_rolls_back_rework_issue_and_consumed_qty(self):
    # Review Focus #1: cancelling confirmation cancels Rework Material Issue (work_order=None) and restores consumed_qty=0 & WO status.

def test_parent_wo_completion_emits_non_blocking_warning_with_open_rework(self):
    # Final confirmation on parent WO succeeds (200 OK) with warning in response when open In-Process Rework exists.
```

- [ ] **Step 2: Run test to verify it fails**

Run: `bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_accounting_and_backflush`
Expected: FAIL.

- [ ] **Step 3: Implement rework backflush, confirmation, and CORS reversal updates**

- Refactor `backflush_service.py`:
  - Add helper `_partition_rework_materials(wo, raw_materials)` to split `consumption_items` vs `issue_items` on **any** operation (`idx = 1, 2, ...`).
  - Handle FIFO vs explicit `custom_source_batch` (`Serial and Batch Bundle` / `batch_no`) on `base_item` rows.
  - Set `stock_entry_type` `"Rework Material Consumption"`, `"Rework Material Issue"`, `"Rework Manufacture"` **without** calling `se.set_stock_entry_type()` when `cint(wo.get("custom_is_rework")) == 1`.
  - In `create_rework_issue_entry(...)`: populate `work_order = None`, `custom_rework_work_order = wo.name`, `custom_confirmation = confirmation_name`, `expense_account = get_validated_rework_expense_account(wo.company, wo.custom_rework_reason)`, submit SE, and increment matched `Work Order Item.consumed_qty` via `frappe.db.set_value` so partial confirmations never double-issue.
- In `confirmation_service.py`:
  - Gate `create_finished_goods_entry()` on `not (cint(wo.get("custom_is_rework")) == 1 and wo.get("custom_rework_scope") == "In-Process (WIP)")`.
  - Ensure `_trigger_backflush` triggers `create_rework_issue_entry` for **both** milestone and non-milestone operations when applicable, and appends `"Rework Material Issue"` to returned `stock_entries`.
  - When confirming milestone on a non-rework WO with `get_open_linked_rework_work_orders(wo.name)`, emit a non-blocking warning in `confirm_operation` return dict and `frappe.msgprint(..., indicator="orange")`.
- In `reversal_service.py`:
  - Ensure cancelling `Rework Material Issue` (`custom_rework_work_order == wo_name`, `work_order is None`) also rolls back `Work Order Item.consumed_qty` cleanly inside `_cancel_linked_stock_entries` / `_rollback_work_order_progress`.

- [ ] **Step 4: Run rework accounting tests + existing shopfloor regression tests + ruff checks**

Run:
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_accounting_and_backflush`
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_backflush_service`
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_confirmation_service`
`/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/kta_shopfloor/services/backflush_service.py erpnextkta/kta_shopfloor/services/confirmation_service.py erpnextkta/kta_shopfloor/services/reversal_service.py erpnextkta/kta_shopfloor/tests/test_rework_accounting_and_backflush.py`
Expected: All PASS, ruff clean.

- [ ] **Step 5: Commit**

```bash
git add erpnextkta/kta_shopfloor/services/backflush_service.py erpnextkta/kta_shopfloor/services/confirmation_service.py erpnextkta/kta_shopfloor/services/reversal_service.py erpnextkta/kta_shopfloor/tests/test_rework_accounting_and_backflush.py
git commit -m "feat(shopfloor): implement 4-scenario rework backflush, 7A accounting, and CORS reversal"
```

---

### Task 5: MRP, Capacity Planning, Supply Reports & WIP Valuation Integration

**Files:**
- Modify: `erpnextkta/kta_mrp/report/capacity_planning_report/capacity_planning_report.py`
- Modify: `erpnextkta/kta_mrp/report/capacity_planning_report/capacity_planning_report.js`
- Modify: `erpnextkta/kta_mrp/report/material_requirement/material_requirement.py`
- Modify: `erpnextkta/kta_mrp/report/work_order_planning/work_order_planning.py`
- Modify: `erpnextkta/kta_mrp/report/work_order_planning/work_order_planning.js`
- Modify: `erpnextkta/kta_mrp/report/production_start_week/production_start_week.py`
- Modify: `erpnextkta/kta_mrp/report/production_pipeline_analysis/production_pipeline_analysis.py`
- Modify: `erpnextkta/kta_mrp/report/periodic_sales_orders/periodic_sales_orders.py`
- Modify: `erpnextkta/kta_shopfloor/services/wip_valuation_service.py`
- Test: `erpnextkta/kta_mrp/tests/test_mrp_rework.py`
- Test: `erpnextkta/kta_shopfloor/tests/test_wip_valuation_rework.py`

**Interfaces:**
- Consumes: `Work Order.custom_is_rework`, `custom_rework_scope`, `custom_rework_reason`, `custom_parent_work_order`, `Stock Entry.custom_rework_work_order`
- Produces:
  - Consistent SQL/ORM filter across MRP & supply reports: always exclude `COALESCE(custom_is_rework, 0) = 1 AND custom_rework_scope = 'In-Process (WIP)'`; optional `filters["rework_filter"]` in `("All", "Standard", "Rework")` (with `.js` filter definitions where missing).
  - `material_requirement.py` calls `capacity_execute({**filters, "rework_filter": "Standard"})`.
  - `wip_valuation_service.py` adds `rework_filter`, returns `is_rework`, `rework_scope`, `rework_reason`, `parent_work_order`, and `rework_issue_cost` columns/rows.

- [ ] **Step 1: Write failing tests in `erpnextkta/kta_mrp/tests/test_mrp_rework.py` and `erpnextkta/kta_shopfloor/tests/test_wip_valuation_rework.py`**

```python
# test_mrp_rework.py
def test_capacity_planning_includes_finished_good_and_excludes_in_process_rework(self):
    # Assert Finished Good RWK-WO pending qty appears under All/Rework, omitted under Standard.
    # Assert In-Process (WIP) RWK-WO is NEVER included under All, Standard, or Rework.

def test_material_requirement_excludes_rework_wo_from_wo_plan_deduction(self):
    # Review Focus #5: With concurrent Sales Order MR (100 qty) and Finished Good RWK-WO (100 qty),
    # material_requirement.py keeps full BOM demand for the 100 SO qty (does NOT subtract rework WO)
    # and does NOT explode full BOM for an isolated rework WO, while extra items' reserved_qty_for_production is deducted from available stock.

def test_supply_and_pipeline_reports_respect_rework_scope_and_filter(self):
    # Verify work_order_planning, production_start_week, production_pipeline_analysis, periodic_sales_orders exclude In-Process WOs.

# test_wip_valuation_rework.py
def test_wip_valuation_exposes_rework_badges_parent_wo_and_issue_expense(self):
    # Assert Finished Good & In-Process RWK-WOs appear with metadata, rework_filter works, and Rework Material Issue expense is surfaced.
```

- [ ] **Step 2: Run tests to verify they fail**

Run:
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_mrp.tests.test_mrp_rework`
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_wip_valuation_rework`
Expected: FAIL.

- [ ] **Step 3: Implement MRP report filters and WIP valuation rework visibility**

- Extract a small shared filter helper in `erpnextkta/kta_mrp/report/report_utils.py` (`build_rework_wo_sql_condition(rework_filter: str | None = None, alias: str = "") -> tuple[str, dict]`) so none of the 5 SQL reports duplicate the `In-Process (WIP)` exclusion + `Standard/Rework` logic.
- Update `work_order_planning.py` (ORM filters) and `capacity_planning_report.py`, `production_start_week.py`, `production_pipeline_analysis.py`, `periodic_sales_orders.py` using the helper.
- Update `capacity_planning_report.js` & `work_order_planning.js` with `"rework_filter"` (`Select`: `\nAll\nStandard\nRework`).
- Update `material_requirement.py` line 22 to invoke `capacity_execute({**filters, "rework_filter": "Standard"})`.
- Update `wip_valuation_service.py` to support `rework_filter` and display rework metadata + linked `Rework Material Issue` expense totals cleanly without breaking existing WIP reconciliation math.

- [ ] **Step 4: Run tests + ruff checks**

Run:
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_mrp.tests.test_mrp_rework`
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_wip_valuation_rework`
`bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_mrp.tests.test_mrp_analysis`
`/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/kta_mrp/ erpnextkta/kta_shopfloor/services/wip_valuation_service.py erpnextkta/kta_shopfloor/tests/test_wip_valuation_rework.py`
Expected: All PASS, ruff clean.

- [ ] **Step 5: Commit**

```bash
git add erpnextkta/kta_mrp/ erpnextkta/kta_shopfloor/services/wip_valuation_service.py erpnextkta/kta_shopfloor/tests/test_wip_valuation_rework.py
git commit -m "feat(mrp): exclude WIP rework from capacity/BOM deduction and add rework report filters"
```

---

### Task 6: Shopfloor Hub Vue 3 UI

**Files:**
- Create: `erpnextkta/public/shopfloor-hub/components/CreateReworkWorkOrderModal.vue`
- Modify: `erpnextkta/public/shopfloor-hub/types.ts`
- Modify: `erpnextkta/public/shopfloor-hub/App.vue`
- Modify: `erpnextkta/public/shopfloor-hub/components/WorkOrderSidebar.vue`
- Modify: `erpnextkta/public/shopfloor-hub/components/WorkOrderReleasePanel.vue`
- Modify: `erpnextkta/public/shopfloor-hub/components/ConfirmationPanel.vue`
- Modify: `erpnextkta/public/shopfloor-hub/components/reports/WipValuationFilters.vue`
- Modify: `erpnextkta/public/shopfloor-hub/components/reports/WipValuationTreeTable.vue`
- Modify: `erpnextkta/public/shopfloor-hub/components/reports/WipValuationFlatTable.vue`

**Interfaces:**
- Consumes: Whitelisted APIs from Task 3 (`create_rework_work_order`, `get_rework_source_stock`, `search_open_non_conformances`, `search_active_parent_work_orders`, `get_rework_defaults`, `get_active_work_orders(..., rework_filter)`), `confirm_operation` `warnings` from Task 4.
- Produces: Shopfloor Hub **"Yeni Rework İş Emri"** flow, `REWORK` badges & `Tümü / Standart / Rework` filters across Work Orders, Release Panel, and WIP Valuation Report, `In-Process (WIP)` confirmation notice, and parent WO non-blocking completion warning display.

- [ ] **Step 1: Extend TypeScript interfaces in `erpnextkta/public/shopfloor-hub/types.ts`**

Add `ReworkScope` (`'Finished Good' | 'In-Process (WIP)'`), `ReworkReason` (`'Customer / ECO Revision' | 'Quality Defect / Repair' | 'Operational Shortage / Missing Component'`), `CreateReworkWorkOrderPayload`, `ReworkFilter` (`'all' | 'standard' | 'rework'`), and optional rework metadata fields (`custom_is_rework`, `custom_rework_scope`, `custom_rework_reason`, `custom_non_conformance`, `custom_parent_work_order`, `open_linked_rework_wos`) on WorkOrder & WipValuation types.

- [ ] **Step 2: Create `CreateReworkWorkOrderModal.vue` and wire separate button in `App.vue`**

- In `App.vue` / header toolbar: add separate **"Yeni Rework İş Emri"** button next to **"Yeni İş Emri"**; pass `@created="handleWorkOrderCreated"`.
- In `CreateReworkWorkOrderModal.vue` (define `const __ = (...args: any[]) => (window as any).__(...args);` inside `<script setup lang="ts">`):
  - Scope toggle (`Stoklaşmış Mamul` / `Yarımamul (WIP) İçi`) dynamically updates allowed `Revizyon Nedeni` options (`Finished Good` -> `Customer / ECO Revision` | `Quality Defect / Repair`; `In-Process (WIP)` -> `Quality Defect / Repair` | `Operational Shortage / Missing Component`).
  - `Uygunsuzluk (NC)` autocomplete querying `search_open_non_conformances` (`Open` only); marked required only when `Quality Defect / Repair` is selected.
  - `Finished Good` section: Item search, Qty, editable Source Warehouse (default `190-01`) with live available stock & optional Batch dropdown (`get_rework_source_stock`), Target Warehouse (`170-1`).
  - `In-Process (WIP)` section: Active Parent WO search (`search_active_parent_work_orders`), Qty, info note that no FG stock entry will be created.
  - Operations table: pre-filled with `REWORK` (`50-0000 Rework / Tamir İstasyonu` / `15 dk`, editable) plus selector to add BOM operations (e.g. `OP10`).
  - Optional `extra_items` grid (`+ Hammadde Ekle`, empty allowed for labor-only rework).

- [ ] **Step 3: Update `WorkOrderSidebar.vue`, `WorkOrderReleasePanel.vue`, `ConfirmationPanel.vue`, and WIP Valuation components**

- Add `Tümü / Standart / Rework` segmented filter and `REWORK` + scope/reason badge in `WorkOrderSidebar.vue`, `WorkOrderReleasePanel.vue`, `WipValuationFilters.vue`, `WipValuationTreeTable.vue`, `WipValuationFlatTable.vue`.
- In `ConfirmationPanel.vue`: when selected WO has `custom_is_rework && custom_rework_scope === 'In-Process (WIP)'`, render **"Yarımamul Rework: Yalnızca ek tüketim / işçilik kaydedilir, mamul stok girişi yapılmaz."** instead of the FG receipt milestone message; when `open_linked_rework_wos?.length`, show non-blocking orange warning banner on final confirmation and surface `res.warnings`.

- [ ] **Step 4: Run production build & TypeScript check**

Run:
`bench build --app erpnextkta --production`
Expected: Vite/esbuild bundle completes with 0 errors.

- [ ] **Step 5: Commit**

```bash
git add erpnextkta/public/shopfloor-hub/
git commit -m "feat(frontend): add rework work order modal, badges, filters, and WIP UI guards"
```

---

### Task 7: Portal Documentation, Developer Guide, Translations & Final Quality Gate

**Files:**
- Modify: `erpnextkta/www/docs/shopfloor-hub.html`
- Modify: `docs/kta_shopfloor_hub_kilavuzu.md`
- Modify: `translations/tr.csv`
- Modify: `translations/en.csv`
- Modify: `translations/de.csv`

**Interfaces:**
- Consumes: All UI labels, workflows, Custom Fields, `Stock Entry Type`s, and 4 Scope × Reason accounting paths from Tasks 1–6.
- Produces: Synchronized portal documentation (`/docs/shopfloor-hub`), developer guide, multi-lingual CSV translations, and verified green build/test/lint state.

- [ ] **Step 1: Update `erpnextkta/www/docs/shopfloor-hub.html` and `docs/kta_shopfloor_hub_kilavuzu.md`**

Document in detail:
- The 4 Rework Scope × Reason scenarios (including `In-Process × Operational Shortage / Missing Component` and why `Customer / ECO` applies only to `Finished Good`),
- Mandatory `Open` NC rule (vs optional NC for `Customer / ECO` & `Operational Shortage`),
- Standard `50-0000 Rework / Tamir İstasyonu` & `REWORK` operation (`15 dk`), labor-only rework, optional alternative source warehouse + FIFO/batch stock check,
- The 3 new `Stock Entry Type`s (`Rework Material Consumption`, `Rework Material Issue`, `Rework Manufacture`) + existing `Scrap for Manufacturing` usage for unrecoverable scrap,
- Parent WO cancel block & non-blocking completion warning, and Shopfloor/MRP report filters (`Standard / Rework`).

- [ ] **Step 2: Update `translations/{tr,en,de}.csv`**

Add Title Case translations for all new Vue UI strings, backend `_()` error/warning messages, and custom field labels (`Finished Good`, `In-Process (WIP)`, `Customer / ECO Revision`, `Quality Defect / Repair`, `Operational Shortage / Missing Component`, `Rework Material Consumption`, `Rework Material Issue`, `Rework Manufacture`).

- [ ] **Step 3: Run full Final Quality Gate**

Run:
```bash
bench build --app erpnextkta --production
/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/overrides/ erpnextkta/patches/v4_16/ erpnextkta/kta_shopfloor/ erpnextkta/kta_mrp/
/home/frappe/frappe-bench/env/bin/ruff format --check erpnextkta/overrides/ erpnextkta/patches/v4_16/ erpnextkta/kta_shopfloor/ erpnextkta/kta_mrp/
bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_setup_and_company
bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_work_order
bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_service
bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_rework_accounting_and_backflush
bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_shopfloor.tests.test_wip_valuation_rework
bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.kta_mrp.tests.test_mrp_rework
bench restart
bench --site old.kta-endustri.com.tr clear-cache
```
Expected: Production build clean, ruff check/format clean, all 6 rework test modules pass with 0 failures/skips, services restarted and cache cleared.

- [ ] **Step 4: Commit**

```bash
git add erpnextkta/www/docs/shopfloor-hub.html docs/kta_shopfloor_hub_kilavuzu.md translations/tr.csv translations/en.csv translations/de.csv
git commit -m "docs(shopfloor): document rework module and add tr/en/de translations"
```
