from __future__ import annotations

import importlib
import json
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe

from erpnextkta.tests.test_utils import KTABaseTestCase, KTAUnitTestCase


class _InMemoryCutoverDB:
    """SQLite-backed test double simulating Frappe DB SQL, table_exists, and has_column."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.executed_queries: list[tuple[str, tuple | list | None]] = []
        self.commit_count = 0
        self.commit_at_query_counts: list[int] = []

    def commit(self) -> None:
        self.commit_count += 1
        self.commit_at_query_counts.append(len(self.executed_queries))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def create_module_def_table(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE `tabModule Def` (
                name TEXT PRIMARY KEY,
                module_name TEXT,
                app_name TEXT
            )
            """
        )

    def create_installed_application_table(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE `tabInstalled Application` (
                name TEXT PRIMARY KEY,
                app_name TEXT
            )
            """
        )

    def create_qr_scan_record_table(self, with_qr_sync_status: bool = True) -> None:
        sync_col = ", qr_sync_status TEXT" if with_qr_sync_status else ""
        self.conn.execute(
            f"""
            CREATE TABLE `tabQR Scan Record` (
                name TEXT PRIMARY KEY,
                qr_code TEXT UNIQUE,
                status TEXT{sync_col}
            )
            """
        )

    def create_default_value_table(self) -> None:
        self.conn.execute(
            """
            CREATE TABLE `tabDefaultValue` (
                name TEXT PRIMARY KEY,
                parent TEXT,
                defkey TEXT,
                defvalue TEXT
            )
            """
        )

    def table_exists(self, doctype: str) -> bool:
        table_name = f"tab{doctype}"
        row = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (table_name,),
        ).fetchone()
        return row is not None

    def has_column(self, doctype: str, column: str) -> bool:
        if not self.table_exists(doctype):
            return False
        rows = self.conn.execute(f"PRAGMA table_info(`tab{doctype}`)").fetchall()
        return any(row[1] == column for row in rows)

    def sql(
        self,
        query: str,
        values: tuple | list | None = None,
        as_dict: bool = False,
        pluck: bool = False,
    ):
        self.executed_queries.append((query, values))
        placeholder_count = query.count("%s")
        if placeholder_count:
            if (
                not isinstance(values, (tuple, list))
                or len(values) != placeholder_count
            ):
                raise AssertionError(
                    f"Expected {placeholder_count} parameterized %s args, got {values!r}"
                )
            sqlite_query = query.replace("%s", "?")
            cursor = self.conn.execute(sqlite_query, tuple(values))
        else:
            cursor = self.conn.execute(query)

        if cursor.description is None:
            return []

        columns = [desc[0] for desc in cursor.description]
        rows = cursor.fetchall()
        if pluck:
            return [row[0] for row in rows]
        if as_dict:
            return [frappe._dict(dict(zip(columns, row))) for row in rows]
        return rows


def _parse_patches_txt() -> dict[str, list[str]]:
    patches_path = Path(__file__).resolve().parents[1] / "patches.txt"
    sections: dict[str, list[str]] = {}
    current_section: str | None = None

    for raw_line in patches_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1].strip()
            sections.setdefault(current_section, [])
            continue
        if current_section is not None:
            sections[current_section].append(line)

    return sections


class TestQRCutoverPatchesUnit(KTAUnitTestCase):
    """Unit tests for v4_17_0 QR Scanner cutover patches, patches.txt, and hooks wiring."""

    def setUp(self):
        super().setUp()
        self.db = _InMemoryCutoverDB()

    def tearDown(self):
        self.db.close()
        super().tearDown()

    def _patch_db(self, db: _InMemoryCutoverDB | None = None):
        target = db or self.db
        return patch.multiple(
            frappe.db,
            table_exists=target.table_exists,
            has_column=target.has_column,
            sql=target.sql,
            commit=target.commit,
        )

    def test_transfer_module_ownership_updates_module_def_deletes_installed_app_and_preserves_records(
        self,
    ):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        self.db.create_module_def_table()
        self.db.create_installed_application_table()
        self.db.create_qr_scan_record_table()
        self.db.create_default_value_table()

        self.db.conn.executemany(
            "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
            [
                ("QR Scanner", "QR Scanner", "qr_scanner"),
                ("kta_calisma_karti", "kta_calisma_karti", "erpnextkta"),
                ("Core", "Core", "frappe"),
            ],
        )
        self.db.conn.executemany(
            "INSERT INTO `tabInstalled Application` (name, app_name) VALUES (?, ?)",
            [
                ("IA-FRAPPE", "frappe"),
                ("IA-QR", "qr_scanner"),
                ("IA-KTA", "erpnextkta"),
            ],
        )
        self.db.conn.executemany(
            "INSERT INTO `tabQR Scan Record` (name, qr_code, status, qr_sync_status) VALUES (?, ?, ?, ?)",
            [
                ("QR-001", "QR-001", "New", None),
                ("QR-002", "QR-002", "Validated", "Synced"),
            ],
        )
        self.db.conn.executemany(
            "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
            [
                (
                    "DV-APPS",
                    "__global",
                    "installed_apps",
                    json.dumps(["frappe", "erpnext", "erpnextkta", "qr_scanner"]),
                ),
                ("DV-OTHER", "__default", "company", "KTA"),
            ],
        )

        frappe.cache().set_value(
            "installed_apps", ["frappe", "erpnext", "erpnextkta", "qr_scanner"]
        )

        with self._patch_db():
            transfer_qr_scanner_module_ownership.execute()

        module_apps = dict(
            self.db.conn.execute(
                "SELECT name, app_name FROM `tabModule Def`"
            ).fetchall()
        )
        self.assertEqual(module_apps["QR Scanner"], "erpnextkta")
        self.assertEqual(module_apps["kta_calisma_karti"], "erpnextkta")
        self.assertEqual(module_apps["Core"], "frappe")

        installed_apps = [
            row[0]
            for row in self.db.conn.execute(
                "SELECT app_name FROM `tabInstalled Application` ORDER BY name"
            ).fetchall()
        ]
        self.assertNotIn("qr_scanner", installed_apps)
        self.assertEqual(installed_apps, ["frappe", "erpnextkta"])

        global_apps_raw = self.db.conn.execute(
            "SELECT defvalue FROM `tabDefaultValue` WHERE parent = '__global' AND defkey = 'installed_apps'"
        ).fetchone()[0]
        self.assertEqual(
            json.loads(global_apps_raw), ["frappe", "erpnext", "erpnextkta"]
        )
        other_dv = self.db.conn.execute(
            "SELECT defvalue FROM `tabDefaultValue` WHERE name = 'DV-OTHER'"
        ).fetchone()[0]
        self.assertEqual(other_dv, "KTA")
        self.assertIsNone(frappe.cache().get_value("installed_apps"))

        scan_rows = self.db.conn.execute(
            "SELECT name, status, qr_sync_status FROM `tabQR Scan Record` ORDER BY name"
        ).fetchall()
        self.assertEqual(
            scan_rows,
            [("QR-001", "New", None), ("QR-002", "Validated", "Synced")],
        )
        self.assertGreaterEqual(len(self.db.executed_queries), 4)
        for query, params in self.db.executed_queries:
            self.assertIn("%s", query)
            self.assertIsInstance(params, (tuple, list))

    def test_transfer_module_ownership_handles_null_app_name_and_is_idempotent(self):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        self.db.create_module_def_table()
        self.db.create_installed_application_table()
        self.db.create_default_value_table()
        self.db.conn.execute(
            "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
            ("QR Scanner", "QR Scanner", None),
        )
        self.db.conn.execute(
            "INSERT INTO `tabInstalled Application` (name, app_name) VALUES (?, ?)",
            ("IA-QR", "qr_scanner"),
        )
        self.db.conn.execute(
            "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
            (
                "DV-APPS",
                "__global",
                "installed_apps",
                json.dumps(["frappe", "qr_scanner"]),
            ),
        )

        mock_cache = MagicMock()
        with self._patch_db(), patch("frappe.cache", return_value=mock_cache):
            transfer_qr_scanner_module_ownership.execute()
            first_run_queries = len(self.db.executed_queries)
            transfer_qr_scanner_module_ownership.execute()

        app_name = self.db.conn.execute(
            "SELECT app_name FROM `tabModule Def` WHERE name = 'QR Scanner'"
        ).fetchone()[0]
        self.assertEqual(app_name, "erpnextkta")
        remaining = self.db.conn.execute(
            "SELECT COUNT(*) FROM `tabInstalled Application` WHERE app_name = 'qr_scanner'"
        ).fetchone()[0]
        self.assertEqual(remaining, 0)

        global_apps_raw = self.db.conn.execute(
            "SELECT defvalue FROM `tabDefaultValue` WHERE parent = '__global' AND defkey = 'installed_apps'"
        ).fetchone()[0]
        self.assertEqual(json.loads(global_apps_raw), ["frappe"])

        second_run_queries = [
            q for q, _ in self.db.executed_queries[first_run_queries:]
        ]
        self.assertFalse(
            any("UPDATE `tabDefaultValue`" in q for q in second_run_queries)
        )
        mock_cache.delete_value.assert_called_once_with("installed_apps")
        mock_cache.hdel.assert_called_once_with("defaults", "__global")

    def test_transfer_module_ownership_is_noop_on_fresh_site_and_missing_tables(self):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        # Neither table exists
        with self._patch_db():
            transfer_qr_scanner_module_ownership.execute()
        self.assertEqual(self.db.executed_queries, [])

        # Tables exist on fresh site without QR Scanner / qr_scanner rows
        self.db.create_module_def_table()
        self.db.create_installed_application_table()
        self.db.create_default_value_table()
        self.db.conn.execute(
            "INSERT INTO `tabInstalled Application` (name, app_name) VALUES (?, ?)",
            ("IA-KTA", "erpnextkta"),
        )
        self.db.conn.execute(
            "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
            (
                "DV-APPS",
                "__global",
                "installed_apps",
                json.dumps(["frappe", "erpnextkta"]),
            ),
        )

        with self._patch_db():
            transfer_qr_scanner_module_ownership.execute()

        apps = [
            row[0]
            for row in self.db.conn.execute(
                "SELECT app_name FROM `tabInstalled Application`"
            ).fetchall()
        ]
        self.assertEqual(apps, ["erpnextkta"])
        global_apps_raw = self.db.conn.execute(
            "SELECT defvalue FROM `tabDefaultValue` WHERE parent = '__global' AND defkey = 'installed_apps'"
        ).fetchone()[0]
        self.assertEqual(json.loads(global_apps_raw), ["frappe", "erpnextkta"])

    def test_transfer_module_ownership_updates_module_def_when_installed_app_and_default_tables_absent(
        self,
    ):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        self.db.create_module_def_table()
        self.db.conn.execute(
            "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
            ("QR Scanner", "QR Scanner", "qr_scanner"),
        )

        with self._patch_db():
            transfer_qr_scanner_module_ownership.execute()

        app_name = self.db.conn.execute(
            "SELECT app_name FROM `tabModule Def` WHERE name = 'QR Scanner'"
        ).fetchone()[0]
        self.assertEqual(app_name, "erpnextkta")

    def test_transfer_module_ownership_ignores_malformed_empty_and_non_list_installed_apps(
        self,
    ):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        for raw_value in (
            None,
            "",
            "{invalid-json",
            '{"qr_scanner": 1}',
            '"qr_scanner"',
        ):
            with self.subTest(raw_value=raw_value):
                db = _InMemoryCutoverDB()
                try:
                    db.create_default_value_table()
                    db.conn.execute(
                        "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
                        ("DV-APPS", "__global", "installed_apps", raw_value),
                    )
                    with self._patch_db(db):
                        transfer_qr_scanner_module_ownership.execute()

                    stored = db.conn.execute(
                        "SELECT defvalue FROM `tabDefaultValue` WHERE name = 'DV-APPS'"
                    ).fetchone()[0]
                    self.assertEqual(stored, raw_value)
                    self.assertFalse(
                        any(
                            "UPDATE `tabDefaultValue`" in q
                            for q, _ in db.executed_queries
                        )
                    )
                finally:
                    db.close()

    def test_transfer_module_ownership_continues_when_cache_delete_fails(self):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        self.db.create_module_def_table()
        self.db.create_default_value_table()
        self.db.conn.execute(
            "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
            ("QR Scanner", "QR Scanner", "qr_scanner"),
        )
        self.db.conn.execute(
            "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
            (
                "DV-APPS",
                "__global",
                "installed_apps",
                json.dumps(["frappe", "qr_scanner"]),
            ),
        )

        with (
            self._patch_db(),
            patch("frappe.cache", side_effect=RuntimeError("cache unavailable")),
        ):
            transfer_qr_scanner_module_ownership.execute()

        app_name = self.db.conn.execute(
            "SELECT app_name FROM `tabModule Def` WHERE name = 'QR Scanner'"
        ).fetchone()[0]
        self.assertEqual(app_name, "erpnextkta")
        global_apps_raw = self.db.conn.execute(
            "SELECT defvalue FROM `tabDefaultValue` WHERE parent = '__global' AND defkey = 'installed_apps'"
        ).fetchone()[0]
        self.assertEqual(json.loads(global_apps_raw), ["frappe"])

    def test_transfer_module_ownership_commits_once_when_in_test_is_false_or_missing(
        self,
    ):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        for label, flags_value in (
            ("in_test_false", SimpleNamespace(in_test=False)),
            ("in_test_missing", SimpleNamespace()),
            ("flags_none", None),
        ):
            with self.subTest(case=label):
                db = _InMemoryCutoverDB()
                try:
                    db.create_module_def_table()
                    db.create_installed_application_table()
                    db.create_default_value_table()
                    db.conn.execute(
                        "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
                        ("QR Scanner", "QR Scanner", "qr_scanner"),
                    )
                    db.conn.execute(
                        "INSERT INTO `tabInstalled Application` (name, app_name) VALUES (?, ?)",
                        ("IA-QR", "qr_scanner"),
                    )
                    db.conn.execute(
                        "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
                        (
                            "DV-APPS",
                            "__global",
                            "installed_apps",
                            json.dumps(["frappe", "qr_scanner"]),
                        ),
                    )
                    db.conn.commit()
                    self.assertFalse(db.conn.in_transaction)

                    with (
                        self._patch_db(db),
                        patch.object(frappe, "flags", flags_value),
                    ):
                        transfer_qr_scanner_module_ownership.execute()

                    self.assertEqual(db.commit_count, 1)
                    self.assertEqual(
                        db.commit_at_query_counts, [len(db.executed_queries)]
                    )
                    self.assertFalse(db.conn.in_transaction)
                    self.assertEqual(
                        db.conn.execute(
                            "SELECT app_name FROM `tabModule Def` WHERE name = 'QR Scanner'"
                        ).fetchone()[0],
                        "erpnextkta",
                    )
                    self.assertEqual(
                        db.conn.execute(
                            "SELECT COUNT(*) FROM `tabInstalled Application` WHERE app_name = 'qr_scanner'"
                        ).fetchone()[0],
                        0,
                    )
                    self.assertEqual(
                        json.loads(
                            db.conn.execute(
                                "SELECT defvalue FROM `tabDefaultValue` WHERE name = 'DV-APPS'"
                            ).fetchone()[0]
                        ),
                        ["frappe"],
                    )
                finally:
                    db.close()

    def test_transfer_module_ownership_commits_when_default_value_returns_early_outside_tests(
        self,
    ):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        for label, create_default_table in (
            ("default_value_table_missing", False),
            ("default_value_already_pruned", True),
        ):
            with self.subTest(case=label):
                db = _InMemoryCutoverDB()
                try:
                    db.create_module_def_table()
                    db.create_installed_application_table()
                    db.conn.execute(
                        "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
                        ("QR Scanner", "QR Scanner", "qr_scanner"),
                    )
                    db.conn.execute(
                        "INSERT INTO `tabInstalled Application` (name, app_name) VALUES (?, ?)",
                        ("IA-QR", "qr_scanner"),
                    )
                    if create_default_table:
                        db.create_default_value_table()
                        db.conn.execute(
                            "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
                            (
                                "DV-APPS",
                                "__global",
                                "installed_apps",
                                json.dumps(["frappe", "erpnextkta"]),
                            ),
                        )
                    db.conn.commit()
                    self.assertFalse(db.conn.in_transaction)

                    with (
                        self._patch_db(db),
                        patch.object(frappe, "flags", SimpleNamespace(in_test=False)),
                    ):
                        transfer_qr_scanner_module_ownership.execute()

                    self.assertEqual(db.commit_count, 1)
                    self.assertEqual(
                        db.commit_at_query_counts, [len(db.executed_queries)]
                    )
                    self.assertFalse(db.conn.in_transaction)
                    self.assertEqual(
                        db.conn.execute(
                            "SELECT app_name FROM `tabModule Def` WHERE name = 'QR Scanner'"
                        ).fetchone()[0],
                        "erpnextkta",
                    )
                    self.assertEqual(
                        db.conn.execute(
                            "SELECT COUNT(*) FROM `tabInstalled Application` WHERE app_name = 'qr_scanner'"
                        ).fetchone()[0],
                        0,
                    )
                finally:
                    db.close()

    def test_transfer_module_ownership_does_not_commit_when_in_test_is_true(self):
        from erpnextkta.patches.v4_17_0 import transfer_qr_scanner_module_ownership

        self.db.create_module_def_table()
        self.db.create_installed_application_table()
        self.db.create_default_value_table()
        self.db.conn.execute(
            "INSERT INTO `tabModule Def` (name, module_name, app_name) VALUES (?, ?, ?)",
            ("QR Scanner", "QR Scanner", "qr_scanner"),
        )
        self.db.conn.execute(
            "INSERT INTO `tabInstalled Application` (name, app_name) VALUES (?, ?)",
            ("IA-QR", "qr_scanner"),
        )
        self.db.conn.execute(
            "INSERT INTO `tabDefaultValue` (name, parent, defkey, defvalue) VALUES (?, ?, ?, ?)",
            (
                "DV-APPS",
                "__global",
                "installed_apps",
                json.dumps(["frappe", "qr_scanner"]),
            ),
        )
        self.db.conn.commit()
        self.assertFalse(self.db.conn.in_transaction)

        with (
            self._patch_db(),
            patch.object(frappe, "flags", SimpleNamespace(in_test=True)),
        ):
            transfer_qr_scanner_module_ownership.execute()

        self.assertEqual(self.db.commit_count, 0)
        self.assertEqual(self.db.commit_at_query_counts, [])
        self.assertTrue(self.db.conn.in_transaction)
        self.assertEqual(
            self.db.conn.execute(
                "SELECT app_name FROM `tabModule Def` WHERE name = 'QR Scanner'"
            ).fetchone()[0],
            "erpnextkta",
        )
        self.assertEqual(
            self.db.conn.execute(
                "SELECT COUNT(*) FROM `tabInstalled Application` WHERE app_name = 'qr_scanner'"
            ).fetchone()[0],
            0,
        )

    def test_backfill_qr_scan_sync_status_updates_only_null_and_empty_and_is_idempotent(
        self,
    ):
        from erpnextkta.patches.v4_17_0 import backfill_qr_scan_sync_status

        self.db.create_qr_scan_record_table(with_qr_sync_status=True)
        self.db.conn.executemany(
            "INSERT INTO `tabQR Scan Record` (name, qr_code, status, qr_sync_status) VALUES (?, ?, ?, ?)",
            [
                ("QR-NULL", "QR-NULL", "New", None),
                ("QR-EMPTY", "QR-EMPTY", "New", ""),
                ("QR-UNLINKED", "QR-UNLINKED", "New", "Unlinked"),
                ("QR-SYNCED", "QR-SYNCED", "Validated", "Synced"),
                ("QR-REVERSED", "QR-REVERSED", "Rejected", "Reversed"),
            ],
        )

        with self._patch_db():
            backfill_qr_scan_sync_status.execute()
            backfill_qr_scan_sync_status.execute()

        statuses = dict(
            self.db.conn.execute(
                "SELECT name, qr_sync_status FROM `tabQR Scan Record`"
            ).fetchall()
        )
        self.assertEqual(
            statuses,
            {
                "QR-NULL": "Unlinked",
                "QR-EMPTY": "Unlinked",
                "QR-UNLINKED": "Unlinked",
                "QR-SYNCED": "Synced",
                "QR-REVERSED": "Reversed",
            },
        )
        for query, params in self.db.executed_queries:
            self.assertIn("%s", query)
            self.assertIsInstance(params, (tuple, list))

    def test_backfill_qr_scan_sync_status_noop_when_table_or_column_missing(self):
        from erpnextkta.patches.v4_17_0 import backfill_qr_scan_sync_status

        # Missing table -> no-op
        with self._patch_db():
            backfill_qr_scan_sync_status.execute()
        self.assertEqual(self.db.executed_queries, [])

        # Table exists without qr_sync_status column -> no-op
        self.db.create_qr_scan_record_table(with_qr_sync_status=False)
        self.db.conn.execute(
            "INSERT INTO `tabQR Scan Record` (name, qr_code, status) VALUES (?, ?, ?)",
            ("QR-LEGACY", "QR-LEGACY", "New"),
        )

        with self._patch_db():
            backfill_qr_scan_sync_status.execute()

        self.assertEqual(self.db.executed_queries, [])
        row = self.db.conn.execute(
            "SELECT name, status FROM `tabQR Scan Record` WHERE name = 'QR-LEGACY'"
        ).fetchone()
        self.assertEqual(row, ("QR-LEGACY", "New"))

    def test_patches_txt_registers_cutover_patches_in_correct_sync_phases(self):
        sections = _parse_patches_txt()
        pre_patches = sections.get("pre_model_sync", [])
        post_patches = sections.get("post_model_sync", [])

        transfer_patch = (
            "erpnextkta.patches.v4_17_0.transfer_qr_scanner_module_ownership"
        )
        backfill_patch = "erpnextkta.patches.v4_17_0.backfill_qr_scan_sync_status"

        self.assertIn(transfer_patch, pre_patches)
        self.assertNotIn(transfer_patch, post_patches)
        self.assertIn(backfill_patch, post_patches)
        self.assertNotIn(backfill_patch, pre_patches)

        # Ensure patch modules are actually importable with callable execute()
        self.assertTrue(callable(importlib.import_module(transfer_patch).execute))
        self.assertTrue(callable(importlib.import_module(backfill_patch).execute))

    def test_hooks_register_qr_scanner_and_ignore_lock_log_links(self):
        from erpnextkta import hooks

        self.assertIn("erpnextkta.qr_scanner.setup.setup", hooks.after_migrate)
        self.assertIn("QR Scan Settings", hooks.doc_events)
        self.assertEqual(
            hooks.doc_events["QR Scan Settings"].get("on_update"),
            "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update",
        )
        self.assertIn("KTA Stock Label", hooks.ignore_links_on_delete)
        self.assertIn("KTA Print Log", hooks.ignore_links_on_delete)
        self.assertIn("QR Scan Lock Log", hooks.ignore_links_on_delete)
        self.assertNotIn("QR Scan Record", hooks.ignore_links_on_delete)


@unittest.skipUnless(
    getattr(frappe, "local", None)
    and getattr(frappe.local, "site", None)
    and not getattr(frappe, "_is_local_shim", False),
    "Requires live Frappe site DB",
)
class TestQRCutoverPatches(KTABaseTestCase):
    """Live Frappe DB tests verifying zero-data-loss QR cutover patches and hooks."""

    def test_cutover_patches_are_idempotent_on_existing_and_fresh_sites(self):
        from erpnextkta.patches.v4_17_0 import (
            backfill_qr_scan_sync_status,
            transfer_qr_scanner_module_ownership,
        )

        # 1. Existing site simulation: Module Def("QR Scanner", "qr_scanner") + Installed Application
        if frappe.db.exists("Module Def", "QR Scanner"):
            frappe.db.sql(
                "UPDATE `tabModule Def` SET app_name = %s WHERE name = %s",
                ("qr_scanner", "QR Scanner"),
            )
        else:
            frappe.db.sql(
                """
                INSERT INTO `tabModule Def`
                    (name, module_name, app_name, owner, modified_by, creation, modified)
                VALUES (%s, %s, %s, 'Administrator', 'Administrator', NOW(), NOW())
                """,
                ("QR Scanner", "QR Scanner", "qr_scanner"),
            )

        if frappe.db.table_exists("Installed Application"):
            frappe.db.sql(
                """
                INSERT INTO `tabInstalled Application`
                    (name, parent, parenttype, parentfield, app_name, owner, modified_by, creation, modified)
                VALUES
                    (%s, 'Installed Applications', 'Installed Applications', 'installed_applications', %s, 'Administrator', 'Administrator', NOW(), NOW())
                """,
                ("_TEST-IA-QR-SCANNER", "qr_scanner"),
            )

        if frappe.db.table_exists("DefaultValue"):
            dv_rows = frappe.db.sql(
                "SELECT defvalue FROM `tabDefaultValue` WHERE parent = %s AND defkey = %s",
                ("__global", "installed_apps"),
            )
            if dv_rows:
                try:
                    current_apps = json.loads(dv_rows[0][0] or "[]")
                except (TypeError, ValueError):
                    current_apps = []
                if isinstance(current_apps, list) and "qr_scanner" not in current_apps:
                    frappe.db.sql(
                        "UPDATE `tabDefaultValue` SET defvalue = %s WHERE parent = %s AND defkey = %s",
                        (
                            json.dumps([*current_apps, "qr_scanner"]),
                            "__global",
                            "installed_apps",
                        ),
                    )
            else:
                frappe.db.sql(
                    """
                    INSERT INTO `tabDefaultValue` (name, parent, parenttype, parentfield, defkey, defvalue)
                    VALUES (%s, %s, 'DefaultValue', 'defaults', %s, %s)
                    """,
                    (
                        "_TEST-DV-INSTALLED-APPS",
                        "__global",
                        "installed_apps",
                        json.dumps(["frappe", "erpnextkta", "qr_scanner"]),
                    ),
                )

        has_scan_table = frappe.db.table_exists("QR Scan Record")
        existing_scan_count = 0
        if has_scan_table:
            existing_scan_count = frappe.db.count("QR Scan Record")

        transfer_qr_scanner_module_ownership.execute()

        self.assertEqual(
            frappe.db.get_value("Module Def", "QR Scanner", "app_name"),
            "erpnextkta",
        )
        if frappe.db.table_exists("Installed Application"):
            qr_apps = frappe.db.sql(
                "SELECT name FROM `tabInstalled Application` WHERE app_name = %s",
                ("qr_scanner",),
            )
            self.assertEqual(list(qr_apps), [])
        if frappe.db.table_exists("DefaultValue"):
            dv_after = frappe.db.sql(
                "SELECT defvalue FROM `tabDefaultValue` WHERE parent = %s AND defkey = %s",
                ("__global", "installed_apps"),
            )
            self.assertTrue(dv_after)
            self.assertNotIn("qr_scanner", json.loads(dv_after[0][0]))
        if has_scan_table:
            self.assertEqual(frappe.db.count("QR Scan Record"), existing_scan_count)

        # 2. Idempotent second run
        transfer_qr_scanner_module_ownership.execute()
        self.assertEqual(
            frappe.db.get_value("Module Def", "QR Scanner", "app_name"),
            "erpnextkta",
        )

        # 3. Fresh site simulation (neither Module Def nor Installed Application row exists)
        frappe.db.savepoint("fresh_site_cutover_check")
        try:
            frappe.db.sql(
                "DELETE FROM `tabModule Def` WHERE name = %s",
                ("QR Scanner",),
            )
            transfer_qr_scanner_module_ownership.execute()
            self.assertIsNone(frappe.db.exists("Module Def", "QR Scanner"))
        finally:
            frappe.db.rollback(save_point="fresh_site_cutover_check")

        # 4. Backfill qr_sync_status (no-op before Task 2; full check once column exists)
        backfill_qr_scan_sync_status.execute()
        if has_scan_table and frappe.db.has_column("QR Scan Record", "qr_sync_status"):
            test_rows = [
                ("_TEST-QR-CUTOVER-NULL", None),
                ("_TEST-QR-CUTOVER-EMPTY", ""),
                ("_TEST-QR-CUTOVER-SYNCED", "Synced"),
                ("_TEST-QR-CUTOVER-REVERSED", "Reversed"),
            ]
            for qr_code, sync_status in test_rows:
                frappe.db.sql(
                    """
                    INSERT INTO `tabQR Scan Record`
                        (name, qr_code, status, is_duplicate, qr_sync_status, docstatus, idx, owner, modified_by, creation, modified)
                    VALUES (%s, %s, 'New', 0, %s, 0, 0, 'Administrator', 'Administrator', NOW(), NOW())
                    """,
                    (qr_code, qr_code, sync_status),
                )

            backfill_qr_scan_sync_status.execute()
            backfill_qr_scan_sync_status.execute()

            self.assertEqual(
                frappe.db.get_value(
                    "QR Scan Record", "_TEST-QR-CUTOVER-NULL", "qr_sync_status"
                ),
                "Unlinked",
            )
            self.assertEqual(
                frappe.db.get_value(
                    "QR Scan Record", "_TEST-QR-CUTOVER-EMPTY", "qr_sync_status"
                ),
                "Unlinked",
            )
            self.assertEqual(
                frappe.db.get_value(
                    "QR Scan Record", "_TEST-QR-CUTOVER-SYNCED", "qr_sync_status"
                ),
                "Synced",
            )
            self.assertEqual(
                frappe.db.get_value(
                    "QR Scan Record", "_TEST-QR-CUTOVER-REVERSED", "qr_sync_status"
                ),
                "Reversed",
            )

    def test_hooks_register_qr_scanner_and_ignore_lock_log_links(self):
        from erpnextkta import hooks

        self.assertIn("erpnextkta.qr_scanner.setup.setup", hooks.after_migrate)
        self.assertIn("QR Scan Settings", hooks.doc_events)
        self.assertEqual(
            hooks.doc_events["QR Scan Settings"].get("on_update"),
            "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update",
        )
        self.assertIn("KTA Stock Label", hooks.ignore_links_on_delete)
        self.assertIn("KTA Print Log", hooks.ignore_links_on_delete)
        self.assertIn("QR Scan Lock Log", hooks.ignore_links_on_delete)
        self.assertNotIn("QR Scan Record", hooks.ignore_links_on_delete)
