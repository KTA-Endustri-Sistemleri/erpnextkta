"""Unit tests for v4_22_1 restore_missing_stock_labels idempotent patch."""

from unittest.mock import patch

from erpnextkta.patches.v4_22_1 import restore_missing_stock_labels as patch_mod
from erpnextkta.tests.test_utils import KTAUnitTestCase


def _route_sql(
    *,
    existing_labels=None,
    draft_sri=None,
    draft_sabb=None,
    sle_rows=None,
    sbe_rows=None,
):
    """Build a fake frappe.db.sql side_effect keyed on query signatures."""

    def _fake_sql(query, params=None, as_dict=False):
        if "FROM `tabKTA Stock Label`" in query:
            return existing_labels or []
        if "FROM `tabStock Reconciliation Item` sri" in query:
            return draft_sri or []
        if (
            "FROM `tabSerial and Batch Entry` sabe" in query
            and "sabb.voucher_type = 'Stock Reconciliation'" in query
        ):
            return draft_sabb or []
        if "FROM `tabStock Ledger Entry`" in query:
            return sle_rows or []
        if (
            "FROM `tabSerial and Batch Entry` sabe" in query
            and "sabb.docstatus = 1" in query
        ):
            return sbe_rows or []
        raise AssertionError(f"Unexpected SQL query in test: {query}")

    return _fake_sql


class TestRestoreMissingStockLabelsPatch(KTAUnitTestCase):
    """Unit tests covering draft SR recovery, ledger recovery, idempotency, and safety."""

    def test_returns_zeros_when_label_table_missing(self):
        with (
            patch.object(patch_mod.frappe.db, "table_exists", return_value=False),
            patch.object(patch_mod, "upsert_box_label") as mock_upsert,
        ):
            result = patch_mod.execute()

        self.assertEqual(
            result, {"draft_sr_restored": 0, "ledger_restored": 0, "errors": 0}
        )
        mock_upsert.assert_not_called()

    def test_restores_draft_sr_single_and_multi_warehouse_batches(self):
        fake_sql = _route_sql(
            existing_labels=[
                {"batch": "EXIST010001", "sut_barcode": "EXIST010001"},
                {"batch": None, "sut_barcode": "EXIST020001"},
            ],
            draft_sri=[
                {
                    "item_code": "ITEM-1",
                    "batch_no": "ABC12340001",
                    "warehouse": "WH-A - KTA",
                    "qty": 50.0,
                    "sr_name": "SR-0001",
                    "posting_date": "2026-12-20",
                },
                # Duplicate batch in another draft SR row should be ignored
                {
                    "item_code": "ITEM-1",
                    "batch_no": "ABC12340001",
                    "warehouse": "WH-B - KTA",
                    "qty": 99.0,
                    "sr_name": "SR-0002",
                    "posting_date": "2026-12-21",
                },
                # Existing by batch & sut_barcode must be skipped
                {
                    "item_code": "ITEM-1",
                    "batch_no": "EXIST010001",
                    "warehouse": "WH-A - KTA",
                    "qty": 10.0,
                    "sr_name": "SR-0001",
                    "posting_date": "2026-12-20",
                },
                {
                    "item_code": "ITEM-1",
                    "batch_no": "EXIST020001",
                    "warehouse": "WH-A - KTA",
                    "qty": 10.0,
                    "sr_name": "SR-0001",
                    "posting_date": "2026-12-20",
                },
                # Legacy batch must be skipped
                {
                    "item_code": "ITEM-1",
                    "batch_no": "LEGACY-BATCH-01",
                    "warehouse": "WH-A - KTA",
                    "qty": 10.0,
                    "sr_name": "SR-0001",
                    "posting_date": "2026-12-20",
                },
            ],
            draft_sabb=[
                {
                    "item_code": "ITEM-2",
                    "batch_no": "XYZ98760002",
                    "warehouse": "WH-B - KTA",
                    "qty": 30.0,
                    "sr_name": "SR-0003",
                    "posting_date": "2026-12-22",
                },
            ],
            # Ensure Stage 2 doesn't duplicate Stage 1 batch
            sle_rows=[
                {
                    "item_code": "ITEM-1",
                    "batch_no": "ABC12340001",
                    "warehouse": "WH-A - KTA",
                    "qty": 50.0,
                },
            ],
        )

        multi_ctx = {
            "ABC12340001": {
                "is_multi_warehouse": False,
                "total_batch_qty": 50.0,
            },
            "XYZ98760002": {
                "is_multi_warehouse": True,
                "total_batch_qty": 85.0,
            },
        }

        with (
            patch.object(patch_mod.frappe.db, "table_exists", return_value=True),
            patch.object(patch_mod.frappe.db, "sql", side_effect=fake_sql),
            patch.object(
                patch_mod,
                "_load_multi_warehouse_batch_context",
                return_value=multi_ctx,
            ) as mock_multi_ctx,
            patch.object(patch_mod, "upsert_box_label") as mock_upsert,
            patch.object(patch_mod.frappe, "enqueue") as mock_enqueue,
            patch(
                "erpnextkta.kta_stock.label_manager.enqueue_print_labels_by_names"
            ) as mock_print_names,
            patch(
                "erpnextkta.kta_stock.label_manager.enqueue_ordered_print_batches"
            ) as mock_print_batches,
            patch("erpnextkta.kta_stock.label_manager.LabelPrinter") as mock_printer,
            patch.dict(patch_mod.frappe.flags, {"in_test": True}),
        ):
            result = patch_mod.execute()

        self.assertEqual(
            result, {"draft_sr_restored": 2, "ledger_restored": 0, "errors": 0}
        )
        mock_multi_ctx.assert_called_once()
        self.assertCountEqual(
            mock_multi_ctx.call_args[0][0], ["ABC12340001", "XYZ98760002"]
        )
        self.assertEqual(mock_upsert.call_count, 2)
        mock_upsert.assert_any_call(
            item_code="ITEM-1",
            batch_no="ABC12340001",
            qty=50.0,
            target_warehouse="WH-A - KTA",
            reference_doctype="Stock Reconciliation",
            reference_name="SR-0001",
            posting_date="2026-12-20",
            fallback_ref="SAYIM",
        )
        mock_upsert.assert_any_call(
            item_code="ITEM-2",
            batch_no="XYZ98760002",
            qty=85.0,
            target_warehouse="WH-B - KTA",
            reference_doctype="Stock Reconciliation",
            reference_name="SR-0003",
            posting_date="2026-12-22",
            fallback_ref="SAYIM",
        )
        mock_enqueue.assert_not_called()
        mock_print_names.assert_not_called()
        mock_print_batches.assert_not_called()
        mock_printer.assert_not_called()

    def test_restores_positive_ledger_batches_and_skips_zero_and_legacy(self):
        fake_sql = _route_sql(
            existing_labels=[{"batch": "EXIST030001", "sut_barcode": None}],
            sle_rows=[
                # Active multi-WH batch (e.g. deleted İş Emri Etiketi): WH-MAIN has 40, WH-LINE has 15
                {
                    "item_code": "FG-001",
                    "batch_no": "WO123450001",
                    "warehouse": "WH-MAIN - KTA",
                    "qty": 40.0,
                },
                {
                    "item_code": "FG-001",
                    "batch_no": "WO123450001",
                    "warehouse": "WH-LINE - KTA",
                    "qty": 15.0,
                },
                # Zeroed out via SABB outward entry -> must be skipped
                {
                    "item_code": "RM-001",
                    "batch_no": "ZERO1230001",
                    "warehouse": "WH-MAIN - KTA",
                    "qty": 25.0,
                },
                # Already labeled -> must be skipped
                {
                    "item_code": "RM-002",
                    "batch_no": "EXIST030001",
                    "warehouse": "WH-MAIN - KTA",
                    "qty": 100.0,
                },
                # Legacy batch -> must be skipped
                {
                    "item_code": "RM-003",
                    "batch_no": "OLD_LOT_99",
                    "warehouse": "WH-MAIN - KTA",
                    "qty": 50.0,
                },
            ],
            sbe_rows=[
                # Adds +60 to WH-LINE for WO123450001 -> WH-LINE becomes 75 (> WH-MAIN 40), total 115
                {
                    "item_code": "FG-001",
                    "batch_no": "WO123450001",
                    "warehouse": "WH-LINE - KTA",
                    "qty": 60.0,
                },
                # Cancels ZERO1230001 in WH-MAIN -> net 0
                {
                    "item_code": "RM-001",
                    "batch_no": "ZERO1230001",
                    "warehouse": "WH-MAIN - KTA",
                    "qty": -25.0,
                },
            ],
        )

        with (
            patch.object(patch_mod.frappe.db, "table_exists", return_value=True),
            patch.object(patch_mod.frappe.db, "sql", side_effect=fake_sql),
            patch.object(patch_mod, "upsert_box_label") as mock_upsert,
            patch.object(patch_mod.frappe, "enqueue") as mock_enqueue,
            patch.dict(patch_mod.frappe.flags, {"in_test": True}),
        ):
            result = patch_mod.execute()

        self.assertEqual(
            result, {"draft_sr_restored": 0, "ledger_restored": 1, "errors": 0}
        )
        mock_upsert.assert_called_once_with(
            item_code="FG-001",
            batch_no="WO123450001",
            qty=115.0,
            target_warehouse="WH-LINE - KTA",
            fallback_ref="SAYIM",
        )
        mock_enqueue.assert_not_called()

    def test_single_row_error_is_logged_without_aborting_patch(self):
        fake_sql = _route_sql(
            draft_sri=[
                {
                    "item_code": "ITEM-ERR",
                    "batch_no": "ERR12340001",
                    "warehouse": "WH-A - KTA",
                    "qty": 10.0,
                    "sr_name": "SR-0010",
                    "posting_date": "2026-12-20",
                },
                {
                    "item_code": "ITEM-OK",
                    "batch_no": "OKK12340001",
                    "warehouse": "WH-A - KTA",
                    "qty": 20.0,
                    "sr_name": "SR-0010",
                    "posting_date": "2026-12-20",
                },
            ],
            sle_rows=[
                {
                    "item_code": "ITEM-LERR",
                    "batch_no": "LER12340001",
                    "warehouse": "WH-A - KTA",
                    "qty": 5.0,
                },
                {
                    "item_code": "ITEM-LOK",
                    "batch_no": "LOK12340001",
                    "warehouse": "WH-A - KTA",
                    "qty": 12.0,
                },
            ],
        )

        def _upsert_side_effect(**kwargs):
            if kwargs["batch_no"] in ("ERR12340001", "LER12340001"):
                raise RuntimeError("Simulated DB error")
            return f"LBL-{kwargs['batch_no']}"

        with (
            patch.object(patch_mod.frappe.db, "table_exists", return_value=True),
            patch.object(patch_mod.frappe.db, "sql", side_effect=fake_sql),
            patch.object(
                patch_mod, "_load_multi_warehouse_batch_context", return_value={}
            ),
            patch.object(
                patch_mod, "upsert_box_label", side_effect=_upsert_side_effect
            ) as mock_upsert,
            patch.object(patch_mod.frappe, "log_error") as mock_log_error,
            patch.dict(patch_mod.frappe.flags, {"in_test": True}),
        ):
            result = patch_mod.execute()

        self.assertEqual(
            result, {"draft_sr_restored": 1, "ledger_restored": 1, "errors": 2}
        )
        self.assertEqual(mock_upsert.call_count, 4)
        self.assertEqual(mock_log_error.call_count, 2)

    def test_second_execution_with_restored_labels_is_idempotent(self):
        created_labels: list[dict] = []

        def _upsert_side_effect(**kwargs):
            created_labels.append(
                {"batch": kwargs["batch_no"], "sut_barcode": kwargs["batch_no"]}
            )
            return f"LBL-{kwargs['batch_no']}"

        def _fake_sql(query, params=None, as_dict=False):
            return _route_sql(
                existing_labels=list(created_labels),
                draft_sri=[
                    {
                        "item_code": "ITEM-1",
                        "batch_no": "IDEM1230001",
                        "warehouse": "WH-A - KTA",
                        "qty": 10.0,
                        "sr_name": "SR-0099",
                        "posting_date": "2026-12-20",
                    }
                ],
                sle_rows=[
                    {
                        "item_code": "ITEM-2",
                        "batch_no": "IDEM4560001",
                        "warehouse": "WH-A - KTA",
                        "qty": 15.0,
                    }
                ],
            )(query, params=params, as_dict=as_dict)

        with (
            patch.object(patch_mod.frappe.db, "table_exists", return_value=True),
            patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql),
            patch.object(
                patch_mod, "_load_multi_warehouse_batch_context", return_value={}
            ),
            patch.object(
                patch_mod, "upsert_box_label", side_effect=_upsert_side_effect
            ) as mock_upsert,
            patch.dict(patch_mod.frappe.flags, {"in_test": True}),
        ):
            first = patch_mod.execute()
            second = patch_mod.execute()

        self.assertEqual(
            first, {"draft_sr_restored": 1, "ledger_restored": 1, "errors": 0}
        )
        self.assertEqual(
            second, {"draft_sr_restored": 0, "ledger_restored": 0, "errors": 0}
        )
        self.assertEqual(mock_upsert.call_count, 2)
