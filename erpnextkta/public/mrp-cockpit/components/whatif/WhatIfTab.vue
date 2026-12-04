<template>
  <div class="whatif-tab">
    <WhatIfSandboxBar />

    <!-- Bottom Split Results: 58% Left Delta Table / 42% Right Charts -->
    <div class="wi-results-split">
      <div class="wi-left-pane">
        <div class="wi-table-header">
          <div class="wi-table-title">
            <i class="fa fa-exchange mr-1"></i>
            <span>{{ __("Hammadde & Satınalma Fark Analizi") }}</span>
            <span v-if="deltaRows.length > 0" class="wi-delta-count">
              {{ deltaRows.length }} {{ __("Etkilenen Kalem") }}
            </span>
          </div>
          <button
            type="button"
            class="wi-btn-csv"
            :disabled="deltaRows.length === 0"
            @click="exportWhatIfDeltaCsv"
          >
            <i class="fa fa-download mr-1"></i>{{ __("Senaryo Farkını CSV'ye Aktar") }}
          </button>
        </div>

        <div class="wi-table-scroll">
          <div v-if="!whatIfResult" class="wi-empty">
            <i class="fa fa-sliders fa-2x mb-2"></i>
            <div>{{ __("Varsayım ekleyip 'Senaryoyu Hesapla' butonuna basınız.") }}</div>
          </div>
          <div v-else-if="deltaRows.length === 0" class="wi-empty">
            <i class="fa fa-check-circle fa-2x mb-2"></i>
            <div>{{ __("Bu senaryoda hammadde sipariş veya eksik miktarlarında fark oluşmadı.") }}</div>
          </div>
          <table v-else class="wi-table">
            <thead>
              <tr>
                <th>{{ __("Hammadde") }}</th>
                <th class="text-right">{{ __("Mevcut Sipariş") }}</th>
                <th class="text-right">{{ __("Senaryo Sipariş") }}</th>
                <th class="text-right">{{ __("Sipariş Farkı") }}</th>
                <th class="text-right">{{ __("Net Fark") }}</th>
                <th>{{ __("İlk Eksik Hafta") }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in deltaRows" :key="row.item_code">
                <td>
                  <div class="wi-item-code">{{ row.item_code }}</div>
                  <div v-if="row.item_name" class="wi-item-sub">{{ row.item_name }}</div>
                </td>
                <td class="text-right">{{ formatQty(row.baseline_order) }}</td>
                <td class="text-right"><strong>{{ formatQty(row.scenario_order) }}</strong></td>
                <td class="text-right">
                  <span :class="['wi-delta-pill', deltaClass(row.order_delta ?? row.delta_order)]">
                    {{ (row.order_delta ?? row.delta_order ?? 0) > 0 ? "+" : "" }}{{ formatQty(row.order_delta ?? row.delta_order ?? 0) }}
                  </span>
                </td>
                <td class="text-right">
                  <span :class="['wi-delta-pill', deltaClass(row.net_delta ?? row.delta_net)]">
                    {{ (row.net_delta ?? row.delta_net ?? 0) > 0 ? "+" : "" }}{{ formatQty(row.net_delta ?? row.delta_net ?? 0) }}
                  </span>
                </td>
                <td>
                  <span>{{ row.baseline_shortage_week || "-" }}</span>
                  <span class="mx-1">→</span>
                  <strong>{{ row.scenario_shortage_week || "-" }}</strong>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="wi-right-pane">
        <WhatIfChartsPanel />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useCockpitState, formatQty } from "../../composables/useCockpitState";
import { useCockpitExport } from "../../composables/useCockpitExport";
import WhatIfSandboxBar from "./WhatIfSandboxBar.vue";
import WhatIfChartsPanel from "./WhatIfChartsPanel.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const { whatIfResult } = useCockpitState();
const { exportWhatIfDeltaCsv } = useCockpitExport();

const deltaRows = computed(() => whatIfResult.value?.material_deltas ?? []);

function deltaClass(val?: number): string {
  const num = val ?? 0;
  if (num > 0) return "is-up";
  if (num < 0) return "is-down";
  return "is-zero";
}
</script>

<style scoped>
.whatif-tab {
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1 1 0%;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.wi-results-split {
  display: flex;
  gap: 10px;
  flex: 1 1 0%;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
}

.wi-left-pane {
  flex: 0 0 58%;
  max-width: 58%;
  min-width: 0;
  min-height: 0;
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 10px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  box-shadow: var(--cockpit-shadow);
}

.wi-right-pane {
  flex: 1 1 42%;
  min-width: 0;
  min-height: 0;
  overflow-y: auto;
}

.wi-table-header {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: 8px; padding: 10px 12px; border-bottom: 1px solid var(--cockpit-border); flex-shrink: 0;
}

.wi-table-title {
  display: flex; align-items: center; gap: 6px;
  font-size: 12px; font-weight: 700; color: var(--cockpit-text);
}

.wi-delta-count {
  font-size: 11px; padding: 1px 7px; border-radius: 999px;
  background: var(--cockpit-subtle); border: 1px solid var(--cockpit-border); color: var(--cockpit-text-muted);
}

.wi-btn-csv {
  height: 28px; padding: 0 10px; border-radius: 6px; font-size: 12px; font-weight: 600;
  cursor: pointer; display: inline-flex; align-items: center; white-space: nowrap;
  border: 1px solid var(--cockpit-border); background: var(--cockpit-card-bg); color: var(--cockpit-text);
}
.wi-btn-csv:disabled { opacity: 0.6; cursor: not-allowed; }

.wi-table-scroll { flex: 1 1 0%; overflow: auto; min-height: 0; }
.wi-empty { padding: 36px 16px; text-align: center; color: var(--cockpit-text-muted); font-size: 12px; }

.wi-table { width: 100%; border-collapse: collapse; font-size: 12px; }
.wi-table th {
  position: sticky; top: 0; background: var(--cockpit-header-bg); color: var(--cockpit-text-muted);
  font-size: 11px; font-weight: 700; padding: 8px; border-bottom: 1px solid var(--cockpit-border); white-space: nowrap;
}
.wi-table td {
  padding: 7px 8px; border-bottom: 1px solid var(--cockpit-border-subtle);
  color: var(--cockpit-text); vertical-align: middle;
}

.wi-item-code { font-weight: 700; color: var(--cockpit-accent); }
.wi-item-sub { font-size: 10px; color: var(--cockpit-text-muted); }

.wi-delta-pill { font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; }
.wi-delta-pill.is-up { background: rgba(220, 38, 38, 0.14); color: #dc2626; }
.wi-delta-pill.is-down { background: rgba(22, 163, 74, 0.14); color: #15803d; }
.wi-delta-pill.is-zero { color: var(--cockpit-text-muted); }

:global([data-theme="dark"]) .wi-delta-pill.is-up,
:global(body.dark) .wi-delta-pill.is-up { color: #fca5a5; }
:global([data-theme="dark"]) .wi-delta-pill.is-down,
:global(body.dark) .wi-delta-pill.is-down { color: #86efac; }

@media (max-width: 992px) {
  .wi-results-split { flex-direction: column; overflow-y: auto; }
  .wi-left-pane, .wi-right-pane { flex: none; max-width: 100%; width: 100%; }
  .wi-table-scroll { max-height: 360px; }
}
</style>
