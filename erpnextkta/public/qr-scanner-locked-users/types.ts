export type DuplicateType = "Consecutive" | "Historical" | "Legacy";
export type LockStatus = "Locked" | "Unlocked";
export type DashboardTab = "active" | "history";

export interface LockedUserRecord {
  name: string;
  locked_user: string;
  locked_user_full_name?: string | null;
  status: LockStatus;
  locked_at: string | null;
  duplicate_type: DuplicateType;
  duplicate_qr_code: string | null;
  original_scan_time: string | null;
  original_scanned_by: string | null;
  original_scanned_by_full_name?: string | null;
  device_label?: string | null;
  ip_address?: string | null;
}

export interface LockHistoryRecord extends LockedUserRecord {
  unlocked_by?: string | null;
  unlocked_by_full_name?: string | null;
  unlocked_at?: string | null;
}

export function formatDateTime(val?: string | null): string {
  if (!val) return "—";
  const match = val.match(
    /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})/,
  );
  if (match) {
    const [, year, month, day, hour, minute, second] = match;
    return `${day}.${month}.${year} ${hour}:${minute}:${second}`;
  }
  const parsed = new Date(val);
  if (Number.isNaN(parsed.getTime())) return val;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(parsed.getDate())}.${pad(parsed.getMonth() + 1)}.${parsed.getFullYear()} ${pad(
    parsed.getHours(),
  )}:${pad(parsed.getMinutes())}:${pad(parsed.getSeconds())}`;
}

export function getDuplicateBadgeClass(type?: DuplicateType | null): string {
  if (type === "Consecutive") return "badge-consecutive";
  if (type === "Historical") return "badge-historical";
  return "badge-legacy";
}

export function formatOriginalScan(record: LockedUserRecord): string {
  const timeStr = formatDateTime(record.original_scan_time);
  const userStr =
    record.original_scanned_by_full_name || record.original_scanned_by || "—";
  if (
    !record.original_scan_time &&
    !record.original_scanned_by &&
    !record.original_scanned_by_full_name
  ) {
    return "—";
  }
  return `${timeStr} — ${userStr}`;
}
