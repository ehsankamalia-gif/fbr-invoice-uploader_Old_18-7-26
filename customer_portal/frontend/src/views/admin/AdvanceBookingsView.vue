<script setup>
import { ref, onMounted } from 'vue';
import {
  listAdvanceBookings, createAdvanceBooking, advanceBookingAction,
} from '../../api/parity';
import { useAuthStore } from '../../stores/auth';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import { formatMoney } from '../../utils/format';

const auth = useAuthStore();
const loading = ref(true);
const bookings = ref([]);
const stats = ref({ active: 0, advances_held: 0, pending_balance: 0, delivered: 0 });
const search = ref('');
const status = ref('');
const showForm = ref(false);
const form = ref({
  customer_name: '', customer_phone: '', motorcycle_model: '', color: '',
  total_price: 0, advance_paid: 0,
});

async function load() {
  const data = await listAdvanceBookings({
    search: search.value || undefined,
    status: status.value || undefined,
  });
  bookings.value = data.bookings;
  stats.value = data.stats;
}

async function save() {
  await createAdvanceBooking(form.value);
  showForm.value = false;
  form.value = { customer_name: '', customer_phone: '', motorcycle_model: '', color: '', total_price: 0, advance_paid: 0 };
  await load();
}

async function act(row, action) {
  if (action === 'deliver' && !confirm(`Mark ${row.booking_number} delivered?`)) return;
  if (action === 'cancel' && !confirm(`Cancel ${row.booking_number}?`)) return;
  await advanceBookingAction(row.booking_number, action);
  await load();
}

onMounted(async () => {
  await load();
  loading.value = false;
});
</script>

<template>
  <div>
    <div class="mb-8 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-calendar-check mr-3"></i>Advance Bookings</h1>
        <p class="text-gray-600">Motorcycle advance booking lifecycle (shared with desktop)</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <input v-model="search" @keyup.enter="load" class="px-3 py-2 border rounded-lg" placeholder="Search..." />
        <select v-model="status" @change="load" class="px-3 py-2 border rounded-lg">
          <option value="">All statuses</option>
          <option value="ACTIVE">Active</option>
          <option value="DELIVERED">Delivered</option>
          <option value="CANCELLED">Cancelled</option>
        </select>
        <button v-if="auth.can('manage_advance_bookings')" @click="showForm = !showForm"
          class="px-4 py-2 bg-blue-600 text-white rounded-lg">New Booking</button>
      </div>
    </div>

    <div class="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Active</p><p class="text-2xl font-bold">{{ stats.active }}</p></div>
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Advances Held</p><p class="text-2xl font-bold">{{ formatMoney(stats.advances_held) }}</p></div>
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Pending Balance</p><p class="text-2xl font-bold">{{ formatMoney(stats.pending_balance) }}</p></div>
      <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs text-gray-500">Delivered</p><p class="text-2xl font-bold">{{ stats.delivered }}</p></div>
    </div>

    <div v-if="showForm" class="bg-white rounded-xl p-6 card-shadow mb-6 grid md:grid-cols-3 gap-3">
      <input v-model="form.customer_name" placeholder="Customer name *" class="border rounded-lg px-3 py-2" />
      <input v-model="form.customer_phone" placeholder="Phone" class="border rounded-lg px-3 py-2" />
      <input v-model="form.motorcycle_model" placeholder="Model *" class="border rounded-lg px-3 py-2" />
      <input v-model="form.color" placeholder="Color *" class="border rounded-lg px-3 py-2" />
      <input v-model.number="form.total_price" type="number" placeholder="Total price *" class="border rounded-lg px-3 py-2" />
      <input v-model.number="form.advance_paid" type="number" placeholder="Advance paid" class="border rounded-lg px-3 py-2" />
      <button @click="save" class="md:col-span-3 px-4 py-2 bg-green-600 text-white rounded-lg">Create Booking</button>
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow overflow-x-auto">
      <table class="w-full">
        <thead>
          <tr class="border-b">
            <th class="text-left py-3 px-3 text-sm text-gray-600">Booking #</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Customer</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Model</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Color</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Advance</th>
            <th class="text-right py-3 px-3 text-sm text-gray-600">Balance</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Status</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="b in bookings" :key="b.id" class="border-b hover:bg-gray-50">
            <td class="py-3 px-3 font-semibold">{{ b.booking_number }}</td>
            <td class="py-3 px-3">{{ b.customer_name }}</td>
            <td class="py-3 px-3">{{ b.motorcycle_model }}</td>
            <td class="py-3 px-3">{{ b.color }}</td>
            <td class="py-3 px-3 text-right">{{ formatMoney(b.advance_paid) }}</td>
            <td class="py-3 px-3 text-right">{{ formatMoney(b.balance_amount) }}</td>
            <td class="py-3 px-3"><span class="px-2 py-1 rounded-full text-xs bg-gray-100">{{ b.status }}</span></td>
            <td class="py-3 px-3 space-x-2" v-if="auth.can('manage_advance_bookings')">
              <button v-if="b.status === 'ACTIVE'" @click="act(b, 'deliver')" class="text-green-600 text-sm">Deliver</button>
              <button v-if="b.status === 'ACTIVE'" @click="act(b, 'cancel')" class="text-red-500 text-sm">Cancel</button>
              <button v-if="b.status !== 'ACTIVE'" @click="act(b, 'reactivate')" class="text-blue-600 text-sm">Reactivate</button>
            </td>
          </tr>
          <tr v-if="!bookings.length">
            <td colspan="8" class="py-10 text-center text-gray-500">No bookings</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
