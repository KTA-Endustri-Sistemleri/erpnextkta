// Types for Shopfloor Hub Cockpit
import type { Component } from "vue";

export type WorkOrderViewMode =
  | "work_orders"
  | "operations"
  | "confirmations"
  | "work_cards"
  | "line_transfers"
  | "reports";

export type ReworkScope = "Finished Good" | "In-Process (WIP)";

export type ReworkReason =
  | "Customer / ECO Revision"
  | "Quality Defect / Repair"
  | "Operational Shortage / Missing Component";

export type ReworkFilter = "all" | "standard" | "rework";

export type WipReworkFilter = "All" | "Standard" | "Rework";

export interface LinkedStockEntry {
  name: string;
  purpose: string;
  type: "consumption" | "manufacture" | "rework_issue";
  stock_entry_type?: string;
  label: string;
}

export interface WorkOrderSummary {
  name: string;
  production_item: string;
  item_name?: string | null;
  qty: number;
  produced_qty: number;
  docstatus?: number;
  status: string;
  planned_start_date?: string | null;
  planned_end_date?: string | null;
  modified?: string | null;
  custom_is_rework?: number;
  custom_rework_scope?: ReworkScope | null;
  custom_rework_reason?: ReworkReason | null;
  custom_non_conformance?: string | null;
  custom_parent_work_order?: string | null;
  open_linked_rework_wos?: string[];
}

export interface OperationInfo {
  operation: string;
  sequence_id: number;
  workstation?: string | null;
  completed_qty: number;
  pending_qty: number;
  status: string;
  is_last_op: boolean;
  job_card?: string | null;
}

export interface WorkOrderPermissions {
  create?: boolean;
  read: boolean;
  write: boolean;
  submit: boolean;
  cancel: boolean;
  delete: boolean;
}

export interface WorkOrderLifecycleBlocker {
  code: string;
  message: string;
  count?: number;
}

export interface WorkOrderLifecycleState {
  can_cancel_now: boolean;
  can_delete_now: boolean;
  active_confirmations_count: number;
  total_confirmations_count: number;
  submitted_stock_entries_count: number;
  total_stock_entries_count: number;
  active_calisma_karti_count: number;
  total_calisma_karti_count: number;
  untouched_job_cards_count: number;
  unused_batches_count: number;
  unused_serial_nos_count: number;
  cancel_blockers: WorkOrderLifecycleBlocker[];
  delete_blockers: WorkOrderLifecycleBlocker[];
}

export interface WorkOrderMutationResponse {
  success: boolean;
  work_order: string;
  docstatus?: number;
  status?: string;
  deleted_job_cards?: number;
  deleted_batches?: number;
  deleted_serial_nos?: number;
}

export interface WorkOrderContext {
  work_order: string;
  item_code: string;
  item_name: string;
  stock_uom?: string;
  customer_packaging_qty?: number;
  qty: number;
  produced_qty: number;
  docstatus?: number;
  status: string;
  custom_released_with_shortage?: number;
  custom_is_rework?: number;
  custom_rework_scope?: ReworkScope | null;
  custom_rework_reason?: ReworkReason | null;
  custom_non_conformance?: string | null;
  custom_parent_work_order?: string | null;
  custom_rework_source_warehouse?: string | null;
  custom_rework_source_batch?: string | null;
  open_linked_rework_wos?: string[];
  source_warehouse?: string | null;
  fg_warehouse?: string | null;
  company?: string | null;
  selected_operation?: string | null;
  selected_job_card?: string | null;
  can_cancel_confirmations?: boolean;
  permissions?: WorkOrderPermissions;
  lifecycle?: WorkOrderLifecycleState;
  operations: OperationInfo[];
}

export interface ConfirmationRecord {
  name: string;
  operation: string;
  yield_qty: number;
  posting_date: string;
  posting_time?: string | null;
  confirmed_by?: string | null;
  stock_entry?: string | null;
  stock_entries?: LinkedStockEntry[];
  docstatus: number;
  is_final_confirmation?: number | boolean;
  creation?: string | null;
}

export interface ConfirmationPayload {
  work_order: string;
  operation: string;
  job_card?: string | null;
  yield_qty: number;
  is_final_confirmation: number;
}

export interface ConfirmationResponse {
  success: boolean;
  confirmation: string;
  stock_entry?: string | null;
  consumption_stock_entry?: string | null;
  issue_stock_entry?: string | null;
  stock_entries?: LinkedStockEntry[];
  catchup_confirmations?: string[];
  is_final?: boolean;
  warnings?: string[];
  message?: string;
}

export interface OtherWarehouseStock {
  warehouse: string;
  actual_qty: number;
  available_qty: number;
  reserved_qty?: number;
  free_qty?: number;
}

export interface ItemAlternativeOption {
  item_code: string;
  item_name: string;
  description?: string;
  stock_uom: string;
  line_available_qty: number;
  other_warehouses_qty: number;
  two_way?: boolean;
}

export interface WorkOrderItemAlternativesResponse {
  work_order: string;
  row_name: string;
  current_item_code: string;
  root_item_code: string;
  is_alternative: boolean;
  can_swap: boolean;
  alternatives: ItemAlternativeOption[];
}

export type AvailabilityStatus =
  | "available"
  | "transfer_required"
  | "critical_shortage";

export interface MaterialAvailabilityItem {
  row_name?: string;
  custom_original_item?: string | null;
  is_alternative?: boolean;
  has_alternatives?: boolean;
  can_swap?: boolean;
  item_code: string;
  item_name: string;
  description?: string;
  required_qty: number;
  available_qty: number;
  line_available_qty?: number;
  line_actual_qty?: number;
  line_reserved_qty?: number;
  other_warehouses_qty?: number;
  other_warehouses?: OtherWarehouseStock[];
  has_sibling_line_stock?: boolean;
  sibling_line_warehouses?: OtherWarehouseStock[];
  shortage_qty: number;
  coverage_percent: number;
  is_available?: boolean;
  availability_status?: AvailabilityStatus;
  uom?: string;
  stock_uom?: string;
  warehouse?: string | null;
  source_warehouse?: string | null;
  is_shortage?: boolean;
}

export interface MaterialAvailabilityResponse {
  work_order: string;
  overall_readiness_percent: number;
  has_shortage: boolean;
  has_line_shortage?: boolean;
  has_critical_shortage?: boolean;
  can_fulfill_via_transfer?: boolean;
  shortage_count: number;
  critical_shortage_count?: number;
  transfer_required_count?: number;
  total_items?: number;
  items: MaterialAvailabilityItem[];
}

export interface CreateWorkOrderPayload {
  item_code: string;
  qty: number;
  bom_no?: string;
  source_warehouse?: string;
  wip_warehouse?: string;
  fg_warehouse?: string;
  planned_start_date?: string;
  planned_end_date?: string;
  company?: string;
  customer?: string;
}

export interface ReworkOperationInput {
  operation: string;
  workstation?: string;
  time_in_mins: number;
  sequence_id?: number;
  description?: string;
}

export interface ReworkExtraItemInput {
  item_code: string;
  qty: number;
  source_warehouse?: string;
  operation?: string;
  source_batch?: string;
}

export interface CreateReworkWorkOrderPayload {
  rework_scope: ReworkScope;
  rework_reason: ReworkReason;
  qty: number;
  item_code?: string;
  parent_work_order?: string;
  non_conformance?: string;
  source_warehouse?: string;
  source_batch?: string;
  fg_warehouse?: string;
  operations?: ReworkOperationInput[];
  extra_items?: ReworkExtraItemInput[];
  planned_start_date?: string;
  planned_end_date?: string;
  company?: string;
}

export interface CreateReworkWorkOrderResponse {
  name: string;
  naming_series: string;
  status: string;
  docstatus: number;
  production_item: string;
  item_name: string;
  qty: number;
  bom_no: string;
  company: string;
  skip_transfer: number;
  fg_warehouse?: string | null;
  planned_start_date: string;
  planned_end_date: string;
  lead_days: number;
  custom_is_rework: number;
  custom_rework_scope: ReworkScope;
  custom_rework_reason: ReworkReason;
  custom_non_conformance?: string | null;
  custom_parent_work_order?: string | null;
  custom_rework_source_warehouse?: string | null;
  custom_rework_source_batch?: string | null;
  operations_count: number;
  required_items_count: number;
}

export interface ReworkBatchStock {
  batch_no: string;
  qty: number;
  expiry_date?: string | null;
}

export interface ReworkSourceStockResponse {
  item_code: string | null;
  warehouse: string | null;
  batch_no?: string | null;
  has_batch_no: number;
  bin_actual_qty: number;
  actual_qty: number;
  batches: ReworkBatchStock[];
}

export interface OpenNonConformanceOption {
  name: string;
  subject?: string | null;
  status: string;
  procedure?: string | null;
  process_owner?: string | null;
  modified?: string | null;
}

export interface ActiveParentWorkOrderOption {
  name: string;
  production_item: string;
  item_name?: string | null;
  stock_uom?: string | null;
  qty: number;
  produced_qty: number;
  status: string;
  bom_no?: string | null;
  company?: string | null;
  fg_warehouse?: string | null;
  wip_warehouse?: string | null;
  planned_start_date?: string | null;
  planned_end_date?: string | null;
}

export interface ReworkWarehouseOption {
  name: string;
  warehouse_name?: string | null;
  is_rejected_warehouse?: number;
}

export interface ReworkDefaultsResponse {
  company: string;
  naming_series: string;
  source_warehouse?: string | null;
  fg_warehouse?: string | null;
  wip_warehouse?: string | null;
  default_operation: ReworkOperationInput;
  warehouses: ReworkWarehouseOption[];
  scopes: ReworkScope[];
  reasons_by_scope: Record<ReworkScope, ReworkReason[]>;
  item_code?: string | null;
  item_name?: string | null;
  stock_uom?: string | null;
  has_batch_no: number;
  bom_no?: string | null;
  bom_operations: ReworkOperationInput[];
  lead_days?: number | null;
  source_stock?: ReworkSourceStockResponse | null;
}

export interface MaterialShortageItem {
  item_code: string;
  item_name: string;
  required_qty: number;
  line_actual_qty: number;
  shortage_qty: number;
  target_warehouse: string;
  source_warehouse: string | null;
  source_available_qty: number;
  source_actual_qty?: number;
  available_sources: OtherWarehouseStock[];
  stock_uom: string;
}

export interface MaterialShortageCheckResponse {
  has_shortage: boolean;
  shortages: MaterialShortageItem[];
}

export interface MaterialTransferItem {
  item_code: string;
  qty: number;
  source_warehouse: string;
  target_warehouse: string;
}

export interface MaterialStagingResponse {
  success: boolean;
  stock_entry: string;
  transferred_items: any[];
  message?: string;
}

export type MaterialAvailability = MaterialAvailabilityResponse;
export type ShortageItem = MaterialAvailabilityItem;

export interface MaterialConsumptionItem {
  item_code: string;
  item_name?: string | null;
  total_qty: number;
  uom: string;
}

export interface ScrapAllocationItem {
  item_code: string;
  qty: number;
  uom: string;
  reason?: string | null;
}

export interface CardDetailItem {
  card_name: string;
  operator?: string | null;
  durum: string;
  net_calisma_suresi: number;
  islem_adedi: number;
  creation: string;
}

export interface SubOperationAnalytics {
  sub_op_id: string;
  title: string;
  sequence: number;
  status: string;
  status_badge: string;
  is_tuketim_hesaplanir: number;
  total_process_qty: number;
  total_duration_mins: number;
  consumptions: MaterialConsumptionItem[];
  scraps: ScrapAllocationItem[];
  cards: CardDetailItem[];
}

export interface KtaOperationGroup {
  op_code: string;
  op_title: string;
  total_duration_mins: number;
  sub_operations: SubOperationAnalytics[];
}

export interface WorkCardSummaryStats {
  total_cards: number;
  completed_cards: number;
  in_progress_cards: number;
  total_duration_mins: number;
  total_scrap_qty: number;
}

export interface OperationAnalytics {
  operation_name: string;
  sequence_id?: number;
  job_card?: string | null;
  status: string;
  total_duration_mins: number;
  unmatched_scraps: ScrapAllocationItem[];
  sub_operations: SubOperationAnalytics[];
  kta_operations?: KtaOperationGroup[];
}

export type OperationCardAnalytics = OperationAnalytics;

export interface OperatorConsumptionItem {
  operator: string;
  operator_name: string;
  consumed_qty: number;
  card_count: number;
  percentage: number;
}

export interface MaterialReconciliationItem {
  item_code: string;
  item_name?: string | null;
  operation?: string | null;
  stock_uom: string;
  planned_qty: number;
  consumed_qty: number;
  scrap_qty: number;
  total_spent: number;
  variance: number;
  status: string;
  status_badge: string;
  operators?: OperatorConsumptionItem[];
}

export interface WorkCardAnalyticsResponse {
  work_order: string;
  production_item: string;
  item_name?: string | null;
  qty: number;
  summary: WorkCardSummaryStats;
  operations: OperationAnalytics[];
  material_reconciliation?: MaterialReconciliationItem[];
}

export type WorkOrderCardAnalyticsResponse = WorkCardAnalyticsResponse;

export interface WorkOrderPrintFormatOption {
  name: string;
  label: string;
  is_default: boolean;
  default_print_language?: string;
  raw_printing?: number;
  print_format_builder_beta?: number;
}

export interface LetterHeadOption {
  name: string;
  is_default: number;
}

export interface WorkOrderPrintOptionsResponse {
  doctype: string;
  work_order: string | null;
  can_print: boolean;
  default_print_format: string;
  print_formats: WorkOrderPrintFormatOption[];
  default_letter_head: string;
  letter_heads: LetterHeadOption[];
  with_letterhead: number;
  allow_print_for_draft: number;
  allow_print_for_cancelled: number;
}

export type ReportCategory =
  | "Üretim Teyitleri"
  | "Malzeme ve Stok"
  | "Maliyet ve Muhasebe"
  | "Analitik";

export interface ReportDefinition {
  id: string;
  title: string;
  description: string;
  category: ReportCategory;
  icon: string;
  allowedRoles?: string[];
  component: Component;
}

export type OperationCompletionStatusFilter = "completed" | "partial" | "unconfirmed" | "all";

export interface OperationCompletionRow {
  work_order: string;
  production_item: string;
  item_name?: string | null;
  stock_uom?: string | null;
  wo_status?: string;
  operation: string;
  workstation?: string | null;
  sequence_id?: number;
  qty: number;
  completed_qty: number;
  confirmed_qty: number;
  pending_qty?: number;
  completion_pct: number;
  is_completed: boolean;
  confirmation_count: number;
  final_confirmation_count: number;
  stock_entry_count?: number;
  last_confirmation_at?: string | null;
  last_confirmed_by?: string | null;
  last_confirmation?: string | null;
  wo_creation?: string | null;
  custom_released_with_shortage?: number;
  source_type?: "co11n" | "legacy" | "mixed" | "none";
  wo_qty?: number;
  co11n_qty?: number;
  legacy_manufacture_qty?: number;
  completion_percent?: number;
  status?: "completed" | "partial" | "unconfirmed";
  has_final_confirmation?: number;
  last_posting_date?: string | null;
  last_posting_time?: string | null;
}

export interface OperationCompletionSummary {
  completed_operations: number;
  partial_operations: number;
  unconfirmed_operations: number;
  shortage_operations?: number;
  unique_work_orders: number;
  total_confirmed_qty: number;
}

export interface OperationCompletionCounts {
  completed: number;
  partial: number;
  unconfirmed: number;
  shortage?: number;
  all: number;
}

export interface OperationCompletionFilterOptions {
  operations: string[];
  workstations: string[];
}

export interface OperationCompletionResponse {
  rows: OperationCompletionRow[];
  summary: OperationCompletionSummary;
  counts: OperationCompletionCounts;
  filter_options: OperationCompletionFilterOptions;
}

export interface OperationCompletionWorkOrderGroup {
  work_order: string;
  wo_status: string;
  custom_released_with_shortage: number;
  production_item: string;
  item_name: string;
  stock_uom: string;
  qty: number;
  operations: OperationCompletionRow[];
  completed_count: number;
  partial_count: number;
  unconfirmed_count: number;
  overall_pct: number;
  wo_creation: string;
  last_confirmation_at: string;
  last_confirmed_by: string;
}

export type MaterialShortageStatusFilter =
  | "all"
  | "active_shortage"
  | "critical"
  | "transfer_required"
  | "resolved";

export interface MaterialShortageItemRow {
  item_code: string;
  item_name?: string | null;
  operation?: string | null;
  source_warehouse?: string | null;
  stock_uom?: string | null;
  required_qty?: number;
  consumed_qty?: number;
  remaining_required_qty: number;
  line_actual_qty: number;
  other_warehouses_qty: number;
  shortage_qty: number;
  availability_status: "critical" | "critical_shortage" | "transfer_required" | "available";
}

export interface MaterialShortageWorkOrderRow {
  work_order: string;
  wo_status: string;
  production_item: string;
  item_name?: string | null;
  stock_uom?: string | null;
  qty: number;
  produced_qty: number;
  wo_creation?: string | null;
  planned_start_date?: string | null;
  shortage_status: "critical" | "transfer_required" | "resolved";
  shortage_items_count: number;
  total_items: number;
  readiness_pct: number;
  items: MaterialShortageItemRow[];
}

export interface MaterialShortageSummary {
  total_work_orders: number;
  critical_work_orders: number;
  transfer_work_orders: number;
  resolved_work_orders?: number;
  total_shortage_items: number;
}

export interface MaterialShortageCounts {
  all: number;
  active_shortage?: number;
  critical: number;
  transfer_required: number;
  resolved: number;
}

export interface MaterialShortageFilterOptions {
  warehouses: string[];
}

export interface MaterialShortageResponse {
  rows: MaterialShortageWorkOrderRow[];
  summary: MaterialShortageSummary;
  counts: MaterialShortageCounts;
  filter_options: MaterialShortageFilterOptions;
}

export type ConfirmationManagementStatusFilter = "active" | "cancelled" | "all";

export interface ManagementConfirmationRow {
  name: string;
  work_order: string;
  production_item: string;
  item_name?: string | null;
  stock_uom?: string | null;
  wo_status?: string | null;
  operation: string;
  job_card?: string | null;
  yield_qty: number;
  posting_date: string;
  posting_time?: string | null;
  confirmed_by?: string | null;
  confirmed_by_name?: string | null;
  is_final_confirmation?: number | boolean;
  docstatus: number;
  milestone_confirmation?: string | null;
  stock_entry?: string | null;
  stock_entries?: LinkedStockEntry[];
  creation?: string | null;
}

export interface ConfirmationWorkOrderGroup {
  work_order: string;
  production_item: string;
  item_name: string;
  stock_uom: string;
  wo_status: string;
  confirmations: ManagementConfirmationRow[];
  active_count: number;
  cancelled_count: number;
  total_yield_qty: number;
  last_confirmation_at: string;
  last_posting_date: string;
  last_posting_time: string;
  last_confirmed_by: string;
}

export interface ConfirmationsManagementCounts {
  active: number;
  cancelled: number;
  all: number;
}

export interface ConfirmationsManagementSummary {
  active_confirmations: number;
  unique_work_orders: number;
  total_yield_qty: number;
}

export interface ConfirmationsUserOption {
  value: string;
  label: string;
}

export interface ConfirmationsManagementFilterOptions {
  operations: string[];
  users: ConfirmationsUserOption[];
}

export interface ConfirmationsManagementResponse {
  rows: ManagementConfirmationRow[];
  total_count: number;
  counts: ConfirmationsManagementCounts;
  summary: ConfirmationsManagementSummary;
  filter_options: ConfirmationsManagementFilterOptions;
  can_cancel: boolean;
}

export interface BulkCancelCancelledItem {
  confirmation: string;
  work_order: string | null;
  operation: string | null;
  yield_qty: number;
  cancelled_stock_entries: string[];
  cancelled_catchup_confirmations: string[];
}

export interface BulkCancelCascadeItem {
  confirmation: string;
  work_order: string | null;
  operation: string | null;
  yield_qty: number;
  cancelled_by: string;
}

export interface BulkCancelFailedItem {
  confirmation: string;
  work_order: string | null;
  operation: string | null;
  yield_qty: number;
  error: string;
}

export interface BulkCancelConfirmationsResponse {
  success: boolean;
  partial: boolean;
  total_requested: number;
  cancelled_count: number;
  cascade_cancelled_count: number;
  failed_count: number;
  cancelled: BulkCancelCancelledItem[];
  cascade_cancelled: BulkCancelCascadeItem[];
  failed: BulkCancelFailedItem[];
  affected_work_orders: string[];
}

export type WipValuationViewMode = "Tree View" | "Flat 2D (Pivot)";

export interface WipValuationColumn {
  label: string;
  fieldname: string;
  fieldtype: string;
  options?: string;
  width?: number;
  sortable?: boolean;
}

export interface WipValuationTreeRow {
  work_order: string;
  production_item?: string | null;
  item_name?: string | null;
  wo_status?: string | null;
  is_rework?: number | null;
  rework_scope?: string | null;
  rework_reason?: string | null;
  parent_work_order?: string | null;
  non_conformance?: string | null;
  qty?: number | null;
  produced_qty?: number | null;
  required_qty?: number | null;
  consumed_qty?: number | null;
  remaining_qty?: number | null;
  wip_qty?: number | null;
  uom?: string | null;
  unit_rate?: number | null;
  consumed_value?: number | null;
  fg_transferred_value?: number | null;
  wip_adjustment_value?: number | null;
  wip_balance?: number | null;
  wip_in_wip_account?: number | null;
  wip_in_adjustment_account?: number | null;
  rework_issue_cost?: number | null;
  last_posting_date?: string | null;
  currency?: string;
  indent: number;
  tree_node: string;
  parent_node: string;
  row_type: string;
  work_order_ref?: string | null;
  operation?: string | null;
  material_item?: string | null;
}

export interface WipValuationFlatRow {
  posting_date?: string | null;
  work_order: string;
  wo_status?: string | null;
  is_rework?: number | null;
  rework_scope?: string | null;
  rework_reason?: string | null;
  parent_work_order?: string | null;
  non_conformance?: string | null;
  item_code?: string | null;
  item_name?: string | null;
  planned_qty?: number | null;
  wo_confirmed_qty?: number | null;
  wo_consumed_value?: number | null;
  wo_fg_output_value?: number | null;
  wo_classic_fg_value?: number | null;
  wo_scrap_value?: number | null;
  wo_wip_balance?: number | null;
  rework_issue_cost?: number | null;
  operation?: string | null;
  op_sequence?: number | null;
  op_confirmed_qty?: number | null;
  op_wip_qty?: number | null;
  raw_material_code?: string | null;
  raw_material_name?: string | null;
  required_qty?: number | null;
  consumed_qty?: number | null;
  remaining_qty?: number | null;
  wip_qty?: number | null;
  stock_uom?: string | null;
  raw_material_value?: number | null;
  raw_material_wip_value?: number | null;
  consumption_source?: string | null;
  currency?: string;
}

export interface WipValuationSummaryItem {
  key?: string;
  value: number;
  label: string;
  datatype: string;
  currency?: string;
  indicator?: string;
}

export interface WipValuationWorkOrderOption {
  name: string;
  production_item: string;
  item_name?: string | null;
  status?: string | null;
  is_rework?: number;
}

export interface WipValuationFilterOptions {
  companies: string[];
  work_orders: WipValuationWorkOrderOption[];
}

export interface WipValuationReportResponse {
  company: string;
  as_of_date: string;
  currency: string;
  view_mode: WipValuationViewMode;
  columns: WipValuationColumn[];
  rows: (WipValuationTreeRow | WipValuationFlatRow)[];
  total_row?: WipValuationTreeRow | null;
  summary: WipValuationSummaryItem[];
  filter_options: WipValuationFilterOptions;
}

export interface WipValuationFiltersState {
  company: string;
  as_of_date: string;
  work_order: string;
  wo_status: string;
  rework_filter: WipReworkFilter;
  only_open_wip: boolean;
  show_consumption_details: boolean;
  include_classic_manufacture: boolean;
  view_mode: WipValuationViewMode;
  search: string;
}

export type LineTransferSubMode = "deficit_pull" | "idle_push";

export interface ProductionWarehouseOption {
  warehouse: string;
  label: string;
}

export interface LineTransferSourceOption {
  warehouse: string;
  actual_qty: number;
  reserved_qty: number;
  free_qty: number;
  available_qty: number;
}

export interface LineTransferDeficitItem {
  item_code: string;
  item_name: string;
  uom: string;
  target_warehouse: string;
  line_actual_qty: number;
  reserved_qty: number;
  deficit_qty: number;
  suggested_source_warehouse: string;
  suggested_qty: number;
  uses_reserved_stock: boolean;
  default_selected: boolean;
  available_sources: LineTransferSourceOption[];
}

export interface AvailableBatchOption {
  batch_no: string;
  qty: number;
}

export interface LineIdleStockItem {
  item_code: string;
  item_name: string;
  uom: string;
  source_warehouse: string;
  actual_qty: number;
  reserved_qty: number;
  free_qty: number;
  suggested_target_warehouse: string;
  target_deficit_qty: number;
  suggested_qty: number;
  available_batches?: AvailableBatchOption[];
}

export interface ManualTransferItemOption {
  item_code: string;
  item_name: string;
  uom: string;
  actual_qty: number;
  reserved_qty: number;
  free_qty: number;
}

export interface LineTransferPayloadItem {
  item_code: string;
  qty: number;
  source_warehouse: string;
  target_warehouse: string;
  split_packages?: number | boolean;
}

export interface LineTransferResponse {
  success: boolean;
  stock_entry: string;
  stock_entries?: string[];
  split_stock_entries?: string[];
  printed_labels?: number;
  transferred_items: LineTransferPayloadItem[];
  used_reserved_stock?: boolean;
  message?: string;
}

export interface RawMaterialReturnWarehouseOption {
  warehouse: string;
  label: string;
}

export interface ProductionSupplyReturnPayloadItem {
  item_code: string;
  qty: number;
  source_warehouse: string;
  target_warehouse?: string;
  batch_no?: string | null;
}

export interface ProductionSupplyReturnResponse {
  success: boolean;
  stock_entries: string[];
  return_stock_entry?: string | null;
  split_stock_entries: string[];
  printed_labels: number;
  returned_items?: any[];
  used_reserved_stock?: boolean;
  message?: string;
}

export interface SupplyReturnDraftInput {
  item: LineIdleStockItem;
  qty: number;
}

export interface ReservedStockWarning {
  item_code: string;
  item_name?: string;
  uom?: string;
  source_warehouse: string;
  target_warehouse: string;
  qty: number;
  free_qty: number;
  actual_qty: number;
}

