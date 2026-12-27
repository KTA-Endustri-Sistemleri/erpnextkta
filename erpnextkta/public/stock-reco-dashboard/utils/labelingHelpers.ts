import type {
  RecoLabelingSortMode,
  RecoLabelingStatusFilter,
  RecoPreviewStatus,
  RecoRelabelMode,
  StockRecoPreviewRow,
} from "../types";

export interface RowDraft {
  selected: boolean;
  convertLegacy: boolean;
  splitSiblingBox: boolean;
  boxSplits: number[];
}

export interface IndexedPreviewRow {
  row: StockRecoPreviewRow;
  origIdx: number;
}

export interface AnnotatedPreviewRow extends IndexedPreviewRow {
  displaySeq: number;
  groupIndex: number;
  isGroupStart: boolean;
  groupSize: number;
  isAltGroup: boolean;
}

const STATUS_PRIORITY: Record<RecoPreviewStatus, number> = {
  legacy_batch: 0,
  missing_label: 1,
  qty_changed: 2,
  valid: 3,
};

export function compareAscii(a: string, b: string): number {
  return a < b ? -1 : a > b ? 1 : 0;
}

function compareOriginalOrder(a: IndexedPreviewRow, b: IndexedPreviewRow): number {
  return (
    compareAscii(a.row.item_code || "", b.row.item_code || "") ||
    compareAscii(a.row.warehouse || "", b.row.warehouse || "") ||
    compareAscii(a.row.batch_no || "", b.row.batch_no || "") ||
    (a.row.row_idx ?? a.origIdx) - (b.row.row_idx ?? b.origIdx)
  );
}

export function sortPreviewRows(
  rows: IndexedPreviewRow[],
  sortMode: RecoLabelingSortMode
): IndexedPreviewRow[] {
  const copy = rows.slice();
  copy.sort((a, b) => {
    if (sortMode === "doc_row_idx") {
      const aIdx = a.row.row_idx ?? a.origIdx + 1;
      const bIdx = b.row.row_idx ?? b.origIdx + 1;
      return aIdx - bIdx || a.origIdx - b.origIdx;
    }
    if (sortMode === "status_priority") {
      return (
        STATUS_PRIORITY[a.row.status] - STATUS_PRIORITY[b.row.status] ||
        compareOriginalOrder(a, b) ||
        a.origIdx - b.origIdx
      );
    }
    return compareOriginalOrder(a, b) || a.origIdx - b.origIdx;
  });
  return copy;
}

export function filterPreviewRows(
  rows: IndexedPreviewRow[],
  searchQuery: string,
  statusFilter: RecoLabelingStatusFilter
): IndexedPreviewRow[] {
  const q = searchQuery.trim().toLowerCase();
  return rows.filter(({ row }) => {
    if (statusFilter === "non_valid") {
      if (row.status === "valid") return false;
    } else if (statusFilter !== "all" && row.status !== statusFilter) {
      return false;
    }
    if (!q) return true;
    const rowIdxText = row.row_idx != null ? `#${row.row_idx}` : "";
    const fields = [row.item_code, row.item_name, row.batch_no, row.warehouse, rowIdxText];
    return fields.some((val) => val && String(val).toLowerCase().includes(q));
  });
}

export function annotateItemGroups(rows: IndexedPreviewRow[]): AnnotatedPreviewRow[] {
  if (!rows.length) return [];

  const result: AnnotatedPreviewRow[] = [];
  let groupIndex = -1;
  let i = 0;

  while (i < rows.length) {
    const itemCode = rows[i].row.item_code;
    let end = i + 1;
    while (end < rows.length && rows[end].row.item_code === itemCode) {
      end += 1;
    }
    const groupSize = end - i;
    groupIndex += 1;
    const isAltGroup = groupIndex % 2 === 1;

    for (let j = i; j < end; j += 1) {
      result.push({
        row: rows[j].row,
        origIdx: rows[j].origIdx,
        displaySeq: j + 1,
        groupIndex,
        isGroupStart: j === i,
        groupSize,
        isAltGroup,
      });
    }
    i = end;
  }

  return result;
}

export function getPreviewRowKey(row: StockRecoPreviewRow, origIdx: number): string {
  return `${row.row_name}::${row.batch_no || origIdx}`;
}

export function isNonStandardRow(row: StockRecoPreviewRow): boolean {
  return !row.is_standard_batch || Boolean(row.is_legacy);
}

export function canSplitSiblingBox(row: StockRecoPreviewRow): boolean {
  return Boolean(row.is_standard_batch && row.is_multi_warehouse);
}

export function buildDefaultDraft(row: StockRecoPreviewRow, mode: RecoRelabelMode): RowDraft {
  const isSelected = mode === "mode2_all" ? true : Boolean(row.suggested_mode1_selected);
  return {
    selected: isSelected,
    convertLegacy: Boolean(isSelected && isNonStandardRow(row)),
    splitSiblingBox: false,
    boxSplits: [Number(row.qty) || 0],
  };
}

export function isDraftEqual(a: RowDraft, b: RowDraft): boolean {
  if (
    Boolean(a.selected) !== Boolean(b.selected) ||
    Boolean(a.convertLegacy) !== Boolean(b.convertLegacy) ||
    Boolean(a.splitSiblingBox) !== Boolean(b.splitSiblingBox) ||
    a.boxSplits.length !== b.boxSplits.length
  ) {
    return false;
  }
  for (let i = 0; i < a.boxSplits.length; i += 1) {
    const av = Number(a.boxSplits[i]);
    const bv = Number(b.boxSplits[i]);
    if (Number.isNaN(av) !== Number.isNaN(bv)) return false;
    if (!Number.isNaN(av) && Math.abs(av - bv) > 0.0001) return false;
  }
  return true;
}

export function hasUnsavedDraftChanges(
  rows: StockRecoPreviewRow[],
  drafts: Record<string, RowDraft>,
  mode: RecoRelabelMode
): boolean {
  for (let origIdx = 0; origIdx < rows.length; origIdx += 1) {
    const row = rows[origIdx];
    const draft = drafts[getPreviewRowKey(row, origIdx)];
    if (!draft) continue;
    if (!isDraftEqual(draft, buildDefaultDraft(row, mode))) {
      return true;
    }
  }
  return false;
}

export function formatPreviewQty(val: number | null | undefined): string {
  if (val === null || val === undefined) return "—";
  return new Intl.NumberFormat("tr-TR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 4,
  }).format(Number(val));
}

export function previewStatusClass(status: RecoPreviewStatus): string {
  if (status === "valid") return "st-valid";
  if (status === "qty_changed") return "st-changed";
  if (status === "missing_label") return "st-missing";
  return "st-legacy";
}

export function previewLabelTypeClass(type: string | null | undefined): string {
  if (!type) return "";
  if (type === "İş Emri Etiketi") return "lt-work-order";
  if (type === "Depo Giriş Etiketi") return "lt-warehouse";
  return "lt-default";
}
