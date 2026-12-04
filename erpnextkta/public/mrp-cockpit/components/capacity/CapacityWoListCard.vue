<template>
  <div class="cd-card">
    <div class="cd-card-title">
      <i class="fa fa-cogs mr-1"></i>
      <span>{{ __("Shopfloor İş Emri Özeti") }}</span>
      <a href="/app/shopfloor-hub" target="_blank" class="cd-hub-link">
        {{ __("Shopfloor Hub") }} <i class="fa fa-external-link"></i>
      </a>
    </div>

    <div v-if="workOrders.length === 0" class="cd-empty-sub">
      {{ __("Bu mamul için aktif Shopfloor iş emri kaydı bulunmuyor.") }}
    </div>
    <div v-else class="cd-wo-list">
      <div v-for="wo in workOrders" :key="wo.work_order" class="cd-wo-row">
        <div class="cd-wo-top">
          <a
            :href="`/app/work-order/${encodeURIComponent(wo.work_order)}`"
            target="_blank"
            class="cd-code-link"
          >
            {{ wo.work_order }}
          </a>
          <span class="cd-wo-status">{{ __(wo.status) }}</span>
          <span class="cd-wo-qty">
            {{ formatQty(wo.produced_qty) }} / {{ formatQty(wo.qty) }}
          </span>
        </div>
        <div v-if="(wo.operations ?? []).length > 0" class="cd-op-row">
          <span
            v-for="op in wo.operations"
            :key="op.operation + (op.sequence_id || '')"
            class="cd-op-pill"
          >
            {{ __(op.operation) }} %{{ Math.round(op.progress_pct ?? 0) }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { formatQty } from "../../composables/useCockpitState";
import type { ShopfloorWoSummary } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  workOrders: ShopfloorWoSummary[];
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

.cd-hub-link {
  margin-left: auto;
  font-size: 11px;
  font-weight: 600;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.cd-empty-sub {
  font-size: 11px;
  color: var(--cockpit-text-muted);
}

.cd-wo-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.cd-wo-row {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 7px 9px;
  font-size: 11px;
}

.cd-wo-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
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

.cd-wo-status,
.cd-wo-qty {
  font-size: 10px;
  color: var(--cockpit-text-muted);
}

.cd-op-row {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}

.cd-op-pill {
  font-size: 10px;
  padding: 1px 6px;
  border-radius: 4px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text);
}
</style>
