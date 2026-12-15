<script setup>
import { ref, onMounted } from 'vue';
import { listCapturedData, softDeleteCaptured } from '../../api/parity';
import { useAuthStore } from '../../stores/auth';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const auth = useAuthStore();
const loading = ref(true);
const rows = ref([]);
const search = ref('');

async function load() {
  const data = await listCapturedData(search.value);
  rows.value = data.rows;
}

async function remove(row) {
  if (!confirm(`Remove captured row for ${row.chassis_number || row.name}?`)) return;
  await softDeleteCaptured(row.id);
  rows.value = rows.value.filter((r) => r.id !== row.id);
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
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-camera mr-3"></i>Captured Data</h1>
        <p class="text-gray-600">Browser-captured buyer and vehicle rows from the desktop capture workflow</p>
      </div>
      <div class="flex gap-2">
        <input v-model="search" @keyup.enter="load" type="text" placeholder="Search..."
          class="px-4 py-2 border rounded-lg" />
        <button @click="load" class="px-4 py-2 border rounded-lg bg-white">Reload</button>
      </div>
    </div>
    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow overflow-x-auto">
      <table class="w-full">
        <thead>
          <tr class="border-b">
            <th class="text-left py-3 px-3 text-sm text-gray-600">Name</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">CNIC</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Phone</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Chassis</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Engine</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Model</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Color</th>
            <th class="text-left py-3 px-3 text-sm text-gray-600">Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.id" class="border-b hover:bg-gray-50">
            <td class="py-3 px-3 font-semibold">{{ row.name || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ row.cnic || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ row.cell || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ row.chassis_number || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ row.engine_number || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ row.model || '—' }}</td>
            <td class="py-3 px-3 text-sm">{{ row.color || '—' }}</td>
            <td class="py-3 px-3">
              <button v-if="auth.can('manage_captured_data')" @click="remove(row)" class="text-red-500">
                <i class="fas fa-trash"></i>
              </button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td colspan="8" class="py-10 text-center text-gray-500">No captured rows</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
