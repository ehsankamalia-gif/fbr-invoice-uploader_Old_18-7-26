<script setup>
import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { listCustomerInvoices } from '../../api/manage';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';
import { formatMoney } from '../../utils/format';

const route = useRoute();
const router = useRouter();

const loading = ref(true);
const error = ref('');
const customer = ref(null);
const invoices = ref([]);
const summary = ref({ total: 0, synced: 0, pending: 0, failed: 0, amount: 0 });
const page = ref(1);
const pageSize = ref(25);
const totalCount = ref(0);

const customerId = computed(() => route.params.id);

function invoiceDate(value) {
  if (!value) return '—';
  return String(value).slice(0, 16).replace('T', ' ');
}

function statusClasses(status) {
  if (status === 'SYNCED') return 'bg-green-100 text-green-800';
  if (status === 'PENDING') return 'bg-yellow-100 text-yellow-800';
  return 'bg-red-100 text-red-800';
}

async function load(nextPage = page.value) {
  loading.value = invoices.value.length === 0;
  error.value = '';
  try {
    const data = await listCustomerInvoices(customerId.value, {
      page: nextPage,
      pageSize: pageSize.value,
    });
    customer.value = data.customer;
    invoices.value = data.invoices || [];
    summary.value = data.summary || summary.value;
    totalCount.value = data.count || 0;
    page.value = data.page || nextPage;
  } catch (e) {
    customer.value = null;
    invoices.value = [];
    error.value = e.response?.status === 404
      ? 'Customer record was not found.'
      : 'Could not load invoices for this customer.';
  } finally {
    loading.value = false;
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

watch(customerId, () => {
  page.value = 1;
  invoices.value = [];
  load(1);
}, { immediate: true });
</script>

<template>
  <div>
    <button
      type="button"
      class="mb-4 inline-flex items-center text-sm font-medium text-blue-700 hover:text-blue-900"
      @click="router.push({ name: 'admin-manage-customers' })"
    >
      <i class="fas fa-arrow-left mr-2"></i>Back to customers
    </button>

    <LoadingSpinner v-if="loading" />

    <div v-else-if="error" class="bg-white rounded-xl p-8 card-shadow text-center text-gray-600">
      {{ error }}
    </div>

    <template v-else-if="customer">
      <div class="mb-6 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <h1 class="text-3xl font-bold text-gray-800 mb-2">
            <i class="fas fa-file-invoice mr-3"></i>{{ customer.name }}
          </h1>
          <p class="text-gray-600">Invoices attached to this customer</p>
          <div class="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm text-gray-600">
            <span>ID {{ customer.id }}</span>
            <span>CNIC {{ customer.cnic }}</span>
            <span>Phone {{ customer.phone || '—' }}</span>
            <span>{{ customer.type }}</span>
            <span :class="customer.is_deleted ? 'text-red-600' : 'text-green-700'">
              {{ customer.is_deleted ? 'Deleted' : 'Active' }}
            </span>
          </div>
        </div>
        <router-link
          :to="{ name: 'admin-manage-customer-edit', params: { id: customer.id } }"
          class="inline-flex items-center px-4 py-2 bg-gray-100 text-gray-700 font-medium rounded-lg hover:bg-gray-200 transition"
        >
          <i class="fas fa-edit mr-2"></i>Edit customer
        </router-link>
      </div>

      <div class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-xs text-gray-500">Invoices</p>
          <p class="text-2xl font-bold">{{ summary.total }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-xs text-gray-500">Synced</p>
          <p class="text-2xl font-bold text-green-700">{{ summary.synced }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-xs text-gray-500">Failed</p>
          <p class="text-2xl font-bold text-red-600">{{ summary.failed }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-xs text-gray-500">Invoice total</p>
          <p class="text-2xl font-bold text-gray-800">{{ formatMoney(summary.amount) }}</p>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow">
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Sr.</th>
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Date</th>
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Invoice #</th>
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Chassis</th>
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Engine</th>
                <th class="text-right py-4 px-4 text-sm font-semibold text-gray-600">Total</th>
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">FBR Status</th>
                <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">FBR Invoice #</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(inv, index) in invoices" :key="inv.id" class="border-b border-gray-100 hover:bg-gray-50">
                <td class="py-4 px-4 text-sm text-gray-500">{{ rowSerial(index) }}</td>
                <td class="py-4 px-4 text-sm text-gray-600">{{ invoiceDate(inv.datetime) }}</td>
                <td class="py-4 px-4 text-sm font-semibold text-gray-800">{{ inv.invoice_number }}</td>
                <td class="py-4 px-4 text-sm text-gray-600">{{ inv.chassis || '—' }}</td>
                <td class="py-4 px-4 text-sm text-gray-600">{{ inv.engine || '—' }}</td>
                <td class="py-4 px-4 text-sm text-right text-gray-800">{{ formatMoney(inv.total_amount) }}</td>
                <td class="py-4 px-4">
                  <span
                    class="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium"
                    :class="statusClasses(inv.sync_status)"
                  >{{ inv.sync_status }}</span>
                </td>
                <td class="py-4 px-4 text-sm text-gray-600">{{ inv.fbr_invoice_number || 'Not synced' }}</td>
              </tr>
              <tr v-if="!invoices.length">
                <td colspan="8" class="py-12 text-center text-gray-500">
                  <i class="fas fa-file-invoice fa-3x mb-3 text-gray-300"></i>
                  <p class="text-lg">No invoices are attached to this customer</p>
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
    </template>
  </div>
</template>
