<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { getAddressShortcodes, saveAddressShortcodes } from '../../api/addressShortcodes';
import { useAddressShortcodes } from '../../composables/useAddressShortcodes';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const { loadAddressShortcodes } = useAddressShortcodes();
const loading = ref(true);
const saving = ref(false);
const error = ref('');
const notice = ref('');
const canManage = ref(false);
const shortcodes = ref({});
const form = reactive({ code: '', address: '' });

const rows = computed(() =>
  Object.entries(shortcodes.value)
    .map(([code, address]) => ({ code, address }))
    .sort((a, b) => a.code.localeCompare(b.code)),
);

async function load() {
  loading.value = true;
  error.value = '';
  try {
    const data = await getAddressShortcodes();
    shortcodes.value = data.shortcodes || {};
    canManage.value = !!data.can_manage;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load address shortcodes.';
  } finally {
    loading.value = false;
  }
}

function editRow(row) {
  form.code = row.code;
  form.address = row.address;
}

async function saveMap(next, message) {
  saving.value = true;
  error.value = '';
  notice.value = '';
  try {
    const data = await saveAddressShortcodes(next);
    shortcodes.value = data.shortcodes || next;
    await loadAddressShortcodes(true);
    notice.value = message;
    form.code = '';
    form.address = '';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not save address shortcodes.';
  } finally {
    saving.value = false;
  }
}

async function saveShortcode() {
  const code = form.code.trim().toUpperCase();
  const address = form.address.trim().toUpperCase();
  if (!code || !address) {
    error.value = 'Enter both a shortcode and the full address.';
    return;
  }
  if (code.includes(' ')) {
    error.value = 'A shortcode cannot contain spaces.';
    return;
  }
  await saveMap({ ...shortcodes.value, [code]: address }, `Shortcode ${code} saved.`);
}

async function removeShortcode(code) {
  if (code === 'KT') {
    error.value = 'KT is the built-in shortcode for Tehsil Kamalia District Toba Tek Singh.';
    return;
  }
  const next = { ...shortcodes.value };
  delete next[code];
  await saveMap(next, `Shortcode ${code} deleted.`);
}

onMounted(load);
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-keyboard mr-3"></i>Address Shortcodes
      </h1>
      <p class="text-gray-600">
        Type a shortcode in an address field, then press Space or Enter. KT becomes TEHSIL KAMALIA DISTRICT TOBA TEK SINGH.
        These shortcodes are shared with the desktop application.
      </p>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>

    <LoadingSpinner v-if="loading" />
    <div v-else class="space-y-6">
      <section v-if="canManage" class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Add or Update Shortcode</h2>
        <div class="grid md:grid-cols-2 gap-4">
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Shortcode</label>
            <input v-model="form.code" class="w-full border rounded-lg px-3 py-2 uppercase" placeholder="KT" />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-1">Full Address</label>
            <input v-model="form.address" class="w-full border rounded-lg px-3 py-2 uppercase" placeholder="TEHSIL KAMALIA DISTRICT TOBA TEK SINGH" />
          </div>
        </div>
        <button type="button" class="mt-4 px-4 py-2 rounded-lg bg-blue-600 text-white" :disabled="saving" @click="saveShortcode">
          {{ saving ? 'Saving...' : 'Save Shortcode' }}
        </button>
      </section>

      <section class="bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-bold text-gray-800 mb-4">Saved Shortcodes</h2>
        <div class="overflow-x-auto">
          <table class="min-w-full text-sm">
            <thead>
              <tr class="text-left text-gray-500 border-b">
                <th class="py-2 pr-3">Shortcode</th>
                <th class="py-2 pr-3">Full Address</th>
                <th v-if="canManage" class="py-2 pr-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="!rows.length">
                <td colspan="3" class="py-6 text-gray-500">No address shortcodes yet.</td>
              </tr>
              <tr v-for="row in rows" :key="row.code" class="border-b">
                <td class="py-2 pr-3 font-semibold">{{ row.code }}</td>
                <td class="py-2 pr-3">{{ row.address }}</td>
                <td v-if="canManage" class="py-2 pr-3">
                  <button type="button" class="text-blue-600 mr-3" @click="editRow(row)">Edit</button>
                  <button type="button" class="text-red-600" @click="removeShortcode(row.code)">Delete</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </div>
</template>
