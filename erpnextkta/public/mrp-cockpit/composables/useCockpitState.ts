import { ref, reactive, computed } from "vue";
import type {
  CockpitTabType,
  PurchasingViewMode,
  PurchasingMetricType,
  PurchasingQuickFilter,
  CapacityViewMode,
  WeekBucket,
  CockpitKpis,
  CockpitSettings,
  CockpitMaterialItem,
  CockpitFilters,
  CapacityGroupRow,
  CockpitTraceability,
  WhatIfDemandAddition,
  WhatIfSupplyShock,
  WhatIfResult,
  CartDraftItem,
} from "../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

function getPlanningHorizonDays(): number {
  const bootDays = (window as any).frappe?.boot?.kta_mrp_settings?.planning_horizon_days;
  if (bootDays) return Number(bootDays);
  const utilDays = (window as any).kta?.report_utils?.get_planning_horizon_days?.();
  if (utilDays) return Number(utilDays);
  return 90;
}

function getMondayOfCurrentWeek(): string {
  if ((window as any).moment) {
    return (window as any).moment().startOf("isoWeek").format("YYYY-MM-DD");
  }
  const now = new Date();
  const day = now.getDay();
  const diff = now.getDate() - day + (day === 0 ? -6 : 1);
  const monday = new Date(now.setDate(diff));
  const y = monday.getFullYear();
  const m = String(monday.getMonth() + 1).padStart(2, "0");
  const d = String(monday.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function computeDefaultToDate(fromDate?: string, horizonDays?: number): string {
  const days = horizonDays || getPlanningHorizonDays();
  const f = (window as any).frappe?.datetime;
  const today = f?.get_today?.() || new Date().toISOString().split("T")[0];
  const start = fromDate || today;
  const base = start > today ? start : today;
  if (f?.add_days) {
    return f.add_days(base, days);
  }
  const dt = new Date(base);
  dt.setDate(dt.getDate() + days);
  return dt.toISOString().split("T")[0];
}

const initialHorizon = getPlanningHorizonDays();
const initialFrom = getMondayOfCurrentWeek();
const initialTo = computeDefaultToDate(initialFrom, initialHorizon);

const activeTab = ref<CockpitTabType>("purchasing");
const purchasingViewMode = ref<PurchasingViewMode>("item");
const purchasingMetric = ref<PurchasingMetricType>("order");
const capacityViewMode = ref<CapacityViewMode>("leveled");

const filters = reactive<CockpitFilters>({
  from_date: initialFrom,
  to_date: initialTo,
  supplier: "",
  item_group: "",
  search_query: "",
  quick_filter: "all",
});

const isCustomToDate = ref(false);
const loading = ref(false);
const error = ref<string | null>(null);

const weeks = ref<WeekBucket[]>([]);
const materials = ref<CockpitMaterialItem[]>([]);
const capacityGroups = ref<CapacityGroupRow[]>([]);
const finishedItems = ref<Array<{ item_code: string; item_name?: string; item_group?: string }>>([]);
const filterOptions = ref<{ suppliers: string[]; item_groups: string[] }>({
  suppliers: [],
  item_groups: [],
});

const settings = ref<CockpitSettings>({
  planning_horizon_days: initialHorizon,
  urgent_weeks: 4,
  wo_consumption_strategy: "Kapasiteye Dağıtılmış Tüketim (Zaman Fazlı)",
  is_capacity_leveled_consumption: true,
  default_include_po: true,
  antrepo_clearance_days: 2,
});

const kpis = ref<CockpitKpis>({
  order_now_count: 0,
  urgent_shortage_count: 0,
  urgent_order_total: 0,
  urgent_order_currency: "",
  urgent_order_by_currency: {},
  bonded_rescue_count: 0,
  dispute_count: 0,
  bottleneck_group_count: 0,
});

// Traceability Drawer State
const isTraceabilityOpen = ref(false);
const selectedMaterialCode = ref<string | null>(null);
const selectedWeekKey = ref<string | null>(null);
const traceabilityLoading = ref(false);
const traceabilityError = ref<string | null>(null);
const traceabilityData = ref<CockpitTraceability | null>(null);

// Cart State
const selectedCartCodes = reactive(new Set<string>());
const cartQtyOverrides = reactive<Record<string, number>>({});
const cartSubmitting = ref(false);
const cartMessage = ref<{ type: "success" | "error"; text: string; docs?: any[] } | null>(null);

// Capacity Detail Selection State
const selectedCapacityGroupName = ref<string | null>(null);
const selectedCapacityItemCode = ref<string>("");
const selectedCapacityWeekKey = ref<string>("");
const isCapacityDetailOpen = computed(() => Boolean(selectedCapacityItemCode.value));

// What-If Sandbox State
const whatIfDemands = ref<WhatIfDemandAddition[]>([]);
const whatIfShocks = ref<WhatIfSupplyShock[]>([]);
const whatIfLoading = ref(false);
const whatIfError = ref<string | null>(null);
const whatIfResult = ref<WhatIfResult | null>(null);

export function formatQty(val: number | null | undefined): string {
  const num = Number(val ?? 0);
  if (Number.isNaN(num)) return "0";
  return num.toLocaleString("tr-TR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
}

export function formatMoney(val: number | null | undefined, currency?: string): string {
  const num = Number(val ?? 0);
  const formatted = num.toLocaleString("tr-TR", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${formatted} ${currency}` : formatted;
}

export function atpLabel(status?: string): string {
  const s = (status || "").toLowerCase();
  if (s === "ready" || s.includes("hazır")) return __("Malzeme Hazır");
  if (s === "inbound" || s.includes("po") || s.includes("antrepo")) return __("PO/Antrepo");
  if (s === "shortage" || s.includes("eksik")) return __("Eksik");
  return __(status || "Eksik");
}

export function atpClass(status?: string): string {
  const s = (status || "").toLowerCase();
  if (s === "ready" || s.includes("hazır")) return "atp-ready";
  if (s === "inbound" || s.includes("po") || s.includes("antrepo") || s.includes("transit")) {
    return "atp-transit";
  }
  return "atp-shortage";
}

export function getOrderTimingInfo(m: CockpitMaterialItem): {
  label: string;
  tone: "danger" | "warning" | "info" | "success" | "neutral";
} {
  if ((m.uyusmazlikta_total ?? 0) > 0) {
    return { label: __("Uyuşmazlık"), tone: "danger" };
  }
  const rel = m.order_release_status;
  if (rel === "overdue") return { label: __("Gecikmiş"), tone: "danger" };
  if (rel === "this_week") return { label: __("Bugün Ver!"), tone: "danger" };
  if (rel === "bonded_rescue" || m.bonded_rescue_hint) {
    return { label: __("Antrepo Çek"), tone: "info" };
  }
  if ((m.gumruklemede_total ?? 0) > 0) {
    const days = m.customs_days_remaining;
    const lbl = days !== undefined && days !== null ? __("Gümrük +{0}g", [days]) : __("Gümrük +g");
    return { label: lbl, tone: "warning" };
  }
  if (rel === "upcoming") {
    return {
      label: m.order_release_week_label ? __("Planlı ({0})", [m.order_release_week_label]) : __("Planlı"),
      tone: "warning",
    };
  }
  if (rel === "sufficient" || !m.is_shortage) {
    return { label: __("Arz Yeterli"), tone: "success" };
  }
  return { label: __(m.order_timing_label || m.order_timing || "Planlı"), tone: "neutral" };
}

export function matchesQuickFilter(m: CockpitMaterialItem, qf: PurchasingQuickFilter): boolean {
  if (qf === "all") return true;
  if (qf === "order_now") {
    return (
      m.order_release_status === "this_week" ||
      m.order_release_status === "overdue" ||
      Boolean(m.is_order_now || m.is_overdue)
    );
  }
  if (qf === "urgent") return Boolean(m.is_urgent);
  if (qf === "bonded_rescue") {
    return (
      Boolean(m.bonded_rescue_hint) ||
      m.order_release_status === "bonded_rescue" ||
      (m.antrepoda_total ?? 0) > 0
    );
  }
  if (qf === "gumruklemede") return (m.gumruklemede_total ?? 0) > 0;
  if (qf === "yolda") return (m.yolda_total ?? 0) > 0;
  if (qf === "uyusmazlikta") return (m.uyusmazlikta_total ?? 0) > 0;
  if (qf === "has_po") return Boolean(m.has_po || (m.po_kalan_total ?? 0) > 0);
  if (qf === "sufficient") return m.order_release_status === "sufficient" || !m.is_shortage;
  return true;
}

const availableSuppliers = computed(() => {
  const fromApi = filterOptions.value?.suppliers ?? [];
  if (fromApi.length > 0) return fromApi;
  const set = new Set<string>();
  materials.value.forEach((m) => {
    if (m.supplier) set.add(m.supplier);
  });
  return Array.from(set).sort();
});

const availableItemGroups = computed(() => {
  const fromApi = filterOptions.value?.item_groups ?? [];
  if (fromApi.length > 0) return fromApi;
  const set = new Set<string>();
  materials.value.forEach((m) => {
    if (m.item_group) set.add(m.item_group);
  });
  capacityGroups.value.forEach((g) => {
    if (g.item_group) set.add(g.item_group);
  });
  return Array.from(set).sort();
});

const filteredMaterials = computed(() => {
  const query = filters.search_query.trim().toLowerCase();
  const supFilter = filters.supplier.trim().toLowerCase();
  const igFilter = filters.item_group.trim().toLowerCase();
  const qf = filters.quick_filter;

  return (materials.value ?? []).filter((m) => {
    if (!matchesQuickFilter(m, qf)) return false;
    if (supFilter && !(m.supplier || "").toLowerCase().includes(supFilter)) return false;
    if (igFilter && !(m.item_group || "").toLowerCase().includes(igFilter)) return false;
    if (query) {
      const hit =
        (m.item_code || "").toLowerCase().includes(query) ||
        (m.item_name || "").toLowerCase().includes(query) ||
        (m.supplier || "").toLowerCase().includes(query);
      if (!hit) return false;
    }
    return true;
  });
});

const selectedMaterialObj = computed(() => {
  if (!selectedMaterialCode.value) return null;
  return materials.value.find((m) => m.item_code === selectedMaterialCode.value) || null;
});

const cartItems = computed<CartDraftItem[]>(() => {
  const list: CartDraftItem[] = [];
  selectedCartCodes.forEach((code) => {
    const mat = materials.value.find((m) => m.item_code === code);
    if (!mat) return;
    const defaultQty =
      (mat.planned_order_total ?? 0) > 0
        ? mat.planned_order_total
        : Math.max(mat.moq || 1, mat.net_total || 1);
    const qty = cartQtyOverrides[code] !== undefined ? cartQtyOverrides[code] : defaultQty;
    list.push({
      item_code: mat.item_code,
      item_name: mat.item_name || mat.item_code,
      uom: mat.uom || "Nos",
      supplier: mat.supplier || __("Tanımsız Tedarikçi"),
      qty: Number(qty) || 0,
      unit_price: Number(mat.unit_price || 0),
      currency: mat.currency || "TRY",
      schedule_date: mat.order_release_date || filters.from_date,
      schedule_week: mat.first_shortage_week || weeks.value[0]?.key,
      moq: mat.moq,
      pack: mat.pack,
    });
  });
  return list;
});

function serializeBackendFilters() {
  return JSON.stringify({
    from_date: filters.from_date,
    to_date: filters.to_date,
    supplier: filters.supplier || undefined,
    item_group: filters.item_group || undefined,
  });
}

async function fetchCockpitSnapshot() {
  loading.value = true;
  error.value = null;
  try {
    const res = await (window as any).frappe.call({
      method: "erpnextkta.kta_mrp.mrp_engine.cockpit.get_cockpit_snapshot",
      args: {
        filters: serializeBackendFilters(),
      },
    });
    const d = res?.message ?? {};
    weeks.value = d.weeks ?? [];
    materials.value = d.materials ?? [];
    capacityGroups.value = d.capacity_groups ?? [];
    finishedItems.value = d.filter_options?.finished_items ?? [];
    if (d.filter_options) {
      filterOptions.value = {
        suppliers: d.filter_options?.suppliers ?? [],
        item_groups: d.filter_options?.item_groups ?? [],
      };
    }
    if (d.settings) {
      settings.value = { ...settings.value, ...d.settings };
      if (d.settings.planning_horizon_days && !isCustomToDate.value) {
        filters.to_date = computeDefaultToDate(filters.from_date, d.settings.planning_horizon_days);
      }
    }
    if (d.kpis) {
      kpis.value = {
        order_now_count: d.kpis?.order_now_count ?? 0,
        urgent_shortage_count: d.kpis?.urgent_shortage_count ?? 0,
        urgent_order_total: d.kpis?.urgent_order_total ?? 0,
        urgent_order_currency: d.kpis?.urgent_order_currency ?? "",
        urgent_order_by_currency: d.kpis?.urgent_order_by_currency ?? {},
        bonded_rescue_count: d.kpis?.bonded_rescue_count ?? 0,
        dispute_count: d.kpis?.dispute_count ?? 0,
        bottleneck_group_count: d.kpis?.bottleneck_group_count ?? 0,
      };
    }

    if (capacityGroups.value.length > 0 && !selectedCapacityGroupName.value) {
      selectedCapacityGroupName.value = capacityGroups.value[0].item_group;
    }
    if (
      selectedCapacityItemCode.value &&
      weeks.value.length > 0 &&
      !selectedCapacityWeekKey.value
    ) {
      selectedCapacityWeekKey.value =
        weeks.value.find((w) => w.is_current)?.key || weeks.value[0]?.key || "";
    }
  } catch (err: any) {
    console.error("Cockpit snapshot error:", err);
    error.value = err?.message || __("Kokpit verileri yüklenirken bir hata oluştu.");
  } finally {
    loading.value = false;
  }
}

async function openTraceabilityDrawer(itemCode: string, weekKey?: string | null) {
  selectedMaterialCode.value = itemCode;
  const mat = materials.value.find((m) => m.item_code === itemCode);
  selectedWeekKey.value =
    weekKey ||
    mat?.first_shortage_week ||
    weeks.value.find((w) => w.is_current)?.key ||
    weeks.value[0]?.key ||
    null;
  isTraceabilityOpen.value = true;
  traceabilityLoading.value = true;
  traceabilityError.value = null;

  try {
    const res = await (window as any).frappe.call({
      method: "erpnextkta.kta_mrp.mrp_engine.cockpit.get_material_traceability",
      args: {
        item_code: itemCode,
        filters: serializeBackendFilters(),
      },
    });
    traceabilityData.value = res?.message ?? null;
  } catch (err: any) {
    console.error("Traceability fetch error:", err);
    traceabilityError.value = err?.message || __("İzlenebilirlik detayları alınamadı.");
    traceabilityData.value = null;
  } finally {
    traceabilityLoading.value = false;
  }
}

function closeTraceabilityDrawer() {
  isTraceabilityOpen.value = false;
}

function closeCapacityDetail() {
  selectedCapacityItemCode.value = "";
  selectedCapacityWeekKey.value = "";
}

function toggleCartSelection(itemCode: string) {
  if (selectedCartCodes.has(itemCode)) selectedCartCodes.delete(itemCode);
  else selectedCartCodes.add(itemCode);
}

function setCartQty(itemCode: string, qty: number) {
  cartQtyOverrides[itemCode] = Math.max(0, Number(qty) || 0);
}

function selectAllVisibleForCart(select: boolean) {
  if (!select) {
    filteredMaterials.value.forEach((m) => selectedCartCodes.delete(m.item_code));
    return;
  }
  filteredMaterials.value.forEach((m) => {
    if ((m.planned_order_total ?? 0) > 0 || (m.net_total ?? 0) > 0) {
      selectedCartCodes.add(m.item_code);
    }
  });
}

function addSingleMaterialToCart(itemCode: string) {
  selectedCartCodes.add(itemCode);
}

function clearCart() {
  selectedCartCodes.clear();
  Object.keys(cartQtyOverrides).forEach((k) => delete cartQtyOverrides[k]);
}

async function submitCartOrder(
  docType: "Purchase Order" | "Material Request",
  overrideItems?: CartDraftItem[]
) {
  const payloadItems = (overrideItems ?? cartItems.value).filter((i) => i.qty > 0);
  if (payloadItems.length === 0) return;

  cartSubmitting.value = true;
  cartMessage.value = null;
  try {
    const res = await (window as any).frappe.call({
      method: "erpnextkta.kta_mrp.mrp_engine.cockpit.create_draft_purchase_orders",
      args: {
        items: JSON.stringify(payloadItems),
        doc_type: docType,
      },
    });
    const msg = res?.message ?? {};
    const createdDocs = msg.created ?? msg.created_docs ?? msg.documents ?? [];
    const createdCount = createdDocs.length || 1;
    const defaultSuccessMsg =
      docType === "Purchase Order"
        ? __("{0} adet taslak Satınalma Siparişi oluşturuldu.", [createdCount])
        : __("{0} adet taslak Satınalma Talebi oluşturuldu.", [createdCount]);
    cartMessage.value = {
      type: "success",
      text: msg.message || defaultSuccessMsg,
      docs: createdDocs,
    };
    if (!overrideItems) clearCart();
    if ((window as any).frappe?.show_alert) {
      (window as any).frappe.show_alert({
        message: cartMessage.value.text,
        indicator: "green",
      });
    }
    fetchCockpitSnapshot();
  } catch (err: any) {
    console.error("Create draft PO/MR error:", err);
    cartMessage.value = {
      type: "error",
      text: err?.message || __("Taslak belge oluşturulurken hata oluştu."),
    };
  } finally {
    cartSubmitting.value = false;
  }
}

function jumpToMaterialInPurchasing(itemCode: string, weekKey?: string | null) {
  activeTab.value = "purchasing";
  filters.quick_filter = "all";
  filters.search_query = "";
  openTraceabilityDrawer(itemCode, weekKey);
}

function toggleQuickFilter(qf: PurchasingQuickFilter) {
  if (activeTab.value !== "purchasing") activeTab.value = "purchasing";
  filters.quick_filter = filters.quick_filter === qf ? "all" : qf;
}

function addDemandScenario(itemCode: string, qty: number, week: string) {
  if (!itemCode || qty <= 0 || !week) return;
  whatIfDemands.value.push({
    id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    item_code: itemCode,
    qty: Number(qty),
    week,
  });
}

function removeDemandScenario(id: string) {
  whatIfDemands.value = whatIfDemands.value.filter((d) => d.id !== id);
}

function addSupplyShock(
  type: "release_bonded" | "delay_supply",
  itemCode: string,
  options: { qty?: number; target_week?: string; delay_weeks?: number }
) {
  if (!itemCode) return;
  whatIfShocks.value.push({
    id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    type,
    item_code: itemCode,
    qty: options.qty,
    target_week: options.target_week,
    delay_weeks: options.delay_weeks,
  });
}

function removeSupplyShock(id: string) {
  whatIfShocks.value = whatIfShocks.value.filter((s) => s.id !== id);
}

function resetWhatIf() {
  whatIfDemands.value = [];
  whatIfShocks.value = [];
  whatIfResult.value = null;
  whatIfError.value = null;
}

async function runWhatIfSimulation() {
  whatIfLoading.value = true;
  whatIfError.value = null;
  try {
    const res = await (window as any).frappe.call({
      method: "erpnextkta.kta_mrp.mrp_engine.cockpit.run_what_if_simulation",
      args: {
        demand_additions: JSON.stringify(
          whatIfDemands.value.map(({ item_code, qty, week }) => ({ item_code, qty, week }))
        ),
        supply_shocks: JSON.stringify(
          whatIfShocks.value.map(({ type, item_code, qty, target_week, delay_weeks }) => ({
            type,
            item_code,
            qty,
            target_week,
            delay_weeks,
          }))
        ),
        filters: serializeBackendFilters(),
      },
    });
    const d = res?.message ?? {};
    whatIfResult.value = {
      material_deltas: d.material_deltas ?? [],
      capacity_deltas: d.capacity_deltas ?? d.capacity_comparison ?? [],
      at_risk_orders: d.at_risk_orders ?? d.at_risk_sales_orders ?? [],
    };
  } catch (err: any) {
    console.error("What-If simulation error:", err);
    whatIfError.value = err?.message || __("Senaryo simülasyonu çalıştırılırken hata oluştu.");
  } finally {
    whatIfLoading.value = false;
  }
}

function handleFromDateChange() {
  if (!isCustomToDate.value) {
    filters.to_date = computeDefaultToDate(filters.from_date, settings.value.planning_horizon_days);
  }
  fetchCockpitSnapshot();
}

function handleToDateChange() {
  isCustomToDate.value = true;
  fetchCockpitSnapshot();
}

export function useCockpitState() {
  return {
    activeTab,
    purchasingViewMode,
    purchasingMetric,
    capacityViewMode,
    filters,
    isCustomToDate,
    loading,
    error,
    weeks,
    materials,
    capacityGroups,
    finishedItems,
    availableSuppliers,
    availableItemGroups,
    filteredMaterials,
    settings,
    kpis,
    isTraceabilityOpen,
    selectedMaterialCode,
    selectedWeekKey,
    selectedMaterialObj,
    traceabilityLoading,
    traceabilityError,
    traceabilityData,
    selectedCartCodes,
    cartQtyOverrides,
    cartItems,
    cartSubmitting,
    cartMessage,
    selectedCapacityGroupName,
    selectedCapacityItemCode,
    selectedCapacityWeekKey,
    isCapacityDetailOpen,
    whatIfDemands,
    whatIfShocks,
    whatIfLoading,
    whatIfError,
    whatIfResult,
    fetchCockpitSnapshot,
    openTraceabilityDrawer,
    closeTraceabilityDrawer,
    closeCapacityDetail,
    toggleCartSelection,
    setCartQty,
    selectAllVisibleForCart,
    addSingleMaterialToCart,
    clearCart,
    submitCartOrder,
    jumpToMaterialInPurchasing,
    toggleQuickFilter,
    addDemandScenario,
    removeDemandScenario,
    addSupplyShock,
    removeSupplyShock,
    resetWhatIf,
    runWhatIfSimulation,
    handleFromDateChange,
    handleToDateChange,
  };
}
