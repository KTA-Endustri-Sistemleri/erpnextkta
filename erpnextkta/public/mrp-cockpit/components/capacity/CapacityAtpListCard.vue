<template>
  <div class="cd-card">
    <div class="cd-card-title">
      <i class="fa fa-cubes mr-1"></i>
      <span>{{ __("Hammadde Hazırlık Durumu (ATP)") }}</span>
    </div>

    <div v-if="atpMaterials.length === 0" class="cd-empty-sub">
      {{ __("Bu mamul için hammadde ATP detayı bulunamadı.") }}
    </div>
    <div v-else class="cd-atp-list">
      <div v-for="mat in atpMaterials" :key="mat.item_code" class="cd-atp-row">
        <div class="cd-atp-top">
          <div class="cd-atp-info">
            <strong>{{ mat.item_code }}</strong>
            <span v-if="mat.item_name" class="cd-atp-name">{{ mat.item_name }}</span>
          </div>
          <span :class="['cd-atp-badge', atpClass(mat.atp_status)]">
            {{ atpLabel(mat.atp_status) }}
          </span>
        </div>
        <div class="cd-atp-nums">
          <span>{{ __("Gerekli") }}: {{ formatQty(mat.required_qty) }} {{ mat.uom ? __(mat.uom) : "" }}</span>
          <span>{{ __("Serbest") }}: {{ formatQty(mat.free_stock) }}</span>
          <span v-if="(mat.shortage_qty ?? 0) > 0" class="text-danger">
            {{ __("Eksik") }}: {{ formatQty(mat.shortage_qty) }}
          </span>
        </div>
        <div class="cd-bridge-wrap">
          <button
            type="button"
            class="cd-bridge-btn"
            @click="$emit('openInPurchasing', mat.item_code, mat.first_shortage_week)"
          >
            {{ __("Satınalma Sekmesinde Aç →") }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { formatQty, atpLabel, atpClass } from "../../composables/useCockpitState";
import type { CapacityMaterialAtp } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  atpMaterials: CapacityMaterialAtp[];
}>();

defineEmits<{
  (e: "openInPurchasing", itemCode: string, firstShortageWeek?: string | null): void;
}>();
</script>

<style scoped>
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

.cd-empty-sub { font-size: 11px; color: var(--cockpit-text-muted); }

.cd-atp-list { display: flex; flex-direction: column; gap: 6px; }

.cd-atp-row {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 7px 9px;
  font-size: 11px;
}

.cd-atp-top {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px;
}

.cd-atp-info { display: flex; flex-direction: column; min-width: 0; }
.cd-atp-name { font-size: 10px; color: var(--cockpit-text-muted); }

.cd-atp-badge {
  font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 999px; white-space: nowrap;
}
.atp-ready { background: rgba(22, 163, 74, 0.14); color: #15803d; }
.atp-transit { background: rgba(2, 132, 199, 0.15); color: #0284c7; }
.atp-shortage { background: rgba(220, 38, 38, 0.14); color: #dc2626; }

:global([data-theme="dark"]) .atp-ready,
:global(body.dark) .atp-ready { color: #86efac; }
:global([data-theme="dark"]) .atp-transit,
:global(body.dark) .atp-transit { color: #7dd3fc; }
:global([data-theme="dark"]) .atp-shortage,
:global(body.dark) .atp-shortage { color: #fca5a5; }

.cd-atp-nums {
  display: flex; flex-wrap: wrap; gap: 10px; margin-top: 4px;
  font-size: 10px; color: var(--cockpit-text-muted);
}

.cd-bridge-wrap { margin-top: 6px; display: flex; justify-content: flex-end; }

.cd-bridge-btn {
  border: 1px solid var(--cockpit-accent);
  background: rgba(79, 70, 229, 0.1);
  color: var(--cockpit-accent);
  border-radius: 5px;
  padding: 3px 8px;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
}

.cd-bridge-btn:hover {
  background: var(--cockpit-accent);
  color: #ffffff;
}
</style>
