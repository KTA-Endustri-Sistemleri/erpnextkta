"""Unit tests for StockReconciliation current_qty refresh and legacy SR SLE patch."""

from __future__ import annotations

from unittest.mock import patch

import frappe

from erpnextkta.overrides import stock_reconciliation as sr_override
from erpnextkta.patches.v4_22_3 import (
    fix_legacy_sr_sle_actual_qty_and_draft_current_qty as patch_mod,
)
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestStockReconciliationCurrentQty(KTAUnitTestCase):
    """Tests covering legacy SR SLE repair, batch sync, draft refresh, and validate."""

    def test_fix_legacy_sr_sle_actual_qty_updates_deltas_and_handles_missing_prev(self):
        legacy_rows = [
            frappe._dict(
                name="SLE-1",
                item_code="ITEM-1",
                warehouse="WH-A - KTA",
                batch_no="B-1",
                posting_datetime="2026-12-01 10:00:00",
                creation="2026-12-01 10:00:01",
                qty_after_transaction=25.0,
            ),
            frappe._dict(
                name="SLE-2",
                item_code="ITEM-1",
                warehouse="WH-A - KTA",
                batch_no="B-2",
                posting_datetime="2026-12-02 10:00:00",
                creation="2026-12-02 10:00:01",
                qty_after_transaction=40.0,
            ),
            frappe._dict(
                name="SLE-3",
                item_code="ITEM-1",
                warehouse="WH-A - KTA",
                batch_no="B-3",
                posting_datetime="2026-12-03 10:00:00",
                creation="2026-12-03 10:00:01",
                qty_after_transaction=40.0,
            ),
        ]
        prev_by_key = {
            ("2026-12-01 10:00:00", "2026-12-01 10:00:01"): [],
            ("2026-12-02 10:00:00", "2026-12-02 10:00:01"): [(10.0,)],
            ("2026-12-03 10:00:00", "2026-12-03 10:00:01"): [(40.0,)],
        }

        def _fake_sql(query, params=None, as_dict=False):
            if "FROM `tabStock Ledger Entry`" in query and as_dict:
                return legacy_rows
            if "SELECT qty_after_transaction" in query:
                return prev_by_key[(params[2], params[4])]
            raise AssertionError(f"Unexpected SQL: {query}")

        with (
            patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql),
            patch.object(patch_mod.frappe.db, "set_value") as mock_set_value,
        ):
            result = patch_mod._fix_legacy_sr_sle_actual_qty(dry_run=False)

        self.assertEqual(
            result,
            {"found": 2, "updated": 2, "affected_batches": ["B-1", "B-2"]},
        )
        self.assertEqual(mock_set_value.call_count, 2)
        mock_set_value.assert_any_call(
            "Stock Ledger Entry", "SLE-1", "actual_qty", 25.0, update_modified=False
        )
        mock_set_value.assert_any_call(
            "Stock Ledger Entry", "SLE-2", "actual_qty", 30.0, update_modified=False
        )

    def test_fix_legacy_sr_sle_actual_qty_dry_run_skips_writes(self):
        legacy_rows = [
            frappe._dict(
                name="SLE-1",
                item_code="ITEM-1",
                warehouse="WH-A - KTA",
                batch_no="B-1",
                posting_datetime="2026-12-01 10:00:00",
                creation="2026-12-01 10:00:01",
                qty_after_transaction=15.0,
            )
        ]

        def _fake_sql(query, params=None, as_dict=False):
            if as_dict:
                return legacy_rows
            return [(5.0,)]

        with (
            patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql),
            patch.object(patch_mod.frappe.db, "set_value") as mock_set_value,
        ):
            result = patch_mod._fix_legacy_sr_sle_actual_qty(dry_run=True)

        self.assertEqual(
            result,
            {"found": 1, "updated": 0, "affected_batches": ["B-1"]},
        )
        mock_set_value.assert_not_called()

    def test_sync_affected_batches_updates_only_divergent_batches(self):
        current_qty_map = {"B-1": 10.0, "B-2": 50.0, "B-3": 5.0}

        def _fake_get_value(_doctype, name, _fieldname):
            return current_qty_map[name]

        with (
            patch.object(
                patch_mod.frappe.db, "sql", return_value=[("B-1", 10.0), ("B-2", 35.0)]
            ),
            patch.object(patch_mod.frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(patch_mod.frappe.db, "set_value") as mock_set_value,
        ):
            result = patch_mod._sync_affected_batches({"B-1", "B-2", "B-3"}, False)

        self.assertEqual(result, {"checked": 3, "stale": 2, "updated": 2})
        self.assertEqual(mock_set_value.call_count, 2)
        mock_set_value.assert_any_call(
            "Batch", "B-2", "batch_qty", 35.0, update_modified=False
        )
        mock_set_value.assert_any_call(
            "Batch", "B-3", "batch_qty", 0.0, update_modified=False
        )

    def test_sync_affected_batches_dry_run_and_empty_set(self):
        empty_res = patch_mod._sync_affected_batches(set(), dry_run=False)
        self.assertEqual(empty_res, {"checked": 0, "updated": 0})

        with (
            patch.object(patch_mod.frappe.db, "sql", return_value=[("B-1", 20.0)]),
            patch.object(patch_mod.frappe.db, "get_value", return_value=5.0),
            patch.object(patch_mod.frappe.db, "set_value") as mock_set_value,
        ):
            result = patch_mod._sync_affected_batches({"B-1"}, dry_run=True)

        self.assertEqual(result, {"checked": 1, "stale": 1, "updated": 0})
        mock_set_value.assert_not_called()

    def test_refresh_draft_sr_current_qty_preserves_counted_fields(self):
        draft_srs = [
            frappe._dict(
                name="SR-DRAFT-1",
                posting_date="2026-12-29",
                posting_time="10:00:00",
            )
        ]
        sr_items = [
            frappe._dict(
                name="SRI-1",
                item_code="ITEM-1",
                warehouse="WH-A - KTA",
                batch_no="B-1",
                current_qty=10.0,
                current_valuation_rate=2.5,
                qty=30.0,
                amount=90.0,
            ),
            frappe._dict(
                name="SRI-2",
                item_code="ITEM-1",
                warehouse="WH-A - KTA",
                batch_no="B-2",
                current_qty=5.0,
                current_valuation_rate=4.0,
                qty=5.0,
                amount=20.0,
            ),
        ]

        def _fake_sql(query, params=None, as_dict=False):
            if "FROM `tabStock Reconciliation`" in query:
                return draft_srs
            if "SELECT" in query and "FROM `tabStock Reconciliation Item`" in query:
                if "SUM(" in query:
                    return [(40.0,)]
                return sr_items
            raise AssertionError(f"Unexpected SQL: {query}")

        with (
            patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql),
            patch.object(
                patch_mod,
                "build_posting_datetime",
                return_value="2026-12-29 10:00:00",
            ),
            patch.object(
                patch_mod,
                "get_sle_batch_warehouse_qty_map",
                return_value={("B-1", "WH-A - KTA"): 20.0, ("B-2", "WH-A - KTA"): 5.0},
            ),
            patch.object(patch_mod.frappe.db, "set_value") as mock_set_value,
        ):
            result = patch_mod._refresh_draft_sr_current_qty(dry_run=False)

        self.assertEqual(
            result,
            {
                "draft_srs_checked": 1,
                "stale_rows": 1,
                "updated_rows": 1,
                "updated_srs": ["SR-DRAFT-1"],
            },
        )
        self.assertEqual(mock_set_value.call_count, 2)
        item_call = mock_set_value.call_args_list[0]
        self.assertEqual(item_call.args[0], "Stock Reconciliation Item")
        self.assertEqual(item_call.args[1], "SRI-1")
        updated_fields = item_call.args[2]
        self.assertEqual(
            updated_fields,
            {
                "current_qty": 20.0,
                "current_amount": 50.0,
                "quantity_difference": 10.0,
                "amount_difference": 40.0,
            },
        )
        self.assertNotIn("qty", updated_fields)
        self.assertNotIn("valuation_rate", updated_fields)
        self.assertNotIn("amount", updated_fields)
        self.assertEqual(item_call.kwargs, {"update_modified": False})

        parent_call = mock_set_value.call_args_list[1]
        self.assertEqual(
            parent_call.args,
            ("Stock Reconciliation", "SR-DRAFT-1", "difference_amount", 40.0),
        )
        self.assertEqual(parent_call.kwargs, {"update_modified": False})

    def test_override_refreshes_only_eligible_batch_rows(self):
        eligible_row = frappe._dict(
            use_serial_batch_fields=1,
            batch_no="B-1",
            warehouse="WH-A - KTA",
            current_serial_and_batch_bundle=None,
            current_qty=10.0,
            qty=25.0,
            valuation_rate=99.0,
        )
        bundled_row = frappe._dict(
            use_serial_batch_fields=1,
            batch_no="B-2",
            warehouse="WH-A - KTA",
            current_serial_and_batch_bundle="SBB-001",
            current_qty=10.0,
            qty=25.0,
            valuation_rate=99.0,
        )
        doc = sr_override.StockReconciliation.__new__(sr_override.StockReconciliation)
        doc.name = "SR-001"
        doc.docstatus = 0
        doc.purpose = "Stock Reconciliation"
        doc.posting_date = "2026-12-29"
        doc.posting_time = "11:00:00"
        doc.items = [eligible_row, bundled_row]

        with (
            patch.object(
                sr_override,
                "build_posting_datetime",
                return_value="2026-12-29 11:00:00",
            ),
            patch.object(
                sr_override,
                "get_sle_batch_warehouse_qty_map",
                return_value={("B-1", "WH-A - KTA"): 18.0},
            ) as mock_qty_map,
        ):
            doc._refresh_stale_batch_current_qty()

        mock_qty_map.assert_called_once_with(
            {("B-1", "WH-A - KTA")},
            posting_datetime="2026-12-29 11:00:00",
            exclude_voucher_no="SR-001",
        )
        self.assertEqual(eligible_row.current_qty, 18.0)
        self.assertEqual(eligible_row.qty, 25.0)
        self.assertEqual(eligible_row.valuation_rate, 99.0)
        self.assertEqual(bundled_row.current_qty, 10.0)

    def test_override_skips_opening_stock_and_cancelled_docs(self):
        row = frappe._dict(
            use_serial_batch_fields=1,
            batch_no="B-1",
            warehouse="WH-A - KTA",
            current_serial_and_batch_bundle=None,
            current_qty=10.0,
        )
        with patch.object(sr_override, "get_sle_batch_warehouse_qty_map") as mock_map:
            for docstatus, purpose in (
                (0, "Opening Stock"),
                (2, "Stock Reconciliation"),
            ):
                doc = sr_override.StockReconciliation.__new__(
                    sr_override.StockReconciliation
                )
                doc.name = "SR-SKIP"
                doc.docstatus = docstatus
                doc.purpose = purpose
                doc.posting_date = "2026-12-29"
                doc.posting_time = "11:00:00"
                doc.items = [row]
                doc._refresh_stale_batch_current_qty()

        mock_map.assert_not_called()
        self.assertEqual(row.current_qty, 10.0)

    def test_get_sle_batch_warehouse_qty_map_uses_filters_and_ignores_extra_pairs(self):
        captured = {}

        def _fake_sql(query, params=None):
            captured["query"] = query
            captured["params"] = params
            return [
                ("B-1", "WH-A - KTA", 12.5),
                ("B-1", "WH-B - KTA", 99.0),
            ]

        with patch.object(sr_override.frappe.db, "sql", side_effect=_fake_sql):
            qty_map = sr_override.get_sle_batch_warehouse_qty_map(
                {("B-1", "WH-A - KTA"), ("B-2", "WH-B - KTA")},
                posting_datetime="2026-12-29 12:00:00",
                exclude_voucher_no="SR-001",
            )

        self.assertEqual(qty_map, {("B-1", "WH-A - KTA"): 12.5})
        self.assertIn("sle.posting_datetime <= %(pdt)s", captured["query"])
        self.assertIn("sle.voucher_no != %(exclude_voucher)s", captured["query"])
        self.assertEqual(
            captured["params"],
            {
                "batches": ("B-1", "B-2"),
                "warehouses": ("WH-A - KTA", "WH-B - KTA"),
                "pdt": "2026-12-29 12:00:00",
                "exclude_voucher": "SR-001",
            },
        )
