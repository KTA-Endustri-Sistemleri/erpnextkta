<template>
  <div class="tc-wrap">
    <!-- 1. Hammadde -> Mamul / Shopfloor WO (OP İlerleme Rozetleri) -->
    <div class="ts-card">
      <div class="ts-card-title">
        <i class="fa fa-sitemap mr-1"></i>
        <span>{{ __("Hammadde → Mamul / Shopfloor İş Emirleri") }}</span>
      </div>

      <div v-if="finishedGoods.length === 0 && workOrders.length === 0" class="ts-empty">
        {{ __("Bu hammadde için bağlı mamul veya açık iş emri bulunamadı.") }}
      </div>

      <div v-else class="ts-chain-list">
        <div v-for="fg in finishedGoods" :key="fg.item_code" class="ts-fg-block">
          <div class="ts-fg-header">
            <a
              :href="`/app/item/${encodeURIComponent(fg.item_code)}`"
              target="_blank"
              class="ts-code-link"
            >
              {{ fg.item_code }}
            </a>
            <span class="ts-qty-pill">
              {{ formatQty(fg.required_qty) }} {{ __(uom) }}
            </span>
          </div>
          <div v-if="fg.item_name" class="ts-fg-name">{{ fg.item_name }}</div>
          <div v-if="fg.bom || fg.customer_group" class="ts-fg-meta">
            <span v-if="fg.bom">{{ __("BOM") }}: {{ fg.bom }}</span>
            <span v-if="fg.customer_group">{{ __(fg.customer_group) }}</span>
          </div>

          <div v-if="(fg.work_orders ?? []).length > 0" class="ts-wo-list">
            <div v-for="wo in fg.work_orders" :key="wo.work_order" class="ts-wo-item">
              <div class="ts-wo-top">
                <a
                  :href="`/app/work-order/${encodeURIComponent(wo.work_order)}`"
                  target="_blank"
                  class="ts-wo-link"
                >
                  {{ wo.work_order }}
                </a>
                <span class="ts-wo-status">{{ __(wo.status) }}</span>
                <span class="ts-wo-qty">
                  {{ formatQty(wo.produced_qty) }} / {{ formatQty(wo.qty) }}
                </span>
              </div>
              <div v-if="(wo.operations ?? []).length > 0" class="ts-op-pills">
                <span
                  v-for="op in wo.operations"
                  :key="op.operation + (op.sequence_id || '')"
                  :class="['ts-op-pill', opClass(calcOpPct(op, wo.qty))]"
                >
                  {{ __(op.operation) }} %{{ Math.round(calcOpPct(op, wo.qty)) }}
                </span>
              </div>
            </div>
          </div>
        </div>

        <div
          v-for="wo in standaloneWorkOrders"
          :key="wo.work_order"
          class="ts-wo-item"
        >
          <div class="ts-wo-top">
            <a
              :href="`/app/work-order/${encodeURIComponent(wo.work_order)}`"
              target="_blank"
              class="ts-wo-link"
            >
              {{ wo.work_order }}
            </a>
            <span class="ts-wo-status">{{ __(wo.status) }}</span>
            <span class="ts-wo-qty">
              {{ formatQty(wo.produced_qty) }} / {{ formatQty(wo.qty) }}
            </span>
          </div>
          <div v-if="wo.production_item" class="ts-fg-meta">
            {{ wo.production_item }} {{ wo.item_name ? `- ${wo.item_name}` : "" }}
          </div>
          <div v-if="(wo.operations ?? []).length > 0" class="ts-op-pills">
            <span
              v-for="op in wo.operations"
              :key="op.operation + (op.sequence_id || '')"
              :class="['ts-op-pill', opClass(op.progress_pct)]"
            >
              {{ __(op.operation) }} %{{ Math.round(op.progress_pct ?? 0) }}
            </span>
          </div>
        </div>
      </div>
    </div>

    <!-- 2. Riskteki Müşteri Siparişleri -->
    <div class="ts-card">
      <div class="ts-card-title">
        <i class="fa fa-exclamation-circle text-danger mr-1"></i>
        <span>{{ __("Riskteki Müşteri Siparişleri") }}</span>
      </div>
      <div v-if="atRiskOrders.length === 0" class="ts-empty">
        {{ __("Risk altında müşteri siparişi tespit edilmedi.") }}
      </div>
      <div v-else class="ts-so-list">
        <div
          v-for="so in atRiskOrders"
          :key="so.sales_order + (so.item_code || '')"
          class="ts-so-row"
        >
          <div class="ts-so-left">
            <a
              :href="`/app/sales-order/${encodeURIComponent(so.sales_order)}`"
              target="_blank"
              class="ts-code-link"
            >
              {{ so.sales_order }}
            </a>
            <span v-if="so.customer_name || so.customer" class="ts-so-cust">
              {{ so.customer_name || so.customer }}
            </span>
          </div>
          <div class="ts-so-right">
            <span v-if="so.delivery_week_label || so.delivery_date" class="ts-so-date">
              {{ so.delivery_week_label || so.delivery_date }}
            </span>
            <span v-if="(so.shortage_qty ?? so.pending_qty ?? so.qty)" class="ts-so-risk-badge">
              {{ formatQty(so.shortage_qty ?? so.pending_qty ?? so.qty) }}
            </span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { formatQty } from "../../composables/useCockpitState";
import type { CockpitTraceability } from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  traceability: CockpitTraceability | null;
  uom: string;
}>();

const finishedGoods = computed(() => {
  const chain = props.traceability?.chain ?? [];
  if (chain.length > 0) {
    return chain.map((c) => ({
      item_code: c.finished_item,
      item_name: c.item_name,
      bom: c.bom,
      customer_group: c.customer_group,
      required_qty: c.total,
      work_orders: c.work_orders ?? [],
    }));
  }
  return props.traceability?.finished_goods ?? [];
});

const workOrders = computed(() => props.traceability?.work_orders ?? []);

const standaloneWorkOrders = computed(() => {
  const nestedIds = new Set<string>();
  finishedGoods.value.forEach((fg) => {
    (fg.work_orders ?? []).forEach((w) => nestedIds.add(w.work_order));
  });
  return workOrders.value.filter((w) => !nestedIds.has(w.work_order));
});

const atRiskOrders = computed(() => {
  const top = props.traceability?.at_risk_sales_orders ?? [];
  if (top.length > 0) return top;
  const list: any[] = [];
  const seen = new Set<string>();
  (props.traceability?.chain ?? []).forEach((c) => {
    (c.sales_orders ?? []).forEach((so) => {
      const key = `${so.sales_order}__${c.finished_item}`;
      if (seen.has(key)) return;
      seen.add(key);
      list.push({ ...so, item_code: so.item_code || c.finished_item });
    });
  });
  return list;
});

function calcOpPct(op: { progress_pct?: number; completed_qty?: number }, woQty?: number): number {
  if (op.progress_pct !== undefined && op.progress_pct !== null) return op.progress_pct;
  const q = Number(woQty || 0);
  if (q <= 0) return 0;
  return Math.min(100, Math.round((Number(op.completed_qty || 0) / q) * 100));
}

function opClass(pct?: number): string {
  const val = pct ?? 0;
  if (val >= 100) return "op-done";
  if (val > 0) return "op-running";
  return "op-pending";
}
</script>

<style scoped>
.tc-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ts-card {
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  border-radius: 8px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.ts-card-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--cockpit-text);
  display: flex;
  align-items: center;
}

.ts-empty {
  font-size: 11px;
  color: var(--cockpit-text-muted);
}

.ts-chain-list,
.ts-so-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ts-fg-block,
.ts-wo-item,
.ts-so-row {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 7px 8px;
  font-size: 11px;
}

.ts-fg-header,
.ts-wo-top,
.ts-so-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.ts-code-link,
.ts-wo-link {
  font-weight: 700;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.ts-qty-pill,
.ts-wo-status {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text);
}

.ts-fg-name,
.ts-fg-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 10px;
  color: var(--cockpit-text-muted);
  margin-top: 3px;
}

.ts-wo-list {
  margin-top: 6px;
  padding-left: 8px;
  border-left: 2px solid var(--cockpit-accent);
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.ts-op-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 5px;
}

.ts-op-pill {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 4px;
}

.op-done { background: rgba(22, 163, 74, 0.16); color: #15803d; }
.op-running { background: rgba(2, 132, 199, 0.16); color: #0284c7; }
.op-pending { background: var(--cockpit-subtle); color: var(--cockpit-text-muted); }

:global([data-theme="dark"]) .op-done,
:global(body.dark) .op-done { color: #86efac; }
:global([data-theme="dark"]) .op-running,
:global(body.dark) .op-running { color: #7dd3fc; }

.ts-so-left,
.ts-so-right {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.ts-so-cust,
.ts-so-date {
  color: var(--cockpit-text-muted);
  font-size: 10px;
}

.ts-so-risk-badge {
  background: rgba(220, 38, 38, 0.14);
  color: #dc2626;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
}

:global([data-theme="dark"]) .ts-so-risk-badge,
:global(body.dark) .ts-so-risk-badge { color: #fca5a5; }
</style>
