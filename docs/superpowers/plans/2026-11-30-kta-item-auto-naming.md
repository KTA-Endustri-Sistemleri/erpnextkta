# KTA Item Auto-Naming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace fragile `Document Naming Rule` fixtures with a `KTAItem(Item)` DocType class override that atomically auto-generates `HAMMADDELER` (`100xxxxx`) and dynamic `930-Tools` leaf-group (`931xxxxx`, `932xxxxx`, `933xxxxx`, ...) codes while preserving user-typed descriptions in `item_code`.

**Architecture:** `KTAItem(Item)` in `erpnextkta/overrides/item.py` hooks into `Item.autoname()`, resolves the target prefix from `item_group`, copies any text typed in `item_code` to `item_name` if `item_name` is empty, and computes the next 5-digit sequence atomically using a locked `tabSeries` key (`KTA-ITEM-{prefix}`) reconciled with `MAX` existing codes in `tabItem`. A one-time v4.7 patch disables the 3 legacy `Item` `Document Naming Rule` records so Frappe's pre-autoname rule hook cannot intercept `Item` creation, and the temporary `after_migrate` `naming_rules` setup is removed.

**Tech Stack:** Frappe / ERPNext (`Item`, `Item Group`, `tabSeries`, `Document Naming Rule`), Python 3.12, `KTABaseTestCase`, `ruff`.

**Spec:** `docs/superpowers/specs/2026-11-30-kta-item-auto-naming-design.md`

## Global Constraints

- Follow `.agents/AGENTS.md`: all code/test/patch/hooks edits belong strictly to the `overrides-hooks` subagent (`erpnextkta/overrides/**`, `erpnextkta/hooks.py`, `erpnextkta/patches/**`, `erpnextkta/patches.txt`, `erpnextkta/fixtures/**`, `erpnextkta/tests/**`).
- Exact `HAMMADDELER` match (`item_group == "HAMMADDELER"`) produces prefix `"100"` + 5 digits; sub-groups under `HAMMADDELER` (e.g. `150-Terminals`) must NOT auto-number.
- Leaf groups (`is_group == 0`) directly under `930-Tools` (`parent_item_group == "930-Tools"`) whose name starts with `^(\d+)-` produce prefix = leading digits + 5 digits.
- `tabSeries` keys must use `KTA-ITEM-{prefix}` with `FOR UPDATE` locking and `max(series_current, max_existing) + 1`.
- All SQL queries with dynamic parameters must use `%s` placeholders; apply `cint()` for null-safety; pass `ruff check` and `ruff format --check`.

## Review Focus

- **User types description in `item_code` with blank `item_name`:** `item_name` must capture the user's description, while `item_code` and `name` become the generated numeric code (e.g. `10040137`).
- **Leaf group under `930-Tools` without numeric prefix (e.g. `Special Tools`):** must not raise an error; falls back to standard `super().autoname()` manual code.
- **Group node `930-Tools` (`is_group == 1`) or `HAMMADDELER` child group (`150-Terminals`):** must not trigger auto-naming; preserves manual `item_code`.
- **Data Import (`frappe.flags.in_import = True`) with valid pre-assigned code (`10040999`):** must keep `10040999` instead of re-numbering and advance `KTA-ITEM-100` so the next newly created `HAMMADDELER` item gets `10041000`.
- **Deleted latest item vs. out-of-band higher item code:** deleting `10040137` must leave `tabSeries` at `40137` so the next item gets `10040138` (never reused); inserting an item with `10040200` via import/SQL must self-heal the next auto-generated code to `10040201`.

---

### Task 1: Implement `KTAItem(Item)` Override and Comprehensive Unit Tests

**Files:**
- Create: `erpnextkta/overrides/item.py`
- Modify: `erpnextkta/hooks.py:147-161` (`override_doctype_class`)
- Test: `erpnextkta/tests/test_item_auto_naming.py`

**Interfaces:**
- Produces:
  - `KTAItem(Item)` in `erpnextkta/overrides/item.py`
  - `KTAItem.autoname(self) -> None`
  - `_get_auto_naming_prefix(item_group: str | None) -> str | None`
  - `_extract_930_tools_prefix(item_group: str) -> str | None`
  - `_generate_next_item_code(prefix: str, digits: int = 5) -> str`
  - `_sync_series_counter(prefix: str, seq: int) -> None`
  - `_get_max_existing_sequence(prefix: str, digits: int = 5) -> int`

- [ ] **Step 1: Write failing tests in `erpnextkta/tests/test_item_auto_naming.py`**

Cover all core rules and all 5 Review Focus edge cases:
```python
from unittest.mock import patch

import frappe
from frappe.utils import cint

from erpnextkta.overrides.item import _get_max_existing_sequence
from erpnextkta.tests.test_utils import KTABaseTestCase, create_test_item_group


class TestKTAItemAutoNaming(KTABaseTestCase):
    def test_hammaddeler_auto_generates_code_and_preserves_description_as_item_name(self):
        # Insert Item with item_group="HAMMADDELER", item_code="4x12 YSB Vida", item_name=""
        # Assert doc.name matches ^100\d{5}$, doc.item_code == doc.name, doc.item_name == "4x12 YSB Vida"
        ...

    def test_930_tools_leaf_groups_931_932_and_future_933_auto_generate_codes(self):
        # Ensure 930-Tools (is_group=1) and leaf groups 931-..., 932-..., 933-Test Crimper exist
        # Insert items in each with arbitrary text in item_code
        # Assert prefixes 931, 932, 933 + 5 digits and sequential increments
        ...

    def test_non_numeric_leaf_under_930_tools_falls_back_to_manual_code(self):
        # Ensure leaf group "Special Tools" under 930-Tools (is_group=0)
        # Insert item with item_code="MANUAL-TOOL-01" -> assert doc.name == "MANUAL-TOOL-01"
        ...

    def test_parent_930_tools_and_hammaddeler_subgroups_keep_manual_code(self):
        # Insert item in "930-Tools" (is_group=1) and in "150-Terminals" (under HAMMADDELER)
        # Assert manual item_code values are preserved untouched
        ...

    def test_in_import_preserves_valid_code_and_advances_series(self):
        # Set frappe.flags.in_import = True, insert HAMMADDELER item with item_code="10098765"
        # Reset flag, insert another HAMMADDELER item -> assert next code is "10098766"
        ...

    def test_counter_is_monotonic_on_delete_and_self_heals_on_higher_existing_code(self):
        # Create item A in 933-Test Crimper -> delete A -> create B -> assert B > A (no reuse)
        # Insert higher imported item 93300500 -> create C -> assert C == "93300501"
        ...

    def test_explicit_item_name_is_not_overwritten_by_item_code_text(self):
        # Insert HAMMADDELER item with item_code="temp text" and item_name="Explicit Name"
        # Assert doc.item_name == "Explicit Name" and doc.name matches ^100\d{5}$
        ...
```
Note: Before creating items in `TestKTAItemAutoNaming`, ensure any active `Document Naming Rule` rows for `Item` are disabled in test setup (or run after Task 2) — better yet, disable matching `Document Naming Rule` rows in `setUp()` in Task 1 so Task 1 tests run independently before Task 2, and remove that helper only if desired once Task 2 lands.

- [ ] **Step 2: Run test to verify it fails**

Run:
`cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.tests.test_item_auto_naming`
Expected: FAIL with `ModuleNotFoundError: No module named 'erpnextkta.overrides.item'`.

- [ ] **Step 3: Implement `KTAItem` and sequence helpers in `erpnextkta/overrides/item.py` and register in `erpnextkta/hooks.py`**

Implementation details for `erpnextkta/overrides/item.py`:
- Constants:
  - `RAW_MATERIAL_GROUP = "HAMMADDELER"`
  - `RAW_MATERIAL_PREFIX = "100"`
  - `TOOLS_PARENT_GROUP = "930-Tools"`
  - `ITEM_CODE_DIGITS = 5`
  - `SERIES_KEY_PREFIX = "KTA-ITEM-"`
  - `TOOLS_LEAF_PREFIX_RE = re.compile(r"^(\d+)-")`
- `class KTAItem(Item)`:
  - `def autoname(self):`
    1. Resolve `prefix = _get_auto_naming_prefix(self.item_group)`.
    2. If `not prefix`: `return super().autoname()`.
    3. `raw_code = (self.item_code or "").strip()`
    4. If `frappe.flags.in_import` and `re.fullmatch(rf"{re.escape(prefix)}[0-9]{{{ITEM_CODE_DIGITS}}}", raw_code)`:
       - `_sync_series_counter(prefix, cint(raw_code[len(prefix):]))`
       - `self.item_code = raw_code`
       - `self.name = raw_code`
       - `return`
    5. If `not (self.item_name or "").strip()` and `raw_code`:
       - `self.item_name = raw_code`
    6. `generated_code = _generate_next_item_code(prefix, ITEM_CODE_DIGITS)`
    7. `self.item_code = generated_code`
    8. `self.name = generated_code`
- `_generate_next_item_code(prefix: str, digits: int = ITEM_CODE_DIGITS) -> str`:
  - `series_key = f"{SERIES_KEY_PREFIX}{prefix}"`
  - `frappe.db.sql("INSERT IGNORE INTO `tabSeries` (name, current) VALUES (%s, 0)", (series_key,))`
  - `row = frappe.db.sql("SELECT current FROM `tabSeries` WHERE name = %s FOR UPDATE", (series_key,))`
  - `series_current = cint(row[0][0]) if row and row[0] else 0`
  - `max_existing = _get_max_existing_sequence(prefix, digits)`
  - `next_seq = max(series_current, max_existing) + 1`
  - `frappe.db.sql("UPDATE `tabSeries` SET current = %s WHERE name = %s", (next_seq, series_key))`
  - Return `f"{prefix}{next_seq:0{digits}d}"`
- `_sync_series_counter(prefix: str, seq: int) -> None`:
  - `series_key = f"{SERIES_KEY_PREFIX}{prefix}"`
  - `frappe.db.sql("INSERT IGNORE INTO `tabSeries` (name, current) VALUES (%s, 0)", (series_key,))`
  - `row = frappe.db.sql("SELECT current FROM `tabSeries` WHERE name = %s FOR UPDATE", (series_key,))`
  - `series_current = cint(row[0][0]) if row and row[0] else 0`
  - If `cint(seq) > series_current`:
    - `frappe.db.sql("UPDATE `tabSeries` SET current = %s WHERE name = %s", (cint(seq), series_key))`
- Register in `erpnextkta/hooks.py` under `override_doctype_class`:
  - `"Item": "erpnextkta.overrides.item.KTAItem",`

- [ ] **Step 4: Run test to verify it passes**

Run:
`cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.tests.test_item_auto_naming`
Expected: `Ran 7 tests ... OK`.

---

### Task 2: Disable Legacy Item `Document Naming Rule` Records & Clean Up Temporary Fixture/Hook

**Files:**
- Create: `erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py`
- Modify: `erpnextkta/patches.txt`
- Modify: `erpnextkta/hooks.py` (remove `naming_rules` from `after_migrate` and ensure `Document Naming Rule` is absent from `fixtures`)
- Delete: `erpnextkta/overrides/naming_rules.py`, `erpnextkta/tests/test_item_naming_rules.py` (and confirm `erpnextkta/fixtures/document_naming_rule.json` is deleted)
- Modify: `erpnextkta/tests/test_item_auto_naming.py` (add patch & integration assertions)

**Interfaces:**
- Consumes: `KTAItem` from Task 1 (`erpnextkta/overrides/item.py`)
- Produces:
  - `erpnextkta.patches.v4_7.disable_legacy_item_naming_rules.execute()`

- [ ] **Step 1: Add failing test cases in `erpnextkta/tests/test_item_auto_naming.py`**

Add tests asserting:
1. `test_legacy_item_naming_rules_patch_disables_old_rules_idempotently`:
   - Ensures a `Document Naming Rule` for `Item` with `prefix="100"`, `prefix_digits=5`, `disabled=0` exists, runs `erpnextkta.patches.v4_7.disable_legacy_item_naming_rules.execute()` twice, and asserts `disabled == 1`.
2. `test_item_naming_rules_fixture_and_after_migrate_hook_removed`:
   - Asserts `"Document Naming Rule"` is not in `erpnextkta.hooks.fixtures`, `erpnextkta/fixtures/document_naming_rule.json` does not exist, and `"erpnextkta.overrides.naming_rules.setup_item_naming_rules"` is not in `erpnextkta.hooks.after_migrate`.

- [ ] **Step 2: Run tests to verify the new tests fail**

Run:
`cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.tests.test_item_auto_naming`
Expected: FAIL (`ModuleNotFoundError` for `disable_legacy_item_naming_rules`).

- [ ] **Step 3: Implement patch, update `patches.txt` & `hooks.py`, and remove temporary `naming_rules` files**

1. Create `erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py`:
   ```python
   import frappe

   LEGACY_ITEM_RULE_KEYS = {("100", 5), ("931", 5), ("932", 5)}


   def execute():
       """Disable legacy Item Document Naming Rules superseded by KTAItem.autoname()."""
       rules = frappe.get_all(
           "Document Naming Rule",
           filters={"document_type": "Item", "disabled": 0},
           fields=["name", "prefix", "prefix_digits"],
       )
       disabled_any = False
       for rule in rules:
           if (rule.prefix, int(rule.prefix_digits or 0)) in LEGACY_ITEM_RULE_KEYS:
               frappe.db.set_value("Document Naming Rule", rule.name, "disabled", 1)
               disabled_any = True

       if disabled_any:
           frappe.cache_manager.clear_doctype_map("Document Naming Rule", "Item")
   ```
   *(Ensure `erpnextkta/patches/v4_7/__init__.py` exists; check before creating.)*
2. Append `erpnextkta.patches.v4_7.disable_legacy_item_naming_rules` to `erpnextkta/patches.txt`.
3. Update `erpnextkta/hooks.py`:
   - Remove `"erpnextkta.overrides.naming_rules.setup_item_naming_rules",` from `after_migrate`.
   - Ensure `{"doctype": "Document Naming Rule", ...}` is removed from `fixtures`.
4. Delete `erpnextkta/overrides/naming_rules.py`, `erpnextkta/tests/test_item_naming_rules.py`, and verify `erpnextkta/fixtures/document_naming_rule.json` is deleted.

- [ ] **Step 4: Run tests to verify all tests pass**

Run:
`cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.tests.test_item_auto_naming`
Expected: `Ran 9 tests ... OK`.

---

### Task 3: Full Migration, Lint/Format Verification, and Commit

**Files:**
- Verify: `erpnextkta/overrides/item.py`, `erpnextkta/hooks.py`, `erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py`, `erpnextkta/patches.txt`, `erpnextkta/tests/test_item_auto_naming.py`

- [ ] **Step 1: Run `bench migrate` and inspect `tabDocument Naming Rule`**

Run:
```bash
cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr migrate
cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr mariadb -e "SELECT name, document_type, prefix, prefix_digits, counter, disabled FROM \`tabDocument Naming Rule\` WHERE document_type='Item';"
```
Expected: All 3 legacy `Item` rules (`7otfn1rqjq`, `ve0lv3fokn`, `vlovnm9vqo`) have `disabled = 1`.

- [ ] **Step 2: Run full test suite for `test_item_auto_naming` and `ruff` checks**

Run:
```bash
cd /home/frappe/frappe-bench && bench --site old.kta-endustri.com.tr run-tests --app erpnextkta --module erpnextkta.tests.test_item_auto_naming
/home/frappe/frappe-bench/env/bin/ruff check erpnextkta/overrides/item.py erpnextkta/hooks.py erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py erpnextkta/tests/test_item_auto_naming.py
/home/frappe/frappe-bench/env/bin/ruff format --check erpnextkta/overrides/item.py erpnextkta/hooks.py erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py erpnextkta/tests/test_item_auto_naming.py
```
Expected: All 9 tests pass (`OK`), `All checks passed!`, and `4 files already formatted`.

- [ ] **Step 3: Stage and commit**

```bash
git add -A erpnextkta/overrides/item.py erpnextkta/hooks.py erpnextkta/patches/v4_7/disable_legacy_item_naming_rules.py erpnextkta/patches.txt erpnextkta/tests/test_item_auto_naming.py erpnextkta/fixtures/document_naming_rule.json erpnextkta/overrides/naming_rules.py erpnextkta/tests/test_item_naming_rules.py
git commit -m "feat(core): override Item autoname for dynamic group coding" -m "Replace static Document Naming Rule Item fixtures with KTAItem.autoname
for exact HAMMADDELER (100xxxxx) and dynamic 930-Tools leaf groups,
preserving user-entered descriptions in item_name."
```
