<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue';
import { listPrintDocumentChassis, lookupPrintDocument } from '../../api/parity';
import { formatMoney } from '../../utils/format';

const RELATIONS = ['S/O', 'D/O', 'W/O'];
const chassis = ref('');
const result = ref(null);
const error = ref('');
const loading = ref(false);
const relationPrefix = ref('S/O');
const chassisOptions = ref([]);
const listLoading = ref(false);
const listError = ref('');
const menuOpen = ref(false);
const highlight = ref(0);
const inputEl = ref(null);
const listEl = ref(null);
const menuPos = ref({ top: 0, left: 0, width: 320 });

const filteredChassis = computed(() => {
  const query = chassis.value.trim().toUpperCase();
  return chassisOptions.value.filter((value) => !query || value.includes(query));
});

const fatherName = computed(() => String(result.value?.father_name || '').trim());
const buyerAddress = computed(() => String(result.value?.address || '').trim());
const buyerLine = computed(() => {
  const name = String(result.value?.buyer || '').trim();
  const father = fatherName.value;
  if (!name) return '—';
  if (!father || /^n\/a$/i.test(father)) return name;
  return `${name} ${relationPrefix.value} ${father}`;
});

async function loadChassisOptions() {
  listLoading.value = true;
  listError.value = '';
  try {
    const data = await listPrintDocumentChassis();
    chassisOptions.value = (data.chassis || []).map((value) => String(value || '').trim().toUpperCase()).filter(Boolean);
  } catch (e) {
    chassisOptions.value = [];
    listError.value = e?.response?.data?.detail || 'Could not load chassis suggestions.';
  } finally {
    listLoading.value = false;
  }
}

function positionMenu() {
  const el = inputEl.value;
  if (!el) return;
  const rect = el.getBoundingClientRect();
  const width = Math.max(rect.width, 280);
  let left = rect.left;
  if (left + width > window.innerWidth - 8) {
    left = Math.max(8, window.innerWidth - width - 8);
  }
  menuPos.value = {
    top: rect.bottom + 4,
    left,
    width,
  };
}

function openMenu() {
  menuOpen.value = true;
  highlight.value = filteredChassis.value.length ? 0 : -1;
  nextTick(() => {
    positionMenu();
    scrollHighlightIntoView();
  });
}

function closeMenu() {
  menuOpen.value = false;
  highlight.value = -1;
}

function scrollHighlightIntoView() {
  nextTick(() => {
    const list = listEl.value;
    if (!list || highlight.value < 0) return;
    list.children[highlight.value]?.scrollIntoView?.({ block: 'nearest' });
  });
}

function onChassisInput() {
  chassis.value = (chassis.value || '').toUpperCase();
  openMenu();
}

function onChassisFocus() {
  openMenu();
}

function onChassisBlur() {
  window.setTimeout(() => closeMenu(), 150);
}

function selectChassis(value) {
  chassis.value = value;
  closeMenu();
}

function onChassisKeydown(event) {
  const options = filteredChassis.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (!menuOpen.value) {
      openMenu();
      return;
    }
    if (!options.length) return;
    highlight.value = Math.min(Math.max(highlight.value, -1) + 1, options.length - 1);
    scrollHighlightIntoView();
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    if (!menuOpen.value) {
      openMenu();
      return;
    }
    if (!options.length) return;
    highlight.value = Math.max(highlight.value - 1, 0);
    scrollHighlightIntoView();
  } else if (event.key === 'Enter') {
    event.preventDefault();
    if (menuOpen.value && chassis.value.trim() && highlight.value >= 0 && options[highlight.value]) {
      selectChassis(options[highlight.value]);
    } else {
      closeMenu();
    }
    lookup();
  } else if (event.key === 'Escape' && menuOpen.value) {
    event.preventDefault();
    closeMenu();
  }
}

function onMenuReposition() {
  if (menuOpen.value) positionMenu();
}

async function lookup() {
  const value = chassis.value.trim();
  if (!value) {
    error.value = 'Please enter a chassis number.';
    result.value = null;
    return;
  }
  error.value = '';
  result.value = null;
  loading.value = true;
  try {
    result.value = await lookupPrintDocument(value);
    relationPrefix.value = 'S/O';
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Lookup failed';
  } finally {
    loading.value = false;
  }
}

function printPage() {
  window.print();
}

onMounted(async () => {
  window.addEventListener('scroll', onMenuReposition, true);
  window.addEventListener('resize', onMenuReposition);
  await loadChassisOptions();
});

onBeforeUnmount(() => {
  window.removeEventListener('scroll', onMenuReposition, true);
  window.removeEventListener('resize', onMenuReposition);
});
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-print mr-3"></i>Print Document</h1>
      <p class="text-gray-600">Look up an FBR-submitted sale by chassis for reprint</p>
    </div>

    <div class="bg-white rounded-xl p-6 card-shadow mb-6 flex flex-wrap gap-3">
      <div class="relative flex-1 min-w-[220px]">
        <input
          ref="inputEl"
          v-model="chassis"
          type="text"
          placeholder="Chassis number"
          autocomplete="off"
          class="w-full px-4 py-2 border rounded-lg uppercase"
          @input="onChassisInput"
          @focus="onChassisFocus"
          @blur="onChassisBlur"
          @keydown="onChassisKeydown"
        />
      </div>
      <button @click="lookup" class="px-4 py-2 bg-blue-600 text-white rounded-lg" :disabled="loading">
        {{ loading ? 'Searching…' : 'Lookup' }}
      </button>
    </div>

    <p v-if="error" class="text-red-600 mb-4">{{ error }}</p>

    <div v-if="result" class="bg-white rounded-xl p-8 card-shadow print:shadow-none">
      <div class="flex justify-between items-start mb-6">
        <div>
          <div class="flex items-center gap-3 mb-2">
            <img v-if="result.organization?.logo_data_url" :src="result.organization.logo_data_url" alt="" class="h-12 object-contain" />
            <div>
              <p class="text-lg font-bold text-gray-800">{{ result.organization?.name || 'Organization' }}</p>
              <p v-if="result.organization?.address" class="text-sm text-gray-500">{{ result.organization.address }}</p>
              <p v-if="result.organization?.phone || result.organization?.ntn" class="text-sm text-gray-500">
                <span v-if="result.organization?.phone">{{ result.organization.phone }}</span>
                <span v-if="result.organization?.phone && result.organization?.ntn"> · </span>
                <span v-if="result.organization?.ntn">NTN {{ result.organization.ntn }}</span>
              </p>
            </div>
          </div>
          <h2 class="text-xl font-bold">Invoice {{ result.invoice_number }}</h2>
          <p class="text-sm text-gray-500">FBR: {{ result.fbr_invoice_number || 'Not synced' }} · {{ result.sync_status }}</p>
        </div>
        <button @click="printPage" class="px-4 py-2 border rounded-lg print:hidden">
          <i class="fas fa-print mr-2"></i>Print
        </button>
      </div>
      <dl class="grid md:grid-cols-2 gap-4 text-sm">
        <div>
          <dt class="text-gray-500">Buyer</dt>
          <dd class="font-semibold">{{ buyerLine }}</dd>
        </div>
        <div><dt class="text-gray-500">CNIC</dt><dd class="font-semibold">{{ result.buyer_cnic || '—' }}</dd></div>
        <div data-print-extra="vue">
          <dt class="text-gray-500">Father / Husband</dt>
          <dd class="font-semibold flex flex-wrap items-center gap-2">
            <select
              v-model="relationPrefix"
              class="border rounded-md px-2 py-1 text-sm font-semibold print:border-0 print:p-0 print:bg-transparent"
              aria-label="Relation"
            >
              <option v-for="rel in RELATIONS" :key="rel" :value="rel">{{ rel }}</option>
            </select>
            <span>{{ fatherName || '—' }}</span>
          </dd>
        </div>
        <div data-print-extra="vue" class="md:col-span-2">
          <dt class="text-gray-500">Address</dt>
          <dd class="font-semibold">{{ buyerAddress || '—' }}</dd>
        </div>
        <div><dt class="text-gray-500">Chassis</dt><dd class="font-semibold">{{ result.chassis }}</dd></div>
        <div><dt class="text-gray-500">Engine</dt><dd class="font-semibold">{{ result.engine }}</dd></div>
        <div><dt class="text-gray-500">Color</dt><dd class="font-semibold">{{ result.color || '—' }}</dd></div>
        <div><dt class="text-gray-500">Model</dt><dd class="font-semibold">{{ result.model }}</dd></div>
        <div><dt class="text-gray-500">Date</dt><dd class="font-semibold">{{ result.datetime }}</dd></div>
        <div><dt class="text-gray-500">Sale Value</dt><dd class="font-semibold">{{ formatMoney(result.sale_value) }}</dd></div>
        <div><dt class="text-gray-500">Tax</dt><dd class="font-semibold">{{ formatMoney(result.tax_charged) }}</dd></div>
        <div><dt class="text-gray-500">Total</dt><dd class="font-bold text-lg">{{ formatMoney(result.total) }}</dd></div>
      </dl>
    </div>

    <Teleport to="body">
      <ul
        v-if="menuOpen && filteredChassis.length"
        ref="listEl"
        class="fixed z-[9999] bg-white border rounded-lg shadow-lg max-h-56 overflow-auto"
        :style="{ top: `${menuPos.top}px`, left: `${menuPos.left}px`, width: `${menuPos.width}px` }"
      >
        <li v-for="(value, index) in filteredChassis" :key="value">
          <button
            type="button"
            class="w-full text-left px-3 py-2 text-sm"
            :class="index === highlight ? 'bg-blue-50' : 'hover:bg-blue-50'"
            @mouseenter="highlight = index"
            @mousedown.prevent="selectChassis(value)"
          >
            {{ value }}
          </button>
        </li>
      </ul>
      <p
        v-else-if="menuOpen && !listLoading"
        class="fixed z-[9999] bg-white border rounded-lg shadow-lg px-3 py-2 text-sm text-gray-500"
        :style="{ top: `${menuPos.top}px`, left: `${menuPos.left}px`, width: `${menuPos.width}px` }"
      >
        {{ listError || 'No FBR-uploaded chassis match.' }}
      </p>
    </Teleport>
  </div>
</template>
