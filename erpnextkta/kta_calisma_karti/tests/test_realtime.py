from __future__ import annotations

import importlib
import json
import sys
import unittest
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from frappe.utils import cint

from erpnextkta.kta_calisma_karti.realtime import publish_calisma_karti_changed
from erpnextkta.tests.test_utils import KTABaseTestCase, KTAUnitTestCase


class _LocalCallbackList(list):
    def add(self, fn):
        if fn not in self:
            self.append(fn)

    def run(self):
        callbacks = list(self)
        self.clear()
        for fn in callbacks:
            fn()


def _make_db_get_value(
    employees: dict[str, dict],
    users: dict[str, dict],
    card_ops: dict[str, str] | None = None,
):
    card_ops = card_ops or {}

    def _fake_get_value(doctype, filters, fieldname=None, as_dict=False, **_kwargs):
        if doctype == "Employee" and isinstance(filters, str):
            emp = employees.get(filters)
            if not emp:
                return None
            if isinstance(fieldname, (list, tuple)):
                data = {f: emp.get(f) for f in fieldname}
                return frappe._dict(data) if as_dict else tuple(data.values())
            if isinstance(fieldname, str):
                return emp.get(fieldname)
            return frappe._dict(emp) if as_dict else emp
        if doctype == "User" and isinstance(filters, str):
            usr = users.get(filters)
            if not usr:
                return None
            if isinstance(fieldname, (list, tuple)):
                data = {f: usr.get(f) for f in fieldname}
                return frappe._dict(data) if as_dict else tuple(data.values())
            if isinstance(fieldname, str):
                return usr.get(fieldname)
            return frappe._dict(usr) if as_dict else usr
        if (
            doctype == "Calisma Karti"
            and isinstance(filters, str)
            and fieldname == "operator"
        ):
            return card_ops.get(filters)
        return None

    return _fake_get_value


def _make_calisma_karti(**kwargs):
    from erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti import (
        CalismaKarti,
    )

    doc = CalismaKarti.__new__(CalismaKarti)
    doc.doctype = "Calisma Karti"
    doc.name = kwargs.get("name")
    doc.flags = frappe._dict()
    doc._doc_before_save = None
    for key, value in kwargs.items():
        setattr(doc, key, value)
    return doc


class TestCalismaKartiRealtime(KTAUnitTestCase):
    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        self._had_ignore_permissions = hasattr(frappe.flags, "ignore_permissions")
        self._orig_ignore_permissions = getattr(
            frappe.flags, "ignore_permissions", None
        )
        frappe.set_user("Administrator")
        self._clear_realtime_state()
        self._after_commit = _LocalCallbackList()
        self._after_rollback = _LocalCallbackList()

    def tearDown(self):
        self._clear_realtime_state()
        frappe.set_user(self._orig_user)
        if self._had_ignore_permissions:
            frappe.flags.ignore_permissions = self._orig_ignore_permissions
        elif hasattr(frappe.flags, "ignore_permissions"):
            delattr(frappe.flags, "ignore_permissions")
        super().tearDown()

    def _clear_realtime_state(self):
        if hasattr(frappe.local, "_kta_ck_realtime_buffer"):
            delattr(frappe.local, "_kta_ck_realtime_buffer")

    @contextmanager
    def _patch_commit_hooks(self, auto_flush_on_commit: bool = False):
        def _commit():
            if auto_flush_on_commit:
                self._after_commit.run()

        def _rollback():
            if auto_flush_on_commit:
                self._after_rollback.run()

        with (
            patch.object(frappe.db, "after_commit", self._after_commit, create=True),
            patch.object(
                frappe.db, "after_rollback", self._after_rollback, create=True
            ),
            patch.object(frappe.db, "commit", side_effect=_commit),
            patch.object(frappe.db, "rollback", side_effect=_rollback),
        ):
            yield

    @contextmanager
    def _ensure_search_decorator(self):
        if hasattr(frappe, "validate_and_sanitize_search_inputs"):
            yield
        else:
            with patch.object(
                frappe,
                "validate_and_sanitize_search_inputs",
                lambda fn: fn,
                create=True,
            ):
                yield

    def test_publishes_to_three_targeted_rooms_never_global(self):
        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}
        frappe.set_user("admin@kta.com")

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed(
                "CK-001", reason="islem_yap:Baslat", operator="EMP-1"
            )
            self._after_commit.run()

        expected_payload = {
            "name": "CK-001",
            "reason": "islem_yap:Baslat",
            "operator": "EMP-1",
            "triggered_by": "admin@kta.com",
        }
        self.assertEqual(mock_pub.call_count, 3)

        calls = mock_pub.call_args_list
        self.assertEqual(
            calls[0].args, ("kta_calisma_karti:my_cards_changed", expected_payload)
        )
        self.assertEqual(calls[0].kwargs.get("user"), "op1@kta.com")
        self.assertIsNone(calls[0].kwargs.get("room"))

        self.assertEqual(
            calls[1].args, ("kta_calisma_karti:list_changed", expected_payload)
        )
        self.assertEqual(calls[1].kwargs.get("room"), "doctype:Calisma Karti")
        self.assertIsNone(calls[1].kwargs.get("user"))

        self.assertEqual(
            calls[2].args, ("kta_calisma_karti:doc_changed", expected_payload)
        )
        self.assertEqual(calls[2].kwargs.get("room"), "doc:Calisma Karti/CK-001")
        self.assertIsNone(calls[2].kwargs.get("user"))

        for call in calls:
            self.assertFalse(
                call.kwargs.get("room") is None and call.kwargs.get("user") is None,
                "Global broadcast without room or user is forbidden",
            )

    def test_include_list_false_skips_doctype_room(self):
        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed(
                "CK-001",
                reason="qr:increment",
                operator="EMP-1",
                include_list=False,
            )
            self._after_commit.run()

        events = [c.args[0] for c in mock_pub.call_args_list]
        self.assertEqual(
            events,
            ["kta_calisma_karti:my_cards_changed", "kta_calisma_karti:doc_changed"],
        )
        self.assertEqual(mock_pub.call_args_list[0].kwargs.get("user"), "op1@kta.com")
        self.assertEqual(
            mock_pub.call_args_list[1].kwargs.get("room"), "doc:Calisma Karti/CK-001"
        )

    def test_operator_transfer_notifies_both_operators(self):
        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            },
            "EMP-2": {
                "user_id": "op2@kta.com",
                "company_email": None,
                "personal_email": None,
            },
        }
        users = {
            "op1@kta.com": {"name": "op1@kta.com", "enabled": 1},
            "op2@kta.com": {"name": "op2@kta.com", "enabled": 1},
        }

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed(
                "CK-001",
                reason="doc:on_update",
                operator="EMP-2",
                previous_operator="EMP-1",
            )
            self._after_commit.run()

        my_card_users = [
            c.kwargs.get("user")
            for c in mock_pub.call_args_list
            if c.args[0] == "kta_calisma_karti:my_cards_changed"
        ]
        self.assertEqual(set(my_card_users), {"op1@kta.com", "op2@kta.com"})
        self.assertEqual(len(my_card_users), 2)

    def test_resolve_user_skips_disabled_and_falls_back_to_email(self):
        employees = {
            "EMP-DISABLED": {
                "user_id": "disabled@kta.com",
                "company_email": None,
                "personal_email": None,
            },
            "EMP-COMPANY": {
                "user_id": None,
                "company_email": "company@kta.com",
                "personal_email": "personal@kta.com",
            },
            "EMP-PERSONAL": {
                "user_id": "",
                "company_email": "disabled@kta.com",
                "personal_email": "personal@kta.com",
            },
        }
        users = {
            "disabled@kta.com": {"name": "disabled@kta.com", "enabled": 0},
            "company@kta.com": {"name": "company@kta.com", "enabled": 1},
            "personal@kta.com": {"name": "personal@kta.com", "enabled": 1},
        }

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed("CK-DIS", operator="EMP-DISABLED")
            self._after_commit.run()
            dis_users = [
                c.kwargs.get("user")
                for c in mock_pub.call_args_list
                if c.args[0] == "kta_calisma_karti:my_cards_changed"
            ]
            self.assertEqual(dis_users, [])

            mock_pub.reset_mock()
            publish_calisma_karti_changed("CK-CO", operator="EMP-COMPANY")
            self._after_commit.run()
            co_users = [
                c.kwargs.get("user")
                for c in mock_pub.call_args_list
                if c.args[0] == "kta_calisma_karti:my_cards_changed"
            ]
            self.assertEqual(co_users, ["company@kta.com"])

            mock_pub.reset_mock()
            publish_calisma_karti_changed("CK-PERS", operator="EMP-PERSONAL")
            self._after_commit.run()
            pers_users = [
                c.kwargs.get("user")
                for c in mock_pub.call_args_list
                if c.args[0] == "kta_calisma_karti:my_cards_changed"
            ]
            self.assertEqual(pers_users, ["personal@kta.com"])

    def test_per_commit_coalescing_unions_operators_and_clears_on_rollback(self):
        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            },
            "EMP-2": {
                "user_id": "op2@kta.com",
                "company_email": None,
                "personal_email": None,
            },
        }
        users = {
            "op1@kta.com": {"name": "op1@kta.com", "enabled": 1},
            "op2@kta.com": {"name": "op2@kta.com", "enabled": 1},
        }

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed(
                "CK-001", reason="draft:step1", operator="EMP-1", include_list=False
            )
            publish_calisma_karti_changed(
                "CK-001", reason="islem_yap:Baslat", operator="EMP-2", include_list=True
            )
            self.assertEqual(mock_pub.call_count, 0)

            self._after_commit.run()

            my_card_users = [
                c.kwargs.get("user")
                for c in mock_pub.call_args_list
                if c.args[0] == "kta_calisma_karti:my_cards_changed"
            ]
            list_calls = [
                c
                for c in mock_pub.call_args_list
                if c.args[0] == "kta_calisma_karti:list_changed"
            ]
            doc_calls = [
                c
                for c in mock_pub.call_args_list
                if c.args[0] == "kta_calisma_karti:doc_changed"
            ]

            self.assertEqual(set(my_card_users), {"op1@kta.com", "op2@kta.com"})
            self.assertEqual(len(list_calls), 1)
            self.assertEqual(len(doc_calls), 1)
            self.assertEqual(doc_calls[0].args[1]["reason"], "islem_yap:Baslat")
            self.assertEqual(doc_calls[0].args[1]["operator"], "EMP-2")

            mock_pub.reset_mock()
            publish_calisma_karti_changed(
                "CK-002", reason="will_rollback", operator="EMP-1"
            )
            self._after_rollback.run()
            self._after_commit.run()
            self.assertEqual(mock_pub.call_count, 0)

    def test_transport_error_is_logged_and_never_raises(self):
        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime", side_effect=RuntimeError("redis down")),
            patch("frappe.log_error") as mock_log,
        ):
            publish_calisma_karti_changed("CK-001", reason="updated", operator="EMP-1")
            self._after_commit.run()

        self.assertEqual(mock_log.call_count, 3)

    def test_defer_realtime_flag_prevents_on_update_double_emit(self):
        doc = _make_calisma_karti(name="CK-001", operator="EMP-2")
        doc._doc_before_save = SimpleNamespace(operator="EMP-1")
        doc.db_set = MagicMock()

        with (
            self._ensure_search_decorator(),
            patch(
                "erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti.publish_calisma_karti_changed"
            ) as mock_pub,
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.job_card_sync.remove_time_log_from_job_card"
            ),
        ):
            doc.flags.kta_defer_realtime = True
            doc.on_update()
            mock_pub.assert_not_called()

            doc.flags.kta_defer_realtime = False
            doc.flags.kta_skip_list_realtime = True
            doc.on_update()
            mock_pub.assert_called_once_with(
                "CK-001",
                reason="doc:on_update",
                operator="EMP-2",
                previous_operator="EMP-1",
                include_list=False,
            )

            mock_pub.reset_mock()
            doc.flags.kta_skip_list_realtime = False
            doc.on_update()
            mock_pub.assert_called_once_with(
                "CK-001",
                reason="doc:on_update",
                operator="EMP-2",
                previous_operator="EMP-1",
                include_list=True,
            )

            mock_pub.reset_mock()
            doc.on_cancel()
            mock_pub.assert_called_once_with(
                "CK-001",
                reason="doc:on_cancel",
                operator="EMP-2",
            )

    def test_islem_yap_defers_on_update_and_emits_once_on_commit(self):
        from erpnextkta.kta_calisma_karti.api_impl.cards import (
            _auto_pause_other_active_cards,
            islem_yap,
        )

        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        doc = _make_calisma_karti(
            name="CK-001",
            operator="EMP-1",
            operasyon="OP-MAIN",
            docstatus=0,
            durum="Hazır",
            baslangic_saati=None,
            bitis_saati=None,
            kalite_kontrol="Onay Bekliyor",
            tamamlanan_miktar=0,
            toplam_sure="00:00:00",
            toplam_durus="00:00:00",
            net_calisma_suresi="00:00:00",
            duruslar=[],
            alt_operasyon_kayitlari=[
                SimpleNamespace(name="AO-1", quality_inspection_status="Onaylandı")
            ],
        )
        doc.check_permission = MagicMock()
        doc.reload = MagicMock(side_effect=lambda: doc.flags.clear())
        doc.update_durum = MagicMock()

        def _fake_save(**_kwargs):
            doc.on_update()

        def _fake_submit():
            doc.docstatus = 1
            doc.on_update()

        doc.save = MagicMock(side_effect=_fake_save)
        doc.submit = MagicMock(side_effect=_fake_submit)

        old_doc = _make_calisma_karti(
            name="CK-OLD",
            operator="EMP-1",
            operasyon="OP-MAIN",
            docstatus=0,
            duruslar=[],
        )
        old_doc.get_durum = MagicMock(return_value="calisiyor")
        old_doc.append = MagicMock()
        old_doc.update_durum = MagicMock()
        old_doc.save = MagicMock(side_effect=lambda **_kw: old_doc.on_update())

        with (
            self._ensure_search_decorator(),
            self._patch_commit_hooks(auto_flush_on_commit=True),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.get_doc", return_value=doc),
            patch(
                "frappe.utils.now_datetime", return_value=datetime(2026, 1, 1, 9, 0, 0)
            ),
            patch("frappe.get_all", return_value=[]),
            patch("frappe.get_cached_value", return_value=0),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.cards._assert_can_write_on_doc"
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.cards._get_kart_gecis_modu",
                return_value="soft",
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            islem_yap("CK-001", "Baslat")
            self.assertTrue(doc.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                {c.args[1]["reason"] for c in mock_pub.call_args_list},
                {"islem_yap:Baslat"},
            )

            mock_pub.reset_mock()
            islem_yap("CK-001", "Bitis", tamamlanan_miktar=5)
            self.assertTrue(doc.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                {c.args[1]["reason"] for c in mock_pub.call_args_list},
                {"islem_yap:Bitis"},
            )

            mock_pub.reset_mock()
            with (
                patch("frappe.get_all", return_value=[frappe._dict(name="CK-OLD")]),
                patch("frappe.get_doc", return_value=old_doc),
                patch("frappe.db.get_single_value", return_value="Auto pause"),
            ):
                _auto_pause_other_active_cards(doc, "2026-01-01 09:00:00")
                self._after_commit.run()

            self.assertTrue(old_doc.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                {c.args[1]["reason"] for c in mock_pub.call_args_list}, {"auto_pause"}
            )

    def test_alt_operasyon_defers_on_update_and_commits_after_publish(self):
        with self._ensure_search_decorator():
            from erpnextkta.kta_calisma_karti.api_impl import alt_operasyon

        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        ao_row = frappe._dict(
            name="AO-1", alt_operasyon="OP-SUB", quality_inspection=""
        )
        doc = _make_calisma_karti(
            name="CK-001",
            operator="EMP-1",
            operasyon="OP-MAIN",
            docstatus=0,
            durum="Çalışıyor",
            baslangic_saati="2026-01-01 08:00:00",
            bitis_saati=None,
            alt_operasyon_kayitlari=[ao_row],
            krimp_olcumleri=[],
            enjeksiyon_olcumleri=[],
        )
        doc.check_permission = MagicMock()
        doc.reload = MagicMock()
        doc.append = MagicMock(return_value=ao_row)
        doc.remove = MagicMock()
        doc.get = MagicMock(
            side_effect=lambda field, filters=None: (
                [ao_row]
                if field == "alt_operasyon_kayitlari"
                and (not filters or filters.get("name") == "AO-1")
                else []
            )
        )
        doc.save = MagicMock(side_effect=lambda **_kwargs: doc.on_update())

        ao_master = frappe._dict(name="OP-SUB", title="Sub Op", operasyon_tipi="")

        def _fake_get_doc(doctype, *args, **kwargs):
            if doctype == "Calisma Karti":
                return doc
            return ao_master

        with (
            self._ensure_search_decorator(),
            self._patch_commit_hooks(auto_flush_on_commit=True),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch("frappe.get_cached_doc", return_value=ao_master, create=True),
            patch("frappe.get_cached_value", return_value=0),
            patch.object(alt_operasyon, "_assert_can_write"),
            patch.object(alt_operasyon, "_assert_within_wo_limits"),
            patch.object(alt_operasyon, "_assert_qc_unlocked"),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.qc._update_parent_qc_status_from_alt_ops"
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            alt_operasyon.add_alt_operasyon_kaydi("CK-001", "OP-SUB")
            self.assertTrue(doc.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                mock_pub.call_args_list[0].args[1]["reason"], "alt_operasyon:add"
            )

            mock_pub.reset_mock()
            doc.flags.kta_defer_realtime = False
            alt_operasyon.update_alt_operasyon_kaydi("CK-001", "AO-1", "OP-SUB")
            self.assertTrue(doc.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                mock_pub.call_args_list[0].args[1]["reason"], "alt_operasyon:update"
            )

            mock_pub.reset_mock()
            doc.flags.kta_defer_realtime = False
            alt_operasyon.delete_alt_operasyon_kaydi("CK-001", "AO-1")
            self.assertTrue(doc.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                mock_pub.call_args_list[0].args[1]["reason"], "alt_operasyon:delete"
            )

    def test_create_calisma_karti_passes_operator_and_flushes_on_commit(self):
        from erpnextkta.kta_calisma_karti.api_impl.create import create_calisma_karti

        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        jc_doc = SimpleNamespace(
            name="JC-1",
            work_order="WO-1",
            production_item="ITEM-1",
            for_quantity=10,
            workstation="WS-1",
            has_permission=MagicMock(return_value=True),
        )
        wo_doc = SimpleNamespace(
            name="WO-1",
            docstatus=1,
            status="Not Started",
            production_item="ITEM-1",
            qty=10,
            has_permission=MagicMock(return_value=True),
        )
        ck_doc = _make_calisma_karti(name="CK-NEW", operator="EMP-1")
        ck_doc.insert = MagicMock(side_effect=lambda: ck_doc.on_update())
        ck_doc.as_dict = MagicMock(return_value={"name": "CK-NEW", "operator": "EMP-1"})

        def _fake_get_doc(arg, *args, **kwargs):
            if isinstance(arg, dict):
                return ck_doc
            if arg == "Job Card":
                return jc_doc
            if arg == "Work Order":
                return wo_doc
            if arg == "Employee":
                return SimpleNamespace(department=None)
            return ck_doc

        with (
            self._ensure_search_decorator(),
            self._patch_commit_hooks(auto_flush_on_commit=True),
            patch.object(frappe.local, "form_dict", {}, create=True),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            res = create_calisma_karti(
                is_karti="JC-1",
                operasyon="OP-1",
                is_istasyonu="WS-1",
                operator="EMP-1",
            )

        self.assertEqual(res["name"], "CK-NEW")
        self.assertEqual(mock_pub.call_count, 3)
        self.assertEqual(
            mock_pub.call_args_list[0].args[1]["reason"], "create:calisma_karti"
        )
        self.assertEqual(mock_pub.call_args_list[0].args[1]["operator"], "EMP-1")

    def test_scheduler_tasks_defer_on_update_and_emit_before_commit(self):
        try:
            tasks_mod = importlib.import_module("erpnextkta.tasks")
        except ModuleNotFoundError:
            stubs = {
                "erpnextkta.api": MagicMock(),
                "erpnextkta.kta_stock.label_manager": MagicMock(),
            }
            with patch.dict(sys.modules, stubs):
                tasks_mod = importlib.import_module("erpnextkta.tasks")

        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        doc_submit = _make_calisma_karti(
            name="CK-WEEKLY",
            operator="EMP-1",
            docstatus=0,
            baslangic_saati="2026-01-01 08:00:00",
            bitis_saati="2026-01-01 12:00:00",
        )
        doc_submit.submit = MagicMock(side_effect=lambda: doc_submit.on_update())

        doc_close = _make_calisma_karti(
            name="CK-CLOSE",
            operator="EMP-1",
            operasyon="OP-1",
            docstatus=0,
            durum="Bitmiş",
            baslangic_saati="2026-01-01 08:00:00",
            bitis_saati=None,
            kalite_kontrol="Onay Bekliyor",
            toplam_sure="08:00:00",
            toplam_durus="00:00:00",
            net_calisma_suresi="08:00:00",
            duruslar=[],
        )
        doc_close.update_durum = MagicMock()
        doc_close.append = MagicMock()
        doc_close.save = MagicMock(side_effect=lambda **_kw: doc_close.on_update())

        with (
            self._ensure_search_decorator(),
            self._patch_commit_hooks(auto_flush_on_commit=True),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.get_all", return_value=[frappe._dict(name="CK-WEEKLY")]),
            patch("frappe.get_doc", return_value=doc_submit),
            patch("frappe.logger", return_value=MagicMock()),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            tasks_mod.submit_draft_calisma_kartlari()
            self.assertTrue(doc_submit.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                mock_pub.call_args_list[0].args[1]["reason"],
                "scheduler:weekly_submit",
            )

        with (
            self._ensure_search_decorator(),
            self._patch_commit_hooks(auto_flush_on_commit=True),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.db.get_single_value", return_value=0),
            patch("frappe.get_all", return_value=[frappe._dict(name="CK-CLOSE")]),
            patch("frappe.get_doc", return_value=doc_close),
            patch("frappe.logger", return_value=MagicMock()),
            patch.object(
                tasks_mod, "now_datetime", return_value=datetime(2026, 1, 1, 16, 15)
            ),
            patch.object(tasks_mod, "_submit_linked_quality_inspection"),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.job_card_sync.sync_time_log_to_job_card"
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            tasks_mod.auto_close_timed_out_cards()
            self.assertTrue(doc_close.flags.kta_defer_realtime)
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                mock_pub.call_args_list[0].args[1]["reason"],
                "scheduler:auto_close",
            )

    def test_qc_db_set_flushes_on_request_commit(self):
        with self._ensure_search_decorator():
            from erpnextkta.kta_calisma_karti.api_impl.qc import update_kalite_kontrol

        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}
        card_ops = {"CK-001": "EMP-1"}

        doc = SimpleNamespace(
            name="CK-001",
            operator="EMP-1",
            quality_inspection=None,
            durum="Çalışıyor",
            flags=frappe._dict(),
            check_permission=MagicMock(),
            db_set=MagicMock(),
        )

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db,
                "get_value",
                side_effect=_make_db_get_value(employees, users, card_ops),
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("erpnextkta.kta_calisma_karti.api_impl.qc._require_qc_role"),
            patch("frappe.get_doc", return_value=doc),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            update_kalite_kontrol("CK-001", "Onaylandı")
            self.assertEqual(mock_pub.call_count, 0)

            self._after_commit.run()
            self.assertEqual(mock_pub.call_count, 3)
            self.assertEqual(
                mock_pub.call_args_list[0].args[1]["reason"],
                "qc:update_kalite_kontrol",
            )
            self.assertEqual(mock_pub.call_args_list[0].args[1]["operator"], "EMP-1")

    def test_immediate_fallback_when_after_commit_unavailable(self):
        employees = {
            "EMP-1": {
                "user_id": "op1@kta.com",
                "company_email": None,
                "personal_email": None,
            }
        }
        users = {"op1@kta.com": {"name": "op1@kta.com", "enabled": 1}}

        with (
            patch.object(frappe.db, "after_commit", None, create=True),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed(
                "CK-001", reason="fallback:now", operator="EMP-1"
            )

        self.assertEqual(mock_pub.call_count, 3)
        self.assertEqual(getattr(frappe.local, "_kta_ck_realtime_buffer", {}), {})

    def test_same_user_deduplicates_my_cards_changed(self):
        employees = {
            "EMP-1": {
                "user_id": "shared@kta.com",
                "company_email": None,
                "personal_email": None,
            },
            "EMP-2": {
                "user_id": None,
                "company_email": "shared@kta.com",
                "personal_email": None,
            },
        }
        users = {"shared@kta.com": {"name": "shared@kta.com", "enabled": 1}}

        with (
            self._patch_commit_hooks(),
            patch.object(
                frappe.db, "get_value", side_effect=_make_db_get_value(employees, users)
            ),
            patch.object(
                frappe.db,
                "get_table_columns",
                return_value=["user_id", "company_email", "personal_email"],
            ),
            patch("frappe.publish_realtime") as mock_pub,
        ):
            publish_calisma_karti_changed(
                "CK-001",
                reason="doc:on_update",
                operator="EMP-2",
                previous_operator="EMP-1",
            )
            self._after_commit.run()

        my_card_users = [
            c.kwargs.get("user")
            for c in mock_pub.call_args_list
            if c.args[0] == "kta_calisma_karti:my_cards_changed"
        ]
        self.assertEqual(my_card_users, ["shared@kta.com"])


class TestCalismaKartiRealtimeSchemaAndSetup(KTAUnitTestCase):
    @staticmethod
    def _module_root() -> Path:
        return Path(__file__).resolve().parents[1]

    def test_settings_and_page_json_defaults_and_roles(self):
        root = self._module_root()
        settings = json.loads(
            (
                root
                / "doctype"
                / "kta_calisma_karti_settings"
                / "kta_calisma_karti_settings.json"
            ).read_text(encoding="utf-8")
        )
        list_page = json.loads(
            (
                root / "page" / "list_calisma_cards" / "list_calisma_cards.json"
            ).read_text(encoding="utf-8")
        )
        view_page = json.loads(
            (
                root / "page" / "view_calisma_karti" / "view_calisma_karti.json"
            ).read_text(encoding="utf-8")
        )

        fields_by_name = {
            f["fieldname"]: f for f in settings.get("fields", []) if f.get("fieldname")
        }
        liste_field = fields_by_name["liste_yenileme_araligi_sn"]
        detay_field = fields_by_name["detay_yenileme_araligi_sn"]

        self.assertEqual(liste_field.get("default"), "30")
        self.assertEqual(
            liste_field.get("description"),
            "Tüm kartları izleyen yetkili kullanıcıların liste ekranı için minimum "
            "yenileme aralığı (saniye). Operatörler kendi kartları için anlık "
            "(kısa debounce ile) güncellenir.",
        )
        self.assertEqual(detay_field.get("default"), "3")
        self.assertEqual(
            detay_field.get("description"),
            "Kart detay ekranına dışarıdan seri güncelleme geldiğinde uygulanacak "
            "minimum yenileme aralığı (saniye).",
        )

        list_roles = {r["role"] for r in list_page.get("roles", [])}
        view_roles = {r["role"] for r in view_page.get("roles", [])}
        expected_roles = {
            "Quality Manager",
            "KTA Çalışma Kartı Yöneticisi",
            "KTA Kalite Yöneticisi",
        }
        self.assertTrue(expected_roles.issubset(list_roles))
        self.assertTrue(expected_roles.issubset(view_roles))
        self.assertEqual(list_roles, view_roles)

    def test_setup_permissions_grants_quality_roles_calisma_karti_read_unit(self):
        from erpnextkta.kta_calisma_karti.setup import setup_permissions

        stored_perms: list[dict] = [
            {
                "doctype": "Custom DocPerm",
                "parent": "Calisma Karti",
                "role": "KTA Kalite Kullanıcısı",
                "permlevel": 0,
                "read": 0,
                "write": 1,
            },
            {
                "doctype": "Custom DocPerm",
                "parent": "Calisma Karti Alt Operasyon Kayitlari",
                "role": "KTA Kalite Yöneticisi",
                "permlevel": 1,
                "read": 0,
                "write": 0,
            },
        ]

        def _fake_delete(doctype, filters):
            if doctype != "Custom DocPerm":
                return
            stored_perms[:] = [
                row
                for row in stored_perms
                if not all(row.get(k) == v for k, v in filters.items())
            ]

        def _fake_get_doc(payload):
            def _insert(ignore_permissions=False):
                self.assertTrue(ignore_permissions)
                stored_perms.append(dict(payload))

            return SimpleNamespace(insert=_insert)

        with (
            patch.object(frappe.db, "delete", side_effect=_fake_delete),
            patch("frappe.get_doc", side_effect=_fake_get_doc),
            patch.object(frappe.db, "commit") as mock_commit,
        ):
            setup_permissions()

        self.assertEqual(mock_commit.call_count, 1)

        def _find(parent: str, role: str, permlevel: int) -> list[dict]:
            return [
                row
                for row in stored_perms
                if row.get("parent") == parent
                and row.get("role") == role
                and cint(row.get("permlevel")) == permlevel
            ]

        for role in (
            "KTA Kalite Kullanıcısı",
            "KTA Kalite Yöneticisi",
            "Quality Manager",
        ):
            rows_lvl0 = _find("Calisma Karti", role, 0)
            self.assertEqual(
                len(rows_lvl0),
                1,
                f"Expected single Calisma Karti permlevel=0 row for {role}",
            )
            self.assertEqual(cint(rows_lvl0[0].get("read")), 1)
            for flag in ("write", "create", "delete", "submit", "cancel", "amend"):
                self.assertEqual(cint(rows_lvl0[0].get(flag)), 0)

            rows_lvl1 = _find("Calisma Karti", role, 1)
            self.assertEqual(
                len(rows_lvl1),
                1,
                f"Expected single Calisma Karti permlevel=1 row for {role}",
            )
            self.assertEqual(cint(rows_lvl1[0].get("read")), 1)
            self.assertEqual(cint(rows_lvl1[0].get("write")), 1)

        sub_op_rows = _find(
            "Calisma Karti Alt Operasyon Kayitlari", "KTA Kalite Yöneticisi", 1
        )
        self.assertEqual(len(sub_op_rows), 1)
        self.assertEqual(cint(sub_op_rows[0].get("read")), 1)
        self.assertEqual(cint(sub_op_rows[0].get("write")), 1)


@unittest.skipUnless(
    getattr(frappe, "local", None) and getattr(frappe.local, "site", None),
    "Requires live Frappe site DB",
)
class TestCalismaKartiRealtimePermissions(KTABaseTestCase):
    def test_setup_permissions_grants_quality_roles_calisma_karti_read(self):
        from erpnextkta.kta_calisma_karti.setup import (
            create_kta_roles,
            setup_permissions,
        )

        create_kta_roles()
        setup_permissions()

        for role in (
            "KTA Kalite Kullanıcısı",
            "KTA Kalite Yöneticisi",
            "Quality Manager",
        ):
            rows = frappe.get_all(
                "Custom DocPerm",
                filters={"parent": "Calisma Karti", "role": role, "permlevel": 0},
                fields=[
                    "read",
                    "write",
                    "create",
                    "delete",
                    "submit",
                    "cancel",
                    "amend",
                ],
            )
            self.assertEqual(len(rows), 1)
            self.assertEqual(cint(rows[0].read), 1)
            for flag in ("write", "create", "delete", "submit", "cancel", "amend"):
                self.assertEqual(cint(rows[0].get(flag)), 0)

        qm_lvl1 = frappe.get_all(
            "Custom DocPerm",
            filters={
                "parent": "Calisma Karti",
                "role": "Quality Manager",
                "permlevel": 1,
            },
            fields=["read", "write"],
        )
        self.assertEqual(len(qm_lvl1), 1)
        self.assertEqual(cint(qm_lvl1[0].read), 1)
        self.assertEqual(cint(qm_lvl1[0].write), 1)

        sub_op_mgr = frappe.get_all(
            "Custom DocPerm",
            filters={
                "parent": "Calisma Karti Alt Operasyon Kayitlari",
                "role": "KTA Kalite Yöneticisi",
                "permlevel": 1,
            },
            fields=["read", "write"],
        )
        self.assertEqual(len(sub_op_mgr), 1)
        self.assertEqual(cint(sub_op_mgr[0].read), 1)
        self.assertEqual(cint(sub_op_mgr[0].write), 1)
