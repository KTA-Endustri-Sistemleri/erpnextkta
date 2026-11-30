# KTA Item Auto-Naming Design

**Date:** 2026-11-30  
**Status:** Approved  
**Target Branch:** `feat/crimp-press-log` (or follow-up branch)

## Intent and Why

ERPNext's `Document Naming Rule` stores live sequence counters (`counter`) directly inside database records that were previously exported as a static JSON fixture (`erpnextkta/fixtures/document_naming_rule.json`). Every `bench migrate` re-imported that static fixture and reset the `HAMMADDELER` raw-material counter back to an older value (`40131` while `10040136` already existed), forcing manual counter fixes before new raw-material items could be created.

Additionally, tools under `DİĞER MALZEMELER` -> `930-Tools` use numeric-prefixed leaf item groups (`931-Hand Crimping Tools`, `932-Insertion & Extraction Tools`, and future `933-...` groups) whose prefix should work automatically whenever a new leaf group is added under `930-Tools`, without creating or maintaining per-group `Document Naming Rule` fixtures.

Moving item auto-naming into a `KTAItem(Item)` DocType class override backed by atomic `tabSeries` counters eliminates fixture resets on `bench migrate`, supports future `930-Tools` leaf groups automatically, and preserves the existing user habit of typing a product description or arbitrary text into `item_code` during item creation.

## Goals, Non-Goals, and Anti-Goals

### Goals
- Override ERPNext's standard `Item` controller via `KTAItem(Item)` in `erpnextkta/overrides/item.py`, registered in `override_doctype_class["Item"]` in `erpnextkta/hooks.py`.
- Auto-generate 5-digit zero-padded codes (`{prefix}{00001..99999}`) for:
  - `HAMMADDELER` itself OR any leaf `Item Group` (`is_group == 0`) inside the `HAMMADDELER` subtree -> shared prefix `"100"` (`KTA-ITEM-100`).
  - Any leaf `Item Group` (`is_group == 0`) whose `parent_item_group == "930-Tools"` and whose name starts with `^(\d+)-` -> prefix = captured leading digits (e.g., `"931"`, `"932"`, future `"933"`).
- Provide an internal opt-out flag (`doc.flags.kta_skip_auto_naming = True`) so deterministic test fixtures can insert fixed item codes when needed.
- Preserve users' current habit of typing a description/random text into `item_code` (with `item_name` left blank or filled): if `item_name` is empty and `item_code` has text, copy `item_code` into `item_name` before overwriting `item_code` and `name` with the generated code.
- Preserve valid imported codes during `frappe.flags.in_import` when `item_code` already matches `^{prefix}[0-9]{5}$`, and sync the series counter upward if needed.
- Guarantee concurrency-safe, strictly monotonic, self-healing numbering using `tabSeries` key `KTA-ITEM-{prefix}` (`FOR UPDATE`) combined with the maximum existing suffix in `tabItem`.
- Permanently remove `Document Naming Rule` from `erpnextkta/fixtures/` and `hooks.fixtures`, remove the temporary `erpnextkta/overrides/naming_rules.py` `after_migrate` workaround, and disable the 3 legacy `Item` `Document Naming Rule` records via a one-time idempotent patch (`erpnextkta.patches.v4_7.disable_legacy_item_naming_rules`).

### Non-Goals
- Separate per-subgroup prefixes under `HAMMADDELER` (all leaf groups under `HAMMADDELER` share prefix `"100"` / `KTA-ITEM-100`).
- Auto-numbering `ÜRÜNLER` or any item groups outside `HAMMADDELER` and `930-Tools` leaf groups — those continue using standard `super().autoname()` manual `item_code`.
- Building a UI/Settings DocType to configure arbitrary naming rules.

### Anti-Goals
- Never reset, decrease, or overwrite live sequence counters during `bench migrate`.
- Never break users who type a description into `item_code` expecting auto-numbering to still assign `100xxxxx` / `931xxxxx` / `932xxxxx` while keeping their description as `item_name`.
- Never collide with existing non-KTA keys in `tabSeries` (use dedicated `KTA-ITEM-{prefix}` keys).
- Never let legacy `Document Naming Rule` records intercept `set_naming_from_document_naming_rule(doc)` before `KTAItem.autoname()` runs.

## Constraints
- Follow `.agents/AGENTS.md` Coordinator / Subagent boundaries: implementation belongs to `overrides-hooks` (`erpnextkta/overrides/**`, `erpnextkta/hooks.py`, `erpnextkta/patches/**`, `erpnextkta/patches.txt`, `erpnextkta/fixtures/**`, `erpnextkta/tests/**`).
- Use Frappe ORM (`frappe.db.get_value`, `frappe.qb`) and parameterized SQL queries only (`frappe.db.sql` with `%s` placeholders for `REGEXP` / `SUBSTRING`).
- Apply defensive null-safety (`cint()`, `(value or "").strip()`).
- Code must pass `/home/frappe/frappe-bench/env/bin/ruff check` and `ruff format --check`.

## Approaches Considered and Selection

1. **Approach 1: `KTAItem(Item)` DocType Class Override (`override_doctype_class`) — Selected**
   - `KTAItem.autoname()` resolves the prefix (`100` for exact `HAMMADDELER`, `^(\d+)-` for leaf children of `930-Tools`), preserves description typed in `item_code` into `item_name`, and generates the next atomic code via `tabSeries` (`KTA-ITEM-{prefix}`) + `tabItem` max sequence check.
   - **Trade-offs:** Rules live in code rather than Desk's `Document Naming Rule` screen, but `bench migrate` can never reset counters and new `930-Tools` leaf groups work immediately with zero setup. Matches existing `KTAStockEntry` / `KTAItemPrice` patterns in `erpnextkta/overrides/`.
2. **Approach 2: Keep `Document Naming Rule` + `Item Group` Hooks**
   - Keep `after_migrate` setup and add `Item Group` `after_insert`/`on_update` hooks to auto-create rules under `930-Tools`.
   - **Trade-offs:** Keeps rules visible in Desk, but adds multiple moving parts (`after_migrate` + `doc_events` + cache invalidation) and still leaves `Document Naming Rule` counters out of sync when items are imported or created manually until the next `migrate`.
3. **Approach 3: `KTAItem(Item)` + Custom Settings DocType**
   - Move prefix rules into a custom configuration child table.
   - **Trade-offs:** Over-engineered for two fixed rules (`HAMMADDELER` exact match and `930-Tools` numeric leaf children).

## Architecture and Design Decisions

1. **Prefix Resolution (`_get_auto_naming_prefix(item_group)` & `autoname()`):**
   - If `self.flags.get("kta_skip_auto_naming")`: delegate directly to `super().autoname()`.
   - If `not item_group`: return `None`.
   - If `item_group == "HAMMADDELER"` or `item_group` is a leaf descendant (`is_group == 0` with `rm.lft < group.lft` and `group.rgt < rm.rgt`) of `"HAMMADDELER"`: return `"100"`.
   - Otherwise, fetch `parent_item_group` and `is_group` for `item_group` from `Item Group`:
     - If `parent_item_group == "930-Tools"` and `cint(is_group) == 0`: match `re.match(r"^(\d+)-", item_group.strip())`; if matched, return group 1 (e.g., `"931"`, `"932"`, `"933"`).
   - Otherwise return `None` -> delegate directly to `super().autoname()`.

2. **Preserving `item_name` & Handling `in_import`:**
   - Before generating `new_code`:
     - Normalize `raw_item_code = (self.item_code or "").strip()`.
     - If `frappe.flags.in_import` and `re.fullmatch(rf"{re.escape(prefix)}[0-9]{{{DIGITS}}}", raw_item_code)`:
       - Keep `raw_item_code` (`self.item_code = raw_item_code`, `self.name = raw_item_code`), call `_sync_series_counter(prefix, cint(raw_item_code[len(prefix):]))`, and return.
     - If `not (self.item_name or "").strip()` and `raw_item_code`:
       - Copy `self.item_name = raw_item_code` so user-entered descriptions in `item_code` are never lost.
   - Assign `generated = _generate_next_item_code(prefix, DIGITS)`, set `self.item_code = generated`, `self.name = generated`.

3. **Atomic Monotonic & Self-Healing Sequence (`_generate_next_item_code`):**
   - Series key: `series_key = f"KTA-ITEM-{prefix}"` in `tabSeries` (avoids any collision with other DocType series).
   - Ensure `tabSeries` row exists (`INSERT IGNORE INTO tabSeries (name, current) VALUES (%s, 0)`), then lock and read `current` with `SELECT current FROM tabSeries WHERE name = %s FOR UPDATE`.
   - Read `max_existing = _get_max_existing_sequence(prefix, digits)` via parameterized query:
     `SELECT MAX(CAST(SUBSTRING(name, %s) AS UNSIGNED)) FROM tabItem WHERE name REGEXP %s` with `(len(prefix) + 1, f"^{re.escape(prefix)}[0-9]{{{digits}}}$")`.
   - `next_seq = max(cint(series_current), cint(max_existing)) + 1`.
   - Update `tabSeries` (`UPDATE tabSeries SET current = %s WHERE name = %s`) and format `f"{prefix}{next_seq:0{digits}d}"`.
   - **Deletion Reclaim (`after_delete`):** When an auto-named `Item` is deleted (which ERPNext allows only if it has no linked transactions), `_reconcile_series_after_delete` locks `KTA-ITEM-{prefix}` and sets `tabSeries.current` to `_get_max_existing_sequence(prefix, digits)`. Deleting the latest created item therefore allows its code to be reused immediately, whereas deleting an older middle item still leaves `current` at the highest remaining item code so middle gaps are not backfilled.

4. **Legacy Cleanup (`erpnextkta.patches.v4_7.disable_legacy_item_naming_rules`):**
   - Set `disabled = 1` on existing `Document Naming Rule` records matching `document_type = "Item"` and `(prefix, prefix_digits) in {("100", 5), ("931", 5), ("932", 5)}` and clear the `Document Naming Rule` doctype map cache for `"Item"`.
   - Remove `erpnextkta/overrides/naming_rules.py`, `erpnextkta/tests/test_item_naming_rules.py`, and the temporary `after_migrate` hook entry in `erpnextkta/hooks.py`.
