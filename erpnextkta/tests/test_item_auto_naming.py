from pathlib import Path

import frappe
from frappe.utils import cint

from erpnextkta import hooks
from erpnextkta.tests.test_utils import KTABaseTestCase


class TestKTAItemAutoNaming(KTABaseTestCase):
    """Tests for KTAItem.autoname() dynamic group-based Item coding."""

    def setUp(self):
        super().setUp()
        self._disable_active_item_naming_rules()
        self._ensure_item_groups()

    def _disable_active_item_naming_rules(self):
        active_rules = frappe.get_all(
            "Document Naming Rule",
            filters={"document_type": "Item", "disabled": 0},
            pluck="name",
        )
        for name in active_rules:
            frappe.db.set_value("Document Naming Rule", name, "disabled", 1)
        frappe.cache_manager.clear_doctype_map("Document Naming Rule", "Item")
        self.addCleanup(
            frappe.cache_manager.clear_doctype_map, "Document Naming Rule", "Item"
        )

    def _ensure_item_groups(self):
        root_group = (
            "All Item Groups"
            if frappe.db.exists("Item Group", "All Item Groups")
            else (
                frappe.db.get_value(
                    "Item Group",
                    {"is_group": 1, "parent_item_group": ("in", ["", None])},
                    "name",
                )
                or "All Item Groups"
            )
        )
        if root_group == "All Item Groups":
            self._ensure_item_group("All Item Groups", is_group=1, parent_item_group="")
        self._ensure_item_group("HAMMADDELER", is_group=1, parent_item_group=root_group)
        self._ensure_item_group("930-Tools", is_group=1, parent_item_group=root_group)
        self._ensure_item_group(
            "931-Hand Crimping Tools", is_group=0, parent_item_group="930-Tools"
        )
        self._ensure_item_group(
            "932-Insertion & Extraction Tools",
            is_group=0,
            parent_item_group="930-Tools",
        )
        self._ensure_item_group(
            "933-Test Crimper", is_group=0, parent_item_group="930-Tools"
        )
        self._ensure_item_group(
            "Special Tools", is_group=0, parent_item_group="930-Tools"
        )
        self._ensure_item_group(
            "150-Terminals", is_group=0, parent_item_group="HAMMADDELER"
        )
        self._ensure_item_group(
            "_Test RM Nested Group", is_group=1, parent_item_group="HAMMADDELER"
        )
        self._ensure_item_group(
            "_Test RM Nested Leaf",
            is_group=0,
            parent_item_group="_Test RM Nested Group",
        )
        self._ensure_item_group(
            "_Test Unrelated Leaf", is_group=0, parent_item_group=root_group
        )

    def _ensure_item_group(
        self, name: str, *, is_group: int, parent_item_group: str
    ) -> None:
        if frappe.db.exists("Item Group", name):
            return
        frappe.get_doc(
            {
                "doctype": "Item Group",
                "item_group_name": name,
                "is_group": is_group,
                "parent_item_group": parent_item_group,
            }
        ).insert(ignore_permissions=True)

    def _insert_item(
        self,
        *,
        item_group: str,
        item_code: str,
        item_name: str = "",
        skip_auto_naming: bool = False,
    ) -> frappe.model.document.Document:
        doc = frappe.get_doc(
            {
                "doctype": "Item",
                "item_code": item_code,
                "item_name": item_name,
                "item_group": item_group,
                "is_stock_item": 1,
                "stock_uom": "Nos",
            }
        )
        if skip_auto_naming:
            doc.flags.kta_skip_auto_naming = True
        doc.insert(ignore_permissions=True)
        return doc

    def test_hammaddeler_auto_generates_code_and_preserves_description_as_item_name(
        self,
    ):
        doc = self._insert_item(
            item_group="HAMMADDELER",
            item_code="4x12 YSB Vida",
            item_name="",
        )
        self.assertRegex(doc.name, r"^100\d{5}$")
        self.assertEqual(doc.item_code, doc.name)
        self.assertEqual(doc.item_name, "4x12 YSB Vida")

    def test_930_tools_leaf_groups_931_932_and_future_933_auto_generate_codes(self):
        doc_931 = self._insert_item(
            item_group="931-Hand Crimping Tools",
            item_code="Crimping Plier 931",
            item_name="",
        )
        doc_932 = self._insert_item(
            item_group="932-Insertion & Extraction Tools",
            item_code="Extraction Tool 932",
            item_name="",
        )
        doc_933_first = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper Model A",
            item_name="",
        )
        doc_933_second = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper Model B",
            item_name="",
        )

        self.assertRegex(doc_931.name, r"^931\d{5}$")
        self.assertEqual(doc_931.item_code, doc_931.name)
        self.assertEqual(doc_931.item_name, "Crimping Plier 931")

        self.assertRegex(doc_932.name, r"^932\d{5}$")
        self.assertEqual(doc_932.item_code, doc_932.name)
        self.assertEqual(doc_932.item_name, "Extraction Tool 932")

        self.assertRegex(doc_933_first.name, r"^933\d{5}$")
        self.assertEqual(doc_933_first.item_code, doc_933_first.name)
        self.assertEqual(doc_933_first.item_name, "Crimper Model A")

        self.assertRegex(doc_933_second.name, r"^933\d{5}$")
        self.assertEqual(
            cint(doc_933_second.name[3:]), cint(doc_933_first.name[3:]) + 1
        )

    def test_non_numeric_leaf_under_930_tools_falls_back_to_manual_code(self):
        doc = self._insert_item(
            item_group="Special Tools",
            item_code="MANUAL-TOOL-01",
            item_name="Manual Special Tool",
        )
        self.assertEqual(doc.name, "MANUAL-TOOL-01")
        self.assertEqual(doc.item_code, "MANUAL-TOOL-01")

    def test_hammaddeler_leaf_subgroups_auto_generate_100_code(self):
        terminal_doc = self._insert_item(
            item_group="150-Terminals",
            item_code="Terminal 150 Description",
            item_name="",
        )
        nested_doc = self._insert_item(
            item_group="_Test RM Nested Leaf",
            item_code="Nested RM Description",
            item_name="",
        )

        self.assertRegex(terminal_doc.name, r"^100\d{5}$")
        self.assertEqual(terminal_doc.item_code, terminal_doc.name)
        self.assertEqual(terminal_doc.item_name, "Terminal 150 Description")

        self.assertRegex(nested_doc.name, r"^100\d{5}$")
        self.assertEqual(nested_doc.item_code, nested_doc.name)
        self.assertEqual(nested_doc.item_name, "Nested RM Description")
        self.assertEqual(cint(nested_doc.name[3:]), cint(terminal_doc.name[3:]) + 1)

    def test_parent_930_tools_and_unrelated_groups_keep_manual_code(self):
        parent_doc = self._insert_item(
            item_group="930-Tools",
            item_code="MANUAL-930-PARENT",
            item_name="Manual 930 Parent Item",
        )
        unrelated_doc = self._insert_item(
            item_group="_Test Unrelated Leaf",
            item_code="MANUAL-UNRELATED-01",
            item_name="Manual Unrelated Item",
        )

        self.assertEqual(parent_doc.name, "MANUAL-930-PARENT")
        self.assertEqual(parent_doc.item_code, "MANUAL-930-PARENT")
        self.assertEqual(unrelated_doc.name, "MANUAL-UNRELATED-01")
        self.assertEqual(unrelated_doc.item_code, "MANUAL-UNRELATED-01")

    def test_skip_auto_naming_flag_preserves_manual_code(self):
        doc = self._insert_item(
            item_group="150-Terminals",
            item_code="MANUAL-SKIP-FLAG-01",
            item_name="Manual Skip Flag Item",
            skip_auto_naming=True,
        )

        self.assertEqual(doc.name, "MANUAL-SKIP-FLAG-01")
        self.assertEqual(doc.item_code, "MANUAL-SKIP-FLAG-01")

    def test_in_import_preserves_valid_code_and_advances_series(self):
        prev_in_import = getattr(frappe.flags, "in_import", False)
        frappe.flags.in_import = True
        try:
            imported_doc = self._insert_item(
                item_group="HAMMADDELER",
                item_code="10098765",
                item_name="Imported Raw Material",
            )
        finally:
            frappe.flags.in_import = prev_in_import

        self.assertEqual(imported_doc.name, "10098765")
        self.assertEqual(imported_doc.item_code, "10098765")

        next_doc = self._insert_item(
            item_group="HAMMADDELER",
            item_code="Next Raw Material",
            item_name="",
        )
        self.assertEqual(next_doc.name, "10098766")
        self.assertEqual(next_doc.item_code, "10098766")
        self.assertEqual(next_doc.item_name, "Next Raw Material")

    def test_reclaims_latest_deleted_code_without_backfilling_middle_gaps_and_self_heals(
        self,
    ):
        item_a = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper A",
            item_name="",
        )
        frappe.delete_doc("Item", item_a.name, ignore_permissions=True)

        item_b = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper B",
            item_name="",
        )
        self.assertEqual(item_b.name, item_a.name)

        item_c = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper C",
            item_name="",
        )
        self.assertEqual(cint(item_c.name[3:]), cint(item_b.name[3:]) + 1)

        frappe.delete_doc("Item", item_b.name, ignore_permissions=True)

        item_d = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper D",
            item_name="",
        )
        self.assertEqual(cint(item_d.name[3:]), cint(item_c.name[3:]) + 1)

        prev_in_import = getattr(frappe.flags, "in_import", False)
        frappe.flags.in_import = True
        try:
            imported_doc = self._insert_item(
                item_group="933-Test Crimper",
                item_code="93300500",
                item_name="Imported Higher Crimper",
            )
        finally:
            frappe.flags.in_import = prev_in_import

        self.assertEqual(imported_doc.name, "93300500")

        item_e = self._insert_item(
            item_group="933-Test Crimper",
            item_code="Crimper E",
            item_name="",
        )
        self.assertEqual(item_e.name, "93300501")

    def test_explicit_item_name_is_not_overwritten_by_item_code_text(self):
        doc = self._insert_item(
            item_group="HAMMADDELER",
            item_code="temp text",
            item_name="Explicit Name",
        )
        self.assertEqual(doc.item_name, "Explicit Name")
        self.assertRegex(doc.name, r"^100\d{5}$")
        self.assertEqual(doc.item_code, doc.name)

    def test_legacy_item_naming_rules_patch_disables_old_rules_idempotently(self):
        rule_name = frappe.db.get_value(
            "Document Naming Rule",
            {"document_type": "Item", "prefix": "100", "prefix_digits": 5},
            "name",
        )
        if rule_name:
            frappe.db.set_value("Document Naming Rule", rule_name, "disabled", 0)
        else:
            rule_doc = frappe.get_doc(
                {
                    "doctype": "Document Naming Rule",
                    "document_type": "Item",
                    "prefix": "100",
                    "prefix_digits": 5,
                    "priority": 0,
                    "disabled": 0,
                    "counter": 0,
                    "conditions": [
                        {
                            "field": "item_group",
                            "condition": "=",
                            "value": "HAMMADDELER",
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            rule_name = rule_doc.name

        from erpnextkta.patches.v4_7.disable_legacy_item_naming_rules import execute

        execute()
        execute()

        self.assertEqual(
            cint(frappe.db.get_value("Document Naming Rule", rule_name, "disabled")),
            1,
        )

    def test_item_naming_rules_fixture_and_after_migrate_hook_removed(self):
        has_naming_rule_fixture = any(
            entry == "Document Naming Rule"
            or (
                isinstance(entry, dict)
                and entry.get("doctype") == "Document Naming Rule"
            )
            for entry in hooks.fixtures
        )
        self.assertFalse(has_naming_rule_fixture)

        fixture_path = (
            Path(__file__).resolve().parents[1]
            / "fixtures"
            / "document_naming_rule.json"
        )
        self.assertFalse(fixture_path.exists())

        self.assertNotIn(
            "erpnextkta.overrides.naming_rules.setup_item_naming_rules",
            getattr(hooks, "after_migrate", []),
        )
