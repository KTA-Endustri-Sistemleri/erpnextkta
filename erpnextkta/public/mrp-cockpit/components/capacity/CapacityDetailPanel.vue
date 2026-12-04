<template>
  <aside class="cd-panel">
    <div v-if="!selectedItem" class="cd-empty">
      <i class="fa fa-hand-pointer-o fa-2x mb-2"></i>
      <div>{{ __("Detayları Görmek İçin Bir Mamul Satırı Seçiniz.") }}</div>
    </div>

    <template v-else>
      <!-- Header -->
      <div class="cd-header">
        <div class="cd-header-top">
          <div class="cd-title-row">
            <a
              :href="`/app/item/${encodeURIComponent(selectedItem.item_code)}`"
              target="_blank"
              class="cd-code-link"
            >
              {{ selectedItem.item_code }}
            </a>
            <span :class="['cd-atp-badge', atpClass(selectedItem.atp_status)]">
              {{ atpLabel(selectedItem.atp_status) }}
            </span>
          </div>
          <button
            type="button"
            class="cd-close-btn"
            :title="__('Kapat')"
            :aria-label="__('Kapat')"
            @click="closeCapacityDetail"
          >
            ×
          </button>
        </div>
        <div class="cd-item-name">{{ selectedItem.item_name || "-" }}</div>
        <div class="cd-meta">
          <span v-if="selectedGroupName">{{ __(selectedGroupName) }}</span>
          <span v-if="selectedWeekLabel">{{ __("Hafta") }}: {{ selectedWeekLabel }}</span>
        </div>
      </div>

      <div class="cd-body">
        <!-- 1. Salt-Okunur Haftalık Zaman Çizelgesi -->
        <div class="cd-card">
          <div class="cd-card-title">
            <i class="fa fa-calendar mr-1"></i>
            <span>{{ __("Üretim Zaman Çizelgesi (Salt-Okunur)") }}</span>
          </div>
          <div class="cd-timeline-grid">
            <div
              v-for="wk in visibleTimelineWeeks"
              :key="wk.key"
              :class="['cd-wk-chip', { active: wk.key === selectedCapacityWeekKey }]"
              @click="selectedCapacityWeekKey = wk.key"
            >
              <span class="cd-wk-lbl">{{ wk.label }}</span>
              <strong class="cd-wk-val">{{ formatQty(getItemWeekQty(selectedItem, wk.key)) }}</strong>
            </div>
          </div>
        </div>

        <!-- 2. Shopfloor WO Özeti -->
        <CapacityWoListCard :work-orders="selectedItem.work_orders ?? []" />

        <!-- 3. Hammadde Hazırlık Durumu (ATP) + Köprü -->
        <CapacityAtpListCard
          :atp-materials="atpMaterials"
          @open-in-purchasing="(code, wk) => jumpToMaterialInPurchasing(code, wk || selectedCapacityWeekKey)"
        />
      </div>
    </template>
  </aside>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount } from "vue";
import {
  useCockpitState,
  formatQty,
  atpLabel,
  atpClass,
} from "../../composables/useCockpitState";
import CapacityWoListCard from "./CapacityWoListCard.vue";
import CapacityAtpListCard from "./CapacityAtpListCard.vue";
import type { CapacityFinishedItem, CapacityMaterialAtp } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  weeks,
  materials,
  capacityGroups,
  capacityViewMode,
  isCapacityDetailOpen,
  selectedCapacityGroupName,
  selectedCapacityItemCode,
  selectedCapacityWeekKey,
  closeCapacityDetail,
  jumpToMaterialInPurchasing,
} = useCockpitState();

const selectedGroup = computed(() =>
  (capacityGroups.value ?? []).find((g) => g.item_group === selectedCapacityGroupName.value) || null
);

const selectedItem = computed<CapacityFinishedItem | null>(() => {
  if (!selectedCapacityItemCode.value) return null;
  if (selectedGroup.value) {
    const found = (selectedGroup.value.items ?? []).find(
      (i) => i.item_code === selectedCapacityItemCode.value
    );
    if (found) return found;
  }
  for (const grp of capacityGroups.value ?? []) {
    const found = (grp.items ?? []).find((i) => i.item_code === selectedCapacityItemCode.value);
    if (found) return found;
  }
  return null;
});

const selectedGroupName = computed(
  () => selectedGroup.value?.item_group || selectedItem.value?.item_group || ""
);

const selectedWeekLabel = computed(() => {
  if (!selectedCapacityWeekKey.value) return "";
  const w = weeks.value.find((wk) => wk.key === selectedCapacityWeekKey.value);
  return w?.label || selectedCapacityWeekKey.value;
});

const visibleTimelineWeeks = computed(() => (weeks.value ?? []).slice(0, 12));

function getItemWeekQty(item: CapacityFinishedItem, weekKey: string): number {
  const cell = item.weeks?.[weekKey];
  if (capacityViewMode.value === "psw") {
    if (cell && typeof cell === "object") {
      return cell.raw_demand ?? 0;
    }
    return item.psw_weeks?.[weekKey] ?? 0;
  }
  if (capacityViewMode.value === "ship") {
    if (cell && typeof cell === "object") {
      return cell.ship_qty ?? item.ship_weeks?.[weekKey] ?? 0;
    }
    return item.ship_weeks?.[weekKey] ?? 0;
  }
  if (typeof cell === "number") return cell;
  if (cell && typeof cell === "object") return cell.planned ?? 0;
  return 0;
}

const atpMaterials = computed<CapacityMaterialAtp[]>(() => {
  const item = selectedItem.value;
  if (!item) return [];
  if ((item.materials_atp ?? []).length > 0) {
    return item.materials_atp!;
  }
  const missingMap = new Map(
    (item.missing_materials ?? []).map((mm) => [mm.item_code, mm])
  );
  const derived: CapacityMaterialAtp[] = [];
  const seen = new Set<string>();
  (materials.value ?? []).forEach((m) => {
    const peg = (m.pegging ?? []).find((p) => p.finished_item === item.item_code);
    if (!peg && !missingMap.has(m.item_code)) return;
    seen.add(m.item_code);
    let status = "ready";
    if (m.is_shortage) {
      status = (m.po_total ?? 0) > 0 || (m.antrepoda_total ?? 0) > 0 ? "inbound" : "shortage";
    }
    derived.push({
      item_code: m.item_code,
      item_name: m.item_name,
      uom: m.uom,
      required_qty: peg?.total ?? 0,
      free_stock: m.free_stock ?? 0,
      shortage_qty: m.net_total ?? 0,
      atp_status: status,
      first_shortage_week: m.first_shortage_week ?? null,
    });
  });
  (item.missing_materials ?? []).forEach((mm) => {
    if (seen.has(mm.item_code)) return;
    derived.push({
      item_code: mm.item_code,
      item_name: mm.item_name,
      required_qty: mm.shortage_qty,
      free_stock: 0,
      shortage_qty: mm.shortage_qty,
      atp_status: "shortage",
      first_shortage_week: mm.first_shortage_week ?? null,
    });
  });
  return derived;
});

function onKeyDown(e: KeyboardEvent) {
  if (e.key === "Escape" && isCapacityDetailOpen.value) {
    closeCapacityDetail();
  }
}

onMounted(() => {
  window.addEventListener("keydown", onKeyDown);
});

onBeforeUnmount(() => {
  window.removeEventListener("keydown", onKeyDown);
});
</script>

<style scoped>
.cd-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  min-width: 0;
  background: var(--cockpit-card-bg);
  border-left: 1px solid var(--cockpit-border);
  overflow: hidden;
}

.cd-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 24px;
  text-align: center;
  color: var(--cockpit-text-muted);
  font-size: 12px;
}

.cd-header {
  padding: 10px 12px;
  border-bottom: 1px solid var(--cockpit-border);
  background: var(--cockpit-header-bg);
  flex-shrink: 0;
}

.cd-header-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.cd-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.cd-close-btn {
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  color: var(--cockpit-text-muted);
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 16px;
  line-height: 1;
}

.cd-close-btn:hover {
  color: var(--cockpit-text);
  border-color: var(--cockpit-accent);
}

.cd-code-link {
  font-weight: 800;
  font-size: 13px;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.cd-code-link:hover {
  text-decoration: underline;
}

.cd-item-name {
  font-size: 12px;
  font-weight: 600;
  color: var(--cockpit-text);
  margin-top: 2px;
}

.cd-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 11px;
  color: var(--cockpit-text-muted);
  margin-top: 4px;
}

.cd-body {
  flex: 1 1 0%;
  min-height: 0;
  overflow-y: auto;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cd-card {
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 8px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.cd-card-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--cockpit-text);
  display: flex;
  align-items: center;
  gap: 6px;
}

.cd-timeline-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(76px, 1fr));
  gap: 6px;
}

.cd-wk-chip {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 5px 7px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  cursor: pointer;
}

.cd-wk-chip.active {
  border-color: var(--cockpit-accent);
  box-shadow: 0 0 0 1px var(--cockpit-accent);
}

.cd-wk-lbl {
  font-size: 10px;
  color: var(--cockpit-text-muted);
}

.cd-wk-val {
  font-size: 12px;
  color: var(--cockpit-text);
}

.cd-atp-badge {
  font-size: 10px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  white-space: nowrap;
}

.atp-ready {
  background: rgba(22, 163, 74, 0.14);
  color: #15803d;
}
.atp-transit {
  background: rgba(2, 132, 199, 0.15);
  color: #0284c7;
}
.atp-shortage {
  background: rgba(220, 38, 38, 0.14);
  color: #dc2626;
}

:global([data-theme="dark"]) .atp-ready,
:global(body.dark) .atp-ready { color: #86efac; }
:global([data-theme="dark"]) .atp-transit,
:global(body.dark) .atp-transit { color: #7dd3fc; }
:global([data-theme="dark"]) .atp-shortage,
:global(body.dark) .atp-shortage { color: #fca5a5; }

@media (max-width: 992px) {
  .cd-panel {
    position: fixed;
    top: var(--navbar-height, 48px);
    right: 0;
    bottom: 0;
    width: min(440px, 100vw);
    height: auto;
    z-index: 1050;
    box-shadow: -6px 0 24px rgba(0, 0, 0, 0.28);
  }
}
</style>
