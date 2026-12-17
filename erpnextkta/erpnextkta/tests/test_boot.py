from __future__ import annotations

from unittest.mock import patch

import frappe

from erpnextkta.boot import boot_session
from erpnextkta.tests.test_utils import KTAUnitTestCase

DEFAULT_ADMIN_ROLES = [
    "System Manager",
    "Quality Manager",
    "Manufacturing Manager",
]


class TestBootSession(KTAUnitTestCase):
    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")

    def tearDown(self):
        frappe.set_user(self._orig_user)
        super().tearDown()

    def test_boot_session_populates_visibility_employee_and_refresh_settings(self):
        def _fake_get_single_value(doctype, fieldname):
            self.assertEqual(doctype, "KTA Calisma Karti Settings")
            return {
                "admin_roles": "System Manager, Quality Manager, Custom Lead ",
                "liste_yenileme_araligi_sn": "45",
                "detay_yenileme_araligi_sn": 5,
            }.get(fieldname)

        bootinfo = frappe._dict()
        with (
            patch.object(
                frappe.db, "get_single_value", side_effect=_fake_get_single_value
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles",
                return_value=True,
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.get_my_employee_or_none",
                return_value="EMP-001",
            ),
        ):
            boot_session(bootinfo)

        self.assertEqual(
            bootinfo.kta_admin_roles,
            ["System Manager", "Quality Manager", "Custom Lead"],
        )
        self.assertIs(type(bootinfo.kta_can_view_all_cards), bool)
        self.assertIs(bootinfo.kta_can_view_all_cards, True)
        self.assertIsInstance(bootinfo.kta_my_employee, str)
        self.assertEqual(bootinfo.kta_my_employee, "EMP-001")
        self.assertEqual(
            bootinfo.kta_calisma_karti_refresh,
            {"liste_yenileme_araligi_sn": 45, "detay_yenileme_araligi_sn": 5},
        )
        self.assertIs(
            type(bootinfo.kta_calisma_karti_refresh["liste_yenileme_araligi_sn"]), int
        )
        self.assertIs(
            type(bootinfo.kta_calisma_karti_refresh["detay_yenileme_araligi_sn"]), int
        )

    def test_boot_session_fallbacks_when_settings_empty_or_raise(self):
        # Case 1: empty / missing settings and non-admin user without Employee
        bootinfo_empty = frappe._dict()
        with (
            patch.object(frappe.db, "get_single_value", return_value=None),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles",
                return_value=False,
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.get_my_employee_or_none",
                return_value=None,
            ),
        ):
            boot_session(bootinfo_empty)

        self.assertEqual(bootinfo_empty.kta_admin_roles, DEFAULT_ADMIN_ROLES)
        self.assertIs(bootinfo_empty.kta_can_view_all_cards, False)
        self.assertIsNone(bootinfo_empty.kta_my_employee)
        self.assertEqual(
            bootinfo_empty.kta_calisma_karti_refresh,
            {"liste_yenileme_araligi_sn": 30, "detay_yenileme_araligi_sn": 3},
        )

        # Case 2: DB and helper calls raise exceptions
        bootinfo_error = frappe._dict()
        with (
            patch.object(
                frappe.db,
                "get_single_value",
                side_effect=RuntimeError("settings table unavailable"),
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles",
                side_effect=RuntimeError("roles lookup failed"),
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.get_my_employee_or_none",
                side_effect=RuntimeError("employee lookup failed"),
            ),
        ):
            boot_session(bootinfo_error)

        self.assertEqual(bootinfo_error.kta_admin_roles, DEFAULT_ADMIN_ROLES)
        self.assertIs(bootinfo_error.kta_can_view_all_cards, False)
        self.assertIsNone(bootinfo_error.kta_my_employee)
        self.assertEqual(
            bootinfo_error.kta_calisma_karti_refresh,
            {"liste_yenileme_araligi_sn": 30, "detay_yenileme_araligi_sn": 3},
        )

    def test_boot_session_handles_negative_zero_and_partial_errors(self):
        cases = [
            (" , ", 0, 0, DEFAULT_ADMIN_ROLES, 30, 3),
            ("", -10, "-2", DEFAULT_ADMIN_ROLES, 30, 3),
            ("Quality Manager", "abc", "", ["Quality Manager"], 30, 3),
        ]
        for (
            raw_roles,
            raw_list,
            raw_detail,
            exp_roles,
            exp_list,
            exp_detail,
        ) in cases:
            bootinfo = frappe._dict()

            def _fake_get_single_value(
                _doctype, fieldname, r=raw_roles, lst=raw_list, det=raw_detail
            ):
                return {
                    "admin_roles": r,
                    "liste_yenileme_araligi_sn": lst,
                    "detay_yenileme_araligi_sn": det,
                }.get(fieldname)

            with (
                patch.object(
                    frappe.db, "get_single_value", side_effect=_fake_get_single_value
                ),
                patch(
                    "erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles",
                    return_value=1,
                ),
                patch(
                    "erpnextkta.kta_calisma_karti.api_impl._helpers.get_my_employee_or_none",
                    return_value="",
                ),
            ):
                boot_session(bootinfo)

            self.assertEqual(bootinfo.kta_admin_roles, exp_roles)
            self.assertIs(type(bootinfo.kta_can_view_all_cards), bool)
            self.assertIs(bootinfo.kta_can_view_all_cards, True)
            self.assertIsNone(bootinfo.kta_my_employee)
            self.assertEqual(
                bootinfo.kta_calisma_karti_refresh,
                {
                    "liste_yenileme_araligi_sn": exp_list,
                    "detay_yenileme_araligi_sn": exp_detail,
                },
            )

        # Partial failure: list interval raises while detail interval is valid
        def _partial_raise(_doctype, fieldname):
            if fieldname == "liste_yenileme_araligi_sn":
                raise RuntimeError("list setting failed")
            if fieldname == "detay_yenileme_araligi_sn":
                return 7
            return ""

        bootinfo_partial = frappe._dict()
        with (
            patch.object(frappe.db, "get_single_value", side_effect=_partial_raise),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.has_admin_roles",
                return_value=False,
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl._helpers.get_my_employee_or_none",
                return_value="EMP-7",
            ),
        ):
            boot_session(bootinfo_partial)

        self.assertEqual(
            bootinfo_partial.kta_calisma_karti_refresh,
            {"liste_yenileme_araligi_sn": 30, "detay_yenileme_araligi_sn": 7},
        )
        self.assertEqual(bootinfo_partial.kta_my_employee, "EMP-7")

    def test_boot_session_integrates_real_helpers_for_admin_and_operator(self):
        def _fake_get_single_value(_doctype, fieldname):
            return {
                "admin_roles": "System Manager, Quality Manager",
                "liste_yenileme_araligi_sn": 20,
                "detay_yenileme_araligi_sn": 4,
            }.get(fieldname)

        def _fake_get_roles(user=None):
            if user == "qc_mgr@kta.com":
                return ["Quality Manager", "Employee"]
            return ["KTA Çalışma Kartı Kullanıcısı", "Employee"]

        def _fake_get_value(doctype, filters, _fieldname=None, **_kwargs):
            if doctype == "Employee" and filters == {"company_email": "op@kta.com"}:
                return "EMP-OP-7"
            return None

        # Admin / Quality Manager without Employee record
        frappe.set_user("qc_mgr@kta.com")
        admin_boot = frappe._dict()
        with (
            patch.object(
                frappe.db, "get_single_value", side_effect=_fake_get_single_value
            ),
            patch("frappe.get_roles", side_effect=_fake_get_roles),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch.object(frappe.db, "get_value", side_effect=_fake_get_value),
        ):
            boot_session(admin_boot)

        self.assertEqual(
            admin_boot.kta_admin_roles, ["System Manager", "Quality Manager"]
        )
        self.assertIs(admin_boot.kta_can_view_all_cards, True)
        self.assertIsNone(admin_boot.kta_my_employee)
        self.assertEqual(
            admin_boot.kta_calisma_karti_refresh,
            {"liste_yenileme_araligi_sn": 20, "detay_yenileme_araligi_sn": 4},
        )

        # Operator with company_email Employee mapping
        frappe.set_user("op@kta.com")
        op_boot = frappe._dict()
        with (
            patch.object(
                frappe.db, "get_single_value", side_effect=_fake_get_single_value
            ),
            patch("frappe.get_roles", side_effect=_fake_get_roles),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch.object(frappe.db, "get_value", side_effect=_fake_get_value),
        ):
            boot_session(op_boot)

        self.assertIs(op_boot.kta_can_view_all_cards, False)
        self.assertEqual(op_boot.kta_my_employee, "EMP-OP-7")
        self.assertEqual(
            op_boot.kta_calisma_karti_refresh,
            {"liste_yenileme_araligi_sn": 20, "detay_yenileme_araligi_sn": 4},
        )
