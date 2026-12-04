import { useCockpitState, getOrderTimingInfo } from "./useCockpitState";

const __ = (...args: any[]) => (window as any).__(...args);

function downloadCsv(filename: string, rows: string[][]) {
  const csvContent = "\uFEFF" + rows.map((r) => r.join(";")).join("\r\n");
  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.setAttribute("download", filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(link.href);
}

function csvCell(val: unknown): string {
  const str = String(val ?? "");
  return `"${str.replace(/"/g, '""')}"`;
}

export function useCockpitExport() {
  const { filters, weeks, filteredMaterials, purchasingMetric, whatIfResult } =
    useCockpitState();

  function exportPurchasingExcel() {
    const viewLabelMap: Record<string, string> = {
      order: "Önerilen Sipariş",
      net: "Net İhtiyaç",
      gross: "Brüt İhtiyaç",
      projected: "Projeksiyon Bakiye",
    };
    const url = `/api/method/erpnextkta.kta_mrp.mrp_engine.service.export_material_requirements_excel?filters=${encodeURIComponent(
      JSON.stringify({
        from_date: filters.from_date,
        to_date: filters.to_date,
        weekly_view: viewLabelMap[purchasingMetric.value] || "Önerilen Sipariş",
        supplier: filters.supplier || undefined,
        item_group: filters.item_group || undefined,
      })
    )}`;
    window.open(url, "_blank");
  }

  function exportPurchasingCsv() {
    const metric = purchasingMetric.value;
    const weekCols = weeks.value ?? [];
    const headers = [
      csvCell(__("Hammadde Kodu")),
      csvCell(__("Hammadde Adı")),
      csvCell(__("Tedarikçi")),
      csvCell(__("Sipariş Zamanı")),
      csvCell(__("Fiziksel Stok")),
      csvCell(__("WO Rezerve")),
      csvCell(__("Serbest Stok")),
      csvCell(__("Açık PO")),
      csvCell(__("Yolda")),
      csvCell(__("Gümrüklemede")),
      csvCell(__("Antrepoda")),
      csvCell(__("Uyuşmazlık")),
      csvCell(__("Önerilen Sipariş Tutarı")),
      csvCell(__("Para Birimi")),
      ...weekCols.map((w) => csvCell(w.label || w.key)),
    ];

    const rows: string[][] = [headers];
    (filteredMaterials.value ?? []).forEach((m) => {
      const timing = getOrderTimingInfo(m);
      const row = [
        csvCell(m.item_code),
        csvCell(m.item_name),
        csvCell(m.supplier),
        csvCell(timing.label),
        String(m.actual_stock ?? 0),
        String(m.reserved_stock ?? 0),
        String(m.free_stock ?? 0),
        String(m.po_kalan_total ?? 0),
        String(m.yolda_total ?? 0),
        String(m.gumruklemede_total ?? 0),
        String(m.antrepoda_total ?? 0),
        String(m.uyusmazlikta_total ?? 0),
        String(m.order_amount ?? 0),
        csvCell(m.currency || ""),
        ...weekCols.map((w) => String(m.weeks?.[w.key]?.[metric] ?? 0)),
      ];
      rows.push(row);
    });

    const today = new Date().toISOString().split("T")[0];
    downloadCsv(`MRP_Kokpit_Satinalma_${today}.csv`, rows);
  }

  function exportWhatIfDeltaCsv() {
    const deltas = whatIfResult.value?.material_deltas ?? [];
    const headers = [
      csvCell(__("Hammadde Kodu")),
      csvCell(__("Hammadde Adı")),
      csvCell(__("Birim")),
      csvCell(__("Mevcut Sipariş")),
      csvCell(__("Senaryo Sipariş")),
      csvCell(__("Sipariş Farkı")),
      csvCell(__("Mevcut Net Eksik")),
      csvCell(__("Senaryo Net Eksik")),
      csvCell(__("Net Eksik Farkı")),
      csvCell(__("Mevcut İlk Eksik Hafta")),
      csvCell(__("Senaryo İlk Eksik Hafta")),
      csvCell(__("Etki Özeti")),
    ];

    const rows: string[][] = [headers];
    deltas.forEach((d) => {
      rows.push([
        csvCell(d.item_code),
        csvCell(d.item_name || ""),
        csvCell(d.uom || ""),
        String(d.baseline_order ?? 0),
        String(d.scenario_order ?? 0),
        String(d.order_delta ?? d.delta_order ?? 0),
        String(d.baseline_net ?? 0),
        String(d.scenario_net ?? 0),
        String(d.net_delta ?? d.delta_net ?? 0),
        csvCell(d.baseline_shortage_week || "-"),
        csvCell(d.scenario_shortage_week || "-"),
        csvCell(d.action_hint ? __(d.action_hint) : d.status_change ? __(d.status_change) : ""),
      ]);
    });

    const today = new Date().toISOString().split("T")[0];
    downloadCsv(`MRP_Senaryo_Fark_${today}.csv`, rows);
  }

  return {
    exportPurchasingExcel,
    exportPurchasingCsv,
    exportWhatIfDeltaCsv,
  };
}
