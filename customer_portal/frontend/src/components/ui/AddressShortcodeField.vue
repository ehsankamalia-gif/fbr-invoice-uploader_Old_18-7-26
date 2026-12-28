<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import {
  registerAddressShortcodeExpander,
  unregisterAddressShortcodeExpander,
  useAddressShortcodes,
} from '../../composables/useAddressShortcodes';
import { expandAddressShortcode, matchAddressShortcode } from '../../utils/addressShortcodes';

const props = defineProps({
  label: { type: String, default: 'Address' },
  modelValue: { type: String, default: '' },
  required: { type: Boolean, default: false },
  error: { type: String, default: '' },
  span2: { type: Boolean, default: false },
  placeholder: { type: String, default: 'Type KT, then press Space or Enter' },
  compact: { type: Boolean, default: false },
  uppercase: { type: Boolean, default: true },
  dir: { type: String, default: 'ltr' },
});

const emit = defineEmits(['update:modelValue']);
const { shortcodes, loadAddressShortcodes } = useAddressShortcodes();
const inputEl = ref(null);

const suggestion = computed(() => matchAddressShortcode(props.modelValue, shortcodes.value));

const inputClass = computed(() => (
  props.compact
    ? 'w-full border rounded-lg px-3 py-2 uppercase'
    : 'w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition uppercase'
));

function expandInput(input, key) {
  if (!input) return false;
  const expanded = expandAddressShortcode(input.value, shortcodes.value, key);
  if (!expanded) return false;
  const next = publish(expanded);
  input.value = next;
  const end = next.length;
  try { input.setSelectionRange(end, end); } catch (e) { /* ignore */ }
  return true;
}

onMounted(() => {
  loadAddressShortcodes();
  registerAddressShortcodeExpander((input) => expandInput(input, 'Enter'));
});

onUnmounted(() => {
  unregisterAddressShortcodeExpander();
});

function currentValue(event) {
  return event?.target?.value ?? props.modelValue ?? '';
}

function publish(value) {
  const next = props.uppercase ? String(value || '').toUpperCase() : String(value || '');
  emit('update:modelValue', next);
  return next;
}

function applyExpansion(event, key) {
  const expanded = expandAddressShortcode(currentValue(event), shortcodes.value, key);
  if (!expanded) return false;
  event.preventDefault();
  event.stopPropagation();
  const next = publish(expanded);
  requestAnimationFrame(() => {
    const el = inputEl.value;
    if (!el) return;
    el.value = next;
    const end = next.length;
    el.setSelectionRange(end, end);
  });
  return true;
}

function onInput(event) {
  publish(event.target.value);
}

function onKeydown(event) {
  if (event.isComposing) return;
  if (event.key === ' ' || event.code === 'Space') {
    applyExpansion(event, ' ');
    return;
  }
  if (event.key === ',' ) {
    applyExpansion(event, ',');
    return;
  }
  if (event.key === 'Enter' && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey) {
    applyExpansion(event, 'Enter');
  }
}
</script>

<template>
  <div :class="{ 'sm:col-span-2': span2 }">
    <label v-if="!compact" class="block text-sm font-semibold text-gray-700 mb-2">
      {{ label }}<span v-if="required" class="text-red-500"> *</span>
    </label>
    <input
      ref="inputEl"
      type="text"
      :value="modelValue"
      :placeholder="placeholder"
      autocomplete="off"
      data-address-shortcode="1"
      :dir="dir === 'rtl' ? 'rtl' : 'ltr'"
      :class="inputClass"
      @input="onInput"
      @keydown="onKeydown"
    />
    <p v-if="suggestion" class="mt-1 text-xs text-blue-700">
      {{ suggestion.code }} → {{ suggestion.address }}. Press Space or Enter to insert.
    </p>
    <p v-else-if="!compact" class="mt-1 text-xs text-gray-500">
      Type a shortcode such as KT, then press Space or Enter.
    </p>
    <p v-if="error" class="text-xs text-red-600 mt-1">{{ error }}</p>
  </div>
</template>
