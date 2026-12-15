import { ref, reactive, computed, watch } from "vue";
import type {
  ActiveParentWorkOrderOption,
  CreateReworkWorkOrderPayload,
  CreateReworkWorkOrderResponse,
  OpenNonConformanceOption,
  ReworkDefaultsResponse,
  ReworkOperationInput,
  ReworkReason,
  ReworkScope,
  ReworkSourceStockResponse,
  ReworkWarehouseOption,
} from "../types";
import {
  DEFAULT_LEAD_DAYS,
  DEFAULT_REWORK_OPERATION,
  DEFAULT_REWORK_REASONS_BY_SCOPE,
  DEFAULT_REWORK_TIME_MINS,
  DEFAULT_REWORK_WORKSTATION,
  addDaysIsoDate,
  callFrappe,
  extractFrappeError,
  formatIsoDate,
  toReworkExtraItemPayloads,
  toReworkOperationPayloads,
  type EditableReworkExtraItem,
  type EditableReworkOperation,
  type LinkSearchOption,
} from "../utils/reworkHelpers";

export function useCreateReworkModal(
  getShow: () => boolean,
  __: (...args: any[]) => string,
  onCreated: (workOrderName: string) => void,
  onClose: () => void
) {
  let rowCounter = 0;
  const nextId = () => `rwk-${++rowCounter}`;

  const submitting = ref(false);
  const loadingDefaults = ref(false);
  const loadingItemMeta = ref(false);
  const loadingStock = ref(false);
  const errorMessage = ref<string | null>(null);
  const showDates = ref(false);
  const endDateManuallyEdited = ref(false);
  const leadDays = ref(DEFAULT_LEAD_DAYS);

  const company = ref("");
  const warehouses = ref<ReworkWarehouseOption[]>([]);
  const reasonsByScope = ref<Record<ReworkScope, ReworkReason[]>>({
    ...DEFAULT_REWORK_REASONS_BY_SCOPE,
  });
  const bomOperations = ref<ReworkOperationInput[]>([]);
  const defaultExtraWarehouse = ref("");
  const sourceStock = ref<ReworkSourceStockResponse | null>(null);

  const ncDropdownOpen = ref(false);
  const searchingNc = ref(false);
  const ncResults = ref<OpenNonConformanceOption[]>([]);
  const ncQuery = ref("");
  const selectedNcSubject = ref("");

  let ncTimer: ReturnType<typeof setTimeout> | null = null;
  let stockReqId = 0;
  let defaultsReqId = 0;
  let itemMetaReqId = 0;
  let ncSearchReqId = 0;

  const form = reactive({
    reworkScope: "Finished Good" as ReworkScope,
    reworkReason: "Quality Defect / Repair" as ReworkReason,
    nonConformance: "",
    parentWorkOrder: "",
    parentWorkOrderQty: null as number | null,
    itemCode: "",
    itemName: "",
    stockUom: "",
    qty: 1,
    sourceWarehouse: "",
    sourceBatch: "",
    fgWarehouse: "",
    plannedStartDate: "",
    plannedEndDate: "",
  });

  const operations = ref<EditableReworkOperation[]>([]);
  const extraItems = ref<EditableReworkExtraItem[]>([]);

  const allowedReasons = computed<ReworkReason[]>(
    () =>
      reasonsByScope.value[form.reworkScope] ||
      DEFAULT_REWORK_REASONS_BY_SCOPE[form.reworkScope]
  );
  const isNcRequired = computed(
    () => form.reworkReason === "Quality Defect / Repair"
  );

  function buildDefaultOperation(): EditableReworkOperation {
    return {
      id: nextId(),
      operation: DEFAULT_REWORK_OPERATION,
      workstation: DEFAULT_REWORK_WORKSTATION,
      time_in_mins: DEFAULT_REWORK_TIME_MINS,
      sequence_id: 1,
    };
  }

  function resetForm() {
    const today = formatIsoDate(new Date());
    ++stockReqId;
    ++itemMetaReqId;
    ++ncSearchReqId;
    if (ncTimer) clearTimeout(ncTimer);
    errorMessage.value = null;
    submitting.value = false;
    loadingItemMeta.value = false;
    loadingStock.value = false;
    searchingNc.value = false;
    showDates.value = false;
    endDateManuallyEdited.value = false;
    leadDays.value = DEFAULT_LEAD_DAYS;
    company.value = "";
    warehouses.value = [];
    bomOperations.value = [];
    defaultExtraWarehouse.value = "";
    sourceStock.value = null;
    ncQuery.value = "";
    selectedNcSubject.value = "";
    ncResults.value = [];
    ncDropdownOpen.value = false;

    Object.assign(form, {
      reworkScope: "Finished Good",
      reworkReason: "Quality Defect / Repair",
      nonConformance: "",
      parentWorkOrder: "",
      parentWorkOrderQty: null,
      itemCode: "",
      itemName: "",
      stockUom: "",
      qty: 1,
      sourceWarehouse: "",
      sourceBatch: "",
      fgWarehouse: "",
      plannedStartDate: today,
      plannedEndDate: addDaysIsoDate(today, DEFAULT_LEAD_DAYS),
    });
    operations.value = [buildDefaultOperation()];
    extraItems.value = [];
  }

  async function loadInitialDefaults() {
    const reqId = ++defaultsReqId;
    loadingDefaults.value = true;
    try {
      const res = await callFrappe<ReworkDefaultsResponse>(
        "erpnextkta.kta_shopfloor.api.get_rework_defaults",
        {}
      );
      if (reqId !== defaultsReqId || !res) return;
      company.value = res.company || "";
      warehouses.value = Array.isArray(res.warehouses) ? res.warehouses : [];
      if (res.reasons_by_scope) reasonsByScope.value = res.reasons_by_scope;
      if (res.source_warehouse && !form.sourceWarehouse) {
        form.sourceWarehouse = res.source_warehouse;
      }
      if (res.fg_warehouse && !form.fgWarehouse) {
        form.fgWarehouse = res.fg_warehouse;
      }
      defaultExtraWarehouse.value = res.wip_warehouse || "";
      if (res.default_operation && operations.value.length === 1) {
        operations.value = [
          {
            id: operations.value[0].id,
            operation:
              res.default_operation.operation || DEFAULT_REWORK_OPERATION,
            workstation:
              res.default_operation.workstation || DEFAULT_REWORK_WORKSTATION,
            time_in_mins:
              Number(res.default_operation.time_in_mins) ||
              DEFAULT_REWORK_TIME_MINS,
            sequence_id: 1,
          },
        ];
      }
    } catch (err) {
      console.error("get_rework_defaults error:", err);
    } finally {
      if (reqId === defaultsReqId) loadingDefaults.value = false;
    }
  }

  async function fetchSourceStock() {
    if (
      form.reworkScope !== "Finished Good" ||
      !form.itemCode ||
      !form.sourceWarehouse.trim()
    ) {
      sourceStock.value = null;
      return;
    }
    const reqId = ++stockReqId;
    loadingStock.value = true;
    try {
      const res = await callFrappe<ReworkSourceStockResponse>(
        "erpnextkta.kta_shopfloor.api.get_rework_source_stock",
        {
          item_code: form.itemCode,
          warehouse: form.sourceWarehouse.trim(),
          batch_no: form.sourceBatch || undefined,
        }
      );
      if (reqId !== stockReqId) return;
      sourceStock.value = res || null;
    } catch (err) {
      if (reqId === stockReqId) sourceStock.value = null;
      console.error("get_rework_source_stock error:", err);
    } finally {
      if (reqId === stockReqId) loadingStock.value = false;
    }
  }

  async function fetchItemDefaults(
    itemCode: string,
    targetCompany?: string,
    expectedScope?: ReworkScope
  ) {
    if (!itemCode) return;
    const reqId = ++itemMetaReqId;
    const targetScope = expectedScope || form.reworkScope;
    loadingItemMeta.value = true;
    try {
      const res = await callFrappe<ReworkDefaultsResponse>(
        "erpnextkta.kta_shopfloor.api.get_rework_defaults",
        { item_code: itemCode, company: targetCompany || company.value || undefined }
      );
      if (
        reqId !== itemMetaReqId ||
        !res ||
        form.itemCode !== itemCode ||
        form.reworkScope !== targetScope
      ) {
        return;
      }
      if (res.item_name) form.itemName = res.item_name;
      if (res.stock_uom) form.stockUom = res.stock_uom;
      if (res.wip_warehouse && !defaultExtraWarehouse.value) {
        defaultExtraWarehouse.value = res.wip_warehouse;
      }
      bomOperations.value = Array.isArray(res.bom_operations)
        ? res.bom_operations
        : [];
      const nextLead = Number(res.lead_days) || DEFAULT_LEAD_DAYS;
      leadDays.value = nextLead;
      if (!endDateManuallyEdited.value && form.plannedStartDate) {
        form.plannedEndDate = addDaysIsoDate(form.plannedStartDate, nextLead);
      }
    } catch (err) {
      if (reqId === itemMetaReqId) {
        console.error("fetchItemDefaults error:", err);
      }
    } finally {
      if (reqId === itemMetaReqId) loadingItemMeta.value = false;
    }
  }

  watch(getShow, (isOpen) => {
    if (isOpen) {
      resetForm();
      loadInitialDefaults();
    } else if (ncTimer) {
      clearTimeout(ncTimer);
    }
  });

  watch(
    () => form.reworkScope,
    (nextScope) => {
      errorMessage.value = null;
      const allowed =
        reasonsByScope.value[nextScope] ||
        DEFAULT_REWORK_REASONS_BY_SCOPE[nextScope];
      if (!allowed.includes(form.reworkReason)) form.reworkReason = allowed[0];
      if (nextScope === "Finished Good") {
        form.parentWorkOrder = "";
        form.parentWorkOrderQty = null;
        if (form.itemCode && form.sourceWarehouse) fetchSourceStock();
      } else {
        ++stockReqId;
        loadingStock.value = false;
        form.sourceBatch = "";
        sourceStock.value = null;
        if (!form.parentWorkOrder) {
          ++itemMetaReqId;
          loadingItemMeta.value = false;
          form.itemCode = "";
          form.itemName = "";
          form.stockUom = "";
          bomOperations.value = [];
        }
      }
    }
  );

  watch(
    () => form.plannedStartDate,
    (nextStart) => {
      if (!endDateManuallyEdited.value && nextStart) {
        form.plannedEndDate = addDaysIsoDate(nextStart, leadDays.value);
      }
    }
  );

  async function searchOpenNcs(query: string) {
    const reqId = ++ncSearchReqId;
    searchingNc.value = true;
    try {
      const res = await callFrappe<OpenNonConformanceOption[]>(
        "erpnextkta.kta_shopfloor.api.search_open_non_conformances",
        { query: query || "", limit: 20 }
      );
      if (reqId !== ncSearchReqId) return;
      ncResults.value = Array.isArray(res) ? res : [];
    } catch (err) {
      if (reqId !== ncSearchReqId) return;
      console.error("search_open_non_conformances error:", err);
      ncResults.value = [];
    } finally {
      if (reqId === ncSearchReqId) searchingNc.value = false;
    }
  }

  function triggerNcSearch(immediate = false) {
    ncDropdownOpen.value = true;
    if (ncTimer) clearTimeout(ncTimer);
    if (immediate) searchOpenNcs(ncQuery.value);
    else ncTimer = setTimeout(() => searchOpenNcs(ncQuery.value), 200);
  }

  function onNcInput() {
    if (form.nonConformance && ncQuery.value.trim() !== form.nonConformance) {
      form.nonConformance = "";
      selectedNcSubject.value = "";
    }
    triggerNcSearch();
  }

  function selectNc(opt: OpenNonConformanceOption) {
    ++ncSearchReqId;
    if (ncTimer) clearTimeout(ncTimer);
    searchingNc.value = false;
    form.nonConformance = opt.name;
    ncQuery.value = opt.name;
    selectedNcSubject.value = opt.subject || "";
    ncDropdownOpen.value = false;
  }

  function clearNc() {
    ++ncSearchReqId;
    if (ncTimer) clearTimeout(ncTimer);
    searchingNc.value = false;
    form.nonConformance = "";
    ncQuery.value = "";
    selectedNcSubject.value = "";
    ncResults.value = [];
    ncDropdownOpen.value = false;
  }

  function handleNcBlur() {
    setTimeout(() => {
      ncDropdownOpen.value = false;
    }, 150);
  }

  async function handleSelectFgItem(opt: LinkSearchOption) {
    form.itemCode = opt.value;
    form.itemName = opt.label || opt.description || "";
    form.sourceBatch = "";
    await fetchItemDefaults(opt.value, undefined, "Finished Good");
    if (form.itemCode === opt.value && form.reworkScope === "Finished Good") {
      await fetchSourceStock();
    }
  }

  function handleClearFgItem() {
    ++itemMetaReqId;
    ++stockReqId;
    loadingItemMeta.value = false;
    loadingStock.value = false;
    form.itemCode = "";
    form.itemName = "";
    form.stockUom = "";
    form.sourceBatch = "";
    bomOperations.value = [];
    sourceStock.value = null;
  }

  function handleSourceWarehouseChange(wh: string) {
    form.sourceWarehouse = wh;
    form.sourceBatch = "";
    fetchSourceStock();
  }

  function handleSourceBatchChange(batch: string) {
    form.sourceBatch = batch;
    fetchSourceStock();
  }

  async function handleSelectParentWo(wo: ActiveParentWorkOrderOption) {
    form.parentWorkOrder = wo.name;
    form.parentWorkOrderQty = Number(wo.qty) || null;
    form.itemCode = wo.production_item;
    form.itemName = wo.item_name || wo.production_item;
    form.stockUom = wo.stock_uom || "";
    if (wo.wip_warehouse) defaultExtraWarehouse.value = wo.wip_warehouse;
    if (wo.fg_warehouse) form.fgWarehouse = wo.fg_warehouse;
    await fetchItemDefaults(
      wo.production_item,
      wo.company || undefined,
      "In-Process (WIP)"
    );
  }

  function handleClearParentWo() {
    ++itemMetaReqId;
    loadingItemMeta.value = false;
    form.parentWorkOrder = "";
    form.parentWorkOrderQty = null;
    form.itemCode = "";
    form.itemName = "";
    form.stockUom = "";
    bomOperations.value = [];
  }

  function syncExtraItemOperations() {
    const validOps = new Set(
      operations.value.map((o) => o.operation.trim()).filter(Boolean)
    );
    const fallback =
      operations.value[0]?.operation.trim() || DEFAULT_REWORK_OPERATION;
    extraItems.value = extraItems.value.map((row) =>
      validOps.has(row.operation.trim()) ? row : { ...row, operation: fallback }
    );
  }

  function addBomOp(bomOp: ReworkOperationInput) {
    operations.value.push({
      id: nextId(),
      operation: bomOp.operation,
      workstation: bomOp.workstation || "",
      time_in_mins: Number(bomOp.time_in_mins) || DEFAULT_REWORK_TIME_MINS,
      description: bomOp.description || "",
    });
  }

  function addCustomOp() {
    operations.value.push({
      id: nextId(),
      operation: "",
      workstation: "",
      time_in_mins: 15,
    });
  }

  function removeOp(id: string) {
    if (operations.value.length <= 1) return;
    const idx = operations.value.findIndex((row) => row.id === id);
    if (idx === -1) return;
    operations.value.splice(idx, 1);
    syncExtraItemOperations();
  }

  function updateOp(id: string, patch: Partial<EditableReworkOperation>) {
    const row = operations.value.find((item) => item.id === id);
    if (!row) return;
    Object.assign(row, patch);
    syncExtraItemOperations();
  }

  function addExtraItem() {
    extraItems.value.push({
      id: nextId(),
      item_code: "",
      item_name: "",
      stock_uom: "",
      qty: 1,
      source_warehouse: defaultExtraWarehouse.value || "",
      operation: operations.value[0]?.operation || DEFAULT_REWORK_OPERATION,
    });
  }

  function removeExtraItem(id: string) {
    const idx = extraItems.value.findIndex((row) => row.id === id);
    if (idx === -1) return;
    extraItems.value.splice(idx, 1);
  }

  function updateExtraItem(
    id: string,
    patch: Partial<EditableReworkExtraItem>
  ) {
    const row = extraItems.value.find((item) => item.id === id);
    if (!row) return;
    Object.assign(row, patch);
  }

  function validateForm(): string | null {
    const ncValue = (form.nonConformance || ncQuery.value).trim();
    if (isNcRequired.value && !ncValue) {
      return __(
        "Kalite Hatası / Tamir modunda Uygunsuzluk (NC) seçimi zorunludur."
      );
    }
    if (form.reworkScope === "In-Process (WIP)") {
      if (!form.parentWorkOrder.trim())
        return __("Lütfen bir Ana İş Emri seçin.");
    } else {
      if (!form.itemCode.trim()) return __("Lütfen bir mamul seçin.");
      if (!form.sourceWarehouse.trim())
        return __("Lütfen kaynak depo seçin.");
      if (!form.fgWarehouse.trim()) return __("Lütfen hedef depo seçin.");
    }
    if (!(Number(form.qty) > 0))
      return __("Miktar sıfırdan büyük olmalıdır.");
    if (operations.value.length === 0)
      return __("En az bir operasyon eklenmelidir.");
    for (const op of operations.value) {
      if (
        !op.operation.trim() ||
        !String(op.workstation || "").trim() ||
        !(Number(op.time_in_mins) > 0)
      ) {
        return __(
          "Tüm operasyon satırlarında Operasyon, İş İstasyonu ve Süre (> 0) dolu olmalıdır."
        );
      }
    }
    for (const row of extraItems.value) {
      if (
        !row.item_code.trim() ||
        !(Number(row.qty) > 0) ||
        !row.source_warehouse.trim()
      ) {
        return __(
          "Ek hammadde satırlarında Hammadde, Miktar (> 0) ve Kaynak Depo zorunludur."
        );
      }
    }
    return null;
  }

  async function handleSubmit() {
    if (submitting.value || loadingItemMeta.value) return;
    const validationErr = validateForm();
    if (validationErr) {
      errorMessage.value = validationErr;
      return;
    }

    submitting.value = true;
    errorMessage.value = null;
    try {
      const ncValue = (form.nonConformance || ncQuery.value).trim();
      const payload: CreateReworkWorkOrderPayload = {
        rework_scope: form.reworkScope,
        rework_reason: form.reworkReason,
        qty: Number(form.qty),
        operations: toReworkOperationPayloads(operations.value),
        extra_items: toReworkExtraItemPayloads(extraItems.value),
        ...(ncValue ? { non_conformance: ncValue } : {}),
        ...(form.plannedStartDate
          ? { planned_start_date: form.plannedStartDate }
          : {}),
        ...(endDateManuallyEdited.value && form.plannedEndDate
          ? { planned_end_date: form.plannedEndDate }
          : {}),
        ...(company.value ? { company: company.value } : {}),
      };
      if (form.reworkScope === "In-Process (WIP)") {
        payload.parent_work_order = form.parentWorkOrder.trim();
        payload.item_code = form.itemCode.trim();
      } else {
        payload.item_code = form.itemCode.trim();
        payload.source_warehouse = form.sourceWarehouse.trim();
        payload.fg_warehouse = form.fgWarehouse.trim();
        if (form.sourceBatch) payload.source_batch = form.sourceBatch;
      }

      const res = await callFrappe<CreateReworkWorkOrderResponse>(
        "erpnextkta.kta_shopfloor.api.create_rework_work_order",
        payload
      );
      if (!res?.name) throw new Error(__("Rework İş Emri oluşturulamadı."));
      (window as any).frappe?.show_alert?.({
        message: __("Taslak Rework İş Emri Oluşturuldu: {0}", [res.name]),
        indicator: "green",
      });
      onCreated(res.name);
      onClose();
    } catch (err: any) {
      console.error("create_rework_work_order error:", err);
      errorMessage.value = extractFrappeError(
        err,
        __("Rework İş Emri oluşturulurken bir hata oluştu.")
      );
    } finally {
      submitting.value = false;
    }
  }

  function cleanupTimers() {
    if (ncTimer) clearTimeout(ncTimer);
  }

  return {
    submitting,
    loadingDefaults,
    loadingItemMeta,
    loadingStock,
    errorMessage,
    showDates,
    endDateManuallyEdited,
    company,
    warehouses,
    bomOperations,
    sourceStock,
    ncDropdownOpen,
    searchingNc,
    ncResults,
    ncQuery,
    selectedNcSubject,
    form,
    operations,
    extraItems,
    allowedReasons,
    isNcRequired,
    triggerNcSearch,
    onNcInput,
    selectNc,
    clearNc,
    handleNcBlur,
    handleSelectFgItem,
    handleClearFgItem,
    handleSourceWarehouseChange,
    handleSourceBatchChange,
    handleSelectParentWo,
    handleClearParentWo,
    addBomOp,
    addCustomOp,
    removeOp,
    updateOp,
    addExtraItem,
    removeExtraItem,
    updateExtraItem,
    handleSubmit,
    cleanupTimers,
  };
}
