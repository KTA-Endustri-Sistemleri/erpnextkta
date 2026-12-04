<template>
  <section class="cockpit-kpi-strip" :aria-label="__('Kritik MRP Göstergeleri')">
    <!-- 1. Bugün Sipariş Ver (Lead Time Kritik) -->
    <button
      type="button"
      :class="['kpi-card kpi-danger', { active: isQuickActive('order_now') }]"
      @click="toggleQuickFilter('order_now')"
    >
      <div class="kpi-card-top">
        <span class="kpi-label">{{ __("Bugün Sipariş Ver (Lead Time Kritik)") }}</span>
        <span class="kpi-icon-wrap kpi-icon-danger">
          <i class="fa fa-bell"></i>
        </span>
      </div>
      <div class="kpi-value-row">
        <span class="kpi-main-val">{{ kpis?.order_now_count ?? 0 }}</span>
        <span class="kpi-unit">{{ __("Kalem") }}</span>
      </div>
      <div class="kpi-sub">
        {{ __("Temin süresi nedeniyle hemen sipariş açılmalı") }}
      </div>
    </button>

    <!-- 2. Acil Eksik (< 4 Hafta) -->
    <button
      type="button"
      :class="['kpi-card kpi-warning', { active: isQuickActive('urgent') }]"
      @click="toggleQuickFilter('urgent')"
    >
      <div class="kpi-card-top">
        <span class="kpi-label">{{ __("Acil Eksik (< 4 Hafta)") }}</span>
        <span class="kpi-icon-wrap kpi-icon-warning">
          <i class="fa fa-exclamation-triangle"></i>
        </span>
      </div>
      <div class="kpi-value-row">
        <span class="kpi-main-val">{{ kpis?.urgent_shortage_count ?? 0 }}</span>
        <span class="kpi-unit">{{ __("Kalem") }}</span>
        <span
          v-if="(kpis?.urgent_order_total ?? 0) > 0"
          class="kpi-amount-pill"
        >
          {{
            kpis?.urgent_order_currency
              ? formatMoney(kpis?.urgent_order_total, kpis?.urgent_order_currency)
              : `${formatQty(kpis?.urgent_order_total)} ${__("Sipariş")}`
          }}
        </span>
      </div>
      <div class="kpi-sub">
        {{ __("Önümüzdeki 4 hafta içinde net eksik riski") }}
      </div>
    </button>

    <!-- 3. Antrepo Kurtarıcı Sinyali -->
    <button
      type="button"
      :class="['kpi-card kpi-info', { active: isQuickActive('bonded_rescue') }]"
      @click="toggleQuickFilter('bonded_rescue')"
    >
      <div class="kpi-card-top">
        <span class="kpi-label">{{ __("Antrepo Kurtarıcı Sinyali") }}</span>
        <span class="kpi-icon-wrap kpi-icon-info">
          <i class="fa fa-life-ring"></i>
        </span>
      </div>
      <div class="kpi-value-row">
        <span class="kpi-main-val">{{ kpis?.bonded_rescue_count ?? 0 }}</span>
        <span class="kpi-unit">{{ __("Kalem") }}</span>
      </div>
      <div class="kpi-sub">
        {{ __("Yeni PO yerine antrepo çekimiyle kurtarılabilir") }}
      </div>
    </button>

    <!-- 4. Kapasite / Uyuşmazlık Riski -->
    <button
      type="button"
      :class="['kpi-card kpi-critical', { active: isQuickActive('uyusmazlikta') }]"
      @click="handleRiskCardClick"
    >
      <div class="kpi-card-top">
        <span class="kpi-label">{{ __("Kapasite / Uyuşmazlık Riski") }}</span>
        <span class="kpi-icon-wrap kpi-icon-critical">
          <i class="fa fa-shield"></i>
        </span>
      </div>
      <div class="kpi-value-row">
        <span class="kpi-main-val">{{ kpis?.dispute_count ?? 0 }}</span>
        <span class="kpi-unit">{{ __("Uyuşmazlık") }}</span>
        <span class="kpi-bottleneck-pill">
          {{ kpis?.bottleneck_group_count ?? 0 }} {{ __("Darboğaz Grup") }}
        </span>
      </div>
      <div class="kpi-sub">
        {{ __("Bloke mal kabul kayıtları ve kapasite aşımı") }}
      </div>
    </button>
  </section>
</template>

<script setup lang="ts">
import { useCockpitState, formatMoney, formatQty } from "../composables/useCockpitState";
import type { PurchasingQuickFilter } from "../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const { activeTab, filters, kpis, toggleQuickFilter } = useCockpitState();

function isQuickActive(qf: PurchasingQuickFilter): boolean {
  return activeTab.value === "purchasing" && filters.quick_filter === qf;
}

function handleRiskCardClick() {
  if ((kpis.value?.dispute_count ?? 0) === 0 && (kpis.value?.bottleneck_group_count ?? 0) > 0) {
    activeTab.value = "capacity";
    return;
  }
  toggleQuickFilter("uyusmazlikta");
}
</script>

<style scoped>
.cockpit-kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  flex-shrink: 0;
  min-width: 0;
}

.kpi-card {
  text-align: left;
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 4px;
  transition: transform 0.12s ease, border-color 0.15s ease, box-shadow 0.15s ease;
  box-shadow: var(--cockpit-shadow);
  min-width: 0;
}

.kpi-card:hover {
  transform: translateY(-1px);
  border-color: var(--cockpit-accent);
}

.kpi-card.active.kpi-danger {
  border-color: #ef4444;
  box-shadow: 0 0 0 2px rgba(239, 68, 68, 0.22);
}

.kpi-card.active.kpi-warning {
  border-color: #f59e0b;
  box-shadow: 0 0 0 2px rgba(245, 158, 11, 0.22);
}

.kpi-card.active.kpi-info {
  border-color: #0284c7;
  box-shadow: 0 0 0 2px rgba(2, 132, 199, 0.22);
}

.kpi-card.active.kpi-critical {
  border-color: #991b1b;
  box-shadow: 0 0 0 2px rgba(153, 27, 27, 0.25);
}

.kpi-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.kpi-label {
  font-size: 11px;
  font-weight: 700;
  color: var(--cockpit-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.kpi-icon-wrap {
  width: 24px;
  height: 24px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  flex-shrink: 0;
}

.kpi-icon-danger {
  background: rgba(239, 68, 68, 0.14);
  color: #dc2626;
}

.kpi-icon-warning {
  background: rgba(245, 158, 11, 0.15);
  color: #d97706;
}

.kpi-icon-info {
  background: rgba(2, 132, 199, 0.15);
  color: #0284c7;
}

.kpi-icon-critical {
  background: rgba(153, 27, 27, 0.16);
  color: #b91c1c;
}

.kpi-value-row {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 6px;
}

.kpi-main-val {
  font-size: 20px;
  font-weight: 800;
  color: var(--cockpit-text);
  line-height: 1.1;
}

.kpi-unit {
  font-size: 11px;
  font-weight: 600;
  color: var(--cockpit-text-muted);
}

.kpi-amount-pill,
.kpi-bottleneck-pill {
  margin-left: auto;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--cockpit-subtle);
  color: var(--cockpit-text);
  border: 1px solid var(--cockpit-border);
  white-space: nowrap;
}

.kpi-sub {
  font-size: 11px;
  color: var(--cockpit-text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 1100px) {
  .cockpit-kpi-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 560px) {
  .cockpit-kpi-strip {
    grid-template-columns: 1fr;
  }
}
</style>
