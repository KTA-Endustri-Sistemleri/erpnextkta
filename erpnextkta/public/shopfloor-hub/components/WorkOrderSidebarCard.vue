<script setup lang="ts">
import type { WorkOrderSummary } from "../types";
import ReworkBadge from "./rework/ReworkBadge.vue";

const __ = (...args: any[]) => (window as any).__(...args);

defineProps<{
  wo: WorkOrderSummary;
  selected: boolean;
}>();

const emit = defineEmits<{
  (e: "select", wo: WorkOrderSummary): void;
}>();

function getProgressPercent(produced: number, qty: number): number {
  const t = Number(qty) || 0;
  if (t <= 0) return 0;
  return Math.min(100, Math.round(((Number(produced) || 0) / t) * 100));
}
</script>

<template>
  <div
    class="wo-sidebar-card"
    :class="{ selected, 'is-rework-card': Number(wo.custom_is_rework || 0) === 1 }"
    @click="emit('select', wo)"
  >
    <div class="wo-card-top">
      <div class="wo-name-group">
        <span class="wo-name">{{ wo.name }}</span>
        <span v-if="selected" class="active-badge">{{ __("Seçili") }}</span>
      </div>
      <span
        class="status-pill"
        :class="'status-' + (wo.status || '').toLowerCase().replace(/\s+/g, '-')"
      >
        {{ __(wo.status) }}
      </span>
    </div>

    <div v-if="Number(wo.custom_is_rework || 0) === 1" class="wo-card-rework-row">
      <ReworkBadge
        :is-rework="wo.custom_is_rework"
        :scope="wo.custom_rework_scope"
        :reason="wo.custom_rework_reason"
        :parent-work-order="wo.custom_parent_work_order"
        :non-conformance="wo.custom_non_conformance"
        compact
      />
    </div>
    <div
      v-else-if="wo.open_linked_rework_wos && wo.open_linked_rework_wos.length > 0"
      class="wo-card-rework-row"
    >
      <span
        class="linked-rework-pill"
        :title="wo.open_linked_rework_wos.join(', ')"
      >
        ⚠️ {{ __("{0} Açık Rework", [wo.open_linked_rework_wos.length]) }}
      </span>
    </div>

    <div class="wo-card-item">
      <span class="item-code">{{ wo.production_item }}</span>
      <span
        v-if="wo.item_name && wo.item_name !== wo.production_item"
        class="item-name"
      >
        {{ wo.item_name }}
      </span>
    </div>

    <div class="wo-card-progress">
      <div class="progress-labels">
        <span>
          <strong>{{ wo.produced_qty }}</strong> / {{ wo.qty }} {{ __("Adet") }}
        </span>
        <span>%{{ getProgressPercent(wo.produced_qty, wo.qty) }}</span>
      </div>
      <div class="mini-progress-track">
        <div
          class="mini-progress-bar"
          :style="{ width: getProgressPercent(wo.produced_qty, wo.qty) + '%' }"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.wo-sidebar-card {
  padding: 0.75rem 0.85rem;
  background: var(--card-bg, #ffffff);
  border: 1.5px solid var(--border-color, #e2e8f0);
  border-radius: 0.65rem;
  cursor: pointer;
  transition: all 0.15s ease-in-out;
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
}

.wo-sidebar-card:hover {
  border-color: #93c5fd;
  transform: translateX(2px);
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.04);
}

.wo-sidebar-card.is-rework-card {
  border-left: 3px solid #ea580c;
}

.wo-sidebar-card.selected {
  border-color: #2563eb;
  background: rgba(37, 99, 235, 0.05);
  box-shadow: 0 0 0 1px #2563eb;
}

.wo-card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
}

.wo-name-group {
  min-width: 0;
  flex: 1;
  display: flex;
  align-items: center;
  gap: 0.35rem;
  overflow: hidden;
}

.wo-name {
  font-weight: 800;
  font-size: 0.88rem;
  color: #2563eb;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

[data-theme="dark"] .wo-name {
  color: #60a5fa;
}

.active-badge {
  font-size: 0.58rem;
  font-weight: 800;
  background: #2563eb;
  color: #ffffff;
  padding: 0.08rem 0.32rem;
  border-radius: 9999px;
  text-transform: uppercase;
  white-space: nowrap;
  flex-shrink: 0;
}

.status-pill {
  padding: 0.12rem 0.45rem;
  border-radius: 9999px;
  font-size: 0.68rem;
  font-weight: 700;
  text-transform: uppercase;
  white-space: nowrap;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
}

.status-draft { background: #fef3c7; color: #b45309; }
.status-in-process { background: #dbeafe; color: #1d4ed8; }
.status-not-started { background: #f1f5f9; color: #475569; }
.status-completed { background: #dcfce7; color: #15803d; }
.status-cancelled { background: #fee2e2; color: #b91c1c; }

[data-theme="dark"] .status-draft { background: rgba(245, 158, 11, 0.2); color: #fbbf24; }
[data-theme="dark"] .status-in-process { background: rgba(59, 130, 246, 0.2); color: #93c5fd; }
[data-theme="dark"] .status-not-started { background: rgba(148, 163, 184, 0.18); color: #cbd5e1; }
[data-theme="dark"] .status-completed { background: rgba(34, 197, 94, 0.2); color: #4ade80; }
[data-theme="dark"] .status-cancelled { background: rgba(239, 68, 68, 0.2); color: #fca5a5; }

.wo-card-rework-row {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem;
  min-width: 0;
}

.linked-rework-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  padding: 0.08rem 0.4rem;
  border-radius: 9999px;
  font-size: 0.64rem;
  font-weight: 700;
  background: #fffbeb;
  border: 1px solid #fde68a;
  color: #b45309;
}

[data-theme="dark"] .linked-rework-pill {
  background: rgba(245, 158, 11, 0.18);
  border-color: rgba(251, 191, 36, 0.35);
  color: #fcd34d;
}

.wo-card-item {
  display: flex;
  flex-direction: column;
  gap: 0.1rem;
  min-width: 0;
}

.item-code {
  font-size: 0.82rem;
  font-weight: 700;
  color: var(--text-color, #0f172a);
}

.item-name {
  font-size: 0.74rem;
  color: var(--text-muted, #64748b);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.wo-card-progress {
  display: flex;
  flex-direction: column;
  gap: 0.2rem;
  margin-top: 0.15rem;
}

.progress-labels {
  display: flex;
  justify-content: space-between;
  font-size: 0.7rem;
  color: var(--text-muted, #64748b);
}

.mini-progress-track {
  height: 5px;
  background: #e2e8f0;
  border-radius: 9999px;
  overflow: hidden;
}

[data-theme="dark"] .mini-progress-track {
  background: rgba(255, 255, 255, 0.1);
}

.mini-progress-bar {
  height: 100%;
  background: #16a34a;
  border-radius: 9999px;
  transition: width 0.3s ease;
}
</style>
