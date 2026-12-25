<script setup>
import { ref, onMounted, watch } from 'vue';
import { getInventoryEnhanced, inventoryExportUrl } from '../../api/parity';
import { deleteMotorcycle } from '../../api/manage';
import { useAuthStore } from '../../stores/auth';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const auth = useAuthStore();
const loading = ref(true);
const motorcycles = ref([]);
const summary = ref({ total: 0, in_stock: 0, sold: 0, by_model: [] });
const filterOptions = ref({ models: ['All Models'], colors: ['All Colors'] });
const shown = ref(0);
const filteredTotal = ref(0);
const filters = ref({
  search: '',
  status: 'All',
  model: 'All Models',
  color: 'All Colors',
});
let debounce = null;

async function load() {
  const params = {
    search: filters.value.search || undefined,
    status: filters.value.status === 'All' ? undefined : filters.value.status,
    model: filters.value.model,
    color: filters.value.color,
  };
  const data = await getInventoryEnhanced(params);
  motorcycles.value = data.motorcycles;
  summary.value = data.summary;
  filterOptions.value = data.filters;
  shown.value = data.shown;
  filteredTotal.value = data.filtered_total;
}

function onSearchInput() {
  clearTimeout(debounce);
  debounce = setTimeout(load, 250);
}

function applyChip(kind, value) {
  if (kind === 'status') filters.value.status = value;
  if (kind === 'clear_status') filters.value.status = 'All';
  if (kind === 'model') filters.value.model = value;
  load();
}

function clearFilters() {
  filters.value = { search: '', status: 'All', model: 'All Models', color: 'All Colors' };
  load();
}

function exportCsv() {
  const params = {
    search: filters.value.search || '',
    status: filters.value.status === 'All' ? '' : filters.value.status,
    model: filters.value.model,
    color: filters.value.color,
  };
  window.open(inventoryExportUrl(params), '_blank');
}

async function remove(bike) {
  if (!confirm(`Delete ${bike.chassis_number}?`)) return;
  await deleteMotorcycle(bike.id);
  await load();
}

watch(() => [filters.value.status, filters.value.model, filters.value.color], load);

onMounted(async () => {
  await load();
  loading.value = false;
});
</script>

<template>
  <div>
    <div class="mb-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-motorcycle mr-3"></i>Inventory Management</h1>
        <p class="text-gray-600">Find frames by chassis, engine, model, or color. Click a summary chip to filter.</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <span class="inline-flex items-center px-3 py-1 rounded-full bg-slate-900 text-amber-100 text-sm font-semibold border border-amber-600">
          {{ summary.total.toLocaleString() }} Frames
        </span>
        <router-link
          v-if="auth.can('manage_inventory')"
          :to="{ name: 'admin-manage-motorcycle-create' }"
          class="inline-flex items-center px-4 py-2 bg-green-700 text-white font-medium rounded-lg"
        >
          <i class="fas fa-plus mr-2"></i>Add Motorcycle
        </router-link>
        <router-link
          v-if="auth.can('manage_inventory')"
          :to="{ name: 'admin-inventory-import' }"
          class="px-4 py-2 bg-slate-900 text-white rounded-lg"
        >Sync & Capture</router-link>
        <button @click="exportCsv" class="px-4 py-2 border rounded-lg bg-white">Export CSV</button>
        <router-link
          v-if="auth.can('view_captured_data')"
          :to="{ name: 'admin-captured-data' }"
          class="px-4 py-2 bg-teal-700 text-white rounded-lg"
        >View Captured</router-link>
      </div>
    </div>

    <div class="bg-white rounded-xl p-4 card-shadow mb-4 grid md:grid-cols-5 gap-3">
      <input v-model="filters.search" @input="onSearchInput" type="text"
        placeholder="Chassis, engine, model or color" class="border rounded-lg px-3 py-2 md:col-span-2" />
      <select v-model="filters.status" class="border rounded-lg px-3 py-2">
        <option value="All">All Statuses</option>
        <option value="IN_STOCK">In Stock</option>
        <option value="SOLD">Sold</option>
      </select>
      <select v-model="filters.model" class="border rounded-lg px-3 py-2">
        <option v-for="m in filterOptions.models" :key="m" :value="m">{{ m }}</option>
      </select>
      <select v-model="filters.color" class="border rounded-lg px-3 py-2">
        <option v-for="c in filterOptions.colors" :key="c" :value="c">{{ c }}</option>
      </select>
      <div class="md:col-span-5 flex gap-2">
        <button @click="clearFilters" class="px-3 py-2 border rounded-lg">Clear Filters</button>
        <button @click="load" class="px-3 py-2 border rounded-lg">Reload</button>
      </div>
    </div>

    <div class="bg-white rounded-xl p-4 card-shadow mb-4 overflow-x-auto">
      <p class="text-xs uppercase tracking-wide text-gray-500 font-semibold mb-3">Stock Summary</p>
      <div class="flex gap-2 min-w-max">
        <button @click="applyChip('clear_status')" class="px-3 py-1.5 rounded-full bg-slate-900 text-amber-50 text-sm font-semibold">
          TOTAL {{ summary.total.toLocaleString() }}
        </button>
        <button @click="applyChip('status', 'IN_STOCK')" class="px-3 py-1.5 rounded-full bg-green-700 text-white text-sm font-semibold">
          IN STOCK {{ summary.in_stock.toLocaleString() }}
        </button>
        <button @click="applyChip('status', 'SOLD')" class="px-3 py-1.5 rounded-full bg-amber-700 text-white text-sm font-semibold">
          SOLD {{ summary.sold.toLocaleString() }}
        </button>
        <button
          v-for="m in summary.by_model"
          :key="m.model"
          @click="applyChip('model', m.model)"
          class="px-3 py-1.5 rounded-full bg-amber-50 border text-sm font-semibold"
        >{{ m.model }} {{ m.count.toLocaleString() }}</button>
      </div>
    </div>

    <LoadingSpinner v-if="loading" />

    <div v-else class="bg-white rounded-xl card-shadow overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead class="bg-slate-900 text-amber-50">
            <tr>
              <th class="text-left py-3 px-4 text-xs uppercase tracking-wide">Chassis</th>
              <th class="text-left py-3 px-4 text-xs uppercase tracking-wide">Engine</th>
              <th class="text-left py-3 px-4 text-xs uppercase tracking-wide">Model</th>
              <th class="text-left py-3 px-4 text-xs uppercase tracking-wide">Color</th>
              <th class="text-center py-3 px-4 text-xs uppercase tracking-wide">Status</th>
              <th class="text-left py-3 px-4 text-xs uppercase tracking-wide">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="bike in motorcycles" :key="bike.id" class="border-b border-gray-100 hover:bg-amber-50/40">
              <td class="py-3 px-4 font-semibold text-slate-900">{{ bike.chassis_number }}</td>
              <td class="py-3 px-4 text-sm">{{ bike.engine_number }}</td>
              <td class="py-3 px-4 text-sm">{{ bike.model_name }}</td>
              <td class="py-3 px-4 text-sm">{{ bike.color || '—' }}</td>
              <td class="py-3 px-4 text-center">
                <span
                  class="inline-flex px-2.5 py-0.5 rounded-full text-xs font-semibold"
                  :class="bike.status === 'IN_STOCK' ? 'bg-green-100 text-green-800' : 'bg-amber-100 text-amber-800'"
                >{{ bike.status_label }}</span>
              </td>
              <td class="py-3 px-4">
                <template v-if="auth.can('manage_inventory')">
                  <router-link :to="{ name: 'admin-manage-motorcycle-edit', params: { id: bike.id } }" class="text-blue-600 mr-3">
                    <i class="fas fa-edit"></i>
                  </router-link>
                  <button @click="remove(bike)" class="text-red-500"><i class="fas fa-trash"></i></button>
                </template>
              </td>
            </tr>
            <tr v-if="!motorcycles.length">
              <td colspan="6" class="py-12 text-center text-gray-500">No stock matches the current filters.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="px-4 py-3 bg-slate-50 text-sm text-slate-600 border-t flex justify-between">
        <span>
          Showing {{ shown.toLocaleString() }}
          <template v-if="shown < filteredTotal"> of {{ filteredTotal.toLocaleString() }}</template>
          matching frames
        </span>
        <span class="text-xs text-gray-400">List shows up to 500 rows</span>
      </div>
    </div>
  </div>
</template>
