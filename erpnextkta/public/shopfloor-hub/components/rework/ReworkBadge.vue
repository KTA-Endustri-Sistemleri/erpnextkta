<script setup lang="ts">
import { computed } from "vue";
import {
  getReworkReasonLabel,
  getReworkScopeLabel,
} from "../../utils/reworkHelpers";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    isRework?: number | boolean | null;
    scope?: string | null;
    reason?: string | null;
    parentWorkOrder?: string | null;
    nonConformance?: string | null;
    compact?: boolean;
    showDetails?: boolean;
    useEnglishLabels?: boolean;
  }>(),
  {
    isRework: false,
    scope: null,
    reason: null,
    parentWorkOrder: null,
    nonConformance: null,
    compact: false,
    showDetails: true,
    useEnglishLabels: false,
  }
);

const active = computed(() => Boolean(Number(props.isRework) || props.isRework === true));

const scopeText = computed(() => {
  if (!props.scope) return "";
  return props.useEnglishLabels
    ? __(props.scope)
    : getReworkScopeLabel(props.scope, __);
});

const reasonText = computed(() => {
  if (!props.reason) return "";
  return props.useEnglishLabels
    ? __(props.reason)
    : getReworkReasonLabel(props.reason, __);
});

const isWipScope = computed(() => props.scope === "In-Process (WIP)");
</script>

<template>
  <span v-if="active" class="rwk-badge-group" :class="{ 'is-compact': compact }">
    <span class="rwk-pill rwk-pill-main" :title="__('Rework İş Emri')">
      🔧 {{ __("REWORK") }}
    </span>
    <span
      v-if="showDetails && scopeText"
      class="rwk-pill"
      :class="isWipScope ? 'rwk-pill-wip' : 'rwk-pill-fg'"
    >
      {{ scopeText }}
    </span>
    <span v-if="showDetails && reasonText" class="rwk-pill rwk-pill-reason">
      {{ reasonText }}
    </span>
    <span
      v-if="showDetails && !compact && parentWorkOrder"
      class="rwk-pill rwk-pill-link"
      :title="__('Ana İş Emri')"
    >
      ↳ {{ parentWorkOrder }}
    </span>
    <span
      v-if="showDetails && !compact && nonConformance"
      class="rwk-pill rwk-pill-nc"
      :title="__('Uygunsuzluk (NC)')"
    >
      NC: {{ nonConformance }}
    </span>
  </span>
</template>

<style scoped>
.rwk-badge-group {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.3rem;
  min-width: 0;
}

.rwk-pill {
  display: inline-flex;
  align-items: center;
  gap: 0.2rem;
  padding: 0.14rem 0.5rem;
  border-radius: 9999px;
  font-size: 0.7rem;
  font-weight: 700;
  line-height: 1.25;
  white-space: nowrap;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
}

.rwk-badge-group.is-compact .rwk-pill {
  padding: 0.08rem 0.38rem;
  font-size: 0.64rem;
}

.rwk-pill-main {
  background: #fff7ed;
  border: 1px solid #fdba74;
  color: #c2410c;
  letter-spacing: 0.03em;
}

.rwk-pill-fg {
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  color: #1d4ed8;
}

.rwk-pill-wip {
  background: #f5f3ff;
  border: 1px solid #ddd6fe;
  color: #6d28d9;
}

.rwk-pill-reason {
  background: var(--bg-color, #f1f5f9);
  border: 1px solid var(--border-color, #cbd5e1);
  color: var(--text-muted, #475569);
}

.rwk-pill-link {
  background: #ecfeff;
  border: 1px solid #a5f3fc;
  color: #0e7490;
}

.rwk-pill-nc {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #b91c1c;
}

[data-theme="dark"] .rwk-pill-main {
  background: rgba(249, 115, 22, 0.2);
  border-color: rgba(251, 146, 60, 0.4);
  color: #fdba74;
}

[data-theme="dark"] .rwk-pill-fg {
  background: rgba(59, 130, 246, 0.2);
  border-color: rgba(96, 165, 250, 0.35);
  color: #93c5fd;
}

[data-theme="dark"] .rwk-pill-wip {
  background: rgba(139, 92, 246, 0.2);
  border-color: rgba(167, 139, 250, 0.35);
  color: #c4b5fd;
}

[data-theme="dark"] .rwk-pill-reason {
  background: rgba(255, 255, 255, 0.08);
  border-color: rgba(255, 255, 255, 0.16);
  color: #cbd5e1;
}

[data-theme="dark"] .rwk-pill-link {
  background: rgba(6, 182, 212, 0.2);
  border-color: rgba(34, 211, 238, 0.35);
  color: #67e8f9;
}

[data-theme="dark"] .rwk-pill-nc {
  background: rgba(239, 68, 68, 0.2);
  border-color: rgba(248, 113, 113, 0.35);
  color: #fca5a5;
}
</style>
