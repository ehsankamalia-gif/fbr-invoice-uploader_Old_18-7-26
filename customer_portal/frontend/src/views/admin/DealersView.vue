<script setup>
import { ref, onMounted } from 'vue';
import { listDealers } from '../../api/parity';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const loading = ref(true);
const dealers = ref([]);
const search = ref('');
let debounce = null;

async function load() {
  const data = await listDealers(search.value);
  dealers.value = data.dealers;
}

function onSearch() {
  clearTimeout(debounce);
  debounce = setTimeout(load, 250);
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
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-handshake mr-3"></i>Dealer Directory</h1>
        <p class="text-gray-600">Dealers from the shared customer directory</p>
      </div>
      <input v-model="search" @input="onSearch" type="text" placeholder="Search dealer..."
        class="px-4 py-2 border border-gray-300 rounded-lg" />
    </div>
    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow overflow-x-auto">
      <table class="w-full">
        <thead>
          <tr class="border-b">
            <th class="text-left py-3 px-3 text-sm text-gray-600">Business</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Contact</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">CNIC</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Phone</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">NTN</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Address</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="d in dealers" :key="d.id" class="border-b hover:bg-gray-50">
            <td class="py-3 px-3 font-semibold">{{ d.business_name || d.name }}</td>
            <td class="py-3 px-3">{{ d.contact_name }}</td>
            <td class="py-3 px-3 text-sm">{{ d.cnic }}</td>
            <td class="py-3 px-3 text-sm">{{ d.phone || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ d.ntn || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ d.address || '—' }}</td>
          </tr>
          <tr v-if="!dealers.length">
            <td colspan="6" class="py-10 text-center text-gray-500">No dealers found</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
