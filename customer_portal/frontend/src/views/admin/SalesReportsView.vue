<script setup>
import { ref, onMounted, onUnmounted } from 'vue';
import { getSalesReports } from '../../api/parity';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';
import { formatMoney } from '../../utils/format';

const loading = ref(true);
const invoices = ref([]);
const summary = ref({ total: 0, synced: 0, pending: 0, failed: 0 });
const filters = ref({ search: '', status: '', date_from: '', date_to: '' });
const page = ref(1);
const pageSize = ref(25);
const totalCount = ref(0);
let searchTimer = null;
let loadSeq = 0;

async function load(nextPage = page.value) {
  const requestId = ++loadSeq;
  if (!invoices.value.length) loading.value = true;
  try {
    const data = await getSalesReports({
      search: filters.value.search.trim() || undefined,
      status: filters.value.status || undefined,
      date_from: filters.value.date_from || undefined,
      date_to: filters.value.date_to || undefined,
      page: nextPage,
      page_size: pageSize.value,
    });
    if (requestId !== loadSeq) return;
    invoices.value = data.invoices || [];
    summary.value = data.summary || summary.value;
    totalCount.value = data.count || 0;
    page.value = data.page || nextPage;
  } finally {
    if (requestId === loadSeq) loading.value = false;
  }
}

function onSearchInput() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => load(1), 250);
}

function onFilterChange() {
  window.clearTimeout(searchTimer);
  load(1);
}

function onPageChange(nextPage) {
  load(nextPage);
}

function onPageSizeChange(nextSize) {
  pageSize.value = nextSize;
  load(1);
}

function rowSerial(index) {
  return (page.value - 1) * pageSize.value + index + 1;
}

onMounted(() => load(1));
onUnmounted(() => window.clearTimeout(searchTimer));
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
      <input
        v-model="filters.search"
        @input="onSearchInput"
        placeholder="Invoice, FBR #, buyer, phone, chassis..."
        class="px-3 py-2 border rounded-lg flex-1 min-w-[200px]"
      />
      <select v-model="filters.status" @change="onFilterChange" class="px-3 py-2 border rounded-lg">
        <option value="">All statuses</option>
        <option value="SYNCED">Synced</option>
        <option value="PENDING">Pending</option>
        <option value="FAILED">Failed</option>
      </select>
      <input v-model="filters.date_from" @input="onFilterChange" @change="onFilterChange" type="date" class="px-3 py-2 border rounded-lg" />
      <input v-model="filters.date_to" @input="onFilterChange" @change="onFilterChange" type="date" class="px-3 py-2 border rounded-lg" />
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow">
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead>
            <tr class="border-b">
              <th class="text-left py-3 px-3 text-sm text-gray-600">Sr.</th>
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
            <tr v-for="(inv, index) in invoices" :key="inv.id" class="border-b hover:bg-gray-50">
              <td class="py-3 px-3 text-sm text-gray-500">{{ rowSerial(index) }}</td>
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
              <td colspan="8" class="py-10 text-center text-gray-500">No invoices match</td>
            </tr>
          </tbody>
        </table>
      </div>

      <TablePagination
        v-if="totalCount"
        :page="page"
        :page-size="pageSize"
        :total="totalCount"
        @update:page="onPageChange"
        @update:page-size="onPageSizeChange"
      />
    </div>
  </div>
</template>
