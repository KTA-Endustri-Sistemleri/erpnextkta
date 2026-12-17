import type {
  ReworkExtraItemInput,
  ReworkOperationInput,
  ReworkReason,
  ReworkScope,
} from "../types";

export interface LinkSearchOption {
  value: string;
  label?: string;
  description?: string;
}

export interface EditableReworkOperation extends ReworkOperationInput {
  id: string;
}

export interface EditableReworkExtraItem {
  id: string;
  item_code: string;
  item_name: string;
  stock_uom: string;
  qty: number;
  source_warehouse: string;
  operation: string;
}

export const DEFAULT_LEAD_DAYS = 14;
export const DEFAULT_REWORK_OPERATION = "REWORK";
export const DEFAULT_REWORK_WORKSTATION = "50-0000 Rework / Tamir İstasyonu";
export const DEFAULT_REWORK_TIME_MINS = 15;

export const REWORK_SCOPES: ReworkScope[] = [
  "Finished Good",
  "In-Process (WIP)",
];

export const DEFAULT_REWORK_REASONS_BY_SCOPE: Record<
  ReworkScope,
  ReworkReason[]
> = {
  "Finished Good": ["Customer / ECO Revision", "Quality Defect / Repair"],
  "In-Process (WIP)": [
    "Quality Defect / Repair",
    "Operational Shortage / Missing Component",
  ],
};

export function callFrappe<T = any>(
  method: string,
  args: Record<string, any> = {},
  type?: "GET" | "POST"
): Promise<T> {
  return new Promise((resolve, reject) => {
    frappe.call({
      method,
      ...(type ? { type } : {}),
      args,
      quiet: true,
      callback: (r: { message?: T }) => {
        if ((window as any).frappe) (window as any).frappe.messages = [];
        resolve(r.message as T);
      },
      error: (err: any) => {
        if ((window as any).frappe) (window as any).frappe.messages = [];
        reject(err);
      },
    });
  });
}

export function extractFrappeError(err: any, fallback: string): string {
  if (!err) return fallback;
  if (typeof err === "string") return err;
  if (err._server_messages) {
    try {
      const parsed = JSON.parse(err._server_messages);
      if (Array.isArray(parsed) && parsed.length > 0) {
        const msgs = parsed
          .map((item: any) => {
            if (typeof item !== "string") return item?.message || String(item);
            try {
              return JSON.parse(item)?.message || item;
            } catch {
              return item;
            }
          })
          .filter(Boolean);
        if (msgs.length > 0) return msgs.join(" ");
      }
    } catch {
      /* fallback below */
    }
  }
  return err.message || fallback;
}

export async function searchDocLink(
  doctype: string,
  txt: string,
  filters: Record<string, any> = {},
  pageLength = 15
): Promise<LinkSearchOption[]> {
  const res = await callFrappe<LinkSearchOption[]>(
    "frappe.desk.search.search_link",
    {
      doctype,
      txt: txt || "",
      filters,
      page_length: pageLength,
    }
  );
  return Array.isArray(res) ? res : [];
}

export function formatIsoDate(dt: Date): string {
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(
    2,
    "0"
  )}-${String(dt.getDate()).padStart(2, "0")}`;
}

export function addDaysIsoDate(dateStr: string, days: number): string {
  const parts = (dateStr || "").split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return "";
  const dt = new Date(parts[0], parts[1] - 1, parts[2]);
  dt.setDate(dt.getDate() + (Number(days) || 0));
  return formatIsoDate(dt);
}

export function formatQtyDisplay(value?: number | null): string {
  const num = Number(value ?? 0);
  if (Number.isNaN(num)) return "0";
  return Number.isInteger(num) ? String(num) : String(Number(num.toFixed(3)));
}

export function stripHtmlTags(value?: string | null): string {
  if (!value) return "";
  return value
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function getReworkScopeLabel(
  scope: string | null | undefined,
  __: (...args: any[]) => string
): string {
  if (scope === "Finished Good") return __("Stoklaşmış Mamul");
  if (scope === "In-Process (WIP)") return __("Yarımamul (WIP) İçi");
  return scope ? __(scope) : "";
}

export function getReworkReasonLabel(
  reason: string | null | undefined,
  __: (...args: any[]) => string
): string {
  if (reason === "Customer / ECO Revision")
    return __("Müşteri / ECO Revizyonu");
  if (reason === "Quality Defect / Repair")
    return __("Kalite Hatası / Tamir");
  if (reason === "Operational Shortage / Missing Component")
    return __("Operasyonel Eksik / Sayım Farkı");
  return reason ? __(reason) : "";
}

export function toReworkOperationPayloads(
  ops: EditableReworkOperation[]
): ReworkOperationInput[] {
  return ops.map((op, idx) => ({
    operation: op.operation.trim(),
    workstation: (op.workstation || "").trim(),
    time_in_mins: Number(op.time_in_mins),
    sequence_id: idx + 1,
    ...(op.description ? { description: op.description } : {}),
  }));
}

export function toReworkExtraItemPayloads(
  items: EditableReworkExtraItem[]
): ReworkExtraItemInput[] {
  return items.map((item) => ({
    item_code: item.item_code.trim(),
    qty: Number(item.qty),
    source_warehouse: item.source_warehouse.trim(),
    operation: item.operation.trim(),
  }));
}
