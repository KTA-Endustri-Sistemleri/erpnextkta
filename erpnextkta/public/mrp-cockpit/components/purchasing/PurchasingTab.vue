<template>
  <div class="purchasing-tab">
    <div :class="['pt-left-pane', { 'has-drawer': isTraceabilityOpen }]">
      <PurchasingToolbar />
      <PurchasingMatrix />
      <PurchasingCartBar />
    </div>

    <div
      v-if="isTraceabilityOpen"
      class="pt-mobile-backdrop"
      @click="closeTraceabilityDrawer"
    ></div>

    <div v-if="isTraceabilityOpen" class="pt-right-pane">
      <TraceabilityDrawer />
    </div>
  </div>
</template>

<script setup lang="ts">
import { useCockpitState } from "../../composables/useCockpitState";
import PurchasingToolbar from "./PurchasingToolbar.vue";
import PurchasingMatrix from "./PurchasingMatrix.vue";
import PurchasingCartBar from "./PurchasingCartBar.vue";
import TraceabilityDrawer from "./TraceabilityDrawer.vue";

const __ = (...args: any[]) => (window as any).__(...args);

const { isTraceabilityOpen, closeTraceabilityDrawer } = useCockpitState();
</script>

<style scoped>
.purchasing-tab {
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

.pt-left-pane {
  flex: 1 1 100%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.pt-left-pane.has-drawer {
  flex: 0 0 63%;
  max-width: 63%;
}

.pt-right-pane {
  flex: 0 0 37%;
  max-width: 37%;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.pt-mobile-backdrop {
  display: none;
}

@media (max-width: 992px) {
  .pt-left-pane.has-drawer {
    flex: 1 1 100%;
    max-width: 100%;
  }

  .pt-right-pane {
    flex: none;
    max-width: none;
    width: 0;
  }

  .pt-mobile-backdrop {
    display: block;
    position: fixed;
    inset: var(--navbar-height, 48px) 0 0 0;
    background: rgba(0, 0, 0, 0.45);
    z-index: 1040;
  }
}
</style>
