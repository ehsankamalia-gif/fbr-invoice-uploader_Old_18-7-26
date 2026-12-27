<script setup>
import { reactive, ref, onMounted, computed } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { getManageCustomer, createManageCustomer, updateManageCustomer } from '../../api/manage';
import { formatCnicValue, formatPhoneValue, cnicError, phoneError } from '../../utils/format';
import FormField from '../../components/ui/FormField.vue';
import AddressShortcodeField from '../../components/ui/AddressShortcodeField.vue';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const route = useRoute();
const router = useRouter();
const isEdit = computed(() => !!route.params.id);

const form = reactive({
  cnic: '', name: '', father_name: '', phone: '', address: '', type: 'INDIVIDUAL',
});
const errors = ref({});
const saving = ref(false);
const loading = ref(isEdit.value);

onMounted(async () => {
  if (isEdit.value) {
    const record = await getManageCustomer(route.params.id);
    if (record.type === 'DEALER') {
      router.replace({ name: 'admin-dealer-edit', params: { id: route.params.id } });
      return;
    }
    Object.assign(form, record);
    form.cnic = formatCnicValue(record.cnic);
    form.phone = formatPhoneValue(record.phone);
    form.type = 'INDIVIDUAL';
    loading.value = false;
  }
});

function onCnicInput(val) {
  form.cnic = formatCnicValue(val);
}
function onPhoneInput(val) {
  form.phone = formatPhoneValue(val);
}

async function submit() {
  errors.value = {};
  const cnicMessage = cnicError(form.cnic);
  const phoneMessage = phoneError(form.phone);
  if (cnicMessage || phoneMessage) {
    errors.value = {
      ...(cnicMessage ? { cnic: [cnicMessage] } : {}),
      ...(phoneMessage ? { phone: [phoneMessage] } : {}),
    };
    return;
  }
  saving.value = true;
  try {
    const payload = {
      cnic: form.cnic,
      name: form.name,
      father_name: form.father_name,
      phone: form.phone,
      address: form.address,
      type: 'INDIVIDUAL',
    };
    if (isEdit.value) {
      await updateManageCustomer(route.params.id, payload);
    } else {
      await createManageCustomer(payload);
    }
    router.push({ name: 'admin-manage-customers' });
  } catch (e) {
    errors.value = e.response?.data || {};
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div>
    <div class="mb-8">
      <router-link :to="{ name: 'admin-manage-customers' }" class="text-blue-500 hover:text-blue-600 mb-4 inline-flex items-center">
        <i class="fas fa-arrow-left mr-2"></i>Back
      </router-link>
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas mr-3" :class="isEdit ? 'fa-user-edit' : 'fa-user-plus'"></i>{{ isEdit ? 'Edit Customer' : 'Add Customer' }}
      </h1>
    </div>

    <LoadingSpinner v-if="loading" />

    <div v-else class="bg-white rounded-xl p-8 card-shadow max-w-4xl">
      <form @submit.prevent="submit">
        <div v-if="errors.non_field_errors" class="mb-6 bg-red-50 border border-red-200 text-red-700 rounded-lg p-4">
          <p v-for="(err, i) in errors.non_field_errors" :key="i">{{ err }}</p>
        </div>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-6">
          <FormField
            label="CNIC" required placeholder="33302-0085847-5" maxlength="15"
            :model-value="form.cnic" @update:modelValue="onCnicInput"
            :error="errors.cnic?.[0]"
          />
          <FormField label="Name" required v-model="form.name" :error="errors.name?.[0]" />
          <FormField label="Father's Name" v-model="form.father_name" :error="errors.father_name?.[0]" />
          <FormField
            label="Phone" placeholder="03021425133" maxlength="11"
            :model-value="form.phone" @update:modelValue="onPhoneInput"
            :error="errors.phone?.[0]"
          />
          <AddressShortcodeField label="Address" v-model="form.address" :error="errors.address?.[0]" span2 />
        </div>
        <div class="flex justify-end space-x-4 mt-8 pt-6 border-t border-gray-100">
          <router-link :to="{ name: 'admin-manage-customers' }" class="px-6 py-3 bg-gray-200 text-gray-700 font-semibold rounded-lg hover:bg-gray-300 transition">
            Cancel
          </router-link>
          <button type="submit" :disabled="saving" class="px-6 py-3 bg-gradient-to-r from-blue-500 to-blue-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all disabled:opacity-60">
            <i class="fas fa-check mr-2"></i>{{ saving ? 'Saving...' : 'Save' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
