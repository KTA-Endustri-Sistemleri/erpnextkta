# Shopfloor Hub Work Order Lifecycle (Cancel / Delete) & DocType RBAC Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add role-based Draft Delete, Released Cancel, Released Cancel & Delete, and Cancelled Delete flows for both Standard and Rework Work Orders in Shopfloor Hub, while gating all Work Order lifecycle actions on ERPNext's `Work Order` DocType permissions.

**Architecture:** Centralized backend permission & lifecycle inspection in `work_order_service.py` + `api.py` (exposed via `get_work_order_permissions`, `get_shopfloor_hub_context`, `cancel_work_order`, `delete_work_order`, `cancel_and_delete_work_order`, and `get_active_work_orders(status="Cancelled")`), paired with decomposed Vue 3 components in `erpnextkta/public/shopfloor-hub/` (`WorkOrderActionCard.vue`, `WorkOrderLifecycleConfirmModal.vue`, sidebar Cancelled tab, and deep-linking to `ConfirmationsManagementPanel.vue`).

**Tech Stack:** Python / Frappe v15 / ERPNext v15, Vue 3 + TypeScript, `ruff`, `bench build --app erpnextkta --production`.

**Spec:** `docs/superpowers/specs/2026-12-17-shopfloor-work-order-lifecycle-rbac-design.md`

---

## Global Constraints
- Coordinator never edits `erpnextkta/**` directly; dispatch `kta-shopfloor`, `frontend-public`, and `docs-i18n` strictly within their `owned_paths`.
- Every `.vue` file must remain strictly `<= 500` lines and define `const __ = (...args: any[]) => (window as any).__(...args);`.
- Never hardcode role lists for Work Order actions; rely strictly on `Work Order` DocType permissions.
- All user-facing strings use complete sentences and Title Case for buttons/headers, with `tr.csv`/`en.csv`/`de.csv` and `erpnextkta/www/docs/shopfloor-hub.html` synced.

---

### Task 1: Backend Lifecycle & Permission Service + API + Tests (`kta-shopfloor`)
- [ ] **Files:** `erpnextkta/kta_shopfloor/services/work_order_service.py`, `erpnextkta/kta_shopfloor/api.py`, `erpnextkta/kta_shopfloor/tests/test_work_order_service.py`, `erpnextkta/kta_shopfloor/tests/test_api.py`, `erpnextkta/kta_shopfloor/tests/test_rework_service.py`
- [ ] Implement `get_work_order_doctype_permissions`, `get_work_order_doc_permissions`, `create_draft_work_order` create check, `_inspect_work_order_lifecycle` / `get_work_order_lifecycle_state` (Confirmations, Stock Entries via `work_order` or `custom_rework_work_order`, `Calisma Karti` via `custom_work_order`/`is_karti`, linked Rework WOs, `Journal Entry Account`, touched vs untouched `Job Card`s, unused vs used `Batch` including `{base}0001` split batches and `Serial No`), `cancel_work_order_service`, `delete_work_order_service`, and `cancel_and_delete_work_order_service`.
- [ ] Expose `get_work_order_permissions`, `cancel_work_order`, `delete_work_order`, `cancel_and_delete_work_order` in `api.py`; enrich `get_shopfloor_hub_context` with `permissions` & `lifecycle`; add `status="Cancelled"` support in `get_active_work_orders`.
- [ ] Run targeted tests and `ruff check` / `ruff format --check`.

### Task 2: Frontend Shopfloor Hub Lifecycle & RBAC UI (`frontend-public`)
- [ ] **Files:** `types.ts`, `App.vue`, `WorkOrderSidebar.vue`, `WorkOrderSidebarCard.vue`, `WorkOrderReleasePanel.vue`, `release/WorkOrderActionCard.vue`, `release/WorkOrderLifecycleConfirmModal.vue`, `release/WorkOrderReleaseSummary.vue`, `release/WorkOrderMaterialMatrix.vue`, `ConfirmationsManagementPanel.vue`
- [ ] Gate Create (`canCreate`), Write (`canWrite`), Submit (`canSubmit`), Cancel (`canCancel`), and Delete (`canDelete`) controls on backend `Work Order` permissions.
- [ ] Add Draft Delete, Released Cancel, Released Cancel & Delete, Cancelled Delete, blocker banners with "Teyitlere Git" navigation, confirmation modal, and sidebar `İptal` tab.
- [ ] Ensure every `.vue` file is `< 500` lines, dark/light themed, and 320px responsive.

### Task 3: Documentation & Translations Sync (`docs-i18n`)
- [ ] **Files:** `erpnextkta/www/docs/shopfloor-hub.html`, `docs/kta_shopfloor_hub_kilavuzu.md`, `erpnextkta/translations/tr.csv`, `erpnextkta/translations/en.csv`, `erpnextkta/translations/de.csv`
- [ ] Document lifecycle actions, role-based access, audit-trail guards, and sync all new strings.

### Task 4: Coordinator Final Quality Gate
- [ ] `bench build --app erpnextkta --production`
- [ ] Verify `< 500` lines on all modified/created `.vue` files
- [ ] `ruff check` & `ruff format --check` on modified Python files
- [ ] `bench --site old.kta-endustri.com.tr run-tests` on `test_work_order_service`, `test_api`, `test_rework_service`
- [ ] `bench restart` & `bench --site old.kta-endustri.com.tr clear-cache`
