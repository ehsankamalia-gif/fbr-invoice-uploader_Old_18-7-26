<script setup>
import { computed } from 'vue';

const props = defineProps({
  page: { type: Number, required: true },
  pageSize: { type: Number, required: true },
  total: { type: Number, required: true },
  disabled: { type: Boolean, default: false },
});

const emit = defineEmits(['update:page', 'update:pageSize']);

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize) || 1));
const from = computed(() => (props.total === 0 ? 0 : (props.page - 1) * props.pageSize + 1));
const to = computed(() => Math.min(props.page * props.pageSize, props.total));

const pages = computed(() => {
  const total = totalPages.value;
  const current = props.page;
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);

  const items = [1];
  const start = Math.max(2, current - 1);
  const end = Math.min(total - 1, current + 1);
  if (start > 2) items.push('…');
  for (let p = start; p <= end; p += 1) items.push(p);
  if (end < total - 1) items.push('…');
  items.push(total);
  return items;
});

function go(next) {
  if (props.disabled) return;
  const page = Math.min(Math.max(1, next), totalPages.value);
  if (page !== props.page) emit('update:page', page);
}

function changeSize(event) {
  emit('update:pageSize', Number(event.target.value));
}
</script>

<template>
  <div class="mt-4 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
    <div class="flex flex-wrap items-center gap-3 text-sm text-gray-600">
      <span>Showing {{ from }}–{{ to }} of {{ total }}</span>
      <label class="inline-flex items-center gap-2">
        <span>Rows</span>
        <select
          class="rounded-lg border border-gray-300 bg-white px-2 py-1.5 text-sm text-gray-700 focus:border-blue-500 focus:ring-2 focus:ring-blue-500"
          :value="pageSize"
          :disabled="disabled"
          @change="changeSize"
        >
          <option :value="10">10</option>
          <option :value="25">25</option>
          <option :value="50">50</option>
        </select>
      </label>
    </div>

    <div class="flex flex-wrap items-center gap-1">
      <button
        type="button"
        class="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-40"
        :disabled="disabled || page <= 1"
        @click="go(page - 1)"
      >
        Previous
      </button>
      <template v-for="(item, index) in pages" :key="`${item}-${index}`">
        <span v-if="item === '…'" class="px-2 text-sm text-gray-400">…</span>
        <button
          v-else
          type="button"
          class="min-w-[2.25rem] rounded-lg px-2.5 py-1.5 text-sm font-medium"
          :class="item === page ? 'bg-blue-600 text-white' : 'border border-gray-300 text-gray-700 hover:bg-gray-50'"
          :disabled="disabled"
          @click="go(item)"
        >
          {{ item }}
        </button>
      </template>
      <button
        type="button"
        class="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 hover:bg-gray-50 disabled:cursor-not-allowed disabled:opacity-40"
        :disabled="disabled || page >= totalPages"
        @click="go(page + 1)"
      >
        Next
      </button>
    </div>
  </div>
</template>
