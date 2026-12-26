<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import {
  getInventoryScrapeDefaults,
  getInventoryScrapeStatus,
  saveInventoryScrapeUrl,
  saveInventoryScrapeCredentials,
  launchInventoryScrape,
  runInventoryScrape,
  importInventoryScrape,
} from '../../api/parity';

const router = useRouter();
const url = ref('https://dealers.ahlportal.com');
const username = ref('');
const password = ref('');
const showPassword = ref(false);
const year = ref(2025);
const costPrice = ref(0);
const salePrice = ref(0);
const scrapeAllPages = ref(true);
const phase = ref('idle');
const busy = ref(false);
const browserReady = ref(false);
const message = ref('');
const error = ref('');
const items = ref([]);
const notice = ref('');
const importResult = ref(null);
let pollTimer = null;

const launchLabel = computed(() => (browserReady.value ? '1. Connect & Login' : '1. Launch Browser'));
const scrapeLabel = computed(() => {
  if (phase.value === 'scraping') return message.value || 'Scraping...';
  return items.value.length ? '2. Scrape Page (Append)' : '2. Scrape Page';
});
const importLabel = computed(() => (
  items.value.length ? `3. Import ${items.value.length} Items to Database` : '3. Import to Database'
));

function applyStatus(data) {
  phase.value = data.phase || 'idle';
  busy.value = !!data.busy;
  browserReady.value = !!data.browser_ready;
  message.value = data.message || '';
  error.value = data.error || '';
  items.value = data.items || [];
}

async function refreshStatus() {
  const data = await getInventoryScrapeStatus();
  applyStatus(data);
  return data;
}

function startPolling() {
  stopPolling();
  pollTimer = window.setInterval(async () => {
    try {
      const data = await refreshStatus();
      if (!data.busy) stopPolling();
    } catch (e) {
      error.value = e.response?.data?.detail || 'Could not read scrape status.';
      stopPolling();
    }
  }, 1000);
}

function stopPolling() {
  if (pollTimer) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
}

async function saveUrl() {
  notice.value = '';
  error.value = '';
  try {
    const data = await saveInventoryScrapeUrl(url.value);
    notice.value = data.message;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Portal URL could not be saved.';
  }
}

async function saveCredentials() {
  notice.value = '';
  error.value = '';
  try {
    const data = await saveInventoryScrapeCredentials({ username: username.value, password: password.value });
    notice.value = data.message;
  } catch (e) {
    error.value = e.response?.data?.detail || 'Credentials could not be saved.';
  }
}

async function launchBrowser() {
  notice.value = '';
  error.value = '';
  try {
    const data = await launchInventoryScrape({
      url: url.value,
      username: username.value,
      password: password.value,
    });
    applyStatus(data);
    startPolling();
  } catch (e) {
    error.value = e.response?.data?.detail || e.message || 'Browser launch failed.';
  }
}

async function scrapePage() {
  notice.value = '';
  error.value = '';
  try {
    const data = await runInventoryScrape({ scrape_all_pages: scrapeAllPages.value });
    applyStatus(data);
    startPolling();
  } catch (e) {
    error.value = e.response?.data?.detail || 'Scraping failed.';
  }
}

async function importItems() {
  if (!items.value.length) return;
  if (!confirm(`Import ${items.value.length} scraped motorcycles into inventory?\n\nChassis numbers already in stock will not be imported.`)) return;
  notice.value = '';
  error.value = '';
  importResult.value = null;
  try {
    const data = await importInventoryScrape({
      year: year.value,
      cost_price: costPrice.value,
      sale_price: salePrice.value,
    });
    importResult.value = data;
    notice.value = data.message;
    window.dispatchEvent(new CustomEvent('inventory-import-summary', { detail: data }));
  } catch (e) {
    error.value = e.response?.data?.detail || 'Import failed.';
  }
}

onMounted(async () => {
  const data = await getInventoryScrapeDefaults();
  url.value = data.url || url.value;
  username.value = data.username || '';
  password.value = data.password || '';
  year.value = data.year || 2025;
  costPrice.value = data.cost_price ?? 0;
  salePrice.value = data.sale_price ?? 0;
  scrapeAllPages.value = data.scrape_all_pages !== false;
  applyStatus(data);
  if (data.busy) startPolling();
});

onUnmounted(stopPolling);
</script>

<template>
  <div>
    <div class="mb-8">
      <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-cloud-download-alt mr-3"></i>Import Inventory from Web</h1>
      <p class="text-gray-600">Launch the dealer portal browser, scrape stock, then import new motorcycles.</p>
    </div>

    <div class="bg-white rounded-xl p-6 card-shadow mb-6 space-y-5">
      <div class="flex flex-col lg:flex-row gap-3 lg:items-end">
        <div class="flex-1">
          <label class="block text-sm font-medium text-gray-700 mb-2">Portal URL</label>
          <input v-model="url" type="url" class="w-full px-4 py-2 border border-gray-300 rounded-lg" placeholder="https://dealers.ahlportal.com" />
        </div>
        <button type="button" @click="saveUrl" class="px-4 py-2 border rounded-lg bg-white" title="Save URL">Save URL</button>
        <button
          type="button"
          :disabled="busy"
          @click="launchBrowser"
          class="px-4 py-2 bg-blue-600 text-white font-semibold rounded-lg disabled:opacity-50"
        >{{ busy && phase === 'launching' ? 'Launching...' : launchLabel }}</button>
      </div>

      <div class="grid md:grid-cols-4 gap-3 items-end bg-slate-50 rounded-lg p-4">
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-2">Username</label>
          <input v-model="username" type="text" class="w-full px-4 py-2 border border-gray-300 rounded-lg" />
        </div>
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-2">Password</label>
          <input v-model="password" :type="showPassword ? 'text' : 'password'" class="w-full px-4 py-2 border border-gray-300 rounded-lg" />
        </div>
        <label class="inline-flex items-center gap-2 text-sm text-gray-700 pb-2">
          <input v-model="showPassword" type="checkbox" />
          Show
        </label>
        <button type="button" @click="saveCredentials" class="px-4 py-2 border rounded-lg bg-white">Save Credentials</button>
      </div>

      <p class="text-sm text-gray-500">
        Step 1: Click Launch Browser and log in to the Atlas Honda Portal.<br />
        Step 2: Navigate to the Stock/Inventory page.<br />
        Step 3: Click Scrape Page to extract data.
      </p>

      <div class="flex flex-wrap gap-4 items-end">
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-2">Default Year</label>
          <input v-model.number="year" type="number" class="w-28 px-4 py-2 border border-gray-300 rounded-lg" />
        </div>
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-2">Cost Price</label>
          <input v-model.number="costPrice" type="number" class="w-32 px-4 py-2 border border-gray-300 rounded-lg" />
        </div>
        <div>
          <label class="block text-sm font-medium text-gray-700 mb-2">Sale Price</label>
          <input v-model.number="salePrice" type="number" class="w-32 px-4 py-2 border border-gray-300 rounded-lg" />
        </div>
      </div>

      <div class="flex flex-col sm:flex-row gap-3 sm:items-center">
        <label class="inline-flex items-center gap-2 text-sm text-gray-700">
          <input v-model="scrapeAllPages" type="checkbox" />
          Scrape All Pages (Max 1000)
        </label>
        <button
          type="button"
          :disabled="busy || !browserReady"
          @click="scrapePage"
          class="px-4 py-2 bg-blue-600 text-white font-semibold rounded-lg disabled:opacity-50"
        >{{ scrapeLabel }}</button>
      </div>

      <p v-if="message" class="text-sm text-blue-700 font-semibold">{{ message }}</p>
      <p v-if="notice" class="text-sm text-green-700 font-semibold">{{ notice }}</p>
      <p v-if="error" class="p-3 bg-red-50 text-red-700 rounded-lg font-semibold">{{ error }}</p>
    </div>

    <div v-if="importResult" class="bg-white rounded-xl p-6 card-shadow mb-6">
      <div class="flex flex-wrap items-start justify-between gap-3 mb-5">
        <div>
          <h2 class="text-xl font-bold text-gray-800">Import Summary</h2>
          <p class="text-gray-600 mt-1">{{ importResult.message }}</p>
        </div>
        <button type="button" class="px-4 py-2 bg-blue-600 text-white font-semibold rounded-lg" @click="router.push({ name: 'admin-inventory' })">
          View Motorcycle Stock
        </button>
      </div>
      <div class="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">
        <div class="rounded-xl p-4 border-l-4 border-green-500 bg-green-50">
          <p class="text-xs font-bold uppercase tracking-wide text-gray-500">Added to inventory</p>
          <p class="text-3xl font-extrabold text-green-700">{{ importResult.imported || 0 }}</p>
        </div>
        <div class="rounded-xl p-4 border-l-4 border-amber-500 bg-amber-50">
          <p class="text-xs font-bold uppercase tracking-wide text-gray-500">Already in inventory</p>
          <p class="text-3xl font-extrabold text-amber-700">{{ importResult.already_in_inventory || 0 }}</p>
        </div>
        <div class="rounded-xl p-4 border-l-4 border-gray-400 bg-gray-50">
          <p class="text-xs font-bold uppercase tracking-wide text-gray-500">Incomplete records</p>
          <p class="text-3xl font-extrabold text-gray-700">{{ importResult.incomplete || 0 }}</p>
        </div>
      </div>

      <h3 class="font-semibold text-gray-800 mb-2">Imported chassis</h3>
      <div class="overflow-x-auto mb-6">
        <table class="w-full text-sm">
          <thead>
            <tr class="text-left text-gray-500 border-b">
              <th class="py-2 pr-2">Sr.</th>
              <th class="py-2 pr-2">Chassis</th>
              <th class="py-2 pr-2">Engine</th>
              <th class="py-2 pr-2">Model</th>
              <th class="py-2 pr-2">Color</th>
              <th class="py-2">Purchase Order</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in (importResult.imported_items || [])" :key="row.chassis_number" class="border-b border-gray-100">
              <td class="py-2 pr-2 text-gray-500">{{ index + 1 }}</td>
              <td class="py-2 pr-2 font-bold">{{ row.chassis_number }}</td>
              <td class="py-2 pr-2">{{ row.engine_number || '—' }}</td>
              <td class="py-2 pr-2">{{ row.model_code || '—' }}</td>
              <td class="py-2 pr-2">{{ row.color_code || '—' }}</td>
              <td class="py-2">{{ row.purchase_order || '—' }}</td>
            </tr>
            <tr v-if="!(importResult.imported_items || []).length">
              <td colspan="6" class="py-6 text-center text-gray-500">No new chassis were added.</td>
            </tr>
          </tbody>
        </table>
      </div>

      <h3 class="font-semibold text-gray-800 mb-2">Not imported</h3>
      <div class="overflow-x-auto">
        <table class="w-full text-sm">
          <thead>
            <tr class="text-left text-gray-500 border-b">
              <th class="py-2 pr-2">Sr.</th>
              <th class="py-2 pr-2">Chassis</th>
              <th class="py-2 pr-2">Engine</th>
              <th class="py-2 pr-2">Model</th>
              <th class="py-2">Reason</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in (importResult.skipped_items || [])" :key="`${row.chassis_number}-${index}`" class="border-b border-gray-100">
              <td class="py-2 pr-2 text-gray-500">{{ index + 1 }}</td>
              <td class="py-2 pr-2 font-semibold">{{ row.chassis_number || '—' }}</td>
              <td class="py-2 pr-2">{{ row.engine_number || '—' }}</td>
              <td class="py-2 pr-2">{{ row.model_code || '—' }}</td>
              <td class="py-2 text-amber-800">{{ row.reason }}</td>
            </tr>
            <tr v-if="!(importResult.skipped_items || []).length">
              <td colspan="5" class="py-6 text-center text-gray-500">Every scraped unit was new and was imported.</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div class="bg-white rounded-xl p-6 card-shadow">
      <div class="overflow-x-auto">
        <table class="w-full">
          <thead>
            <tr class="border-b border-gray-200">
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">#</th>
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Purchase Order</th>
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Model</th>
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Color</th>
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Engine</th>
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Chassis</th>
              <th class="text-left py-3 px-2 text-sm font-semibold text-gray-600">Status</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(item, index) in items" :key="`${item.chassis_number}-${item.engine_number}`" class="border-b border-gray-100">
              <td class="py-3 px-2 text-sm text-gray-600">{{ index + 1 }}</td>
              <td class="py-3 px-2 text-sm">{{ item.purchase_order || '-' }}</td>
              <td class="py-3 px-2 text-sm">{{ item.model_code || '-' }}</td>
              <td class="py-3 px-2 text-sm">{{ item.color_code || '-' }}</td>
              <td class="py-3 px-2 text-sm">{{ item.engine_number || '-' }}</td>
              <td class="py-3 px-2 text-sm font-semibold">{{ item.chassis_number || '-' }}</td>
              <td class="py-3 px-2 text-sm">{{ item.status || '-' }}</td>
            </tr>
            <tr v-if="!items.length">
              <td colspan="7" class="py-8 text-center text-gray-500">Scraped data will appear here...</td>
            </tr>
          </tbody>
        </table>
      </div>
      <button
        type="button"
        :disabled="busy || !items.length"
        @click="importItems"
        class="mt-4 w-full px-4 py-3 bg-green-600 text-white font-semibold rounded-lg disabled:opacity-50"
      >{{ importLabel }}</button>
    </div>
  </div>
</template>
