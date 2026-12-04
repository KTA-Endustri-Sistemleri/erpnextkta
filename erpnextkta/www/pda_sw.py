import frappe

no_cache = 1
sitemap = 0


def get_context(context):
    """Provide minimal context for rendering /pda-sw.js without base template wrapping."""
    context.base_template = None
    context.build_version = str(frappe.utils.get_build_version() or "v1")
    return context
