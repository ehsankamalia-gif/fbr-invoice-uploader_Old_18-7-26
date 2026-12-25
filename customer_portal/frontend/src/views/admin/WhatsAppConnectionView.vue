<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { useAuthStore } from '../../stores/auth';
import { getWhatsAppStatus, resetWhatsApp, sendWhatsAppTest } from '../../api/communication';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const auth = useAuthStore();
const canManage = computed(() => auth.can('manage_whatsapp'));
const loading = ref(true);
const status = ref({ state: '', label: 'Initializing...', detail: '', qr: '', connected: false });
const phone = ref('');
const message = ref('');
const notice = ref('');
const error = ref('');
const sending = ref(false);
let timer = null;

const qrSrc = computed(() => {
  if (!status.value.qr) return '';
  return status.value.qr.startsWith('data:') ? status.value.qr : `data:image/png;base64,${status.value.qr}`;
});

const statusClass = computed(() => {
  if (status.value.connected) return 'bg-green-50 text-green-800 border-green-200';
  if (status.value.state === 'connecting' || status.value.state === 'creating') return 'bg-amber-50 text-amber-800 border-amber-200';
  return 'bg-red-50 text-red-800 border-red-200';
});

async function refresh() {
  try {
    status.value = await getWhatsAppStatus();
    error.value = status.value.detail || '';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not read WhatsApp status.';
  } finally {
    loading.value = false;
  }
}

async function resetInstance() {
  if (!confirm('This will logout the current WhatsApp instance. You will need to scan the QR code again. Proceed?')) return;
  notice.value = '';
  error.value = '';
  try {
    const data = await resetWhatsApp();
    notice.value = data.detail;
    await refresh();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Reset failed.';
  }
}

async function sendTest() {
  sending.value = true;
  notice.value = '';
  error.value = '';
  try {
    const data = await sendWhatsAppTest({ phone: phone.value, message: message.value });
    notice.value = data.detail;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Failed to send WhatsApp message.';
  } finally {
    sending.value = false;
  }
}

onMounted(() => {
  refresh();
  timer = window.setInterval(refresh, 4000);
});
onUnmounted(() => {
  if (timer) window.clearInterval(timer);
});
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fab fa-whatsapp mr-3"></i>WhatsApp Connection
      </h1>
      <p class="text-gray-600">Check the Evolution API instance, scan the QR code, reset the session, and send a test message, matching the desktop WhatsApp settings tab.</p>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="grid lg:grid-cols-2 gap-6">
      <section class="bg-white rounded-xl p-6 card-shadow">
        <div class="flex items-center justify-between mb-4">
          <h2 class="text-lg font-bold text-gray-800">Status & Test</h2>
          <button v-if="canManage" type="button" class="px-3 py-2 rounded-lg border text-sm" @click="resetInstance">Reset Instance</button>
        </div>
        <div class="px-4 py-3 rounded-lg border mb-4" :class="statusClass">
          Status: {{ status.label }}
        </div>
        <div class="min-h-[280px] flex items-center justify-center border rounded-lg bg-gray-50 p-4">
          <img v-if="qrSrc && !status.connected" :src="qrSrc" alt="WhatsApp QR code" class="w-64 h-64 object-contain" />
          <p v-else-if="status.connected" class="text-green-700 font-semibold">WhatsApp is Ready</p>
          <p v-else class="text-gray-500 text-center">Scan QR Code to Connect</p>
        </div>
      </section>

      <section class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Send Test Message</h2>
        <label class="block text-sm font-semibold text-gray-700 mb-1">Phone Number</label>
        <input v-model="phone" class="w-full border rounded-lg px-3 py-2 mb-4" placeholder="Phone Number (e.g. 923001234567)" :disabled="!canManage" />
        <label class="block text-sm font-semibold text-gray-700 mb-1">Message</label>
        <textarea v-model="message" rows="5" class="w-full border rounded-lg px-3 py-2 mb-4" :disabled="!canManage"></textarea>
        <button v-if="canManage" type="button" class="px-4 py-2 rounded-lg bg-green-600 text-white font-semibold" :disabled="sending || !status.connected" @click="sendTest">
          {{ sending ? 'Sending...' : 'Send Test Message' }}
        </button>
      </section>
    </div>
  </div>
</template>
