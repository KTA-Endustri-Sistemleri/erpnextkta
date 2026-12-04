export type CockpitTabType = "purchasing" | "capacity" | "whatif";

export type PurchasingViewMode = "item" | "supplier";

export type PurchasingMetricType = "order" | "net" | "gross" | "projected";

export type PurchasingQuickFilter =
  | "all"
  | "order_now"
  | "urgent"
  | "bonded_rescue"
  | "gumruklemede"
  | "yolda"
  | "uyusmazlikta"
  | "has_po"
  | "sufficient";

export type CapacityViewMode = "leveled" | "psw" | "ship";

export interface WeekBucket {
  key: string;
  label: string;
  is_current?: boolean;
  start_date?: string;
}

export interface NettingCellDetail {
  gross: number;
  po: number;
  net: number;
  order: number;
  projected: number;
}

export interface SupplierQuotaInfo {
  supplier: string;
  quota_share: number;
  moq: number;
  pack: number;
  price: number;
  currency: string;
  lead_time_days: number;
  is_default?: boolean;
}

export interface OpenSupplyItem {
  type?: "PR" | "PO" | string;
  name: string;
  po_name?: string;
  supplier?: string;
  state: string;
  qty: number;
  date?: string;
  week?: string;
  date_label?: string;
  is_estimated?: boolean;
  loading_date?: string;
  eta_date?: string;
  customs_date?: string;
  clearance_start_date?: string;
  dispute_reason?: string;
  dispute_description?: string;
}

export interface PeggingDemand {
  finished_item: string;
  item_name?: string;
  bom?: string;
  customer_group?: string;
  total: number;
  weeks?: Record<string, number>;
}

export interface CockpitMaterialItem {
  item_code: string;
  item_name: string;
  item_group?: string;
  uom: string;
  supplier: string;
  sourcing_strategy?: string;
  suppliers_quota?: SupplierQuotaInfo[];
  planned_orders_by_supplier?: Record<string, Record<string, number>>;
  actual_stock: number;
  reserved_stock: number;
  free_stock: number;
  safety_stock?: number;
  lead_time_days: number;
  moq: number;
  pack: number;
  unit_price: number;
  currency: string;
  planned_order_total: number;
  gross_total: number;
  net_total: number;
  po_total: number;
  po_kalan_total?: number;
  yolda_total?: number;
  gumruklemede_total?: number;
  antrepoda_total?: number;
  uyusmazlikta_total?: number;
  projected_total?: number;
  order_amount: number;
  first_shortage_week?: string | null;
  coverage_weeks?: number | null;
  order_release_week?: string | null;
  order_release_week_label?: string | null;
  order_release_date?: string | null;
  order_release_status?: "overdue" | "this_week" | "bonded_rescue" | "upcoming" | "sufficient" | string;
  bonded_rescue_hint?: boolean;
  order_timing?: string;
  order_timing_label?: string;
  order_timing_tone?: "danger" | "warning" | "info" | "success" | "neutral" | string;
  is_order_now?: boolean;
  is_overdue?: boolean;
  is_bonded_rescue?: boolean;
  customs_days_remaining?: number | null;
  is_urgent?: boolean;
  is_shortage?: boolean;
  has_po?: boolean;
  weeks: Record<string, NettingCellDetail>;
  pegging?: PeggingDemand[];
  open_supplies?: OpenSupplyItem[];
}

export interface CockpitKpis {
  order_now_count: number;
  urgent_shortage_count: number;
  urgent_order_total: number;
  urgent_order_currency?: string;
  urgent_order_by_currency?: Record<string, number>;
  bonded_rescue_count: number;
  dispute_count: number;
  bottleneck_group_count: number;
}

export interface CockpitSettings {
  planning_horizon_days: number;
  urgent_weeks?: number;
  wo_consumption_strategy?: string;
  is_capacity_leveled_consumption?: boolean;
  default_include_po?: boolean;
  antrepo_clearance_days?: number;
}

export interface CapacityFinishedWeekCell {
  planned?: number;
  wo?: number;
  new_plan?: number;
  kanban?: number;
  raw_demand?: number;
  ship_qty?: number;
}

export interface CapacityMissingMaterial {
  item_code: string;
  item_name?: string;
  shortage_qty: number;
  first_shortage_week?: string | null;
  order_release_status?: string;
}

export interface CapacityMaterialAtp {
  item_code: string;
  item_name?: string;
  uom?: string;
  required_qty: number;
  free_stock: number;
  incoming_qty?: number;
  shortage_qty: number;
  atp_status: string;
  first_shortage_week?: string | null;
}

export interface CapacityFinishedItem {
  item_code: string;
  item_name?: string;
  item_group?: string;
  atp_status: string;
  total_qty?: number;
  backlog_qty?: number;
  weeks: Record<string, CapacityFinishedWeekCell | number>;
  psw_weeks?: Record<string, number>;
  ship_weeks?: Record<string, number>;
  missing_materials?: CapacityMissingMaterial[];
  materials_atp?: CapacityMaterialAtp[];
  work_orders?: ShopfloorWoSummary[];
}

export interface CapacityGroupWeekCell {
  planned?: number;
  qty?: number;
  capacity?: number;
  utilization_pct: number;
  carry_over?: number;
  carryover_qty?: number;
  psw_qty?: number;
  ship_qty?: number;
}

export interface CapacityGroupRow {
  item_group: string;
  group_capacity?: number;
  weekly_capacity?: number;
  backlog_qty?: number;
  max_utilization_pct?: number;
  is_bottleneck?: boolean;
  weeks: Record<string, CapacityGroupWeekCell>;
  items: CapacityFinishedItem[];
}

export interface CockpitFilters {
  from_date: string;
  to_date: string;
  supplier: string;
  item_group: string;
  search_query: string;
  quick_filter: PurchasingQuickFilter;
}

export interface ShopfloorWoOpProgress {
  operation: string;
  workstation?: string;
  sequence_id?: number;
  completed_qty?: number;
  total_qty?: number;
  progress_pct?: number;
  status?: string;
}

export interface ShopfloorWoSummary {
  work_order: string;
  production_item?: string;
  item_name?: string;
  status: string;
  qty: number;
  produced_qty: number;
  pending_qty?: number;
  planned_start_date?: string;
  expected_delivery_date?: string;
  operations?: ShopfloorWoOpProgress[];
}

export interface AtRiskSalesOrder {
  sales_order: string;
  customer?: string;
  customer_name?: string;
  delivery_date?: string;
  delivery_week?: string;
  delivery_week_label?: string;
  item_code?: string;
  item_name?: string;
  qty?: number;
  pending_qty?: number;
  shortage_qty?: number;
  risk_reason?: string;
  severity?: string;
}

export interface TraceabilityChainItem {
  finished_item: string;
  item_name?: string;
  bom?: string;
  customer_group?: string;
  total: number;
  weeks?: Record<string, number>;
  work_orders?: ShopfloorWoSummary[];
  sales_orders?: AtRiskSalesOrder[];
}

export interface TraceabilityCapacityContext {
  item_group: string;
  group_capacity?: number;
  weekly_capacity?: number;
  peak_utilization_pct?: number;
  peak_week?: string;
  is_bottleneck?: boolean;
  bottleneck_weeks?: Array<{
    week_label: string;
    planned: number;
    capacity: number;
    utilization_pct: number;
  }>;
}

export interface CockpitTraceability {
  item_code: string;
  item_name?: string;
  uom?: string;
  supplier?: string;
  sourcing_strategy?: string;
  actual_stock?: number;
  reserved_stock?: number;
  free_stock?: number;
  net_total?: number;
  planned_order_total?: number;
  order_amount?: number;
  currency?: string;
  first_shortage_week?: string | null;
  coverage_weeks?: number | null;
  lead_time_days?: number;
  moq?: number;
  pack?: number;
  pipeline?: {
    po_kalan_total?: number;
    yolda_total?: number;
    gumruklemede_total?: number;
    antrepoda_total?: number;
    uyusmazlikta_total?: number;
  };
  chain?: TraceabilityChainItem[];
  open_supplies?: OpenSupplyItem[];
  finished_goods?: Array<{
    item_code: string;
    item_name?: string;
    bom?: string;
    customer_group?: string;
    required_qty: number;
    work_orders?: ShopfloorWoSummary[];
  }>;
  work_orders?: ShopfloorWoSummary[];
  at_risk_sales_orders?: AtRiskSalesOrder[];
  capacity_context?: TraceabilityCapacityContext[];
  suppliers_quota?: SupplierQuotaInfo[];
}

export interface WhatIfDemandAddition {
  id: string;
  item_code: string;
  qty: number;
  week: string;
}

export interface WhatIfSupplyShock {
  id: string;
  type: "release_bonded" | "delay_supply";
  item_code: string;
  qty?: number;
  target_week?: string;
  delay_weeks?: number;
}

export interface WhatIfMaterialDelta {
  item_code: string;
  item_name?: string;
  uom?: string;
  supplier?: string;
  baseline_order: number;
  scenario_order: number;
  order_delta?: number;
  delta_order?: number;
  baseline_net: number;
  scenario_net: number;
  net_delta?: number;
  delta_net?: number;
  baseline_shortage_week?: string | null;
  scenario_shortage_week?: string | null;
  status_change?: string;
  action_hint?: string;
}

export interface WhatIfCapacityDeltaGroup {
  item_group: string;
  group_capacity?: number;
  weeks?: Array<{
    week: string;
    week_label: string;
    baseline_planned: number;
    scenario_planned: number;
    baseline_pct: number;
    scenario_pct: number;
    carry_over_delta: number;
  }>;
  baseline_peak_pct?: number;
  scenario_peak_pct?: number;
}

export interface WhatIfResult {
  material_deltas: WhatIfMaterialDelta[];
  capacity_deltas?: WhatIfCapacityDeltaGroup[];
  capacity_comparison?: WhatIfCapacityDeltaGroup[];
  at_risk_orders?: AtRiskSalesOrder[];
  at_risk_sales_orders?: AtRiskSalesOrder[];
}

export interface CartDraftItem {
  item_code: string;
  item_name: string;
  uom: string;
  supplier: string;
  qty: number;
  unit_price: number;
  currency: string;
  schedule_date?: string;
  schedule_week?: string;
  moq?: number;
  pack?: number;
}
