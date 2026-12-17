import type { WorkOrderViewMode } from "../types";

export function getWorkspaceHeaderTitle(
  view: WorkOrderViewMode,
  __: (...args: any[]) => string
): string {
  switch (view) {
    case "work_orders":
    case "operations":
      return __("Shopfloor Hub");
    case "confirmations":
      return __("Teyitler");
    case "work_cards":
      return __("Çalışma Kartları");
    case "line_transfers":
      return __("Hatlar Arası Transfer");
    case "reports":
      return __("Raporlar");
  }
}

export function getWorkspaceHeaderSubtitle(
  view: WorkOrderViewMode,
  __: (...args: any[]) => string
): string {
  switch (view) {
    case "work_orders":
    case "operations":
      return __("Gerçek Zamanlı İş Emri Yürütme ve Üretim Teyidi");
    case "confirmations":
      return __("Çoklu İş Emri Teyit İzleme ve Toplu Ters Kayıt Yönetimi");
    case "work_cards":
      return __("Alt Operasyon Analitiği ve Tüketim Mutabakatı");
    case "line_transfers":
      return __("Üretim Hatları Arası Serbest Stok ve Açık Karşılama Yönetimi");
    case "reports":
      return __("Üretim Teyitleri ve Saha Analiz Raporları");
  }
}
