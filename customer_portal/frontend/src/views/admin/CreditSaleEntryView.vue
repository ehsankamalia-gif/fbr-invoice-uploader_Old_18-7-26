<script setup>
import { computed, onMounted, reactive, ref } from 'vue';
import { searchCreditBuyers, searchCreditChassis, createCreditSale } from '../../api/creditSale';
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
    description: '', engine_no: '', suggestions: [], open: false,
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
const saving = ref(false);
const message = ref('');
const error = ref('');
let buyerTimer = null;
const chassisTimers = new Map();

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
const canAddItem = computed(() => !isAdvanced.value && !isCustomer.value);

const totalCredit = computed(() => form.items.reduce((sum, item) => sum + (Number(item.credit_price) || 0), 0));
const remaining = computed(() => totalCredit.value - (Number(form.advance) || 0));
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
      return;
    }
    const data = await searchCreditBuyers(form.buyer_query.trim());
    buyerSuggestions.value = data.buyers;
    buyerOpen.value = data.buyers.length > 0;
  }, 200);
}

function selectBuyer(buyer) {
  form.buyer_id = buyer.id;
  form.buyer_name = buyer.name;
  form.buyer_query = buyer.name;
  form.buyer_type = buyer.buyer_type;
  buyerOpen.value = false;
  if (buyer.buyer_type === 'Customer' && form.items.length > 1) {
    form.items.splice(1);
  }
}

function onChassisInput(item) {
  item.chassis_number = item.chassis_number.toUpperCase();
  clearTimeout(chassisTimers.get(item));
  const timer = setTimeout(async () => {
    if (!item.chassis_number.trim()) {
      item.suggestions = [];
      item.open = false;
      return;
    }
    const data = await searchCreditChassis(item.chassis_number.trim());
    item.suggestions = data.chassis;
    item.open = data.chassis.length > 0;
  }, 200);
  chassisTimers.set(item, timer);
}

function selectChassis(item, hit) {
  item.chassis_number = hit.chassis;
  if (!item.model.trim()) item.model = hit.model;
  if (!item.color.trim()) item.color = hit.color;
  if (!item.cash_price || item.cash_price === '0.00' || Number(item.cash_price) === 0) {
    item.cash_price = Number(hit.cash_price || 0).toFixed(2);
  }
  if (!item.credit_price || item.credit_price === '0.00' || Number(item.credit_price) === 0) {
    item.credit_price = Number(hit.cash_price || 0).toFixed(2);
  }
  item.engine_no = hit.engine_no || '';
  item.open = false;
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
  error.value = '';
}

async function submit() {
  error.value = '';
  message.value = '';
  if (!form.buyer_id) {
    error.value = 'Please select a valid buyer from suggestions.';
    return;
  }
  if (durationParts.value.error) {
    error.value = durationParts.value.error;
    return;
  }
  saving.value = true;
  try {
    const result = await createCreditSale({
      credit_method: form.credit_method,
      buyer_id: form.buyer_id,
      sale_date: form.sale_date,
      duration: form.duration,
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
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not save the credit sale.';
  } finally {
    saving.value = false;
  }
}

onMounted(() => {
  form.sale_date = todayIso();
});
</script>

<template>
  <div>
    <div class="mb-6">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-invoice-dollar mr-3"></i>Credit Sale Entry</h1>
      <p class="text-gray-600">Same entry as the desktop credit sale screen: old running credit or a separate finance account.</p>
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
            placeholder="Search by Name, Phone or CNIC..."
            class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase"
            autocomplete="off"
          />
          <ul v-if="buyerOpen" class="absolute z-20 mt-1 w-full bg-white border rounded-lg shadow max-h-56 overflow-auto">
            <li v-for="buyer in buyerSuggestions" :key="buyer.id">
              <button type="button" class="w-full text-left px-3 py-2 hover:bg-blue-50 text-sm" @mousedown.prevent="selectBuyer(buyer)">
                {{ buyer.name }} | {{ buyer.buyer_type }} | {{ buyer.phone }} | {{ buyer.cnic }}
              </button>
            </li>
          </ul>
        </div>

        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Buyer Type</label>
          <input :value="form.buyer_type" readonly class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-100" />
        </div>

        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Sale Date</label>
          <input v-model="form.sale_date" type="date" class="w-full px-4 py-3 border border-gray-300 rounded-lg" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Due Date (Advanced)</label>
          <input :value="dueDate" type="date" disabled class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-100" />
        </div>

        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Duration</label>
          <input v-model="form.duration" placeholder="Months,Days (e.g. 1,15)" class="w-full px-4 py-3 border border-gray-300 rounded-lg" />
          <p class="text-sm mt-1" :class="durationParts.error ? 'text-red-600' : 'text-blue-600'">{{ durationHint }}</p>
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Installment</label>
          <input :value="installmentLabel" readonly class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-50 font-semibold text-green-600" />
        </div>
      </div>

      <div class="mt-8 border border-gray-200 rounded-xl p-4">
        <h2 class="font-semibold text-gray-800 mb-3">Motorcycle Details</h2>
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
                <td class="py-2 pr-2 relative">
                  <input v-model="item.chassis_number" @input="onChassisInput(item)" placeholder="Chassis Number" class="w-40 px-2 py-2 border rounded uppercase" />
                  <ul v-if="item.open" class="absolute z-20 mt-1 w-72 bg-white border rounded shadow max-h-48 overflow-auto">
                    <li v-for="hit in item.suggestions" :key="hit.chassis">
                      <button type="button" class="w-full text-left px-3 py-2 hover:bg-blue-50" @mousedown.prevent="selectChassis(item, hit)">
                        {{ hit.chassis }} | {{ hit.model }} | {{ hit.color }}
                      </button>
                    </li>
                  </ul>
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
      </div>

      <div class="mt-6 ml-auto max-w-md border rounded-xl p-4 space-y-3">
        <div class="flex justify-between"><span>Total Credit Amount</span><strong>Rs. {{ formatMoney(totalCredit) }}</strong></div>
        <div class="flex items-center justify-between gap-3">
          <span>Advance / Down Payment</span>
          <div class="flex gap-2">
            <select v-model="form.advance_mode" class="border rounded px-2 py-2">
              <option v-for="mode in ADVANCE_MODES" :key="mode" :value="mode">{{ mode }}</option>
            </select>
            <input v-model="form.advance" class="w-28 border rounded px-2 py-2 text-right" />
          </div>
        </div>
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
  </div>
</template>
