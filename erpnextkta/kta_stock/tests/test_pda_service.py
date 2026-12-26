import json
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import cint, flt, nowdate, nowtime
from frappe.utils.password import remove_encrypted_password, set_encrypted_password
from werkzeug.exceptions import HTTPException
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from erpnextkta.kta_stock.pda_session_guard import (
    enforce_pda_pin_session_isolation,
    is_pda_pin_session,
    on_session_creation,
)
from erpnextkta.kta_stock.services.pda_service import (
    ALLOWED_PDA_ROLES,
    PDA_DEVICE_COOKIE,
    PDA_INACTIVITY_TIMEOUT_SEC,
    get_pda_boot_data,
    get_pda_operators,
    has_valid_pda_device_cookie,
    issue_pda_device_token,
    pda_handover_logout,
    verify_pda_device_token,
    verify_pda_pin,
)
from erpnextkta.kta_stock.services.relabeling_service import get_batch_ledger_balances
from erpnextkta.kta_stock.setup import (
    PDA_ROLE_STOCK_USER,
    setup,
    setup_pda_custom_fields,
)
from erpnextkta.tests.test_utils import (
    KTABaseTestCase,
    KTAUnitTestCase,
    create_test_company,
    create_test_item_group,
)

_MISSING = object()


class TestPdaService(KTABaseTestCase):
    def setUp(self):
        super().setUp()
        self._saved_local = {
            attr: getattr(frappe.local, attr, _MISSING)
            for attr in (
                "request",
                "request_ip",
                "cookie_manager",
                "login_manager",
                "form_dict",
            )
        }
        frappe.cache().delete_keys("pda_pin_fail:")
        frappe.cache().delete_keys("pda_pin_sid:")
        frappe.cache().delete_keys("pda_dev_touch:")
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

    def _ensure_pda_test_warehouses(self, suffix: str = "op"):
        company = self._get_test_company()
        abbr = frappe.db.get_value("Company", company, "abbr") or "_TC"
        parent_wh = frappe.db.get_value(
            "Warehouse", {"company": company, "is_group": 1}, "name"
        )
        group_label = f"_Test PDA Grp {suffix}"
        group_name = f"{group_label} - {abbr}"
        if not frappe.db.exists("Warehouse", group_name):
            group_doc = frappe.get_doc(
                {
                    "doctype": "Warehouse",
                    "warehouse_name": group_label,
                    "company": company,
                    "parent_warehouse": parent_wh,
                    "is_group": 1,
                }
            ).insert(ignore_permissions=True)
            group_name = group_doc.name

        leaves = []
        for idx in ("A", "B"):
            wh_label = f"_Test PDA Leaf {idx} {suffix}"
            wh_name = f"{wh_label} - {abbr}"
            if not frappe.db.exists("Warehouse", wh_name):
                wh_doc = frappe.get_doc(
                    {
                        "doctype": "Warehouse",
                        "warehouse_name": wh_label,
                        "company": company,
                        "parent_warehouse": group_name,
                        "is_group": 0,
                    }
                ).insert(ignore_permissions=True)
                wh_name = wh_doc.name
            leaves.append((wh_name, wh_label))

        return (
            company,
            group_name,
            leaves[0][0],
            leaves[0][1],
            leaves[1][0],
            leaves[1][1],
        )

    def _ensure_pda_batch_item(
        self, item_code: str = "_TEST-PDA-BATCH-ITEM", barcode: str | None = None
    ) -> str:
        item_group = create_test_item_group()
        if not frappe.db.exists("Item", item_code):
            doc = frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": item_code,
                    "item_name": f"Test {item_code}",
                    "item_group": item_group,
                    "is_stock_item": 1,
                    "stock_uom": "Nos",
                    "has_batch_no": 1,
                    "create_new_batch": 0,
                }
            )
            if barcode:
                doc.append("barcodes", {"barcode": barcode})
            doc.insert(ignore_permissions=True)
        return item_code

    def _ensure_batch(self, batch_id: str, item_code: str, **kwargs):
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

    def _receive_batch_stock(
        self,
        item_code: str,
        warehouse: str,
        batch_no: str,
        qty: float,
        rate: float = 10.0,
        company: str | None = None,
    ):
        resolved_company = company or self._get_test_company()
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": resolved_company,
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

    def _issue_batch_stock(
        self,
        item_code: str,
        warehouse: str,
        batch_no: str,
        qty: float,
        company: str | None = None,
    ):
        resolved_company = company or self._get_test_company()
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Issue",
                "purpose": "Material Issue",
                "company": resolved_company,
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "items": [
                    {
                        "item_code": item_code,
                        "s_warehouse": warehouse,
                        "qty": flt(qty),
                        "allow_zero_valuation_rate": 1,
                        "batch_no": batch_no,
                        "use_serial_batch_fields": 1,
                    }
                ],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def _create_box_label(
        self,
        item_code: str,
        batch_no: str,
        qty: float,
        warehouse: str,
        label_type: str = "Depo Giriş Etiketi",
        sut_barcode: str | None = None,
    ):
        lbl = frappe.get_doc(
            {
                "doctype": "KTA Stock Label",
                "label_type": label_type,
                "reference_doctype": "Purchase Receipt",
                "reference_name": f"MAT-PRE-{batch_no}",
                "item_code": item_code,
                "qty": flt(qty),
                "uom": "Nos",
                "batch": batch_no,
                "sut_barcode": sut_barcode or batch_no,
                "target_warehouse": warehouse,
                "quality_ref": "QI-PDA-TEST",
                "supplier_delivery_note": "IRS-PDA-01",
                "gr_posting_date": nowdate(),
            }
        )
        lbl.flags.ignore_links = True
        lbl.insert(ignore_permissions=True)
        return lbl

    def _ensure_pda_non_batch_item(
        self,
        item_code: str = "_TEST-PDA-NONBATCH-ITEM",
        barcode: str | None = None,
    ) -> str:
        item_group = create_test_item_group()
        if not frappe.db.exists("Item", item_code):
            doc = frappe.get_doc(
                {
                    "doctype": "Item",
                    "item_code": item_code,
                    "item_name": f"Test {item_code}",
                    "item_group": item_group,
                    "is_stock_item": 1,
                    "stock_uom": "Nos",
                    "has_batch_no": 0,
                    "create_new_batch": 0,
                }
            )
            if barcode:
                doc.append("barcodes", {"barcode": barcode})
            doc.insert(ignore_permissions=True)
        return item_code

    def _receive_non_batch_stock(
        self,
        item_code: str,
        warehouse: str,
        qty: float,
        rate: float = 10.0,
        company: str | None = None,
    ):
        resolved_company = company or self._get_test_company()
        se = frappe.get_doc(
            {
                "doctype": "Stock Entry",
                "stock_entry_type": "Material Receipt",
                "purpose": "Material Receipt",
                "company": resolved_company,
                "posting_date": nowdate(),
                "posting_time": nowtime(),
                "items": [
                    {
                        "item_code": item_code,
                        "t_warehouse": warehouse,
                        "qty": flt(qty),
                        "basic_rate": flt(rate),
                        "allow_zero_valuation_rate": 1 if flt(rate) <= 0 else 0,
                    }
                ],
            }
        )
        se.insert(ignore_permissions=True)
        se.submit()
        return se

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.cache().delete_keys("pda_pin_fail:")
        frappe.cache().delete_keys("pda_pin_sid:")
        frappe.cache().delete_keys("pda_dev_touch:")
        frappe.local.flags.pop("redirect_location", None)
        frappe.local.flags.pop("_kta_pin_login_in_progress", None)
        for attr, val in self._saved_local.items():
            if val is _MISSING:
                if hasattr(frappe.local, attr):
                    delattr(frappe.local, attr)
            else:
                setattr(frappe.local, attr, val)
        frappe.db.rollback()
        super().tearDown()

    def _get_test_company(self) -> str:
        company = frappe.db.get_value(
            "Company", "_Test Company", "name"
        ) or frappe.db.get_value("Company", {}, "name")
        if not company:
            company = create_test_company("_Test Company")
        return company

    def _ensure_department(self, department_name: str, company: str) -> str:
        if frappe.db.exists("Department", department_name):
            return department_name

        existing = frappe.db.get_value(
            "Department", {"department_name": department_name}, "name"
        )
        if existing:
            return existing

        if not frappe.db.exists("Department", "All Departments"):
            root = frappe.get_doc(
                {
                    "doctype": "Department",
                    "department_name": "All Departments",
                    "is_group": 1,
                }
            )
            root.company = None
            root.flags.ignore_mandatory = True
            root.flags.ignore_links = True
            root.insert(ignore_permissions=True)

        dept = frappe.get_doc(
            {
                "doctype": "Department",
                "department_name": department_name,
            }
        )
        # Prevent Department.autoname from appending company abbr (e.g. " - _TC")
        dept.company = None
        dept.flags.ignore_mandatory = True
        dept.flags.ignore_links = True
        dept.insert(ignore_permissions=True)
        frappe.db.set_value("Department", dept.name, "company", company)
        return dept.name

    def _ensure_test_pda_operator(
        self,
        email: str = "pda_op_default@example.com",
        first_name: str = "_Test PDA Operator",
        department: str = "AMBAR - KTA",
        pin: str | None = "4829",
        roles: list[str] | None = None,
        enabled: int = 1,
        status: str = "Active",
        with_user: bool = True,
        user_type: str | None = None,
    ) -> str:
        if not frappe.db.exists("Custom Field", "Employee-custom_pda_pin"):
            setup_pda_custom_fields()

        company = self._get_test_company()
        resolved_department = self._ensure_department(department, company)

        if not frappe.db.exists("Gender", "Male"):
            frappe.get_doc({"doctype": "Gender", "gender": "Male"}).insert(
                ignore_permissions=True
            )

        target_roles = [PDA_ROLE_STOCK_USER] if roles is None else list(roles)

        if with_user:
            for role_name in target_roles:
                if not frappe.db.exists("Role", role_name):
                    frappe.get_doc(
                        {
                            "doctype": "Role",
                            "role_name": role_name,
                            "desk_access": 0 if role_name.startswith("KTA PDA ") else 1,
                        }
                    ).insert(ignore_permissions=True)

            if not frappe.db.exists("User", email):
                user_doc_data = {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "enabled": 1,
                    "send_welcome_email": 0,
                }
                if user_type is not None:
                    user_doc_data["user_type"] = user_type
                user = frappe.get_doc(user_doc_data)
                for role_name in target_roles:
                    user.append("roles", {"role": role_name})
                user.insert(ignore_permissions=True)
            else:
                user = frappe.get_doc("User", email)
                user.enabled = 1
                if user_type is not None:
                    user.user_type = user_type
                user.set("roles", [{"role": r} for r in target_roles])
                user.save(ignore_permissions=True)

        emp_name = None
        if with_user:
            emp_name = frappe.db.get_value("Employee", {"user_id": email}, "name")
        if not emp_name:
            emp_name = frappe.db.get_value(
                "Employee", {"first_name": first_name}, "name"
            )

        if not emp_name:
            emp = frappe.get_doc(
                {
                    "doctype": "Employee",
                    "first_name": first_name,
                    "gender": "Male",
                    "date_of_birth": "1990-01-01",
                    "date_of_joining": "2024-01-01",
                    "relieving_date": "2025-01-01" if status == "Left" else None,
                    "status": status,
                    "company": company,
                    "department": resolved_department,
                    "user_id": email if with_user else None,
                }
            )
            emp.insert(ignore_permissions=True)
            emp_name = emp.name
        else:
            frappe.db.set_value(
                "Employee",
                emp_name,
                {
                    "status": status,
                    "relieving_date": "2025-01-01" if status == "Left" else None,
                    "department": resolved_department,
                    "user_id": email if with_user else None,
                },
            )

        if with_user and not enabled:
            frappe.db.set_value("User", email, "enabled", 0)
            frappe.clear_cache(user=email)
        elif with_user:
            frappe.db.set_value("User", email, "enabled", 1)
            frappe.clear_cache(user=email)

        if pin:
            set_encrypted_password(
                "Employee", emp_name, pin, fieldname="custom_pda_pin"
            )
        else:
            remove_encrypted_password("Employee", emp_name, fieldname="custom_pda_pin")

        return emp_name

    def _set_request_with_cookie(self, token: str | None = None, path: str = "/pda"):
        from frappe.auth import CookieManager

        headers = {}
        if token is not None:
            headers["Cookie"] = f"{PDA_DEVICE_COOKIE}={token}"
        env = EnvironBuilder(path=path, headers=headers).get_environ()
        frappe.local.request = Request(env)
        frappe.local.request_ip = "127.0.0.1"
        frappe.local.cookie_manager = CookieManager()

    def test_device_token_roundtrip_and_tamper_rejection(self):
        token = issue_pda_device_token("test-pda-device-01")
        self.assertIsInstance(token, str)
        self.assertTrue(verify_pda_device_token(token))

        stored_hash = frappe.db.get_value(
            "KTA PDA Device", "test-pda-device-01", "token_hash"
        )
        self.assertTrue(stored_hash)
        self.assertNotEqual(stored_hash, token)

        self.assertFalse(verify_pda_device_token(f"{token}x"))
        self.assertFalse(verify_pda_device_token(None))
        self.assertFalse(verify_pda_device_token(""))
        self.assertFalse(verify_pda_device_token("invalid-token"))
        self.assertFalse(verify_pda_device_token("ğüşi.1234"))

        # Disabling device immediately revokes token
        frappe.db.set_value("KTA PDA Device", "test-pda-device-01", "enabled", 0)
        self.assertFalse(verify_pda_device_token(token))

        # Re-issuing re-enables and rotates hash
        token2 = issue_pda_device_token("test-pda-device-01")
        self.assertNotEqual(token2, token)
        self.assertFalse(verify_pda_device_token(token))
        self.assertTrue(verify_pda_device_token(token2))

    def test_guest_without_device_cookie_rejected_on_boot_and_pin(self):
        emp_name = self._ensure_test_pda_operator(
            email="pda_guest_reject@example.com",
            first_name="_Test PDA Guest Reject",
        )
        self._set_request_with_cookie(token=None)
        frappe.set_user("Guest")

        self.assertFalse(has_valid_pda_device_cookie())
        with self.assertRaises(frappe.PermissionError):
            get_pda_boot_data()
        with self.assertRaises(frappe.PermissionError):
            verify_pda_pin(emp_name, "4829")
        with self.assertRaises(frappe.PermissionError):
            pda_handover_logout()

    def test_get_pda_operators_uses_pda_roles_without_department_and_excludes_plain_stock_user(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            ALL_PDA_ROLES,
            PDA_MODULE_REGISTRY,
            PDA_STOCK_ROLES,
        )

        self.assertNotIn("Stock User", ALL_PDA_ROLES)
        self.assertEqual(ALLOWED_PDA_ROLES, ALL_PDA_ROLES)
        self.assertIn(PDA_ROLE_STOCK_USER, PDA_STOCK_ROLES)
        self.assertEqual([c["key"] for c in PDA_MODULE_REGISTRY], ["stock"])

        uid = frappe.generate_hash("", 5)
        pda_emp = self._ensure_test_pda_operator(
            email=f"pda_other_dept_{uid}@example.com",
            first_name=f"_Test PDA OtherDept {uid}",
            department=f"_Test Üretim Hattı {uid}",
            pin="4829",
            roles=[PDA_ROLE_STOCK_USER],
            user_type="Website User",
        )
        emp_sevk = self._ensure_test_pda_operator(
            email=f"pda_op_sevk_{uid}@example.com",
            first_name=f"_Test PDA Sevk {uid}",
            department="Sevk",
            pin=None,
            roles=["Stock Manager"],
        )
        office_emp = self._ensure_test_pda_operator(
            email=f"office_stock_only_{uid}@example.com",
            first_name=f"_Test Office StockOnly {uid}",
            department="AMBAR - KTA",
            pin="4829",
            roles=["Stock User"],
        )
        emp_no_user = self._ensure_test_pda_operator(
            first_name=f"_Test PDA NoUser {uid}",
            department="AMBAR - KTA",
            with_user=False,
        )
        emp_disabled_user = self._ensure_test_pda_operator(
            email=f"pda_op_disabled_{uid}@example.com",
            first_name=f"_Test PDA Disabled {uid}",
            department="AMBAR - KTA",
            enabled=0,
        )
        emp_no_stock_role = self._ensure_test_pda_operator(
            email=f"pda_op_norole_{uid}@example.com",
            first_name=f"_Test PDA NoRole {uid}",
            department="AMBAR - KTA",
            roles=["Employee"],
        )
        emp_inactive = self._ensure_test_pda_operator(
            email=f"pda_op_inactive_{uid}@example.com",
            first_name=f"_Test PDA Inactive {uid}",
            department="AMBAR - KTA",
            status="Left",
        )

        operators = get_pda_operators()
        by_name = {row["name"]: row for row in operators}

        self.assertIn(pda_emp, by_name)
        self.assertTrue(by_name[pda_emp]["has_pin"])
        self.assertEqual(
            by_name[pda_emp]["user_id"], f"pda_other_dept_{uid}@example.com"
        )

        self.assertIn(emp_sevk, by_name)
        self.assertFalse(by_name[emp_sevk]["has_pin"])
        expected_sevk_dept = frappe.db.get_value("Employee", emp_sevk, "department")
        self.assertEqual(by_name[emp_sevk]["department"], expected_sevk_dept)
        self.assertTrue((expected_sevk_dept or "").startswith("Sevk"))

        self.assertNotIn(office_emp, by_name)
        self.assertNotIn(emp_no_user, by_name)
        self.assertNotIn(emp_disabled_user, by_name)
        self.assertNotIn(emp_no_stock_role, by_name)
        self.assertNotIn(emp_inactive, by_name)

        pin_operators = get_pda_operators(only_with_pin=True)
        pin_by_name = {row["name"]: row for row in pin_operators}
        self.assertIn(pda_emp, pin_by_name)
        self.assertNotIn(emp_sevk, pin_by_name)

        device_token = issue_pda_device_token("pda-role-menu-device")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")

        locked_boot = get_pda_boot_data()
        locked_names = {row["name"] for row in locked_boot["operators"]}
        self.assertIn(pda_emp, locked_names)
        self.assertNotIn(emp_sevk, locked_names)
        self.assertTrue(all(row["has_pin"] is True for row in locked_boot["operators"]))

        with self.assertRaises(frappe.ValidationError):
            verify_pda_pin(office_emp, "4829")

        res = verify_pda_pin(pda_emp, "4829")
        self.assertTrue(res["ok"])
        self.assertEqual([c["key"] for c in res["menu_categories"]], ["stock"])
        self.assertEqual(
            [item["key"] for item in res["menu_categories"][0]["items"]],
            ["picking", "split", "merge", "transfer", "lookup", "reprint"],
        )
        self.assertEqual(len(res["menu_categories"][0]["items"]), 6)
        self.assertIn("open_picking_count", res)

        frappe.set_user(f"pda_op_sevk_{uid}@example.com")
        sevk_boot = get_pda_boot_data()
        self.assertIsNotNone(sevk_boot["active_operator"])
        self.assertEqual(sevk_boot["active_operator"]["name"], emp_sevk)
        self.assertFalse(sevk_boot["active_operator"]["has_pin"])
        sevk_boot_names = {row["name"] for row in sevk_boot["operators"]}
        self.assertIn(pda_emp, sevk_boot_names)
        self.assertNotIn(emp_sevk, sevk_boot_names)

    def test_pure_website_user_executes_picking_split_transfer_lookup_end_to_end(self):
        from erpnextkta.kta_stock.line_replenishment_service import (
            complete_line_replenishment_picking,
        )
        from erpnextkta.kta_stock.page.line_replenishment_picking.line_replenishment_picking import (
            get_open_replenishment_orders,
            get_replenishment_order_details,
            resolve_scanned_barcode,
        )
        from erpnextkta.kta_stock.services.pda_service import (
            pda_material_transfer,
            pda_package_merge,
            pda_package_split,
            pda_scan_box,
            pda_stock_lookup,
        )

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, wh_b, wh_b_label = self._ensure_pda_test_warehouses(
            f"e2e_{uid}"
        )
        item_pick = self._ensure_pda_batch_item(f"_TEST-PDA-E2E-PICK-{uid}")
        item_box = self._ensure_pda_batch_item(f"_TEST-PDA-E2E-BOX-{uid}")

        pure_user = f"pda_pure_e2e_{uid}@example.com"
        self._ensure_test_pda_operator(
            email=pure_user,
            first_name=f"_Test Pure PDA {uid}",
            department=f"_Test Saha {uid}",
            pin="2468",
            roles=[PDA_ROLE_STOCK_USER],
            user_type="Website User",
        )
        self.assertEqual(
            frappe.db.get_value("User", pure_user, "user_type"), "Website User"
        )
        self.assertNotIn("Employee", frappe.get_roles(pure_user))
        self.assertNotIn("Stock User", frappe.get_roles(pure_user))

        office_user = f"pda_office_e2e_{uid}@example.com"
        self._ensure_test_pda_operator(
            email=office_user,
            first_name=f"_Test Office PDA {uid}",
            department="AMBAR - KTA",
            pin="1357",
            roles=["Stock User"],
        )

        pick_batch = f"K{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(pick_batch, item_pick)
        self._receive_batch_stock(item_pick, wh_a, pick_batch, 12.0, company=company)

        lro = frappe.get_doc(
            {
                "doctype": "KTA Line Replenishment Order",
                "target_warehouse": wh_b,
                "company": company,
                "items": [
                    {
                        "item_code": item_pick,
                        "deficit_qty": 12.0,
                        "suggested_source_warehouse": wh_a,
                        "suggested_batch_no": pick_batch,
                        "uom": "Nos",
                    }
                ],
            }
        )
        lro.flags.ignore_mandatory = True
        lro.insert(ignore_permissions=True)

        box_batch = f"B{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(box_batch, item_box)
        self._receive_batch_stock(item_box, wh_a, box_batch, 100.0, company=company)
        self._create_box_label(item_box, box_batch, 100.0, wh_a)

        # 1) Guest with device cookie receives empty menu_categories
        device_token = issue_pda_device_token(f"pda-e2e-dev-{uid}")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")
        guest_boot = get_pda_boot_data()
        self.assertEqual(guest_boot["menu_categories"], [])

        # 2) Pure Website User runs all 6 screens end-to-end with own SE owner
        frappe.set_user(pure_user)
        user_boot = get_pda_boot_data()
        self.assertEqual([c["key"] for c in user_boot["menu_categories"]], ["stock"])
        self.assertEqual(len(user_boot["menu_categories"][0]["items"]), 6)
        self.assertIn(
            "merge", [item["key"] for item in user_boot["menu_categories"][0]["items"]]
        )
        self.assertIn(
            "reprint",
            [item["key"] for item in user_boot["menu_categories"][0]["items"]],
        )
        self.assertNotIn("allowed_roles", user_boot["menu_categories"][0])

        open_orders = get_open_replenishment_orders()
        self.assertTrue(any(o["name"] == lro.name for o in open_orders))
        details = get_replenishment_order_details(lro.name)
        self.assertEqual(details["name"], lro.name)
        resolved = resolve_scanned_barcode(pick_batch)
        self.assertEqual(resolved["item_code"], item_pick)

        pick_se_name = complete_line_replenishment_picking(lro.name)
        self.assertEqual(
            frappe.db.get_value("Stock Entry", pick_se_name, "owner"), pure_user
        )

        scan_res = pda_scan_box(box_batch)
        self.assertEqual(scan_res["batch_no"], box_batch)

        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=MagicMock(),
        ):
            split_res = pda_package_split(
                item_code=item_box,
                source_warehouse=wh_a,
                source_batch=box_batch,
                split_qtys=[30.0],
                reprint_source_label=0,
            )
        self.assertEqual(
            frappe.db.get_value("Stock Entry", split_res["stock_entry"], "owner"),
            pure_user,
        )
        new_batch = split_res["created_batches"][0]["batch_no"]

        xfer_res = pda_material_transfer(
            item_code=item_box,
            batch_no=new_batch,
            source_warehouse=wh_a,
            target_warehouse_barcode=wh_b_label,
        )
        self.assertEqual(xfer_res["owner"], pure_user)
        self.assertEqual(
            frappe.db.get_value("Stock Entry", xfer_res["stock_entry"], "owner"),
            pure_user,
        )

        lookup_res = pda_stock_lookup(new_batch)
        self.assertEqual(lookup_res["kind"], "batch")
        self.assertEqual(lookup_res["balances"], [{"warehouse": wh_b, "qty": 30.0}])

        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=MagicMock(),
        ):
            merge_res = pda_package_merge(
                source_boxes=[
                    {"batch_no": box_batch, "warehouse": wh_a},
                    {"batch_no": new_batch, "warehouse": wh_b},
                ],
                target_warehouse_barcode=wh_b_label,
                allow_mixed_lots=0,
            )
        self.assertTrue(merge_res["ok"])
        self.assertEqual(flt(merge_res["total_qty"]), 100.0)
        self.assertEqual(
            frappe.db.get_value("Stock Entry", merge_res["stock_entry"], "owner"),
            pure_user,
        )

        # 3) Plain office user holding only Stock User is rejected on PDA RPCs
        frappe.set_user(office_user)
        with self.assertRaises(frappe.PermissionError):
            pda_scan_box(box_batch)
        with self.assertRaises(frappe.PermissionError):
            pda_stock_lookup(box_batch)

    def test_verify_pda_pin_switches_frappe_session_and_returns_csrf(self):
        emp_name = self._ensure_test_pda_operator(
            email="pda_op_login@example.com",
            first_name="_Test PDA Login",
            department="AMBAR - KTA",
            pin="4829",
        )
        emp_doc = frappe.get_doc("Employee", emp_name)
        device_token = issue_pda_device_token("pda-login-device")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")

        self.assertTrue(has_valid_pda_device_cookie())

        res = verify_pda_pin(emp_name, "4829")
        self.assertTrue(res["ok"])
        self.assertEqual(res["user"], emp_doc.user_id)
        self.assertEqual(res["employee"], emp_name)
        self.assertEqual(res["employee_name"], emp_doc.employee_name)
        self.assertTrue(res.get("is_pda_pin_session"))
        self.assertTrue(res.get("csrf_token"))
        self.assertEqual(frappe.session.user, emp_doc.user_id)
        self.assertTrue(is_pda_pin_session())
        self.assertNotIn(PDA_DEVICE_COOKIE, frappe.local.cookie_manager.cookies)
        self.assertEqual(
            frappe.db.get_value("KTA PDA Device", "pda-login-device", "last_operator"),
            emp_name,
        )

        boot = get_pda_boot_data()
        self.assertFalse(boot["is_locked"])
        self.assertEqual(boot["current_user"], emp_doc.user_id)
        self.assertEqual(boot["active_operator"]["name"], emp_name)
        self.assertTrue(boot["device_authorized"])
        self.assertTrue(boot["is_registered_device"])
        self.assertEqual(boot["device_name"], "pda-login-device")
        self.assertTrue(boot["is_pda_pin_session"])
        self.assertEqual(boot["inactivity_timeout_sec"], PDA_INACTIVITY_TIMEOUT_SEC)
        self.assertIsInstance(boot["operators"], list)
        self.assertIsInstance(boot["open_picking_count"], int)

    def test_verify_pda_pin_rejects_unregistered_personal_device(self):
        emp_name = self._ensure_test_pda_operator(
            email="pda_op_personal@example.com",
            first_name="_Test PDA Personal",
            department="AMBAR - KTA",
            pin="4829",
        )
        self._set_request_with_cookie(token=None)
        frappe.set_user("pda_op_personal@example.com")

        boot = get_pda_boot_data()
        self.assertFalse(boot["is_locked"])
        self.assertFalse(boot["is_registered_device"])
        self.assertFalse(boot["device_authorized"])
        self.assertIsNone(boot["device_name"])
        self.assertEqual(boot["operators"], [])
        self.assertIsNotNone(boot["active_operator"])
        self.assertEqual(boot["active_operator"]["name"], emp_name)

        with self.assertRaises(frappe.PermissionError):
            verify_pda_pin(emp_name, "4829")

        logout_res = pda_handover_logout()
        self.assertTrue(logout_res["ok"])
        self.assertTrue(logout_res["is_locked"])
        self.assertFalse(logout_res["device_authorized"])
        self.assertFalse(logout_res["is_registered_device"])
        self.assertTrue(logout_res["redirect_to_login"])
        self.assertIn(PDA_DEVICE_COOKIE, frappe.local.cookie_manager.to_delete)

    def test_pda_pin_session_isolation_blocks_desk_and_non_pda_apis_and_clears_on_password_login(
        self,
    ):
        emp_name = self._ensure_test_pda_operator(
            email="pda_op_iso@example.com",
            first_name="_Test PDA Isolation",
            department="AMBAR - KTA",
            pin="2468",
        )
        device_token = issue_pda_device_token("pda-isolation-device")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")

        verify_pda_pin(emp_name, "2468")
        self.assertTrue(is_pda_pin_session())

        for allowed_path in (
            "/pda",
            "/pda/",
            "/pda-manifest.webmanifest",
            "/pda-sw.js",
            "/assets/erpnextkta/pda-hub/test.js",
            "/files/test.png",
            "/api/method/erpnextkta.kta_stock.services.pda_service.get_pda_boot_data",
            "/api/method/erpnextkta.kta_stock.page.line_replenishment_picking.line_replenishment_picking.get_open_replenishment_orders",
            "/api/method/erpnextkta.kta_stock.line_replenishment_service.complete_line_replenishment_picking",
            "/api/method/logout",
            "/api/method/frappe.handler.logout",
        ):
            self._set_request_with_cookie(token=device_token, path=allowed_path)
            frappe.form_dict = frappe._dict()
            enforce_pda_pin_session_isolation()

        for allowed_cmd in (
            "erpnextkta.kta_stock.services.pda_service.get_pda_boot_data",
            "logout",
            "frappe.handler.logout",
        ):
            self._set_request_with_cookie(token=device_token, path="/api/method")
            frappe.form_dict = frappe._dict({"cmd": allowed_cmd})
            enforce_pda_pin_session_isolation()

        for desk_path in ("/app", "/desk", "/app/item"):
            self._set_request_with_cookie(token=device_token, path=desk_path)
            frappe.form_dict = frappe._dict()
            frappe.local.flags.pop("redirect_location", None)
            with self.assertRaises(HTTPException) as exc_ctx:
                enforce_pda_pin_session_isolation()
            self.assertIsNotNone(exc_ctx.exception.response)
            self.assertEqual(exc_ctx.exception.response.status_code, 302)
            self.assertEqual(exc_ctx.exception.response.headers.get("Location"), "/pda")
            self.assertEqual(
                exc_ctx.exception.response.headers.get("Cache-Control"), "no-store"
            )
            self.assertEqual(
                getattr(frappe.local.flags, "redirect_location", None), "/pda"
            )

        for blocked_api in (
            "/api/method/frappe.client.get_list",
            "/api/resource/Item",
        ):
            self._set_request_with_cookie(token=device_token, path=blocked_api)
            frappe.form_dict = frappe._dict()
            with self.assertRaises(frappe.PermissionError):
                enforce_pda_pin_session_isolation()

        self._set_request_with_cookie(token=device_token, path="/")
        frappe.form_dict = frappe._dict({"cmd": "frappe.client.get_list"})
        with self.assertRaises(frappe.PermissionError):
            enforce_pda_pin_session_isolation()

        # Password-based login triggers on_session_creation without _kta_pin_login_in_progress
        frappe.local.flags._kta_pin_login_in_progress = False
        on_session_creation()
        self.assertFalse(is_pda_pin_session())

        self._set_request_with_cookie(token=device_token, path="/app")
        frappe.form_dict = frappe._dict()
        enforce_pda_pin_session_isolation()

    def test_verify_pda_pin_rate_limits_after_five_failures_and_rejects_missing_pin(
        self,
    ):
        emp_no_pin = self._ensure_test_pda_operator(
            email="pda_op_nopin@example.com",
            first_name="_Test PDA NoPin",
            pin=None,
        )
        emp_with_pin = self._ensure_test_pda_operator(
            email="pda_op_ratelimit@example.com",
            first_name="_Test PDA RateLimit",
            pin="7391",
        )

        device_token = issue_pda_device_token("pda-ratelimit-device")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")

        with self.assertRaises(frappe.ValidationError):
            verify_pda_pin(emp_no_pin, "1234")

        for bad_pin in ("", "12", "12345", "12ab"):
            with self.assertRaises(frappe.ValidationError):
                verify_pda_pin(emp_with_pin, bad_pin)

        for _attempt in range(5):
            with self.assertRaises(frappe.ValidationError):
                verify_pda_pin(emp_with_pin, "0000")

        self.assertEqual(
            cint(
                frappe.cache().get_value(f"pda_pin_fail:{emp_with_pin}", expires=True)
            ),
            5,
        )

        # 6th attempt even with correct PIN must be blocked by lockout
        with self.assertRaises(frappe.ValidationError):
            verify_pda_pin(emp_with_pin, "7391")

        self.assertEqual(frappe.session.user, "Guest")

    def test_pda_handover_logout_ends_user_session_and_preserves_device_flow(self):
        emp_name = self._ensure_test_pda_operator(
            email="pda_op_handover@example.com",
            first_name="_Test PDA Handover",
            pin="6248",
        )
        device_token = issue_pda_device_token("pda-handover-device")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")

        login_res = verify_pda_pin(emp_name, "6248")
        old_csrf = login_res["csrf_token"]
        self.assertEqual(frappe.session.user, "pda_op_handover@example.com")

        from frappe.auth import LoginManager

        orig_logout = LoginManager.logout
        with patch.object(
            LoginManager,
            "logout",
            autospec=True,
            side_effect=lambda self_obj, *args, **kwargs: orig_logout(
                self_obj, *args, **kwargs
            ),
        ) as spy_logout:
            logout_res = pda_handover_logout()

        spy_logout.assert_called_once()
        self.assertTrue(logout_res["ok"])
        self.assertTrue(logout_res["is_locked"])
        self.assertTrue(logout_res["device_authorized"])
        self.assertTrue(logout_res["is_registered_device"])
        self.assertFalse(logout_res["redirect_to_login"])
        self.assertTrue(logout_res.get("csrf_token"))
        self.assertNotEqual(logout_res["csrf_token"], old_csrf)
        self.assertEqual(frappe.session.user, "Guest")
        self.assertFalse(is_pda_pin_session())

        self.assertNotIn(PDA_DEVICE_COOKIE, frappe.local.cookie_manager.to_delete)

        # Device cookie keeps working after handover logout
        self._set_request_with_cookie(token=device_token)
        boot = get_pda_boot_data()
        self.assertTrue(boot["is_locked"])
        self.assertTrue(boot["device_authorized"])
        self.assertTrue(boot["is_registered_device"])
        self.assertEqual(boot["current_user"], "Guest")

        relogin_res = verify_pda_pin(emp_name, "6248")
        self.assertTrue(relogin_res["ok"])
        self.assertEqual(frappe.session.user, "pda_op_handover@example.com")

    def test_resolve_warehouse_barcode_exact_and_without_company_suffix_and_rejects_group(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import resolve_warehouse_barcode

        uid = frappe.generate_hash("", 5)
        company, group_wh, wh_a, wh_a_label, _, _ = self._ensure_pda_test_warehouses(
            f"res_{uid}"
        )

        exact = resolve_warehouse_barcode(wh_a, company=company)
        self.assertEqual(exact["name"], wh_a)
        self.assertEqual(exact["warehouse_name"], wh_a_label)
        self.assertEqual(exact["company"], company)
        self.assertEqual(exact["is_group"], 0)

        by_label = resolve_warehouse_barcode(wh_a_label, company=company)
        self.assertEqual(by_label["name"], wh_a)

        by_label_no_company = resolve_warehouse_barcode(wh_a_label)
        self.assertEqual(by_label_no_company["name"], wh_a)

        with self.assertRaises(frappe.ValidationError):
            resolve_warehouse_barcode(group_wh, company=company)

        with self.assertRaises(frappe.ValidationError):
            resolve_warehouse_barcode("NON-EXISTENT-WH-BARCODE")

    def _create_sap_test_warehouse(
        self,
        warehouse_name: str,
        company: str,
        parent_warehouse: str | None = None,
        is_group: int = 0,
        disabled: int = 0,
    ) -> str:
        doc = frappe.get_doc(
            {
                "doctype": "Warehouse",
                "warehouse_name": warehouse_name,
                "company": company,
                "parent_warehouse": parent_warehouse,
                "is_group": is_group,
                "disabled": disabled,
            }
        ).insert(ignore_permissions=True)
        return doc.name

    def _ensure_sap_depot_test_tree(self, uid: str) -> dict[str, str]:
        company = self._get_test_company()
        root_wh = frappe.db.get_value(
            "Warehouse",
            {"company": company, "is_group": 1, "parent_warehouse": ["in", ["", None]]},
            "name",
        ) or frappe.db.get_value(
            "Warehouse", {"company": company, "is_group": 1}, "name"
        )

        grp_110 = self._create_sap_test_warehouse(
            f"110 HAMMADDE {uid}", company, root_wh, is_group=1
        )
        grp_w1a = self._create_sap_test_warehouse(
            f"W1A {uid}", company, grp_110, is_group=1
        )
        wh_w1a = self._create_sap_test_warehouse(f"W1A-01-01-{uid}", company, grp_w1a)

        grp_w1f = self._create_sap_test_warehouse(
            f"W1F {uid}", company, grp_110, is_group=1
        )
        wh_w1f_active = self._create_sap_test_warehouse(
            f"W1F-01-01-{uid}", company, grp_w1f
        )
        wh_w1f_disabled = self._create_sap_test_warehouse(
            f"W1F-12-01-{uid}", company, grp_w1f, disabled=1
        )

        grp_170 = self._create_sap_test_warehouse(
            f"170 BİTMİŞ ÜRÜN {uid}", company, root_wh, is_group=1
        )
        wh_170_active = self._create_sap_test_warehouse(
            f"170-W1F-12-01-{uid}", company, grp_170
        )

        grp_1100 = self._create_sap_test_warehouse(
            f"1100 EXTRA {uid}", company, root_wh, is_group=1
        )
        wh_1100_leaf = self._create_sap_test_warehouse(
            f"B1A-01-01-{uid}", company, grp_1100
        )

        return {
            "company": company,
            "wh_w1a": wh_w1a,
            "wh_w1f_active": wh_w1f_active,
            "wh_w1f_disabled": wh_w1f_disabled,
            "wh_170_active": wh_170_active,
            "wh_1100_leaf": wh_1100_leaf,
        }

    def test_resolve_warehouse_barcode_sap_prefix_and_depot_ancestor_validation(self):
        from erpnextkta.kta_stock.services.pda_service import resolve_warehouse_barcode

        uid = frappe.generate_hash("", 5)
        tree = self._ensure_sap_depot_test_tree(uid)
        company = tree["company"]

        res_w1a = resolve_warehouse_barcode(f"110-W1A-01-01-{uid}", company=company)
        self.assertEqual(res_w1a["name"], tree["wh_w1a"])
        self.assertEqual(res_w1a["warehouse_name"], f"W1A-01-01-{uid}")

        res_w1a_norm = resolve_warehouse_barcode(
            f"  110-w1a-01-01-{uid}  ", company=company
        )
        self.assertEqual(res_w1a_norm["name"], tree["wh_w1a"])

        res_w1f = resolve_warehouse_barcode(f"110-W1F-01-01-{uid}", company=company)
        self.assertEqual(res_w1f["name"], tree["wh_w1f_active"])

        res_170 = resolve_warehouse_barcode(f"170-W1F-12-01-{uid}", company=company)
        self.assertEqual(res_170["name"], tree["wh_170_active"])

        with self.assertRaises(frappe.ValidationError) as ctx_disabled:
            resolve_warehouse_barcode(f"110-W1F-12-01-{uid}", company=company)
        self.assertIn(
            frappe._("Depo pasif durumda: {0}").format(tree["wh_w1f_disabled"]),
            str(ctx_disabled.exception),
        )

        with self.assertRaises(frappe.ValidationError) as ctx_wrong_depot:
            resolve_warehouse_barcode(f"170-W1F-01-01-{uid}", company=company)
        self.assertIn(
            frappe._("Depo barkodu bulunamadı: {0}").format(f"170-W1F-01-01-{uid}"),
            str(ctx_wrong_depot.exception),
        )

        with self.assertRaises(frappe.ValidationError) as ctx_boundary:
            resolve_warehouse_barcode(f"110-B1A-01-01-{uid}", company=company)
        self.assertIn(
            frappe._("Depo barkodu bulunamadı: {0}").format(f"110-B1A-01-01-{uid}"),
            str(ctx_boundary.exception),
        )

        with self.assertRaises(frappe.ValidationError) as ctx_unknown:
            resolve_warehouse_barcode(f"110-NON-EXISTENT-{uid}", company=company)
        self.assertIn(
            frappe._("Depo barkodu bulunamadı: {0}").format(f"110-NON-EXISTENT-{uid}"),
            str(ctx_unknown.exception),
        )

    def test_resolve_warehouse_barcode_sap_prefix_disambiguates_same_leaf_across_depots(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import resolve_warehouse_barcode

        uid = frappe.generate_hash("", 5)
        company1 = self._get_test_company()
        root1 = frappe.db.get_value(
            "Warehouse",
            {
                "company": company1,
                "is_group": 1,
                "parent_warehouse": ["in", ["", None]],
            },
            "name",
        ) or frappe.db.get_value(
            "Warehouse", {"company": company1, "is_group": 1}, "name"
        )
        grp_110 = self._create_sap_test_warehouse(
            f"110 HAMMADDE {uid}", company1, root1, is_group=1
        )
        wh_110_shared = self._create_sap_test_warehouse(
            f"SHARED-01-{uid}", company1, grp_110
        )

        company2 = f"_Test SAP Co2 {uid}"
        if not frappe.db.exists("Company", company2):
            frappe.get_doc(
                {
                    "doctype": "Company",
                    "company_name": company2,
                    "abbr": f"S{uid.upper()}",
                    "default_currency": "TRY",
                    "country": "Turkey",
                }
            ).insert(ignore_permissions=True)
        root2 = frappe.db.get_value(
            "Warehouse",
            {
                "company": company2,
                "is_group": 1,
                "parent_warehouse": ["in", ["", None]],
            },
            "name",
        ) or frappe.db.get_value(
            "Warehouse", {"company": company2, "is_group": 1}, "name"
        )
        grp_170 = self._create_sap_test_warehouse(
            f"170 BİTMİŞ ÜRÜN {uid}", company2, root2, is_group=1
        )
        wh_170_shared = self._create_sap_test_warehouse(
            f"SHARED-01-{uid}", company2, grp_170
        )

        res_110 = resolve_warehouse_barcode(f"110-SHARED-01-{uid}")
        self.assertEqual(res_110["name"], wh_110_shared)
        self.assertEqual(res_110["company"], company1)

        res_170 = resolve_warehouse_barcode(f"170-SHARED-01-{uid}")
        self.assertEqual(res_170["name"], wh_170_shared)
        self.assertEqual(res_170["company"], company2)

        with self.assertRaises(frappe.ValidationError) as ctx_bad_prefix:
            resolve_warehouse_barcode(f"999-SHARED-01-{uid}")
        self.assertIn(
            frappe._("Depo barkodu bulunamadı: {0}").format(f"999-SHARED-01-{uid}"),
            str(ctx_bad_prefix.exception),
        )

    def test_warehouse_has_prefix_ancestor_parent_chain_fallback_without_nestedset(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            _warehouse_has_prefix_ancestor,
        )

        uid = frappe.generate_hash("", 5)
        tree = self._ensure_sap_depot_test_tree(uid)
        wh_meta = frappe.db.get_value(
            "Warehouse",
            tree["wh_w1a"],
            ["name", "warehouse_name", "company", "parent_warehouse"],
            as_dict=True,
        )
        wh_meta.lft = 0
        wh_meta.rgt = 0

        self.assertTrue(_warehouse_has_prefix_ancestor(wh_meta, "110"))
        self.assertFalse(_warehouse_has_prefix_ancestor(wh_meta, "170"))
        self.assertFalse(_warehouse_has_prefix_ancestor(wh_meta, "11"))

    def test_pda_stock_lookup_and_material_transfer_support_sap_prefixed_shelf_barcodes(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            pda_material_transfer,
            pda_stock_lookup,
        )

        uid = frappe.generate_hash("", 5)
        tree = self._ensure_sap_depot_test_tree(uid)
        company = tree["company"]
        wh_w1a = tree["wh_w1a"]
        wh_w1f = tree["wh_w1f_active"]

        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-SAP-{uid}")
        std_batch = f"P{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(std_batch, item_code)
        self._receive_batch_stock(item_code, wh_w1a, std_batch, 25.0, company=company)
        lbl = self._create_box_label(item_code, std_batch, 25.0, wh_w1a)

        lookup_res = pda_stock_lookup(f"110-W1A-01-01-{uid}")
        self.assertEqual(lookup_res["kind"], "warehouse")
        self.assertEqual(lookup_res["warehouse"], wh_w1a)
        self.assertTrue(
            any(
                row["item_code"] == item_code and flt(row["actual_qty"]) == 25.0
                for row in lookup_res["items"]
            )
        )

        xfer_res = pda_material_transfer(
            item_code=item_code,
            batch_no=std_batch,
            source_warehouse=wh_w1a,
            target_warehouse_barcode=f"110-W1F-01-01-{uid}",
        )
        self.assertTrue(xfer_res["ok"])
        self.assertEqual(xfer_res["target_warehouse"], wh_w1f)
        self.assertEqual(
            get_batch_ledger_balances(item_code, std_batch),
            [{"warehouse": wh_w1f, "qty": 25.0}],
        )
        lbl.reload()
        self.assertEqual(lbl.target_warehouse, wh_w1f)

    def test_pda_scan_box_returns_balances_and_rejects_empty_batch(self):
        from erpnextkta.kta_stock.services.pda_service import pda_scan_box

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, _, _ = self._ensure_pda_test_warehouses(f"scan_{uid}")
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-SCAN-{uid}")
        lot_prefix = f"S{frappe.generate_hash('', 6).upper()}"
        full_batch = f"{lot_prefix}0001"
        empty_batch = f"{lot_prefix}0002"
        sut_code = f"SUT-{full_batch}"

        self._ensure_batch(full_batch, item_code, expiry_date="2028-01-15")
        self._ensure_batch(empty_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, full_batch, 45.0, company=company)
        lbl = self._create_box_label(
            item_code, full_batch, 45.0, wh_a, sut_barcode=sut_code
        )
        self._create_box_label(item_code, empty_batch, 10.0, wh_a)

        res_by_sut = pda_scan_box(sut_code)
        self.assertEqual(res_by_sut["item_code"], item_code)
        self.assertTrue(res_by_sut["item_name"])
        self.assertEqual(res_by_sut["stock_uom"], "Nos")
        self.assertEqual(res_by_sut["batch_no"], full_batch)
        self.assertTrue(res_by_sut["is_standard_batch"])
        self.assertEqual(res_by_sut["label_name"], str(lbl.name))
        self.assertEqual(res_by_sut["label_type"], "Depo Giriş Etiketi")
        self.assertEqual(res_by_sut["expiry_date"], "2028-01-15")
        self.assertEqual(flt(res_by_sut["total_qty"]), 45.0)
        self.assertEqual(res_by_sut["balances"], [{"warehouse": wh_a, "qty": 45.0}])

        res_by_batch = pda_scan_box(full_batch)
        self.assertEqual(res_by_batch["batch_no"], full_batch)
        self.assertEqual(res_by_batch["label_name"], str(lbl.name))
        self.assertEqual(res_by_batch["balances"], [{"warehouse": wh_a, "qty": 45.0}])

        with self.assertRaises(frappe.ValidationError):
            pda_scan_box(empty_batch)

    def test_pda_package_split_prints_targets_once_and_reprints_remaining_source_selectively(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import pda_package_split

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, _, _ = self._ensure_pda_test_warehouses(f"split_{uid}")
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-SPLIT-{uid}")
        self._ensure_test_pda_operator(
            email="pda_op_split@example.com",
            first_name="_Test PDA Split Op",
            department="AMBAR - KTA",
            pin="1122",
        )
        frappe.set_user("pda_op_split@example.com")

        lot_prefix = f"P{frappe.generate_hash('', 6).upper()}"
        src_batch = f"{lot_prefix}0001"
        self._ensure_batch(src_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, src_batch, 100.0, company=company)
        src_lbl = self._create_box_label(item_code, src_batch, 100.0, wh_a)

        mock_printer = MagicMock()
        enqueue_calls = []
        from erpnextkta.kta_stock.label_manager import (
            enqueue_print_labels_by_names as real_enqueue,
        )

        def _spy_enqueue(label_names, user=None, **kwargs):
            enqueue_calls.append((list(label_names), user))
            return real_enqueue(label_names, user=user, **kwargs)

        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service.enqueue_print_labels_by_names",
                side_effect=_spy_enqueue,
            ),
        ):
            # 1) Partial split [30] with reprint_source_label=1 -> remaining 70 reprints source label ONCE, never targets
            res1 = pda_package_split(
                item_code=item_code,
                source_warehouse=wh_a,
                source_batch=src_batch,
                split_qtys=[30],
                reprint_source_label=1,
            )

        self.assertTrue(res1["ok"])
        self.assertEqual(flt(res1["remaining_qty"]), 70.0)
        self.assertTrue(res1["source_label_reprinted"])
        self.assertEqual(res1["queued_reprint_count"], 1)
        self.assertEqual(len(enqueue_calls), 1)
        self.assertEqual(
            enqueue_calls[0], ([str(src_lbl.name)], "pda_op_split@example.com")
        )
        se1 = frappe.get_doc("Stock Entry", res1["stock_entry"])
        self.assertEqual(se1.stock_entry_type, "Package Split")
        self.assertEqual(se1.owner, "pda_op_split@example.com")
        # Target batch printed via on_submit + source label reprinted via enqueue = 2 send_batch calls
        self.assertEqual(mock_printer.send_batch.call_count, 2)

        # 2) Partial split [20] with reprint_source_label=0 -> 0 calls to enqueue_print_labels_by_names
        enqueue_calls.clear()
        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service.enqueue_print_labels_by_names",
                side_effect=_spy_enqueue,
            ),
        ):
            res2 = pda_package_split(
                item_code=item_code,
                source_warehouse=wh_a,
                source_batch=src_batch,
                split_qtys=[20],
                reprint_source_label=0,
            )

        self.assertEqual(flt(res2["remaining_qty"]), 50.0)
        self.assertFalse(res2["source_label_reprinted"])
        self.assertEqual(res2["queued_reprint_count"], 0)
        self.assertEqual(len(enqueue_calls), 0)

        # 3) Full consumption of LEGACY batch [100] with reprint_source_label=1 -> remaining 0 => 0 calls
        legacy_batch = f"LEGACY-PDA-{frappe.generate_hash('', 5).upper()}"
        self._ensure_batch(legacy_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, legacy_batch, 100.0, company=company)
        self._create_box_label(item_code, legacy_batch, 100.0, wh_a)
        enqueue_calls.clear()

        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service.enqueue_print_labels_by_names",
                side_effect=_spy_enqueue,
            ),
        ):
            res3 = pda_package_split(
                item_code=item_code,
                source_warehouse=wh_a,
                source_batch=legacy_batch,
                split_qtys=[100],
                reprint_source_label=1,
            )

        self.assertEqual(flt(res3["remaining_qty"]), 0.0)
        self.assertFalse(res3["source_label_reprinted"])
        self.assertEqual(res3["queued_reprint_count"], 0)
        self.assertEqual(len(enqueue_calls), 0)

    def test_pda_package_split_rejects_noop_single_full_qty_on_standard_batch(self):
        from erpnextkta.kta_stock.services.pda_service import pda_package_split

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, _, _ = self._ensure_pda_test_warehouses(f"noop_{uid}")
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-NOOP-{uid}")
        std_batch = f"N{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(std_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, std_batch, 50.0, company=company)

        with self.assertRaises(frappe.ValidationError):
            pda_package_split(
                item_code=item_code,
                source_warehouse=wh_a,
                source_batch=std_batch,
                split_qtys=[50.0],
            )

    def test_pda_material_transfer_moves_full_box_syncs_label_and_records_session_owner(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import pda_material_transfer

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, wh_b, wh_b_label = self._ensure_pda_test_warehouses(
            f"xfer_{uid}"
        )
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-XFER-{uid}")
        emp_name = self._ensure_test_pda_operator(
            email="pda_op_xfer@example.com",
            first_name="_Test PDA Xfer Op",
            department="Sevk",
            pin="3344",
        )
        device_token = issue_pda_device_token("pda-xfer-device")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")
        verify_pda_pin(emp_name, "3344")
        self.assertEqual(frappe.session.user, "pda_op_xfer@example.com")

        std_batch = f"X{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(std_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, std_batch, 80.0, company=company)
        lbl = self._create_box_label(item_code, std_batch, 80.0, wh_a)

        res = pda_material_transfer(
            item_code=item_code,
            batch_no=std_batch,
            source_warehouse=wh_a,
            target_warehouse_barcode=wh_b_label,
        )

        self.assertTrue(res["ok"])
        self.assertEqual(res["owner"], "pda_op_xfer@example.com")
        self.assertEqual(flt(res["qty"]), 80.0)
        self.assertEqual(res["source_warehouse"], wh_a)
        self.assertEqual(res["target_warehouse"], wh_b)

        se = frappe.get_doc("Stock Entry", res["stock_entry"])
        self.assertEqual(se.docstatus, 1)
        self.assertEqual(se.stock_entry_type, "Material Transfer")
        self.assertEqual(se.owner, "pda_op_xfer@example.com")

        self.assertEqual(
            get_batch_ledger_balances(item_code, std_batch),
            [{"warehouse": wh_b, "qty": 80.0}],
        )
        lbl.reload()
        self.assertEqual(lbl.target_warehouse, wh_b)
        self.assertEqual(flt(lbl.qty), 80.0)

    def test_pda_material_transfer_rejects_partial_qty_same_wh_and_draft_reco_lock(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import pda_material_transfer

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, wh_a_label, wh_b, wh_b_label = (
            self._ensure_pda_test_warehouses(f"xferrej_{uid}")
        )
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-XFER-REJ-{uid}")
        self._ensure_test_pda_operator(
            email="pda_op_xfer_rej@example.com",
            first_name="_Test PDA Xfer Rej",
            department="AMBAR - KTA",
            pin="5566",
            roles=[PDA_ROLE_STOCK_USER],
        )
        frappe.set_user("pda_op_xfer_rej@example.com")

        std_batch = f"R{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(std_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, std_batch, 60.0, company=company)
        sle_before = frappe.db.count("Stock Ledger Entry", {"item_code": item_code})

        with self.assertRaises(frappe.ValidationError):
            pda_material_transfer(
                item_code=item_code,
                batch_no=std_batch,
                source_warehouse=wh_a,
                target_warehouse_barcode=wh_b_label,
                qty=25.0,
            )

        with self.assertRaises(frappe.ValidationError):
            pda_material_transfer(
                item_code=item_code,
                batch_no=std_batch,
                source_warehouse=wh_a,
                target_warehouse_barcode=wh_a_label,
            )

        reco_name = None
        try:
            reco = frappe.get_doc(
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
                            "batch_no": std_batch,
                            "qty": 1.0,
                            "valuation_rate": 10.0,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            reco_name = reco.name

            with self.assertRaises(frappe.ValidationError):
                pda_material_transfer(
                    item_code=item_code,
                    batch_no=std_batch,
                    source_warehouse=wh_a,
                    target_warehouse_barcode=wh_b_label,
                )
        finally:
            if reco_name and frappe.db.exists("Stock Reconciliation", reco_name):
                frappe.set_user("Administrator")
                frappe.delete_doc(
                    "Stock Reconciliation", reco_name, force=1, ignore_permissions=True
                )

        self.assertEqual(
            frappe.db.count("Stock Ledger Entry", {"item_code": item_code}), sle_before
        )

    def test_pda_material_transfer_batch_moves_multiple_items_and_sources_in_single_stock_entry(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import pda_material_transfer

        uid = frappe.generate_hash("", 5)
        company, _, wh_src_1, _, wh_src_2, _ = self._ensure_pda_test_warehouses(
            f"bxfer_s_{uid}"
        )
        _, _, wh_target, wh_target_label, _, _ = self._ensure_pda_test_warehouses(
            f"bxfer_t_{uid}"
        )
        item_1 = self._ensure_pda_batch_item(f"_TEST-PDA-BXFER-1-{uid}")
        item_2 = self._ensure_pda_batch_item(f"_TEST-PDA-BXFER-2-{uid}")

        emp_name = self._ensure_test_pda_operator(
            email=f"pda_op_bxfer_{uid}@example.com",
            first_name=f"_Test PDA BXfer {uid}",
            department="Sevk",
            pin="4455",
        )
        device_token = issue_pda_device_token(f"pda-bxfer-device-{uid}")
        self._set_request_with_cookie(token=device_token)
        frappe.set_user("Guest")
        verify_pda_pin(emp_name, "4455")
        session_user = frappe.session.user
        self.assertEqual(session_user, f"pda_op_bxfer_{uid}@example.com")

        batch_1 = f"B1{frappe.generate_hash('', 5).upper()}0001"
        batch_2 = f"B2{frappe.generate_hash('', 5).upper()}0002"
        batch_3 = f"B3{frappe.generate_hash('', 5).upper()}0003"
        self._ensure_batch(batch_1, item_1)
        self._ensure_batch(batch_2, item_1)
        self._ensure_batch(batch_3, item_2)

        self._receive_batch_stock(item_1, wh_src_1, batch_1, 40.0, company=company)
        self._receive_batch_stock(item_1, wh_src_2, batch_2, 25.0, company=company)
        self._receive_batch_stock(item_2, wh_src_1, batch_3, 15.0, company=company)

        lbl_1 = self._create_box_label(item_1, batch_1, 40.0, wh_src_1)
        lbl_2 = self._create_box_label(item_1, batch_2, 25.0, wh_src_2)
        lbl_3 = self._create_box_label(item_2, batch_3, 15.0, wh_src_1)

        boxes_payload = json.dumps(
            [
                {
                    "item_code": item_1,
                    "batch_no": batch_1,
                    "source_warehouse": wh_src_1,
                },
                {
                    "item_code": item_1,
                    "batch_no": batch_2,
                    "source_warehouse": wh_src_2,
                    "qty": 25.0,
                },
                {"item_code": item_2, "batch_no": batch_3, "warehouse": wh_src_1},
            ]
        )
        res = pda_material_transfer(
            target_warehouse_barcode=wh_target_label,
            boxes=boxes_payload,
        )

        self.assertTrue(res["ok"])
        self.assertEqual(res["owner"], session_user)
        self.assertEqual(res["target_warehouse"], wh_target)
        self.assertEqual(res["transferred_count"], 3)
        self.assertEqual(flt(res["total_qty"]), 80.0)
        self.assertEqual(len(res["items"]), 3)

        se = frappe.get_doc("Stock Entry", res["stock_entry"])
        self.assertEqual(se.docstatus, 1)
        self.assertEqual(se.stock_entry_type, "Material Transfer")
        self.assertEqual(se.owner, session_user)
        self.assertEqual(len(se.items), 3)
        self.assertFalse(se.from_warehouse)
        self.assertEqual(se.to_warehouse, wh_target)

        self.assertEqual(
            get_batch_ledger_balances(item_1, batch_1),
            [{"warehouse": wh_target, "qty": 40.0}],
        )
        self.assertEqual(
            get_batch_ledger_balances(item_1, batch_2),
            [{"warehouse": wh_target, "qty": 25.0}],
        )
        self.assertEqual(
            get_batch_ledger_balances(item_2, batch_3),
            [{"warehouse": wh_target, "qty": 15.0}],
        )

        for lbl, expected_src, expected_qty in (
            (lbl_1, wh_src_1, 40.0),
            (lbl_2, wh_src_2, 25.0),
            (lbl_3, wh_src_1, 15.0),
        ):
            lbl.reload()
            self.assertEqual(lbl.source_warehouse, expected_src)
            self.assertEqual(lbl.target_warehouse, wh_target)
            self.assertEqual(flt(lbl.qty), expected_qty)

    def test_pda_material_transfer_batch_rejects_atomically_on_duplicate_same_wh_partial_or_locked_target(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import pda_material_transfer

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, wh_b, wh_b_label = self._ensure_pda_test_warehouses(
            f"bxfer_rej_{uid}"
        )
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-BXFER-REJ-{uid}")
        self._ensure_test_pda_operator(
            email=f"pda_op_bxfer_rej_{uid}@example.com",
            first_name=f"_Test PDA BXfer Rej {uid}",
            department="AMBAR - KTA",
            pin="6677",
            roles=[PDA_ROLE_STOCK_USER],
        )
        frappe.set_user(f"pda_op_bxfer_rej_{uid}@example.com")

        batch_1 = f"R1{frappe.generate_hash('', 5).upper()}0001"
        batch_2 = f"R2{frappe.generate_hash('', 5).upper()}0002"
        batch_3 = f"R3{frappe.generate_hash('', 5).upper()}0003"
        self._ensure_batch(batch_1, item_code)
        self._ensure_batch(batch_2, item_code)
        self._ensure_batch(batch_3, item_code)

        self._receive_batch_stock(item_code, wh_a, batch_1, 50.0, company=company)
        self._receive_batch_stock(item_code, wh_a, batch_2, 30.0, company=company)
        self._receive_batch_stock(item_code, wh_b, batch_3, 20.0, company=company)
        sle_before = frappe.db.count("Stock Ledger Entry", {"item_code": item_code})

        # 1. Duplicate (batch_no, source_warehouse)
        with self.assertRaises(frappe.ValidationError):
            pda_material_transfer(
                target_warehouse_barcode=wh_b_label,
                boxes=[
                    {
                        "item_code": item_code,
                        "batch_no": batch_1,
                        "source_warehouse": wh_a,
                    },
                    {
                        "item_code": item_code,
                        "batch_no": batch_1,
                        "source_warehouse": wh_a,
                    },
                ],
            )

        # 2. Empty boxes list
        with self.assertRaises(frappe.ValidationError):
            pda_material_transfer(
                target_warehouse_barcode=wh_b_label,
                boxes=[],
            )

        # 3. 2nd box already in target warehouse -> 1st box untouched
        with self.assertRaises(frappe.ValidationError):
            pda_material_transfer(
                target_warehouse_barcode=wh_b_label,
                boxes=[
                    {
                        "item_code": item_code,
                        "batch_no": batch_1,
                        "source_warehouse": wh_a,
                    },
                    {
                        "item_code": item_code,
                        "batch_no": batch_3,
                        "source_warehouse": wh_b,
                    },
                ],
            )

        # 4. 2nd box has partial qty -> 1st box untouched
        with self.assertRaises(frappe.ValidationError):
            pda_material_transfer(
                target_warehouse_barcode=wh_b_label,
                boxes=[
                    {
                        "item_code": item_code,
                        "batch_no": batch_1,
                        "source_warehouse": wh_a,
                    },
                    {
                        "item_code": item_code,
                        "batch_no": batch_2,
                        "source_warehouse": wh_a,
                        "qty": 10.0,
                    },
                ],
            )

        # 5. Draft Stock Reconciliation lock on target warehouse
        reco_name = None
        try:
            reco = frappe.get_doc(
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
                            "batch_no": batch_1,
                            "qty": 1.0,
                            "valuation_rate": 10.0,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            reco_name = reco.name

            with self.assertRaises(frappe.ValidationError):
                pda_material_transfer(
                    target_warehouse_barcode=wh_b_label,
                    boxes=[
                        {
                            "item_code": item_code,
                            "batch_no": batch_1,
                            "source_warehouse": wh_a,
                        },
                        {
                            "item_code": item_code,
                            "batch_no": batch_2,
                            "source_warehouse": wh_a,
                        },
                    ],
                )
        finally:
            if reco_name and frappe.db.exists("Stock Reconciliation", reco_name):
                frappe.set_user("Administrator")
                frappe.delete_doc(
                    "Stock Reconciliation", reco_name, force=1, ignore_permissions=True
                )

        self.assertEqual(
            frappe.db.count("Stock Ledger Entry", {"item_code": item_code}), sle_before
        )
        self.assertEqual(
            get_batch_ledger_balances(item_code, batch_1),
            [{"warehouse": wh_a, "qty": 50.0}],
        )

    def test_pda_stock_lookup_resolves_batch_warehouse_and_item(self):
        from erpnextkta.kta_stock.services.pda_service import pda_stock_lookup

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, wh_a_label, _, _ = self._ensure_pda_test_warehouses(
            f"lkp_{uid}"
        )
        item_barcode = f"EAN-{frappe.generate_hash('', 6).upper()}"
        item_code = self._ensure_pda_batch_item(
            f"_TEST-PDA-LOOKUP-{uid}", barcode=item_barcode
        )
        std_batch = f"L{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(std_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, std_batch, 33.0, company=company)
        self._create_box_label(item_code, std_batch, 33.0, wh_a)

        res_batch = pda_stock_lookup(std_batch)
        self.assertEqual(res_batch["kind"], "batch")
        self.assertEqual(res_batch["item_code"], item_code)
        self.assertEqual(res_batch["batch_no"], std_batch)
        self.assertEqual(flt(res_batch["total_qty"]), 33.0)
        self.assertEqual(res_batch["balances"], [{"warehouse": wh_a, "qty": 33.0}])

        res_wh = pda_stock_lookup(wh_a_label)
        self.assertEqual(res_wh["kind"], "warehouse")
        self.assertEqual(res_wh["warehouse"], wh_a)
        self.assertTrue(
            any(
                row["item_code"] == item_code and flt(row["actual_qty"]) == 33.0
                for row in res_wh["items"]
            )
        )

        res_item = pda_stock_lookup(item_barcode)
        self.assertEqual(res_item["kind"], "item")
        self.assertEqual(res_item["item_code"], item_code)
        self.assertEqual(flt(res_item["total_qty"]), 33.0)
        self.assertTrue(
            any(
                b["batch_no"] == std_batch and flt(b["qty"]) == 33.0
                for b in res_item["batches"]
            )
        )

        with self.assertRaises(frappe.ValidationError):
            pda_stock_lookup("UNKNOWN-BARCODE-XYZ")

    def test_pda_package_merge_validates_duplicates_items_qi_lock_and_prints_once(self):
        from erpnextkta.kta_stock.services.pda_service import (
            pda_package_merge,
            pda_scan_box,
        )

        uid = frappe.generate_hash("", 5).upper()
        company, _, wh_a, _, wh_b, wh_b_label = self._ensure_pda_test_warehouses(
            f"mrg_{uid}"
        )
        item_a = self._ensure_pda_batch_item(f"_TEST-PDA-MRG-A-{uid}")
        item_b = self._ensure_pda_batch_item(f"_TEST-PDA-MRG-B-{uid}")

        pure_user = f"pda_mrg_pure_{uid.lower()}@example.com"
        self._ensure_test_pda_operator(
            email=pure_user,
            first_name=f"_Test PDA Merge Pure {uid}",
            department=f"_Test Merge Dept {uid}",
            pin="1478",
            roles=[PDA_ROLE_STOCK_USER],
            user_type="Website User",
        )
        office_user = f"pda_mrg_office_{uid.lower()}@example.com"
        self._ensure_test_pda_operator(
            email=office_user,
            first_name=f"_Test PDA Merge Office {uid}",
            department="AMBAR - KTA",
            pin="2580",
            roles=["Stock User"],
        )

        lot_a = f"M{frappe.generate_hash('', 6).upper()}"
        b1 = f"{lot_a}0001"
        b2 = f"{lot_a}0002"
        other_item_batch = f"O{frappe.generate_hash('', 6).upper()}0001"

        self._ensure_batch(b1, item_a, expiry_date="2028-10-01")
        self._ensure_batch(b2, item_a, expiry_date="2028-04-01")
        self._ensure_batch(other_item_batch, item_b)

        self._receive_batch_stock(item_a, wh_a, b1, 40.0, company=company)
        self._receive_batch_stock(item_a, wh_a, b2, 60.0, company=company)
        self._receive_batch_stock(item_b, wh_a, other_item_batch, 20.0, company=company)
        lbl1 = self._create_box_label(item_a, b1, 40.0, wh_a)
        lbl2 = self._create_box_label(item_a, b2, 60.0, wh_a)

        frappe.set_user(pure_user)
        scan1 = pda_scan_box(b1)
        self.assertEqual(scan1["base_lot"], lot_a)

        # 1) < 2 boxes
        with self.assertRaises(frappe.ValidationError):
            pda_package_merge([{"batch_no": b1, "warehouse": wh_a}])

        # 2) Duplicate (batch_no, warehouse)
        with self.assertRaises(frappe.ValidationError):
            pda_package_merge(
                [
                    {"batch_no": b1, "warehouse": wh_a},
                    {"batch_no": b1, "warehouse": wh_a},
                ]
            )

        # 3) Partial qty != available balance
        with self.assertRaises(frappe.ValidationError):
            pda_package_merge(
                [
                    {"batch_no": b1, "warehouse": wh_a, "qty": 15.0},
                    {"batch_no": b2, "warehouse": wh_a},
                ]
            )

        # 4) Different item_code batches
        with self.assertRaises(frappe.ValidationError):
            pda_package_merge(
                [
                    {"batch_no": b1, "warehouse": wh_a},
                    {"batch_no": other_item_batch, "warehouse": wh_a},
                ],
                allow_mixed_lots=1,
            )

        # 5) Unapproved Quality Inspection blocks merge on PR-linked QI-required item
        frappe.set_user("Administrator")
        qi_item = f"_TEST-PDA-MRG-QI-{uid}"
        self._ensure_pda_batch_item(qi_item)
        frappe.db.set_value("Item", qi_item, "inspection_required_before_purchase", 1)
        pr_name = f"MAT-PRE-MRG-{uid}"
        qi_lot = f"Q{frappe.generate_hash('', 6).upper()}"
        qb1 = f"{qi_lot}0001"
        qb2 = f"{qi_lot}0002"
        self._ensure_batch(
            qb1, qi_item, reference_doctype="Purchase Receipt", reference_name=pr_name
        )
        self._ensure_batch(
            qb2, qi_item, reference_doctype="Purchase Receipt", reference_name=pr_name
        )
        self._receive_batch_stock(qi_item, wh_a, qb1, 10.0, company=company)
        self._receive_batch_stock(qi_item, wh_a, qb2, 10.0, company=company)
        frappe.set_user(pure_user)
        with self.assertRaises(frappe.ValidationError):
            pda_package_merge(
                [
                    {"batch_no": qb1, "warehouse": wh_a},
                    {"batch_no": qb2, "warehouse": wh_a},
                ]
            )

        # 6) Draft Stock Reconciliation lock blocks merge into locked target warehouse
        frappe.set_user("Administrator")
        reco_name = None
        try:
            reco = frappe.get_doc(
                {
                    "doctype": "Stock Reconciliation",
                    "company": company,
                    "purpose": "Stock Reconciliation",
                    "posting_date": nowdate(),
                    "posting_time": nowtime(),
                    "set_warehouse": wh_b,
                    "items": [
                        {
                            "item_code": item_a,
                            "warehouse": wh_b,
                            "batch_no": b1,
                            "qty": 1.0,
                            "valuation_rate": 10.0,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            reco_name = reco.name
            frappe.set_user(pure_user)
            with self.assertRaises(frappe.ValidationError):
                pda_package_merge(
                    [
                        {"batch_no": b1, "warehouse": wh_a},
                        {"batch_no": b2, "warehouse": wh_a},
                    ],
                    target_warehouse_barcode=wh_b_label,
                )
        finally:
            if reco_name and frappe.db.exists("Stock Reconciliation", reco_name):
                frappe.set_user("Administrator")
                frappe.delete_doc(
                    "Stock Reconciliation", reco_name, force=1, ignore_permissions=True
                )

        # 7) Office Stock User is rejected with PermissionError
        frappe.set_user(office_user)
        with self.assertRaises(frappe.PermissionError):
            pda_package_merge(
                [
                    {"batch_no": b1, "warehouse": wh_a},
                    {"batch_no": b2, "warehouse": wh_a},
                ]
            )

        # 8) Pure Website User merges cleanly into wh_b, prints ONCE, deletes source labels
        frappe.set_user(pure_user)
        mock_printer = MagicMock()
        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=mock_printer,
        ):
            res = pda_package_merge(
                source_boxes=[
                    {"batch_no": b1, "warehouse": wh_a},
                    {"batch_no": b2, "warehouse": wh_a},
                ],
                target_warehouse_barcode=wh_b_label,
                allow_mixed_lots=0,
            )

        self.assertTrue(res["ok"])
        self.assertEqual(res["owner"], pure_user)
        self.assertEqual(res["target_warehouse"], wh_b)
        self.assertEqual(res["target_batch"], f"{lot_a}0003")
        self.assertEqual(flt(res["total_qty"]), 100.0)
        self.assertFalse(res["is_mixed_lot"])
        self.assertTrue(res["target_label_name"])
        self.assertEqual(mock_printer.send_batch.call_count, 1)
        self.assertEqual(
            frappe.db.get_value("Stock Entry", res["stock_entry"], "owner"), pure_user
        )
        self.assertFalse(frappe.db.exists("KTA Stock Label", lbl1.name))
        self.assertFalse(frappe.db.exists("KTA Stock Label", lbl2.name))

    def test_box_label_name_fallback_rejects_numeric_prefix_alphanumeric_barcodes(self):
        from erpnextkta.kta_stock.services.pda_service import (
            pda_scan_box,
            pda_stock_lookup,
        )

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, _, _ = self._ensure_pda_test_warehouses(f"lblcast_{uid}")
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-LBLCAST-{uid}")
        std_batch = f"C{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(std_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, std_batch, 25.0, company=company)
        lbl = self._create_box_label(item_code, std_batch, 25.0, wh_a)

        label_id = str(lbl.name)
        self.assertTrue(label_id.isascii() and label_id.isdigit())

        prefixed_barcode = f"{label_id}-W1F-01-01"
        with self.assertRaises(frappe.ValidationError):
            pda_stock_lookup(prefixed_barcode)
        with self.assertRaises(frappe.ValidationError):
            pda_scan_box(prefixed_barcode)

        scan_res = pda_scan_box(label_id)
        self.assertEqual(scan_res["label_name"], label_id)
        self.assertEqual(scan_res["batch_no"], std_batch)

        lookup_res = pda_stock_lookup(label_id)
        self.assertEqual(lookup_res["kind"], "batch")
        self.assertEqual(lookup_res["label_name"], label_id)
        self.assertEqual(lookup_res["batch_no"], std_batch)

    def test_pda_lookup_scan_and_transfer_resolve_work_order_label_where_sut_barcode_is_box_batch(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            pda_material_transfer,
            pda_scan_box,
            pda_stock_lookup,
        )

        uid = frappe.generate_hash("", 5)
        company, _, wh_a, _, wh_b, wh_b_label = self._ensure_pda_test_warehouses(
            f"wo_lbl_{uid}"
        )
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-WO-LBL-{uid}")

        # 1) İş Emri Etiketi: label.batch = 7-char base_lot (0 stock), label.sut_barcode = 11-char box_batch (200 in wh_a)
        base_lot = f"W{frappe.generate_hash('', 6).upper()}"
        box_batch = f"{base_lot}0001"
        self._ensure_batch(base_lot, item_code)
        self._ensure_batch(box_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, box_batch, 200.0, company=company)
        lbl = self._create_box_label(
            item_code,
            base_lot,
            200.0,
            wh_a,
            label_type="İş Emri Etiketi",
            sut_barcode=box_batch,
        )

        lookup_res = pda_stock_lookup(box_batch)
        self.assertEqual(lookup_res["kind"], "batch")
        self.assertEqual(lookup_res["batch_no"], box_batch)
        self.assertEqual(lookup_res["base_lot"], base_lot)
        self.assertEqual(flt(lookup_res["total_qty"]), 200.0)
        self.assertEqual(lookup_res["balances"], [{"warehouse": wh_a, "qty": 200.0}])
        self.assertEqual(lookup_res["label_name"], str(lbl.name))

        scan_by_sut = pda_scan_box(box_batch)
        self.assertEqual(scan_by_sut["batch_no"], box_batch)
        self.assertEqual(flt(scan_by_sut["total_qty"]), 200.0)
        self.assertEqual(scan_by_sut["balances"], [{"warehouse": wh_a, "qty": 200.0}])
        self.assertEqual(scan_by_sut["label_name"], str(lbl.name))

        scan_by_name = pda_scan_box(str(lbl.name))
        self.assertEqual(scan_by_name["batch_no"], box_batch)
        self.assertEqual(flt(scan_by_name["total_qty"]), 200.0)
        self.assertEqual(scan_by_name["balances"], [{"warehouse": wh_a, "qty": 200.0}])
        self.assertEqual(scan_by_name["label_name"], str(lbl.name))

        xfer_res = pda_material_transfer(
            item_code=item_code,
            batch_no=box_batch,
            source_warehouse=wh_a,
            target_warehouse_barcode=wh_b_label,
        )
        self.assertTrue(xfer_res["ok"])
        self.assertEqual(xfer_res["target_warehouse"], wh_b)
        lbl.reload()
        self.assertEqual(lbl.target_warehouse, wh_b)
        self.assertEqual(lbl.source_warehouse, wh_a)
        self.assertEqual(flt(lbl.qty), 200.0)

        # 2) Classic Depo Giriş Etiketi where sut_barcode is NOT a Batch still resolves to label.batch
        classic_batch = f"D{frappe.generate_hash('', 6).upper()}0001"
        classic_sut = f"SUT-{classic_batch}"
        self._ensure_batch(classic_batch, item_code)
        self._receive_batch_stock(item_code, wh_a, classic_batch, 50.0, company=company)
        classic_lbl = self._create_box_label(
            item_code,
            classic_batch,
            50.0,
            wh_a,
            label_type="Depo Giriş Etiketi",
            sut_barcode=classic_sut,
        )

        classic_lookup = pda_stock_lookup(classic_sut)
        self.assertEqual(classic_lookup["batch_no"], classic_batch)
        self.assertEqual(flt(classic_lookup["total_qty"]), 50.0)
        self.assertEqual(classic_lookup["label_name"], str(classic_lbl.name))

        classic_scan = pda_scan_box(classic_sut)
        self.assertEqual(classic_scan["batch_no"], classic_batch)
        self.assertEqual(flt(classic_scan["total_qty"]), 50.0)

    def test_pda_stock_lookup_expands_base_lot_into_active_child_boxes_and_rejects_zero_stock(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            pda_scan_box,
            pda_stock_lookup,
        )

        uid = frappe.generate_hash("", 5).upper()
        company, _, wh_a, _, wh_b, _ = self._ensure_pda_test_warehouses(f"lot_{uid}")
        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-BASELOT-{uid}")

        base_lot = f"B{frappe.generate_hash('', 6).upper()}"
        box1 = f"{base_lot}0001"
        box2 = f"{base_lot}0002"
        box3 = f"{base_lot}0003"

        self._ensure_batch(base_lot, item_code, disabled=1, expiry_date="2028-09-15")
        for box in (box1, box2, box3):
            self._ensure_batch(box, item_code, expiry_date="2028-09-15")

        self._receive_batch_stock(item_code, wh_a, box1, 120.0, company=company)
        self._receive_batch_stock(item_code, wh_b, box2, 80.0, company=company)
        self._receive_batch_stock(item_code, wh_a, box3, 50.0, company=company)
        self._issue_batch_stock(item_code, wh_a, box3, 50.0, company=company)

        lot_res = pda_stock_lookup(base_lot)
        self.assertEqual(lot_res["kind"], "batch")
        self.assertTrue(lot_res["is_base_lot"])
        self.assertFalse(lot_res["is_standard_batch"])
        self.assertEqual(lot_res["item_code"], item_code)
        self.assertEqual(lot_res["batch_no"], base_lot)
        self.assertEqual(lot_res["base_lot"], base_lot)
        self.assertEqual(lot_res["expiry_date"], "2028-09-15")
        self.assertEqual(flt(lot_res["total_qty"]), 200.0)
        self.assertEqual(
            lot_res["balances"],
            [
                {"warehouse": wh_a, "qty": 120.0, "box_count": 1},
                {"warehouse": wh_b, "qty": 80.0, "box_count": 1},
            ],
        )
        self.assertEqual(
            lot_res["child_boxes"],
            [
                {"batch_no": box1, "warehouse": wh_a, "qty": 120.0},
                {"batch_no": box2, "warehouse": wh_b, "qty": 80.0},
            ],
        )

        box1_res = pda_stock_lookup(box1)
        self.assertFalse(box1_res["is_base_lot"])
        self.assertEqual(box1_res["child_boxes"], [])

        with self.assertRaises(frappe.ValidationError):
            pda_stock_lookup(box3)

        empty_lot = f"E{frappe.generate_hash('', 6).upper()}"
        empty_box = f"{empty_lot}0001"
        self._ensure_batch(empty_lot, item_code, disabled=1)
        self._ensure_batch(empty_box, item_code)
        self._receive_batch_stock(item_code, wh_a, empty_box, 25.0, company=company)
        self._issue_batch_stock(item_code, wh_a, empty_box, 25.0, company=company)

        with self.assertRaises(frappe.ValidationError):
            pda_stock_lookup(empty_lot)

        with self.assertRaises(frappe.ValidationError):
            pda_scan_box(base_lot)

    def test_pda_stock_lookup_sorts_raw_material_before_production_and_natural_ascending(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import pda_stock_lookup

        uid = frappe.generate_hash("", 5).upper()
        company = self._get_test_company()
        root_wh = frappe.db.get_value(
            "Warehouse",
            {"company": company, "is_group": 1, "parent_warehouse": ["in", ["", None]]},
            "name",
        ) or frappe.db.get_value(
            "Warehouse", {"company": company, "is_group": 1}, "name"
        )

        grp_170 = self._create_sap_test_warehouse(
            f"170 BİTMİŞ ÜRÜN {uid}", company, root_wh, is_group=1
        )
        grp_150 = self._create_sap_test_warehouse(
            f"150 ÜRETİM {uid}", company, root_wh, is_group=1
        )
        grp_110 = self._create_sap_test_warehouse(
            f"110 HAMMADDE {uid}", company, root_wh, is_group=1
        )

        wh_170 = self._create_sap_test_warehouse(
            f"170-W1F-12-01-{uid}", company, grp_170
        )
        wh_1510 = self._create_sap_test_warehouse(f"1510 AKIS {uid}", company, grp_150)
        wh_1502 = self._create_sap_test_warehouse(f"1502 JK {uid}", company, grp_150)
        wh_1501 = self._create_sap_test_warehouse(
            f"1501 KESMELER {uid}", company, grp_150
        )
        wh_w1a_10 = self._create_sap_test_warehouse(
            f"W1A-10-01-{uid}", company, grp_110
        )
        wh_w1a_02 = self._create_sap_test_warehouse(
            f"W1A-02-01-{uid}", company, grp_110
        )

        item_code = self._ensure_pda_batch_item(f"_TEST-PDA-SORT-{uid}")
        base_lot = f"S{frappe.generate_hash('', 6).upper()}"
        self._ensure_batch(base_lot, item_code, disabled=1)

        stock_plan = [
            (wh_170, f"{base_lot}0006", 500.0),
            (wh_1510, f"{base_lot}0005", 400.0),
            (wh_1502, f"{base_lot}0004", 300.0),
            (wh_1501, f"{base_lot}0003", 200.0),
            (wh_w1a_10, f"{base_lot}0002", 100.0),
            (wh_w1a_02, f"{base_lot}0001", 50.0),
        ]
        for wh, box_batch, qty in stock_plan:
            self._ensure_batch(box_batch, item_code)
            self._receive_batch_stock(item_code, wh, box_batch, qty, company=company)

        expected_wh_order = [
            wh_w1a_02,
            wh_w1a_10,
            wh_1501,
            wh_1502,
            wh_1510,
            wh_170,
        ]

        item_res = pda_stock_lookup(item_code)
        self.assertEqual(item_res["kind"], "item")
        self.assertEqual(
            [row["warehouse"] for row in item_res["warehouses"]], expected_wh_order
        )
        self.assertEqual(
            [row["warehouse"] for row in item_res["batches"]], expected_wh_order
        )

        lot_res = pda_stock_lookup(base_lot)
        self.assertEqual(lot_res["kind"], "batch")
        self.assertTrue(lot_res["is_base_lot"])
        self.assertEqual(
            [row["warehouse"] for row in lot_res["balances"]], expected_wh_order
        )
        self.assertEqual(
            [row["warehouse"] for row in lot_res["child_boxes"]], expected_wh_order
        )

        # Single batch across multiple depots sorts balances by depot rank + natural order
        multi_wh_box = f"M{frappe.generate_hash('', 6).upper()}0001"
        self._ensure_batch(multi_wh_box, item_code)
        self._receive_batch_stock(
            item_code, wh_170, multi_wh_box, 90.0, company=company
        )
        self._receive_batch_stock(
            item_code, wh_w1a_02, multi_wh_box, 10.0, company=company
        )
        single_box_res = pda_stock_lookup(multi_wh_box)
        self.assertEqual(
            [row["warehouse"] for row in single_box_res["balances"]],
            [wh_w1a_02, wh_170],
        )

        # Warehouse/shelf lookup sorts items naturally by item_code ascending
        item_10 = self._ensure_pda_batch_item(f"_TEST-SORT-{uid}-10")
        item_2 = self._ensure_pda_batch_item(f"_TEST-SORT-{uid}-2")
        item_1 = self._ensure_pda_batch_item(f"_TEST-SORT-{uid}-1")
        for idx, (code_i, qty_i) in enumerate(
            ((item_10, 80.0), (item_2, 40.0), (item_1, 15.0)), start=1
        ):
            batch_i = f"W{frappe.generate_hash('', 6).upper()}000{idx}"
            self._ensure_batch(batch_i, code_i)
            self._receive_batch_stock(
                code_i, wh_w1a_02, batch_i, qty_i, company=company
            )

        wh_res = pda_stock_lookup(wh_w1a_02)
        self.assertEqual(wh_res["kind"], "warehouse")
        self.assertEqual(
            [row["item_code"] for row in wh_res["items"]],
            [item_code, item_1, item_2, item_10],
        )

    def test_pda_list_printable_boxes_resolves_warehouse_sap_shelf_item_batch_and_base_lot(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            pda_list_printable_boxes,
            pda_save_printer_preferences,
        )

        uid = frappe.generate_hash("", 5).upper()
        sap_tree = self._ensure_sap_depot_test_tree(uid)
        company = sap_tree["company"]
        wh_w1a = sap_tree["wh_w1a"]
        wh_w1f = sap_tree["wh_w1f_active"]
        grp_110 = frappe.db.get_value(
            "Warehouse", {"company": company, "warehouse_name": f"110 HAMMADDE {uid}"}
        )

        pure_user = f"pda_reprint_list_pure_{uid.lower()}@example.com"
        self._ensure_test_pda_operator(
            email=pure_user,
            first_name=f"_Test Reprint Pure {uid}",
            department=f"_Test Reprint Dept {uid}",
            pin="2580",
            roles=[PDA_ROLE_STOCK_USER],
            user_type="Website User",
        )
        office_user = f"pda_reprint_list_off_{uid.lower()}@example.com"
        self._ensure_test_pda_operator(
            email=office_user,
            first_name=f"_Test Reprint Office {uid}",
            department="AMBAR - KTA",
            pin="3690",
            roles=["Stock User"],
        )

        item_barcode = f"EAN-RP-{uid}"
        non_batch_barcode = f"EAN-NB-{uid}"
        item_batch = self._ensure_pda_batch_item(
            f"_TEST-RP-BATCH-{uid}", barcode=item_barcode
        )
        item_non_batch = self._ensure_pda_non_batch_item(
            f"_TEST-RP-NB-{uid}", barcode=non_batch_barcode
        )

        classic_batch = f"D{frappe.generate_hash('', 6).upper()}0001"
        classic_sut = f"SUT-{classic_batch}"
        self._ensure_batch(classic_batch, item_batch, expiry_date="2028-05-10")
        self._receive_batch_stock(
            item_batch, wh_w1a, classic_batch, 45.0, company=company
        )
        classic_lbl = self._create_box_label(
            item_batch,
            classic_batch,
            45.0,
            wh_w1a,
            label_type="Depo Giriş Etiketi",
            sut_barcode=classic_sut,
        )

        wo_lot = f"W{frappe.generate_hash('', 6).upper()}"
        wo_box_1 = f"{wo_lot}0001"
        wo_box_2 = f"{wo_lot}0002"
        wo_box_zero = f"{wo_lot}0003"
        self._ensure_batch(wo_lot, item_batch, disabled=1, expiry_date="2028-09-01")
        for box in (wo_box_1, wo_box_2, wo_box_zero):
            self._ensure_batch(box, item_batch, expiry_date="2028-09-01")
        self._receive_batch_stock(item_batch, wh_w1a, wo_box_1, 120.0, company=company)
        self._receive_batch_stock(item_batch, wh_w1f, wo_box_2, 80.0, company=company)
        self._receive_batch_stock(
            item_batch, wh_w1a, wo_box_zero, 25.0, company=company
        )
        self._issue_batch_stock(item_batch, wh_w1a, wo_box_zero, 25.0, company=company)
        wo_lbl = self._create_box_label(
            item_batch,
            wo_lot,
            120.0,
            wh_w1a,
            label_type="İş Emri Etiketi",
            sut_barcode=wo_box_1,
        )

        direct_lot = f"L{frappe.generate_hash('', 6).upper()}"
        direct_child = f"{direct_lot}0001"
        self._ensure_batch(direct_lot, item_batch)
        self._ensure_batch(direct_child, item_batch)
        self._receive_batch_stock(item_batch, wh_w1a, direct_lot, 15.0, company=company)
        self._receive_batch_stock(
            item_batch, wh_w1a, direct_child, 25.0, company=company
        )
        direct_child_lbl = self._create_box_label(
            item_batch,
            direct_lot,
            25.0,
            wh_w1a,
            label_type="İş Emri Etiketi",
            sut_barcode=direct_child,
        )

        no_doc_lot = f"N{frappe.generate_hash('', 6).upper()}"
        no_doc_child = f"{no_doc_lot}0001"
        self._ensure_batch(no_doc_child, item_batch)
        self._receive_batch_stock(
            item_batch, wh_w1a, no_doc_child, 10.0, company=company
        )

        empty_lot = f"E{frappe.generate_hash('', 6).upper()}"
        empty_child = f"{empty_lot}0001"
        self._ensure_batch(empty_lot, item_batch, disabled=1)
        self._ensure_batch(empty_child, item_batch)
        self._receive_batch_stock(
            item_batch, wh_w1a, empty_child, 12.0, company=company
        )
        self._issue_batch_stock(item_batch, wh_w1a, empty_child, 12.0, company=company)

        self._receive_non_batch_stock(item_non_batch, wh_w1a, 33.0, company=company)

        frappe.set_user(pure_user)

        # 1) SAP-prefixed shelf barcode lists active batch boxes + non-batch items, excluding zeroed batches
        wh_res = pda_list_printable_boxes(f"110-W1A-01-01-{uid}")
        self.assertEqual(wh_res["scope"], "warehouse")
        self.assertEqual(wh_res["warehouse"], wh_w1a)
        self.assertFalse(wh_res["printer_configured"])
        self.assertIsNone(wh_res["printer_name"])
        wh_batches = [b["batch_no"] for b in wh_res["boxes"]]
        self.assertEqual(
            set(wh_batches),
            {classic_batch, wo_box_1, direct_lot, direct_child, no_doc_child},
        )
        self.assertNotIn(wo_box_zero, wh_batches)
        self.assertEqual(
            wh_res["non_batch_items"],
            [
                {
                    "item_code": item_non_batch,
                    "item_name": f"Test {item_non_batch}",
                    "stock_uom": "Nos",
                    "warehouse": wh_w1a,
                    "qty": 33.0,
                }
            ],
        )

        # Configure Zebra printer preference if DocType exists and verify summary fields
        if frappe.db.exists("DocType", "KTA Zebra Printers") and frappe.db.exists(
            "DocType", "KTA User Zebra Printers"
        ):
            frappe.set_user("Administrator")
            printer_doc = frappe.get_doc(
                {
                    "doctype": "KTA Zebra Printers",
                    "printer_name": f"ZEBRA-RP-{uid}",
                    "ip": "127.0.0.55",
                    "port": 9100,
                }
            ).insert(ignore_permissions=True)
            frappe.set_user(pure_user)
            pda_save_printer_preferences(printer=printer_doc.name)
            with_prt = pda_list_printable_boxes(f"110-W1A-01-01-{uid}")
            self.assertTrue(with_prt["printer_configured"])
            self.assertEqual(with_prt["printer_name"], printer_doc.name)

        # 2) Item barcode for batch-tracked item
        item_res = pda_list_printable_boxes(item_barcode)
        self.assertEqual(item_res["scope"], "item")
        self.assertEqual(item_res["item_code"], item_batch)
        self.assertEqual(item_res["non_batch_items"], [])
        self.assertIn(classic_batch, [b["batch_no"] for b in item_res["boxes"]])
        self.assertIn(wo_box_2, [b["batch_no"] for b in item_res["boxes"]])

        # 3) Non-batch item barcode returns empty boxes + positive warehouse balances in non_batch_items
        nb_item_res = pda_list_printable_boxes(non_batch_barcode)
        self.assertEqual(nb_item_res["scope"], "item")
        self.assertEqual(nb_item_res["item_code"], item_non_batch)
        self.assertEqual(nb_item_res["boxes"], [])
        self.assertEqual(
            nb_item_res["non_batch_items"],
            [
                {
                    "item_code": item_non_batch,
                    "item_name": f"Test {item_non_batch}",
                    "stock_uom": "Nos",
                    "warehouse": wh_w1a,
                    "qty": 33.0,
                }
            ],
        )

        # 4) Single classic batch by batch_no, sut_barcode, and numeric label name
        for scan_code in (classic_batch, classic_sut, str(classic_lbl.name)):
            res_classic = pda_list_printable_boxes(scan_code)
            self.assertEqual(res_classic["scope"], "batch")
            self.assertEqual(len(res_classic["boxes"]), 1)
            box = res_classic["boxes"][0]
            self.assertEqual(box["batch_no"], classic_batch)
            self.assertEqual(box["label_name"], str(classic_lbl.name))
            self.assertEqual(box["label_type"], "Depo Giriş Etiketi")
            self.assertEqual(box["expiry_date"], "2028-05-10")
            self.assertTrue(box["has_label_record"])

        # 5) Work Order label (sut_barcode == box_batch, batch == base_lot)
        for scan_code in (wo_box_1, str(wo_lbl.name)):
            res_wo = pda_list_printable_boxes(scan_code)
            self.assertEqual(res_wo["scope"], "batch")
            self.assertEqual(len(res_wo["boxes"]), 1)
            box = res_wo["boxes"][0]
            self.assertEqual(box["batch_no"], wo_box_1)
            self.assertEqual(box["base_lot"], wo_lot)
            self.assertEqual(box["label_name"], str(wo_lbl.name))
            self.assertEqual(box["label_type"], "İş Emri Etiketi")
            self.assertTrue(box["has_label_record"])

        # 6) 7-char base lot returns active child boxes only (1 labeled, 1 unlabeled, 1 zeroed omitted)
        lot_res = pda_list_printable_boxes(wo_lot)
        self.assertEqual(lot_res["scope"], "base_lot")
        self.assertEqual(lot_res["batch_no"], wo_lot)
        self.assertEqual(lot_res["item_code"], item_batch)
        lot_by_batch = {b["batch_no"]: b for b in lot_res["boxes"]}
        self.assertEqual(set(lot_by_batch.keys()), {wo_box_1, wo_box_2})
        self.assertTrue(lot_by_batch[wo_box_1]["has_label_record"])
        self.assertEqual(lot_by_batch[wo_box_1]["label_name"], str(wo_lbl.name))
        self.assertFalse(lot_by_batch[wo_box_2]["has_label_record"])
        self.assertIsNone(lot_by_batch[wo_box_2]["label_name"])

        # 7) 7-char base lot with direct balance must NOT steal a child box's Work Order label
        direct_res = pda_list_printable_boxes(direct_lot)
        self.assertEqual(direct_res["scope"], "base_lot")
        direct_by_batch = {b["batch_no"]: b for b in direct_res["boxes"]}
        self.assertFalse(direct_by_batch[direct_lot]["has_label_record"])
        self.assertIsNone(direct_by_batch[direct_lot]["label_name"])
        self.assertTrue(direct_by_batch[direct_child]["has_label_record"])
        self.assertEqual(
            direct_by_batch[direct_child]["label_name"], str(direct_child_lbl.name)
        )

        # 8) 7-char base lot without parent Batch doc resolves via child batches
        no_doc_res = pda_list_printable_boxes(no_doc_lot)
        self.assertEqual(no_doc_res["scope"], "base_lot")
        self.assertEqual([b["batch_no"] for b in no_doc_res["boxes"]], [no_doc_child])

        # 9) Validation rejections: disabled warehouse, group warehouse, zeroed batch/lot, unknown, empty
        for bad_code in (
            f"110-W1F-12-01-{uid}",
            grp_110,
            wo_box_zero,
            empty_lot,
            f"UNKNOWN-RP-{uid}",
            "   ",
        ):
            with self.assertRaises(frappe.ValidationError):
                pda_list_printable_boxes(bad_code)

        # 10) Unauthorized plain Stock User & Guest rejected
        frappe.set_user(office_user)
        with self.assertRaises(frappe.PermissionError):
            pda_list_printable_boxes(classic_batch)

        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            pda_list_printable_boxes(classic_batch)

    def test_pda_reprint_box_labels_supports_single_and_bulk_syncs_qty_creates_missing_and_guards_printer(
        self,
    ):
        from erpnextkta.kta_stock.services.pda_service import (
            _parse_reprint_boxes,
            pda_reprint_box_labels,
        )

        uid = frappe.generate_hash("", 5).upper()
        company, _, wh_a, _, wh_b, _ = self._ensure_pda_test_warehouses(f"rp_{uid}")
        item_1 = self._ensure_pda_batch_item(f"_TEST-RP-1-{uid}")
        item_2 = self._ensure_pda_batch_item(f"_TEST-RP-2-{uid}")

        pure_user = f"pda_reprint_pure_{uid.lower()}@example.com"
        self._ensure_test_pda_operator(
            email=pure_user,
            first_name=f"_Test Reprint Exec {uid}",
            department=f"_Test Reprint Exec Dept {uid}",
            pin="7531",
            roles=[PDA_ROLE_STOCK_USER],
            user_type="Website User",
        )
        office_user = f"pda_reprint_off_{uid.lower()}@example.com"
        self._ensure_test_pda_operator(
            email=office_user,
            first_name=f"_Test Reprint Off {uid}",
            department="AMBAR - KTA",
            pin="8642",
            roles=["Stock User"],
        )

        batch_existing = f"E{frappe.generate_hash('', 6).upper()}0001"
        batch_missing = f"M{frappe.generate_hash('', 6).upper()}0001"
        wo_lot = f"W{frappe.generate_hash('', 6).upper()}"
        batch_wo = f"{wo_lot}0001"
        batch_other = f"O{frappe.generate_hash('', 6).upper()}0001"
        batch_zero = f"Z{frappe.generate_hash('', 6).upper()}0001"

        for b in (batch_existing, batch_missing, wo_lot, batch_wo, batch_zero):
            self._ensure_batch(b, item_1)
        self._ensure_batch(batch_other, item_2)

        self._receive_batch_stock(item_1, wh_b, batch_existing, 75.0, company=company)
        self._receive_batch_stock(item_1, wh_a, batch_missing, 30.0, company=company)
        self._receive_batch_stock(item_1, wh_a, batch_wo, 20.0, company=company)
        self._receive_batch_stock(item_2, wh_a, batch_other, 15.0, company=company)
        self._receive_batch_stock(item_1, wh_a, batch_zero, 10.0, company=company)
        self._issue_batch_stock(item_1, wh_a, batch_zero, 10.0, company=company)

        lbl_existing = self._create_box_label(
            item_1,
            batch_existing,
            40.0,  # stale qty vs live 75.0
            wh_a,  # stale warehouse vs live wh_b
            label_type="Depo Giriş Etiketi",
        )
        frappe.db.set_value(
            "KTA Stock Label",
            lbl_existing.name,
            {
                "reference_doctype": "Purchase Receipt",
                "reference_name": f"MAT-PRE-ORIG-{uid}",
                "quality_ref": f"QI-ORIG-{uid}",
                "print_count": 2,
            },
        )
        lbl_wo = self._create_box_label(
            item_1,
            wo_lot,
            10.0,  # stale qty vs live 20.0
            wh_b,  # stale warehouse vs live wh_a
            label_type="İş Emri Etiketi",
            sut_barcode=batch_wo,
        )
        frappe.db.set_value(
            "KTA Stock Label",
            lbl_wo.name,
            {
                "reference_doctype": "Stock Entry",
                "reference_name": f"MAT-STE-WO-{uid}",
                "quality_ref": "ATLA 5/1",
                "print_count": 1,
            },
        )

        frappe.set_user(pure_user)

        # 1) Missing Zebra printer aborts BEFORE mutating or creating any KTA Stock Label / Stock Entry / Batch
        se_before = frappe.db.count("Stock Entry")
        batch_before = frappe.db.count("Batch")
        lbl_before = frappe.db.count("KTA Stock Label")
        with (
            patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=None,
            ),
            self.assertRaises(frappe.ValidationError),
        ):
            pda_reprint_box_labels(
                [
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_b,
                    },
                    {
                        "item_code": item_1,
                        "batch_no": batch_missing,
                        "warehouse": wh_a,
                    },
                ]
            )

        lbl_existing.reload()
        self.assertEqual(flt(lbl_existing.qty), 40.0)
        self.assertEqual(lbl_existing.target_warehouse, wh_a)
        self.assertEqual(cint(lbl_existing.print_count), 2)
        self.assertEqual(frappe.db.count("KTA Stock Label"), lbl_before)
        self.assertEqual(frappe.db.count("Stock Entry"), se_before)
        self.assertEqual(frappe.db.count("Batch"), batch_before)

        # 2) Single reprint syncs qty/warehouse, preserves reference_name/quality_ref, increments print_count, zero SE/Batch
        mock_printer = MagicMock()
        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=mock_printer,
        ):
            single_res = pda_reprint_box_labels(
                [
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_b,
                    }
                ]
            )

        self.assertTrue(single_res["ok"])
        self.assertEqual(single_res["queued_count"], 1)
        self.assertEqual(single_res["label_names"], [str(lbl_existing.name)])
        self.assertEqual(single_res["printed_by"], pure_user)
        self.assertEqual(mock_printer.send_batch.call_count, 1)

        lbl_existing.reload()
        self.assertEqual(flt(lbl_existing.qty), 75.0)
        self.assertEqual(lbl_existing.target_warehouse, wh_b)
        self.assertEqual(lbl_existing.reference_doctype, "Purchase Receipt")
        self.assertEqual(lbl_existing.reference_name, f"MAT-PRE-ORIG-{uid}")
        self.assertEqual(lbl_existing.quality_ref, f"QI-ORIG-{uid}")
        self.assertEqual(cint(lbl_existing.print_count), 3)
        self.assertEqual(frappe.db.count("Stock Entry"), se_before)
        self.assertEqual(frappe.db.count("Batch"), batch_before)

        # 3) Bulk reprint via JSON string: existing İş Emri Etiketi + missing label (auto-created), single batch print
        mock_printer.send_batch.reset_mock()
        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=mock_printer,
        ):
            bulk_res = pda_reprint_box_labels(
                json.dumps(
                    [
                        {
                            "item_code": item_1,
                            "batch_no": batch_wo,
                            "warehouse": wh_a,
                        },
                        {
                            "item_code": item_1,
                            "batch_no": batch_missing,
                            "warehouse": wh_a,
                        },
                    ]
                )
            )

        self.assertTrue(bulk_res["ok"])
        self.assertEqual(bulk_res["queued_count"], 2)
        self.assertEqual(len(bulk_res["label_names"]), 2)
        self.assertEqual(mock_printer.send_batch.call_count, 1)

        lbl_wo.reload()
        self.assertEqual(flt(lbl_wo.qty), 20.0)
        self.assertEqual(lbl_wo.target_warehouse, wh_a)
        self.assertEqual(lbl_wo.batch, wo_lot)
        self.assertEqual(lbl_wo.sut_barcode, batch_wo)
        self.assertEqual(lbl_wo.reference_name, f"MAT-STE-WO-{uid}")
        self.assertEqual(lbl_wo.quality_ref, "ATLA 5/1")
        self.assertEqual(cint(lbl_wo.print_count), 2)

        created_name = bulk_res["label_names"][1]
        created_lbl = frappe.get_doc("KTA Stock Label", created_name)
        self.assertEqual(created_lbl.item_code, item_1)
        self.assertEqual(created_lbl.batch, batch_missing)
        self.assertEqual(created_lbl.sut_barcode, batch_missing)
        self.assertEqual(flt(created_lbl.qty), 30.0)
        self.assertEqual(created_lbl.target_warehouse, wh_a)
        self.assertEqual(created_lbl.quality_ref, "ATLA 5/1")
        self.assertEqual(cint(created_lbl.print_count), 1)
        self.assertEqual(frappe.db.count("Stock Entry"), se_before)
        self.assertEqual(frappe.db.count("Batch"), batch_before)

        # 4) Validation errors (empty, invalid JSON, duplicates, item mismatch, zero stock) leave DB untouched
        with patch(
            "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
            return_value=mock_printer,
        ):
            mock_printer.send_batch.reset_mock()
            frappe.db.set_value(
                "KTA Stock Label", lbl_existing.name, "qty", 11.0, update_modified=False
            )

            large_boxes = [
                {"item_code": item_1, "batch_no": f"X{i:010d}", "warehouse": wh_a}
                for i in range(105)
            ]
            self.assertEqual(len(_parse_reprint_boxes(large_boxes)), 105)

            invalid_payloads = [
                [],
                "{bad-json",
                [{"item_code": item_1, "batch_no": "", "warehouse": wh_a}],
                [
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_b,
                    },
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_b,
                    },
                ],
                [
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_b,
                    },
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_a,
                    },
                ],
                [
                    {
                        "item_code": item_1,
                        "batch_no": batch_existing,
                        "warehouse": wh_b,
                    },
                    {
                        "item_code": item_1,
                        "batch_no": batch_other,
                        "warehouse": wh_a,
                    },
                ],
                [
                    {
                        "item_code": item_1,
                        "batch_no": batch_zero,
                        "warehouse": wh_a,
                    }
                ],
            ]
            for payload in invalid_payloads:
                with self.assertRaises(frappe.ValidationError):
                    pda_reprint_box_labels(payload)

            # Atomic validation kept lbl_existing at 11.0 and sent 0 prints
            lbl_existing.reload()
            self.assertEqual(flt(lbl_existing.qty), 11.0)
            self.assertEqual(mock_printer.send_batch.call_count, 0)

        # 5) Draft Stock Reconciliation lock does NOT block label reprint (no Stock Entry created)
        reco_name = None
        try:
            frappe.set_user("Administrator")
            reco = frappe.get_doc(
                {
                    "doctype": "Stock Reconciliation",
                    "company": company,
                    "purpose": "Stock Reconciliation",
                    "posting_date": nowdate(),
                    "posting_time": nowtime(),
                    "set_warehouse": wh_b,
                    "items": [
                        {
                            "item_code": item_1,
                            "warehouse": wh_b,
                            "batch_no": batch_existing,
                            "qty": 75.0,
                            "valuation_rate": 10.0,
                            "use_serial_batch_fields": 1,
                        }
                    ],
                }
            ).insert(ignore_permissions=True)
            reco_name = reco.name
            frappe.set_user(pure_user)
            with patch(
                "kta_system_utils.kta_zebra_utils.printer_manager.ZebraPrinterManager.get_printer_for_user",
                return_value=mock_printer,
            ):
                lock_res = pda_reprint_box_labels(
                    [
                        {
                            "item_code": item_1,
                            "batch_no": batch_existing,
                            "warehouse": wh_b,
                        }
                    ]
                )
            self.assertTrue(lock_res["ok"])
            self.assertEqual(frappe.db.count("Stock Entry"), se_before)
        finally:
            if reco_name and frappe.db.exists("Stock Reconciliation", reco_name):
                frappe.set_user("Administrator")
                frappe.delete_doc(
                    "Stock Reconciliation", reco_name, force=1, ignore_permissions=True
                )

        # 6) Unauthorized plain Stock User & Guest rejected
        frappe.set_user(office_user)
        with self.assertRaises(frappe.PermissionError):
            pda_reprint_box_labels(
                [{"item_code": item_1, "batch_no": batch_existing, "warehouse": wh_b}]
            )

        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            pda_reprint_box_labels(
                [{"item_code": item_1, "batch_no": batch_existing, "warehouse": wh_b}]
            )


class TestPdaTransferMultiWarehouseSplit(KTAUnitTestCase):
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

    def test_partition_transfer_rows_single_partial_and_reunited(self):
        """Single-warehouse and reunited multi-warehouse moves stay direct; partial moves split."""
        from erpnextkta.kta_stock.services.pda_service import (
            _partition_transfer_rows_for_multi_warehouse,
        )

        row_single = {
            "item_code": "ITEM-1",
            "batch_no": "A1234560001",
            "source_warehouse": "WH-A - KTA",
            "qty": 100.0,
            "other_warehouses": [],
        }
        row_partial = {
            "item_code": "ITEM-2",
            "batch_no": "06D77D70001",
            "source_warehouse": "W1C-23-02 - KTA",
            "qty": 500.0,
            "other_warehouses": ["W1C-22-02 - KTA"],
        }
        row_reunited_a = {
            "item_code": "ITEM-3",
            "batch_no": "B1234560001",
            "source_warehouse": "WH-X - KTA",
            "qty": 20.0,
            "other_warehouses": ["WH-Y - KTA"],
        }
        row_reunited_b = {
            "item_code": "ITEM-3",
            "batch_no": "B1234560001",
            "source_warehouse": "WH-Y - KTA",
            "qty": 30.0,
            "other_warehouses": ["WH-X - KTA"],
        }

        direct_rows, split_rows = _partition_transfer_rows_for_multi_warehouse(
            [row_single, row_partial, row_reunited_a, row_reunited_b]
        )
        self.assertEqual(direct_rows, [row_single, row_reunited_a, row_reunited_b])
        self.assertEqual(split_rows, [row_partial])

    def test_pda_material_transfer_splits_multi_warehouse_batch(self):
        """Partial transfer of a multi-warehouse batch creates a sibling Package Split without touching Material Transfer."""
        from erpnextkta.kta_stock.services.pda_service import pda_material_transfer

        resolved_rows = [
            {
                "item_code": "ITEM-SHARED",
                "batch_no": "06D77D70001",
                "source_warehouse": "W1C-23-02 - KTA",
                "qty": 500.0,
                "other_warehouses": ["W1C-22-02 - KTA"],
            }
        ]
        target_wh = {"name": "W1F-01-01 - KTA"}

        with (
            patch(
                "erpnextkta.kta_stock.services.pda_service._require_pda_screen_access",
                return_value="operator@example.com",
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service._parse_transfer_boxes",
                return_value=[
                    {
                        "item_code": "ITEM-SHARED",
                        "batch_no": "06D77D70001",
                        "source_warehouse": "W1C-23-02 - KTA",
                        "qty": 500.0,
                    }
                ],
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service._validate_and_resolve_transfer_rows",
                return_value=("_Test Company", target_wh, resolved_rows),
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service.create_package_split_repack",
                return_value={
                    "stock_entry": "MAT-STE-SPLIT-01",
                    "created_batches": [{"batch_no": "06D77D70002", "qty": 500.0}],
                },
            ) as mock_split,
            patch(
                "erpnextkta.kta_stock.services.pda_service.frappe.get_doc"
            ) as mock_get_doc,
            patch(
                "erpnextkta.kta_stock.services.pda_service._sync_transferred_box_labels"
            ) as mock_sync_labels,
        ):
            res = pda_material_transfer(
                item_code="ITEM-SHARED",
                batch_no="06D77D70001",
                source_warehouse="W1C-23-02 - KTA",
                target_warehouse_barcode="W1F-01-01",
                qty=500.0,
            )

        mock_get_doc.assert_not_called()
        mock_sync_labels.assert_not_called()
        mock_split.assert_called_once()
        split_kwargs = mock_split.call_args.kwargs
        self.assertEqual(split_kwargs["item_code"], "ITEM-SHARED")
        self.assertEqual(split_kwargs["source_warehouse"], "W1C-23-02 - KTA")
        self.assertEqual(split_kwargs["target_warehouse"], "W1F-01-01 - KTA")
        self.assertEqual(split_kwargs["source_batch"], "06D77D70001")
        self.assertEqual(split_kwargs["split_qtys"], [500.0])

        self.assertTrue(res["ok"])
        self.assertEqual(res["stock_entry"], "MAT-STE-SPLIT-01")
        self.assertEqual(res["stock_entries"], ["MAT-STE-SPLIT-01"])
        self.assertEqual(res["split_stock_entries"], ["MAT-STE-SPLIT-01"])
        self.assertEqual(res["batch_no"], "06D77D70002")
        self.assertEqual(res["transferred_count"], 1)
        self.assertEqual(res["total_qty"], 500.0)
        self.assertEqual(
            res["items"],
            [
                {
                    "item_code": "ITEM-SHARED",
                    "batch_no": "06D77D70001",
                    "result_batch_no": "06D77D70002",
                    "source_warehouse": "W1C-23-02 - KTA",
                    "target_warehouse": "W1F-01-01 - KTA",
                    "qty": 500.0,
                    "routing": "split",
                    "stock_entry": "MAT-STE-SPLIT-01",
                }
            ],
        )

    def test_pda_material_transfer_mixed_direct_and_split(self):
        """Mixed cart routes single-warehouse box to Material Transfer and shared box to Package Split."""
        from erpnextkta.kta_stock.services.pda_service import pda_material_transfer

        direct_row = {
            "item_code": "ITEM-SINGLE",
            "batch_no": "S1234560001",
            "source_warehouse": "W1C-10-01 - KTA",
            "qty": 100.0,
            "other_warehouses": [],
        }
        shared_row = {
            "item_code": "ITEM-SHARED",
            "batch_no": "06D77D70001",
            "source_warehouse": "W1C-23-02 - KTA",
            "qty": 500.0,
            "other_warehouses": ["W1C-22-02 - KTA"],
        }
        # Put shared row first to verify original cart order is preserved in response items
        resolved_rows = [shared_row, direct_row]
        mock_se = MagicMock(name="MAT-STE-MT-01", owner="operator@example.com")
        mock_se.name = "MAT-STE-MT-01"
        target_wh = {"name": "W1F-01-01 - KTA"}

        with (
            patch(
                "erpnextkta.kta_stock.services.pda_service._require_pda_screen_access",
                return_value="operator@example.com",
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service._parse_transfer_boxes",
                return_value=[{}, {}],
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service._validate_and_resolve_transfer_rows",
                return_value=("_Test Company", target_wh, resolved_rows),
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service._resolve_transfer_rate",
                return_value=12.0,
            ),
            patch(
                "erpnextkta.kta_stock.services.pda_service.frappe.get_doc",
                return_value=mock_se,
            ) as mock_get_doc,
            patch(
                "erpnextkta.kta_stock.services.pda_service._sync_transferred_box_labels"
            ) as mock_sync_labels,
            patch(
                "erpnextkta.kta_stock.services.pda_service.create_package_split_repack",
                return_value={
                    "stock_entry": "MAT-STE-SPLIT-02",
                    "created_batches": [{"batch_no": "06D77D70002", "qty": 500.0}],
                },
            ) as mock_split,
        ):
            res = pda_material_transfer(
                target_warehouse_barcode="W1F-01-01",
                boxes=[shared_row, direct_row],
            )

        mock_get_doc.assert_called_once()
        mt_payload = mock_get_doc.call_args[0][0]
        self.assertEqual(mt_payload["stock_entry_type"], "Material Transfer")
        self.assertEqual(len(mt_payload["items"]), 1)
        self.assertEqual(mt_payload["items"][0]["batch_no"], "S1234560001")
        mock_se.insert.assert_called_once_with(ignore_permissions=True)
        mock_se.submit.assert_called_once()
        mock_sync_labels.assert_called_once_with([direct_row], "W1F-01-01 - KTA")
        mock_split.assert_called_once()

        self.assertEqual(res["stock_entry"], "MAT-STE-MT-01")
        self.assertEqual(res["stock_entries"], ["MAT-STE-MT-01", "MAT-STE-SPLIT-02"])
        self.assertEqual(res["split_stock_entries"], ["MAT-STE-SPLIT-02"])
        self.assertEqual(res["transferred_count"], 2)
        self.assertEqual(res["total_qty"], 600.0)
        self.assertEqual(
            [
                (i["batch_no"], i["result_batch_no"], i["routing"], i["stock_entry"])
                for i in res["items"]
            ],
            [
                ("06D77D70001", "06D77D70002", "split", "MAT-STE-SPLIT-02"),
                ("S1234560001", "S1234560001", "transfer", "MAT-STE-MT-01"),
            ],
        )
