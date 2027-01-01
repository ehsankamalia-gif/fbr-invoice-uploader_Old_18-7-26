<script setup>
defineProps({
  label: { type: String, required: true },
  value: { type: [String, Number], required: true },
  icon: { type: String, required: true },
  gradient: { type: String, default: 'from-blue-500 to-blue-600' },
  valueClass: { type: String, default: 'text-gray-800' },
});
</script>

<template>
  <div class="bg-white rounded-xl p-5 card-shadow card-hover">
    <div class="flex items-start justify-between gap-3 mb-3">
      <p class="text-sm text-gray-500 leading-snug">{{ label }}</p>
      <div class="w-11 h-11 shrink-0 rounded-xl bg-gradient-to-br flex items-center justify-center" :class="gradient">
        <i :class="icon" class="text-white text-lg"></i>
      </div>
    </div>
    <h3 class="text-xl xl:text-2xl font-bold leading-tight whitespace-nowrap" :class="valueClass">{{ value }}</h3>
  </div>
</template>
