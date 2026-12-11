import frappe
from frappe.utils import cint

from erpnextkta.tests.test_utils import KTABaseTestCase


class TestKTAPDADevice(KTABaseTestCase):
    def test_create_unique_and_disable_device(self):
        uid = frappe.generate_hash("", 6).upper()
        name = f"PDA-TERM-{uid}"

        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(
                {
                    "doctype": "KTA PDA Device",
                    "device_name": "   ",
                }
            ).insert(ignore_permissions=True)

        doc = frappe.get_doc(
            {
                "doctype": "KTA PDA Device",
                "device_name": f"  {name}  ",
                "notes": "Warehouse Terminal",
            }
        ).insert(ignore_permissions=True)

        self.assertEqual(doc.name, name)
        self.assertEqual(doc.device_name, name)
        self.assertEqual(cint(doc.enabled), 1)

        with self.assertRaises(frappe.DuplicateEntryError):
            frappe.get_doc(
                {
                    "doctype": "KTA PDA Device",
                    "device_name": name,
                }
            ).insert(ignore_permissions=True)

        doc.reload()
        doc.enabled = 0
        doc.save(ignore_permissions=True)
        self.assertEqual(
            cint(frappe.db.get_value("KTA PDA Device", doc.name, "enabled")), 0
        )
