<script setup>
import { computed, ref, onMounted } from 'vue';
import { getMotorcycles } from '../../api/customer';
import { useOrganization } from '../../composables/useOrganization';
import StatCard from '../../components/ui/StatCard.vue';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const { organizationName } = useOrganization();
const loading = ref(true);
const error = ref('');
const motorcycles = ref([]);
const filters = ref({
  search: '',
  type: '',
  model: '',
  color: '',
  year: '',
});

function fmt(n) {
  return Number(n || 0).toFixed(2);
}
function fmtDate(d) {
  if (!d) return '—';
  return new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}
function typeClass(type) {
  if (type === 'Finance') return 'bg-green-100 text-green-800';
  if (type === 'Credit') return 'bg-yellow-100 text-yellow-800';
  return 'bg-blue-100 text-blue-800';
}
function uniqueSorted(values) {
  const seen = new Set();
  const out = [];
  for (const raw of values) {
    const text = String(raw || '').trim();
    if (!text) continue;
    const key = text.toUpperCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(text);
  }
  out.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  return out;
}

const modelOptions = computed(() => uniqueSorted(motorcycles.value.map((b) => b.model)));
const colorOptions = computed(() => uniqueSorted(motorcycles.value.map((b) => b.color)));
const yearOptions = computed(() => uniqueSorted(motorcycles.value.map((b) => b.year)));
const typeOptions = computed(() => uniqueSorted(motorcycles.value.map((b) => b.purchase_type || 'Cash')));

const filtered = computed(() => {
  const q = filters.value.search.trim().toUpperCase();
  return motorcycles.value.filter((bike) => {
    if (q) {
      const hay = [
        bike.model, bike.chassis, bike.engine, bike.color, bike.year,
        bike.invoice_number, bike.fbr_invoice_number, bike.purchase_type,
      ].join(' ').toUpperCase();
      if (!hay.includes(q)) return false;
    }
    if (filters.value.type && (bike.purchase_type || 'Cash') !== filters.value.type) return false;
    if (filters.value.model && String(bike.model || '') !== filters.value.model) return false;
    if (filters.value.color && String(bike.color || '').toUpperCase() !== filters.value.color.toUpperCase()) return false;
    if (filters.value.year && String(bike.year || '') !== String(filters.value.year)) return false;
    return true;
  });
});

const filtersActive = computed(() => (
  !!(filters.value.search.trim() || filters.value.type || filters.value.model || filters.value.color || filters.value.year)
));

function clearFilters() {
  filters.value = { search: '', type: '', model: '', color: '', year: '' };
}

onMounted(async () => {
  error.value = '';
  try {
    const data = await getMotorcycles();
    motorcycles.value = data.motorcycles || [];
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load your motorcycles.';
  } finally {
    loading.value = false;
  }
});
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-motorcycle mr-3 text-primary-600"></i>My Motorcycles
      </h1>
      <p class="text-gray-600">Motorcycles you received on credit from {{ organizationName }}</p>
    </div>

    <LoadingSpinner v-if="loading" />
    <p v-else-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>

    <template v-else>
      <div class="grid grid-cols-1 md:grid-cols-3 gap-6 mb-6">
        <StatCard
          :label="filtersActive ? 'Showing' : 'Purchased'"
          :value="filtered.length"
          icon="fas fa-motorcycle"
          gradient="from-primary-500 to-primary-600"
        />
      </div>
      <p v-if="filtersActive" class="text-sm text-gray-500 -mt-4 mb-6">
        {{ filtered.length }} of {{ motorcycles.length }} motorcycle{{ motorcycles.length === 1 ? '' : 's' }}
      </p>

      <div v-if="motorcycles.length" class="bg-white rounded-xl p-4 card-shadow mb-6">
        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
          <input
            v-model="filters.search"
            type="text"
            placeholder="Search chassis, engine, model, invoice..."
            class="md:col-span-2 px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500"
          />
          <select v-model="filters.type" class="px-3 py-2 border border-gray-300 rounded-lg">
            <option value="">All types</option>
            <option v-for="t in typeOptions" :key="t" :value="t">{{ t }}</option>
          </select>
          <select v-model="filters.model" class="px-3 py-2 border border-gray-300 rounded-lg">
            <option value="">All models</option>
            <option v-for="m in modelOptions" :key="m" :value="m">{{ m }}</option>
          </select>
          <select v-model="filters.color" class="px-3 py-2 border border-gray-300 rounded-lg">
            <option value="">All colors</option>
            <option v-for="c in colorOptions" :key="c" :value="c">{{ c }}</option>
          </select>
          <select v-model="filters.year" class="px-3 py-2 border border-gray-300 rounded-lg">
            <option value="">All years</option>
            <option v-for="y in yearOptions" :key="y" :value="y">{{ y }}</option>
          </select>
          <button
            type="button"
            class="px-3 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50"
            @click="clearFilters"
          >
            Clear filters
          </button>
        </div>
      </div>

      <div v-if="filtered.length" class="bg-white rounded-xl card-shadow">
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="bg-gray-50">
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Model</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Chassis No.</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Engine No.</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Color</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Year</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Purchased</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Type</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Invoice</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Amount</th>
                <th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Action</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-gray-100">
              <tr v-for="bike in filtered" :key="bike.chassis" class="hover:bg-gray-50">
                <td class="py-4 px-6 text-gray-800 font-medium">{{ bike.model || '—' }}</td>
                <td class="py-4 px-6"><code class="text-primary-600 bg-primary-50 px-2 py-1 rounded">{{ bike.chassis || '—' }}</code></td>
                <td class="py-4 px-6 font-mono text-gray-700">{{ bike.engine || '—' }}</td>
                <td class="py-4 px-6 text-gray-800">{{ bike.color || '—' }}</td>
                <td class="py-4 px-6 text-gray-800">{{ bike.year || '—' }}</td>
                <td class="py-4 px-6 text-gray-600">{{ fmtDate(bike.sale_date) }}</td>
                <td class="py-4 px-6">
                  <span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium" :class="typeClass(bike.purchase_type)">
                    {{ bike.purchase_type || 'Cash' }}
                  </span>
                </td>
                <td class="py-4 px-6 text-gray-700">
                  <div>{{ bike.invoice_number || '—' }}</div>
                  <div v-if="bike.fbr_invoice_number" class="text-xs text-gray-500 mt-1">FBR {{ bike.fbr_invoice_number }}</div>
                </td>
                <td class="py-4 px-6 text-gray-800">Rs. {{ fmt(bike.amount) }}</td>
                <td class="py-4 px-6">
                  <router-link
                    v-if="bike.loan_type && bike.loan_id"
                    :to="{ name: 'customer-loan-detail', params: { loanType: bike.loan_type, loanId: bike.loan_id } }"
                    class="inline-flex items-center px-4 py-2 bg-gradient-to-r from-primary-500 to-primary-600 text-white text-sm font-medium rounded-lg hover:shadow-lg transition"
                  >
                    <i class="fas fa-eye mr-2"></i>View
                  </router-link>
                  <span v-else class="text-gray-400">—</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div v-else class="bg-white rounded-xl card-shadow">
        <div class="p-12 text-center">
          <i class="fas fa-motorcycle fa-4x text-gray-300 mb-4"></i>
          <h4 class="text-xl font-semibold text-gray-500 mb-2">
            {{ filtersActive ? 'No Matching Motorcycles' : 'No Motorcycles Found' }}
          </h4>
          <p class="text-gray-400">
            {{ filtersActive
              ? 'Try a different search or clear the filters.'
              : `No credit motorcycles from ${organizationName} are on your account yet.` }}
          </p>
        </div>
      </div>
    </template>
  </div>
</template>
