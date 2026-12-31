<script setup>
import { onMounted, ref } from 'vue';
import { issueAuthorityLetterRequest, listAuthorityLetterRequests } from '../../api/authorityLetter';
import { fmtDate } from '../../utils/format';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const loading = ref(true);
const saving = ref(false);
const error = ref('');
const message = ref('');
const requests = ref([]);

async function loadAll() {
  const data = await listAuthorityLetterRequests();
  requests.value = data.requests || [];
}

async function markIssued(row) {
  saving.value = true;
  error.value = '';
  message.value = '';
  try {
    await issueAuthorityLetterRequest(row.id);
    message.value = `Marked ${row.chassis_number} as issued.`;
    await loadAll();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not update this request.';
  } finally {
    saving.value = false;
  }
}

onMounted(async () => {
  try {
    await loadAll();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load authority letter requests.';
  } finally {
    loading.value = false;
  }
});
</script>

<template>
  <div class="authority-letter-requests">
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-file-signature mr-3"></i>Authority Letter Requests
      </h1>
      <p class="text-gray-600">Customers on credit can request an authority letter from their portal. New requests show as a notification until you open this page.</p>
    </div>

    <p v-if="message" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg">{{ message }}</p>
    <p v-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>
    <LoadingSpinner v-if="loading" />

    <div v-else class="bg-white rounded-xl p-6 card-shadow">
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead>
            <tr class="border-b border-gray-200">
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Date</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Account</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Engine</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Name</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Father</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Address</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Phone</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Status</th>
              <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Action</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in requests" :key="row.id" class="border-b border-gray-100 hover:bg-gray-50">
              <td class="py-3 px-4 text-sm text-gray-600">{{ fmtDate(row.created_at) }}</td>
              <td class="py-3 px-4 text-sm">{{ row.customer_account_name }}</td>
              <td class="py-3 px-4"><code class="text-primary-600 bg-primary-50 px-2 py-1 rounded">{{ row.chassis_number }}</code></td>
              <td class="py-3 px-4 text-sm">{{ row.engine_number }}</td>
              <td class="py-3 px-4 text-sm font-semibold">{{ row.name }}</td>
              <td class="py-3 px-4 text-sm">{{ row.father_name }}</td>
              <td class="py-3 px-4 text-sm text-gray-700">{{ row.address }}</td>
              <td class="py-3 px-4 text-sm">{{ row.phone || '—' }}</td>
              <td class="py-3 px-4">
                <span
                  class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium"
                  :class="row.status === 'ISSUED' ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800'"
                >{{ row.status === 'ISSUED' ? 'Issued' : 'Pending' }}</span>
              </td>
              <td class="py-3 px-4">
                <div class="flex flex-wrap items-center gap-2">
                  <router-link
                    :to="{ name: 'admin-print-document', query: { chassis: row.chassis_number, al: String(row.id) } }"
                    class="inline-flex items-center px-3 py-2 bg-blue-600 text-white text-sm font-medium rounded-lg hover:bg-blue-700"
                  >Print</router-link>
                  <button
                    v-if="row.status !== 'ISSUED'"
                    type="button"
                    class="inline-flex items-center px-3 py-2 bg-green-600 text-white text-sm font-medium rounded-lg hover:bg-green-700 disabled:opacity-50"
                    :disabled="saving"
                    @click="markIssued(row)"
                  >
                    Mark issued
                  </button>
                  <span v-else class="text-sm text-gray-400">Done</span>
                </div>
              </td>
            </tr>
            <tr v-if="!requests.length">
              <td colspan="10" class="py-10 text-center text-gray-500">No authority letter requests yet.</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
