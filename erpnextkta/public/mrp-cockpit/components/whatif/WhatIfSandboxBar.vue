<template>
  <section class="wi-sandbox-card">
    <div class="wi-sandbox-header">
      <div class="wi-title-wrap">
        <i class="fa fa-flask text-primary mr-2"></i>
        <h2 class="wi-title">{{ __("Bellek İçi Senaryo Simülasyonu") }}</h2>
        <span class="wi-memory-badge">
          <i class="fa fa-shield mr-1"></i>{{ __("Veritabanına Kaydedilmez") }}
        </span>
      </div>

      <div class="wi-run-actions">
        <button
          type="button"
          class="wi-btn-reset"
          :disabled="whatIfLoading"
          @click="resetWhatIf"
        >
          <i class="fa fa-undo mr-1"></i>{{ __("Sıfırla") }}
        </button>
        <button
          type="button"
          class="wi-btn-run"
          :disabled="whatIfLoading"
          @click="runWhatIfSimulation"
        >
          <i :class="['fa mr-1', whatIfLoading ? 'fa-spinner fa-spin' : 'fa-play']"></i>
          {{ __("Senaryoyu Hesapla") }}
        </button>
      </div>
    </div>

    <div class="wi-builders-grid">
      <div class="wi-builder-box">
        <div class="wi-builder-label">{{ __("Talep Senaryosu Ekle") }}</div>
        <div class="wi-form-row">
          <input
            v-model="demandItemCode"
            type="text"
            list="wi-items-datalist"
            class="wi-input wi-input-item"
            :placeholder="__('Mamul Kodu...')"
          />
          <input
            v-model.number="demandQty"
            type="number"
            min="1"
            class="wi-input wi-input-qty"
            :placeholder="__('Miktar')"
          />
          <select v-model="demandWeek" class="wi-input wi-input-week">
            <option value="" disabled>{{ __("Hafta Seçiniz") }}</option>
            <option v-for="wk in weeks" :key="wk.key" :value="wk.key">
              {{ wk.label }}
            </option>
          </select>
          <button type="button" class="wi-btn-add" @click="handleAddDemand">
            <i class="fa fa-plus mr-1"></i>{{ __("Talep Ekle") }}
          </button>
        </div>
      </div>

      <div class="wi-builder-box">
        <div class="wi-builder-label">{{ __("Arz Şoku Ekle") }}</div>
        <div class="wi-form-row">
          <select v-model="shockType" class="wi-input wi-input-shock">
            <option value="release_bonded">{{ __("Antrepo Çekimini Hızlandır") }}</option>
            <option value="delay_supply">{{ __("PO Gecikmesi Ekle") }}</option>
          </select>
          <input
            v-model="shockItemCode"
            type="text"
            list="wi-materials-datalist"
            class="wi-input wi-input-item"
            :placeholder="__('Hammadde Kodu...')"
          />
          <input
            v-if="shockType === 'release_bonded'"
            v-model.number="shockQty"
            type="number"
            min="1"
            class="wi-input wi-input-qty"
            :placeholder="__('Miktar')"
          />
          <input
            v-else
            v-model.number="shockDelayWeeks"
            type="number"
            min="1"
            class="wi-input wi-input-days"
            :placeholder="__('Hafta')"
          />
          <select v-model="shockWeek" class="wi-input wi-input-week">
            <option value="">{{ __("Hedef Hafta") }}</option>
            <option v-for="wk in weeks" :key="wk.key" :value="wk.key">
              {{ wk.label }}
            </option>
          </select>
          <button type="button" class="wi-btn-add" @click="handleAddShock">
            <i class="fa fa-bolt mr-1"></i>{{ __("Şok Ekle") }}
          </button>
        </div>
      </div>
    </div>

    <datalist id="wi-items-datalist">
      <option v-for="code in candidateDemandItems" :key="code" :value="code" />
    </datalist>
    <datalist id="wi-materials-datalist">
      <option v-for="m in materials" :key="m.item_code" :value="m.item_code" />
    </datalist>

    <div v-if="whatIfDemands.length > 0 || whatIfShocks.length > 0" class="wi-chips-row">
      <span v-for="d in whatIfDemands" :key="d.id" class="wi-chip is-demand">
        <i class="fa fa-plus-circle mr-1"></i>
        {{ d.item_code }} · +{{ formatQty(d.qty) }} ({{ weekLabelFor(d.week) }})
        <button
          type="button"
          class="wi-chip-x"
          :title="__('Kaldır')"
          :aria-label="__('Kaldır')"
          @click="removeDemandScenario(d.id)"
        >
          ×
        </button>
      </span>

      <span v-for="s in whatIfShocks" :key="s.id" class="wi-chip is-shock">
        <i class="fa fa-bolt mr-1"></i>
        {{ s.type === "release_bonded" ? __("Antrepo Çekimini Hızlandır") : __("PO Gecikmesi Ekle") }}
        · {{ s.item_code }}
        <span v-if="s.type === 'release_bonded'">({{ formatQty(s.qty) }})</span>
        <span v-else>({{ __("+{0}h", [s.delay_weeks]) }})</span>
        <button
          type="button"
          class="wi-chip-x"
          :title="__('Kaldır')"
          :aria-label="__('Kaldır')"
          @click="removeSupplyShock(s.id)"
        >
          ×
        </button>
      </span>
    </div>

    <div v-if="whatIfError" class="wi-error-banner">
      <i class="fa fa-exclamation-triangle mr-2"></i>{{ whatIfError }}
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref, computed, watch } from "vue";
import { useCockpitState, formatQty } from "../../composables/useCockpitState";

const __ = (...args: any[]) => (window as any).__(...args);

const {
  weeks,
  materials,
  capacityGroups,
  finishedItems,
  whatIfDemands,
  whatIfShocks,
  whatIfLoading,
  whatIfError,
  addDemandScenario,
  removeDemandScenario,
  addSupplyShock,
  removeSupplyShock,
  resetWhatIf,
  runWhatIfSimulation,
} = useCockpitState();

const demandItemCode = ref("");
const demandQty = ref<number>(100);
const demandWeek = ref("");

const shockType = ref<"release_bonded" | "delay_supply">("release_bonded");
const shockItemCode = ref("");
const shockQty = ref<number>(100);
const shockDelayWeeks = ref<number>(2);
const shockWeek = ref("");

watch(
  weeks,
  (wks) => {
    if (wks && wks.length > 0 && !demandWeek.value) {
      demandWeek.value = wks[0].key;
    }
  },
  { immediate: true }
);

const candidateDemandItems = computed(() => {
  const set = new Set<string>();
  (finishedItems.value ?? []).forEach((fi) => set.add(fi.item_code));
  (capacityGroups.value ?? []).forEach((g) => {
    (g.items ?? []).forEach((i) => set.add(i.item_code));
  });
  return Array.from(set);
});

function handleAddDemand() {
  const code = demandItemCode.value.trim();
  const wk = demandWeek.value || weeks.value[0]?.key || "";
  if (!code || !wk || (demandQty.value ?? 0) <= 0) return;
  addDemandScenario(code, demandQty.value, wk);
  demandItemCode.value = "";
}

function handleAddShock() {
  const code = shockItemCode.value.trim();
  if (!code) return;
  addSupplyShock(shockType.value, code, {
    qty: shockType.value === "release_bonded" ? shockQty.value : undefined,
    target_week: shockWeek.value || undefined,
    delay_weeks: shockType.value === "delay_supply" ? shockDelayWeeks.value : undefined,
  });
  shockItemCode.value = "";
}

function weekLabelFor(wkKey: string): string {
  return weeks.value.find((w) => w.key === wkKey)?.label || wkKey;
}
</script>

<style scoped>
.wi-sandbox-card {
  background: var(--cockpit-card-bg); border: 1px solid var(--cockpit-border);
  border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column;
  gap: 10px; box-shadow: var(--cockpit-shadow); flex-shrink: 0;
}
.wi-sandbox-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.wi-title-wrap { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.wi-title { margin: 0; font-size: 14px; font-weight: 700; color: var(--cockpit-text); }

.wi-memory-badge {
  font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 999px;
  background: rgba(79, 70, 229, 0.12); color: var(--cockpit-accent);
  border: 1px solid rgba(79, 70, 229, 0.25);
}

.wi-run-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.wi-btn-reset, .wi-btn-run, .wi-btn-add {
  height: 28px; padding: 0 10px; border-radius: 6px; font-size: 12px;
  font-weight: 600; cursor: pointer; display: inline-flex; align-items: center; white-space: nowrap;
}
.wi-btn-reset { border: 1px solid var(--cockpit-border); background: var(--cockpit-card-bg); color: var(--cockpit-text); }
.wi-btn-run { border: 1px solid #4f46e5; background: #4f46e5; color: #ffffff; }
.wi-btn-add { border: 1px solid var(--cockpit-accent); background: rgba(79, 70, 229, 0.12); color: var(--cockpit-accent); }
.wi-btn-run:disabled, .wi-btn-reset:disabled { opacity: 0.6; cursor: not-allowed; }

.wi-builders-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.wi-builder-box {
  background: var(--cockpit-subtle); border: 1px solid var(--cockpit-border);
  border-radius: 8px; padding: 8px 10px; display: flex; flex-direction: column; gap: 6px; min-width: 0;
}
.wi-builder-label { font-size: 11px; font-weight: 700; color: var(--cockpit-text-muted); }
.wi-form-row { display: flex; flex-wrap: wrap; gap: 6px; }

.wi-input {
  height: 28px; font-size: 12px; padding: 2px 8px; border-radius: 6px;
  border: 1px solid var(--cockpit-border); background: var(--cockpit-card-bg); color: var(--cockpit-text); min-width: 0;
}
.wi-input-item { flex: 1 1 120px; }
.wi-input-qty { width: 76px; }
.wi-input-days { width: 68px; }
.wi-input-week { width: 112px; }
.wi-input-shock { flex: 1 1 140px; }

.wi-chips-row { display: flex; flex-wrap: wrap; gap: 6px; }
.wi-chip {
  display: inline-flex; align-items: center; gap: 5px; font-size: 11px; font-weight: 600;
  padding: 3px 8px; border-radius: 999px; border: 1px solid var(--cockpit-border);
}
.wi-chip.is-demand { background: rgba(2, 132, 199, 0.12); color: #0284c7; }
.wi-chip.is-shock { background: rgba(217, 119, 6, 0.14); color: #b45309; }

:global([data-theme="dark"]) .wi-chip.is-demand,
:global(body.dark) .wi-chip.is-demand { color: #7dd3fc; }
:global([data-theme="dark"]) .wi-chip.is-shock,
:global(body.dark) .wi-chip.is-shock { color: #fcd34d; }

.wi-chip-x { border: none; background: transparent; color: inherit; font-weight: 800; cursor: pointer; padding: 0 2px; }
.wi-error-banner {
  padding: 7px 10px; border-radius: 6px;
  background: rgba(220, 38, 38, 0.14); color: #dc2626; font-size: 12px;
}

@media (max-width: 992px) {
  .wi-builders-grid { grid-template-columns: 1fr; }
}
</style>
