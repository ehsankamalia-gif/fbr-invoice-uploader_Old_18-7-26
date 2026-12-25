<script setup>
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { downloadSmsTemplate, previewBulkSms, startBulkSms } from '../../api/communication';

const router = useRouter();
const fileName = ref('');
const token = ref('');
const sheets = ref([]);
const sheet = ref('');
const fileInfo = ref('No file selected.');
const validation = ref('Validation summary will appear here.');
const validationOk = ref(false);
const template = ref('');
const campaignName = ref('');
const busy = ref(false);
const error = ref('');
const notice = ref('');
const preview = ref([]);
const placeholders = ref([]);

const canStart = computed(() => validationOk.value && !!token.value && !!template.value.trim() && !!campaignName.value.trim());

async function onFile(event) {
  const file = event.target.files?.[0];
  error.value = '';
  notice.value = '';
  validationOk.value = false;
  preview.value = [];
  if (!file) return;
  fileName.value = file.name;
  busy.value = true;
  validation.value = 'Processing...';
  try {
    const form = new FormData();
    form.append('file', file);
    const data = await previewBulkSms(form);
    applyPreview(data);
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not read the Excel file.';
    validation.value = error.value;
  } finally {
    busy.value = false;
  }
}

async function onSheetChange() {
  if (!token.value || !sheet.value) return;
  busy.value = true;
  try {
    const form = new FormData();
    form.append('token', token.value);
    form.append('sheet', sheet.value);
    applyPreview(await previewBulkSms(form));
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not read the selected sheet.';
    validationOk.value = false;
  } finally {
    busy.value = false;
  }
}

function applyPreview(data) {
  token.value = data.token;
  sheets.value = data.sheets || [];
  sheet.value = data.sheet || '';
  placeholders.value = data.placeholders || [];
  preview.value = data.preview || [];
  fileInfo.value = `File: ${data.filename} | Sheet: ${data.sheet} | Rows: ${data.row_count}`;
  if (!data.success) {
    validationOk.value = false;
    validation.value = data.error || 'Excel validation failed.';
    return;
  }
  validationOk.value = data.valid_count > 0;
  validation.value = `Ready: ${data.valid_count} valid recipients found (${data.invalid_count} skipped)`;
}

async function downloadTemplate() {
  error.value = '';
  try {
    const blob = await downloadSmsTemplate();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'sms_template.xlsx';
    link.click();
    URL.revokeObjectURL(url);
  } catch (e) {
    error.value = 'Could not download the SMS template.';
  }
}

async function startCampaign() {
  if (!canStart.value) return;
  if (!confirm(`Create and start SMS campaign "${campaignName.value.trim()}"?`)) return;
  busy.value = true;
  error.value = '';
  notice.value = '';
  try {
    const data = await startBulkSms({
      name: campaignName.value.trim(),
      template: template.value.trim(),
      token: token.value,
      sheet: sheet.value,
    });
    notice.value = data.detail;
    router.push({ name: 'admin-sms-campaigns' });
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to start campaign.';
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-paper-plane mr-3"></i>Bulk SMS
      </h1>
      <p class="text-gray-600">Upload an Excel file, map the message template, then create and start the campaign. This matches the desktop Bulk SMS tab.</p>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>

    <section class="bg-white rounded-xl p-6 card-shadow mb-6">
      <h2 class="text-lg font-bold text-gray-800 mb-4">Step 1: Upload Excel File</h2>
      <div class="flex flex-col md:flex-row gap-3 mb-4">
        <input class="flex-1 border rounded-lg px-3 py-2 bg-gray-50" :value="fileName" readonly placeholder="Select .xlsx or .xlsm file..." />
        <label class="px-4 py-2 rounded-lg bg-slate-700 text-white cursor-pointer text-center">
          Browse File
          <input type="file" class="hidden" accept=".xlsx,.xls,.xlsm" @change="onFile" />
        </label>
        <button type="button" class="px-4 py-2 rounded-lg border" @click="downloadTemplate">Download Template</button>
      </div>
      <div class="max-w-sm mb-3">
        <label class="block text-sm font-semibold text-gray-700 mb-1">Select Sheet</label>
        <select v-model="sheet" class="w-full border rounded-lg px-3 py-2" :disabled="!sheets.length" @change="onSheetChange">
          <option v-if="!sheets.length" value="">Select Excel file first</option>
          <option v-for="name in sheets" :key="name" :value="name">{{ name }}</option>
        </select>
      </div>
      <p class="text-sm text-gray-500">{{ fileInfo }}</p>
    </section>

    <section class="bg-white rounded-xl p-6 card-shadow mb-6">
      <h2 class="text-lg font-bold text-gray-800 mb-4">Step 2: Message Template</h2>
      <textarea v-model="template" rows="4" dir="rtl" class="w-full border rounded-lg px-3 py-2" placeholder="Enter template... (Placeholders: {name}, {reg_no})"></textarea>
      <p class="text-xs text-gray-500 mt-2">Available Placeholders: {name}, {reg_no}, {phone} or any {Column Name} from Excel</p>
      <p v-if="placeholders.length" class="text-xs text-gray-500 mt-1">Detected columns: {{ placeholders.map((name) => '{' + name + '}').join(', ') }}</p>
    </section>

    <section class="bg-white rounded-xl p-6 card-shadow">
      <h2 class="text-lg font-bold text-gray-800 mb-4">Step 3: Validate & Start</h2>
      <p class="font-semibold mb-4" :class="validationOk ? 'text-green-700' : 'text-gray-800'">{{ validation }}</p>
      <div class="grid md:grid-cols-2 gap-4 mb-4">
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">Campaign Name</label>
          <input v-model="campaignName" class="w-full border rounded-lg px-3 py-2" placeholder="e.g. March service reminder" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">Select Channel</label>
          <select class="w-full border rounded-lg px-3 py-2" disabled>
            <option>SMS</option>
          </select>
        </div>
      </div>
      <div v-if="preview.length" class="overflow-x-auto mb-4">
        <table class="min-w-full text-sm">
          <thead>
            <tr class="text-left text-gray-500">
              <th v-for="col in placeholders" :key="col" class="py-2 pr-4">{{ col }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in preview.slice(0, 10)" :key="index" class="border-t">
              <td v-for="col in placeholders" :key="col" class="py-2 pr-4">{{ row[col] }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <button type="button" class="w-full px-4 py-3 rounded-lg bg-blue-600 text-white font-semibold disabled:opacity-50" :disabled="!canStart || busy" @click="startCampaign">
        Create Campaign & Start Sending
      </button>
    </section>
  </div>
</template>
