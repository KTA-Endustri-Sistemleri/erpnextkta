<template>
  <div class="capacity-tab">
    <div :class="['cap-left-pane', { 'has-drawer': isCapacityDetailOpen }]">
      <div class="cap-toolbar">
        <div class="cap-readonly-badge">
          <i class="fa fa-lock mr-1"></i>
          <span>{{ __("Salt-Okunur Bağlam · İş Emri Yönetimi Shopfloor Hub'dadır") }}</span>
        </div>

        <div class="cap-view-switcher" role="group" :aria-label="__('Kapasite Görünümü')">
          <button
            type="button"
            :class="['cap-view-btn', { active: capacityViewMode === 'leveled' }]"
            @click="capacityViewMode = 'leveled'"
          >
            {{ __("Kapasite Planı (Dengelenmiş)") }}
          </button>
          <button
            type="button"
            :class="['cap-view-btn', { active: capacityViewMode === 'psw' }]"
            @click="capacityViewMode = 'psw'"
          >
            {{ __("PSW (Ham Talep)") }}
          </button>
          <button
            type="button"
            :class="['cap-view-btn', { active: capacityViewMode === 'ship' }]"
            @click="capacityViewMode = 'ship'"
          >
            {{ __("Sevk Haftası") }}
          </button>
        </div>
      </div>

      <CapacityMatrixTable />
    </div>

    <div
      v-if="isCapacityDetailOpen"
      class="cap-mobile-backdrop"
      @click="closeCapacityDetail"
    ></div>

    <div v-if="isCapacityDetailOpen" class="cap-right-pane">
      <CapacityDetailPanel />
    </div>
  </div>
</template>

<script setup lang="ts">
import { useCockpitState } from "../../composables/useCockpitState";
import CapacityMatrixTable from "./CapacityMatrixTable.vue";
import CapacityDetailPanel from "./CapacityDetailPanel.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const { capacityViewMode, isCapacityDetailOpen, closeCapacityDetail } = useCockpitState();
</script>

<style scoped>
.capacity-tab {
  display: flex;
  flex: 1 1 0%;
  min-height: 0;
  min-width: 0;
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 10px;
  overflow: hidden;
  box-shadow: var(--cockpit-shadow);
  position: relative;
}

.cap-left-pane {
  flex: 1 1 100%;
  max-width: 100%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.cap-left-pane.has-drawer {
  flex: 0 0 64%;
  max-width: 64%;
}

.cap-right-pane {
  flex: 0 0 36%;
  max-width: 36%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.cap-mobile-backdrop {
  display: none;
}

.cap-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  flex-shrink: 0;
}

.cap-readonly-badge {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 700;
  padding: 4px 10px;
  border-radius: 999px;
  background: rgba(2, 132, 199, 0.12);
  color: #0284c7;
  border: 1px solid rgba(2, 132, 199, 0.3);
}

:global([data-theme="dark"]) .cap-readonly-badge,
:global(body.dark) .cap-readonly-badge {
  color: #7dd3fc;
}

.cap-view-switcher {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 3px;
  padding: 2px;
  border-radius: 6px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
}

.cap-view-btn {
  border: none;
  background: transparent;
  color: var(--cockpit-text-muted);
  font-size: 11px;
  font-weight: 600;
  padding: 4px 9px;
  border-radius: 5px;
  cursor: pointer;
  white-space: nowrap;
}

.cap-view-btn.active {
  background: var(--cockpit-card-bg);
  color: var(--cockpit-accent);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}

@media (max-width: 992px) {
  .cap-left-pane.has-drawer {
    flex: 1 1 100%;
    max-width: 100%;
  }

  .cap-right-pane {
    flex: none;
    max-width: none;
    width: 0;
  }

  .cap-mobile-backdrop {
    display: block;
    position: fixed;
    inset: var(--navbar-height, 48px) 0 0 0;
    background: rgba(0, 0, 0, 0.45);
    z-index: 1040;
  }
}
</style>
