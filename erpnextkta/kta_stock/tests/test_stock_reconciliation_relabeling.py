from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import flt, nowdate, nowtime

from erpnextkta.kta_stock.services import stock_reconciliation_lock
from erpnextkta.kta_stock.services.relabeling_service import (
    get_batch_ledger_balances,
    is_standard_kta_box_batch,
)
from erpnextkta.kta_stock.setup import setup
from erpnextkta.tests.test_utils import KTABaseTestCase, KTAUnitTestCase


class TestStockReconciliationRelabeling(KTABaseTestCase):
    def setUp(self):
        super().setUp()
        setup()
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

    def _ensure_test_warehouses(self, suffix="base"):
        company = "_Test Company"
        parent_wh = frappe.db.get_value(
            "Warehouse", {"company": company, "is_group": 1}, "name"
        )
        group_name = f"_Test Reco Hub Grp {suffix} - _TC"
        if not frappe.db.exists("Warehouse", group_name):
            group_doc = frappe.get_doc(
                {
                    "doctype": "Warehouse",
                    "warehouse_name": f"_Test Reco Hub Grp {suffix}",
                    "company": company,
                    "parent_warehouse": parent_wh,
                    "is_group": 1,
                }
            ).insert(ignore_permissions=True)
            group_name = group_doc.name

        leaf_names = []
        for label in (f"_Test Reco Leaf A {suffix}", f"_Test Reco Leaf B {suffix}"):
            wh_name = f"{label} - _TC"
            if not frappe.db.exists("Warehouse", wh_name):
                wh_doc = frappe.get_doc(
                    {
                        "doctype": "Warehouse",
                        "warehouse_name": label,
                        "company": company,
                        "parent_warehouse": group_name,
                        "is_group": 0,
                    }
                ).insert(ignore_permissions=True)
                wh_name = wh_doc.name
            leaf_names.append(wh_name)

        return company, group_name, leaf_names[0], leaf_names[1]

    def _ensure_fractional_uom(self, uom_name="_Test Kg"):
        if not frappe.db.exists("UOM", uom_name):
            frappe.get_doc(
                {
                    "doctype": "UOM",
                    "uom_name": uom_name,
                    "must_be_whole_number": 0,
                    "enabled": 1,
                }
            ).insert(ignore_permissions=True)
        return uom_name

    def _ensure_batch_item(self, item_code="_TEST-SR-RELABEL-ITEM"):
        uom = self._ensure_fractional_uom()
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
            frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": item_code,
                    "item_name": item_code,
                    "item_group": "_Test Item Group KTA",
                    "is_stock_item": 1,
                    "stock_uom": uom,
                    "has_batch_no": 1,
                    "create_new_batch": 0,
                }
            ).insert(ignore_permissions=True)
        return item_code

    def _ensure_batch(self, batch_id, item_code, **kwargs):
        if frappe.db.exists("Batch", batch_id):
            return frappe.get_doc("Batch", batch_id)
        payload = {
            "doctype": "Batch",
            "batch_id": batch_id,
            "item": item_code,
            "batch_qty": 0,
        }
        payload.update(kwargs)
        doc = frappe.get_doc(payload)
        doc.flags.ignore_links = True
        doc.insert(ignore_permissions=True)
        return doc

    def _receive_stock(
        self, item_code, warehouse, batch_no, qty, rate=15.0, company="_Test Company"
    ):
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": company,
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "items": [
                    {
                        "item_code": item_code,
                        "t_warehouse": warehouse,
                        "qty": flt(qty),
                        "basic_rate": flt(rate),
                        "allow_zero_valuation_rate": 1 if flt(rate) <= 0 else 0,
                        "batch_no": batch_no,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_pr_label(
        self, item_code, batch_no, qty, warehouse, pr_name="MAT-PRE-SR-TEST"
    ):
        lbl = frappe.get_doc(
            {
                "doctype": "KTA Stock Label",
                "label_type": "Depo Giriş Etiketi",
                "reference_doctype": "Purchase Receipt",
                "reference_name": pr_name,
                "item_code": item_code,
                "qty": flt(qty),
                "uom": self._ensure_fractional_uom(),
                "batch": batch_no,
                "sut_barcode": batch_no,
                "target_warehouse": warehouse,
                "quality_ref": "QI-SR-TEST",
                "supplier_delivery_note": "IRS-SR-01",
                "gr_posting_date": nowdate(),
            }
        )
        lbl.flags.ignore_links = True
        lbl.insert(ignore_permissions=True)
        return lbl

    def test_list_and_preview_reads_submitted_v15_bundle(self):
        """Submitted Stock Reconciliation with row.batch_no=None reads inward SABE entries and computes exact preview statuses."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            get_stock_reconciliation_label_preview,
            list_stock_reconciliations,
        )

        company, _, wh_a, wh_b = self._ensure_test_warehouses("prv")
        item_code = self._ensure_batch_item("_TEST-SR-PREVIEW-ITEM")
        lot_prefix = f"P{frappe.generate_hash('', 6).upper()}"
        std_changed_batch = f"{lot_prefix}0001"
        std_valid_batch = f"{lot_prefix}0002"
        legacy_batch = f"LEGACY-PRV-{frappe.generate_hash('', 5).upper()}"

        self._ensure_batch(std_changed_batch, item_code)
        self._ensure_batch(std_valid_batch, item_code)
        self._ensure_batch(legacy_batch, item_code)

        self._receive_stock(
            item_code, wh_a, std_changed_batch, 40.0, rate=10.0, company=company
        )
        self._receive_stock(
            item_code, wh_a, std_valid_batch, 10.0, rate=10.0, company=company
        )
        self._receive_stock(
            item_code, wh_a, legacy_batch, 20.0, rate=10.0, company=company
        )

        # Existing labels: changed batch had 40 on PR label (now counted 30), valid batch matches 10
        self._create_pr_label(item_code, std_changed_batch, 40.0, wh_a)
        self._create_pr_label(item_code, std_valid_batch, 10.0, wh_a)

        bundle = frappe.get_doc(
            {
                "doctype": "Serial and Batch Bundle",
                "item_code": item_code,
                "warehouse": wh_a,
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "voucher_type": "Stock Reconciliation",
                "type_of_transaction": "Inward",
                "company": company,
                "entries": [
                    {
                        "batch_no": std_changed_batch,
                        "qty": 30.0,
                        "warehouse": wh_a,
                        "incoming_rate": 10.0,
                        "is_outward": 0,
                    },
                    {
                        "batch_no": legacy_batch,
                        "qty": 20.0,
                        "warehouse": wh_a,
                        "incoming_rate": 10.0,
                        "is_outward": 0,
                    },
                ],
            }
        ).insert(ignore_permissions=True)

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "qty": 50.0,
                        "valuation_rate": 10.0,
                        "use_serial_batch_fields": 0,
                        "serial_and_batch_bundle": bundle.name,
                    }
                ],
            }
        )
        sr.insert(ignore_permissions=True)
        sr.submit()

        # Also create a Submitted Stock Reconciliation for std_valid_batch in wh_b
        self._receive_stock(
            item_code, wh_b, std_valid_batch, 10.0, rate=10.0, company=company
        )
        sr_valid = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_b,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_b,
                        "batch_no": std_valid_batch,
                        "qty": 10.0,
                        "current_qty": 10.0,
                        "valuation_rate": 10.0,
                        "current_valuation_rate": 10.0,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        ).insert(ignore_permissions=True)
        sr_valid.submit()

        listed = list_stock_reconciliations(
            status_filter="submitted", warehouse=wh_a, search=sr.name
        )
        self.assertEqual([r["name"] for r in listed], [sr.name])
        self.assertEqual(listed[0]["item_count"], 1)

        preview = get_stock_reconciliation_label_preview(sr.name)
        self.assertEqual(preview["doc"]["name"], sr.name)
        self.assertEqual(preview["doc"]["docstatus"], 1)
        by_batch = {r["batch_no"]: r for r in preview["rows"]}
        self.assertEqual(set(by_batch.keys()), {std_changed_batch, legacy_batch})

        self.assertEqual(by_batch[std_changed_batch]["status"], "qty_changed")
        self.assertEqual(flt(by_batch[std_changed_batch]["qty"]), 30.0)
        self.assertEqual(flt(by_batch[std_changed_batch]["label_qty"]), 40.0)
        self.assertTrue(by_batch[std_changed_batch]["suggested_mode1_selected"])

        self.assertEqual(by_batch[legacy_batch]["status"], "legacy_batch")
        self.assertTrue(by_batch[legacy_batch]["is_legacy"])
        self.assertTrue(by_batch[legacy_batch]["suggested_mode1_selected"])

        self.assertEqual(preview["summary"]["total_positive"], 2)
        self.assertEqual(preview["summary"]["qty_changed"], 1)
        self.assertEqual(preview["summary"]["legacy_batch"], 1)

        valid_preview = get_stock_reconciliation_label_preview(sr_valid.name)
        self.assertEqual(len(valid_preview["rows"]), 1)
        valid_row = valid_preview["rows"][0]
        self.assertEqual(valid_row["status"], "valid")
        self.assertFalse(valid_row["suggested_mode1_selected"])

    def test_draft_submit_and_print_converts_legacy_without_doubling_stock(self):
        """Draft Stock Reconciliation converts LEGACY batch into 2 boxes, zeroes LEGACY ledger qty, cleans old label, and prints."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            submit_and_print_stock_reconciliation,
        )

        company, _, wh_a, _ = self._ensure_test_warehouses("leg")
        item_code = self._ensure_batch_item("_TEST-SR-DRAFT-LEG-ITEM")
        legacy_batch = f"LEGACY-DRF-{frappe.generate_hash('', 5).upper()}"
        self._ensure_batch(legacy_batch, item_code, manufacturing_date="2024-08-01")
        self._receive_stock(
            item_code, wh_a, legacy_batch, 77.5, rate=18.0, company=company
        )
        stale_lbl = self._create_pr_label(item_code, legacy_batch, 77.5, wh_a)

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "batch_no": legacy_batch,
                        "qty": 77.5,
                        "current_qty": 77.5,
                        "valuation_rate": 18.0,
                        "current_valuation_rate": 18.0,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        ).insert(ignore_permissions=True)

        row_name = sr.items[0].name
        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                wraps=__import__(
                    "erpnextkta.kta_stock.label_manager",
                    fromlist=["enqueue_print_labels_by_names"],
                ).enqueue_print_labels_by_names,
            ) as mock_enqueue,
        ):
            res = submit_and_print_stock_reconciliation(
                stock_reconciliation=sr.name,
                selected_items=[
                    {
                        "row_name": row_name,
                        "batch_no": legacy_batch,
                        "qty": 77.5,
                        "convert_legacy": 1,
                        "box_splits": [50.0, 27.5],
                    }
                ],
                print_labels=1,
            )

        sr.reload()
        self.assertEqual(sr.docstatus, 1)
        self.assertEqual(res["stock_reconciliation"], sr.name)
        self.assertEqual(res["docstatus"], 1)
        self.assertEqual(len(res["labels"]), 2)
        mock_enqueue.assert_called_once()

        # Critical check: LEGACY balance must be 0 (not doubled to 155!)
        self.assertEqual(get_batch_ledger_balances(item_code, legacy_batch), [])
        self.assertFalse(frappe.db.exists("KTA Stock Label", stale_lbl.name))

        created_labels = frappe.get_all(
            "KTA Stock Label",
            filters={"name": ["in", res["labels"]]},
            fields=["name", "batch", "sut_barcode", "qty"],
        )
        self.assertEqual(len(created_labels), 2)
        qtys_by_batch = {l.batch: flt(l.qty) for l in created_labels}
        self.assertEqual(sorted(qtys_by_batch.values()), [27.5, 50.0])
        for b_no, b_qty in qtys_by_batch.items():
            self.assertTrue(is_standard_kta_box_batch(b_no))
            self.assertEqual(
                get_batch_ledger_balances(item_code, b_no),
                [{"warehouse": wh_a, "qty": b_qty}],
            )
            batch_doc = frappe.get_doc("Batch", b_no)
            self.assertEqual(str(batch_doc.manufacturing_date), "2024-08-01")

    def test_draft_split_standard_box_mints_sibling_and_preserves_rate(self):
        """Draft split of standard 7+4 box (77.5 -> [50.0, 27.5]) keeps 50.0 on 0001 and mints 0002 with 27.5."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            submit_and_print_stock_reconciliation,
        )

        company, _, wh_a, _ = self._ensure_test_warehouses("std")
        item_code = self._ensure_batch_item("_TEST-SR-DRAFT-STD-ITEM")
        base_lot = f"S{frappe.generate_hash('', 6).upper()}"
        box_1 = f"{base_lot}0001"
        box_2 = f"{base_lot}0002"
        self._ensure_batch(box_1, item_code, manufacturing_date="2025-02-15")
        self._receive_stock(item_code, wh_a, box_1, 77.5, rate=22.0, company=company)
        pr_lbl = self._create_pr_label(item_code, box_1, 77.5, wh_a)

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "batch_no": box_1,
                        "qty": 77.5,
                        "current_qty": 77.5,
                        "valuation_rate": 22.0,
                        "current_valuation_rate": 22.0,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        ).insert(ignore_permissions=True)

        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=MagicMock(),
        ):
            res = submit_and_print_stock_reconciliation(
                stock_reconciliation=sr.name,
                selected_items=[
                    {
                        "row_name": sr.items[0].name,
                        "batch_no": box_1,
                        "qty": 77.5,
                        "box_splits": [50.0, 27.5],
                    }
                ],
                print_labels=1,
            )

        sr.reload()
        self.assertEqual(sr.docstatus, 1)
        self.assertEqual(
            get_batch_ledger_balances(item_code, box_1),
            [{"warehouse": wh_a, "qty": 50.0}],
        )
        self.assertEqual(
            get_batch_ledger_balances(item_code, box_2),
            [{"warehouse": wh_a, "qty": 27.5}],
        )
        pr_lbl.reload()
        self.assertEqual(flt(pr_lbl.qty), 50.0)
        self.assertEqual(pr_lbl.reference_doctype, "Purchase Receipt")
        self.assertEqual(len(res["labels"]), 2)

        for row in sr.items:
            if row.qty > 0:
                self.assertAlmostEqual(flt(row.valuation_rate), 22.0, places=2)

    def test_draft_box_splits_mismatch_fails_atomically(self):
        """Mismatched box_splits sum fails with ValidationError, leaving docstatus=0 and 0 labels/batches created."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            submit_and_print_stock_reconciliation,
        )

        company, _, wh_a, _ = self._ensure_test_warehouses("mis")
        item_code = self._ensure_batch_item("_TEST-SR-MISMATCH-ITEM")
        legacy_batch = f"LEGACY-MIS-{frappe.generate_hash('', 5).upper()}"
        self._ensure_batch(legacy_batch, item_code)
        self._receive_stock(
            item_code, wh_a, legacy_batch, 77.5, rate=10.0, company=company
        )

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "batch_no": legacy_batch,
                        "qty": 77.5,
                        "current_qty": 77.5,
                        "valuation_rate": 10.0,
                        "current_valuation_rate": 10.0,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        ).insert(ignore_permissions=True)

        labels_before = frappe.db.count("KTA Stock Label", {"item_code": item_code})
        batches_before = frappe.db.count("Batch", {"item": item_code})

        with self.assertRaises(frappe.ValidationError):
            submit_and_print_stock_reconciliation(
                stock_reconciliation=sr.name,
                selected_items=[
                    {
                        "row_name": sr.items[0].name,
                        "batch_no": legacy_batch,
                        "qty": 77.5,
                        "convert_legacy": 1,
                        "box_splits": [50.0, 20.0],
                    }
                ],
                print_labels=1,
            )

        sr.reload()
        self.assertEqual(sr.docstatus, 0)
        self.assertEqual(
            frappe.db.count("KTA Stock Label", {"item_code": item_code}), labels_before
        )
        self.assertEqual(frappe.db.count("Batch", {"item": item_code}), batches_before)

    def test_draft_save_and_print_leaves_doc_in_draft_status(self):
        """Draft Stock Reconciliation saves 7+4 batch updates and prints labels without submitting (docstatus=0)."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            submit_and_print_stock_reconciliation,
        )

        company, _, wh_a, _ = self._ensure_test_warehouses("drfsav")
        item_code = self._ensure_batch_item("_TEST-SR-DRAFT-SAVE-ITEM")
        legacy_batch = f"LEGACY-DRF-SAV-{frappe.generate_hash('', 5).upper()}"
        self._ensure_batch(legacy_batch, item_code, manufacturing_date="2024-09-01")

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "batch_no": legacy_batch,
                        "qty": 50.0,
                        "current_qty": 0.0,
                        "valuation_rate": 20.0,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        ).insert(ignore_permissions=True)

        row_name = sr.items[0].name
        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                wraps=__import__(
                    "erpnextkta.kta_stock.label_manager",
                    fromlist=["enqueue_print_labels_by_names"],
                ).enqueue_print_labels_by_names,
            ) as mock_enqueue,
        ):
            res = submit_and_print_stock_reconciliation(
                stock_reconciliation=sr.name,
                selected_items=[
                    {
                        "row_name": row_name,
                        "batch_no": legacy_batch,
                        "qty": 50.0,
                        "convert_legacy": 1,
                        "box_splits": [30.0, 20.0],
                    }
                ],
                print_labels=1,
                submit_doc=0,
            )

        doc = frappe.get_doc("Stock Reconciliation", sr.name)
        self.assertEqual(doc.docstatus, 0)
        self.assertEqual(res["stock_reconciliation"], sr.name)
        self.assertEqual(res["docstatus"], 0)
        self.assertEqual(len(res["labels"]), 2)
        self.assertEqual(res["queued_print_count"], 2)
        mock_enqueue.assert_called_once()

        self.assertEqual(len(doc.items), 2)
        for row in doc.items:
            self.assertTrue(is_standard_kta_box_batch(row.batch_no))

        for lbl_name in res["labels"]:
            self.assertTrue(frappe.db.exists("KTA Stock Label", lbl_name))

    def test_relabel_submitted_direct_and_split_with_lock_bypass(self):
        """Submitted SR updates single box label without Stock Entry; split/LEGACY creates Package Split even under Draft parent lock."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            relabel_submitted_stock_reconciliation,
        )

        company, group_wh, wh_a, wh_b = self._ensure_test_warehouses("sub")
        item_code = self._ensure_batch_item("_TEST-SR-SUBMITTED-ITEM")
        base_lot = f"R{frappe.generate_hash('', 6).upper()}"
        std_box = f"{base_lot}0001"
        legacy_batch = f"LEGACY-SUB-{frappe.generate_hash('', 5).upper()}"

        self._ensure_batch(std_box, item_code)
        self._ensure_batch(legacy_batch, item_code)
        self._receive_stock(item_code, wh_a, std_box, 100.0, rate=15.0, company=company)
        self._receive_stock(
            item_code, wh_a, legacy_batch, 60.0, rate=15.0, company=company
        )

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "batch_no": std_box,
                        "qty": 100.0,
                        "current_qty": 100.0,
                        "valuation_rate": 15.0,
                        "current_valuation_rate": 15.0,
                        "use_serial_batch_fields": 1,
                    },
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "batch_no": legacy_batch,
                        "qty": 60.0,
                        "current_qty": 60.0,
                        "valuation_rate": 15.0,
                        "current_valuation_rate": 15.0,
                        "use_serial_batch_fields": 1,
                    },
                ],
            }
        ).insert(ignore_permissions=True)
        sr.submit()

        # 1) Direct single standard box relabel -> NO Stock Entry created
        se_count_before = frappe.db.count("Stock Entry")
        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                wraps=__import__(
                    "erpnextkta.kta_stock.label_manager",
                    fromlist=["enqueue_print_labels_by_names"],
                ).enqueue_print_labels_by_names,
            ) as mock_enqueue,
        ):
            direct_res = relabel_submitted_stock_reconciliation(
                stock_reconciliation=sr.name,
                selected_items=[
                    {
                        "row_name": sr.items[0].name,
                        "batch_no": std_box,
                        "qty": 100.0,
                    }
                ],
                print_labels=1,
            )

        self.assertEqual(direct_res["stock_entries"], [])
        self.assertEqual(len(direct_res["labels"]), 1)
        self.assertEqual(frappe.db.count("Stock Entry"), se_count_before)
        mock_enqueue.assert_called_once_with(
            direct_res["labels"],
            source_doctype="Stock Reconciliation",
            source_name=sr.name,
        )

        # 2) Draft Stock Reconciliation lock on parent group warehouse -> Package Split succeeds for Manager
        draft_lock_sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": group_wh,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_b,
                        "batch_no": std_box,
                        "qty": 1.0,
                        "valuation_rate": 15.0,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        ).insert(ignore_permissions=True)
        self.assertEqual(draft_lock_sr.docstatus, 0)

        with (
            patch.object(stock_reconciliation_lock, "_can_bypass", return_value=False),
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                wraps=__import__(
                    "erpnextkta.kta_stock.label_manager",
                    fromlist=["enqueue_print_labels_by_names"],
                ).enqueue_print_labels_by_names,
            ) as mock_enqueue_split,
        ):
            split_res = relabel_submitted_stock_reconciliation(
                stock_reconciliation=sr.name,
                selected_items=[
                    {
                        "row_name": sr.items[1].name,
                        "batch_no": legacy_batch,
                        "qty": 60.0,
                        "convert_legacy": 1,
                        "box_splits": [35.0, 25.0],
                    }
                ],
                print_labels=1,
            )

        self.assertEqual(len(split_res["stock_entries"]), 1)
        se_doc = frappe.get_doc("Stock Entry", split_res["stock_entries"][0])
        self.assertEqual(se_doc.docstatus, 1)
        self.assertEqual(se_doc.stock_entry_type, "Package Split")
        self.assertEqual(len(split_res["labels"]), 2)
        mock_enqueue_split.assert_called_once_with(
            split_res["labels"],
            source_doctype="Stock Reconciliation",
            source_name=sr.name,
        )
        self.assertEqual(get_batch_ledger_balances(item_code, legacy_batch), [])

    def test_preview_supports_work_order_label_type(self):
        """Preview correctly recognizes İş Emri Etiketi without reporting missing_label and outputs label_type."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            get_stock_reconciliation_label_preview,
        )

        company, _, wh_a, _ = self._ensure_test_warehouses("wo_prv")
        item_code = self._ensure_batch_item(
            f"_TEST-WO-PREV-{frappe.generate_hash('', 5).upper()}"
        )
        lot_prefix = f"W{frappe.generate_hash('', 6).upper()}"
        wo_batch = f"{lot_prefix}0001"

        self._ensure_batch(wo_batch, item_code)
        self._receive_stock(item_code, wh_a, wo_batch, 25.0, rate=20.0, company=company)

        # Create İş Emri Etiketi
        wo_lbl = frappe.get_doc(
            {
                "doctype": "KTA Stock Label",
                "label_type": "İş Emri Etiketi",
                "reference_doctype": "Work Order",
                "reference_name": "MFG-WO-TEST-9999",
                "work_order": "MFG-WO-TEST-9999",
                "item_code": item_code,
                "qty": 25.0,
                "uom": self._ensure_fractional_uom(),
                "batch": wo_batch,
                "sut_barcode": wo_batch,
                "target_warehouse": wh_a,
                "quality_ref": "ATLA 5/1",
                "supplier_delivery_note": "-",
                "gr_posting_date": nowdate(),
            }
        )
        wo_lbl.flags.ignore_links = True
        wo_lbl.insert(ignore_permissions=True)

        sr = frappe.get_doc(
            {
                "doctype": "Stock Reconciliation",
                "company": company,
                "purpose": "Stock Reconciliation",
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "set_warehouse": wh_a,
                "items": [
                    {
                        "item_code": item_code,
                        "warehouse": wh_a,
                        "qty": 25.0,
                        "current_qty": 25.0,
                        "valuation_rate": 20.0,
                        "current_valuation_rate": 20.0,
                        "batch_no": wo_batch,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        )
        sr.insert(ignore_permissions=True)

        preview = get_stock_reconciliation_label_preview(sr.name)
        rows = preview.get("rows", [])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["batch_no"], wo_batch)
        self.assertEqual(row["label_type"], "İş Emri Etiketi")
        self.assertEqual(row["status"], "valid")
        self.assertEqual(row["label_name"], str(wo_lbl.name))
        self.assertEqual(preview["summary"]["valid"], 1)
        self.assertEqual(preview["summary"]["missing_label"], 0)

        # Test qty_changed status when counted qty differs
        sr.items[0].qty = 20.0
        sr.save(ignore_permissions=True)
        preview_changed = get_stock_reconciliation_label_preview(sr.name)
        row_changed = preview_changed["rows"][0]
        self.assertEqual(row_changed["status"], "qty_changed")
        self.assertEqual(row_changed["label_type"], "İş Emri Etiketi")
        self.assertEqual(preview_changed["summary"]["qty_changed"], 1)


class TestBulkPrintDraftStockReconciliations(KTAUnitTestCase):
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

    def test_bulk_print_draft_stock_reconciliations_ordered_and_skips_non_batch(self):
        """Processes Draft SRs in exact caller order, preserves row order, flags legacy, and skips non-batch rows."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            bulk_print_draft_stock_reconciliations,
        )

        self.mock_db.get_value.side_effect = lambda dt, name, *args, **kwargs: (
            frappe._dict({"name": name, "docstatus": 0})
        )
        previews = {
            "MAT-RECO-B": {
                "rows": [
                    {
                        "row_name": "ROW-B1",
                        "item_code": "ITEM-STD",
                        "warehouse": "WH-1",
                        "batch_no": "A1234560001",
                        "qty": 10.0,
                        "has_batch_no": 1,
                        "is_standard_batch": True,
                        "is_legacy": False,
                    },
                    {
                        "row_name": "ROW-B2",
                        "item_code": "ITEM-NONBATCH",
                        "warehouse": "WH-1",
                        "batch_no": None,
                        "qty": 5.0,
                        "has_batch_no": 0,
                        "is_standard_batch": False,
                        "is_legacy": True,
                    },
                    {
                        "row_name": "ROW-B3",
                        "item_code": "ITEM-LEG",
                        "warehouse": "WH-1",
                        "batch_no": "LEGACY-01",
                        "qty": 20.0,
                        "has_batch_no": 1,
                        "is_standard_batch": False,
                        "is_legacy": True,
                    },
                ]
            },
            "MAT-RECO-A": {
                "rows": [
                    {
                        "row_name": "ROW-A1",
                        "item_code": "ITEM-ZERO",
                        "warehouse": "WH-2",
                        "batch_no": "B1234560001",
                        "qty": 0.0,
                        "has_batch_no": 1,
                        "is_standard_batch": True,
                        "is_legacy": False,
                    },
                    {
                        "row_name": "ROW-A2",
                        "item_code": "ITEM-NONSTD",
                        "warehouse": "WH-2",
                        "batch_no": "OLD-LOT",
                        "qty": 7.5,
                        "has_batch_no": 1,
                        "is_standard_batch": False,
                        "is_legacy": False,
                    },
                ]
            },
        }
        submit_results = {
            "MAT-RECO-B": {"labels": ["LBL-B1", "LBL-B3"], "queued_print_count": 0},
            "MAT-RECO-A": {"labels": ["LBL-A2"], "queued_print_count": 0},
        }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_stock_reconciliation_label_preview",
                side_effect=lambda name: previews[name],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.submit_and_print_stock_reconciliation",
                side_effect=lambda stock_reconciliation, **kw: submit_results[
                    stock_reconciliation
                ],
            ) as mock_submit,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_ordered_print_batches",
                return_value={"queued": 3, "batch_count": 2},
            ) as mock_enqueue_ordered,
        ):
            res = bulk_print_draft_stock_reconciliations(
                ["MAT-RECO-B", "MAT-RECO-A", "MAT-RECO-B"]
            )

        self.assertEqual(mock_submit.call_count, 2)
        first_call = mock_submit.call_args_list[0].kwargs
        second_call = mock_submit.call_args_list[1].kwargs

        self.assertEqual(first_call["stock_reconciliation"], "MAT-RECO-B")
        self.assertEqual(first_call["print_labels"], 0)
        self.assertEqual(first_call["submit_doc"], 0)
        self.assertEqual(
            first_call["selected_items"],
            [
                {
                    "row_name": "ROW-B1",
                    "item_code": "ITEM-STD",
                    "warehouse": "WH-1",
                    "source_batch": "A1234560001",
                    "qty": 10.0,
                    "convert_legacy": 0,
                    "box_splits": [10.0],
                },
                {
                    "row_name": "ROW-B3",
                    "item_code": "ITEM-LEG",
                    "warehouse": "WH-1",
                    "source_batch": "LEGACY-01",
                    "qty": 20.0,
                    "convert_legacy": 1,
                    "box_splits": [20.0],
                },
            ],
        )

        self.assertEqual(second_call["stock_reconciliation"], "MAT-RECO-A")
        self.assertEqual(second_call["print_labels"], 0)
        self.assertEqual(second_call["submit_doc"], 0)
        mock_enqueue_ordered.assert_called_once_with(
            [
                {
                    "label_names": ["LBL-B1", "LBL-B3"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-B",
                },
                {
                    "label_names": ["LBL-A2"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-A",
                },
            ],
            user=frappe.session.user,
        )
        self.assertEqual(
            second_call["selected_items"],
            [
                {
                    "row_name": "ROW-A2",
                    "item_code": "ITEM-NONSTD",
                    "warehouse": "WH-2",
                    "source_batch": "OLD-LOT",
                    "qty": 7.5,
                    "convert_legacy": 1,
                    "box_splits": [7.5],
                }
            ],
        )

        self.assertEqual(res["total_docs"], 2)
        self.assertEqual(res["total_labels"], 3)
        self.assertEqual(res["total_queued"], 3)
        self.assertEqual(res["skipped_non_batch_count"], 1)
        self.assertEqual(res["skipped_docs"], [])
        self.assertEqual(res["failed_docs"], [])
        self.assertEqual(
            res["processed_docs"],
            [
                {
                    "name": "MAT-RECO-B",
                    "label_count": 2,
                    "queued_print_count": 2,
                    "skipped_non_batch_count": 1,
                },
                {
                    "name": "MAT-RECO-A",
                    "label_count": 1,
                    "queued_print_count": 1,
                    "skipped_non_batch_count": 0,
                },
            ],
        )

    def test_bulk_print_draft_stock_reconciliations_validates_empty_and_missing_printer(
        self,
    ):
        """Empty list inputs and missing active Zebra printer raise ValidationError without processing docs."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            bulk_print_draft_stock_reconciliations,
        )

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.submit_and_print_stock_reconciliation"
            ) as mock_submit,
        ):
            for empty_input in ([], "[]"):
                with self.assertRaises(frappe.ValidationError):
                    bulk_print_draft_stock_reconciliations(empty_input)

            with (
                patch(
                    "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                    return_value=None,
                ),
                self.assertRaises(frappe.ValidationError),
            ):
                bulk_print_draft_stock_reconciliations(["MAT-RECO-001"])

            mock_submit.assert_not_called()

    def test_bulk_print_draft_stock_reconciliations_handles_mixed_statuses_and_errors(
        self,
    ):
        """Missing, non-draft, non-batch-only, and failing docs are isolated while valid Draft docs succeed."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            bulk_print_draft_stock_reconciliations,
        )

        meta_map = {
            "MAT-OK-1": frappe._dict({"name": "MAT-OK-1", "docstatus": 0}),
            "MAT-SUBMITTED": frappe._dict({"name": "MAT-SUBMITTED", "docstatus": 1}),
            "MAT-MISSING": None,
            "MAT-NONBATCH-ONLY": frappe._dict(
                {"name": "MAT-NONBATCH-ONLY", "docstatus": 0}
            ),
            "MAT-BOOM": frappe._dict({"name": "MAT-BOOM", "docstatus": 0}),
            "MAT-OK-2": frappe._dict({"name": "MAT-OK-2", "docstatus": 0}),
        }
        preview_map = {
            "MAT-OK-1": {
                "rows": [
                    {
                        "row_name": "R1",
                        "item_code": "ITEM-1",
                        "warehouse": "WH-1",
                        "batch_no": "A1234560001",
                        "qty": 5.0,
                        "has_batch_no": 1,
                        "is_standard_batch": True,
                        "is_legacy": False,
                    }
                ]
            },
            "MAT-NONBATCH-ONLY": {
                "rows": [
                    {
                        "row_name": "R2",
                        "item_code": "ITEM-NB",
                        "warehouse": "WH-1",
                        "batch_no": None,
                        "qty": 3.0,
                        "has_batch_no": 0,
                        "is_standard_batch": False,
                        "is_legacy": True,
                    }
                ]
            },
            "MAT-BOOM": {
                "rows": [
                    {
                        "row_name": "R3",
                        "item_code": "ITEM-BOOM",
                        "warehouse": "WH-1",
                        "batch_no": "B1234560001",
                        "qty": 4.0,
                        "has_batch_no": 1,
                        "is_standard_batch": True,
                        "is_legacy": False,
                    }
                ]
            },
            "MAT-OK-2": {
                "rows": [
                    {
                        "row_name": "R4",
                        "item_code": "ITEM-2",
                        "warehouse": "WH-2",
                        "batch_no": "C1234560001",
                        "qty": 8.0,
                        "has_batch_no": 1,
                        "is_standard_batch": True,
                        "is_legacy": False,
                    }
                ]
            },
        }
        self.mock_db.get_value.side_effect = lambda dt, name, *args, **kwargs: (
            meta_map.get(name)
        )

        def _fake_submit(stock_reconciliation, **kwargs):
            if stock_reconciliation == "MAT-BOOM":
                raise RuntimeError("Unexpected submit failure")
            return {"labels": [f"LBL-{stock_reconciliation}"], "queued_print_count": 0}

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_stock_reconciliation_label_preview",
                side_effect=lambda name: preview_map[name],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.submit_and_print_stock_reconciliation",
                side_effect=_fake_submit,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_ordered_print_batches",
                return_value={"queued": 2, "batch_count": 2},
            ) as mock_enqueue_ordered,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.log_error"
            ) as mock_log_error,
        ):
            res = bulk_print_draft_stock_reconciliations(
                '["MAT-OK-1", "MAT-SUBMITTED", "MAT-MISSING", "MAT-NONBATCH-ONLY", "MAT-BOOM", "MAT-OK-2"]'
            )

        mock_enqueue_ordered.assert_called_once_with(
            [
                {
                    "label_names": ["LBL-MAT-OK-1"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-OK-1",
                },
                {
                    "label_names": ["LBL-MAT-OK-2"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-OK-2",
                },
            ],
            user=frappe.session.user,
        )

        self.assertEqual(
            [d["name"] for d in res["processed_docs"]], ["MAT-OK-1", "MAT-OK-2"]
        )
        self.assertEqual(res["total_docs"], 2)
        self.assertEqual(res["total_labels"], 2)
        self.assertEqual(res["total_queued"], 2)
        self.assertEqual(res["skipped_non_batch_count"], 1)
        self.assertEqual(len(res["skipped_docs"]), 1)
        self.assertEqual(res["skipped_docs"][0]["name"], "MAT-NONBATCH-ONLY")
        self.assertEqual(res["skipped_docs"][0]["skipped_non_batch_count"], 1)
        self.assertEqual(
            [d["name"] for d in res["failed_docs"]],
            ["MAT-SUBMITTED", "MAT-MISSING", "MAT-BOOM"],
        )
        mock_log_error.assert_called_once()


class TestStockReconciliationPreviewOrdering(KTAUnitTestCase):
    def test_preview_returns_row_idx_and_sorts_to_original_sheet_order(self):
        """Preview includes row_idx and sorts rows by (item_code, warehouse, batch_no, row_idx)."""
        from types import SimpleNamespace

        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            get_stock_reconciliation_label_preview,
        )

        mock_doc = SimpleNamespace(
            name="MAT-RECO-ORDER-01",
            docstatus=0,
            posting_date="2026-12-24",
            posting_time="10:00:00",
            set_warehouse="WH-A - KTA",
            company="_Test Company",
            purpose="Stock Reconciliation",
            items=[
                frappe._dict(
                    {
                        "name": "R-003",
                        "idx": 3,
                        "item_code": "ITEM-B",
                        "item_name": "Item B",
                        "stock_uom": "Nos",
                        "warehouse": "WH-A - KTA",
                        "batch_no": "B1234560001",
                        "qty": 10.0,
                        "current_qty": 10.0,
                        "serial_and_batch_bundle": None,
                    }
                ),
                frappe._dict(
                    {
                        "name": "R-316",
                        "idx": 316,
                        "item_code": "ITEM-A",
                        "item_name": "Item A",
                        "stock_uom": "Nos",
                        "warehouse": "WH-A - KTA",
                        "batch_no": "A1234560002",
                        "qty": 4.0,
                        "current_qty": 0.0,
                        "serial_and_batch_bundle": None,
                    }
                ),
                frappe._dict(
                    {
                        "name": "R-002",
                        "idx": 2,
                        "item_code": "ITEM-A",
                        "item_name": "Item A",
                        "stock_uom": "Nos",
                        "warehouse": "WH-B - KTA",
                        "batch_no": "A1234560001",
                        "qty": 8.0,
                        "current_qty": 8.0,
                        "serial_and_batch_bundle": None,
                    }
                ),
                frappe._dict(
                    {
                        "name": "R-001",
                        "idx": 1,
                        "item_code": "ITEM-A",
                        "item_name": "Item A",
                        "stock_uom": "Nos",
                        "warehouse": "WH-A - KTA",
                        "batch_no": "A1234560001",
                        "qty": 6.0,
                        "current_qty": 6.0,
                        "serial_and_batch_bundle": None,
                    }
                ),
                frappe._dict(
                    {
                        "name": "R-317",
                        "idx": 317,
                        "item_code": "ITEM-A",
                        "item_name": "Item A",
                        "stock_uom": "Nos",
                        "warehouse": "WH-A - KTA",
                        "batch_no": "A1234560001",
                        "qty": 2.0,
                        "current_qty": 0.0,
                        "serial_and_batch_bundle": None,
                    }
                ),
            ],
        )

        def _fake_get_all(doctype, *args, **kwargs):
            if doctype == "Item":
                return [
                    frappe._dict(
                        {
                            "name": "ITEM-A",
                            "item_name": "Item A",
                            "stock_uom": "Nos",
                            "has_batch_no": 1,
                        }
                    ),
                    frappe._dict(
                        {
                            "name": "ITEM-B",
                            "item_name": "Item B",
                            "stock_uom": "Nos",
                            "has_batch_no": 1,
                        }
                    ),
                ]
            return []

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=mock_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
                side_effect=_fake_get_all,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_multi_warehouse_batch_context",
                return_value={},
            ),
        ):
            preview = get_stock_reconciliation_label_preview("MAT-RECO-ORDER-01")

        self.assertEqual(
            [
                (
                    r["row_name"],
                    r["row_idx"],
                    r["item_code"],
                    r["warehouse"],
                    r["batch_no"],
                )
                for r in preview["rows"]
            ],
            [
                ("R-001", 1, "ITEM-A", "WH-A - KTA", "A1234560001"),
                ("R-317", 317, "ITEM-A", "WH-A - KTA", "A1234560001"),
                ("R-316", 316, "ITEM-A", "WH-A - KTA", "A1234560002"),
                ("R-002", 2, "ITEM-A", "WH-B - KTA", "A1234560001"),
                ("R-003", 3, "ITEM-B", "WH-A - KTA", "B1234560001"),
            ],
        )

    def test_reorder_inserted_reco_rows_places_after_parent_and_reindexes(self):
        """_reorder_inserted_reco_rows inserts new rows directly after parent row and reindexes 1..N."""
        from types import SimpleNamespace

        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            _reorder_inserted_reco_rows,
        )

        row_1 = frappe._dict({"name": "R1", "idx": 1})
        row_2 = frappe._dict({"name": "R2", "idx": 2})
        row_3 = frappe._dict({"name": "R3", "idx": 3})
        row_1_new_a = frappe._dict({"name": "R1A", "idx": 4})
        row_1_new_b = frappe._dict({"name": "R1B", "idx": 5})
        row_2_new = frappe._dict({"name": "R2A", "idx": 6})

        doc = SimpleNamespace(
            items=[row_1, row_2, row_3, row_1_new_a, row_1_new_b, row_2_new]
        )

        # Empty inserted_after is a no-op
        _reorder_inserted_reco_rows(doc, {})
        self.assertEqual(
            [(r.name, r.idx) for r in doc.items],
            [("R1", 1), ("R2", 2), ("R3", 3), ("R1A", 4), ("R1B", 5), ("R2A", 6)],
        )

        inserted_after = {
            id(row_1): [row_1_new_a, row_1_new_b],
            id(row_2): [row_2_new],
        }
        _reorder_inserted_reco_rows(doc, inserted_after)
        self.assertEqual(
            [(r.name, r.idx) for r in doc.items],
            [("R1", 1), ("R1A", 2), ("R1B", 3), ("R2", 4), ("R2A", 5), ("R3", 6)],
        )


class TestListStockReconciliationsLabelHealth(KTAUnitTestCase):
    def test_compute_label_health_summary_map_classifies_all_states_and_bundles(self):
        """_compute_label_health_summary_map classifies valid, qty_changed, missing_label, legacy_batch, and empty."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            _compute_label_health_summary_map,
        )

        item_rows = [
            frappe._dict(
                {
                    "parent": "SR-VALID",
                    "batch_no": "A1234560001",
                    "qty": 10.0,
                    "serial_and_batch_bundle": None,
                }
            ),
            frappe._dict(
                {
                    "parent": "SR-QTY",
                    "batch_no": "A1234560002",
                    "qty": 15.0,
                    "serial_and_batch_bundle": None,
                }
            ),
            frappe._dict(
                {
                    "parent": "SR-MISSING",
                    "batch_no": "A1234560003",
                    "qty": 5.0,
                    "serial_and_batch_bundle": None,
                }
            ),
            frappe._dict(
                {
                    "parent": "SR-LEGACY",
                    "batch_no": "LEGACY-99",
                    "qty": 8.0,
                    "serial_and_batch_bundle": None,
                }
            ),
            frappe._dict(
                {
                    "parent": "SR-BUNDLE",
                    "batch_no": None,
                    "qty": 0.0,
                    "serial_and_batch_bundle": "SABB-01",
                }
            ),
            frappe._dict(
                {
                    "parent": "SR-EMPTY",
                    "batch_no": "A1234560001",
                    "qty": 0.0,
                    "serial_and_batch_bundle": None,
                }
            ),
        ]
        bundle_map = {
            "SABB-01": [
                {"batch_no": "A1234560001", "qty": 10.0},
                {"batch_no": "OLD-BUNDLED", "qty": 4.0},
            ]
        }
        label_map = {
            "A1234560001": frappe._dict(
                {
                    "name": "LBL-1",
                    "sut_barcode": "A1234560001",
                    "batch": "A1234560001",
                    "qty": 10.0,
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
            "A1234560002": frappe._dict(
                {
                    "name": "LBL-2",
                    "sut_barcode": "A1234560002",
                    "batch": "A1234560002",
                    "qty": 12.0,
                    "label_type": "Depo Giriş Etiketi",
                }
            ),
        }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
                return_value=item_rows,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_bundle_inward_entries_map",
                return_value=bundle_map,
            ) as mock_bundles,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_label_map_for_batches",
                return_value=label_map,
            ) as mock_labels,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_multi_warehouse_batch_context",
                return_value={},
            ),
        ):
            result = _compute_label_health_summary_map(
                [
                    "SR-VALID",
                    "SR-QTY",
                    "SR-MISSING",
                    "SR-LEGACY",
                    "SR-BUNDLE",
                    "SR-EMPTY",
                    "SR-NO-ROWS",
                ]
            )

        mock_bundles.assert_called_once_with(["SABB-01"])
        # Only standard 7+4 batches should be queried for labels
        self.assertEqual(
            set(mock_labels.call_args[0][0]),
            {"A1234560001", "A1234560002", "A1234560003"},
        )

        self.assertEqual(result["SR-VALID"]["label_health"], "valid")
        self.assertEqual(result["SR-VALID"]["non_valid_count"], 0)
        self.assertEqual(result["SR-VALID"]["valid"], 1)

        self.assertEqual(result["SR-QTY"]["label_health"], "non_valid")
        self.assertEqual(result["SR-QTY"]["qty_changed"], 1)
        self.assertEqual(result["SR-QTY"]["non_valid_count"], 1)

        self.assertEqual(result["SR-MISSING"]["label_health"], "non_valid")
        self.assertEqual(result["SR-MISSING"]["missing_label"], 1)
        self.assertEqual(result["SR-MISSING"]["non_valid_count"], 1)

        self.assertEqual(result["SR-LEGACY"]["label_health"], "non_valid")
        self.assertEqual(result["SR-LEGACY"]["legacy_batch"], 1)
        self.assertEqual(result["SR-LEGACY"]["non_valid_count"], 1)

        self.assertEqual(result["SR-BUNDLE"]["label_health"], "non_valid")
        self.assertEqual(result["SR-BUNDLE"]["valid"], 1)
        self.assertEqual(result["SR-BUNDLE"]["legacy_batch"], 1)
        self.assertEqual(result["SR-BUNDLE"]["non_valid_count"], 1)

        self.assertEqual(result["SR-EMPTY"]["label_health"], "empty")
        self.assertEqual(result["SR-EMPTY"]["non_valid_count"], 0)
        self.assertEqual(result["SR-NO-ROWS"]["label_health"], "empty")
        self.assertEqual(result["SR-NO-ROWS"]["non_valid_count"], 0)

    def test_list_stock_reconciliations_non_valid_filter_scans_multiple_pages(self):
        """list_stock_reconciliations(label_health_filter='non_valid') scans pages until limit is met."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            list_stock_reconciliations,
        )

        def _make_header(name):
            return frappe._dict(
                {
                    "name": name,
                    "posting_date": "2026-12-25",
                    "posting_time": "09:00:00",
                    "purpose": "Stock Reconciliation",
                    "set_warehouse": "WH-1 - KTA",
                    "company": "_Test Company",
                    "docstatus": 0,
                    "owner": "Administrator",
                    "modified": "2026-12-25 09:00:00",
                }
            )

        page_1 = [_make_header(f"SR-P1-{i:03d}") for i in range(100)]
        page_2 = [_make_header("SR-P2-BAD"), _make_header("SR-P2-OK")]

        health_by_name = {
            **{
                f"SR-P1-{i:03d}": {
                    "total_positive": 1,
                    "valid": 1,
                    "qty_changed": 0,
                    "missing_label": 0,
                    "legacy_batch": 0,
                    "non_valid_count": 0,
                    "label_health": "valid",
                }
                for i in range(100)
            },
            "SR-P1-050": {
                "total_positive": 3,
                "valid": 0,
                "qty_changed": 1,
                "missing_label": 1,
                "legacy_batch": 1,
                "non_valid_count": 3,
                "label_health": "non_valid",
            },
            "SR-P2-BAD": {
                "total_positive": 2,
                "valid": 1,
                "qty_changed": 0,
                "missing_label": 1,
                "legacy_batch": 0,
                "non_valid_count": 1,
                "label_health": "non_valid",
            },
            "SR-P2-OK": {
                "total_positive": 1,
                "valid": 1,
                "qty_changed": 0,
                "missing_label": 0,
                "legacy_batch": 0,
                "non_valid_count": 0,
                "label_health": "valid",
            },
        }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._fetch_stock_reco_headers",
                side_effect=[page_1, page_2],
            ) as mock_fetch_headers,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._compute_label_health_summary_map",
                side_effect=lambda names: {n: health_by_name[n] for n in names},
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._fetch_stock_reco_item_counts",
                return_value={
                    "SR-P1-050": frappe._dict(
                        {"item_count": 3, "positive_item_count": 3}
                    ),
                    "SR-P2-BAD": frappe._dict(
                        {"item_count": 2, "positive_item_count": 2}
                    ),
                },
            ) as mock_fetch_counts,
        ):
            rows = list_stock_reconciliations(limit=2, label_health_filter="non_valid")

        self.assertEqual(mock_fetch_headers.call_count, 2)
        self.assertEqual(mock_fetch_headers.call_args_list[0].kwargs["offset"], 0)
        self.assertEqual(mock_fetch_headers.call_args_list[1].kwargs["offset"], 100)
        mock_fetch_counts.assert_called_once_with(["SR-P1-050", "SR-P2-BAD"])

        self.assertEqual([r["name"] for r in rows], ["SR-P1-050", "SR-P2-BAD"])
        self.assertEqual(rows[0]["non_valid_count"], 3)
        self.assertEqual(rows[0]["legacy_count"], 1)
        self.assertEqual(rows[0]["missing_label_count"], 1)
        self.assertEqual(rows[0]["qty_changed_count"], 1)
        self.assertEqual(rows[0]["label_health"], "non_valid")
        self.assertEqual(rows[1]["non_valid_count"], 1)
        self.assertEqual(rows[1]["missing_label_count"], 1)
        self.assertEqual(rows[1]["label_health"], "non_valid")

    def test_list_stock_reconciliations_all_attaches_health_fields(self):
        """list_stock_reconciliations(label_health_filter='all') uses single query and attaches health fields."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            list_stock_reconciliations,
        )

        headers = [
            frappe._dict(
                {
                    "name": "SR-ALL-1",
                    "posting_date": "2026-12-25",
                    "posting_time": "09:00:00",
                    "purpose": "Stock Reconciliation",
                    "set_warehouse": "WH-1 - KTA",
                    "company": "_Test Company",
                    "docstatus": 1,
                    "owner": "Administrator",
                    "modified": "2026-12-25 09:00:00",
                }
            )
        ]
        health_map = {
            "SR-ALL-1": {
                "total_positive": 2,
                "valid": 1,
                "qty_changed": 0,
                "missing_label": 0,
                "legacy_batch": 1,
                "non_valid_count": 1,
                "label_health": "non_valid",
            }
        }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._fetch_stock_reco_headers",
                return_value=headers,
            ) as mock_fetch_headers,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._compute_label_health_summary_map",
                return_value=health_map,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._fetch_stock_reco_item_counts",
                return_value={
                    "SR-ALL-1": frappe._dict(
                        {"item_count": 2, "positive_item_count": 2}
                    )
                },
            ),
        ):
            rows = list_stock_reconciliations(limit=25, label_health_filter="all")

        mock_fetch_headers.assert_called_once()
        self.assertEqual(mock_fetch_headers.call_args.kwargs["limit"], 25)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "SR-ALL-1")
        self.assertEqual(rows[0]["valid_count"], 1)
        self.assertEqual(rows[0]["legacy_count"], 1)
        self.assertEqual(rows[0]["missing_label_count"], 0)
        self.assertEqual(rows[0]["qty_changed_count"], 0)
        self.assertEqual(rows[0]["non_valid_count"], 1)
        self.assertEqual(rows[0]["label_health"], "non_valid")


class TestGetItemsStaticValuationRateFallback(KTAUnitTestCase):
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

    def test_resolve_safe_valuation_rate_handles_positive_zero_and_negative(self):
        """_resolve_safe_valuation_rate keeps >=0, replaces <0 with fallback, else (0.0, 1)."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            _resolve_safe_valuation_rate,
        )

        fallbacks = {"ITEM-FB": 12.5, "ITEM-ZERO": 0.0}
        self.assertEqual(
            _resolve_safe_valuation_rate(
                7.25, item_code="ITEM-FB", fallback_map=fallbacks
            ),
            (7.25, 0),
        )
        self.assertEqual(
            _resolve_safe_valuation_rate(
                0.0, item_code="ITEM-FB", fallback_map=fallbacks
            ),
            (0.0, 0),
        )
        self.assertEqual(
            _resolve_safe_valuation_rate(
                -5.0, item_code="ITEM-FB", fallback_map=fallbacks
            ),
            (12.5, 0),
        )
        self.assertEqual(
            _resolve_safe_valuation_rate(
                -3.0, item_code="ITEM-ZERO", fallback_map=fallbacks
            ),
            (0.0, 1),
        )
        self.assertEqual(
            _resolve_safe_valuation_rate(
                -1.0, item_code="ITEM-MISS", fallback_map=fallbacks
            ),
            (0.0, 1),
        )

    def test_get_items_static_prefers_positive_batch_rate_and_sanitizes_negative_rates(
        self,
    ):
        """get_items_static prefers positive batch rate, sanitizes negative rates, and preserves current_valuation_rate."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            get_items_static,
        )

        items = [
            frappe._dict(
                {
                    "item_code": "ITEM-BATCH-POS",
                    "item_name": "Batch Pos",
                    "warehouse": "WH-1 - KTA",
                    "has_serial_no": 0,
                    "has_batch_no": 1,
                }
            ),
            frappe._dict(
                {
                    "item_code": "ITEM-NEG-FB",
                    "item_name": "Neg Fallback",
                    "warehouse": "WH-1 - KTA",
                    "has_serial_no": 0,
                    "has_batch_no": 0,
                }
            ),
            frappe._dict(
                {
                    "item_code": "ITEM-NEG-ZERO",
                    "item_name": "Neg Zero",
                    "warehouse": "WH-1 - KTA",
                    "has_serial_no": 0,
                    "has_batch_no": 0,
                }
            ),
        ]
        itemwise_batch_data = {
            ("ITEM-BATCH-POS", "WH-1 - KTA"): [
                frappe._dict(
                    {
                        "item_code": "ITEM-BATCH-POS",
                        "warehouse": "WH-1 - KTA",
                        "batch_no": "B1234560001",
                        "qty": 10.0,
                        "valuation_rate": 24.0,
                    }
                )
            ]
        }
        balances = {
            ("ITEM-BATCH-POS", "WH-1 - KTA"): (10.0, -99.0),
            ("ITEM-NEG-FB", "WH-1 - KTA"): (5.0, -15.0),
            ("ITEM-NEG-ZERO", "WH-1 - KTA"): (3.0, -4.0),
        }

        def _fake_get_item_data(row, qty, rate, serial_no=""):
            return {
                "item_code": row.item_code,
                "warehouse": row.warehouse,
                "batch_no": row.get("batch_no"),
                "qty": qty,
                "valuation_rate": rate,
                "current_valuation_rate": rate,
            }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_items_for_stock_reco_static",
                return_value=items,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_itemwise_batch",
                return_value=itemwise_batch_data,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_bulk_stock_balances",
                return_value=balances,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_item_data",
                side_effect=_fake_get_item_data,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_positive_fallback_valuation_rates",
                return_value={"ITEM-NEG-FB": 18.5},
            ) as mock_fallback,
        ):
            res = get_items_static(
                warehouse="WH-1 - KTA",
                posting_date="2026-12-26",
                posting_time="10:00:00",
                company="_Test Company",
            )

        by_code = {r["item_code"]: r for r in res}
        self.assertEqual(
            set(mock_fallback.call_args[0][0]),
            {"ITEM-NEG-FB", "ITEM-NEG-ZERO"},
        )

        # Positive batch rate wins over negative Bin rate
        self.assertEqual(by_code["ITEM-BATCH-POS"]["valuation_rate"], 24.0)
        self.assertNotIn("allow_zero_valuation_rate", by_code["ITEM-BATCH-POS"])

        # Negative rate with positive fallback gets fallback; current_valuation_rate stays untouched
        self.assertEqual(by_code["ITEM-NEG-FB"]["valuation_rate"], 18.5)
        self.assertEqual(by_code["ITEM-NEG-FB"]["current_valuation_rate"], -15.0)
        self.assertNotIn("allow_zero_valuation_rate", by_code["ITEM-NEG-FB"])

        # Negative rate with no fallback becomes 0.0 with allow_zero_valuation_rate=1
        self.assertEqual(by_code["ITEM-NEG-ZERO"]["valuation_rate"], 0.0)
        self.assertEqual(by_code["ITEM-NEG-ZERO"]["current_valuation_rate"], -4.0)
        self.assertEqual(by_code["ITEM-NEG-ZERO"]["allow_zero_valuation_rate"], 1)

    def test_job_create_stock_reco_isolates_failing_warehouse_with_savepoint(self):
        """_job_create_stock_reco_docs_for_warehouse_group rolls back failing warehouse and creates remaining docs."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            _job_create_stock_reco_docs_for_warehouse_group,
        )

        group_doc = frappe._dict({"is_group": 1, "lft": 1, "rgt": 10})
        all_rows = [
            {"warehouse": "WH-FAIL - KTA", "item_code": "ITEM-1", "qty": 5.0},
            {"warehouse": "WH-OK - KTA", "item_code": "ITEM-2", "qty": 3.0},
        ]
        created_docs = []

        def _fake_new_doc(dt):
            doc = MagicMock()
            doc.meta.has_field.return_value = True

            def _fake_insert():
                if doc.set_warehouse == "WH-FAIL - KTA":
                    raise frappe.ValidationError(
                        "Negative Valuation Rate is not allowed"
                    )
                doc.name = "MAT-RECO-OK-01"
                created_docs.append(doc)

            doc.insert.side_effect = _fake_insert
            return doc

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=group_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_items_static",
                return_value=all_rows,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
                return_value=["WH-EMPTY - KTA", "WH-FAIL - KTA", "WH-OK - KTA"],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.new_doc",
                side_effect=_fake_new_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.log_error"
            ) as mock_log_error,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._notify_bulk_stock_reco_result"
            ) as mock_notify,
        ):
            res = _job_create_stock_reco_docs_for_warehouse_group(
                warehouse_group="GRP - KTA",
                company="_Test Company",
                posting_date="2026-12-26",
                posting_time="10:00:00",
                ignore_empty_stock=1,
                requested_by="user@example.com",
            )

        self.assertEqual(res["count"], 1)
        self.assertEqual(res["documents"][0]["warehouse"], "WH-OK - KTA")
        self.assertEqual(res["skipped_count"], 1)
        self.assertEqual(res["skipped_warehouses"], ["WH-EMPTY - KTA"])
        self.assertEqual(res["failed_count"], 1)
        self.assertEqual(res["failed_warehouses"][0]["warehouse"], "WH-FAIL - KTA")
        self.assertIn("Negative Valuation Rate", res["failed_warehouses"][0]["error"])

        self.mock_db.savepoint.assert_any_call("bulk_sr_1")
        self.mock_db.rollback.assert_called_once_with(save_point="bulk_sr_1")
        mock_log_error.assert_called_once()
        mock_notify.assert_called_once()
        self.assertEqual(len(mock_notify.call_args.kwargs["failed"]), 1)
        self.assertEqual(len(created_docs), 1)

    def test_load_positive_fallback_valuation_rates_priority(self):
        """Priority: positive Bin avg > Item.last_purchase_rate > Item.valuation_rate."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            _load_positive_fallback_valuation_rates,
        )

        self.assertEqual(_load_positive_fallback_valuation_rates([]), {})
        self.mock_db.sql.return_value = [
            frappe._dict({"item_code": "ITEM-BIN", "avg_rate": 30.0}),
        ]
        item_rows = [
            frappe._dict(
                {
                    "name": "ITEM-LPR",
                    "last_purchase_rate": 14.0,
                    "valuation_rate": 9.0,
                }
            ),
            frappe._dict(
                {
                    "name": "ITEM-VAL",
                    "last_purchase_rate": 0.0,
                    "valuation_rate": 8.5,
                }
            ),
            frappe._dict(
                {
                    "name": "ITEM-NONE",
                    "last_purchase_rate": 0.0,
                    "valuation_rate": 0.0,
                }
            ),
        ]

        with patch(
            "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
            return_value=item_rows,
        ) as mock_get_all:
            res = _load_positive_fallback_valuation_rates(
                ["ITEM-BIN", "ITEM-LPR", "ITEM-VAL", "ITEM-NONE"]
            )

        self.assertEqual(res, {"ITEM-BIN": 30.0, "ITEM-LPR": 14.0, "ITEM-VAL": 8.5})
        self.assertEqual(
            set(mock_get_all.call_args.kwargs["filters"]["name"][1]),
            {"ITEM-LPR", "ITEM-VAL", "ITEM-NONE"},
        )


class TestConvertLegacyAndMultiWarehouseBehavior(KTAUnitTestCase):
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

    def test_convert_legacy_zero_single_split_does_not_convert_draft_or_submitted(self):
        """convert_legacy=0 with single-item box_splits=[qty] never converts a legacy batch in Draft or Submitted."""
        from types import SimpleNamespace

        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            relabel_submitted_stock_reconciliation,
            submit_and_print_stock_reconciliation,
        )

        draft_row = frappe._dict(
            {
                "name": "ROW-LEG-1",
                "idx": 1,
                "item_code": "ITEM-LEG",
                "item_name": "Legacy Item",
                "warehouse": "WH-A - KTA",
                "batch_no": "LEGACY-KEEP-01",
                "qty": 40.0,
                "current_qty": 40.0,
                "valuation_rate": 10.0,
                "current_valuation_rate": 10.0,
                "serial_and_batch_bundle": None,
                "use_serial_batch_fields": 1,
            }
        )
        draft_doc = SimpleNamespace(
            name="MAT-RECO-DRF-LEG",
            docstatus=0,
            posting_date="2026-12-27",
            items=[draft_row],
            save=MagicMock(),
            submit=MagicMock(),
        )

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=draft_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_multi_warehouse_batch_context",
                return_value={},
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.generate_new_base_lot"
            ) as mock_gen_lot,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.allocate_next_box_batches"
            ) as mock_alloc,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.upsert_box_label",
                return_value="LBL-LEG-1",
            ) as mock_upsert,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                return_value={"queued": 1},
            ),
        ):
            res_draft = submit_and_print_stock_reconciliation(
                stock_reconciliation="MAT-RECO-DRF-LEG",
                selected_items=[
                    {
                        "row_name": "ROW-LEG-1",
                        "batch_no": "LEGACY-KEEP-01",
                        "qty": 40.0,
                        "convert_legacy": 0,
                        "box_splits": [40.0],
                    }
                ],
                print_labels=1,
                submit_doc=0,
            )

        mock_gen_lot.assert_not_called()
        mock_alloc.assert_not_called()
        self.assertEqual(draft_row.batch_no, "LEGACY-KEEP-01")
        mock_upsert.assert_called_once()
        self.assertEqual(mock_upsert.call_args.kwargs["batch_no"], "LEGACY-KEEP-01")
        self.assertEqual(res_draft["labels"], ["LBL-LEG-1"])
        self.assertEqual(res_draft["qty_overrides"], {})
        self.assertEqual(res_draft["warehouse_overrides"], {})

        # Submitted scenario
        sub_doc = SimpleNamespace(
            name="MAT-RECO-SUB-LEG",
            docstatus=1,
            posting_date="2026-12-27",
            items=[draft_row],
        )
        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=sub_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_roles",
                return_value=["Stock Manager"],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_multi_warehouse_batch_context",
                return_value={},
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.create_package_split_repack"
            ) as mock_repack,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.upsert_box_label",
                return_value="LBL-LEG-1",
            ) as mock_upsert_sub,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.LabelPrinter.clear_empty_labels"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                return_value={"queued": 1},
            ),
        ):
            res_sub = relabel_submitted_stock_reconciliation(
                stock_reconciliation="MAT-RECO-SUB-LEG",
                selected_items=[
                    {
                        "row_name": "ROW-LEG-1",
                        "batch_no": "LEGACY-KEEP-01",
                        "qty": 40.0,
                        "convert_legacy": 0,
                        "box_splits": [40.0],
                    }
                ],
                print_labels=1,
            )

        mock_repack.assert_not_called()
        mock_upsert_sub.assert_called_once()
        self.assertEqual(mock_upsert_sub.call_args.kwargs["batch_no"], "LEGACY-KEEP-01")
        self.assertEqual(res_sub["stock_entries"], [])
        self.assertEqual(res_sub["labels"], ["LBL-LEG-1"])

    def test_multi_warehouse_draft_srs_avoid_ping_pong_and_pass_print_overrides(self):
        """Two Draft SRs sharing a standard 7+4 batch both report valid, store total_batch_qty in DB, and print shelf qty/wh."""
        from types import SimpleNamespace

        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            _classify_label_entry_status,
            _load_multi_warehouse_batch_context,
            get_stock_reconciliation_label_preview,
            submit_and_print_stock_reconciliation,
        )

        batch_no = "M1234560001"

        def _fake_context_sql(query, params=None, as_dict=False):
            q = " ".join(query.split())
            if "FROM `tabStock Reconciliation Item` sri" in q:
                return [
                    frappe._dict(
                        {"batch_no": batch_no, "warehouse": "WH-A - KTA", "qty": 30.0}
                    ),
                    frappe._dict(
                        {"batch_no": batch_no, "warehouse": "WH-B - KTA", "qty": 70.0}
                    ),
                ]
            if "FROM `tabStock Ledger Entry`" in q:
                # Stale live ledger in WH-A must be overridden by Draft SR qty (30.0)
                return [
                    frappe._dict(
                        {"batch_no": batch_no, "warehouse": "WH-A - KTA", "qty": 50.0}
                    ),
                ]
            return []

        self.mock_db.table_exists.return_value = True
        self.mock_db.sql.side_effect = _fake_context_sql

        ctx = _load_multi_warehouse_batch_context([batch_no])
        self.assertTrue(ctx[batch_no]["is_multi_warehouse"])
        self.assertEqual(ctx[batch_no]["warehouse_count"], 2)
        self.assertEqual(ctx[batch_no]["total_batch_qty"], 100.0)
        self.assertEqual(ctx[batch_no]["warehouses"], ["WH-A - KTA", "WH-B - KTA"])
        self.assertEqual(
            ctx[batch_no]["warehouse_qtys"], {"WH-A - KTA": 30.0, "WH-B - KTA": 70.0}
        )

        # Label qty == total_batch_qty (100.0) -> BOTH Draft SRs classify as valid (no ping-pong!)
        label_map = {
            batch_no: frappe._dict(
                {
                    "name": "LBL-M1",
                    "sut_barcode": batch_no,
                    "batch": batch_no,
                    "qty": 100.0,
                    "label_type": "Depo Giriş Etiketi",
                }
            )
        }
        st_a, _ = _classify_label_entry_status(batch_no, 30.0, label_map, ctx)
        st_b, _ = _classify_label_entry_status(batch_no, 70.0, label_map, ctx)
        self.assertEqual(st_a, "valid")
        self.assertEqual(st_b, "valid")

        # Preview exposes multi-warehouse metadata
        sr_a_doc = SimpleNamespace(
            name="MAT-RECO-MULTI-A",
            docstatus=0,
            posting_date="2026-12-27",
            posting_time="10:00:00",
            set_warehouse="WH-A - KTA",
            company="_Test Company",
            purpose="Stock Reconciliation",
            items=[
                frappe._dict(
                    {
                        "name": "R-A",
                        "idx": 1,
                        "item_code": "ITEM-M",
                        "item_name": "Multi Item",
                        "stock_uom": "Nos",
                        "warehouse": "WH-A - KTA",
                        "batch_no": batch_no,
                        "qty": 30.0,
                        "current_qty": 30.0,
                        "valuation_rate": 10.0,
                        "current_valuation_rate": 10.0,
                        "serial_and_batch_bundle": None,
                        "use_serial_batch_fields": 1,
                    }
                )
            ],
            save=MagicMock(),
            submit=MagicMock(),
        )

        def _fake_get_all(dt, *args, **kwargs):
            if dt == "Item":
                return [
                    frappe._dict(
                        {
                            "name": "ITEM-M",
                            "item_name": "Multi Item",
                            "stock_uom": "Nos",
                            "has_batch_no": 1,
                        }
                    )
                ]
            if dt == "KTA Stock Label":
                return [label_map[batch_no]]
            return []

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=sr_a_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
                side_effect=_fake_get_all,
            ),
        ):
            prv = get_stock_reconciliation_label_preview("MAT-RECO-MULTI-A")

        self.assertEqual(prv["rows"][0]["status"], "valid")
        self.assertTrue(prv["rows"][0]["is_multi_warehouse"])
        self.assertEqual(prv["rows"][0]["warehouse_count"], 2)
        self.assertEqual(prv["rows"][0]["total_batch_qty"], 100.0)
        self.assertEqual(prv["rows"][0]["other_warehouses"], ["WH-B - KTA"])

        # Saving/printing SR-A writes total_batch_qty (100.0) to DB, and passes rack overrides (30.0, WH-A)
        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=sr_a_doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.upsert_box_label",
                return_value="LBL-M1",
            ) as mock_upsert,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                return_value={"queued": 1},
            ) as mock_enqueue,
        ):
            res = submit_and_print_stock_reconciliation(
                stock_reconciliation="MAT-RECO-MULTI-A",
                selected_items=[
                    {
                        "row_name": "R-A",
                        "batch_no": batch_no,
                        "qty": 30.0,
                        "convert_legacy": 0,
                        "box_splits": [30.0],
                    }
                ],
                print_labels=1,
                submit_doc=0,
            )

        self.assertEqual(mock_upsert.call_args.kwargs["qty"], 100.0)
        self.assertEqual(res["qty_overrides"], {"LBL-M1": 30.0})
        self.assertEqual(res["warehouse_overrides"], {"LBL-M1": "WH-A - KTA"})
        mock_enqueue.assert_called_once_with(
            ["LBL-M1"],
            source_doctype="Stock Reconciliation",
            source_name="MAT-RECO-MULTI-A",
            qty_overrides={"LBL-M1": 30.0},
            warehouse_overrides={"LBL-M1": "WH-A - KTA"},
        )

    def test_split_sibling_box_mints_sibling_from_same_lot_and_resyncs_original_label(
        self,
    ):
        """split_sibling_box=1 allocates sibling boxes under the same 7-char lot and updates original label to remaining total."""
        from types import SimpleNamespace

        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            submit_and_print_stock_reconciliation,
        )

        source_batch = "S7654320001"
        sibling_batch = "S7654320002"
        orig_row = frappe._dict(
            {
                "name": "R-SIB",
                "idx": 1,
                "item_code": "ITEM-SIB",
                "item_name": "Sibling Item",
                "warehouse": "WH-A - KTA",
                "batch_no": source_batch,
                "qty": 30.0,
                "current_qty": 30.0,
                "valuation_rate": 15.0,
                "current_valuation_rate": 15.0,
                "serial_and_batch_bundle": None,
                "use_serial_batch_fields": 1,
            }
        )
        added_rows = []

        class _FakeSRDoc:
            name = "MAT-RECO-SIB"
            docstatus = 0
            posting_date = "2026-12-27"

            def __init__(self):
                self.items = [orig_row]

            def append(self, field, payload):
                new_r = frappe._dict(payload)
                self.items.append(new_r)
                added_rows.append(new_r)
                return new_r

            def save(self, **kwargs):
                pass

            def submit(self):
                self.docstatus = 1

        doc = _FakeSRDoc()

        def _fake_upsert(**kwargs):
            return f"LBL-{kwargs['batch_no']}"

        post_ctx = {
            source_batch: {
                "is_multi_warehouse": False,
                "warehouse_count": 1,
                "total_batch_qty": 70.0,
                "warehouses": ["WH-B - KTA"],
                "warehouse_qtys": {"WH-B - KTA": 70.0},
            },
            sibling_batch: {
                "is_multi_warehouse": False,
                "warehouse_count": 1,
                "total_batch_qty": 30.0,
                "warehouses": ["WH-A - KTA"],
                "warehouse_qtys": {"WH-A - KTA": 30.0},
            },
        }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.allocate_next_box_batches",
                return_value=[sibling_batch],
            ) as mock_alloc,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_multi_warehouse_batch_context",
                return_value=post_ctx,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.upsert_box_label",
                side_effect=_fake_upsert,
            ) as mock_upsert,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
                return_value=["LBL-ORIG-S1"],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                return_value={"queued": 1},
            ) as mock_enqueue,
        ):
            res = submit_and_print_stock_reconciliation(
                stock_reconciliation="MAT-RECO-SIB",
                selected_items=[
                    {
                        "row_name": "R-SIB",
                        "batch_no": source_batch,
                        "qty": 30.0,
                        "split_sibling_box": 1,
                    }
                ],
                print_labels=1,
                submit_doc=0,
            )

        # Allocated from same 7-char lot prefix!
        self.assertEqual(mock_alloc.call_args.kwargs["base_lot"], "S765432")
        self.assertEqual(mock_alloc.call_args.kwargs["count"], 1)
        # Original row zeroed out because current_qty > 0; sibling added right after
        self.assertEqual(orig_row.batch_no, source_batch)
        self.assertEqual(orig_row.qty, 0)
        self.assertEqual(len(added_rows), 1)
        self.assertEqual(added_rows[0].batch_no, sibling_batch)
        self.assertEqual(added_rows[0].qty, 30.0)
        # Only sibling label is printed; original label qty is silently resynced to 70.0
        self.assertEqual(res["labels"], [f"LBL-{sibling_batch}"])
        mock_upsert.assert_called_once()
        self.assertEqual(mock_upsert.call_args.kwargs["batch_no"], sibling_batch)
        self.mock_db.set_value.assert_called_once_with(
            "KTA Stock Label", "LBL-ORIG-S1", "qty", 70.0
        )
        mock_enqueue.assert_called_once_with(
            [f"LBL-{sibling_batch}"],
            source_doctype="Stock Reconciliation",
            source_name="MAT-RECO-SIB",
        )

    def test_relabel_submitted_split_sibling_box_and_multi_warehouse_override(self):
        """Submitted SR supports split_sibling_box=1 with silent original label resync and multi-wh overrides."""
        from types import SimpleNamespace

        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            relabel_submitted_stock_reconciliation,
        )

        row_split = frappe._dict(
            {
                "name": "R-SUB-SIB",
                "idx": 1,
                "item_code": "ITEM-SIB",
                "item_name": "Sibling Item",
                "warehouse": "WH-A - KTA",
                "batch_no": "S7654320001",
                "qty": 30.0,
                "current_qty": 30.0,
                "serial_and_batch_bundle": None,
            }
        )
        row_multi = frappe._dict(
            {
                "name": "R-SUB-MULTI",
                "idx": 2,
                "item_code": "ITEM-M",
                "item_name": "Multi Item",
                "warehouse": "WH-A - KTA",
                "batch_no": "M1234560001",
                "qty": 40.0,
                "current_qty": 40.0,
                "serial_and_batch_bundle": None,
            }
        )
        doc = SimpleNamespace(
            name="MAT-RECO-SUB-OPT",
            docstatus=1,
            posting_date="2026-12-27",
            items=[row_split, row_multi],
        )

        post_ctx = {
            "S7654320001": {
                "is_multi_warehouse": False,
                "warehouse_count": 1,
                "total_batch_qty": 70.0,
                "warehouses": ["WH-B - KTA"],
                "warehouse_qtys": {"WH-B - KTA": 70.0},
            },
            "S7654320002": {
                "is_multi_warehouse": False,
                "warehouse_count": 1,
                "total_batch_qty": 30.0,
                "warehouses": ["WH-A - KTA"],
                "warehouse_qtys": {"WH-A - KTA": 30.0},
            },
            "M1234560001": {
                "is_multi_warehouse": True,
                "warehouse_count": 2,
                "total_batch_qty": 100.0,
                "warehouses": ["WH-A - KTA", "WH-B - KTA"],
                "warehouse_qtys": {"WH-A - KTA": 40.0, "WH-B - KTA": 60.0},
            },
        }

        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_doc",
                return_value=doc,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_roles",
                return_value=["Stock Reconciliation Manager"],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.create_package_split_repack",
                return_value={
                    "stock_entry": "MAT-STE-SPLIT-1",
                    "created_batches": [{"batch_no": "S7654320002", "qty": 30.0}],
                },
            ) as mock_repack,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service._load_multi_warehouse_batch_context",
                return_value=post_ctx,
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.upsert_box_label",
                side_effect=lambda **kw: f"LBL-{kw['batch_no']}",
            ) as mock_upsert,
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.get_all",
                return_value=["LBL-ORIG-S765"],
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.LabelPrinter.clear_empty_labels"
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_print_labels_by_names",
                return_value={"queued": 2},
            ) as mock_enqueue,
        ):
            res = relabel_submitted_stock_reconciliation(
                stock_reconciliation="MAT-RECO-SUB-OPT",
                selected_items=[
                    {
                        "row_name": "R-SUB-SIB",
                        "batch_no": "S7654320001",
                        "qty": 30.0,
                        "split_sibling_box": 1,
                    },
                    {
                        "row_name": "R-SUB-MULTI",
                        "batch_no": "M1234560001",
                        "qty": 40.0,
                        "convert_legacy": 0,
                    },
                ],
                print_labels=1,
            )

        mock_repack.assert_called_once()
        self.assertEqual(mock_repack.call_args.kwargs["split_qtys"], [30.0])
        self.assertEqual(res["stock_entries"], ["MAT-STE-SPLIT-1"])
        self.assertEqual(res["labels"], ["LBL-S7654320002", "LBL-M1234560001"])
        self.assertEqual(res["qty_overrides"], {"LBL-M1234560001": 40.0})
        self.assertEqual(
            res["warehouse_overrides"], {"LBL-M1234560001": "WH-A - KTA"}
        )
        # DB qty for multi-warehouse batch is total_batch_qty (100.0)
        upsert_by_batch = {
            c.kwargs["batch_no"]: c.kwargs["qty"] for c in mock_upsert.call_args_list
        }
        self.assertEqual(upsert_by_batch["S7654320002"], 30.0)
        self.assertEqual(upsert_by_batch["M1234560001"], 100.0)
        # Original sibling source label resynced to remaining total (70.0)
        self.mock_db.set_value.assert_called_once_with(
            "KTA Stock Label", "LBL-ORIG-S765", "qty", 70.0
        )
        mock_enqueue.assert_called_once_with(
            ["LBL-S7654320002", "LBL-M1234560001"],
            source_doctype="Stock Reconciliation",
            source_name="MAT-RECO-SUB-OPT",
            qty_overrides={"LBL-M1234560001": 40.0},
            warehouse_overrides={"LBL-M1234560001": "WH-A - KTA"},
        )

    def test_bulk_print_draft_forwards_qty_and_warehouse_overrides(self):
        """bulk_print_draft_stock_reconciliations forwards qty_overrides and warehouse_overrides into ordered batches."""
        from erpnextkta.kta_stock.services.stock_reconciliation_service import (
            bulk_print_draft_stock_reconciliations,
        )

        self.mock_db.get_value.return_value = frappe._dict(
            {"name": "MAT-RECO-OV", "docstatus": 0}
        )
        with (
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.frappe.has_permission"
            ),
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=MagicMock(),
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.get_stock_reconciliation_label_preview",
                return_value={
                    "rows": [
                        {
                            "row_name": "R-OV",
                            "item_code": "ITEM-M",
                            "warehouse": "WH-A - KTA",
                            "batch_no": "M1234560001",
                            "qty": 30.0,
                            "has_batch_no": 1,
                            "is_standard_batch": True,
                            "is_legacy": False,
                        }
                    ]
                },
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.submit_and_print_stock_reconciliation",
                return_value={
                    "labels": ["LBL-M1"],
                    "queued_print_count": 0,
                    "qty_overrides": {"LBL-M1": 30.0},
                    "warehouse_overrides": {"LBL-M1": "WH-A - KTA"},
                },
            ),
            patch(
                "erpnextkta.kta_stock.services.stock_reconciliation_service.enqueue_ordered_print_batches",
                return_value={"queued": 1, "batch_count": 1},
            ) as mock_enqueue_ordered,
        ):
            bulk_print_draft_stock_reconciliations(["MAT-RECO-OV"])

        mock_enqueue_ordered.assert_called_once_with(
            [
                {
                    "label_names": ["LBL-M1"],
                    "source_doctype": "Stock Reconciliation",
                    "source_name": "MAT-RECO-OV",
                    "qty_overrides": {"LBL-M1": 30.0},
                    "warehouse_overrides": {"LBL-M1": "WH-A - KTA"},
                }
            ],
            user=frappe.session.user,
        )
