// erpnextkta/public/js/stock_reconciliation_list.js

(function () {
	frappe.listview_settings = frappe.listview_settings || {};
	const existingSettings = frappe.listview_settings["Stock Reconciliation"] || {};
	const existingOnload = existingSettings.onload;
	const existingAddFields = Array.isArray(existingSettings.add_fields)
		? existingSettings.add_fields
		: [];
	const mergedAddFields = Array.from(new Set([...existingAddFields, "set_warehouse"]));

	function escapeHtml(value) {
		return frappe.utils.escape_html(String(value ?? ""));
	}

	function getOrderedCheckedItems(listview) {
		const checked = listview.get_checked_items() || [];
		const checkedByName = new Map();

		checked.forEach((item) => {
			if (item && item.name && !checkedByName.has(item.name)) {
				checkedByName.set(item.name, item);
			}
		});

		const ordered = [];
		const addedNames = new Set();

		(listview.data || []).forEach((row) => {
			if (row && row.name && checkedByName.has(row.name) && !addedNames.has(row.name)) {
				ordered.push(checkedByName.get(row.name));
				addedNames.add(row.name);
			}
		});

		checkedByName.forEach((item, name) => {
			if (!addedNames.has(name)) {
				ordered.push(item);
				addedNames.add(name);
			}
		});

		return ordered;
	}

	function buildSummaryHtml(skippedDocs, failedDocs, skippedNonBatchCount) {
		const parts = [];

		if (skippedNonBatchCount > 0) {
			parts.push(
				`<p>${__("Partisiz olduğu için atlanan satır sayısı: {0}", [skippedNonBatchCount])}</p>`
			);
		}

		if (skippedDocs.length) {
			const items = skippedDocs
				.map(
					(doc) =>
						`<li><strong>${escapeHtml(doc.name)}</strong>: ${escapeHtml(doc.reason || "")}</li>`
				)
				.join("");
			parts.push(`<p><strong>${__("Atlanan Belgeler")}:</strong></p><ul>${items}</ul>`);
		}

		if (failedDocs.length) {
			const items = failedDocs
				.map(
					(doc) =>
						`<li><strong>${escapeHtml(doc.name)}</strong>: ${escapeHtml(doc.error || "")}</li>`
				)
				.join("");
			parts.push(`<p><strong>${__("Hatalı Belgeler")}:</strong></p><ul>${items}</ul>`);
		}

		return parts.join("");
	}

	function handleBulkDraftPrint(listview) {
		const orderedChecked = getOrderedCheckedItems(listview);
		const orderedDraftItems = [];
		const draftNames = [];
		let nonDraftCount = 0;

		orderedChecked.forEach((item) => {
			if (cint(item.docstatus) === 0) {
				orderedDraftItems.push(item);
				draftNames.push(item.name);
			} else {
				nonDraftCount += 1;
			}
		});

		if (draftNames.length === 0) {
			frappe.msgprint(__("Lütfen en az bir Taslak (Draft) sayım belgesi seçin."));
			return;
		}

		const orderPreviewItems = orderedDraftItems
			.slice(0, 5)
			.map((item) =>
				item.set_warehouse ? `${item.set_warehouse} (${item.name})` : item.name
			);
		const orderPreview =
			orderPreviewItems.join(" → ") +
			(orderedDraftItems.length > 5 ? ` ... (+${orderedDraftItems.length - 5})` : "");

		let confirmMsg = __(
			"Seçili {0} taslak sayım belgesi taslakta kaydedilip (LEGACY partiler standart 7+4 koliye çevrilerek, onaylanmadan) tüm etiketleri liste ve satır sırasıyla Zebra yazıcıya gönderilecektir. Devam edilsin mi?",
			[draftNames.length]
		);
		confirmMsg += "\n\n" + __("Baskı sırası: {0}", [orderPreview]);
		if (nonDraftCount > 0) {
			confirmMsg +=
				"\n\n" +
				__("Not: Seçili {0} adet taslak olmayan belge işleme alınmayacaktır.", [
					nonDraftCount,
				]);
		}

		frappe.confirm(confirmMsg, () => {
			frappe.call({
				method: "erpnextkta.kta_stock.services.stock_reconciliation_service.bulk_print_draft_stock_reconciliations",
				type: "POST",
				args: {
					stock_reconciliations: draftNames,
				},
				freeze: true,
				freeze_message: __("Taslak belgeler kaydediliyor ve etiketler kuyruğa alınıyor..."),
				callback: (r) => {
					const res = r.message || {};
					const skippedDocs = Array.isArray(res.skipped_docs) ? res.skipped_docs : [];
					const failedDocs = Array.isArray(res.failed_docs) ? res.failed_docs : [];
					const skippedNonBatchCount = cint(res.skipped_non_batch_count || 0);
					const hasFailures = failedDocs.length > 0;

					frappe.show_alert({
						message: __(
							"Toplu taslak baskı tamamlandı: {0} belge işlendi, {1} etiket kuyruğa alındı.",
							[res.total_docs || 0, res.total_queued || 0]
						),
						indicator: hasFailures ? "orange" : "green",
					});

					if (skippedDocs.length || hasFailures || skippedNonBatchCount > 0) {
						const summaryHtml = buildSummaryHtml(
							skippedDocs,
							failedDocs,
							skippedNonBatchCount
						);
						frappe.msgprint({
							title: __("Toplu Taslak Baskı Özeti"),
							message: summaryHtml,
							indicator: hasFailures ? "orange" : "blue",
						});
					}

					listview.clear_checked_items && listview.clear_checked_items();
					listview.refresh();
				},
			});
		});
	}

	frappe.listview_settings["Stock Reconciliation"] = {
		...existingSettings,
		add_fields: mergedAddFields,
		onload(listview) {
			if (typeof existingOnload === "function") {
				existingOnload.call(this, listview);
			}

			listview.page.add_action_item(__("Taslak Etiketlerini Toplu Bas"), () => {
				handleBulkDraftPrint(listview);
			});
		},
	};
})();
