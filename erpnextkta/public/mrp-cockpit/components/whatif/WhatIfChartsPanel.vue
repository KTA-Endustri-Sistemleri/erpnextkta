<template>
  <div class="wic-panel">
    <!-- 1. Grup Kapasite Doluluk Karşılaştırma Grafiği -->
    <div class="wic-card">
      <div class="wic-card-header">
        <div class="wic-card-title">
          <i class="fa fa-bar-chart mr-1"></i>
          <span>{{ __("Grup Kapasite Doluluk Karşılaştırması") }}</span>
        </div>
        <div class="wic-legend">
          <span class="wic-leg-item">
            <span class="wic-dot dot-base"></span>{{ __("Mevcut") }}
          </span>
          <span class="wic-leg-item">
            <span class="wic-dot dot-scen"></span>{{ __("Senaryo") }}
          </span>
          <span class="wic-leg-item">
            <span class="wic-line-mark"></span>%100
          </span>
        </div>
      </div>

      <div v-if="capacityRows.length === 0" class="wic-empty">
        {{ __("Simülasyon çalıştırıldığında grup kapasite karşılaştırması burada görünür.") }}
      </div>

      <div v-else class="wic-chart-list">
        <div v-for="row in capacityRows" :key="row.item_group" class="wic-chart-row">
          <div class="wic-row-top">
            <strong class="wic-grp-name">{{ __(row.item_group) }}</strong>
            <span class="wic-pct-summary">
              %{{ Math.round(row.baseline_peak_pct ?? 0) }} →
              <strong :class="(row.scenario_peak_pct ?? 0) > 100 ? 'text-danger' : 'text-primary'">
                %{{ Math.round(row.scenario_peak_pct ?? 0) }}
              </strong>
            </span>
          </div>

          <div class="wic-bars-area">
            <!-- 100% Threshold Line (positioned at 100 / maxScale) -->
            <div
              class="wic-threshold-line"
              :style="{ left: `${thresholdLeftPct}%` }"
              :title="__('%100 Kapasite Eşiği')"
            ></div>

            <div class="wic-bar-row">
              <div
                class="wic-bar bar-base"
                :style="{ width: `${barWidthPct(row.baseline_peak_pct)}%` }"
              ></div>
            </div>
            <div class="wic-bar-row">
              <div
                :class="['wic-bar bar-scen', (row.scenario_peak_pct ?? 0) > 100 ? 'is-over' : '']"
                :style="{ width: `${barWidthPct(row.scenario_peak_pct)}%` }"
              ></div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- 2. Risk Altındaki Müşteri Siparişleri -->
    <div class="wic-card">
      <div class="wic-card-header">
        <div class="wic-card-title">
          <i class="fa fa-exclamation-triangle text-danger mr-1"></i>
          <span>{{ __("Risk Altındaki Müşteri Siparişleri") }}</span>
        </div>
        <span class="wic-count-badge">{{ atRiskOrders.length }}</span>
      </div>

      <div v-if="atRiskOrders.length === 0" class="wic-empty">
        {{ __("Mevcut senaryoda risk altında müşteri siparişi bulunmuyor.") }}
      </div>

      <div v-else class="wic-so-list">
        <div
          v-for="so in atRiskOrders"
          :key="so.sales_order + (so.item_code || '')"
          class="wic-so-row"
        >
          <div class="wic-so-top">
            <a
              :href="`/app/sales-order/${encodeURIComponent(so.sales_order)}`"
              target="_blank"
              class="wic-so-link"
            >
              {{ so.sales_order }}
            </a>
            <span v-if="so.delivery_date" class="wic-so-date">{{ so.delivery_date }}</span>
          </div>
          <div class="wic-so-meta">
            <span>{{ so.customer_name || so.customer || "-" }}</span>
            <span v-if="so.item_code">{{ so.item_code }}</span>
            <span v-if="so.risk_reason" class="wic-risk-reason">{{ __(so.risk_reason) }}</span>
            <span v-if="(so.shortage_qty ?? so.qty)" class="wic-risk-qty">
              {{ __("Risk") }}: {{ formatQty(so.shortage_qty ?? so.qty) }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useCockpitState, formatQty } from "../../composables/useCockpitState";

const __ = (...args: any[]) => (window as any).__(...args);

const { whatIfResult } = useCockpitState();

const capacityRows = computed(() => {
  const raw = whatIfResult.value?.capacity_deltas ?? whatIfResult.value?.capacity_comparison ?? [];
  return raw.map((g) => {
    if (g.baseline_peak_pct !== undefined && g.scenario_peak_pct !== undefined) {
      return {
        item_group: g.item_group,
        baseline_peak_pct: g.baseline_peak_pct,
        scenario_peak_pct: g.scenario_peak_pct,
      };
    }
    const wks = g.weeks ?? [];
    const basePeak = wks.length > 0 ? Math.max(...wks.map((w) => Number(w.baseline_pct || 0))) : 0;
    const scenPeak = wks.length > 0 ? Math.max(...wks.map((w) => Number(w.scenario_pct || 0))) : 0;
    return {
      item_group: g.item_group,
      baseline_peak_pct: basePeak,
      scenario_peak_pct: scenPeak,
    };
  });
});

const atRiskOrders = computed(
  () => whatIfResult.value?.at_risk_orders ?? whatIfResult.value?.at_risk_sales_orders ?? []
);

const maxScale = computed(() => {
  let maxVal = 120;
  capacityRows.value.forEach((r) => {
    maxVal = Math.max(maxVal, r.baseline_peak_pct ?? 0, r.scenario_peak_pct ?? 0);
  });
  return Math.ceil(maxVal / 10) * 10;
});

const thresholdLeftPct = computed(() => {
  return Math.min(100, (100 / maxScale.value) * 100);
});

function barWidthPct(val?: number): number {
  const num = Math.max(0, val ?? 0);
  return Math.min(100, (num / maxScale.value) * 100);
}
</script>

<style scoped>
.wic-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  min-height: 0;
}

.wic-card {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 10px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: var(--cockpit-shadow);
}

.wic-card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.wic-card-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--cockpit-text);
  display: flex;
  align-items: center;
}

.wic-legend {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  color: var(--cockpit-text-muted);
}

.wic-leg-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.wic-dot {
  width: 9px;
  height: 9px;
  border-radius: 2px;
}

.dot-base { background: #94a3b8; }
.dot-scen { background: #4f46e5; }

.wic-line-mark {
  width: 2px;
  height: 11px;
  background: #dc2626;
}

.wic-empty {
  font-size: 12px;
  color: var(--cockpit-text-muted);
  padding: 12px 0;
  text-align: center;
}

.wic-chart-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.wic-chart-row {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.wic-row-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 11px;
}

.wic-grp-name {
  color: var(--cockpit-text);
}

.wic-pct-summary {
  color: var(--cockpit-text-muted);
}

.wic-bars-area {
  position: relative;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border-subtle);
  border-radius: 6px;
  padding: 5px 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.wic-threshold-line {
  position: absolute;
  top: 0;
  bottom: 0;
  width: 2px;
  background: rgba(220, 38, 38, 0.75);
  z-index: 2;
}

.wic-bar-row {
  height: 8px;
  width: 100%;
}

.wic-bar {
  height: 100%;
  border-radius: 0 4px 4px 0;
  transition: width 0.25s ease;
}

.bar-base {
  background: #94a3b8;
}

.bar-scen {
  background: #4f46e5;
}

.bar-scen.is-over {
  background: #dc2626;
}

.wic-count-badge {
  font-size: 11px;
  font-weight: 700;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text);
}

.wic-so-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 240px;
  overflow-y: auto;
}

.wic-so-row {
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 7px 9px;
  font-size: 11px;
}

.wic-so-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
}

.wic-so-link {
  font-weight: 700;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.wic-so-date {
  font-size: 10px;
  color: var(--cockpit-text-muted);
}

.wic-so-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 3px;
  color: var(--cockpit-text-muted);
}

.wic-risk-qty {
  margin-left: auto;
  font-weight: 700;
  color: #dc2626;
}

:global([data-theme="dark"]) .wic-risk-qty,
:global(body.dark) .wic-risk-qty {
  color: #fca5a5;
}
</style>
