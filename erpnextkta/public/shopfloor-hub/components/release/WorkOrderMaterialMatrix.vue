<script setup lang="ts">
import type {
  AvailabilityStatus,
  MaterialAvailabilityItem,
  MaterialAvailabilityResponse,
} from "../../types";
import { formatQtyDisplay, stripHtmlTags } from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

withDefaults(
  defineProps<{
    items: MaterialAvailabilityItem[];
    availability: MaterialAvailabilityResponse | null;
    loading: boolean;
    error: string | null;
    isReleased: boolean;
    isDraft: boolean;
    isWipRework?: boolean;
    canWrite?: boolean;
  }>(),
  { isWipRework: false, canWrite: true }
);

const emit = defineEmits<{
  (e: "retry"): void;
  (e: "open-alternatives", item: MaterialAvailabilityItem): void;
  (e: "restore-original", item: MaterialAvailabilityItem): void;
  (e: "open-line-transfers", targetWarehouse: string): void;
}>();

function getRowDescription(item: MaterialAvailabilityItem): string {
  const cleanDesc = stripHtmlTags(item.description);
  if (item.item_name && item.item_name !== item.item_code) return item.item_name;
  if (cleanDesc && cleanDesc !== item.item_code) return cleanDesc;
  return "—";
}

function getItemStatus(item: MaterialAvailabilityItem): AvailabilityStatus {
  if (item.availability_status) return item.availability_status;
  const req = Number(item.required_qty || 0);
  const lineAvail = Number(item.line_available_qty ?? item.available_qty ?? 0);
  const otherQty = Number(item.other_warehouses_qty || 0);
  if (lineAvail >= req) return "available";
  if (lineAvail + otherQty >= req) return "transfer_required";
  return "critical_shortage";
}

function formatOtherWarehousesTooltip(item: MaterialAvailabilityItem): string {
  if (!item.other_warehouses?.length) return "";
  return item.other_warehouses
    .map(
      (wh) =>
        `${wh.warehouse}: ${formatQtyDisplay(wh.available_qty ?? wh.actual_qty)}${
          item.stock_uom ? " " + item.stock_uom : ""
        }`
    )
    .join("\n");
}
</script>

<template>
  <section class="panel-card matrix-card">
    <div class="matrix-header">
      <div class="matrix-title-group">
        <h3 class="matrix-title">{{ __("Hammadde Uygunluk Matrisi") }}</h3>
        <span v-if="availability" class="matrix-count">
          {{ __("{0} Bileşen", [items.length]) }}
        </span>
      </div>
    </div>

    <div v-if="loading && !availability" class="matrix-state">
      <div class="matrix-spinner" />
      <span>{{ __("Hammadde Stok Durumu Kontrol Ediliyor…") }}</span>
    </div>

    <div v-else-if="error" class="matrix-state matrix-error">
      <span>⚠️ {{ error }}</span>
      <button type="button" class="btn-retry" @click="emit('retry')">{{ __("Tekrar Dene") }}</button>
    </div>

    <div v-else-if="items.length === 0" class="matrix-state">
      <span class="empty-icon">📦</span>
      <span>
        {{
          isWipRework
            ? __(
                "Bu Yarımamul (WIP) rework iş emrinde ek hammadde bulunmuyor (yalnızca işçilik). Doğrudan serbest bırakabilirsiniz."
              )
            : __("Bu iş emri için malzeme gereksinimi bulunmuyor.")
        }}
      </span>
    </div>

    <div v-else class="table-responsive">
      <table class="matrix-table">
        <thead>
          <tr>
            <th>{{ __("Hammadde") }}</th>
            <th class="text-right">{{ __("İhtiyaç") }}</th>
            <th class="text-right">{{ __("Hatta (Tüketim Deposu)") }}</th>
            <th class="text-right">{{ __("Diğer Depolarda") }}</th>
            <th>{{ __("Karşılama Oranı") }}</th>
            <th class="text-center">{{ __("Durum") }}</th>
            <th v-if="!isReleased" class="text-center">{{ __("İşlem") }}</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in items"
            :key="`${item.item_code}-${item.warehouse || item.source_warehouse || ''}`"
            :class="{
              'row-critical': getItemStatus(item) === 'critical_shortage',
              'row-transfer': getItemStatus(item) === 'transfer_required',
            }"
          >
            <td>
              <div class="comp-cell">
                <div class="comp-code-line">
                  <span class="comp-code">{{ item.item_code }}</span>
                  <span
                    v-if="item.is_alternative"
                    class="alt-badge-pill"
                    :title="__('Orijinal: {0}', [item.custom_original_item || ''])"
                  >
                    🏷️ {{ __("Muadil (Orijinal: {0})", [item.custom_original_item || "—"]) }}
                  </span>
                </div>
                <span
                  v-if="getRowDescription(item) && getRowDescription(item) !== '—'"
                  class="comp-desc"
                  :title="stripHtmlTags(item.description) || item.item_name"
                >
                  {{ getRowDescription(item) }}
                </span>
              </div>
            </td>
            <td class="text-right num-cell">
              <span>{{ formatQtyDisplay(item.required_qty) }}</span>
              <span v-if="item.stock_uom || item.uom" class="cell-uom">
                {{ item.stock_uom || item.uom }}
              </span>
            </td>
            <td class="text-right num-cell">
              <div>
                <span>{{ formatQtyDisplay(item.line_available_qty ?? item.available_qty) }}</span>
                <span v-if="item.stock_uom || item.uom" class="cell-uom">
                  {{ item.stock_uom || item.uom }}
                </span>
              </div>
              <div v-if="Number(item.line_reserved_qty || 0) > 0" class="reserved-subtext">
                {{ __("(Rezerve: {0})", [formatQtyDisplay(item.line_reserved_qty)]) }}
              </div>
            </td>
            <td class="text-right num-cell">
              <div
                v-if="Number(item.other_warehouses_qty || 0) > 0"
                class="other-wh-wrapper"
                :title="formatOtherWarehousesTooltip(item)"
              >
                <span class="other-wh-qty">{{ formatQtyDisplay(item.other_warehouses_qty) }}</span>
                <span v-if="item.stock_uom || item.uom" class="cell-uom">
                  {{ item.stock_uom || item.uom }}
                </span>
                <span v-if="item.other_warehouses?.length" class="wh-info-icon" aria-hidden="true">
                  🏢
                </span>
              </div>
              <span v-else class="no-other-wh">—</span>
            </td>
            <td>
              <div class="coverage-cell">
                <div class="mini-track">
                  <div
                    class="mini-fill"
                    :class="{
                      'mini-ok': Number(item.coverage_percent || 0) >= 100,
                      'mini-warn':
                        Number(item.coverage_percent || 0) > 0 &&
                        Number(item.coverage_percent || 0) < 100,
                      'mini-danger': Number(item.coverage_percent || 0) <= 0,
                    }"
                    :style="{
                      width: Math.min(100, Math.max(0, Number(item.coverage_percent || 0))) + '%',
                    }"
                  />
                </div>
                <span class="coverage-pct">%{{ Math.round(Number(item.coverage_percent || 0)) }}</span>
              </div>
            </td>
            <td class="text-center">
              <span v-if="getItemStatus(item) === 'available'" class="item-badge item-badge-ok">
                ✅ {{ __("Hatta Mevcut") }}
              </span>
              <span
                v-else-if="getItemStatus(item) === 'transfer_required'"
                class="item-badge item-badge-transfer"
              >
                ⚠️ {{ __("Transfer Edilebilir") }}
              </span>
              <span v-else class="item-badge item-badge-critical">
                🚫 {{ __("Fabrikada Yok") }}
              </span>
            </td>
            <td v-if="!isReleased" class="text-center">
              <div
                v-if="
                  ((item.has_alternatives || item.is_alternative) && isDraft && canWrite) ||
                  (getItemStatus(item) !== 'available' && item.has_sibling_line_stock)
                "
                class="alt-actions-cell"
              >
                <template v-if="(item.has_alternatives || item.is_alternative) && isDraft && canWrite">
                  <div v-if="item.is_alternative" class="alt-actions-group">
                    <button
                      type="button"
                      class="btn-alt-action btn-alt-change"
                      :title="__('Muadili Değiştir')"
                      @click="emit('open-alternatives', item)"
                    >
                      🔄 {{ __("Değiştir") }}
                    </button>
                    <button
                      type="button"
                      class="btn-alt-action btn-alt-restore"
                      :title="__('Orijinal Reçete Koduna Dön')"
                      @click="emit('restore-original', item)"
                    >
                      ↩️ {{ __("Orijinal") }}
                    </button>
                  </div>
                  <button
                    v-else-if="getItemStatus(item) !== 'available'"
                    type="button"
                    class="btn-alt-action btn-alt-highlight"
                    :title="__('Onaylı Muadil Seç')"
                    @click="emit('open-alternatives', item)"
                  >
                    🔄 {{ __("Muadil Seç") }}
                  </button>
                  <button
                    v-else
                    type="button"
                    class="btn-alt-action btn-alt-secondary"
                    :title="__('Onaylı Muadili İncele / Seç')"
                    @click="emit('open-alternatives', item)"
                  >
                    🔄 {{ __("Muadil") }}
                  </button>
                </template>
                <button
                  v-if="getItemStatus(item) !== 'available' && item.has_sibling_line_stock"
                  type="button"
                  class="btn-alt-action btn-line-transfer"
                  :title="__('Kardeş Hattan Transfer Yap')"
                  @click="emit('open-line-transfers', item.warehouse || item.source_warehouse || '')"
                >
                  🔄 {{ __("Hat Transferi") }}
                </button>
              </div>
              <span v-else class="no-alt-text">—</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.panel-card { background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.85rem; padding: 1.25rem 1.35rem; box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04); }
[data-theme="dark"] .panel-card { background: var(--ck-glass-bg, #1c2127); border-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
.matrix-card { display: flex; flex-direction: column; gap: 0.9rem; }
.matrix-header { display: flex; justify-content: space-between; align-items: center; }
.matrix-title-group { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }
.matrix-title { margin: 0; font-size: 1rem; font-weight: 800; color: var(--text-color, #0f172a); }
.matrix-count { font-size: 0.72rem; font-weight: 700; padding: 0.15rem 0.55rem; border-radius: 9999px; background: rgba(37, 99, 235, 0.1); color: #2563eb; }
.matrix-state { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0.6rem; padding: 2.5rem 1rem; color: var(--text-muted, #64748b); font-size: 0.88rem; text-align: center; }
.matrix-error { color: #b91c1c; }
.matrix-spinner { width: 28px; height: 28px; border: 3px solid rgba(37, 99, 235, 0.2); border-top-color: #2563eb; border-radius: 50%; animation: spin 0.8s linear infinite; }
.btn-retry { padding: 0.4rem 0.85rem; background: #2563eb; color: #ffffff; border: none; border-radius: 0.45rem; font-size: 0.78rem; font-weight: 700; cursor: pointer; }
.empty-icon { font-size: 2rem; }
.table-responsive { width: 100%; overflow-x: auto; }
.matrix-table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
.matrix-table th { text-align: left; padding: 0.65rem 0.75rem; font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.02em; color: var(--text-muted, #64748b); background: var(--bg-color, #f8fafc); border-bottom: 1.5px solid var(--border-color, #e2e8f0); white-space: nowrap; }
[data-theme="dark"] .matrix-table th { background: rgba(255, 255, 255, 0.04); }
.matrix-table td { padding: 0.7rem 0.75rem; border-bottom: 1px solid var(--border-color, #e2e8f0); color: var(--text-color, #0f172a); vertical-align: middle; }
.matrix-table tbody tr:hover { background: rgba(37, 99, 235, 0.03); }
.matrix-table tbody tr.row-critical { background: rgba(239, 68, 68, 0.05); }
.matrix-table tbody tr.row-transfer { background: rgba(245, 158, 11, 0.05); }
.text-right { text-align: right !important; }
.text-center { text-align: center !important; }
.comp-cell { display: flex; flex-direction: column; gap: 0.2rem; }
.comp-code-line { display: flex; align-items: center; flex-wrap: wrap; gap: 0.4rem; }
.comp-code { font-weight: 700; color: #2563eb; white-space: nowrap; }
[data-theme="dark"] .comp-code { color: #60a5fa; }
.comp-desc { display: inline-block; max-width: 240px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--text-muted, #475569); font-size: 0.76rem; }
.alt-badge-pill { display: inline-flex; align-items: center; gap: 0.25rem; font-size: 0.7rem; font-weight: 700; padding: 0.12rem 0.5rem; border-radius: 9999px; background: #ede9fe; color: #6d28d9; border: 1px solid #ddd6fe; }
[data-theme="dark"] .alt-badge-pill { background: rgba(139, 92, 246, 0.2); border-color: rgba(167, 139, 250, 0.35); color: #c4b5fd; }
.alt-actions-cell { display: inline-flex; align-items: center; justify-content: center; flex-wrap: wrap; gap: 0.35rem; }
.alt-actions-group { display: inline-flex; align-items: center; gap: 0.35rem; }
.btn-alt-action { display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.25rem 0.6rem; border-radius: 0.4rem; font-size: 0.74rem; font-weight: 700; cursor: pointer; border: 1px solid transparent; white-space: nowrap; }
.btn-alt-highlight { background: #2563eb; color: #ffffff; border-color: #2563eb; }
.btn-alt-secondary { background: var(--bg-color, #f8fafc); border-color: var(--border-color, #cbd5e1); color: var(--text-color, #0f172a); }
.btn-alt-change { background: rgba(37, 99, 235, 0.1); border-color: rgba(37, 99, 235, 0.25); color: #2563eb; }
[data-theme="dark"] .btn-alt-change { background: rgba(59, 130, 246, 0.15); border-color: rgba(59, 130, 246, 0.3); color: #93c5fd; }
.btn-alt-restore { background: #fef2f2; border-color: #fecaca; color: #dc2626; }
[data-theme="dark"] .btn-alt-restore { background: rgba(239, 68, 68, 0.15); border-color: rgba(248, 113, 113, 0.3); color: #fca5a5; }
[data-theme="dark"] .btn-alt-secondary { background: rgba(255, 255, 255, 0.05); border-color: rgba(255, 255, 255, 0.15); color: #f8fafc; }
.btn-line-transfer { background: #fffbeb; border-color: #fde68a; color: #b45309; }
[data-theme="dark"] .btn-line-transfer { background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.35); color: #fcd34d; }
.no-alt-text, .no-other-wh { color: var(--text-muted, #94a3b8); font-size: 0.8rem; }
.num-cell { font-variant-numeric: tabular-nums; font-weight: 600; white-space: nowrap; }
.cell-uom { font-size: 0.72rem; font-weight: 500; color: var(--text-muted, #64748b); margin-left: 0.2rem; }
.reserved-subtext { font-size: 0.72rem; color: var(--text-muted, #64748b); font-weight: 500; margin-top: 0.15rem; }
.other-wh-wrapper { display: inline-flex; align-items: center; gap: 0.3rem; cursor: help; padding: 0.1rem 0.35rem; border-radius: 0.35rem; }
.wh-info-icon { font-size: 0.76rem; opacity: 0.8; }
.coverage-cell { display: flex; align-items: center; gap: 0.5rem; min-width: 110px; }
.mini-track { flex: 1; height: 6px; background: #e2e8f0; border-radius: 9999px; overflow: hidden; }
[data-theme="dark"] .mini-track { background: rgba(255, 255, 255, 0.12); }
.mini-fill { height: 100%; border-radius: 9999px; }
.mini-ok { background: #16a34a; }
.mini-warn { background: #f59e0b; }
.mini-danger { background: #ef4444; }
.coverage-pct { font-size: 0.76rem; font-weight: 700; min-width: 40px; text-align: right; }
.item-badge { display: inline-flex; align-items: center; gap: 0.25rem; padding: 0.18rem 0.55rem; border-radius: 9999px; font-size: 0.72rem; font-weight: 700; white-space: nowrap; }
.item-badge-ok { background: #dcfce7; color: #15803d; }
.item-badge-transfer { background: #fef3c7; color: #b45309; }
.item-badge-critical { background: #fee2e2; color: #b91c1c; }
[data-theme="dark"] .item-badge-ok { background: rgba(34, 197, 94, 0.2); color: #4ade80; }
[data-theme="dark"] .item-badge-transfer { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
[data-theme="dark"] .item-badge-critical { background: rgba(239, 68, 68, 0.2); color: #fca5a5; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
