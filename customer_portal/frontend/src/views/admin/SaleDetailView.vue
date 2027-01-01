<script setup>
import { onMounted, ref, watch } from 'vue';
import { getSaleDetail } from '../../api/admin';
import { formatMoney, fmtDate } from '../../utils/format';
import StatusBadge from '../../components/ui/StatusBadge.vue';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const props = defineProps({
  kind: { type: String, required: true },
  id: { type: [String, Number], required: true },
});

const loading = ref(true);
const error = ref('');
const sale = ref(null);

function durationLabel(months, days) {
  const parts = [];
  if (months > 0) parts.push(`${months} month${months === 1 ? '' : 's'}`);
  if (days > 0) parts.push(`${days} day${days === 1 ? '' : 's'}`);
  return parts.join(' ') || '0 days';
}

async function load() {
  loading.value = true;
  error.value = '';
  sale.value = null;
  try {
    sale.value = await getSaleDetail(props.kind, props.id);
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load this credit sale.';
  } finally {
    loading.value = false;
  }
}

onMounted(load);
watch(() => [props.kind, props.id], load);
</script>

<template>
  <div>
    <div class="mb-8">
      <router-link :to="{ name: 'admin-sales' }" class="text-blue-500 hover:text-blue-600 mb-4 inline-flex items-center">
        <i class="fas fa-arrow-left mr-2"></i>Back to Credit Sales
      </router-link>
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-shopping-cart mr-3"></i>Credit Sale Detail
      </h1>
      <p class="text-gray-600">Sale record, motorcycles, and ledger for this credit sale.</p>
    </div>

    <LoadingSpinner v-if="loading" />
    <p v-else-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>

    <template v-else-if="sale">
      <div class="bg-white rounded-xl p-6 card-shadow mb-6">
        <div class="flex flex-wrap items-center gap-3 mb-6">
          <h2 class="text-xl font-semibold text-gray-800">{{ sale.sale_id }}</h2>
          <span class="text-sm text-gray-500">{{ sale.type }}</span>
          <StatusBadge :status="sale.status" />
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          <div>
            <p class="text-sm text-gray-500 mb-1">Customer</p>
            <p class="font-semibold text-gray-800">{{ sale.customer.name }}</p>
          </div>
          <div>
            <p class="text-sm text-gray-500 mb-1">Buyer Type</p>
            <p class="text-gray-800">{{ sale.customer.buyer_type }}</p>
          </div>
          <div>
            <p class="text-sm text-gray-500 mb-1">Phone</p>
            <p class="text-gray-800">{{ sale.customer.phone || '-' }}</p>
          </div>
          <div>
            <p class="text-sm text-gray-500 mb-1">CNIC</p>
            <p class="text-gray-800">{{ sale.customer.cnic || '-' }}</p>
          </div>
          <div>
            <p class="text-sm text-gray-500 mb-1">Sale Date</p>
            <p class="text-gray-800">{{ fmtDate(sale.sale_date) }}</p>
          </div>
          <div v-if="sale.kind === 'finance'">
            <p class="text-sm text-gray-500 mb-1">Due Date</p>
            <p class="text-gray-800">{{ fmtDate(sale.due_date) }}</p>
          </div>
          <div v-if="sale.kind === 'finance'">
            <p class="text-sm text-gray-500 mb-1">Duration</p>
            <p class="text-gray-800">{{ durationLabel(sale.duration_months, sale.duration_days) }}</p>
          </div>
          <div>
            <p class="text-sm text-gray-500 mb-1">Advance Mode</p>
            <p class="text-gray-800">{{ sale.advance_mode || '-' }}</p>
          </div>
          <div v-if="sale.notes">
            <p class="text-sm text-gray-500 mb-1">Notes</p>
            <p class="text-gray-800">{{ sale.notes }}</p>
          </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mt-6">
          <div class="bg-gray-50 rounded-xl p-4">
            <p class="text-sm text-gray-500 mb-1">Cash Price</p>
            <p class="text-lg font-bold text-gray-800">Rs. {{ formatMoney(sale.cash_price) }}</p>
          </div>
          <div class="bg-gray-50 rounded-xl p-4">
            <p class="text-sm text-gray-500 mb-1">Credit Price</p>
            <p class="text-lg font-bold text-gray-800">Rs. {{ formatMoney(sale.credit_price) }}</p>
          </div>
          <div class="bg-gray-50 rounded-xl p-4">
            <p class="text-sm text-gray-500 mb-1">Advance</p>
            <p class="text-lg font-bold text-gray-800">Rs. {{ formatMoney(sale.advance) }}</p>
          </div>
          <div class="bg-red-50 border border-red-100 rounded-xl p-4">
            <p class="text-sm text-red-700 mb-1">Remaining</p>
            <p class="text-lg font-bold text-red-700">Rs. {{ formatMoney(sale.remaining) }}</p>
          </div>
        </div>
        <p v-if="sale.kind === 'finance'" class="mt-4 text-sm text-gray-600">
          Installment: Rs. {{ formatMoney(sale.installment_amount) }}
        </p>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow mb-6">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Motorcycles</h2>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Chassis No</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Engine No</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Model</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Color</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Cash Price</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Credit Price</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in sale.items" :key="item.chassis_number" class="border-b border-gray-100">
                <td class="py-3 px-3 text-sm font-semibold text-gray-800">{{ item.chassis_number || '-' }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ item.engine_no || '-' }}</td>
                <td class="py-3 px-3 text-sm text-gray-800">{{ item.model || '-' }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ item.color || '-' }}</td>
                <td class="py-3 px-3 text-sm text-gray-800">Rs. {{ formatMoney(item.cash_price) }}</td>
                <td class="py-3 px-3 text-sm text-gray-800">Rs. {{ formatMoney(item.credit_price) }}</td>
              </tr>
              <tr v-if="!sale.items.length">
                <td colspan="6" class="py-8 text-center text-gray-500">No motorcycle is recorded on this sale.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Ledger</h2>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Date</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Description</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Debit</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Credit</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Balance</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(entry, index) in sale.ledger" :key="index" class="border-b border-gray-100">
                <td class="py-3 px-3 text-sm text-gray-600">{{ fmtDate(entry.date) }}</td>
                <td class="py-3 px-3 text-sm text-gray-800 whitespace-pre-line">{{ entry.description || '-' }}</td>
                <td class="py-3 px-3 text-sm text-red-600">{{ entry.debit ? `Rs. ${formatMoney(entry.debit)}` : '' }}</td>
                <td class="py-3 px-3 text-sm text-green-600">{{ entry.credit ? `Rs. ${formatMoney(entry.credit)}` : '' }}</td>
                <td class="py-3 px-3 text-sm font-semibold text-gray-800">Rs. {{ formatMoney(entry.balance) }}</td>
              </tr>
              <tr v-if="!sale.ledger.length">
                <td colspan="5" class="py-8 text-center text-gray-500">No ledger entries for this sale.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>
