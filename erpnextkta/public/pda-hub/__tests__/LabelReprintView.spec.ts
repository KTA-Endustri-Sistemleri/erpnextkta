import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { mount, flushPromises } from "@vue/test-utils";
import LabelReprintView from "../views/LabelReprintView.vue";
import type { LabelReprintLookupResult, PrintableBoxRow } from "../types";

vi.mock("../../line-replenishment-pda/utils/audio", () => ({
  playBeep: vi.fn(() => Promise.resolve()),
}));

import { playBeep } from "../../line-replenishment-pda/utils/audio";

function makeBoxRow(overrides: Partial<PrintableBoxRow> = {}): PrintableBoxRow {
  return {
    item_code: "ITEM-001",
    item_name: "Test Kablo",
    stock_uom: "Nos",
    batch_no: "KTA26112101",
    base_lot: "KTA2611",
    is_standard_batch: true,
    warehouse: "170-W1F-01-01 - KTA",
    qty: 250,
    expiry_date: "2027-12-31",
    label_name: "LBL-0001",
    label_type: "Depo Giriş Etiketi",
    quality_ref: null,
    print_count: 1,
    last_printed_at: "2026-12-17 10:00:00",
    has_label_record: true,
    ...overrides,
  };
}

function makeLookupResult(
  overrides: Partial<LabelReprintLookupResult> = {},
): LabelReprintLookupResult {
  return {
    scope: "warehouse",
    title: "170-W1F-01-01",
    subtitle: "170-W1F-01-01 - KTA · KTA",
    warehouse: "170-W1F-01-01 - KTA",
    warehouse_name: "170-W1F-01-01",
    company: "KTA",
    item_code: null,
    item_name: null,
    batch_no: null,
    printer_configured: true,
    printer_name: "ZEBRA-AMBAR-01",
    boxes: [
      makeBoxRow({
        item_code: "ITEM-001",
        item_name: "Test Kablo",
        batch_no: "KTA26112101",
        qty: 250,
        print_count: 1,
      }),
      makeBoxRow({
        item_code: "ITEM-002",
        item_name: "Test Konnektör",
        batch_no: "KTA26112202",
        qty: 100,
        label_name: null,
        label_type: "İş Emri Etiketi",
        print_count: 0,
        last_printed_at: null,
        has_label_record: false,
      }),
    ],
    non_batch_items: [
      {
        item_code: "ITEM-NB-1",
        item_name: "Partisiz Bant",
        stock_uom: "Meter",
        warehouse: "170-W1F-01-01 - KTA",
        qty: 50,
      },
    ],
    ...overrides,
  };
}

describe("LabelReprintView.vue", () => {
  beforeEach(() => {
    window.__ = (s: string, args?: any[]) => {
      if (!args || !args.length) return s;
      return args.reduce(
        (acc, val, idx) => acc.replace(`{${idx}}`, String(val)),
        s,
      );
    };
    window.frappe = {
      call: vi.fn(),
      show_alert: vi.fn(),
      msgprint: vi.fn(),
      confirm: vi.fn(),
    } as any;
    vi.clearAllMocks();
    document.body.innerHTML = "";
  });

  afterEach(() => {
    vi.restoreAllMocks();
    document.body.innerHTML = "";
  });

  it("renders initial empty hint, scans a warehouse barcode, and displays boxes and non_batch_items notice", async () => {
    const lookupRes = makeLookupResult();
    const callMock = vi.fn(async (opts: any) => {
      if (opts.method.endsWith("pda_list_printable_boxes")) {
        return { message: lookupRes };
      }
      return { message: {} };
    });
    window.frappe.call = callMock;

    const wrapper = mount(LabelReprintView);
    expect(wrapper.find('[data-testid="reprint-empty-hint"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="reprint-results-card"]').exists()).toBe(false);

    const scanInput = wrapper.find("#pda-barcode-input");
    await scanInput.setValue("170-W1F-01-01");
    await scanInput.trigger("keydown.enter");
    await flushPromises();

    expect(callMock).toHaveBeenCalledWith(
      expect.objectContaining({
        method: "erpnextkta.kta_stock.services.pda_service.pda_list_printable_boxes",
        type: "GET",
        args: { barcode: "170-W1F-01-01" },
      }),
    );
    expect(playBeep).toHaveBeenCalledWith(true);
    expect(wrapper.find('[data-testid="reprint-empty-hint"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="reprint-no-printer-banner"]').exists()).toBe(false);

    const resultsCard = wrapper.find('[data-testid="reprint-results-card"]');
    expect(resultsCard.exists()).toBe(true);
    expect(resultsCard.text()).toContain("Depo / Raf");
    expect(resultsCard.text()).toContain("170-W1F-01-01");
    expect(resultsCard.text()).toContain("2 Koli");
    expect(wrapper.find('[data-testid="reprint-box-row-0"]').text()).toContain("KTA26112101");
    expect(wrapper.find('[data-testid="reprint-box-row-0"]').text()).toContain("1 kez basıldı");
    expect(wrapper.find('[data-testid="reprint-box-row-1"]').text()).toContain("KTA26112202");
    expect(wrapper.find('[data-testid="reprint-box-row-1"]').text()).toContain("Yeni Kayıt");

    const nonBatchSection = wrapper.find('[data-testid="reprint-non-batch-section"]');
    expect(nonBatchSection.exists()).toBe(true);
    expect(nonBatchSection.text()).toContain("Parti takibi olmayan ürünler için koli etiketi basılamaz.");
    expect(nonBatchSection.text()).toContain("ITEM-NB-1");
    expect(nonBatchSection.text()).toContain("Partisiz Bant");
    wrapper.unmount();
  });

  it("preserves checked boxes across quick filtering and toggles only visible rows with Tümünü Seç", async () => {
    const lookupRes = makeLookupResult({
      boxes: [
        makeBoxRow({ item_code: "ITEM-A", item_name: "Alpha Kablo", batch_no: "KTA26110001" }),
        makeBoxRow({ item_code: "ITEM-B", item_name: "Beta Soket", batch_no: "KTA26110002" }),
        makeBoxRow({ item_code: "ITEM-B", item_name: "Beta Soket", batch_no: "KTA26110003" }),
      ],
      non_batch_items: [],
    });
    window.frappe.call = vi.fn().mockResolvedValueOnce({ message: lookupRes });

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    // Check first row (ITEM-A / KTA26110001)
    await wrapper.find('[data-testid="reprint-checkbox-0"]').setValue(true);
    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 1 Koli");

    // Filter to ITEM-B -> only 2 rows visible, hidden ITEM-A remains selected
    const filterInput = wrapper.find('[data-testid="reprint-filter-input"]');
    await filterInput.setValue("ITEM-B");
    expect(wrapper.findAll('[data-testid^="reprint-box-row-"]')).toHaveLength(2);
    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 1 Koli");

    const selectAllBtn = wrapper.find('[data-testid="reprint-select-all-btn"]');
    expect(selectAllBtn.text()).toContain("Tümünü Seç (2)");

    // Select all visible (adds 2 visible rows -> total 3)
    await selectAllBtn.trigger("click");
    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 3 Koli");
    expect(selectAllBtn.text()).toContain("Seçimi Temizle");

    // Toggle again -> clears ONLY the 2 visible ITEM-B rows, preserving hidden ITEM-A!
    await selectAllBtn.trigger("click");
    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 1 Koli");

    // Clear filter -> ITEM-A checkbox is still checked, others are unchecked
    await filterInput.setValue("");
    expect(wrapper.findAll('[data-testid^="reprint-box-row-"]')).toHaveLength(3);
    expect((wrapper.find('[data-testid="reprint-checkbox-0"]').element as HTMLInputElement).checked).toBe(true);
    expect((wrapper.find('[data-testid="reprint-checkbox-1"]').element as HTMLInputElement).checked).toBe(false);
    expect((wrapper.find('[data-testid="reprint-checkbox-2"]').element as HTMLInputElement).checked).toBe(false);
    wrapper.unmount();
  });

  it("reprints a single box on row Bas confirmation, increments print_count, and shows success banner", async () => {
    const lookupRes = makeLookupResult({
      boxes: [
        makeBoxRow({
          item_code: "ITEM-001",
          batch_no: "KTA26112101",
          print_count: 1,
          has_label_record: true,
        }),
        makeBoxRow({
          item_code: "ITEM-002",
          batch_no: "KTA26112202",
          label_name: null,
          label_type: "Depo Giriş Etiketi",
          print_count: 0,
          has_label_record: false,
        }),
      ],
    });
    const callMock = vi.fn(async (opts: any) => {
      if (opts.method.endsWith("pda_list_printable_boxes")) {
        return { message: lookupRes };
      }
      if (opts.method.endsWith("pda_reprint_box_labels")) {
        return {
          message: {
            ok: true,
            queued_count: 1,
            label_names: ["LBL-NEW-02"],
            printed_boxes: [
              {
                item_code: "ITEM-002",
                batch_no: "KTA26112202",
                warehouse: "170-W1F-01-01 - KTA",
                qty: 250,
                label_name: "LBL-NEW-02",
                label_type: "İş Emri Etiketi",
                created: true,
              },
            ],
            printed_by: "ali@example.com",
          },
        };
      }
      return { message: {} };
    });
    window.frappe.call = callMock;

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    // Click single print on row 1 (which initially has print_count=0 and has_label_record=false)
    await wrapper.find('[data-testid="reprint-single-btn-1"]').trigger("click");
    const modal = document.body.querySelector('[data-testid="reprint-confirm-modal"]');
    expect(modal).not.toBeNull();
    expect(modal?.textContent).toContain("KTA26112202");
    expect(modal?.textContent).toContain("Etiketi Bas");

    (document.body.querySelector('[data-testid="reprint-confirm-submit-btn"]') as HTMLElement).click();
    await flushPromises();

    expect(callMock).toHaveBeenCalledWith(
      expect.objectContaining({
        method: "erpnextkta.kta_stock.services.pda_service.pda_reprint_box_labels",
        args: {
          boxes: [
            {
              item_code: "ITEM-002",
              batch_no: "KTA26112202",
              warehouse: "170-W1F-01-01 - KTA",
            },
          ],
        },
        freeze: true,
        quiet: true,
      }),
    );
    expect(document.body.querySelector('[data-testid="reprint-confirm-modal"]')).toBeNull();
    expect(playBeep).toHaveBeenLastCalledWith(true);
    expect(window.frappe.show_alert).toHaveBeenCalledWith(
      expect.objectContaining({ indicator: "green" }),
    );

    const successBanner = wrapper.find('[data-testid="reprint-success-banner"]');
    expect(successBanner.exists()).toBe(true);
    expect(successBanner.text()).toContain("1 etiket Zebra yazıcı kuyruğuna gönderildi.");
    expect(successBanner.text()).toContain("KTA26112202");

    // Shelf list remains rendered and row 1 metadata is updated
    expect(wrapper.find('[data-testid="reprint-results-card"]').exists()).toBe(true);
    const updatedRow1 = wrapper.find('[data-testid="reprint-box-row-1"]');
    expect(updatedRow1.text()).toContain("1 kez basıldı");
    expect(updatedRow1.text()).toContain("İş Emri Etiketi");
    expect(updatedRow1.text()).not.toContain("Yeni Kayıt");
    wrapper.unmount();
  });

  it("selects 2 boxes via checkboxes, lists both in confirm modal, sends 1 POST request, and clears selection", async () => {
    const lookupRes = makeLookupResult({
      boxes: [
        makeBoxRow({ item_code: "ITEM-001", batch_no: "KTA26112101", qty: 250 }),
        makeBoxRow({ item_code: "ITEM-002", batch_no: "KTA26112202", qty: 100 }),
      ],
    });
    const callMock = vi.fn(async (opts: any) => {
      if (opts.method.endsWith("pda_list_printable_boxes")) {
        return { message: lookupRes };
      }
      if (opts.method.endsWith("pda_reprint_box_labels")) {
        return {
          message: {
            ok: true,
            queued_count: 2,
            label_names: ["LBL-0001", "LBL-0002"],
            printed_boxes: [
              {
                item_code: "ITEM-001",
                batch_no: "KTA26112101",
                warehouse: "170-W1F-01-01 - KTA",
                qty: 250,
                label_name: "LBL-0001",
                label_type: "Depo Giriş Etiketi",
                created: false,
              },
              {
                item_code: "ITEM-002",
                batch_no: "KTA26112202",
                warehouse: "170-W1F-01-01 - KTA",
                qty: 100,
                label_name: "LBL-0002",
                label_type: "Depo Giriş Etiketi",
                created: false,
              },
            ],
            printed_by: "ali@example.com",
          },
        };
      }
      return { message: {} };
    });
    window.frappe.call = callMock;

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    await wrapper.find('[data-testid="reprint-checkbox-0"]').setValue(true);
    await wrapper.find('[data-testid="reprint-checkbox-1"]').setValue(true);

    const bulkBtn = wrapper.find('[data-testid="reprint-bulk-submit-btn"]');
    expect(bulkBtn.exists()).toBe(true);
    expect(bulkBtn.text()).toContain("Seçili 2 Koliyi Yazdır");

    await bulkBtn.trigger("click");
    const modal = document.body.querySelector('[data-testid="reprint-confirm-modal"]');
    expect(modal).not.toBeNull();
    expect(modal?.textContent).toContain("KTA26112101");
    expect(modal?.textContent).toContain("KTA26112202");
    expect(modal?.textContent).toContain("Etiketleri Bas (2)");

    (document.body.querySelector('[data-testid="reprint-confirm-submit-btn"]') as HTMLElement).click();
    await flushPromises();

    const reprintCalls = callMock.mock.calls.filter(([opts]: any[]) =>
      opts.method.endsWith("pda_reprint_box_labels"),
    );
    expect(reprintCalls).toHaveLength(1);
    expect(reprintCalls[0][0].args.boxes).toEqual([
      {
        item_code: "ITEM-001",
        batch_no: "KTA26112101",
        warehouse: "170-W1F-01-01 - KTA",
      },
      {
        item_code: "ITEM-002",
        batch_no: "KTA26112202",
        warehouse: "170-W1F-01-01 - KTA",
      },
    ]);

    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 0 Koli");
    expect(wrapper.find('[data-testid="reprint-bulk-footer"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="reprint-success-banner"]').text()).toContain(
      "2 etiket Zebra yazıcı kuyruğuna gönderildi.",
    );
    wrapper.unmount();
  });

  it("shows missing printer warning when printer_configured is false and emits open-settings on button click", async () => {
    const lookupRes = makeLookupResult({
      printer_configured: false,
      printer_name: null,
    });
    window.frappe.call = vi.fn().mockResolvedValueOnce({ message: lookupRes });

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    const banner = wrapper.find('[data-testid="reprint-no-printer-banner"]');
    expect(banner.exists()).toBe(true);
    const settingsBtn = wrapper.find('[data-testid="reprint-open-settings-btn"]');
    expect(settingsBtn.exists()).toBe(true);

    await settingsBtn.trigger("click");
    expect(wrapper.emitted("open-settings")).toHaveLength(1);
    wrapper.unmount();
  });

  it("shows error feedback and preserves checkbox selections when pda_reprint_box_labels fails", async () => {
    const lookupRes = makeLookupResult();
    window.frappe.call = vi.fn(async (opts: any) => {
      if (opts.method.endsWith("pda_list_printable_boxes")) {
        return { message: lookupRes };
      }
      throw new Error("Zebra yazıcı bağlantısı kurulamadı.");
    });

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    await wrapper.find('[data-testid="reprint-checkbox-0"]').setValue(true);
    await wrapper.find('[data-testid="reprint-checkbox-1"]').setValue(true);
    await wrapper.find('[data-testid="reprint-bulk-submit-btn"]').trigger("click");

    (document.body.querySelector('[data-testid="reprint-confirm-submit-btn"]') as HTMLElement).click();
    await flushPromises();

    expect(playBeep).toHaveBeenLastCalledWith(false);
    expect(document.body.querySelector('[data-testid="reprint-confirm-modal"]')).toBeNull();
    expect(wrapper.find('[data-testid="scan-feedback"]').text()).toContain(
      "Zebra yazıcı bağlantısı kurulamadı.",
    );
    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 2 Koli");
    expect((wrapper.find('[data-testid="reprint-checkbox-0"]').element as HTMLInputElement).checked).toBe(true);
    expect((wrapper.find('[data-testid="reprint-checkbox-1"]').element as HTMLInputElement).checked).toBe(true);
    wrapper.unmount();
  });

  it("closes the confirmation modal when Escape key is pressed", async () => {
    const lookupRes = makeLookupResult();
    window.frappe.call = vi.fn().mockResolvedValueOnce({ message: lookupRes });

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    await wrapper.find('[data-testid="reprint-single-btn-0"]').trigger("click");
    expect(document.body.querySelector('[data-testid="reprint-confirm-modal"]')).not.toBeNull();

    window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    await flushPromises();

    expect(document.body.querySelector('[data-testid="reprint-confirm-modal"]')).toBeNull();
    wrapper.unmount();
  });

  it("closes modal on Vazgeç without printing and clears all selections via footer Seçimi Temizle", async () => {
    const lookupRes = makeLookupResult();
    const callMock = vi.fn().mockResolvedValueOnce({ message: lookupRes });
    window.frappe.call = callMock;

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("170-W1F-01-01");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    await wrapper.find('[data-testid="reprint-checkbox-0"]').setValue(true);
    await wrapper.find('[data-testid="reprint-bulk-submit-btn"]').trigger("click");
    expect(document.body.querySelector('[data-testid="reprint-confirm-modal"]')).not.toBeNull();

    (document.body.querySelector('[data-testid="reprint-confirm-cancel-btn"]') as HTMLElement).click();
    await flushPromises();

    expect(document.body.querySelector('[data-testid="reprint-confirm-modal"]')).toBeNull();
    expect(callMock).toHaveBeenCalledTimes(1);

    await wrapper.find('[data-testid="reprint-clear-selection-btn"]').trigger("click");
    expect(wrapper.find('[data-testid="reprint-selected-count"]').text()).toContain("Seçili: 0 Koli");
    expect(wrapper.find('[data-testid="reprint-bulk-footer"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it("displays warehouse chip for non-warehouse scopes and handles empty filter matches cleanly", async () => {
    const lookupRes = makeLookupResult({
      scope: "base_lot",
      title: "KTA2611",
      subtitle: "ITEM-001 · Test Kablo",
      non_batch_items: [],
      boxes: [
        makeBoxRow({ batch_no: "KTA26112101", warehouse: "170-W1F-01-01 - KTA" }),
        makeBoxRow({ batch_no: "KTA26112102", warehouse: "170-W1F-02-04 - KTA" }),
      ],
    });
    window.frappe.call = vi.fn().mockResolvedValueOnce({ message: lookupRes });

    const wrapper = mount(LabelReprintView);
    await wrapper.find("#pda-barcode-input").setValue("KTA2611");
    await wrapper.find("#pda-barcode-input").trigger("keydown.enter");
    await flushPromises();

    expect(wrapper.find('[data-testid="reprint-results-card"]').text()).toContain("Ana Lot");
    expect(wrapper.find('[data-testid="reprint-box-row-0"]').text()).toContain("170-W1F-01-01 - KTA");
    expect(wrapper.find('[data-testid="reprint-box-row-1"]').text()).toContain("170-W1F-02-04 - KTA");
    expect(wrapper.find('[data-testid="reprint-non-batch-section"]').exists()).toBe(false);

    await wrapper.find('[data-testid="reprint-filter-input"]').setValue("NO-MATCH-999");
    expect(wrapper.findAll('[data-testid^="reprint-box-row-"]')).toHaveLength(0);
    expect(wrapper.text()).toContain("Filtre ile eşleşen koli bulunamadı.");
    wrapper.unmount();
  });
});
