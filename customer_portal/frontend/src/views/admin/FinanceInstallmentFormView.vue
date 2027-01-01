<script setup>
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import {
  getFinanceInstallment, createFinanceInstallment, updateFinanceInstallment,
  searchInstallmentBuyers, getInstallmentAccounts,
} from '../../api/manage';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import { formatMoney, fmtDate } from '../../utils/format';

const PAYMENT_MODES = ['Cash', 'Bank Transfer', 'Credit Card', 'Cheque', 'Online/Other'];
const OLD_CREDIT = 'OLD';
const AMOUNT_FIELDS = [
  { id: 'amount', label: 'Payment Amount' },
  { id: 'penalty', label: 'Penalty (Late)' },
  { id: 'discount', label: 'Discount (Early)' },
];

const route = useRoute();
const router = useRouter();
const isEdit = computed(() => !!route.params.id);

function todayIso() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${d.getFullYear()}-${m}-${day}`;
}

const form = reactive({
  payment_id: '',
  buyer_query: '',
  customer: null,
  buyer_name: '',
  sale: '',
  paid_amount: '0.00',
  penalty_amount: '0.00',
  discount_amount: '0.00',
  payment_date: todayIso(),
  payment_method: 'Cash',
  reference_no: '',
});

const errors = ref({});
const saving = ref(false);
const loading = ref(true);
const loadError = ref('');
const successMessage = ref('');
const accounts = ref([]);
const oldAccounts = ref([]);
const oldCredit = ref({ remaining_amount: 0, ledger_balance: 0, open_sales: 0, has_old_credit: false });
const tableRows = computed(() => [...oldAccounts.value, ...accounts.value]);
const buyerSuggestions = ref([]);
const buyerOpen = ref(false);
const buyerHighlight = ref(-1);
const buyerListEl = ref(null);
const formMessageEl = ref(null);
let buyerTimer = null;

const originalSale = ref('');
const originalPaid = ref(0);
const hydrating = ref(false);
const isOldCredit = computed(() => String(form.sale) === OLD_CREDIT);
const penaltyDiscountEnabled = computed(() => !!form.sale);
const amountField = ref('amount');
const amountFieldOptions = computed(() => (
  penaltyDiscountEnabled.value ? AMOUNT_FIELDS : AMOUNT_FIELDS.filter((field) => field.id === 'amount')
));
const selectedAmountField = computed(() => (
  AMOUNT_FIELDS.find((field) => field.id === amountField.value) || AMOUNT_FIELDS[0]
));
const selectedAmountValue = computed({
  get() {
    if (amountField.value === 'penalty') return form.penalty_amount;
    if (amountField.value === 'discount') return form.discount_amount;
    return form.paid_amount;
  },
  set(value) {
    if (amountField.value === 'penalty') form.penalty_amount = value;
    else if (amountField.value === 'discount') form.discount_amount = value;
    else form.paid_amount = value;
  },
});
const selectedAccount = computed(() => accounts.value.find((row) => String(row.id) === String(form.sale)) || null);
const remaining = computed(() => {
  const current = Number(selectedAccount.value?.remaining_balance || 0);
  if (isEdit.value && String(form.sale) === String(originalSale.value)) {
    return current + Number(originalPaid.value || 0);
  }
  return current;
});
const netReceived = computed(() => {
  const value = Number(selectedAmountValue.value || 0);
  return Number.isFinite(value) ? value : 0;
});

watch(amountField, (field) => {
  if (field !== 'amount') form.paid_amount = '0.00';
  if (field !== 'penalty') form.penalty_amount = '0.00';
  if (field !== 'discount') form.discount_amount = '0.00';
});

function resetAmountFields() {
  form.paid_amount = '0.00';
  form.penalty_amount = '0.00';
  form.discount_amount = '0.00';
  amountField.value = 'amount';
}

watch(penaltyDiscountEnabled, (enabled) => {
  if (!enabled) amountField.value = 'amount';
});

function showFormError(message) {
  loadError.value = message;
  nextTick(() => {
    formMessageEl.value?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
  });
}

function onBuyerInput() {
  form.buyer_query = form.buyer_query.toUpperCase();
  form.customer = null;
  form.buyer_name = '';
  form.sale = '';
  accounts.value = [];
  oldAccounts.value = [];
  oldCredit.value = { remaining_amount: 0, ledger_balance: 0, open_sales: 0, has_old_credit: false };
  resetAmountFields();
  successMessage.value = '';
  clearTimeout(buyerTimer);
  buyerTimer = setTimeout(async () => {
    if (!form.buyer_query.trim()) {
      buyerSuggestions.value = [];
      buyerOpen.value = false;
      buyerHighlight.value = -1;
      return;
    }
    const data = await searchInstallmentBuyers(form.buyer_query.trim());
    buyerSuggestions.value = data.buyers || [];
    buyerOpen.value = buyerSuggestions.value.length > 0;
    buyerHighlight.value = buyerSuggestions.value.length ? 0 : -1;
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

async function loadAccounts(customerId, includeSaleId) {
  const data = await getInstallmentAccounts(customerId, includeSaleId);
  accounts.value = data.accounts || [];
  oldAccounts.value = data.old_accounts || [];
  oldCredit.value = data.old_credit || { remaining_amount: 0, ledger_balance: 0, open_sales: 0, has_old_credit: false };
}

async function selectBuyer(buyer) {
  form.customer = buyer.id;
  form.buyer_name = buyer.name;
  form.buyer_query = buyer.name;
  buyerOpen.value = false;
  buyerHighlight.value = -1;
  form.sale = OLD_CREDIT;
  resetAmountFields();
  successMessage.value = '';
  await loadAccounts(buyer.id);
}

function onAccountChange(previousSale = '') {
  if (isOldCredit.value) {
    form.penalty_amount = Number(form.penalty_amount || 0).toFixed(2);
    form.discount_amount = Number(form.discount_amount || 0).toFixed(2);
    const switchedFromFinance = previousSale && previousSale !== OLD_CREDIT;
    if (!isEdit.value && switchedFromFinance && !Number(form.paid_amount)) {
      form.paid_amount = '0.00';
    }
    return;
  }
  const account = selectedAccount.value;
  form.penalty_amount = '0.00';
  form.discount_amount = '0.00';
  if (!account) {
    form.paid_amount = '0.00';
    return;
  }
  form.customer = account.customer_id;
  if (isEdit.value && String(form.sale) === String(originalSale.value)) {
    return;
  }
  const suggested = Number(account.installment_amount || 0);
  if (suggested > 0) {
    form.paid_amount = suggested.toFixed(2);
  } else if (!Number(form.paid_amount)) {
    form.paid_amount = '0.00';
  }
}

watch(() => form.sale, (next, prev) => {
  if (hydrating.value) return;
  onAccountChange(prev);
});

function selectAccountFromTable(account) {
  form.sale = account.kind === 'old' ? OLD_CREDIT : String(account.id);
}

function rowSelected(account) {
  if (account.kind === 'old') return isOldCredit.value;
  return String(form.sale) === String(account.id);
}

onMounted(async () => {
  try {
    if (isEdit.value) {
      hydrating.value = true;
      const data = await getFinanceInstallment(route.params.id);
      form.payment_id = data.payment_id || '';
      form.customer = data.customer;
      form.buyer_name = data.customer_name || '';
      form.buyer_query = data.customer_name || '';
      originalSale.value = data.sale ? String(data.sale) : '';
      originalPaid.value = Number(data.paid_amount || 0) - Number(data.penalty_amount || 0) + Number(data.discount_amount || 0);
      form.sale = originalSale.value;
      form.paid_amount = Number(data.paid_amount || 0).toFixed(2);
      form.penalty_amount = Number(data.penalty_amount || 0).toFixed(2);
      form.discount_amount = Number(data.discount_amount || 0).toFixed(2);
      if (Number(data.penalty_amount || 0) > 0) amountField.value = 'penalty';
      else if (Number(data.discount_amount || 0) > 0) amountField.value = 'discount';
      else amountField.value = 'amount';
      form.payment_date = data.payment_date ? String(data.payment_date).slice(0, 10) : todayIso();
      form.payment_method = data.payment_method || 'Cash';
      form.reference_no = data.reference_no || '';
      if (form.customer) {
        await loadAccounts(form.customer, form.sale);
      }
    }
  } catch (e) {
    loadError.value = e.response?.data?.detail || 'Could not load installment data.';
  } finally {
    hydrating.value = false;
    loading.value = false;
  }
});

async function submit() {
  errors.value = {};
  loadError.value = '';
  successMessage.value = '';
  if (!form.customer) {
    showFormError('Invalid Buyer selected.');
    return;
  }
  if (!form.sale) {
    showFormError('Please select a finance account.');
    return;
  }
  const entered = Number(selectedAmountValue.value);
  if (!Number.isFinite(entered) || entered <= 0) {
    const label = amountField.value === 'penalty' ? 'penalty' : amountField.value === 'discount' ? 'discount' : 'amount';
    showFormError(`Please enter a valid ${label}.`);
    return;
  }
  const amount = amountField.value === 'amount' ? entered : 0;
  const penalty = amountField.value === 'penalty' ? entered : 0;
  const discount = amountField.value === 'discount' ? entered : 0;
  const reduction = amount || discount;
  if (!isOldCredit.value && selectedAccount.value && reduction > remaining.value + 0.01) {
    const label = discount > 0 ? 'Discount' : 'Payment amount';
    showFormError(`${label} exceeds the remaining balance (Rs. ${formatMoney(remaining.value)}).`);
    return;
  }

  saving.value = true;
  const payload = isOldCredit.value
    ? {
        payment_kind: 'old',
        payment_field: amountField.value,
        customer: form.customer,
        paid_amount: amount,
        penalty_amount: penalty,
        discount_amount: discount,
        payment_date: form.payment_date,
        payment_method: form.payment_method,
        reference_no: form.reference_no,
      }
    : {
        customer: form.customer,
        sale: Number(form.sale),
        paid_amount: amount,
        penalty_amount: penalty,
        discount_amount: discount,
        payment_date: form.payment_date,
        payment_method: form.payment_method,
        reference_no: form.reference_no,
      };
  try {
    if (isEdit.value) {
      await updateFinanceInstallment(route.params.id, payload);
      router.push({ name: 'admin-manage-finance-installments' });
      return;
    }
    const saved = await createFinanceInstallment(payload);
    if (isOldCredit.value) {
      successMessage.value = `${selectedAmountField.value.label} #${saved.id} recorded. Remaining ledger balance Rs. ${formatMoney(saved.ledger_balance)}.`;
      form.buyer_query = '';
      form.customer = null;
      form.buyer_name = '';
      form.sale = '';
      accounts.value = [];
      oldAccounts.value = [];
      oldCredit.value = { remaining_amount: 0, ledger_balance: 0, open_sales: 0, has_old_credit: false };
      resetAmountFields();
      form.reference_no = '';
      form.payment_method = 'Cash';
      form.payment_date = todayIso();
      return;
    }
    router.push({ name: 'admin-manage-finance-installments' });
  } catch (e) {
    const data = e.response?.data || {};
    errors.value = data;
    showFormError(data.detail || 'Could not save the installment.');
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div>
    <div class="mb-8">
      <router-link :to="{ name: 'admin-manage-finance-installments' }" class="text-blue-500 hover:text-blue-600 mb-4 inline-flex items-center">
        <i class="fas fa-arrow-left mr-2"></i>Back
      </router-link>
      <h1 class="text-3xl font-bold text-gray-800 mb-2">
        <i class="fas fa-hand-holding-usd mr-3"></i>{{ isEdit ? 'Edit Installment' : 'Installment Recovery' }}
      </h1>
      <p class="text-gray-600">Record a payment against Old Running Credit or the buyer's active finance account.</p>
    </div>

    <LoadingSpinner v-if="loading" />

    <div v-else class="grid grid-cols-1 xl:grid-cols-3 gap-6">
      <form class="xl:col-span-2 bg-white rounded-xl p-8 card-shadow" novalidate @submit.prevent="submit">
        <p v-if="loadError" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ loadError }}</p>
        <p v-if="successMessage" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg">{{ successMessage }}</p>

        <div v-if="isEdit" class="mb-6">
          <label class="block text-sm font-semibold text-gray-700 mb-2">Payment ID</label>
          <input :value="form.payment_id" readonly class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-100" />
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-6">
          <div class="relative">
            <label class="block text-sm font-semibold text-gray-700 mb-2">Buyer Name <span class="text-red-500">*</span></label>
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
            <label class="block text-sm font-semibold text-gray-700 mb-2">Finance Account <span class="text-red-500">*</span></label>
            <select
              v-model="form.sale"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg"
              :disabled="!form.customer"
              @change="onAccountChange"
            >
              <option value="">-- Select --</option>
              <option v-if="form.customer && !isEdit" :value="OLD_CREDIT">--- OLD RUNNING CREDIT ---</option>
              <option v-for="account in accounts" :key="account.id" :value="String(account.id)">
                {{ account.label }}
              </option>
            </select>
            <p v-if="form.customer && !accounts.length" class="text-xs text-amber-700 mt-1">
              This buyer has no active finance account. Old Running Credit can still be paid.
            </p>
            <p v-else-if="form.customer && !isOldCredit" class="text-xs text-amber-700 mt-1">
              Penalty and discount can be added to this advanced finance account, one field at a time.
            </p>
          </div>

          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Payment Field</label>
            <select
              v-model="amountField"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg"
            >
              <option v-for="field in amountFieldOptions" :key="field.id" :value="field.id">
                {{ field.label }}
              </option>
            </select>
            <p v-if="form.customer && !penaltyDiscountEnabled" class="text-xs text-gray-500 mt-1">
              Select an account to add amount, penalty, or discount.
            </p>
          </div>

          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">
              {{ selectedAmountField.label }}
              <span class="text-red-500">*</span>
            </label>
            <input
              v-model="selectedAmountValue"
              type="number"
              step="0.01"
              min="0"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg font-semibold"
            />
            <p class="text-xs text-gray-500 mt-1">
              Submit one field at a time: amount, penalty, or discount.
            </p>
          </div>

          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Net Received</label>
            <input
              :value="netReceived.toFixed(2)"
              readonly
              class="w-full px-4 py-3 border border-gray-200 rounded-lg bg-gray-100 font-bold text-green-600 text-lg"
            />
          </div>

          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Date</label>
            <input v-model="form.payment_date" type="date" class="w-full px-4 py-3 border border-gray-300 rounded-lg" />
          </div>

          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Payment Mode</label>
            <select v-model="form.payment_method" class="w-full px-4 py-3 border border-gray-300 rounded-lg">
              <option v-for="mode in PAYMENT_MODES" :key="mode" :value="mode">{{ mode }}</option>
            </select>
          </div>

          <div class="md:col-span-2">
            <label class="block text-sm font-semibold text-gray-700 mb-2">Reference/Notes</label>
            <input
              v-model="form.reference_no"
              placeholder="Check #, Txn ID, or remarks..."
              class="w-full px-4 py-3 border border-gray-300 rounded-lg"
            />
          </div>
        </div>

        <div ref="formMessageEl" class="mt-8">
          <p v-if="loadError" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ loadError }}</p>
          <p v-if="successMessage" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg">{{ successMessage }}</p>
        </div>

        <div class="flex justify-end space-x-4 pt-6 border-t border-gray-100">
          <router-link :to="{ name: 'admin-manage-finance-installments' }" class="px-6 py-3 bg-gray-200 text-gray-700 font-semibold rounded-lg hover:bg-gray-300 transition">
            Cancel
          </router-link>
          <button type="submit" :disabled="saving" class="px-6 py-3 bg-gradient-to-r from-blue-500 to-blue-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all disabled:opacity-60">
            <i class="fas fa-check mr-2"></i>{{ saving ? 'Saving...' : (isEdit ? 'Save' : 'Submit Payment') }}
          </button>
        </div>
      </form>

      <div class="space-y-6">
        <div class="bg-white rounded-xl p-6 card-shadow">
          <h2 class="text-lg font-semibold text-gray-800 mb-4">Selected Account Details</h2>
          <dl class="space-y-2 text-sm">
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Sale ID</dt><dd class="font-semibold text-gray-800">{{ isOldCredit ? 'OLD RUNNING CREDIT' : (selectedAccount?.sale_id || '-') }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Account Type</dt><dd class="font-semibold text-gray-800">{{ isOldCredit ? 'Old Running Credit' : (selectedAccount ? 'Advanced Separate Finance' : '-') }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Motorcycle</dt><dd class="font-semibold text-gray-800">{{ selectedAccount?.model || '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Chassis No</dt><dd class="font-semibold text-gray-800">{{ selectedAccount?.chassis_no || '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Engine No</dt><dd class="font-semibold text-gray-800">{{ selectedAccount?.engine_no || '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Sale Date</dt><dd class="font-semibold text-gray-800">{{ selectedAccount ? fmtDate(selectedAccount.sale_date) : '-' }}</dd></div>
            <div v-if="!isOldCredit" class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Due Date</dt><dd class="font-semibold" :class="selectedAccount?.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ selectedAccount ? fmtDate(selectedAccount.due_date) : '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Credit Amount</dt><dd class="font-semibold text-gray-800">{{ selectedAccount ? `Rs. ${formatMoney(selectedAccount.credit_price)}` : '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Paid Amount</dt><dd class="font-semibold text-gray-800">{{ selectedAccount ? `Rs. ${formatMoney(selectedAccount.paid_amount)}` : '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Remaining</dt><dd class="font-semibold text-gray-800">{{ isOldCredit ? `Rs. ${formatMoney(oldCredit.remaining_amount)}` : (selectedAccount ? `Rs. ${formatMoney(selectedAccount.remaining_balance)}` : '-') }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Ledger Balance</dt><dd class="font-semibold text-gray-800">{{ isOldCredit ? `Rs. ${formatMoney(oldCredit.ledger_balance)}` : '-' }}</dd></div>
            <div v-if="!isOldCredit" class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Installment</dt><dd class="font-semibold text-gray-800">{{ selectedAccount ? `Rs. ${formatMoney(selectedAccount.installment_amount)}` : '-' }}</dd></div>
            <div class="flex justify-between gap-4"><dt class="text-gray-500 font-semibold">Status</dt><dd class="font-semibold" :class="selectedAccount?.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ isOldCredit ? (oldCredit.open_sales ? 'OPEN' : 'NONE') : (selectedAccount?.status || '-') }}</dd></div>
          </dl>
        </div>
      </div>

      <div class="xl:col-span-3 bg-white rounded-xl p-6 card-shadow">
        <h2 class="text-lg font-semibold text-gray-800 mb-4">Customer's Active Finance Accounts</h2>
        <div class="overflow-x-auto">
          <table class="w-full">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Sale ID</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Motorcycle</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Chassis No</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Engine No</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Sale Date</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Due Date</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Credit Amt</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Paid</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Remaining</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Status</th>
              </tr>
            </thead>
            <tbody>
              <tr
                v-for="account in tableRows"
                :key="account.id"
                class="border-b border-gray-100 hover:bg-gray-50 cursor-pointer"
                :class="rowSelected(account) ? 'bg-blue-50' : ''"
                @click="selectAccountFromTable(account)"
              >
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ account.sale_id }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ account.model || '-' }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ account.chassis_no || '-' }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ account.engine_no || 'N/A' }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ fmtDate(account.sale_date) }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-600'">{{ fmtDate(account.due_date) }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ formatMoney(account.credit_price) }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ formatMoney(account.paid_amount) }}</td>
                <td class="py-3 px-3 text-sm" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ formatMoney(account.remaining_balance) }}</td>
                <td class="py-3 px-3 text-sm font-semibold" :class="account.status === 'OVERDUE' ? 'text-red-600' : 'text-gray-800'">{{ account.status }}</td>
              </tr>
              <tr v-if="!tableRows.length">
                <td colspan="10" class="py-8 text-center text-gray-500">
                  {{ form.customer ? 'This buyer has no active old running credit or finance account.' : 'Select a buyer to load credit accounts.' }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>
