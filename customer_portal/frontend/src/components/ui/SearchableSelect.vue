<script setup>
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue';

const props = defineProps({
  label: { type: String, required: true },
  modelValue: { type: String, default: '' },
  options: { type: Array, default: () => [] }, // [{ value, label }]
  placeholder: { type: String, default: 'Type to search...' },
  required: { type: Boolean, default: false },
  error: { type: String, default: '' },
  allowCustom: { type: Boolean, default: false },
  inputShowsValue: { type: Boolean, default: false },
});
const emit = defineEmits(['update:modelValue', 'picked']);

const query = ref('');
const open = ref(false);
const highlightedIndex = ref(-1);
const inputEl = ref(null);
const listEl = ref(null);
const panelStyle = ref({});

function displayFor(value) {
  const match = props.options.find((o) => o.value === value);
  if (match) return props.inputShowsValue ? match.value : match.label;
  return props.allowCustom ? value || '' : '';
}

watch(
  () => props.modelValue,
  (value) => {
    const shown = displayFor(value);
    if (query.value !== shown) query.value = shown;
  },
  { immediate: true },
);

const filtered = computed(() => {
  const q = query.value.trim().toLowerCase();
  const source = q
    ? props.options.filter(
        (o) =>
          o.label.toLowerCase().includes(q)
          || String(o.value || '').toLowerCase().includes(q),
      )
    : props.options;
  return source.slice(0, 50);
});

watch(filtered, () => {
  if (!open.value) return;
  if (!filtered.value.length) {
    highlightedIndex.value = -1;
    return;
  }
  if (highlightedIndex.value < 0 || highlightedIndex.value >= filtered.value.length) {
    highlightedIndex.value = 0;
  }
  nextTick(scrollHighlighted);
});

function updatePanelPosition() {
  const input = inputEl.value;
  if (!input) return;
  const r = input.getBoundingClientRect();
  const gap = 4;
  const maxH = 280;
  const spaceBelow = window.innerHeight - r.bottom - 8;
  const spaceAbove = r.top - 8;
  const openUp = spaceBelow < 140 && spaceAbove > spaceBelow;
  const height = Math.min(maxH, Math.max(openUp ? spaceAbove : spaceBelow, 96));
  panelStyle.value = openUp
    ? {
        top: 'auto',
        bottom: `${Math.round(window.innerHeight - r.top + gap)}px`,
        left: `${Math.round(r.left)}px`,
        width: `${Math.round(r.width)}px`,
        maxHeight: `${Math.round(height)}px`,
      }
    : {
        top: `${Math.round(r.bottom + gap)}px`,
        bottom: 'auto',
        left: `${Math.round(r.left)}px`,
        width: `${Math.round(r.width)}px`,
        maxHeight: `${Math.round(height)}px`,
      };
}

function scrollHighlighted() {
  const list = listEl.value;
  if (!list) return;
  const item = list.querySelector('[aria-selected="true"]');
  item?.scrollIntoView({ block: 'nearest' });
}

function openList() {
  open.value = true;
  if (filtered.value.length && highlightedIndex.value < 0) highlightedIndex.value = 0;
  nextTick(() => {
    updatePanelPosition();
    scrollHighlighted();
  });
}

function selectOption(option, { picked } = { picked: false }) {
  query.value = props.inputShowsValue ? option.value : option.label;
  open.value = false;
  highlightedIndex.value = -1;
  emit('update:modelValue', option.value);
  if (picked && option.value) emit('picked', option.value);
}

function onInput() {
  openList();
  highlightedIndex.value = filtered.value.length ? 0 : -1;
  if (query.value !== displayFor(props.modelValue)) {
    emit('update:modelValue', props.allowCustom ? query.value.trim().toUpperCase() : '');
  }
}

function onFocus() {
  openList();
}

function onBlur() {
  setTimeout(() => {
    open.value = false;
  }, 150);
}

function onKeydown(e) {
  if (e.key === 'ArrowDown') {
    e.preventDefault();
    e.stopPropagation();
    if (!open.value) openList();
    if (!filtered.value.length) return;
    highlightedIndex.value = highlightedIndex.value < 0
      ? 0
      : (highlightedIndex.value + 1) % filtered.value.length;
    nextTick(scrollHighlighted);
    return;
  }
  if (e.key === 'ArrowUp') {
    e.preventDefault();
    e.stopPropagation();
    if (!open.value) openList();
    if (!filtered.value.length) return;
    highlightedIndex.value = highlightedIndex.value <= 0
      ? filtered.value.length - 1
      : highlightedIndex.value - 1;
    nextTick(scrollHighlighted);
    return;
  }
  if (e.key === 'Enter') {
    if (open.value && filtered.value.length) {
      e.preventDefault();
      e.stopPropagation();
      const index = highlightedIndex.value >= 0 ? highlightedIndex.value : 0;
      const opt = filtered.value[index];
      if (opt) selectOption(opt, { picked: true });
    }
    return;
  }
  if (e.key === 'Escape' && open.value) {
    e.preventDefault();
    e.stopPropagation();
    open.value = false;
    return;
  }
  if (e.key === 'Tab') open.value = false;
}

function onWindowChange() {
  if (open.value) updatePanelPosition();
}

onMounted(() => {
  window.addEventListener('resize', onWindowChange);
  window.addEventListener('scroll', onWindowChange, true);
});
onBeforeUnmount(() => {
  window.removeEventListener('resize', onWindowChange);
  window.removeEventListener('scroll', onWindowChange, true);
});
</script>

<template>
  <div class="searchable-select">
    <label class="block text-sm font-semibold text-gray-700 mb-2">
      {{ label }}<span v-if="required" class="text-red-500"> *</span>
    </label>
    <div class="relative">
      <input
        ref="inputEl"
        type="text"
        v-model="query"
        :placeholder="placeholder"
        autocomplete="off"
        role="combobox"
        :aria-expanded="open ? 'true' : 'false'"
        aria-autocomplete="list"
        aria-controls="searchable-select-list"
        @input="onInput"
        @focus="onFocus"
        @blur="onBlur"
        @keydown="onKeydown"
        class="w-full px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 transition"
      />
    </div>
    <Teleport to="body">
      <div
        v-if="open && filtered.length"
        id="searchable-select-list"
        ref="listEl"
        data-chassis-dropdown="1"
        class="searchable-select-panel"
        role="listbox"
        :style="panelStyle"
      >
        <div
          v-for="(option, index) in filtered"
          :key="option.value"
          role="option"
          :aria-selected="index === highlightedIndex ? 'true' : 'false'"
          class="searchable-select-option"
          :class="{ 'is-active': index === highlightedIndex }"
          @mouseenter="highlightedIndex = index"
          @mousedown.prevent="selectOption(option)"
        >
          {{ option.label }}
        </div>
      </div>
      <div
        v-else-if="open && query.trim()"
        data-chassis-dropdown="1"
        class="searchable-select-panel searchable-select-empty"
        :style="panelStyle"
      >
        <template v-if="allowCustom">"{{ query }}" not found in inventory - will be added as a new sale.</template>
        <template v-else>No matching results.</template>
      </div>
    </Teleport>
    <p v-if="error" class="text-xs text-red-600 mt-1">{{ error }}</p>
  </div>
</template>

<style>
.searchable-select-panel {
  position: fixed;
  z-index: 9999;
  overflow-x: hidden;
  overflow-y: auto;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 16px 32px -12px rgba(15, 23, 42, 0.28);
}
.searchable-select-option {
  padding: 0.6rem 1rem;
  font-size: 0.875rem;
  line-height: 1.35;
  color: #334155;
  cursor: pointer;
  border-bottom: 1px solid #f1f5f9;
}
.searchable-select-option:last-child { border-bottom: none; }
.searchable-select-option.is-active,
.searchable-select-option:hover {
  color: #1d4ed8;
  background: #eff6ff;
}
.searchable-select-empty {
  padding: 0.7rem 1rem;
  font-size: 0.85rem;
  color: #64748b;
}
</style>
