<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { searchCreditBuyers, getCreditChassisStock, createCreditSale } from '../../api/creditSale';
import { formatMoney } from '../../utils/format';

const ADVANCE_MODES = ['Cash', 'Bank Transfer', 'Credit Card', 'Cheque', 'Online/Other'];

function todayIso() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${m}-${day}`;
}

function blankItem() {
  return {
    chassis_number: '', model: '', color: '', cash_price: '0.00', credit_price: '0.00',
    description: '', engine_no: '', filterQuery: '', open: false,
  };
}

const form = reactive({
  credit_method: 'old',
  buyer_query: '',
  buyer_id: null,
  buyer_name: '',
  buyer_type: '',
  sale_date: todayIso(),
  duration: '0,0',
  advance: '0',
  advance_mode: 'Cash',
  items: [blankItem()],
});

const buyerSuggestions = ref([]);
const buyerOpen = ref(false);
const buyerHighlight = ref(-1);
const buyerListEl = ref(null);
const stockChassis = ref([]);
const stockLoading = ref(false);
const stockError = ref('');
const saving = ref(false);
const message = ref('');
const error = ref('');
const chassisMenu = ref({ open: false, top: 0, left: 0, width: 320, item: null });
const chassisHighlight = ref(-1);
const chassisListEl = ref(null);
const chassisInputEls = new WeakMap();
let buyerTimer = null;
function parseDuration(raw) {
  const text = (raw || '').trim();
  if (!text) return { months: 0, days: 0, error: '' };
  if (!/^[0-9]*,?[0-9]*$/.test(text)) {
    return { months: 0, days: 0, error: 'Please enter only numbers and a single comma.' };
  }
  let months = 0;
  let days = 0;
  if (text.includes(',')) {
    const [m, d] = text.split(',');
    months = m ? Number(m) : 0;
    days = d ? Number(d) : 0;
  } else {
    months = Number(text);
  }
  return { months, days, error: '' };
}

function formatDuration(months, days) {
  const parts = [];
  if (months > 0) parts.push(`${months} month${months === 1 ? '' : 's'}`);
  if (days > 0) parts.push(`${days} day${days === 1 ? '' : 's'}`);
  return parts.join(' ') || '0 days';
}

function addMonths(iso, months) {
  const [y, m, d] = iso.split('-').map(Number);
  const date = new Date(y, m - 1 + months, 1);
  const last = new Date(date.getFullYear(), date.getMonth() + 1, 0).getDate();
  date.setDate(Math.min(d, last));
  const mm = String(date.getMonth() + 1).padStart(2, '0');
  const dd = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${mm}-${dd}`;
}

function addDays(iso, days) {
  const [y, m, d] = iso.split('-').map(Number);
  const date = new Date(y, m - 1, d + days);
  const mm = String(date.getMonth() + 1).padStart(2, '0');
  const dd = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${mm}-${dd}`;
}

const durationParts = computed(() => parseDuration(form.duration));
const durationHint = computed(() => durationParts.value.error || formatDuration(durationParts.value.months, durationParts.value.days));
const dueDate = computed(() => {
  if (durationParts.value.error) return form.sale_date;
  return addDays(addMonths(form.sale_date, durationParts.value.months), durationParts.value.days);
});
const isAdvanced = computed(() => form.credit_method === 'advanced');
const isCustomer = computed(() => form.buyer_type === 'Customer');

function filledText(value) {
  return String(value ?? '').trim() !== '';
}

function positiveAmount(value) {
  const amount = Number(value);
  return Number.isFinite(amount) && amount > 0;
}

function motorcycleRowComplete(item) {
  return filledText(item.chassis_number)
    && filledText(item.model)
    && filledText(item.color)
    && positiveAmount(item.cash_price)
    && positiveAmount(item.credit_price);
}

const motorcycleRowsComplete = computed(() => form.items.every(motorcycleRowComplete));
const canAddItem = computed(() => !isAdvanced.value && !isCustomer.value && motorcycleRowsComplete.value);

const totalCredit = computed(() => form.items.reduce((sum, item) => sum + (Number(item.credit_price) || 0), 0));
const advanceAmount = computed(() => Number(form.advance) || 0);
const advanceExceedsPrice = computed(() => advanceAmount.value - totalCredit.value > 0.001);
const advanceError = computed(() => (
  advanceExceedsPrice.value
    ? `Advance cannot be greater than the total price of the bike purchased (Rs. ${formatMoney(totalCredit.value)}).`
    : ''
));
const remaining = computed(() => totalCredit.value - advanceAmount.value);

watch(advanceExceedsPrice, (exceeds) => {
  if (!exceeds && error.value.startsWith('Advance cannot be greater')) error.value = '';
});
const installmentLabel = computed(() => {
  if (!isAdvanced.value) return 'Rs. 0.00';
  if (durationParts.value.error) return 'Invalid Duration';
  const totalDays = durationParts.value.months * 30 + durationParts.value.days;
  if (totalDays <= 0) return 'Rs. 0.00';
  return `Rs. ${formatMoney(remaining.value / (totalDays / 30))}`;
});

function onBuyerInput() {
  form.buyer_query = form.buyer_query.toUpperCase();
  form.buyer_id = null;
  form.buyer_name = '';
  form.buyer_type = '';
  clearTimeout(buyerTimer);
  buyerTimer = setTimeout(async () => {
    if (!form.buyer_query.trim()) {
      buyerSuggestions.value = [];
      buyerOpen.value = false;
      buyerHighlight.value = -1;
      return;
    }
    const data = await searchCreditBuyers(form.buyer_query.trim());
    buyerSuggestions.value = data.buyers;
    buyerOpen.value = data.buyers.length > 0;
    buyerHighlight.value = data.buyers.length ? 0 : -1;
  }, 200);
}

function scrollBuyerHighlightIntoView() {
  nextTick(() => {
    const list = buyerListEl.value;
    if (!list || buyerHighlight.value < 0) return;
    list.children[buyerHighlight.value]?.scrollIntoView?.({ block: 'nearest' });
  });
}

function onBuyerKeydown(event) {
  const options = buyerSuggestions.value;
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (!options.length) return;
    buyerOpen.value = true;
    buyerHighlight.value = buyerHighlight.value < 0
      ? 0
      : Math.min(buyerHighlight.value + 1, options.length - 1);
    scrollBuyerHighlightIntoView();
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    if (!options.length) return;
    buyerOpen.value = true;
    buyerHighlight.value = buyerHighlight.value <= 0
      ? 0
      : buyerHighlight.value - 1;
    scrollBuyerHighlightIntoView();
  } else if (event.key === 'Enter') {
    if (!buyerOpen.value || !options.length) return;
    event.preventDefault();
    const hit = options[Math.max(0, buyerHighlight.value)];
    if (hit) selectBuyer(hit);
  } else if (event.key === 'Escape') {
    if (!buyerOpen.value) return;
    event.preventDefault();
    buyerOpen.value = false;
  }
}

function selectBuyer(buyer) {
  form.buyer_id = buyer.id;
  form.buyer_name = buyer.name;
  form.buyer_query = buyer.name;
  form.buyer_type = buyer.buyer_type;
  buyerOpen.value = false;
  buyerHighlight.value = -1;
  if (buyer.buyer_type === 'Customer' && form.items.length > 1) {
    form.items.splice(1);
  }
}

async function loadStockChassis() {
  stockLoading.value = true;
  stockError.value = '';
  try {
    const data = await getCreditChassisStock();
    stockChassis.value = data.chassis || [];
  } catch (e) {
    stockChassis.value = [];
    stockError.value = e.response?.data?.detail || 'Could not load in-stock chassis.';
  } finally {
    stockLoading.value = false;
  }
}

function looksLikeStockChassis(value) {
  const text = String(value || '').trim().toUpperCase();
  if (text.length < 4 || /\s/.test(text)) return false;
  if (/^\d{1,2}[-/]([A-Z]{3,9}|\d{1,2})[-/]\d{2,4}$/.test(text)) return false;
  if (/(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)/.test(text)) return false;
  return /[A-Z]/.test(text) && /\d/.test(text);
}

/** In-stock chassis still free for this row (hides ones already picked on other rows). */
function chassisOptionsFor(item) {
  if (!item) return [];
  const taken = new Set(
    form.items
      .filter((row) => row !== item && (row.chassis_number || '').trim())
      .map((row) => row.chassis_number.trim().toUpperCase()),
  );
  const q = (item.filterQuery || '').trim().toUpperCase();
  return stockChassis.value.filter((hit) => {
    const chassis = (hit.chassis || '').toUpperCase();
    if (!looksLikeStockChassis(chassis)) return false;
    if (taken.has(chassis)) return false;
    if (!q) return true;
    return chassis.includes(q);
  }).slice(0, 50);
}

const openChassisOptions = computed(() => chassisOptionsFor(chassisMenu.value.item));

function setChassisInputEl(item, el) {
  if (el) chassisInputEls.set(item, el);
  else chassisInputEls.delete(item);
}

function positionChassisMenu(item) {
  const el = chassisInputEls.get(item);
  if (!el) return;
  const rect = el.getBoundingClientRect();
  const width = Math.max(rect.width, 320);
  let left = rect.left;
  if (left + width > window.innerWidth - 8) {
    left = Math.max(8, window.innerWidth - width - 8);
  }
  chassisMenu.value = {
    open: true,
    top: rect.bottom + 4,
    left,
    width,
    item,
  };
}

function openChassisMenu(item, { clearFilter = false } = {}) {
  form.items.forEach((row) => {
    if (row !== item) row.open = false;
  });
  if (clearFilter) item.filterQuery = '';
  item.open = true;
  chassisHighlight.value = 0;
  nextTick(() => {
    positionChassisMenu(item);
    scrollChassisHighlightIntoView();
  });
}

function closeChassisMenu() {
  const item = chassisMenu.value.item;
  chassisMenu.value = { open: false, top: 0, left: 0, width: 320, item: null };
  chassisHighlight.value = -1;
  if (item) item.open = false;
}

function scrollChassisHighlightIntoView() {
  nextTick(() => {
    const list = chassisListEl.value;
    if (!list || chassisHighlight.value < 0) return;
    const row = list.children[chassisHighlight.value];
    row?.scrollIntoView?.({ block: 'nearest' });
  });
}

function onChassisInput(item) {
  item.chassis_number = (item.chassis_number || '').toUpperCase();
  item.filterQuery = item.chassis_number;
  openChassisMenu(item);
}

function onChassisFocus(item) {
  // Open with the full in-stock list; typing then narrows via filterQuery.
  openChassisMenu(item, { clearFilter: true });
}

function onChassisKeydown(item, event) {
  const options = chassisOptionsFor(item);
  if (event.key === 'ArrowDown') {
    event.preventDefault();
    if (!chassisMenu.value.open || chassisMenu.value.item !== item) {
      openChassisMenu(item);
      return;
    }
    if (!options.length) return;
    chassisHighlight.value = Math.min(chassisHighlight.value + 1, options.length - 1);
    scrollChassisHighlightIntoView();
  } else if (event.key === 'ArrowUp') {
    event.preventDefault();
    if (!chassisMenu.value.open || chassisMenu.value.item !== item) {
      openChassisMenu(item);
      return;
    }
    if (!options.length) return;
    chassisHighlight.value = Math.max(chassisHighlight.value - 1, 0);
    scrollChassisHighlightIntoView();
  } else if (event.key === 'Enter') {
    if (!chassisMenu.value.open || chassisMenu.value.item !== item || !options.length) return;
    event.preventDefault();
    const hit = options[Math.max(0, chassisHighlight.value)];
    if (hit) selectChassis(item, hit);
  } else if (event.key === 'Escape') {
    if (chassisMenu.value.open) {
      event.preventDefault();
      closeChassisMenu();
    }
  }
}

function onChassisBlur(item) {
  setTimeout(() => {
    closeChassisMenu();
    // Keep only a chassis that exists in stock (dropdown selection).
    const match = stockChassis.value.find(
      (hit) => (hit.chassis || '').toUpperCase() === (item.chassis_number || '').trim().toUpperCase(),
    );
    if (!match) {
      item.chassis_number = '';
      item.filterQuery = '';
    }
  }, 150);
}

function selectChassis(item, hit) {
  item.chassis_number = hit.chassis;
  item.filterQuery = hit.chassis;
  item.model = hit.model || '';
  item.color = hit.color || '';
  item.cash_price = Number(hit.cash_price || 0).toFixed(2);
  if (!item.credit_price || item.credit_price === '0.00' || Number(item.credit_price) === 0) {
    item.credit_price = Number(hit.cash_price || 0).toFixed(2);
  }
  item.engine_no = hit.engine_no || '';
  closeChassisMenu();
}

function onChassisMenuReposition() {
  if (chassisMenu.value.open && chassisMenu.value.item) {
    positionChassisMenu(chassisMenu.value.item);
  }
}
function addItem() {
  if (!canAddItem.value) return;
  form.items.push(blankItem());
}

function removeItem(index) {
  if (form.items.length === 1) {
    form.items.splice(0, 1, blankItem());
    return;
  }
  form.items.splice(index, 1);
}

function onMethodChange() {
  if (isAdvanced.value && form.items.length > 1) form.items.splice(1);
  if (!isAdvanced.value) form.duration = '0,0';
}

function clearForm() {
  form.credit_method = 'old';
  form.buyer_query = '';
  form.buyer_id = null;
  form.buyer_name = '';
  form.buyer_type = '';
  form.sale_date = todayIso();
  form.duration = '0,0';
  form.advance = '0';
  form.advance_mode = 'Cash';
  form.items = [blankItem()];
  buyerSuggestions.value = [];
  buyerOpen.value = false;
  buyerHighlight.value = -1;
  error.value = '';
}

async function submit() {
  error.value = '';
  message.value = '';
  if (!form.buyer_id) {
    error.value = 'Please select a valid buyer from suggestions.';
    return;
  }
  if (isAdvanced.value && durationParts.value.error) {
    error.value = durationParts.value.error;
    return;
  }
  if (isAdvanced.value && durationParts.value.months <= 0 && durationParts.value.days <= 0) {
    error.value = 'Enter a duration for Advanced Separate Finance.';
    return;
  }
  if (advanceExceedsPrice.value) {
    error.value = advanceError.value;
    return;
  }
  saving.value = true;
  try {
    const result = await createCreditSale({
      credit_method: form.credit_method,
      buyer_id: form.buyer_id,
      sale_date: form.sale_date,
      duration: isAdvanced.value ? form.duration : '0,0',
      advance: Number(form.advance) || 0,
      advance_mode: form.advance_mode,
      items: form.items
        .filter((item) => item.chassis_number.trim())
        .map((item) => ({
          chassis_number: item.chassis_number.trim(),
          model: item.model.trim(),
          color: item.color.trim(),
          cash_price: Number(item.cash_price) || 0,
          credit_price: Number(item.credit_price) || 0,
          description: item.description.trim(),
          engine_no: item.engine_no || '',
        })),
    });
    message.value = result.message;
    clearForm();
    await loadStockChassis();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not save the credit sale.';
  } finally {
    saving.value = false;
  }
}

onMounted(async () => {
  form.sale_date = todayIso();
  window.addEventListener('scroll', onChassisMenuReposition, true);
  window.addEventListener('resize', onChassisMenuReposition);
  await loadStockChassis();
});

onBeforeUnmount(() => {
  window.removeEventListener('scroll', onChassisMenuReposition, true);
  window.removeEventListener('resize', onChassisMenuReposition);
});
</script>

<template>
  <div>
    <div class="mb-6">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-invoice-dollar mr-3"></i>Credit Sale Entry</h1>
      <p class="text-gray-600">Old running credit or a separate finance account. Duration, due date, and installment apply to Advanced Separate Finance only.</p>
    </div>

    <p v-if="message" class="mb-4 p-4 bg-green-50 text-green-800 rounded-lg">{{ message }}</p>
    <p v-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>

    <form class="bg-white rounded-xl p-6 card-shadow" @submit.prevent="submit">
      <div class="grid grid-cols-1 md:grid-cols-2 gap-5">
        <div class="md:col-span-2">
          <p class="text-sm font-semibold text-gray-700 mb-2">Credit Method</p>
          <div class="flex flex-wrap gap-6">
            <label class="inline-flex items-center gap-2">
              <input v-model="form.credit_method" type="radio" value="old" @change="onMethodChange" />
              Old Running Credit
            </label>
            <label class="inline-flex items-center gap-2">
              <input v-model="form.credit_method" type="radio" value="advanced" @change="onMethodChange" />
              Advanced Separate Finance
            </label>
          </div>
        </div>

        <div class="relative">
          <label class="block text-sm font-semibold text-gray-700 mb-2">Buyer Name</label>
          <input
            v-model="form.buyer_query"
            @input="onBuyerInput"
            @focus="buyerOpen = buyerSuggestions.length > 0"
            @keydown="onBuyerKeydown"
            placeholder="Search by Name, Phone or CNIC..."
            class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase"
            autocomplete="off"
          />
          <ul
            v-if="buyerOpen"
            ref="buyerListEl"
            class="absolute z-20 mt-1 w-full bg-white border rounded-lg shadow max-h-56 overflow-auto"
          >
            <li v-for="(buyer, index) in buyerSuggestions" :key="buyer.id">
              <button
                type="button"
                class="w-full text-left px-3 py-2 text-sm"
                :class="index === buyerHighlight ? 'bg-blue-50' : 'hover:bg-blue-50'"
                @mouseenter="buyerHighlight = index"
                @mousedown.prevent="selectBuyer(buyer)"
              >
                {{ buyer.name }} | {{ buyer.buyer_type }} | {{ buyer.phone }} | {{ buyer.cnic }}
              </button>
            </li>
          </ul>
        </div>

        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Buyer Type</label>
          <input :value="form.buyer_type" readonly class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-100" />
        </div>

        <div :class="isAdvanced ? '' : 'md:col-span-2'">
          <label class="block text-sm font-semibold text-gray-700 mb-2">Sale Date</label>
          <input v-model="form.sale_date" type="date" class="w-full px-4 py-3 border border-gray-300 rounded-lg" />
        </div>
        <div v-if="isAdvanced">
          <label class="block text-sm font-semibold text-gray-700 mb-2">Due Date</label>
          <input :value="dueDate" type="date" disabled class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-100" />
        </div>

        <div v-if="isAdvanced">
          <label class="block text-sm font-semibold text-gray-700 mb-2">Duration</label>
          <input v-model="form.duration" placeholder="Months,Days (e.g. 1,15)" class="w-full px-4 py-3 border border-gray-300 rounded-lg" />
          <p class="text-sm mt-1" :class="durationParts.error ? 'text-red-600' : 'text-blue-600'">{{ durationHint }}</p>
        </div>
        <div v-if="isAdvanced">
          <label class="block text-sm font-semibold text-gray-700 mb-2">Installment</label>
          <input :value="installmentLabel" readonly class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-50 font-semibold text-green-600" />
        </div>
      </div>

      <div class="mt-8 border border-gray-200 rounded-xl p-4 overflow-visible">
        <h2 class="font-semibold text-gray-800 mb-3">Motorcycle Details</h2>
        <p v-if="stockError" class="mb-3 text-sm text-red-600">{{ stockError }}</p>
        <p v-else-if="stockLoading" class="mb-3 text-sm text-gray-500">Loading in-stock chassis…</p>
        <div class="overflow-x-auto">
          <table class="w-full text-sm">
            <thead>
              <tr class="text-left text-gray-600 border-b">
                <th class="py-2 pr-2">Chassis no</th>
                <th class="py-2 pr-2">Model</th>
                <th class="py-2 pr-2">Color</th>
                <th class="py-2 pr-2">Price</th>
                <th class="py-2 pr-2">Credit Price</th>
                <th class="py-2 pr-2">Description</th>
                <th class="py-2"></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(item, index) in form.items" :key="index" class="border-b align-top">
                <td class="py-2 pr-2">
                  <input
                    :ref="(el) => setChassisInputEl(item, el)"
                    v-model="item.chassis_number"
                    @input="onChassisInput(item)"
                    @focus="onChassisFocus(item)"
                    @blur="onChassisBlur(item)"
                    @keydown="onChassisKeydown(item, $event)"
                    placeholder="Select chassis..."
                    autocomplete="off"
                    class="w-44 px-2 py-2 border rounded uppercase"
                  />
                </td>
                <td class="py-2 pr-2"><input v-model="item.model" placeholder="Model" class="w-36 px-2 py-2 border rounded" /></td>
                <td class="py-2 pr-2"><input v-model="item.color" placeholder="Color" class="w-28 px-2 py-2 border rounded" /></td>
                <td class="py-2 pr-2"><input :value="item.cash_price" readonly class="w-28 px-2 py-2 border rounded bg-gray-50" /></td>
                <td class="py-2 pr-2"><input v-model="item.credit_price" class="w-28 px-2 py-2 border rounded" /></td>
                <td class="py-2 pr-2"><input v-model="item.description" placeholder="Description / Item Details" class="w-48 px-2 py-2 border rounded" /></td>
                <td class="py-2">
                  <button type="button" class="text-red-600 px-2" title="Delete this row" @click="removeItem(index)">Delete</button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <button
          type="button"
          class="mt-4 px-4 py-2 bg-blue-600 text-white rounded-lg disabled:opacity-40"
          :disabled="!canAddItem"
          @click="addItem"
        >Add Another Motorcycle</button>
        <p v-if="isCustomer" class="text-sm text-gray-500 mt-2">Customers can only purchase one motorcycle on credit.</p>
        <p v-else-if="isAdvanced" class="text-sm text-gray-500 mt-2">Advanced Separate Finance handles each motorcycle as an independent account.</p>
        <p v-else-if="!motorcycleRowsComplete" class="text-sm text-amber-700 mt-2">Fill chassis, model, color, price, and credit price before adding another. Description can stay empty.</p>
      </div>

      <div class="mt-6 ml-auto max-w-md border rounded-xl p-4 space-y-3">
        <div class="flex justify-between"><span>Total Credit Amount</span><strong>Rs. {{ formatMoney(totalCredit) }}</strong></div>
        <div class="flex items-center justify-between gap-3">
          <span>Advance / Down Payment</span>
          <div class="flex gap-2">
            <select v-model="form.advance_mode" class="border rounded px-2 py-2">
              <option v-for="mode in ADVANCE_MODES" :key="mode" :value="mode">{{ mode }}</option>
            </select>
            <input
              v-model="form.advance"
              class="w-28 border rounded px-2 py-2 text-right"
              :class="advanceExceedsPrice ? 'border-red-500' : ''"
            />
          </div>
        </div>
        <p v-if="advanceError" class="text-sm text-red-600">{{ advanceError }}</p>
        <div class="flex justify-between text-red-600 font-semibold">
          <span>Net Remaining Balance</span>
          <span>Rs. {{ formatMoney(remaining) }}</span>
        </div>
      </div>

      <div class="mt-6 flex gap-3">
        <button type="submit" :disabled="saving" class="px-6 py-3 bg-green-600 text-white font-semibold rounded-lg disabled:opacity-60">
          {{ saving ? 'Saving...' : 'Save Credit Sale' }}
        </button>
        <button type="button" class="px-6 py-3 bg-gray-200 rounded-lg" @click="clearForm(); message = ''">Clear Form</button>
      </div>
    </form>

    <!-- Fixed overlay so the list is not clipped by the table overflow scroller. -->
    <Teleport to="body">
      <ul
        v-if="chassisMenu.open && openChassisOptions.length"
        ref="chassisListEl"
        class="fixed z-[9999] bg-white border rounded-lg shadow-lg max-h-56 overflow-auto"
        :style="{ top: `${chassisMenu.top}px`, left: `${chassisMenu.left}px`, width: `${chassisMenu.width}px` }"
      >
        <li v-for="(hit, index) in openChassisOptions" :key="hit.chassis">
          <button
            type="button"
            class="w-full text-left px-3 py-2 text-sm"
            :class="index === chassisHighlight ? 'bg-blue-50' : 'hover:bg-blue-50'"
            @mouseenter="chassisHighlight = index"
            @mousedown.prevent="selectChassis(chassisMenu.item, hit)"
          >
            {{ hit.chassis }} | {{ hit.model }} | {{ hit.color }}
          </button>
        </li>
      </ul>
      <p
        v-else-if="chassisMenu.open && !stockLoading"
        class="fixed z-[9999] bg-white border rounded-lg shadow-lg px-3 py-2 text-sm text-gray-500"
        :style="{ top: `${chassisMenu.top}px`, left: `${chassisMenu.left}px`, width: `${chassisMenu.width}px` }"
      >
        {{ stockError || 'No in-stock chassis match.' }}
      </p>
    </Teleport>
  </div>
</template>
