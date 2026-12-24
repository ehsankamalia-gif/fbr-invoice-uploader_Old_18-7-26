<script setup>
import { ref, reactive, onMounted, onUnmounted } from 'vue';
import { listInvoices, getInvoiceStats } from '../../api/invoices';
import { useAuthStore } from '../../stores/auth';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';
import { fmt, fmtDateTime } from '../../utils/format';

const auth = useAuthStore();
const loading = ref(true);
const invoices = ref([]);
const search = ref('');
const page = ref(1);
const pageSize = ref(25);
const totalCount = ref(0);
const invoiceStats = reactive({ today: 0, month: 0, total: 0 });
let statsTimer = null;
let searchTimer = null;
let loadSeq = 0;

function onSearchInput() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(() => load(1), 250);
}

function searchNow() {
  window.clearTimeout(searchTimer);
  load(1);
}

async function loadInvoiceStats() {
  try {
    const data = await getInvoiceStats();
    invoiceStats.today = data.today || 0;
    invoiceStats.month = data.month || 0;
    invoiceStats.total = data.total || 0;
  } catch { /* keep last counts */ }
}

function statusClasses(status) {
  if (status === 'SYNCED') return 'bg-green-100 text-green-800';
  if (status === 'PENDING') return 'bg-yellow-100 text-yellow-800';
  return 'bg-red-100 text-red-800';
}

async function load(nextPage = page.value) {
  const requestId = ++loadSeq;
  if (!invoices.value.length) loading.value = true;
  try {
    const data = await listInvoices({
      search: search.value.trim(),
      page: nextPage,
      pageSize: pageSize.value,
    });
    if (requestId !== loadSeq) return;
    invoices.value = data.results || [];
    totalCount.value = data.count || 0;
    page.value = nextPage;
  } finally {
    if (requestId === loadSeq) loading.value = false;
  }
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

onMounted(() => {
  load(1);
  loadInvoiceStats();
  statsTimer = window.setInterval(loadInvoiceStats, 5000);
});
onUnmounted(() => {
  if (statsTimer) window.clearInterval(statsTimer);
  window.clearTimeout(searchTimer);
});
</script>

<template>
  <div>
    <div class="mb-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-invoice mr-3"></i>Invoices</h1>
        <p class="text-gray-600">Sales invoices submitted to FBR</p>
      </div>
      <div class="flex flex-wrap items-center gap-3">
        <div class="flex gap-2">
          <div class="px-3 py-2 rounded-xl bg-white border border-slate-200 shadow-sm min-w-[5.5rem]">
            <p class="text-[0.65rem] font-extrabold uppercase tracking-wide text-slate-500">Today</p>
            <p class="text-xl font-extrabold text-blue-700">{{ invoiceStats.today }}</p>
          </div>
          <div class="px-3 py-2 rounded-xl bg-white border border-slate-200 shadow-sm min-w-[5.5rem]">
            <p class="text-[0.65rem] font-extrabold uppercase tracking-wide text-slate-500">This month</p>
            <p class="text-xl font-extrabold text-purple-700">{{ invoiceStats.month }}</p>
          </div>
          <div class="px-3 py-2 rounded-xl bg-white border border-slate-200 shadow-sm min-w-[5.5rem]">
            <p class="text-[0.65rem] font-extrabold uppercase tracking-wide text-slate-500">Total</p>
            <p class="text-xl font-extrabold text-green-700">{{ invoiceStats.total }}</p>
          </div>
        </div>
        <router-link
          v-if="auth.can('manage_fbr_config')"
          :to="{ name: 'admin-fbr-config' }"
          class="inline-flex items-center px-6 py-3 bg-gray-200 text-gray-700 font-medium rounded-lg hover:bg-gray-300 transition"
        >
          <i class="fas fa-cog mr-2"></i>FBR Configuration
        </router-link>
        <router-link
          v-if="auth.can('create_invoices')"
          :to="{ name: 'admin-invoice-create' }"
          class="inline-flex items-center px-6 py-3 bg-gradient-to-r from-blue-500 to-blue-600 text-white font-medium rounded-lg hover:shadow-lg transition"
        >
          <i class="fas fa-plus mr-2"></i>Create Invoice
        </router-link>
      </div>
    </div>

    <div class="mb-6">
      <input
        v-model="search" @input="onSearchInput" @keyup.enter="searchNow" type="text"
        placeholder="Search chassis, engine, invoice, FBR invoice or name..."
        class="w-full sm:w-[32rem] px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition"
      />
    </div>

    <LoadingSpinner v-if="loading" />

    <div v-else class="bg-white rounded-xl p-6 card-shadow">
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead>
            <tr class="border-b border-gray-200">
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Sr.</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Invoice #</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Date</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Buyer</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Chassis</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Total</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">FBR Status</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">FBR Invoice #</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(inv, index) in invoices" :key="inv.id" class="border-b border-gray-100 hover:bg-gray-50">
              <td class="py-4 px-4 text-sm text-gray-500">{{ rowSerial(index) }}</td>
              <td class="py-4 px-4 text-sm font-semibold text-gray-800">{{ inv.invoice_number }}</td>
              <td class="py-4 px-4 text-sm text-gray-600">{{ fmtDateTime(inv.datetime) }}</td>
              <td class="py-4 px-4 text-sm text-gray-800">{{ inv.customer_name || '-' }}</td>
              <td class="py-4 px-4 text-sm text-gray-600">{{ inv.items?.[0]?.chassis_number || '-' }}</td>
              <td class="py-4 px-4 text-sm text-gray-800">Rs. {{ fmt(inv.total_amount) }}</td>
              <td class="py-4 px-4">
                <span
                  class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium"
                  :class="statusClasses(inv.sync_status)"
                  :title="inv.fbr_response_message || ''"
                >{{ inv.sync_status }}</span>
              </td>
              <td class="py-4 px-4 text-sm text-gray-600">{{ inv.fbr_invoice_number || '-' }}</td>
            </tr>
            <tr v-if="!invoices.length">
              <td colspan="8" class="py-12 text-center text-gray-500">
                <i class="fas fa-file-invoice fa-3x mb-3 text-gray-300"></i>
                <p class="text-lg">No invoices yet</p>
              </td>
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
