<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { useAuthStore } from '../../stores/auth';
import {
  getWhatsAppCampaign,
  listWhatsAppCampaigns,
  previewWhatsAppExcel,
  startWhatsAppCampaign,
  whatsappCampaignAction,
} from '../../api/communication';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import TablePagination from '../../components/ui/TablePagination.vue';

const auth = useAuthStore();
const canManage = computed(() => auth.can('manage_whatsapp'));
const tab = ref('new');
const loading = ref(false);
const name = ref('');
const template = ref('');
const fileName = ref('No file selected');
const token = ref('');
const preview = ref([]);
const campaigns = ref([]);
const selectedId = ref(null);
const details = ref(null);
const notice = ref('');
const error = ref('');
const busy = ref(false);
const page = ref(1);
const pageSize = ref(10);
let timer = null;

const paged = computed(() => {
  const start = (page.value - 1) * pageSize.value;
  return campaigns.value.slice(start, start + pageSize.value);
});
const running = computed(() => campaigns.value.find((row) => row.status === 'RUNNING') || null);

async function onFile(event) {
  const file = event.target.files?.[0];
  error.value = '';
  preview.value = [];
  token.value = '';
  if (!file) return;
  fileName.value = file.name;
  busy.value = true;
  try {
    const form = new FormData();
    form.append('file', file);
    const data = await previewWhatsAppExcel(form);
    token.value = data.token;
    preview.value = data.preview || [];
    if (data.row_count > 100) notice.value = `Loaded ${data.row_count} recipients. Showing first 100 in preview.`;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to load Excel.';
    fileName.value = 'No file selected';
  } finally {
    busy.value = false;
  }
}

async function startCampaign() {
  if (!name.value.trim() || !template.value.trim() || !token.value) {
    error.value = 'Please provide campaign name, template, and Excel file.';
    return;
  }
  if (!confirm(`Create and start WhatsApp campaign "${name.value.trim()}"?`)) return;
  busy.value = true;
  error.value = '';
  notice.value = '';
  try {
    const data = await startWhatsAppCampaign({
      name: name.value.trim(),
      template: template.value.trim(),
      token: token.value,
    });
    notice.value = data.detail;
    name.value = '';
    template.value = '';
    token.value = '';
    preview.value = [];
    fileName.value = 'No file selected';
    tab.value = 'history';
    await loadHistory();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to start campaign.';
  } finally {
    busy.value = false;
  }
}

async function loadHistory(silent = false) {
  if (!silent) loading.value = true;
  try {
    const data = await listWhatsAppCampaigns();
    campaigns.value = data.campaigns || [];
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load WhatsApp campaigns.';
  } finally {
    loading.value = false;
  }
}

async function viewDetails(id) {
  selectedId.value = id;
  try {
    details.value = await getWhatsAppCampaign(id);
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to load campaign details.';
  }
}

async function runAction(id, action) {
  if (action === 'delete' && !confirm('Delete this campaign? Pending messages will be cancelled and the campaign will be hidden from history.')) return;
  if (action === 'retry' && !confirm('Retry all failed messages for this campaign?')) return;
  notice.value = '';
  error.value = '';
  try {
    const data = await whatsappCampaignAction(id, action);
    notice.value = data.detail;
    if (action === 'delete' && selectedId.value === id) {
      selectedId.value = null;
      details.value = null;
    }
    await loadHistory(true);
    if (selectedId.value) await viewDetails(selectedId.value);
  } catch (e) {
    error.value = e.response?.data?.detail || 'Action failed.';
  }
}

onMounted(() => {
  loadHistory();
  timer = window.setInterval(() => {
    if (tab.value === 'history' || running.value) loadHistory(true);
  }, 3000);
});
onUnmounted(() => {
  if (timer) window.clearInterval(timer);
});
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fab fa-whatsapp mr-3"></i>WhatsApp Campaigns
      </h1>
      <p class="text-gray-600">Create a bulk WhatsApp campaign from Excel and manage campaign history, matching the desktop WhatsApp module.</p>
    </div>

    <div class="flex gap-2 mb-6">
      <button type="button" class="px-4 py-2 rounded-lg" :class="tab === 'new' ? 'bg-blue-600 text-white' : 'bg-white border'" @click="tab = 'new'">New Campaign</button>
      <button type="button" class="px-4 py-2 rounded-lg" :class="tab === 'history' ? 'bg-blue-600 text-white' : 'bg-white border'" @click="tab = 'history'; loadHistory()">Campaign History</button>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>

    <div v-if="tab === 'new'" class="grid lg:grid-cols-3 gap-6">
      <section class="bg-white rounded-xl p-6 card-shadow">
        <label class="block text-sm font-semibold text-gray-700 mb-1">Campaign Name</label>
        <input v-model="name" class="w-full border rounded-lg px-3 py-2 mb-4" placeholder="e.g. Eid Mubarak Promotion" :disabled="!canManage" />
        <label class="block text-sm font-semibold text-gray-700 mb-1">Excel Data Source</label>
        <label class="block px-4 py-2 rounded-lg border cursor-pointer text-center mb-2">
          Browse Excel File
          <input type="file" class="hidden" accept=".xlsx,.xls" :disabled="!canManage" @change="onFile" />
        </label>
        <p class="text-xs text-gray-500 mb-4">{{ fileName }}</p>
        <label class="block text-sm font-semibold text-gray-700 mb-1">Message Template</label>
        <textarea v-model="template" rows="6" class="w-full border rounded-lg px-3 py-2 mb-2" placeholder="Dear {name}, thank you for choosing us!" :disabled="!canManage"></textarea>
        <p class="text-xs text-gray-500 mb-4">Tip: Use placeholders like {name}, {phone} matching Excel headers.</p>
        <button v-if="canManage" type="button" class="w-full px-4 py-3 rounded-lg bg-blue-600 text-white font-semibold" :disabled="busy" @click="startCampaign">
          Create & Start Campaign
        </button>
      </section>
      <section class="lg:col-span-2 bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Recipient Preview</h2>
        <div class="overflow-x-auto">
          <table class="min-w-full text-sm">
            <thead>
              <tr class="text-left text-gray-500 border-b">
                <th class="py-2 pr-3">Name</th>
                <th class="py-2 pr-3">Phone</th>
                <th class="py-2 pr-3">Status</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!preview.length">
                <td colspan="3" class="py-6 text-gray-500">Upload an Excel file to preview recipients.</td>
              </tr>
              <tr v-for="(row, index) in preview" :key="index" class="border-b">
                <td class="py-2 pr-3">{{ row.name }}</td>
                <td class="py-2 pr-3">{{ row.phone }}</td>
                <td class="py-2 pr-3">{{ row.status }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="running" class="mt-4 p-4 rounded-lg bg-blue-50">
          <p class="font-semibold text-blue-800">Campaign Running...</p>
          <p class="text-sm text-blue-700">Sent: {{ running.sent_count }} | Failed: {{ running.failed_count }} | Total: {{ running.total_recipients }}</p>
        </div>
      </section>
    </div>

    <div v-else>
      <LoadingSpinner v-if="loading" />
      <div v-else class="bg-white rounded-xl p-6 card-shadow mb-6">
        <div class="overflow-x-auto">
          <table class="min-w-full text-sm">
            <thead>
              <tr class="text-left text-gray-500 border-b">
                <th class="py-2 pr-3">ID</th>
                <th class="py-2 pr-3">Date</th>
                <th class="py-2 pr-3">Campaign Name</th>
                <th class="py-2 pr-3">Total</th>
                <th class="py-2 pr-3">Sent</th>
                <th class="py-2 pr-3">Failed</th>
                <th class="py-2 pr-3">Status</th>
                <th class="py-2 pr-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!paged.length">
                <td colspan="8" class="py-6 text-gray-500">No WhatsApp campaigns yet.</td>
              </tr>
              <tr v-for="row in paged" :key="row.id" class="border-b">
                <td class="py-2 pr-3">{{ row.id }}</td>
                <td class="py-2 pr-3">{{ row.created_at }}</td>
                <td class="py-2 pr-3">{{ row.name }}</td>
                <td class="py-2 pr-3">{{ row.total_recipients }}</td>
                <td class="py-2 pr-3">{{ row.sent_count }}</td>
                <td class="py-2 pr-3">{{ row.failed_count }}</td>
                <td class="py-2 pr-3">{{ row.status }}</td>
                <td class="py-2 pr-3">
                  <div class="flex flex-wrap gap-2">
                    <button type="button" class="text-blue-600" @click="viewDetails(row.id)">Details</button>
                    <button v-if="canManage && ['PENDING', 'PAUSED', 'CANCELLED', 'FAILED'].includes(row.status)" type="button" class="text-blue-600" @click="runAction(row.id, 'start')">Start</button>
                    <button v-if="canManage && row.status === 'RUNNING'" type="button" class="text-amber-600" @click="runAction(row.id, 'pause')">Pause</button>
                    <button v-if="canManage && ['COMPLETED', 'CANCELLED', 'FAILED'].includes(row.status)" type="button" class="text-blue-600" @click="runAction(row.id, 'retry')">Retry</button>
                    <button v-if="canManage" type="button" class="text-red-600" @click="runAction(row.id, 'delete')">Delete</button>
                  </div>
                </td>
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
        <button type="button" class="mt-4 px-4 py-2 rounded-lg border" @click="loadHistory()">Refresh History</button>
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
              </tr>
            </thead>
            <tbody>
              <tr v-for="msg in details.messages" :key="msg.id" class="border-b">
                <td class="py-2 pr-3">{{ msg.phone_number }}</td>
                <td class="py-2 pr-3">{{ msg.recipient_name }}</td>
                <td class="py-2 pr-3">{{ msg.status }}</td>
                <td class="py-2 pr-3">{{ msg.error_message }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>
