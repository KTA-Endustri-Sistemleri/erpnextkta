from types import SimpleNamespace
from unittest.mock import patch

import frappe
from erpnext.stock.doctype.purchase_receipt.purchase_receipt import PurchaseReceipt

from erpnextkta.overrides.KTAPurchaseReceipt import KTAPurchaseReceipt
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestKTAPurchaseReceiptLabelEnqueue(KTAUnitTestCase):
    def _make_purchase_receipt(self):
        row_1 = SimpleNamespace(
            name="ROW-1",
            item_code="ITEM-1",
            get=lambda k, d=None: "ITEM-1" if k == "item_code" else d,
        )
        row_2 = SimpleNamespace(
            name="ROW-2",
            item_code="ITEM-2",
            get=lambda k, d=None: "ITEM-2" if k == "item_code" else d,
        )
        pr = object.__new__(KTAPurchaseReceipt)
        pr.docstatus = 1
        pr.is_return = 0
        pr.company = "_Test Company"
        pr.doctype = "Purchase Receipt"
        pr.name = "MAT-PRE-TEST-001"
        pr.items = [row_1, row_2]
        pr.flags = SimpleNamespace()
        return pr, {"ROW-1": row_1, "ROW-2": row_2}

    def _submit_with_mocks(self, split_side_effect):
        pr, rows_by_name = self._make_purchase_receipt()

        def _fake_get_doc(doctype, name=None, *args, **kwargs):
            if doctype == "Item":
                return SimpleNamespace(get=lambda k, d=None: 0)
            if doctype == "Purchase Receipt Item":
                return rows_by_name[name]
            raise AssertionError(f"Unexpected get_doc call: {doctype} {name}")

        orig_user = getattr(frappe.session, "user", None)
        with (
            patch.object(KTAPurchaseReceipt, "verify_batch"),
            patch.object(KTAPurchaseReceipt, "_ensure_base_batch"),
            patch.object(
                KTAPurchaseReceipt, "make_bundle_using_old_serial_batch_fields"
            ),
            patch.object(KTAPurchaseReceipt, "set_serial_and_batch_bundle"),
            patch.object(PurchaseReceipt, "on_submit"),
            patch("erpnextkta.overrides.KTAPurchaseReceipt.make_quality_inspections"),
            patch(
                "erpnextkta.overrides.KTAPurchaseReceipt.frappe.get_doc",
                side_effect=_fake_get_doc,
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.custom_split_kta_batches",
                side_effect=split_side_effect,
            ) as mock_split,
            patch("erpnextkta.kta_stock.label_manager.frappe.enqueue") as mock_enqueue,
        ):
            frappe.session.user = "pr_user@example.com"
            try:
                pr.on_submit()
            finally:
                frappe.session.user = orig_user

        return mock_split, mock_enqueue

    def test_on_submit_chunks_created_labels_in_batches_of_50(self):
        """KTAPurchaseReceipt.on_submit splits created PR labels into 50-label async chunks."""
        row_1_labels = [f"LBL-1-{i:03d}" for i in range(60)]
        row_2_labels = [f"LBL-2-{i:03d}" for i in range(60)]
        expected_labels = row_1_labels + row_2_labels

        def _fake_split(row=None, **_kwargs):
            if row.name == "ROW-1":
                return list(row_1_labels)
            if row.name == "ROW-2":
                return list(row_2_labels)
            return []

        mock_split, mock_enqueue = self._submit_with_mocks(_fake_split)

        self.assertEqual(mock_split.call_count, 2)
        for call_args in mock_split.call_args_list:
            self.assertEqual(call_args.kwargs["submitting_user"], "pr_user@example.com")
            self.assertIs(call_args.kwargs["enqueue_print"], False)

        self.assertEqual(mock_enqueue.call_count, 3)

        chunks = []
        for args, kwargs in mock_enqueue.call_args_list:
            self.assertEqual(
                args[0],
                "erpnextkta.kta_stock.label_manager._print_pr_labels_by_names",
            )
            self.assertEqual(kwargs["queue"], "short")
            self.assertEqual(kwargs["timeout"], 240)
            self.assertIs(kwargs["now"], False)
            self.assertIs(kwargs["enqueue_after_commit"], True)
            self.assertEqual(kwargs["user"], "pr_user@example.com")
            chunks.append(kwargs["label_names"])

        self.assertEqual([len(chunk) for chunk in chunks], [50, 50, 20])
        self.assertEqual(chunks[0], expected_labels[:50])
        self.assertEqual(chunks[1], expected_labels[50:100])
        self.assertEqual(chunks[2], expected_labels[100:])

    def test_on_submit_skips_enqueue_when_no_labels_created(self):
        """KTAPurchaseReceipt.on_submit does not enqueue print jobs when no labels are created."""
        mock_split, mock_enqueue = self._submit_with_mocks(lambda **_kwargs: [])

        self.assertEqual(mock_split.call_count, 2)
        mock_enqueue.assert_not_called()
