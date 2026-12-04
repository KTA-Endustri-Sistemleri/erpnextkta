<template>
  <header class="cockpit-header">
    <!-- Left: Brand Title & Strategy Badge -->
    <div class="cockpit-header-left">
      <div class="cockpit-brand">
        <span class="cockpit-brand-icon" aria-hidden="true">
          <i class="fa fa-compass"></i>
        </span>
        <div class="cockpit-brand-text">
          <h1 class="cockpit-title">{{ __("KTA MRP Kokpiti") }}</h1>
          <span
            :class="[
              'cockpit-strategy-badge',
              isCapacityLeveled ? 'is-leveled' : 'is-classic',
            ]"
            :title="__('Aktif İş Emri Tüketim Stratejisi')"
          >
            <i class="fa fa-bolt mr-1"></i>
            {{ strategyLabel }}
          </span>
        </div>
      </div>
    </div>

    <!-- Center: 3-Screen Navigation Tabs -->
    <nav class="cockpit-nav-tabs" :aria-label="__('MRP Kokpit Sekmeleri')">
      <button
        type="button"
        :class="['cockpit-tab-btn', { active: activeTab === 'purchasing' }]"
        @click="activeTab = 'purchasing'"
      >
        <i class="fa fa-shopping-cart mr-1"></i>
        <span>{{ __("Malzeme & Satınalma") }}</span>
      </button>

      <button
        type="button"
        :class="['cockpit-tab-btn', { active: activeTab === 'capacity' }]"
        @click="activeTab = 'capacity'"
      >
        <i class="fa fa-industry mr-1"></i>
        <span>{{ __("Kapasite & Üretim Özeti") }}</span>
      </button>

      <button
        type="button"
        :class="['cockpit-tab-btn', { active: activeTab === 'whatif' }]"
        @click="activeTab = 'whatif'"
      >
        <i class="fa fa-flask mr-1"></i>
        <span>{{ __("Senaryo (What-If)") }}</span>
      </button>
    </nav>

    <!-- Right: Horizon, Supplier, Item Group, Refresh -->
    <div class="cockpit-header-controls">
      <div class="cockpit-horizon-group" :title="__('Planlama Tarih Ufku')">
        <input
          v-model="filters.from_date"
          type="date"
          class="cockpit-ctrl-input cockpit-date-input"
          :aria-label="__('Başlangıç Tarihi')"
          @change="handleFromDateChange"
        />
        <span class="cockpit-date-sep">–</span>
        <input
          v-model="filters.to_date"
          type="date"
          class="cockpit-ctrl-input cockpit-date-input"
          :aria-label="__('Bitiş Tarihi')"
          @change="handleToDateChange"
        />
      </div>

      <select
        v-model="filters.supplier"
        class="cockpit-ctrl-select"
        :aria-label="__('Tedarikçi')"
        @change="fetchCockpitSnapshot"
      >
        <option value="">{{ __("Tüm Tedarikçiler") }}</option>
        <option
          v-for="sup in availableSuppliers"
          :key="sup"
          :value="sup"
        >
          {{ sup }}
        </option>
      </select>

      <select
        v-model="filters.item_group"
        class="cockpit-ctrl-select"
        :aria-label="__('Ürün Grubu')"
        @change="fetchCockpitSnapshot"
      >
        <option value="">{{ __("Tüm Ürün Grupları") }}</option>
        <option
          v-for="grp in availableItemGroups"
          :key="grp"
          :value="grp"
        >
          {{ __(grp) }}
        </option>
      </select>

      <button
        type="button"
        class="cockpit-refresh-btn"
        :disabled="loading"
        :title="__('Verileri Yenile')"
        @click="fetchCockpitSnapshot"
      >
        <i :class="['fa fa-refresh', { 'fa-spin': loading }]"></i>
        <span class="cockpit-refresh-label">{{ __("Yenile") }}</span>
      </button>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useCockpitState } from "../composables/useCockpitState";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  activeTab,
  filters,
  settings,
  loading,
  availableSuppliers,
  availableItemGroups,
  fetchCockpitSnapshot,
  handleFromDateChange,
  handleToDateChange,
} = useCockpitState();

const isCapacityLeveled = computed(() => {
  if (settings.value?.is_capacity_leveled_consumption !== undefined) {
    return Boolean(settings.value.is_capacity_leveled_consumption);
  }
  return !(settings.value?.wo_consumption_strategy || "").includes("Klasik");
});

const strategyLabel = computed(() => {
  if (isCapacityLeveled.value) {
    return __("Zaman Fazlı WO Kalan Tüketimi");
  }
  return __("Anlık Stok Rezervasyonu (Klasik)");
});
</script>

<style scoped>
.cockpit-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  padding: 10px 14px;
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 10px;
  box-shadow: var(--cockpit-shadow);
  flex-shrink: 0;
  min-width: 0;
}

.cockpit-header-left {
  display: flex;
  align-items: center;
  min-width: 0;
}

.cockpit-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.cockpit-brand-icon {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  background: linear-gradient(135deg, #4f46e5, #0284c7);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 16px;
  flex-shrink: 0;
}

.cockpit-brand-text {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  min-width: 0;
}

.cockpit-title {
  margin: 0;
  font-size: 15px;
  font-weight: 700;
  color: var(--cockpit-text);
  line-height: 1.2;
  white-space: nowrap;
}

.cockpit-strategy-badge {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  white-space: nowrap;
}

.cockpit-strategy-badge.is-leveled {
  background: rgba(79, 70, 229, 0.12);
  color: #4f46e5;
  border: 1px solid rgba(79, 70, 229, 0.25);
}

.cockpit-strategy-badge.is-classic {
  background: rgba(217, 119, 6, 0.12);
  color: #b45309;
  border: 1px solid rgba(217, 119, 6, 0.28);
}

.cockpit-nav-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 3px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 8px;
  min-width: 0;
}

.cockpit-tab-btn {
  border: none;
  background: transparent;
  color: var(--cockpit-text-muted);
  font-size: 12px;
  font-weight: 600;
  padding: 6px 12px;
  border-radius: 6px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  transition: all 0.15s ease;
  white-space: nowrap;
}

.cockpit-tab-btn:hover {
  color: var(--cockpit-text);
  background: var(--cockpit-card-bg);
}

.cockpit-tab-btn.active {
  background: var(--cockpit-card-bg);
  color: #4f46e5;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}

.cockpit-header-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.cockpit-horizon-group {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 2px 6px;
}

.cockpit-ctrl-input,
.cockpit-ctrl-select {
  height: 28px;
  font-size: 12px;
  color: var(--cockpit-text);
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 2px 8px;
  outline: none;
  min-width: 0;
}

.cockpit-date-input {
  border: none;
  background: transparent;
  padding: 2px 4px;
  width: 112px;
}

.cockpit-date-sep {
  color: var(--cockpit-text-muted);
  font-size: 12px;
}

.cockpit-ctrl-select {
  max-width: 165px;
}

.cockpit-refresh-btn {
  height: 28px;
  padding: 0 10px;
  border-radius: 6px;
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  color: var(--cockpit-text);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.cockpit-refresh-btn:hover:not(:disabled) {
  border-color: #4f46e5;
  color: #4f46e5;
}

.cockpit-refresh-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

@media (max-width: 768px) {
  .cockpit-header {
    padding: 8px 10px;
  }
  .cockpit-nav-tabs {
    width: 100%;
  }
  .cockpit-tab-btn {
    flex: 1 1 auto;
    justify-content: center;
    padding: 6px 8px;
    font-size: 11px;
  }
  .cockpit-header-controls {
    width: 100%;
  }
  .cockpit-ctrl-select {
    flex: 1 1 130px;
    max-width: none;
  }
}
</style>
