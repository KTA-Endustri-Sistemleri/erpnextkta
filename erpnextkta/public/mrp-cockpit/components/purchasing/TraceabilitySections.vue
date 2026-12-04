<template>
  <div class="ts-sections">
    <TraceabilityChainCard :traceability="traceability" :uom="uom" />

    <!-- 3. Açık Tedarik ve Lojistik Durumu -->
    <div v-if="(traceability?.open_supplies ?? []).length > 0" class="ts-card">
      <div class="ts-card-title">
        <i class="fa fa-truck mr-1"></i>
        <span>{{ __("Açık Tedarik Boru Hattı") }}</span>
      </div>
      <div class="ts-supply-list">
        <div
          v-for="(sup, idx) in traceability?.open_supplies ?? []"
          :key="sup.name + idx"
          class="ts-supply-row"
        >
          <div class="ts-supply-top">
            <span :class="['kta-log-badge', stateBadgeClass(sup.state)]">
              {{ __(sup.state) }}
            </span>
            <a :href="supplyDocLink(sup)" target="_blank" class="ts-code-link">
              {{ sup.name }}
            </a>
            <strong class="ts-supply-qty">{{ formatQty(sup.qty) }} {{ __(uom) }}</strong>
          </div>
          <div class="ts-supply-meta">
            <span v-if="sup.supplier">{{ sup.supplier }}</span>
            <span v-if="sup.date_label || sup.date">{{ sup.date_label || sup.date }}</span>
          </div>
          <div v-if="sup.dispute_reason || sup.dispute_description" class="ts-dispute-note">
            {{ sup.dispute_reason ? __(sup.dispute_reason) : "" }} {{ sup.dispute_description }}
          </div>
        </div>
      </div>
    </div>

    <!-- 4. Üretim Kapasite Bağlamı (Salt-Okunur) -->
    <div class="ts-card">
      <div class="ts-card-title">
        <i class="fa fa-industry mr-1"></i>
        <span>{{ __("Üretim Kapasite Bağlamı (Salt-Okunur)") }}</span>
      </div>
      <div v-if="(traceability?.capacity_context ?? []).length === 0" class="ts-empty">
        {{ __("İlişkili ürün grubu kapasite verisi yok.") }}
      </div>
      <div v-else class="ts-cap-list">
        <div
          v-for="cap in traceability?.capacity_context ?? []"
          :key="cap.item_group"
          class="ts-cap-row"
        >
          <div class="ts-cap-top">
            <strong>{{ __(cap.item_group) }}</strong>
            <span :class="['ts-cap-pct', isCapBottleneck(cap) ? 'is-over' : '']">
              %{{ Math.round(capPeakPct(cap)) }}
              <span v-if="capPeakWeek(cap)">({{ capPeakWeek(cap) }})</span>
            </span>
          </div>
          <div class="ts-cap-bar-bg">
            <div
              :class="['ts-cap-bar-fill', capPeakPct(cap) > 100 ? 'is-over' : '']"
              :style="{ width: `${Math.min(100, Math.max(0, capPeakPct(cap)))}%` }"
            ></div>
          </div>
        </div>
      </div>
    </div>

    <!-- 5. Tedarikçi Kota & Taslak PO Oluştur -->
    <div class="ts-card">
      <div class="ts-card-title">
        <i class="fa fa-pie-chart mr-1"></i>
        <span>{{ __("Tedarikçi Kota & Taslak PO Oluştur") }}</span>
      </div>

      <div v-if="quotas.length > 0" class="ts-quota-list">
        <div v-for="q in quotas" :key="q.supplier" class="ts-quota-row">
          <div class="ts-quota-top">
            <strong>{{ q.supplier }}</strong>
            <span class="ts-quota-share">%{{ q.quota_share }}</span>
          </div>
          <div class="ts-quota-meta">
            <span>{{ __("MOQ") }}: {{ formatQty(q.moq) }}</span>
            <span>{{ __("Pkt") }}: {{ formatQty(q.pack) }}</span>
            <span>{{ __("LT") }}: {{ __("{0}g", [q.lead_time_days]) }}</span>
            <span v-if="q.price > 0">{{ formatMoney(q.price, q.currency) }}</span>
          </div>
        </div>
      </div>

      <div class="ts-po-actions">
        <button type="button" class="ts-btn-add-cart" @click="$emit('addToCart')">
          <i class="fa fa-shopping-basket mr-1"></i>
          {{ __("Sepete Ekle") }}
        </button>
        <button
          type="button"
          class="ts-btn-create-po"
          :disabled="submitting"
          @click="$emit('createDraftPo')"
        >
          <i :class="['fa mr-1', submitting ? 'fa-spinner fa-spin' : 'fa-plus-circle']"></i>
          {{ __("Taslak PO Oluştur") }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { formatQty, formatMoney } from "../../composables/useCockpitState";
import TraceabilityChainCard from "./TraceabilityChainCard.vue";
import type {
  CockpitTraceability,
  OpenSupplyItem,
  TraceabilityCapacityContext,
} from "../../types/cockpit";

const __ = (...args: any[]) => (window as any).__(...args);

const props = defineProps<{
  traceability: CockpitTraceability | null;
  uom: string;
  submitting: boolean;
}>();

defineEmits<{
  (e: "addToCart"): void;
  (e: "createDraftPo"): void;
}>();

const quotas = computed(() => props.traceability?.suppliers_quota ?? []);

function capPeakPct(cap: TraceabilityCapacityContext): number {
  if (cap.peak_utilization_pct !== undefined) return cap.peak_utilization_pct;
  const bws = cap.bottleneck_weeks ?? [];
  if (bws.length === 0) return 0;
  return Math.max(...bws.map((w) => Number(w.utilization_pct || 0)));
}

function capPeakWeek(cap: TraceabilityCapacityContext): string {
  if (cap.peak_week) return cap.peak_week;
  const bws = cap.bottleneck_weeks ?? [];
  if (bws.length === 0) return "";
  const best = bws.reduce((a, b) => (b.utilization_pct > a.utilization_pct ? b : a), bws[0]);
  return best.week_label || "";
}

function isCapBottleneck(cap: TraceabilityCapacityContext): boolean {
  return Boolean(cap.is_bottleneck || (cap.bottleneck_weeks ?? []).length > 0);
}

function stateBadgeClass(state: string): string {
  if (state === "Antrepoda") return "log-antrepo";
  if (state === "Gümrüklemede") return "log-gumruk";
  if (state === "Yolda") return "log-yolda";
  if (state === "Mal Kabul Uyuşmazlığı" || state === "Uyuşmazlık") return "log-uyusmazlik";
  return "log-po";
}

function supplyDocLink(sup: OpenSupplyItem): string {
  const dt = sup.type === "PR" ? "purchase-receipt" : "purchase-order";
  return `/app/${dt}/${encodeURIComponent(sup.name)}`;
}
</script>

<style scoped>
.ts-sections {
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

.ts-empty { font-size: 11px; color: var(--cockpit-text-muted); }

.ts-supply-list,
.ts-cap-list,
.ts-quota-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ts-supply-row,
.ts-cap-row,
.ts-quota-row {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 6px;
  padding: 7px 8px;
  font-size: 11px;
}

.ts-supply-top,
.ts-cap-top,
.ts-quota-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.ts-code-link {
  font-weight: 700;
  color: var(--cockpit-accent);
  text-decoration: none;
}

.ts-quota-share {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--cockpit-subtle);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text);
}

.ts-supply-meta,
.ts-quota-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 10px;
  color: var(--cockpit-text-muted);
  margin-top: 3px;
}

.kta-log-badge {
  font-size: 10px;
  font-weight: 700;
  padding: 1px 6px;
  border-radius: 4px;
  color: #ffffff;
}
.log-po { background: #4f46e5; }
.log-yolda { background: #d97706; }
.log-gumruk { background: #c2410c; }
.log-antrepo { background: #0284c7; }
.log-uyusmazlik { background: #991b1b; }

.ts-dispute-note {
  margin-top: 4px;
  font-size: 10px;
  color: #dc2626;
}

.ts-cap-bar-bg {
  height: 6px;
  border-radius: 999px;
  background: var(--cockpit-subtle);
  overflow: hidden;
  margin-top: 5px;
}

.ts-cap-bar-fill { height: 100%; background: #4f46e5; border-radius: 999px; }
.ts-cap-bar-fill.is-over { background: #dc2626; }
.ts-cap-pct.is-over { color: #dc2626; font-weight: 700; }

.ts-po-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 2px;
}

.ts-btn-add-cart,
.ts-btn-create-po {
  flex: 1 1 120px;
  height: 30px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.ts-btn-add-cart {
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  color: var(--cockpit-text);
}

.ts-btn-create-po {
  border: 1px solid #4f46e5;
  background: #4f46e5;
  color: #ffffff;
}

.ts-btn-create-po:disabled { opacity: 0.6; cursor: not-allowed; }
</style>
