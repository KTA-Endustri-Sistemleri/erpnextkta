frappe.query_reports["Transit ve Antrepo Hammadde Raporu"] = {
	filters: [
		{
			fieldname: "supplier",
			label: __("Supplier"),
			fieldtype: "Link",
			options: "Supplier",
		},
		{
			fieldname: "item_code",
			label: __("Item"),
			fieldtype: "Link",
			options: "Item",
		},
	],
	after_datatable_render: function () {
		const report = frappe.query_report;
		const escape_html = (val) => frappe.utils.escape_html(val == null ? "" : String(val));
		const show_amounts = Array.isArray(report.columns)
			? report.columns.some(
					(c) => c.fieldname === "grand_total" || c.fieldname === "amount"
				)
			: false;

		// Hide standard grid and summary area
		report.$report.find(".datatable, .report-summary, .frappe-datatable").hide();

		let container = report.$report.find("#kta-transit-report-container");
		if (!container.length) {
			report.$report.find("#custom-table-container").remove();
			report.$report.append('<div id="kta-transit-report-container"></div>');
			container = report.$report.find("#kta-transit-report-container");
		}

		// Persistent report state across re-renders
		report.expanded_prs = report.expanded_prs instanceof Set ? report.expanded_prs : new Set();
		report.custom_sort = report.custom_sort || { col: "yukleme_tarihi", order: "desc" };
		if (!show_amounts && report.custom_sort.col === "grand_total") {
			report.custom_sort = { col: "yukleme_tarihi", order: "desc" };
		}
		report.custom_state_filter = report.custom_state_filter || "";
		report.custom_search = report.custom_search || "";

		// Inject single scoped stylesheet into <head>
		const css_text = `
			#kta-transit-report-container {
				--kta-card-bg: var(--card-bg, #ffffff);
				--kta-fg: var(--fg-color, #ffffff);
				--kta-subtle: var(--subtle-fg, #f8fafc);
				--kta-control: var(--control-bg, #f1f5f9);
				--kta-border: var(--border-color, #e2e8f0);
				--kta-text: var(--text-color, #1f2937);
				--kta-muted: var(--text-muted, #6b7280);
				--kta-primary: var(--primary, #2490ef);
				padding: 12px 8px 36px 8px;
				color: var(--kta-text);
				font-size: 13px;
			}

			#kta-transit-report-container .chart-grid {
				display: grid;
				grid-template-columns: 1fr 1fr;
				gap: 16px;
				margin-bottom: 18px;
			}

			#kta-transit-report-container .chart-grid.single-chart {
				grid-template-columns: 1fr;
			}

			#kta-transit-report-container .chart-box {
				background: var(--kta-card-bg);
				border: 1px solid var(--kta-border);
				border-radius: 10px;
				padding: 16px;
				box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
			}

			#qty-chart-container .chart-legend,
			#amount-chart-container .chart-legend {
				display: none !important;
			}

			.kta-chart-legend {
				display: flex;
				flex-wrap: wrap;
				justify-content: center;
				gap: 10px 14px;
				margin-top: -12px;
				padding-bottom: 6px;
			}

			.kta-chart-legend-item {
				display: inline-flex;
				align-items: center;
				gap: 6px;
				font-size: 12px;
				color: var(--kta-muted);
				font-weight: 500;
			}

			.kta-chart-legend-dot {
				width: 10px;
				height: 10px;
				border-radius: 3px;
				flex-shrink: 0;
			}

			.kta-chart-empty {
				min-height: 120px;
				display: flex;
				align-items: center;
				justify-content: center;
				color: var(--kta-muted);
				font-size: 12.5px;
			}

			.kta-transit-surface {
				background: var(--kta-card-bg);
				border: 1px solid var(--kta-border);
				border-radius: 10px;
				box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
				overflow: hidden;
			}

			.kta-transit-toolbar {
				display: flex;
				flex-wrap: wrap;
				align-items: center;
				justify-content: space-between;
				gap: 12px;
				padding: 14px 16px;
				background: var(--kta-subtle);
				border-bottom: 1px solid var(--kta-border);
			}

			.kta-state-pills {
				display: flex;
				flex-wrap: wrap;
				align-items: center;
				gap: 8px;
			}

			.kta-state-pill {
				display: inline-flex;
				align-items: center;
				gap: 7px;
				padding: 6px 11px;
				border-radius: 999px;
				border: 1px solid var(--kta-border);
				background: var(--kta-fg);
				color: var(--kta-text);
				font-size: 12.5px;
				font-weight: 500;
				cursor: pointer;
				transition: all 0.15s ease;
				line-height: 1.2;
			}

			.kta-state-pill:hover {
				border-color: var(--kta-primary);
				background: var(--kta-control);
			}

			.kta-state-pill.active {
				background: var(--kta-primary);
				border-color: var(--kta-primary);
				color: #ffffff;
				font-weight: 600;
			}

			.kta-state-pill.active .kta-pill-count {
				background: rgba(255, 255, 255, 0.22);
				color: #ffffff;
			}

			.kta-pill-count {
				display: inline-flex;
				align-items: center;
				justify-content: center;
				min-width: 20px;
				height: 18px;
				padding: 0 6px;
				border-radius: 999px;
				background: var(--kta-control);
				color: var(--kta-muted);
				font-size: 11px;
				font-weight: 600;
				font-variant-numeric: tabular-nums;
			}

			.kta-toolbar-right {
				display: flex;
				flex-wrap: wrap;
				align-items: center;
				gap: 10px;
				margin-left: auto;
			}

			.kta-search-box {
				position: relative;
				display: flex;
				align-items: center;
				min-width: 260px;
			}

			.kta-transit-search {
				width: 100%;
				height: 32px;
				padding: 6px 28px 6px 11px;
				font-size: 12.5px;
				color: var(--kta-text);
				background: var(--kta-fg);
				border: 1px solid var(--kta-border);
				border-radius: 6px;
				outline: none;
				transition: border-color 0.15s ease, box-shadow 0.15s ease;
			}

			.kta-transit-search:focus {
				border-color: var(--kta-primary);
				box-shadow: 0 0 0 2px rgba(36, 144, 239, 0.18);
			}

			.kta-search-clear {
				position: absolute;
				right: 6px;
				width: 20px;
				height: 20px;
				border: none;
				background: transparent;
				color: var(--kta-muted);
				font-size: 15px;
				line-height: 1;
				cursor: pointer;
				display: none;
				align-items: center;
				justify-content: center;
				border-radius: 4px;
			}

			.kta-search-clear.visible {
				display: inline-flex;
			}

			.kta-search-clear:hover {
				background: var(--kta-control);
				color: var(--kta-text);
			}

			.kta-expand-all-btn {
				height: 32px;
				padding: 0 12px;
				font-size: 12.5px;
				font-weight: 500;
				color: var(--kta-text);
				background: var(--kta-fg);
				border: 1px solid var(--kta-border);
				border-radius: 6px;
				cursor: pointer;
				transition: background-color 0.15s ease, border-color 0.15s ease;
				white-space: nowrap;
			}

			.kta-expand-all-btn:hover {
				background: var(--kta-control);
				border-color: var(--kta-primary);
			}

			.kta-table-scroll {
				width: 100%;
				overflow-x: auto;
			}

			.kta-master-table {
				width: 100%;
				min-width: 1020px;
				border-collapse: collapse;
				font-size: 12.5px;
			}

			.kta-master-table thead th {
				padding: 10px 14px;
				text-align: left;
				font-size: 11.5px;
				font-weight: 600;
				color: var(--kta-muted);
				background: var(--kta-subtle);
				border-bottom: 1px solid var(--kta-border);
				cursor: pointer;
				user-select: none;
				white-space: nowrap;
				transition: background-color 0.15s ease, color 0.15s ease;
			}

			.kta-master-table thead th:hover {
				background: var(--kta-control);
				color: var(--kta-text);
			}

			.kta-master-table thead th.active-sort {
				color: var(--kta-text);
				font-weight: 700;
			}

			.kta-master-table thead th.text-right,
			.kta-master-table tbody td.text-right {
				text-align: right;
			}

			.kta-sort-icon {
				display: inline-block;
				margin-left: 4px;
				font-size: 10px;
				opacity: 0.85;
			}

			.kta-master-row {
				border-bottom: 1px solid var(--kta-border);
				cursor: pointer;
				transition: background-color 0.15s ease;
			}

			.kta-master-row:hover {
				background: var(--kta-subtle);
			}

			.kta-master-row.is-expanded {
				background: var(--kta-subtle);
				border-bottom-color: transparent;
			}

			.kta-master-row td {
				padding: 11px 14px;
				vertical-align: middle;
				color: var(--kta-text);
			}

			.kta-num-cell,
			.kta-date-cell {
				font-variant-numeric: tabular-nums;
				white-space: nowrap;
			}

			.kta-pr-cell {
				display: flex;
				align-items: center;
				gap: 8px;
				white-space: nowrap;
			}

			.kta-chevron {
				display: inline-flex;
				align-items: center;
				justify-content: center;
				width: 18px;
				height: 18px;
				color: var(--kta-muted);
				transition: transform 0.18s ease, color 0.15s ease;
				flex-shrink: 0;
			}

			.kta-master-row.is-expanded .kta-chevron {
				transform: rotate(90deg);
				color: var(--kta-primary);
			}

			.kta-link {
				color: var(--kta-text);
				font-weight: 600;
				text-decoration: none;
				border-bottom: 1px dashed var(--kta-border);
				transition: color 0.15s ease, border-color 0.15s ease;
			}

			.kta-link:hover {
				color: var(--kta-primary);
				border-bottom-color: var(--kta-primary);
				text-decoration: none;
			}

			.kta-supplier-link {
				display: inline-block;
				max-width: 240px;
				overflow: hidden;
				text-overflow: ellipsis;
				white-space: nowrap;
				vertical-align: middle;
				font-weight: 500;
			}

			.kta-item-count-badge {
				display: inline-flex;
				align-items: center;
				padding: 2px 7px;
				border-radius: 999px;
				font-size: 11px;
				font-weight: 600;
				background: var(--kta-control);
				color: var(--kta-muted);
				font-variant-numeric: tabular-nums;
			}

			.kta-dot {
				width: 6px;
				height: 6px;
				border-radius: 50%;
				display: inline-block;
				flex-shrink: 0;
			}

			.kta-dot-all { background: var(--kta-muted); }
			.kta-dot-yolda { background: #2563eb; }
			.kta-dot-antrepoda { background: #d97706; }
			.kta-dot-gumruklemede { background: #4f46e5; }
			.kta-dot-uyusmazlik { background: #dc2626; }

			.kta-status-badge {
				display: inline-flex;
				align-items: center;
				gap: 6px;
				padding: 3px 9px;
				border-radius: 999px;
				font-size: 11.5px;
				font-weight: 600;
				white-space: nowrap;
				border: 1px solid transparent;
			}

			.kta-tone-yolda {
				background: rgba(37, 99, 235, 0.12);
				color: #1d4ed8;
				border-color: rgba(37, 99, 235, 0.25);
			}

			.kta-tone-antrepoda {
				background: rgba(217, 119, 6, 0.12);
				color: #b45309;
				border-color: rgba(217, 119, 6, 0.28);
			}

			.kta-tone-gumruklemede {
				background: rgba(79, 70, 229, 0.12);
				color: #4338ca;
				border-color: rgba(79, 70, 229, 0.25);
			}

			.kta-tone-uyusmazlik {
				background: rgba(220, 38, 38, 0.12);
				color: #b91c1c;
				border-color: rgba(220, 38, 38, 0.28);
			}

			.kta-tone-default {
				background: var(--kta-control);
				color: var(--kta-muted);
				border-color: var(--kta-border);
			}

			.kta-muted-dash {
				color: var(--kta-muted);
				opacity: 0.7;
			}

			.kta-date-overdue {
				color: #dc2626;
				font-weight: 600;
				background: rgba(220, 38, 38, 0.1);
				padding: 2px 6px;
				border-radius: 5px;
				display: inline-block;
			}

			.kta-grand-total {
				font-weight: 700;
				font-variant-numeric: tabular-nums;
				white-space: nowrap;
			}

			.kta-detail-row td {
				padding: 0 14px 14px 14px;
				background: var(--kta-subtle);
				border-bottom: 1px solid var(--kta-border);
			}

			.kta-detail-card {
				background: var(--kta-card-bg);
				border: 1px solid var(--kta-border);
				border-left-width: 4px;
				border-radius: 8px;
				padding: 12px 14px;
				display: flex;
				flex-direction: column;
				gap: 10px;
			}

			.kta-detail-card[data-state-tone="yolda"] { border-left-color: #2563eb; }
			.kta-detail-card[data-state-tone="antrepoda"] { border-left-color: #d97706; }
			.kta-detail-card[data-state-tone="gumruklemede"] { border-left-color: #4f46e5; }
			.kta-detail-card[data-state-tone="uyusmazlik"] { border-left-color: #dc2626; }

			.kta-dispute-banner {
				background: rgba(220, 38, 38, 0.08);
				border: 1px solid rgba(220, 38, 38, 0.28);
				border-radius: 6px;
				padding: 9px 12px;
				color: var(--kta-text);
				font-size: 12.5px;
				line-height: 1.45;
			}

			.kta-dispute-title {
				font-weight: 700;
				color: #dc2626;
				margin-right: 6px;
			}

			.kta-dispute-desc {
				margin-top: 3px;
				color: var(--kta-muted);
			}

			.kta-meta-strip {
				display: flex;
				flex-wrap: wrap;
				gap: 8px;
			}

			.kta-meta-chip {
				display: inline-flex;
				align-items: center;
				gap: 6px;
				padding: 4px 10px;
				border-radius: 6px;
				background: var(--kta-subtle);
				border: 1px solid var(--kta-border);
				font-size: 12px;
			}

			.kta-meta-label {
				color: var(--kta-muted);
				font-weight: 500;
			}

			.kta-meta-value {
				color: var(--kta-text);
				font-weight: 600;
			}

			.kta-items-table {
				width: 100%;
				border-collapse: collapse;
				font-size: 12.5px;
			}

			.kta-items-table th {
				padding: 7px 10px;
				text-align: left;
				font-size: 11px;
				font-weight: 600;
				color: var(--kta-muted);
				background: var(--kta-subtle);
				border-bottom: 1px solid var(--kta-border);
			}

			.kta-items-table th.text-right,
			.kta-items-table td.text-right {
				text-align: right;
			}

			.kta-items-table td {
				padding: 7px 10px;
				border-bottom: 1px solid var(--kta-border);
				color: var(--kta-text);
				vertical-align: middle;
			}

			.kta-items-table tbody tr:last-child td {
				border-bottom: none;
			}

			.kta-items-table tbody tr.kta-item-match {
				background: rgba(36, 144, 239, 0.11);
			}

			.kta-uom-badge {
				display: inline-block;
				margin-left: 5px;
				padding: 1px 6px;
				border-radius: 4px;
				font-size: 11px;
				font-weight: 500;
				background: var(--kta-control);
				color: var(--kta-muted);
			}

			.kta-empty-state {
				padding: 36px 16px;
				text-align: center;
				color: var(--kta-muted);
				font-size: 13px;
			}

			@media (max-width: 768px) {
				#kta-transit-report-container .chart-grid {
					grid-template-columns: 1fr;
				}

				.kta-transit-toolbar {
					flex-direction: column;
					align-items: stretch;
				}

				.kta-toolbar-right {
					margin-left: 0;
					width: 100%;
				}

				.kta-search-box {
					flex: 1 1 auto;
					min-width: 0;
				}
			}
		`;

		let $style = $("#kta-transit-report-styles");
		if (!$style.length) {
			$style = $('<style id="kta-transit-report-styles"></style>').appendTo("head");
		}
		$style.text(css_text);

		// Helper utilities
		const STATE_META = {
			Yolda: {
				tone: "yolda",
				dotClass: "kta-dot-yolda",
				badgeClass: "kta-tone-yolda",
				label: () => __("Yolda"),
			},
			Antrepoda: {
				tone: "antrepoda",
				dotClass: "kta-dot-antrepoda",
				badgeClass: "kta-tone-antrepoda",
				label: () => __("Antrepoda"),
			},
			Gümrüklemede: {
				tone: "gumruklemede",
				dotClass: "kta-dot-gumruklemede",
				badgeClass: "kta-tone-gumruklemede",
				label: () => __("Gümrüklemede"),
			},
			"Mal Kabul Uyuşmazlığı": {
				tone: "uyusmazlik",
				dotClass: "kta-dot-uyusmazlik",
				badgeClass: "kta-tone-uyusmazlik",
				label: () => __("Mal Kabul Uyuşmazlığı"),
			},
		};

		const CANONICAL_STATES = [
			"Yolda",
			"Antrepoda",
			"Gümrüklemede",
			"Mal Kabul Uyuşmazlığı",
		];

		function get_state_meta(raw_state) {
			return (
				STATE_META[raw_state] || {
					tone: "default",
					dotClass: "kta-dot-all",
					badgeClass: "kta-tone-default",
					label: () => raw_state || "—",
				}
			);
		}

		function format_date_cell(val) {
			if (!val) {
				return '<span class="kta-muted-dash">—</span>';
			}
			const formatted =
				frappe.datetime && typeof frappe.datetime.str_to_user === "function"
					? frappe.datetime.str_to_user(val)
					: val;
			return escape_html(formatted);
		}

		function format_qty_val(val) {
			const num = parseFloat(val) || 0;
			return escape_html(
				new Intl.NumberFormat("tr-TR", {
					minimumFractionDigits: 0,
					maximumFractionDigits: 4,
				}).format(num)
			);
		}

		function format_currency_val(val, currency) {
			const num = parseFloat(val) || 0;
			const formatted_num = new Intl.NumberFormat("tr-TR", {
				minimumFractionDigits: 2,
				maximumFractionDigits: 4,
			}).format(num);

			let sym = currency || "";
			if (typeof frappe.format === "function") {
				const raw_html = frappe.format(
					num,
					{ fieldtype: "Currency", options: "currency" },
					{ no_icon: true },
					{ currency: currency }
				);
				const plain = $("<span>").html(raw_html).text();
				const extracted = plain.replace(/[\d.,\s-]/g, "").trim();
				if (extracted) {
					sym = extracted;
				}
			}
			return escape_html(sym ? `${formatted_num} ${sym}` : formatted_num);
		}

		function get_top_item_filter() {
			if (typeof report.get_filter_value === "function") {
				return (report.get_filter_value("item_code") || "").toString().trim();
			}
			return "";
		}

		// Group flat item rows into Purchase Receipt master groups
		const raw_rows = Array.isArray(report.data) ? report.data : [];
		const group_map = new Map();

		raw_rows.forEach((row) => {
			if (
				!row ||
				!row.purchase_receipt ||
				row.purchase_receipt === "Total" ||
				row.item_code === "Total" ||
				row.stock_entry === "Total"
			) {
				return;
			}

			let group = group_map.get(row.purchase_receipt);
			if (!group) {
				group = {
					purchase_receipt: row.purchase_receipt,
					workflow_state: row.workflow_state || "",
					workflow_state_raw: row.workflow_state_raw || row.workflow_state || "",
					supplier: row.supplier || "",
					supplier_name: row.supplier_name || "",
					yukleme_tarihi: row.yukleme_tarihi || "",
					tahmini_varis_tarihi: row.tahmini_varis_tarihi || "",
					gumruge_gelis_tarihi: row.gumruge_gelis_tarihi || "",
					custom_gumruk_islem_baslama_tarihi:
						row.custom_gumruk_islem_baslama_tarihi || "",
					grand_total: parseFloat(row.grand_total) || 0,
					currency: row.currency || "",
					custom_uyusmazlik_nedeni: row.custom_uyusmazlik_nedeni || "",
					custom_uyusmazlik_aciklamasi: row.custom_uyusmazlik_aciklamasi || "",
					antrepo_beyanname_no: row.antrepo_beyanname_no || "",
					gumruk_beyannamesi_no: row.gumruk_beyannamesi_no || "",
					custom_gumruk_mudurlugu: row.custom_gumruk_mudurlugu || "",
					konsimento_no: row.konsimento_no || "",
					arac_no: row.arac_no || "",
					items: [],
					item_count: 0,
				};
				group_map.set(row.purchase_receipt, group);
			}

			group.items.push({
				item_code: row.item_code || "",
				item_name: row.item_name || "",
				qty: parseFloat(row.qty) || 0,
				uom: row.uom || "",
				rate: parseFloat(row.rate) || 0,
				amount: parseFloat(row.amount) || 0,
				currency: row.currency || group.currency,
				supplier_name: row.supplier_name || group.supplier_name,
				purchase_receipt: row.purchase_receipt,
			});
			group.item_count = group.items.length;
		});

		const all_groups = Array.from(group_map.values());

		function group_matches_search(group, term) {
			if (!term) return true;
			const pr_fields = [
				group.purchase_receipt,
				group.supplier,
				group.supplier_name,
				group.antrepo_beyanname_no,
				group.gumruk_beyannamesi_no,
				group.konsimento_no,
				group.arac_no,
			];
			const pr_match = pr_fields.some(
				(val) => val && val.toString().toLowerCase().includes(term)
			);
			if (pr_match) return true;

			return group.items.some(
				(item) =>
					(item.item_code && item.item_code.toLowerCase().includes(term)) ||
					(item.item_name && item.item_name.toLowerCase().includes(term))
			);
		}

		function item_matches_criteria(item, search_term, top_item_filter) {
			if (
				top_item_filter &&
				(item.item_code || "").toLowerCase() === top_item_filter.toLowerCase()
			) {
				return true;
			}
			if (search_term) {
				return (
					(item.item_code || "").toLowerCase().includes(search_term) ||
					(item.item_name || "").toLowerCase().includes(search_term)
				);
			}
			return false;
		}

		function apply_auto_expand(groups) {
			const search_term = (report.custom_search || "").toString().trim().toLowerCase();
			const top_item_filter = get_top_item_filter();
			if (!search_term && !top_item_filter) return;

			groups.forEach((group) => {
				const has_item_match = group.items.some((item) =>
					item_matches_criteria(item, search_term, top_item_filter)
				);
				if (has_item_match) {
					report.expanded_prs.add(group.purchase_receipt);
				}
			});
		}

		const DATE_SORT_COLS = new Set([
			"yukleme_tarihi",
			"tahmini_varis_tarihi",
			"gumruge_gelis_tarihi",
			"custom_gumruk_islem_baslama_tarihi",
		]);

		function sort_groups(groups, col, order) {
			const dir = order === "asc" ? 1 : -1;
			return [...groups].sort((a, b) => {
				if (col === "grand_total") {
					const numA = parseFloat(a.grand_total) || 0;
					const numB = parseFloat(b.grand_total) || 0;
					return (numA - numB) * dir;
				}
				if (DATE_SORT_COLS.has(col)) {
					const tsA = a[col] ? new Date(a[col]).getTime() : 0;
					const tsB = b[col] ? new Date(b[col]).getTime() : 0;
					return (tsA - tsB) * dir;
				}
				let strA = "";
				let strB = "";
				if (col === "supplier") {
					strA = (a.supplier_name || a.supplier || "").toLowerCase();
					strB = (b.supplier_name || b.supplier || "").toLowerCase();
				} else if (col === "workflow_state") {
					strA = (a.workflow_state || a.workflow_state_raw || "").toLowerCase();
					strB = (b.workflow_state || b.workflow_state_raw || "").toLowerCase();
				} else {
					strA = (a[col] || "").toString().toLowerCase();
					strB = (b[col] || "").toString().toLowerCase();
				}
				if (strA < strB) return -1 * dir;
				if (strA > strB) return 1 * dir;
				return 0;
			});
		}

		// Render skeleton shell once per after_datatable_render
		const TABLE_COLUMNS = [
			{ fieldname: "purchase_receipt", label: __("İrsaliye"), align: "left" },
			{ fieldname: "workflow_state", label: __("Durum"), align: "left" },
			{ fieldname: "supplier", label: __("Tedarikçi"), align: "left" },
			{ fieldname: "yukleme_tarihi", label: __("Yükleme"), align: "left" },
			{ fieldname: "tahmini_varis_tarihi", label: __("Tahmini Varış"), align: "left" },
			{ fieldname: "gumruge_gelis_tarihi", label: __("Gümrüğe Geliş"), align: "left" },
			{
				fieldname: "custom_gumruk_islem_baslama_tarihi",
				label: __("Gümrükleme Başlangıç"),
				align: "left",
			},
		];
		if (show_amounts) {
			TABLE_COLUMNS.push({
				fieldname: "grand_total",
				label: __("Genel Toplam"),
				align: "right",
			});
		}
		const col_count = TABLE_COLUMNS.length;

		const thead_cells = TABLE_COLUMNS.map((c) => {
			const cls = c.align === "right" ? ' class="text-right"' : "";
			return `<th data-sort="${escape_html(c.fieldname)}"${cls}>${escape_html(c.label)}<span class="kta-sort-icon"></span></th>`;
		}).join("");

		const charts_html = show_amounts
			? `<div class="chart-grid">
				<div id="qty-chart-container" class="chart-box"></div>
				<div id="amount-chart-container" class="chart-box"></div>
			</div>`
			: `<div class="chart-grid single-chart">
				<div id="qty-chart-container" class="chart-box"></div>
			</div>`;

		container.html(`
			${charts_html}
			<div class="kta-transit-surface">
				<div class="kta-transit-toolbar">
					<div class="kta-state-pills" id="kta-state-pills"></div>
					<div class="kta-toolbar-right">
						<div class="kta-search-box">
							<input
								type="text"
								class="kta-transit-search"
								id="kta-transit-search"
								placeholder="${escape_html(__("İrsaliye, tedarikçi veya ürün ara..."))}"
								value="${escape_html(report.custom_search)}"
							/>
							<button
								type="button"
								class="kta-search-clear${report.custom_search ? " visible" : ""}"
								id="kta-search-clear"
								title="${escape_html(__("Temizle"))}"
								aria-label="${escape_html(__("Temizle"))}"
							>×</button>
						</div>
						<button type="button" class="kta-expand-all-btn" id="kta-expand-all-btn"></button>
					</div>
				</div>
				<div class="kta-table-scroll">
					<table class="kta-master-table">
						<thead>
							<tr>${thead_cells}</tr>
						</thead>
						<tbody id="kta-master-tbody"></tbody>
					</table>
				</div>
			</div>
		`);

		function render_charts(visible_groups) {
			const qty_container = container.find("#qty-chart-container")[0];
			if (!qty_container) return;
			const amount_container = show_amounts
				? container.find("#amount-chart-container")[0]
				: null;

			const qty_totals = {};
			const amount_totals = {};

			visible_groups.forEach((group) => {
				group.items.forEach((item) => {
					const supplier_label =
						item.supplier_name ||
						group.supplier_name ||
						group.supplier ||
						__("Tanımsız Tedarikçi");
					const qty = parseFloat(item.qty) || 0;
					qty_totals[supplier_label] = (qty_totals[supplier_label] || 0) + qty;
					if (show_amounts && amount_container) {
						const amount = parseFloat(item.amount) || 0;
						amount_totals[supplier_label] =
							(amount_totals[supplier_label] || 0) + amount;
					}
				});
			});

			function short_format(num) {
				if (num >= 1000000) return (num / 1000000).toFixed(1) + "M";
				if (num >= 1000) return (num / 1000).toFixed(1) + "K";
				return num.toString();
			}

			const colors = [
				"#2563eb",
				"#10b981",
				"#f59e0b",
				"#ef4444",
				"#8b5cf6",
				"#ec4899",
				"#f97316",
				"#14b8a6",
			];

			function build_donut(container_div, totals_data, title) {
				container_div.innerHTML = "";
				const raw_labels = Object.keys(totals_data);
				const values = Object.values(totals_data).map((v) => Number(v.toFixed(2)));

				if (values.length === 0 || values.every((v) => v === 0)) {
					container_div.innerHTML = `<div class="kta-chart-empty">${escape_html(__("Gösterilecek veri yok"))}</div>`;
					return;
				}

				new frappe.Chart(container_div, {
					title: title,
					data: { labels: raw_labels, datasets: [{ values: values }] },
					type: "donut",
					height: 260,
					colors: colors,
					tooltipOptions: {
						formatTooltipX: (d) => (d + "").toUpperCase(),
						formatTooltipY: (d) =>
							typeof format_number === "function" ? format_number(d) : d,
					},
				});

				let legend_html = '<div class="kta-chart-legend">';
				raw_labels.forEach((label, idx) => {
					const color = colors[idx % colors.length];
					const val_str = short_format(Math.round(totals_data[label]));
					legend_html += `
						<div class="kta-chart-legend-item">
							<span class="kta-chart-legend-dot" style="background-color: ${color};"></span>
							<span>${escape_html(label)} (${escape_html(val_str)})</span>
						</div>`;
				});
				legend_html += "</div>";
				$(container_div).append(legend_html);
			}

			build_donut(qty_container, qty_totals, __("Tedarikçiye Göre Miktar (Adet)"));
			if (show_amounts && amount_container) {
				build_donut(amount_container, amount_totals, __("Tedarikçiye Göre Tutar Hacmi"));
			}
		}

		function render_pills(search_filtered_groups) {
			const counts = { "": search_filtered_groups.length };
			CANONICAL_STATES.forEach((st) => {
				counts[st] = 0;
			});
			search_filtered_groups.forEach((g) => {
				if (Object.prototype.hasOwnProperty.call(counts, g.workflow_state_raw)) {
					counts[g.workflow_state_raw] += 1;
				}
			});

			let pills_html = `
				<button type="button" class="kta-state-pill${report.custom_state_filter === "" ? " active" : ""}" data-state="">
					<span class="kta-dot kta-dot-all"></span>
					<span>${escape_html(__("Tümü"))}</span>
					<span class="kta-pill-count">${counts[""]}</span>
				</button>`;

			CANONICAL_STATES.forEach((state_key) => {
				const meta = get_state_meta(state_key);
				const is_active = report.custom_state_filter === state_key;
				pills_html += `
					<button type="button" class="kta-state-pill${is_active ? " active" : ""}" data-state="${escape_html(state_key)}">
						<span class="kta-dot ${meta.dotClass}"></span>
						<span>${escape_html(meta.label())}</span>
						<span class="kta-pill-count">${counts[state_key]}</span>
					</button>`;
			});

			container.find("#kta-state-pills").html(pills_html);
		}

		function build_detail_card_html(group, search_term, top_item_filter) {
			const meta = get_state_meta(group.workflow_state_raw);

			// a) Dispute warning banner
			let dispute_html = "";
			if (group.workflow_state_raw === "Mal Kabul Uyuşmazlığı") {
				const reason = group.custom_uyusmazlik_nedeni
					? escape_html(group.custom_uyusmazlik_nedeni)
					: '<span class="kta-muted-dash">—</span>';
				const desc_html = group.custom_uyusmazlik_aciklamasi
					? `<div class="kta-dispute-desc">${escape_html(group.custom_uyusmazlik_aciklamasi)}</div>`
					: "";
				dispute_html = `
					<div class="kta-dispute-banner">
						<div>
							<span class="kta-dispute-title">${escape_html(__("Uyuşmazlık Nedeni"))}:</span>
							<span>${reason}</span>
						</div>
						${desc_html}
					</div>`;
			}

			// b) Logistics / customs meta strip
			const meta_items = [
				{
					val: group.antrepo_beyanname_no,
					label: __("Antrepo Beyanname No"),
					route: "kta-antrepo-beyanname-no",
				},
				{
					val: group.gumruk_beyannamesi_no,
					label: __("Gümrük Beyanname No"),
					route: "kta-gumruk-beyanname-no",
				},
				{
					val: group.custom_gumruk_mudurlugu,
					label: __("Gümrük Müdürlüğü"),
					route: "tr-gumruk-idareleri",
				},
				{
					val: group.konsimento_no,
					label: __("Konşimento No"),
					route: null,
				},
				{
					val: group.arac_no,
					label: __("Araç No"),
					route: null,
				},
			].filter((m) => m.val);

			let meta_strip_html = "";
			if (meta_items.length > 0) {
				const chips = meta_items
					.map((m) => {
						const val_html = m.route
							? `<a href="/app/${m.route}/${encodeURIComponent(m.val)}" class="kta-link">${escape_html(m.val)}</a>`
							: `<span class="kta-meta-value">${escape_html(m.val)}</span>`;
						return `
							<div class="kta-meta-chip">
								<span class="kta-meta-label">${escape_html(m.label)}:</span>
								${val_html}
							</div>`;
					})
					.join("");
				meta_strip_html = `<div class="kta-meta-strip">${chips}</div>`;
			}

			// c) Child items table
			const item_rows_html = group.items
				.map((item, idx) => {
					const is_match = item_matches_criteria(item, search_term, top_item_filter);
					const row_cls = is_match ? ' class="kta-item-match"' : "";
					const item_code_link = item.item_code
						? `<a href="/app/item/${encodeURIComponent(item.item_code)}" class="kta-link">${escape_html(item.item_code)}</a>`
						: '<span class="kta-muted-dash">—</span>';
					const uom_html = item.uom
						? `<span class="kta-uom-badge">${escape_html(item.uom)}</span>`
						: "";
					const row_currency = item.currency || group.currency;
					const price_cells_html = show_amounts
						? `<td class="text-right kta-num-cell">${format_currency_val(item.rate, row_currency)}</td>
							<td class="text-right kta-num-cell"><strong>${format_currency_val(item.amount, row_currency)}</strong></td>`
						: "";
					return `
						<tr${row_cls}>
							<td class="kta-num-cell">${idx + 1}</td>
							<td>${item_code_link}</td>
							<td>${item.item_name ? escape_html(item.item_name) : '<span class="kta-muted-dash">—</span>'}</td>
							<td class="text-right kta-num-cell">${format_qty_val(item.qty)}${uom_html}</td>
							${price_cells_html}
						</tr>`;
				})
				.join("");

			const price_headers_html = show_amounts
				? `<th class="text-right">${escape_html(__("Birim Fiyat"))}</th>
								<th class="text-right">${escape_html(__("Tutar"))}</th>`
				: "";

			return `
				<div class="kta-detail-card" data-state-tone="${escape_html(meta.tone)}">
					${dispute_html}
					${meta_strip_html}
					<table class="kta-items-table">
						<thead>
							<tr>
								<th>#</th>
								<th>${escape_html(__("Ürün Kodu"))}</th>
								<th>${escape_html(__("Ürün Adı"))}</th>
								<th class="text-right">${escape_html(__("Miktar"))}</th>
								${price_headers_html}
							</tr>
						</thead>
						<tbody>${item_rows_html}</tbody>
					</table>
				</div>`;
		}

		function get_visible_groups() {
			const search_term = (report.custom_search || "").toString().trim().toLowerCase();
			const search_filtered = all_groups.filter((g) => group_matches_search(g, search_term));
			const state_filtered = report.custom_state_filter
				? search_filtered.filter((g) => g.workflow_state_raw === report.custom_state_filter)
				: search_filtered;
			const sorted = sort_groups(
				state_filtered,
				report.custom_sort.col,
				report.custom_sort.order
			);
			return { search_filtered, visible_groups: sorted, search_term };
		}

		function render_all() {
			const { search_filtered, visible_groups, search_term } = get_visible_groups();
			const top_item_filter = get_top_item_filter();
			const today =
				frappe.datetime && typeof frappe.datetime.get_today === "function"
					? frappe.datetime.get_today()
					: "";

			render_pills(search_filtered);

			// Update expand/collapse all button label
			const all_visible_expanded =
				visible_groups.length > 0 &&
				visible_groups.every((g) => report.expanded_prs.has(g.purchase_receipt));
			container
				.find("#kta-expand-all-btn")
				.text(all_visible_expanded ? __("Tümünü Kapat") : __("Tümünü Aç"))
				.prop("disabled", visible_groups.length === 0);

			// Update sort indicators
			container.find(".kta-master-table thead th[data-sort]").each(function () {
				const $th = $(this);
				const col = $th.attr("data-sort");
				if (col === report.custom_sort.col) {
					$th.addClass("active-sort");
					$th.find(".kta-sort-icon").text(report.custom_sort.order === "asc" ? "▲" : "▼");
				} else {
					$th.removeClass("active-sort");
					$th.find(".kta-sort-icon").text("");
				}
			});

			const $tbody = container.find("#kta-master-tbody");
			if (visible_groups.length === 0) {
				$tbody.html(
					`<tr><td colspan="${col_count}"><div class="kta-empty-state">${escape_html(__("Gösterilecek kayıt bulunamadı"))}</div></td></tr>`
				);
				render_charts([]);
				return;
			}

			const chevron_svg = `
				<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true">
					<path d="M6 3.5L10.5 8L6 12.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
				</svg>`;

			let tbody_html = "";
			visible_groups.forEach((group) => {
				const is_expanded = report.expanded_prs.has(group.purchase_receipt);
				const state_meta = get_state_meta(group.workflow_state_raw);
				const display_state = group.workflow_state || state_meta.label();
				const supplier_display = group.supplier_name || group.supplier || "—";
				const supplier_html = group.supplier
					? `<a href="/app/supplier/${encodeURIComponent(group.supplier)}" class="kta-link kta-supplier-link" title="${escape_html(supplier_display)}">${escape_html(supplier_display)}</a>`
					: `<span class="kta-muted-dash">—</span>`;

				const is_eta_overdue = Boolean(
					group.workflow_state_raw === "Yolda" &&
						group.tahmini_varis_tarihi &&
						today &&
						String(group.tahmini_varis_tarihi).slice(0, 10) < today
				);
				const eta_inner = format_date_cell(group.tahmini_varis_tarihi);
				const eta_html = is_eta_overdue
					? `<span class="kta-date-overdue" title="${escape_html(__("Tahmini varış tarihi geçti"))}">${eta_inner}</span>`
					: eta_inner;

				const grand_total_cell_html = show_amounts
					? `<td class="text-right kta-grand-total">${format_currency_val(group.grand_total, group.currency)}</td>`
					: "";

				tbody_html += `
					<tr class="kta-master-row${is_expanded ? " is-expanded" : ""}" data-pr="${escape_html(group.purchase_receipt)}">
						<td>
							<div class="kta-pr-cell">
								<span class="kta-chevron">${chevron_svg}</span>
								<a href="/app/purchase-receipt/${encodeURIComponent(group.purchase_receipt)}" class="kta-link">${escape_html(group.purchase_receipt)}</a>
								<span class="kta-item-count-badge">${group.item_count} ${escape_html(__("kalem"))}</span>
							</div>
						</td>
						<td>
							<span class="kta-status-badge ${state_meta.badgeClass}">
								<span class="kta-dot ${state_meta.dotClass}"></span>
								<span>${escape_html(display_state)}</span>
							</span>
						</td>
						<td>${supplier_html}</td>
						<td class="kta-date-cell">${format_date_cell(group.yukleme_tarihi)}</td>
						<td class="kta-date-cell">${eta_html}</td>
						<td class="kta-date-cell">${format_date_cell(group.gumruge_gelis_tarihi)}</td>
						<td class="kta-date-cell">${format_date_cell(group.custom_gumruk_islem_baslama_tarihi)}</td>
						${grand_total_cell_html}
					</tr>`;

				if (is_expanded) {
					tbody_html += `
						<tr class="kta-detail-row" data-detail-for="${escape_html(group.purchase_receipt)}">
							<td colspan="${col_count}">${build_detail_card_html(group, search_term, top_item_filter)}</td>
						</tr>`;
				}
			});

			$tbody.html(tbody_html);
			render_charts(visible_groups);
		}

		// Clear previous namespaced listeners on container and bind cleanly
		container.off(".ktaTransit");

		container.on("click.ktaTransit", ".kta-state-pill", function () {
			report.custom_state_filter = $(this).attr("data-state") || "";
			render_all();
		});

		container.on("input.ktaTransit", "#kta-transit-search", function () {
			const val = $(this).val() || "";
			report.custom_search = val;
			container.find("#kta-search-clear").toggleClass("visible", val.length > 0);
			apply_auto_expand(all_groups);
			render_all();
		});

		container.on("click.ktaTransit", "#kta-search-clear", function () {
			report.custom_search = "";
			container.find("#kta-transit-search").val("").focus();
			$(this).removeClass("visible");
			render_all();
		});

		container.on("click.ktaTransit", "#kta-expand-all-btn", function () {
			const { visible_groups } = get_visible_groups();
			if (visible_groups.length === 0) return;

			const all_expanded = visible_groups.every((g) =>
				report.expanded_prs.has(g.purchase_receipt)
			);
			if (all_expanded) {
				visible_groups.forEach((g) => report.expanded_prs.delete(g.purchase_receipt));
			} else {
				visible_groups.forEach((g) => report.expanded_prs.add(g.purchase_receipt));
			}
			render_all();
		});

		container.on("click.ktaTransit", ".kta-master-table thead th[data-sort]", function () {
			const col = $(this).attr("data-sort");
			if (!col) return;
			if (report.custom_sort.col === col) {
				report.custom_sort.order = report.custom_sort.order === "asc" ? "desc" : "asc";
			} else {
				report.custom_sort.col = col;
				report.custom_sort.order = DATE_SORT_COLS.has(col) || col === "grand_total" ? "desc" : "asc";
			}
			render_all();
		});

		container.on("click.ktaTransit", ".kta-master-row a", function (e) {
			e.stopPropagation();
		});

		container.on("click.ktaTransit", ".kta-master-row", function () {
			const pr_name = $(this).attr("data-pr");
			if (!pr_name) return;
			if (report.expanded_prs.has(pr_name)) {
				report.expanded_prs.delete(pr_name);
			} else {
				report.expanded_prs.add(pr_name);
			}
			render_all();
		});

		// Initial smart auto-expand & render
		apply_auto_expand(all_groups);
		render_all();
	},
};
