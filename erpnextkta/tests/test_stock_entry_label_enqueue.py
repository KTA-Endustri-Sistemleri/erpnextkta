from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from erpnext.stock.doctype.stock_entry.stock_entry import StockEntry

from erpnextkta.overrides import KTAStockEntry as kta_stock_entry_module
from erpnextkta.overrides.KTAStockEntry import KTAStockEntry
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestKTAStockEntryLabelEnqueue(KTAUnitTestCase):
    """Pure unit tests for KTAStockEntry.on_submit label print enqueueing."""

    def _make_stock_entry(self, stock_entry_type="Material Transfer"):
        se = object.__new__(KTAStockEntry)
        se.doctype = "Stock Entry"
        se.name = "MAT-STE-TEST-001"
        se.docstatus = 1
        se.stock_entry_type = stock_entry_type
        se.flags = SimpleNamespace()
        return se

    def _submit_with_mocks(
        self, stock_entry_type="Material Transfer", printable_value=1
    ):
        se = self._make_stock_entry(stock_entry_type=stock_entry_type)
        mock_db = MagicMock()
        mock_db.get_value.return_value = printable_value

        with (
            patch.object(StockEntry, "on_submit"),
            patch.object(kta_stock_entry_module.frappe, "db", mock_db),
            patch.object(
                kta_stock_entry_module.frappe,
                "session",
                SimpleNamespace(user="se_user@example.com"),
            ),
            patch(
                "erpnextkta.kta_stock.label_manager.enqueue_stock_entry_label_print",
                create=True,
            ) as mock_enqueue,
        ):
            se.on_submit()

        return mock_db, mock_enqueue

    def test_on_submit_enqueues_label_print_when_printable_enabled(self):
        """KTAStockEntry.on_submit delegates label print enqueueing when enabled on Stock Entry Type."""
        mock_db, mock_enqueue = self._submit_with_mocks(
            stock_entry_type="Material Transfer",
            printable_value=1,
        )

        mock_db.get_value.assert_called_once_with(
            "Stock Entry Type",
            "Material Transfer",
            "custom_etiket_basilabilir",
        )
        mock_enqueue.assert_called_once_with(
            "MAT-STE-TEST-001",
            user="se_user@example.com",
        )

    def test_on_submit_skips_enqueue_when_printable_disabled(self):
        """KTAStockEntry.on_submit does not enqueue label print when custom_etiket_basilabilir is falsy."""
        for printable_value in (0, None):
            with self.subTest(printable_value=printable_value):
                mock_db, mock_enqueue = self._submit_with_mocks(
                    stock_entry_type="Material Transfer",
                    printable_value=printable_value,
                )

                mock_db.get_value.assert_called_once_with(
                    "Stock Entry Type",
                    "Material Transfer",
                    "custom_etiket_basilabilir",
                )
                mock_enqueue.assert_not_called()

    def test_on_submit_skips_enqueue_when_stock_entry_type_empty(self):
        """KTAStockEntry.on_submit does not query DB or enqueue when stock_entry_type is empty."""
        for stock_entry_type in (None, ""):
            with self.subTest(stock_entry_type=stock_entry_type):
                mock_db, mock_enqueue = self._submit_with_mocks(
                    stock_entry_type=stock_entry_type,
                    printable_value=1,
                )

                mock_db.get_value.assert_not_called()
                mock_enqueue.assert_not_called()
