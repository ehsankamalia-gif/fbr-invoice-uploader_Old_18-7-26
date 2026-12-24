<script setup>
import { computed, nextTick, onMounted, reactive, ref } from 'vue';
import { getSpareLedgerEntry, createSpareLedgerEntry } from '../../api/admin';
import { fmt } from '../../utils/format';

function todayIso() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

const form = reactive({
  trans_type: 'CREDIT',
  cash_type: 'HARD_CASH',
  amount: '',
  txn_date: todayIso(),
  reference_number: '',
  description: '',
});

const saving = ref(false);
const message = ref('');
const error = ref('');
const balance = ref(0);
const recent = ref([]);
const amountEl = ref(null);

const isCredit = computed(() => form.trans_type === 'CREDIT');

function money(value) {
  return `Rs. ${fmt(value)}`;
}

async function load() {
  try {
    const data = await getSpareLedgerEntry();
    balance.value = data.balance || 0;
    recent.value = data.recent || [];
    if (data.today) form.txn_date = data.today;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load spare ledger.';
  }
}

function setType(type) {
  form.trans_type = type;
  if (type === 'DEBIT') form.cash_type = 'HARD_CASH';
  nextTick(() => amountEl.value?.focus());
}

function onAmountKey(event) {
  if (event.key === 'Enter') {
    event.preventDefault();
    document.getElementById('spare-ref')?.focus();
  }
}

function onEnterNext(event, nextId) {
  if (event.key !== 'Enter') return;
  event.preventDefault();
  if (nextId === 'save') submit();
  else document.getElementById(nextId)?.focus();
}

function resetAmounts() {
  form.amount = '';
  form.reference_number = '';
  form.description = '';
  nextTick(() => {
    amountEl.value?.focus();
    amountEl.value?.select?.();
  });
}

async function submit() {
  error.value = '';
  message.value = '';
  const amount = Number(form.amount);
  if (!Number.isFinite(amount) || amount <= 0) {
    error.value = 'Type an amount greater than zero.';
    amountEl.value?.focus();
    return;
  }
  saving.value = true;
  try {
    const data = await createSpareLedgerEntry({
      trans_type: form.trans_type,
      cash_type: form.cash_type,
      amount,
      txn_date: form.txn_date,
      reference_number: form.reference_number.trim(),
      description: form.description.trim(),
    });
    message.value = data.message;
    balance.value = data.balance;
    recent.value = data.recent || [];
    resetAmounts();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not save this amount.';
  } finally {
    saving.value = false;
  }
}

onMounted(() => {
  load();
  nextTick(() => amountEl.value?.focus());
});
</script>

<template>
  <div class="spare-entry">
    <div class="mb-6">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-rupee-sign mr-3"></i>Spare Parts Amount</h1>
      <p class="text-gray-600">Type the amount, press Enter, save. Ready for the next entry immediately.</p>
    </div>

    <div class="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
      <div class="bg-white rounded-xl p-4 card-shadow border-l-4 border-blue-500">
        <p class="text-xs font-bold uppercase tracking-wide text-gray-500">Current balance</p>
        <p class="text-2xl font-extrabold text-blue-700">{{ money(balance) }}</p>
      </div>
      <div class="bg-white rounded-xl p-4 card-shadow">
        <p class="text-xs font-bold uppercase tracking-wide text-gray-500">Tip</p>
        <p class="text-sm text-gray-700 mt-1">Enter moves to the next box. After save, amount is focused again.</p>
      </div>
      <div class="bg-white rounded-xl p-4 card-shadow">
        <p class="text-xs font-bold uppercase tracking-wide text-gray-500">Same book</p>
        <p class="text-sm text-gray-700 mt-1">Saves to the spare ledger used by Transactions and Monthly Report.</p>
      </div>
    </div>

    <p v-if="message" class="mb-4 p-4 bg-green-50 text-green-800 rounded-lg font-semibold">{{ message }}</p>
    <p v-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>

    <form class="bg-white rounded-2xl p-6 card-shadow" @submit.prevent="submit">
      <div class="grid grid-cols-2 gap-3 mb-5">
        <button type="button" class="type-btn in" :class="{ on: isCredit }" @click="setType('CREDIT')">
          Money In
          <small>Credit / Deposit</small>
        </button>
        <button type="button" class="type-btn out" :class="{ on: !isCredit }" @click="setType('DEBIT')">
          Spare Order
          <small>Debit / Out</small>
        </button>
      </div>

      <div v-if="isCredit" class="grid grid-cols-2 gap-3 mb-5">
        <button type="button" class="src-btn" :class="{ on: form.cash_type === 'HARD_CASH' }" @click="form.cash_type = 'HARD_CASH'">Hard Cash</button>
        <button type="button" class="src-btn" :class="{ on: form.cash_type === 'BANK' }" @click="form.cash_type = 'BANK'">Bank</button>
      </div>
      <p v-else class="mb-5 text-sm font-semibold text-orange-700">Source: Spare Part Order</p>

      <label class="block text-sm font-semibold text-gray-700 mb-2">Amount</label>
      <input
        ref="amountEl"
        v-model="form.amount"
        type="number"
        min="0"
        step="0.01"
        inputmode="decimal"
        placeholder="0.00"
        class="amount-box"
        @keydown="onAmountKey"
      />

      <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mt-5">
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Date</label>
          <input v-model="form.txn_date" type="date" class="w-full px-4 py-3 border rounded-lg" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Reference</label>
          <input id="spare-ref" v-model="form.reference_number" placeholder="Optional" class="w-full px-4 py-3 border rounded-lg" @keydown="onEnterNext($event, 'spare-desc')" />
        </div>
        <div>
          <label class="block text-sm font-semibold text-gray-700 mb-2">Description</label>
          <input id="spare-desc" v-model="form.description" placeholder="Optional" class="w-full px-4 py-3 border rounded-lg" @keydown="onEnterNext($event, 'save')" />
        </div>
      </div>

      <div class="mt-6 flex flex-wrap gap-3">
        <button type="submit" :disabled="saving" class="px-6 py-3 bg-green-600 text-white font-semibold rounded-lg disabled:opacity-60">
          {{ saving ? 'Saving…' : 'Save & next' }}
        </button>
        <button type="button" class="px-6 py-3 bg-gray-200 rounded-lg" @click="resetAmounts(); message = ''; error = ''">Clear amount</button>
      </div>
    </form>

    <div class="mt-8 bg-white rounded-xl p-6 card-shadow">
      <h2 class="font-semibold text-gray-800 mb-3">Just saved</h2>
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="text-left text-gray-500 border-b">
              <th class="py-2">Sr.</th>
              <th class="py-2">Type</th>
              <th class="py-2">Amount</th>
              <th class="py-2">Source</th>
              <th class="py-2">Reference</th>
              <th class="py-2">Description</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in recent" :key="row.id" class="border-b border-gray-100">
              <td class="py-2 text-gray-500">{{ index + 1 }}</td>
              <td class="py-2 font-semibold" :class="row.trans_type === 'CREDIT' ? 'text-green-700' : 'text-red-600'">
                {{ row.trans_type === 'CREDIT' ? 'In' : 'Order' }}
              </td>
              <td class="py-2 font-bold">{{ money(row.amount) }}</td>
              <td class="py-2">{{ row.cash_type_display }}</td>
              <td class="py-2">{{ row.reference_number || '—' }}</td>
              <td class="py-2">{{ row.description || '—' }}</td>
            </tr>
            <tr v-if="!recent.length">
              <td colspan="6" class="py-8 text-center text-gray-500">No spare amounts yet. Save the first one above.</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
</template>

<style scoped>
.amount-box {
  width: 100%;
  font-size: 2.4rem;
  font-weight: 800;
  letter-spacing: 0.02em;
  padding: 0.85rem 1rem;
  border: 2px solid #cbd5e1;
  border-radius: 1rem;
  color: #0f172a;
}
.amount-box:focus { outline: none; border-color: #2563eb; box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.15); }
.type-btn, .src-btn {
  display: flex; flex-direction: column; align-items: flex-start;
  padding: 0.9rem 1rem; border-radius: 0.9rem; border: 2px solid #e2e8f0;
  background: #fff; font-weight: 800; text-align: left;
}
.type-btn small { font-weight: 600; color: #64748b; }
.type-btn.in.on { border-color: #16a34a; background: #f0fdf4; color: #166534; }
.type-btn.out.on { border-color: #dc2626; background: #fef2f2; color: #991b1b; }
.src-btn.on { border-color: #2563eb; background: #eff6ff; color: #1d4ed8; }
</style>
