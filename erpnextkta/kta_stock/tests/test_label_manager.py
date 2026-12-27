from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import flt, nowdate

from erpnextkta.kta_stock.label_manager import LabelPrinter, print_stock_entry_labels
from erpnextkta.kta_stock.setup import setup
from erpnextkta.tests.test_utils import KTABaseTestCase, KTAUnitTestCase


class TestLabelManager(KTAUnitTestCase):
    def setUp(self):
        super().setUp()
        if not hasattr(frappe, "local"):
            frappe.local = MagicMock()
        self.mock_db = MagicMock()
        self._orig_db = getattr(frappe.local, "db", None)
        frappe.local.db = self.mock_db
        self._orig_system_settings = getattr(frappe.local, "system_settings", None)
        frappe.local.system_settings = frappe._dict({"time_zone": "Europe/Istanbul"})

    def tearDown(self):
        frappe.local.db = self._orig_db
        if self._orig_system_settings is None:
            if hasattr(frappe.local, "system_settings"):
                delattr(frappe.local, "system_settings")
        else:
            frappe.local.system_settings = self._orig_system_settings
        super().tearDown()

    def test_get_details_of_wo_for_label_fallback_when_packaging_qty_missing(self):
        """Packaging quantity missing or <= 0 should return 0.0 without throwing an error."""
        mock_wo = MagicMock()
        mock_wo.name = "MFG-WO-TEST-001"
        mock_wo.description = "Test Product Description"
        mock_wo.stock_uom = "Nos"
        mock_wo.production_item = "ITEM-TEST-001"
        mock_wo.qty = 50.0
        mock_wo.bom_no = "BOM-TEST-001"

        mock_bom = MagicMock()
        mock_bom.get.return_value = "01"

        self.mock_db.get_value.return_value = None  # No packaging qty defined

        with (
            patch("erpnextkta.kta_stock.label_manager.frappe.get_doc") as mock_get_doc,
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_meta"
            ) as mock_get_meta,
        ):
            mock_get_doc.side_effect = lambda dt, name: (
                mock_wo if dt == "Work Order" else mock_bom
            )
            mock_get_meta.return_value.has_field.return_value = True

            details = LabelPrinter.get_details_of_wo_for_label("MFG-WO-TEST-001")

        self.assertIsNotNone(details)
        self.assertEqual(details["work_order"], "MFG-WO-TEST-001")
        self.assertEqual(details["musteri_paketleme_miktari"], 0.0)
        self.assertEqual(details["material_index"], "01")

    def test_get_details_of_wo_for_label_custom_packaging_qty(self):
        """When packaging quantity is positive, it should be used."""
        mock_wo = MagicMock()
        mock_wo.name = "MFG-WO-TEST-002"
        mock_wo.description = "Test Product Description"
        mock_wo.stock_uom = "Nos"
        mock_wo.production_item = "ITEM-TEST-002"
        mock_wo.qty = 100.0
        mock_wo.bom_no = "BOM-TEST-002"

        mock_bom = MagicMock()
        mock_bom.get.return_value = "02"

        self.mock_db.get_value.return_value = 25.0

        with (
            patch("erpnextkta.kta_stock.label_manager.frappe.get_doc") as mock_get_doc,
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_meta"
            ) as mock_get_meta,
        ):
            mock_get_doc.side_effect = lambda dt, name: (
                mock_wo if dt == "Work Order" else mock_bom
            )
            mock_get_meta.return_value.has_field.return_value = True

            details = LabelPrinter.get_details_of_wo_for_label("MFG-WO-TEST-002")

        self.assertIsNotNone(details)
        self.assertEqual(details["musteri_paketleme_miktari"], 25.0)

    @patch.object(LabelPrinter, "_create_and_send_wo_label")
    def test_print_calculated_packs_fallback_to_entry_qty(self, mock_create_and_send):
        """When packaging quantity <= 0, single label with full entry qty should be printed."""
        mock_stock_entry_detail = MagicMock(qty=75.0)
        work_order_details = {
            "work_order": "MFG-WO-TEST-003",
            "production_item": "ITEM-TEST-003",
            "musteri_paketleme_miktari": 0,
        }

        LabelPrinter._print_calculated_packs(
            stock_entry_detail_doc=mock_stock_entry_detail,
            work_order_details=work_order_details,
            stock_entry_name="MAT-STE-TEST-001",
            stock_entry_doc=MagicMock(),
            destination_warehouse="Stores - TC",
            base_batch_no="BATCH-001",
            zebra_printer=MagicMock(),
            label_template="İş Emri Etiketi",
        )

        self.assertEqual(mock_create_and_send.call_count, 1)
        args, _ = mock_create_and_send.call_args
        self.assertEqual(args[5], 75.0)  # pack_qty equals entry_qty
        self.assertEqual(args[6], "BATCH-0010001")  # sut_code

    @patch.object(LabelPrinter, "_create_and_send_wo_label")
    def test_print_calculated_packs_with_packs_and_remainder(
        self, mock_create_and_send
    ):
        """Calculates correct number of packs and remainder pack."""
        mock_stock_entry_detail = MagicMock(qty=25.0)
        work_order_details = {
            "work_order": "MFG-WO-TEST-004",
            "production_item": "ITEM-TEST-004",
            "musteri_paketleme_miktari": 10.0,
        }

        LabelPrinter._print_calculated_packs(
            stock_entry_detail_doc=mock_stock_entry_detail,
            work_order_details=work_order_details,
            stock_entry_name="MAT-STE-TEST-002",
            stock_entry_doc=MagicMock(),
            destination_warehouse="Stores - TC",
            base_batch_no="BATCH-002",
            zebra_printer=MagicMock(),
            label_template="İş Emri Etiketi",
        )

        # 2 packs of 10, 1 remainder of 5 -> total 3 calls
        self.assertEqual(mock_create_and_send.call_count, 3)
        calls = mock_create_and_send.call_args_list
        self.assertEqual(calls[0][0][5], 10.0)
        self.assertEqual(calls[0][0][6], "BATCH-0020001")
        self.assertEqual(calls[1][0][5], 10.0)
        self.assertEqual(calls[1][0][6], "BATCH-0020002")
        self.assertEqual(calls[2][0][5], 5.0)
        self.assertEqual(calls[2][0][6], "BATCH-0020003")

    @patch.object(LabelPrinter, "_create_and_send_wo_label")
    def test_print_calculated_packs_exact_division(self, mock_create_and_send):
        """When entry qty divides packaging qty evenly, exact number of packs without remainder is printed."""
        mock_stock_entry_detail = MagicMock(qty=20.0)
        work_order_details = {
            "work_order": "MFG-WO-TEST-005",
            "production_item": "ITEM-TEST-005",
            "musteri_paketleme_miktari": 10.0,
        }

        LabelPrinter._print_calculated_packs(
            stock_entry_detail_doc=mock_stock_entry_detail,
            work_order_details=work_order_details,
            stock_entry_name="MAT-STE-TEST-003",
            stock_entry_doc=MagicMock(),
            destination_warehouse="Stores - TC",
            base_batch_no="BATCH-003",
            zebra_printer=MagicMock(),
            label_template="İş Emri Etiketi",
        )

        # 2 packs of 10, 0 remainder -> total 2 calls
        self.assertEqual(mock_create_and_send.call_count, 2)
        calls = mock_create_and_send.call_args_list
        self.assertEqual(calls[0][0][5], 10.0)
        self.assertEqual(calls[0][0][6], "BATCH-0030001")
        self.assertEqual(calls[1][0][5], 10.0)
        self.assertEqual(calls[1][0][6], "BATCH-0030002")

    @patch.object(LabelPrinter, "_create_and_send_wo_label")
    def test_print_calculated_packs_entry_qty_smaller_than_pack_qty(
        self, mock_create_and_send
    ):
        """When entry qty is smaller than packaging qty, single remainder label is printed."""
        mock_stock_entry_detail = MagicMock(qty=7.0)
        work_order_details = {
            "work_order": "MFG-WO-TEST-006",
            "production_item": "ITEM-TEST-006",
            "musteri_paketleme_miktari": 20.0,
        }

        LabelPrinter._print_calculated_packs(
            stock_entry_detail_doc=mock_stock_entry_detail,
            work_order_details=work_order_details,
            stock_entry_name="MAT-STE-TEST-004",
            stock_entry_doc=MagicMock(),
            destination_warehouse="Stores - TC",
            base_batch_no="BATCH-004",
            zebra_printer=MagicMock(),
            label_template="İş Emri Etiketi",
        )

        # 0 full packs, 1 remainder of 7.0 -> total 1 call
        self.assertEqual(mock_create_and_send.call_count, 1)
        args, _ = mock_create_and_send.call_args
        self.assertEqual(args[5], 7.0)
        self.assertEqual(args[6], "BATCH-0040001")

    def test_enqueue_print_labels_by_names_parses_json_and_skips_empty(self):
        """enqueue_print_labels_by_names parses JSON input, handles empty input, and enqueues batch job."""
        from erpnextkta.kta_stock.label_manager import enqueue_print_labels_by_names

        with patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue:
            empty_res = enqueue_print_labels_by_names([])
            self.assertEqual(empty_res, {"queued": 0, "label_names": []})
            mock_enqueue.assert_not_called()

            res = enqueue_print_labels_by_names(
                '["LBL-001", "LBL-002"]', user="test@example.com"
            )
            self.assertEqual(res, {"queued": 2, "label_names": ["LBL-001", "LBL-002"]})
            mock_enqueue.assert_called_once()
            _, kwargs = mock_enqueue.call_args
            self.assertEqual(kwargs["label_names"], ["LBL-001", "LBL-002"])
            self.assertEqual(kwargs["user"], "test@example.com")

    def test_enqueue_print_labels_by_names_chunks_large_batches_into_50_label_jobs(
        self,
    ):
        """enqueue_print_labels_by_names splits large batches into 50-label short-queue jobs."""
        from erpnextkta.kta_stock.label_manager import (
            ENQUEUE_PRINT_JOB_TIMEOUT,
            enqueue_print_labels_by_names,
        )

        label_names = [f"LBL-{i:03d}" for i in range(1, 126)]

        with patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue:
            res = enqueue_print_labels_by_names(label_names, user="test@example.com")

        self.assertEqual(res, {"queued": 125, "label_names": label_names})
        self.assertEqual(mock_enqueue.call_count, 3)

        chunks = []
        for call in mock_enqueue.call_args_list:
            args, kwargs = call
            self.assertEqual(
                args[0],
                "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names",
            )
            self.assertEqual(kwargs["user"], "test@example.com")
            self.assertEqual(kwargs["queue"], "short")
            self.assertEqual(kwargs["timeout"], ENQUEUE_PRINT_JOB_TIMEOUT)
            chunks.append(kwargs["label_names"])

        self.assertEqual([len(chunk) for chunk in chunks], [50, 50, 25])
        self.assertEqual(chunks[0], label_names[:50])
        self.assertEqual(chunks[1], label_names[50:100])
        self.assertEqual(chunks[2], label_names[100:])

    def test_enqueue_print_label_chunks_respects_explicit_async_flags_in_test(
        self,
    ):
        """enqueue_print_label_chunks honors explicit now/enqueue_after_commit flags when in_test=True."""
        from erpnextkta.kta_stock.label_manager import (
            ENQUEUE_PRINT_JOB_TIMEOUT,
            enqueue_print_label_chunks,
        )

        label_names = [f"LBL-{i:03d}" for i in range(120)]
        prev_in_test = getattr(frappe.flags, "in_test", None)
        frappe.flags.in_test = True
        try:
            with patch(
                "erpnextkta.kta_stock.label_manager.frappe.enqueue"
            ) as mock_enqueue:
                res = enqueue_print_label_chunks(
                    label_names,
                    user="pr@example.com",
                    now=False,
                    enqueue_after_commit=True,
                )
        finally:
            frappe.flags.in_test = prev_in_test

        self.assertEqual(res, {"queued": 120, "label_names": label_names})
        self.assertEqual(mock_enqueue.call_count, 3)

        chunks = []
        for call in mock_enqueue.call_args_list:
            args, kwargs = call
            self.assertEqual(
                args[0],
                "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names",
            )
            self.assertEqual(kwargs["user"], "pr@example.com")
            self.assertEqual(kwargs["queue"], "short")
            self.assertEqual(kwargs["timeout"], ENQUEUE_PRINT_JOB_TIMEOUT)
            self.assertIs(kwargs["now"], False)
            self.assertIs(kwargs["enqueue_after_commit"], True)
            chunks.append(kwargs["label_names"])

        self.assertEqual([len(chunk) for chunk in chunks], [50, 50, 20])
        self.assertEqual(chunks[0], label_names[:50])
        self.assertEqual(chunks[1], label_names[50:100])
        self.assertEqual(chunks[2], label_names[100:])

    def test_print_pr_labels_by_names_increments_only_succeeded_labels_in_bulk(self):
        """_print_pr_labels_by_names runs bulk UPDATE only for labels that did not fail in send_batch."""
        from erpnextkta.kta_stock.label_manager import _print_pr_labels_by_names

        label_names = ["LBL-1", "LBL-2", "LBL-3"]

        def _fake_rows(*args, **kwargs):
            return [
                frappe._dict(
                    {
                        "name": name,
                        "item_code": "ITEM-001",
                        "qty": 10.0,
                        "label_type": "Depo Giriş Etiketi",
                    }
                )
                for name in label_names
            ]

        mock_printer = MagicMock()

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=lambda tmpl, data: f"ZPL:{data.name}",
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                side_effect=_fake_rows,
            ),
        ):
            # 1) Partial failure -> only succeeded labels ("LBL-1", "LBL-3") updated
            mock_printer.send_batch.return_value = [
                {"label": "LBL-2", "error": "Media Out"}
            ]
            self.mock_db.sql.reset_mock()
            _print_pr_labels_by_names(label_names, user="test@example.com")
            self.mock_db.sql.assert_called_once()
            sql_query, sql_params = self.mock_db.sql.call_args[0]
            self.assertIn("UPDATE `tabKTA Stock Label`", sql_query)
            self.assertEqual(sql_params["names"], ("LBL-1", "LBL-3"))
            self.assertEqual(sql_params["printed_by"], "test@example.com")

            # 2) Legacy error without label key -> conservative skip, no UPDATE
            mock_printer.send_batch.return_value = [{"error": "Legacy connect error"}]
            self.mock_db.sql.reset_mock()
            _print_pr_labels_by_names(label_names, user="test@example.com")
            self.mock_db.sql.assert_not_called()

            # 3) MagicMock return (unit/integration mocks) -> all 3 updated
            mock_printer.send_batch.return_value = MagicMock()
            self.mock_db.sql.reset_mock()
            _print_pr_labels_by_names(label_names, user="test@example.com")
            self.mock_db.sql.assert_called_once()
            self.assertEqual(
                self.mock_db.sql.call_args[0][1]["names"],
                ("LBL-1", "LBL-2", "LBL-3"),
            )

            # 4) Empty error list -> all 3 updated
            mock_printer.send_batch.return_value = []
            self.mock_db.sql.reset_mock()
            _print_pr_labels_by_names(label_names, user="test@example.com")
            self.mock_db.sql.assert_called_once()
            self.assertEqual(
                self.mock_db.sql.call_args[0][1]["names"],
                ("LBL-1", "LBL-2", "LBL-3"),
            )

    def test_print_pr_labels_by_names_preserves_caller_order_over_creation_order(self):
        """_print_pr_labels_by_names sends labels in exact deduplicated caller order regardless of DB order."""
        from erpnextkta.kta_stock.label_manager import _print_pr_labels_by_names

        db_rows = [
            frappe._dict(
                {
                    "name": name,
                    "item_code": "ITEM-001",
                    "qty": 10.0,
                    "label_type": "Depo Giriş Etiketi",
                }
            )
            for name in ["LBL-OLD", "LBL-MID", "LBL-NEW"]
        ]
        caller_order = ["LBL-NEW", "LBL-OLD", "LBL-MID"]
        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=lambda tmpl, data: f"ZPL:{data.name}",
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=db_rows,
            ) as mock_get_all,
        ):
            _print_pr_labels_by_names(caller_order, user="test@example.com")

        self.assertNotIn("order_by", mock_get_all.call_args.kwargs)
        mock_printer.send_batch.assert_called_once_with(
            data_list=["ZPL:LBL-NEW", "ZPL:LBL-OLD", "ZPL:LBL-MID"],
            label_doctype="KTA Stock Label",
            label_names=["LBL-NEW", "LBL-OLD", "LBL-MID"],
        )

    def test_enqueue_ordered_print_batches_uses_single_job_and_scales_queue(self):
        """enqueue_ordered_print_batches enqueues a single job on short (<=50) or long (>50) queue."""
        from erpnextkta.kta_stock.label_manager import (
            ENQUEUE_ORDERED_BULK_LONG_QUEUE,
            ENQUEUE_PRINT_JOB_TIMEOUT,
            ENQUEUE_PRINT_QUEUE,
            enqueue_ordered_print_batches,
        )

        with patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue:
            self.assertEqual(
                enqueue_ordered_print_batches([]),
                {"queued": 0, "batch_count": 0},
            )
            self.assertEqual(
                enqueue_ordered_print_batches([{"label_names": []}]),
                {"queued": 0, "batch_count": 0},
            )
            mock_enqueue.assert_not_called()

            small_batches = [
                {
                    "label_names": ["LBL-1", "LBL-2"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-01",
                },
                {
                    "label_names": ["LBL-3"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-02",
                },
                {"label_names": ["  ", ""]},
            ]
            small_res = enqueue_ordered_print_batches(
                small_batches, user="op@example.com", now=False
            )
            self.assertEqual(small_res, {"queued": 3, "batch_count": 2})
            mock_enqueue.assert_called_once()
            args, kwargs = mock_enqueue.call_args
            self.assertEqual(
                args[0],
                "erpnextkta.kta_stock.label_manager._print_ordered_label_batches",
            )
            self.assertEqual(kwargs["queue"], ENQUEUE_PRINT_QUEUE)
            self.assertEqual(kwargs["timeout"], ENQUEUE_PRINT_JOB_TIMEOUT)
            self.assertEqual(kwargs["user"], "op@example.com")
            self.assertEqual(len(kwargs["batches"]), 2)

            mock_enqueue.reset_mock()
            large_batches = [
                {
                    "label_names": [f"LBL-A-{i}" for i in range(30)],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-A",
                },
                {
                    "label_names": [f"LBL-B-{i}" for i in range(30)],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-B",
                },
            ]
            large_res = enqueue_ordered_print_batches(
                large_batches, user="op@example.com", now=False
            )
            self.assertEqual(large_res, {"queued": 60, "batch_count": 2})
            mock_enqueue.assert_called_once()
            _, large_kwargs = mock_enqueue.call_args
            self.assertEqual(large_kwargs["queue"], ENQUEUE_ORDERED_BULK_LONG_QUEUE)
            self.assertEqual(large_kwargs["timeout"], 360)

    def test_print_ordered_label_batches_preserves_order_and_source_refs(self):
        """_print_ordered_label_batches combines batches in order with per-doc source_name and sends once."""
        from erpnextkta.kta_stock.label_manager import _print_ordered_label_batches

        rows_by_name = {
            "LBL-1A": frappe._dict(
                {
                    "name": "LBL-1A",
                    "item_code": "ITEM-1",
                    "qty": 10.0,
                    "reference_doctype": "Stock Reconciliation",
                    "reference_name": "ORIG-1",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            "LBL-1B": frappe._dict(
                {
                    "name": "LBL-1B",
                    "item_code": "ITEM-2",
                    "qty": 5.0,
                    "reference_doctype": "Stock Reconciliation",
                    "reference_name": "ORIG-1",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            "LBL-2A": frappe._dict(
                {
                    "name": "LBL-2A",
                    "item_code": "ITEM-3",
                    "qty": 8.0,
                    "reference_doctype": "Stock Reconciliation",
                    "reference_name": "ORIG-2",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
        }
        batches = [
            {
                "label_names": ["LBL-1B", "LBL-1A"],
                "source_doctype": "Stock Reconciliation",
                "source_name": "MAT-RECO-01",
            },
            {
                "label_names": ["LBL-2A"],
                "source_doctype": "Stock Reconciliation",
                "source_name": "MAT-RECO-02",
            },
        ]
        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []

        def _fake_get_all(*args, **kwargs):
            names = kwargs["filters"]["name"][1]
            # Deliberately return reverse order from DB
            return [rows_by_name[n] for n in reversed(names)]

        def _fake_format(tmpl, data):
            return f"ZPL:{tmpl}:{data.name}:{data.gr_number}"

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=_fake_format,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                side_effect=_fake_get_all,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                return_value=True,
            ),
        ):
            _print_ordered_label_batches(batches, user="op@example.com")

        mock_printer.send_batch.assert_called_once_with(
            data_list=[
                "ZPL:Stock Reconciliation:LBL-1B:MAT-RECO-01",
                "ZPL:Stock Reconciliation:LBL-1A:MAT-RECO-01",
                "ZPL:Stock Reconciliation:LBL-2A:MAT-RECO-02",
            ],
            label_doctype="KTA Stock Label",
            label_names=["LBL-1B", "LBL-1A", "LBL-2A"],
        )

        # Missing printer logs Failed for every label across all batches
        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=None,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.create_print_log"
            ) as mock_log,
        ):
            _print_ordered_label_batches(batches, user="op@example.com")

        self.assertEqual(
            [c.kwargs["label_name"] for c in mock_log.call_args_list],
            ["LBL-1B", "LBL-1A", "LBL-2A"],
        )
        self.assertTrue(
            all(c.kwargs["status"] == "Failed" for c in mock_log.call_args_list)
        )

    def test_reprint_depo_label_enqueues_with_central_queue_and_timeout(self):
        """reprint_depo_label delegates to enqueue_print_label_chunks with central queue and 240s timeout."""
        from erpnextkta.kta_stock.label_manager import (
            ENQUEUE_PRINT_JOB_TIMEOUT,
            ENQUEUE_PRINT_QUEUE,
            reprint_depo_label,
        )

        with patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue:
            res = reprint_depo_label("LBL-DEPO-001")

        self.assertEqual(res, {"queued": 1, "label_names": ["LBL-DEPO-001"]})
        mock_enqueue.assert_called_once()
        args, kwargs = mock_enqueue.call_args
        self.assertEqual(
            args[0],
            "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names",
        )
        self.assertEqual(kwargs["label_names"], ["LBL-DEPO-001"])
        self.assertEqual(kwargs["queue"], ENQUEUE_PRINT_QUEUE)
        self.assertEqual(kwargs["timeout"], ENQUEUE_PRINT_JOB_TIMEOUT)
        self.assertEqual(kwargs["timeout"], 240)

    def test_enqueue_stock_entry_label_print_uses_central_queue_and_timeout(self):
        """enqueue_stock_entry_label_print enqueues print_labels_on_submit with central queue and timeout."""
        from erpnextkta.kta_stock.label_manager import (
            ENQUEUE_PRINT_JOB_TIMEOUT,
            ENQUEUE_PRINT_QUEUE,
            enqueue_stock_entry_label_print,
        )

        with patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue:
            enqueue_stock_entry_label_print(
                "MAT-STE-001",
                user="operator@example.com",
                now=False,
                enqueue_after_commit=True,
            )

        mock_enqueue.assert_called_once()
        args, kwargs = mock_enqueue.call_args
        self.assertEqual(
            args[0],
            "erpnextkta.overrides.KTAStockEntry.print_labels_on_submit",
        )
        self.assertEqual(kwargs["stock_entry"], "MAT-STE-001")
        self.assertEqual(kwargs["user"], "operator@example.com")
        self.assertEqual(kwargs["queue"], ENQUEUE_PRINT_QUEUE)
        self.assertEqual(kwargs["timeout"], ENQUEUE_PRINT_JOB_TIMEOUT)
        self.assertIs(kwargs["now"], False)
        self.assertIs(kwargs["enqueue_after_commit"], True)

    def test_print_pr_labels_delegates_to_print_pr_labels_by_names(self):
        """LabelPrinter.print_pr_labels queries matching names and delegates to _print_pr_labels_by_names."""
        with (
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=["LBL-PR-1", "LBL-PR-2"],
            ) as mock_get_all,
            patch(
                "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names"
            ) as mock_print_by_names,
        ):
            LabelPrinter.print_pr_labels(gr_number="MAT-PRE-001")

        mock_get_all.assert_called_once_with(
            "KTA Stock Label",
            filters={
                "do_not_split": 0,
                "label_type": "Depo Giriş Etiketi",
                "reference_name": "MAT-PRE-001",
            },
            pluck="name",
            order_by="creation asc",
        )
        mock_print_by_names.assert_called_once_with(
            ["LBL-PR-1", "LBL-PR-2"], user=frappe.session.user
        )

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=[],
            ),
            patch(
                "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names"
            ) as mock_print_empty,
        ):
            LabelPrinter.print_pr_labels(gr_number="MAT-PRE-EMPTY")

        mock_print_empty.assert_not_called()

    def test_print_split_pr_labels_batches_splits_and_skips_metrics_on_failure(self):
        """LabelPrinter.print_split_pr_labels batches all splits into send_batch and skips print_count on error."""
        splits = [
            frappe._dict({"idx": 1, "qty": 10}),
            frappe._dict({"idx": 2, "qty": 15}),
        ]
        label_doc = frappe._dict(
            {
                "name": "LBL-SPLIT-001",
                "item_code": "ITEM-1",
                "item_name": "Test Item",
                "item_group": "Raw Material",
                "qty": 25,
                "uom": "Nos",
                "supplier_delivery_note": "DN-001",
                "batch": "12345670001",
                "sut_barcode": "12345670001",
                "gr_posting_date": "2026-01-01",
                "quality_ref": "ATLA 5/1",
                "reference_name": "MAT-PRE-001",
                "label_type": "Depo Giriş Etiketi",
                "source_warehouse": None,
                "target_warehouse": "Stores - TC",
                "work_order": None,
            }
        )
        self.mock_db.get_value.return_value = label_doc
        mock_printer = MagicMock()

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=splits,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=lambda tmpl, data: f"ZPL:{data.sut_barcode}:{data.qty}",
            ),
        ):
            mock_printer.send_batch.return_value = []
            self.mock_db.sql.reset_mock()
            LabelPrinter.print_split_pr_labels(label="LBL-SPLIT-001")

            mock_printer.send.assert_not_called()
            mock_printer.send_batch.assert_called_once_with(
                data_list=["ZPL:12345670001:10", "ZPL:12345670002:15"],
                label_doctype="KTA Stock Label",
                label_names=["LBL-SPLIT-001", "LBL-SPLIT-001"],
            )
            self.mock_db.sql.assert_called_once()
            self.assertEqual(
                self.mock_db.sql.call_args[0][1]["names"], ("LBL-SPLIT-001",)
            )

            mock_printer.send_batch.reset_mock()
            mock_printer.send_batch.return_value = [
                {"label": "LBL-SPLIT-001", "error": "Media Out"}
            ]
            self.mock_db.sql.reset_mock()
            LabelPrinter.print_split_pr_labels(label="LBL-SPLIT-001")

            mock_printer.send.assert_not_called()
            mock_printer.send_batch.assert_called_once()
            self.mock_db.sql.assert_not_called()

    def test_print_wo_label_batches_all_entries_into_single_send_batch(self):
        """LabelPrinter.print_wo_label collects all WO batch entries into one send_batch call."""
        work_order_details = {
            "work_order": "MFG-WO-001",
            "production_item": "ITEM-WO-1",
            "description": "Finished Product",
            "stock_uom": "Nos",
            "material_index": "01",
            "musteri_paketleme_miktari": 10.0,
        }
        mock_sed = frappe._dict(
            {
                "name": "SED-001",
                "t_warehouse": "FG - TC",
                "serial_and_batch_bundle": "SABB-001",
                "qty": 20.0,
            }
        )
        mock_se = frappe._dict(
            {
                "name": "MAT-STE-WO-001",
                "to_warehouse": "FG - TC",
                "posting_date": "2026-01-01",
            }
        )
        batch_entries = [
            frappe._dict({"batch_no": "B0010001", "qty": 10.0}),
            frappe._dict({"batch_no": "B0010002", "qty": 10.0}),
        ]
        created_payloads = []
        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []

        def _fake_get_all(*args, **kwargs):
            doctype = args[0] if args else kwargs.get("doctype")
            if doctype == "Stock Entry Detail":
                return [["SED-001"]]
            if doctype == "Serial and Batch Entry":
                return batch_entries
            return []

        def _fake_get_doc(arg1, arg2=None):
            if isinstance(arg1, dict):
                created_payloads.append(dict(arg1))
                doc = MagicMock()
                doc.name = f"LBL-WO-{len(created_payloads)}"
                doc.item_code = arg1["item_code"]
                doc.item_name = arg1["item_name"]
                doc.target_warehouse = arg1["target_warehouse"]
                doc.uom = arg1["uom"]
                doc.batch = arg1["batch"]
                doc.qty = arg1["qty"]
                doc.sut_barcode = arg1["sut_barcode"]
                doc.label_type = arg1["label_type"]
                return doc
            if arg1 == "Stock Entry Detail":
                return mock_sed
            if arg1 == "Stock Entry":
                return mock_se
            return MagicMock()

        self.mock_db.get_value.side_effect = ["B0010001", None, None]

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                side_effect=_fake_get_all,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_doc",
                side_effect=_fake_get_doc,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.BatchSplitManager.get_base_batch_from_work_order",
                return_value="B001",
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=lambda tmpl, data: f"ZPL:{data.sut_barcode}",
            ),
        ):
            self.mock_db.sql.reset_mock()
            LabelPrinter.print_wo_label(work_order_details, "MAT-STE-WO-001")

        self.assertEqual([p["print_count"] for p in created_payloads], [0, 0])
        mock_printer.send.assert_not_called()
        mock_printer.send_batch.assert_called_once_with(
            data_list=["ZPL:B0010001", "ZPL:B0010002"],
            label_doctype="KTA Stock Label",
            label_names=["LBL-WO-1", "LBL-WO-2"],
        )
        self.mock_db.sql.assert_called_once()
        self.assertEqual(
            self.mock_db.sql.call_args[0][1]["names"], ("LBL-WO-1", "LBL-WO-2")
        )

    def test_print_pr_labels_by_names_uses_stock_reconciliation_template_and_preserves_wo_labels(
        self,
    ):
        """Stock Reconciliation source uses Stock Reconciliation template & gr_number while leaving İş Emri Etiketi intact."""
        from erpnextkta.kta_stock.label_manager import _print_pr_labels_by_names

        fake_rows = [
            frappe._dict(
                {
                    "name": "LBL-SR-PR",
                    "item_code": "ITEM-RAW-1",
                    "qty": 10.0,
                    "reference_doctype": "Purchase Receipt",
                    "reference_name": "PREC-RET-0001",
                    "label_type": "Depo Giriş Etiketi",
                    "target_warehouse": "GKK DEPOSU - KTA",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-SR-NEW",
                    "item_code": "ITEM-RAW-2",
                    "qty": 20.0,
                    "reference_doctype": "Stock Reconciliation",
                    "reference_name": "MAT-RECO-2026-00027",
                    "label_type": "Depo Giriş Etiketi",
                    "target_warehouse": "GKK DEPOSU - KTA",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-SR-WO",
                    "item_code": "ITEM-FG-1",
                    "qty": 5.0,
                    "reference_doctype": "Stock Entry",
                    "reference_name": "MAT-STE-0001",
                    "label_type": "İş Emri Etiketi",
                    "source_warehouse": "WIP - KTA",
                    "target_warehouse": "MAMUL DEPOSU - KTA",
                }
            ),
        ]
        wo_sr_row = frappe._dict(
            {
                "name": "LBL-SR-WO-NEW",
                "item_code": "ITEM-FG-2",
                "qty": 3.0,
                "reference_doctype": "Stock Reconciliation",
                "reference_name": "MAT-RECO-2026-00027",
                "label_type": "İş Emri Etiketi",
                "source_warehouse": None,
                "target_warehouse": "MAMUL DEPOSU - KTA",
            }
        )
        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []
        captured = []

        def _fake_format(tmpl, data):
            captured.append((data.name, tmpl, data.gr_number, data.gr_source_warehouse))
            return f"ZPL:{tmpl}:{data.name}"

        def _exists_sr_only(dt, name):
            return dt == "KTA Zebra Templates" and name == "Stock Reconciliation"

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=_fake_format,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=fake_rows,
            ),
        ):
            # 1) Mixed batch printed from Stock Reconciliation screen
            captured.clear()
            with patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                side_effect=_exists_sr_only,
            ):
                _print_pr_labels_by_names(
                    ["LBL-SR-PR", "LBL-SR-NEW", "LBL-SR-WO"],
                    user="test@example.com",
                    source_doctype="Stock Reconciliation",
                    source_name="MAT-RECO-2026-00027",
                )
            self.assertEqual(
                captured,
                [
                    ("LBL-SR-PR", "Stock Reconciliation", "MAT-RECO-2026-00027", None),
                    ("LBL-SR-NEW", "Stock Reconciliation", "MAT-RECO-2026-00027", None),
                    (
                        "LBL-SR-WO",
                        "İş Emri Etiketi",
                        "MAT-STE-0001",
                        "MAT-RECO-2026-00027",
                    ),
                ],
            )

            # 2) Reprint of an SR label without source_doctype/source_name
            captured.clear()
            with (
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.get_all",
                    return_value=[fake_rows[1]],
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                    side_effect=_exists_sr_only,
                ),
            ):
                _print_pr_labels_by_names(["LBL-SR-NEW"], user="test@example.com")
            self.assertEqual(
                captured,
                [("LBL-SR-NEW", "Stock Reconciliation", "MAT-RECO-2026-00027", None)],
            )

            # 3) Missing Stock Reconciliation template falls back to Depo Giriş Etiketi
            captured.clear()
            with (
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.get_all",
                    return_value=[fake_rows[1]],
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                    return_value=None,
                ),
            ):
                _print_pr_labels_by_names(
                    ["LBL-SR-NEW"],
                    user="test@example.com",
                    source_doctype="Stock Reconciliation",
                    source_name="MAT-RECO-2026-00027",
                )
            self.assertEqual(
                captured,
                [("LBL-SR-NEW", "Depo Giriş Etiketi", "MAT-RECO-2026-00027", None)],
            )

            # 4) Reprint of İş Emri Etiketi: SR-referenced gets MAT-RECO SRC; SE-referenced preserves WIP SRC
            captured.clear()
            with (
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.get_all",
                    return_value=[wo_sr_row, fake_rows[2]],
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                    side_effect=_exists_sr_only,
                ),
            ):
                _print_pr_labels_by_names(
                    ["LBL-SR-WO-NEW", "LBL-SR-WO"],
                    user="test@example.com",
                )
            self.assertEqual(
                captured,
                [
                    (
                        "LBL-SR-WO-NEW",
                        "İş Emri Etiketi",
                        "MAT-RECO-2026-00027",
                        "MAT-RECO-2026-00027",
                    ),
                    ("LBL-SR-WO", "İş Emri Etiketi", "MAT-STE-0001", "WIP - KTA"),
                ],
            )

    def test_enqueue_print_labels_by_names_forwards_source_context_only_when_set(self):
        """enqueue_print_labels_by_names forwards source_doctype/source_name only when provided."""
        from erpnextkta.kta_stock.label_manager import enqueue_print_labels_by_names

        with patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue:
            enqueue_print_labels_by_names(["LBL-1"], user="u@example.com")
            kwargs_plain = mock_enqueue.call_args.kwargs
            self.assertNotIn("source_doctype", kwargs_plain)
            self.assertNotIn("source_name", kwargs_plain)

            enqueue_print_labels_by_names(
                ["LBL-2"],
                user="u@example.com",
                source_doctype="Stock Reconciliation",
                source_name="MAT-RECO-2026-00027",
            )
            kwargs_sr = mock_enqueue.call_args.kwargs
            self.assertEqual(kwargs_sr["source_doctype"], "Stock Reconciliation")
            self.assertEqual(kwargs_sr["source_name"], "MAT-RECO-2026-00027")

    def test_print_pr_labels_by_names_option3_smart_src_and_wo_protection(self):
        """Option 3 smart SRC shows source warehouse on cross-warehouse moves, MAT-STE on same-shelf/multi-shelf, and protects İş Emri Etiketi."""
        from erpnextkta.kta_stock.label_manager import _print_pr_labels_by_names

        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []
        captured = []

        def _fake_format(tmpl, data):
            captured.append((data.name, tmpl, data.gr_source_warehouse))
            return f"ZPL:{tmpl}:{data.name}"

        def _exists_st(dt, name):
            return dt == "KTA Zebra Templates" and name == "Stock Transfer"

        rows = [
            frappe._dict(
                {
                    "name": "LBL-MOVE",
                    "item_code": "ITEM-1",
                    "qty": 10.0,
                    "reference_doctype": "Purchase Receipt",
                    "reference_name": "PREC-RET-0001",
                    "label_type": "Depo Giriş Etiketi",
                    "source_warehouse": "1501 KESMELER - KTA",
                    "target_warehouse": "110-A1-01 - KTA",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-SAME",
                    "item_code": "ITEM-2",
                    "qty": 5.0,
                    "reference_doctype": "Stock Entry",
                    "reference_name": "MAT-STE-2026-00010",
                    "label_type": "Depo Giriş Etiketi",
                    "source_warehouse": "110-A1-01 - KTA",
                    "target_warehouse": "110-A1-01 - KTA",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-WO",
                    "item_code": "ITEM-FG",
                    "qty": 8.0,
                    "reference_doctype": "Stock Entry",
                    "reference_name": "MAT-STE-2026-00010",
                    "label_type": "İş Emri Etiketi",
                    "source_warehouse": "ORIG-SRC",
                    "target_warehouse": "MAMUL - KTA",
                }
            ),
        ]

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=_fake_format,
            ),
        ):
            # 1) Cross-warehouse move + same-shelf split + İş Emri protection
            captured.clear()
            with (
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.get_all",
                    return_value=rows,
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                    side_effect=_exists_st,
                ),
            ):
                _print_pr_labels_by_names(
                    ["LBL-MOVE", "LBL-SAME", "LBL-WO"],
                    user="test@example.com",
                    template_name="Stock Transfer",
                    source_doctype="Stock Entry",
                    source_name="MAT-STE-2026-00010",
                )
            self.assertEqual(
                captured,
                [
                    ("LBL-MOVE", "Stock Transfer", "1501 KESMELER - KTA"),
                    ("LBL-SAME", "Stock Transfer", "MAT-STE-2026-00010"),
                    ("LBL-WO", "İş Emri Etiketi", "ORIG-SRC"),
                ],
            )

            # 2) Multi-shelf merge (force_source_ref=True) uses MAT-STE even when src != dst
            captured.clear()
            with (
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.get_all",
                    return_value=[rows[0]],
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                    side_effect=_exists_st,
                ),
            ):
                _print_pr_labels_by_names(
                    ["LBL-MOVE"],
                    user="test@example.com",
                    template_name="Stock Transfer",
                    source_doctype="Stock Entry",
                    source_name="MAT-STE-2026-00011",
                    force_source_ref=True,
                )
            self.assertEqual(
                captured,
                [("LBL-MOVE", "Stock Transfer", "MAT-STE-2026-00011")],
            )

            # 3) Missing Stock Transfer template falls back to Depo Giriş Etiketi
            captured.clear()
            with (
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.get_all",
                    return_value=[rows[0]],
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                    return_value=None,
                ),
            ):
                _print_pr_labels_by_names(
                    ["LBL-MOVE"],
                    user="test@example.com",
                    template_name="Stock Transfer",
                    source_doctype="Stock Entry",
                    source_name="MAT-STE-2026-00010",
                )
            self.assertEqual(
                captured,
                [("LBL-MOVE", "Depo Giriş Etiketi", "1501 KESMELER - KTA")],
            )

    def test_visual_zebra_templates_seed_json_compiles_with_unified_src_dst(self):
        """Seeded Visual templates have unified SRC/DST schema and compile cleanly when zpl_compiler is available."""
        import json
        from pathlib import Path

        try:
            from kta_system_utils.kta_zebra_utils.zpl_compiler import (
                compile_layout_to_zpl,
            )
        except ImportError:
            compile_layout_to_zpl = None

        json_path = (
            Path(__file__).resolve().parents[2]
            / "patches"
            / "v4_18_2"
            / "visual_zebra_templates.json"
        )
        records = json.loads(json_path.read_text(encoding="utf-8"))
        by_name = {r["doctype_name"]: r for r in records}
        self.assertEqual(
            list(by_name.keys()),
            ["Purchase Receipt", "Stock Reconciliation", "Stock Transfer"],
        )

        expected_src_placeholders = {
            "Purchase Receipt": "{data.supplier_delivery_note}",
            "Stock Reconciliation": "{data.gr_number}",
            "Stock Transfer": "{data.gr_source_warehouse}",
        }
        for name, src_placeholder in expected_src_placeholders.items():
            item = by_name[name]
            elements = item["layout_json"]["elements"]
            src_el = next(
                (el for el in elements if el.get("content") == src_placeholder),
                None,
            )
            dst_el = next(
                (
                    el
                    for el in elements
                    if el.get("content") == "{data.target_warehouse}"
                ),
                None,
            )
            self.assertIsNotNone(src_el)
            self.assertIsNotNone(dst_el)
            for el in (src_el, dst_el):
                self.assertEqual(el.get("font_height_mm"), 3.25)
                self.assertEqual(el.get("font_width_mm"), 2.75)
                self.assertEqual(el.get("w"), 45.04)

            has_qc_label = any(el.get("content") == "QC:" for el in elements)
            if name == "Stock Reconciliation":
                self.assertFalse(has_qc_label)
            else:
                self.assertTrue(has_qc_label)

            if compile_layout_to_zpl is not None:
                zpl = compile_layout_to_zpl(
                    item["layout_json"],
                    width_mm=float(item["label_width_mm"]),
                    height_mm=float(item["label_height_mm"]),
                    dpi=int(item["dpi"]),
                    darkness=item.get("print_darkness") or None,
                    speed=item.get("print_speed") or None,
                )
                self.assertIn(
                    f"^A0N,26,22^FB360,1,0,L,0^FH\\^FD{src_placeholder}^FS", zpl
                )
                self.assertIn(
                    "^A0N,26,22^FB360,1,0,L,0^FH\\^FD{data.target_warehouse}^FS", zpl
                )
                if name == "Stock Reconciliation":
                    self.assertNotIn("QC:", zpl)
                else:
                    self.assertIn("QC:", zpl)

    def test_seed_visual_zebra_templates_patch_is_idempotent_and_guards_schema(self):
        """seed_visual_zebra_templates inserts only missing templates and fails loudly if schema is missing."""
        from erpnextkta.patches.v4_18_2 import seed_visual_zebra_templates

        inserted = []

        def _fake_get_doc(payload):
            doc = MagicMock()
            doc.insert.side_effect = lambda **kw: inserted.append(
                (payload["doctype_name"], kw)
            )
            return doc

        def _fake_exists(dt, name=None):
            if dt == "DocType" and name == "KTA Zebra Templates":
                return True
            if dt == "KTA Zebra Templates" and name == "Purchase Receipt":
                return True
            return False

        with (
            patch.object(
                seed_visual_zebra_templates.frappe.db,
                "exists",
                side_effect=_fake_exists,
            ),
            patch.object(
                seed_visual_zebra_templates.frappe.db,
                "has_column",
                return_value=True,
            ),
            patch.object(
                seed_visual_zebra_templates.frappe,
                "get_doc",
                side_effect=_fake_get_doc,
            ),
        ):
            seed_visual_zebra_templates.execute()

        self.assertEqual(
            inserted,
            [
                ("Stock Reconciliation", {"ignore_permissions": True}),
                ("Stock Transfer", {"ignore_permissions": True}),
            ],
        )

        with (
            patch.object(
                seed_visual_zebra_templates.frappe.db,
                "exists",
                return_value=True,
            ),
            patch.object(
                seed_visual_zebra_templates.frappe.db,
                "has_column",
                return_value=False,
            ),
        ):
            with self.assertRaises(RuntimeError):
                seed_visual_zebra_templates.execute()


class TestLabelManagerIntegration(KTABaseTestCase):
    def setUp(self):
        super().setUp()
        self._ensure_zebra_templates()

    def _ensure_zebra_templates(self):
        if not frappe.db.exists("DocType", "KTA Zebra Templates"):
            return
        for tmpl_name in ("Depo Giriş Etiketi", "İş Emri Etiketi"):
            if not frappe.db.exists("KTA Zebra Templates", tmpl_name):
                frappe.get_doc(
                    {
                        "doctype": "KTA Zebra Templates",
                        "doctype_name": tmpl_name,
                        "zebra_template": "^XA^FD{data.item_code}|{data.sut_barcode}|{data.qty}^FS^XZ",
                    }
                ).insert(ignore_permissions=True, ignore_if_duplicate=True)
            frappe.cache().delete_value(f"kta_zebra_template_{tmpl_name}")

    def _ensure_warehouses(self):
        company = "_Test Company"
        parent_wh = frappe.db.get_value(
            "Warehouse", {"company": company, "is_group": 1}, "name"
        )
        names = []
        for label in ("_Test LM Src A", "_Test LM Src B", "_Test LM Dst"):
            wh_name = f"{label} - _TC"
            if not frappe.db.exists("Warehouse", wh_name):
                frappe.get_doc(
                    {
                        "doctype": "Warehouse",
                        "warehouse_name": label,
                        "company": company,
                        "parent_warehouse": parent_wh,
                    }
                ).insert(ignore_permissions=True)
            names.append(wh_name)
        return company, names[0], names[1], names[2]

    def _ensure_batch_item(self, item_code, packaging_qty=0.0):
        if not frappe.db.exists("Item Group", "_Test Item Group KTA"):
            frappe.get_doc(
                {
                    "doctype": "Item Group",
                    "item_group_name": "_Test Item Group KTA",
                    "is_group": 0,
                    "parent_item_group": "All Item Groups",
                }
            ).insert(ignore_permissions=True)
        if not frappe.db.exists("Item", item_code):
            doc = frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": item_code,
                    "item_name": item_code,
                    "item_group": "_Test Item Group KTA",
                    "is_stock_item": 1,
                    "stock_uom": "Nos",
                    "has_batch_no": 1,
                    "create_new_batch": 0,
                }
            )
            if packaging_qty > 0:
                doc.append(
                    "customer_items",
                    {
                        "customer_name": "_Test Customer",
                        "ref_code": f"REF-{item_code}",
                        "custom_musteri_paketleme_miktari": packaging_qty,
                    },
                )
            doc.insert(ignore_permissions=True)
        return item_code

    def _ensure_batch(self, batch_id, item_code):
        if not frappe.db.exists("Batch", batch_id):
            frappe.get_doc(
                {
                    "doctype": "Batch",
                    "batch_id": batch_id,
                    "item": item_code,
                    "batch_qty": 0,
                }
            ).insert(ignore_permissions=True)
        return batch_id

    def test_print_stock_entry_labels_reads_v15_bundle_and_skips_packaging_split(self):
        """Return from Production Supply with row.batch_no=None reads inward SABE and ignores customer packaging split."""
        setup()
        company, wh_src, _, wh_dst = self._ensure_warehouses()
        item_code = self._ensure_batch_item("_TEST-LM-V15-ITEM", packaging_qty=10.0)
        batch_no = "5511A100001"
        self._ensure_batch(batch_no, item_code)

        # Receive 35 units into wh_src via v15 bundle (without batch_no on row)
        receipt = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": company,
                "posting_date": nowdate(),
                "items": [
                    {
                        "item_code": item_code,
                        "t_warehouse": wh_src,
                        "qty": 35.0,
                        "basic_rate": 10.0,
                        "batch_no": batch_no,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        )
        receipt.insert(ignore_permissions=True)
        receipt.submit()

        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=MagicMock(),
        ):
            transfer = frappe.get_doc(
                {
                    "doctype": "Stock Entry",
                    "stock_entry_type": "Return from Production Supply",
                    "purpose": "Material Transfer",
                    "company": company,
                    "posting_date": nowdate(),
                    "items": [
                        {
                            "item_code": item_code,
                            "s_warehouse": wh_src,
                            "t_warehouse": wh_dst,
                            "qty": 35.0,
                            "batch_no": batch_no,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            )
            transfer.insert(ignore_permissions=True)
            transfer.submit()

            # Simulate v15 submitted row where row.batch_no is cleared and serial_and_batch_bundle holds the inward entry
            transfer.reload()
            row = transfer.items[0]
            self.assertTrue(row.serial_and_batch_bundle)
            frappe.db.set_value("Stock Entry Detail", row.name, "batch_no", None)
            frappe.db.delete(
                "KTA Stock Label",
                {"sut_barcode": batch_no, "label_type": "Depo Giriş Etiketi"},
            )

            print_stock_entry_labels(transfer.name)

        labels = frappe.get_all(
            "KTA Stock Label",
            filters={"sut_barcode": batch_no, "label_type": "Depo Giriş Etiketi"},
            fields=[
                "name",
                "qty",
                "source_warehouse",
                "target_warehouse",
                "sut_barcode",
            ],
        )
        self.assertEqual(len(labels), 1)
        self.assertEqual(flt(labels[0].qty), 35.0)
        self.assertEqual(labels[0].source_warehouse, wh_src)
        self.assertEqual(labels[0].target_warehouse, wh_dst)

    def test_print_stock_entry_labels_repack_matches_source_by_item_and_lot(self):
        """Multi-row Repack matches incoming row to its own item_code + base_lot source warehouse."""
        setup()
        company, wh_a, wh_b, wh_dst = self._ensure_warehouses()
        item_a = self._ensure_batch_item("_TEST-LM-LOT-A")
        item_b = self._ensure_batch_item("_TEST-LM-LOT-B")

        for item_code, wh, batch_no in (
            (item_a, wh_a, "1111A110001"),
            (item_a, wh_b, "2222B220001"),
            (item_b, wh_b, "3333C330001"),
        ):
            self._ensure_batch(batch_no, item_code)
            se_rec = frappe.get_doc(
                {
                    "doctype": "Stock Entry",
                    "stock_entry_type": "Material Receipt",
                    "purpose": "Material Receipt",
                    "company": company,
                    "posting_date": nowdate(),
                    "items": [
                        {
                            "item_code": item_code,
                            "t_warehouse": wh,
                            "qty": 20.0,
                            "basic_rate": 10.0,
                            "batch_no": batch_no,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            )
            se_rec.insert(ignore_permissions=True)
            se_rec.submit()

        self._ensure_batch("2222B220002", item_a)
        self._ensure_batch("3333C330002", item_b)

        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=MagicMock(),
        ):
            repack = frappe.get_doc(
                {
                    "doctype": "Stock Entry",
                    "stock_entry_type": "Package Split",
                    "purpose": "Repack",
                    "company": company,
                    "posting_date": nowdate(),
                    "items": [
                        {
                            "item_code": item_a,
                            "s_warehouse": wh_a,
                            "qty": 20.0,
                            "batch_no": "1111A110001",
                            "use_serial_batch_fields": 1,
                        },
                        {
                            "item_code": item_a,
                            "s_warehouse": wh_b,
                            "qty": 20.0,
                            "batch_no": "2222B220001",
                            "use_serial_batch_fields": 1,
                        },
                        {
                            "item_code": item_a,
                            "t_warehouse": wh_dst,
                            "qty": 20.0,
                            "batch_no": "2222B220002",
                            "is_finished_item": 1,
                            "use_serial_batch_fields": 1,
                        },
                    ],
                }
            )
            repack.insert(ignore_permissions=True)
            repack.submit()

            frappe.db.delete(
                "KTA Stock Label",
                {"sut_barcode": "2222B220002", "label_type": "Depo Giriş Etiketi"},
            )
            print_stock_entry_labels(repack.name)

        lbl = frappe.db.get_value(
            "KTA Stock Label",
            {"sut_barcode": "2222B220002", "label_type": "Depo Giriş Etiketi"},
            ["source_warehouse", "target_warehouse", "qty"],
            as_dict=True,
        )
        self.assertIsNotNone(lbl)
        self.assertEqual(lbl.source_warehouse, wh_b)
        self.assertEqual(lbl.target_warehouse, wh_dst)
        self.assertEqual(flt(lbl.qty), 20.0)

    def test_clear_empty_labels_deletes_zero_balance_batch_even_with_sabe_history(self):
        """clear_empty_labels deletes labels whose net batch ledger qty <= 0 even when SABE history exists."""
        company, wh_a, _, wh_dst = self._ensure_warehouses()
        item_code = self._ensure_batch_item("_TEST-LM-CLEAR-ITEM")
        empty_batch = "4411D440001"
        active_batch = "4411D440002"
        self._ensure_batch(empty_batch, item_code)
        self._ensure_batch(active_batch, item_code)

        for batch_no, qty in ((empty_batch, 15.0), (active_batch, 25.0)):
            rec = frappe.get_doc(
                {
                    "doctype": "Stock Entry",
                    "stock_entry_type": "Material Receipt",
                    "purpose": "Material Receipt",
                    "company": company,
                    "posting_date": nowdate(),
                    "items": [
                        {
                            "item_code": item_code,
                            "t_warehouse": wh_a,
                            "qty": qty,
                            "basic_rate": 10.0,
                            "batch_no": batch_no,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            )
            rec.insert(ignore_permissions=True)
            rec.submit()

        # Issue all 15 of empty_batch so SABE history exists but net balance is 0
        issue = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Issue",
                "purpose": "Material Issue",
                "company": company,
                "posting_date": nowdate(),
                "items": [
                    {
                        "item_code": item_code,
                        "s_warehouse": wh_a,
                        "qty": 15.0,
                        "allow_zero_valuation_rate": 1,
                        "batch_no": empty_batch,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        )
        issue.insert(ignore_permissions=True)
        issue.submit()

        empty_lbl = frappe.get_doc(
            {
                "doctype": "KTA Stock Label",
                "label_type": "Depo Giriş Etiketi",
                "item_code": item_code,
                "qty": 15.0,
                "uom": "Nos",
                "batch": empty_batch,
                "sut_barcode": empty_batch,
                "target_warehouse": wh_dst,
            }
        ).insert(ignore_permissions=True)
        empty_log = frappe.get_doc(
            {
                "doctype": "KTA Print Log",
                "label_doctype": "KTA Stock Label",
                "label_name": empty_lbl.name,
                "status": "Success",
            }
        ).insert(ignore_permissions=True)

        active_lbl = frappe.get_doc(
            {
                "doctype": "KTA Stock Label",
                "label_type": "Depo Giriş Etiketi",
                "item_code": item_code,
                "qty": 25.0,
                "uom": "Nos",
                "batch": active_batch,
                "sut_barcode": active_batch,
                "target_warehouse": wh_a,
            }
        ).insert(ignore_permissions=True)

        LabelPrinter.clear_empty_labels(
            pairs=[(item_code, empty_batch), (item_code, active_batch)]
        )

        self.assertFalse(frappe.db.exists("KTA Stock Label", empty_lbl.name))
        self.assertFalse(frappe.db.exists("KTA Print Log", empty_log.name))
        self.assertTrue(frappe.db.exists("KTA Stock Label", active_lbl.name))

    def test_create_depo_label_saves_target_warehouse_with_header_fallback(self):
        """create_depo_label persists row.warehouse as target_warehouse and falls back to PR set_warehouse."""
        company, wh_row, wh_header, _ = self._ensure_warehouses()
        item_code = self._ensure_batch_item("_TEST-LM-PR-WH-ITEM")
        uid = frappe.generate_hash("", 4).upper()
        b1 = self._ensure_batch(f"99{uid}0001", item_code)
        b2 = self._ensure_batch(f"99{uid}0002", item_code)
        b3 = self._ensure_batch(f"99{uid}0003", item_code)

        supplier = (
            frappe.db.get_value("Supplier", {}, "name")
            or frappe.get_doc(
                {
                    "doctype": "Supplier",
                    "supplier_name": f"_Test Supplier LM {uid}",
                    "supplier_group": frappe.db.get_value("Supplier Group", {}, "name")
                    or "All Supplier Groups",
                }
            )
            .insert(ignore_permissions=True)
            .name
        )
        currency = frappe.db.get_value("Company", company, "default_currency") or "TRY"
        price_list = (
            frappe.db.get_value("Price List", {"buying": 1}, "name")
            or "Standard Buying"
        )
        pr = frappe.get_doc(
            {
                "doctype": "Purchase Receipt",
                "company": company,
                "supplier": supplier,
                "posting_date": nowdate(),
                "currency": currency,
                "conversion_rate": 1.0,
                "buying_price_list": price_list,
                "price_list_currency": currency,
                "plc_conversion_rate": 1.0,
                "items": [
                    {
                        "item_code": item_code,
                        "qty": 10,
                        "rate": 10,
                        "warehouse": wh_row,
                    }
                ],
            }
        )
        pr.flags.ignore_mandatory = True
        pr.insert(ignore_permissions=True)

        # 1) Uses row.warehouse when present
        row_with_wh = frappe._dict(
            {
                "parent": pr.name,
                "item_code": item_code,
                "item_name": "PR WH Item",
                "stock_uom": "Nos",
                "warehouse": wh_row,
                "custom_do_not_split": 0,
            }
        )
        # 2) Falls back to purchase_receipt.set_warehouse when row.warehouse is blank
        row_without_wh = frappe._dict(
            {
                "parent": pr.name,
                "item_code": item_code,
                "item_name": "PR WH Item",
                "stock_uom": "Nos",
                "warehouse": None,
                "custom_do_not_split": 0,
            }
        )
        fake_pr = frappe._dict(
            {
                "supplier_delivery_note": "IRS-WH-001",
                "posting_date": nowdate(),
                "set_warehouse": wh_header,
            }
        )

        with patch(
            "erpnextkta.kta_stock.label_manager.frappe.get_cached_doc",
            return_value=fake_pr,
        ):
            lbl_row_name = LabelPrinter.create_depo_label(
                row=row_with_wh,
                batch_no=b1,
                qty=10.0,
                sut_code=b1,
                q_ref="ATLA 5/1",
            )
            lbl_hdr_name = LabelPrinter.create_depo_label(
                row=row_without_wh,
                batch_no=b2,
                qty=12.0,
                sut_code=b2,
                q_ref="ATLA 5/1",
            )

        self.assertEqual(
            frappe.db.get_value("KTA Stock Label", lbl_row_name, "target_warehouse"),
            wh_row,
        )
        self.assertEqual(
            frappe.db.get_value("KTA Stock Label", lbl_hdr_name, "target_warehouse"),
            wh_header,
        )
        self.assertEqual(
            frappe.db.get_value(
                "KTA Stock Label", lbl_row_name, "supplier_delivery_note"
            ),
            "IRS-WH-001",
        )

        # 3) Falls back to row.parent when supplier_delivery_note is blank
        pr_without_sdn = frappe._dict(
            {
                "supplier_delivery_note": "   ",
                "posting_date": nowdate(),
                "set_warehouse": wh_header,
            }
        )
        with patch(
            "erpnextkta.kta_stock.label_manager.frappe.get_cached_doc",
            return_value=pr_without_sdn,
        ):
            lbl_no_sdn_name = LabelPrinter.create_depo_label(
                row=frappe._dict(
                    {
                        "parent": pr.name,
                        "item_code": item_code,
                        "item_name": "PR WH Item",
                        "stock_uom": "Nos",
                        "warehouse": wh_row,
                        "custom_do_not_split": 0,
                    }
                ),
                batch_no=b3,
                qty=5.0,
                sut_code=b3,
                q_ref="ATLA 5/1",
            )
        self.assertEqual(
            frappe.db.get_value(
                "KTA Stock Label", lbl_no_sdn_name, "supplier_delivery_note"
            ),
            pr.name,
        )

    def test_print_pr_labels_by_names_resolves_purchase_receipt_template_and_overrides(
        self,
    ):
        """_print_pr_labels_by_names selects Purchase Receipt template when available and honors overrides."""
        from erpnextkta.kta_stock.label_manager import _print_pr_labels_by_names

        fake_rows = [
            frappe._dict(
                {
                    "name": "LBL-PR-1",
                    "item_code": "ITEM-PR-1",
                    "qty": 10.0,
                    "reference_doctype": "Purchase Receipt",
                    "reference_name": "MAT-PRE-001",
                    "label_type": "Depo Giriş Etiketi",
                    "target_warehouse": "WH-A",
                }
            )
        ]
        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []

        def _fake_exists(dt, name):
            return dt == "KTA Zebra Templates" and name == "Purchase Receipt"

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=lambda tmpl, data: f"ZPL:{tmpl}:{data.name}",
            ) as mock_format,
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=fake_rows,
            ),
        ):
            # 1) Purchase Receipt template exists -> uses "Purchase Receipt"
            with patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                side_effect=_fake_exists,
            ):
                _print_pr_labels_by_names(["LBL-PR-1"], user="test@example.com")
                self.assertEqual(mock_format.call_args[0][0], "Purchase Receipt")
                self.assertEqual(
                    mock_format.call_args[0][1].supplier_delivery_note, "MAT-PRE-001"
                )

            # 2) Purchase Receipt template missing -> falls back to "Depo Giriş Etiketi"
            mock_format.reset_mock()
            with patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                return_value=None,
            ):
                _print_pr_labels_by_names(["LBL-PR-1"], user="test@example.com")
                self.assertEqual(mock_format.call_args[0][0], "Depo Giriş Etiketi")

            # 3) Explicit template_name override wins even for Purchase Receipt labels
            mock_format.reset_mock()
            with patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                side_effect=_fake_exists,
            ):
                _print_pr_labels_by_names(
                    ["LBL-PR-1"],
                    user="test@example.com",
                    template_name="Custom Transfer Template",
                )
                self.assertEqual(
                    mock_format.call_args[0][0], "Custom Transfer Template"
                )

    def test_print_split_pr_labels_uses_purchase_receipt_template(self):
        """print_split_pr_labels resolves Purchase Receipt template when reference_doctype is Purchase Receipt."""
        mock_printer = MagicMock()
        mock_printer.send_batch.return_value = []

        fake_label = frappe._dict(
            {
                "name": "LBL-SPLIT-PR",
                "item_code": "ITEM-SPLIT",
                "item_name": "Split Item",
                "item_group": "Raw",
                "qty": 20.0,
                "uom": "Nos",
                "supplier_delivery_note": "",
                "batch": "12345670001",
                "sut_barcode": "12345670001",
                "gr_posting_date": nowdate(),
                "quality_ref": "ATLA 5/1",
                "reference_doctype": "Purchase Receipt",
                "reference_name": "MAT-PRE-SPLIT",
                "label_type": "Depo Giriş Etiketi",
                "source_warehouse": None,
                "target_warehouse": "WH-DST",
                "work_order": None,
            }
        )

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=[frappe._dict({"idx": 1, "qty": 10.0})],
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.get_value",
                return_value=fake_label,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                side_effect=lambda dt, name: (
                    dt == "KTA Zebra Templates" and name == "Purchase Receipt"
                ),
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=str,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=lambda tmpl, data: f"ZPL:{tmpl}",
            ) as mock_format,
        ):
            LabelPrinter.print_split_pr_labels(label="LBL-SPLIT-PR")

        mock_format.assert_called_once()
        self.assertEqual(mock_format.call_args[0][0], "Purchase Receipt")
        self.assertEqual(
            mock_format.call_args[0][1].supplier_delivery_note, "MAT-PRE-SPLIT"
        )

    def test_print_stock_entry_labels_forwards_configured_template_name(self):
        """print_stock_entry_labels passes Stock Entry Type.custom_etiket_sablonu to format_data."""
        setup()
        company, wh_src, _, wh_dst = self._ensure_warehouses()
        item_code = self._ensure_batch_item("_TEST-LM-TMPL-FWD")
        batch_no = "7711A100001"
        self._ensure_batch(batch_no, item_code)

        # Ensure custom template exists if custom_etiket_sablonu is a Link field
        custom_tmpl_name = "Test Internal Transfer Template"
        if not frappe.db.exists("KTA Zebra Templates", custom_tmpl_name):
            frappe.get_doc(
                {
                    "doctype": "KTA Zebra Templates",
                    "doctype_name": custom_tmpl_name,
                    "editor_mode": "Raw ZPL",
                    "zebra_template": "^XA^FO10,10^FD{data.target_warehouse}^FS^XZ",
                }
            ).insert(ignore_permissions=True)

        orig_tmpl = frappe.db.get_value(
            "Stock Entry Type",
            "Return from Production Supply",
            "custom_etiket_sablonu",
        )
        frappe.db.set_value(
            "Stock Entry Type",
            "Return from Production Supply",
            "custom_etiket_sablonu",
            custom_tmpl_name,
        )
        try:
            receipt = frappe.get_doc(
                {
                    "doctype": "Stock Entry",
                    "stock_entry_type": "Material Receipt",
                    "purpose": "Material Receipt",
                    "company": company,
                    "posting_date": nowdate(),
                    "items": [
                        {
                            "item_code": item_code,
                            "t_warehouse": wh_src,
                            "qty": 10.0,
                            "basic_rate": 10.0,
                            "batch_no": batch_no,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            )
            receipt.insert(ignore_permissions=True)
            receipt.submit()

            mock_printer = MagicMock()
            mock_printer.send_batch.return_value = []
            with (
                patch(
                    "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                    return_value=mock_printer,
                ),
                patch(
                    "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                    side_effect=lambda tmpl, data: (
                        f"ZPL:{tmpl}:{data.target_warehouse}"
                    ),
                ) as mock_format,
            ):
                transfer = frappe.get_doc(
                    {
                        "doctype": "Stock Entry",
                        "stock_entry_type": "Return from Production Supply",
                        "purpose": "Material Transfer",
                        "company": company,
                        "posting_date": nowdate(),
                        "items": [
                            {
                                "item_code": item_code,
                                "s_warehouse": wh_src,
                                "t_warehouse": wh_dst,
                                "qty": 10.0,
                                "batch_no": batch_no,
                                "use_serial_batch_fields": 1,
                            }
                        ],
                    }
                )
                transfer.insert(ignore_permissions=True)
                transfer.submit()

                mock_format.reset_mock()
                print_stock_entry_labels(transfer.name)
                mock_format.assert_called_once()
                self.assertEqual(mock_format.call_args[0][0], custom_tmpl_name)
        finally:
            frappe.db.set_value(
                "Stock Entry Type",
                "Return from Production Supply",
                "custom_etiket_sablonu",
                orig_tmpl,
            )


class TestLabelProtectionAndOverrides(KTAUnitTestCase):
    def setUp(self):
        super().setUp()
        if not hasattr(frappe, "local"):
            frappe.local = MagicMock()
        self.mock_db = MagicMock()
        self._orig_db = getattr(frappe.local, "db", None)
        frappe.local.db = self.mock_db

    def tearDown(self):
        frappe.local.db = self._orig_db
        super().tearDown()

    def test_clear_empty_labels_protects_draft_sr_se_pr_and_wo_sut_barcode(self):
        """clear_empty_labels protects batches in Draft SR (batch_no & SABB), Draft SE, Draft PR, and WO labels matched via sut_barcode."""
        candidates = [
            frappe._dict(
                {
                    "name": "LBL-DRAFT-SR",
                    "item_code": "ITEM-1",
                    "batch": "A1111110001",
                    "sut_barcode": "A1111110001",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-DRAFT-SR-SABB",
                    "item_code": "ITEM-1",
                    "batch": "A1111110002",
                    "sut_barcode": "A1111110002",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-DRAFT-SE",
                    "item_code": "ITEM-1",
                    "batch": "A1111110003",
                    "sut_barcode": "A1111110003",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-DRAFT-PR",
                    "item_code": "ITEM-1",
                    "batch": "A1111110004",
                    "sut_barcode": "A1111110004",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-WO-ACTIVE",
                    "item_code": "ITEM-WO",
                    "batch": "W777777",
                    "sut_barcode": "W7777770001",
                    "label_type": "İş Emri Etiketi",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-EMPTY",
                    "item_code": "ITEM-1",
                    "batch": "E9999990001",
                    "sut_barcode": "E9999990001",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
        ]

        def _fake_sql(query, params=None, as_dict=False):
            q = " ".join(query.split())
            if "FROM `tabKTA Stock Label`" in q:
                return candidates
            if "FROM `tabStock Ledger Entry`" in q:
                return []
            if "sabb.docstatus = 1" in q:
                # Active Work Order stock is stored under 11-char sut_barcode, not 7-char base batch
                return [
                    frappe._dict(
                        {
                            "item_code": "ITEM-WO",
                            "batch_no": "W7777770001",
                            "qty": 12.0,
                        }
                    )
                ]
            if "FROM `tabStock Reconciliation Item` sri" in q:
                return [frappe._dict({"batch_no": "A1111110001"})]
            if "sabb.voucher_type = 'Stock Reconciliation'" in q:
                return [frappe._dict({"batch_no": "A1111110002"})]
            if "FROM `tabStock Entry Detail` sed" in q:
                return [frappe._dict({"batch_no": "A1111110003"})]
            if "sabb.voucher_type = 'Stock Entry'" in q:
                return []
            if "FROM `tabPurchase Receipt Item` pri" in q:
                return [frappe._dict({"batch_no": "A1111110004"})]
            if "sabb.voucher_type = 'Purchase Receipt'" in q:
                return []
            return []

        self.mock_db.table_exists.return_value = True
        self.mock_db.sql.side_effect = _fake_sql

        with patch(
            "erpnextkta.kta_stock.label_manager.delete_labels_with_print_logs"
        ) as mock_delete:
            LabelPrinter.clear_empty_labels(
                pairs=[
                    ("ITEM-1", "A1111110001"),
                    ("ITEM-1", "A1111110002"),
                    ("ITEM-1", "A1111110003"),
                    ("ITEM-1", "A1111110004"),
                    ("ITEM-WO", "W7777770001"),
                    ("ITEM-1", "E9999990001"),
                ]
            )

        mock_delete.assert_called_once_with(["LBL-EMPTY"])

    def test_clear_empty_labels_protects_draft_se_and_pr_sabb_entries(self):
        """clear_empty_labels also protects batches referenced solely in Draft SE/PR Serial and Batch Bundles."""
        candidates = [
            frappe._dict(
                {
                    "name": "LBL-SE-SABB",
                    "item_code": "ITEM-1",
                    "batch": "B2222220001",
                    "sut_barcode": "B2222220001",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-PR-SABB",
                    "item_code": "ITEM-1",
                    "batch": "B2222220002",
                    "sut_barcode": "B2222220002",
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
        ]

        def _fake_sql(query, params=None, as_dict=False):
            q = " ".join(query.split())
            if "FROM `tabKTA Stock Label`" in q:
                return candidates
            if "sabb.voucher_type = 'Stock Entry'" in q:
                return [frappe._dict({"batch_no": "B2222220001"})]
            if "sabb.voucher_type = 'Purchase Receipt'" in q:
                return [frappe._dict({"batch_no": "B2222220002"})]
            return []

        self.mock_db.table_exists.return_value = True
        self.mock_db.sql.side_effect = _fake_sql

        with patch(
            "erpnextkta.kta_stock.label_manager.delete_labels_with_print_logs"
        ) as mock_delete:
            LabelPrinter.clear_empty_labels()

        mock_delete.assert_not_called()

    def test_build_zpl_batch_for_labels_applies_qty_and_warehouse_overrides_without_db_mutation(
        self,
    ):
        """_build_zpl_batch_for_labels overrides qty/warehouse solely for ZPL rendering without mutating DB."""
        from erpnextkta.kta_stock.label_manager import (
            _build_zpl_batch_for_labels,
            _normalize_print_batches,
        )

        rows = [
            frappe._dict(
                {
                    "name": "LBL-MULTI-1",
                    "item_code": "ITEM-M1",
                    "item_name": "Multi Item",
                    "qty": 100.0,
                    "uom": "Nos",
                    "batch": "M1234560001",
                    "sut_barcode": "M1234560001",
                    "reference_doctype": "Stock Reconciliation",
                    "reference_name": "MAT-RECO-1",
                    "label_type": "Depo Giriş Etiketi",
                    "source_warehouse": None,
                    "target_warehouse": "WH-TOTAL - KTA",
                }
            ),
            frappe._dict(
                {
                    "name": "LBL-MULTI-2",
                    "item_code": "ITEM-M2",
                    "item_name": "Multi Item 2",
                    "qty": 50.0,
                    "uom": "Nos",
                    "batch": "M1234560002",
                    "sut_barcode": "M1234560002",
                    "reference_doctype": "Stock Reconciliation",
                    "reference_name": "MAT-RECO-1",
                    "label_type": "Depo Giriş Etiketi",
                    "source_warehouse": None,
                    "target_warehouse": "WH-ORIG - KTA",
                }
            ),
        ]
        captured = []

        def _fake_format(tmpl, data):
            captured.append(
                (data.name, data.qty, data.target_warehouse, data.to_warehouse)
            )
            return f"ZPL:{data.name}:{data.qty}:{data.target_warehouse}"

        with (
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.get_all",
                return_value=rows,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_qty",
                side_effect=lambda q: f"{flt(q):g}",
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.ZebraPrinterManager.format_data",
                side_effect=_fake_format,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.frappe.db.exists",
                return_value=True,
            ),
        ):
            zpl_batch, lbl_names = _build_zpl_batch_for_labels(
                ["LBL-MULTI-1", "LBL-MULTI-2"],
                source_doctype="Stock Reconciliation",
                source_name="MAT-RECO-1",
                qty_overrides='{"LBL-MULTI-1": 35.5, "LBL-MULTI-2": 0}',
                warehouse_overrides={"LBL-MULTI-1": "WH-RACK-A - KTA"},
            )

        self.assertEqual(lbl_names, ["LBL-MULTI-1", "LBL-MULTI-2"])
        self.assertEqual(
            captured,
            [
                ("LBL-MULTI-1", "35.5", "WH-RACK-A - KTA", "WH-RACK-A - KTA"),
                ("LBL-MULTI-2", "50", "WH-ORIG - KTA", "WH-ORIG - KTA"),
            ],
        )
        self.assertEqual(
            zpl_batch,
            [
                "ZPL:LBL-MULTI-1:35.5:WH-RACK-A - KTA",
                "ZPL:LBL-MULTI-2:50:WH-ORIG - KTA",
            ],
        )
        self.mock_db.set_value.assert_not_called()
        self.mock_db.sql.assert_not_called()

        normalized = _normalize_print_batches(
            [
                {
                    "label_names": ["LBL-MULTI-1"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-1",
                    "qty_overrides": '{"LBL-MULTI-1": 35.5}',
                    "warehouse_overrides": {"LBL-MULTI-1": "WH-RACK-A - KTA"},
                }
            ]
        )
        self.assertEqual(normalized[0]["qty_overrides"], {"LBL-MULTI-1": 35.5})
        self.assertEqual(
            normalized[0]["warehouse_overrides"],
            {"LBL-MULTI-1": "WH-RACK-A - KTA"},
        )
