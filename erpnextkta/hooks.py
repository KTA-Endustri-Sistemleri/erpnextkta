from . import __version__ as app_version  # noqa: F401

app_name = "erpnextkta"
app_title = "erpnextkta"
app_publisher = "KTA Endüstri Sistemleri"
app_description = "KTA Endustri ozellestirmeleri CERKEZKOY TURKIYE"
app_email = "info@kta-endustri.com.tr"
app_license = "mit"

# Apps
# ------------------

required_apps = ["frappe", "erpnext", "kta_system_utils"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "erpnextkta",
# 		"logo": "/assets/erpnextkta/logo.png",
# 		"title": "erpnextkta",
# 		"route": "/erpnextkta",
# 		"has_permission": "erpnextkta.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "erpnextkta.bundle.css"
# app_include_js = "/assets/erpnextkta/js/erpnextkta.js"
app_include_js = [
    "/assets/erpnextkta/js/material_transfer_patch.js",
    "/assets/erpnextkta/js/kta_report_utils.js",
    "/assets/erpnextkta/js/kta_report_overrides.js",
    "/assets/erpnextkta/js/kta_crimp_press_log_quick_entry.js",
]

# include js, css files in header of web template
# web_include_css = "/assets/erpnextkta/css/erpnextkta.css"
# web_include_js = "/assets/erpnextkta/js/erpnextkta.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "erpnextkta/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
page_js = {"query-report": "public/js/kta_report_utils.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "erpnextkta/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "erpnextkta.utils.jinja_methods",
# 	"filters": "erpnextkta.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "erpnextkta.install.before_install"
# after_install = "erpnextkta.install.after_install"

after_migrate = [
    "erpnextkta.overrides.apply",
    "erpnextkta.kta_calisma_karti.setup.setup",
    "erpnextkta.kta_stock.setup.setup",
    "erpnextkta.qr_scanner.setup.setup",
]

# Uninstallation
# ------------

# before_uninstall = "erpnextkta.uninstall.before_uninstall"
# after_uninstall = "erpnextkta.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "erpnextkta.utils.before_app_install"
# after_app_install = "erpnextkta.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "erpnextkta.utils.before_app_uninstall"
# after_app_uninstall = "erpnextkta.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "erpnextkta.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
    "Material Request": "erpnextkta.overrides.KTAMaterialRequest.KTAMaterialRequest",
    "Purchase Receipt": "erpnextkta.overrides.KTAPurchaseReceipt.KTAPurchaseReceipt",
    "Quality Inspection": "erpnextkta.overrides.KTAQualityInspection.KTAQualityInspection",
    "BOM": "erpnextkta.overrides.KTAbom.KTAbom",
    "Purchase Order": "erpnextkta.overrides.KTAPurchaseOrder.KTAPurchaseOrder",
    "Stock Reconciliation": "erpnextkta.overrides.stock_reconciliation.StockReconciliation",
    "Serial and Batch Bundle": "erpnextkta.overrides.serial_batch_bundle_doc.SerialandBatchBundle",
    "Stock Entry": "erpnextkta.overrides.KTAStockEntry.KTAStockEntry",
    "Delivery Note": "erpnextkta.overrides.delivery_note.KTADeliveryNote",
    "Sales Invoice": "erpnextkta.overrides.sales_invoice.KTASalesInvoice",
    "Job Card": "erpnextkta.overrides.job_card.KTAJobCard",
    "Work Order": "erpnextkta.overrides.work_order.KTAWorkOrder",
    "Item Price": "erpnextkta.overrides.stock.item_price.KTAItemPrice",
    "Item": "erpnextkta.overrides.item.KTAItem",
}
doc_events = {
    "Kalite Kontrol": {
        "on_submit": "erpnextkta.erpnextkta.doctype.calisma_karti.calisma_karti.qc_on_submit"
    },
    "Job Card": {
        "on_update": "erpnextkta.overrides.job_card_status.update_work_order_status",
        "validate": "erpnextkta.kta_calisma_karti.api_impl.job_card_sync.distribute_completed_qty",
        "before_update_after_submit": "erpnextkta.kta_calisma_karti.api_impl.job_card_sync.distribute_completed_qty",
    },
    "Quality Inspection": {
        "on_update": "erpnextkta.kta_calisma_karti.api_impl.qc.sync_qi_to_calisma_karti",
        "on_submit": "erpnextkta.kta_calisma_karti.api_impl.qc.sync_qi_to_calisma_karti",
    },
    "Stock Reconciliation": {
        "on_update": "erpnextkta.kta_stock.realtime.stock_reco_dashboard.on_update",
        "on_cancel": "erpnextkta.kta_stock.realtime.stock_reco_dashboard.on_update",
        "on_trash": "erpnextkta.kta_stock.realtime.stock_reco_dashboard.on_update",
        "validate": "erpnextkta.kta_stock.services.stock_reconciliation_lock.validate_unique_draft_stock_reco_per_set_warehouse",
    },
    "Stock Entry": {
        "validate": "erpnextkta.kta_stock.services.stock_reconciliation_lock.validate_stock_entry_warehouse_lock",
        "on_update": "erpnextkta.kta_calisma_karti.api_impl.hurda.sync_stock_entry_to_calisma_karti",
        "on_trash": "erpnextkta.kta_calisma_karti.api_impl.hurda.on_stock_entry_trash",
        "before_submit": "erpnextkta.kta_stock.quality_inspection_validator.validate_batch_qi_on_transfer",
    },
    "Delivery Note": {
        "before_submit": "erpnextkta.kta_stock.quality_inspection_validator.validate_batch_qi_on_transfer"
    },
    "Calisma Karti": {
        # Hurda sync is now handled in the controller's on_update directly
    },
    "Purchase Invoice": {
        "validate": "erpnextkta.overrides.purchase_invoice.validate_purchase_invoice"
    },
    "Purchase Receipt": {
        "validate": "erpnextkta.overrides.purchase_receipt_rates.update_purchase_receipt_rates"
    },
    "Asset Maintenance Log": {
        "on_update": "erpnextkta.kta_asset_maintenance.events.on_asset_maintenance_log_update"
    },
    "Asset Maintenance": {
        "on_update": "erpnextkta.kta_asset_maintenance.events.on_asset_maintenance_update"
    },
    "Company": {
        "validate": [
            "erpnextkta.overrides.company_wip_validation.validate_wip_consumption_account",
            "erpnextkta.overrides.company_wip_validation.validate_rework_accounts",
        ]
    },
    "Employee": {
        "before_save": "erpnextkta.kta_stock.pda_user_guard.mark_pure_pda_website_user_before_employee_save",
        "on_update": "erpnextkta.kta_stock.pda_user_guard.clear_pure_pda_website_user_flag_after_employee_save",
    },
    "User": {
        "before_validate": "erpnextkta.kta_stock.pda_user_guard.strip_auto_employee_role_for_pure_pda_user",
    },
    "QR Scan Settings": {
        "on_update": "erpnextkta.qr_scanner.doctype.qr_scan_settings.qr_scan_settings.settings_on_update"
    },
}
# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}
# }

# Scheduled Tasks
# ---------------

scheduler_events = {
    # 	"all": [
    # 		"erpnextkta.tasks.all"
    # 	],
    # 	"daily": [
    # 		"erpnextkta.tasks.daily"
    # 	],
    # 	"hourly": [
    # 		"erpnextkta.tasks.hourly"
    # 	],
    "cron": {
        # Vardiya sonları: her gün 00:15 ve 16:15 (Toleranslı kapanma için)
        "15 0,16 * * *": ["erpnextkta.tasks.auto_close_timed_out_cards"],
        # Her gece saat 04:00'da oluşturulmuş ama başlatılmamış kartların temizliği
        "0 4 * * *": ["erpnextkta.tasks.delete_old_unstarted_cards"],
        # Her Pazar gece 01:30'da sadece draft kartları submit et
        "30 1 * * 0": ["erpnextkta.tasks.submit_draft_calisma_kartlari"],
        # Her sabah 08:30'da amirlere günlük hatalı kart raporu gönder
        "30 8 * * *": ["erpnextkta.tasks.send_daily_calisma_karti_error_report"],
    },
    "weekly": ["erpnextkta.tasks.weekly"],
    # 	"monthly": [
    # 		"erpnextkta.tasks.monthly"
    # 	],
}

# Testing
# -------

before_tests = "erpnextkta.tests.test_utils.before_tests"

# Overriding Methods
# ------------------------------
override_whitelisted_methods = {
    "erpnext.stock.doctype.purchase_receipt.purchase_receipt.make_purchase_invoice": "erpnextkta.overrides.make_purchase_invoice.make_purchase_invoice"
}


# App başlatıldığında çalışacak fonksiyonlar
# after_install = "erpnextkta.patches.apply_all_patches"

# Her worker başladığında patch'leri uygula

# Boot session'da patch'leri uygula
# boot_session = "erpnextkta.patches.apply_all_patches"
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
override_doctype_dashboards = {
    "Work Order": "erpnextkta.overrides.work_order_dashboard.get_dashboard_data",
    "Job Card": "erpnextkta.overrides.job_card_dashboard.get_dashboard_data",
    "User": "erpnextkta.overrides.user_dashboard.get_dashboard_data",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

ignore_links_on_delete = ["KTA Stock Label", "KTA Print Log", "QR Scan Lock Log"]

# Request Events
# ----------------
before_request = [
    "erpnextkta.kta_stock.pda_session_guard.enforce_pda_pin_session_isolation"
]
# after_request = ["erpnextkta.utils.after_request"]

update_website_context = "erpnextkta.middlewares.update_website_context"

# Job Events
# ----------
# before_job = ["erpnextkta.utils.before_job"]
# after_job = ["erpnextkta.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"erpnextkta.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Fixtures
# --------------------------------

fixtures = [
    "KTA Olcu Metodu",
    #    "TR Gumruk ve Dis Ticaret Bolge Mudurlukleri",
    #    "TR Gumruk Idareleri",
    #    "Asset Category",
    #    "KTA Ithalat Kisa Malzeme Aciklamalari",
    "Customs Tariff Number",
    {"doctype": "Client Script", "filters": [["name", "like", "KTA%"]]},
    {
        "doctype": "Custom DocPerm",
        "filters": [["parent", "in", ["Asset Maintenance", "Asset Maintenance Log"]]],
    },
    {"doctype": "Role Profile", "filters": [["name", "like", "KTA%"]]},
    {
        "doctype": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "Print Settings-print_batch_no_barcodes",
                    "Print Settings-print_serial_no_barcodes",
                    "Stock Settings-serial_barcode_format",
                    "Stock Settings-barcode_label_format",
                    "Stock Settings-serial_and_batch_barcode_format",
                    "Stock Settings-serial_barcode_labels_per_row",
                    "Stock Settings-barcode_labels_per_row",
                    "Stock Settings-serial_barcode_show_value",
                    "Stock Settings-barcode_show_value",
                    "Stock Settings-serial_barcode_show_item_info",
                    "Stock Settings-barcode_show_item_info",
                    "Stock Settings-serial_barcode_font",
                    "Stock Settings-barcode_font_family",
                    "Stock Settings-serial_barcode_font_size",
                    "Stock Settings-barcode_font_size",
                    "Stock Settings-serial_barcode_value_position",
                    "Stock Settings-barcode_value_position",
                    "Stock Settings-serial_barcode_width",
                    "Stock Settings-barcode_width",
                    "Stock Settings-serial_barcode_height",
                    "Stock Settings-barcode_height",
                    "Stock Settings-serial_barcode_color",
                    "Stock Settings-barcode_color",
                    "Stock Settings-serial_barcode_background",
                    "Stock Settings-barcode_background_color",
                    "Stock Settings-serial_barcode_quiet_zone",
                    "Stock Settings-barcode_quiet_zone",
                    "Buying Settings-custom_use_price_list_currency",
                    "Asset-custom_makine_no",
                    "Asset Maintenance Log-custom_calisma_karti_ref",
                    "Asset Maintenance Log-custom_ariza_nedeni",
                    "Asset Maintenance Log-custom_ariza_aciklamasi",
                    "Asset Maintenance Log-custom_event_id",
                    "Asset Maintenance Task-custom_event_id",
                    "Stock Entry Type-custom_etiket_basilabilir",
                    "Stock Entry Type-custom_etiket_sablonu",
                    "Company-custom_wip_consumption_account",
                    "Company-custom_rework_expense_account",
                    "Company-custom_rework_shortage_account",
                    "Work Order-custom_is_rework",
                    "Work Order-custom_rework_scope",
                    "Work Order-custom_rework_reason",
                    "Work Order-custom_non_conformance",
                    "Work Order-custom_parent_work_order",
                    "Work Order-custom_rework_source_warehouse",
                    "Work Order-custom_rework_source_batch",
                    "Work Order Item-custom_is_rework_base_item",
                    "Work Order Item-custom_source_batch",
                    "Stock Entry-custom_rework_work_order",
                    "Journal Entry Account-custom_work_order",
                    "Employee-custom_pda_pin",
                ],
            ]
        ],
    },
    {
        "doctype": "Property Setter",
        "filters": [
            [
                "name",
                "in",
                [
                    "Asset-main-search_fields",
                    "Asset Maintenance Task-maintenance_status-options",
                    "Asset Maintenance Log-maintenance_status-options",
                    "Asset Maintenance Task-maintenance_type-options",
                    "Purchase Receipt-status-options",
                    "Work Order-skip_transfer-default",
                    "Work Order-naming_series-options",
                ],
            ]
        ],
    },
    {
        "doctype": "Assignment Rule",
        "filters": [
            [
                "name",
                "in",
                [
                    "Material Request for Re-Order",
                    "Material Request for Re-Order (Draft)",
                ],
            ]
        ],
    },
    "Workflow State",
    "Workflow Action Master",
    {
        "doctype": "Workflow",
        "filters": [["name", "in", ["KTA Mal Giris Sureci", "8D Formu Süreci"]]],
    },
]
doctype_js = {
    "Calisma Karti": "erpnextkta/kta_calisma_karti/doctype/calisma_karti/calisma_karti.js",
    "Job Card": "public/js/job_card.js",
    "Stock Reconciliation": "public/js/stock_reconciliation.js",
    "Purchase Receipt": "public/js/purchase_receipt.js",
    "Item": "public/js/item.js",
}
doctype_list_js = {"Purchase Receipt": "public/js/purchase_receipt_list.js"}

extend_boot_session = "erpnextkta.boot.boot_session"

# Session Lifecycle
# -----------------
on_session_creation = "erpnextkta.kta_stock.pda_session_guard.on_session_creation"
on_logout = "erpnextkta.kta_stock.pda_session_guard.on_logout"
