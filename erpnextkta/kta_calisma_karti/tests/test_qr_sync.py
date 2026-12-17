from __future__ import annotations

import copy
import unittest
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.utils import add_to_date, cint, flt, now_datetime

from erpnextkta.kta_calisma_karti.doctype.calisma_karti.calisma_karti import (
    CalismaKarti,
)
from erpnextkta.tests.test_utils import (
    KTATestCase,
    KTAUnitTestCase,
    create_test_item,
    create_test_job_card,
    create_test_work_order,
)

LIVE_DB_AVAILABLE = bool(
    getattr(frappe, "local", None)
    and getattr(frappe.local, "site", None)
    and not getattr(frappe, "_is_local_shim", False)
)


class _LocalCallbackList(list):
    def add(self, fn):
        if fn not in self:
            self.append(fn)

    def run(self):
        items = list(self)
        self.clear()
        for fn in items:
            fn()


class _FakeQRDB:
    """In-memory behavioral database harness for testing qr_sync.py."""

    def __init__(self, uoms: set[str] | None = None):
        self.settings: dict[str, object] = {
            "qr_integration_enabled": 1,
            "ariza_devam_modu": "Esnek (Soft)",
            "auto_pause_durus_nedeni": "Otomatik Duruş",
            "tolerans_saat": 8,
            "vardiya_kapasite_sinirini_devre_disi_birak": 1,
            "max_kart_suresi_dk": 430,
            "kart_uyari_suresi_dk": 400,
            "mukerrer_kalite_kontrolu_yap": 0,
        }
        self.employees: dict[str, dict] = {}
        self.users: dict[str, dict] = {}
        self.operations: dict[str, dict] = {}
        self.subops: dict[str, dict] = {}
        self.work_orders: dict[str, dict] = {}
        self.cards: dict[str, dict] = {}
        self.item_customer_details: list[dict] = []
        self.maintenance_logs: list[dict] = []
        self.stock_entries: list[dict] = []
        self.uoms: set[str] = set(uoms if uoms is not None else {"Nos"})

        self.lock_trace: list[tuple[str, str, str]] = []
        self.commits: int = 0
        self.rollbacks: list[str | None] = []
        self.savepoints_created: list[str] = []
        self._savepoint_snapshots: dict[str, dict] = {}
        self._row_seq: int = 0
        self.after_commit = _LocalCallbackList()
        self.after_rollback = _LocalCallbackList()
        self.log_errors: list[tuple[str, str]] = []
        self.published_events: list[tuple[str, dict, dict]] = []

    def next_row_name(self) -> str:
        self._row_seq += 1
        return f"AOK-ROW-{self._row_seq:04d}"

    def add_employee(
        self,
        emp_name: str,
        user_id: str | None = None,
        company_email: str | None = None,
        personal_email: str | None = None,
        enabled: int = 1,
    ):
        self.employees[emp_name] = {
            "name": emp_name,
            "user_id": user_id,
            "company_email": company_email,
            "personal_email": personal_email,
        }
        for email in (user_id, company_email, personal_email):
            if email and email not in self.users:
                self.users[email] = {"name": email, "enabled": enabled}

    def add_operation(
        self,
        name: str,
        *,
        alt_operasyon_bazli_kalite: int = 0,
        yuzde_yuz_kalite_kontrol: int = 1,
    ):
        self.operations[name] = {
            "name": name,
            "calisma_karti_op": name,
            "alt_operasyon_bazli_kalite": alt_operasyon_bazli_kalite,
            "yuzde_yuz_kalite_kontrol": yuzde_yuz_kalite_kontrol,
        }

    def add_subop(self, name: str, parent_operation: str, **overrides):
        row = {
            "name": name,
            "title": overrides.pop("title", name),
            "parent_operation": parent_operation,
            "is_active": 1,
            "docstatus": 1,
            "qr_integration_enabled": 1,
            "qr_expected_length": 33,
            "qr_item_code_position": "End",
            "qr_item_code_start": 0,
            "qr_item_code_length": 10,
            "qr_item_code_source": "Item Code",
            "qr_enforce_target_qty_limit": 1,
            "qr_auto_finish_on_switch": 1,
        }
        row.update(overrides)
        self.subops[name] = row
        return row

    def add_work_order(
        self,
        name: str,
        *,
        qty: float = 10.0,
        docstatus: int = 1,
        status: str = "In Process",
    ):
        self.work_orders[name] = {
            "name": name,
            "qty": qty,
            "docstatus": docstatus,
            "status": status,
        }
        return self.work_orders[name]

    def add_card(self, name: str, **overrides):
        data = {
            "doctype": "Calisma Karti",
            "name": name,
            "operator": "EMP-1",
            "operasyon": "OP-MAIN",
            "custom_work_order": "MFG-WO-2026-00099",
            "is_karti": "JC-001",
            "is_istasyonu": "WS-001",
            "urun_kodu": "ITEM-00001",
            "uretilecek_miktar": 10.0,
            "tamamlanan_miktar": 0.0,
            "kalite_kontrol": "Onay Bekliyor",
            "durum": "Hazır",
            "baslangic_saati": None,
            "bitis_saati": None,
            "docstatus": 0,
            "creation": "2026-12-17 08:00:00",
            "scrap_stock_entry": None,
            "duruslar": [],
            "alt_operasyon_kayitlari": [],
            "krimp_olcumleri": [],
            "enjeksiyon_olcumleri": [],
            "hurdalar": [],
        }
        data.update(overrides)
        for row in data["alt_operasyon_kayitlari"]:
            if not row.get("name"):
                row["name"] = self.next_row_name()
        for row in data["hurdalar"]:
            if not row.get("name"):
                row["name"] = self.next_row_name()
        self.cards[name] = copy.deepcopy(data)
        return self.cards[name]

    def _build_card_doc(self, name: str) -> CalismaKarti:
        raw = copy.deepcopy(self.cards[name])
        duruslar = [frappe._dict(d) for d in raw.pop("duruslar", [])]
        alt_ops = [frappe._dict(r) for r in raw.pop("alt_operasyon_kayitlari", [])]
        krimp = [frappe._dict(r) for r in raw.pop("krimp_olcumleri", [])]
        enj = [frappe._dict(r) for r in raw.pop("enjeksiyon_olcumleri", [])]
        hurdalar = [frappe._dict(r) for r in raw.pop("hurdalar", [])]

        doc = CalismaKarti(raw)
        doc.duruslar = duruslar
        doc.alt_operasyon_kayitlari = alt_ops
        doc.krimp_olcumleri = krimp
        doc.enjeksiyon_olcumleri = enj
        doc.hurdalar = hurdalar
        doc._doc_before_save = SimpleNamespace(operator=raw.get("operator"))

        def _get(field, filters=None):
            if field in (
                "alt_operasyon_kayitlari",
                "duruslar",
                "krimp_olcumleri",
                "enjeksiyon_olcumleri",
                "hurdalar",
            ):
                items = getattr(doc, field, []) or []
                if isinstance(filters, dict):
                    return [
                        r
                        for r in items
                        if all(r.get(k) == v for k, v in filters.items())
                    ]
                return items
            return getattr(doc, field, None)

        def _append(tablefield, payload):
            new_row = frappe._dict(payload)
            if not new_row.get("name"):
                new_row["name"] = self.next_row_name()
            rows = getattr(doc, tablefield, None)
            if rows is None:
                rows = []
                setattr(doc, tablefield, rows)
            rows.append(new_row)
            return new_row

        def _remove(row):
            for tablefield in (
                "alt_operasyon_kayitlari",
                "duruslar",
                "krimp_olcumleri",
                "enjeksiyon_olcumleri",
                "hurdalar",
            ):
                items = getattr(doc, tablefield, [])
                if row in items:
                    items.remove(row)
                    return

        def _persist():
            for row in doc.alt_operasyon_kayitlari:
                if not row.get("name"):
                    row["name"] = self.next_row_name()
            stored = {
                "doctype": "Calisma Karti",
                "name": doc.name,
                "operator": doc.operator,
                "operasyon": doc.operasyon,
                "custom_work_order": doc.custom_work_order,
                "is_karti": doc.is_karti,
                "is_istasyonu": doc.is_istasyonu,
                "urun_kodu": doc.urun_kodu,
                "uretilecek_miktar": doc.uretilecek_miktar,
                "tamamlanan_miktar": doc.tamamlanan_miktar,
                "kalite_kontrol": doc.kalite_kontrol,
                "durum": doc.durum,
                "baslangic_saati": doc.baslangic_saati,
                "bitis_saati": doc.bitis_saati,
                "toplam_sure": doc.toplam_sure,
                "toplam_durus": doc.toplam_durus,
                "net_calisma_suresi": doc.net_calisma_suresi,
                "scrap_stock_entry": doc.scrap_stock_entry,
                "docstatus": cint(doc.docstatus),
                "creation": doc.creation,
                "duruslar": [dict(r) for r in doc.duruslar],
                "alt_operasyon_kayitlari": [
                    dict(r) for r in doc.alt_operasyon_kayitlari
                ],
                "krimp_olcumleri": [dict(r) for r in doc.krimp_olcumleri],
                "enjeksiyon_olcumleri": [dict(r) for r in doc.enjeksiyon_olcumleri],
                "hurdalar": [dict(r) for r in doc.hurdalar],
            }
            self.cards[doc.name] = stored

        def _save(**_kwargs):
            doc.validate()
            _persist()
            doc.on_update()
            return doc

        def _submit(**_kwargs):
            doc.before_submit()
            doc.docstatus = 1
            _persist()
            doc.on_update()
            return doc

        def _reload():
            fresh = self._build_card_doc(doc.name)
            doc.__dict__.update(fresh.__dict__)
            doc.flags = frappe._dict()
            return doc

        def _db_set(fieldname, value=None, **_kwargs):
            if isinstance(fieldname, dict):
                for k, v in fieldname.items():
                    setattr(doc, k, v)
                    self.cards[doc.name][k] = v
            else:
                setattr(doc, fieldname, value)
                self.cards[doc.name][fieldname] = value

        doc.get = _get
        doc.append = _append
        doc.remove = _remove
        doc.save = _save
        doc.submit = _submit
        doc.reload = _reload
        doc.db_set = _db_set
        doc.check_permission = lambda *_a, **_kw: None
        return doc

    def _matches(self, row: dict, filters: dict | None) -> bool:
        if not filters:
            return True
        for key, expected in filters.items():
            actual = row.get(key)
            if isinstance(expected, (list, tuple)) and len(expected) == 2:
                op, target = expected
                op_low = str(op).lower()
                if op_low == "<":
                    if not (actual is not None and actual < target):
                        return False
                elif op_low == "!=":
                    if actual == target:
                        return False
                elif op_low == "in":
                    if actual not in target:
                        return False
                elif op_low == "not in":
                    if actual in target:
                        return False
                elif op_low == "is":
                    if target == "not set" and actual is not None and actual != "":
                        return False
                    if target == "set" and (actual is None or actual == ""):
                        return False
                else:
                    raise AssertionError(f"Unsupported filter op: {op}")
            else:
                if actual != expected:
                    return False
        return True

    @contextmanager
    def patch_frappe(self):
        def _get_single_value(doctype, fieldname):
            if doctype == "KTA Calisma Karti Settings":
                return self.settings.get(fieldname)
            return None

        def _get_table_columns(doctype):
            if doctype == "Employee":
                return ["name", "user_id", "company_email", "personal_email"]
            return []

        def _exists(doctype, filters=None):
            if doctype == "UOM":
                return filters in self.uoms
            if doctype == "Calisma Karti":
                return filters in self.cards
            if doctype == "Work Order":
                return filters in self.work_orders
            return False

        def _get_value(
            doctype, filters, fieldname=None, as_dict=False, for_update=False, **_kw
        ):
            if doctype == "Employee":
                if isinstance(filters, str):
                    row = self.employees.get(filters)
                else:
                    row = next(
                        (
                            e
                            for e in self.employees.values()
                            if self._matches(e, filters)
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

            if doctype == "User" and isinstance(filters, str):
                usr = self.users.get(filters)
                if not usr:
                    return None
                if isinstance(fieldname, (list, tuple)):
                    data = {f: usr.get(f) for f in fieldname}
                    return frappe._dict(data) if as_dict else tuple(data.values())
                return usr.get(fieldname) if isinstance(fieldname, str) else usr

            if doctype == "KTA Calisma Karti Operasyonlari" and isinstance(
                filters, str
            ):
                op = self.operations.get(filters)
                if not op:
                    return None
                if isinstance(fieldname, (list, tuple)):
                    data = {f: op.get(f) for f in fieldname}
                    return frappe._dict(data) if as_dict else tuple(data.values())
                return op.get(fieldname)

            if doctype == "KTA Calisma Karti Alt Operasyonlari" and isinstance(
                filters, str
            ):
                sub = self.subops.get(filters)
                if not sub:
                    return None
                if isinstance(fieldname, (list, tuple)):
                    data = {f: sub.get(f) for f in fieldname}
                    return frappe._dict(data) if as_dict else tuple(data.values())
                return sub.get(fieldname)

            if doctype == "Work Order" and isinstance(filters, str):
                wo = self.work_orders.get(filters)
                if not wo:
                    return None
                if isinstance(fieldname, (list, tuple)):
                    data = {f: wo.get(f) for f in fieldname}
                    return frappe._dict(data) if as_dict else tuple(data.values())
                return wo.get(fieldname)

            if doctype == "Calisma Karti" and isinstance(filters, str):
                ck = self.cards.get(filters)
                if not ck:
                    return None
                if isinstance(fieldname, (list, tuple)):
                    data = {f: ck.get(f) for f in fieldname}
                    return frappe._dict(data) if as_dict else tuple(data.values())
                return ck.get(fieldname)

            if doctype == "Asset Maintenance Log":
                row = next(
                    (r for r in self.maintenance_logs if self._matches(r, filters)),
                    None,
                )
                if not row:
                    return None
                return row.get(fieldname) if isinstance(fieldname, str) else row

            return None

        def _get_cached_value(doctype, name, fieldname, **_kw):
            return _get_value(doctype, name, fieldname)

        def _set_value(doctype, name, fieldname, value=None, **_kw):
            if doctype == "Calisma Karti" and name in self.cards:
                if isinstance(fieldname, dict):
                    self.cards[name].update(fieldname)
                else:
                    self.cards[name][fieldname] = value

        def _get_all(
            doctype,
            filters=None,
            fields=None,
            order_by=None,
            limit=None,
            limit_page_length=None,
            **_kw,
        ):
            if doctype == "KTA Calisma Karti Alt Operasyonlari":
                rows = [
                    frappe._dict(copy.deepcopy(r))
                    for r in self.subops.values()
                    if self._matches(r, filters)
                ]
            elif doctype == "KTA Calisma Karti Operasyonlari":
                rows = [
                    frappe._dict(copy.deepcopy(r))
                    for r in self.operations.values()
                    if self._matches(r, filters)
                ]
            elif doctype == "Calisma Karti":
                rows = [
                    frappe._dict(copy.deepcopy(r))
                    for r in self.cards.values()
                    if self._matches(r, filters)
                ]
            elif doctype == "Work Order":
                rows = [
                    frappe._dict(copy.deepcopy(r))
                    for r in self.work_orders.values()
                    if self._matches(r, filters)
                ]
            elif doctype == "Item Customer Detail":
                rows = [
                    frappe._dict(copy.deepcopy(r))
                    for r in self.item_customer_details
                    if self._matches(r, filters)
                ]
            elif doctype == "Operasyon Duruslari":
                rows = []
                for ck_name, ck in self.cards.items():
                    for d in ck.get("duruslar", []):
                        entry = {"parent": ck_name, "parenttype": "Calisma Karti", **d}
                        if self._matches(entry, filters):
                            rows.append(frappe._dict(entry))
            elif doctype == "Calisma Karti Alt Operasyon Kayitlari":
                rows = []
                for ck_name, ck in self.cards.items():
                    for r in ck.get("alt_operasyon_kayitlari", []):
                        entry = {"parent": ck_name, "parenttype": "Calisma Karti", **r}
                        if self._matches(entry, filters):
                            rows.append(frappe._dict(entry))
            elif doctype == "Stock Entry":
                rows = [
                    frappe._dict(copy.deepcopy(r))
                    for r in self.stock_entries
                    if self._matches(r, filters)
                ]
                if order_by and "posting_date desc" in order_by:
                    rows.sort(
                        key=lambda r: (
                            str(r.get("posting_date") or ""),
                            str(r.get("posting_time") or ""),
                        ),
                        reverse=True,
                    )
            else:
                rows = []

            if order_by == "name asc":
                rows.sort(key=lambda r: r.get("name") or "")

            eff_limit = limit if limit is not None else limit_page_length
            if eff_limit is not None:
                rows = rows[:eff_limit]
            return rows

        def _get_doc(doctype, name=None, for_update=False, **_kw):
            if doctype == "Calisma Karti":
                if name not in self.cards:
                    raise frappe.DoesNotExistError(name)
                if for_update:
                    self.lock_trace.append(
                        ("get_doc_for_update", "Calisma Karti", name)
                    )
                return self._build_card_doc(name)
            if doctype == "Quality Inspection":
                return frappe._dict(
                    {"name": name, "docstatus": 1, "owner": "qc@kta.com"}
                )
            return frappe._dict({"doctype": doctype, "name": name})

        def _sql(query, values=None, as_dict=False, **_kw):
            q = " ".join(str(query).split())
            if (
                "FROM `tabWork Order`" in q
                and "WHERE name = %s" in q
                and "FOR UPDATE" in q
            ):
                wo_name = values[0] if values else None
                self.lock_trace.append(("sql_for_update", "Work Order", wo_name))
                wo = self.work_orders.get(wo_name)
                if not wo:
                    return []
                row = copy.deepcopy(wo)
                return [frappe._dict(row)] if as_dict else [tuple(row.values())]

            if (
                "FROM `tabCalisma Karti Alt Operasyon Kayitlari` aok" in q
                and "SUM(" in q
            ):
                # Params order: (sub_op, wo_or_card) or (wo_or_card, sub_op) — match by value
                vals = list(values or ())
                by_wo = "ck.custom_work_order = %s" in q
                by_card = "ck.name = %s" in q
                total = 0.0
                for ck in self.cards.values():
                    if cint(ck.get("docstatus")) == 2:
                        continue
                    op = self.operations.get(ck.get("operasyon") or "", {})
                    is_alt_qc = cint(op.get("alt_operasyon_bazli_kalite") or 0) == 1
                    if (
                        not is_alt_qc
                        and (ck.get("kalite_kontrol") or "").strip() == "Reddedildi"
                    ):
                        continue
                    if by_wo:
                        # Support either parameter ordering cleanly by checking query token order
                        idx_wo = q.find("ck.custom_work_order = %s")
                        idx_ao = q.find("aok.alt_operasyon = %s")
                        wo_param, ao_param = (
                            (vals[0], vals[1])
                            if idx_wo < idx_ao
                            else (vals[1], vals[0])
                        )
                        if ck.get("custom_work_order") != wo_param:
                            continue
                    elif by_card:
                        idx_ck = q.find("ck.name = %s")
                        idx_ao = q.find("aok.alt_operasyon = %s")
                        ck_param, ao_param = (
                            (vals[0], vals[1])
                            if idx_ck < idx_ao
                            else (vals[1], vals[0])
                        )
                        if ck.get("name") != ck_param:
                            continue
                    else:
                        ao_param = vals[0]
                    for r in ck.get("alt_operasyon_kayitlari", []):
                        if r.get("alt_operasyon") != ao_param:
                            continue
                        qi_stat = (r.get("quality_inspection_status") or "").strip()
                        if qi_stat in ("Reddedildi", "Rejected", "Red"):
                            continue
                        total += flt(r.get("islem_adedi_1") or 0)
                if as_dict:
                    return [frappe._dict({"total": total})]
                return [(total,)]

            if "FROM `tabCalisma Karti`" in q and "FOR UPDATE" in q:
                return []

            return []

        def _savepoint(name):
            self.savepoints_created.append(name)
            self._savepoint_snapshots[name] = {
                "cards": copy.deepcopy(self.cards),
                "work_orders": copy.deepcopy(self.work_orders),
            }

        def _rollback(save_point=None, **_kw):
            self.rollbacks.append(save_point)
            if save_point and save_point in self._savepoint_snapshots:
                snap = self._savepoint_snapshots.pop(save_point)
                self.cards = copy.deepcopy(snap["cards"])
                self.work_orders = copy.deepcopy(snap["work_orders"])
            elif save_point is None:
                self.after_rollback.run()

        def _commit():
            self.commits += 1
            self.after_commit.run()

        def _log_error(title="", message="", **_kw):
            self.log_errors.append((str(title), str(message)))

        def _publish_realtime(event, message=None, **kwargs):
            self.published_events.append((event, copy.deepcopy(message), kwargs))

        if hasattr(frappe.local, "_kta_ck_realtime_buffer"):
            delattr(frappe.local, "_kta_ck_realtime_buffer")

        with (
            patch.object(frappe.db, "get_single_value", side_effect=_get_single_value),
            patch.object(
                frappe.db, "get_table_columns", side_effect=_get_table_columns
            ),
            patch.object(frappe.db, "exists", side_effect=_exists),
            patch.object(frappe.db, "get_value", side_effect=_get_value),
            patch.object(frappe.db, "set_value", side_effect=_set_value),
            patch.object(frappe.db, "sql", side_effect=_sql),
            patch.object(frappe.db, "savepoint", side_effect=_savepoint),
            patch.object(frappe.db, "rollback", side_effect=_rollback),
            patch.object(frappe.db, "commit", side_effect=_commit),
            patch.object(frappe.db, "after_commit", self.after_commit, create=True),
            patch.object(frappe.db, "after_rollback", self.after_rollback, create=True),
            patch("frappe.get_cached_value", side_effect=_get_cached_value),
            patch("frappe.get_all", side_effect=_get_all),
            patch("frappe.get_doc", side_effect=_get_doc),
            patch("frappe.log_error", side_effect=_log_error),
            patch("frappe.publish_realtime", side_effect=_publish_realtime),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_calisma_karti_hurdalar_to_se"
            ),
            patch(
                "erpnextkta.kta_calisma_karti.api_impl.job_card_sync.sync_time_log_to_job_card"
            ),
        ):
            yield


class TestQRSyncParsing(KTAUnitTestCase):
    def test_is_qr_integration_enabled(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            is_qr_integration_enabled,
        )

        for val, expected in (
            (None, False),
            (0, False),
            ("0", False),
            (1, True),
            ("1", True),
        ):
            with patch.object(frappe.db, "get_single_value", return_value=val):
                self.assertIs(is_qr_integration_enabled(), expected)

    def test_extract_code_end_start_range_and_bounds(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import _extract_code_from_qr

        qr33 = "12345678901234567890123ITEM-00001"
        self.assertEqual(len(qr33), 33)

        # End mode with exact expected length
        self.assertEqual(
            _extract_code_from_qr(
                f"  {qr33}  ",
                {
                    "qr_expected_length": 33,
                    "qr_item_code_position": "End",
                    "qr_item_code_length": 10,
                },
            ),
            "ITEM-00001",
        )

        # Mismatched expected length returns None cleanly
        self.assertIsNone(
            _extract_code_from_qr(
                "SHORT",
                {
                    "qr_expected_length": 33,
                    "qr_item_code_position": "End",
                    "qr_item_code_length": 10,
                },
            )
        )

        # qr_expected_length == 0 permits arbitrary non-empty length
        self.assertEqual(
            _extract_code_from_qr(
                "ABC123456789",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Start",
                    "qr_item_code_length": 6,
                },
            ),
            "ABC123",
        )

        # Start mode shorter than item_code_length -> None (no partial/empty string)
        self.assertIsNone(
            _extract_code_from_qr(
                "ABC",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Start",
                    "qr_item_code_length": 6,
                },
            )
        )
        self.assertIsNone(
            _extract_code_from_qr(
                "ABC",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "End",
                    "qr_item_code_length": 6,
                },
            )
        )

        # Range mode valid & out-of-bounds
        self.assertEqual(
            _extract_code_from_qr(
                "00000CUST-7777ZZZZ",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Range",
                    "qr_item_code_start": 5,
                    "qr_item_code_length": 9,
                },
            ),
            "CUST-7777",
        )
        self.assertIsNone(
            _extract_code_from_qr(
                "00000CUST",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Range",
                    "qr_item_code_start": 5,
                    "qr_item_code_length": 9,
                },
            )
        )
        self.assertIsNone(
            _extract_code_from_qr(
                "00000CUST-7777",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Range",
                    "qr_item_code_start": -1,
                    "qr_item_code_length": 5,
                },
            )
        )
        self.assertIsNone(
            _extract_code_from_qr(
                "00000CUST-7777",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Range",
                    "qr_item_code_start": 0,
                    "qr_item_code_length": 0,
                },
            )
        )

        # Empty, whitespace-only slice, or negative expected length -> None
        self.assertIsNone(
            _extract_code_from_qr(
                "   ",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "End",
                    "qr_item_code_length": 2,
                },
            )
        )
        self.assertIsNone(
            _extract_code_from_qr(
                "ABC     DEF",
                {
                    "qr_expected_length": 0,
                    "qr_item_code_position": "Range",
                    "qr_item_code_start": 3,
                    "qr_item_code_length": 5,
                },
            )
        )
        self.assertIsNone(
            _extract_code_from_qr(
                qr33,
                {
                    "qr_expected_length": -5,
                    "qr_item_code_position": "End",
                    "qr_item_code_length": 5,
                },
            )
        )

    def test_natural_wo_key_ordering(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import _natural_wo_key

        names = [
            None,
            "MFG-WO-2026-00100",
            "",
            "MFG-WO-2026-00099",
            "MFG-WO-2026-01000",
            "MFG-WO-2026-00009",
        ]
        ordered = sorted(names, key=_natural_wo_key)
        self.assertEqual(
            ordered,
            [
                "MFG-WO-2026-00009",
                "MFG-WO-2026-00099",
                "MFG-WO-2026-00100",
                "MFG-WO-2026-01000",
                None,
                "",
            ],
        )


class TestQRSyncLogic(KTAUnitTestCase):
    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        frappe.set_user("op1@kta.com")

    def tearDown(self):
        frappe.set_user(self._orig_user)
        super().tearDown()

    def _base_db(self, *, uoms: set[str] | None = None) -> _FakeQRDB:
        db = _FakeQRDB(uoms=uoms)
        db.add_employee("EMP-1", user_id="op1@kta.com")
        db.add_operation("OP-MAIN", alt_operasyon_bazli_kalite=0)
        db.add_subop(
            "OP-MAIN-QR",
            "OP-MAIN",
            title="Final Inspection",
            qr_expected_length=33,
            qr_item_code_position="End",
            qr_item_code_length=10,
            qr_item_code_source="Item Code",
        )
        return db

    def test_no_employee_and_no_open_work_card_warnings(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        db = self._base_db()
        db.add_work_order("MFG-WO-2026-00099", qty=5)
        db.add_card("CK-001", urun_kodu="ITEM-00001")

        with db.patch_frappe():
            # Unknown user -> no_employee, zero mutations/commits
            res_emp = resolve_and_apply_qr_scan(
                "0" * 23 + "ITEM-00001", "missing@kta.com"
            )
            self.assertEqual(res_emp["ok"], False)
            self.assertEqual(res_emp["reason"], "no_employee")
            self.assertEqual(db.commits, 0)
            self.assertEqual(db.cards["CK-001"]["durum"], "Hazır")
            self.assertEqual(db.cards["CK-001"]["alt_operasyon_kayitlari"], [])

            # Different product -> no_open_work_card
            res_item = resolve_and_apply_qr_scan("0" * 23 + "ITEM-99999", "op1@kta.com")
            self.assertEqual(res_item["ok"], False)
            self.assertEqual(res_item["reason"], "no_open_work_card")
            self.assertEqual(db.commits, 0)
            self.assertEqual(db.cards["CK-001"]["durum"], "Hazır")

            # Classic rejected card excluded -> no_open_work_card
            db.cards["CK-001"]["kalite_kontrol"] = "Reddedildi"
            res_rej = resolve_and_apply_qr_scan("0" * 23 + "ITEM-00001", "op1@kta.com")
            self.assertEqual(res_rej["ok"], False)
            self.assertEqual(res_rej["reason"], "no_open_work_card")
            self.assertEqual(db.commits, 0)

    def test_customer_item_code_matching(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        db = self._base_db()
        db.subops["OP-MAIN-QR"]["qr_item_code_source"] = "Customer Item Code"
        db.subops["OP-MAIN-QR"]["qr_expected_length"] = 0
        db.subops["OP-MAIN-QR"]["qr_item_code_position"] = "Range"
        db.subops["OP-MAIN-QR"]["qr_item_code_start"] = 4
        db.subops["OP-MAIN-QR"]["qr_item_code_length"] = 8

        db.add_work_order("MFG-WO-2026-00099", qty=5)
        db.add_card("CK-CUST-1", urun_kodu="INTERNAL-1")
        db.item_customer_details.append(
            {
                "parenttype": "Item",
                "parent": "INTERNAL-1",
                "ref_code": "CUST-901",
            }
        )

        with db.patch_frappe():
            # Internal item code must NOT match when source is Customer Item Code
            miss = resolve_and_apply_qr_scan("AAAAINTERNAL", "op1@kta.com")
            self.assertEqual(miss["ok"], False)
            self.assertEqual(miss["reason"], "no_open_work_card")

            hit = resolve_and_apply_qr_scan("2026CUST-901SERIAL", "op1@kta.com")
            self.assertEqual(hit["ok"], True)
            self.assertEqual(hit["calisma_karti"], "CK-CUST-1")
            self.assertEqual(hit["item_code"], "INTERNAL-1")
            self.assertEqual(hit["card_qty"], 1.0)
            self.assertEqual(db.commits, 0)

    def test_fifo_oldest_wo_and_spillover_on_limit(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        # Explicitly seed only "Nos" (like clean English CI DB)
        db = self._base_db(uoms={"Nos"})
        db.subops["OP-MAIN-QR"]["qr_auto_finish_on_switch"] = 0
        db.add_work_order("MFG-WO-2026-00099", qty=2)
        db.add_work_order("MFG-WO-2026-00100", qty=2)
        # Insert newer WO first to prove natural FIFO sort picks 00099 first
        db.add_card(
            "CK-100",
            custom_work_order="MFG-WO-2026-00100",
            urun_kodu="ITEM-00001",
            creation="2026-12-17 07:00:00",
        )
        db.add_card(
            "CK-099",
            custom_work_order="MFG-WO-2026-00099",
            urun_kodu="ITEM-00001",
            creation="2026-12-17 08:00:00",
        )

        qr_base = "X" * 23 + "ITEM-00001"
        with db.patch_frappe():
            r1 = resolve_and_apply_qr_scan(qr_base, "op1@kta.com")
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["calisma_karti"], "CK-099")
            self.assertEqual(r1["work_order"], "MFG-WO-2026-00099")
            self.assertEqual(r1["wo_total_qty"], 1.0)
            self.assertEqual(r1["wo_target_qty"], 2.0)
            self.assertFalse(r1["target_reached"])
            self.assertTrue(r1["card_started"])
            self.assertEqual(
                db.cards["CK-099"]["alt_operasyon_kayitlari"][0]["uom"], "Nos"
            )

            # Verify deterministic lock order: Work Order BEFORE Calisma Karti
            wo_idx = db.lock_trace.index(
                ("sql_for_update", "Work Order", "MFG-WO-2026-00099")
            )
            ck_idx = db.lock_trace.index(
                ("get_doc_for_update", "Calisma Karti", "CK-099")
            )
            self.assertLess(wo_idx, ck_idx)

            # Scan 2 hits 2/2, target_reached=True, card stays Çalışıyor
            r2 = resolve_and_apply_qr_scan(qr_base, "op1@kta.com")
            self.assertTrue(r2["ok"])
            self.assertEqual(r2["calisma_karti"], "CK-099")
            self.assertEqual(r2["wo_total_qty"], 2.0)
            self.assertTrue(r2["target_reached"])
            self.assertEqual(db.cards["CK-099"]["durum"], "Çalışıyor")

            # Scan 3 spills over to MFG-WO-2026-00100 & auto-pauses CK-099
            r3 = resolve_and_apply_qr_scan(qr_base, "op1@kta.com")
            self.assertTrue(r3["ok"])
            self.assertEqual(r3["calisma_karti"], "CK-100")
            self.assertEqual(r3["work_order"], "MFG-WO-2026-00100")
            self.assertEqual(r3["auto_paused_cards"], ["CK-099"])
            self.assertEqual(db.cards["CK-099"]["durum"], "Duruşta")
            self.assertEqual(db.cards["CK-100"]["durum"], "Çalışıyor")

            # Scan 4 completes CK-100 (2/2)
            r4 = resolve_and_apply_qr_scan(qr_base, "op1@kta.com")
            self.assertTrue(r4["ok"])
            self.assertTrue(r4["target_reached"])

            # Scan 5 hits work_order_limit_reached with zero mutations & zero commits
            r5 = resolve_and_apply_qr_scan(qr_base, "op1@kta.com")
            self.assertFalse(r5["ok"])
            self.assertEqual(r5["reason"], "work_order_limit_reached")
            self.assertIn("2/2", r5["msg"])
            self.assertEqual(db.commits, 0)

    def test_wo_eligibility_skips_closed_cancelled_expired_allows_stopped_and_tolerant_completed(
        self,
    ):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            get_operator_qr_work_card_status,
            resolve_and_apply_qr_scan,
        )

        db = self._base_db()
        db.settings["tolerans_saat"] = 8
        now = now_datetime()

        db.add_work_order("MFG-WO-2026-00001", qty=5, status="Closed", docstatus=1)
        db.add_work_order("MFG-WO-2026-00002", qty=5, status="Cancelled", docstatus=2)
        db.add_work_order("MFG-WO-2026-00003", qty=5, status="Completed", docstatus=1)
        db.add_work_order("MFG-WO-2026-00004", qty=5, status="Stopped", docstatus=1)
        db.add_work_order("MFG-WO-2026-00005", qty=5, status="Completed", docstatus=1)

        expired_dt = add_to_date(now, hours=-12)
        fresh_dt = add_to_date(now, hours=-2)
        db.stock_entries.extend(
            [
                {
                    "work_order": "MFG-WO-2026-00003",
                    "purpose": "Manufacture",
                    "docstatus": 1,
                    "posting_date": expired_dt.strftime("%Y-%m-%d"),
                    "posting_time": expired_dt.strftime("%H:%M:%S"),
                },
                {
                    "work_order": "MFG-WO-2026-00005",
                    "purpose": "Manufacture",
                    "docstatus": 1,
                    "posting_date": fresh_dt.strftime("%Y-%m-%d"),
                    "posting_time": fresh_dt.strftime("%H:%M:%S"),
                },
            ]
        )

        db.add_card("CK-CLOSED", custom_work_order="MFG-WO-2026-00001")
        db.add_card("CK-CANCEL", custom_work_order="MFG-WO-2026-00002")
        db.add_card("CK-EXPIRED", custom_work_order="MFG-WO-2026-00003")

        qr_code = "X" * 23 + "ITEM-00001"
        with db.patch_frappe():
            # Only closed/cancelled/expired WOs -> work_order_closed & excluded from status bar
            status_empty = get_operator_qr_work_card_status("op1@kta.com")
            self.assertIsNone(status_empty["active_card"])
            self.assertEqual(status_empty["upcoming_cards"], [])

            res_closed = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertFalse(res_closed["ok"])
            self.assertEqual(res_closed["reason"], "work_order_closed")
            self.assertEqual(db.commits, 0)

            # Add Stopped WO and within-tolerance Completed WO
            db.add_card("CK-STOPPED", custom_work_order="MFG-WO-2026-00004")
            db.add_card("CK-TOLERANT", custom_work_order="MFG-WO-2026-00005")

            status = get_operator_qr_work_card_status("op1@kta.com")
            self.assertEqual(status["active_card"]["calisma_karti"], "CK-STOPPED")
            self.assertEqual(
                [c["calisma_karti"] for c in status["upcoming_cards"]],
                ["CK-TOLERANT"],
            )

            # Stopped WO picked first by FIFO
            res_stop = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(res_stop["ok"])
            self.assertEqual(res_stop["calisma_karti"], "CK-STOPPED")

            # Make Stopped WO full -> spills to within-tolerance Completed WO
            db.work_orders["MFG-WO-2026-00004"]["qty"] = 1
            res_tol = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(res_tol["ok"])
            self.assertEqual(res_tol["calisma_karti"], "CK-TOLERANT")

    def test_state_transitions_breakdown_hard_lock_and_realtime_include_list(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        db = self._base_db()
        db.add_work_order("MFG-WO-2026-00099", qty=10)
        db.add_card("CK-STATE", custom_work_order="MFG-WO-2026-00099")
        qr_code = "X" * 23 + "ITEM-00001"

        with db.patch_frappe():
            # 1. Hazır -> Çalışıyor emits include_list=True
            r1 = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(r1["ok"])
            self.assertTrue(r1["card_started"])
            self.assertFalse(r1["card_resumed"])
            db.after_commit.run()
            events_1 = [e[0] for e in db.published_events]
            self.assertIn("kta_calisma_karti:list_changed", events_1)
            self.assertIn("kta_calisma_karti:my_cards_changed", events_1)
            self.assertIn("kta_calisma_karti:doc_changed", events_1)

            # 2. Pure +1 while Çalışıyor emits include_list=False (NO list_changed)
            db.published_events.clear()
            r2 = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(r2["ok"])
            self.assertFalse(r2["card_started"])
            self.assertFalse(r2["card_resumed"])
            db.after_commit.run()
            events_2 = [e[0] for e in db.published_events]
            self.assertNotIn("kta_calisma_karti:list_changed", events_2)
            self.assertEqual(
                events_2,
                [
                    "kta_calisma_karti:my_cards_changed",
                    "kta_calisma_karti:doc_changed",
                ],
            )

            # 3. Duruşta with open Arıza under Katı (Hard) -> breakdown_locked, zero mutation
            db.published_events.clear()
            db.settings["ariza_devam_modu"] = "Katı (Hard)"
            db.cards["CK-STATE"]["durum"] = "Duruşta"
            db.cards["CK-STATE"]["duruslar"] = [
                {
                    "durus_nedeni": "Arıza",
                    "durus_baslangic": add_to_date(now_datetime(), minutes=-15),
                    "durus_bitis": None,
                }
            ]
            db.maintenance_logs.append(
                {
                    "name": "AML-001",
                    "custom_calisma_karti_ref": "CK-STATE",
                    "maintenance_status": "Arıza Bildirimi",
                    "custom_ariza_nedeni": "Sensör Hatası",
                    "docstatus": 0,
                }
            )
            # Add another running card to verify it is NOT paused when target is locked
            db.add_card(
                "CK-OTHER-RUN",
                custom_work_order="MFG-WO-2026-00099",
                urun_kodu="OTHER-ITEM",
                durum="Çalışıyor",
                baslangic_saati=add_to_date(now_datetime(), minutes=-30),
            )
            r3 = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertFalse(r3["ok"])
            self.assertEqual(r3["reason"], "breakdown_locked")
            self.assertEqual(
                db.cards["CK-STATE"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 2.0
            )
            self.assertEqual(db.cards["CK-OTHER-RUN"]["durum"], "Çalışıyor")
            self.assertEqual(db.commits, 0)

            # 4. Closing AML (or non-breakdown pause) resumes cleanly with include_list=True
            db.maintenance_logs[0]["maintenance_status"] = "Completed"
            db.cards["CK-STATE"]["duruslar"][0]["durus_nedeni"] = "Çay Molası"
            r4 = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(r4["ok"])
            self.assertTrue(r4["card_resumed"])
            self.assertEqual(r4["auto_paused_cards"], ["CK-OTHER-RUN"])
            self.assertIsNotNone(db.cards["CK-STATE"]["duruslar"][0]["durus_bitis"])
            self.assertEqual(db.cards["CK-STATE"]["durum"], "Çalışıyor")
            db.after_commit.run()
            self.assertIn(
                "kta_calisma_karti:list_changed",
                [e[0] for e in db.published_events],
            )

    def test_mid_shift_approved_subop_qc_row_reused(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        db = self._base_db()
        db.add_operation("OP-SUBQC", alt_operasyon_bazli_kalite=1)
        db.add_subop("OP-SUBQC-QR", "OP-SUBQC", title="Inline Check")
        db.add_work_order("MFG-WO-2026-00099", qty=20)
        db.add_card(
            "CK-MIDSHIFT",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00099",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-20),
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-REJECTED",
                    "alt_operasyon": "OP-SUBQC-QR",
                    "islem_adedi_1": 3.0,
                    "adet": 3.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection": "QI-REJ",
                    "quality_inspection_status": "Reddedildi",
                },
                {
                    "name": "ROW-APPROVED",
                    "alt_operasyon": "OP-SUBQC-QR",
                    "islem_adedi_1": 5.0,
                    "adet": 5.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection": "QI-OK",
                    "quality_inspection_status": "Onaylandı",
                },
            ],
        )

        with db.patch_frappe():
            res = resolve_and_apply_qr_scan("X" * 23 + "ITEM-00001", "op1@kta.com")
            self.assertTrue(res["ok"])
            self.assertEqual(res["alt_operasyon_row"], "ROW-APPROVED")
            self.assertEqual(res["card_qty"], 6.0)
            # Rejected row excluded from WO total (5 + 1 = 6, NOT 9)
            self.assertEqual(res["wo_total_qty"], 6.0)
            self.assertEqual(len(db.cards["CK-MIDSHIFT"]["alt_operasyon_kayitlari"]), 2)

    def test_51st_scan_classic_qc_gate_and_auto_finish(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        # Case A: Classic QC pending -> must NOT submit, falls back to auto-pause
        db = self._base_db()
        db.add_work_order("MFG-WO-2026-00099", qty=2)
        db.add_work_order("MFG-WO-2026-00100", qty=2)
        db.add_card(
            "CK-PREV-PENDING",
            custom_work_order="MFG-WO-2026-00099",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-20),
            kalite_kontrol="Onay Bekliyor",
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-P1",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 2.0,
                    "adet": 2.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                }
            ],
        )
        db.add_card("CK-NEXT-1", custom_work_order="MFG-WO-2026-00100")

        qr_code = "X" * 23 + "ITEM-00001"
        with db.patch_frappe():
            res_a = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(res_a["ok"])
            self.assertEqual(res_a["calisma_karti"], "CK-NEXT-1")
            self.assertEqual(res_a["auto_finished_cards"], [])
            self.assertEqual(res_a["auto_paused_cards"], ["CK-PREV-PENDING"])
            self.assertEqual(db.cards["CK-PREV-PENDING"]["docstatus"], 0)
            self.assertEqual(db.cards["CK-PREV-PENDING"]["durum"], "Duruşta")
            self.assertEqual(db.savepoints_created, [])

        # Case B: Classic QC Onaylandı -> auto-finishes & submits CK-PREV-APPROVED
        db2 = self._base_db()
        db2.add_work_order("MFG-WO-2026-00099", qty=2)
        db2.add_work_order("MFG-WO-2026-00100", qty=2)
        db2.add_card(
            "CK-PREV-APPROVED",
            custom_work_order="MFG-WO-2026-00099",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-20),
            kalite_kontrol="Onaylandı",
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-P2",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 2.0,
                    "adet": 2.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                }
            ],
        )
        db2.add_card("CK-NEXT-2", custom_work_order="MFG-WO-2026-00100")

        with db2.patch_frappe():
            res_b = resolve_and_apply_qr_scan(qr_code, "op1@kta.com")
            self.assertTrue(res_b["ok"])
            self.assertEqual(res_b["calisma_karti"], "CK-NEXT-2")
            self.assertEqual(res_b["auto_finished_cards"], ["CK-PREV-APPROVED"])
            self.assertEqual(res_b["auto_paused_cards"], [])
            self.assertEqual(db2.cards["CK-PREV-APPROVED"]["docstatus"], 1)
            self.assertIsNotNone(db2.cards["CK-PREV-APPROVED"]["bitis_saati"])
            self.assertEqual(db2.cards["CK-PREV-APPROVED"]["durum"], "Bitmiş")
            self.assertEqual(db2.savepoints_created, ["kta_qr_auto_finish"])
            db2.after_commit.run()
            self.assertIn(
                "qr_scan:auto_finish",
                [e[1]["reason"] for e in db2.published_events],
            )

    def test_auto_finish_savepoint_rollback_reloads_and_falls_back_to_auto_pause(self):
        from erpnextkta.kta_calisma_karti.api_impl import qr_sync

        db = self._base_db()
        db.add_operation("OP-SUBQC", alt_operasyon_bazli_kalite=1)
        db.add_subop("OP-SUBQC-QR", "OP-SUBQC", title="SubOp QC")
        db.add_work_order("MFG-WO-2026-00099", qty=2)
        db.add_work_order("MFG-WO-2026-00100", qty=2)

        db.add_card(
            "CK-PREV-SUBQC",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00099",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-25),
            kalite_kontrol="Onay Bekliyor",
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-SUB-1",
                    "alt_operasyon": "OP-SUBQC-QR",
                    "islem_adedi_1": 2.0,
                    "adet": 2.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection_status": "Onay Bekliyor",
                }
            ],
        )
        db.add_card(
            "CK-TARGET-T",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00100",
        )

        # Simulate _handle_bitis mutating dirty in-memory bitis_saati BEFORE failing
        def _dirty_failing_bitis(doc, now, aciklama=None, qty=0):
            doc.bitis_saati = now
            doc.durum = "Bitmiş"
            doc.save(ignore_permissions=True)
            frappe.throw("Pending sub-op QC", frappe.ValidationError)

        with (
            db.patch_frappe(),
            patch.object(qr_sync, "_handle_bitis", side_effect=_dirty_failing_bitis),
        ):
            res = qr_sync.resolve_and_apply_qr_scan(
                "X" * 23 + "ITEM-00001", "op1@kta.com"
            )

        self.assertTrue(res["ok"])
        self.assertEqual(res["calisma_karti"], "CK-TARGET-T")
        self.assertEqual(res["card_qty"], 1.0)
        self.assertEqual(res["auto_finished_cards"], [])
        self.assertEqual(res["auto_paused_cards"], ["CK-PREV-SUBQC"])
        self.assertEqual(db.savepoints_created, ["kta_qr_auto_finish"])
        self.assertEqual(db.rollbacks, ["kta_qr_auto_finish"])
        self.assertEqual(len(db.log_errors), 1)

        # Crucial: clean re-fetch wiped out dirty bitis_saati and paused CK-PREV-SUBQC cleanly
        prev_stored = db.cards["CK-PREV-SUBQC"]
        self.assertIsNone(prev_stored["bitis_saati"])
        self.assertEqual(prev_stored["durum"], "Duruşta")
        self.assertEqual(prev_stored["docstatus"], 0)
        self.assertEqual(prev_stored["duruslar"][-1]["durus_nedeni"], "Otomatik Duruş")

        # Verify P was re-fetched cleanly with for_update=True AFTER savepoint rollback
        p_locks = [
            entry
            for entry in db.lock_trace
            if entry == ("get_doc_for_update", "Calisma Karti", "CK-PREV-SUBQC")
        ]
        self.assertEqual(len(p_locks), 3)
        self.assertEqual(
            db.lock_trace[-1],
            ("get_doc_for_update", "Calisma Karti", "CK-PREV-SUBQC"),
        )

        # Target T's +1 succeeded and remains uncommitted for caller
        self.assertEqual(db.cards["CK-TARGET-T"]["durum"], "Çalışıyor")
        self.assertEqual(
            db.cards["CK-TARGET-T"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"], 1.0
        )
        self.assertEqual(db.commits, 0)

    def test_explicit_user_email_fallback_and_name_asc_running_card_locks(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        db = self._base_db(uoms={"Adet"})
        db.add_employee("EMP-CO", company_email="co_op@kta.com")
        db.add_work_order("MFG-WO-2026-00099", qty=10)
        db.add_card(
            "CK-RUN-B",
            operator="EMP-CO",
            urun_kodu="OTHER-ITEM",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-20),
        )
        db.add_card(
            "CK-RUN-A",
            operator="EMP-CO",
            urun_kodu="OTHER-ITEM",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-15),
        )
        db.add_card("CK-TARGET", operator="EMP-CO", urun_kodu="ITEM-00001")

        # session user stays op1@kta.com while explicit user is co_op@kta.com
        with db.patch_frappe():
            res = resolve_and_apply_qr_scan("X" * 23 + "ITEM-00001", "co_op@kta.com")

        self.assertTrue(res["ok"])
        self.assertEqual(res["calisma_karti"], "CK-TARGET")
        self.assertEqual(res["auto_paused_cards"], ["CK-RUN-A", "CK-RUN-B"])
        self.assertEqual(
            db.cards["CK-TARGET"]["alt_operasyon_kayitlari"][0]["uom"], "Adet"
        )
        run_locks = [
            entry[2]
            for entry in db.lock_trace
            if entry[0] == "get_doc_for_update" and entry[2] in ("CK-RUN-A", "CK-RUN-B")
        ]
        self.assertEqual(run_locks, ["CK-RUN-A", "CK-RUN-B"])

    def test_reverse_qr_scan_draft_vs_submitted(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            reverse_qr_scan_from_card,
        )

        db = self._base_db()
        db.add_work_order("MFG-WO-2026-00099", qty=10)
        db.add_card(
            "CK-REV-DRAFT",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-10),
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-NO-QI",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 2.0,
                    "adet": 2.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection": "",
                },
                {
                    "name": "ROW-WITH-QI",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 1.0,
                    "adet": 1.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection": "QI-ATTACHED",
                },
            ],
        )
        db.add_card(
            "CK-REV-SUB",
            docstatus=1,
            durum="Bitmiş",
            baslangic_saati=add_to_date(now_datetime(), minutes=-30),
            bitis_saati=now_datetime(),
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-SUB",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 5.0,
                    "adet": 5.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                }
            ],
        )

        with db.patch_frappe():
            # Decrement 2 -> 1 emits include_list=False
            r1 = reverse_qr_scan_from_card(
                frappe._dict(
                    calisma_karti="CK-REV-DRAFT", alt_operasyon_row="ROW-NO-QI"
                ),
                action="rejected",
            )
            self.assertEqual(r1, {"card_updated": True, "card_closed": False})
            self.assertEqual(
                db.cards["CK-REV-DRAFT"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"],
                1.0,
            )
            db.after_commit.run()
            self.assertNotIn(
                "kta_calisma_karti:list_changed",
                [e[0] for e in db.published_events],
            )
            self.assertEqual(
                db.published_events[-1][1]["reason"],
                "qr_scan:rejected",
            )

            # Decrement 1 -> 0 without QI removes the row
            r2 = reverse_qr_scan_from_card(
                frappe._dict(
                    calisma_karti="CK-REV-DRAFT", alt_operasyon_row="ROW-NO-QI"
                ),
                action="deleted",
            )
            self.assertEqual(r2, {"card_updated": True, "card_closed": False})
            remaining_names = [
                r["name"] for r in db.cards["CK-REV-DRAFT"]["alt_operasyon_kayitlari"]
            ]
            self.assertEqual(remaining_names, ["ROW-WITH-QI"])

            # Decrement 1 -> 0 WITH QI keeps row at 0
            r3 = reverse_qr_scan_from_card(
                frappe._dict(
                    calisma_karti="CK-REV-DRAFT", alt_operasyon_row="ROW-WITH-QI"
                ),
                action="rejected",
            )
            self.assertEqual(r3, {"card_updated": True, "card_closed": False})
            self.assertEqual(
                len(db.cards["CK-REV-DRAFT"]["alt_operasyon_kayitlari"]), 1
            )
            self.assertEqual(
                db.cards["CK-REV-DRAFT"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"],
                0.0,
            )

            # Submitted / closed card is NEVER mutated
            r4 = reverse_qr_scan_from_card(
                frappe._dict(calisma_karti="CK-REV-SUB", alt_operasyon_row="ROW-SUB"),
                action="rejected",
            )
            self.assertEqual(r4, {"card_updated": False, "card_closed": True})
            self.assertEqual(
                db.cards["CK-REV-SUB"]["alt_operasyon_kayitlari"][0]["islem_adedi_1"],
                5.0,
            )

            # Draft card with bitis_saati set is also treated as closed
            db.add_card(
                "CK-REV-CLOSED-DRAFT",
                docstatus=0,
                durum="Bitmiş",
                baslangic_saati=add_to_date(now_datetime(), minutes=-20),
                bitis_saati=now_datetime(),
                alt_operasyon_kayitlari=[
                    {
                        "name": "ROW-CD",
                        "alt_operasyon": "OP-MAIN-QR",
                        "islem_adedi_1": 3.0,
                        "adet": 3.0,
                        "uom": "Nos",
                        "is_qr_synced": 1,
                    }
                ],
            )
            r5 = reverse_qr_scan_from_card(
                frappe._dict(
                    calisma_karti="CK-REV-CLOSED-DRAFT", alt_operasyon_row="ROW-CD"
                ),
                action="deleted",
            )
            self.assertEqual(r5, {"card_updated": False, "card_closed": True})
            self.assertEqual(
                db.cards["CK-REV-CLOSED-DRAFT"]["alt_operasyon_kayitlari"][0][
                    "islem_adedi_1"
                ],
                3.0,
            )
            self.assertEqual(db.commits, 0)

    def test_get_operator_qr_work_card_status(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            get_operator_qr_work_card_status,
        )

        db = self._base_db()
        db.add_work_order("MFG-WO-2026-00099", qty=10)
        db.add_work_order("MFG-WO-2026-00100", qty=5)
        db.add_card("CK-HAZIR", custom_work_order="MFG-WO-2026-00099")
        db.add_card(
            "CK-RUN",
            custom_work_order="MFG-WO-2026-00100",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-10),
            alt_operasyon_kayitlari=[
                {
                    "name": "R-1",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 5.0,
                    "adet": 5.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                }
            ],
        )

        with db.patch_frappe():
            # Active Çalışıyor card preferred over Hazır
            res = get_operator_qr_work_card_status("op1@kta.com")
            self.assertTrue(res["enabled"])
            self.assertEqual(res["employee"], "EMP-1")
            self.assertEqual(res["active_card"]["calisma_karti"], "CK-RUN")
            self.assertEqual(res["active_card"]["durum"], "Çalışıyor")
            self.assertTrue(res["active_card"]["target_reached"])
            self.assertEqual(len(res["upcoming_cards"]), 1)
            self.assertEqual(res["upcoming_cards"][0]["calisma_karti"], "CK-HAZIR")

            # Disabled setting returns disabled state cleanly
            db.settings["qr_integration_enabled"] = 0
            disabled_res = get_operator_qr_work_card_status("op1@kta.com")
            self.assertEqual(
                disabled_res,
                {
                    "enabled": False,
                    "employee": None,
                    "active_card": None,
                    "upcoming_cards": [],
                },
            )

    def test_resolve_and_apply_qr_scan_defers_hurda_commit_and_restores_flag(self):
        from erpnextkta.kta_calisma_karti.api_impl import hurda, qr_sync

        db = self._base_db()
        db.add_operation("OP-SUBQC", alt_operasyon_bazli_kalite=1)
        db.add_subop("OP-SUBQC-QR", "OP-SUBQC", title="SubOp QC")
        db.add_work_order("MFG-WO-2026-00099", qty=1)
        db.add_work_order("MFG-WO-2026-00100", qty=5)

        db.add_card(
            "CK-PREV-SP",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00099",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-15),
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-SP-1",
                    "alt_operasyon": "OP-SUBQC-QR",
                    "islem_adedi_1": 1.0,
                    "adet": 1.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection_status": "Onay Bekliyor",
                }
            ],
        )
        db.add_card(
            "CK-TARGET-FLAG",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00100",
        )

        observed_flags: list[tuple[str, bool]] = []

        def _spy_hurda_sync(ck_doc, method=None):
            observed_flags.append(
                (
                    ck_doc.name,
                    bool(getattr(frappe.flags, "kta_defer_hurda_commit", False)),
                )
            )

        def _failing_bitis(doc, now, aciklama=None, qty=0):
            doc.bitis_saati = now
            doc.durum = "Bitmiş"
            doc.save(ignore_permissions=True)
            frappe.throw("Pending QC", frappe.ValidationError)

        prev_had_attr = hasattr(frappe.flags, "kta_defer_hurda_commit")
        prev_val = getattr(frappe.flags, "kta_defer_hurda_commit", False)
        try:
            # 1) Savepoint fallback + auto-pause + target save with prior False
            frappe.flags.kta_defer_hurda_commit = False
            with (
                db.patch_frappe(),
                patch.object(
                    hurda,
                    "sync_calisma_karti_hurdalar_to_se",
                    side_effect=_spy_hurda_sync,
                ),
                patch.object(qr_sync, "_handle_bitis", side_effect=_failing_bitis),
            ):
                res = qr_sync.resolve_and_apply_qr_scan(
                    "X" * 23 + "ITEM-00001", "op1@kta.com"
                )
            self.assertTrue(res["ok"])
            self.assertEqual(
                observed_flags,
                [
                    ("CK-PREV-SP", True),
                    ("CK-PREV-SP", True),
                    ("CK-TARGET-FLAG", True),
                ],
            )
            self.assertIs(frappe.flags.kta_defer_hurda_commit, False)

            # 2) Prior True preserved on success and early-return paths
            observed_flags.clear()
            frappe.flags.kta_defer_hurda_commit = True
            with (
                db.patch_frappe(),
                patch.object(
                    hurda,
                    "sync_calisma_karti_hurdalar_to_se",
                    side_effect=_spy_hurda_sync,
                ),
            ):
                res_early = qr_sync.resolve_and_apply_qr_scan(
                    "X" * 23 + "ITEM-00001", "missing@kta.com"
                )
                self.assertFalse(res_early["ok"])
                self.assertIs(frappe.flags.kta_defer_hurda_commit, True)

                res_ok = qr_sync.resolve_and_apply_qr_scan(
                    "X" * 23 + "ITEM-00001", "op1@kta.com"
                )
                self.assertTrue(res_ok["ok"])
            self.assertTrue(all(flag for _, flag in observed_flags))
            self.assertIs(frappe.flags.kta_defer_hurda_commit, True)

            # 3) Exception during save restores both prior False and prior True
            def _raising_hurda_sync(_ck_doc, method=None):
                raise RuntimeError("save sync failure")

            for prior in (False, True):
                frappe.flags.kta_defer_hurda_commit = prior
                with (
                    db.patch_frappe(),
                    patch.object(
                        hurda,
                        "sync_calisma_karti_hurdalar_to_se",
                        side_effect=_raising_hurda_sync,
                    ),
                    self.assertRaises(RuntimeError),
                ):
                    qr_sync.resolve_and_apply_qr_scan(
                        "X" * 23 + "ITEM-00001", "op1@kta.com"
                    )
                self.assertIs(frappe.flags.kta_defer_hurda_commit, prior)
        finally:
            if prev_had_attr:
                frappe.flags.kta_defer_hurda_commit = prev_val
            elif hasattr(frappe.flags, "kta_defer_hurda_commit"):
                delattr(frappe.flags, "kta_defer_hurda_commit")

    def test_resolve_and_apply_qr_scan_real_hurda_sync_skips_commit_in_savepoint_and_target(
        self,
    ):
        from erpnextkta.kta_calisma_karti.api_impl import hurda, qr_sync

        db = self._base_db()
        db.add_operation("OP-SUBQC", alt_operasyon_bazli_kalite=1)
        db.add_subop("OP-SUBQC-QR", "OP-SUBQC", title="SubOp QC")
        db.add_work_order("MFG-WO-2026-00099", qty=1)
        db.add_work_order("MFG-WO-2026-00100", qty=5)

        pending_hurda = {
            "name": "HRD-SP-1",
            "parca_no": "RAW-001",
            "miktar": 2.0,
            "hurda_nedeni": "Scrap CC",
            "aciklama": "Test",
            "birim": "Nos",
            "depo": "WIP - KTA",
            "stock_entry_detail_id": None,
        }
        db.add_card(
            "CK-PREV-HURDA",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00099",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-15),
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-H-1",
                    "alt_operasyon": "OP-SUBQC-QR",
                    "islem_adedi_1": 1.0,
                    "adet": 1.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                    "quality_inspection_status": "Onay Bekliyor",
                }
            ],
            hurdalar=[dict(pending_hurda)],
        )
        db.add_card(
            "CK-TARGET-HURDA",
            operasyon="OP-SUBQC",
            custom_work_order="MFG-WO-2026-00100",
            hurdalar=[dict(pending_hurda, name="HRD-TGT-1")],
        )

        class _FakeSE:
            def __init__(self, se_name):
                self.name = se_name
                self.docstatus = 0
                self.items = []

            def append(self, _field, row_dict):
                item = SimpleNamespace(
                    name=f"SED-{self.name}-{len(self.items) + 1}", **row_dict
                )
                self.items.append(item)
                return item

            def insert(self, ignore_permissions=False):
                return self

            def save(self, ignore_permissions=False):
                return self

            def reload(self):
                return self

        se_seq = [0]

        def _make_fake_se(ck_name, _ck_doc=None):
            se_seq[0] += 1
            return _FakeSE(f"MAT-STE-{se_seq[0]:04d}"), None, True

        def _failing_bitis(doc, now, aciklama=None, qty=0):
            doc.bitis_saati = now
            doc.durum = "Bitmiş"
            doc.save(ignore_permissions=True)
            frappe.throw("Pending sub-op QC", frappe.ValidationError)

        real_hurda_sync = hurda.sync_calisma_karti_hurdalar_to_se
        orig_flags = frappe.flags
        try:
            frappe.flags = frappe._dict(vars(orig_flags))
            frappe.flags.kta_defer_hurda_commit = False
            with (
                db.patch_frappe(),
                patch.object(
                    hurda,
                    "sync_calisma_karti_hurdalar_to_se",
                    side_effect=real_hurda_sync,
                ),
                patch.object(
                    hurda, "get_child_table_fieldname", return_value="hurdalar"
                ),
                patch.object(
                    hurda, "_get_finalized_scrap_detail_ids", return_value=set()
                ),
                patch.object(hurda, "_get_expense_account", return_value="689 - Hurda"),
                patch.object(
                    hurda, "_get_item_wo_defaults", return_value=("WIP - KTA", "Nos")
                ),
                patch.object(
                    hurda, "_get_or_create_scrap_se", side_effect=_make_fake_se
                ),
                patch.object(qr_sync, "_handle_bitis", side_effect=_failing_bitis),
            ):
                res = qr_sync.resolve_and_apply_qr_scan(
                    "X" * 23 + "ITEM-00001", "op1@kta.com"
                )

            self.assertTrue(res["ok"])
            self.assertEqual(res["auto_paused_cards"], ["CK-PREV-HURDA"])
            self.assertEqual(db.savepoints_created, ["kta_qr_auto_finish"])
            self.assertEqual(db.rollbacks, ["kta_qr_auto_finish"])
            self.assertEqual(db.commits, 0)
            self.assertEqual(len(db.log_errors), 1)
            self.assertEqual(
                db.log_errors[0][0], "QR Auto-Finish Fallback (CK-PREV-HURDA)"
            )
            self.assertIs(frappe.flags.kta_defer_hurda_commit, False)
        finally:
            frappe.flags = orig_flags

    def test_reverse_qr_scan_from_card_defers_hurda_commit_and_restores_flag(self):
        from erpnextkta.kta_calisma_karti.api_impl import hurda, qr_sync

        db = self._base_db()
        db.add_work_order("MFG-WO-2026-00099", qty=10)
        db.add_card(
            "CK-REV-FLAG",
            durum="Çalışıyor",
            baslangic_saati=add_to_date(now_datetime(), minutes=-10),
            alt_operasyon_kayitlari=[
                {
                    "name": "ROW-RF-1",
                    "alt_operasyon": "OP-MAIN-QR",
                    "islem_adedi_1": 3.0,
                    "adet": 3.0,
                    "uom": "Nos",
                    "is_qr_synced": 1,
                }
            ],
            hurdalar=[
                {
                    "name": "HRD-RF-1",
                    "parca_no": "RAW-001",
                    "miktar": 1.0,
                    "hurda_nedeni": "Scrap CC",
                    "aciklama": "Test",
                    "birim": "Nos",
                    "depo": "WIP - KTA",
                    "stock_entry_detail_id": None,
                }
            ],
        )

        observed_flags: list[bool] = []

        def _spy_hurda_sync(_ck_doc, method=None):
            observed_flags.append(
                bool(getattr(frappe.flags, "kta_defer_hurda_commit", False))
            )

        prev_had_attr = hasattr(frappe.flags, "kta_defer_hurda_commit")
        prev_val = getattr(frappe.flags, "kta_defer_hurda_commit", False)
        try:
            # 1) Success restores prior False
            frappe.flags.kta_defer_hurda_commit = False
            with (
                db.patch_frappe(),
                patch.object(
                    hurda,
                    "sync_calisma_karti_hurdalar_to_se",
                    side_effect=_spy_hurda_sync,
                ),
            ):
                res = qr_sync.reverse_qr_scan_from_card(
                    frappe._dict(
                        calisma_karti="CK-REV-FLAG", alt_operasyon_row="ROW-RF-1"
                    ),
                    action="rejected",
                )
            self.assertEqual(res, {"card_updated": True, "card_closed": False})
            self.assertEqual(observed_flags, [True])
            self.assertIs(frappe.flags.kta_defer_hurda_commit, False)
            self.assertEqual(db.commits, 0)

            # 2) Prior True preserved on update and missing-card early return
            frappe.flags.kta_defer_hurda_commit = True
            with (
                db.patch_frappe(),
                patch.object(
                    hurda,
                    "sync_calisma_karti_hurdalar_to_se",
                    side_effect=_spy_hurda_sync,
                ),
            ):
                res_missing = qr_sync.reverse_qr_scan_from_card(
                    frappe._dict(calisma_karti="MISSING", alt_operasyon_row="ROW-RF-1")
                )
                self.assertEqual(
                    res_missing, {"card_updated": False, "card_closed": False}
                )
                self.assertIs(frappe.flags.kta_defer_hurda_commit, True)

            # 3) Real hurda sync during reverse_qr_scan_from_card never commits
            class _FakeSE:
                def __init__(self):
                    self.name = "MAT-STE-REV-1"
                    self.docstatus = 0
                    self.items = []

                def append(self, _field, row_dict):
                    item = SimpleNamespace(name="SED-REV-1", **row_dict)
                    self.items.append(item)
                    return item

                def insert(self, ignore_permissions=False):
                    return self

                def reload(self):
                    return self

            real_hurda_sync = hurda.sync_calisma_karti_hurdalar_to_se
            orig_flags = frappe.flags
            try:
                frappe.flags = frappe._dict(vars(orig_flags))
                frappe.flags.kta_defer_hurda_commit = False
                with (
                    db.patch_frappe(),
                    patch.object(
                        hurda,
                        "sync_calisma_karti_hurdalar_to_se",
                        side_effect=real_hurda_sync,
                    ),
                    patch.object(
                        hurda, "get_child_table_fieldname", return_value="hurdalar"
                    ),
                    patch.object(
                        hurda, "_get_finalized_scrap_detail_ids", return_value=set()
                    ),
                    patch.object(
                        hurda, "_get_expense_account", return_value="689 - Hurda"
                    ),
                    patch.object(
                        hurda,
                        "_get_item_wo_defaults",
                        return_value=("WIP - KTA", "Nos"),
                    ),
                    patch.object(
                        hurda,
                        "_get_or_create_scrap_se",
                        return_value=(_FakeSE(), None, True),
                    ),
                ):
                    res_real = qr_sync.reverse_qr_scan_from_card(
                        frappe._dict(
                            calisma_karti="CK-REV-FLAG", alt_operasyon_row="ROW-RF-1"
                        ),
                        action="deleted",
                    )
                self.assertEqual(res_real, {"card_updated": True, "card_closed": False})
                self.assertEqual(db.commits, 0)
                self.assertIs(frappe.flags.kta_defer_hurda_commit, False)
            finally:
                frappe.flags = orig_flags

            # 4) Failure during doc.save() restores both prior False and prior True
            def _raising_hurda_sync(_ck_doc, method=None):
                raise RuntimeError("reverse save failure")

            for prior in (False, True):
                db.cards["CK-REV-FLAG"]["alt_operasyon_kayitlari"][0][
                    "islem_adedi_1"
                ] = 5.0
                db.cards["CK-REV-FLAG"]["alt_operasyon_kayitlari"][0]["adet"] = 5.0
                frappe.flags.kta_defer_hurda_commit = prior
                with (
                    db.patch_frappe(),
                    patch.object(
                        hurda,
                        "sync_calisma_karti_hurdalar_to_se",
                        side_effect=_raising_hurda_sync,
                    ),
                    self.assertRaises(RuntimeError),
                ):
                    qr_sync.reverse_qr_scan_from_card(
                        frappe._dict(
                            calisma_karti="CK-REV-FLAG", alt_operasyon_row="ROW-RF-1"
                        ),
                        action="rejected",
                    )
                self.assertIs(frappe.flags.kta_defer_hurda_commit, prior)
        finally:
            if prev_had_attr:
                frappe.flags.kta_defer_hurda_commit = prev_val
            elif hasattr(frappe.flags, "kta_defer_hurda_commit"):
                delattr(frappe.flags, "kta_defer_hurda_commit")


class TestHurdaCommitDeferral(KTAUnitTestCase):
    def _make_hurda_row(
        self,
        *,
        name: str = "HRD-ROW-1",
        parca_no: str = "10020436",
        miktar: float = 5.0,
        stock_entry_detail_id: str | None = None,
    ):
        return SimpleNamespace(
            name=name,
            parca_no=parca_no,
            miktar=miktar,
            hurda_nedeni="Scrap CC",
            aciklama="Test note",
            birim="Nos",
            depo="WIP - KTA",
            stock_entry_detail_id=stock_entry_detail_id,
        )

    def _make_ck_doc(self, name: str, rows: list):
        return SimpleNamespace(
            name=name,
            custom_work_order="MFG-WO-2026-00099",
            get=lambda field: rows if field == "hurdalar" else None,
        )

    def test_sync_hurda_commits_on_se_create_and_detail_writeback_unless_deferred(self):
        from erpnextkta.kta_calisma_karti.api_impl import hurda

        class _FakeSE:
            def __init__(self):
                self.name = "MAT-STE-NEW-1"
                self.docstatus = 0
                self.items = []
                self.inserted = False
                self.reloaded = False

            def append(self, _field, row_dict):
                item = SimpleNamespace(
                    name=f"SED-NEW-{len(self.items) + 1}", **row_dict
                )
                self.items.append(item)
                return item

            def insert(self, ignore_permissions=False):
                self.inserted = True

            def reload(self):
                self.reloaded = True

        orig_flags = frappe.flags
        try:
            for defer_mode, expected_commits in (
                ("unset", 2),
                (False, 2),
                (True, 0),
            ):
                frappe.flags = frappe._dict(vars(orig_flags))
                frappe.flags.pop("kta_defer_hurda_commit", None)
                if defer_mode != "unset":
                    frappe.flags.kta_defer_hurda_commit = defer_mode

                row = self._make_hurda_row(stock_entry_detail_id=None)
                ck_doc = self._make_ck_doc("CK-HURDA-CREATE", [row])
                fake_se = _FakeSE()

                with (
                    patch.object(
                        hurda, "get_child_table_fieldname", return_value="hurdalar"
                    ),
                    patch.object(
                        hurda, "_get_finalized_scrap_detail_ids", return_value=set()
                    ),
                    patch.object(hurda.frappe.db, "get_value", return_value=None),
                    patch.object(
                        hurda,
                        "_get_or_create_scrap_se",
                        return_value=(fake_se, None, True),
                    ),
                    patch.object(
                        hurda, "_get_expense_account", return_value="689 - Hurda"
                    ),
                    patch.object(
                        hurda,
                        "_get_item_wo_defaults",
                        return_value=("WIP - KTA", "Nos"),
                    ),
                    patch.object(hurda.frappe.db, "set_value") as mock_set_value,
                    patch.object(hurda.frappe.db, "commit") as mock_commit,
                ):
                    hurda.sync_calisma_karti_hurdalar_to_se(ck_doc)

                self.assertTrue(fake_se.inserted)
                self.assertTrue(fake_se.reloaded)
                self.assertEqual(mock_commit.call_count, expected_commits)
                mock_set_value.assert_any_call(
                    "Calisma Karti",
                    "CK-HURDA-CREATE",
                    "scrap_stock_entry",
                    "MAT-STE-NEW-1",
                    update_modified=False,
                )
                mock_set_value.assert_any_call(
                    "Calisma Karti Hurda",
                    "HRD-ROW-1",
                    "stock_entry_detail_id",
                    "SED-NEW-1",
                    update_modified=False,
                )
        finally:
            frappe.flags = orig_flags

    def test_sync_hurda_commits_on_se_update_unless_deferred(self):
        from erpnextkta.kta_calisma_karti.api_impl import hurda

        class _FakeSE:
            def __init__(self):
                self.name = "MAT-STE-EXIST-1"
                self.docstatus = 0
                self.items = [
                    SimpleNamespace(
                        name="SED-EXIST-1",
                        item_code="10020436",
                        qty=2.0,
                        uom="Nos",
                        stock_uom="Nos",
                        s_warehouse="WIP - KTA",
                        cost_center="Scrap CC",
                        expense_account="689 - Hurda",
                        is_scrap_item=1,
                        description="",
                    )
                ]
                self.saved = False

            def save(self, ignore_permissions=False):
                self.saved = True

        orig_flags = frappe.flags
        try:
            for defer_flag, expected_commits in ((False, 1), (True, 0)):
                frappe.flags = frappe._dict(vars(orig_flags))
                frappe.flags.kta_defer_hurda_commit = defer_flag
                row = self._make_hurda_row(
                    miktar=7.0, stock_entry_detail_id="SED-EXIST-1"
                )
                ck_doc = self._make_ck_doc("CK-HURDA-UPD", [row])
                fake_se = _FakeSE()

                def _fake_get_value(doctype, _name, fieldname, *_a, **_kw):
                    if doctype == "Calisma Karti" and fieldname == "scrap_stock_entry":
                        return "MAT-STE-EXIST-1"
                    if doctype == "Stock Entry" and fieldname == "docstatus":
                        return 0
                    return None

                with (
                    patch.object(
                        hurda, "get_child_table_fieldname", return_value="hurdalar"
                    ),
                    patch.object(
                        hurda, "_get_finalized_scrap_detail_ids", return_value=set()
                    ),
                    patch.object(
                        hurda.frappe.db, "get_value", side_effect=_fake_get_value
                    ),
                    patch.object(
                        hurda,
                        "_get_or_create_scrap_se",
                        return_value=(fake_se, "MAT-STE-EXIST-1", False),
                    ),
                    patch.object(
                        hurda, "_get_expense_account", return_value="689 - Hurda"
                    ),
                    patch.object(
                        hurda,
                        "_get_item_wo_defaults",
                        return_value=("WIP - KTA", "Nos"),
                    ),
                    patch.object(hurda.frappe.db, "set_value"),
                    patch.object(hurda.frappe.db, "commit") as mock_commit,
                ):
                    hurda.sync_calisma_karti_hurdalar_to_se(ck_doc)

                self.assertTrue(fake_se.saved)
                self.assertEqual(fake_se.items[0].qty, 7.0)
                self.assertEqual(mock_commit.call_count, expected_commits)
        finally:
            frappe.flags = orig_flags

    def test_sync_hurda_commits_on_draft_se_deletion_unless_deferred(self):
        from erpnextkta.kta_calisma_karti.api_impl import hurda

        class _FakeSE:
            def __init__(self):
                self.name = "MAT-STE-DRAFT-DEL"
                self.docstatus = 0
                self.items = [SimpleNamespace(name="SED-STALE-1", is_scrap_item=1)]
                self.deleted = False

            def delete(self, ignore_permissions=False):
                self.deleted = True

        orig_flags = frappe.flags
        try:
            for defer_flag, expected_commits in ((False, 1), (True, 0)):
                frappe.flags = frappe._dict(vars(orig_flags))
                frappe.flags.kta_defer_hurda_commit = defer_flag
                finalized_row = self._make_hurda_row(
                    stock_entry_detail_id="SED-SUBMITTED-1"
                )
                ck_doc = self._make_ck_doc("CK-HURDA-DEL", [finalized_row])
                fake_se = _FakeSE()

                def _fake_get_value(doctype, _name, fieldname, *_a, **_kw):
                    if doctype == "Calisma Karti" and fieldname == "scrap_stock_entry":
                        return "MAT-STE-DRAFT-DEL"
                    if doctype == "Stock Entry" and fieldname == "docstatus":
                        return 0
                    return None

                with (
                    patch.object(
                        hurda, "get_child_table_fieldname", return_value="hurdalar"
                    ),
                    patch.object(
                        hurda,
                        "_get_finalized_scrap_detail_ids",
                        return_value={"SED-SUBMITTED-1"},
                    ),
                    patch.object(
                        hurda.frappe.db, "get_value", side_effect=_fake_get_value
                    ),
                    patch.object(
                        hurda,
                        "_get_or_create_scrap_se",
                        return_value=(fake_se, "MAT-STE-DRAFT-DEL", False),
                    ),
                    patch.object(
                        hurda, "_get_expense_account", return_value="689 - Hurda"
                    ),
                    patch.object(hurda.frappe.db, "set_value") as mock_set_value,
                    patch.object(hurda.frappe.db, "commit") as mock_commit,
                ):
                    hurda.sync_calisma_karti_hurdalar_to_se(ck_doc)

                self.assertTrue(fake_se.deleted)
                mock_set_value.assert_any_call(
                    "Calisma Karti",
                    "CK-HURDA-DEL",
                    "scrap_stock_entry",
                    None,
                    update_modified=False,
                )
                self.assertEqual(mock_commit.call_count, expected_commits)
        finally:
            frappe.flags = orig_flags


@unittest.skipUnless(LIVE_DB_AVAILABLE, "Requires live Frappe site DB")
class TestQRSyncIntegration(KTATestCase):
    def setUp(self):
        super().setUp()
        self._orig_user = getattr(frappe.session, "user", "Administrator")
        self._created_cards: list[str] = []
        self._created_subops: list[str] = []
        self._created_ops: list[str] = []
        self._created_jcs: list[str] = []
        self._created_wos: list[str] = []
        self._created_items: list[str] = []
        self._created_amls: list[str] = []
        self._created_qis: list[str] = []
        self._created_templates: list[str] = []
        self._created_employees: list[str] = []
        self._created_users: list[str] = []

        self._orig_settings = {
            "qr_integration_enabled": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "qr_integration_enabled"
            ),
            "ariza_devam_modu": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "ariza_devam_modu"
            ),
            "tolerans_saat": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "tolerans_saat"
            ),
            "auto_pause_durus_nedeni": frappe.db.get_single_value(
                "KTA Calisma Karti Settings", "auto_pause_durus_nedeni"
            ),
        }

        frappe.set_user("Administrator")
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "qr_integration_enabled", 1
        )
        frappe.db.set_single_value(
            "KTA Calisma Karti Settings", "ariza_devam_modu", "Esnek (Soft)"
        )
        frappe.db.set_single_value("KTA Calisma Karti Settings", "tolerans_saat", 8)
        frappe.db.commit()

    def tearDown(self):
        try:
            frappe.set_user("Administrator")
            frappe.db.rollback()
            for field, orig in self._orig_settings.items():
                val = 0 if field == "qr_integration_enabled" and orig is None else orig
                if val is not None:
                    frappe.db.set_single_value("KTA Calisma Karti Settings", field, val)

            for aml in reversed(self._created_amls):
                if frappe.db.exists("Asset Maintenance Log", aml):
                    frappe.delete_doc(
                        "Asset Maintenance Log",
                        aml,
                        force=True,
                        ignore_permissions=True,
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

            for qi in reversed(self._created_qis):
                if frappe.db.exists("Quality Inspection", qi):
                    qdoc = frappe.get_doc("Quality Inspection", qi)
                    if qdoc.docstatus == 1:
                        qdoc.flags.ignore_permissions = True
                        qdoc.cancel()
                    frappe.delete_doc(
                        "Quality Inspection", qi, force=True, ignore_permissions=True
                    )

            for tmpl in reversed(self._created_templates):
                if frappe.db.exists("Quality Inspection Template", tmpl):
                    frappe.delete_doc(
                        "Quality Inspection Template",
                        tmpl,
                        force=True,
                        ignore_permissions=True,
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

            frappe.db.commit()
        finally:
            frappe.set_user(self._orig_user)
            super().tearDown()

    def _ensure_user_and_employee(self, email: str, first_name: str) -> str:
        if not frappe.db.exists("User", email):
            udoc = frappe.get_doc(
                {
                    "doctype": "User",
                    "email": email,
                    "first_name": first_name,
                    "enabled": 1,
                    "user_type": "System User",
                    "send_welcome_email": 0,
                    "roles": [{"role": "KTA Çalışma Kartı Kullanıcısı"}],
                }
            ).insert(ignore_permissions=True)
            self._created_users.append(udoc.name)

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

    def _make_item(self, suffix: str) -> str:
        code = f"QRITEM{suffix}".upper()[:20]
        create_test_item(self.item_group, item_code=code)
        frappe.db.set_value("Item", code, {"has_batch_no": 0, "has_serial_no": 0})
        if code not in self._created_items:
            self._created_items.append(code)
        return code

    def _make_op(self, suffix: str, *, alt_op_qc: int = 0) -> str:
        name = f"KTA-QROP-{suffix}"
        if not frappe.db.exists("KTA Calisma Karti Operasyonlari", name):
            doc = frappe.get_doc(
                {
                    "doctype": "KTA Calisma Karti Operasyonlari",
                    "name": name,
                    "calisma_karti_op": name,
                    "miktar_zorunlu_mu": 0,
                    "plant_floor": "L-1",
                    "alt_operasyon_bazli_kalite": alt_op_qc,
                    "yuzde_yuz_kalite_kontrol": 1,
                }
            ).insert(ignore_permissions=True, ignore_links=True)
            self._created_ops.append(doc.name)
        return name

    def _make_subop(self, op_name: str, suffix: str, **kwargs):
        payload = {
            "doctype": "KTA Calisma Karti Alt Operasyonlari",
            "parent_operation": op_name,
            "title": f"QR Sync {suffix} {frappe.generate_hash(length=4)}",
            "sequence": 10,
            "is_active": 1,
            "qr_integration_enabled": 1,
            "qr_expected_length": 0,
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

    def _make_wo_jc_card(
        self,
        wo_name: str,
        item_code: str,
        op_name: str,
        employee: str,
        *,
        qty: float = 2.0,
        status: str = "In Process",
        docstatus: int = 1,
    ) -> str:
        from erpnextkta.kta_calisma_karti.api_impl.create import create_calisma_karti

        jc_name = f"JC-{wo_name}"
        create_test_work_order(wo_name, item_code, self.company, self.wip_warehouse)
        frappe.db.set_value(
            "Work Order",
            wo_name,
            {"qty": qty, "status": status, "docstatus": docstatus},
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

        # Temporarily ensure WO status allows card creation if testing closed/cancelled after
        if docstatus != 1 or status not in ("Not Started", "In Process", "Stopped"):
            frappe.db.set_value(
                "Work Order", wo_name, {"docstatus": 1, "status": "In Process"}
            )
            res = create_calisma_karti(
                is_karti=jc_name,
                operasyon=op_name,
                is_istasyonu=self.ws_name,
                operator=employee,
            )
            frappe.db.set_value(
                "Work Order", wo_name, {"docstatus": docstatus, "status": status}
            )
        else:
            res = create_calisma_karti(
                is_karti=jc_name,
                operasyon=op_name,
                is_istasyonu=self.ws_name,
                operator=employee,
            )
        self._created_cards.append(res["name"])
        return res["name"]

    def test_live_fifo_spillover_auto_finish_and_reversal(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            get_operator_qr_work_card_status,
            resolve_and_apply_qr_scan,
            reverse_qr_scan_from_card,
        )

        tag = frappe.generate_hash(length=5).upper()
        user_email = f"qrsync_{tag.lower()}@kta.com"
        emp = self._ensure_user_and_employee(user_email, f"QRUser{tag}")
        item_code = self._make_item(tag[:4])
        op_name = self._make_op(tag, alt_op_qc=0)
        subop = self._make_subop(
            op_name,
            tag,
            qr_expected_length=0,
            qr_item_code_position="End",
            qr_item_code_length=len(item_code),
        )
        wo1 = f"MFG-WO-2026-{tag}-00099"
        wo2 = f"MFG-WO-2026-{tag}-00100"
        ck1 = self._make_wo_jc_card(wo1, item_code, op_name, emp, qty=2)
        ck2 = self._make_wo_jc_card(wo2, item_code, op_name, emp, qty=2)

        frappe.set_user(user_email)
        r1 = resolve_and_apply_qr_scan(f"SERIAL01{item_code}", user_email)
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["calisma_karti"], ck1)
        self.assertTrue(r1["card_started"])

        r2 = resolve_and_apply_qr_scan(f"SERIAL02{item_code}", user_email)
        self.assertTrue(r2["ok"])
        self.assertTrue(r2["target_reached"])

        # Classic QC Onay Bekliyor -> switching auto-pauses instead of submitting
        r3 = resolve_and_apply_qr_scan(f"SERIAL03{item_code}", user_email)
        self.assertTrue(r3["ok"])
        self.assertEqual(r3["calisma_karti"], ck2)
        self.assertEqual(r3["auto_paused_cards"], [ck1])

        status = get_operator_qr_work_card_status(user_email)
        self.assertEqual(status["active_card"]["calisma_karti"], ck2)

        # Reverse on open draft ck2
        rev = reverse_qr_scan_from_card(
            frappe._dict(calisma_karti=ck2, alt_operasyon_row=r3["alt_operasyon_row"]),
            action="rejected",
        )
        self.assertEqual(rev, {"card_updated": True, "card_closed": False})

        # Approve classic QC on ck1, mark ck1 running again, and switch -> auto-finish
        frappe.set_user("Administrator")
        frappe.db.set_value("Calisma Karti", ck1, "kalite_kontrol", "Onaylandı")
        frappe.db.set_value("Work Order", wo1, {"qty": 2})
        # Re-open ck1 downtime so it's Çalışıyor
        ck1_doc = frappe.get_doc("Calisma Karti", ck1)
        if ck1_doc.duruslar and not ck1_doc.duruslar[-1].durus_bitis:
            ck1_doc.duruslar[-1].durus_bitis = now_datetime()
            ck1_doc.update_durum()
            ck1_doc.save(ignore_permissions=True)

        frappe.set_user(user_email)
        r4 = resolve_and_apply_qr_scan(f"SERIAL04{item_code}", user_email)
        self.assertTrue(r4["ok"])
        self.assertEqual(r4["calisma_karti"], ck2)
        self.assertIn(ck1, r4["auto_finished_cards"])
        self.assertEqual(frappe.db.get_value("Calisma Karti", ck1, "docstatus"), 1)

        # Reversal on submitted ck1 must not mutate
        rev_sub = reverse_qr_scan_from_card(
            frappe._dict(calisma_karti=ck1, alt_operasyon_row=r1["alt_operasyon_row"]),
            action="rejected",
        )
        self.assertEqual(rev_sub, {"card_updated": False, "card_closed": True})
        self.assertEqual(subop.parent_operation, op_name)

    def test_live_savepoint_rollback_on_pending_subop_qc(self):
        from erpnextkta.kta_calisma_karti.api_impl.qr_sync import (
            resolve_and_apply_qr_scan,
        )

        tag = frappe.generate_hash(length=5).upper()
        user_email = f"qrsp_{tag.lower()}@kta.com"
        emp = self._ensure_user_and_employee(user_email, f"QRSP{tag}")
        item_code = f"SP{tag}".ljust(10, "Z")[:10]
        create_test_item(self.item_group, item_code=item_code)
        frappe.db.set_value("Item", item_code, {"has_batch_no": 0, "has_serial_no": 0})
        self._created_items.append(item_code)

        op_name = self._make_op(f"SUB{tag}", alt_op_qc=1)
        self._make_subop(
            op_name,
            tag,
            qr_expected_length=0,
            qr_item_code_position="End",
            qr_item_code_length=len(item_code),
        )
        wo1 = f"MFG-WO-2026-{tag}-00010"
        wo2 = f"MFG-WO-2026-{tag}-00011"
        ck1 = self._make_wo_jc_card(wo1, item_code, op_name, emp, qty=1)
        ck2 = self._make_wo_jc_card(wo2, item_code, op_name, emp, qty=2)

        frappe.set_user(user_email)
        r1 = resolve_and_apply_qr_scan(f"S1{item_code}", user_email)
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["calisma_karti"], ck1)
        self.assertTrue(r1["target_reached"])

        # Switch to ck2 -> ck1 attempts auto-finish inside savepoint, fails pending sub-op QC,
        # rolls back ONLY savepoint, reloads cleanly, auto-pauses ck1, and completes +1 on ck2!
        r2 = resolve_and_apply_qr_scan(f"S2{item_code}", user_email)
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["calisma_karti"], ck2)
        self.assertEqual(r2["auto_finished_cards"], [])
        self.assertEqual(r2["auto_paused_cards"], [ck1])

        ck1_fresh = frappe.get_doc("Calisma Karti", ck1)
        self.assertEqual(ck1_fresh.docstatus, 0)
        self.assertIsNone(ck1_fresh.bitis_saati)
        self.assertEqual(ck1_fresh.get_durum(), "durusta")

        ck2_fresh = frappe.get_doc("Calisma Karti", ck2)
        self.assertEqual(ck2_fresh.get_durum(), "calisiyor")
        self.assertEqual(flt(ck2_fresh.alt_operasyon_kayitlari[0].islem_adedi_1), 1.0)
