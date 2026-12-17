<script setup lang="ts">
import { ref, computed, watch, onMounted } from 'vue';
import type { ReworkFilter, WorkOrderSummary, WorkOrderViewMode } from '../types';
import WorkOrderSidebarCard from './WorkOrderSidebarCard.vue';

const __ = (...args: any[]) => (window as any).__(...args);

const props = withDefaults(
  defineProps<{
    currentWorkOrder?: string | null;
    activeView?: WorkOrderViewMode;
    canCreate?: boolean;
  }>(),
  {
    currentWorkOrder: null,
    activeView: 'operations',
    canCreate: false,
  }
);

const emit = defineEmits<{
  (e: 'select-work-order', name: string): void;
  (e: 'open-create-modal'): void;
  (e: 'open-create-rework-modal'): void;
}>();

interface FilterTab<T = string> {
  value: T;
  label: string;
}

const statusFilter = ref<string>('');
const reworkFilter = ref<ReworkFilter>('all');
const searchQuery = ref<string>('');
const workOrders = ref<WorkOrderSummary[]>([]);
const loading = ref<boolean>(false);
const error = ref<string | null>(null);

const reworkFilterTabs = computed<FilterTab<ReworkFilter>[]>(() => [
  { value: 'all', label: __('Tümü') },
  { value: 'standard', label: __('Standart') },
  { value: 'rework', label: __('Rework') },
]);

const filterTabs = computed<FilterTab[]>(() => {
  if (props.activeView === 'work_orders') {
    return [
      { value: '', label: __('Tümü') },
      { value: 'Draft', label: __('Taslak') },
      { value: 'Released', label: __('Serbest') },
      { value: 'Cancelled', label: __('İptal') },
    ];
  }
  if (props.activeView === 'work_cards') {
    return [
      { value: '', label: __('Tümü') },
      { value: 'In Process', label: __('Devam Eden') },
      { value: 'Not Started', label: __('Başlanmamış') },
      { value: 'Completed', label: __('Tamamlandı') },
    ];
  }
  return [
    { value: '', label: __('Tümü') },
    { value: 'In Process', label: __('Devam Eden') },
    { value: 'Not Started', label: __('Başlanmamış') },
  ];
});

watch(
  () => props.activeView,
  () => {
    statusFilter.value = '';
    reworkFilter.value = 'all';
  }
);

async function fetchWorkOrders() {
  loading.value = true;
  error.value = null;
  try {
    const res = await new Promise<WorkOrderSummary[]>((resolve, reject) => {
      frappe.call({
        method: 'erpnextkta.kta_shopfloor.api.get_active_work_orders',
        args: {
          status: statusFilter.value || null,
          include_drafts: props.activeView === 'work_orders' ? 1 : 0,
          rework_filter: reworkFilter.value,
          limit: 0,
        },
        quiet: true,
        callback: (r: { message?: WorkOrderSummary[] }) => resolve(r.message || []),
        error: (err: any) => reject(err),
      });
    });
    workOrders.value = Array.isArray(res) ? res : [];
  } catch (err: any) {
    console.error('get_active_work_orders error:', err);
    error.value = err?.message || __('İş Emirleri Yüklenemedi');
    workOrders.value = [];
  } finally {
    loading.value = false;
  }
}

const filteredWorkOrders = computed<WorkOrderSummary[]>(() => {
  let list: WorkOrderSummary[];

  if (props.activeView === 'work_cards') {
    if (statusFilter.value === 'Completed') {
      list = workOrders.value.filter((wo) => wo.status === 'Completed');
    } else {
      list = workOrders.value.filter(
        (wo) => !['Completed', 'Closed', 'Cancelled', 'Stopped'].includes(wo.status)
      );
      list = list.filter((wo) => wo.docstatus !== 0 && wo.status !== 'Draft');
      if (statusFilter.value === 'In Process') {
        list = list.filter((wo) => wo.status === 'In Process');
      } else if (statusFilter.value === 'Not Started') {
        list = list.filter((wo) => wo.status === 'Not Started');
      }
    }
  } else if (props.activeView === 'work_orders') {
    if (statusFilter.value === 'Cancelled') {
      list = workOrders.value.filter(
        (wo) => wo.docstatus === 2 || wo.status === 'Cancelled'
      );
    } else {
      list = workOrders.value.filter(
        (wo) => !['Completed', 'Closed', 'Cancelled', 'Stopped'].includes(wo.status)
      );
      if (statusFilter.value === 'Draft') {
        list = list.filter((wo) => wo.docstatus === 0 || wo.status === 'Draft');
      } else if (statusFilter.value === 'Released') {
        list = list.filter(
          (wo) => wo.docstatus === 1 && ['Not Started', 'In Process'].includes(wo.status)
        );
      }
    }
  } else {
    list = workOrders.value.filter(
      (wo) => !['Completed', 'Closed', 'Cancelled', 'Stopped'].includes(wo.status)
    );
    list = list.filter((wo) => wo.docstatus !== 0 && wo.status !== 'Draft');
    if (statusFilter.value === 'In Process') {
      list = list.filter((wo) => wo.status === 'In Process');
    } else if (statusFilter.value === 'Not Started') {
      list = list.filter((wo) => wo.status === 'Not Started');
    }
  }

  if (reworkFilter.value === 'standard') {
    list = list.filter((wo) => Number(wo.custom_is_rework || 0) === 0);
  } else if (reworkFilter.value === 'rework') {
    list = list.filter((wo) => Number(wo.custom_is_rework || 0) === 1);
  }

  const q = (searchQuery.value || '').trim().toLowerCase();
  if (!q) return list;
  return list.filter((wo) => {
    const nameMatch = (wo.name || '').toLowerCase().includes(q);
    const itemMatch = (wo.production_item || '').toLowerCase().includes(q);
    const itemNameMatch = (wo.item_name || '').toLowerCase().includes(q);
    const parentMatch = (wo.custom_parent_work_order || '').toLowerCase().includes(q);
    const ncMatch = (wo.custom_non_conformance || '').toLowerCase().includes(q);
    return nameMatch || itemMatch || itemNameMatch || parentMatch || ncMatch;
  });
});

function setStatusTab(tab: string) {
  statusFilter.value = tab;
  fetchWorkOrders();
}

function setReworkTab(tab: ReworkFilter) {
  if (reworkFilter.value === tab) return;
  reworkFilter.value = tab;
  fetchWorkOrders();
}

function selectOrder(wo: WorkOrderSummary) {
  emit('select-work-order', wo.name);
}

onMounted(() => {
  fetchWorkOrders();
});

defineExpose({
  fetchWorkOrders,
});
</script>

<template>
  <aside class="wo-sidebar">
    <div class="sidebar-header">
      <div class="sidebar-title-group">
        <span class="sidebar-icon">📋</span>
        <div>
          <h2 class="sidebar-title">
            {{
              activeView === 'work_orders'
                ? __('İş Emirleri')
                : activeView === 'work_cards'
                ? __('Çalışma Kartları')
                : __('Aktif İş Emirleri')
            }}
          </h2>
          <span class="sidebar-count">{{ __('{0} Kayıt', [filteredWorkOrders.length]) }}</span>
        </div>
      </div>
      <button
        type="button"
        class="btn-sidebar-refresh"
        :title="__('Listeyi Yenile')"
        :disabled="loading"
        @click="fetchWorkOrders"
      >
        <span :class="{ spinning: loading }">↻</span>
      </button>
    </div>

    <div v-if="activeView === 'work_orders' && canCreate" class="sidebar-create-action">
      <button
        type="button"
        class="btn-create-work-order"
        @click="emit('open-create-modal')"
      >
        + {{ __('Yeni İş Emri Aç') }}
      </button>
      <button
        type="button"
        class="btn-create-rework-wo"
        @click="emit('open-create-rework-modal')"
      >
        🔧 {{ __('Yeni Rework İş Emri') }}
      </button>
    </div>

    <div class="sidebar-search-box">
      <span class="search-icon">🔍</span>
      <input
        v-model="searchQuery"
        type="text"
        class="sidebar-search-input"
        :placeholder="__('İş Emri veya Ürün Ara…')"
      />
      <button
        v-if="searchQuery"
        type="button"
        class="btn-clear-search"
        :title="__('Temizle')"
        @click="searchQuery = ''"
      >
        ✕
      </button>
    </div>

    <div class="sidebar-tabs sidebar-rework-tabs" role="group" :aria-label="__('Rework Filtresi')">
      <button
        v-for="tab in reworkFilterTabs"
        :key="tab.value"
        type="button"
        class="sidebar-tab"
        :class="{ active: reworkFilter === tab.value, 'rework-active': tab.value === 'rework' && reworkFilter === tab.value }"
        @click="setReworkTab(tab.value)"
      >
        {{ tab.label }}
      </button>
    </div>

    <div class="sidebar-tabs">
      <button
        v-for="tab in filterTabs"
        :key="tab.value"
        type="button"
        class="sidebar-tab"
        :class="{ active: statusFilter === tab.value }"
        @click="setStatusTab(tab.value)"
      >
        {{ tab.label }}
      </button>
    </div>

    <div class="sidebar-body">
      <div v-if="loading && workOrders.length === 0" class="sidebar-state-box">
        <div class="sidebar-spinner" />
        <span>{{ __('Yükleniyor…') }}</span>
      </div>

      <div v-else-if="error" class="sidebar-state-box error-box">
        <span>⚠️ {{ error }}</span>
        <button type="button" class="btn-retry" @click="fetchWorkOrders">
          {{ __('Tekrar Dene') }}
        </button>
      </div>

      <div v-else-if="filteredWorkOrders.length === 0" class="sidebar-state-box">
        <span class="empty-icon">📭</span>
        <strong>{{ __('Kayıt Yok') }}</strong>
        <p>{{ __('Aramanıza veya bu statüye uygun iş emri bulunamadı.') }}</p>
      </div>

      <div v-else class="sidebar-list">
        <WorkOrderSidebarCard
          v-for="wo in filteredWorkOrders"
          :key="wo.name"
          :wo="wo"
          :selected="currentWorkOrder === wo.name"
          @select="selectOrder"
        />
      </div>
    </div>
  </aside>
</template>

<style scoped>
.wo-sidebar { width: 350px; min-width: 350px; max-width: 350px; height: 100%; background: var(--card-bg, #ffffff); border-right: 1px solid var(--border-color, #e2e8f0); display: flex; flex-direction: column; box-sizing: border-box; font-family: inherit; color: var(--text-color, #0f172a); }
[data-theme='dark'] .wo-sidebar { background: var(--ck-glass-bg, #1c2127); border-right-color: var(--ck-glass-border, rgba(255, 255, 255, 0.12)); }
@media (max-width: 700px) {
  .wo-sidebar { width: 100%; min-width: 0; max-width: 100%; height: auto; max-height: 48vh; border-right: none; border-bottom: 1px solid var(--border-color, #e2e8f0); }
}
.sidebar-header { display: flex; align-items: center; justify-content: space-between; padding: 1rem 1.1rem; border-bottom: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); }
.sidebar-title-group { display: flex; align-items: center; gap: 0.6rem; min-width: 0; }
.sidebar-icon { font-size: 1.35rem; }
.sidebar-title { margin: 0; font-size: 1.02rem; font-weight: 800; color: var(--text-color, #0f172a); }
.sidebar-count { font-size: 0.72rem; color: var(--text-muted, #64748b); font-weight: 600; }
.btn-sidebar-refresh { background: transparent; border: 1px solid var(--border-color, #cbd5e1); border-radius: 0.4rem; width: 30px; height: 30px; display: flex; align-items: center; justify-content: center; cursor: pointer; color: var(--text-muted, #475569); font-size: 1rem; transition: all 0.2s; }
.btn-sidebar-refresh:hover:not(:disabled) { background: rgba(148, 163, 184, 0.18); color: var(--text-color, #0f172a); }
.spinning { display: inline-block; animation: spin 0.8s linear infinite; }
.sidebar-create-action { padding: 0.65rem 0.85rem 0.15rem; background: var(--bg-color, #f8fafc); display: flex; flex-wrap: wrap; gap: 0.45rem; }
.btn-create-work-order, .btn-create-rework-wo { flex: 1 1 140px; padding: 0.52rem 0.7rem; color: #ffffff; border: none; border-radius: 0.45rem; font-size: 0.78rem; font-weight: 700; cursor: pointer; display: flex; align-items: center; justify-content: center; gap: 0.3rem; transition: background-color 0.15s ease, box-shadow 0.15s ease; white-space: nowrap; }
.btn-create-work-order { background: #2563eb; }
.btn-create-work-order:hover { background: #1d4ed8; box-shadow: 0 2px 6px rgba(37, 99, 235, 0.25); }
.btn-create-rework-wo { background: #ea580c; }
.btn-create-rework-wo:hover { background: #c2410c; box-shadow: 0 2px 6px rgba(234, 88, 12, 0.25); }
.sidebar-search-box { position: relative; padding: 0.55rem 0.85rem 0.35rem; background: var(--bg-color, #f8fafc); }
.search-icon { position: absolute; left: 1.4rem; top: 50%; transform: translateY(-50%); font-size: 0.85rem; opacity: 0.55; pointer-events: none; }
.sidebar-search-input { width: 100%; height: 35px; padding: 0 1.85rem 0 2rem; font-size: 0.82rem; border-radius: 0.45rem; border: 1px solid var(--border-color, #cbd5e1); background: var(--card-bg, #ffffff); color: var(--text-color, #0f172a); outline: none; box-sizing: border-box; }
.sidebar-search-input:focus { border-color: #2563eb; box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.15); }
.btn-clear-search { position: absolute; right: 1.3rem; top: 50%; transform: translateY(-50%); background: none; border: none; font-size: 0.8rem; color: var(--text-muted, #94a3b8); cursor: pointer; padding: 0.2rem; }
.sidebar-tabs { display: flex; flex-wrap: wrap; gap: 0.3rem; padding: 0.35rem 0.85rem 0.55rem; border-bottom: 1px solid var(--border-color, #e2e8f0); background: var(--bg-color, #f8fafc); }
.sidebar-rework-tabs { padding-bottom: 0.3rem; border-bottom: none; }
.sidebar-tab { flex: 1; padding: 0.32rem 0.35rem; background: var(--card-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); border-radius: 0.4rem; font-size: 0.72rem; font-weight: 700; color: var(--text-muted, #64748b); cursor: pointer; text-align: center; transition: all 0.15s; white-space: nowrap; }
.sidebar-tab.active { background: #2563eb; color: #ffffff; border-color: #2563eb; }
.sidebar-tab.rework-active { background: #ea580c; color: #ffffff; border-color: #ea580c; }
.sidebar-body { flex: 1; overflow-y: auto; padding: 0.8rem; }
.sidebar-state-box { display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 2.5rem 1rem; text-align: center; gap: 0.5rem; color: var(--text-muted, #64748b); font-size: 0.85rem; }
.sidebar-spinner { width: 26px; height: 26px; border: 3px solid rgba(37, 99, 235, 0.2); border-radius: 50%; border-top-color: #2563eb; animation: spin 0.8s linear infinite; }
.empty-icon { font-size: 2.2rem; }
.btn-retry { padding: 0.35rem 0.75rem; background: #2563eb; color: #ffffff; border: none; border-radius: 0.4rem; font-size: 0.75rem; font-weight: 600; cursor: pointer; }
.sidebar-list { display: flex; flex-direction: column; gap: 0.65rem; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
