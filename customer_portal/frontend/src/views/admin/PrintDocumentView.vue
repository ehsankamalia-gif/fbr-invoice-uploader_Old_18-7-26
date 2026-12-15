<script setup>
import { ref } from 'vue';
import { lookupPrintDocument } from '../../api/parity';
import { formatMoney } from '../../utils/format';

const chassis = ref('');
const result = ref(null);
const error = ref('');
const loading = ref(false);

async function lookup() {
  error.value = '';
  result.value = null;
  loading.value = true;
  try {
    result.value = await lookupPrintDocument(chassis.value.trim());
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Lookup failed';
  } finally {
    loading.value = false;
  }
}

function printPage() {
  window.print();
}
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-print mr-3"></i>Print Document</h1>
      <p class="text-gray-600">Look up an FBR-submitted sale by chassis for reprint</p>
    </div>

    <div class="bg-white rounded-xl p-6 card-shadow mb-6 flex flex-wrap gap-3">
      <input v-model="chassis" @keyup.enter="lookup" type="text" placeholder="Chassis number"
        class="px-4 py-2 border rounded-lg flex-1 min-w-[220px] uppercase" />
      <button @click="lookup" class="px-4 py-2 bg-blue-600 text-white rounded-lg" :disabled="loading">
        {{ loading ? 'Searching…' : 'Lookup' }}
      </button>
    </div>

    <p v-if="error" class="text-red-600 mb-4">{{ error }}</p>

    <div v-if="result" class="bg-white rounded-xl p-8 card-shadow print:shadow-none">
      <div class="flex justify-between items-start mb-6">
        <div>
          <h2 class="text-xl font-bold">Invoice {{ result.invoice_number }}</h2>
          <p class="text-sm text-gray-500">FBR: {{ result.fbr_invoice_number || 'Not synced' }} · {{ result.sync_status }}</p>
        </div>
        <button @click="printPage" class="px-4 py-2 border rounded-lg print:hidden">
          <i class="fas fa-print mr-2"></i>Print
        </button>
      </div>
      <dl class="grid md:grid-cols-2 gap-4 text-sm">
        <div><dt class="text-gray-500">Buyer</dt><dd class="font-semibold">{{ result.buyer }}</dd></div>
        <div><dt class="text-gray-500">CNIC</dt><dd class="font-semibold">{{ result.buyer_cnic || '—' }}</dd></div>
        <div><dt class="text-gray-500">Chassis</dt><dd class="font-semibold">{{ result.chassis }}</dd></div>
        <div><dt class="text-gray-500">Engine</dt><dd class="font-semibold">{{ result.engine }}</dd></div>
        <div><dt class="text-gray-500">Model</dt><dd class="font-semibold">{{ result.model }}</dd></div>
        <div><dt class="text-gray-500">Date</dt><dd class="font-semibold">{{ result.datetime }}</dd></div>
        <div><dt class="text-gray-500">Sale Value</dt><dd class="font-semibold">{{ formatMoney(result.sale_value) }}</dd></div>
        <div><dt class="text-gray-500">Tax</dt><dd class="font-semibold">{{ formatMoney(result.tax_charged) }}</dd></div>
        <div><dt class="text-gray-500">Total</dt><dd class="font-bold text-lg">{{ formatMoney(result.total) }}</dd></div>
      </dl>
    </div>
  </div>
</template>
