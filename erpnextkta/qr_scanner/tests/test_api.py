from __future__ import annotations

import copy
import importlib
import json
import re
import unittest
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.model.document import Document
from frappe.realtime import get_doctype_room
from frappe.utils import flt, now_datetime

from erpnextkta.tests.test_utils import (
    KTABaseTestCase,
    KTATestCase,
    KTAUnitTestCase,
    create_test_item,
    create_test_job_card,
    create_test_work_order,
)

QR_SCANNER_ROOT = Path(__file__).resolve().parents[1]
LIVE_DB_AVAILABLE = bool(
    getattr(frappe, "local", None)
    and getattr(frappe.local, "site", None)
    and not getattr(frappe, "_is_local_shim", False)
)


def _load_json(rel_path: str) -> dict:
    path = QR_SCANNER_ROOT / rel_path
    return json.loads(path.read_text(encoding="utf-8"))


class TestQRScannerBaselineUnit(KTAUnitTestCase):
    """Unit tests for ported QR Scanner schemas, settings, setup, and baseline API."""

    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        frappe.set_user("Administrator")
        frappe.cache().delete_value("qr_scanner:client_settings")

    def tearDown(self):
        frappe.cache().delete_value("qr_scanner:client_settings")
        frappe.set_user(self._orig_user)
        super().tearDown()

    def test_doctype_schemas_preserve_identity_and_add_new_fields(self):
        record_schema = _load_json("doctype/qr_scan_record/qr_scan_record.json")
        self.assertEqual(record_schema.get("doctype"), "DocType")
        self.assertEqual(record_schema.get("name"), "QR Scan Record")
        self.assertEqual(record_schema.get("module"), "QR Scanner")
        self.assertEqual(record_schema.get("autoname"), "field:qr_code")

        fields = record_schema.get("fields", [])
        by_name = {f["fieldname"]: f for f in fields}

        # Original core and device fields preserved
        for original_field in (
            "sec_core",
            "qr_code",
            "scan_time",
            "scanned_by",
            "scanned_via",
            "device_id",
            "col_core_1",
            "status",
            "is_duplicate",
            "metadata",
            "sec_device",
            "input_method",
            "device_uuid",
            "device_label",
            "device_vendor",
            "device_model",
            "col_dev_1",
            "client_platform",
            "client_lang",
            "client_hw_threads",
            "client_screen",
            "client_user_agent",
            "ip_address",
        ):
            self.assertIn(original_field, by_name)

        self.assertEqual(by_name["qr_code"].get("unique"), 1)
        self.assertEqual(by_name["qr_code"].get("reqd"), 1)
        self.assertEqual(by_name["status"].get("options"), "New\nValidated\nRejected")

        # 10 new Work Card integration fields
        new_fields = (
            "sec_work_card",
            "calisma_karti",
            "work_order",
            "item_code",
            "alt_operasyon",
            "alt_operasyon_row",
            "col_work_card_1",
            "qr_sync_status",
            "reversed_by",
            "reversed_at",
        )
        for fname in new_fields:
            self.assertIn(fname, by_name)

        self.assertEqual(by_name["sec_work_card"].get("fieldtype"), "Section Break")
        self.assertEqual(by_name["calisma_karti"].get("fieldtype"), "Link")
        self.assertEqual(by_name["calisma_karti"].get("options"), "Calisma Karti")
        self.assertEqual(by_name["calisma_karti"].get("read_only"), 1)
        self.assertEqual(by_name["calisma_karti"].get("in_standard_filter"), 1)
        self.assertEqual(by_name["calisma_karti"].get("search_index"), 1)
        self.assertNotIn("index", by_name["calisma_karti"])

        self.assertEqual(by_name["work_order"].get("fieldtype"), "Link")
        self.assertEqual(by_name["work_order"].get("options"), "Work Order")
        self.assertEqual(by_name["work_order"].get("read_only"), 1)
        self.assertEqual(by_name["work_order"].get("in_standard_filter"), 1)
        self.assertEqual(by_name["work_order"].get("search_index"), 1)
        self.assertNotIn("index", by_name["work_order"])

        self.assertEqual(by_name["item_code"].get("fieldtype"), "Link")
        self.assertEqual(by_name["item_code"].get("options"), "Item")
        self.assertEqual(by_name["item_code"].get("read_only"), 1)
        self.assertEqual(by_name["item_code"].get("in_standard_filter"), 1)

        self.assertEqual(by_name["alt_operasyon"].get("fieldtype"), "Link")
        self.assertEqual(
            by_name["alt_operasyon"].get("options"),
            "KTA Calisma Karti Alt Operasyonlari",
        )
        self.assertEqual(by_name["alt_operasyon"].get("read_only"), 1)

        self.assertEqual(by_name["alt_operasyon_row"].get("fieldtype"), "Data")
        self.assertEqual(by_name["alt_operasyon_row"].get("read_only"), 1)

        self.assertEqual(by_name["col_work_card_1"].get("fieldtype"), "Column Break")

        self.assertEqual(by_name["qr_sync_status"].get("fieldtype"), "Select")
        self.assertEqual(
            by_name["qr_sync_status"].get("options"),
            "Unlinked\nSynced\nReversed",
        )
        self.assertEqual(by_name["qr_sync_status"].get("default"), "Unlinked")
        self.assertEqual(by_name["qr_sync_status"].get("read_only"), 1)
        self.assertEqual(by_name["qr_sync_status"].get("in_list_view"), 1)
        self.assertEqual(by_name["qr_sync_status"].get("in_standard_filter"), 1)

        self.assertEqual(by_name["reversed_by"].get("fieldtype"), "Link")
        self.assertEqual(by_name["reversed_by"].get("options"), "User")
        self.assertEqual(by_name["reversed_by"].get("read_only"), 1)

        self.assertEqual(by_name["reversed_at"].get("fieldtype"), "Datetime")
        self.assertEqual(by_name["reversed_at"].get("read_only"), 1)

        if "field_order" in record_schema:
            self.assertEqual(
                record_schema["field_order"],
                [f["fieldname"] for f in fields],
            )
        if record_schema.get("search_fields"):
            for sf in record_schema["search_fields"].split(","):
                self.assertIn(sf.strip(), by_name)

        perms = {p["role"]: p for p in record_schema.get("permissions", [])}
        self.assertEqual(
            set(perms.keys()),
            {"System Manager", "QR Scanner Manager", "QR Scanner User"},
        )
        self.assertEqual(perms["QR Scanner User"].get("write"), 0)
        self.assertEqual(perms["QR Scanner User"].get("delete"), 0)
        self.assertEqual(perms["QR Scanner User"].get("create"), 1)

        # QR Scan Lock Log
        lock_schema = _load_json("doctype/qr_scan_lock_log/qr_scan_lock_log.json")
        self.assertEqual(lock_schema.get("name"), "QR Scan Lock Log")
        self.assertEqual(lock_schema.get("module"), "QR Scanner")
        self.assertEqual(lock_schema.get("autoname"), "format:QRLOCK-{YYYY}-{#####}")
        lock_fields = {f["fieldname"] for f in lock_schema.get("fields", [])}
        self.assertTrue(
            {
                "locked_user",
                "status",
                "locked_at",
                "duplicate_type",
                "duplicate_qr_code",
                "original_scan_time",
                "original_scanned_by",
                "device_label",
                "ip_address",
                "unlocked_by",
                "unlocked_at",
            }.issubset(lock_fields)
        )

        # QR Scan Settings
        settings_schema = _load_json("doctype/qr_scan_settings/qr_scan_settings.json")
        self.assertEqual(settings_schema.get("name"), "QR Scan Settings")
        self.assertEqual(settings_schema.get("module"), "QR Scanner")
        self.assertEqual(settings_schema.get("issingle"), 1)
        settings_fields = {f["fieldname"]: f for f in settings_schema.get("fields", [])}
        self.assertIn("expected_qr_length", settings_fields)
        self.assertEqual(settings_fields["expected_qr_length"].get("fieldtype"), "Int")
        self.assertEqual(settings_fields["expected_qr_length"].get("default"), "33")
        for orig_setting in (
            "success_toast_ms",
            "beep_enabled",
            "vibrate_enabled",
            "debounce_ms",
            "autofocus_back",
            "silence_ms",
            "loading_enabled",
            "ui_cooldown_ms",
            "lock_on_duplicate",
            "consecutive_window_sec",
        ):
            self.assertIn(orig_setting, settings_fields)

    def test_pages_workspace_and_module_def_schemas(self):
        scanner_page = _load_json("page/qr_scanner/qr_scanner.json")
        self.assertEqual(scanner_page.get("doctype"), "Page")
        self.assertEqual(scanner_page.get("name"), "qr_scanner")
        self.assertEqual(scanner_page.get("module"), "QR Scanner")
        self.assertEqual(
            {r["role"] for r in scanner_page.get("roles", [])},
            {"System Manager", "QR Scanner User", "QR Scanner Manager"},
        )

        locked_page = _load_json(
            "page/qr_scanner_locked_users/qr_scanner_locked_users.json"
        )
        self.assertEqual(locked_page.get("doctype"), "Page")
        self.assertEqual(locked_page.get("name"), "qr_scanner_locked_users")
        self.assertEqual(locked_page.get("module"), "QR Scanner")
        self.assertEqual(
            {r["role"] for r in locked_page.get("roles", [])},
            {"System Manager", "QR Scanner Manager"},
        )

        workspace = _load_json("workspace/qr_scanner/qr_scanner.json")
        self.assertEqual(workspace.get("doctype"), "Workspace")
        self.assertEqual(workspace.get("name"), "QR Scanner")
        self.assertEqual(workspace.get("module"), "QR Scanner")
        link_targets = {
            link.get("link_to")
            for link in workspace.get("links", [])
            if link.get("link_to")
        }
        self.assertEqual(
            link_targets,
            {
                "qr_scanner",
                "QR Scan Record",
                "qr_scanner_locked_users",
                "QR Scan Lock Log",
            },
        )
        shortcut_targets = {sc.get("link_to") for sc in workspace.get("shortcuts", [])}
        self.assertIn("QR Scan Settings", shortcut_targets)

        module_def = _load_json("module_def/qr_scanner/qr_scanner.json")
        self.assertEqual(module_def.get("doctype"), "Module Def")
        self.assertEqual(module_def.get("name"), "QR Scanner")
        self.assertEqual(module_def.get("module_name"), "QR Scanner")
        self.assertEqual(module_def.get("app_name"), "erpnextkta")

    def test_qr_scanner_js_guards_console_log_inside_developer_mode(self):
        scanner_js = (QR_SCANNER_ROOT / "page/qr_scanner/qr_scanner.js").read_text(
            encoding="utf-8"
        )
        locked_js = (
            QR_SCANNER_ROOT / "page/qr_scanner_locked_users/qr_scanner_locked_users.js"
        ).read_text(encoding="utf-8")

        self.assertRegex(scanner_js, r'frappe\s*\.require\("qr_scanner\.bundle\.ts"\)')
        self.assertRegex(
            locked_js,
            r'frappe\s*\.require\("qr_scanner_locked_users\.bundle\.ts"\)',
        )
        self.assertIn("console.error", scanner_js)
        self.assertIn("console.log", scanner_js)
        self.assertNotIn("console.log", locked_js)

        guard_pattern = re.compile(
            r"if\s*\(\s*frappe\.boot\?\.developer_mode\s*\)\s*\{[^}]*console\.log\(",
            re.DOTALL,
        )
        self.assertRegex(scanner_js, guard_pattern)

        # Ensure there is only that single guarded console.log
        self.assertEqual(len(re.findall(r"console\.log\s*\(", scanner_js)), 1)

    def test_get_cached_settings_and_client_settings_preserve_zero_expected_qr_length(
        self,
    ):
        from erpnextkta.qr_scanner import api
        from erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings import (
            CACHE_KEY,
            get_cached_settings,
            settings_on_update,
        )

        # 1. Default when expected_qr_length is None
        unset_doc = frappe.get_doc(
            {
                "doctype": "QR Scan Settings",
                "expected_qr_length": None,
                "consecutive_window_sec": None,
                "lock_on_duplicate": 1,
            }
        )
        with (
            patch("frappe.get_single", return_value=unset_doc),
            patch.object(api, "_get_active_lock", return_value=None),
        ):
            cached_default = get_cached_settings()
            client_default = api.get_client_settings()

        self.assertEqual(cached_default.get("expected_qr_length"), 33)
        self.assertEqual(cached_default.get("consecutive_window_sec"), 60)
        self.assertEqual(client_default.get("expected_qr_length"), 33)
        self.assertIs(client_default.get("server_locked"), False)

        # 2. Explicit 0 MUST stay 0 (never `0 or 33` -> 33)
        for zero_val in (0, "0"):
            with self.subTest(zero_val=zero_val):
                settings_on_update(None, None)
                self.assertIsNone(frappe.cache().get_value(CACHE_KEY))

                zero_doc = frappe.get_doc(
                    {
                        "doctype": "QR Scan Settings",
                        "expected_qr_length": zero_val,
                        "consecutive_window_sec": 0,
                        "lock_on_duplicate": 1,
                    }
                )
                with (
                    patch("frappe.get_single", return_value=zero_doc),
                    patch.object(api, "_get_active_lock", return_value=None),
                ):
                    cached_zero = get_cached_settings()
                    client_zero = api.get_client_settings()

                self.assertEqual(cached_zero.get("expected_qr_length"), 0)
                self.assertEqual(cached_zero.get("consecutive_window_sec"), 0)
                self.assertEqual(client_zero.get("expected_qr_length"), 0)
                self.assertEqual(client_zero.get("consecutive_window_sec"), 0)

    def test_get_client_settings_fallback_defaults_include_expected_qr_length(self):
        from erpnextkta.qr_scanner import api

        with (
            patch(
                "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.get_cached_settings",
                side_effect=RuntimeError("cache error"),
            ),
            patch.object(api, "_get_active_lock", return_value=None),
        ):
            res = api.get_client_settings()

        self.assertEqual(res.get("expected_qr_length"), 33)
        self.assertIs(res.get("server_locked"), False)
        self.assertIsNone(res.get("lock_info"))
        self.assertFalse(any("password" in k for k in res))

    def test_create_scan_rejects_short_code_when_expected_qr_length_is_33(self):
        from erpnextkta.qr_scanner import api

        created_docs: list = []

        def _fake_get_doc(data, *args, **kwargs):
            doc = frappe._dict(data) if isinstance(data, dict) else SimpleNamespace()
            doc.insert = lambda **_kw: created_docs.append(doc) or doc
            return doc

        with (
            patch("frappe.get_roles", return_value=["QR Scanner User"]),
            patch.object(
                api,
                "_get_settings",
                return_value={
                    **api._DEFAULT_CLIENT_SETTINGS,
                    "expected_qr_length": 33,
                },
            ),
            patch.object(api, "_get_active_lock", return_value=None),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch.object(frappe.db, "commit") as mock_commit,
        ):
            res = api.create_scan("SHORT12345")

        self.assertFalse(res.get("ok"))
        self.assertFalse(res.get("created"))
        self.assertEqual(res.get("reason"), "invalid_length")
        self.assertEqual(created_docs, [])
        mock_commit.assert_not_called()

    def test_create_scan_allows_non_33_char_code_when_expected_qr_length_is_zero(
        self,
    ):
        from erpnextkta.qr_scanner import api

        inserted_docs: list = []

        def _fake_get_doc(data, *args, **kwargs):
            doc = frappe.model.document.Document(data)
            doc.name = data.get("qr_code")
            doc.insert = lambda **_kw: inserted_docs.append(doc) or doc
            return doc

        with (
            patch("frappe.get_roles", return_value=["QR Scanner User"]),
            patch.object(
                api,
                "_get_settings",
                return_value={
                    **api._DEFAULT_CLIENT_SETTINGS,
                    "expected_qr_length": 0,
                },
            ),
            patch.object(api, "_get_active_lock", return_value=None),
            patch.object(frappe.db, "exists", return_value=False),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch.object(frappe.db, "commit") as mock_commit,
        ):
            res = api.create_scan("SHORT12345")

        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("created"))
        self.assertEqual(res.get("name"), "SHORT12345")
        self.assertEqual(len(inserted_docs), 1)
        self.assertEqual(inserted_docs[0].qr_code, "SHORT12345")
        self.assertEqual(inserted_docs[0].qr_sync_status, "Unlinked")
        self.assertEqual(inserted_docs[0].status, "Validated")
        self.assertEqual(inserted_docs[0].is_duplicate, 0)
        mock_commit.assert_called_once()

    def test_create_scan_enforces_custom_expected_qr_length_12(self):
        from erpnextkta.qr_scanner import api

        inserted_docs: list = []

        def _fake_get_doc(data, *args, **kwargs):
            doc = frappe.model.document.Document(data)
            doc.name = data.get("qr_code")
            doc.insert = lambda **_kw: inserted_docs.append(doc) or doc
            return doc

        custom_settings = {
            **api._DEFAULT_CLIENT_SETTINGS,
            "expected_qr_length": 12,
        }
        with (
            patch("frappe.get_roles", return_value=["QR Scanner User"]),
            patch.object(api, "_get_settings", return_value=custom_settings),
            patch.object(api, "_get_active_lock", return_value=None),
            patch.object(frappe.db, "exists", return_value=False),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch.object(frappe.db, "commit"),
        ):
            bad_res = api.create_scan("1234567890")
            good_res = api.create_scan("123456789012")

        self.assertFalse(bad_res.get("ok"))
        self.assertEqual(bad_res.get("reason"), "invalid_length")
        self.assertIn("12", bad_res.get("msg", ""))
        self.assertTrue(good_res.get("ok"))
        self.assertTrue(good_res.get("created"))
        self.assertEqual(len(inserted_docs), 1)
        self.assertEqual(inserted_docs[0].qr_sync_status, "Unlinked")

    def test_create_scan_rolls_back_before_handle_duplicate_on_unique_error(self):
        from erpnextkta.qr_scanner import api

        events: list[str] = []

        def _fake_get_doc(data, *args, **kwargs):
            doc = frappe.model.document.Document(data)

            def _raise_unique(**_kw):
                raise frappe.UniqueValidationError("QR Scan Record", data["qr_code"])

            doc.insert = _raise_unique
            return doc

        def _record_rollback(*_args, **_kwargs):
            events.append("rollback")

        def _record_handle_duplicate(*_args, **_kwargs):
            events.append("handle_duplicate")
            return {
                "ok": True,
                "created": False,
                "reason": "duplicate",
                "locked": True,
            }

        with (
            patch("frappe.get_roles", return_value=["QR Scanner User"]),
            patch.object(
                api,
                "_get_settings",
                return_value={
                    **api._DEFAULT_CLIENT_SETTINGS,
                    "expected_qr_length": 0,
                },
            ),
            patch.object(api, "_get_active_lock", return_value=None),
            patch.object(frappe.db, "exists", return_value=False),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch.object(frappe.db, "rollback", side_effect=_record_rollback),
            patch.object(
                api, "_handle_duplicate", side_effect=_record_handle_duplicate
            ),
        ):
            res = api.create_scan("RACE-QR-001")

        self.assertEqual(events, ["rollback", "handle_duplicate"])
        self.assertEqual(res.get("reason"), "duplicate")
        self.assertTrue(res.get("locked"))

    def test_setup_configures_roles_unique_index_defaults_and_workspace_in_erpnextkta(
        self,
    ):
        from erpnextkta.qr_scanner import setup as qr_setup

        settings_doc = MagicMock()
        inserted_roles: list[str] = []

        def _fake_get_doc(data, *args, **kwargs):
            doc = MagicMock()
            if isinstance(data, dict) and data.get("doctype") == "Role":

                def _insert(**_kw):
                    inserted_roles.append(data["role_name"])
                    return doc

                doc.insert.side_effect = _insert
            return doc

        with (
            patch("frappe.reload_doc") as mock_reload,
            patch.object(frappe.db, "exists", return_value=False),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch(
                "frappe.custom.doctype.property_setter.property_setter.make_property_setter"
            ) as mock_prop_setter,
            patch("frappe.get_single", return_value=settings_doc),
            patch.object(frappe.db, "sql", return_value=[]),
            patch.object(frappe.db, "commit"),
            patch.object(qr_setup, "import_file_by_path") as mock_import_file,
        ):
            qr_setup.setup()

        reloaded_targets = [c.args for c in mock_reload.call_args_list]
        self.assertTrue(all(args[0] == "qr_scanner" for args in reloaded_targets))
        self.assertIn(("qr_scanner", "page", "qr_scanner"), reloaded_targets)
        self.assertIn(
            ("qr_scanner", "page", "qr_scanner_locked_users"), reloaded_targets
        )
        self.assertIn(("qr_scanner", "doctype", "qr_scan_record"), reloaded_targets)
        self.assertIn(("qr_scanner", "doctype", "qr_scan_settings"), reloaded_targets)
        self.assertIn(("qr_scanner", "doctype", "qr_scan_lock_log"), reloaded_targets)

        self.assertEqual(inserted_roles, ["QR Scanner User", "QR Scanner Manager"])
        mock_prop_setter.assert_called_once_with(
            "QR Scan Record", "qr_code", "unique", "1", "Check"
        )

        set_calls = {c.args[0]: c.args[1] for c in settings_doc.set.call_args_list}
        self.assertEqual(set_calls.get("expected_qr_length"), 33)
        settings_doc.save.assert_called_once_with(ignore_permissions=True)

        expected_workspace_path = frappe.get_app_path(
            "erpnextkta",
            "qr_scanner",
            "workspace",
            "qr_scanner",
            "qr_scanner.json",
        )
        mock_import_file.assert_called_once_with(
            expected_workspace_path,
            ignore_version=True,
            reset_permissions=False,
            for_sync=True,
        )

    def test_ensure_settings_defaults_does_not_overwrite_explicit_zero_length(self):
        from erpnextkta.qr_scanner import setup as qr_setup

        settings_doc = MagicMock()
        existing_rows = [
            ("success_toast_ms", "1500"),
            ("beep_enabled", "1"),
            ("vibrate_enabled", "1"),
            ("debounce_ms", "800"),
            ("autofocus_back", "1"),
            ("silence_ms", "120"),
            ("lock_on_duplicate", "1"),
            ("consecutive_window_sec", "60"),
            ("loading_enabled", "1"),
            ("ui_cooldown_ms", "1000"),
            ("expected_qr_length", "0"),
        ]

        with (
            patch("frappe.get_single", return_value=settings_doc),
            patch.object(frappe.db, "sql", return_value=existing_rows),
            patch.object(frappe.db, "commit") as mock_commit,
        ):
            qr_setup._ensure_settings_defaults()

        settings_doc.set.assert_not_called()
        settings_doc.save.assert_not_called()
        mock_commit.assert_not_called()

    def test_qr_scan_record_validate_strips_code_and_defaults_sync_status(self):
        from erpnextkta.qr_scanner.doctype.qr_scan_record.qr_scan_record import (
            QRScanRecord,
        )

        blank_doc = QRScanRecord({"doctype": "QR Scan Record", "qr_code": "   "})
        with self.assertRaises(frappe.ValidationError):
            blank_doc.validate()

        valid_doc = QRScanRecord(
            {"doctype": "QR Scan Record", "qr_code": "  ABC-123  "}
        )
        valid_doc.validate()
        self.assertEqual(valid_doc.qr_code, "ABC-123")
        self.assertEqual(valid_doc.qr_sync_status, "Unlinked")

        synced_doc = QRScanRecord(
            {
                "doctype": "QR Scan Record",
                "qr_code": "XYZ-789",
                "qr_sync_status": "Synced",
            }
        )
        synced_doc.validate()
        self.assertEqual(synced_doc.qr_sync_status, "Synced")


@unittest.skipUnless(LIVE_DB_AVAILABLE, "Requires live Frappe site DB")
class TestQRScannerScanAndLock(KTABaseTestCase):
    def _api(self):
        return importlib.import_module("erpnextkta.qr_scanner.api")

    def _ensure_role(self, role_name: str):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc(
                {"doctype": "Role", "role_name": role_name, "desk_access": 1}
            ).insert(ignore_permissions=True)

    def _ensure_test_user(
        self, email: str, first_name: str, last_name: str, roles: list[str]
    ):
        if frappe.db.exists("User", email):
            doc = frappe.get_doc("User", email)
        else:
            doc = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "send_welcome_email": 0,
                    "user_type": "System User",
                }
            )
            doc.insert(ignore_permissions=True)

        doc.set("roles", [{"role": r} for r in roles])
        doc.save(ignore_permissions=True)
        return email

    def _new_qr_code(self) -> str:
        code = f"T{uuid.uuid4().hex}".upper()
        self.assertEqual(len(code), 33)
        self.created_qr_codes.append(code)
        return code

    def _set_settings(self, **kwargs):
        doc = frappe.get_single("QR Scan Settings")
        for key, value in kwargs.items():
            doc.set(key, value)
        doc.save(ignore_permissions=True)
        frappe.db.commit()

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self._ensure_role("QR Scanner User")
        self._ensure_role("QR Scanner Manager")

        self.created_qr_codes: list[str] = []
        self.scanner_user = "test_qr_scanner_u1@example.com"
        self.scanner_user_2 = "test_qr_scanner_u2@example.com"
        self.manager_user = "test_qr_scanner_mgr@example.com"
        self.unprivileged_user = "test_qr_scanner_unpriv@example.com"
        self.test_users = [
            self.scanner_user,
            self.scanner_user_2,
            self.manager_user,
            self.unprivileged_user,
        ]

        self._ensure_test_user(self.scanner_user, "Scanner", "One", ["QR Scanner User"])
        self._ensure_test_user(
            self.scanner_user_2, "Scanner", "Two", ["QR Scanner User"]
        )
        self._ensure_test_user(
            self.manager_user, "Manager", "User", ["QR Scanner Manager"]
        )
        self._ensure_test_user(self.unprivileged_user, "Unpriv", "User", [])

        if not frappe.db.exists("QR Scan Settings", "QR Scan Settings"):
            frappe.get_doc(
                {
                    "doctype": "QR Scan Settings",
                    "lock_on_duplicate": 1,
                    "consecutive_window_sec": 60,
                    "expected_qr_length": 33,
                }
            ).insert(ignore_permissions=True)

        settings = frappe.get_single("QR Scan Settings")
        self._orig_lock_on_duplicate = settings.lock_on_duplicate
        self._orig_consecutive_window_sec = settings.consecutive_window_sec
        self._orig_expected_qr_length = settings.get("expected_qr_length")
        settings.lock_on_duplicate = 1
        settings.consecutive_window_sec = 60
        settings.expected_qr_length = 33
        settings.save(ignore_permissions=True)

        self._orig_qr_integration_enabled = None
        if frappe.db.exists(
            "DocType", "KTA Calisma Karti Settings"
        ) and frappe.get_meta("KTA Calisma Karti Settings").has_field(
            "qr_integration_enabled"
        ):
            ck_settings = frappe.get_single("KTA Calisma Karti Settings")
            self._orig_qr_integration_enabled = ck_settings.get(
                "qr_integration_enabled"
            )
            ck_settings.set("qr_integration_enabled", 0)
            ck_settings.save(ignore_permissions=True)

        for user in self.test_users:
            frappe.db.delete("QR Scan Lock Log", {"locked_user": user})
        frappe.db.commit()

    def tearDown(self):
        frappe.set_user("Administrator")
        for user in self.test_users:
            frappe.db.delete("QR Scan Lock Log", {"locked_user": user})
        if self.created_qr_codes:
            frappe.db.delete(
                "QR Scan Lock Log",
                {"duplicate_qr_code": ["in", self.created_qr_codes]},
            )
            frappe.db.delete(
                "QR Scan Record", {"qr_code": ["in", self.created_qr_codes]}
            )

        if frappe.db.exists("QR Scan Settings", "QR Scan Settings"):
            settings = frappe.get_single("QR Scan Settings")
            settings.lock_on_duplicate = self._orig_lock_on_duplicate
            settings.consecutive_window_sec = self._orig_consecutive_window_sec
            settings.expected_qr_length = self._orig_expected_qr_length
            settings.save(ignore_permissions=True)

        if self._orig_qr_integration_enabled is not None:
            ck_settings = frappe.get_single("KTA Calisma Karti Settings")
            ck_settings.set("qr_integration_enabled", self._orig_qr_integration_enabled)
            ck_settings.save(ignore_permissions=True)

        for user in self.test_users:
            if frappe.db.exists("User", user):
                frappe.delete_doc("User", user, force=True, ignore_permissions=True)
        frappe.db.commit()
        super().tearDown()

    def test_verify_unlock_password_removed(self):
        api_module = self._api()
        self.assertFalse(hasattr(api_module, "verify_unlock_password"))
        self.assertFalse(hasattr(api_module, "_get_settings_password"))

    def test_create_scan_requires_scanner_role(self):
        api_module = self._api()
        frappe.set_user(self.unprivileged_user)
        with self.assertRaises(frappe.PermissionError):
            api_module.create_scan(self._new_qr_code())

        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            api_module.create_scan(self._new_qr_code())

        frappe.set_user(self.manager_user)
        code_mgr = self._new_qr_code()
        res_mgr = api_module.create_scan(code_mgr)
        self.assertTrue(res_mgr.get("ok"))
        self.assertTrue(res_mgr.get("created"))

    def test_valid_scan_and_invalid_length(self):
        api_module = self._api()
        frappe.set_user(self.scanner_user)

        res_short = api_module.create_scan("123")
        self.assertFalse(res_short.get("ok"))
        self.assertFalse(res_short.get("created"))
        self.assertEqual(res_short.get("reason"), "invalid_length")

        res_long = api_module.create_scan("X" * 34)
        self.assertFalse(res_long.get("ok"))
        self.assertEqual(res_long.get("reason"), "invalid_length")

        with self.assertRaises(frappe.ValidationError):
            api_module.create_scan("   ")

        code = self._new_qr_code()
        res_valid = api_module.create_scan(code)
        self.assertTrue(res_valid.get("ok"))
        self.assertTrue(res_valid.get("created"))
        self.assertEqual(res_valid.get("name"), code)
        self.assertEqual(
            frappe.db.get_value("QR Scan Record", code, "scanned_by"),
            self.scanner_user,
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Record", code, "qr_sync_status"),
            "Unlinked",
        )

    def test_expected_qr_length_zero_allows_non_33_char_codes_and_sets_unlinked(
        self,
    ):
        api_module = self._api()
        self._set_settings(expected_qr_length=0)
        frappe.set_user(self.scanner_user)

        client_settings = api_module.get_client_settings()
        self.assertEqual(client_settings.get("expected_qr_length"), 0)

        short_code = f"S{uuid.uuid4().hex[:9]}".upper()
        self.assertEqual(len(short_code), 10)
        self.created_qr_codes.append(short_code)

        res = api_module.create_scan(short_code)
        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("created"))
        self.assertEqual(res.get("name"), short_code)
        self.assertEqual(
            frappe.db.get_value("QR Scan Record", short_code, "qr_sync_status"),
            "Unlinked",
        )

    def test_consecutive_duplicate_same_user_within_window(self):
        api_module = self._api()
        frappe.set_user(self.scanner_user)
        code = self._new_qr_code()

        res1 = api_module.create_scan(code)
        self.assertTrue(res1.get("created"))

        with patch("frappe.publish_realtime", wraps=frappe.publish_realtime) as mock_rt:
            res2 = api_module.create_scan(
                code, client_meta=json.dumps({"device_label": "Zebra-DS22"})
            )

        self.assertTrue(res2.get("ok"))
        self.assertFalse(res2.get("created"))
        self.assertEqual(res2.get("reason"), "duplicate")
        self.assertTrue(res2.get("locked"))

        lock_events = [
            c
            for c in mock_rt.call_args_list
            if c.kwargs.get("event") == "qr_lock_updated"
        ]
        self.assertEqual(len(lock_events), 1)
        self.assertEqual(
            lock_events[0].kwargs.get("room"),
            get_doctype_room("QR Scan Lock Log"),
        )
        self.assertIsNone(lock_events[0].kwargs.get("user"))
        self.assertEqual(
            lock_events[0].kwargs.get("message"),
            {"user": self.scanner_user, "status": "locked"},
        )
        self.assertNotIn("lock_info", lock_events[0].kwargs.get("message", {}))

        lock_info = res2.get("lock_info")
        self.assertIsInstance(lock_info, dict)
        self.assertEqual(lock_info.get("locked_user"), self.scanner_user)
        self.assertEqual(lock_info.get("duplicate_type"), "Consecutive")
        self.assertEqual(lock_info.get("duplicate_qr_code"), code)
        self.assertEqual(lock_info.get("original_scanned_by"), self.scanner_user)
        self.assertEqual(lock_info.get("original_scanned_by_full_name"), "Scanner One")
        self.assertTrue(bool(lock_info.get("original_scan_time")))
        self.assertTrue(bool(lock_info.get("locked_at")))
        self.assertTrue(bool(lock_info.get("name")))

        db_log = frappe.db.get_value(
            "QR Scan Lock Log",
            lock_info["name"],
            [
                "locked_user",
                "status",
                "duplicate_type",
                "duplicate_qr_code",
                "original_scanned_by",
                "original_scan_time",
                "device_label",
            ],
            as_dict=True,
        )
        self.assertIsNotNone(db_log)
        self.assertEqual(db_log.status, "Locked")
        self.assertEqual(db_log.duplicate_type, "Consecutive")
        self.assertEqual(db_log.duplicate_qr_code, code)
        self.assertEqual(db_log.original_scanned_by, self.scanner_user)
        self.assertEqual(db_log.device_label, "Zebra-DS22")
        self.assertTrue(bool(db_log.original_scan_time))

    def test_historical_duplicate_intervening_scan_and_other_user(self):
        api_module = self._api()
        frappe.set_user(self.scanner_user)
        code_a = self._new_qr_code()
        code_b = self._new_qr_code()

        self.assertTrue(api_module.create_scan(code_a).get("created"))
        self.assertTrue(api_module.create_scan(code_b).get("created"))
        res_hist_same = api_module.create_scan(code_a)

        self.assertEqual(res_hist_same.get("reason"), "duplicate")
        self.assertTrue(res_hist_same.get("locked"))
        self.assertEqual(
            res_hist_same.get("lock_info", {}).get("duplicate_type"),
            "Historical",
        )
        self.assertEqual(
            res_hist_same.get("lock_info", {}).get("duplicate_qr_code"), code_a
        )
        self.assertEqual(
            res_hist_same.get("lock_info", {}).get("original_scanned_by"),
            self.scanner_user,
        )

        code_c = self._new_qr_code()
        frappe.set_user(self.manager_user)
        self.assertTrue(api_module.create_scan(code_c).get("created"))

        frappe.set_user(self.scanner_user_2)
        res_hist_other = api_module.create_scan(code_c)
        self.assertEqual(res_hist_other.get("reason"), "duplicate")
        self.assertTrue(res_hist_other.get("locked"))
        lock_info = res_hist_other.get("lock_info") or {}
        self.assertEqual(lock_info.get("duplicate_type"), "Historical")
        self.assertEqual(lock_info.get("duplicate_qr_code"), code_c)
        self.assertEqual(lock_info.get("locked_user"), self.scanner_user_2)
        self.assertEqual(lock_info.get("original_scanned_by"), self.manager_user)
        self.assertEqual(lock_info.get("original_scanned_by_full_name"), "Manager User")

    def test_consecutive_window_expired_and_zero_window(self):
        api_module = self._api()
        self._set_settings(consecutive_window_sec=1)
        frappe.set_user(self.scanner_user)
        code = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code).get("created"))

        frappe.db.set_value(
            "QR Scan Record",
            code,
            "scan_time",
            frappe.utils.add_to_date(frappe.utils.now_datetime(), seconds=-10),
            update_modified=False,
        )
        frappe.db.commit()

        res_expired = api_module.create_scan(code)
        self.assertEqual(res_expired.get("reason"), "duplicate")
        self.assertTrue(res_expired.get("locked"))
        self.assertEqual(
            res_expired.get("lock_info", {}).get("duplicate_type"),
            "Historical",
        )

        frappe.db.delete("QR Scan Lock Log", {"locked_user": self.scanner_user})
        frappe.db.commit()
        self._set_settings(consecutive_window_sec=0)

        res_unlimited = api_module.create_scan(code)
        self.assertEqual(res_unlimited.get("reason"), "duplicate")
        self.assertTrue(res_unlimited.get("locked"))
        self.assertEqual(
            res_unlimited.get("lock_info", {}).get("duplicate_type"),
            "Consecutive",
        )

    def test_lock_on_duplicate_disabled_does_not_lock(self):
        api_module = self._api()
        self._set_settings(lock_on_duplicate=0)
        frappe.set_user(self.scanner_user)
        code_a = self._new_qr_code()
        code_b = self._new_qr_code()

        self.assertTrue(api_module.create_scan(code_a).get("created"))
        res_dup = api_module.create_scan(code_a)
        self.assertTrue(res_dup.get("ok"))
        self.assertFalse(res_dup.get("created"))
        self.assertEqual(res_dup.get("reason"), "duplicate")
        self.assertIs(res_dup.get("locked"), False)
        self.assertNotIn("lock_info", res_dup)

        logs = frappe.get_all(
            "QR Scan Lock Log", filters={"locked_user": self.scanner_user}
        )
        self.assertEqual(len(logs), 0)

        res_next = api_module.create_scan(code_b)
        self.assertTrue(res_next.get("ok"))
        self.assertTrue(res_next.get("created"))

    def test_already_locked_blocks_scan_and_get_client_settings(self):
        api_module = self._api()
        frappe.set_user(self.scanner_user)
        unlocked_settings = api_module.get_client_settings()
        self.assertFalse(unlocked_settings.get("server_locked"))
        self.assertIsNone(unlocked_settings.get("lock_info"))
        self.assertEqual(unlocked_settings.get("consecutive_window_sec"), 60)

        code_a = self._new_qr_code()
        code_b = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_a).get("created"))
        res_dup = api_module.create_scan(code_a)
        lock_info = res_dup.get("lock_info") or {}
        self.assertTrue(res_dup.get("locked"))

        res_blocked = api_module.create_scan(code_b)
        self.assertFalse(res_blocked.get("ok"))
        self.assertFalse(res_blocked.get("created"))
        self.assertEqual(res_blocked.get("reason"), "already_locked")
        self.assertEqual(
            res_blocked.get("lock_info", {}).get("name"), lock_info.get("name")
        )
        self.assertFalse(frappe.db.exists("QR Scan Record", code_b))

        locked_settings = api_module.get_client_settings()
        self.assertTrue(locked_settings.get("server_locked"))
        self.assertEqual(locked_settings.get("consecutive_window_sec"), 60)
        self.assertEqual(
            locked_settings.get("lock_info", {}).get("name"),
            lock_info.get("name"),
        )
        self.assertEqual(
            locked_settings.get("lock_info", {}).get("duplicate_qr_code"),
            code_a,
        )

    def test_unique_validation_error_race_condition(self):
        api_module = self._api()
        orig_exists = frappe.db.exists

        def make_fake_exists(target_code: str):
            def _fake_exists(doctype, dn=None, *args, **kwargs):
                if (
                    doctype == "QR Scan Record"
                    and isinstance(dn, dict)
                    and dn.get("qr_code") == target_code
                ):
                    return False
                return orig_exists(doctype, dn, *args, **kwargs)

            return _fake_exists

        frappe.set_user(self.scanner_user)
        code_1 = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_1).get("created"))

        with patch.object(frappe.db, "exists", side_effect=make_fake_exists(code_1)):
            res_race_1 = api_module.create_scan(code_1)

        self.assertTrue(res_race_1.get("ok"))
        self.assertFalse(res_race_1.get("created"))
        self.assertEqual(res_race_1.get("reason"), "duplicate")
        self.assertTrue(res_race_1.get("locked"))
        lock_info_1 = res_race_1.get("lock_info") or {}
        self.assertEqual(lock_info_1.get("duplicate_qr_code"), code_1)
        self.assertEqual(lock_info_1.get("duplicate_type"), "Consecutive")
        self.assertTrue(
            frappe.db.exists(
                "QR Scan Lock Log",
                {"name": lock_info_1.get("name"), "status": "Locked"},
            )
        )

        frappe.set_user(self.scanner_user_2)
        code_2 = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_2).get("created"))

        orig_insert = Document.insert

        def fake_insert(doc_self, *args, **kwargs):
            if doc_self.doctype == "QR Scan Record" and doc_self.qr_code == code_2:
                raise frappe.UniqueValidationError("QR Scan Record", code_2)
            return orig_insert(doc_self, *args, **kwargs)

        with (
            patch.object(frappe.db, "exists", side_effect=make_fake_exists(code_2)),
            patch.object(Document, "insert", autospec=True, side_effect=fake_insert),
        ):
            res_race_2 = api_module.create_scan(code_2)

        self.assertTrue(res_race_2.get("ok"))
        self.assertFalse(res_race_2.get("created"))
        self.assertEqual(res_race_2.get("reason"), "duplicate")
        self.assertTrue(res_race_2.get("locked"))
        lock_info_2 = res_race_2.get("lock_info") or {}
        self.assertEqual(lock_info_2.get("duplicate_qr_code"), code_2)
        self.assertEqual(lock_info_2.get("duplicate_type"), "Consecutive")
        self.assertTrue(
            frappe.db.exists(
                "QR Scan Lock Log",
                {"name": lock_info_2.get("name"), "status": "Locked"},
            )
        )


@unittest.skipUnless(LIVE_DB_AVAILABLE, "Requires live Frappe site DB")
class TestQRScannerUnlockAndAudit(KTABaseTestCase):
    def _api(self):
        return importlib.import_module("erpnextkta.qr_scanner.api")

    def _ensure_role(self, role_name: str):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc(
                {"doctype": "Role", "role_name": role_name, "desk_access": 1}
            ).insert(ignore_permissions=True)

    def _ensure_test_user(
        self, email: str, first_name: str, last_name: str, roles: list[str]
    ):
        if frappe.db.exists("User", email):
            doc = frappe.get_doc("User", email)
        else:
            doc = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "send_welcome_email": 0,
                    "user_type": "System User",
                }
            )
            doc.insert(ignore_permissions=True)

        doc.set("roles", [{"role": r} for r in roles])
        doc.save(ignore_permissions=True)
        return email

    def _new_qr_code(self) -> str:
        code = f"U{uuid.uuid4().hex}".upper()
        self.assertEqual(len(code), 33)
        self.created_qr_codes.append(code)
        return code

    def _insert_lock_log(
        self,
        locked_user: str,
        status: str = "Locked",
        duplicate_type: str = "Consecutive",
        duplicate_qr_code: str | None = None,
        original_scanned_by: str | None = None,
        original_scan_time=None,
        locked_at=None,
        unlocked_by: str | None = None,
        unlocked_at=None,
        device_label: str | None = None,
    ) -> str:
        doc = frappe.get_doc(
            {
                "doctype": "QR Scan Lock Log",
                "locked_user": locked_user,
                "status": status,
                "locked_at": locked_at or frappe.utils.now_datetime(),
                "duplicate_type": duplicate_type,
                "duplicate_qr_code": duplicate_qr_code,
                "original_scan_time": original_scan_time,
                "original_scanned_by": original_scanned_by,
                "unlocked_by": unlocked_by,
                "unlocked_at": unlocked_at,
                "device_label": device_label,
            }
        )
        doc.insert(ignore_permissions=True)
        frappe.db.commit()
        self.created_lock_logs.append(doc.name)
        return doc.name

    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        self._ensure_role("QR Scanner User")
        self._ensure_role("QR Scanner Manager")

        self.created_qr_codes: list[str] = []
        self.created_lock_logs: list[str] = []
        self.scanner_user = "test_qr_unlock_u1@example.com"
        self.scanner_user_2 = "test_qr_unlock_u2@example.com"
        self.manager_user = "test_qr_unlock_mgr@example.com"
        self.unprivileged_user = "test_qr_unlock_unpriv@example.com"
        self.test_users = [
            self.scanner_user,
            self.scanner_user_2,
            self.manager_user,
            self.unprivileged_user,
        ]

        self._ensure_test_user(self.scanner_user, "Unlock", "One", ["QR Scanner User"])
        self._ensure_test_user(
            self.scanner_user_2, "Unlock", "Two", ["QR Scanner User"]
        )
        self._ensure_test_user(
            self.manager_user, "Unlock", "Manager", ["QR Scanner Manager"]
        )
        self._ensure_test_user(self.unprivileged_user, "Unlock", "Unpriv", [])

        if not frappe.db.exists("QR Scan Settings", "QR Scan Settings"):
            frappe.get_doc(
                {
                    "doctype": "QR Scan Settings",
                    "lock_on_duplicate": 1,
                    "consecutive_window_sec": 60,
                    "expected_qr_length": 33,
                }
            ).insert(ignore_permissions=True)

        settings = frappe.get_single("QR Scan Settings")
        self._orig_lock_on_duplicate = settings.lock_on_duplicate
        self._orig_consecutive_window_sec = settings.consecutive_window_sec
        self._orig_expected_qr_length = settings.get("expected_qr_length")
        settings.lock_on_duplicate = 1
        settings.consecutive_window_sec = 60
        settings.expected_qr_length = 33
        settings.save(ignore_permissions=True)

        self._orig_qr_integration_enabled = None
        if frappe.db.exists(
            "DocType", "KTA Calisma Karti Settings"
        ) and frappe.get_meta("KTA Calisma Karti Settings").has_field(
            "qr_integration_enabled"
        ):
            ck_settings = frappe.get_single("KTA Calisma Karti Settings")
            self._orig_qr_integration_enabled = ck_settings.get(
                "qr_integration_enabled"
            )
            ck_settings.set("qr_integration_enabled", 0)
            ck_settings.save(ignore_permissions=True)

        for user in self.test_users:
            frappe.db.delete("QR Scan Lock Log", {"locked_user": user})
        frappe.db.commit()

    def tearDown(self):
        frappe.set_user("Administrator")
        if self.created_lock_logs:
            frappe.db.delete(
                "QR Scan Lock Log", {"name": ["in", self.created_lock_logs]}
            )
        for user in self.test_users:
            frappe.db.delete("QR Scan Lock Log", {"locked_user": user})
        if self.created_qr_codes:
            frappe.db.delete(
                "QR Scan Lock Log",
                {"duplicate_qr_code": ["in", self.created_qr_codes]},
            )
            frappe.db.delete(
                "QR Scan Record", {"qr_code": ["in", self.created_qr_codes]}
            )

        if frappe.db.exists("QR Scan Settings", "QR Scan Settings"):
            settings = frappe.get_single("QR Scan Settings")
            settings.lock_on_duplicate = self._orig_lock_on_duplicate
            settings.consecutive_window_sec = self._orig_consecutive_window_sec
            settings.expected_qr_length = self._orig_expected_qr_length
            settings.save(ignore_permissions=True)

        if self._orig_qr_integration_enabled is not None:
            ck_settings = frappe.get_single("KTA Calisma Karti Settings")
            ck_settings.set("qr_integration_enabled", self._orig_qr_integration_enabled)
            ck_settings.save(ignore_permissions=True)

        for user in self.test_users:
            if frappe.db.exists("User", user):
                frappe.delete_doc("User", user, force=True, ignore_permissions=True)
        frappe.db.commit()
        super().tearDown()

    def test_get_lock_status_readonly(self):
        api_module = self._api()
        frappe.set_user(self.unprivileged_user)
        with self.assertRaises(frappe.PermissionError):
            api_module.get_lock_status()

        frappe.set_user("Guest")
        with self.assertRaises(frappe.PermissionError):
            api_module.get_lock_status()

        frappe.set_user(self.scanner_user)
        res_unlocked = api_module.get_lock_status()
        self.assertEqual(res_unlocked, {"locked": False, "lock_info": None})

        frappe.set_user(self.scanner_user_2)
        code_other = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_other).get("created"))
        self.assertTrue(api_module.create_scan(code_other).get("locked"))

        frappe.set_user(self.scanner_user)
        self.assertEqual(
            api_module.get_lock_status(), {"locked": False, "lock_info": None}
        )

        code = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code).get("created"))
        dup_res = api_module.create_scan(code)
        self.assertTrue(dup_res.get("locked"))
        lock_name = dup_res["lock_info"]["name"]

        before_row = frappe.db.get_value(
            "QR Scan Lock Log",
            lock_name,
            ["status", "modified", "unlocked_by", "unlocked_at"],
            as_dict=True,
        )
        before_count = frappe.db.count(
            "QR Scan Lock Log", {"locked_user": self.scanner_user}
        )

        res_locked = api_module.get_lock_status()
        res_locked_2 = api_module.get_lock_status()

        self.assertEqual(res_locked, res_locked_2)
        self.assertIs(res_locked.get("locked"), True)
        info = res_locked.get("lock_info") or {}
        self.assertEqual(info.get("name"), lock_name)
        self.assertEqual(info.get("locked_user"), self.scanner_user)
        self.assertEqual(info.get("duplicate_type"), "Consecutive")
        self.assertEqual(info.get("duplicate_qr_code"), code)
        self.assertEqual(info.get("original_scanned_by"), self.scanner_user)
        self.assertEqual(info.get("original_scanned_by_full_name"), "Unlock One")
        self.assertTrue(bool(info.get("locked_at")))
        self.assertTrue(bool(info.get("original_scan_time")))

        after_row = frappe.db.get_value(
            "QR Scan Lock Log",
            lock_name,
            ["status", "modified", "unlocked_by", "unlocked_at"],
            as_dict=True,
        )
        after_count = frappe.db.count(
            "QR Scan Lock Log", {"locked_user": self.scanner_user}
        )
        self.assertEqual(before_count, after_count)
        self.assertEqual(before_row, after_row)

    def test_get_locked_users_and_history_permissions_and_enrichment(self):
        api_module = self._api()
        frappe.set_user(self.scanner_user)
        code_1 = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_1).get("created"))
        dup_1 = api_module.create_scan(
            code_1, client_meta=json.dumps({"device_label": "Bay-A"})
        )
        lock_1_name = dup_1["lock_info"]["name"]

        frappe.set_user("Administrator")
        code_hist = self._new_qr_code()
        frappe.set_user(self.manager_user)
        self.assertTrue(api_module.create_scan(code_hist).get("created"))
        frappe.set_user("Administrator")
        unlocked_name = self._insert_lock_log(
            locked_user=self.scanner_user_2,
            status="Unlocked",
            duplicate_type="Historical",
            duplicate_qr_code=code_hist,
            original_scanned_by=self.manager_user,
            original_scan_time=frappe.utils.add_to_date(
                frappe.utils.now_datetime(), minutes=-10
            ),
            locked_at=frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=-5),
            unlocked_by=self.manager_user,
            unlocked_at=frappe.utils.add_to_date(
                frappe.utils.now_datetime(), minutes=-4
            ),
        )
        legacy_name = self._insert_lock_log(
            locked_user=self.scanner_user_2,
            status="Locked",
            duplicate_type="Legacy",
            duplicate_qr_code=None,
            original_scanned_by=None,
            locked_at=frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=-2),
        )

        for non_mgr in (self.scanner_user, self.unprivileged_user, "Guest"):
            frappe.set_user(non_mgr)
            self.assertEqual(api_module.get_locked_users(), [])
            self.assertEqual(api_module.get_lock_history(), [])

        self.assertIsInstance(api_module._ACTIVE_LOCK_LOG_FIELDS, tuple)
        self.assertNotIn("unlocked_by", api_module._ACTIVE_LOCK_LOG_FIELDS)
        self.assertNotIn("unlocked_at", api_module._ACTIVE_LOCK_LOG_FIELDS)

        frappe.set_user(self.manager_user)
        locked_rows = api_module.get_locked_users()
        test_locked = {
            r["name"]: r for r in locked_rows if r.get("locked_user") in self.test_users
        }
        self.assertEqual(set(test_locked.keys()), {lock_1_name, legacy_name})

        row_1 = test_locked[lock_1_name]
        self.assertEqual(row_1.get("locked_user"), self.scanner_user)
        self.assertEqual(row_1.get("locked_user_full_name"), "Unlock One")
        self.assertEqual(row_1.get("original_scanned_by"), self.scanner_user)
        self.assertEqual(row_1.get("original_scanned_by_full_name"), "Unlock One")
        self.assertEqual(row_1.get("duplicate_type"), "Consecutive")
        self.assertEqual(row_1.get("duplicate_qr_code"), code_1)
        self.assertEqual(row_1.get("device_label"), "Bay-A")
        self.assertTrue(bool(row_1.get("locked_at")))
        self.assertNotIn("unlocked_by", row_1)
        self.assertNotIn("unlocked_at", row_1)

        row_legacy = test_locked[legacy_name]
        self.assertEqual(row_legacy.get("locked_user_full_name"), "Unlock Two")
        self.assertIsNone(row_legacy.get("original_scanned_by_full_name"))
        self.assertEqual(row_legacy.get("duplicate_type"), "Legacy")
        self.assertIsNone(row_legacy.get("duplicate_qr_code"))

        with patch("frappe.get_all", wraps=frappe.get_all) as mock_get_all:
            history_rows = api_module.get_lock_history()
        user_queries = [c for c in mock_get_all.call_args_list if c.args[0] == "User"]
        self.assertEqual(len(user_queries), 1)
        test_history = {
            r["name"]: r
            for r in history_rows
            if r.get("locked_user") in self.test_users
        }
        self.assertEqual(
            set(test_history.keys()),
            {lock_1_name, legacy_name, unlocked_name},
        )

        hist_unlocked = test_history[unlocked_name]
        self.assertEqual(hist_unlocked.get("status"), "Unlocked")
        self.assertEqual(hist_unlocked.get("locked_user_full_name"), "Unlock Two")
        self.assertEqual(
            hist_unlocked.get("original_scanned_by_full_name"),
            "Unlock Manager",
        )
        self.assertEqual(hist_unlocked.get("unlocked_by"), self.manager_user)
        self.assertEqual(hist_unlocked.get("unlocked_by_full_name"), "Unlock Manager")
        self.assertEqual(hist_unlocked.get("duplicate_type"), "Historical")
        self.assertEqual(hist_unlocked.get("duplicate_qr_code"), code_hist)
        self.assertTrue(bool(hist_unlocked.get("locked_at")))
        self.assertTrue(bool(hist_unlocked.get("unlocked_at")))

        hist_active = test_history[lock_1_name]
        self.assertEqual(hist_active.get("status"), "Locked")
        self.assertIsNone(hist_active.get("unlocked_by_full_name"))
        self.assertIsNone(hist_active.get("unlocked_at"))

    def test_get_lock_history_limit_clamping(self):
        api_module = self._api()
        frappe.set_user("Administrator")
        for idx in range(3):
            self._insert_lock_log(
                locked_user=self.scanner_user,
                status="Unlocked" if idx < 2 else "Locked",
                duplicate_type="Legacy",
                locked_at=frappe.utils.add_to_date(
                    frappe.utils.now_datetime(), minutes=-(10 - idx)
                ),
            )

        frappe.set_user(self.manager_user)
        self.assertEqual(len(api_module.get_lock_history(0)), 1)
        self.assertEqual(len(api_module.get_lock_history(-5)), 1)
        self.assertEqual(len(api_module.get_lock_history(2)), 2)

        with patch("frappe.get_all", wraps=frappe.get_all) as mock_get_all:
            res_huge = api_module.get_lock_history(9999)
            self.assertGreaterEqual(len(res_huge), 3)
            lock_log_calls = [
                c
                for c in mock_get_all.call_args_list
                if c.args[0] == "QR Scan Lock Log"
            ]
            self.assertEqual(len(lock_log_calls), 1)
            self.assertEqual(lock_log_calls[0].kwargs.get("limit_page_length"), 200)

            mock_get_all.reset_mock()
            res_bad = api_module.get_lock_history("abc")
            self.assertGreaterEqual(len(res_bad), 3)
            lock_log_calls = [
                c
                for c in mock_get_all.call_args_list
                if c.args[0] == "QR Scan Lock Log"
            ]
            self.assertEqual(lock_log_calls[0].kwargs.get("limit_page_length"), 50)

            mock_get_all.reset_mock()
            res_none = api_module.get_lock_history(None)
            self.assertGreaterEqual(len(res_none), 3)
            lock_log_calls = [
                c
                for c in mock_get_all.call_args_list
                if c.args[0] == "QR Scan Lock Log"
            ]
            self.assertEqual(lock_log_calls[0].kwargs.get("limit_page_length"), 50)

    def test_remote_unlock_closes_all_open_locks_and_permits_manager_self_unlock(
        self,
    ):
        api_module = self._api()
        frappe.set_user(self.scanner_user)
        code_1 = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_1).get("created"))
        dup_res = api_module.create_scan(code_1)
        open_lock_1 = dup_res["lock_info"]["name"]

        frappe.set_user("Administrator")
        open_lock_2 = self._insert_lock_log(
            locked_user=self.scanner_user,
            status="Locked",
            duplicate_type="Legacy",
            locked_at=frappe.utils.add_to_date(frappe.utils.now_datetime(), seconds=-5),
        )
        old_unlocked_at = frappe.utils.add_to_date(
            frappe.utils.now_datetime(), hours=-1
        )
        old_unlocked = self._insert_lock_log(
            locked_user=self.scanner_user,
            status="Unlocked",
            duplicate_type="Legacy",
            locked_at=frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-2),
            unlocked_by="Administrator",
            unlocked_at=old_unlocked_at,
        )

        for non_mgr in (self.scanner_user, self.unprivileged_user, "Guest"):
            frappe.set_user(non_mgr)
            res_denied = api_module.remote_unlock(self.scanner_user)
            self.assertFalse(res_denied.get("ok"))

        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", open_lock_1, "status"),
            "Locked",
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", open_lock_2, "status"),
            "Locked",
        )

        frappe.set_user(self.manager_user)
        with patch("frappe.publish_realtime", wraps=frappe.publish_realtime) as mock_rt:
            res_ok = api_module.remote_unlock(self.scanner_user, lock_name=open_lock_1)

        self.assertTrue(res_ok.get("ok"))

        for lock_name in (open_lock_1, open_lock_2):
            row = frappe.db.get_value(
                "QR Scan Lock Log",
                lock_name,
                ["status", "unlocked_by", "unlocked_at"],
                as_dict=True,
            )
            self.assertEqual(row.status, "Unlocked")
            self.assertEqual(row.unlocked_by, self.manager_user)
            self.assertTrue(bool(row.unlocked_at))

        old_row = frappe.db.get_value(
            "QR Scan Lock Log",
            old_unlocked,
            ["status", "unlocked_by"],
            as_dict=True,
        )
        self.assertEqual(old_row.status, "Unlocked")
        self.assertEqual(old_row.unlocked_by, "Administrator")

        remote_events = [
            c
            for c in mock_rt.call_args_list
            if c.kwargs.get("event") == "qr_unlock_remote"
        ]
        updated_events = [
            c
            for c in mock_rt.call_args_list
            if c.kwargs.get("event") == "qr_lock_updated"
        ]
        self.assertEqual(len(remote_events), 1)
        self.assertEqual(remote_events[0].kwargs.get("user"), self.scanner_user)
        self.assertIsNone(remote_events[0].kwargs.get("room"))
        self.assertEqual(
            remote_events[0].kwargs.get("message"),
            {"user": self.scanner_user, "status": "unlocked"},
        )
        self.assertEqual(len(updated_events), 1)
        self.assertEqual(
            updated_events[0].kwargs.get("room"),
            get_doctype_room("QR Scan Lock Log"),
        )
        self.assertIsNone(updated_events[0].kwargs.get("user"))
        self.assertEqual(
            updated_events[0].kwargs.get("message"),
            {"user": self.scanner_user, "status": "unlocked"},
        )
        self.assertNotIn("lock_info", updated_events[0].kwargs.get("message", {}))

        frappe.set_user(self.scanner_user)
        self.assertEqual(
            api_module.get_lock_status(), {"locked": False, "lock_info": None}
        )
        self.assertTrue(api_module.create_scan(self._new_qr_code()).get("created"))

        frappe.set_user(self.manager_user)
        mgr_code = self._new_qr_code()
        self.assertTrue(api_module.create_scan(mgr_code).get("created"))
        mgr_dup = api_module.create_scan(mgr_code)
        self.assertTrue(mgr_dup.get("locked"))
        mgr_lock_name = mgr_dup["lock_info"]["name"]

        res_self = api_module.remote_unlock(self.manager_user)
        self.assertTrue(res_self.get("ok"))
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", mgr_lock_name, "status"),
            "Unlocked",
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", mgr_lock_name, "unlocked_by"),
            self.manager_user,
        )
        self.assertEqual(
            api_module.get_lock_status(), {"locked": False, "lock_info": None}
        )

        res_already = api_module.remote_unlock(self.scanner_user)
        self.assertFalse(res_already.get("ok"))

    def test_remote_unlock_validates_inputs_and_survives_realtime_error(self):
        api_module = self._api()
        frappe.set_user(self.scanner_user)
        code_a = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_a).get("created"))
        lock_a = api_module.create_scan(code_a)["lock_info"]["name"]

        frappe.set_user(self.scanner_user_2)
        code_b = self._new_qr_code()
        self.assertTrue(api_module.create_scan(code_b).get("created"))
        lock_b = api_module.create_scan(code_b)["lock_info"]["name"]

        frappe.set_user(self.manager_user)
        self.assertFalse(api_module.remote_unlock("").get("ok"))
        self.assertFalse(
            api_module.remote_unlock("missing_qr_user@example.com").get("ok")
        )

        res_mismatch = api_module.remote_unlock(self.scanner_user, lock_name=lock_b)
        self.assertFalse(res_mismatch.get("ok"))
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_a, "status"), "Locked"
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_b, "status"), "Locked"
        )

        def fail_post_commit_realtime(*args, **kwargs):
            if not kwargs.get("after_commit"):
                raise RuntimeError("redis down")

        with patch(
            "frappe.publish_realtime", side_effect=fail_post_commit_realtime
        ) as mock_rt:
            res_rt_err = api_module.remote_unlock(self.scanner_user)

        self.assertTrue(res_rt_err.get("ok"))
        post_commit_events = [
            c.kwargs.get("event")
            for c in mock_rt.call_args_list
            if not c.kwargs.get("after_commit")
        ]
        self.assertEqual(post_commit_events, ["qr_unlock_remote", "qr_lock_updated"])
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_a, "status"),
            "Unlocked",
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_a, "unlocked_by"),
            self.manager_user,
        )

    def test_remote_unlock_uses_for_update_and_skips_already_unlocked_rows(
        self,
    ):
        api_module = self._api()
        frappe.set_user("Administrator")
        lock_1 = self._insert_lock_log(
            locked_user=self.scanner_user,
            status="Locked",
            duplicate_type="Legacy",
        )
        lock_2 = self._insert_lock_log(
            locked_user=self.scanner_user,
            status="Locked",
            duplicate_type="Legacy",
        )

        frappe.set_user(self.manager_user)
        orig_get_values = frappe.db.get_values
        orig_get_doc = frappe.get_doc
        get_doc_for_update_calls: list[tuple[str, bool | None]] = []

        def wrapped_get_doc(*args, **kwargs):
            doc = orig_get_doc(*args, **kwargs)
            if len(args) >= 2 and args[0] == "QR Scan Lock Log":
                get_doc_for_update_calls.append((args[1], kwargs.get("for_update")))
                if args[1] == lock_1:
                    doc.status = "Unlocked"
                    doc.unlocked_by = "Administrator"
            return doc

        with (
            patch.object(
                frappe.db, "get_values", wraps=orig_get_values
            ) as mock_get_values,
            patch("frappe.get_doc", side_effect=wrapped_get_doc),
            patch("frappe.publish_realtime", wraps=frappe.publish_realtime) as mock_rt,
        ):
            res_partial = api_module.remote_unlock(self.scanner_user)

        self.assertTrue(res_partial.get("ok"))
        lock_queries = [
            c
            for c in mock_get_values.call_args_list
            if (
                (c.args and c.args[0] == "QR Scan Lock Log")
                or c.kwargs.get("doctype") == "QR Scan Lock Log"
            )
            and c.kwargs.get("filters")
            == {"locked_user": self.scanner_user, "status": "Locked"}
            and c.kwargs.get("pluck") is True
            and c.kwargs.get("for_update") is True
        ]
        self.assertEqual(len(lock_queries), 1)
        self.assertIn((lock_1, True), get_doc_for_update_calls)
        self.assertIn((lock_2, True), get_doc_for_update_calls)
        self.assertTrue(all(fu is True for _, fu in get_doc_for_update_calls))
        self.assertEqual(
            {
                c.kwargs.get("event")
                for c in mock_rt.call_args_list
                if not c.kwargs.get("after_commit")
            },
            {"qr_unlock_remote", "qr_lock_updated"},
        )

        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_1, "status"), "Locked"
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_2, "status"),
            "Unlocked",
        )
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_2, "unlocked_by"),
            self.manager_user,
        )

        def wrapped_get_doc_all_unlocked(*args, **kwargs):
            doc = orig_get_doc(*args, **kwargs)
            if len(args) >= 2 and args[0] == "QR Scan Lock Log" and args[1] == lock_1:
                doc.status = "Unlocked"
            return doc

        with (
            patch("frappe.get_doc", side_effect=wrapped_get_doc_all_unlocked),
            patch(
                "frappe.publish_realtime", wraps=frappe.publish_realtime
            ) as mock_rt_none,
        ):
            res_none = api_module.remote_unlock(self.scanner_user)

        self.assertFalse(res_none.get("ok"))
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_1, "status"), "Locked"
        )
        self.assertEqual(mock_rt_none.call_count, 0)


class _FakeScannerIntegrationDB:
    """Transactional behavioral harness bridging _FakeQRDB with QR Scanner DocTypes."""

    def __init__(self, uoms: set[str] | None = None):
        from erpnextkta.kta_calisma_karti.tests.test_qr_sync import _FakeQRDB

        self._base = _FakeQRDB(uoms=uoms)
        self.scan_records: dict[str, dict] = {}
        self.lock_logs: dict[str, dict] = {}
        self.qr_settings: dict[str, object] = {
            "success_toast_ms": 1500,
            "beep_enabled": 1,
            "vibrate_enabled": 1,
            "debounce_ms": 800,
            "autofocus_back": 1,
            "silence_ms": 120,
            "lock_on_duplicate": 1,
            "consecutive_window_sec": 60,
            "loading_enabled": 1,
            "ui_cooldown_ms": 1000,
            "expected_qr_length": 33,
        }
        self.user_roles: dict[str, list[str]] = {
            "Administrator": ["System Manager"],
        }
        self.msgprint_calls: list[tuple[tuple, dict]] = []
        self._lock_seq: int = 0
        self.fail_next_scan_insert: Exception | None = None
        self._committed_snapshot = self._take_snapshot()

    def __getattr__(self, name):
        return getattr(self._base, name)

    def _take_snapshot(self) -> dict:
        return {
            "cards": copy.deepcopy(self._base.cards),
            "work_orders": copy.deepcopy(self._base.work_orders),
            "scan_records": copy.deepcopy(self.scan_records),
            "lock_logs": copy.deepcopy(self.lock_logs),
        }

    def snapshot_commit(self) -> None:
        self._committed_snapshot = self._take_snapshot()

    def restore_committed_snapshot(self) -> None:
        self._base.cards = copy.deepcopy(self._committed_snapshot["cards"])
        self._base.work_orders = copy.deepcopy(self._committed_snapshot["work_orders"])
        self.scan_records = copy.deepcopy(self._committed_snapshot["scan_records"])
        self.lock_logs = copy.deepcopy(self._committed_snapshot["lock_logs"])
        self._base._savepoint_snapshots.clear()

    def add_user(self, email: str, full_name: str, roles: list[str]) -> None:
        self._base.users[email] = {
            "name": email,
            "full_name": full_name,
            "enabled": 1,
        }
        self.user_roles[email] = list(roles)

    def _build_scan_doc(self, raw: dict, *, is_new: bool = False):
        from erpnextkta.qr_scanner.doctype.qr_scan_record.qr_scan_record import (
            QRScanRecord,
        )

        payload = copy.deepcopy(raw)
        if not is_new and payload.get("name") in self.scan_records:
            before_snapshot = copy.deepcopy(self.scan_records[payload["name"]])
        else:
            before_snapshot = None

        doc = QRScanRecord(payload)
        doc._doc_before_save = (
            SimpleNamespace(**before_snapshot) if before_snapshot else None
        )
        if is_new:
            doc.__islocal = 1

        def _persist():
            stored = {
                k: copy.deepcopy(v)
                for k, v in doc.__dict__.items()
                if not k.startswith("_") and k != "flags"
            }
            stored["doctype"] = "QR Scan Record"
            self.scan_records[doc.name] = stored

        def _insert(**_kwargs):
            doc.flags.in_insert = True
            try:
                doc.name = (doc.get("qr_code") or "").strip() or doc.get("name")
                doc.validate()
                if self.fail_next_scan_insert is not None:
                    exc = self.fail_next_scan_insert
                    self.fail_next_scan_insert = None
                    raise exc
                if doc.name in self.scan_records:
                    raise frappe.UniqueValidationError("QR Scan Record", doc.name)
                if not doc.get("scan_time"):
                    doc.scan_time = now_datetime()
                if not doc.get("creation"):
                    doc.creation = now_datetime()
                doc.__islocal = 0
                _persist()
                if hasattr(doc, "on_update"):
                    doc.on_update()
                return doc
            finally:
                doc.flags.in_insert = False

        def _save(ignore_permissions: bool = False, **_kwargs):
            if not ignore_permissions:
                roles = set(self.user_roles.get(frappe.session.user, []))
                if not (roles & {"System Manager", "QR Scanner Manager"}):
                    frappe.throw(
                        "Not permitted to update QR Scan Record",
                        frappe.PermissionError,
                    )
            if doc.name in self.scan_records:
                doc._doc_before_save = SimpleNamespace(
                    **copy.deepcopy(self.scan_records[doc.name])
                )
            doc.validate()
            _persist()
            if hasattr(doc, "on_update"):
                doc.on_update()
            doc._doc_before_save = SimpleNamespace(
                **copy.deepcopy(self.scan_records[doc.name])
            )
            return doc

        def _db_set(fieldname, value=None, update_modified: bool = True, **_kwargs):
            if isinstance(fieldname, dict):
                for k, v in fieldname.items():
                    setattr(doc, k, v)
                    if doc.name in self.scan_records:
                        self.scan_records[doc.name][k] = v
            else:
                setattr(doc, fieldname, value)
                if doc.name in self.scan_records:
                    self.scan_records[doc.name][fieldname] = value

        def _delete(ignore_permissions: bool = False, **_kwargs):
            return self._delete_scan_record(
                doc.name, ignore_permissions=ignore_permissions
            )

        doc.insert = _insert
        doc.save = _save
        doc.db_set = _db_set
        doc.delete = _delete
        return doc

    def _delete_scan_record(self, name: str, ignore_permissions: bool = False) -> None:
        from erpnextkta import hooks

        if not ignore_permissions:
            roles = set(self.user_roles.get(frappe.session.user, []))
            if not (roles & {"System Manager", "QR Scanner Manager"}):
                frappe.throw(
                    "Not permitted to delete QR Scan Record",
                    frappe.PermissionError,
                )

        if name not in self.scan_records:
            raise frappe.DoesNotExistError(name)

        ignore_links = set(getattr(hooks, "ignore_links_on_delete", []) or [])
        if "QR Scan Lock Log" not in ignore_links:
            for log in self.lock_logs.values():
                if log.get("duplicate_qr_code") == name:
                    raise frappe.ValidationError(
                        f"Cannot delete {name}: linked with QR Scan Lock Log"
                    )

        doc = self._build_scan_doc(self.scan_records[name], is_new=False)
        if hasattr(doc, "on_trash"):
            doc.on_trash()
        self.scan_records.pop(name, None)

    def _build_lock_doc(self, raw: dict):
        doc = Document(copy.deepcopy(raw))

        def _insert(**_kwargs):
            self._lock_seq += 1
            doc.name = f"QRLOCK-2026-{self._lock_seq:05d}"
            if not doc.get("locked_at"):
                doc.locked_at = now_datetime()
            if not doc.get("creation"):
                doc.creation = now_datetime()
            stored = {
                k: copy.deepcopy(v)
                for k, v in doc.__dict__.items()
                if not k.startswith("_") and k != "flags"
            }
            stored["doctype"] = "QR Scan Lock Log"
            self.lock_logs[doc.name] = stored
            return doc

        def _save(**_kwargs):
            stored = {
                k: copy.deepcopy(v)
                for k, v in doc.__dict__.items()
                if not k.startswith("_") and k != "flags"
            }
            stored["doctype"] = "QR Scan Lock Log"
            self.lock_logs[doc.name] = stored
            return doc

        doc.insert = _insert
        doc.save = _save
        return doc

    @contextmanager
    def patch_frappe(self):
        with self._base.patch_frappe():
            base_get_single_value = frappe.db.get_single_value
            base_exists = frappe.db.exists
            base_get_value = frappe.db.get_value
            base_get_all = frappe.get_all
            base_get_doc = frappe.get_doc
            base_commit = frappe.db.commit
            base_rollback = frappe.db.rollback

            def _get_single_value(doctype, fieldname):
                if doctype == "QR Scan Settings":
                    return self.qr_settings.get(fieldname)
                return base_get_single_value(doctype, fieldname)

            def _exists(doctype, filters=None):
                if doctype == "QR Scan Record":
                    if isinstance(filters, dict):
                        return any(
                            self._base._matches(r, filters)
                            for r in self.scan_records.values()
                        )
                    return filters in self.scan_records
                if doctype == "QR Scan Lock Log":
                    if isinstance(filters, dict):
                        return any(
                            self._base._matches(r, filters)
                            for r in self.lock_logs.values()
                        )
                    return filters in self.lock_logs
                if doctype == "User":
                    return filters in self._base.users
                if doctype == "QR Scan Settings":
                    return True
                return base_exists(doctype, filters)

            def _get_value(
                doctype,
                filters,
                fieldname=None,
                as_dict=False,
                for_update=False,
                **_kw,
            ):
                if doctype == "QR Scan Record":
                    if isinstance(filters, str):
                        row = self.scan_records.get(filters)
                    else:
                        row = next(
                            (
                                r
                                for r in self.scan_records.values()
                                if self._base._matches(r, filters)
                            ),
                            None,
                        )
                    if not row:
                        return None
                    if fieldname is None:
                        return frappe._dict(row) if as_dict else row.get("name")
                    if isinstance(fieldname, (list, tuple)):
                        data = {f: row.get(f) for f in fieldname}
                        return frappe._dict(data) if as_dict else tuple(data.values())
                    return row.get(fieldname)

                if doctype == "QR Scan Lock Log":
                    if isinstance(filters, str):
                        row = self.lock_logs.get(filters)
                    else:
                        row = next(
                            (
                                r
                                for r in self.lock_logs.values()
                                if self._base._matches(r, filters)
                            ),
                            None,
                        )
                    if not row:
                        return None
                    if isinstance(fieldname, (list, tuple)):
                        data = {f: row.get(f) for f in fieldname}
                        return frappe._dict(data) if as_dict else tuple(data.values())
                    return row.get(fieldname)

                return base_get_value(
                    doctype,
                    filters,
                    fieldname=fieldname,
                    as_dict=as_dict,
                    for_update=for_update,
                    **_kw,
                )

            def _get_values(
                doctype,
                filters=None,
                fieldname=None,
                pluck=False,
                order_by=None,
                **_kw,
            ):
                if doctype == "QR Scan Lock Log":
                    rows = [
                        r
                        for r in self.lock_logs.values()
                        if self._base._matches(r, filters)
                    ]
                    if order_by == "name asc":
                        rows.sort(key=lambda r: r.get("name") or "")
                    if pluck and isinstance(fieldname, str):
                        return [r.get(fieldname) for r in rows]
                    return [frappe._dict(r) for r in rows]
                return []

            def _get_all(
                doctype,
                filters=None,
                fields=None,
                order_by=None,
                limit=None,
                limit_page_length=None,
                **_kw,
            ):
                if doctype == "QR Scan Record":
                    rows = [
                        frappe._dict(copy.deepcopy(r))
                        for r in self.scan_records.values()
                        if self._base._matches(r, filters)
                    ]
                    if order_by and "creation desc" in order_by:
                        rows.sort(
                            key=lambda r: str(r.get("creation") or ""),
                            reverse=True,
                        )
                    eff_limit = limit if limit is not None else limit_page_length
                    return rows[:eff_limit] if eff_limit is not None else rows

                if doctype == "QR Scan Lock Log":
                    rows = [
                        frappe._dict(copy.deepcopy(r))
                        for r in self.lock_logs.values()
                        if self._base._matches(r, filters)
                    ]
                    if order_by and "desc" in order_by:
                        rows.sort(
                            key=lambda r: str(r.get("locked_at") or ""),
                            reverse=True,
                        )
                    eff_limit = limit if limit is not None else limit_page_length
                    return rows[:eff_limit] if eff_limit is not None else rows

                if doctype == "User":
                    rows = [
                        frappe._dict(copy.deepcopy(u))
                        for u in self._base.users.values()
                        if self._base._matches(u, filters)
                    ]
                    return rows

                return base_get_all(
                    doctype,
                    filters=filters,
                    fields=fields,
                    order_by=order_by,
                    limit=limit,
                    limit_page_length=limit_page_length,
                    **_kw,
                )

            def _get_doc(arg0, arg1=None, **kwargs):
                if isinstance(arg0, dict):
                    dt = arg0.get("doctype")
                    if dt == "QR Scan Record":
                        return self._build_scan_doc(arg0, is_new=True)
                    if dt == "QR Scan Lock Log":
                        return self._build_lock_doc(arg0)
                    return Document(arg0)
                if arg0 == "QR Scan Record":
                    if arg1 not in self.scan_records:
                        raise frappe.DoesNotExistError(arg1)
                    return self._build_scan_doc(self.scan_records[arg1], is_new=False)
                if arg0 == "QR Scan Lock Log":
                    if arg1 not in self.lock_logs:
                        raise frappe.DoesNotExistError(arg1)
                    return self._build_lock_doc(self.lock_logs[arg1])
                return base_get_doc(arg0, arg1, **kwargs)

            def _get_single(doctype):
                if doctype == "QR Scan Settings":
                    return Document({"doctype": doctype, **self.qr_settings})
                if doctype == "KTA Calisma Karti Settings":
                    return Document({"doctype": doctype, **self._base.settings})
                return Document({"doctype": doctype})

            def _delete_doc(doctype, name, ignore_permissions=False, **_kwargs):
                if doctype == "QR Scan Record":
                    self._delete_scan_record(
                        name, ignore_permissions=bool(ignore_permissions)
                    )

            def _get_roles(user=None):
                target = user or frappe.session.user
                return list(self.user_roles.get(target, []))

            def _msgprint(*args, **kwargs):
                self.msgprint_calls.append((args, kwargs))

            def _commit():
                self.snapshot_commit()
                base_commit()

            def _rollback(save_point=None, **_kwargs):
                if save_point is None:
                    self.restore_committed_snapshot()
                base_rollback(save_point=save_point, **_kwargs)

            with (
                patch.object(
                    frappe.db, "get_single_value", side_effect=_get_single_value
                ),
                patch.object(frappe.db, "exists", side_effect=_exists),
                patch.object(frappe.db, "get_value", side_effect=_get_value),
                patch.object(frappe.db, "get_values", side_effect=_get_values),
                patch.object(frappe.db, "commit", side_effect=_commit),
                patch.object(frappe.db, "rollback", side_effect=_rollback),
                patch("frappe.get_all", side_effect=_get_all),
                patch("frappe.get_doc", side_effect=_get_doc),
                patch("frappe.get_single", side_effect=_get_single),
                patch("frappe.delete_doc", side_effect=_delete_doc),
                patch("frappe.get_roles", side_effect=_get_roles),
                patch("frappe.msgprint", side_effect=_msgprint),
            ):
                yield


class TestQRScannerWorkCardIntegrationUnit(KTAUnitTestCase):
    """Fast behavioral unit tests for Task 5 api.py & QRScanRecord integration."""

    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        frappe.cache().delete_value("qr_scanner:client_settings")

    def tearDown(self):
        frappe.cache().delete_value("qr_scanner:client_settings")
        frappe.set_user(self._orig_user)
        super().tearDown()

    def _build_db(self) -> _FakeScannerIntegrationDB:
        db = _FakeScannerIntegrationDB(uoms={"Nos"})
        db.add_user("scanner1@kta.com", "Scanner One", ["QR Scanner User"])
        db.add_user("manager1@kta.com", "Manager One", ["QR Scanner Manager"])
        db.add_user("unpriv@kta.com", "Unpriv User", [])
        db.add_employee("EMP-1", user_id="scanner1@kta.com")
        db.add_operation("OP-MAIN", alt_operasyon_bazli_kalite=0)
        db.add_subop(
            "OP-MAIN-QR",
            "OP-MAIN",
            title="Final Control",
            qr_expected_length=33,
            qr_item_code_position="End",
            qr_item_code_length=10,
            qr_item_code_source="Item Code",
            qr_enforce_target_qty_limit=1,
            qr_auto_finish_on_switch=1,
        )
        db.add_work_order("MFG-WO-2026-00099", qty=5)
        db.add_card(
            "CK-099",
            operator="EMP-1",
            operasyon="OP-MAIN",
            custom_work_order="MFG-WO-2026-00099",
            urun_kodu="ITEM-00001",
            uretilecek_miktar=5.0,
        )
        db.snapshot_commit()
        return db

    def test_create_scan_atomic_success_links_record_and_returns_work_card(self):
        from erpnextkta.qr_scanner import api

        db = self._build_db()
        qr_code = "00000000000000000000001ITEM-00001"
        self.assertEqual(len(qr_code), 33)

        frappe.set_user("scanner1@kta.com")
        with db.patch_frappe():
            res = api.create_scan(qr_code, scanned_via="USB Scanner")

        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("created"))
        self.assertEqual(res.get("name"), qr_code)
        wc = res.get("work_card")
        self.assertIsInstance(wc, dict)
        self.assertEqual(wc.get("calisma_karti"), "CK-099")
        self.assertEqual(wc.get("work_order"), "MFG-WO-2026-00099")
        self.assertEqual(wc.get("item_code"), "ITEM-00001")
        self.assertEqual(wc.get("alt_operasyon"), "OP-MAIN-QR")
        self.assertTrue(wc.get("alt_operasyon_row"))
        self.assertEqual(wc.get("card_qty"), 1.0)
        self.assertTrue(wc.get("card_started"))

        saved_rec = db.scan_records.get(qr_code)
        self.assertIsNotNone(saved_rec)
        self.assertEqual(saved_rec.get("calisma_karti"), "CK-099")
        self.assertEqual(saved_rec.get("work_order"), "MFG-WO-2026-00099")
        self.assertEqual(saved_rec.get("item_code"), "ITEM-00001")
        self.assertEqual(saved_rec.get("alt_operasyon"), "OP-MAIN-QR")
        self.assertEqual(
            saved_rec.get("alt_operasyon_row"), wc.get("alt_operasyon_row")
        )
        self.assertEqual(saved_rec.get("qr_sync_status"), "Synced")

        card = db.cards["CK-099"]
        self.assertEqual(card.get("durum"), "Çalışıyor")
        self.assertEqual(len(card["alt_operasyon_kayitlari"]), 1)
        self.assertEqual(card["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 1.0)
        self.assertEqual(card["alt_operasyon_kayitlari"][0]["is_qr_synced"], 1)
        self.assertEqual(db.commits, 1)
        self.assertIn(
            "kta_calisma_karti:my_cards_changed",
            [e[0] for e in db.published_events],
        )

    def test_duplicate_scan_never_touches_work_card(self):
        from erpnextkta.kta_calisma_karti.api_impl import qr_sync
        from erpnextkta.qr_scanner import api

        db = self._build_db()
        qr_code = "00000000000000000000002ITEM-00001"
        frappe.set_user("scanner1@kta.com")

        with db.patch_frappe():
            first = api.create_scan(qr_code)
            self.assertTrue(first.get("created"))

            with patch.object(
                qr_sync,
                "resolve_and_apply_qr_scan",
                wraps=qr_sync.resolve_and_apply_qr_scan,
            ) as mock_sync:
                second = api.create_scan(qr_code)

        mock_sync.assert_not_called()
        self.assertTrue(second.get("ok"))
        self.assertFalse(second.get("created"))
        self.assertEqual(second.get("reason"), "duplicate")
        self.assertTrue(second.get("locked"))
        self.assertEqual(len(db.lock_logs), 1)
        self.assertEqual(db.cards["CK-099"]["durum"], "Çalışıyor")
        self.assertEqual(
            db.cards["CK-099"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 1.0
        )

    def test_no_open_card_returns_warning_without_record_or_lock(self):
        from erpnextkta.qr_scanner import api

        db = self._build_db()
        qr_other_item = "00000000000000000000003ITEM-99999"
        self.assertEqual(len(qr_other_item), 33)
        frappe.set_user("scanner1@kta.com")

        with db.patch_frappe():
            res = api.create_scan(qr_other_item)

        self.assertFalse(res.get("ok"))
        self.assertFalse(res.get("created"))
        self.assertEqual(res.get("reason"), "no_open_work_card")
        self.assertTrue(res.get("msg"))
        self.assertEqual(db.scan_records, {})
        self.assertEqual(db.lock_logs, {})
        self.assertEqual(db.commits, 0)
        self.assertEqual(db.cards["CK-099"]["durum"], "Hazır")
        self.assertEqual(db.cards["CK-099"]["alt_operasyon_kayitlari"], [])

    def test_duplicate_race_rolls_back_work_card_mutation_before_lock(self):
        from erpnextkta.qr_scanner import api

        db = self._build_db()
        db.add_work_order("MFG-WO-2026-00098", qty=5)
        db.add_card(
            "CK-OTHER-RUN",
            operator="EMP-1",
            operasyon="OP-MAIN",
            custom_work_order="MFG-WO-2026-00098",
            urun_kodu="OTHER-ITEM",
            durum="Çalışıyor",
            baslangic_saati=frappe.utils.add_to_date(now_datetime(), minutes=-10),
        )
        db.snapshot_commit()

        qr_race = "00000000000000000000004ITEM-00001"
        db.fail_next_scan_insert = frappe.UniqueValidationError(
            "QR Scan Record", qr_race
        )

        call_order: list[str] = []
        frappe.set_user("scanner1@kta.com")
        with db.patch_frappe():
            orig_rollback = frappe.db.rollback
            orig_handle_dup = api._handle_duplicate

            def _tracked_rollback(*args, **kwargs):
                if kwargs.get("save_point") is None and not args:
                    call_order.append("rollback")
                return orig_rollback(*args, **kwargs)

            def _tracked_handle_dup(*args, **kwargs):
                call_order.append("handle_duplicate")
                return orig_handle_dup(*args, **kwargs)

            with (
                patch.object(frappe.db, "rollback", side_effect=_tracked_rollback),
                patch.object(api, "_handle_duplicate", side_effect=_tracked_handle_dup),
            ):
                res = api.create_scan(qr_race)

        self.assertEqual(call_order, ["rollback", "handle_duplicate"])
        self.assertTrue(res.get("ok"))
        self.assertFalse(res.get("created"))
        self.assertEqual(res.get("reason"), "duplicate")
        self.assertTrue(res.get("locked"))
        self.assertEqual(db.scan_records, {})
        self.assertEqual(len(db.lock_logs), 1)
        # Critical: both target card (+1/start) and running card (auto-pause) rolled back!
        self.assertEqual(db.cards["CK-099"]["durum"], "Hazır")
        self.assertIsNone(db.cards["CK-099"]["baslangic_saati"])
        self.assertEqual(db.cards["CK-099"]["alt_operasyon_kayitlari"], [])
        self.assertEqual(db.cards["CK-OTHER-RUN"]["durum"], "Çalışıyor")
        self.assertEqual(db.cards["CK-OTHER-RUN"]["duruslar"], [])
        self.assertEqual(
            [e for e in db.published_events if e[0].startswith("kta_calisma_karti:")],
            [],
        )
        self.assertEqual([e[0] for e in db.published_events], ["qr_lock_updated"])

        # Generic exception also rolls back card mutation before log_error
        db.fail_next_scan_insert = RuntimeError("unexpected insert error")
        db.lock_logs.clear()
        db.published_events.clear()
        db.snapshot_commit()
        err_order: list[str] = []
        with db.patch_frappe():
            orig_rollback_2 = frappe.db.rollback
            orig_log_err = frappe.log_error

            def _tracked_rb_2(*args, **kwargs):
                if kwargs.get("save_point") is None and not args:
                    err_order.append("rollback")
                return orig_rollback_2(*args, **kwargs)

            def _tracked_log_err(*args, **kwargs):
                err_order.append("log_error")
                return orig_log_err(*args, **kwargs)

            with (
                patch.object(frappe.db, "rollback", side_effect=_tracked_rb_2),
                patch("frappe.log_error", side_effect=_tracked_log_err),
            ):
                err_res = api.create_scan(qr_race)

        self.assertEqual(err_order, ["rollback", "log_error"])
        self.assertFalse(err_res.get("ok"))
        self.assertEqual(err_res.get("reason"), "error")
        self.assertEqual(db.cards["CK-099"]["durum"], "Hazır")
        self.assertEqual(db.cards["CK-099"]["alt_operasyon_kayitlari"], [])
        self.assertEqual(db.lock_logs, {})

    def test_delete_rejected_scan_with_lock_log_no_link_error_and_no_double_decrement(
        self,
    ):
        from erpnextkta.kta_calisma_karti.api_impl import qr_sync
        from erpnextkta.qr_scanner import api
        from erpnextkta.qr_scanner.doctype.qr_scan_record.qr_scan_record import (
            QRScanRecord,
        )

        db = self._build_db()
        qr_1 = "00000000000000000000005ITEM-00001"
        qr_2 = "00000000000000000000006ITEM-00001"

        frappe.set_user("scanner1@kta.com")
        with db.patch_frappe():
            self.assertTrue(api.create_scan(qr_1).get("created"))
            self.assertTrue(api.create_scan(qr_2).get("created"))
            self.assertEqual(
                db.cards["CK-099"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 2.0
            )

            # Non-manager cannot set Rejected (existing or new) or delete
            rec1_non_mgr = frappe.get_doc("QR Scan Record", qr_1)
            rec1_non_mgr.status = "Rejected"
            with self.assertRaises(frappe.PermissionError):
                rec1_non_mgr.validate()

            new_rej = QRScanRecord(
                {
                    "doctype": "QR Scan Record",
                    "qr_code": "00000000000000000000099ITEM-00001",
                    "status": "Rejected",
                }
            )
            with self.assertRaises(frappe.PermissionError):
                new_rej.validate()

            # DB lookup fallback when _doc_before_save is None:
            # changing from Validated -> Rejected blocks non-manager, already-Rejected allowed
            no_before_doc = QRScanRecord(
                {
                    "doctype": "QR Scan Record",
                    "name": qr_1,
                    "qr_code": qr_1,
                    "status": "Rejected",
                }
            )
            with self.assertRaises(frappe.PermissionError):
                no_before_doc.validate()

            with patch.object(frappe.db, "get_value", return_value="Rejected"):
                no_before_doc.validate()

            with self.assertRaises(frappe.PermissionError):
                rec1_non_mgr.on_trash()

            # Manager sets status = "Rejected" -> Draft card decrements 2 -> 1
            frappe.set_user("manager1@kta.com")
            rec1_mgr = frappe.get_doc("QR Scan Record", qr_1)
            rec1_mgr.status = "Rejected"
            rec1_mgr.save()
            frappe.db.commit()

            self.assertEqual(
                db.cards["CK-099"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 1.0
            )
            self.assertEqual(db.scan_records[qr_1]["qr_sync_status"], "Reversed")
            self.assertEqual(db.scan_records[qr_1]["reversed_by"], "manager1@kta.com")
            self.assertTrue(db.scan_records[qr_1]["reversed_at"])

            # Re-scanning rejected QR still creates QR Scan Lock Log referencing qr_1
            frappe.set_user("scanner1@kta.com")
            dup_res = api.create_scan(qr_1)
            self.assertEqual(dup_res.get("reason"), "duplicate")
            self.assertTrue(dup_res.get("locked"))
            lock_name = dup_res["lock_info"]["name"]
            self.assertEqual(db.lock_logs[lock_name]["duplicate_qr_code"], qr_1)

            # Manager deletes Rejected/Reversed record -> succeeds, lock log remains, NO 2nd decrement
            frappe.set_user("manager1@kta.com")
            with patch.object(
                qr_sync,
                "reverse_qr_scan_from_card",
                wraps=qr_sync.reverse_qr_scan_from_card,
            ) as mock_rev:
                frappe.delete_doc("QR Scan Record", qr_1)

            mock_rev.assert_not_called()
            self.assertNotIn(qr_1, db.scan_records)
            self.assertIn(lock_name, db.lock_logs)
            self.assertEqual(
                db.cards["CK-099"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 1.0
            )

            # Deleting still-Synced qr_2 DOES decrement 1 -> 0 (removing row without QI)
            frappe.delete_doc("QR Scan Record", qr_2)
            self.assertEqual(db.cards["CK-099"]["alt_operasyon_kayitlari"], [])

            # Closed card reversal via Rejected and on_trash emits orange msgprint
            db.add_card(
                "CK-CLOSED",
                docstatus=1,
                durum="Bitmiş",
                baslangic_saati=frappe.utils.add_to_date(now_datetime(), minutes=-20),
                bitis_saati=now_datetime(),
            )
            db.scan_records["QR-CLOSED-1"] = {
                "doctype": "QR Scan Record",
                "name": "QR-CLOSED-1",
                "qr_code": "QR-CLOSED-1",
                "status": "Validated",
                "qr_sync_status": "Synced",
                "calisma_karti": "CK-CLOSED",
                "alt_operasyon_row": "ROW-X",
            }
            db.scan_records["QR-CLOSED-2"] = {
                "doctype": "QR Scan Record",
                "name": "QR-CLOSED-2",
                "qr_code": "QR-CLOSED-2",
                "status": "Validated",
                "qr_sync_status": "Synced",
                "calisma_karti": "CK-CLOSED",
                "alt_operasyon_row": "ROW-X",
            }
            closed_rej = frappe.get_doc("QR Scan Record", "QR-CLOSED-1")
            closed_rej.status = "Rejected"
            closed_rej.save()
            self.assertEqual(
                db.scan_records["QR-CLOSED-1"]["qr_sync_status"], "Reversed"
            )
            self.assertEqual(len(db.msgprint_calls), 1)
            self.assertEqual(db.msgprint_calls[0][1].get("indicator"), "orange")
            self.assertIn("CK-CLOSED", db.msgprint_calls[0][0][0])

            frappe.delete_doc("QR Scan Record", "QR-CLOSED-2")
            self.assertEqual(len(db.msgprint_calls), 2)
            self.assertEqual(db.msgprint_calls[1][1].get("indicator"), "orange")
            self.assertIn("CK-CLOSED", db.msgprint_calls[1][0][0])

            # Rejecting an Unlinked record does NOT call reverse_qr_scan_from_card
            db.scan_records["QR-UNLINKED-1"] = {
                "doctype": "QR Scan Record",
                "name": "QR-UNLINKED-1",
                "qr_code": "QR-UNLINKED-1",
                "status": "Validated",
                "qr_sync_status": "Unlinked",
            }
            with patch.object(
                qr_sync,
                "reverse_qr_scan_from_card",
                wraps=qr_sync.reverse_qr_scan_from_card,
            ) as mock_rev_unlinked:
                unlinked_doc = frappe.get_doc("QR Scan Record", "QR-UNLINKED-1")
                unlinked_doc.status = "Rejected"
                unlinked_doc.save()
            mock_rev_unlinked.assert_not_called()
            self.assertEqual(
                db.scan_records["QR-UNLINKED-1"]["qr_sync_status"], "Unlinked"
            )

    def test_get_active_work_card_status_and_client_settings(self):
        from erpnextkta.qr_scanner import api

        db = self._build_db()
        db.qr_settings["expected_qr_length"] = 0
        db.snapshot_commit()

        with db.patch_frappe():
            # Unprivileged user blocked from work card status
            frappe.set_user("unpriv@kta.com")
            with self.assertRaises(frappe.PermissionError):
                api.get_active_work_card_status()

            # Scanner user gets active card status & client settings
            frappe.set_user("scanner1@kta.com")
            cfg = api.get_client_settings()
            self.assertEqual(cfg.get("qr_integration_enabled"), 1)
            self.assertEqual(cfg.get("expected_qr_length"), 0)

            status = api.get_active_work_card_status()
            self.assertTrue(status.get("enabled"))
            self.assertEqual(status.get("employee"), "EMP-1")
            self.assertEqual(status["active_card"]["calisma_karti"], "CK-099")
            self.assertEqual(status["active_card"]["wo_target_qty"], 5.0)
            self.assertEqual(status["upcoming_cards"], [])

            # Disabled integration reflected in both endpoints
            db.settings["qr_integration_enabled"] = 0
            cfg_off = api.get_client_settings()
            self.assertEqual(cfg_off.get("qr_integration_enabled"), 0)
            status_off = api.get_active_work_card_status()
            self.assertEqual(
                status_off,
                {
                    "enabled": False,
                    "employee": None,
                    "active_card": None,
                    "upcoming_cards": [],
                },
            )

    def test_expected_qr_length_zero_delegates_to_subop_rule(self):
        from erpnextkta.qr_scanner import api

        db = self._build_db()
        db.qr_settings["expected_qr_length"] = 0
        db.subops["OP-MAIN-QR"]["qr_expected_length"] = 15
        db.snapshot_commit()

        frappe.set_user("scanner1@kta.com")
        with db.patch_frappe():
            # 10 chars passes global expected_qr_length=0, rejected by sub-op rule (15)
            short_res = api.create_scan("ITEM-00001")
            self.assertFalse(short_res.get("ok"))
            self.assertFalse(short_res.get("created"))
            self.assertEqual(short_res.get("reason"), "no_open_work_card")
            self.assertEqual(db.scan_records, {})
            self.assertEqual(db.lock_logs, {})

            # 15 chars passes both global 0 and sub-op 15
            ok_res = api.create_scan("PRE01ITEM-00001")
            self.assertTrue(ok_res.get("ok"))
            self.assertTrue(ok_res.get("created"))
            self.assertEqual(
                (ok_res.get("work_card") or {}).get("calisma_karti"), "CK-099"
            )


@unittest.skipUnless(LIVE_DB_AVAILABLE, "Requires live Frappe site DB")
class TestQRScannerWorkCardIntegration(KTATestCase):
    """End-to-end live-DB tests for QR Scanner <-> Calisma Karti atomic sync."""

    def _api(self):
        return importlib.import_module("erpnextkta.qr_scanner.api")

    def _ensure_role(self, role_name: str):
        if not frappe.db.exists("Role", role_name):
            frappe.get_doc(
                {"doctype": "Role", "role_name": role_name, "desk_access": 1}
            ).insert(ignore_permissions=True)

    def _ensure_user(
        self, email: str, first_name: str, last_name: str, roles: list[str]
    ) -> str:
        if frappe.db.exists("User", email):
            doc = frappe.get_doc("User", email)
        else:
            doc = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "last_name": last_name,
                    "enabled": 1,
                    "user_type": "System User",
                    "send_welcome_email": 0,
                }
            )
            doc.insert(ignore_permissions=True)
            self._created_users.append(email)

        doc.set("roles", [{"role": r} for r in roles])
        doc.save(ignore_permissions=True)
        return email

    def _ensure_employee(self, email: str, first_name: str) -> str:
        emp_name = frappe.db.get_value("Employee", {"user_id": email}, "name")
        if not emp_name:
            edoc = frappe.get_doc(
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
            emp_name = edoc.name
            self._created_employees.append(emp_name)
        return emp_name

    def _make_item_10(self, tag: str) -> str:
        code = f"QR{tag}000"[:10].upper()
        create_test_item(self.item_group, item_code=code)
        frappe.db.set_value("Item", code, {"has_batch_no": 0, "has_serial_no": 0})
        if code not in self._created_items:
            self._created_items.append(code)
        return code

    def _new_qr_for_item(self, item_code: str) -> str:
        prefix = f"Q{uuid.uuid4().hex}".upper()[: 33 - len(item_code)]
        code = f"{prefix}{item_code}"
        self.assertEqual(len(code), 33)
        self.created_qr_codes.append(code)
        return code

    def _make_op_and_subop(self, tag: str) -> tuple[str, str]:
        op_name = f"KTA-QRINT-{tag}"
        if not frappe.db.exists("KTA Calisma Karti Operasyonlari", op_name):
            frappe.get_doc(
                {
                    "doctype": "KTA Calisma Karti Operasyonlari",
                    "name": op_name,
                    "calisma_karti_op": op_name,
                    "miktar_zorunlu_mu": 0,
                    "plant_floor": "L-1",
                    "alt_operasyon_bazli_kalite": 0,
                    "yuzde_yuz_kalite_kontrol": 1,
                }
            ).insert(ignore_permissions=True, ignore_links=True)
            self._created_ops.append(op_name)

        sub_doc = frappe.get_doc(
            {
                "doctype": "KTA Calisma Karti Alt Operasyonlari",
                "parent_operation": op_name,
                "title": f"QR Int {tag}",
                "sequence": 10,
                "is_active": 1,
                "qr_integration_enabled": 1,
                "qr_expected_length": 33,
                "qr_item_code_position": "End",
                "qr_item_code_start": 0,
                "qr_item_code_length": 10,
                "qr_item_code_source": "Item Code",
                "qr_enforce_target_qty_limit": 1,
                "qr_auto_finish_on_switch": 1,
            }
        ).insert(ignore_permissions=True)
        self._created_subops.append(sub_doc.name)
        return op_name, sub_doc.name

    def _make_card(
        self,
        wo_name: str,
        item_code: str,
        op_name: str,
        employee: str,
        *,
        qty: float = 5.0,
    ) -> str:
        from erpnextkta.kta_calisma_karti.api_impl.create import create_calisma_karti

        jc_name = f"JC-{wo_name}"
        create_test_work_order(wo_name, item_code, self.company, self.wip_warehouse)
        frappe.db.set_value(
            "Work Order", wo_name, {"qty": qty, "status": "In Process", "docstatus": 1}
        )
        self._created_wos.append(wo_name)

        create_test_job_card(
            jc_name,
            wo_name,
            self.wip_warehouse,
            self.erpnext_op,
            self.ws_name,
            item_code,
            self.company,
        )
        frappe.db.set_value("Job Card", jc_name, "for_quantity", qty)
        self._created_jcs.append(jc_name)

        res = create_calisma_karti(
            is_karti=jc_name,
            operasyon=op_name,
            is_istasyonu=self.ws_name,
            operator=employee,
        )
        self._created_cards.append(res["name"])
        return res["name"]

    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        frappe.set_user("Administrator")
        self._ensure_role("QR Scanner User")
        self._ensure_role("QR Scanner Manager")
        self._ensure_role("KTA Çalışma Kartı Kullanıcısı")

        self.created_qr_codes: list[str] = []
        self._created_cards: list[str] = []
        self._created_subops: list[str] = []
        self._created_ops: list[str] = []
        self._created_jcs: list[str] = []
        self._created_wos: list[str] = []
        self._created_items: list[str] = []
        self._created_employees: list[str] = []
        self._created_users: list[str] = []

        self.scanner_user = "test_qr_int_scanner@example.com"
        self.manager_user = "test_qr_int_manager@example.com"
        self.unprivileged_user = "test_qr_int_unpriv@example.com"
        self.test_users = [
            self.scanner_user,
            self.manager_user,
            self.unprivileged_user,
        ]

        self._ensure_user(
            self.scanner_user,
            "QRInt",
            "Scanner",
            ["QR Scanner User", "KTA Çalışma Kartı Kullanıcısı"],
        )
        self._ensure_user(self.manager_user, "QRInt", "Manager", ["QR Scanner Manager"])
        self._ensure_user(self.unprivileged_user, "QRInt", "Unpriv", [])
        self.scanner_emp = self._ensure_employee(self.scanner_user, "QRInt Scanner")

        if not frappe.db.exists("QR Scan Settings", "QR Scan Settings"):
            frappe.get_doc(
                {
                    "doctype": "QR Scan Settings",
                    "lock_on_duplicate": 1,
                    "consecutive_window_sec": 60,
                    "expected_qr_length": 33,
                }
            ).insert(ignore_permissions=True)

        qr_settings = frappe.get_single("QR Scan Settings")
        self._orig_qr_settings = {
            "lock_on_duplicate": qr_settings.lock_on_duplicate,
            "consecutive_window_sec": qr_settings.consecutive_window_sec,
            "expected_qr_length": qr_settings.get("expected_qr_length"),
        }
        qr_settings.lock_on_duplicate = 1
        qr_settings.consecutive_window_sec = 60
        qr_settings.expected_qr_length = 33
        qr_settings.save(ignore_permissions=True)

        self._orig_ck_settings = {
            "qr_integration_enabled": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "qr_integration_enabled"
            ),
            "ariza_devam_modu": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "ariza_devam_modu"
            ),
            "tolerans_saat": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "tolerans_saat"
            ),
        }
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled", 1
        )
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "ariza_devam_modu", "Esnek (Soft)"
        )
        frappe.db.set_single_value("KTA Calisma Karti Settings", "tolerans_saat", 8)

        for user in self.test_users:
            frappe.db.delete("QR Scan Lock Log", {"locked_user": user})
        frappe.cache().delete_value("qr_scanner:client_settings")
        frappe.db.commit()

    def tearDown(self):
        try:
            frappe.set_user("Administrator")
            frappe.db.rollback()
            for user in self.test_users:
                frappe.db.delete("QR Scan Lock Log", {"locked_user": user})
            if self.created_qr_codes:
                frappe.db.delete(
                    "QR Scan Lock Log",
                    {"duplicate_qr_code": ["in", self.created_qr_codes]},
                )
                frappe.db.delete(
                    "QR Scan Record", {"qr_code": ["in", self.created_qr_codes]}
                )

            for ck in reversed(self._created_cards):
                if frappe.db.exists("Calisma Karti", ck):
                    doc = frappe.get_doc("Calisma Karti", ck)
                    if doc.docstatus == 1:
                        doc.flags.ignore_permissions = True
                        doc.cancel()
                    frappe.delete_doc(
                        "Calisma Karti", ck, force=True, ignore_permissions=True
                    )

            for subop in reversed(self._created_subops):
                if frappe.db.exists("KTA Calisma Karti Alt Operasyonlari", subop):
                    sdoc = frappe.get_doc("KTA Calisma Karti Alt Operasyonlari", subop)
                    if sdoc.docstatus == 1:
                        sdoc.flags.ignore_permissions = True
                        sdoc.cancel()
                    frappe.delete_doc(
                        "KTA Calisma Karti Alt Operasyonlari",
                        subop,
                        force=True,
                        ignore_permissions=True,
                    )

            for op in reversed(self._created_ops):
                if frappe.db.exists("KTA Calisma Karti Operasyonlari", op):
                    odoc = frappe.get_doc("KTA Calisma Karti Operasyonlari", op)
                    if odoc.docstatus == 1:
                        odoc.flags.ignore_permissions = True
                        odoc.cancel()
                    frappe.delete_doc(
                        "KTA Calisma Karti Operasyonlari",
                        op,
                        force=True,
                        ignore_permissions=True,
                    )

            for jc in reversed(self._created_jcs):
                if frappe.db.exists("Job Card", jc):
                    frappe.db.sql("DELETE FROM `tabJob Card` WHERE name = %s", (jc,))

            for wo in reversed(self._created_wos):
                if frappe.db.exists("Work Order", wo):
                    frappe.db.sql(
                        "DELETE FROM `tabStock Entry` WHERE work_order = %s", (wo,)
                    )
                    frappe.db.sql("DELETE FROM `tabWork Order` WHERE name = %s", (wo,))

            for item_code in reversed(self._created_items):
                if frappe.db.exists("Item", item_code):
                    frappe.delete_doc(
                        "Item", item_code, force=True, ignore_permissions=True
                    )

            for emp in reversed(self._created_employees):
                if frappe.db.exists("Employee", emp):
                    frappe.delete_doc(
                        "Employee", emp, force=True, ignore_permissions=True
                    )

            for usr in reversed(self._created_users):
                if frappe.db.exists("User", usr):
                    frappe.delete_doc("User", usr, force=True, ignore_permissions=True)

            if frappe.db.exists("QR Scan Settings", "QR Scan Settings"):
                qr_settings = frappe.get_single("QR Scan Settings")
                for k, v in self._orig_qr_settings.items():
                    qr_settings.set(k, v)
                qr_settings.save(ignore_permissions=True)

            for field, orig in self._orig_ck_settings.items():
                val = 0 if field == "qr_integration_enabled" and orig is None else orig
                if val is not None:
                    frappe.db.set_single_value("KTA Calisma Karti Settings", field, val)

            frappe.cache().delete_value("qr_scanner:client_settings")
            frappe.db.commit()
        finally:
            frappe.set_user(self._orig_user)
            super().tearDown()

    def test_create_scan_atomic_success_links_record_and_returns_work_card(self):
        api_module = self._api()
        tag = frappe.generate_hash(length=5).upper()
        item_code = self._make_item_10(tag)
        op_name, subop_name = self._make_op_and_subop(tag)
        wo_name = f"MFG-WO-2026-{tag}-00099"
        ck_name = self._make_card(
            wo_name, item_code, op_name, self.scanner_emp, qty=5.0
        )
        qr_code = self._new_qr_for_item(item_code)

        frappe.set_user(self.scanner_user)
        res = api_module.create_scan(qr_code)

        self.assertTrue(res.get("ok"))
        self.assertTrue(res.get("created"))
        self.assertEqual(res.get("name"), qr_code)
        wc = res.get("work_card") or {}
        self.assertEqual(wc.get("calisma_karti"), ck_name)
        self.assertEqual(wc.get("work_order"), wo_name)
        self.assertEqual(wc.get("item_code"), item_code)
        self.assertEqual(wc.get("alt_operasyon"), subop_name)
        self.assertTrue(wc.get("alt_operasyon_row"))

        rec = frappe.db.get_value(
            "QR Scan Record",
            qr_code,
            [
                "calisma_karti",
                "work_order",
                "item_code",
                "alt_operasyon",
                "alt_operasyon_row",
                "qr_sync_status",
            ],
            as_dict=True,
        )
        self.assertEqual(rec.calisma_karti, ck_name)
        self.assertEqual(rec.work_order, wo_name)
        self.assertEqual(rec.item_code, item_code)
        self.assertEqual(rec.alt_operasyon, subop_name)
        self.assertEqual(rec.alt_operasyon_row, wc.get("alt_operasyon_row"))
        self.assertEqual(rec.qr_sync_status, "Synced")

        ck_doc = frappe.get_doc("Calisma Karti", ck_name)
        self.assertEqual(ck_doc.durum, "Çalışıyor")
        self.assertEqual(flt(ck_doc.alt_operasyon_kayitlari[0].islem_adedi_1), 1.0)

    def test_duplicate_scan_never_touches_work_card(self):
        api_module = self._api()
        tag = frappe.generate_hash(length=5).upper()
        item_code = self._make_item_10(tag)
        op_name, _ = self._make_op_and_subop(tag)
        wo_name = f"MFG-WO-2026-{tag}-00099"
        ck_name = self._make_card(
            wo_name, item_code, op_name, self.scanner_emp, qty=5.0
        )
        qr_code = self._new_qr_for_item(item_code)

        frappe.set_user(self.scanner_user)
        self.assertTrue(api_module.create_scan(qr_code).get("created"))

        dup_res = api_module.create_scan(qr_code)
        self.assertTrue(dup_res.get("ok"))
        self.assertFalse(dup_res.get("created"))
        self.assertEqual(dup_res.get("reason"), "duplicate")
        self.assertTrue(dup_res.get("locked"))

        ck_doc = frappe.get_doc("Calisma Karti", ck_name)
        self.assertEqual(ck_doc.durum, "Çalışıyor")
        self.assertEqual(len(ck_doc.alt_operasyon_kayitlari), 1)
        self.assertEqual(flt(ck_doc.alt_operasyon_kayitlari[0].islem_adedi_1), 1.0)

    def test_no_open_card_returns_warning_without_record_or_lock(self):
        api_module = self._api()
        tag = frappe.generate_hash(length=5).upper()
        missing_item = f"NO{tag}000"[:10].upper()
        qr_code = self._new_qr_for_item(missing_item)

        frappe.set_user(self.scanner_user)
        res = api_module.create_scan(qr_code)

        self.assertFalse(res.get("ok"))
        self.assertFalse(res.get("created"))
        self.assertEqual(res.get("reason"), "no_open_work_card")
        self.assertFalse(frappe.db.exists("QR Scan Record", qr_code))
        self.assertEqual(
            frappe.db.count(
                "QR Scan Lock Log",
                {"locked_user": self.scanner_user, "status": "Locked"},
            ),
            0,
        )

    def test_duplicate_race_rolls_back_work_card_mutation_before_lock(self):
        api_module = self._api()
        tag = frappe.generate_hash(length=5).upper()
        item_code = self._make_item_10(tag)
        op_name, _ = self._make_op_and_subop(tag)
        wo_name = f"MFG-WO-2026-{tag}-00099"
        ck_name = self._make_card(
            wo_name, item_code, op_name, self.scanner_emp, qty=5.0
        )
        qr_code = self._new_qr_for_item(item_code)

        # Pre-seed the QR code (e.g. from concurrent request) while card stays Hazır
        frappe.set_user("Administrator")
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled", 0
        )
        frappe.set_user(self.manager_user)
        self.assertTrue(api_module.create_scan(qr_code).get("created"))
        frappe.set_user("Administrator")
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled", 1
        )
        frappe.db.commit()

        orig_exists = frappe.db.exists
        orig_insert = Document.insert

        def _fake_exists(doctype, dn=None, *args, **kwargs):
            if (
                doctype == "QR Scan Record"
                and isinstance(dn, dict)
                and dn.get("qr_code") == qr_code
            ):
                return False
            return orig_exists(doctype, dn, *args, **kwargs)

        def _fake_insert(doc_self, *args, **kwargs):
            if doc_self.doctype == "QR Scan Record" and doc_self.qr_code == qr_code:
                raise frappe.UniqueValidationError("QR Scan Record", qr_code)
            return orig_insert(doc_self, *args, **kwargs)

        frappe.set_user(self.scanner_user)
        with (
            patch.object(frappe.db, "exists", side_effect=_fake_exists),
            patch.object(Document, "insert", autospec=True, side_effect=_fake_insert),
        ):
            res = api_module.create_scan(qr_code)

        self.assertTrue(res.get("ok"))
        self.assertFalse(res.get("created"))
        self.assertEqual(res.get("reason"), "duplicate")
        self.assertTrue(res.get("locked"))
        lock_name = (res.get("lock_info") or {}).get("name")
        self.assertTrue(
            frappe.db.exists(
                "QR Scan Lock Log", {"name": lock_name, "status": "Locked"}
            )
        )

        # Card mutation (Hazır -> Çalışıyor and +1) MUST have been rolled back
        ck_doc = frappe.get_doc("Calisma Karti", ck_name)
        self.assertEqual(ck_doc.durum, "Hazır")
        self.assertIsNone(ck_doc.baslangic_saati)
        self.assertEqual(ck_doc.alt_operasyon_kayitlari, [])

    def test_delete_rejected_scan_with_lock_log_no_link_error_and_no_double_decrement(
        self,
    ):
        api_module = self._api()
        tag = frappe.generate_hash(length=5).upper()
        item_code = self._make_item_10(tag)
        op_name, _ = self._make_op_and_subop(tag)
        wo_name = f"MFG-WO-2026-{tag}-00099"
        ck_name = self._make_card(
            wo_name, item_code, op_name, self.scanner_emp, qty=5.0
        )
        qr_1 = self._new_qr_for_item(item_code)
        qr_2 = self._new_qr_for_item(item_code)

        frappe.set_user(self.scanner_user)
        self.assertTrue(api_module.create_scan(qr_1).get("created"))
        self.assertTrue(api_module.create_scan(qr_2).get("created"))

        # Non-manager cannot reject or delete
        rec_unauth = frappe.get_doc("QR Scan Record", qr_1)
        rec_unauth.status = "Rejected"
        with self.assertRaises(frappe.PermissionError):
            rec_unauth.save()
        with self.assertRaises(frappe.PermissionError):
            rec_unauth.save(ignore_permissions=True)
        with self.assertRaises(frappe.PermissionError):
            frappe.delete_doc("QR Scan Record", qr_1)
        with self.assertRaises(frappe.PermissionError):
            frappe.delete_doc("QR Scan Record", qr_1, ignore_permissions=True)

        # Manager rejects qr_1 -> Draft card decrements 2 -> 1
        frappe.set_user(self.manager_user)
        rec_mgr = frappe.get_doc("QR Scan Record", qr_1)
        rec_mgr.status = "Rejected"
        rec_mgr.save()
        frappe.db.commit()

        rec_state = frappe.db.get_value(
            "QR Scan Record",
            qr_1,
            ["qr_sync_status", "reversed_by", "reversed_at"],
            as_dict=True,
        )
        self.assertEqual(rec_state.qr_sync_status, "Reversed")
        self.assertEqual(rec_state.reversed_by, self.manager_user)
        self.assertTrue(rec_state.reversed_at)

        ck_after_reject = frappe.get_doc("Calisma Karti", ck_name)
        self.assertEqual(
            flt(ck_after_reject.alt_operasyon_kayitlari[0].islem_adedi_1), 1.0
        )

        # Re-scanning qr_1 triggers duplicate lock (Lock Log links duplicate_qr_code=qr_1)
        frappe.set_user(self.scanner_user)
        dup_res = api_module.create_scan(qr_1)
        self.assertEqual(dup_res.get("reason"), "duplicate")
        self.assertTrue(dup_res.get("locked"))
        lock_name = dup_res["lock_info"]["name"]
        self.assertEqual(
            frappe.db.get_value("QR Scan Lock Log", lock_name, "duplicate_qr_code"),
            qr_1,
        )

        # Manager deletes qr_1 -> no LinkExistsError, lock log preserved, NO double decrement
        frappe.set_user(self.manager_user)
        frappe.delete_doc("QR Scan Record", qr_1)
        frappe.db.commit()

        self.assertFalse(frappe.db.exists("QR Scan Record", qr_1))
        self.assertTrue(frappe.db.exists("QR Scan Lock Log", lock_name))
        ck_after_delete = frappe.get_doc("Calisma Karti", ck_name)
        self.assertEqual(
            flt(ck_after_delete.alt_operasyon_kayitlari[0].islem_adedi_1), 1.0
        )

    def test_get_active_work_card_status_and_client_settings(self):
        api_module = self._api()
        tag = frappe.generate_hash(length=5).upper()
        item_code = self._make_item_10(tag)
        op_name, _ = self._make_op_and_subop(tag)
        wo_name = f"MFG-WO-2026-{tag}-00099"
        ck_name = self._make_card(
            wo_name, item_code, op_name, self.scanner_emp, qty=5.0
        )

        frappe.set_user(self.unprivileged_user)
        with self.assertRaises(frappe.PermissionError):
            api_module.get_active_work_card_status()

        frappe.set_user(self.scanner_user)
        cfg = api_module.get_client_settings()
        self.assertEqual(cfg.get("qr_integration_enabled"), 1)
        self.assertEqual(cfg.get("expected_qr_length"), 33)

        status = api_module.get_active_work_card_status()
        self.assertTrue(status.get("enabled"))
        self.assertEqual(status.get("employee"), self.scanner_emp)
        self.assertEqual(
            (status.get("active_card") or {}).get("calisma_karti"), ck_name
        )
        self.assertEqual((status.get("active_card") or {}).get("wo_target_qty"), 5.0)
        self.assertEqual(status.get("upcoming_cards"), [])
