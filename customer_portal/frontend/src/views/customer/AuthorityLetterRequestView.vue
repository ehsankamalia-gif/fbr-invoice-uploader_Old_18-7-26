<script setup>
import { computed, onMounted, ref, watch } from 'vue';
import { createAuthorityLetterRequest, getAuthorityLetterRequests } from '../../api/customer';
import { formatPhoneValue, phoneError } from '../../utils/format';
import { personNameRule } from '../../utils/invoiceValidation';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const selected = ref(null);
const loading = ref(true);
const saving = ref(false);
const error = ref('');
const message = ref('');
const bikes = ref([]);
const requests = ref([]);
const requestedChassis = ref([]);
const fieldErrors = ref({});
const form = ref({
  chassis_number: '',
  engine_number: '',
  name: '',
  father_name: '',
  address: '',
  phone: '',
});

function toUppercasePreserving(raw) {
  return Array.from(raw || '').map((ch) => (/[A-Za-z]/.test(ch) ? ch.toUpperCase() : ch)).join('');
}
function formatNameValue(raw) {
  return toUppercasePreserving((raw || '').replace(/[^A-Za-z ]/g, ''));
}
function formatAddressValue(raw) {
  return toUppercasePreserving(raw || '');
}
function onNameInput(event) {
  form.value.name = formatNameValue(event.target.value);
  fieldErrors.value = { ...fieldErrors.value, name: '' };
}
function onFatherInput(event) {
  form.value.father_name = formatNameValue(event.target.value);
  fieldErrors.value = { ...fieldErrors.value, father_name: '' };
}
function onAddressInput(event) {
  form.value.address = formatAddressValue(event.target.value);
  fieldErrors.value = { ...fieldErrors.value, address: '' };
}
function onPhoneInput(event) {
  form.value.phone = formatPhoneValue(event.target.value);
  fieldErrors.value = { ...fieldErrors.value, phone: '' };
}
function validateApplicant() {
  const next = {};
  const nameMessage = personNameRule('Name', form.value.name);
  const fatherMessage = personNameRule('Father name', form.value.father_name);
  if (nameMessage) next.name = nameMessage;
  if (fatherMessage) next.father_name = fatherMessage;
  if (!(form.value.address || '').trim()) next.address = 'Address is required.';
  const phoneMessage = phoneError(form.value.phone);
  if (phoneMessage) next.phone = phoneMessage;
  fieldErrors.value = next;
  return !Object.keys(next).length;
}

function fmtDate(d) {
  if (!d) return '—';
  return new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

function chassisKey(value) {
  return (value || '').trim().toUpperCase();
}

const requestedSet = computed(() => new Set(
  (requestedChassis.value || []).map(chassisKey).filter(Boolean),
));

const selectedAlreadyRequested = computed(() => requestedSet.value.has(chassisKey(form.value.chassis_number)));

const selectedBike = computed(() => {
  const key = chassisKey(form.value.chassis_number);
  return bikes.value.find((b) => chassisKey(b.chassis) === key) || null;
});

watch(selectedBike, (bike) => {
  if (bike && bike.engine) form.value.engine_number = bike.engine;
});

async function loadAll() {
  const data = await getAuthorityLetterRequests();
  bikes.value = data.bikes || [];
  requests.value = data.requests || [];
  requestedChassis.value = data.requested_chassis || (data.requests || []).map((row) => row.chassis_number);
  if (!form.value.chassis_number && bikes.value.length === 1) {
    form.value.chassis_number = bikes.value[0].chassis || '';
    form.value.engine_number = bikes.value[0].engine || '';
  }
}

async function submit() {
  error.value = '';
  message.value = '';
  form.value.name = formatNameValue(form.value.name);
  form.value.father_name = formatNameValue(form.value.father_name);
  form.value.address = formatAddressValue(form.value.address);
  form.value.phone = formatPhoneValue(form.value.phone);
  if (!validateApplicant()) return;
  if (selectedAlreadyRequested.value) {
    error.value = `A request for ${chassisKey(form.value.chassis_number)} has already been sent. The same chassis cannot be requested again.`;
    return;
  }
  saving.value = true;
  try {
    const data = await createAuthorityLetterRequest({ ...form.value });
    message.value = data.message || 'Request sent.';
    requests.value = data.requests || [];
    requestedChassis.value = data.requested_chassis || requestedChassis.value;
    form.value.name = '';
    form.value.father_name = '';
    form.value.address = '';
    form.value.phone = '';
    fieldErrors.value = {};
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not send this request.';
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
  <div class="customer-authority-letter">
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-file-signature mr-3"></i>Authority Letter
      </h1>
      <p class="text-gray-600">Request an authority letter for a motorcycle you bought on credit. The office is notified as soon as you send it.</p>
    </div>

    <p v-if="message" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg">{{ message }}</p>
    <p v-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>
    <LoadingSpinner v-if="loading" />

    <template v-else>
      <p v-if="!bikes.length" class="mb-6 p-4 bg-yellow-50 text-yellow-800 rounded-lg">
        Authority letters can be requested only for motorcycles on your credit account.
      </p>

      <form v-else class="bg-white rounded-xl p-6 card-shadow mb-8" @submit.prevent="submit">
        <p v-if="selectedAlreadyRequested" class="mb-5 p-4 bg-yellow-50 text-yellow-800 rounded-lg">
          A request for {{ form.chassis_number }} has already been sent. The same chassis cannot be requested again.
        </p>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-5">
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Chassis number</label>
            <select v-model="form.chassis_number" required class="w-full px-4 py-3 border border-gray-300 rounded-lg">
              <option value="">Select chassis</option>
              <option
                v-for="bike in bikes"
                :key="bike.chassis"
                :value="bike.chassis"
                :disabled="requestedSet.has(chassisKey(bike.chassis))"
              >
                {{ bike.chassis }} {{ bike.model ? `· ${bike.model}` : '' }}{{ requestedSet.has(chassisKey(bike.chassis)) ? ' · already requested' : '' }}
              </option>
            </select>
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Engine number</label>
            <input v-model="form.engine_number" type="text" required class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Name</label>
            <input
              :value="form.name"
              type="text"
              required
              maxlength="150"
              autocomplete="off"
              placeholder="E.G. MUHAMMAD ALI"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase"
              @input="onNameInput"
            />
            <p v-if="fieldErrors.name" class="mt-1 text-sm text-red-600">{{ fieldErrors.name }}</p>
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Father name</label>
            <input
              :value="form.father_name"
              type="text"
              required
              maxlength="150"
              autocomplete="off"
              placeholder="E.G. AHMED KHAN"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase"
              @input="onFatherInput"
            />
            <p v-if="fieldErrors.father_name" class="mt-1 text-sm text-red-600">{{ fieldErrors.father_name }}</p>
          </div>
          <div class="md:col-span-2">
            <label class="block text-sm font-semibold text-gray-700 mb-2">Address</label>
            <textarea
              :value="form.address"
              rows="2"
              required
              maxlength="255"
              placeholder="E.G. LARY ADA RAJANA ROAD KAMALIA"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase"
              @input="onAddressInput"
            ></textarea>
            <p v-if="fieldErrors.address" class="mt-1 text-sm text-red-600">{{ fieldErrors.address }}</p>
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Phone number <span class="font-normal text-gray-500">(optional)</span></label>
            <input
              :value="form.phone"
              type="text"
              inputmode="numeric"
              maxlength="11"
              autocomplete="off"
              placeholder="03XXXXXXXXX"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg"
              @input="onPhoneInput"
            />
            <p v-if="fieldErrors.phone" class="mt-1 text-sm text-red-600">{{ fieldErrors.phone }}</p>
          </div>
        </div>
        <button
          type="submit"
          class="mt-6 px-6 py-3 bg-blue-600 text-white font-semibold rounded-lg hover:bg-blue-700 disabled:opacity-50"
          :disabled="saving || selectedAlreadyRequested"
        >
          <i class="fas fa-paper-plane mr-2"></i>{{ saving ? 'Sending…' : 'Send request' }}
        </button>
      </form>

      <div class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-semibold text-gray-800 mb-1">Your requests</h2>
        <p class="text-sm text-gray-500 mb-4">Click a request to see the details you sent.</p>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Date</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Engine</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Name</th>
                <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Status</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="row in requests"
                :key="row.id"
                class="border-b border-gray-100 hover:bg-blue-50 cursor-pointer"
                @click="selected = row"
              >
                <td class="py-3 px-4 text-sm text-gray-600">{{ fmtDate(row.created_at) }}</td>
                <td class="py-3 px-4"><code class="bg-gray-100 px-2 py-1 rounded">{{ row.chassis_number }}</code></td>
                <td class="py-3 px-4 text-sm">{{ row.engine_number }}</td>
                <td class="py-3 px-4 text-sm">{{ row.name }}</td>
                <td class="py-3 px-4">
                  <span
                    class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium"
                    :class="row.status === 'ISSUED' ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800'"
                  >{{ row.status === 'ISSUED' ? 'Issued' : 'Pending' }}</span>
                </td>
              </tr>
              <tr v-if="!requests.length">
                <td colspan="5" class="py-10 text-center text-gray-500">No authority letter requests yet.</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>

    <div
      v-if="selected"
      class="al-detail-overlay"
      @click.self="selected = null"
    >
      <div class="al-detail-card" role="dialog" aria-modal="true" aria-labelledby="al-detail-title">
        <header class="al-detail-head">
          <div class="al-detail-icon"><i class="fas fa-file-signature"></i></div>
          <div class="al-detail-titles">
            <h3 id="al-detail-title">Request details</h3>
            <p>Sent {{ fmtDate(selected.created_at) }}</p>
          </div>
          <span class="al-detail-badge" :class="selected.status === 'ISSUED' ? 'is-issued' : 'is-pending'">
            {{ selected.status === 'ISSUED' ? 'Issued' : 'Pending' }}
          </span>
          <button type="button" class="al-detail-x" aria-label="Close" @click="selected = null">
            <i class="fas fa-times"></i>
          </button>
        </header>
        <div class="al-detail-body">
          <p class="al-detail-section">Motorcycle</p>
          <div class="al-detail-grid">
            <div class="al-detail-field">
              <span>Chassis number</span>
              <strong class="mono">{{ selected.chassis_number || '—' }}</strong>
            </div>
            <div class="al-detail-field">
              <span>Engine number</span>
              <strong class="mono">{{ selected.engine_number || '—' }}</strong>
            </div>
          </div>
          <p class="al-detail-section">Applicant</p>
          <div class="al-detail-grid">
            <div class="al-detail-field">
              <span>Name</span>
              <strong>{{ selected.name || '—' }}</strong>
            </div>
            <div class="al-detail-field">
              <span>Father name</span>
              <strong>{{ selected.father_name || '—' }}</strong>
            </div>
            <div class="al-detail-field wide">
              <span>Address</span>
              <strong>{{ selected.address || '—' }}</strong>
            </div>
            <div class="al-detail-field">
              <span>Phone</span>
              <strong>{{ selected.phone || '—' }}</strong>
            </div>
            <div v-if="selected.status === 'ISSUED' && selected.issued_at" class="al-detail-field">
              <span>Issued on</span>
              <strong>{{ fmtDate(selected.issued_at) }}</strong>
            </div>
          </div>
        </div>
        <footer class="al-detail-foot">
          <button type="button" class="al-detail-close" @click="selected = null">Close</button>
        </footer>
      </div>
    </div>
  </div>
</template>

<style scoped>
.al-detail-overlay {
  position: fixed;
  inset: 0;
  z-index: 10050;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.25rem;
  background: rgba(15, 23, 42, 0.52);
  backdrop-filter: blur(6px);
}
.al-detail-card {
  width: min(32rem, 100%);
  max-height: 90vh;
  overflow: auto;
  flex: 0 0 auto;
  margin: 0 auto;
  background: #fff;
  border-radius: 18px;
  box-shadow: 0 28px 60px -18px rgba(15, 23, 42, 0.5), 0 0 0 1px rgba(15, 23, 42, 0.06);
}
.al-detail-head {
  display: flex;
  align-items: center;
  gap: 0.85rem;
  padding: 1.1rem 1.25rem;
  background: linear-gradient(135deg, #1e3a8a 0%, #1d4ed8 100%);
  color: #fff;
}
.al-detail-icon {
  width: 2.55rem;
  height: 2.55rem;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.16);
  font-size: 1.05rem;
}
.al-detail-titles { min-width: 0; flex: 1; }
.al-detail-titles h3 { margin: 0; font-size: 1.08rem; font-weight: 800; }
.al-detail-titles p { margin: 0.18rem 0 0; font-size: 0.8rem; color: rgba(255, 255, 255, 0.82); }
.al-detail-badge {
  flex-shrink: 0;
  padding: 0.28rem 0.7rem;
  border-radius: 999px;
  font-size: 0.68rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.al-detail-badge.is-pending { background: #fef3c7; color: #92400e; }
.al-detail-badge.is-issued { background: #dcfce7; color: #166534; }
.al-detail-x {
  width: 2rem;
  height: 2rem;
  flex-shrink: 0;
  border: 0;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.14);
  color: #fff;
  cursor: pointer;
}
.al-detail-body { padding: 1.15rem 1.25rem 0.35rem; }
.al-detail-section {
  margin: 0 0 0.55rem;
  font-size: 0.7rem;
  font-weight: 800;
  letter-spacing: 0.1em;
  text-transform: uppercase;
  color: #1d4ed8;
}
.al-detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.65rem;
  margin: 0 0 1.1rem;
}
.al-detail-field {
  padding: 0.75rem 0.85rem;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
}
.al-detail-field.wide { grid-column: 1 / -1; }
.al-detail-field span {
  display: block;
  font-size: 0.68rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #64748b;
}
.al-detail-field strong {
  display: block;
  margin-top: 0.28rem;
  font-size: 0.95rem;
  font-weight: 700;
  color: #0f172a;
  word-break: break-word;
  line-height: 1.35;
}
.al-detail-field strong.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  letter-spacing: 0.03em;
  color: #1e3a8a;
}
.al-detail-foot { display: flex; justify-content: flex-end; padding: 0.85rem 1.25rem 1.15rem; }
.al-detail-close {
  padding: 0.62rem 1.2rem;
  border: 0;
  border-radius: 10px;
  font-size: 0.9rem;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #2563eb, #1d4ed8);
  cursor: pointer;
  box-shadow: 0 8px 16px -8px rgba(29, 78, 216, 0.7);
}
@media (max-width: 520px) {
  .al-detail-grid { grid-template-columns: 1fr; }
  .al-detail-head { flex-wrap: wrap; }
}
</style>
