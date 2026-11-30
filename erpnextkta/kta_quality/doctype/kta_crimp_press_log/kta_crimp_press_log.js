// Copyright (c) 2026, KTA Endüstri Sistemleri and contributors
// For license information, please see license.txt

function load_press_assets(frm) {
	frappe.call({
		method: "erpnextkta.kta_quality.doctype.kta_crimp_press_log.kta_crimp_press_log.get_press_assets",
		callback(r) {
			const options = r.message || [];
			const assetMap = {};
			for (const opt of options) {
				assetMap[opt.value] = opt.asset;
			}
			frm._press_asset_map = assetMap;
			frm._press_assets_loaded = true;
			frm.fields_dict.press_no?.set_data(options);
		},
	});
}

frappe.ui.form.on("KTA Crimp Press Log", {
	setup(frm) {
		frm.set_query("item_code", () => ({
			filters: { item_group: ["descendants of (inclusive)", "ÜRÜNLER"] },
		}));
		frm.set_query("terminal", () => ({
			filters: { item_group: "150-Terminals" },
		}));
		load_press_assets(frm);
	},

	refresh(frm) {
		if (!frm._press_assets_loaded) {
			load_press_assets(frm);
		}
	},

	press_no(frm) {
		frm.set_value("asset", (frm._press_asset_map && frm._press_asset_map[frm.doc.press_no]) || "");
	},
});
