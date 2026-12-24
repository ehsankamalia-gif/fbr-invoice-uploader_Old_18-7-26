<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { listManageCustomers, toggleCustomerDeleted } from '../../api/manage';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';

const router = useRouter();

const loading = ref(true);
const error = ref('');
const customers = ref([]);
const search = ref('');
const typeFilter = ref('');
const statusFilter = ref('');
const page = ref(1);
const pageSize = ref(25);
const totalCount = ref(0);
const summary = ref({ total: 0, active: 0, deleted: 0, individual: 0, dealer: 0 });
let debounceHandle = null;
let loadSeq = 0;

const hasFilters = computed(() => Boolean(search.value.trim() || typeFilter.value || statusFilter.value));
const countLabel = computed(() => {
  const total = summary.value.total || 0;
  return `${total} customer${total === 1 ? '' : 's'}`;
});

async function load(nextPage = page.value) {
  const requestId = ++loadSeq;
  if (!customers.value.length) loading.value = true;
  error.value = '';
  try {
    const data = await listManageCustomers({
      search: search.value.trim(),
      type: typeFilter.value,
      status: statusFilter.value,
      page: nextPage,
      pageSize: pageSize.value,
    });
    if (requestId !== loadSeq) return;
    customers.value = data.results || [];
    totalCount.value = data.count || 0;
    summary.value = data.summary || {
      total: data.count || 0,
      active: 0,
      deleted: 0,
      individual: 0,
      dealer: 0,
    };
    page.value = nextPage;
  } catch (e) {
    if (requestId !== loadSeq) return;
    customers.value = [];
    totalCount.value = 0;
    error.value = e.response?.data?.detail || 'Could not load customers.';
  } finally {
    if (requestId === loadSeq) loading.value = false;
  }
}

function onSearchInput() {
  window.clearTimeout(debounceHandle);
  debounceHandle = window.setTimeout(() => load(1), 250);
}

function onFilterChange() {
  window.clearTimeout(debounceHandle);
  load(1);
}

function clearFilters() {
  search.value = '';
  typeFilter.value = '';
  statusFilter.value = '';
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

function openInvoices(customer) {
  router.push({ name: 'admin-manage-customer-invoices', params: { id: customer.id } });
}

async function toggleDeleted(customer) {
  const verb = customer.is_deleted ? 'restore' : 'delete';
  if (!confirm(`Are you sure you want to ${verb} ${customer.name}?`)) return;
  await toggleCustomerDeleted(customer.id);
  const remaining = customers.value.length === 1 && page.value > 1 ? page.value - 1 : page.value;
  await load(remaining);
}

onMounted(() => load(1));
onUnmounted(() => window.clearTimeout(debounceHandle));
</script>

<template>
  <div>
    <div class="mb-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-address-book mr-3"></i>Manage Customers</h1>
        <p class="text-gray-600">All customer records</p>
      </div>
      <div class="flex flex-wrap items-center gap-3">
        <div class="px-4 py-2 rounded-xl bg-white border border-slate-200 shadow-sm min-w-[8rem]">
          <p class="text-[0.65rem] font-extrabold uppercase tracking-wide text-slate-500">Customer count</p>
          <p class="text-xl font-extrabold text-blue-700">{{ summary.total }}</p>
        </div>
        <router-link
          :to="{ name: 'admin-manage-customer-create' }"
          class="inline-flex items-center px-4 py-2 bg-gradient-to-r from-blue-500 to-blue-600 text-white font-medium rounded-lg hover:shadow-lg transition"
        >
          <i class="fas fa-plus mr-2"></i>Add Customer
        </router-link>
      </div>
    </div>

    <div class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
      <div class="bg-white rounded-xl p-4 card-shadow">
        <p class="text-xs text-gray-500">Total</p>
        <p class="text-2xl font-bold text-gray-800">{{ summary.total }}</p>
      </div>
      <div class="bg-white rounded-xl p-4 card-shadow">
        <p class="text-xs text-gray-500">Active</p>
        <p class="text-2xl font-bold text-green-700">{{ summary.active }}</p>
      </div>
      <div class="bg-white rounded-xl p-4 card-shadow">
        <p class="text-xs text-gray-500">Individual</p>
        <p class="text-2xl font-bold text-blue-700">{{ summary.individual }}</p>
      </div>
      <div class="bg-white rounded-xl p-4 card-shadow">
        <p class="text-xs text-gray-500">Dealer</p>
        <p class="text-2xl font-bold text-purple-700">{{ summary.dealer }}</p>
      </div>
    </div>

    <div class="bg-white rounded-xl p-4 card-shadow mb-6 flex flex-wrap gap-3">
      <input
        v-model="search"
        @input="onSearchInput"
        type="text"
        placeholder="Search name, CNIC, phone, father, NTN..."
        class="px-4 py-2 border border-gray-300 rounded-lg flex-1 min-w-[220px] focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition"
      />
      <select v-model="typeFilter" @change="onFilterChange" class="px-3 py-2 border border-gray-300 rounded-lg">
        <option value="">All types</option>
        <option value="INDIVIDUAL">Individual</option>
        <option value="DEALER">Dealer</option>
      </select>
      <select v-model="statusFilter" @change="onFilterChange" class="px-3 py-2 border border-gray-300 rounded-lg">
        <option value="">All statuses</option>
        <option value="active">Active</option>
        <option value="deleted">Deleted</option>
      </select>
      <button
        type="button"
        class="px-4 py-2 border border-gray-300 rounded-lg text-gray-700 hover:bg-gray-50 disabled:opacity-40"
        :disabled="!hasFilters"
        @click="clearFilters"
      >
        Clear filters
      </button>
    </div>

    <p v-if="error" class="mb-4 text-red-600">{{ error }}</p>
    <LoadingSpinner v-if="loading" />

    <div v-else class="bg-white rounded-xl p-6 card-shadow">
      <div class="flex items-center justify-between mb-4">
        <p class="text-sm font-semibold text-gray-600">{{ countLabel }}</p>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead>
            <tr class="border-b border-gray-200">
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Sr.</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">ID</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Name</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">CNIC</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Phone</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Type</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Invoices</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Status</th>
              <th class="text-left py-4 px-4 text-sm font-semibold text-gray-600">Actions</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="(customer, index) in customers"
              :key="customer.id"
              class="border-b border-gray-100 hover:bg-blue-50 cursor-pointer"
              title="View invoices"
              @click="openInvoices(customer)"
            >
              <td class="py-4 px-4 text-sm text-gray-500">{{ rowSerial(index) }}</td>
              <td class="py-4 px-4 text-sm text-gray-800">{{ customer.id }}</td>
              <td class="py-4 px-4 text-sm font-semibold text-gray-800">{{ customer.name }}</td>
              <td class="py-4 px-4 text-sm text-gray-600">{{ customer.cnic }}</td>
              <td class="py-4 px-4 text-sm text-gray-600">{{ customer.phone || '-' }}</td>
              <td class="py-4 px-4 text-sm text-gray-600">{{ customer.type }}</td>
              <td class="py-4 px-4 text-sm text-gray-800">{{ customer.invoice_count || 0 }}</td>
              <td class="py-4 px-4">
                <span
                  class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium"
                  :class="customer.is_deleted ? 'bg-red-100 text-red-800' : 'bg-green-100 text-green-800'"
                >{{ customer.is_deleted ? 'Deleted' : 'Active' }}</span>
              </td>
              <td class="py-4 px-4" @click.stop>
                <div class="flex items-center space-x-2">
                  <router-link :to="{ name: 'admin-manage-customer-edit', params: { id: customer.id } }" class="text-blue-600 hover:text-blue-800 transition" title="Edit">
                    <i class="fas fa-edit"></i>
                  </router-link>
                  <button
                    @click="toggleDeleted(customer)"
                    :class="customer.is_deleted ? 'text-green-600 hover:text-green-800' : 'text-red-500 hover:text-red-700'"
                    class="transition"
                    :title="customer.is_deleted ? 'Restore' : 'Delete'"
                  >
                    <i class="fas" :class="customer.is_deleted ? 'fa-undo' : 'fa-trash'"></i>
                  </button>
                </div>
              </td>
            </tr>
            <tr v-if="!customers.length">
              <td colspan="9" class="py-12 text-center text-gray-500">
                <i class="fas fa-address-book fa-3x mb-3 text-gray-300"></i>
                <p class="text-lg">No customers found</p>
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
