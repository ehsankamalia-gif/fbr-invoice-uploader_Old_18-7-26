<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { useAuthStore } from '../../stores/auth';
import { getSmsConfig, saveSmsConfig, sendTestSms, testSmsConnection } from '../../api/communication';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const auth = useAuthStore();
const canManage = computed(() => auth.can('manage_sms'));
const loading = ref(true);
const saving = ref(false);
const testing = ref(false);
const sending = ref(false);
const showCloudPassword = ref(false);
const notice = ref('');
const error = ref('');
const testPhone = ref('');

const form = reactive({
  is_enabled: false,
  gateway_type: 'WIFI',
  gateway_ip: '',
  gateway_port: '8080',
  gateway_username: '',
  gateway_password: '',
  use_https: false,
  api_url: '',
  cloud_username: '',
  cloud_password: '',
  api_key: '',
  delay_seconds: 5,
  owner_phone_number: '',
  invoice_template: '',
  booking_template: '',
  spare_ledger_credit_template: '',
  spare_ledger_debit_template: '',
  credit_sale_template: '',
  credit_payment_template: '',
  finance_sale_template: '',
  finance_installment_template: '',
  invoice_sms_enabled: true,
  booking_sms_enabled: true,
  spare_credit_sms_enabled: true,
  spare_debit_sms_enabled: true,
  credit_sale_payment_sms_enabled: true,
  finance_sale_installment_sms_enabled: true,
});

function applyConfig(data) {
  Object.keys(form).forEach((key) => {
    if (data[key] !== undefined && data[key] !== null) form[key] = data[key];
  });
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    applyConfig(await getSmsConfig());
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load SMS configuration.';
  } finally {
    loading.value = false;
  }
}

async function save() {
  if (!canManage.value) return;
  saving.value = true;
  notice.value = '';
  error.value = '';
  try {
    applyConfig(await saveSmsConfig({ ...form }));
    notice.value = 'SMS Gateway configuration updated successfully.';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to save SMS configuration.';
  } finally {
    saving.value = false;
  }
}

async function testConnection() {
  testing.value = true;
  notice.value = '';
  error.value = '';
  try {
    const data = await testSmsConnection({ ...form });
    notice.value = data.detail;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Connection test failed.';
  } finally {
    testing.value = false;
  }
}

async function sendTest() {
  sending.value = true;
  notice.value = '';
  error.value = '';
  try {
    const data = await sendTestSms({ ...form, phone: testPhone.value });
    notice.value = data.detail;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to send test SMS.';
  } finally {
    sending.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-sms mr-3"></i>SMS Configuration
      </h1>
      <p class="text-gray-600">Same gateway, templates, and enable switches as the desktop SMS Configuration tab. These settings are shared with the desktop app.</p>
    </div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="space-y-6">
      <div v-if="notice" class="px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm whitespace-pre-line">{{ notice }}</div>
      <div v-if="error" class="px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm whitespace-pre-line">{{ error }}</div>

      <section class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">SMS Gateway Configuration</h2>
        <label class="flex items-center gap-2 font-semibold text-gray-800 mb-4">
          <input v-model="form.is_enabled" type="checkbox" :disabled="!canManage" />
          Enable SMS Module
        </label>
        <div class="mb-4 max-w-xs">
          <label class="block text-sm font-semibold text-gray-700 mb-1">Gateway Type</label>
          <select v-model="form.gateway_type" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage">
            <option value="WIFI">WIFI</option>
            <option value="CLOUD">CLOUD</option>
          </select>
        </div>

        <div v-if="form.gateway_type === 'WIFI'" class="grid md:grid-cols-2 gap-4">
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Phone IP Address</label>
            <input v-model="form.gateway_ip" class="w-full border rounded-lg px-3 py-2" placeholder="e.g. 192.168.1.10" :disabled="!canManage" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Gateway Port</label>
            <input v-model="form.gateway_port" class="w-full border rounded-lg px-3 py-2" placeholder="e.g. 8080" :disabled="!canManage" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Gateway Username</label>
            <input v-model="form.gateway_username" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Gateway Password</label>
            <input v-model="form.gateway_password" type="password" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
          </div>
          <label class="flex items-center gap-2 md:col-span-2">
            <input v-model="form.use_https" type="checkbox" :disabled="!canManage" />
            Use HTTPS (for public IP/Secured Gateways)
          </label>
        </div>

        <div v-else class="grid md:grid-cols-2 gap-4">
          <div class="md:col-span-2">
            <label class="block text-sm font-semibold text-gray-700 mb-1">Cloud API URL</label>
            <input v-model="form.api_url" class="w-full border rounded-lg px-3 py-2" placeholder="https://api.yourgateway.com/v1/send" :disabled="!canManage" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Cloud Username</label>
            <input v-model="form.cloud_username" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Cloud Password</label>
            <div class="flex gap-2">
              <input v-model="form.cloud_password" :type="showCloudPassword ? 'text' : 'password'" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
              <button type="button" class="px-3 border rounded-lg" @click="showCloudPassword = !showCloudPassword">{{ showCloudPassword ? 'Hide' : 'Show' }}</button>
            </div>
          </div>
          <div class="md:col-span-2">
            <label class="block text-sm font-semibold text-gray-700 mb-1">API Key / Bearer Token</label>
            <input v-model="form.api_key" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
          </div>
        </div>

        <div class="mt-4 max-w-xs">
          <label class="block text-sm font-semibold text-gray-700 mb-1">Bulk Delay (Seconds)</label>
          <input v-model.number="form.delay_seconds" type="number" min="1" max="120" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage" />
        </div>
        <button v-if="canManage" type="button" class="mt-4 px-4 py-2 rounded-lg bg-slate-700 text-white" :disabled="testing" @click="testConnection">
          {{ testing ? 'Testing...' : 'Test Connection' }}
        </button>
      </section>

      <section class="bg-white rounded-xl p-6 card-shadow space-y-5">
        <h2 class="text-lg font-bold text-gray-800">SMS Templates</h2>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">Owner Phone (Spare Ledger Alerts)</label>
          <input v-model="form.owner_phone_number" class="w-full border rounded-lg px-3 py-2" placeholder="03XXXXXXXXX" :disabled="!canManage" />
        </div>

        <div>
          <div class="flex items-center justify-between mb-2">
            <label class="font-semibold text-gray-800">INVOICE MESSAGE TEMPLATE</label>
            <label class="text-sm font-semibold text-teal-700"><input v-model="form.invoice_sms_enabled" type="checkbox" :disabled="!canManage" /> Enable Invoice SMS</label>
          </div>
          <textarea v-model="form.invoice_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mt-1">Placeholders: {customer}, {invoice_no}, {amount}, {fbr_id}</p>
        </div>

        <div>
          <div class="flex items-center justify-between mb-2">
            <label class="font-semibold text-gray-800">BOOKING MESSAGE TEMPLATE</label>
            <label class="text-sm font-semibold text-teal-700"><input v-model="form.booking_sms_enabled" type="checkbox" :disabled="!canManage" /> Enable Booking SMS</label>
          </div>
          <textarea v-model="form.booking_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mt-1">Placeholders: {customer}, {model}, {color}, {booking_no}, {paid}, {balance}</p>
        </div>

        <div>
          <div class="flex items-center justify-between mb-2">
            <label class="font-semibold text-gray-800">SPARE LEDGER CREDIT MESSAGE TEMPLATE</label>
            <label class="text-sm font-semibold text-teal-700"><input v-model="form.spare_credit_sms_enabled" type="checkbox" :disabled="!canManage" /> Enable Spare Ledger Credit SMS</label>
          </div>
          <textarea v-model="form.spare_ledger_credit_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mt-1">Placeholders: {amount}, {source}, {reference}, {description}, {balance}</p>
        </div>

        <div>
          <div class="flex items-center justify-between mb-2">
            <label class="font-semibold text-gray-800">SPARE LEDGER DEBIT/ORDER MESSAGE TEMPLATE</label>
            <label class="text-sm font-semibold text-teal-700"><input v-model="form.spare_debit_sms_enabled" type="checkbox" :disabled="!canManage" /> Enable Spare Ledger Debit/Order SMS</label>
          </div>
          <textarea v-model="form.spare_ledger_debit_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mt-1">Placeholders: {amount}, {source}, {reference}, {description}, {balance}</p>
        </div>

        <div>
          <div class="flex items-center justify-between mb-2">
            <label class="font-semibold text-gray-800">CREDIT LEDGER MESSAGE TEMPLATES (Sale + Installment)</label>
            <label class="text-sm font-semibold text-teal-700"><input v-model="form.credit_sale_payment_sms_enabled" type="checkbox" :disabled="!canManage" /> Enable Credit Sale/Payment SMS</label>
          </div>
          <label class="block text-sm text-gray-700 mb-1">Credit Sale SMS Template</label>
          <textarea v-model="form.credit_sale_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2 mb-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mb-3">Placeholders: {customer}, {model}, {chassis}, {credit_price}, {advance}, {balance}</p>
          <label class="block text-sm text-gray-700 mb-1">Credit Installment Received SMS Template</label>
          <textarea v-model="form.credit_payment_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mt-1">Placeholders: {customer}, {amount}, {penalty}, {discount}, {balance}</p>
        </div>

        <div>
          <div class="flex items-center justify-between mb-2">
            <label class="font-semibold text-gray-800">FINANCE LEDGER MESSAGE TEMPLATES (Account + Installment)</label>
            <label class="text-sm font-semibold text-teal-700"><input v-model="form.finance_sale_installment_sms_enabled" type="checkbox" :disabled="!canManage" /> Enable Finance Sale/Installment SMS</label>
          </div>
          <label class="block text-sm text-gray-700 mb-1">Finance Sale SMS Template</label>
          <textarea v-model="form.finance_sale_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2 mb-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mb-3">Placeholders: {customer}, {sale_id}, {model}, {chassis}, {credit_price}, {down}, {balance}</p>
          <label class="block text-sm text-gray-700 mb-1">Finance Installment Received SMS Template</label>
          <textarea v-model="form.finance_installment_template" rows="3" dir="rtl" class="w-full border rounded-lg px-3 py-2" :disabled="!canManage"></textarea>
          <p class="text-xs text-gray-500 mt-1">Placeholders: {customer}, {amount}, {sale_id}, {balance}</p>
        </div>
      </section>

      <section class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Test SMS</h2>
        <div class="flex flex-col md:flex-row gap-3">
          <input v-model="testPhone" class="flex-1 border rounded-lg px-3 py-2" placeholder="Enter Phone Number (e.g. 03001234567)" :disabled="!canManage" />
          <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg bg-green-600 text-white font-semibold" :disabled="sending" @click="sendTest">
            {{ sending ? 'Sending...' : 'Send Test SMS' }}
          </button>
        </div>
      </section>

      <button v-if="canManage" type="button" class="w-full md:w-auto px-6 py-3 rounded-lg bg-blue-600 text-white font-semibold" :disabled="saving" @click="save">
        {{ saving ? 'Saving...' : 'Save SMS Configuration' }}
      </button>
    </div>
  </div>
</template>
