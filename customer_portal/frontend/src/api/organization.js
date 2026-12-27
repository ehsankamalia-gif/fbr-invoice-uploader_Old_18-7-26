import api from './client';

export const getOrganizationBranding = () => api.get('organization/').then((r) => r.data);
export const getOrganizationConfig = () => api.get('admin/organization/').then((r) => r.data);
export const saveOrganizationConfig = (payload) =>
  api.put('admin/organization/', payload).then((r) => r.data);
