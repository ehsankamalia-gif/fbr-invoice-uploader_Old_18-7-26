<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { getBankStatement } from '../../api/admin';
import { formatMoney, fmtDateTime } from '../../utils/format';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';

const loading = ref(true);
const refreshing = ref(false);
const error = ref('');
const data = ref(null);

const mode = ref('combined');
const customerId = ref('');
const partySearch = ref('');
const fromDate = ref('');
const toDate = ref('');
const partyType = ref('all');
const account = ref('all');
const search = ref('');

const parties = computed(() => data.value?.parties || []);
const filteredParties = computed(() => {
  const needle = partySearch.value.trim().toLowerCase();
  if (!needle) return parties.value;
  return parties.value.filter((party) => {
    const haystack = [party.name, party.phone, party.cnic, party.business_name, party.party_type].join(' ').toLowerCase();
    return haystack.includes(needle);
  });
});

const rows = computed(() => data.value?.rows || []);
const isIndividual = computed(() => mode.value === 'individual');
const needsParty = computed(() => isIndividual.value && !customerId.value);

const title = computed(() => {
  if (isIndividual.value && data.value?.party) {
    return `${data.value.party.party_type} Bank Statement — ${data.value.party.name}`;
  }
  return 'Combined Bank Statement';
});

const subtitle = computed(() => {
  if (isIndividual.value && data.value?.party) {
    const party = data.value.party;
    return [party.party_type, party.phone || '-', party.cnic || '-', party.business_name].filter(Boolean).join(' | ');
  }
  return 'Every old running credit and advance finance transaction for all customers and dealers.';
});

function queryParams() {
  const params = {
    mode: mode.value,
    party_type: partyType.value,
    account: account.value,
  };
  if (isIndividual.value && customerId.value) params.customer_id = customerId.value;
  if (fromDate.value) params.from_date = fromDate.value;
  if (toDate.value) params.to_date = toDate.value;
  if (search.value.trim()) params.search = search.value.trim();
  return params;
}

async function load() {
  error.value = '';
  try {
    data.value = await getBankStatement(queryParams());
  } catch (e) {
    error.value = e.response?.data?.detail || 'Could not load the bank statement.';
  } finally {
    loading.value = false;
    refreshing.value = false;
  }
}

function refresh() {
  refreshing.value = true;
  load();
}

function applyFilters() {
  loading.value = true;
  load();
}

function resetFilters() {
  fromDate.value = '';
  toDate.value = '';
  partyType.value = 'all';
  account.value = 'all';
  search.value = '';
  partySearch.value = '';
  applyFilters();
}

function setMode(next) {
  if (mode.value === next) return;
  mode.value = next;
  applyFilters();
}

function money(value) {
  return `Rs. ${formatMoney(value)}`;
}

function printStatement() {
  window.print();
}

function csvCell(value) {
  const text = String(value ?? '');
  if (/[",\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
  return text;
}

function exportCsv() {
  const headers = [
    'Serial Number', 'Date', 'Description', 'Credit', 'Debit', 'Balance',
    'Customer / Dealer', 'Type', 'Account', 'Chassis', 'Reference', 'Party Balance',
  ];
  const lines = [headers.map(csvCell).join(',')];
  lines.push([
    '', '', 'Opening Balance', '', '', data.value?.opening_balance ?? 0,
    '', '', '', '', '', '',
  ].map(csvCell).join(','));
  for (const row of rows.value) {
    lines.push([
      row.serial,
      fmtDateTime(row.date),
      row.description,
      row.credit,
      row.debit,
      row.balance,
      row.customer_name,
      row.party_type,
      row.account,
      row.chassis,
      row.reference,
      row.party_balance,
    ].map(csvCell).join(','));
  }
  lines.push([
    '', '', 'Closing Balance', data.value?.total_credit ?? 0, data.value?.total_debit ?? 0,
    data.value?.closing_balance ?? 0, '', '', '', '', '', '',
  ].map(csvCell).join(','));
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  const stamp = new Date().toISOString().slice(0, 10);
  const name = isIndividual.value && data.value?.party
    ? `bank-statement-${data.value.party.name.replace(/\s+/g, '-')}-${stamp}.csv`
    : `combined-bank-statement-${stamp}.csv`;
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}

watch(customerId, () => {
  if (isIndividual.value) applyFilters();
});

let previousInvoicePageMedia = null;

onMounted(() => {
  document.body.classList.add('bank-statement-page');
  const pageStyle = document.getElementById('honda-print-page-invoice');
  if (pageStyle) {
    previousInvoicePageMedia = pageStyle.media;
    pageStyle.media = 'not all';
  }
  load();
});

onUnmounted(() => {
  document.body.classList.remove('bank-statement-page');
  const pageStyle = document.getElementById('honda-print-page-invoice');
  if (pageStyle && previousInvoicePageMedia != null) {
    pageStyle.media = previousInvoicePageMedia;
  }
});
</script>

<template>
  <div>
    <div class="mb-6 flex flex-col lg:flex-row lg:items-start lg:justify-between gap-4 no-print">
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2">
          <i class="fas fa-receipt mr-3"></i>Bank Statement
        </h1>
        <p class="text-gray-600">Individual customer or dealer statements, and one combined statement of every transaction.</p>
      </div>
      <div class="flex flex-wrap gap-2">
        <button
          type="button"
          class="inline-flex items-center px-4 py-2 bg-white border border-gray-200 rounded-lg text-gray-700 hover:bg-gray-50"
          :disabled="refreshing"
          @click="refresh"
        >
          <i class="fas fa-sync-alt mr-2" :class="{ 'fa-spin': refreshing }"></i>
          {{ refreshing ? 'Refreshing...' : 'Refresh' }}
        </button>
        <button
          type="button"
          class="inline-flex items-center px-4 py-2 bg-white border border-gray-200 rounded-lg text-gray-700 hover:bg-gray-50"
          :disabled="needsParty || !rows.length"
          @click="exportCsv"
        >
          <i class="fas fa-file-csv mr-2"></i>Export CSV
        </button>
        <button
          type="button"
          class="inline-flex items-center px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700"
          :disabled="needsParty"
          @click="printStatement"
        >
          <i class="fas fa-print mr-2"></i>Print
        </button>
      </div>
    </div>

    <div class="bg-white rounded-xl p-4 card-shadow mb-6 no-print">
      <div class="flex flex-wrap gap-2 mb-4">
        <button
          type="button"
          class="px-4 py-2 rounded-lg text-sm font-semibold"
          :class="mode === 'combined' ? 'bg-blue-600 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
          @click="setMode('combined')"
        >
          Combined Statement
        </button>
        <button
          type="button"
          class="px-4 py-2 rounded-lg text-sm font-semibold"
          :class="mode === 'individual' ? 'bg-blue-600 text-white' : 'bg-gray-100 text-gray-700 hover:bg-gray-200'"
          @click="setMode('individual')"
        >
          Individual Statement
        </button>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        <label v-if="isIndividual" class="block md:col-span-2">
          <span class="block text-sm font-medium text-gray-600 mb-1">Customer or Dealer</span>
          <input
            v-model="partySearch"
            type="search"
            placeholder="Search name, phone, or CNIC"
            class="w-full mb-2 px-3 py-2 border border-gray-200 rounded-lg"
          >
          <select v-model="customerId" class="w-full px-3 py-2 border border-gray-200 rounded-lg">
            <option value="">Select a customer or dealer</option>
            <option v-for="party in filteredParties" :key="party.id" :value="String(party.id)">
              {{ party.name }} — {{ party.party_type }}{{ party.phone ? ` — ${party.phone}` : '' }}{{ party.has_transactions ? '' : ' (no transactions)' }}
            </option>
          </select>
        </label>
        <label class="block">
          <span class="block text-sm font-medium text-gray-600 mb-1">From Date</span>
          <input v-model="fromDate" type="date" class="w-full px-3 py-2 border border-gray-200 rounded-lg">
        </label>
        <label class="block">
          <span class="block text-sm font-medium text-gray-600 mb-1">To Date</span>
          <input v-model="toDate" type="date" class="w-full px-3 py-2 border border-gray-200 rounded-lg">
        </label>
        <label v-if="!isIndividual" class="block">
          <span class="block text-sm font-medium text-gray-600 mb-1">Party Type</span>
          <select v-model="partyType" class="w-full px-3 py-2 border border-gray-200 rounded-lg">
            <option value="all">All customers and dealers</option>
            <option value="customer">Customers only</option>
            <option value="dealer">Dealers only</option>
          </select>
        </label>
        <label class="block">
          <span class="block text-sm font-medium text-gray-600 mb-1">Account</span>
          <select v-model="account" class="w-full px-3 py-2 border border-gray-200 rounded-lg">
            <option value="all">Old credit and finance</option>
            <option value="old">Old running credit</option>
            <option value="finance">Advance finance</option>
          </select>
        </label>
        <label class="block md:col-span-2">
          <span class="block text-sm font-medium text-gray-600 mb-1">Search</span>
          <input
            v-model="search"
            type="search"
            placeholder="Description, chassis, reference, or party"
            class="w-full px-3 py-2 border border-gray-200 rounded-lg"
            @keyup.enter="applyFilters"
          >
        </label>
      </div>
      <div class="flex flex-wrap gap-2 mt-4">
        <button type="button" class="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700" @click="applyFilters">
          Show Statement
        </button>
        <button type="button" class="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200" @click="resetFilters">
          Reset
        </button>
      </div>
    </div>

    <LoadingSpinner v-if="loading" />
    <p v-else-if="error" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">{{ error }}</p>

    <div v-else-if="needsParty" class="bg-white rounded-xl p-12 card-shadow text-center text-gray-500">
      <i class="fas fa-user fa-3x mb-3 text-gray-300"></i>
      <p class="text-lg">Select a customer or dealer to view the individual bank statement.</p>
    </div>

    <template v-else-if="data">
      <div class="print-only hidden mb-6">
        <h1 class="text-2xl font-bold">{{ data.organization }}</h1>
        <h2 class="text-xl font-semibold mt-1">{{ title }}</h2>
        <p class="text-sm text-gray-600">{{ subtitle }}</p>
      </div>

      <div class="mb-4 no-print">
        <h2 class="text-xl font-bold text-gray-800">{{ title }}</h2>
        <p class="text-gray-600">{{ subtitle }}</p>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4 mb-6 statement-summary">
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Opening Balance</p>
          <p class="text-xl font-bold text-gray-800">{{ money(data.opening_balance) }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Total Credit</p>
          <p class="text-xl font-bold text-green-600">{{ money(data.total_credit) }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Total Debit</p>
          <p class="text-xl font-bold text-purple-600">{{ money(data.total_debit) }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Closing Balance</p>
          <p class="text-xl font-bold" :class="data.closing_balance > 0 ? 'text-red-600' : 'text-green-600'">{{ money(data.closing_balance) }}</p>
        </div>
        <div class="bg-white rounded-xl p-4 card-shadow">
          <p class="text-sm text-gray-500">Transactions</p>
          <p class="text-xl font-bold text-gray-800">{{ data.transaction_count }}</p>
        </div>
      </div>

      <div class="bg-white rounded-xl p-6 card-shadow statement-sheet">
        <div class="overflow-x-auto statement-table-wrap">
          <table class="w-full min-w-[1100px] statement-table">
            <thead>
              <tr class="border-b border-gray-200">
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Serial Number</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Date</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Description</th>
                <th class="text-right py-3 px-3 text-sm font-semibold text-gray-600">Credit</th>
                <th class="text-right py-3 px-3 text-sm font-semibold text-gray-600">Debit</th>
                <th class="text-right py-3 px-3 text-sm font-semibold text-gray-600">Balance</th>
                <th v-if="!isIndividual" class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Customer / Dealer</th>
                <th v-if="!isIndividual" class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Type</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Account</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Chassis</th>
                <th class="text-left py-3 px-3 text-sm font-semibold text-gray-600">Reference</th>
                <th v-if="!isIndividual" class="text-right py-3 px-3 text-sm font-semibold text-gray-600">Party Balance</th>
              </tr>
            </thead>
            <tbody>
              <tr class="border-b border-gray-100 bg-gray-50">
                <td class="py-3 px-3 text-sm text-gray-500" colspan="3">Opening Balance</td>
                <td class="py-3 px-3"></td>
                <td class="py-3 px-3"></td>
                <td class="py-3 px-3 text-sm font-bold text-right">{{ money(data.opening_balance) }}</td>
                <td :colspan="isIndividual ? 3 : 6"></td>
              </tr>
              <tr v-for="row in rows" :key="`${row.source}-${row.source_id}`" class="border-b border-gray-100 hover:bg-gray-50">
                <td class="py-3 px-3 text-sm text-gray-800">{{ row.serial }}</td>
                <td class="py-3 px-3 text-sm text-gray-800 whitespace-nowrap">{{ fmtDateTime(row.date) }}</td>
                <td class="py-3 px-3 text-sm text-gray-800">{{ row.description }}</td>
                <td class="py-3 px-3 text-sm font-semibold text-green-600 text-right">{{ row.credit > 0 ? money(row.credit) : '-' }}</td>
                <td class="py-3 px-3 text-sm font-semibold text-purple-600 text-right">{{ row.debit > 0 ? money(row.debit) : '-' }}</td>
                <td class="py-3 px-3 text-sm font-bold text-right" :class="row.balance > 0 ? 'text-red-600' : 'text-green-600'">{{ money(row.balance) }}</td>
                <td v-if="!isIndividual" class="py-3 px-3 text-sm text-gray-800">{{ row.customer_name }}</td>
                <td v-if="!isIndividual" class="py-3 px-3 text-sm text-gray-600">{{ row.party_type }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ row.account }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ row.chassis || '-' }}</td>
                <td class="py-3 px-3 text-sm text-gray-600">{{ row.reference || '-' }}</td>
                <td v-if="!isIndividual" class="py-3 px-3 text-sm font-semibold text-right">{{ money(row.party_balance) }}</td>
              </tr>
              <tr v-if="!rows.length">
                <td :colspan="isIndividual ? 9 : 12" class="py-12 text-center text-gray-500">
                  <i class="fas fa-receipt fa-3x mb-3 text-gray-300"></i>
                  <p class="text-lg">No transactions found</p>
                </td>
              </tr>
              <tr v-else class="bg-gray-50">
                <td class="py-3 px-3 text-sm font-semibold text-gray-700" colspan="3">Closing Balance</td>
                <td class="py-3 px-3 text-sm font-bold text-green-600 text-right">{{ money(data.total_credit) }}</td>
                <td class="py-3 px-3 text-sm font-bold text-purple-600 text-right">{{ money(data.total_debit) }}</td>
                <td class="py-3 px-3 text-sm font-bold text-right">{{ money(data.closing_balance) }}</td>
                <td :colspan="isIndividual ? 3 : 6"></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </template>
  </div>
</template>

<style>
@media print {
  @page {
    size: A4 landscape;
    margin: 8mm;
  }
  html,
  body.bank-statement-page {
    width: auto !important;
    height: auto !important;
    overflow: visible !important;
    background: #fff !important;
  }
  body.bank-statement-page,
  body.bank-statement-page * {
    visibility: visible !important;
  }
  body.bank-statement-page aside,
  body.bank-statement-page header,
  body.bank-statement-page .sidebar-overlay,
  body.bank-statement-page .no-print {
    display: none !important;
    visibility: hidden !important;
  }
  body.bank-statement-page .print-only {
    display: block !important;
    visibility: visible !important;
  }
  body.bank-statement-page main,
  body.bank-statement-page .flex-1,
  body.bank-statement-page .p-4,
  body.bank-statement-page .md\:p-8 {
    margin: 0 !important;
    padding: 0 !important;
    width: auto !important;
    overflow: visible !important;
  }
  body.bank-statement-page .statement-summary {
    display: grid !important;
    grid-template-columns: repeat(5, minmax(0, 1fr)) !important;
    gap: 8px !important;
    margin-bottom: 12px !important;
  }
  body.bank-statement-page .statement-summary > div {
    box-shadow: none !important;
    border: 1px solid #e5e7eb;
    padding: 8px !important;
  }
  body.bank-statement-page .statement-sheet,
  body.bank-statement-page .statement-table-wrap {
    box-shadow: none !important;
    padding: 0 !important;
    overflow: visible !important;
  }
  body.bank-statement-page .statement-table {
    min-width: 0 !important;
    width: 100% !important;
    border-collapse: collapse;
  }
  body.bank-statement-page .statement-table th,
  body.bank-statement-page .statement-table td {
    padding: 4px 5px !important;
    font-size: 9px !important;
    white-space: normal !important;
  }
  body.bank-statement-page .statement-table thead {
    display: table-header-group;
  }
  body.bank-statement-page .statement-table tr {
    break-inside: avoid;
    page-break-inside: avoid;
  }
}
</style>
