frappe.provide("frappe.ui.form");

frappe.ui.form.KTACrimpPressLogQuickEntryForm = class KTACrimpPressLogQuickEntryForm extends (
	frappe.ui.form.QuickEntryForm
) {
	render_dialog() {
		super.render_dialog();
		const press_field = this.dialog.get_field("press_no");
		if (!press_field) {
			return;
		}
		frappe.call({
			method: "erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log.get_press_assets",
			callback: ({ message }) => {
				if (Array.isArray(message)) {
					press_field.set_data(message);
				}
			},
		});
	}
};
