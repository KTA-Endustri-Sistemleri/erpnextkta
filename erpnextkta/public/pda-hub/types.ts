export type PdaScreenKey = "picking" | "split" | "merge" | "transfer" | "lookup" | "reprint";

export type PdaUtilityScreenKey = "settings";

export type PdaModuleKey = "home" | PdaScreenKey | PdaUtilityScreenKey;

export interface PdaMenuScreenItem {
  key: PdaScreenKey;
  title: string;
  subtitle: string;
  icon: string;
  accent: string;
}

export interface PdaMenuCategory {
  key: string;
  title: string;
  icon: string;
  items: PdaMenuScreenItem[];
}

export interface PdaOperator {
  employee: string;
  name: string;
  employee_name: string;
  department: string;
  user_id: string;
  has_pin: boolean;
}

export interface PdaBootData {
  is_locked: boolean;
  current_user: string;
  active_operator: PdaOperator | null;
  device_authorized: boolean;
  is_registered_device?: boolean;
  device_name?: string | null;
  is_pda_pin_session?: boolean;
  inactivity_timeout_sec: number;
  operators: PdaOperator[];
  open_picking_count: number;
  menu_categories: PdaMenuCategory[];
}

export interface VerifyPdaPinResponse {
  ok: boolean;
  user: string;
  employee: string;
  employee_name: string;
  csrf_token: string;
  menu_categories?: PdaMenuCategory[];
  open_picking_count?: number;
  lang?: string;
  messages?: Record<string, string>;
}

export interface HandoverLogoutResponse {
  ok: boolean;
  is_locked: boolean;
  device_authorized: boolean;
  redirect_to_login?: boolean;
  csrf_token: string;
  lang?: string;
  messages?: Record<string, string>;
}

export interface BoxWarehouseBalance {
  warehouse: string;
  qty: number;
  box_count?: number;
}

export interface BaseLotChildBox {
  batch_no: string;
  warehouse: string;
  qty: number;
}

export interface BoxScanResult {
  item_code: string;
  item_name: string | null;
  stock_uom: string | null;
  batch_no: string;
  base_lot?: string | null;
  is_base_lot?: boolean;
  is_standard_batch: boolean;
  label_name: string | null;
  label_type: string | null;
  sut_barcode: string | null;
  expiry_date: string | null;
  total_qty: number;
  balances: BoxWarehouseBalance[];
  child_boxes?: BaseLotChildBox[];
  kind?: string;
}

export interface PackageMergeSourceInput {
  batch_no: string;
  warehouse: string;
  qty?: number;
}

export interface PackageMergeResponse {
  ok: boolean;
  stock_entry: string;
  item_code: string;
  base_lot: string;
  target_batch: string;
  target_warehouse: string;
  total_qty: number;
  is_mixed_lot: boolean;
  remarks: string;
  source_batches: string[];
  target_label_name?: string | null;
  quality_ref?: string | null;
  owner?: string;
}

export interface CreatedSplitBatch {
  batch_no: string;
  qty: number;
  label_name?: string | null;
}

export interface PackageSplitResponse {
  ok: boolean;
  stock_entry: string;
  base_lot: string;
  source_batch: string;
  source_warehouse: string;
  remaining_qty: number;
  created_batches: CreatedSplitBatch[];
  source_label_name?: string | null;
  source_label_reprinted?: boolean;
  queued_reprint_count?: number;
}

export interface MaterialTransferBoxInput {
  item_code: string;
  batch_no: string;
  source_warehouse: string;
  qty: number;
}

export interface MaterialTransferItemResult {
  item_code: string;
  batch_no: string;
  source_warehouse: string;
  target_warehouse: string;
  qty: number;
  result_batch_no?: string;
  routing?: "transfer" | "split";
  stock_entry?: string;
}

export interface MaterialTransferResponse {
  ok: boolean;
  stock_entry: string;
  stock_entries?: string[];
  split_stock_entries?: string[];
  target_warehouse: string;
  transferred_count: number;
  total_qty: number;
  items: MaterialTransferItemResult[];
  owner: string;
  item_code?: string;
  batch_no?: string;
  qty?: number;
  source_warehouse?: string;
}

export interface StockLookupWarehouseResult {
  kind: "warehouse";
  warehouse: string;
  warehouse_name: string;
  company: string;
  items: Array<{
    item_code: string;
    item_name?: string;
    stock_uom?: string;
    actual_qty: number;
    reserved_qty?: number;
  }>;
}

export interface StockLookupItemResult {
  kind: "item";
  item_code: string;
  item_name: string | null;
  stock_uom: string | null;
  has_batch_no: number;
  total_qty: number;
  warehouses: Array<{ warehouse: string; qty: number; reserved_qty?: number }>;
  batches: Array<{ warehouse: string; batch_no: string; qty: number; is_standard_batch?: boolean }>;
}

export type StockLookupResult =
  | (BoxScanResult & { kind: "batch" })
  | StockLookupWarehouseResult
  | StockLookupItemResult;

export interface PdaPrinterOption {
  name: string;
  printer_name: string;
  ip: string | null;
  port: number;
}

export interface PdaPrinterPreferences {
  printer: string | null;
  fallback_printer: string | null;
  disabled: number;
}

export interface PdaSettingsData {
  has_employee: boolean;
  employee: string | null;
  employee_name: string | null;
  department: string | null;
  has_pin: boolean;
  can_manage_operator_pins: boolean;
  can_manage_pda_devices?: boolean;
  is_device_admin_role?: boolean;
  is_registered_device?: boolean;
  device_name?: string | null;
  device_authorized_by?: string | null;
  device_authorized_on?: string | null;
  is_pda_pin_session?: boolean;
  authorized_printers: PdaPrinterOption[];
  printer_preferences: PdaPrinterPreferences;
  user_language: string;
  manageable_operators: PdaOperator[];
}

export interface PdaPrinterTestResponse {
  ok: boolean;
  printer: string;
  online: boolean;
  status: string;
  message: string;
}

export interface PdaLanguageUpdateResponse {
  ok: boolean;
  lang: string;
  messages: Record<string, string>;
}

export interface PrintableBoxRow {
  item_code: string;
  item_name: string | null;
  stock_uom: string | null;
  batch_no: string;
  base_lot: string | null;
  is_standard_batch: boolean;
  warehouse: string;
  qty: number;
  expiry_date: string | null;
  label_name: string | null;
  label_type: string;
  quality_ref: string | null;
  print_count: number;
  last_printed_at: string | null;
  has_label_record: boolean;
}

export interface NonBatchLocationItem {
  item_code: string;
  item_name: string | null;
  stock_uom: string | null;
  warehouse: string;
  qty: number;
}

export interface LabelReprintLookupResult {
  scope: "warehouse" | "item" | "base_lot" | "batch";
  title: string;
  subtitle: string | null;
  warehouse: string | null;
  warehouse_name: string | null;
  company: string | null;
  item_code: string | null;
  item_name: string | null;
  batch_no: string | null;
  printer_configured: boolean;
  printer_name: string | null;
  boxes: PrintableBoxRow[];
  non_batch_items: NonBatchLocationItem[];
}

export interface LabelReprintBoxInput {
  item_code: string;
  batch_no: string;
  warehouse: string;
}

export interface LabelReprintPrintedBox {
  item_code: string;
  batch_no: string;
  warehouse: string;
  qty: number;
  label_name: string;
  label_type: string;
  created: boolean;
}

export interface LabelReprintResponse {
  ok: boolean;
  queued_count: number;
  label_names: string[];
  printed_boxes: LabelReprintPrintedBox[];
  printed_by: string;
}
