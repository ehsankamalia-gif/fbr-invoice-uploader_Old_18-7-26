<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import { getCreditSaleDashboard } from '../../api/admin';
import { useAuthStore } from '../../stores/auth';
import { formatMoney, fmtDate } from '../../utils/format';
import StatCard from '../../components/ui/StatCard.vue';
import StatusBadge from '../../components/ui/StatusBadge.vue';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const auth = useAuthStore();
const router = useRouter();
const loading = ref(true);
const refreshing = ref(false);
const error = ref('');
const data = ref(null);
const search = ref('');
const statusFilter = ref('all');
const typeFilter = ref('all');

const actions = computed(() => [
  { label: 'New Credit Sale', icon: 'fas fa-plus', route: 'admin-credit-sale-entry', show: auth.can('manage_finance_sales') || auth.can('view_sales') },
  { label: 'Recover Installment', icon: 'fas fa-hand-holding-usd', route: 'admin-manage-finance-installment-create', show: auth.can('manage_finance_installments') },
  { label: 'Credit Sales List', icon: 'fas fa-shopping-cart', route: 'admin-sales', show: auth.can('view_sales') },
  { label: 'Credit Sale Returns', icon: 'fas fa-undo', route: 'admin-credit-sale-returns', show: auth.can('manage_finance_sales') || auth.can('view_sales') },
  { label: 'Combined Ledger', icon: 'fas fa-layer-group', route: 'admin-combined-ledger', show: auth.can('view_combined_ledger') },
].filter((action) => action.show));

const buyers = computed(() => {
  const rows = data.value?.buyers || [];
  const needle = search.value.trim().toLowerCase();
  return rows.filter((row) => {
    if (statusFilter.value === 'active' && row.status !== 'ACTIVE') return false;
    if (statusFilter.value === 'overdue' && row.status !== 'OVERDUE') return false;
    if (statusFilter.value === 'cleared' && row.status !== 'CLEARED') return false;
    if (typeFilter.value === 'old' && !row.has_old) return false;
    if (typeFilter.value === 'finance' && !row.has_finance) return false;
    if (!needle) return true;
    const haystack = [row.name, row.phone, row.buyer_type, ...(row.chassis || [])].join(' ').toLowerCase();
    return haystack.includes(needle);
  });
});

const outstandingSplit = computed(() => {
  const oldAmount = Number(data.value?.old_outstanding || 0);
  const financeAmount = Number(data.value?.finance_outstanding || 0);
  const total = oldAmount + financeAmount;
  return {
    oldAmount,
    financeAmount,
    oldPct: total > 0 ? Math.round((oldAmount / total) * 100) : 0,
    financePct: total > 0 ? Math.round((financeAmount / total) * 100) : 0,
  };
});

async function load() {
  error.value = '';
  try {
    data.value = await getCreditSaleDashboard();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load the credit sale dashboard.';
  } finally {
    loading.value = false;
    refreshing.value = false;
  }
}

function refresh() {
  refreshing.value = true;
  load();
}

function openBuyer(row) {
  if (!auth.can('view_customer_summary')) return;
  router.push({ name: 'admin-customer-detail', params: { id: row.id } });
}

function openSale(row) {
  router.push({ name: 'admin-sale-detail', params: { kind: row.kind, id: row.id } });
}

onMounted(load);
</script>

<template>
  <div>
    <div class="mb-6 flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2">
          <i class="fas fa-chart-pie mr-3"></i>Credit Sale Dashboard
        </h1>
        <p class="text-gray-600">Old running credit and advance finance, with balances, due accounts, and recent activity.</p>
      </div>
      <button
        type="button"
        class="inline-flex items-center px-4 py-2 bg-white border border-gray-200 rounded-lg text-gray-700 hover:bg-gray-50"
        :disabled="refreshing"
        @click="refresh"
      >
        <i class="fas fa-sync-alt mr-2" :class="{ 'fa-spin': refreshing }"></i>
        {{ refreshing ? 'Refreshing...' : 'Refresh' }}
      </button>
    </div>

    <div class="flex flex-wrap gap-3 mb-6">
      <router-link
        v-for="action in actions"
        :key="action.route"
        :to="{ name: action.route }"
        class="inline-flex items-center px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
      >
        <i :class="action.icon" class="mr-2"></i>{{ action.label }}
      </router-link>
    </div>

    <LoadingSpinner v-if="loading" />
    <p v-else-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>

    <template v-else-if="data">
      <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
        <StatCard label="Total Credit Sales" :value="`Rs. ${formatMoney(data.total_sales)}`" icon="fas fa-chart-line" gradient="from-blue-500 to-blue-600" />
        <StatCard label="Total Received" :value="`Rs. ${formatMoney(data.total_received)}`" icon="fas fa-download" gradient="from-green-500 to-green-600" />
        <StatCard label="Total Outstanding" :value="`Rs. ${formatMoney(data.total_outstanding)}`" icon="fas fa-exclamation-circle" gradient="from-red-500 to-red-600" value-class="text-red-600" />
      </div>

      <div class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4 mb-6">
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Overdue Accounts</p>
          <p class="text-2xl font-bold text-amber-700">{{ data.overdue_accounts }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Due in 7 Days</p>
          <p class="text-2xl font-bold text-indigo-700">{{ data.due_soon_accounts }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Credit Customers</p>
          <p class="text-2xl font-bold text-gray-800">{{ data.credit_customers }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Active Accounts</p>
          <p class="text-2xl font-bold text-gray-800">{{ data.active_accounts }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Units Sold</p>
          <p class="text-2xl font-bold text-gray-800">{{ data.units_sold }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Cleared Customers</p>
          <p class="text-2xl font-bold text-gray-800">{{ data.cleared_customers }}</p>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow mb-6">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Outstanding by Credit Type</h2>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4 mb-4">
          <div>
            <div class="flex justify-between text-sm mb-1">
              <span class="text-gray-600">Old Running Credit</span>
              <strong>Rs. {{ formatMoney(outstandingSplit.oldAmount) }}</strong>
            </div>
            <div class="h-3 bg-gray-100 rounded-full overflow-hidden">
              <div class="h-full bg-blue-500" :style="{ width: `${outstandingSplit.oldPct}%` }"></div>
            </div>
            <p class="text-xs text-gray-500 mt-1">Sales Rs. {{ formatMoney(data.old_sales_total) }} · Received Rs. {{ formatMoney(data.old_received) }}</p>
          </div>
          <div>
            <div class="flex justify-between text-sm mb-1">
              <span class="text-gray-600">Advance Finance</span>
              <strong>Rs. {{ formatMoney(outstandingSplit.financeAmount) }}</strong>
            </div>
            <div class="h-3 bg-gray-100 rounded-full overflow-hidden">
              <div class="h-full bg-purple-500" :style="{ width: `${outstandingSplit.financePct}%` }"></div>
            </div>
            <p class="text-xs text-gray-500 mt-1">Sales Rs. {{ formatMoney(data.finance_sales_total) }} · Received Rs. {{ formatMoney(data.finance_received) }}</p>
          </div>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow mb-6">
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 mb-4">
          <h2 class="text-lg font-semibold text-gray-800">Customer Balances</h2>
          <div class="flex flex-col sm:flex-row gap-3">
            <input
              v-model="search"
              placeholder="Search name, phone, or chassis"
              class="px-3 py-2 border border-gray-300 rounded-lg"
            />
            <select v-model="statusFilter" class="px-3 py-2 border border-gray-300 rounded-lg">
              <option value="all">All Accounts</option>
              <option value="active">Active Only</option>
              <option value="overdue">Overdue Only</option>
              <option value="cleared">Cleared Accounts</option>
            </select>
            <select v-model="typeFilter" class="px-3 py-2 border border-gray-300 rounded-lg">
              <option value="all">Old and Finance</option>
              <option value="old">Old Running Credit</option>
              <option value="finance">Advance Finance</option>
            </select>
          </div>
        </div>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">S.No</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Customer</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Type</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Outstanding</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Old Credit</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Finance</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Status</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Units</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Last Payment</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="(row, index) in buyers"
                :key="row.id"
                class="border-b border-gray-100 hover:bg-gray-50"
                :class="auth.can('view_customer_summary') ? 'cursor-pointer' : ''"
                @click="openBuyer(row)"
              >
                <td class="py-3 px-3 text-sm text-gray-500">{{ index + 1 }}</td>
                <td class="py-3 px-3">
                  <p class="text-sm font-semibold text-gray-800">{{ row.name }}</p>
                  <p class="text-xs text-gray-500">{{ row.phone || '-' }}</p>
                </td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ row.buyer_type }}</td>
                <td class="py-3 px-3 text-sm font-bold" :class="row.balance > 0 ? 'text-red-600' : 'text-green-600'">Rs. {{ formatMoney(row.balance) }}</td>
                <td class="py-3 px-3 text-sm text-gray-700">Rs. {{ formatMoney(row.old_balance) }}</td>
                <td class="py-3 px-3 text-sm text-gray-700">Rs. {{ formatMoney(row.finance_balance) }}</td>
                <td class="py-3 px-3"><StatusBadge :status="row.status" /></td>
                <td class="py-3 px-3 text-sm text-gray-700">{{ row.total_units }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ row.last_payment_date ? fmtDate(row.last_payment_date) : '-' }}</td>
              </tr>
              <tr v-if="!buyers.length">
                <td colspan="9" class="py-8 text-center text-gray-500">No credit customers match this filter.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="grid grid-cols-1 xl:grid-cols-2 gap-6 mb-6">
        <div class="bg-white rounded-xl p-6 card-shadow">
          <h2 class="text-lg font-semibold text-gray-800 mb-4">Recent Credit Sales</h2>
          <div class="overflow-x-auto">
            <table class="w-full">
              <thead>
                <tr class="border-b border-gray-200">
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Sale</th>
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Customer</th>
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Amount</th>
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Status</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="sale in data.recent_sales"
                  :key="`${sale.kind}-${sale.id}`"
                  class="border-b border-gray-100 hover:bg-gray-50 cursor-pointer"
                  @click="openSale(sale)"
                >
                  <td class="py-3 px-2 text-sm font-semibold text-gray-800">{{ sale.sale_id }}</td>
                  <td class="py-3 px-2 text-sm text-gray-700">{{ sale.customer_name }}</td>
                  <td class="py-3 px-2 text-sm text-gray-800">Rs. {{ formatMoney(sale.amount) }}</td>
                  <td class="py-3 px-2"><StatusBadge :status="sale.status" /></td>
                </tr>
                <tr v-if="!data.recent_sales.length">
                  <td colspan="4" class="py-8 text-center text-gray-500">No credit sales yet.</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div class="bg-white rounded-xl p-6 card-shadow">
          <h2 class="text-lg font-semibold text-gray-800 mb-4">Recent Payments</h2>
          <div class="overflow-x-auto">
            <table class="w-full">
              <thead>
                <tr class="border-b border-gray-200">
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Customer</th>
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Type</th>
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Amount</th>
                  <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Date</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="payment in data.recent_payments"
                  :key="`${payment.kind}-${payment.id}`"
                  class="border-b border-gray-100 hover:bg-gray-50"
                  :class="auth.can('view_customer_summary') ? 'cursor-pointer' : ''"
                  @click="openBuyer({ id: payment.customer_id })"
                >
                  <td class="py-3 px-2 text-sm font-semibold text-gray-800">{{ payment.customer_name }}</td>
                  <td class="py-3 px-2 text-sm text-gray-600">{{ payment.kind === 'finance' ? 'Finance' : 'Old Credit' }}</td>
                  <td class="py-3 px-2 text-sm font-semibold text-green-600">Rs. {{ formatMoney(payment.amount) }}</td>
                  <td class="py-3 px-2 text-sm text-gray-600">{{ fmtDate(payment.payment_date) }}</td>
                </tr>
                <tr v-if="!data.recent_payments.length">
                  <td colspan="4" class="py-8 text-center text-gray-500">No recent payments.</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Due and Overdue Accounts</h2>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Sale</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Customer</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Chassis</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Due Date</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Overdue Days</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Remaining</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Status</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Action</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="account in data.due_accounts"
                :key="`${account.kind}-${account.id}`"
                class="border-b border-gray-100 hover:bg-gray-50 cursor-pointer"
                @click="openSale(account)"
              >
                <td class="py-3 px-3 text-sm font-semibold text-gray-800">{{ account.sale_id }}</td>
                <td class="py-3 px-3 text-sm text-gray-700">{{ account.customer_name }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ account.chassis_no || '-' }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-amber-700'">{{ account.due_date ? fmtDate(account.due_date) : '-' }}</td>
                <td class="py-3 px-3 text-sm font-semibold" :class="account.overdue_days > 0 ? 'text-red-600' : 'text-gray-500'">{{ account.overdue_days || '-' }}</td>
                <td class="py-3 px-3 text-sm font-bold text-red-600">Rs. {{ formatMoney(account.remaining) }}</td>
                <td class="py-3 px-3"><StatusBadge :status="account.status" /></td>
                <td class="py-3 px-3" @click.stop>
                  <router-link
                    v-if="auth.can('manage_finance_installments')"
                    :to="{ name: 'admin-manage-finance-installment-create' }"
                    class="text-sm text-blue-600 hover:text-blue-800"
                  >Collect</router-link>
                  <span v-else class="text-sm text-gray-400">View</span>
                </td>
              </tr>
              <tr v-if="!data.due_accounts.length">
                <td colspan="8" class="py-8 text-center text-gray-500">No due or overdue credit accounts.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
