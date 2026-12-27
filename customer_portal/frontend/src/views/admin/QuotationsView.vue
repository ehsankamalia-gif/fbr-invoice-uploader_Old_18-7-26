<script setup>
import { ref, onMounted } from 'vue';
import { listQuotations, createQuotation, quotationAction, getQuotation } from '../../api/parity';
import { useAuthStore } from '../../stores/auth';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import AddressShortcodeField from '../../components/ui/AddressShortcodeField.vue';
import { formatMoney } from '../../utils/format';

const auth = useAuthStore();
const loading = ref(true);
const quotations = ref([]);
const search = ref('');
const showForm = ref(false);
const detail = ref(null);
const form = ref({
  customer_name: '',
  customer_phone: '',
  customer_address: '',
  discount_amount: 0,
  notes: '',
  items: [{ motorcycle_model: '', color: '', quantity: 1, unit_price: 0 }],
});

async function load() {
  const data = await listQuotations(search.value);
  quotations.value = data.quotations;
}

async function save() {
  await createQuotation(form.value);
  showForm.value = false;
  await load();
}

function addLine() {
  form.value.items.push({ motorcycle_model: '', color: '', quantity: 1, unit_price: 0 });
}

async function openDetail(row) {
  detail.value = await getQuotation(row.quotation_number);
}

async function act(row, action) {
  await quotationAction(row.quotation_number, action);
  await load();
  if (detail.value?.quotation_number === row.quotation_number) {
    detail.value = await getQuotation(row.quotation_number);
  }
}

onMounted(async () => {
  await load();
  loading.value = false;
});
</script>

<template>
  <div>
    <div class="mb-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-alt mr-3"></i>Quotations</h1>
        <p class="text-gray-600">Sales quotations with price snapshots</p>
      </div>
      <div class="flex gap-2">
        <input v-model="search" @keyup.enter="load" class="px-3 py-2 border rounded-lg" placeholder="Search..." />
        <button v-if="auth.can('manage_quotations')" @click="showForm = !showForm"
          class="px-4 py-2 bg-blue-600 text-white rounded-lg">New Quotation</button>
      </div>
    </div>

    <div v-if="showForm" class="bg-white rounded-xl p-6 card-shadow mb-6 space-y-3">
      <div class="grid md:grid-cols-3 gap-3">
        <input v-model="form.customer_name" placeholder="Customer name *" class="border rounded-lg px-3 py-2" />
        <input v-model="form.customer_phone" placeholder="Phone" class="border rounded-lg px-3 py-2" />
        <AddressShortcodeField v-model="form.customer_address" compact placeholder="Address" />
      </div>
      <div v-for="(item, idx) in form.items" :key="idx" class="grid md:grid-cols-4 gap-3">
        <input v-model="item.motorcycle_model" placeholder="Model *" class="border rounded-lg px-3 py-2" />
        <input v-model="item.color" placeholder="Color" class="border rounded-lg px-3 py-2" />
        <input v-model.number="item.quantity" type="number" placeholder="Qty" class="border rounded-lg px-3 py-2" />
        <input v-model.number="item.unit_price" type="number" placeholder="Unit price" class="border rounded-lg px-3 py-2" />
      </div>
      <div class="flex gap-2">
        <button @click="addLine" class="px-3 py-2 border rounded-lg">Add line</button>
        <input v-model.number="form.discount_amount" type="number" placeholder="Discount" class="border rounded-lg px-3 py-2" />
        <button @click="save" class="px-4 py-2 bg-green-600 text-white rounded-lg">Save Quotation</button>
      </div>
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="grid lg:grid-cols-2 gap-6">
      <div class="bg-white rounded-xl p-6 card-shadow overflow-x-auto">
        <table class="w-full">
          <thead>
            <tr class="border-b">
              <th class="text-left py-3 px-2 text-sm text-gray-600">Number</th>
              <th class="text-left py-3 px-2 text-sm text-gray-600">Customer</th>
              <th class="text-right py-3 px-2 text-sm text-gray-600">Total</th>
              <th class="text-left py-3 px-2 text-sm text-gray-600">Status</th>
              <th class="text-left py-3 px-2 text-sm text-gray-600"></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="q in quotations" :key="q.id" class="border-b hover:bg-gray-50">
              <td class="py-3 px-2 font-semibold">{{ q.quotation_number }}</td>
              <td class="py-3 px-2">{{ q.customer_name }}</td>
              <td class="py-3 px-2 text-right">{{ formatMoney(q.total_amount) }}</td>
              <td class="py-3 px-2 text-sm">{{ q.status }}</td>
              <td class="py-3 px-2 space-x-2">
                <button @click="openDetail(q)" class="text-blue-600 text-sm">View</button>
                <button v-if="auth.can('manage_quotations') && q.status === 'PENDING'" @click="act(q, 'cancel')" class="text-red-500 text-sm">Cancel</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="font-bold text-lg mb-4">Quotation Detail</h2>
        <p v-if="!detail" class="text-gray-500">Select a quotation to view lines.</p>
        <template v-else>
          <p class="font-semibold">{{ detail.quotation_number }} — {{ detail.customer_name }}</p>
          <p class="text-sm text-gray-500 mb-4">{{ detail.customer_phone }} · {{ detail.customer_address }}</p>
          <ul class="space-y-2 mb-4">
            <li v-for="(item, i) in detail.items" :key="i" class="text-sm flex justify-between border-b py-2">
              <span>{{ item.motorcycle_model }} {{ item.color }} × {{ item.quantity }}</span>
              <span>{{ formatMoney(item.line_total) }}</span>
            </li>
          </ul>
          <p class="text-right font-bold">Total: {{ formatMoney(detail.total_amount) }}</p>
        </template>
      </div>
    </div>
  </div>
</template>
