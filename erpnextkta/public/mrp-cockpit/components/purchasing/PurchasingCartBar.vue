<template>
  <div v-if="cartItems.length > 0 || cartMessage" class="cart-bar-wrap">
    <!-- Feedback Banner -->
    <div
      v-if="cartMessage"
      :class="['cart-feedback', cartMessage.type === 'success' ? 'is-success' : 'is-error']"
    >
      <div class="cart-feedback-text">
        <i
          :class="[
            'fa mr-2',
            cartMessage.type === 'success' ? 'fa-check-circle' : 'fa-exclamation-circle',
          ]"
        ></i>
        <span>{{ cartMessage.text }}</span>
        <span v-if="cartMessage.docs && cartMessage.docs.length > 0" class="cart-doc-links">
          <a
            v-for="doc in cartMessage.docs"
            :key="doc.name || doc"
            :href="docLink(doc)"
            target="_blank"
            class="cart-doc-link"
          >
            {{ doc.name || doc }}
          </a>
        </span>
      </div>
      <button
        type="button"
        class="cart-feedback-close"
        :title="__('Kapat')"
        @click="cartMessage = null"
      >
        <i class="fa fa-times"></i>
      </button>
    </div>

    <!-- Expandable Cart Item Qty Editor -->
    <div v-if="showReview && cartItems.length > 0" class="cart-review-panel">
      <div class="cart-review-header">
        <span>{{ __("Sepetteki Kalemler") }} ({{ cartItems.length }})</span>
        <button type="button" class="cart-link-btn" @click="showReview = false">
          {{ __("Daralt") }}
        </button>
      </div>
      <div class="cart-review-list">
        <div v-for="item in cartItems" :key="item.item_code" class="cart-review-row">
          <div class="cart-review-info">
            <strong>{{ item.item_code }}</strong>
            <span class="cart-review-sup">{{ item.supplier }}</span>
          </div>
          <div class="cart-review-qty">
            <input
              type="number"
              min="0"
              step="1"
              class="cart-qty-input"
              :value="item.qty"
              @input="onQtyInput(item.item_code, $event)"
            />
            <span class="cart-review-uom">{{ __(item.uom) }}</span>
            <button
              type="button"
              class="cart-remove-item"
              :title="__('Sepetten Çıkar')"
              @click="toggleCartSelection(item.item_code)"
            >
              <i class="fa fa-trash-o"></i>
            </button>
          </div>
        </div>
      </div>
    </div>

    <!-- Floating Action Bar -->
    <div v-if="cartItems.length > 0" class="cart-bar">
      <div class="cart-summary">
        <span class="cart-count-badge">
          <i class="fa fa-shopping-basket mr-1"></i>
          {{ cartItems.length }} {{ __("Kalem") }}
        </span>
        <span class="cart-meta">
          {{ supplierCount }} {{ __("Tedarikçi") }}
        </span>
        <span v-for="(amt, curr) in totalsByCurrency" :key="curr" class="cart-total-pill">
          {{ formatMoney(amt, String(curr)) }}
        </span>
        <button
          type="button"
          class="cart-link-btn"
          @click="showReview = !showReview"
        >
          {{ showReview ? __("Miktarları Gizle") : __("Miktarları Düzenle") }}
        </button>
      </div>

      <div class="cart-actions">
        <button
          type="button"
          class="cart-btn-clear"
          :disabled="cartSubmitting"
          @click="clearCart"
        >
          {{ __("Temizle") }}
        </button>
        <button
          type="button"
          class="cart-btn-mr"
          :disabled="cartSubmitting"
          @click="submitCartOrder('Material Request')"
        >
          <i :class="['fa mr-1', cartSubmitting ? 'fa-spinner fa-spin' : 'fa-file-text-o']"></i>
          {{ __("Satınalma Talebi (MR) Oluştur") }}
        </button>
        <button
          type="button"
          class="cart-btn-po"
          :disabled="cartSubmitting"
          @click="submitCartOrder('Purchase Order')"
        >
          <i :class="['fa mr-1', cartSubmitting ? 'fa-spinner fa-spin' : 'fa-check']"></i>
          {{ __("Taslak PO Oluştur") }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from "vue";
import { useCockpitState, formatMoney } from "../../composables/useCockpitState";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  cartItems,
  cartSubmitting,
  cartMessage,
  toggleCartSelection,
  setCartQty,
  clearCart,
  submitCartOrder,
} = useCockpitState();

const showReview = ref(false);

const supplierCount = computed(() => {
  const set = new Set<string>();
  cartItems.value.forEach((i) => set.add(i.supplier));
  return set.size;
});

const totalsByCurrency = computed(() => {
  const map: Record<string, number> = {};
  cartItems.value.forEach((i) => {
    const curr = i.currency || "TRY";
    map[curr] = (map[curr] || 0) + (i.qty || 0) * (i.unit_price || 0);
  });
  return map;
});

function onQtyInput(itemCode: string, e: Event) {
  const val = Number((e.target as HTMLInputElement)?.value ?? 0);
  setCartQty(itemCode, val);
}

function docLink(doc: any): string {
  if (typeof doc === "string") {
    return `/app/purchase-order/${encodeURIComponent(doc)}`;
  }
  const dt = (doc.doctype || "Purchase Order").toLowerCase().replace(/\s+/g, "-");
  return `/app/${dt}/${encodeURIComponent(doc.name)}`;
}
</script>

<style scoped>
.cart-bar-wrap {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 8px 12px;
  background: var(--cockpit-header-bg);
  border-top: 1px solid var(--cockpit-border);
  flex-shrink: 0;
}

.cart-feedback {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 7px 10px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
}

.cart-feedback.is-success {
  background: rgba(22, 163, 74, 0.14);
  color: #15803d;
  border: 1px solid rgba(22, 163, 74, 0.35);
}

.cart-feedback.is-error {
  background: rgba(220, 38, 38, 0.14);
  color: #dc2626;
  border: 1px solid rgba(220, 38, 38, 0.35);
}

:global([data-theme="dark"]) .cart-feedback.is-success,
:global(body.dark) .cart-feedback.is-success {
  color: #86efac;
}

:global([data-theme="dark"]) .cart-feedback.is-error,
:global(body.dark) .cart-feedback.is-error {
  color: #fca5a5;
}

.cart-doc-links {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-left: 8px;
}

.cart-doc-link {
  text-decoration: underline;
  font-weight: 700;
  color: inherit;
}

.cart-feedback-close {
  border: none;
  background: transparent;
  color: inherit;
  cursor: pointer;
}

.cart-review-panel {
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  border-radius: 8px;
  padding: 8px 10px;
  max-height: 160px;
  overflow-y: auto;
}

.cart-review-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 11px;
  font-weight: 700;
  color: var(--cockpit-text-muted);
  margin-bottom: 6px;
}

.cart-review-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.cart-review-row {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  padding: 4px 0;
  border-bottom: 1px solid var(--cockpit-border-subtle);
}

.cart-review-info {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  color: var(--cockpit-text);
}

.cart-review-sup {
  font-size: 11px;
  color: var(--cockpit-text-muted);
}

.cart-review-qty {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.cart-qty-input {
  width: 82px;
  height: 26px;
  padding: 2px 6px;
  border: 1px solid var(--cockpit-border);
  border-radius: 5px;
  background: var(--cockpit-subtle);
  color: var(--cockpit-text);
  font-size: 12px;
  text-align: right;
}

.cart-review-uom {
  font-size: 11px;
  color: var(--cockpit-text-muted);
}

.cart-remove-item {
  border: none;
  background: transparent;
  color: #dc2626;
  cursor: pointer;
  padding: 2px 5px;
}

.cart-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.cart-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 12px;
}

.cart-count-badge {
  background: #4f46e5;
  color: #ffffff;
  font-weight: 700;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11px;
}

.cart-meta {
  font-weight: 600;
  color: var(--cockpit-text);
}

.cart-total-pill {
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 6px;
  background: var(--cockpit-card-bg);
  border: 1px solid var(--cockpit-border);
  color: var(--cockpit-text);
}

.cart-link-btn {
  border: none;
  background: transparent;
  color: var(--cockpit-accent);
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  text-decoration: underline;
  padding: 0;
}

.cart-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.cart-btn-clear,
.cart-btn-mr,
.cart-btn-po {
  height: 30px;
  padding: 0 11px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  white-space: nowrap;
}

.cart-btn-clear {
  border: 1px solid var(--cockpit-border);
  background: var(--cockpit-card-bg);
  color: var(--cockpit-text-muted);
}

.cart-btn-mr {
  border: 1px solid #0284c7;
  background: rgba(2, 132, 199, 0.12);
  color: #0284c7;
}

:global([data-theme="dark"]) .cart-btn-mr,
:global(body.dark) .cart-btn-mr {
  color: #7dd3fc;
}

.cart-btn-po {
  border: 1px solid #4f46e5;
  background: #4f46e5;
  color: #ffffff;
}

.cart-btn-po:disabled,
.cart-btn-mr:disabled,
.cart-btn-clear:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
</style>
