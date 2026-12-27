import { computed, ref } from 'vue';
import { getOrganizationBranding } from '../api/organization';

const organization = ref({
  name: 'Ehsan Trader',
  logo_data_url: '',
  logo_name: '',
  address: '',
  phone: '',
  email: '',
  ntn: '',
  cnic: '',
});

let loadPromise = null;

export function applyOrganization(data) {
  organization.value = {
    ...organization.value,
    ...(data || {}),
    name: String((data && data.name) || organization.value.name || 'Ehsan Trader').trim() || 'Ehsan Trader',
  };
  if (typeof document !== 'undefined' && organization.value.name) {
    document.title = organization.value.name;
  }
  return organization.value;
}

export function useOrganization() {
  const organizationName = computed(() => organization.value.name || 'Ehsan Trader');
  const organizationLogo = computed(() => organization.value.logo_data_url || '');

  function loadOrganization(force = false) {
    if (loadPromise && !force) return loadPromise;
    loadPromise = getOrganizationBranding()
      .then((data) => applyOrganization(data))
      .catch(() => organization.value);
    return loadPromise;
  }

  return { organization, organizationName, organizationLogo, loadOrganization, applyOrganization };
}
