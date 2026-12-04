<template>
  <tr
    :class="[
      'pm-row',
      {
        'is-selected-row': isSelected,
        'is-urgent-row': material.is_urgent,
      },
    ]"
    @click="$emit('openDrawer', material.item_code)"
  >
    <td class="pm-td pm-td-check" @click.stop>
      <input
        type="checkbox"
        :checked="isChecked"
        :aria-label="__('Sepete Ekle')"
        @change="$emit('toggleCart', material.item_code)"
      />
    </td>
    <td class="pm-td pm-td-item">
      <div class="pm-item-top">
        <a
          :href="`/app/item/${encodeURIComponent(material.item_code)}`"
          target="_blank"
          class="pm-item-code"
          @click.stop
        >
          {{ material.item_code }}
        </a>
        <span v-if="showSupplier && material.supplier" class="pm-supplier-chip">
          {{ material.supplier }}
        </span>
      </div>
      <div class="pm-item-name" :title="material.item_name">
        {{ material.item_name || "-" }}
      </div>
      <div class="pm-item-params">
        <span>{{ __("MOQ") }}: {{ formatQty(material.moq) }}</span>
        <span>{{ __("Pkt") }}: {{ formatQty(material.pack) }}</span>
        <span>{{ __("LT") }}: {{ __("{0}g", [material.lead_time_days ?? 0]) }}</span>
      </div>
      <div v-if="hasAnyPipeline" class="pm-logistics-row">
        <span v-if="(material.po_kalan_total ?? 0) > 0" class="kta-log-badge log-po">
          {{ __("Açık PO") }}: {{ formatQty(material.po_kalan_total) }}
        </span>
        <span v-if="(material.yolda_total ?? 0) > 0" class="kta-log-badge log-yolda">
          {{ __("Yolda") }}: {{ formatQty(material.yolda_total) }}
        </span>
        <span v-if="(material.gumruklemede_total ?? 0) > 0" class="kta-log-badge log-gumruk">
          {{ __("Gümrüklemede") }}: {{ formatQty(material.gumruklemede_total) }}
        </span>
        <span v-if="(material.antrepoda_total ?? 0) > 0" class="kta-log-badge log-antrepo">
          {{ __("Antrepoda") }}: {{ formatQty(material.antrepoda_total) }}
        </span>
        <span v-if="(material.uyusmazlikta_total ?? 0) > 0" class="kta-log-badge log-uyusmazlik">
          {{ __("Uyuşmazlık") }}: {{ formatQty(material.uyusmazlikta_total) }}
        </span>
      </div>
    </td>
    <td class="pm-td pm-td-timing">
      <span :class="['pm-timing-badge', `tone-${timingInfo.tone}`]">
        {{ timingInfo.label }}
      </span>
      <div v-if="material.first_shortage_week" class="pm-shortage-wk">
        {{ __("İlk Eksik") }}: {{ material.first_shortage_week }}
      </div>
    </td>
    <td class="pm-td pm-td-stock">
      <div class="pm-stock-main">
        <strong>{{ formatQty(material.free_stock) }}</strong>
        <span class="pm-uom">{{ __(material.uom) }}</span>
      </div>
      <div class="pm-stock-sub">
        {{ formatQty(material.actual_stock) }} / {{ formatQty(material.reserved_stock) }}
      </div>
    </td>
    <td
      v-for="wk in weeks"
      :key="wk.key"
      :class="['pm-td pm-td-week', weekCellClass(wk.key)]"
      @click.stop="$emit('openDrawer', material.item_code, wk.key)"
    >
      {{ formatWeekVal(wk.key) }}
    </td>
  </tr>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { formatQty, getOrderTimingInfo } from "../../composables/useCockpitState";
import type {
  CockpitMaterialItem,
  PurchasingMetricType,
  WeekBucket,
} from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  material: CockpitMaterialItem;
  weeks: WeekBucket[];
  metric: PurchasingMetricType;
  isSelected: boolean;
  isChecked: boolean;
  showSupplier: boolean;
}>();

defineEmits<{
  (e: "openDrawer", itemCode: string, weekKey?: string): void;
  (e: "toggleCart", itemCode: string): void;
}>();

const timingInfo = computed(() => getOrderTimingInfo(props.material));

const hasAnyPipeline = computed(() => {
  const m = props.material;
  return (
    (m.po_kalan_total ?? 0) > 0 ||
    (m.yolda_total ?? 0) > 0 ||
    (m.gumruklemede_total ?? 0) > 0 ||
    (m.antrepoda_total ?? 0) > 0 ||
    (m.uyusmazlikta_total ?? 0) > 0
  );
});

function formatWeekVal(weekKey: string): string {
  const cell = props.material.weeks?.[weekKey];
  if (!cell) return "-";
  const val = cell[props.metric] ?? 0;
  if (val === 0 && props.metric !== "projected") return "-";
  return formatQty(val);
}

function weekCellClass(weekKey: string): string {
  const cell = props.material.weeks?.[weekKey];
  if (!cell) return "";
  const val = cell[props.metric] ?? 0;
  if (props.metric === "projected" && val < 0) return "cell-negative";
  if ((props.metric === "net" || props.metric === "order") && val > 0) return "cell-action";
  if (props.metric === "gross" && val > 0) return "cell-gross";
  return "";
}
</script>

<style scoped>
.pm-row {
  cursor: pointer;
  transition: background 0.1s ease;
}

.pm-row:hover td {
  background: var(--cockpit-row-hover);
}

.pm-row.is-selected-row td {
  background: var(--cockpit-row-selected);
}

.pm-td {
  padding: 7px 8px;
  border-bottom: 1px solid var(--cockpit-border-subtle);
  border-right: 1px solid var(--cockpit-border-subtle);
  vertical-align: top;
  color: var(--cockpit-text);
}

.pm-td-check {
  text-align: center;
  vertical-align: middle;
}

.pm-item-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.pm-item-code {
  font-weight: 700;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.pm-item-code:hover {
  text-decoration: underline;
}

.pm-supplier-chip {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--cockpit-subtle);
  color: var(--cockpit-text-muted);
  border: 1px solid var(--cockpit-border);
  max-width: 160px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pm-item-name {
  font-size: 11px;
  color: var(--cockpit-text);
  margin-top: 2px;
  max-width: 280px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.pm-item-params {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 10px;
  color: var(--cockpit-text-muted);
  margin-top: 2px;
}

.pm-logistics-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 4px;
}

.kta-log-badge {
  display: inline-flex;
  align-items: center;
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
  color: #ffffff;
  white-space: nowrap;
}

.log-po { background: #4f46e5; }
.log-yolda { background: #d97706; }
.log-gumruk { background: #c2410c; }
.log-antrepo { background: #0284c7; }
.log-uyusmazlik { background: #991b1b; }

.pm-timing-badge {
  display: inline-block;
  font-size: 10px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}

.tone-danger {
  background: rgba(220, 38, 38, 0.15);
  color: #dc2626;
  border: 1px solid rgba(220, 38, 38, 0.35);
}
.tone-warning {
  background: rgba(217, 119, 6, 0.16);
  color: #b45309;
  border: 1px solid rgba(217, 119, 6, 0.35);
}
.tone-info {
  background: rgba(2, 132, 199, 0.15);
  color: #0284c7;
  border: 1px solid rgba(2, 132, 199, 0.35);
}
.tone-success {
  background: rgba(22, 163, 74, 0.14);
  color: #15803d;
  border: 1px solid rgba(22, 163, 74, 0.3);
}
.tone-neutral {
  background: var(--cockpit-subtle);
  color: var(--cockpit-text-muted);
  border: 1px solid var(--cockpit-border);
}

:global([data-theme="dark"]) .tone-danger,
:global(body.dark) .tone-danger { color: #fca5a5; }
:global([data-theme="dark"]) .tone-warning,
:global(body.dark) .tone-warning { color: #fcd34d; }
:global([data-theme="dark"]) .tone-info,
:global(body.dark) .tone-info { color: #7dd3fc; }
:global([data-theme="dark"]) .tone-success,
:global(body.dark) .tone-success { color: #86efac; }

.pm-shortage-wk {
  font-size: 10px;
  color: var(--cockpit-text-muted);
  margin-top: 3px;
}

.pm-td-stock {
  text-align: right;
  white-space: nowrap;
}

.pm-stock-main { font-size: 12px; }
.pm-uom { font-size: 10px; color: var(--cockpit-text-muted); margin-left: 2px; }
.pm-stock-sub { font-size: 10px; color: var(--cockpit-text-muted); }

.pm-td-week {
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.pm-td-week.cell-negative {
  color: #ef4444;
  font-weight: 700;
  background: rgba(239, 68, 68, 0.08);
}

.pm-td-week.cell-action {
  color: var(--cockpit-accent);
  font-weight: 700;
  background: rgba(79, 70, 229, 0.07);
}

.pm-td-week.cell-gross {
  color: var(--cockpit-text);
  font-weight: 600;
}
</style>
