<script setup>
import { ref, onMounted } from 'vue';
import { getSalesReports } from '../../api/parity';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import { formatMoney } from '../../utils/format';

const loading = ref(true);
const invoices = ref([]);
const summary = ref({ total: 0, synced: 0, pending: 0, failed: 0 });
const filters = ref({ search: '', status: '', date_from: '', date_to: '' });

async function load() {
  const data = await getSalesReports({
    search: filters.value.search || undefined,
    status: filters.value.status || undefined,
    date_from: filters.value.date_from || undefined,
    date_to: filters.value.date_to || undefined,
  });
  invoices.value = data.invoices;
  summary.value = data.summary;
}

onMounted(async () => {
  await load();
  loading.value = false;
});
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-chart-line mr-3"></i>Sales &amp; FBR Reports</h1>
      <p class="text-gray-600">Filterable sales and FBR submission status (desktop Reports parity)</p>
    </div>

    <div class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Total</p><p class="text-2xl font-bold">{{ summary.total }}</p></div>
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Synced</p><p class="text-2xl font-bold text-green-700">{{ summary.synced }}</p></div>
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Pending</p><p class="text-2xl font-bold text-amber-600">{{ summary.pending }}</p></div>
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Failed</p><p class="text-2xl font-bold text-red-600">{{ summary.failed }}</p></div>
    </div>

    <div class="bg-white rounded-xl p-4 card-shadow mb-6 flex flex-wrap gap-3">
      <input v-model="filters.search" placeholder="Invoice, FBR #, buyer, chassis..." class="px-3 py-2 border rounded-lg flex-1 min-w-[200px]" />
      <select v-model="filters.status" class="px-3 py-2 border rounded-lg">
        <option value="">All statuses</option>
        <option value="SYNCED">Synced</option>
        <option value="PENDING">Pending</option>
        <option value="FAILED">Failed</option>
      </select>
      <input v-model="filters.date_from" type="date" class="px-3 py-2 border rounded-lg" />
      <input v-model="filters.date_to" type="date" class="px-3 py-2 border rounded-lg" />
      <button @click="load" class="px-4 py-2 bg-blue-600 text-white rounded-lg">Apply</button>
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow overflow-x-auto">
      <table class="w-full">
        <thead>
          <tr class="border-b">
            <th class="text-left py-3 px-3 text-sm text-gray-600">Date</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Invoice #</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">FBR #</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Buyer</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Chassis</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Total</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Status</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="inv in invoices" :key="inv.id" class="border-b hover:bg-gray-50">
            <td class="py-3 px-3 text-sm">{{ inv.datetime ? String(inv.datetime).slice(0, 16).replace('T', ' ') : '—' }}</td>
            <td class="py-3 px-3 font-semibold">{{ inv.invoice_number }}</td>
            <td class="py-3 px-3 text-sm">{{ inv.fbr_invoice_number || 'Not synced' }}</td>
            <td class="py-3 px-3">{{ inv.buyer || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ inv.chassis || '—' }}</td>
            <td class="py-3 px-3 text-right">{{ formatMoney(inv.total) }}</td>
            <td class="py-3 px-3">
              <span class="px-2 py-1 rounded-full text-xs"
                :class="{
                  'bg-green-100 text-green-800': inv.status === 'SYNCED',
                  'bg-amber-100 text-amber-800': inv.status === 'PENDING',
                  'bg-red-100 text-red-800': inv.status === 'FAILED',
                }">{{ inv.status }}</span>
            </td>
          </tr>
          <tr v-if="!invoices.length">
            <td colspan="7" class="py-10 text-center text-gray-500">No invoices match</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
