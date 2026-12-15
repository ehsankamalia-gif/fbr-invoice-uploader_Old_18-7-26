<script setup>
import { ref, onMounted } from 'vue';
import { listPrices, expirePrice, createPrice } from '../../api/parity';
import { listProductModels } from '../../api/manage';
import { useAuthStore } from '../../stores/auth';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import { formatMoney } from '../../utils/format';

const auth = useAuthStore();
const loading = ref(true);
const prices = ref([]);
const search = ref('');
const showForm = ref(false);
const models = ref([]);
const form = ref({
  product_model: '',
  base_price: 0,
  tax_amount: 0,
  levy_amount: 0,
  total_price: 0,
  optional_features: { colors: '' },
});

async function load() {
  const data = await listPrices({ search: search.value || undefined });
  prices.value = data.prices;
}

function recalcTotal() {
  form.value.total_price = Number(form.value.base_price || 0)
    + Number(form.value.tax_amount || 0)
    + Number(form.value.levy_amount || 0);
}

async function save() {
  recalcTotal();
  const payload = {
    ...form.value,
    product_model: Number(form.value.product_model),
    optional_features: { colors: form.value.optional_features.colors || '' },
    effective_date: new Date().toISOString(),
  };
  await createPrice(payload);
  showForm.value = false;
  await load();
}

async function remove(row) {
  if (!confirm(`Expire price for ${row.model_name}?`)) return;
  await expirePrice(row.id);
  await load();
}

onMounted(async () => {
  models.value = await listProductModels();
  await load();
  loading.value = false;
});
</script>

<template>
  <div>
    <div class="mb-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-tags mr-3"></i>Motorcycle Prices</h1>
        <p class="text-gray-600">Active price list shared with the desktop app</p>
      </div>
      <div class="flex gap-3">
        <input v-model="search" @keyup.enter="load" type="text" placeholder="Search model or color..."
          class="px-4 py-2 border border-gray-300 rounded-lg" />
        <button @click="load" class="px-4 py-2 bg-white border rounded-lg">Search</button>
        <button v-if="auth.can('manage_prices')" @click="showForm = !showForm"
          class="px-4 py-2 bg-blue-600 text-white rounded-lg">
          <i class="fas fa-plus mr-2"></i>Add Price
        </button>
      </div>
    </div>

    <div v-if="showForm" class="bg-white rounded-xl p-6 card-shadow mb-6 grid md:grid-cols-3 gap-4">
      <select v-model="form.product_model" class="border rounded-lg px-3 py-2">
        <option value="">Select model</option>
        <option v-for="m in models" :key="m.id" :value="m.id">{{ m.model_name }}</option>
      </select>
      <input v-model.number="form.base_price" @input="recalcTotal" type="number" placeholder="Base price" class="border rounded-lg px-3 py-2" />
      <input v-model.number="form.tax_amount" @input="recalcTotal" type="number" placeholder="Sales tax" class="border rounded-lg px-3 py-2" />
      <input v-model.number="form.levy_amount" @input="recalcTotal" type="number" placeholder="Further tax / levy" class="border rounded-lg px-3 py-2" />
      <input v-model.number="form.total_price" type="number" placeholder="Total" class="border rounded-lg px-3 py-2" />
      <input v-model="form.optional_features.colors" type="text" placeholder="Colors (e.g. RED, BLACK)" class="border rounded-lg px-3 py-2" />
      <button @click="save" class="md:col-span-3 px-4 py-2 bg-green-600 text-white rounded-lg">Save Price</button>
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow overflow-x-auto">
      <table class="w-full">
        <thead>
          <tr class="border-b">
            <th class="text-left py-3 px-3 text-sm text-gray-600">Model</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Colors</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Base</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Tax</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Levy</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Total</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in prices" :key="row.id" class="border-b hover:bg-gray-50">
            <td class="py-3 px-3 font-semibold">{{ row.model_name }}</td>
            <td class="py-3 px-3 text-sm text-gray-600">{{ row.colors || '—' }}</td>
            <td class="py-3 px-3 text-right">{{ formatMoney(row.base_price) }}</td>
            <td class="py-3 px-3 text-right">{{ formatMoney(row.tax_amount) }}</td>
            <td class="py-3 px-3 text-right">{{ formatMoney(row.levy_amount) }}</td>
            <td class="py-3 px-3 text-right font-semibold">{{ formatMoney(row.total_price) }}</td>
            <td class="py-3 px-3">
              <button v-if="auth.can('manage_prices')" @click="remove(row)" class="text-red-500">
                <i class="fas fa-trash"></i>
              </button>
            </td>
          </tr>
          <tr v-if="!prices.length">
            <td colspan="7" class="py-10 text-center text-gray-500">No active prices</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
