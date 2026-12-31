"""Unit tests for v4_22_3 reconcile_batch_qty_and_e49fd430001 idempotent patch."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import frappe

from erpnextkta.patches.v4_22_3 import (
    reconcile_batch_qty_and_e49fd430001 as patch_mod,
)
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestReconcileBatchQtyPatch(KTAUnitTestCase):
    """Focused unit tests covering posting date, guards, dry run, and orchestration."""

    def test_resolve_posting_date_returns_target_when_no_locks(self):
        with (
            patch.object(patch_mod.frappe.db, "get_single_value", return_value=None),
            patch.object(patch_mod.frappe.db, "sql", return_value=[(None,)]),
        ):
            result = patch_mod._resolve_posting_date(patch_mod.TARGET_COMPANY)

        self.assertEqual(result, patch_mod.TARGET_POSTING_DATE)

    def test_resolve_posting_date_returns_target_when_locks_earlier(self):
        with (
            patch.object(
                patch_mod.frappe.db, "get_single_value", return_value="2026-12-20"
            ),
            patch.object(patch_mod.frappe.db, "sql", return_value=[("2026-12-25",)]),
        ):
            result = patch_mod._resolve_posting_date(patch_mod.TARGET_COMPANY)

        self.assertEqual(result, patch_mod.TARGET_POSTING_DATE)

    def test_resolve_posting_date_advances_after_stock_freeze_date(self):
        with (
            patch.object(
                patch_mod.frappe.db, "get_single_value", return_value="2026-12-29"
            ),
            patch.object(patch_mod.frappe.db, "sql", return_value=[(None,)]),
        ):
            result = patch_mod._resolve_posting_date(patch_mod.TARGET_COMPANY)

        self.assertEqual(result, "2026-12-30")

    def test_resolve_posting_date_advances_after_pcv_period_end_date(self):
        with (
            patch.object(
                patch_mod.frappe.db, "get_single_value", return_value="2026-12-29"
            ),
            patch.object(patch_mod.frappe.db, "sql", return_value=[("2026-12-31",)]),
        ):
            result = patch_mod._resolve_posting_date(patch_mod.TARGET_COMPANY)

        self.assertEqual(result, "2027-01-01")

    def test_reconcile_skips_when_master_records_missing(self):
        def _fake_exists(doctype, name):
            return doctype != "Batch" or name != patch_mod.NEG_BATCH

        with (
            patch.object(patch_mod.frappe.db, "exists", side_effect=_fake_exists),
            patch.object(patch_mod, "_has_existing_reconcile_se") as mock_existing,
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod._reconcile_e49fd430001(dry_run=False)

        self.assertEqual(
            result,
            {
                "status": "skipped",
                "reason": "missing_master_records",
                "stock_entries": [],
            },
        )
        mock_existing.assert_not_called()
        mock_get_doc.assert_not_called()

    def test_reconcile_skips_when_already_reconciled(self):
        with (
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=True),
            patch.object(patch_mod, "_get_sle_batch_wh_qty") as mock_qty,
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod._reconcile_e49fd430001(dry_run=False)

        self.assertEqual(
            result,
            {
                "status": "skipped",
                "reason": "already_reconciled",
                "stock_entries": [],
            },
        )
        mock_qty.assert_not_called()
        mock_get_doc.assert_not_called()

    def test_reconcile_skips_when_balances_do_not_match(self):
        balances = {
            patch_mod.NEG_BATCH: -100.0,
            patch_mod.POS_BATCH_1: 56.0,
            patch_mod.POS_BATCH_2: 112.0,
        }
        with (
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod.frappe.db, "get_value", return_value=0),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=False),
            patch.object(
                patch_mod,
                "_get_sle_batch_wh_qty",
                side_effect=lambda batch, _wh: balances[batch],
            ),
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod._reconcile_e49fd430001(dry_run=False)

        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "balance_mismatch")
        self.assertEqual(result["balances"], balances)
        self.assertEqual(result["stock_entries"], [])
        mock_get_doc.assert_not_called()

    def test_reconcile_dry_run_does_not_create_stock_entries(self):
        balances = {
            patch_mod.NEG_BATCH: patch_mod.EXPECTED_NEG_QTY,
            patch_mod.POS_BATCH_1: patch_mod.EXPECTED_POS_QTY_1,
            patch_mod.POS_BATCH_2: patch_mod.EXPECTED_POS_QTY_2,
        }
        with (
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod.frappe.db, "get_value", return_value=0),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=False),
            patch.object(
                patch_mod,
                "_get_sle_batch_wh_qty",
                side_effect=lambda batch, _wh: balances[batch],
            ),
            patch.object(
                patch_mod,
                "_resolve_accounts",
                return_value=("Stock Adj - KTA", "Main - KTA"),
            ),
            patch.object(patch_mod, "_resolve_posting_date", return_value="2026-12-30"),
            patch.object(patch_mod, "_resolve_valuation_rate", return_value=40.5),
            patch.object(patch_mod.frappe, "get_doc") as mock_get_doc,
        ):
            result = patch_mod._reconcile_e49fd430001(dry_run=True)

        self.assertEqual(
            result,
            {
                "status": "dry_run",
                "posting_date": "2026-12-30",
                "valuation_rate": 40.5,
                "balances": balances,
                "stock_entries": [],
            },
        )
        mock_get_doc.assert_not_called()

    def test_reconcile_submits_paired_entries_and_restores_flag(self):
        balances = {
            patch_mod.NEG_BATCH: patch_mod.EXPECTED_NEG_QTY,
            patch_mod.POS_BATCH_1: patch_mod.EXPECTED_POS_QTY_1,
            patch_mod.POS_BATCH_2: patch_mod.EXPECTED_POS_QTY_2,
        }
        created_docs = []

        def _fake_get_doc(payload):
            doc = MagicMock()
            doc.name = f"SE-TEST-{len(created_docs) + 1}"
            doc.payload = payload
            created_docs.append(doc)
            return doc

        fake_flags = frappe._dict()
        with (
            patch.object(patch_mod.frappe, "flags", fake_flags),
            patch.object(patch_mod.frappe.db, "exists", return_value=True),
            patch.object(patch_mod.frappe.db, "get_value", return_value=0),
            patch.object(patch_mod, "_has_existing_reconcile_se", return_value=False),
            patch.object(
                patch_mod,
                "_get_sle_batch_wh_qty",
                side_effect=lambda batch, _wh: balances[batch],
            ),
            patch.object(
                patch_mod,
                "_resolve_accounts",
                return_value=("Stock Adj - KTA", "Main - KTA"),
            ),
            patch.object(patch_mod, "_resolve_posting_date", return_value="2026-12-30"),
            patch.object(patch_mod, "_resolve_valuation_rate", return_value=35.612955),
            patch.object(patch_mod.frappe, "get_doc", side_effect=_fake_get_doc),
        ):
            result = patch_mod._reconcile_e49fd430001(dry_run=False)

        self.assertEqual(result["status"], "reconciled")
        self.assertEqual(result["stock_entries"], ["SE-TEST-1", "SE-TEST-2"])
        self.assertNotIn("kta_ignore_reco_lock", fake_flags)

        receipt_payload = created_docs[0].payload
        self.assertEqual(receipt_payload["stock_entry_type"], "Material Receipt")
        self.assertEqual(len(receipt_payload["items"]), 1)
        self.assertEqual(receipt_payload["items"][0]["batch_no"], patch_mod.NEG_BATCH)
        self.assertEqual(receipt_payload["items"][0]["qty"], 168.0)
        self.assertEqual(receipt_payload["items"][0]["basic_rate"], 35.612955)
        self.assertEqual(
            receipt_payload["items"][0]["expense_account"], "Stock Adj - KTA"
        )
        self.assertEqual(receipt_payload["items"][0]["cost_center"], "Main - KTA")

        issue_payload = created_docs[1].payload
        self.assertEqual(issue_payload["stock_entry_type"], "Material Issue")
        self.assertEqual(len(issue_payload["items"]), 2)
        self.assertEqual(issue_payload["items"][0]["batch_no"], patch_mod.POS_BATCH_1)
        self.assertEqual(issue_payload["items"][0]["qty"], 56.0)
        self.assertEqual(issue_payload["items"][1]["batch_no"], patch_mod.POS_BATCH_2)
        self.assertEqual(issue_payload["items"][1]["qty"], 112.0)
        for item in issue_payload["items"]:
            self.assertEqual(item["expense_account"], "Stock Adj - KTA")
            self.assertEqual(item["cost_center"], "Main - KTA")

        for doc in created_docs:
            doc.insert.assert_called_once_with(ignore_permissions=True)
            doc.submit.assert_called_once_with()

    def test_sync_stale_batch_qtys_dry_run_skips_update(self):
        executed_queries: list[str] = []

        def _fake_sql(query, params=None):
            executed_queries.append(query)
            if "SELECT COUNT(*)" in query:
                self.assertIn("INNER JOIN `tabStock Ledger Entry` sle", query)
                self.assertIn("sle.is_cancelled = 0", query)
                self.assertIn("sle.serial_and_batch_bundle IS NULL", query)
                self.assertNotIn("UPDATE `tabBatch`", query)
                self.assertEqual(params, (patch_mod.EPSILON,))
                return [(3,)]
            raise AssertionError(f"Unexpected SQL in dry_run: {query}")

        with patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql):
            result = patch_mod._sync_stale_batch_qtys(dry_run=True)

        self.assertEqual(
            result,
            {"stale_batches": 3, "updated_batches": 0, "dry_run": True},
        )
        self.assertEqual(len(executed_queries), 1)

    def test_sync_stale_batch_qtys_uses_single_dml_update(self):
        executed_queries: list[tuple[str, object]] = []

        def _fake_sql(query, params=None):
            executed_queries.append((query, params))
            if "UPDATE `tabBatch` b" in query:
                return []
            if "SELECT ROW_COUNT()" in query:
                return [(2,)]
            raise AssertionError(f"Unexpected SQL in DML update: {query}")

        with patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql):
            result = patch_mod._sync_stale_batch_qtys(dry_run=False)

        self.assertEqual(
            result,
            {"stale_batches": 2, "updated_batches": 2, "dry_run": False},
        )
        self.assertEqual(len(executed_queries), 2)
        update_sql, update_params = executed_queries[0]
        self.assertEqual(update_params, (patch_mod.EPSILON,))
        self.assertIn("UPDATE `tabBatch` b", update_sql)
        self.assertIn("INNER JOIN `tabStock Ledger Entry` sle", update_sql)
        self.assertIn("sle.is_cancelled = 0", update_sql)
        self.assertIn("sle.serial_and_batch_bundle IS NULL", update_sql)
        for query, _ in executed_queries:
            upper_sql = query.upper()
            self.assertNotIn("CREATE ", upper_sql)
            self.assertNotIn("DROP ", upper_sql)

    def test_sync_stale_batch_qtys_noop_when_row_count_zero(self):
        def _fake_sql(query, params=None):
            if "UPDATE `tabBatch` b" in query:
                return []
            if "SELECT ROW_COUNT()" in query:
                return [(0,)]
            raise AssertionError(f"Unexpected SQL: {query}")

        with patch.object(patch_mod.frappe.db, "sql", side_effect=_fake_sql):
            result = patch_mod._sync_stale_batch_qtys(dry_run=False)

        self.assertEqual(
            result,
            {"stale_batches": 0, "updated_batches": 0, "dry_run": False},
        )

    def test_orchestrator_runs_both_steps_in_order_with_dry_run(self):
        call_order: list[tuple[str, bool]] = []

        def _fake_e49(dry_run=False):
            call_order.append(("e49", dry_run))
            return {"status": "dry_run", "stock_entries": []}

        def _fake_sync(dry_run=False):
            call_order.append(("sync", dry_run))
            return {"stale_batches": 1, "updated_batches": 0, "dry_run": dry_run}

        with (
            patch.object(patch_mod, "_reconcile_e49fd430001", side_effect=_fake_e49),
            patch.object(patch_mod, "_sync_stale_batch_qtys", side_effect=_fake_sync),
        ):
            result = patch_mod.reconcile_batch_qty_and_e49fd430001(dry_run=True)

        self.assertEqual(call_order, [("e49", True), ("sync", True)])
        self.assertEqual(
            result,
            {
                "e49fd430001": {"status": "dry_run", "stock_entries": []},
                "batch_qty_sync": {
                    "stale_batches": 1,
                    "updated_batches": 0,
                    "dry_run": True,
                },
            },
        )

    def test_submit_temporarily_enables_and_restores_disabled_batch(self):
        events: list[tuple] = []

        def _fake_get_value(doctype, name, fieldname):
            self.assertEqual((doctype, fieldname), ("Batch", "disabled"))
            return 1 if name == patch_mod.POS_BATCH_2 else 0

        def _fake_set_value(doctype, name, fieldname, value, update_modified=True):
            events.append(("set_value", name, fieldname, value, update_modified))

        def _fake_clear_cache(doctype, name):
            events.append(("clear_cache", doctype, name))

        def _fake_get_doc(payload):
            doc = MagicMock()
            doc.name = f"SE-{payload['stock_entry_type']}"
            doc.submit.side_effect = lambda: events.append(("submit", doc.name))
            return doc

        fake_flags = frappe._dict()
        with (
            patch.object(patch_mod.frappe, "flags", fake_flags),
            patch.object(patch_mod.frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(patch_mod.frappe.db, "set_value", side_effect=_fake_set_value),
            patch.object(
                patch_mod.frappe, "clear_document_cache", side_effect=_fake_clear_cache
            ),
            patch.object(patch_mod.frappe, "get_doc", side_effect=_fake_get_doc),
        ):
            se_names = patch_mod._submit_reconciliation_entries(
                posting_date="2026-12-30",
                valuation_rate=35.612955,
                expense_account="Stock Adj - KTA",
                cost_center="Main - KTA",
            )

        self.assertEqual(se_names, ["SE-Material Receipt", "SE-Material Issue"])
        self.assertNotIn("kta_ignore_reco_lock", fake_flags)
        self.assertEqual(
            events,
            [
                ("set_value", patch_mod.POS_BATCH_2, "disabled", 0, False),
                ("clear_cache", "Batch", patch_mod.POS_BATCH_2),
                ("submit", "SE-Material Receipt"),
                ("submit", "SE-Material Issue"),
                ("set_value", patch_mod.POS_BATCH_2, "disabled", 1, False),
                ("clear_cache", "Batch", patch_mod.POS_BATCH_2),
            ],
        )

    def test_temporarily_enable_batches_restores_on_exception(self):
        events: list[tuple] = []

        def _fake_get_value(_doctype, name, _fieldname):
            return 1 if name == patch_mod.POS_BATCH_2 else 0

        def _fake_set_value(_doctype, name, fieldname, value, update_modified=True):
            events.append(("set_value", name, fieldname, value, update_modified))

        def _fake_clear_cache(doctype, name):
            events.append(("clear_cache", doctype, name))

        with (
            patch.object(patch_mod.frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(patch_mod.frappe.db, "set_value", side_effect=_fake_set_value),
            patch.object(
                patch_mod.frappe, "clear_document_cache", side_effect=_fake_clear_cache
            ),
            self.assertRaises(RuntimeError),
            patch_mod._temporarily_enable_batches(
                (patch_mod.NEG_BATCH, patch_mod.POS_BATCH_1, patch_mod.POS_BATCH_2)
            ),
        ):
            raise RuntimeError("boom")

        self.assertEqual(
            events,
            [
                ("set_value", patch_mod.POS_BATCH_2, "disabled", 0, False),
                ("clear_cache", "Batch", patch_mod.POS_BATCH_2),
                ("set_value", patch_mod.POS_BATCH_2, "disabled", 1, False),
                ("clear_cache", "Batch", patch_mod.POS_BATCH_2),
            ],
        )
