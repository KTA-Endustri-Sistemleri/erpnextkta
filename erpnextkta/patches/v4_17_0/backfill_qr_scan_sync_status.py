import frappe

DEFAULT_SYNC_STATUS = "Unlinked"


def execute() -> None:
    """Backfill NULL or empty qr_sync_status values on QR Scan Record rows."""
    if not frappe.db.table_exists("QR Scan Record"):
        return
    if not frappe.db.has_column("QR Scan Record", "qr_sync_status"):
        return

    frappe.db.sql(
        """
        UPDATE `tabQR Scan Record`
        SET qr_sync_status = %s
        WHERE IFNULL(qr_sync_status, '') = ''
        """,
        (DEFAULT_SYNC_STATUS,),
    )
