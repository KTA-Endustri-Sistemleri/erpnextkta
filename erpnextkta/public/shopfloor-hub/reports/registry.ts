import { markRaw } from "vue";
import OperationCompletionReport from "../components/reports/OperationCompletionReport.vue";
import MaterialShortageReport from "../components/reports/MaterialShortageReport.vue";
import WipValuationReport from "../components/reports/WipValuationReport.vue";
import {
  MANUFACTURING_HUB_ROLES,
  WIP_VALUATION_ROLES,
  canAccessManufacturingHub,
  userHasAnyRole,
} from "./wipValuationFormatters";
import type { ReportDefinition } from "../types";

export { canAccessManufacturingHub };

export const REPORT_CATALOG: ReportDefinition[] = [
  {
    id: "operation_completion",
    title: "İş Emri Operasyon Tamamlanma Özeti",
    description:
      "Aktif iş emirlerinde teyit edilmiş tamamlanan ve kısmi operasyonların durumu, son onay bilgisi ve fiş detayları.",
    category: "Üretim Teyitleri",
    icon: "✅",
    allowedRoles: [...MANUFACTURING_HUB_ROLES],
    component: markRaw(OperationCompletionReport),
  },
  {
    id: "material_shortage",
    title: "Eksik Malzeme ile Açılan İş Emirleri",
    description:
      "Eksik hammadde ile serbest bırakılmış aktif iş emirlerinin canlı stok karşılama durumu, eksik kalemleri ve depo detayları.",
    category: "Malzeme ve Stok",
    icon: "⚠️",
    allowedRoles: [...MANUFACTURING_HUB_ROLES],
    component: markRaw(MaterialShortageReport),
  },
  {
    id: "wip_valuation",
    title: "KTA WIP Valuation Report",
    description:
      "Work Order GL-exact WIP valuation, 151/710.20 account reconciliation, 3-level operation/material breakdown, and 2D Pivot Excel export.",
    category: "Maliyet ve Muhasebe",
    icon: "💰",
    allowedRoles: [...WIP_VALUATION_ROLES],
    component: markRaw(WipValuationReport),
  },
];

export function getVisibleReports(): ReportDefinition[] {
  return REPORT_CATALOG.filter((report) => userHasAnyRole(report.allowedRoles));
}

export function getReportById(id: string): ReportDefinition | null {
  return REPORT_CATALOG.find((report) => report.id === id) || null;
}
