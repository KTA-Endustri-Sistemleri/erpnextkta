import frappe
from erpnext.manufacturing.doctype.work_order.work_order import WorkOrder
from frappe.utils import flt


class KTAWorkOrder(WorkOrder):
    def get_status(self, status=None):
        """Return Work Order status without marking unstarted skip_transfer orders as In Process."""
        if not status:
            status = self.status

        if self.docstatus == 0:
            return "Draft"

        if self.docstatus != 1:
            return "Cancelled"

        if status in ["Closed", "Stopped"]:
            return status

        precision = frappe.get_precision("Work Order", "produced_qty")
        total_qty = flt(self.produced_qty, precision) + flt(
            self.process_loss_qty, precision
        )
        if flt(self.qty, precision) > 0 and flt(total_qty, precision) >= flt(
            self.qty, precision
        ):
            return "Completed"

        if self._has_in_process_activity():
            return "In Process"

        return "Not Started"

    def _has_in_process_activity(self) -> bool:
        if flt(self.material_transferred_for_manufacturing) > 0:
            return True

        if (
            hasattr(self, "has_transferred_material")
            and self.has_transferred_material()
        ):
            return True

        if self.skip_transfer and flt(self.produced_qty) > 0:
            return True

        return bool(
            not self.is_new() and self.name and self._has_started_shopfloor_activity()
        )

    def _has_started_shopfloor_activity(self) -> bool:
        return (
            self._has_started_job_card()
            or self._has_submitted_confirmation()
            or self._has_material_consumption_entry()
        )

    def _has_started_job_card(self) -> bool:
        if frappe.db.exists(
            "Job Card",
            {
                "work_order": self.name,
                "docstatus": ["<", 2],
                "status": ["in", ["Work In Progress", "Completed"]],
            },
        ):
            return True

        jc_names = frappe.get_all(
            "Job Card",
            filters={"work_order": self.name, "docstatus": ["<", 2]},
            pluck="name",
        )
        if not jc_names:
            return False

        return bool(
            frappe.db.exists(
                "Job Card Time Log",
                {
                    "parent": ["in", jc_names],
                    "parenttype": "Job Card",
                    "from_time": ["is", "set"],
                },
            )
        )

    def _has_submitted_confirmation(self) -> bool:
        if not frappe.db.table_exists("KTA Production Confirmation"):
            return False

        return bool(
            frappe.db.exists(
                "KTA Production Confirmation",
                {"work_order": self.name, "docstatus": 1},
            )
        )

    def _has_material_consumption_entry(self) -> bool:
        return bool(
            frappe.db.exists(
                "Stock Entry",
                {
                    "work_order": self.name,
                    "docstatus": 1,
                    "purpose": "Material Consumption for Manufacture",
                },
            )
        )
