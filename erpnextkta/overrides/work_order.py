import frappe
from erpnext.manufacturing.doctype.work_order.work_order import WorkOrder
from erpnext.stock.doctype.batch.batch import get_batch_qty
from frappe import _
from frappe.utils import cint, flt

from erpnextkta.overrides.company_wip_validation import (
    get_validated_rework_expense_account,
)

REWORK_SCOPE_FG = "Finished Good"
REWORK_SCOPE_WIP = "In-Process (WIP)"

REWORK_REASON_ECO = "Customer / ECO Revision"
REWORK_REASON_QUALITY = "Quality Defect / Repair"
REWORK_REASON_SHORTAGE = "Operational Shortage / Missing Component"

VALID_REWORK_REASONS_BY_SCOPE = {
    REWORK_SCOPE_FG: {REWORK_REASON_ECO, REWORK_REASON_QUALITY},
    REWORK_SCOPE_WIP: {REWORK_REASON_QUALITY, REWORK_REASON_SHORTAGE},
}

REWORK_REASONS_REQUIRING_ACCOUNT = {
    REWORK_REASON_QUALITY,
    REWORK_REASON_SHORTAGE,
}

VALID_PARENT_WO_STATUSES = ("Not Started", "In Process")


def _query_linked_rework_work_orders(
    parent_work_order: str | None, statuses: tuple[str, ...] | None = None
) -> list[str]:
    """Return submitted Rework Work Orders linked to a parent Work Order, optionally filtered by status."""
    if not parent_work_order or not frappe.db.has_column(
        "Work Order", "custom_parent_work_order"
    ):
        return []

    filters: dict = {
        "custom_parent_work_order": parent_work_order,
        "custom_is_rework": 1,
        "docstatus": 1,
    }
    if statuses:
        filters["status"] = ["in", list(statuses)]

    return frappe.get_all(
        "Work Order",
        filters=filters,
        pluck="name",
        order_by="creation asc",
    )


def get_open_linked_rework_work_orders(parent_work_order: str | None) -> list[str]:
    """Return submitted open (Not Started / In Process) Rework Work Orders linked to a parent Work Order."""
    return _query_linked_rework_work_orders(
        parent_work_order, statuses=VALID_PARENT_WO_STATUSES
    )


def _get_submitted_linked_rework_work_orders(
    parent_work_order: str | None,
) -> list[str]:
    """Return all submitted Rework Work Order names linked to a parent Work Order."""
    return _query_linked_rework_work_orders(parent_work_order)


class KTAWorkOrder(WorkOrder):
    def validate(self):
        """Validate standard Work Order rules and rework-specific constraints."""
        super().validate()
        if cint(self.get("custom_is_rework")) == 1:
            self.validate_rework_order()

    def on_submit(self):
        """Re-verify Finished Good source stock sufficiency before completing submission."""
        if (
            cint(self.get("custom_is_rework")) == 1
            and self.get("custom_rework_scope") == REWORK_SCOPE_FG
        ):
            self._validate_finished_good_stock_sufficiency()
        super().on_submit()

    def before_cancel(self):
        """Block cancelling a standard Work Order while submitted linked Rework Work Orders exist."""
        if hasattr(super(), "before_cancel"):
            super().before_cancel()

        if cint(self.get("custom_is_rework")) == 0:
            linked_reworks = _get_submitted_linked_rework_work_orders(self.name)
            if linked_reworks:
                frappe.throw(
                    _(
                        "Cannot cancel Work Order {0} while submitted linked Rework Work Orders exist: {1}. Cancel the linked Rework Work Orders first."
                    ).format(frappe.bold(self.name), ", ".join(linked_reworks)),
                    frappe.ValidationError,
                )

    def set_required_items(self, reset_only_qty=False):
        """Preserve manual and rework required_items instead of re-exploding standard BOM rows."""
        if cint(self.get("custom_is_rework")) != 1:
            super().set_required_items(reset_only_qty=reset_only_qty)
            return

        if reset_only_qty:
            self._rescale_rework_required_items()

        self.set_available_qty()

    def set_rate_for_edited_items(self):
        """Skip BOM-based rate refresh when a rework Work Order has no BOM."""
        if cint(self.get("custom_is_rework")) == 1 and not self.bom_no:
            return
        super().set_rate_for_edited_items()

    def _rescale_rework_required_items(self) -> None:
        """Proportionally scale rework required_items quantities when Work Order qty changes."""
        if self.is_new() or not self.name:
            return

        previous = self.get_doc_before_save()
        if previous is not None:
            prev_qty = flt(previous.qty)
            prev_rows = {
                d.name: flt(d.required_qty) for d in previous.get("required_items")
            }
        else:
            prev_qty = flt(frappe.db.get_value("Work Order", self.name, "qty"))
            prev_rows = {
                row.name: flt(row.required_qty)
                for row in frappe.get_all(
                    "Work Order Item",
                    filters={"parent": self.name, "parenttype": "Work Order"},
                    fields=["name", "required_qty"],
                )
            }

        current_qty = flt(self.qty)
        if prev_qty <= 0 or current_qty == prev_qty:
            return

        for d in self.get("required_items"):
            if d.name in prev_rows and flt(prev_rows[d.name]) == flt(d.required_qty):
                d.required_qty = flt(
                    flt(prev_rows[d.name]) * current_qty / prev_qty,
                    d.precision("required_qty"),
                )

    def validate_rework_order(self) -> None:
        """Validate rework Scope x Reason matrix, links, company accounts, and source stock."""
        scope, reason = self._validate_rework_scope_and_reason()
        is_draft_or_submit = self._is_draft_or_submit()
        self._validate_rework_non_conformance(reason, is_draft_or_submit)
        self._validate_rework_parent_work_order(scope, is_draft_or_submit)
        self._validate_rework_account_configuration(reason, is_draft_or_submit)
        if scope == REWORK_SCOPE_FG:
            self._validate_rework_source_warehouse()
            self._validate_rework_source_batch_item()
            if is_draft_or_submit:
                self._validate_finished_good_stock_sufficiency()

    def _is_draft_or_submit(self) -> bool:
        """Return True when the Work Order is draft or transitioning from draft to submitted."""
        if self.is_new() or not self.name:
            return True
        if cint(self.docstatus) == 0:
            return True
        if getattr(self, "_action", None) == "submit":
            db_docstatus = frappe.db.get_value(self.doctype, self.name, "docstatus")
            return db_docstatus is None or cint(db_docstatus) == 0
        return False

    def _has_field_changed_from_db(self, fieldname: str) -> bool:
        """Return True if fieldname value differs from the persisted database value."""
        if self.is_new() or not self.name:
            return True
        db_val = frappe.db.get_value(self.doctype, self.name, fieldname)
        return (db_val or "") != (self.get(fieldname) or "")

    def _validate_rework_scope_and_reason(self) -> tuple[str, str]:
        """Validate Rework Scope, Rework Reason, and allowed Scope x Reason pairs."""
        scope = (self.get("custom_rework_scope") or "").strip()
        reason = (self.get("custom_rework_reason") or "").strip()

        if scope not in VALID_REWORK_REASONS_BY_SCOPE:
            frappe.throw(
                _(
                    "Rework Scope is required and must be Finished Good or In-Process (WIP)."
                ),
                frappe.ValidationError,
            )

        if not reason:
            frappe.throw(
                _("Rework Reason is required for Rework Scope {0}.").format(
                    frappe.bold(scope)
                ),
                frappe.ValidationError,
            )

        if reason not in VALID_REWORK_REASONS_BY_SCOPE[scope]:
            frappe.throw(
                _("Rework Reason {0} is not allowed for Rework Scope {1}.").format(
                    frappe.bold(reason), frappe.bold(scope)
                ),
                frappe.ValidationError,
            )

        return scope, reason

    def _validate_rework_non_conformance(
        self, reason: str, is_draft_or_submit: bool
    ) -> None:
        """Validate Non Conformance mandatory rule and Open status on draft/submit or field edit."""
        nc = (self.get("custom_non_conformance") or "").strip()
        if reason == REWORK_REASON_QUALITY and not nc:
            frappe.throw(
                _("Non Conformance is mandatory when Rework Reason is {0}.").format(
                    frappe.bold(REWORK_REASON_QUALITY)
                ),
                frappe.ValidationError,
            )

        if not nc:
            return

        if is_draft_or_submit or self._has_field_changed_from_db(
            "custom_non_conformance"
        ):
            nc_status = frappe.db.get_value("Non Conformance", nc, "status")
            if not nc_status:
                frappe.throw(
                    _("Non Conformance {0} does not exist.").format(frappe.bold(nc)),
                    frappe.ValidationError,
                )
            if nc_status != "Open":
                frappe.throw(
                    _(
                        "Non Conformance {0} must be in Open status (current status: {1})."
                    ).format(frappe.bold(nc), frappe.bold(nc_status)),
                    frappe.ValidationError,
                )

    def _validate_rework_parent_work_order(
        self, scope: str, is_draft_or_submit: bool
    ) -> None:
        """Validate Parent Work Order link for In-Process (WIP) and forbid it for Finished Good."""
        parent_wo = (self.get("custom_parent_work_order") or "").strip()

        if scope == REWORK_SCOPE_FG:
            if parent_wo:
                frappe.throw(
                    _(
                        "Parent Work Order is not allowed when Rework Scope is Finished Good."
                    ),
                    frappe.ValidationError,
                )
            return

        if not parent_wo:
            frappe.throw(
                _(
                    "Parent Work Order is mandatory when Rework Scope is In-Process (WIP)."
                ),
                frappe.ValidationError,
            )

        if self.name and parent_wo == self.name:
            frappe.throw(
                _("Work Order cannot reference itself as Parent Work Order."),
                frappe.ValidationError,
            )

        parent = frappe.db.get_value(
            "Work Order",
            parent_wo,
            [
                "name",
                "docstatus",
                "status",
                "custom_is_rework",
                "company",
                "production_item",
            ],
            as_dict=True,
        )
        if not parent:
            frappe.throw(
                _("Parent Work Order {0} does not exist.").format(
                    frappe.bold(parent_wo)
                ),
                frappe.ValidationError,
            )

        if cint(parent.custom_is_rework) == 1:
            frappe.throw(
                _("Parent Work Order {0} cannot be a Rework Work Order.").format(
                    frappe.bold(parent_wo)
                ),
                frappe.ValidationError,
            )

        if self.company and parent.company and parent.company != self.company:
            frappe.throw(
                _("Parent Work Order {0} must belong to Company {1}.").format(
                    frappe.bold(parent_wo), frappe.bold(self.company)
                ),
                frappe.ValidationError,
            )

        if (
            self.production_item
            and parent.production_item
            and parent.production_item != self.production_item
        ):
            frappe.throw(
                _(
                    "Selected item ({0}) must match Parent Work Order item ({1})."
                ).format(self.production_item, parent.production_item),
                frappe.ValidationError,
            )

        if (
            is_draft_or_submit
            or self._has_field_changed_from_db("custom_parent_work_order")
        ) and (
            cint(parent.docstatus) != 1 or parent.status not in VALID_PARENT_WO_STATUSES
        ):
            frappe.throw(
                _(
                    "Parent Work Order {0} must be submitted and in Not Started or In Process status."
                ).format(frappe.bold(parent_wo)),
                frappe.ValidationError,
            )

    def _validate_rework_account_configuration(
        self, reason: str, is_draft_or_submit: bool
    ) -> None:
        """Validate Company rework expense/shortage account configuration at creation and submit."""
        if is_draft_or_submit and reason in REWORK_REASONS_REQUIRING_ACCOUNT:
            get_validated_rework_expense_account(self.company, reason)

    def _validate_rework_source_warehouse(self) -> str:
        """Validate Finished Good rework source warehouse exists, matches company, and is non-group."""
        source_warehouse = (self.get("custom_rework_source_warehouse") or "").strip()
        if not source_warehouse:
            frappe.throw(
                _(
                    "Rework Source Warehouse is mandatory when Rework Scope is Finished Good."
                ),
                frappe.ValidationError,
            )

        wh = frappe.db.get_value(
            "Warehouse",
            source_warehouse,
            ["name", "company", "is_group", "disabled"],
            as_dict=True,
        )
        if not wh:
            frappe.throw(
                _("Rework Source Warehouse {0} does not exist.").format(
                    frappe.bold(source_warehouse)
                ),
                frappe.ValidationError,
            )
        if self.company and wh.company != self.company:
            frappe.throw(
                _("Rework Source Warehouse {0} must belong to Company {1}.").format(
                    frappe.bold(source_warehouse), frappe.bold(self.company)
                ),
                frappe.ValidationError,
            )
        if cint(wh.is_group):
            frappe.throw(
                _("Rework Source Warehouse {0} cannot be a Group warehouse.").format(
                    frappe.bold(source_warehouse)
                ),
                frappe.ValidationError,
            )
        if cint(wh.disabled):
            frappe.throw(
                _("Rework Source Warehouse {0} is disabled.").format(
                    frappe.bold(source_warehouse)
                ),
                frappe.ValidationError,
            )

        return source_warehouse

    def _iter_rework_source_batch_targets(self, default_warehouse: str, precision: int):
        """Yield (batch_no, warehouse, item_code, required_qty) for header and base rework item batches."""
        required_qty = flt(self.qty, precision)
        source_batch = (self.get("custom_rework_source_batch") or "").strip()
        if source_batch:
            yield source_batch, default_warehouse, self.production_item, required_qty

        for row in self.get("required_items"):
            if cint(row.get("custom_is_rework_base_item")) != 1:
                continue
            row_batch = (row.get("custom_source_batch") or "").strip()
            if row_batch:
                yield (
                    row_batch,
                    (row.get("source_warehouse") or default_warehouse).strip(),
                    row.item_code or self.production_item,
                    flt(row.get("required_qty") or required_qty, precision),
                )

    def _validate_rework_source_batch_item(self) -> None:
        """Validate optional Finished Good source batch ownership and enabled status."""
        source_warehouse = (self.get("custom_rework_source_warehouse") or "").strip()
        precision = frappe.get_precision("Work Order", "qty") or 6
        for batch_no, _wh, item_code, _qty in self._iter_rework_source_batch_targets(
            source_warehouse, precision
        ):
            self._validate_single_source_batch_item(batch_no, item_code)

    def _validate_single_source_batch_item(self, batch_no: str, item_code: str) -> None:
        """Verify batch exists, is enabled, and belongs to the expected item_code."""
        batch = frappe.db.get_value(
            "Batch", batch_no, ["name", "item", "disabled"], as_dict=True
        )
        if not batch:
            frappe.throw(
                _("Batch {0} does not exist.").format(frappe.bold(batch_no)),
                frappe.ValidationError,
            )
        if cint(batch.disabled):
            frappe.throw(
                _("Batch {0} is disabled.").format(frappe.bold(batch_no)),
                frappe.ValidationError,
            )
        if batch.item != item_code:
            frappe.throw(
                _("Batch {0} does not belong to Item {1}.").format(
                    frappe.bold(batch_no), frappe.bold(item_code)
                ),
                frappe.ValidationError,
            )

    def _validate_finished_good_stock_sufficiency(self) -> None:
        """Ensure sufficient Bin and optional Batch stock exists in Finished Good source warehouse."""
        source_warehouse = self._validate_rework_source_warehouse()
        precision = frappe.get_precision("Work Order", "qty") or 6
        required_qty = flt(self.qty, precision)

        bin_qty = flt(
            frappe.db.get_value(
                "Bin",
                {"item_code": self.production_item, "warehouse": source_warehouse},
                "actual_qty",
            ),
            precision,
        )
        if bin_qty < required_qty:
            frappe.throw(
                _(
                    "Insufficient stock for Item {0} in Warehouse {1}: required {2}, available {3}."
                ).format(
                    frappe.bold(self.production_item),
                    frappe.bold(source_warehouse),
                    required_qty,
                    bin_qty,
                ),
                frappe.ValidationError,
            )

        for (
            batch_no,
            batch_wh,
            batch_item,
            batch_required_qty,
        ) in self._iter_rework_source_batch_targets(source_warehouse, precision):
            self._validate_batch_balance(
                batch_no, batch_wh, batch_item, batch_required_qty, precision
            )

    def _validate_batch_balance(
        self,
        batch_no: str,
        warehouse: str,
        item_code: str,
        required_qty: float,
        precision: int,
    ) -> None:
        """Verify batch ownership and available batch balance in warehouse."""
        self._validate_single_source_batch_item(batch_no, item_code)
        available_batch_qty = flt(
            get_batch_qty(batch_no=batch_no, warehouse=warehouse, item_code=item_code),
            precision,
        )
        if available_batch_qty < required_qty:
            frappe.throw(
                _(
                    "Insufficient stock for Batch {0} of Item {1} in Warehouse {2}: required {3}, available {4}."
                ).format(
                    frappe.bold(batch_no),
                    frappe.bold(item_code),
                    frappe.bold(warehouse),
                    required_qty,
                    available_batch_qty,
                ),
                frappe.ValidationError,
            )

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
