<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { listPrintDocumentChassis, lookupPrintDocument } from '../../api/parity';
import AddressShortcodeField from '../../components/ui/AddressShortcodeField.vue';
import { formatMoney } from '../../utils/format';

const route = useRoute();
const RELATIONS = ['S/O', 'D/O', 'W/O'];
const URDU_RELATIONS = { 'S/O': 'ولد', 'D/O': 'بنت', 'W/O': 'زوجہ' };
const URDU_LETTER = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/;

function hasUrdu(value) {
  return URDU_LETTER.test(String(value || ''));
}
const chassis = ref('');
const result = ref(null);
const error = ref('');
const loading = ref(false);
const relationPrefix = ref('S/O');
const editName = ref('');
const editFather = ref('');
const editAddress = ref('');
const editDate = ref('');
const editYear = ref('');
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

function usableFatherName(raw) {
  const text = String(raw || '').trim();
  if (!text || /^n\/a$/i.test(text) || text === '—') return '';
  if (/date\s*of\s*birth|age\s*group|father\s*\/?\s*husband|^s\/o$|^d\/o$|^w\/o$/i.test(text)) return '';
  if (hasUrdu(text)) return text;
  const letters = (text.match(/[A-Za-z]/g) || []).length;
  if (letters < 3) return '';
  return text;
}

const fatherName = computed(() => String(editFather.value || '').trim());
const buyerAddress = computed(() => String(editAddress.value || '').trim());
const nameLineIsUrdu = computed(() => hasUrdu(editName.value) || hasUrdu(fatherName.value));
const addressIsUrdu = computed(() => hasUrdu(editAddress.value));
const buyerLine = computed(() => {
  const name = String(editName.value || '').trim();
  const father = fatherName.value;
  if (!name) return '—';
  if (!father) return name;
  const relation = nameLineIsUrdu.value
    ? (URDU_RELATIONS[relationPrefix.value] || relationPrefix.value)
    : relationPrefix.value;
  return `${name} ${relation} ${father}`;
});

function pad2(n) {
  return String(n).padStart(2, '0');
}

function formatPrintDate(raw) {
  if (!raw) return '';
  const dt = new Date(raw);
  if (Number.isNaN(dt.getTime())) {
    const match = String(raw).match(/^(\d{4})-(\d{2})-(\d{2})/);
    return match ? `${match[3]}-${match[2]}-${match[1]}` : String(raw);
  }
  return `${pad2(dt.getDate())}-${pad2(dt.getMonth() + 1)}-${dt.getFullYear()}`;
}

function todayPrintDate() {
  return formatPrintDate(new Date());
}

const printDate = computed(() => String(editDate.value || '').trim());

function seedEdits(data) {
  editName.value = String(data?.buyer || '').trim();
  editFather.value = usableFatherName(data?.father_name);
  editAddress.value = String(data?.address || '').trim();
  editDate.value = todayPrintDate();
  editYear.value = String(data?.year || '').trim();
}

const printNev = computed(() => {
  const levy = result.value?.further_tax;
  if (levy !== undefined && levy !== null && levy !== '') {
    const n = Number(levy);
    if (Number.isFinite(n)) return n;
  }
  const sale = Number(result.value?.sale_value || 0);
  if (!Number.isFinite(sale)) return 0;
  return Math.round(sale * 0.01 * 100) / 100;
});

const printIncl = computed(() => {
  const listed = Number(result.value?.total);
  if (Number.isFinite(listed) && listed > 0) return listed;
  const sale = Number(result.value?.sale_value || 0);
  const tax = Number(result.value?.tax_charged || 0);
  return sale + tax + printNev.value;
});

const printYear = computed(() => String(editYear.value || '').trim());
const fbrInvoiceNumber = computed(() => String(result.value?.fbr_invoice_number || '').trim());
const qrSrc = computed(() => {
  const raw = String(result.value?.qr_code_base64 || '').trim();
  return raw ? `data:image/png;base64,${raw}` : '';
});

const printMotorcycle = computed(() => {
  let text = String(result.value?.model || '').trim();
  text = text.replace(/^honda\s+motorcycle\s*:?\s*/i, '');
  const col = String(result.value?.color || '').trim();
  if (col) {
    const escaped = col.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    text = text.replace(new RegExp(`\\s+${escaped}\\s*$`, 'i'), '');
  }
  return text.trim();
});

const printModelColor = computed(() => {
  const model = printMotorcycle.value;
  const col = String(result.value?.color || '').trim();
  if (model && col && !model.toUpperCase().includes(col.toUpperCase())) return `${model} ${col}`;
  return model || col;
});

const printCc = computed(() => {
  const text = `${printMotorcycle.value} ${result.value?.model || ''}`.toUpperCase();
  const match = text.match(/(\d{2,3})\s*CC\b/)
    || text.match(/\b(?:CD|CG|CB|CL|GL)[-\s]?(\d{2,3})\b/)
    || text.match(/\b(\d{2,3})\b/);
  return match ? match[1] : '';
});

const printSerial = computed(() => String(result.value?.serial_number || result.value?.invoice_number || '').trim());
const printDealer = computed(() => String(result.value?.organization?.name || '').trim());
const showAuthorityYear = ref(false);
const printTab = ref('form');

function setPrintTab(tab) {
  printTab.value = tab === 'invoice' || tab === 'authority' ? tab : 'form';
  nextTick(() => {
    if (printTab.value === 'invoice') window.dispatchEvent(new CustomEvent('honda-sheet-ready'));
    if (printTab.value === 'authority') window.dispatchEvent(new CustomEvent('honda-authority-ready'));
  });
}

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
  showAuthorityYear.value = false;
  printTab.value = 'form';
  loading.value = true;
  try {
    const extra = {};
    const al = String(route.query.al || '').trim();
    const queryChassis = String(route.query.chassis || '').trim().toUpperCase();
    if (al && (!queryChassis || queryChassis === value.trim().toUpperCase())) extra.al = al;
    result.value = await lookupPrintDocument(value, extra);
    relationPrefix.value = 'S/O';
    seedEdits(result.value);
    showAuthorityYear.value = false;
  } catch (e) {
    error.value = e?.response?.data?.detail || 'Lookup failed';
  } finally {
    loading.value = false;
  }
}

function printPage(sheet) {
  const kind = sheet === 'authority' ? 'authority' : 'invoice';
  document.body.setAttribute('data-print-sheet', kind);
  window.print();
}

watch([result, relationPrefix, editName, editFather, editAddress, editDate, editYear], () => {
  nextTick(() => {
    window.dispatchEvent(new CustomEvent('honda-sheet-ready'));
    window.dispatchEvent(new CustomEvent('honda-authority-ready'));
  });
});

watch(() => String(route.query.chassis || '').trim().toUpperCase(), (value) => {
  if (!value || value === chassis.value) return;
  chassis.value = value;
  lookup();
});

onMounted(async () => {
  window.addEventListener('scroll', onMenuReposition, true);
  window.addEventListener('resize', onMenuReposition);
  await loadChassisOptions();
  const fromQuery = String(route.query.chassis || '').trim().toUpperCase();
  if (fromQuery) {
    chassis.value = fromQuery;
    await lookup();
  }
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
      <p class="text-gray-600">Look up a sold chassis or an authority letter request to print the invoice and authority letter</p>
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

    <div v-if="result" data-print-tabs="vue">
      <div class="print-doc-tabs print:hidden">
        <button type="button" data-print-tab="form" :class="{ 'is-on': printTab === 'form' }" @click="setPrintTab('form')">Form</button>
        <button type="button" data-print-tab="invoice" :class="{ 'is-on': printTab === 'invoice' }" @click="setPrintTab('invoice')">Invoice</button>
        <button type="button" data-print-tab="authority" :class="{ 'is-on': printTab === 'authority' }" @click="setPrintTab('authority')">Authority letter</button>
        <span class="print-doc-tabs-print">
          <button type="button" class="px-4 py-2 border rounded-lg" title="Print onto Honda invoice pad" @click="printPage('invoice')">
            <i class="fas fa-print mr-2"></i>Print Invoice
          </button>
          <label v-show="printTab === 'authority'" class="honda-authority-opt print:hidden">
            <input type="checkbox" data-authority-show-year v-model="showAuthorityYear">
            Show year
          </label>
          <button type="button" class="px-4 py-2 border rounded-lg" title="Print onto Honda authority letter" @click="printPage('authority')">
            <i class="fas fa-print mr-2"></i>Print Authority letter
          </button>
        </span>
      </div>

    <div v-show="printTab === 'form'" data-print-tab-panel="form" :class="{ 'is-on': printTab === 'form' }" class="bg-white rounded-xl p-8 card-shadow print:shadow-none">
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
          <p class="text-sm text-gray-500">{{ result.sync_status }}</p>
        </div>
        <div class="flex flex-wrap items-start gap-4 print:hidden">
          <div v-if="qrSrc || fbrInvoiceNumber" data-print-qr="vue" class="text-center">
            <p class="text-gray-500 text-sm font-semibold mb-2">FBR Generated ID QR Code</p>
            <img v-if="qrSrc" :src="qrSrc" alt="FBR invoice QR code" class="object-contain border rounded-lg p-1 bg-white mx-auto" style="width:1in;height:1in" />
            <p class="font-semibold font-mono text-sm mt-2 max-w-[12rem] break-all">{{ fbrInvoiceNumber || '—' }}</p>
          </div>
        </div>
      </div>
      <dl class="grid md:grid-cols-2 gap-4 text-sm">
        <div>
          <dt class="text-gray-500">Name</dt>
          <dd>
            <input
              v-model="editName"
              type="text"
              class="print-edit-input"
              :dir="hasUrdu(editName) ? 'rtl' : 'ltr'"
              aria-label="Name"
            />
          </dd>
        </div>
        <div><dt class="text-gray-500">CNIC</dt><dd class="font-semibold">{{ result.buyer_cnic || '—' }}</dd></div>
        <div data-print-extra="vue">
          <dt class="text-gray-500">Father / Husband</dt>
          <dd class="font-semibold flex flex-wrap items-center gap-2">
            <select
              v-model="relationPrefix"
              class="print-edit-input print-edit-select"
              aria-label="Relation"
            >
              <option v-for="rel in RELATIONS" :key="rel" :value="rel">{{ rel }}</option>
            </select>
            <input
              v-model="editFather"
              type="text"
              class="print-edit-input flex-1 min-w-[12rem]"
              aria-label="Father or husband name"
            />
          </dd>
        </div>
        <div data-print-extra="vue" class="md:col-span-2">
          <dt class="text-gray-500">Address</dt>
          <dd>
            <AddressShortcodeField
              compact
              v-model="editAddress"
              :dir="addressIsUrdu ? 'rtl' : 'ltr'"
              placeholder="Type KT, then press Space or Enter"
            />
          </dd>
        </div>
        <div><dt class="text-gray-500">Chassis</dt><dd class="font-semibold">{{ result.chassis }}</dd></div>
        <div><dt class="text-gray-500">Engine</dt><dd class="font-semibold">{{ result.engine }}</dd></div>
        <div><dt class="text-gray-500">Color</dt><dd class="font-semibold">{{ result.color || '—' }}</dd></div>
        <div><dt class="text-gray-500">Model</dt><dd class="font-semibold">{{ result.model }}</dd></div>
        <div><dt class="text-gray-500">FBR Invoice Number</dt><dd class="font-semibold font-mono break-all">{{ fbrInvoiceNumber || '—' }}</dd></div>
        <div>
          <dt class="text-gray-500">Date</dt>
          <dd>
            <input
              v-model="editDate"
              type="text"
              class="print-edit-input"
              aria-label="Date"
            />
          </dd>
        </div>
        <div>
          <dt class="text-gray-500">Year</dt>
          <dd>
            <input
              v-model="editYear"
              type="text"
              class="print-edit-input"
              aria-label="Year"
            />
          </dd>
        </div>
        <div><dt class="text-gray-500">Sale Value</dt><dd class="font-semibold">{{ formatMoney(result.sale_value) }}</dd></div>
        <div><dt class="text-gray-500">Tax</dt><dd class="font-semibold">{{ formatMoney(result.tax_charged) }}</dd></div>
        <div><dt class="text-gray-500">Total</dt><dd class="font-bold text-lg">{{ formatMoney(result.total) }}</dd></div>
      </dl>
    </div>

    <div v-show="printTab === 'invoice'" data-print-tab-panel="invoice" :class="{ 'is-on': printTab === 'invoice' }" id="honda-print-preview-wrap" class="honda-print-preview-wrap" data-honda-print="vue">
      <p class="honda-print-hint print:hidden">
        Edit name, father, address, date, or year above if needed. Layout is locked so fields cannot be dragged by accident. Unlock layout to reposition, then lock again. Click any pad value to set size, color, and font; those styles stay until you change them. Highlight part of the name or address to style only that text. Then print (A4, 100%, no margins).
      </p>
      <div id="honda-invoice-print">
        <span class="hp-value hp-fbr-logo" data-hp-key="fbrLogo">
          <img :src="'/static/spa/fbr-pos-logo.png'" alt="FBR POS">
        </span>
        <span class="hp-value hp-qr" data-hp-key="qr">
          <img v-if="qrSrc" :src="qrSrc" alt="" />
        </span>
        <span class="hp-value hp-fbr hp-wrap" data-hp-key="fbr" v-once>{{ fbrInvoiceNumber }}</span>
        <span class="hp-value hp-date" data-hp-key="date" v-once>{{ printDate }}</span>
        <span class="hp-value hp-no" data-hp-key="no" v-once>{{ result.invoice_number }}</span>
        <span class="hp-value hp-name" data-hp-key="name" :dir="nameLineIsUrdu ? 'rtl' : 'ltr'" v-once>{{ buyerLine }}</span>
        <span class="hp-value hp-addr hp-wrap" data-hp-key="addr" :dir="addressIsUrdu ? 'rtl' : 'ltr'" v-once>{{ buyerAddress }}</span>
        <span class="hp-value hp-moto" data-hp-key="moto" v-once>{{ printMotorcycle }}</span>
        <span class="hp-value hp-engine" data-hp-key="engine" v-once>{{ result.engine }}</span>
        <span class="hp-value hp-chassis" data-hp-key="chassis" v-once>{{ result.chassis }}</span>
        <span class="hp-value hp-model" data-hp-key="model" v-once>{{ printYear }}</span>
        <span class="hp-value hp-color" data-hp-key="color" v-once>{{ result.color }}</span>
        <span class="hp-value hp-reg" data-hp-key="reg"></span>
        <span class="hp-value hp-excl" data-hp-key="excl" v-once>{{ formatMoney(result.sale_value) }}</span>
        <span class="hp-value hp-st" data-hp-key="st" v-once>{{ formatMoney(result.tax_charged) }}</span>
        <span class="hp-value hp-nev" data-hp-key="nev" v-once>{{ formatMoney(printNev) }}</span>
        <span class="hp-value hp-incl" data-hp-key="incl" v-once>{{ formatMoney(printIncl) }}</span>
        <span class="hp-value hp-tot-incl" data-hp-key="totIncl" v-once>{{ formatMoney(printIncl) }}</span>
      </div>
    </div>

    <div v-show="printTab === 'authority'" data-print-tab-panel="authority" :class="{ 'is-on': printTab === 'authority' }" id="honda-authority-preview-wrap" class="honda-print-preview-wrap" data-honda-authority="vue">
      <p class="honda-print-hint print:hidden">
        Authority letter pad. Layout is locked so fields cannot be dragged by accident. Unlock layout to reposition, then lock again. Click any pad value to set size, color, and font; those styles stay until you change them. Highlight part of the name or address to style only that text. Year is optional. Then print (210 mm × 11.7 in, 100%, no margins).
      </p>
      <div id="honda-authority-print">
        <span class="hp-value" data-hp-key="dateTop" v-once>{{ printDate }}</span>
        <span class="hp-value" :class="{ 'hp-off': !showAuthorityYear }" data-hp-key="yearTop" v-once>{{ printYear }}</span>
        <span class="hp-value" data-hp-key="nameTop" :dir="nameLineIsUrdu ? 'rtl' : 'ltr'" v-once>{{ buyerLine }}</span>
        <span class="hp-value hp-wrap" data-hp-key="addrTop" :dir="addressIsUrdu ? 'rtl' : 'ltr'" v-once>{{ buyerAddress }}</span>
        <span class="hp-value" data-hp-key="dateBot" v-once>{{ printDate }}</span>
        <span class="hp-value" :class="{ 'hp-off': !showAuthorityYear }" data-hp-key="yearBot" v-once>{{ printYear }}</span>
        <span class="hp-value" data-hp-key="nameBot" :dir="nameLineIsUrdu ? 'rtl' : 'ltr'" v-once>{{ buyerLine }}</span>
        <span class="hp-value hp-wrap" data-hp-key="addrBot" :dir="addressIsUrdu ? 'rtl' : 'ltr'" v-once>{{ buyerAddress }}</span>
      </div>
    </div>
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
        {{ listError || 'No sold chassis match.' }}
      </p>
    </Teleport>
  </div>
</template>
