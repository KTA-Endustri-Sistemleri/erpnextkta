import frappe
from frappe import _
from frappe.model.document import Document


class KTAPDADevice(Document):
    def validate(self):
        self.device_name = (self.device_name or "").strip()
        if not self.device_name:
            frappe.throw(_("Cihaz adı boş olamaz."), frappe.ValidationError)
