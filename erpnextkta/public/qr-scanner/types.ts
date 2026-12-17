export type ClientMeta = {
  input_method?: "manual" | "usb_scanner" | "USB Scanner";
  device_uuid?: string | null;
  device_label?: string | null;
  device_vendor?: string | null;
  device_model?: string | null;
  client_platform?: string | null;
  client_lang?: string | null;
  client_hw_threads?: number | null;
  client_screen?: string | null;
  client_user_agent?: string | null;
};

export type DuplicateType = "Consecutive" | "Historical" | "Legacy";

export type LockInfo = {
  name: string;
  locked_user: string;
  locked_at: string | null;
  duplicate_type: DuplicateType;
  duplicate_qr_code: string | null;
  original_scan_time: string | null;
  original_scanned_by: string | null;
  original_scanned_by_full_name: string | null;
};

export type WorkCardDurum = "Hazır" | "Çalışıyor" | "Duruşta" | string;

export type WorkCardCardStatus = {
  calisma_karti: string;
  name: string;
  work_order: string | null;
  item_code: string | null;
  operasyon: string | null;
  alt_operasyon: string;
  alt_operasyon_title: string;
  durum: WorkCardDurum;
  card_qty: number;
  wo_total_qty: number;
  wo_target_qty: number;
  target_reached: boolean;
  enforce_target_qty_limit: boolean;
};

export type ActiveWorkCardStatus = {
  enabled: boolean;
  employee: string | null;
  active_card: WorkCardCardStatus | null;
  upcoming_cards: WorkCardCardStatus[];
};

export type WorkCardSummary = {
  ok?: boolean;
  calisma_karti: string;
  work_order: string | null;
  item_code: string | null;
  alt_operasyon: string;
  alt_operasyon_title: string;
  alt_operasyon_row: string;
  card_qty: number;
  wo_total_qty: number;
  wo_target_qty: number;
  target_reached: boolean;
  card_started: boolean;
  card_resumed: boolean;
  auto_finished_cards: string[];
  auto_paused_cards: string[];
};

export type ClientSettings = {
  success_toast_ms?: number;
  beep_enabled?: number | boolean;
  vibrate_enabled?: number | boolean;
  debounce_ms?: number;
  autofocus_back?: number | boolean;
  silence_ms?: number;
  lock_on_duplicate?: number | boolean;
  consecutive_window_sec?: number;
  loading_enabled?: number | boolean;
  ui_cooldown_ms?: number;
  expected_qr_length?: number;
  qr_integration_enabled?: number | boolean;
  server_locked?: boolean;
  lock_info?: LockInfo | null;
};

export type CreateScanReason =
  | "invalid_length"
  | "duplicate"
  | "already_locked"
  | "no_employee"
  | "no_open_work_card"
  | "work_order_closed"
  | "work_order_limit_reached"
  | "breakdown_locked"
  | "error";

export type CreateScanResponse = {
  ok: boolean;
  created?: boolean;
  name?: string;
  reason?: CreateScanReason;
  msg?: string;
  locked?: boolean;
  lock_info?: LockInfo | null;
  work_card?: WorkCardSummary | null;
};

export type LockStatusResponse = {
  locked: boolean;
  lock_info: LockInfo | null;
};

export function formatCardQty(val?: number | null): string {
  const num = Number(val ?? 0);
  if (!Number.isFinite(num)) return "0";
  return Number.isInteger(num) ? String(num) : String(Number(num.toFixed(2)));
}

export function getCardStatusClass(durum?: string | null): string {
  const d = (durum || "").trim();
  if (d === "Çalışıyor") return "is-running";
  if (d === "Duruşta") return "is-paused";
  return "is-ready";
}

export function formatCardProgress(card: WorkCardCardStatus): string {
  const total = formatCardQty(card.wo_total_qty);
  const target = Number(card.wo_target_qty ?? 0);
  return target > 0 ? `[${total} / ${formatCardQty(target)}]` : total;
}
