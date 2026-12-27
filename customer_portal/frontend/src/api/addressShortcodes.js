import api from './client';

export const getAddressShortcodes = () => api.get('admin/address-shortcodes/').then((r) => r.data);
export const saveAddressShortcodes = (shortcodes) =>
  api.put('admin/address-shortcodes/', { shortcodes }).then((r) => r.data);
