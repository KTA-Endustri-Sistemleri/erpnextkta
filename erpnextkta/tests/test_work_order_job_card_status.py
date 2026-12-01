import frappe
from erpnext.manufacturing.doctype.work_order.work_order import WorkOrder
from frappe.utils import flt

from erpnextkta.overrides.job_card_status import update_work_order_status
from erpnextkta.overrides.work_order import KTAWorkOrder
from erpnextkta.patches.v4_10 import reset_unstarted_skip_transfer_work_orders
from erpnextkta.tests.test_utils import (
    KTATestCase,
    create_test_erpnext_operation,
    create_test_item,
    create_test_operator,
    create_test_warehouse,
)


class TestWorkOrderJobCardStatus(KTATestCase):
    def setUp(self):
        super().setUp()
        frappe.db.set_single_value(
            "Manufacturing Settings", "disable_capacity_planning", 1
        )
        frappe.db.set_single_value(
            "Manufacturing Settings", "make_serial_no_batch_from_work_order", 0
        )
        self.raw_item = create_test_item(self.item_group, "_Test Raw Item Status")
        frappe.db.set_value(
            "Item", self.raw_item, {"has_batch_no": 0, "has_serial_no": 0}
        )
        self.src_warehouse = create_test_warehouse(self.company, "_Test Src Status")
        self.op_name = create_test_erpnext_operation("_Test Status Op", self.ws_name)
        self.emp_email = "test_wo_jc_status@kta.com"
        create_test_operator(self.emp_email, "Test Status Operator")
        frappe.db.sql(
            "DELETE FROM `tabJob Card Time Log` WHERE employee=%s", self.emp_email
        )

    def _create_bom_with_operation(self, suffix):
        fg_item = create_test_item(self.item_group, f"_Test FG Status {suffix}")
        frappe.db.set_value("Item", fg_item, {"has_batch_no": 0, "has_serial_no": 0})

        bom = frappe.new_doc("BOM")
        bom.item = fg_item
        bom.quantity = 1
        bom.company = self.company
        bom.currency = (
            frappe.get_cached_value("Company", self.company, "default_currency")
            or "TRY"
        )
        bom.conversion_rate = 1.0
        bom.with_operations = 1
        bom.transfer_material_against = "Work Order"
        bom.append(
            "operations",
            {
                "operation": self.op_name,
                "workstation": self.ws_name,
                "time_in_mins": 60,
                "hour_rate": 100,
            },
        )
        bom.append(
            "items",
            {
                "item_code": self.raw_item,
                "qty": 2,
                "uom": "Nos",
                "stock_uom": "Nos",
                "rate": 10,
                "operation": self.op_name,
                "source_warehouse": self.src_warehouse,
            },
        )
        bom.flags.ignore_mandatory = True
        bom.insert(ignore_permissions=True)
        bom.submit()
        return fg_item, bom.name

    def _create_skip_transfer_work_order(
        self, suffix, with_bom=True, skip_transfer=1, qty=10
    ):
        if with_bom:
            fg_item, bom_no = self._create_bom_with_operation(suffix)
            wo = frappe.new_doc("Work Order")
            wo.production_item = fg_item
            wo.bom_no = bom_no
            wo.qty = qty
            wo.company = self.company
            wo.source_warehouse = self.src_warehouse
            wo.wip_warehouse = self.wip_warehouse
            wo.fg_warehouse = self.wip_warehouse
            wo.use_multi_level_bom = 0
            wo.skip_transfer = skip_transfer
            wo.transfer_material_against = "Work Order"
            wo.set_work_order_operations()
            wo.set_required_items()
            for row in wo.required_items:
                row.source_warehouse = self.src_warehouse
        else:
            wo = frappe.get_doc(
                {
                    "doctype": "Work Order",
                    "production_item": self.item,
                    "qty": qty,
                    "company": self.company,
                    "wip_warehouse": self.wip_warehouse,
                    "fg_warehouse": self.wip_warehouse,
                    "use_multi_level_bom": 0,
                    "skip_transfer": skip_transfer,
                    "transfer_material_against": "Work Order",
                    "operations": [
                        {
                            "operation": self.op_name,
                            "workstation": self.ws_name,
                            "time_in_mins": 60,
                            "sequence_id": 1,
                            "operating_cost": 100,
                        }
                    ],
                }
            )

        wo.flags.ignore_mandatory = True
        wo.insert(ignore_permissions=True)
        wo.submit()
        wo.reload()
        return wo

    def _get_work_order_job_card(self, wo_name):
        jc_name = frappe.db.get_value("Job Card", {"work_order": wo_name}, "name")
        self.assertIsNotNone(jc_name)
        jc = frappe.get_doc("Job Card", jc_name)
        if not jc.wip_warehouse:
            jc.wip_warehouse = self.wip_warehouse
        return jc

    def test_skip_transfer_work_order_submit_keeps_not_started_and_open_job_card(self):
        """skip_transfer=1 Work Order submit edildiğinde WO Not Started, Job Card Open kalmalı."""
        wo = self._create_skip_transfer_work_order("S1", with_bom=True, skip_transfer=1)
        jc = self._get_work_order_job_card(wo.name)

        self.assertEqual(wo.status, "Not Started")
        self.assertEqual(jc.status, "Open")
        self.assertEqual(frappe.db.get_value("Job Card", jc.name, "status"), "Open")

    def test_live_time_log_moves_work_order_to_in_process(self):
        """Canlı zaman kaydı (from_time dolu, to_time=None) WO'yu In Process yapmalı."""
        wo = self._create_skip_transfer_work_order("S2", with_bom=True, skip_transfer=1)
        jc = self._get_work_order_job_card(wo.name)

        self.assertEqual(wo.status, "Not Started")

        jc.append(
            "time_logs",
            {
                "from_time": "2026-06-01 08:00:00",
                "to_time": None,
                "employee": self.emp_email,
            },
        )
        jc.flags.ignore_mandatory = True
        jc.save(ignore_permissions=True)

        jc.reload()
        wo.reload()
        self.assertEqual(jc.status, "Work In Progress")
        self.assertEqual(wo.status, "In Process")

    def test_completed_time_log_moves_work_order_to_in_process(self):
        """Tamamlanmış zaman kaydı (from_time + to_time dolu) WO'yu In Process yapmalı."""
        wo = self._create_skip_transfer_work_order("S3", with_bom=True, skip_transfer=1)
        jc = self._get_work_order_job_card(wo.name)

        self.assertEqual(wo.status, "Not Started")

        jc.append(
            "time_logs",
            {
                "from_time": "2026-06-02 08:00:00",
                "to_time": "2026-06-02 09:00:00",
                "completed_qty": 0,
                "employee": self.emp_email,
            },
        )
        jc.flags.kta_sync_mode = True
        jc.flags.ignore_mandatory = True
        jc.save(ignore_permissions=True)

        jc.reload()
        wo.reload()
        self.assertEqual(jc.status, "Work In Progress")
        self.assertEqual(wo.status, "In Process")

    def test_update_work_order_status_does_not_overwrite_protected_statuses(self):
        """Stopped, Closed, Completed, Cancelled veya Draft Work Order'lar ezilmemeli."""
        wo = self._create_skip_transfer_work_order(
            "S4", with_bom=False, skip_transfer=1
        )
        jc = self._get_work_order_job_card(wo.name)
        jc.append(
            "time_logs",
            {
                "from_time": "2026-06-03 08:00:00",
                "to_time": "2026-06-03 09:00:00",
                "employee": self.emp_email,
            },
        )

        for protected_status in ("Stopped", "Closed", "Completed", "Cancelled"):
            frappe.db.set_value("Work Order", wo.name, "status", protected_status)
            update_work_order_status(jc)
            self.assertEqual(
                frappe.db.get_value("Work Order", wo.name, "status"), protected_status
            )

        # Draft Work Order (docstatus=0) must not be changed either
        frappe.db.set_value("Work Order", wo.name, {"docstatus": 0, "status": "Draft"})
        update_work_order_status(jc)
        self.assertEqual(frappe.db.get_value("Work Order", wo.name, "status"), "Draft")

        # Cancelled Job Card (docstatus=2) must not update a Not Started Work Order
        frappe.db.set_value(
            "Work Order", wo.name, {"docstatus": 1, "status": "Not Started"}
        )
        jc.docstatus = 2
        update_work_order_status(jc)
        self.assertEqual(
            frappe.db.get_value("Work Order", wo.name, "status"), "Not Started"
        )

    def test_skip_transfer_job_card_set_status_update_status_persists_open(self):
        """skip_transfer=1 ve items dolu Job Card'da gerçek transfer yoksa set_status(True) DB'ye Open yazmalı."""
        wo = self._create_skip_transfer_work_order("S5", with_bom=True, skip_transfer=1)
        jc = self._get_work_order_job_card(wo.name)

        self.assertTrue(jc.items)
        self.assertTrue(
            all(flt(row.transferred_qty) == flt(row.required_qty) for row in jc.items)
        )

        # Simulate erroneous Material Transferred status in DB
        frappe.db.set_value("Job Card", jc.name, "status", "Material Transferred")
        jc.reload()

        jc.set_status(update_status=True)

        self.assertEqual(jc.status, "Open")
        self.assertEqual(frappe.db.get_value("Job Card", jc.name, "status"), "Open")

    def test_draft_completed_job_card_preserves_status_on_time_log_sync(self):
        """Draft Completed Job Card'a zaman kaydı sync edildiğinde statü Completed olarak korunmalı."""
        wo = self._create_skip_transfer_work_order(
            "S6", with_bom=False, skip_transfer=1, qty=100
        )
        jc = self._get_work_order_job_card(wo.name)

        # Simulate Shopfloor Hub completion on draft Job Card
        frappe.db.set_value(
            "Job Card",
            jc.name,
            {
                "status": "Completed",
                "total_completed_qty": 100.0,
            },
        )

        # 1) Normal save / kta_sync_mode=True save when syncing a time log
        jc.reload()
        self.assertEqual(jc.docstatus, 0)
        self.assertEqual(jc.status, "Completed")

        jc.append(
            "time_logs",
            {
                "from_time": "2026-06-04 08:00:00",
                "to_time": "2026-06-04 09:00:00",
                "completed_qty": 0,
                "employee": self.emp_email,
            },
        )
        jc.flags.kta_sync_mode = True
        jc.flags.ignore_mandatory = True
        jc.save(ignore_permissions=True)

        jc.reload()
        self.assertEqual(jc.status, "Completed")
        self.assertEqual(
            frappe.db.get_value("Job Card", jc.name, "status"), "Completed"
        )

        # 2) Direct set_status(update_status=True) when DB has total_completed_qty >= for_quantity
        frappe.db.set_value("Job Card", jc.name, "total_completed_qty", 100.0)
        jc.reload()
        jc.set_status(update_status=True)
        self.assertEqual(jc.status, "Completed")
        self.assertEqual(
            frappe.db.get_value("Job Card", jc.name, "status"), "Completed"
        )

    def test_draft_short_close_completed_job_card_preserves_status_on_time_log_sync(
        self,
    ):
        """Short-close (is_final_confirmation=1, yield < qty) sonrası time_logs sync edildiğinde Completed korunmalı."""
        wo = self._create_skip_transfer_work_order(
            "S6_SC", with_bom=False, skip_transfer=1, qty=100
        )
        jc = self._get_work_order_job_card(wo.name)

        conf = frappe.get_doc(
            {
                "doctype": "KTA Production Confirmation",
                "work_order": wo.name,
                "operation": self.op_name,
                "job_card": jc.name,
                "yield_qty": 60.0,
                "is_final_confirmation": 1,
            }
        )
        conf.flags.ignore_permissions = True
        conf.flags.ignore_links = True
        conf.insert(ignore_permissions=True)
        conf.submit()

        frappe.db.set_value(
            "Job Card",
            jc.name,
            {
                "status": "Completed",
                "total_completed_qty": 60.0,
            },
        )

        jc.reload()
        self.assertEqual(jc.docstatus, 0)
        self.assertEqual(jc.status, "Completed")

        jc.append(
            "time_logs",
            {
                "from_time": "2026-06-04 10:00:00",
                "to_time": "2026-06-04 11:00:00",
                "completed_qty": 0,
                "employee": self.emp_email,
            },
        )
        jc.flags.kta_skip_sequence_validation = True
        jc.flags.ignore_mandatory = True
        jc.save(ignore_permissions=True)

        jc.reload()
        self.assertEqual(jc.status, "Completed")
        self.assertEqual(
            frappe.db.get_value("Job Card", jc.name, "status"), "Completed"
        )

        jc.set_status(update_status=True)
        self.assertEqual(jc.status, "Completed")
        self.assertEqual(
            frappe.db.get_value("Job Card", jc.name, "status"), "Completed"
        )

    def test_reset_unstarted_skip_transfer_work_orders_patch_is_selective_and_idempotent(
        self,
    ):
        """Migration patch yalnızca gerçekten başlanmamış skip_transfer=1 In Process WO'ları Not Started yapmalı."""
        # 1. Truly unstarted skip_transfer=1 WO erroneously marked In Process -> reset to Not Started
        wo_unstarted = self._create_skip_transfer_work_order(
            "P1", with_bom=False, skip_transfer=1
        )
        frappe.db.set_value("Work Order", wo_unstarted.name, "status", "In Process")

        # 2. skip_transfer=1 WO with a started time log on its Job Card -> keep In Process
        wo_with_log = self._create_skip_transfer_work_order(
            "P2", with_bom=False, skip_transfer=1
        )
        jc_with_log = self._get_work_order_job_card(wo_with_log.name)
        jc_with_log.append(
            "time_logs",
            {
                "from_time": "2026-06-05 08:00:00",
                "to_time": "2026-06-05 09:00:00",
                "employee": self.emp_email,
            },
        )
        jc_with_log.flags.ignore_mandatory = True
        jc_with_log.save(ignore_permissions=True)
        frappe.db.set_value("Work Order", wo_with_log.name, "status", "In Process")

        # 3. skip_transfer=1 WO with produced_qty > 0 -> keep In Process
        wo_with_prod = self._create_skip_transfer_work_order(
            "P3", with_bom=False, skip_transfer=1
        )
        frappe.db.set_value(
            "Work Order", wo_with_prod.name, {"status": "In Process", "produced_qty": 5}
        )

        # 3b. skip_transfer=1 WO with submitted manufacturing Stock Entry -> keep In Process
        wo_with_se = self._create_skip_transfer_work_order(
            "P3B", with_bom=False, skip_transfer=1
        )
        frappe.db.set_value("Work Order", wo_with_se.name, "status", "In Process")
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "purpose": "Material Consumption for Manufacture",
                "stock_entry_type": "Material Consumption for Manufacture",
                "work_order": wo_with_se.name,
                "company": self.company,
                "docstatus": 1,
            }
        )
        se.flags.ignore_mandatory = True
        se.flags.ignore_validate = True
        se.db_insert()

        # 4. skip_transfer=1 WO with submitted KTA Production Confirmation -> keep In Process
        wo_with_conf = None
        if frappe.db.table_exists("KTA Production Confirmation"):
            wo_with_conf = self._create_skip_transfer_work_order(
                "P4", with_bom=False, skip_transfer=1
            )
            frappe.db.set_value("Work Order", wo_with_conf.name, "status", "In Process")
            conf = frappe.get_doc(
                {
                    "doctype": "KTA Production Confirmation",
                    "work_order": wo_with_conf.name,
                    "operation": self.op_name,
                    "yield_qty": 5,
                    "docstatus": 1,
                }
            )
            conf.flags.ignore_mandatory = True
            conf.flags.ignore_validate = True
            conf.db_insert()

        # 5. skip_transfer=0 In Process WO -> keep In Process
        wo_no_skip = self._create_skip_transfer_work_order(
            "P5", with_bom=False, skip_transfer=0
        )
        frappe.db.set_value("Work Order", wo_no_skip.name, "status", "In Process")

        # Execute patch first time
        reset_unstarted_skip_transfer_work_orders.execute()

        self.assertEqual(
            frappe.db.get_value("Work Order", wo_unstarted.name, "status"),
            "Not Started",
        )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_with_log.name, "status"), "In Process"
        )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_with_prod.name, "status"), "In Process"
        )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_with_se.name, "status"), "In Process"
        )
        if wo_with_conf:
            self.assertEqual(
                frappe.db.get_value("Work Order", wo_with_conf.name, "status"),
                "In Process",
            )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_no_skip.name, "status"), "In Process"
        )

        # Execute patch second time (idempotent)
        reset_unstarted_skip_transfer_work_orders.execute()

        self.assertEqual(
            frappe.db.get_value("Work Order", wo_unstarted.name, "status"),
            "Not Started",
        )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_with_log.name, "status"), "In Process"
        )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_with_prod.name, "status"), "In Process"
        )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_with_se.name, "status"), "In Process"
        )
        if wo_with_conf:
            self.assertEqual(
                frappe.db.get_value("Work Order", wo_with_conf.name, "status"),
                "In Process",
            )
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_no_skip.name, "status"), "In Process"
        )

    def test_work_order_override_class_and_submit_status(self):
        """Work Order dokümanı KTAWorkOrder sınıfına çözümlenmeli ve skip_transfer=1 submit'te Not Started kalmalı."""
        wo = self._create_skip_transfer_work_order(
            "WO1", with_bom=True, skip_transfer=1
        )
        self.assertIsInstance(wo, KTAWorkOrder)
        self.assertEqual(wo.status, "Not Started")
        self.assertEqual(wo.get_status(), "Not Started")

    def test_v15_114_compat_without_has_transferred_material(self):
        """v15.114 simülasyonu: has_transferred_material yokken başlanmamış skip_transfer=1 WO Not Started dönmeli."""
        wo = self._create_skip_transfer_work_order(
            "WO2", with_bom=False, skip_transfer=1
        )
        orig_method = getattr(WorkOrder, "has_transferred_material", None)
        if orig_method is not None:
            delattr(WorkOrder, "has_transferred_material")
        try:
            self.assertFalse(hasattr(wo, "has_transferred_material"))
            self.assertEqual(wo.get_status(), "Not Started")
        finally:
            if orig_method is not None:
                WorkOrder.has_transferred_material = orig_method

    def test_update_status_and_resumed_behavior_for_skip_transfer_work_order(self):
        """update_status() ve Stopped -> Resumed geçişi başlanmamışı Not Started, time_logs olanı In Process tutmalı."""
        wo_unstarted = self._create_skip_transfer_work_order(
            "WO3A", with_bom=False, skip_transfer=1
        )
        wo_unstarted.update_status()
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_unstarted.name, "status"),
            "Not Started",
        )

        wo_unstarted.update_status("Stopped")
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_unstarted.name, "status"), "Stopped"
        )
        wo_unstarted.reload()
        wo_unstarted.update_status("Resumed")
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_unstarted.name, "status"),
            "Not Started",
        )

        wo_started = self._create_skip_transfer_work_order(
            "WO3B", with_bom=False, skip_transfer=1
        )
        jc_started = self._get_work_order_job_card(wo_started.name)
        jc_started.append(
            "time_logs",
            {
                "from_time": "2026-06-06 08:00:00",
                "to_time": "2026-06-06 09:00:00",
                "employee": self.emp_email,
            },
        )
        jc_started.flags.ignore_mandatory = True
        jc_started.save(ignore_permissions=True)

        wo_started.reload()
        wo_started.update_status()
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_started.name, "status"), "In Process"
        )

        wo_started.update_status("Stopped")
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_started.name, "status"), "Stopped"
        )
        wo_started.reload()
        wo_started.update_status("Resumed")
        self.assertEqual(
            frappe.db.get_value("Work Order", wo_started.name, "status"), "In Process"
        )

    def test_get_status_returns_standard_lifecycle_statuses(self):
        """KTAWorkOrder.get_status Draft, Cancelled, Stopped, Closed ve Completed durumlarını doğru döndürmeli."""
        wo = self._create_skip_transfer_work_order(
            "WO4", with_bom=False, skip_transfer=1, qty=10
        )

        self.assertEqual(wo.get_status("Stopped"), "Stopped")
        self.assertEqual(wo.get_status("Closed"), "Closed")

        wo.docstatus = 0
        self.assertEqual(wo.get_status(), "Draft")

        wo.docstatus = 2
        self.assertEqual(wo.get_status(), "Cancelled")

        wo.docstatus = 1
        wo.produced_qty = 8
        wo.process_loss_qty = 2
        self.assertEqual(wo.get_status(), "Completed")
