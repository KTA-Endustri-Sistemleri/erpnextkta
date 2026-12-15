import { exportRowsToCsv, formatCsvToday } from "./csvExport";
import type { WipValuationFlatRow, WipValuationTreeRow } from "../types";

export const MANUFACTURING_HUB_ROLES = [
  "System Manager",
  "Manufacturing Manager",
  "Manufacturing User",
] as const;

export const WIP_VALUATION_ROLES = [
  "System Manager",
  "Manufacturing Manager",
  "Accounts Manager",
  "Accounts User",
] as const;

export const TERMINAL_WO_STATUSES = new Set([
  "Stopped",
  "Closed",
  "Completed",
  "Cancelled",
]);

const currencyFormatter = new Intl.NumberFormat("tr-TR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const unitRateFormatter = new Intl.NumberFormat("tr-TR", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 4,
});

const qtyFormatter = new Intl.NumberFormat("tr-TR", {
  maximumFractionDigits: 6,
});

export function userHasAnyRole(roles?: readonly string[]): boolean {
  if (!roles || roles.length === 0) return true;
  const f = (window as any).frappe;
  if (f?.session?.user === "Administrator") return true;
  if (typeof f?.user?.has_role === "function") {
    if (roles.some((r) => Boolean(f.user.has_role(r)))) return true;
  }
  const userRoles: unknown = f?.user_roles ?? f?.boot?.user?.roles;
  if (Array.isArray(userRoles)) {
    return roles.some((r) => userRoles.includes(r));
  }
  return false;
}

export function canAccessManufacturingHub(): boolean {
  return userHasAnyRole(MANUFACTURING_HUB_ROLES);
}

function isBlankNumeric(val: number | null | undefined): val is null | undefined {
  if (val === null || val === undefined) return true;
  if (typeof (val as unknown) === "string" && String(val).trim() === "") return true;
  return Number.isNaN(Number(val));
}

export function formatWipCurrency(
  val: number | null | undefined,
  currency = "TRY"
): string {
  if (isBlankNumeric(val)) return "";
  const num = Object.is(Number(val), -0) ? 0 : Number(val);
  return `${currencyFormatter.format(num)} ${currency}`;
}

export function formatWipUnitRate(
  val: number | null | undefined,
  currency = "TRY"
): string {
  if (isBlankNumeric(val)) return "";
  const num = Object.is(Number(val), -0) ? 0 : Number(val);
  return `${unitRateFormatter.format(num)} ${currency}`;
}

export function formatWipQty(val: number | null | undefined): string {
  if (isBlankNumeric(val)) return "";
  const num = Object.is(Number(val), -0) ? 0 : Number(val);
  if (num === 0) return "0";
  return qtyFormatter.format(num);
}

export function isTreeRowTerminalOpenWip(row: WipValuationTreeRow): boolean {
  return (
    (row.indent ?? 0) === 0 &&
    Boolean(row.wo_status && TERMINAL_WO_STATUSES.has(row.wo_status)) &&
    Math.abs(Number(row.wip_balance) || 0) > 0.01
  );
}

export function isFlatRowTerminalOpenWip(row: WipValuationFlatRow): boolean {
  return (
    Boolean(row.wo_status && TERMINAL_WO_STATUSES.has(row.wo_status)) &&
    Math.abs(Number(row.wo_wip_balance) || 0) > 0.01
  );
}

export function getTreeParentNodes(rows: WipValuationTreeRow[]): Set<string> {
  const parents = new Set<string>();
  for (const row of rows) {
    if (row.parent_node) {
      parents.add(row.parent_node);
    }
  }
  return parents;
}

export function getVisibleTreeRows(
  rows: WipValuationTreeRow[],
  expandedNodes: Record<string, boolean>,
  showBreakdown: boolean
): WipValuationTreeRow[] {
  if (!showBreakdown) {
    return rows.filter((r) => (r.indent ?? 0) === 0);
  }
  const nodeMap = new Map<string, WipValuationTreeRow>();
  for (const row of rows) {
    if (row.tree_node) {
      nodeMap.set(row.tree_node, row);
    }
  }
  return rows.filter((row) => {
    const indent = row.indent ?? 0;
    if (indent === 0) return true;
    if (indent === 1) {
      return Boolean(row.parent_node && expandedNodes[row.parent_node]);
    }
    if (indent === 2) {
      if (!row.parent_node || !expandedNodes[row.parent_node]) return false;
      const l1Parent = nodeMap.get(row.parent_node);
      return Boolean(
        l1Parent && l1Parent.parent_node && expandedNodes[l1Parent.parent_node]
      );
    }
    return false;
  });
}

function csvCellNum(val: number | null | undefined): number | string {
  return isBlankNumeric(val) ? "" : Number(val);
}

export function exportWipTreeToCsv(
  rows: WipValuationTreeRow[],
  totalRow: WipValuationTreeRow | null | undefined,
  __: (...args: any[]) => string
): void {
  const allRows = totalRow ? [...rows, totalRow] : rows;
  if (!allRows.length) return;

  const headers = [
    __("Work Order / Operation / Material"),
    __("Item / Material"),
    __("Item Name"),
    __("Work Order Status"),
    __("Is Rework"),
    __("Rework Scope"),
    __("Rework Reason"),
    __("Parent Work Order"),
    __("Non Conformance"),
    __("Qty To Manufacture"),
    __("Produced / Confirmed Qty"),
    __("Required Qty"),
    __("Consumed Qty"),
    __("Remaining Qty"),
    __("In-WIP Qty"),
    __("UOM"),
    __("Unit Rate"),
    __("Consumed Value"),
    __("FG Transferred Value"),
    __("WIP Return / Adjustment"),
    __("WIP Balance"),
    __("WIP Account (151)"),
    __("Adjustment Account (710.20)"),
    __("Rework Issue Cost"),
    __("Last Posting Date"),
  ];

  const csvRows = allRows.map((r) => {
    const indent = r.indent ?? 0;
    const prefix = indent === 1 ? "  " : indent === 2 ? "    " : "";
    const labelVal =
      r.row_type === "total"
        ? __(r.work_order || "Total")
        : indent === 1
          ? `${prefix}${__(r.operation || r.work_order)}`
          : `${prefix}${r.work_order}`;
    const isReworkVal =
      indent === 0 && r.row_type !== "total"
        ? Number(r.is_rework || 0) === 1
          ? __("Rework")
          : __("Standard")
        : "";
    return [
      labelVal,
      r.production_item || "",
      r.item_name || "",
      r.wo_status ? __(r.wo_status) : "",
      isReworkVal,
      r.rework_scope ? __(r.rework_scope) : "",
      r.rework_reason ? __(r.rework_reason) : "",
      r.parent_work_order || "",
      r.non_conformance || "",
      csvCellNum(r.qty),
      csvCellNum(r.produced_qty),
      csvCellNum(r.required_qty),
      csvCellNum(r.consumed_qty),
      csvCellNum(r.remaining_qty),
      csvCellNum(r.wip_qty),
      r.uom || "",
      csvCellNum(r.unit_rate),
      csvCellNum(r.consumed_value),
      csvCellNum(r.fg_transferred_value),
      csvCellNum(r.wip_adjustment_value),
      csvCellNum(r.wip_balance),
      csvCellNum(r.wip_in_wip_account),
      csvCellNum(r.wip_in_adjustment_account),
      csvCellNum(r.rework_issue_cost),
      r.last_posting_date || "",
    ];
  });

  exportRowsToCsv(`kta-wip-valuation-tree-${formatCsvToday()}.csv`, headers, csvRows);
}

export function exportWipFlatToCsv(
  rows: WipValuationFlatRow[],
  __: (...args: any[]) => string
): void {
  if (!rows.length) return;

  const headers = [
    __("Posting Date"),
    __("Work Order"),
    __("Work Order Status"),
    __("Is Rework"),
    __("Rework Scope"),
    __("Rework Reason"),
    __("Parent Work Order"),
    __("Non Conformance"),
    __("FG Item Code"),
    __("FG Item Name"),
    __("Planned Qty"),
    __("FG Produced / Confirmed Qty"),
    __("WO Consumed Value"),
    __("WO FG / Output Value"),
    __("WO Classic FG / Output Value"),
    __("WO Scrap Value"),
    __("WO WIP Balance"),
    __("Rework Issue Cost"),
    __("Operation"),
    __("Op Sequence"),
    __("Op Confirmed Qty"),
    __("Op WIP Qty"),
    __("Raw Material Code"),
    __("Raw Material Name"),
    __("Required Qty"),
    __("Consumed Qty"),
    __("Remaining Qty"),
    __("In-WIP Qty"),
    __("UOM"),
    __("Raw Material Value"),
    __("Raw Material WIP Value"),
    __("Consumption Source"),
  ];

  const csvRows = rows.map((r) => [
    r.posting_date || "",
    r.work_order,
    r.wo_status ? __(r.wo_status) : "",
    Number(r.is_rework || 0) === 1 ? __("Rework") : __("Standard"),
    r.rework_scope ? __(r.rework_scope) : "",
    r.rework_reason ? __(r.rework_reason) : "",
    r.parent_work_order || "",
    r.non_conformance || "",
    r.item_code || "",
    r.item_name || "",
    csvCellNum(r.planned_qty),
    csvCellNum(r.wo_confirmed_qty),
    csvCellNum(r.wo_consumed_value),
    csvCellNum(r.wo_fg_output_value),
    csvCellNum(r.wo_classic_fg_value),
    csvCellNum(r.wo_scrap_value),
    csvCellNum(r.wo_wip_balance),
    csvCellNum(r.rework_issue_cost),
    r.operation ? __(r.operation) : "",
    csvCellNum(r.op_sequence),
    csvCellNum(r.op_confirmed_qty),
    csvCellNum(r.op_wip_qty),
    r.raw_material_code || "",
    r.raw_material_name || "",
    csvCellNum(r.required_qty),
    csvCellNum(r.consumed_qty),
    csvCellNum(r.remaining_qty),
    csvCellNum(r.wip_qty),
    r.stock_uom || "",
    csvCellNum(r.raw_material_value),
    csvCellNum(r.raw_material_wip_value),
    r.consumption_source ? __(r.consumption_source) : "",
  ]);

  exportRowsToCsv(`kta-wip-valuation-2d-${formatCsvToday()}.csv`, headers, csvRows);
}

export function exportWip2dExcel(filtersObj: Record<string, any>): void {
  const url = "/api/method/erpnextkta.kta_shopfloor.api.export_wip_valuation_2d_excel";
  const payload = { filters: JSON.stringify(filtersObj) };
  const openUrlPost = (window as any).open_url_post;
  if (typeof openUrlPost === "function") {
    openUrlPost(url, payload);
    return;
  }
  const form = document.createElement("form");
  form.method = "POST";
  form.action = url;
  form.target = "_blank";
  form.style.display = "none";
  const csrf = (window as any).frappe?.csrf_token;
  const fields: Record<string, string> = csrf ? { csrf_token: csrf, ...payload } : payload;
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement("input");
    input.type = "hidden";
    input.name = name;
    input.value = value;
    form.appendChild(input);
  }
  document.body.appendChild(form);
  form.submit();
  document.body.removeChild(form);
}
