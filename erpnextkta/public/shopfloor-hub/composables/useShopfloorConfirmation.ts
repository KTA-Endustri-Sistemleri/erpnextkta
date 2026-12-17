import type { Ref } from "vue";
import { callFrappe } from "../utils/reworkHelpers";
import type {
  ConfirmationResponse,
  MaterialShortageCheckResponse,
  MaterialShortageItem,
  MaterialStagingResponse,
  MaterialTransferItem,
  OperationInfo,
  WorkOrderContext,
} from "../types";

export interface UseShopfloorConfirmationOptions {
  context: Ref<WorkOrderContext | null>;
  selectedOperation: Ref<OperationInfo | null>;
  yieldQty: Ref<number>;
  isFinalConfirmation: Ref<boolean>;
  submitting: Ref<boolean>;
  stagingSubmitting: Ref<boolean>;
  showStagingModal: Ref<boolean>;
  currentShortages: Ref<MaterialShortageItem[]>;
  errorMessage: Ref<string | null>;
  successResult: Ref<ConfirmationResponse | null>;
  refreshCurrentContext: () => Promise<void>;
  __: (...args: any[]) => string;
}

export function useShopfloorConfirmation(opts: UseShopfloorConfirmationOptions) {
  const {
    context,
    selectedOperation,
    yieldQty,
    isFinalConfirmation,
    submitting,
    stagingSubmitting,
    showStagingModal,
    currentShortages,
    errorMessage,
    successResult,
    refreshCurrentContext,
    __,
  } = opts;

  async function executeConfirmation(qty: number) {
    if (!context.value || !selectedOperation.value) return;
    submitting.value = true;
    errorMessage.value = null;
    successResult.value = null;
    try {
      const payload = {
        work_order: context.value.work_order,
        operation: selectedOperation.value.operation,
        job_card: selectedOperation.value.job_card || null,
        yield_qty: qty,
        is_final_confirmation: isFinalConfirmation.value ? 1 : 0,
      };
      let res: ConfirmationResponse | null = null;
      try {
        res = await callFrappe<ConfirmationResponse>(
          "erpnextkta.kta_shopfloor.api.submit_production_confirmation",
          { payload }
        );
      } catch {
        res = await callFrappe<ConfirmationResponse>(
          "erpnextkta.kta_shopfloor.api.submit_co11n_confirmation",
          { payload }
        );
      }
      if (res && res.success) {
        successResult.value = res;
        (window as any).frappe?.show_alert?.({
          message: __("Teyit Başarıyla Kaydedildi: {0}", [res.confirmation]),
          indicator: "green",
        });
        if (Array.isArray(res.warnings) && res.warnings.length > 0) {
          res.warnings.forEach((msg) => {
            (window as any).frappe?.show_alert?.({ message: msg, indicator: "orange" });
          });
        }
        await refreshCurrentContext();
      } else {
        throw new Error(__("Teyit işlemi başarısız oldu."));
      }
    } catch (err: any) {
      console.error("executeConfirmation error:", err);
      errorMessage.value =
        err?.message || err?._server_messages || __("Teyit işlemi sırasında bir hata oluştu.");
    } finally {
      submitting.value = false;
    }
  }

  async function submitConfirmation() {
    if (!context.value || !selectedOperation.value) {
      errorMessage.value = __("Lütfen önce bir İş Emri ve Operasyon seçin.");
      return;
    }
    const qty = Number(yieldQty.value);
    if (isNaN(qty) || qty <= 0) {
      errorMessage.value = __("Sağlam Miktar sıfırdan büyük bir sayı olmalıdır.");
      return;
    }
    submitting.value = true;
    errorMessage.value = null;
    successResult.value = null;
    try {
      const check = await callFrappe<MaterialShortageCheckResponse>(
        "erpnextkta.kta_shopfloor.api.check_confirmation_materials",
        {
          work_order: context.value.work_order,
          operation: selectedOperation.value.operation,
          yield_qty: qty,
          is_final_confirmation: isFinalConfirmation.value ? 1 : 0,
        }
      );
      if (check?.has_shortage && Array.isArray(check.shortages) && check.shortages.length > 0) {
        currentShortages.value = check.shortages;
        showStagingModal.value = true;
        submitting.value = false;
        return;
      }
    } catch (checkErr: any) {
      console.error("check_confirmation_materials error:", checkErr);
      errorMessage.value =
        checkErr?.message || checkErr?._server_messages || __("Malzeme kontrolü sırasında hata oluştu.");
      submitting.value = false;
      return;
    }
    await executeConfirmation(qty);
  }

  async function handleConfirmStage(
    transfers: MaterialTransferItem[],
    allowReservedOverride: boolean
  ) {
    if (!context.value || !selectedOperation.value) return;
    const qty = Number(yieldQty.value);
    stagingSubmitting.value = true;
    errorMessage.value = null;
    try {
      const res = await callFrappe<MaterialStagingResponse>(
        "erpnextkta.kta_shopfloor.api.stage_confirmation_materials",
        {
          work_order: context.value.work_order,
          transfers,
          allow_reserved_override: allowReservedOverride ? 1 : 0,
        }
      );
      if (res && res.success) {
        showStagingModal.value = false;
        (window as any).frappe?.show_alert?.({
          message: __("Hatlar Arası Transfer Yapıldı: {0}", [res.stock_entry]),
          indicator: "blue",
        });
        await executeConfirmation(qty);
      } else {
        throw new Error(res?.message || __("Hat ikmali transferi gerçekleştirilemedi."));
      }
    } catch (err: any) {
      console.error("handleConfirmStage error:", err);
      errorMessage.value =
        err?.message || err?._server_messages || __("Hat ikmali transferi sırasında bir hata oluştu.");
    } finally {
      stagingSubmitting.value = false;
    }
  }

  return { submitConfirmation, handleConfirmStage };
}
