<script setup>
import { onMounted, reactive, ref } from 'vue';
import { getOrganizationConfig, saveOrganizationConfig } from '../../api/organization';
import { useOrganization } from '../../composables/useOrganization';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const { applyOrganization, loadOrganization } = useOrganization();
const loading = ref(true);
const saving = ref(false);
const error = ref('');
const notice = ref('');
const form = reactive({
  name: '',
  address: '',
  phone: '',
  email: '',
  ntn: '',
  cnic: '',
  logo_data_url: '',
  logo_name: '',
});

function fill(data) {
  form.name = data.name || '';
  form.address = data.address || '';
  form.phone = data.phone || '';
  form.email = data.email || '';
  form.ntn = data.ntn || '';
  form.cnic = data.cnic || '';
  form.logo_data_url = data.logo_data_url || '';
  form.logo_name = data.logo_name || '';
}

async function load() {
  loading.value = true;
  error.value = '';
  try {
    fill(await getOrganizationConfig());
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load organization configuration.';
  } finally {
    loading.value = false;
  }
}

function onLogoSelected(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  if (!file.type.startsWith('image/')) {
    error.value = 'Logo must be an image file.';
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    form.logo_data_url = String(reader.result || '');
    form.logo_name = file.name;
    error.value = '';
  };
  reader.readAsDataURL(file);
}

function clearLogo() {
  form.logo_data_url = '';
  form.logo_name = '';
}

async function save() {
  saving.value = true;
  error.value = '';
  notice.value = '';
  try {
    const data = await saveOrganizationConfig({ ...form });
    fill(data);
    applyOrganization(data);
    await loadOrganization(true);
    notice.value = 'Organization configuration saved. The new name and logo now apply across the application.';
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not save organization configuration.';
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-building mr-3"></i>Organization Configuration
      </h1>
      <p class="text-gray-600">
        These details are shared with the desktop application. The organization name and logo appear on login screens, portals, printed documents, and FBR seller information.
      </p>
    </div>

    <div v-if="notice" class="mb-4 px-4 py-3 bg-green-50 border border-green-200 text-green-800 rounded-lg text-sm">{{ notice }}</div>
    <div v-if="error" class="mb-4 px-4 py-3 bg-red-50 border border-red-200 text-red-700 rounded-lg text-sm">{{ error }}</div>

    <LoadingSpinner v-if="loading" />
    <form v-else class="bg-white rounded-xl p-6 card-shadow max-w-3xl space-y-5" @submit.prevent="save">
      <div class="flex items-center gap-4">
        <div class="w-20 h-20 rounded-xl border border-gray-200 bg-gray-50 flex items-center justify-center overflow-hidden">
          <img v-if="form.logo_data_url" :src="form.logo_data_url" alt="Organization logo" class="max-w-full max-h-full object-contain" />
          <i v-else class="fas fa-building text-2xl text-gray-400"></i>
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">Organization Logo</label>
          <input type="file" accept="image/*" @change="onLogoSelected" />
          <button v-if="form.logo_data_url" type="button" class="mt-2 text-sm text-red-600" @click="clearLogo">Remove logo</button>
        </div>
      </div>

      <div>
        <label class="block text-sm font-semibold text-gray-700 mb-1">Organization Name *</label>
        <input v-model="form.name" class="w-full border rounded-lg px-3 py-2" required maxlength="150" />
      </div>
      <div>
        <label class="block text-sm font-semibold text-gray-700 mb-1">Address</label>
        <input v-model="form.address" class="w-full border rounded-lg px-3 py-2" maxlength="255" />
      </div>
      <div class="grid md:grid-cols-2 gap-4">
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">Mobile Number</label>
          <input v-model="form.phone" class="w-full border rounded-lg px-3 py-2" maxlength="20" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">Email</label>
          <input v-model="form.email" type="email" class="w-full border rounded-lg px-3 py-2" maxlength="255" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">NTN</label>
          <input v-model="form.ntn" class="w-full border rounded-lg px-3 py-2" maxlength="20" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-1">CNIC</label>
          <input v-model="form.cnic" class="w-full border rounded-lg px-3 py-2" maxlength="20" />
        </div>
      </div>

      <button type="submit" class="px-5 py-2.5 rounded-lg bg-blue-600 text-white font-semibold" :disabled="saving">
        {{ saving ? 'Saving...' : 'Save Organization' }}
      </button>
    </form>
  </div>
</template>
