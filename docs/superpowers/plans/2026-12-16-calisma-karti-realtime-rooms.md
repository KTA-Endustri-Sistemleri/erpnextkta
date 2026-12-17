# Çalışma Kartı Hedefli Realtime (Room) ve Yenileme Optimizasyonu Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate `Calisma Karti` realtime updates (`list-calisma-cards` and `view-calisma-karti`) from global broadcasts to Frappe v15 native 3-room targeting (`user`, `doctype`, `doc`), deliver visibility and refresh intervals via `boot.py`, remove double emits and UI skeleton flashes, fix quality/page permissions, and suppress production `console.log` output.

**Architecture:** `realtime.py` resolves active Employee users and emits per-commit coalesced events to `user:{target_user}` (`kta_calisma_karti:my_cards_changed`), `doctype:Calisma Karti` (`kta_calisma_karti:list_changed` when `include_list=True`), and `doc:Calisma Karti/{name}` (`kta_calisma_karti:doc_changed`). `boot.py` supplies `kta_can_view_all_cards`, `kta_my_employee`, and `kta_calisma_karti_refresh` to Desk clients, eliminating 403 settings fetches. Both Vue 3 SPAs subscribe to their role-appropriate rooms with route-aware lifecycle cleanup, Socket.IO `connect` re-subscription, silent in-place refresh with queued follow-up, clickable pending-update buttons, and `developer_mode`-gated `devLog`.

**Tech Stack:** Python 3.12, Frappe v15 (`frappe.publish_realtime`, `get_doctype_room`, `get_doc_room`, `frappe.db.after_commit` / `after_rollback`, `boot_session`), Vue 3 (`<script setup>`, TypeScript / ESM), `unittest` (`KTAUnitTestCase` / `KTABaseTestCase`), `ruff`, `bench build --app erpnextkta --production`.

**Spec:** `docs/superpowers/specs/2026-12-16-calisma-karti-realtime-rooms-design.md`

## Global Constraints

- **Subagent Folder Locks (`.agents/AGENTS.md`):** Top-level Coordinator MUST NOT directly edit files under `erpnextkta/**`, `frontend/**`, or `docs/**` (outside `docs/superpowers/**`). Dispatch each task to its designated specialist subagent (`kta-calisma-karti`, `erpnextkta-core`, `frontend-public`, `docs-i18n`) with `Workspace="inherit"`.
- **Native Frappe v15 Rooms Only:** Never patch Frappe core Socket.IO and never call `frappe.publish_realtime` without `user=` or `room=`.
- **Backward Compatibility & Live Data Safety:** Preserve `has_admin_roles()` visibility semantics; do not overwrite existing live DB values of `detay_yenileme_araligi_sn` (only update DocType JSON default from `10` to `3`).
- **Console Policy:** Keep `console.error(...)` inside genuine `catch` blocks; guard all `console.log` / `console.debug` in `list-calisma-cards` and `view-calisma-karti` behind `Boolean(window.frappe?.boot?.developer_mode)`.
- **Vue / i18n / CSS Rules:** Every Vue `<script setup>` keeps `const __ = (...args) => window.__(...args);`; full sentences only; Title Case labels; CSS must stay Frappe light/dark theme-compatible (`var(--...)`) and responsive down to `320px`; never grow `.vue` files past existing lines (extract composables).
- **Build, Lint & Cache Rules:** Never run raw yarn/npm builds — use `bench build --app erpnextkta --production`. Run `ruff check` and `ruff format --check` on all modified Python files. After backend edits on bench, run `bench restart` and `bench --site <site> clear-cache`.
- **Commit Rules:** Conventional Commits (`<type>(<scope>): <subject>`), every line strictly `<= 100` characters, zero commercial/confidential data.

## Review Focus

1. **Post-commit double emit bypasses pre-commit coalescing:** `cards.py:islem_yap`, `alt_operasyon.py` (`add`/`update`/`delete`), and `tasks.py` (`submit_draft_calisma_kartlari`, `auto_close_timed_out_cards`) commit before their explicit `publish_calisma_karti_changed` call; without `doc.flags.kta_defer_realtime = True`, `CalismaKarti.on_update` emits on commit and the API/task emits a second time after commit. *(Pinned in Task 1: `test_defer_realtime_flag_prevents_on_update_double_emit`.)*
2. **Disabled or email-fallback Employee→User resolution:** An Employee with a disabled `user_id` (`enabled == 0`) must NOT receive realtime events, while an Employee with empty `user_id` and an active `User` matching `company_email` or `personal_email` MUST receive `my_cards_changed`. *(Pinned in Task 1: `test_resolve_user_skips_disabled_and_falls_back_to_email`.)*
3. **Same-transaction coalescing & rollback safety:** Multiple calls for the same `docname` before commit must merge operator sets (e.g. `previous_operator` + `operator`), combine `include_list = a or b`, keep the latest `reason`, flush once on `after_commit`, and discard buffered events on `after_rollback` so failed transactions emit nothing. *(Pinned in Task 1: `test_per_commit_coalescing_unions_operators_and_clears_on_rollback`.)*
4. **Frappe Desk page cache & duplicate listener leaks:** Navigating away from `list-calisma-cards` hides the page without firing `onUnmounted`, and `useCalismaKarti.ts` previously called `bindDocRealtime` in both immediate `watch` and `onMounted`. Route-leave must unsubscribe (`doctype_unsubscribe` / `doc_unsubscribe`), route-return must re-subscribe + run one silent refresh, `connect` must re-subscribe rooms, and `bindDocRealtime` must be idempotent. *(Pinned in Tasks 4 & 5.)*
5. **Mid-flight update dropping & asymmetric self-echo window:** External realtime events arriving while `loading` or `silentRefreshing` is true must queue one silent follow-up refresh (`queuedSilentRefresh`) instead of returning early. On `view-calisma-karti`, events with `payload.triggered_by === frappe.session.user` within `2000ms` of `refreshAfter` are suppressed, whereas events from another user (e.g., QC approval) inside the same `2000ms` window MUST trigger refresh. *(Pinned in Tasks 4 & 5.)*

---

## File Map & Ownership

| Task | Owning Subagent | Files |
|---|---|---|
| Task 1 | `kta-calisma-karti` | `realtime.py`, `calisma_karti.py`, `api_impl/cards.py`, `api_impl/alt_operasyon.py`, `api_impl/create.py`, `tasks.py`, `tests/test_realtime.py` |
| Task 2 | `kta-calisma-karti` | `kta_calisma_karti_settings.json`, `setup.py`, `list_calisma_cards.json`, `view_calisma_karti.json`, `tests/test_realtime.py` |
| Task 3 | `erpnextkta-core` | `erpnextkta/boot.py`, `erpnextkta/erpnextkta/tests/test_boot.py` |
| Task 4 | `frontend-public` | `public/list-calisma-cards/devLog.js`, `public/list-calisma-cards/useListRealtime.js`, `public/list-calisma-cards/App.vue` |
| Task 5 | `frontend-public` | `public/view-calisma-karti/utils/devLog.ts`, `public/view-calisma-karti/composables/useCalismaKarti.ts`, `public/view-calisma-karti/App.vue` |
| Task 6 | `docs-i18n` | `www/docs/calisma-karti-ayarlar.html`, `docs/kta_calisma_karti_ayarlar_rehberi.md`, `translations/{tr,en,de}.csv` |

---

### Task 1: Targeted 3-Room Realtime Publisher, Per-Commit Coalescing & Double-Emit Deduplication

**Owning Subagent:** `kta-calisma-karti`

**Files:**
- Modify: `erpnextkta/kta_calisma_karti/realtime.py`
- Modify: `erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.py`
- Modify: `erpnextkta/kta_calisma_karti/api_impl/cards.py`
- Modify: `erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py`
- Modify: `erpnextkta/kta_calisma_karti/api_impl/create.py`
- Modify: `erpnextkta/tasks.py`
- Create: `erpnextkta/kta_calisma_karti/tests/test_realtime.py`

**Interfaces:**
- Consumes: `frappe.publish_realtime`, `frappe.realtime.get_doctype_room`, `frappe.realtime.get_doc_room`, `frappe.db.after_commit`, `frappe.db.after_rollback`.
- Produces:
  - `publish_calisma_karti_changed(docname: str, reason: str = "updated", operator: str | None = None, previous_operator: str | None = None, include_list: bool = True) -> None`
  - Emitted events & rooms:
    - `kta_calisma_karti:my_cards_changed` → `user=target_user`
    - `kta_calisma_karti:list_changed` → `room=get_doctype_room("Calisma Karti")` (only if `include_list=True`)
    - `kta_calisma_karti:doc_changed` → `room=get_doc_room("Calisma Karti", docname)`
  - Payload dict: `{"name": docname, "reason": reason, "operator": operator, "triggered_by": triggered_by}`
  - `CalismaKarti` document flags: `doc.flags.kta_defer_realtime` (`bool`), `doc.flags.kta_skip_list_realtime` (`bool`).

- [ ] **Step 1: Write failing unit tests in `erpnextkta/kta_calisma_karti/tests/test_realtime.py`**

Create `TestCalismaKartiRealtime(KTAUnitTestCase)` with mocked `frappe.publish_realtime`, `frappe.db`, and commit/rollback hooks covering:
1. `test_publishes_to_three_targeted_rooms_never_global`: asserts 3 `publish_realtime` calls (`my_cards_changed` with `user="op1@kta.com"`, `list_changed` with `room=get_doctype_room("Calisma Karti")`, `doc_changed` with `room=get_doc_room("Calisma Karti", "CK-001")`), payload contains `name`, `reason`, `operator`, `triggered_by`, and zero calls have both `room is None and user is None`.
2. `test_include_list_false_skips_doctype_room`: asserts `list_changed` is NOT emitted while `my_cards_changed` and `doc_changed` ARE emitted.
3. `test_operator_transfer_notifies_both_operators`: with `operator="EMP-2", previous_operator="EMP-1"`, asserts `my_cards_changed` is emitted separately to both `user="op1@kta.com"` and `user="op2@kta.com"`.
4. `test_resolve_user_skips_disabled_and_falls_back_to_email`: asserts disabled `user_id` (`enabled=0`) is skipped and empty `user_id` resolves active `User` via `company_email` or `personal_email`.
5. `test_per_commit_coalescing_unions_operators_and_clears_on_rollback`: two calls for `"CK-001"` before commit (`include_list=False, operator="EMP-1"` then `include_list=True, operator="EMP-2", reason="islem_yap:Baslat"`) flush once with both users notified, `list_changed` emitted once, `doc_changed` emitted once with `reason="islem_yap:Baslat"`; a second transaction that rolls back emits zero calls on the next commit.
6. `test_transport_error_is_logged_and_never_raises`: `frappe.publish_realtime` raising `RuntimeError` calls `frappe.log_error` and does not propagate.
7. `test_defer_realtime_flag_prevents_on_update_double_emit`: `CalismaKarti.on_update` with `doc.flags.kta_defer_realtime = True` does not call `publish_calisma_karti_changed`; without the flag, `on_update` passes `previous_operator` from `get_doc_before_save()` and `include_list = not bool(doc.flags.kta_skip_list_realtime)`.

- [ ] **Step 2: Run tests to verify failure**

Run (bench): `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_realtime`
Expected: FAIL (`TypeError` on unexpected keyword arguments `operator`/`previous_operator`/`include_list` and global event assertion failure).

- [ ] **Step 3: Implement targeted 3-room publisher and per-commit coalescing in `erpnextkta/kta_calisma_karti/realtime.py`**

Implement:
- `_resolve_user_for_employee(employee: str | None) -> str | None`: reads `Employee` fields (`user_id`, `company_email`, `personal_email`) defensively; returns the first active `User` (`enabled == 1`), else `None`.
- `_get_buffer() -> dict[str, dict]`: stores per-transaction map on `frappe.local._kta_ck_realtime_buffer`.
- `_flush_buffered_realtime() -> None` and `_clear_buffered_realtime() -> None`: registered once per non-empty buffer via `frappe.db.after_commit.add(...)` and `frappe.db.after_rollback.add(...)`.
- `_emit_now(docname: str, entry: dict) -> None`: emits each target inside individual safe `try/except` calling `frappe.log_error`:
  1. For each unique resolved active user in `entry["operators"]`: `frappe.publish_realtime("kta_calisma_karti:my_cards_changed", payload, user=target_user)`
  2. If `entry["include_list"]`: `frappe.publish_realtime("kta_calisma_karti:list_changed", payload, room=get_doctype_room("Calisma Karti"))`
  3. Always: `frappe.publish_realtime("kta_calisma_karti:doc_changed", payload, room=get_doc_room("Calisma Karti", docname))`
- `publish_calisma_karti_changed(docname: str, reason: str = "updated", operator: str | None = None, previous_operator: str | None = None, include_list: bool = True) -> None`: resolves `operator` from `Calisma Karti` DB if omitted, merges into `_get_buffer()[docname]` (unioning non-empty operators, `include_list |= bool(include_list)`, updating `reason`, `operator`, `triggered_by = frappe.session.user`), and registers commit/rollback callbacks if newly armed. (If `frappe.db` lacks `after_commit`, fall back cleanly to immediate `_emit_now`.)

- [ ] **Step 4: Wire flags & eliminate double emits across controller, APIs, and scheduler tasks**

- `erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.py`:
  - In `CalismaKarti.on_update`: skip publish when `getattr(self.flags, "kta_defer_realtime", False)` is truthy; otherwise read `before = self.get_doc_before_save()`, `prev_op = getattr(before, "operator", None) if before else None`, `include_list = not bool(getattr(self.flags, "kta_skip_list_realtime", False))`, and call `publish_calisma_karti_changed(self.name, reason="doc:on_update", operator=self.operator, previous_operator=prev_op, include_list=include_list)`.
  - In `CalismaKarti.on_cancel`: pass `operator=self.operator` to `publish_calisma_karti_changed`.
- `erpnextkta/kta_calisma_karti/api_impl/cards.py`:
  - In `_auto_pause_other_active_cards`: set `eski_doc.flags.kta_defer_realtime = True` before `eski_doc.save(...)` and pass `operator=eski_doc.operator` to `publish_calisma_karti_changed(eski_doc.name, reason="auto_pause", operator=eski_doc.operator)`.
  - In `islem_yap` (and after `doc.reload()` in `_handle_bitis` before `doc.submit()`): set `doc.flags.kta_defer_realtime = True` before save/submit, and call `publish_calisma_karti_changed(docname, reason=f"islem_yap:{islem_tipi}", operator=doc.operator)` **before** `frappe.db.commit()` at line 764 so it flushes cleanly on that commit with zero post-commit duplicate.
- `erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py`:
  - In `add_alt_operasyon_kaydi`, `update_alt_operasyon_kaydi`, and `delete_alt_operasyon_kaydi`: set `doc.flags.kta_defer_realtime = True` before `doc.save(ignore_permissions=True)`, pass `operator=doc.operator` to `publish_calisma_karti_changed(...)` after `_update_parent_qc_status_from_alt_ops(doc)` followed by `frappe.db.commit()` (or before commit) so each API call emits exactly once after QC status sync.
- `erpnextkta/kta_calisma_karti/api_impl/create.py`: pass `operator=doc.operator` to `publish_calisma_karti_changed(doc.name, reason="create:calisma_karti", operator=doc.operator)`.
- `erpnextkta/tasks.py`:
  - In `submit_draft_calisma_kartlari`: set `doc.flags.kta_defer_realtime = True` before `doc.submit()`, call `publish_calisma_karti_changed(doc.name, reason="scheduler:weekly_submit", operator=doc.operator)` **before** `frappe.db.commit()`.
  - In `auto_close_timed_out_cards`: set `doc.flags.kta_defer_realtime = True` before `doc.save(...)`, call `publish_calisma_karti_changed(doc.name, reason="scheduler:auto_close", operator=doc.operator)` **before** `frappe.db.commit()`.

- [ ] **Step 5: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/kta_calisma_karti/realtime.py erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.py erpnextkta/kta_calisma_karti/api_impl/cards.py erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py erpnextkta/kta_calisma_karti/api_impl/create.py erpnextkta/tasks.py erpnextkta/kta_calisma_karti/tests/test_realtime.py`
- `ruff format --check` on the same files
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_realtime`
Expected: All unit tests PASS, `ruff` exits 0.

- [ ] **Step 6: Commit Task 1**

```bash
git add erpnextkta/kta_calisma_karti/realtime.py \
  erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.py \
  erpnextkta/kta_calisma_karti/api_impl/cards.py \
  erpnextkta/kta_calisma_karti/api_impl/alt_operasyon.py \
  erpnextkta/kta_calisma_karti/api_impl/create.py \
  erpnextkta/tasks.py \
  erpnextkta/kta_calisma_karti/tests/test_realtime.py
git commit -m "perf(calisma-karti): target realtime events to native frappe rooms"
```

---

### Task 2: Settings Defaults, Quality Role `Calisma Karti` Permissions & Page Role Parity

**Owning Subagent:** `kta-calisma-karti`

**Files:**
- Modify: `erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json`
- Modify: `erpnextkta/kta_calisma_karti/setup.py`
- Modify: `erpnextkta/kta_calisma_karti/page/list_calisma_cards/list_calisma_cards.json`
- Modify: `erpnextkta/kta_calisma_karti/page/view_calisma_karti/view_calisma_karti.json`
- Modify: `erpnextkta/kta_calisma_karti/tests/test_realtime.py`

**Interfaces:**
- Consumes: `erpnextkta.kta_calisma_karti.setup.setup_permissions`.
- Produces:
  - `KTA Calisma Karti Settings.detay_yenileme_araligi_sn` JSON default `"3"` and updated descriptions for both refresh fields.
  - `Custom DocPerm` entries installed by `setup_permissions()`:
    - `Calisma Karti` `permlevel=0` (`read=1, write=0, create=0, delete=0, submit=0, cancel=0, amend=0`) for `KTA Kalite Kullanıcısı`, `KTA Kalite Yöneticisi`, `Quality Manager`.
    - `Calisma Karti` `permlevel=1` (`read=1, write=1`) for `Quality Manager` (matching existing `KTA Kalite Kullanıcısı` & `KTA Kalite Yöneticisi`).
    - `"KTA Kalite Yöneticisi"` in `setup_permissions()` `roles` list so `Calisma Karti Alt Operasyon Kayitlari` `permlevel=1` (`read=1, write=1`) is actually applied.
  - Matching page roles (`Quality Manager`, `KTA Çalışma Kartı Yöneticisi`, `KTA Kalite Yöneticisi`) on both `list_calisma_cards.json` and `view_calisma_karti.json`.

- [ ] **Step 1: Add failing permission & schema tests to `erpnextkta/kta_calisma_karti/tests/test_realtime.py`**

Add `TestCalismaKartiRealtimePermissions(KTABaseTestCase)` (and JSON schema unit checks):
1. `test_setup_permissions_grants_quality_roles_calisma_karti_read`: calls `setup_permissions()` and asserts `Custom DocPerm` exists for:
   - `("Calisma Karti", role, 0)` with `read=1, write=0` for each of `KTA Kalite Kullanıcısı`, `KTA Kalite Yöneticisi`, `Quality Manager`.
   - `("Calisma Karti", "Quality Manager", 1)` with `read=1, write=1`.
   - `("Calisma Karti Alt Operasyon Kayitlari", "KTA Kalite Yöneticisi", 1)` with `read=1, write=1`.
2. `test_settings_and_page_json_defaults_and_roles`: loads the three JSON files and asserts `detay_yenileme_araligi_sn.default == "3"`, `liste_yenileme_araligi_sn.default == "30"`, and both `list_calisma_cards.json` and `view_calisma_karti.json` include `Quality Manager`, `KTA Çalışma Kartı Yöneticisi`, and `KTA Kalite Yöneticisi`.

- [ ] **Step 2: Run tests to verify failure**

Run: `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_realtime`
Expected: FAIL on missing `permlevel=0` quality permissions, missing `Quality Manager` in `list_calisma_cards.json`, and `detay_yenileme_araligi_sn` default `"10"`.

- [ ] **Step 3: Update settings JSON, `setup.py`, and page JSONs**

- `kta_calisma_karti_settings.json`:
  - `liste_yenileme_araligi_sn`: keep `"default": "30"`, set `"description": "Tüm kartları izleyen yetkili kullanıcıların liste ekranı için minimum yenileme aralığı (saniye). Operatörler kendi kartları için anlık (kısa debounce ile) güncellenir."`.
  - `detay_yenileme_araligi_sn`: set `"default": "3"`, `"description": "Kart detay ekranına dışarıdan seri güncelleme geldiğinde uygulanacak minimum yenileme aralığı (saniye)."`.
- `setup.py`:
  - Add `"KTA Kalite Yöneticisi"` to `roles` list in `setup_permissions()` (around line 157).
  - Add `Calisma Karti` `permlevel: 0` read-only dicts (`read: 1, write: 0, create: 0, delete: 0, submit: 0, cancel: 0, amend: 0, permlevel: 0`) for `KTA Kalite Kullanıcısı`, `KTA Kalite Yöneticisi`, and `Quality Manager`, plus `Calisma Karti` `permlevel: 1` (`read: 1, write: 1`) for `Quality Manager`.
- `list_calisma_cards.json` & `view_calisma_karti.json`: add missing role entries (`Quality Manager`, `KTA Çalışma Kartı Yöneticisi`, `KTA Kalite Yöneticisi`) so both pages share the exact same role set.

- [ ] **Step 4: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/kta_calisma_karti/setup.py erpnextkta/kta_calisma_karti/tests/test_realtime.py`
- `ruff format --check erpnextkta/kta_calisma_karti/setup.py erpnextkta/kta_calisma_karti/tests/test_realtime.py`
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_realtime`
Expected: PASS.

- [ ] **Step 5: Commit Task 2**

```bash
git add erpnextkta/kta_calisma_karti/doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json \
  erpnextkta/kta_calisma_karti/setup.py \
  erpnextkta/kta_calisma_karti/page/list_calisma_cards/list_calisma_cards.json \
  erpnextkta/kta_calisma_karti/page/view_calisma_karti/view_calisma_karti.json \
  erpnextkta/kta_calisma_karti/tests/test_realtime.py
git commit -m "fix(calisma-karti): align quality permissions and refresh defaults"
```

---

### Task 3: Expose Realtime Visibility & Refresh Settings in `boot.py`

**Owning Subagent:** `erpnextkta-core`

**Files:**
- Modify: `erpnextkta/boot.py`
- Create: `erpnextkta/erpnextkta/tests/test_boot.py`

**Interfaces:**
- Consumes: `erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles`, `erpnextkta.kta_calisma_karti.api_impl._helpers.get_my_employee_or_none`.
- Produces on `bootinfo`:
  - `bootinfo.kta_admin_roles: list[str]` (existing contract preserved)
  - `bootinfo.kta_can_view_all_cards: bool`
  - `bootinfo.kta_my_employee: str | None`
  - `bootinfo.kta_calisma_karti_refresh: {"liste_yenileme_araligi_sn": int, "detay_yenileme_araligi_sn": int}` (defaults `30` and `3` when missing/zero/error).

- [ ] **Step 1: Write failing unit tests in `erpnextkta/erpnextkta/tests/test_boot.py`**

Create `TestBootSession(KTAUnitTestCase)` testing:
1. `test_boot_session_populates_visibility_employee_and_refresh_settings`: mocks `admin_roles`, `has_admin_roles() -> True`, `get_my_employee_or_none() -> "EMP-001"`, settings `(45, 5)`, asserts all four `bootinfo` attributes match exact types and values.
2. `test_boot_session_fallbacks_when_settings_empty_or_raise`: asserts `kta_admin_roles == ["System Manager", "Quality Manager", "Manufacturing Manager"]`, `kta_can_view_all_cards == False`, `kta_my_employee is None`, and `kta_calisma_karti_refresh == {"liste_yenileme_araligi_sn": 30, "detay_yenileme_araligi_sn": 3}` without raising.

- [ ] **Step 2: Run tests to verify failure**

Run: `bench --site <site> run-tests --app erpnextkta --module erpnextkta.erpnextkta.tests.test_boot`
Expected: FAIL (`AttributeError` / missing `kta_can_view_all_cards`, `kta_my_employee`, `kta_calisma_karti_refresh`).

- [ ] **Step 3: Implement `boot_session(bootinfo)` extensions in `erpnextkta/boot.py`**

Preserve `bootinfo.kta_admin_roles` logic; wrap `has_admin_roles()`, `get_my_employee_or_none()`, and `cint(frappe.db.get_single_value("KTA Calisma Karti Settings", ...))` in defensive `try/except` blocks with safe fallbacks (`False`, `None`, `30`, `3`). Guard negative/zero values with `or 30` / `or 3`.

- [ ] **Step 4: Run tests & ruff checks**

Run:
- `ruff check erpnextkta/boot.py erpnextkta/erpnextkta/tests/test_boot.py`
- `ruff format --check erpnextkta/boot.py erpnextkta/erpnextkta/tests/test_boot.py`
- `bench --site <site> run-tests --app erpnextkta --module erpnextkta.erpnextkta.tests.test_boot`
Expected: PASS.

- [ ] **Step 5: Commit Task 3**

```bash
git add erpnextkta/boot.py erpnextkta/erpnextkta/tests/test_boot.py
git commit -m "feat(core): expose calisma karti realtime config in boot session"
```

---

### Task 4: `list-calisma-cards` Production `devLog`, Route-Aware Room Subscription & Silent Refresh

**Owning Subagent:** `frontend-public`

**Files:**
- Create: `erpnextkta/public/list-calisma-cards/devLog.js`
- Create: `erpnextkta/public/list-calisma-cards/useListRealtime.js`
- Modify: `erpnextkta/public/list-calisma-cards/App.vue`

**Interfaces:**
- Consumes:
  - `window.frappe.boot.kta_can_view_all_cards` (`boolean`, fallback `false`)
  - `window.frappe.boot.kta_calisma_karti_refresh.liste_yenileme_araligi_sn` (`number`, fallback `30`)
  - `window.frappe.boot.developer_mode` (`number | boolean`)
  - `window.frappe.realtime` (`on`, `off`, `doctype_subscribe`, `doctype_unsubscribe`)
  - `window.frappe.router.on("change", cb)` and `window.frappe.get_route()`
  - Realtime events: `kta_calisma_karti:list_changed` (admin) and `kta_calisma_karti:my_cards_changed` (operator).
- Produces:
  - `devLog(...args)` in `devLog.js` (no-op unless `Boolean(window.frappe?.boot?.developer_mode)`).
  - `useListRealtime({ canViewAll, listeIntervalSec, isBusy, lastRefreshTime, pendingUpdate, triggerSilentRefresh })` returning `{ activate, deactivate, refreshNow, dispose }`.
  - Silent refresh `load({ append = false, silent = false })` and clickable `<button type="button" class="ck-pending-badge">` in `App.vue`.

- [ ] **Step 1: Create `erpnextkta/public/list-calisma-cards/devLog.js`**

Export `devLog(...args)` and `devDebug(...args)` that call `console.log(...args)` / `console.debug(...args)` ONLY when `Boolean(window?.frappe?.boot?.developer_mode)` is truthy.

- [ ] **Step 2: Create `erpnextkta/public/list-calisma-cards/useListRealtime.js`**

Implement route-aware realtime subscription controller:
- Constants: `OPERATOR_DEBOUNCE_MS = 1500`, `PAGE_ROUTE = "list-calisma-cards"`.
- `isActiveRoute()`: checks `window?.frappe?.get_route?.()?.[0] === PAGE_ROUTE`.
- `subscribeRoom()`: when `canViewAll` is true, calls `rt.doctype_subscribe?.("Calisma Karti")`. When `canViewAll` is false, NEVER calls `doctype_subscribe`.
- `activate()`: idempotent; subscribes room (if `canViewAll`), attaches `rt.on("connect", subscribeRoom)`, and attaches either:
  - `kta_calisma_karti:list_changed` (when `canViewAll`): if `isBusy()` sets `queuedSilentRefresh = true` and `pendingUpdate.value = true`; else applies `listeIntervalSec * 1000` throttle calling `triggerSilentRefresh()` immediately or scheduling timer + setting `pendingUpdate.value = true`.
  - `kta_calisma_karti:my_cards_changed` (when `!canViewAll`): debounces `1500ms`; if `isBusy()` sets `queuedSilentRefresh = true`, else runs `triggerSilentRefresh()`.
- `deactivate()`: unsubscribes `doctype_unsubscribe("Calisma Karti")` (if `canViewAll`), removes `connect` and event listeners, clears timers, resets `pendingUpdate.value = false`.
- `handleRouteChange()`: on transition `active -> inactive`, calls `deactivate()`; on transition `inactive -> active`, calls `activate()` and runs one `triggerSilentRefresh()` (preserving filters, pagination, and scroll position).
- `refreshNow()`: cancels pending throttle/debounce timer, clears `pendingUpdate.value`, and triggers `triggerSilentRefresh()` (or queues if busy).
- `flushQueuedIfNeeded()`: exposed helper called from `load`'s `finally` block so any event received mid-flight runs exactly one follow-up `triggerSilentRefresh()`.
- `dispose()`: calls `deactivate()` and unsubscribes `frappe.router` listener.

- [ ] **Step 3: Update `erpnextkta/public/list-calisma-cards/App.vue`**

1. Remove `loadSettings()` and `frappe.db.get_doc("KTA Calisma Karti Settings")`; read `canViewAll` and `listeIntervalSec` synchronously from `window.frappe?.boot`.
2. Replace `console.log(rows.value);` (line 99) with `devLog(rows.value);`.
3. Add `const silentRefreshing = ref(false);` and update `load(opts = {})` with `const silent = !!opts.silent;`:
   - When `silent` is `true`: skip `loading.value = true` and skip the `minDelay = 1000` skeleton delay; use `silentRefreshing.value = true`; request `start: 0, page_length: Math.max(rows.value.length, pageLength.value)` and replace `rows.value` in place, updating `start.value` and `hasMore.value` accurately without resetting scroll position.
   - In `finally`: update `lastRefreshTime.value = Date.now()`, clear `pendingUpdate.value = false`, release `silentRefreshing.value` / `loading.value`, and call `flushQueuedIfNeeded()`.
4. Replace the `<div v-if="pendingUpdate && !loading" class="ck-pending-badge">` with a clickable `<button type="button" v-if="pendingUpdate && !loading" class="ck-pending-badge" :title="__('Şimdi Yenile')" @click="refreshNow">` with `cursor: pointer;` and hover feedback using existing CSS variables.
5. Wire `useListRealtime` in `onMounted` / `onUnmounted` (and clear `searchTimer` in `onUnmounted`).

- [ ] **Step 4: Verify static checks & production build**

Run:
- `rg -n "console\.(log|debug)" erpnextkta/public/list-calisma-cards/` → Expected: ONLY inside `devLog.js` gated by `developer_mode`.
- `rg -n "KTA Calisma Karti Settings" erpnextkta/public/list-calisma-cards/` → Expected: 0 matches.
- `bench build --app erpnextkta --production` (on bench) → Expected: exit 0, zero bundle errors.
- Manual/browser verification checklist on bench:
  - Operator (`!canViewAll`): DevTools WS shows zero `doctype_subscribe` frames; another operator's card update produces zero WS events and zero API requests; own card update refreshes silently within ~1.5s without skeleton flash.
  - Admin (`canViewAll`): Leaving `list-calisma-cards` to a detail card emits `doctype_unsubscribe`; returning re-subscribes and silently refreshes while keeping active filter & scroll; clicking pending badge refreshes immediately.
  - Production mode (`developer_mode = 0`): DevTools Console prints zero `rows.value` logs.

- [ ] **Step 5: Commit Task 4**

```bash
git add erpnextkta/public/list-calisma-cards/devLog.js \
  erpnextkta/public/list-calisma-cards/useListRealtime.js \
  erpnextkta/public/list-calisma-cards/App.vue
git commit -m "perf(list-calisma-cards): add room-scoped route-aware silent refresh"
```

---

### Task 5: `view-calisma-karti` Native `doc_subscribe`, Self-Echo Suppression & Silent Refresh

**Owning Subagent:** `frontend-public`

**Files:**
- Create: `erpnextkta/public/view-calisma-karti/utils/devLog.ts`
- Modify: `erpnextkta/public/view-calisma-karti/composables/useCalismaKarti.ts`
- Modify: `erpnextkta/public/view-calisma-karti/App.vue`

**Interfaces:**
- Consumes:
  - `window.frappe.boot.kta_calisma_karti_refresh.detay_yenileme_araligi_sn` (`number`, fallback `3`)
  - `window.frappe.boot.developer_mode`
  - `window.frappe.session.user`
  - `window.frappe.realtime` (`on`, `off`, `doc_subscribe`, `doc_unsubscribe`)
  - Realtime event: `kta_calisma_karti:doc_changed` with `{ name, reason, operator, triggered_by }`.
- Produces:
  - `devLog(...args: unknown[]): void` in `utils/devLog.ts`.
  - Updated `useCalismaKarti(docname)` exports adding `refreshNow: () => void` and `load(opts?: { silent?: boolean })`.
  - Clickable `<button type="button" class="ck-pending-floating">` in `view-calisma-karti/App.vue`.

- [ ] **Step 1: Create `erpnextkta/public/view-calisma-karti/utils/devLog.ts`**

Export `devLog(...args: unknown[]): void` and `devDebug(...args: unknown[]): void` gated strictly on `Boolean((window as any)?.frappe?.boot?.developer_mode)`.

- [ ] **Step 2: Refactor `erpnextkta/public/view-calisma-karti/composables/useCalismaKarti.ts`**

1. Remove `loadSettings()` and `frappe.db.get_doc("KTA Calisma Karti Settings")`; initialize `detayIntervalSec` synchronously from `(window as any)?.frappe?.boot?.kta_calisma_karti_refresh?.detay_yenileme_araligi_sn || 3`.
2. Add `silentRefreshing = ref(false)`, `queuedSilentRefresh = false`, and `lastLocalMutationAt = 0` (`SELF_ECHO_WINDOW_MS = 2000`).
3. Update `load(opts: { silent?: boolean } = {})`:
   - When `opts.silent` is `true`, set `silentRefreshing.value = true` (do NOT toggle `loading.value`, preventing `"Yükleniyor..."` from hiding the card body).
   - Capture target `requestedDocname = docname.value` and ignore stale responses if `docname.value !== requestedDocname`.
   - In `finally`: update `lastRefreshTime.value = Date.now()`, clear `pendingUpdate.value = false`, release `silentRefreshing` / `loading`, and if `queuedSilentRefresh` is true (and still on the same `docname`), reset flag and run `load({ silent: true })`.
4. Update `refreshAfter<T>(fn)`: record `lastLocalMutationAt = Date.now()` before and right after `await fn()`, then call `await load({ silent: true })`.
5. Refactor `bindDocRealtime(name: string)` / `unbindDocRealtime(name: string)`:
   - Make `bindDocRealtime` idempotent: if `boundDocname === name`, return early; if another `boundDocname` is active, unbind it first.
   - Call `subscribeDocRoom()` (`rt.doc_subscribe?.("Calisma Karti", name)`) immediately and attach `rt.on("connect", subscribeDocRoom)`.
   - Listen on `"kta_calisma_karti:doc_changed"` (no `:{name}` suffix):
     - Ignore if `payload?.name && payload.name !== boundDocname`.
     - Suppress self-echo when `payload?.triggered_by && payload.triggered_by === (window as any)?.frappe?.session?.user && (Date.now() - lastLocalMutationAt) < SELF_ECHO_WINDOW_MS`. (Different `triggered_by` inside the window MUST NOT be suppressed.)
     - If `loading.value || silentRefreshing.value`: set `queuedSilentRefresh = true` and `pendingUpdate.value = true`; return.
     - Otherwise apply `detayIntervalSec * 1000` throttle, triggering `load({ silent: true })` immediately or scheduling `docTimer` + setting `pendingUpdate.value = true`.
   - In `unbindDocRealtime(name)`: call `rt.doc_unsubscribe?.("Calisma Karti", name)`, remove `"connect"` and `"kta_calisma_karti:doc_changed"` listeners, clear `docTimer`, reset `pendingUpdate.value = false`, `queuedSilentRefresh = false`, `boundDocname = null`.
   - Remove the duplicate `onMounted` `bindDocRealtime` call (the immediate `watch(() => docname.value, ...)` is the single lifecycle owner).
6. Add `refreshNow()`: clears `docTimer`, resets `pendingUpdate.value = false`, and runs `load({ silent: true })` (or sets `queuedSilentRefresh = true` if busy). Export `refreshNow` from `useCalismaKarti`.

- [ ] **Step 3: Update `erpnextkta/public/view-calisma-karti/App.vue`**

1. Destructure `refreshNow` from `useCalismaKarti(docname)`.
2. Replace `<div v-if="pendingUpdate && !loading" class="ck-pending-floating">` (line 380) with `<button type="button" v-if="pendingUpdate && !loading" class="ck-pending-floating" :title="__('Şimdi Yenile')" @click="refreshNow">`.
3. Update `.ck-pending-floating` CSS to ensure `cursor: pointer; pointer-events: auto;` and clean button reset while preserving light/dark variables and 320px responsiveness.

- [ ] **Step 4: Verify static checks & production build**

Run:
- `rg -n "console\.(log|debug)" erpnextkta/public/view-calisma-karti/` → Expected: ONLY inside `utils/devLog.ts` gated by `developer_mode`.
- `rg -n "KTA Calisma Karti Settings|doc_changed:" erpnextkta/public/view-calisma-karti/` → Expected: 0 matches.
- `bench build --app erpnextkta --production` (on bench) → Expected: exit 0.
- Manual/browser verification checklist on bench:
  - Opening card emits `doc_subscribe("Calisma Karti", name)` once; leaving emits `doc_unsubscribe`.
  - Own action (`Başlat` / `Alt İşlem Ekle`) refreshes silently without `"Yükleniyor..."` flash and does NOT schedule a self-echo reload.
  - External QC update from another user within 2s IS applied silently without hiding the card body.
  - Clicking pending badge refreshes immediately.

- [ ] **Step 5: Commit Task 5**

```bash
git add erpnextkta/public/view-calisma-karti/utils/devLog.ts \
  erpnextkta/public/view-calisma-karti/composables/useCalismaKarti.ts \
  erpnextkta/public/view-calisma-karti/App.vue
git commit -m "perf(view-calisma-karti): use native doc room and silent refresh"
```

---

### Task 6: Portal Documentation, Developer Guide & Multi-Lingual Translation Sync

**Owning Subagent:** `docs-i18n`

**Files:**
- Modify: `erpnextkta/www/docs/calisma-karti-ayarlar.html`
- Modify: `docs/kta_calisma_karti_ayarlar_rehberi.md`
- Modify: `erpnextkta/translations/tr.csv`
- Modify: `erpnextkta/translations/en.csv`
- Modify: `erpnextkta/translations/de.csv`

**Interfaces:**
- Consumes: Final field descriptions, defaults (`30`s / `3`s), 3-room architecture details, and new UI string `Şimdi Yenile`.
- Produces: Synchronized portal HTML docs (`/docs/calisma-karti-ayarlar`), developer markdown guide, and TR/EN/DE translations.

- [ ] **Step 1: Update `erpnextkta/www/docs/calisma-karti-ayarlar.html` and `docs/kta_calisma_karti_ayarlar_rehberi.md`**

Under `🔄 Senkronizasyon ve UI Yenileme`:
- Replace the outdated polling description with the new Frappe native 3-room realtime explanation (`user:{user}`, `doctype:Calisma Karti`, `doc:Calisma Karti/{name}`):
  - `liste_yenileme_araligi_sn` (Standart: `30` sn): Yalnızca tüm kartları izleyen yetkili rollerin (`admin_roles`) liste ekranı için throttle aralığıdır. Operatörler kendi kartları için kısa debounce (`1.5` sn) ile yalnızca kendi değişikliklerinde sessizce yenilenir.
  - `detay_yenileme_araligi_sn` (Standart: `3` sn): Kart detay ekranına dışarıdan seri güncelleme geldiğinde uygulanacak minimum yenileme aralığıdır. Kendi işlemlerinde ekran titremez; bekleyen güncelleme rozeti tıklanarak anında yenilenebilir.
- Ensure zero confidential/commercial data appears in either file.

- [ ] **Step 2: Append new Title Case UI translations to `tr.csv`, `en.csv`, and `de.csv`**

Check for duplicates first, then append:
- `tr.csv`: `Şimdi Yenile,Şimdi Yenile` (and ensure `Bekleyen güncellemeler var...` is present)
- `en.csv`: `Şimdi Yenile,Refresh Now`
- `de.csv`: `Şimdi Yenile,Jetzt Aktualisieren`

- [ ] **Step 3: Validate CSV format & links**

Run:
- `python3 -c 'import csv; [list(csv.reader(open(f))) for f in ["erpnextkta/translations/tr.csv","erpnextkta/translations/en.csv","erpnextkta/translations/de.csv"]]; print("CSV OK")'`
Expected: `CSV OK`.

- [ ] **Step 4: Commit Task 6**

```bash
git add erpnextkta/www/docs/calisma-karti-ayarlar.html \
  docs/kta_calisma_karti_ayarlar_rehberi.md \
  erpnextkta/translations/tr.csv \
  erpnextkta/translations/en.csv \
  erpnextkta/translations/de.csv
git commit -m "docs(calisma-karti): document room-scoped realtime and add translations"
```

---

## Coordinator Final Quality Gate (Before PR / Merge)

Run on Frappe bench after all 6 tasks pass their per-task checks:
1. `bench build --app erpnextkta --production`
2. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_realtime`
3. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.erpnextkta.tests.test_boot`
4. `bench --site <site> run-tests --app erpnextkta --module erpnextkta.kta_calisma_karti.tests.test_api`
5. `/home/frappe/frappe-bench/env/bin/ruff check` & `ruff format --check` on all modified Python files.
6. `bench restart` and `bench --site <site> clear-cache`.
