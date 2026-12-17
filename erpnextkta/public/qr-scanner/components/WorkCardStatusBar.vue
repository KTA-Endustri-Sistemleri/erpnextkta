<script setup lang="ts">
import { computed } from "vue";
import {
  formatCardProgress,
  formatCardQty,
  getCardStatusClass,
  type ActiveWorkCardStatus,
  type WorkCardCardStatus,
} from "../types";

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{ status: ActiveWorkCardStatus | null; loading?: boolean }>(),
  { status: null, loading: false },
);

const activeCard = computed<WorkCardCardStatus | null>(
  () => props.status?.active_card ?? null,
);
const upcomingCards = computed<WorkCardCardStatus[]>(
  () => props.status?.upcoming_cards ?? [],
);
</script>

<template>
  <div class="wc-bar" role="region" :aria-label="__('Çalışma Kartı Durumu')">
    <div v-if="loading && !status" class="wc-loading">
      {{ __("Çalışma Kartı durumu yükleniyor...") }}
    </div>

    <div v-else-if="activeCard" class="wc-active-wrap">
      <div class="wc-main-row">
        <div class="wc-identity">
          <span
            class="wc-status-pill"
            :class="getCardStatusClass(activeCard.durum)"
          >
            <span class="wc-dot" aria-hidden="true"></span>
            <span>{{ __(activeCard.durum) }}</span>
          </span>
          <span class="wc-wo-code">{{
            activeCard.work_order || activeCard.calisma_karti
          }}</span>
          <span v-if="activeCard.work_order" class="wc-muted"
            >({{ activeCard.calisma_karti }})</span
          >
        </div>

        <span
          v-if="activeCard.target_reached"
          class="wc-target-pill is-reached"
        >
          {{ formatCardQty(activeCard.wo_total_qty) }} /
          {{ formatCardQty(activeCard.wo_target_qty) }} —
          {{ __("Hedef Tamamlandı") }}
        </span>
        <span v-else class="wc-target-pill">{{
          formatCardProgress(activeCard)
        }}</span>
      </div>

      <div class="wc-meta-row">
        <span v-if="activeCard.item_code" class="wc-meta-chip">
          <span class="wc-muted">{{ __("Ürün Kodu") }}:</span>
          <strong class="wc-mono">{{ activeCard.item_code }}</strong>
        </span>
        <span class="wc-meta-chip">
          <span class="wc-muted">{{ __("Alt Operasyon") }}:</span>
          <strong>{{
            __(activeCard.alt_operasyon_title || activeCard.alt_operasyon)
          }}</strong>
        </span>
      </div>

      <div v-if="upcomingCards.length > 0" class="wc-upcoming-row">
        <span class="wc-muted wc-upcoming-lbl"
          >{{ __("Sıradaki Açık Kartlar") }}:</span
        >
        <div class="wc-upcoming-list">
          <span
            v-for="up in upcomingCards"
            :key="up.calisma_karti"
            class="wc-upcoming-chip"
          >
            <span>{{ up.work_order || up.calisma_karti }}</span>
            <span v-if="up.item_code" class="wc-mono"
              >· {{ up.item_code }}</span
            >
            <span>{{ formatCardProgress(up) }}</span>
          </span>
        </div>
      </div>
    </div>

    <div
      v-else-if="
        status && !status.employee && !activeCard && !upcomingCards.length
      "
      class="wc-amber-banner"
      role="status"
    >
      <span class="wc-warn-icon" aria-hidden="true">⚠</span>
      <span>{{
        __(
          "Kullanıcınıza bağlı Çalışan kaydı bulunamadı. Lütfen yöneticinizden kullanıcı eşleşmesini tamamlamasını isteyin.",
        )
      }}</span>
    </div>

    <div
      v-else-if="status && status.enabled"
      class="wc-amber-banner"
      role="status"
    >
      <span class="wc-warn-icon" aria-hidden="true">⚠</span>
      <span>{{
        __(
          "Üzerinizde açık QR Çalışma Kartı bulunmuyor. Tarama öncesi yetkilinizden Çalışma Kartı açmasını isteyin.",
        )
      }}</span>
    </div>
  </div>
</template>
