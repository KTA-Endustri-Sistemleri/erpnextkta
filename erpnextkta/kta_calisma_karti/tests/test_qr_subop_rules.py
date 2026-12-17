from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import frappe

from erpnextkta.tests.test_utils import KTATestCase, KTAUnitTestCase

KTA_CALISMA_KARTI_ROOT = Path(__file__).resolve().parents[1]
LIVE_DB_AVAILABLE = bool(
    getattr(frappe, "local", None)
    and getattr(frappe.local, "site", None)
    and not getattr(frappe, "_is_local_shim", False)
)


def _load_json(rel_path: str) -> dict:
    return json.loads((KTA_CALISMA_KARTI_ROOT / rel_path).read_text(encoding="utf-8"))


def _matches_filters(row: dict, filters: dict | None) -> bool:
    if not filters:
        return True
    for key, expected in filters.items():
        actual = row.get(key)
        if isinstance(expected, (list, tuple)) and len(expected) == 2:
            op, target = expected
            if op == "<":
                if not (actual is not None and actual < target):
                    return False
            elif op == "!=":
                if actual == target:
                    return False
            else:
                raise AssertionError(f"Unsupported filter operator in test: {op}")
        else:
            if actual != expected:
                return False
    return True


def _make_subop_get_all(records: list[dict]):
    def _fake_get_all(doctype, filters=None, fields=None, limit=None, **_kwargs):
        if doctype != "KTA Calisma Karti Alt Operasyonlari":
            return []
        matched = [frappe._dict(r) for r in records if _matches_filters(r, filters)]
        if limit is not None:
            matched = matched[:limit]
        return matched

    return _fake_get_all


def _make_ck_doc(
    rows: list[dict],
    *,
    name: str = "CK-QR-001",
    operator: str = "EMP-OP1",
    operasyon: str = "OP-MAIN",
):
    from erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti import (
        CalismaKarti,
    )

    row_objs = [frappe._dict(r) for r in rows]
    doc = CalismaKarti(
        name=name,
        operator=operator,
        operasyon=operasyon,
        docstatus=0,
        durum="Çalışıyor",
        baslangic_saati="2026-12-17 08:00:00",
        bitis_saati=None,
        kalite_kontrol="Onay Bekliyor",
        duruslar=[],
        alt_operasyon_kayitlari=row_objs,
        krimp_olcumleri=[],
        enjeksiyon_olcumleri=[],
    )

    def _get(field, filters=None):
        if field == "alt_operasyon_kayitlari":
            items = list(doc.alt_operasyon_kayitlari)
            if isinstance(filters, dict):
                return [
                    r for r in items if all(r.get(k) == v for k, v in filters.items())
                ]
            return items
        if field == "krimp_olcumleri":
            items = list(doc.krimp_olcumleri)
            if isinstance(filters, dict):
                return [
                    r for r in items if all(r.get(k) == v for k, v in filters.items())
                ]
            return items
        return getattr(doc, field, None)

    def _append(tablefield, payload):
        new_row = frappe._dict(payload)
        if not new_row.get("name"):
            new_row["name"] = f"ROW-{len(getattr(doc, tablefield)) + 1}"
        getattr(doc, tablefield).append(new_row)
        return new_row

    def _remove(row):
        for tablefield in (
            "alt_operasyon_kayitlari",
            "krimp_olcumleri",
            "enjeksiyon_olcumleri",
        ):
            items = getattr(doc, tablefield)
            if row in items:
                items.remove(row)
                return

    doc.check_permission = MagicMock()
    doc.get = _get
    doc.append = MagicMock(side_effect=_append)
    doc.remove = MagicMock(side_effect=_remove)
    doc.save = MagicMock(return_value=doc)
    doc.reload = MagicMock(return_value=doc)
    return doc


class TestQRSubOpRulesUnit(KTAUnitTestCase):
    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        frappe.set_user("op1@kta.com")

    def tearDown(self):
        frappe.set_user(self._orig_user)
        super().tearDown()

    def test_schemas_define_qr_fields_defaults_and_allow_on_submit(self):
        settings = _load_json(
            "doctype/kta_calisma_karti_settings/kta_calisma_karti_settings.json"
        )
        settings_fields = {
            f["fieldname"]: f for f in settings.get("fields", []) if f.get("fieldname")
        }
        settings_order = settings.get("field_order", [])
        self.assertIn("sb_qr_integration", settings_order)
        self.assertIn("qr_integration_enabled", settings_order)
        self.assertEqual(
            settings_fields["sb_qr_integration"].get("fieldtype"), "Section Break"
        )
        self.assertEqual(
            settings_fields["sb_qr_integration"].get("label"),
            "QR Integration Settings",
        )
        self.assertEqual(
            settings_fields["qr_integration_enabled"].get("fieldtype"), "Check"
        )
        self.assertEqual(settings_fields["qr_integration_enabled"].get("default"), "0")
        self.assertEqual(
            settings_fields["qr_integration_enabled"].get("label"),
            "QR Integration Enabled",
        )

        subop = _load_json(
            "doctype/kta_calisma_karti_alt_operasyonlari/kta_calisma_karti_alt_operasyonlari.json"
        )
        self.assertEqual(subop.get("is_submittable"), 1)
        subop_fields = {
            f["fieldname"]: f for f in subop.get("fields", []) if f.get("fieldname")
        }
        subop_order = subop.get("field_order", [])

        expected_subop_order = [
            "sb_qr_rules",
            "qr_integration_enabled",
            "qr_expected_length",
            "qr_item_code_position",
            "qr_item_code_start",
            "qr_item_code_length",
            "qr_item_code_source",
            "qr_enforce_target_qty_limit",
            "qr_auto_finish_on_switch",
        ]
        for fname in expected_subop_order:
            self.assertIn(fname, subop_order)
            self.assertIn(fname, subop_fields)

        self.assertEqual(subop_fields["sb_qr_rules"].get("fieldtype"), "Section Break")
        self.assertEqual(subop_fields["sb_qr_rules"].get("label"), "QR Scanner Rules")

        qr_data_fields = expected_subop_order[1:]
        for fname in qr_data_fields:
            self.assertEqual(
                subop_fields[fname].get("allow_on_submit"),
                1,
                f"{fname} must have allow_on_submit=1 on submittable DocType",
            )

        self.assertEqual(
            subop_fields["qr_integration_enabled"].get("fieldtype"), "Check"
        )
        self.assertEqual(subop_fields["qr_integration_enabled"].get("default"), "0")
        self.assertEqual(subop_fields["qr_expected_length"].get("fieldtype"), "Int")
        self.assertEqual(subop_fields["qr_expected_length"].get("default"), "33")
        self.assertEqual(
            subop_fields["qr_expected_length"].get("depends_on"),
            "eval:doc.qr_integration_enabled",
        )
        self.assertEqual(
            subop_fields["qr_item_code_position"].get("fieldtype"), "Select"
        )
        self.assertEqual(
            subop_fields["qr_item_code_position"].get("options"),
            "End\nStart\nRange",
        )
        self.assertEqual(subop_fields["qr_item_code_position"].get("default"), "End")
        self.assertEqual(
            subop_fields["qr_item_code_position"].get("depends_on"),
            "eval:doc.qr_integration_enabled",
        )
        self.assertEqual(subop_fields["qr_item_code_start"].get("fieldtype"), "Int")
        self.assertEqual(subop_fields["qr_item_code_start"].get("default"), "0")
        self.assertEqual(
            subop_fields["qr_item_code_start"].get("depends_on"),
            "eval:doc.qr_integration_enabled && doc.qr_item_code_position=='Range'",
        )
        self.assertEqual(subop_fields["qr_item_code_length"].get("fieldtype"), "Int")
        self.assertEqual(subop_fields["qr_item_code_length"].get("default"), "10")
        self.assertEqual(
            subop_fields["qr_item_code_length"].get("depends_on"),
            "eval:doc.qr_integration_enabled",
        )
        self.assertEqual(subop_fields["qr_item_code_source"].get("fieldtype"), "Select")
        self.assertEqual(
            subop_fields["qr_item_code_source"].get("options"),
            "Item Code\nCustomer Item Code",
        )
        self.assertEqual(
            subop_fields["qr_item_code_source"].get("default"), "Item Code"
        )
        self.assertEqual(
            subop_fields["qr_item_code_source"].get("depends_on"),
            "eval:doc.qr_integration_enabled",
        )
        self.assertEqual(
            subop_fields["qr_enforce_target_qty_limit"].get("fieldtype"), "Check"
        )
        self.assertEqual(
            subop_fields["qr_enforce_target_qty_limit"].get("default"), "1"
        )
        self.assertEqual(
            subop_fields["qr_enforce_target_qty_limit"].get("depends_on"),
            "eval:doc.qr_integration_enabled",
        )
        self.assertEqual(
            subop_fields["qr_auto_finish_on_switch"].get("fieldtype"), "Check"
        )
        self.assertEqual(subop_fields["qr_auto_finish_on_switch"].get("default"), "1")
        self.assertEqual(
            subop_fields["qr_auto_finish_on_switch"].get("depends_on"),
            "eval:doc.qr_integration_enabled",
        )

        child = _load_json(
            "doctype/calisma_karti_alt_operasyon_kayitlari/calisma_karti_alt_operasyon_kayitlari.json"
        )
        child_fields = {
            f["fieldname"]: f for f in child.get("fields", []) if f.get("fieldname")
        }
        self.assertIn("is_qr_synced", child.get("field_order", []))
        self.assertEqual(child_fields["is_qr_synced"].get("fieldtype"), "Check")
        self.assertEqual(child_fields["is_qr_synced"].get("default"), "0")
        self.assertEqual(child_fields["is_qr_synced"].get("read_only"), 1)
        self.assertEqual(child_fields["is_qr_synced"].get("allow_on_submit"), 1)
        self.assertEqual(child_fields["is_qr_synced"].get("label"), "QR Synced")

    def test_only_one_active_qr_subop_allowed_per_parent_operation_unit(self):
        from erpnextkta.kta_calisma_karti.doctype.kta_calisma_karti_alt_operasyonlari.kta_calisma_karti_alt_operasyonlari import (
            KTACalismaKartiAltOperasyonlari,
        )

        records = [
            {
                "name": "OP-A-Sub1",
                "title": "Sub1",
                "parent_operation": "OP-A",
                "is_active": 1,
                "docstatus": 1,
                "qr_integration_enabled": 1,
            }
        ]

        def _doc(name, **overrides):
            base = {
                "doctype": "KTA Calisma Karti Alt Operasyonlari",
                "name": name,
                "parent_operation": "OP-A",
                "title": name,
                "is_active": 1,
                "docstatus": 0,
                "qr_integration_enabled": 1,
                "qr_expected_length": 33,
                "qr_item_code_position": "End",
                "qr_item_code_start": 0,
                "qr_item_code_length": 10,
            }
            base.update(overrides)
            return KTACalismaKartiAltOperasyonlari(base)

        with patch("frappe.get_all", side_effect=_make_subop_get_all(records)):
            # Updating the same record itself must succeed
            _doc("OP-A-Sub1", docstatus=1).before_update_after_submit()

            # 2nd active under same parent_operation fails in both validate & update_after_submit
            with self.assertRaises(frappe.ValidationError):
                _doc(None).validate()
            with self.assertRaises(frappe.ValidationError):
                _doc("OP-A-Sub2", docstatus=0).validate()
            with self.assertRaises(frappe.ValidationError):
                _doc("OP-A-Sub2", docstatus=1).before_update_after_submit()

            # Inactive 2nd sub-op or different parent_operation succeeds
            _doc("OP-A-Sub2", is_active=0).validate()
            _doc("OP-B-Sub1", parent_operation="OP-B").validate()

            # Disabling QR on first allows enabling second
            records[0]["qr_integration_enabled"] = 0
            _doc("OP-A-Sub2", docstatus=1).before_update_after_submit()

            # Re-enabling first as inactive, or cancelling first, also allows second
            records[0]["qr_integration_enabled"] = 1
            records[0]["is_active"] = 0
            _doc("OP-A-Sub2", docstatus=0).validate()

            records[0]["is_active"] = 1
            records[0]["docstatus"] = 2
            _doc("OP-A-Sub2", docstatus=1).before_update_after_submit()

    def test_qr_subop_numeric_bounds_validation_unit(self):
        from erpnextkta.kta_calisma_karti.doctype.kta_calisma_karti_alt_operasyonlari.kta_calisma_karti_alt_operasyonlari import (
            KTACalismaKartiAltOperasyonlari,
        )

        def _doc(**overrides):
            base = {
                "doctype": "KTA Calisma Karti Alt Operasyonlari",
                "name": "OP-A-Sub1",
                "parent_operation": "OP-A",
                "title": "Sub1",
                "is_active": 1,
                "docstatus": 0,
                "qr_integration_enabled": 1,
                "qr_expected_length": 33,
                "qr_item_code_position": "End",
                "qr_item_code_start": 0,
                "qr_item_code_length": 10,
            }
            base.update(overrides)
            return KTACalismaKartiAltOperasyonlari(base)

        with patch("frappe.get_all", return_value=[]):
            # Disabled QR skips bounds validation
            _doc(
                qr_integration_enabled=0,
                qr_expected_length=-5,
                qr_item_code_length=0,
                qr_item_code_position="Range",
                qr_item_code_start=-1,
            ).validate()

            # Valid cases including qr_expected_length=0 and None defaults
            _doc(qr_expected_length=0).validate()
            _doc(
                docstatus=1,
                qr_expected_length=None,
                qr_item_code_position="Range",
                qr_item_code_start=None,
                qr_item_code_length=10,
            ).before_update_after_submit()
            _doc(qr_item_code_position="End", qr_item_code_start=-1).validate()

            # Invalid bounds
            with self.assertRaises(frappe.ValidationError):
                _doc(qr_expected_length=-1).validate()
            with self.assertRaises(frappe.ValidationError):
                _doc(docstatus=1, qr_expected_length=-1).before_update_after_submit()

            for bad_len in (0, -2, None):
                with self.assertRaises(frappe.ValidationError):
                    _doc(qr_item_code_length=bad_len).validate()
                with self.assertRaises(frappe.ValidationError):
                    _doc(
                        docstatus=1, qr_item_code_length=bad_len
                    ).before_update_after_submit()

            with self.assertRaises(frappe.ValidationError):
                _doc(qr_item_code_position="Range", qr_item_code_start=-1).validate()
            with self.assertRaises(frappe.ValidationError):
                _doc(
                    docstatus=1,
                    qr_item_code_position="Range",
                    qr_item_code_start=-1,
                ).before_update_after_submit()

    def test_operator_cannot_update_or_delete_qr_synced_row_unit(self):
        from erpnextkta.kta_calisma_karti.api_impl import alt_operasyon

        rows = [
            {
                "name": "ROW-MANUAL",
                "alt_operasyon": "OP-MAN",
                "is_qr_synced": 0,
                "quality_inspection": "",
            },
            {
                "name": "ROW-QR",
                "alt_operasyon": "OP-QR",
                "is_qr_synced": 1,
                "quality_inspection": "",
            },
        ]
        doc = _make_ck_doc(rows)
        ao_master = frappe._dict(name="OP-QR", title="QR SubOp", operasyon_tipi="")

        current_roles = ["KTA Çalışma Kartı Kullanıcısı"]

        def _fake_get_value(doctype, filters, fieldname=None, **_kwargs):
            if doctype == "Employee":
                return "EMP-OP1"
            if doctype == "KTA Calisma Karti Operasyonlari":
                return {}
            return None

        def _fake_single_value(doctype, fieldname):
            if doctype == "KTA Calisma Karti Settings" and fieldname == "admin_roles":
                return "System Manager, Quality Manager, Manufacturing Manager"
            return 0

        with (
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch.object(frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(frappe.db, "get_single_value", side_effect=_fake_single_value),
            patch("frappe.get_roles", side_effect=lambda _u=None: list(current_roles)),
            patch("frappe.get_doc", return_value=doc),
            patch("frappe.get_cached_doc", return_value=ao_master, create=True),
            patch.object(alt_operasyon, "_assert_within_wo_limits"),
            patch.object(alt_operasyon, "_assert_qc_unlocked"),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.qc._update_parent_qc_status_from_alt_ops"
            ),
            patch.object(alt_operasyon, "publish_calisma_karti_changed"),
        ):
            # Normal operator blocked on QR-synced row update & delete
            with self.assertRaises(frappe.PermissionError):
                alt_operasyon.update_alt_operasyon_kaydi(
                    "CK-QR-001", "ROW-QR", "OP-QR", islem_adedi_1=99
                )
            doc.save.assert_not_called()

            with self.assertRaises(frappe.PermissionError):
                alt_operasyon.delete_alt_operasyon_kaydi("CK-QR-001", "ROW-QR")
            doc.remove.assert_not_called()
            doc.save.assert_not_called()

            # Normal operator CAN update and delete manual row
            alt_operasyon.update_alt_operasyon_kaydi(
                "CK-QR-001", "ROW-MANUAL", "OP-MAN", islem_adedi_1=5
            )
            self.assertEqual(doc.save.call_count, 1)

            doc.save.reset_mock()
            alt_operasyon.delete_alt_operasyon_kaydi("CK-QR-001", "ROW-MANUAL")
            self.assertEqual(doc.remove.call_count, 1)
            self.assertEqual(doc.save.call_count, 1)

            # Admin role bypasses guard and can update & delete QR-synced row
            current_roles[:] = ["Manufacturing Manager"]
            doc.save.reset_mock()
            doc.remove.reset_mock()

            alt_operasyon.update_alt_operasyon_kaydi(
                "CK-QR-001", "ROW-QR", "OP-QR", islem_adedi_1=12
            )
            self.assertEqual(doc.save.call_count, 1)

            doc.save.reset_mock()
            alt_operasyon.delete_alt_operasyon_kaydi("CK-QR-001", "ROW-QR")
            self.assertEqual(doc.remove.call_count, 1)
            self.assertEqual(doc.save.call_count, 1)

    def test_operator_cannot_switch_manual_row_to_qr_managed_subop_unit(self):
        from erpnextkta.kta_calisma_karti.api_impl import alt_operasyon

        rows = [
            {
                "name": "ROW-MANUAL",
                "alt_operasyon": "OP-MAN",
                "is_qr_synced": 0,
                "quality_inspection": "",
            }
        ]
        doc = _make_ck_doc(rows)
        ao_masters = {
            "OP-MAN": frappe._dict(
                name="OP-MAN", title="Manual SubOp", operasyon_tipi=""
            ),
            "OP-QR": frappe._dict(name="OP-QR", title="QR SubOp", operasyon_tipi=""),
        }
        state = {
            "roles": ["KTA Çalışma Kartı Kullanıcısı"],
            "global_qr": 1,
            "subop_qr": {"OP-QR": 1, "OP-MAN": 0},
        }

        def _fake_get_value(doctype, filters, fieldname=None, **_kwargs):
            if doctype == "Employee":
                return "EMP-OP1"
            if doctype == "KTA Calisma Karti Operasyonlari":
                return {}
            if (
                doctype == "KTA Calisma Karti Alt Operasyonlari"
                and fieldname == "qr_integration_enabled"
            ):
                return state["subop_qr"].get(filters, 0)
            return None

        def _fake_single_value(doctype, fieldname):
            if doctype == "KTA Calisma Karti Settings":
                if fieldname == "admin_roles":
                    return "System Manager, Quality Manager, Manufacturing Manager"
                if fieldname == "qr_integration_enabled":
                    return state["global_qr"]
            return 0

        with (
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch.object(frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(frappe.db, "get_single_value", side_effect=_fake_single_value),
            patch("frappe.get_roles", side_effect=lambda _u=None: list(state["roles"])),
            patch("frappe.get_doc", return_value=doc),
            patch(
                "frappe.get_cached_doc",
                side_effect=lambda _dt, name: ao_masters[name],
                create=True,
            ),
            patch.object(alt_operasyon, "_assert_within_wo_limits"),
            patch.object(alt_operasyon, "_assert_qc_unlocked"),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.qc._update_parent_qc_status_from_alt_ops"
            ),
            patch.object(alt_operasyon, "publish_calisma_karti_changed"),
        ):
            # Normal operator cannot reassign manual row to QR-managed sub-operation
            with self.assertRaises(frappe.PermissionError):
                alt_operasyon.update_alt_operasyon_kaydi(
                    "CK-QR-001", "ROW-MANUAL", "OP-QR", islem_adedi_1=5
                )
            with self.assertRaises(frappe.PermissionError):
                alt_operasyon.update_alt_operasyon_kaydi(
                    "CK-QR-001", "ROW-MANUAL", "QR SubOp [OP-QR]", islem_adedi_1=5
                )
            doc.save.assert_not_called()
            self.assertEqual(doc.alt_operasyon_kayitlari[0].alt_operasyon, "OP-MAN")

            # Normal operator can still update manual row with non-QR sub-operation
            alt_operasyon.update_alt_operasyon_kaydi(
                "CK-QR-001", "ROW-MANUAL", "OP-MAN", islem_adedi_1=6
            )
            self.assertEqual(doc.save.call_count, 1)

            # Admin role can reassign manual row to QR-managed sub-operation
            doc.save.reset_mock()
            state["roles"] = ["Manufacturing Manager"]
            alt_operasyon.update_alt_operasyon_kaydi(
                "CK-QR-001", "ROW-MANUAL", "OP-QR", islem_adedi_1=7
            )
            self.assertEqual(doc.save.call_count, 1)
            self.assertEqual(doc.alt_operasyon_kayitlari[0].alt_operasyon, "OP-QR")

    def test_operator_cannot_manually_add_qr_managed_subop_unit(self):
        from erpnextkta.kta_calisma_karti.api_impl import alt_operasyon

        doc = _make_ck_doc([])
        ao_master = frappe._dict(name="OP-QR", title="QR SubOp", operasyon_tipi="")

        state = {
            "roles": ["KTA Çalışma Kartı Kullanıcısı"],
            "global_qr": 1,
            "subop_qr": {"OP-QR": 1, "OP-MAN": 0},
        }

        def _fake_get_value(doctype, filters, fieldname=None, **_kwargs):
            if doctype == "Employee":
                return "EMP-OP1"
            if doctype == "KTA Calisma Karti Operasyonlari":
                return {}
            if (
                doctype == "KTA Calisma Karti Alt Operasyonlari"
                and fieldname == "qr_integration_enabled"
            ):
                return state["subop_qr"].get(filters, 0)
            return None

        def _fake_single_value(doctype, fieldname):
            if doctype == "KTA Calisma Karti Settings":
                if fieldname == "admin_roles":
                    return "System Manager, Quality Manager, Manufacturing Manager"
                if fieldname == "qr_integration_enabled":
                    return state["global_qr"]
            return 0

        with (
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch.object(frappe.db, "get_value", side_effect=_fake_get_value),
            patch.object(frappe.db, "get_single_value", side_effect=_fake_single_value),
            patch("frappe.get_roles", side_effect=lambda _u=None: list(state["roles"])),
            patch("frappe.get_doc", return_value=doc),
            patch("frappe.get_cached_doc", return_value=ao_master, create=True),
            patch.object(alt_operasyon, "_assert_within_wo_limits"),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.qc._update_parent_qc_status_from_alt_ops"
            ),
            patch.object(alt_operasyon, "publish_calisma_karti_changed"),
        ):
            # Normal operator blocked when global=1 and subop=1 (including Title [Code])
            with self.assertRaises(frappe.PermissionError):
                alt_operasyon.add_alt_operasyon_kaydi("CK-QR-001", "OP-QR")
            with self.assertRaises(frappe.PermissionError):
                alt_operasyon.add_alt_operasyon_kaydi("CK-QR-001", "QR SubOp [OP-QR]")
            doc.append.assert_not_called()
            doc.save.assert_not_called()

            # Non-QR sub-op allowed when global=1
            alt_operasyon.add_alt_operasyon_kaydi("CK-QR-001", "OP-MAN")
            self.assertEqual(doc.save.call_count, 1)

            # Disabled global setting allows manual add even on QR-enabled sub-op
            doc.save.reset_mock()
            state["global_qr"] = 0
            alt_operasyon.add_alt_operasyon_kaydi("CK-QR-001", "OP-QR")
            self.assertEqual(doc.save.call_count, 1)

            # Admin role bypasses guard when both global=1 and subop=1
            doc.save.reset_mock()
            state["global_qr"] = 1
            state["roles"] = ["Manufacturing Manager"]
            alt_operasyon.add_alt_operasyon_kaydi("CK-QR-001", "OP-QR")
            self.assertEqual(doc.save.call_count, 1)


@unittest.skipUnless(LIVE_DB_AVAILABLE, "Requires live Frappe site DB")
class TestQRSubOpRules(KTATestCase):
    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        self._created_cards = []
        self._created_subops = []
        self._created_employees = []
        self._created_users = []
        self._orig_admin_roles = frappe.db.get_single_value(
            "KTA Calisma Karti Settings", "admin_roles"
        )
        self._orig_qr_enabled = frappe.db.get_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled"
        )
        frappe.set_user("Administrator")
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings",
            "admin_roles",
            "System Manager, Quality Manager, Manufacturing Manager",
        )
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled", 0
        )

    def tearDown(self):
        try:
            frappe.set_user("Administrator")
            frappe.db.set_single_value(
                "KTA Calisma Karti Settings",
                "qr_integration_enabled",
                self._orig_qr_enabled or 0,
            )
            if self._orig_admin_roles is not None:
                frappe.db.set_single_value(
                    "KTA Calisma Karti Settings", "admin_roles", self._orig_admin_roles
                )

            for ck_name in reversed(self._created_cards):
                if frappe.db.exists("Calisma Karti", ck_name):
                    ck_doc = frappe.get_doc("Calisma Karti", ck_name)
                    if ck_doc.docstatus == 1:
                        ck_doc.flags.ignore_permissions = True
                        ck_doc.cancel()
                    frappe.delete_doc(
                        "Calisma Karti", ck_name, force=True, ignore_permissions=True
                    )

            for subop_name in reversed(self._created_subops):
                if frappe.db.exists("KTA Calisma Karti Alt Operasyonlari", subop_name):
                    sub_doc = frappe.get_doc(
                        "KTA Calisma Karti Alt Operasyonlari", subop_name
                    )
                    if sub_doc.docstatus == 1:
                        sub_doc.flags.ignore_permissions = True
                        sub_doc.cancel()
                    frappe.delete_doc(
                        "KTA Calisma Karti Alt Operasyonlari",
                        subop_name,
                        force=True,
                        ignore_permissions=True,
                    )

            for emp_name in reversed(self._created_employees):
                if frappe.db.exists("Employee", emp_name):
                    frappe.delete_doc(
                        "Employee", emp_name, force=True, ignore_permissions=True
                    )

            for user_email in reversed(self._created_users):
                if frappe.db.exists("User", user_email):
                    frappe.delete_doc(
                        "User", user_email, force=True, ignore_permissions=True
                    )

            frappe.db.commit()
        finally:
            frappe.set_user(self._orig_user)
            super().tearDown()

    def _make_subop(self, suffix: str, **kwargs):
        payload = {
            "doctype": "KTA Calisma Karti Alt Operasyonlari",
            "parent_operation": self.kta_op,
            "title": f"QR Rule SubOp {suffix} {frappe.generate_hash(length=6)}",
            "sequence": 10,
            "is_active": 1,
            "qr_integration_enabled": 0,
            "qr_expected_length": 33,
            "qr_item_code_position": "End",
            "qr_item_code_start": 0,
            "qr_item_code_length": 10,
            "qr_item_code_source": "Item Code",
            "qr_enforce_target_qty_limit": 1,
            "qr_auto_finish_on_switch": 1,
        }
        payload.update(kwargs)
        doc = frappe.get_doc(payload).insert(ignore_permissions=True)
        self._created_subops.append(doc.name)
        return doc

    def _ensure_user_and_employee(
        self, email: str, first_name: str, roles: list[str]
    ) -> str:
        if not frappe.db.exists("User", email):
            user_doc = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "enabled": 1,
                    "user_type": "System User",
                    "send_welcome_email": 0,
                    "roles": [{"role": r} for r in roles],
                }
            ).insert(ignore_permissions=True)
            self._created_users.append(user_doc.name)
        else:
            user_doc = frappe.get_doc("User", email)
            user_doc.roles = []
            for r in roles:
                user_doc.append("roles", {"role": r})
            user_doc.save(ignore_permissions=True)

        emp_name = frappe.db.get_value("Employee", {"user_id": email}, "name")
        if not emp_name:
            if frappe.db.exists("Employee", email):
                frappe.db.set_value("Employee", email, "user_id", email)
                emp_name = email
            else:
                emp_doc = frappe.get_doc(
                    {
                        "doctype": "Employee",
                        "first_name": first_name,
                        "gender": "Other",
                        "date_of_birth": "1990-01-01",
                        "date_of_joining": "2020-01-01",
                        "company": self.company,
                        "user_id": email,
                        "status": "Active",
                    }
                ).insert(ignore_permissions=True)
                emp_name = emp_doc.name
                self._created_employees.append(emp_name)
        return emp_name

    def test_only_one_active_qr_subop_allowed_per_parent_operation(self):
        sub1 = self._make_subop("First", qr_integration_enabled=1)
        sub1.submit()

        # Draft second active QR sub-op under same parent_operation fails
        with self.assertRaises(frappe.ValidationError):
            self._make_subop("SecondDraft", qr_integration_enabled=1)

        # Submitted second sub-op enabling QR via update_after_submit also fails
        sub2 = self._make_subop("SecondSub", qr_integration_enabled=0)
        sub2.submit()
        sub2.qr_integration_enabled = 1
        with self.assertRaises(frappe.ValidationError):
            sub2.save()

        # Disabling QR on first allows enabling second
        sub1.reload()
        sub1.qr_integration_enabled = 0
        sub1.save()

        sub2.reload()
        sub2.qr_integration_enabled = 1
        sub2.save()

        # Re-enabling first fails while second is active, then succeeds once second is cancelled
        sub1.reload()
        sub1.qr_integration_enabled = 1
        with self.assertRaises(frappe.ValidationError):
            sub1.save()

        sub2.reload()
        sub2.cancel()

        sub1.reload()
        sub1.qr_integration_enabled = 1
        sub1.save()

    def test_qr_subop_numeric_bounds_validation(self):
        with self.assertRaises(frappe.ValidationError):
            self._make_subop(
                "BadLenZero", qr_integration_enabled=1, qr_item_code_length=0
            )

        with self.assertRaises(frappe.ValidationError):
            self._make_subop(
                "BadLenNeg", qr_integration_enabled=1, qr_item_code_length=-2
            )

        with self.assertRaises(frappe.ValidationError):
            self._make_subop(
                "BadExpectedNeg", qr_integration_enabled=1, qr_expected_length=-1
            )

        with self.assertRaises(frappe.ValidationError):
            self._make_subop(
                "BadRangeStart",
                qr_integration_enabled=1,
                qr_item_code_position="Range",
                qr_item_code_start=-1,
            )

        # Submitted update_after_submit also enforces numeric bounds
        sub = self._make_subop("BoundSub", qr_integration_enabled=0)
        sub.submit()
        sub.qr_integration_enabled = 1
        sub.qr_item_code_length = 0
        with self.assertRaises(frappe.ValidationError):
            sub.save()

    def test_operator_cannot_edit_delete_qr_synced_row_or_manual_add_qr_subop(self):
        from erpnextkta.kta_calisma_karti.api_impl.alt_operasyon import (
            add_alt_operasyon_kaydi,
            delete_alt_operasyon_kaydi,
            update_alt_operasyon_kaydi,
        )
        from erpnextkta.kta_calisma_karti.api_impl.create import create_calisma_karti

        op_email = f"qr_op_{frappe.generate_hash(length=5)}@kta.com"
        admin_email = f"qr_mgr_{frappe.generate_hash(length=5)}@kta.com"
        op_emp = self._ensure_user_and_employee(
            op_email, "QROperator", ["Manufacturing User"]
        )
        self._ensure_user_and_employee(
            admin_email, "QRManager", ["Manufacturing Manager"]
        )

        qr_subop = self._make_subop("ManagedQR", qr_integration_enabled=1)
        manual_subop = self._make_subop("ManualNonQR", qr_integration_enabled=0)
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled", 1
        )

        card_res = create_calisma_karti(
            is_karti=self.jc_name,
            operasyon=self.kta_op,
            is_istasyonu=self.ws_name,
            operator=op_emp,
        )
        self._created_cards.append(card_res["name"])
        ck = frappe.get_doc("Calisma Karti", card_res["name"])
        qr_row = ck.append(
            "alt_operasyon_kayitlari",
            {
                "alt_operasyon": qr_subop.name,
                "islem_adedi_1": 3,
                "adet": 3,
                "uom": "Nos",
                "is_qr_synced": 1,
            },
        )
        ck.save(ignore_permissions=True)

        # Normal operator is blocked from editing/deleting QR row, adding QR sub-op,
        # and switching a manual row onto a QR-managed sub-op
        frappe.set_user(op_email)
        op_manual_row = add_alt_operasyon_kaydi(
            ck.name, manual_subop.name, islem_adedi_1=1
        )
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            update_alt_operasyon_kaydi(
                ck.name, qr_row.name, qr_subop.name, islem_adedi_1=10
            )
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            update_alt_operasyon_kaydi(
                ck.name, op_manual_row, qr_subop.name, islem_adedi_1=5
            )
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            delete_alt_operasyon_kaydi(ck.name, qr_row.name)
        with self.assertRaises((frappe.PermissionError, frappe.ValidationError)):
            add_alt_operasyon_kaydi(ck.name, qr_subop.name, islem_adedi_1=1)

        # Admin role user succeeds on all operations including manual -> QR switch
        frappe.set_user(admin_email)
        manual_row_name = add_alt_operasyon_kaydi(
            ck.name, qr_subop.name, islem_adedi_1=2
        )
        self.assertTrue(manual_row_name)

        update_alt_operasyon_kaydi(
            ck.name, op_manual_row, qr_subop.name, islem_adedi_1=5
        )
        update_alt_operasyon_kaydi(ck.name, qr_row.name, qr_subop.name, islem_adedi_1=4)
        delete_alt_operasyon_kaydi(ck.name, qr_row.name)
        ck.reload()
        remaining = [r.name for r in ck.alt_operasyon_kayitlari]
        self.assertNotIn(qr_row.name, remaining)
        self.assertIn(manual_row_name, remaining)
        self.assertIn(op_manual_row, remaining)
