import io
import sys
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import frappe
from erpnext.accounts.doctype.journal_entry.journal_entry import JournalEntry
from erpnext.manufacturing.doctype.bom.bom import BOM

from erpnextkta.tests import test_utils
from erpnextkta.tests.test_utils import KTAUnitTestCase


class TestBeforeTestsGuard(KTAUnitTestCase):
    """Pure unit tests for before_tests() real-company safety guard."""

    def test_allow_destructive_test_setup_returns_false_with_real_company_and_falsy_flag(
        self,
    ):
        """Return False when a real company exists and opt-in flag is missing or False."""
        for conf_value in ({}, {"kta_allow_destructive_before_tests": False}):
            with self.subTest(conf=conf_value):
                mock_db = MagicMock()
                mock_db.exists.return_value = "KTA Endustri"
                with (
                    patch.object(test_utils.frappe, "conf", conf_value),
                    patch.object(test_utils.frappe, "db", mock_db),
                ):
                    self.assertFalse(test_utils._allow_destructive_test_setup())
                mock_db.exists.assert_called_once_with(
                    "Company", {"name": ["not like", "_Test%"], "is_group": 0}
                )

    def test_allow_destructive_test_setup_returns_true_when_no_real_company(self):
        """Return True on clean CI sites where no real company exists."""
        mock_db = MagicMock()
        mock_db.exists.return_value = None
        with (
            patch.object(test_utils.frappe, "conf", {}),
            patch.object(test_utils.frappe, "db", mock_db),
        ):
            self.assertTrue(test_utils._allow_destructive_test_setup())
        mock_db.exists.assert_called_once_with(
            "Company", {"name": ["not like", "_Test%"], "is_group": 0}
        )

    def test_allow_destructive_test_setup_returns_true_when_explicitly_enabled(self):
        """Return True when kta_allow_destructive_before_tests is truthy despite real company."""
        mock_db = MagicMock()
        mock_db.exists.return_value = "KTA Endustri"
        with (
            patch.object(
                test_utils.frappe,
                "conf",
                {"kta_allow_destructive_before_tests": True},
            ),
            patch.object(test_utils.frappe, "db", mock_db),
        ):
            self.assertTrue(test_utils._allow_destructive_test_setup())

    def test_before_tests_on_real_company_site_applies_patches_without_db_writes(self):
        """Apply in-memory patches only and skip all DB mutations on real-company sites."""
        mock_db = MagicMock()
        mock_db.exists.return_value = "KTA Endustri"
        flags = frappe._dict()

        def sentinel_validate_party(_self):
            return None

        def sentinel_set_conversion_rate(_self):
            return None

        class _FakeBaseResult:
            def addSuccess(self, test):
                return None

        class _FakeTimeLoggingTestResult(_FakeBaseResult):
            pass

        fake_test_runner = SimpleNamespace(
            SLOW_TEST_THRESHOLD=2,
            TimeLoggingTestResult=_FakeTimeLoggingTestResult,
        )

        stdout_buffer = io.StringIO()
        with (
            patch.object(test_utils.frappe, "conf", {}),
            patch.object(test_utils.frappe, "db", mock_db),
            patch.object(test_utils.frappe, "flags", flags),
            patch.object(JournalEntry, "validate_party", sentinel_validate_party),
            patch.object(BOM, "set_conversion_rate", sentinel_set_conversion_rate),
            patch.dict(sys.modules, {"frappe.test_runner": fake_test_runner}),
            patch(
                "erpnext.setup.setup_wizard.setup_wizard.setup_complete"
            ) as mock_setup_complete,
            redirect_stdout(stdout_buffer),
        ):
            test_utils.before_tests()

            self.assertIsNot(JournalEntry.validate_party, sentinel_validate_party)
            self.assertIsNot(BOM.set_conversion_rate, sentinel_set_conversion_rate)
            self.assertTrue(getattr(BOM.set_conversion_rate, "_kta_patched", False))
            self.assertEqual(fake_test_runner.SLOW_TEST_THRESHOLD, 3600)
            self.assertTrue(
                getattr(
                    fake_test_runner.TimeLoggingTestResult.addSuccess,
                    "_kta_patched",
                    False,
                )
            )

        self.assertTrue(flags.skip_test_records)
        mock_db.set_single_value.assert_not_called()
        mock_db.set_value.assert_not_called()
        mock_db.set_default.assert_not_called()
        mock_db.sql.assert_not_called()
        mock_db.commit.assert_not_called()
        mock_setup_complete.assert_not_called()
        self.assertIn("WARNING:", stdout_buffer.getvalue())
