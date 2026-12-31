<script setup>
import { onMounted, ref } from 'vue';
import { listCreditReturnOpen, listCreditReturns, createCreditReturn } from '../../api/creditSale';
import { fmt, fmtDate } from '../../utils/format';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import StatusBadge from '../../components/ui/StatusBadge.vue';

const loading = ref(true);
const saving = ref(false);
const error = ref('');
const message = ref('');
const search = ref('');
const sales = ref([]);
const returns = ref([]);
let debounce = null;

async function loadOpen() {
  const data = await listCreditReturnOpen(search.value);
  sales.value = data.sales || [];
}

async function loadReturns() {
  const data = await listCreditReturns();
  returns.value = data.returns || [];
}

async function loadAll() {
  error.value = '';
  await Promise.all([loadOpen(), loadReturns()]);
}

function onSearch() {
  clearTimeout(debounce);
  debounce = setTimeout(() => {
    loadOpen().catch((e) => {
      error.value = e.response?.data?.detail || 'Could not search credit sales.';
    });
  }, 250);
}

async function submitReturn(sale) {
  const reason = window.prompt(
    `Return ${sale.chassis_number} for ${sale.customer_name}?\nOptional reason:`,
    '',
  );
  if (reason === null) return;
  saving.value = true;
  error.value = '';
  message.value = '';
  try {
    const data = await createCreditReturn({
      kind: sale.kind,
      sale_id: sale.sale_id,
      chassis_number: sale.chassis_number,
      reason,
    });
    message.value = data.message || `Returned ${sale.chassis_number}.`;
    await loadAll();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not return this credit sale.';
  } finally {
    saving.value = false;
  }
}

onMounted(async () => {
  try {
    await loadAll();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load credit sale returns.';
  } finally {
    loading.value = false;
  }
});
</script>

<template>
  <div class="credit-sale-returns">
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-undo mr-3"></i>Credit Sale Returns
      </h1>
      <p class="text-gray-600">Return a motorcycle from an old running or finance credit sale. The ledger is reversed and the chassis can be sold again.</p>
    </div>

    <p v-if="message" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg">{{ message }}</p>
    <p v-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>
    <LoadingSpinner v-if="loading" />

    <template v-else>
      <div class="bg-white rounded-xl p-4 card-shadow mb-6">
        <input
          v-model="search"
          type="text"
          placeholder="Search chassis, customer, model or sale ID..."
          class="w-full sm:w-[32rem] px-4 py-3 border border-gray-300 rounded-lg"
          @input="onSearch"
        />
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow mb-8">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Open for return</h2>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Type</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Sale</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Customer</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Model</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Credit</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Paid</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Remaining</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Status</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Action</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="sale in sales" :key="`${sale.kind}-${sale.sale_id}-${sale.chassis_number}`" class="border-b border-gray-100 hover:bg-gray-50">
                <td class="py-3 px-4">
                  <span
                    class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium"
                    :class="sale.kind === 'finance' ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800'"
                  >{{ sale.kind_label }}</span>
                </td>
                <td class="py-3 px-4 text-sm font-semibold text-gray-800">{{ sale.sale_label }}</td>
                <td class="py-3 px-4 text-sm text-gray-800">{{ sale.customer_name }}</td>
                <td class="py-3 px-4"><code class="text-primary-600 bg-primary-50 px-2 py-1 rounded">{{ sale.chassis_number }}</code></td>
                <td class="py-3 px-4 text-sm text-gray-700">{{ sale.model || '—' }}</td>
                <td class="py-3 px-4 text-sm text-gray-800">Rs. {{ fmt(sale.credit_price) }}</td>
                <td class="py-3 px-4 text-sm text-green-600">Rs. {{ fmt(sale.amount_paid) }}</td>
                <td class="py-3 px-4 text-sm font-bold text-red-600">Rs. {{ fmt(sale.remaining) }}</td>
                <td class="py-3 px-4"><StatusBadge :status="sale.status" /></td>
                <td class="py-3 px-4">
                  <button
                    type="button"
                    class="inline-flex items-center px-3 py-2 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50"
                    :disabled="saving"
                    @click="submitReturn(sale)"
                  >
                    <i class="fas fa-undo mr-2"></i>Return
                  </button>
                </td>
              </tr>
              <tr v-if="!sales.length">
                <td colspan="10" class="py-10 text-center text-gray-500">No credit motorcycles waiting to be returned.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Return history</h2>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Date</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Type</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Sale</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Customer</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Credit reversed</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Paid at return</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Reason</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in returns" :key="row.id" class="border-b border-gray-100">
                <td class="py-3 px-4 text-sm text-gray-600">{{ fmtDate(row.return_date) }}</td>
                <td class="py-3 px-4 text-sm">{{ row.kind_label }}</td>
                <td class="py-3 px-4 text-sm font-semibold">{{ row.sale_label }}</td>
                <td class="py-3 px-4 text-sm">{{ row.customer_name }}</td>
                <td class="py-3 px-4"><code class="bg-gray-100 px-2 py-1 rounded">{{ row.chassis_number }}</code></td>
                <td class="py-3 px-4 text-sm">Rs. {{ fmt(row.credit_price) }}</td>
                <td class="py-3 px-4 text-sm text-green-600">Rs. {{ fmt(row.amount_paid) }}</td>
                <td class="py-3 px-4 text-sm text-gray-600">{{ row.reason || '—' }}</td>
              </tr>
              <tr v-if="!returns.length">
                <td colspan="8" class="py-10 text-center text-gray-500">No returns recorded yet.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
