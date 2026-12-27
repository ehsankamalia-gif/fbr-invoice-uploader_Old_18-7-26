import { ref } from 'vue';
import { getAddressShortcodes } from '../api/addressShortcodes';
import { DEFAULT_ADDRESS_SHORTCODES, normalizeShortcodes } from '../utils/addressShortcodes';

const shortcodes = ref({ ...DEFAULT_ADDRESS_SHORTCODES });
const canManage = ref(false);
let loadPromise = null;
let mountedAddressFields = 0;

export function registerAddressShortcodeExpander(expander) {
  mountedAddressFields += 1;
  window.__expandAddressShortcode = expander;
}

export function unregisterAddressShortcodeExpander() {
  mountedAddressFields = Math.max(0, mountedAddressFields - 1);
  if (!mountedAddressFields && window.__expandAddressShortcode) {
    delete window.__expandAddressShortcode;
  }
}

export function useAddressShortcodes() {
  function loadAddressShortcodes(force = false) {
    if (loadPromise && !force) return loadPromise;
    loadPromise = getAddressShortcodes()
      .then((data) => {
        shortcodes.value = normalizeShortcodes(data.shortcodes);
        canManage.value = !!data.can_manage;
        return shortcodes.value;
      })
      .catch(() => shortcodes.value);
    return loadPromise;
  }

  return { shortcodes, canManage, loadAddressShortcodes };
}
