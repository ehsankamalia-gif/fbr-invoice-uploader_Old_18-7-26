<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { useAuthStore } from '../../stores/auth';
import { getSmsCampaign, listSmsCampaigns, smsCampaignAction } from '../../api/communication';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';

const auth = useAuthStore();
const canManage = computed(() => auth.can('manage_sms'));
const loading = ref(true);
const campaigns = ref([]);
const selectedId = ref(null);
const details = ref(null);
const error = ref('');
const notice = ref('');
const page = ref(1);
const pageSize = ref(10);
let timer = null;

const paged = computed(() => {
  const start = (page.value - 1) * pageSize.value;
  return campaigns.value.slice(start, start + pageSize.value);
});

async function load(silent = false) {
  if (!silent) loading.value = true;
  error.value = '';
  try {
    const data = await listSmsCampaigns();
    campaigns.value = data.campaigns || [];
    if (selectedId.value && !campaigns.value.some((row) => row.id === selectedId.value)) {
      selectedId.value = null;
      details.value = null;
    }
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load SMS campaigns.';
  } finally {
    loading.value = false;
  }
}

async function viewDetails(id = selectedId.value) {
  if (!id) {
    error.value = 'Please select a campaign to view details.';
    return;
  }
  selectedId.value = id;
  try {
    details.value = await getSmsCampaign(id);
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to load campaign details.';
  }
}

async function runAction(action) {
  if (!selectedId.value) {
    error.value = 'Please select a campaign.';
    return;
  }
  if (action === 'delete' && !confirm('Delete this campaign and all of its message history?')) return;
  if (action === 'retry' && !confirm('Retry all failed messages for this campaign?')) return;
  notice.value = '';
  error.value = '';
  try {
    const data = await smsCampaignAction(selectedId.value, action);
    notice.value = data.detail;
    if (action === 'delete') {
      selectedId.value = null;
      details.value = null;
    } else {
      await viewDetails(selectedId.value);
    }
    await load(true);
  } catch (e) {
    error.value = e.response?.data?.detail || 'Action failed.';
  }
}

onMounted(() => {
  load();
  timer = window.setInterval(() => load(true), 3000);
});
onUnmounted(() => {
  if (timer) window.clearInterval(timer);
});
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-list mr-3"></i>SMS Campaigns
      </h1>
      <p class="text-gray-600">Review previous and active SMS campaigns, open message details, retry failed numbers, or delete a campaign.</p>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="bg-white rounded-xl p-6 card-shadow mb-6">
      <div class="overflow-x-auto">
        <table class="min-w-full text-sm">
          <thead>
            <tr class="text-left text-gray-500 border-b">
              <th class="py-2 pr-3">ID</th>
              <th class="py-2 pr-3">Name</th>
              <th class="py-2 pr-3">Status</th>
              <th class="py-2 pr-3">Sent</th>
              <th class="py-2 pr-3">Failed</th>
              <th class="py-2 pr-3">Total</th>
              <th class="py-2 pr-3">Created</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!paged.length">
              <td colspan="7" class="py-6 text-gray-500">No SMS campaigns yet.</td>
            </tr>
            <tr
              v-for="row in paged"
              :key="row.id"
              class="border-b cursor-pointer"
              :class="selectedId === row.id ? 'bg-blue-50' : ''"
              @click="viewDetails(row.id)"
            >
              <td class="py-2 pr-3">{{ row.id }}</td>
              <td class="py-2 pr-3">{{ row.name }}</td>
              <td class="py-2 pr-3">{{ row.status }}</td>
              <td class="py-2 pr-3">{{ row.sent_count }}</td>
              <td class="py-2 pr-3">{{ row.failed_count }}</td>
              <td class="py-2 pr-3">{{ row.total_recipients }}</td>
              <td class="py-2 pr-3">{{ row.created_at }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <TablePagination
        class="mt-4"
        :page="page"
        :page-size="pageSize"
        :total="campaigns.length"
        @update:page="page = $event"
        @update:page-size="pageSize = $event; page = 1"
      />
      <div class="flex flex-wrap gap-3 mt-4">
        <button type="button" class="px-4 py-2 rounded-lg border" @click="load()">Refresh Campaigns</button>
        <button type="button" class="px-4 py-2 rounded-lg border" @click="viewDetails()">View Details</button>
        <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg border" @click="runAction('retry')">Retry Failed</button>
        <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg border" @click="runAction('pause')">Pause</button>
        <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg bg-red-600 text-white" @click="runAction('delete')">Delete Selected Campaign</button>
      </div>
    </div>

    <div v-if="details" class="bg-white rounded-xl p-6 card-shadow">
      <h2 class="text-lg font-bold text-gray-800 mb-2">{{ details.campaign.name }}</h2>
      <p class="text-sm text-gray-600 mb-4">{{ details.campaign.template }}</p>
      <div class="overflow-x-auto">
        <table class="min-w-full text-sm">
          <thead>
            <tr class="text-left text-gray-500 border-b">
              <th class="py-2 pr-3">Phone</th>
              <th class="py-2 pr-3">Name</th>
              <th class="py-2 pr-3">Status</th>
              <th class="py-2 pr-3">Error</th>
              <th class="py-2 pr-3">Message</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="msg in details.messages" :key="msg.id" class="border-b align-top">
              <td class="py-2 pr-3">{{ msg.phone_number }}</td>
              <td class="py-2 pr-3">{{ msg.recipient_name }}</td>
              <td class="py-2 pr-3">{{ msg.status }}</td>
              <td class="py-2 pr-3">{{ msg.error_message }}</td>
              <td class="py-2 pr-3">{{ msg.message }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>
