"""Unit tests for v4_22_3 reconcile_legacy_10040004_negative_batch patch."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import frappe

from erpnextkta.patches.v4_22_3 import (
    reconcile_legacy_10040004_negative_batch as patch_mod,
)
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestReconcileLegacy10040004Patch(KTAUnitTestCase):
    """Focused unit tests covering guards, posting date, dry run, and submission."""

    def test_resolve_posting_date_returns_target_when_unlocked(self):
        with (
            patch.object(
                patch_mod.frappe.db, "get_single_value", return_value="2026-12-25"
            ),
            patch.object(patch_mod.frappe.db, "sql", return_value=[("2026-12-29",)]),
        ):
            result = patch_mod._resolve_posting_date(patch_mod.TARGET_COMPANY)

        self.assertEqual(result, patch_mod.TARGET_POSTING_DATE)

    def test_resolve_posting_date_advances_after_freeze_and_pcv_locks(self):
        with (
            patch.object(
                patch_mod.frappe.db, "get_single_value", return_value="2026-12-30"
            ),
            patch.object(patch_mod.frappe.db, "sql", return_value=[("2026-12-31",)]),
        ):
            result = patch_mod._resolve_posting_date(patch_mod.TARGET_COMPANY)

        self.assertEqual(result, "2027-01-01")

    def test_skips_when_master_records_missing(self):
        def _fake_exists(doctype, name):
            return not (doctype == "Batch" and name == patch_mod.TARGET_BATCH)

        with (
            patch.object(patch_mod.frappe.db, "exists", side_effect=_fake_exists),
            patch.object(patch_mod, "_has_existing_reconcile_se") as mock_existing,
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod.reconcile_legacy_10040004_negative_batch(dry_run=False)

        self.assertEqual(
            result,
            {
                "status": "skipped",
                "reason": "missing_master_records",
                "stock_entry": None,
            },
        )
        mock_existing.assert_not_called()
        mock_get_doc.assert_not_called()

    def test_skips_when_already_reconciled(self):
        with (
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=True),
            patch.object(patch_mod, "get_sle_batch_warehouse_qty_map") as mock_qty_map,
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod.reconcile_legacy_10040004_negative_batch(dry_run=False)

        self.assertEqual(
            result,
            {
                "status": "skipped",
                "reason": "already_reconciled",
                "stock_entry": None,
            },
        )
        mock_qty_map.assert_not_called()
        mock_get_doc.assert_not_called()

    def test_skips_when_balance_mismatch(self):
        target_pair = (patch_mod.TARGET_BATCH, patch_mod.TARGET_WAREHOUSE)
        with (
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=False),
            patch.object(
                patch_mod,
                "get_sle_batch_warehouse_qty_map",
                return_value={target_pair: -10.0},
            ),
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod.reconcile_legacy_10040004_negative_batch(dry_run=False)

        self.assertEqual(
            result,
            {
                "status": "skipped",
                "reason": "balance_mismatch",
                "balance": -10.0,
                "stock_entry": None,
            },
        )
        mock_get_doc.assert_not_called()

    def test_dry_run_makes_no_writes(self):
        target_pair = (patch_mod.TARGET_BATCH, patch_mod.TARGET_WAREHOUSE)
        with (
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=False),
            patch.object(
                patch_mod,
                "get_sle_batch_warehouse_qty_map",
                return_value={target_pair: -29.0},
            ),
            patch.object(
                patch_mod,
                "_resolve_accounts",
                return_value=("Stock Adj - KTA", "Main - KTA"),
            ),
            patch.object(patch_mod, "_resolve_valuation_rate", return_value=12.5),
            patch.object(patch_mod, "_resolve_posting_date", return_value="2026-12-30"),
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
            patch.object(patch_mod.sr_patch, "_sync_affected_batches") as mock_sync,
        ):
            result = patch_mod.reconcile_legacy_10040004_negative_batch(dry_run=True)

        self.assertEqual(
            result,
            {
                "status": "dry_run",
                "posting_date": "2026-12-30",
                "posting_time": "18:20:00",
                "valuation_rate": 12.5,
                "balance": -29.0,
                "stock_entry": None,
            },
        )
        mock_get_doc.assert_not_called()
        mock_sync.assert_not_called()

    def test_live_run_submits_receipt_restores_flags_and_batch_state_and_syncs(self):
        target_pair = (patch_mod.TARGET_BATCH, patch_mod.TARGET_WAREHOUSE)
        events: list[tuple] = []
        created_payloads: list[dict] = []

        def _fake_get_value(doctype, name, fieldname):
            self.assertEqual(
                (doctype, name, fieldname), ("Batch", "LEGACY-10040004", "disabled")
            )
            return 1

        def _fake_set_value(doctype, name, fieldname, value, update_modified=True):
            events.append(
                ("set_value", doctype, name, fieldname, value, update_modified)
            )

        def _fake_clear_cache(doctype, name):
            events.append(("clear_cache", doctype, name))

        def _fake_get_doc(payload):
            created_payloads.append(payload)
            doc = MagicMock()
            doc.name = "SE-LEGACY-001"
            doc.submit.side_effect = lambda: events.append(("submit", doc.name))
            return doc

        fake_flags = frappe._dict()
        with (
            patch.object(patch_mod.frappe, "flags", fake_flags),
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=False),
            patch.object(
                patch_mod,
                "get_sle_batch_warehouse_qty_map",
                return_value={target_pair: -29.0},
            ),
            patch.object(
                patch_mod,
                "_resolve_accounts",
                return_value=("Stock Adj - KTA", "Main - KTA"),
            ),
            patch.object(patch_mod, "_resolve_valuation_rate", return_value=12.5),
            patch.object(patch_mod, "_resolve_posting_date", return_value="2026-12-30"),
            patch.object(patch_mod.frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(patch_mod.frappe.db, "set_value", side_effect=_fake_set_value),
            patch.object(
                patch_mod.frappe, "clear_document_cache", side_effect=_fake_clear_cache
            ),
            patch.object(patch_mod.frappe, "get_doc", side_effect=_fake_get_doc),
            patch.object(patch_mod.sr_patch, "_sync_affected_batches") as mock_sync,
        ):
            result = patch_mod.reconcile_legacy_10040004_negative_batch(dry_run=False)

        self.assertEqual(
            result,
            {
                "status": "reconciled",
                "posting_date": "2026-12-30",
                "posting_time": "18:20:00",
                "valuation_rate": 12.5,
                "balance": -29.0,
                "stock_entry": "SE-LEGACY-001",
            },
        )
        self.assertNotIn("kta_ignore_reco_lock", fake_flags)
        self.assertEqual(
            events,
            [
                ("set_value", "Batch", patch_mod.TARGET_BATCH, "disabled", 0, False),
                ("clear_cache", "Batch", patch_mod.TARGET_BATCH),
                ("submit", "SE-LEGACY-001"),
                ("set_value", "Batch", patch_mod.TARGET_BATCH, "disabled", 1, False),
                ("clear_cache", "Batch", patch_mod.TARGET_BATCH),
            ],
        )
        self.assertEqual(len(created_payloads), 1)
        payload = created_payloads[0]
        self.assertEqual(payload["stock_entry_type"], "Material Receipt")
        self.assertEqual(payload["posting_date"], "2026-12-30")
        self.assertEqual(payload["posting_time"], "18:20:00")
        self.assertEqual(payload["items"][0]["qty"], 29.0)
        self.assertEqual(payload["items"][0]["batch_no"], patch_mod.TARGET_BATCH)
        self.assertEqual(payload["items"][0]["t_warehouse"], patch_mod.TARGET_WAREHOUSE)
        self.assertEqual(payload["items"][0]["basic_rate"], 12.5)
        mock_sync.assert_called_once_with({patch_mod.TARGET_BATCH}, dry_run=False)
