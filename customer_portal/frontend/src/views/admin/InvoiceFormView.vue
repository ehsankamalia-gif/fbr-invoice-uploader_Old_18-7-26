<script setup>
import { reactive, ref, computed, onMounted, onUnmounted, nextTick } from 'vue';
import { getInvoiceFormOptions, getInvoicePricePreview, getInvoicePricePreviewByModel, createInvoice, lookupCustomerByCnic, searchBusinessNames, getInvoiceStats } from '../../api/invoices';
import FormField from '../../components/ui/FormField.vue';
import AddressShortcodeField from '../../components/ui/AddressShortcodeField.vue';
import SearchableSelect from '../../components/ui/SearchableSelect.vue';
import LoadingSpinner from '../../components/ui/LoadingSpinner.vue';
import { fmt, formatMoney } from '../../utils/format';
import {
  addressRule, amountRule, cnicRule, colorRule, discountRule, formatNtnValue, machineNumberRule,
  moneyNonNegativeRule, ntnNote, personNameRule, phoneRule, referenceUsinRule, requiredRule,
} from '../../utils/invoiceValidation';

const loading = ref(true);
const saving = ref(false);
const confirmOpen = ref(false);
const errorMessage = ref(''); // generic, not tied to a specific field
const errors = ref({}); // DRF-style { field: [message] }, shown under each input
const receipt = ref(null); // last submitted invoice, shown above the cleared form
const copied = ref(false);
let copyTimer = null;
const receiptReady = computed(() =>
  !!(receipt.value && receipt.value.sync_status === 'SYNCED' && receipt.value.fbr_invoice_number),
);
const receiptChassis = computed(() =>
  receipt.value?.chassis_number
  || receipt.value?.items?.[0]?.chassis_number
  || '',
);

const motorcycles = ref([]);
const productModels = ref([]);
const knownColors = ref([]);
const nextInvoiceNumber = ref('');
const fbrEnvironment = ref('');

const form = reactive({
  chassis_number: '',
  engine_number: '',
  product_model_id: '',
  color: '',
  business_name: '',
  buyer_cnic: '',
  buyer_name: '',
  buyer_father_name: '',
  buyer_phone: '',
  buyer_address: '',
  buyer_ntn: '',
  buyer_type: 'INDIVIDUAL',
  payment_mode: 'Cash',
  invoice_type: '11 - 3rd Schedule New',
  ref_usin: '',
  quantity: 1,
  sale_value: '',
  tax_rate: '',
  tax_charged: '',
  further_tax: '',
  discount: 0,
});

const INVOICE_TYPE_OPTIONS = [
  { value: '1 - New (Standard)', label: '1 - New (Standard)' },
  { value: '2 - Debit Note', label: '2 - Debit Note' },
  { value: '3 - Credit Note', label: '3 - Credit Note' },
  { value: '11 - 3rd Schedule New', label: '11 - 3rd Schedule New' },
  { value: '12 - 3rd Schedule Credit', label: '12 - 3rd Schedule Credit' },
];

const fbrAdvancedOpen = ref(false);

function refUsinRequired(invoiceType) {
  const label = (invoiceType || '').toLowerCase();
  return label.includes('debit') || label.includes('credit');
}

function onInvoiceTypeChanged() {
  if (refUsinRequired(form.invoice_type)) {
    fbrAdvancedOpen.value = true;
  }
}

// Input formatting: CNIC as 33302-0085847-5 (exactly 13 digits), phone as
// plain digits (exactly 11), name/father name restricted to letters and
// spaces only. Applied synchronously in each field's own update handler
// (rather than a watcher) so there's no reactivity-timing gap where an
// invalid character could flash through.
function formatCnicValue(raw) {
  const digits = (raw || '').replace(/\D/g, '').slice(0, 13);
  if (digits.length > 12) return `${digits.slice(0, 5)}-${digits.slice(5, 12)}-${digits.slice(12)}`;
  if (digits.length > 5) return `${digits.slice(0, 5)}-${digits.slice(5)}`;
  return digits;
}
function cnicCaretAfterFormat(raw, caret, formatted) {
  const digitsBefore = (String(raw || '').slice(0, Math.max(0, caret || 0)).match(/\d/g) || []).length;
  if (!digitsBefore) return 0;
  let seen = 0;
  for (let i = 0; i < formatted.length; i += 1) {
    if (/\d/.test(formatted[i])) {
      seen += 1;
      if (seen === digitsBefore) return i + 1;
    }
  }
  return formatted.length;
}
function restoreCnicCaret(raw, caret, formatted) {
  const el = document.querySelector('#field-buyer_cnic input');
  if (!el) return;
  const pos = cnicCaretAfterFormat(raw, caret, formatted);
  nextTick(() => {
    el.setSelectionRange(pos, pos);
  });
}
function formatPhoneValue(raw) {
  return (raw || '').replace(/\D/g, '').slice(0, 11);
}
function toUppercasePreserving(raw) {
  return Array.from(raw || '').map((ch) => (/[A-Za-z]/.test(ch) ? ch.toUpperCase() : ch)).join('');
}
function formatNameValue(raw) {
  return toUppercasePreserving((raw || '').replace(/[^A-Za-z ]/g, ''));
}
function formatAddressValue(raw) {
  return toUppercasePreserving(raw || '');
}
// Guards the lookup below so it fires once per distinct completed CNIC,
// not on every keystroke after that (mirrors the desktop app's
// _last_cnic_autofill guard in _on_invoice_cnic_changed).
let lastCnicLookup = null;
let cnicLookupTimer = null;
let cnicLookupSeq = 0;
// True once the current buyer fields were copied from an existing party.
// A later unknown CNIC clears those copied values so the new buyer is entered fresh.
let loadedFromRecord = false;
const newCustomerCnic = ref(false);
const existingCustomerName = ref('');
const PRESERVE_KEY = 'invoice_preserve_buyer';
const preserveBuyer = ref(false);
try { preserveBuyer.value = localStorage.getItem(PRESERVE_KEY) === '1'; } catch { /* ignore */ }
function focusAfterPreserve() {
  nextTick(() => {
    const target = preserveBuyer.value
      ? document.querySelector('#field-chassis_number input')
      : document.querySelector('#field-buyer_cnic input');
    target?.focus();
    if (target && typeof target.select === 'function') target.select();
  });
}

function onPreserveToggle(event) {
  preserveBuyer.value = !!event.target.checked;
  try { localStorage.setItem(PRESERVE_KEY, preserveBuyer.value ? '1' : '0'); } catch { /* ignore */ }
  focusAfterPreserve();
}

function buyerDetailsReady() {
  // Business name and NTN are optional. The rest of the buyer section has
  // to be valid before the cursor leaves it for the chassis field.
  return !cnicRule(form.buyer_cnic)
    && !personNameRule('Buyer name', form.buyer_name)
    && !personNameRule('Father name', form.buyer_father_name)
    && !phoneRule(form.buyer_phone)
    && !addressRule(form.buyer_address);
}

function focusChassisIfBuyerReady() {
  if (!buyerDetailsReady()) return;
  const active = document.activeElement;
  if (active && active.closest && active.closest('#field-buyer_cnic')) return;
  nextTick(() => {
    document.querySelector('#field-chassis_number input')?.focus();
  });
}

function clearLoadedBuyer() {
  form.business_name = '';
  form.buyer_name = '';
  form.buyer_father_name = '';
  form.buyer_phone = '';
  form.buyer_address = '';
  form.buyer_ntn = '';
  loadedFromRecord = false;
}

async function runCnicLookup(formatted) {
  const seq = ++cnicLookupSeq;
  try {
    const data = await lookupCustomerByCnic(formatted);
    if (seq !== cnicLookupSeq || form.buyer_cnic !== formatted) return;
    lastCnicLookup = formatted;
    if (data.customer) {
      const c = data.customer;
      newCustomerCnic.value = false;
      existingCustomerName.value = c.name || '';
      loadedFromRecord = true;
      if (c.business_name) form.business_name = formatAddressValue(c.business_name);
      if (c.name) form.buyer_name = formatNameValue(c.name);
      if (c.father_name) form.buyer_father_name = formatNameValue(c.father_name);
      if (c.phone) form.buyer_phone = formatPhoneValue(c.phone);
      if (c.address) form.buyer_address = formatAddressValue(c.address);
      if (c.ntn) form.buyer_ntn = formatNtnValue(c.ntn);
      if (c.type) form.buyer_type = c.type;
      focusChassisIfBuyerReady();
      return;
    }
    newCustomerCnic.value = true;
    existingCustomerName.value = '';
    form.buyer_type = 'INDIVIDUAL';
    if (loadedFromRecord) clearLoadedBuyer();
  } catch {
    if (seq === cnicLookupSeq) lastCnicLookup = null;
  }
}

function onCnicInput(val) {
  const el = document.querySelector('#field-buyer_cnic input');
  const caret = el ? el.selectionStart : String(val || '').length;
  const formatted = formatCnicValue(val);
  form.buyer_cnic = formatted;
  restoreCnicCaret(val, caret, formatted);

  const digits = formatted.replace(/\D/g, '');
  if (digits.length !== 13) {
    lastCnicLookup = null;
    newCustomerCnic.value = false;
    existingCustomerName.value = '';
    window.clearTimeout(cnicLookupTimer);
    return;
  }
  if (formatted === lastCnicLookup) return;
  window.clearTimeout(cnicLookupTimer);
  cnicLookupTimer = window.setTimeout(() => { runCnicLookup(formatted); }, 250);
}

const businessResults = ref([]);
const businessOpen = ref(false);
const businessActive = ref(-1);
let businessSearchTimer = null;
let businessSearchSeq = 0;

function onBusinessInput(val) {
  form.business_name = formatAddressValue(val);
  businessActive.value = -1;
  window.clearTimeout(businessSearchTimer);
  const query = form.business_name.trim();
  if (!query) {
    businessResults.value = [];
    businessOpen.value = false;
    return;
  }
  businessSearchTimer = window.setTimeout(async () => {
    const seq = ++businessSearchSeq;
    try {
      const data = await searchBusinessNames(query);
      if (seq !== businessSearchSeq || form.business_name.trim() !== query) return;
      businessResults.value = data.results || [];
      businessOpen.value = true;
      businessActive.value = businessResults.value.length ? 0 : -1;
    } catch (e) {
      if (seq === businessSearchSeq) {
        businessResults.value = [];
        businessOpen.value = false;
        businessActive.value = -1;
      }
    }
  }, 200);
}

function scrollActiveBusiness() {
  nextTick(() => {
    document.querySelector('.business-menu button.is-active')?.scrollIntoView({ block: 'nearest' });
  });
}

function onBusinessKeydown(event) {
  const items = businessResults.value;
  const open = businessOpen.value && items.length > 0;
  if (event.key === 'ArrowDown' && open) {
    event.preventDefault();
    businessActive.value = businessActive.value < 0 ? 0 : (businessActive.value + 1) % items.length;
    scrollActiveBusiness();
  } else if (event.key === 'ArrowUp' && open) {
    event.preventDefault();
    businessActive.value = businessActive.value <= 0 ? items.length - 1 : businessActive.value - 1;
    scrollActiveBusiness();
  } else if (event.key === 'Enter' && open) {
    event.preventDefault();
    const index = businessActive.value >= 0 && businessActive.value < items.length ? businessActive.value : 0;
    selectBusiness(items[index]);
  } else if (event.key === 'Escape' && businessOpen.value) {
    event.preventDefault();
    businessOpen.value = false;
  }
}

function selectBusiness(dealer) {
  form.business_name = formatAddressValue(dealer.business_name || '');
  if (dealer.cnic) {
    form.buyer_cnic = formatCnicValue(dealer.cnic);
    lastCnicLookup = form.buyer_cnic;
  }
  if (dealer.name) form.buyer_name = formatNameValue(dealer.name);
  if (dealer.father_name) form.buyer_father_name = formatNameValue(dealer.father_name);
  if (dealer.phone) form.buyer_phone = formatPhoneValue(dealer.phone);
  if (dealer.address) form.buyer_address = formatAddressValue(dealer.address);
  if (dealer.ntn) form.buyer_ntn = formatNtnValue(dealer.ntn);
  form.buyer_type = dealer.type || 'DEALER';
  newCustomerCnic.value = false;
  loadedFromRecord = true;
  businessOpen.value = false;
  businessResults.value = [];
  focusChassisIfBuyerReady();
}

function closeBusinessList() {
  window.setTimeout(() => { businessOpen.value = false; }, 150);
}
function onPhoneInput(val) {
  form.buyer_phone = formatPhoneValue(val);
}
function onNameInput(val) {
  form.buyer_name = formatNameValue(val);
}
function onFatherNameInput(val) {
  form.buyer_father_name = formatNameValue(val);
}
function onAddressInput(val) {
  form.buyer_address = formatAddressValue(val);
}
function onNtnInput(val) {
  form.buyer_ntn = formatNtnValue(val);
}

function looksLikeStockChassis(value) {
  const text = String(value || '').trim().toUpperCase();
  if (text.length < 4 || /\s/.test(text)) return false;
  if (/^\d{1,2}[-/]([A-Z]{3,9}|\d{1,2})[-/]\d{2,4}$/.test(text)) return false;
  if (/(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)/.test(text)) return false;
  return /[A-Z]/.test(text) && /\d/.test(text);
}

const motorcycleOptions = computed(() =>
  motorcycles.value
    .filter((m) => looksLikeStockChassis(m.chassis_number))
    .map((m) => ({
      value: m.chassis_number,
      label: `${m.chassis_number} - ${m.model_name}${m.color ? ' (' + m.color + ')' : ''}`,
    })),
);

const productModelOptions = computed(() =>
  productModels.value.map((pm) => ({ value: pm.id, label: pm.model_name })),
);

const selectedProductModel = computed(() =>
  productModels.value.find((pm) => String(pm.id) === String(form.product_model_id)) || null,
);

function normalizeColor(raw) {
  return String(raw || '').trim().toUpperCase();
}

function matchProductModel(modelName) {
  const name = String(modelName || '').trim();
  if (!name) return null;
  const upper = name.toUpperCase();
  return productModels.value.find((pm) => (pm.model_name || '') === name)
    || productModels.value.find((pm) => (pm.model_name || '').toUpperCase() === upper)
    || productModels.value.find((pm) => {
      const listed = (pm.model_name || '').toUpperCase();
      return listed.includes(upper) || upper.includes(listed);
    })
    || null;
}

const selectedMotorcycle = computed(() => motorcycles.value.find((m) => m.chassis_number === form.chassis_number) || null);

// Colors for the selected model (price list + this chassis), matching
// the desktop invoice Color combo — including GOLD on CG125 / extra Pridor.
const colorSelectOptions = computed(() => {
  const seen = new Set();
  const out = [];
  const add = (raw) => {
    const value = normalizeColor(raw);
    if (!value || seen.has(value)) return;
    seen.add(value);
    out.push({ value, label: value });
  };
  (selectedProductModel.value?.colors || []).forEach(add);
  if (selectedMotorcycle.value?.color) add(selectedMotorcycle.value.color);
  if (selectedProductModel.value) {
    motorcycles.value
      .filter((m) => (m.model_name || '').toUpperCase() === (selectedProductModel.value.model_name || '').toUpperCase())
      .forEach((m) => add(m.color));
  }
  if (!out.length) knownColors.value.forEach(add);
  return out;
});

// Chassis typed but not in current IN_STOCK list — still sellable when
// Model + Color are chosen (desktop "add as SOLD" path).
const isManualChassis = computed(() => !!form.chassis_number && !selectedMotorcycle.value);

const stockHint = computed(() => {
  const modelName = selectedProductModel.value?.model_name || '';
  const color = (form.color || '').trim().toUpperCase();
  if (!modelName || !color) return '';
  const count = motorcycles.value.filter(
    (m) => m.model_name === modelName && (m.color || '').toUpperCase() === color,
  ).length;
  return `${count} in stock`;
});

const totalAmount = computed(() => {
  const qty = Number(form.quantity) || 1;
  const perUnit = (Number(form.sale_value) || 0) + (Number(form.tax_charged) || 0) + (Number(form.further_tax) || 0);
  return fmt(perUnit * qty);
});

const buyerTypeLabel = computed(() => {
  if (newCustomerCnic.value) return 'Customer';
  return form.buyer_type === 'DEALER' ? 'Dealer' : 'Customer';
});

const confirmPreview = computed(() => ({
  invoiceNumber: nextInvoiceNumber.value || '—',
  environment: fbrEnvironment.value || '—',
  dated: new Date().toLocaleString('en-GB', {
    day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
  }),
  businessName: form.business_name || '—',
  buyerName: form.buyer_name || '—',
  fatherName: form.buyer_father_name || '—',
  cnic: form.buyer_cnic || '—',
  ntn: form.buyer_ntn || '—',
  phone: form.buyer_phone || '—',
  address: form.buyer_address || '—',
  buyerType: buyerTypeLabel.value,
  model: selectedProductModel.value?.model_name || '—',
  color: form.color || '—',
  chassis: form.chassis_number || '—',
  engine: form.engine_number || '—',
  quantity: form.quantity || 1,
  paymentMode: form.payment_mode || '—',
  invoiceType: form.invoice_type || '—',
  refUsin: form.ref_usin || '—',
  saleValue: formatMoney(form.sale_value),
  taxRate: form.tax_rate === '' || form.tax_rate == null ? '—' : String(form.tax_rate),
  taxCharged: formatMoney(form.tax_charged),
  furtherTax: formatMoney(form.further_tax),
  discount: formatMoney(form.discount),
  total: formatMoney(
    ((Number(form.sale_value) || 0) + (Number(form.tax_charged) || 0) + (Number(form.further_tax) || 0))
    * (Number(form.quantity) || 1),
  ),
}));

const FIELD_LABELS = {
  buyer_cnic: 'CNIC',
  buyer_name: 'Name',
  buyer_father_name: 'Father Name',
  buyer_phone: 'Phone',
  buyer_address: 'Address',
  product_model_id: 'Model',
  color: 'Color',
  chassis_number: 'Chassis Number',
  engine_number: 'Engine Number',
  ref_usin: 'Reference USIN',
  sale_value: 'Sale Value',
  tax_charged: 'Tax Charged',
  further_tax: 'Further Tax',
  discount: 'Discount',
};

const touched = reactive({});
const submitted = ref(false);
const serverErrors = ref({});
const suppressFieldTouch = ref(false);

function fieldMessage(field) {
  switch (field) {
    case 'buyer_cnic': return cnicRule(form.buyer_cnic);
    case 'buyer_name': return personNameRule('Buyer name', form.buyer_name);
    case 'buyer_father_name': return personNameRule('Father name', form.buyer_father_name);
    case 'buyer_phone': return phoneRule(form.buyer_phone);
    case 'buyer_address': return addressRule(form.buyer_address);
    case 'product_model_id': return requiredRule('Model is required.', form.product_model_id);
    case 'color': return colorRule(form.color, colorSelectOptions.value.map((option) => option.value));
    case 'chassis_number': return machineNumberRule('Chassis number', form.chassis_number);
    case 'engine_number': return machineNumberRule('Engine number', form.engine_number);
    case 'ref_usin': return referenceUsinRule(form.invoice_type, form.ref_usin);
    case 'sale_value': return amountRule(form.sale_value);
    case 'tax_charged': return moneyNonNegativeRule('Tax charged', form.tax_charged);
    case 'further_tax': return moneyNonNegativeRule('Further tax', form.further_tax);
    case 'discount': return discountRule(form.discount, form.sale_value, form.tax_charged, form.further_tax, form.quantity);
    default: return '';
  }
}

function fieldValue(field) {
  return form[field];
}

function isBlankField(field) {
  const value = fieldValue(field);
  if (field === 'sale_value' || field === 'tax_charged' || field === 'further_tax' || field === 'discount') {
    return value === '' || value === null || value === undefined;
  }
  return !String(value ?? '').trim();
}

function isRequiredMessage(message) {
  return /is required\.?$/i.test(String(message || ''))
    || String(message || '') === 'Sale value must be greater than zero.';
}

const focusedField = ref('');

function shownError(field) {
  const server = serverErrors.value[field];
  if (Array.isArray(server) && server[0]) return server[0];
  if (server) return String(server);
  const client = fieldMessage(field);
  if (!client) return '';
  if (submitted.value) return client;
  if (!touched[field]) return '';
  if (focusedField.value === field) return '';
  if (isBlankField(field) && isRequiredMessage(client)) return '';
  return client;
}

const visibleIssues = computed(() => {
  if (!submitted.value) return [];
  return Object.keys(FIELD_LABELS)
    .filter((field) => shownError(field))
    .map((field) => ({ field, label: FIELD_LABELS[field], message: shownError(field) }));
});

const ntnHint = computed(() => (touched.buyer_ntn || submitted.value ? ntnNote(form.buyer_ntn) : ''));

function onFormFocusIn(event) {
  const holder = event.target?.closest?.('[data-field]');
  focusedField.value = holder?.dataset?.field || '';
}

function onFormFocusOut(event) {
  if (suppressFieldTouch.value) return;
  const holder = event.target?.closest?.('[data-field]');
  if (!holder) return;
  const next = event.relatedTarget;
  if (next && holder.contains(next)) return;
  const field = holder.dataset.field;
  if (!field) return;
  focusedField.value = '';
  touched[field] = true;
}

function resetTouched() {
  Object.keys(touched).forEach((key) => { delete touched[key]; });
}

function focusField(field) {
  const holder = document.getElementById(`field-${field}`);
  if (!holder) return;
  holder.scrollIntoView({ behavior: 'smooth', block: 'center' });
  const control = holder.querySelector('input, select, textarea');
  if (control) control.focus();
}

// Desktop invoice Enter path: move to the next field until Engine Number,
// then Enter submits to FBR (app/qt_ui/main_window.py).
const ENTER_NAV_IDS = [
  'invoice-business-name',
  'field-buyer_cnic',
  'field-buyer_name',
  'field-buyer_father_name',
  'field-buyer_ntn',
  'field-buyer_phone',
  'field-buyer_address',
  'field-buyer_type',
  'field-product_model_id',
  'field-color',
  'field-chassis_number',
  'field-engine_number',
];

function navControl(id) {
  const el = document.getElementById(id);
  if (!el) return null;
  const control = el.matches('input, select, textarea')
    ? el
    : el.querySelector('input:not([disabled]):not([readonly]), select:not([disabled])');
  if (!control || control.disabled || control.readOnly) return null;
  if (control.offsetParent === null) return null;
  return control;
}

function focusNextEnterField(current) {
  const controls = ENTER_NAV_IDS.map(navControl).filter(Boolean);
  const index = controls.indexOf(current);
  const next = index >= 0 ? controls[index + 1] : null;
  if (!next) return;
  next.focus();
  if (next.tagName === 'INPUT' && typeof next.select === 'function') next.select();
}

function onFormKeydown(event) {
  if (event.key !== 'Enter' || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.isComposing) return;
  const el = event.target;
  if (!el || (el.tagName !== 'INPUT' && el.tagName !== 'SELECT')) return;
  if (el.type === 'button' || el.type === 'submit') return;

  if (el.id === 'invoice-business-name' && businessOpen.value && businessResults.value.length) {
    return;
  }

  if (el.closest('#field-buyer_address') && typeof window.__expandAddressShortcode === 'function') {
    if (window.__expandAddressShortcode(el)) {
      event.preventDefault();
      return;
    }
  }

  if (el.closest('#field-engine_number')) {
    event.preventDefault();
    submit();
    return;
  }

  if (el.closest('#field-chassis_number')) {
    if (document.querySelector('[data-chassis-dropdown]')) return;
    event.preventDefault();
    nextTick(() => focusField('engine_number'));
    return;
  }
  event.preventDefault();
  focusNextEnterField(el);
}

const invoiceStats = reactive({ today: 0, month: 0, total: 0 });
let statsTimer = null;

async function loadInvoiceStats() {
  try {
    const data = await getInvoiceStats();
    invoiceStats.today = data.today || 0;
    invoiceStats.month = data.month || 0;
    invoiceStats.total = data.total || 0;
    if (data.next_invoice_number) nextInvoiceNumber.value = data.next_invoice_number;
  } catch {
    // Counts stay at the last known values if the poll fails.
  }
}

const toolbarStuck = ref(false);
function syncToolbarStuck() {
  const bar = document.querySelector('.invoice-page-toolbar');
  if (!bar) {
    toolbarStuck.value = false;
    return;
  }
  const stickAt = window.matchMedia('(max-width: 767px)').matches ? 68 : 0;
  toolbarStuck.value = bar.getBoundingClientRect().top <= stickAt + 1;
}

function onConfirmKeydown(event) {
  if (!confirmOpen.value) return;
  if (event.key === 'Escape') {
    event.preventDefault();
    cancelConfirm();
  }
}

onMounted(async () => {
  window.__invoiceVueConfirm = true;
  await refreshFormOptions();
  loading.value = false;
  loadInvoiceStats();
  statsTimer = window.setInterval(loadInvoiceStats, 5000);
  syncToolbarStuck();
  window.addEventListener('scroll', syncToolbarStuck, { passive: true });
  window.addEventListener('resize', syncToolbarStuck);
  window.addEventListener('keydown', onConfirmKeydown);
});
onUnmounted(() => {
  delete window.__invoiceVueConfirm;
  if (statsTimer) window.clearInterval(statsTimer);
  window.removeEventListener('scroll', syncToolbarStuck);
  window.removeEventListener('resize', syncToolbarStuck);
  window.removeEventListener('keydown', onConfirmKeydown);
});

async function applyPriceFromModelColor() {
  if (!form.product_model_id || !form.color) return;
  const data = await getInvoicePricePreviewByModel(form.product_model_id, form.color);
  if (data.price) {
    form.sale_value = data.price.sale_value;
    form.tax_charged = data.price.tax_charged;
    form.further_tax = data.price.further_tax;
  }
}

async function onModelChange() {
  // Reset color when model changes; prefer first color for that model.
  const colors = colorSelectOptions.value.map((option) => option.value);
  const current = normalizeColor(form.color);
  form.color = colors.includes(current) ? current : (colors[0] || '');
  await applyPriceFromModelColor();
}

async function onColorChange() {
  await applyPriceFromModelColor();
}

async function onChassisChange() {
  if (!(form.chassis_number || '').trim()) {
    form.engine_number = '';
    return;
  }
  if (!selectedMotorcycle.value) {
    // Keep Model/Color as chosen by the user for out-of-stock chassis.
    return;
  }
  const bike = selectedMotorcycle.value;
  form.engine_number = bike.engine_number || '';
  const match = matchProductModel(bike.model_name);
  if (match) form.product_model_id = match.id;
  const color = normalizeColor(bike.color);
  if (color) {
    await nextTick();
    const listed = colorSelectOptions.value.find((option) => option.value === color);
    form.color = listed ? listed.value : color;
  }
  const data = await getInvoicePricePreview(bike.id);
  if (data.price) {
    form.sale_value = data.price.sale_value;
    form.tax_charged = data.price.tax_charged;
    form.further_tax = data.price.further_tax;
  } else {
    await applyPriceFromModelColor();
  }
}

async function submit() {
  errorMessage.value = '';
  errors.value = {};
  serverErrors.value = {};
  submitted.value = true;

  if (visibleIssues.value.length) {
    if (visibleIssues.value.some((issue) => issue.field === 'ref_usin')) fbrAdvancedOpen.value = true;
    await nextTick();
    focusField(visibleIssues.value[0].field);
    return;
  }

  if (!confirmOpen.value) {
    confirmOpen.value = true;
    await nextTick();
    document.getElementById('invoice-confirm-upload')?.focus();
    return;
  }

  confirmOpen.value = false;
  saving.value = true;
  let createdOk = false;
  try {
    const created = await createInvoice({ ...form });
    receipt.value = created;
    copied.value = false;
    clearForm();
    try {
      await refreshFormOptions();
    } catch {
      // The invoice is already saved. A failed options refresh must not hide the receipt.
    }
    createdOk = true;
    loadInvoiceStats();
  } catch (e) {
    const data = e.response?.data;
    if (data && typeof data === 'object') {
      const { detail, ...fieldErrors } = data;
      serverErrors.value = fieldErrors;
      submitted.value = true;
      errorMessage.value = detail || '';
      const firstField = Object.keys(fieldErrors)[0];
      if (firstField === 'ref_usin') fbrAdvancedOpen.value = true;
      if (firstField) {
        await nextTick();
        focusField(firstField);
      }
    } else {
      errorMessage.value = 'Failed to create invoice.';
    }
  } finally {
    saving.value = false;
  }
  if (createdOk) {
    suppressFieldTouch.value = true;
    submitted.value = false;
    resetTouched();
    await nextTick();
    focusAfterPreserve();
    await nextTick();
    resetTouched();
    window.setTimeout(() => { suppressFieldTouch.value = false; }, 800);
  }
}

function clearForm() {
  const keepBuyer = preserveBuyer.value;
  const savedBuyer = keepBuyer ? {
    business_name: form.business_name,
    buyer_cnic: form.buyer_cnic,
    buyer_name: form.buyer_name,
    buyer_father_name: form.buyer_father_name,
    buyer_phone: form.buyer_phone,
    buyer_address: form.buyer_address,
    buyer_ntn: form.buyer_ntn,
    buyer_type: form.buyer_type,
    lastCnic: lastCnicLookup,
    existingName: existingCustomerName.value,
    loaded: loadedFromRecord,
    isNew: newCustomerCnic.value,
  } : null;
  suppressFieldTouch.value = true;
  errorMessage.value = '';
  errors.value = {};
  serverErrors.value = {};
  submitted.value = false;
  resetTouched();
  lastCnicLookup = null;
  loadedFromRecord = false;
  newCustomerCnic.value = false;
  existingCustomerName.value = '';
  form.chassis_number = '';
  form.engine_number = '';
  form.product_model_id = '';
  form.color = '';
  form.business_name = '';
  businessResults.value = [];
  businessOpen.value = false;
  businessActive.value = -1;
  form.buyer_cnic = '';
  form.buyer_name = '';
  form.buyer_father_name = '';
  form.buyer_phone = '';
  form.buyer_address = '';
  form.buyer_ntn = '';
  form.buyer_type = 'INDIVIDUAL';
  form.payment_mode = 'Cash';
  form.invoice_type = '11 - 3rd Schedule New';
  form.ref_usin = '';
  fbrAdvancedOpen.value = false;
  form.quantity = 1;
  form.sale_value = '';
  form.tax_charged = '';
  form.further_tax = '';
  form.discount = 0;
  if (savedBuyer) {
    form.business_name = savedBuyer.business_name;
    form.buyer_cnic = savedBuyer.buyer_cnic;
    form.buyer_name = savedBuyer.buyer_name;
    form.buyer_father_name = savedBuyer.buyer_father_name;
    form.buyer_phone = savedBuyer.buyer_phone;
    form.buyer_address = savedBuyer.buyer_address;
    form.buyer_ntn = savedBuyer.buyer_ntn;
    form.buyer_type = savedBuyer.buyer_type;
    lastCnicLookup = savedBuyer.lastCnic;
    existingCustomerName.value = savedBuyer.existingName;
    loadedFromRecord = savedBuyer.loaded;
    newCustomerCnic.value = savedBuyer.isNew;
  }
}

function formHasData() {
  return !!(
    form.buyer_cnic || form.buyer_name || form.buyer_father_name
    || form.buyer_phone || form.buyer_address || form.chassis_number
    || form.engine_number || form.product_model_id || Number(form.sale_value)
  );
}

async function resetForm() {
  if (formHasData() && !window.confirm('This will clear all entered invoice data. Continue?')) return;
  preserveBuyer.value = false;
  try { localStorage.setItem(PRESERVE_KEY, '0'); } catch { /* ignore */ }
  const box = document.querySelector('.preserve-buyer input');
  if (box) box.checked = false;
  receipt.value = null;
  copied.value = false;
  clearForm();
  loadInvoiceStats();
  await nextTick();
  document.querySelector('#field-buyer_cnic input')?.focus();
}

async function refreshFormOptions() {
  const data = await getInvoiceFormOptions();
  motorcycles.value = data.motorcycles;
  productModels.value = data.product_models;
  knownColors.value = data.known_colors;
  nextInvoiceNumber.value = data.next_invoice_number;
  fbrEnvironment.value = data.environment;
  form.tax_rate = data.default_tax_rate;
}

function dismissReceipt() {
  receipt.value = null;
  copied.value = false;
}

function cancelConfirm() {
  confirmOpen.value = false;
}

async function confirmUpload() {
  await submit();
}

async function copyFbrNumber() {
  const number = receipt.value?.fbr_invoice_number;
  if (!number) return;
  try {
    await navigator.clipboard.writeText(number);
  } catch {
    const field = document.createElement('textarea');
    field.value = number;
    field.setAttribute('readonly', '');
    document.body.appendChild(field);
    field.select();
    document.execCommand('copy');
    field.remove();
  }
  copied.value = true;
  window.clearTimeout(copyTimer);
  copyTimer = window.setTimeout(() => { copied.value = false; }, 2000);
}
</script>

<template>
  <div class="invoice-form">
    <div
      class="invoice-page-toolbar mb-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4"
      :class="{ 'is-stuck': toolbarStuck }"
    >
      <div>
        <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-invoice mr-3"></i>Create Invoice</h1>
        <p class="invoice-toolbar-lede text-gray-600">Create a sales invoice for one motorcycle and upload it to FBR.</p>
      </div>
      <div class="invoice-stats">
        <div class="invoice-stat today" title="Invoices submitted to FBR today (desktop and portal)">
          <span class="invoice-stat-label"><i class="fas fa-calendar-day"></i> Today</span>
          <strong data-stat="today">{{ invoiceStats.today }}</strong>
        </div>
        <div class="invoice-stat month" title="Invoices submitted to FBR this month (desktop and portal)">
          <span class="invoice-stat-label"><i class="fas fa-calendar-alt"></i> This month</span>
          <strong data-stat="month">{{ invoiceStats.month }}</strong>
        </div>
        <div class="invoice-stat total" title="All invoices submitted to FBR (desktop and portal)">
          <span class="invoice-stat-label"><i class="fas fa-cloud-upload-alt"></i> Total</span>
          <strong data-stat="total">{{ invoiceStats.total }}</strong>
        </div>
        <span
          v-if="fbrEnvironment"
          class="inline-flex items-center px-4 py-2 rounded-lg text-sm font-semibold whitespace-nowrap"
          :class="fbrEnvironment === 'PRODUCTION' ? 'bg-green-100 text-green-800 border border-green-300' : 'bg-amber-100 text-amber-800 border border-amber-300'"
          title="Active FBR environment - invoices are uploaded here"
        >
          <i class="fas fa-satellite-dish mr-2"></i>FBR: {{ fbrEnvironment }}
        </span>
      </div>
    </div>

    <LoadingSpinner v-if="loading" />

    <template v-else>
    <Teleport to="body">
    <section
      v-if="receipt"
      id="invoice-receipt"
      class="fiscal-receipt"
      :class="receiptReady ? 'is-ready' : 'is-held'"
      role="status"
      aria-live="polite"
      title="Drag to move"
    >
      <div class="fiscal-main">
        <p class="fiscal-kicker">
          <i class="fas" :class="receiptReady ? 'fa-check-circle' : 'fa-clock'"></i>
          {{ receiptReady ? 'Uploaded to FBR' : (receipt.sync_status === 'FAILED' ? 'Saved locally. FBR rejected this invoice.' : 'Saved locally. FBR has not confirmed it yet.') }}
        </p>
        <template v-if="receiptReady">
          <p class="fiscal-label">FBR Invoice Number</p>
          <p class="fiscal-number">{{ receipt.fbr_invoice_number }}</p>
          <button type="button" class="fiscal-copy" @click="copyFbrNumber">
            <i class="fas" :class="copied ? 'fa-check' : 'fa-copy'"></i>
            {{ copied ? 'Copied' : 'Copy number' }}
          </button>
        </template>
        <p v-if="!receiptReady && receipt.fbr_response_message" class="fiscal-held-message">{{ receipt.fbr_response_message }}</p>
        <p class="fiscal-meta">
          <span>Invoice {{ receipt.invoice_number }}</span>
          <span v-if="receipt.customer_name">{{ receipt.customer_name }}</span>
          <span v-if="receiptChassis">{{ receiptChassis }}</span>
          <span>Rs. {{ fmt(receipt.total_amount) }}</span>
        </p>
      </div>
      <div v-if="receiptReady && receipt.qr_code_base64" class="fiscal-qr">
        <img
          :src="`data:image/png;base64,${receipt.qr_code_base64}`"
          :alt="`QR code for FBR invoice ${receipt.fbr_invoice_number}`"
        />
        <span>Scan to verify</span>
      </div>
      <button type="button" class="fiscal-dismiss" @click="dismissReceipt" aria-label="Dismiss this invoice result">
        <i class="fas fa-times"></i>
      </button>
    </section>
    </Teleport>

    <div class="invoice-card bg-white rounded-xl p-8 card-shadow max-w-4xl">
      <div class="invoice-meta-row mb-6">
        <p class="invoice-meta">
          <i class="fas fa-hashtag"></i>Next invoice number: <strong data-next-invoice>{{ nextInvoiceNumber }}</strong>
          <button type="button" class="invoice-meta-refresh" title="Refresh next invoice number" @click="loadInvoiceStats">
            <i class="fas fa-sync-alt"></i>
          </button>
        </p>
        <label class="preserve-buyer">
          <input type="checkbox" :checked="preserveBuyer" @change="onPreserveToggle" />
          Keep buyer details after submit
        </label>
      </div>

      <p v-if="errorMessage" class="mb-6 p-4 bg-red-50 text-red-700 rounded-lg text-sm">{{ errorMessage }}</p>

      <form novalidate @submit.prevent="submit" @focusin="onFormFocusIn" @focusout="onFormFocusOut" @keydown="onFormKeydown($event)">
        <div v-if="visibleIssues.length" class="validation-banner" role="alert">
          <p class="validation-title">
            <i class="fas fa-exclamation-triangle"></i>
            Please fix {{ visibleIssues.length }} item{{ visibleIssues.length === 1 ? '' : 's' }} before submitting
          </p>
          <p class="validation-body">
            <button
              v-for="issue in visibleIssues"
              :key="issue.field"
              type="button"
              @click="focusField(issue.field)"
            >{{ issue.label }}</button>
          </p>
        </div>

        <h3 class="section-title"><i class="fas fa-user"></i>Buyer</h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-6 mb-6">
          <div class="sm:col-span-2 business-lookup">
            <label for="invoice-business-name">Business Name</label>
            <input
              id="invoice-business-name"
              :value="form.business_name"
              class="buyer-uppercase"
              placeholder="TYPE A BUSINESS NAME..."
              autocomplete="off"
              @input="onBusinessInput($event.target.value)"
              @keydown="onBusinessKeydown"
              @focus="form.business_name.trim() && businessResults.length && (businessOpen = true)"
              @blur="closeBusinessList"
            />
            <div v-if="businessOpen" class="business-menu" role="listbox">
              <button
                v-for="(dealer, index) in businessResults"
                :key="dealer.id"
                type="button"
                role="option"
                :class="{ 'is-active': index === businessActive }"
                :aria-selected="index === businessActive"
                @mouseenter="businessActive = index"
                @mousedown.prevent="selectBusiness(dealer)"
              >
                <span class="business-title">{{ dealer.business_name }}</span>
                <span class="business-meta">{{ dealer.name }}<template v-if="dealer.phone"> · {{ dealer.phone }}</template></span>
              </button>
              <p v-if="!businessResults.length" class="business-empty">No matching business</p>
            </div>
          </div>
          <div id="field-buyer_cnic" data-field="buyer_cnic">
            <FormField
              label="CNIC" required placeholder="33302-0085847-5" maxlength="15"
              autocomplete="off" inputmode="numeric"
              :model-value="form.buyer_cnic" @update:modelValue="onCnicInput"
              :error="shownError('buyer_cnic')"
            />
            <p v-if="existingCustomerName" class="existing-customer-note">
              <i class="fas fa-check-circle"></i> Existing customer: {{ existingCustomerName }}
            </p>
          </div>
          <div id="field-buyer_name" data-field="buyer_name">
            <FormField
              label="Name" required placeholder="E.G. MUHAMMAD ALI" class="buyer-uppercase"
              :model-value="form.buyer_name" @update:modelValue="onNameInput"
              :error="shownError('buyer_name')"
            />
          </div>
          <div id="field-buyer_father_name" data-field="buyer_father_name">
            <FormField
              label="Father Name" required placeholder="E.G. AHMED KHAN" class="buyer-uppercase"
              :model-value="form.buyer_father_name" @update:modelValue="onFatherNameInput"
              :error="shownError('buyer_father_name')"
            />
          </div>
          <div id="field-buyer_ntn" data-field="buyer_ntn">
            <FormField
              label="NTN" placeholder="1234567-8 (optional)" maxlength="9"
              :model-value="form.buyer_ntn" @update:modelValue="onNtnInput"
            />
            <p v-if="ntnHint" class="ntn-note">{{ ntnHint }}</p>
          </div>
          <div id="field-buyer_phone" data-field="buyer_phone">
            <FormField
              label="Phone" required placeholder="03021425133" maxlength="11"
              :model-value="form.buyer_phone" @update:modelValue="onPhoneInput"
              :error="shownError('buyer_phone')"
            />
          </div>
          <div id="field-buyer_address" data-field="buyer_address">
            <AddressShortcodeField
              label="Address" required placeholder="HOUSE/STREET, AREA, CITY"
              class="buyer-uppercase"
              :model-value="form.buyer_address" @update:modelValue="onAddressInput"
              :error="shownError('buyer_address')"
            />
          </div>
          <div id="field-buyer_type" data-field="buyer_type">
            <template v-if="newCustomerCnic">
              <label>Buyer Type</label>
              <input value="Customer" readonly />
              <p class="new-customer-note">This CNIC is not on file. The buyer details will be saved as a customer.</p>
            </template>
            <FormField
              v-else
              label="Buyer Type" type="select" v-model="form.buyer_type"
              :options="[{ value: 'INDIVIDUAL', label: 'Customer' }, { value: 'DEALER', label: 'Dealer' }]"
            />
          </div>
        </div>

        <!-- Matches desktop invoice "Product & Payment Details" group exactly -->
        <section class="product-payment-section mb-8">
          <header class="product-payment-header">PRODUCT &amp; PAYMENT DETAILS</header>
          <div class="product-payment-body grid grid-cols-1 sm:grid-cols-2 gap-x-8 gap-y-5">
            <div id="field-product_model_id" data-field="product_model_id">
              <FormField
                label="Model" type="select" required
                v-model="form.product_model_id" :options="productModelOptions"
                @update:modelValue="onModelChange"
                :error="shownError('product_model_id')"
              />
            </div>
            <div id="field-color" data-field="color">
              <FormField
                label="Color" type="select" required
                v-model="form.color" :options="colorSelectOptions"
                @update:modelValue="onColorChange"
                :error="shownError('color')"
              />
              <p v-if="stockHint" class="stock-hint">{{ stockHint }}</p>
            </div>

            <div id="field-chassis_number" data-field="chassis_number">
              <SearchableSelect
                label="Chassis Number" required allow-custom input-shows-value
                placeholder="Type chassis number..."
                v-model="form.chassis_number" :options="motorcycleOptions"
                @update:modelValue="onChassisChange"
                @picked="(value) => { if (value) focusField('engine_number'); }"
                :error="shownError('chassis_number')"
              />
            </div>
            <div id="field-engine_number" data-field="engine_number">
              <FormField
                label="Engine Number" required placeholder="Engine number"
                v-model="form.engine_number" :error="shownError('engine_number')"
              />
            </div>

            <FormField
              label="Payment Mode" type="select" v-model="form.payment_mode"
              :options="[
                { value: 'Cash', label: 'Cash' }, { value: 'Card', label: 'Card' },
                { value: 'Gift Voucher', label: 'Gift Voucher' }, { value: 'Loyalty Card', label: 'Loyalty Card' },
                { value: 'Mixed', label: 'Mixed' }, { value: 'Cheque', label: 'Cheque' },
              ]"
            />
            <div>
              <label class="block text-sm font-semibold text-gray-700 mb-2">Quantity</label>
              <input
                type="number"
                :value="form.quantity"
                min="1"
                max="1"
                readonly
                disabled
                class="qty-spin w-full px-4 py-3 border border-gray-300 rounded-lg bg-gray-100 text-gray-600"
              />
            </div>

            <p v-if="isManualChassis" class="sm:col-span-2 text-sm text-amber-700 -mt-1">
              <i class="fas fa-info-circle mr-1"></i>
              Chassis not in current stock — Model and Color above will create it as a sold frame on submit.
            </p>
          </div>
        </section>

        <div class="fbr-advanced mb-8">
          <button
            type="button"
            class="fbr-advanced-toggle"
            :aria-expanded="fbrAdvancedOpen"
            @click="fbrAdvancedOpen = !fbrAdvancedOpen"
          >
            {{ fbrAdvancedOpen ? '▼' : '▶' }}  ADVANCED FBR FIELDS (OPTIONAL)
          </button>
          <div v-show="fbrAdvancedOpen" class="fbr-advanced-body">
            <div>
              <label>Invoice Type</label>
              <select v-model="form.invoice_type" @change="onInvoiceTypeChanged">
                <option v-for="opt in INVOICE_TYPE_OPTIONS" :key="opt.value" :value="opt.value">
                  {{ opt.label }}
                </option>
              </select>
            </div>
            <div id="field-ref_usin" data-field="ref_usin">
              <FormField
                label="Reference USIN (RefUSIN)"
                :required="refUsinRequired(form.invoice_type)"
                placeholder="Required for Debit/Credit notes. Leave blank for New invoices."
                v-model="form.ref_usin"
                :error="shownError('ref_usin')"
              />
            </div>
          </div>
        </div>

        <h3 class="section-title"><i class="fas fa-coins"></i>Pricing</h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-6 mb-6">
          <div id="field-sale_value" data-field="sale_value">
            <FormField
              label="Sale Value (per unit, excl. tax)" type="number" required placeholder="0.00"
              v-model="form.sale_value" :error="shownError('sale_value')"
            />
          </div>
          <div>
            <label class="block text-sm font-semibold text-gray-700 mb-2">Tax Rate (%)</label>
            <input
              type="text" readonly :value="form.tax_rate"
              class="w-full px-4 py-3 border border-gray-300 rounded-lg bg-gray-50 text-gray-600"
            />
          </div>
          <div id="field-tax_charged" data-field="tax_charged">
            <FormField label="Tax Charged (per unit)" type="number" placeholder="0.00" v-model="form.tax_charged" :error="shownError('tax_charged')" />
          </div>
          <div id="field-further_tax" data-field="further_tax">
            <FormField label="Further Tax (per unit)" type="number" placeholder="0.00" v-model="form.further_tax" :error="shownError('further_tax')" />
          </div>
          <div id="field-discount" data-field="discount">
            <FormField label="Discount" type="number" placeholder="0.00" v-model="form.discount" :error="shownError('discount')" />
          </div>
        </div>

        <p class="total-bar mb-6"><span>Total Amount</span><strong>Rs. {{ totalAmount }}</strong></p>

        <div class="invoice-form-actions">
          <button type="button" class="btn-reset" @click="resetForm">
            <i class="fas fa-undo mr-2"></i>Reset Form
          </button>
          <router-link :to="{ name: 'admin-invoices' }" class="btn-cancel px-6 py-3 bg-gray-200 text-gray-700 font-semibold rounded-lg hover:bg-gray-300 transition">
            Cancel
          </router-link>
          <button
            type="submit" :disabled="saving"
            class="btn-submit px-6 py-3 bg-gradient-to-r from-blue-500 to-blue-600 text-white font-semibold rounded-lg hover:shadow-lg transition-all disabled:opacity-60 disabled:cursor-not-allowed"
          >
            <i class="fas fa-paper-plane mr-2"></i>{{ saving ? 'Uploading to FBR...' : 'Create & Upload' }}
          </button>
        </div>
      </form>
    </div>
    </template>

    <Teleport to="body">
      <div
        v-if="confirmOpen"
        id="invoice-confirm-dialog"
        class="invoice-confirm-overlay"
        role="dialog"
        aria-modal="true"
        aria-labelledby="invoice-confirm-title"
        @click.self="cancelConfirm"
      >
        <div class="invoice-confirm-card">
          <header class="invoice-confirm-head">
            <div>
              <p class="invoice-confirm-kicker">Review before FBR upload</p>
              <h2 id="invoice-confirm-title">Confirm this invoice</h2>
              <p class="invoice-confirm-note">Check every field. Confirming will submit this invoice to FBR.</p>
            </div>
            <span
              class="invoice-confirm-env"
              :class="confirmPreview.environment === 'PRODUCTION' ? 'is-prod' : 'is-sand'"
            >FBR {{ confirmPreview.environment }}</span>
          </header>

          <div class="invoice-confirm-paper">
            <div class="invoice-confirm-meta">
              <div>
                <span>Invoice</span>
                <strong>{{ confirmPreview.invoiceNumber }}</strong>
              </div>
              <div>
                <span>Date</span>
                <strong>{{ confirmPreview.dated }}</strong>
              </div>
            </div>

            <h3>Buyer</h3>
            <dl class="invoice-confirm-grid">
              <div><dt>Business Name</dt><dd>{{ confirmPreview.businessName }}</dd></div>
              <div><dt>Name</dt><dd>{{ confirmPreview.buyerName }}</dd></div>
              <div><dt>Father Name</dt><dd>{{ confirmPreview.fatherName }}</dd></div>
              <div><dt>CNIC</dt><dd>{{ confirmPreview.cnic }}</dd></div>
              <div><dt>NTN</dt><dd>{{ confirmPreview.ntn }}</dd></div>
              <div><dt>Phone</dt><dd>{{ confirmPreview.phone }}</dd></div>
              <div class="span-2"><dt>Address</dt><dd>{{ confirmPreview.address }}</dd></div>
              <div><dt>Buyer Type</dt><dd>{{ confirmPreview.buyerType }}</dd></div>
            </dl>

            <h3>Product &amp; Payment</h3>
            <table class="invoice-confirm-table">
              <thead>
                <tr>
                  <th>Model</th>
                  <th>Color</th>
                  <th>Chassis</th>
                  <th>Engine</th>
                  <th>Qty</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>{{ confirmPreview.model }}</td>
                  <td>{{ confirmPreview.color }}</td>
                  <td>{{ confirmPreview.chassis }}</td>
                  <td>{{ confirmPreview.engine }}</td>
                  <td>{{ confirmPreview.quantity }}</td>
                </tr>
              </tbody>
            </table>
            <dl class="invoice-confirm-grid">
              <div><dt>Payment Mode</dt><dd>{{ confirmPreview.paymentMode }}</dd></div>
              <div><dt>Invoice Type</dt><dd>{{ confirmPreview.invoiceType }}</dd></div>
              <div v-if="confirmPreview.refUsin !== '—'" class="span-2">
                <dt>Reference USIN</dt><dd>{{ confirmPreview.refUsin }}</dd>
              </div>
            </dl>

            <h3>Pricing</h3>
            <dl class="invoice-confirm-totals">
              <div><dt>Sale Value</dt><dd>Rs. {{ confirmPreview.saleValue }}</dd></div>
              <div><dt>Tax Rate</dt><dd>{{ confirmPreview.taxRate }}%</dd></div>
              <div><dt>Tax Charged</dt><dd>Rs. {{ confirmPreview.taxCharged }}</dd></div>
              <div><dt>Further Tax</dt><dd>Rs. {{ confirmPreview.furtherTax }}</dd></div>
              <div><dt>Discount</dt><dd>Rs. {{ confirmPreview.discount }}</dd></div>
              <div class="is-total"><dt>Total Amount</dt><dd>Rs. {{ confirmPreview.total }}</dd></div>
            </dl>
          </div>

          <footer class="invoice-confirm-actions">
            <button type="button" class="invoice-confirm-cancel" @click="cancelConfirm">Cancel</button>
            <button
              id="invoice-confirm-upload"
              type="button"
              class="invoice-confirm-upload"
              :disabled="saving"
              @click="confirmUpload"
            >
              <i class="fas fa-paper-plane mr-2"></i>
              {{ saving ? 'Uploading to FBR...' : 'Confirm & Upload to FBR' }}
            </button>
          </footer>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
/*
 * Look of the Create Invoice form only. Everything is scoped to .invoice-form
 * (and reaches into FormField / SearchableSelect via :deep) so the shared
 * components - and every other portal form - are left exactly as they were.
 */

.invoice-page-toolbar {
  position: sticky;
  top: 0;
  z-index: 45;
  width: 100%;
  box-sizing: border-box;
  margin: 0 0 1.25rem;
  padding: 0.15rem 0 0.9rem;
  background: #f9fafb;
  border-bottom: 1px solid transparent;
  transition: box-shadow 0.2s ease, border-color 0.2s ease;
}
@media (max-width: 767px) {
  .invoice-page-toolbar { top: 4.25rem; }
}
.invoice-page-toolbar.is-stuck {
  border-bottom-color: #e5e7eb;
  box-shadow: 0 10px 24px -16px rgba(15, 23, 42, 0.3);
}
.invoice-page-toolbar.is-stuck h1 {
  font-size: 1.35rem;
  margin-bottom: 0;
}
.invoice-page-toolbar.is-stuck .invoice-toolbar-lede { display: none; }

.invoice-stats {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  gap: 0.65rem;
}
.invoice-stat {
  min-width: 7.5rem;
  padding: 0.55rem 0.85rem 0.6rem;
  border-radius: 12px;
  border: 1px solid #e2e8f0;
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.invoice-stat-label {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  font-size: 0.68rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #64748b;
}
.invoice-stat strong {
  display: block;
  margin-top: 0.15rem;
  font-size: 1.45rem;
  font-weight: 800;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
}
.invoice-stat.today { border-left: 4px solid #2578b5; }
.invoice-stat.today strong { color: #1d4ed8; }
.invoice-stat.month { border-left: 4px solid #8340a0; }
.invoice-stat.month strong { color: #7e22ce; }
.invoice-stat.total { border-left: 4px solid #17934d; }
.invoice-stat.total strong { color: #15803d; }

/* ---- card + headings ---- */
.invoice-card {
  border: 1px solid #e5e7eb;
  border-radius: 16px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 8px 24px -12px rgba(15, 23, 42, 0.12);
}

.fiscal-receipt {
  position: fixed;
  z-index: 48;
  right: 1.25rem;
  bottom: 1.25rem;
  left: auto;
  top: auto;
  display: flex;
  align-items: center;
  gap: 1.5rem;
  width: min(40rem, calc(100vw - 2.5rem));
  max-width: min(40rem, calc(100vw - 2.5rem));
  max-height: calc(100vh - 6.5rem);
  overflow: auto;
  margin: 0;
  padding: 1.25rem 3rem 1.25rem 1.35rem;
  background: #ffffff;
  border: 1px solid #bbf7d0;
  border-left: 5px solid #15803d;
  border-radius: 16px;
  box-shadow: 0 10px 40px -12px rgba(15, 23, 42, 0.35), 0 12px 28px -18px rgba(21, 128, 61, 0.55);
  pointer-events: auto;
  cursor: grab;
  user-select: none;
}
.fiscal-receipt.is-dragging {
  cursor: grabbing;
}
.fiscal-receipt button {
  cursor: pointer;
  user-select: auto;
}
.fiscal-receipt.is-held {
  border-color: #fde68a;
  border-left-color: #d97706;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 12px 28px -18px rgba(217, 119, 6, 0.45);
}
.fiscal-main { flex: 1; min-width: 0; }
.fiscal-kicker {
  display: flex;
  align-items: center;
  gap: 0.45rem;
  margin: 0 0 0.7rem;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #166534;
}
.fiscal-receipt.is-held .fiscal-kicker { color: #92400e; }
.fiscal-label {
  margin: 0;
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #64748b;
}
.fiscal-number {
  margin: 0.15rem 0 0.65rem;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 1.65rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  line-height: 1.15;
  color: #0f172a;
  word-break: break-all;
}
.fiscal-copy {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.35rem 0.75rem;
  font-size: 0.8rem;
  font-weight: 700;
  color: #166534;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  border-radius: 999px;
  cursor: pointer;
}
.fiscal-copy:hover { background: #dcfce7; }
.fiscal-held-message {
  margin: 0 0 0.75rem;
  font-size: 0.92rem;
  line-height: 1.45;
  color: #78350f;
}
.fiscal-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem 0.9rem;
  margin: 0.85rem 0 0;
  font-size: 0.82rem;
  font-weight: 600;
  color: #475569;
}
.fiscal-meta span + span { padding-left: 0.9rem; border-left: 1px solid #e2e8f0; }
.fiscal-qr {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.35rem;
  flex-shrink: 0;
}
.fiscal-qr img {
  width: 132px;
  height: 132px;
  padding: 6px;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
}
.fiscal-qr span {
  font-size: 0.7rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #64748b;
}
.fiscal-dismiss {
  position: absolute;
  top: 0.75rem;
  right: 0.75rem;
  width: 32px;
  height: 32px;
  color: #64748b;
  background: transparent;
  border: 0;
  border-radius: 8px;
  cursor: pointer;
}
.fiscal-dismiss:hover { color: #0f172a; background: #f1f5f9; }
@media (max-width: 640px) {
  .fiscal-receipt {
    flex-direction: column;
    align-items: flex-start;
    right: 0.75rem;
    bottom: 0.75rem;
    width: calc(100vw - 1.5rem);
    max-width: calc(100vw - 1.5rem);
    max-height: 42vh;
    padding-right: 2.75rem;
  }
  .fiscal-number { font-size: 1.25rem; }
  .fiscal-qr img { width: 88px; height: 88px; }
}

.invoice-meta {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.4rem 0.95rem;
  font-size: 0.8125rem;
  color: #64748b;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 999px;
}
.validation-banner {
  margin-bottom: 1.5rem;
  padding: 0.9rem 1.1rem;
  background: #fdeeed;
  border: 1px solid #f3c4c0;
  border-left: 5px solid #c0392b;
  border-radius: 12px;
}
.validation-title {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0 0 0.45rem;
  color: #8f2a20;
  font-size: 0.95rem;
  font-weight: 800;
}
.validation-body { margin: 0; display: flex; flex-wrap: wrap; gap: 0.4rem; }
.validation-body button {
  padding: 0.15rem 0.55rem;
  color: #8f2a20;
  font-size: 0.8rem;
  font-weight: 700;
  background: #fff;
  border: 1px solid #f3c4c0;
  border-radius: 999px;
  cursor: pointer;
}
.validation-body button:hover { background: #fff5f4; }
.ntn-note { margin-top: 0.35rem; font-size: 0.78rem; font-weight: 600; color: #9a6700; }
.new-customer-note { margin-top: 0.35rem; font-size: 0.78rem; font-weight: 600; color: #1d4ed8; }

.business-lookup { position: relative; }
.business-menu {
  position: absolute;
  z-index: 30;
  left: 0;
  right: 0;
  margin-top: 0.25rem;
  max-height: 16rem;
  overflow-y: auto;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  box-shadow: 0 12px 28px -16px rgba(15, 23, 42, 0.45);
}
.business-menu button {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  width: 100%;
  padding: 0.55rem 0.9rem;
  text-align: left;
  background: #fff;
  border: 0;
  border-bottom: 1px solid #f1f5f9;
  cursor: pointer;
}
.business-menu button.is-active,
.business-menu button:hover { background: #eff6ff; }
.business-title { font-size: 0.9rem; font-weight: 700; color: #0f172a; }
.business-meta { font-size: 0.75rem; color: #64748b; }
.business-empty { margin: 0; padding: 0.7rem 0.9rem; font-size: 0.85rem; color: #64748b; }

.invoice-meta i { color: #94a3b8; font-size: 0.75rem; }
.invoice-meta strong { color: #0f172a; font-weight: 700; letter-spacing: 0.02em; }
.invoice-meta-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.85rem 1.25rem;
}
.invoice-meta-refresh {
  margin-left: 0.35rem;
  padding: 0.1rem 0.35rem;
  color: #64748b;
  background: transparent;
  border: 0;
  cursor: pointer;
}
.invoice-meta-refresh:hover { color: #1d4ed8; }
.preserve-buyer {
  display: inline-flex;
  align-items: center;
  gap: 0.45rem;
  font-size: 0.85rem;
  font-weight: 700;
  color: #1e293b;
  cursor: pointer;
  user-select: none;
}
.preserve-buyer input { width: 1rem; height: 1rem; accent-color: #2563eb; }
.existing-customer-note {
  margin-top: 0.35rem;
  font-size: 0.78rem;
  font-weight: 700;
  color: #15803d;
}
.name-lookup { position: relative; }
.recent-customers-btn {
  position: absolute;
  top: 0;
  right: 0;
  z-index: 2;
  padding: 0.15rem 0.55rem;
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #1d4ed8;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 999px;
  cursor: pointer;
}
.recent-customers-btn:hover { background: #dbeafe; }
.recent-panel {
  position: absolute;
  z-index: 40;
  left: 0;
  right: 0;
  margin-top: 0.25rem;
  max-height: 18rem;
  overflow-y: auto;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 16px 32px -12px rgba(15, 23, 42, 0.28);
}
.recent-panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.55rem 0.85rem;
  font-size: 0.78rem;
  border-bottom: 1px solid #e2e8f0;
}
.recent-panel-head button { background: none; border: 0; color: #64748b; cursor: pointer; }
.recent-panel > button {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  width: 100%;
  padding: 0.55rem 0.9rem;
  text-align: left;
  background: #fff;
  border: 0;
  border-bottom: 1px solid #f1f5f9;
  cursor: pointer;
}
.recent-panel > button.is-active,
.recent-panel > button:hover { background: #eff6ff; }

.section-title {
  display: flex;
  align-items: center;
  gap: 0.65rem;
  margin: 0 0 1.25rem;
  padding-bottom: 0.7rem;
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  color: #1e3a8a;
  border-bottom: 1px solid #e2e8f0;
}
.section-title i {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  font-size: 0.8rem;
  color: #2563eb;
  background: #eff6ff;
  border-radius: 8px;
}

/* ---- labels ---- */
.invoice-form :deep(label) {
  display: block;
  margin-bottom: 0.4rem;
  font-size: 0.8125rem;
  font-weight: 600;
  letter-spacing: 0.01em;
  color: #334155;
}
.invoice-form :deep(label .text-red-500) { color: #dc2626; font-weight: 700; }

/* ---- text inputs, number inputs, selects, textareas ---- */
/* :where() keeps the "not a checkbox/radio" guard from adding specificity, so
   the readonly / error / hover / focus rules below can override these. */
.invoice-form :deep(input:where(:not([type='checkbox'], [type='radio']))),
.invoice-form :deep(select),
.invoice-form :deep(textarea) {
  width: 100%;
  min-height: 46px;
  padding: 0.65rem 0.95rem;
  font-size: 0.9375rem;
  line-height: 1.4;
  color: #0f172a;
  background-color: #ffffff;
  border: 1.5px solid #cbd5e1;
  border-radius: 10px;
  box-shadow: 0 1px 1px rgba(15, 23, 42, 0.03);
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, background-color 0.15s ease;
}
.invoice-form :deep(input::placeholder),
.invoice-form :deep(textarea::placeholder) { color: #9aa5b4; }

.invoice-form :deep(.buyer-uppercase input),
.invoice-form :deep(input.buyer-uppercase) {
  text-transform: uppercase;
}

.invoice-form :deep(input:where(:not([type='checkbox'], [type='radio'])):hover),
.invoice-form :deep(select:hover),
.invoice-form :deep(textarea:hover) { border-color: #94a3b8; }

.invoice-form :deep(input:where(:not([type='checkbox'], [type='radio'])):focus),
.invoice-form :deep(select:focus),
.invoice-form :deep(textarea:focus) {
  border-color: #2563eb;
  background-color: #ffffff;
  box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.14);
}

/* dropdown arrow for <select> */
.invoice-form :deep(select) {
  appearance: none;
  -webkit-appearance: none;
  padding-right: 2.6rem;
  cursor: pointer;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 20 20' fill='none' stroke='%2364748b' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M5 7.5l5 5 5-5'/%3E%3C/svg%3E");
  background-repeat: no-repeat;
  background-position: right 0.9rem center;
  background-size: 16px;
}

/* read-only (calculated) fields */
.invoice-form :deep(input[readonly]) {
  color: #64748b;
  background-color: #f1f5f9;
  border-style: dashed;
  box-shadow: none;
  cursor: default;
}
.invoice-form :deep(input[readonly]:hover) { border-color: #cbd5e1; }
.invoice-form :deep(input[readonly]:focus) { box-shadow: none; border-color: #cbd5e1; }

/* ---- validation ---- */
.invoice-form :deep(p.text-red-600) {
  margin-top: 0.35rem;
  font-size: 0.78rem;
  font-weight: 500;
  color: #dc2626;
}
.invoice-form :deep(input:has(+ p.text-red-600)),
.invoice-form :deep(select:has(+ p.text-red-600)),
.invoice-form :deep(textarea:has(+ p.text-red-600)),
.invoice-form :deep(.relative:has(+ p.text-red-600) input) {
  border-color: #f87171;
  background-color: #fef2f2;
}
.invoice-form :deep(input:has(+ p.text-red-600):focus),
.invoice-form :deep(select:has(+ p.text-red-600):focus),
.invoice-form :deep(textarea:has(+ p.text-red-600):focus),
.invoice-form :deep(.relative:has(+ p.text-red-600) input:focus) {
  border-color: #dc2626;
  box-shadow: 0 0 0 4px rgba(220, 38, 38, 0.14);
}

/* ---- Chassis Number search dropdown ---- */
.invoice-form :deep(.absolute.z-20) {
  margin-top: 6px;
  overflow-x: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 16px 32px -12px rgba(15, 23, 42, 0.25);
}
.invoice-form :deep(.absolute.z-20 .cursor-pointer) {
  padding: 0.6rem 1rem;
  font-size: 0.875rem;
  color: #334155;
  border-bottom: 1px solid #f1f5f9;
}
.invoice-form :deep(.absolute.z-20 .cursor-pointer:last-child) { border-bottom: none; }
.invoice-form :deep(.absolute.z-20 .cursor-pointer:hover),
.invoice-form :deep(.absolute.z-20 .cursor-pointer.bg-blue-50) { color: #1d4ed8; background: #eff6ff; }

/* ---- total ---- */
.total-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 1rem 1.25rem;
  background: linear-gradient(135deg, #eff6ff 0%, #e0ecff 100%);
  border: 1px solid #bfdbfe;
  border-radius: 12px;
}
.total-bar span { font-size: 0.8125rem; font-weight: 600; letter-spacing: 0.04em; text-transform: uppercase; color: #1e40af; }
.total-bar strong { font-size: 1.5rem; font-weight: 800; color: #1e3a8a; font-variant-numeric: tabular-nums; }

/* Keep Reset / Cancel / Create & Upload visible while the invoice form scrolls. */
.invoice-form-actions {
  position: sticky;
  bottom: 0;
  z-index: 40;
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 1rem;
  margin: 2rem -2rem -2rem;
  padding: 0.9rem 2rem 1.1rem;
  background: rgba(255, 255, 255, 0.96);
  border-top: 1px solid #e5e7eb;
  border-radius: 0 0 16px 16px;
  box-shadow: 0 -12px 24px -18px rgba(15, 23, 42, 0.35);
  backdrop-filter: blur(8px);
  -webkit-backdrop-filter: blur(8px);
}
.invoice-form-actions .btn-reset,
.invoice-form-actions .btn-cancel,
.invoice-form-actions .btn-submit {
  flex-shrink: 0;
  white-space: nowrap;
}
@media (max-width: 640px) {
  .invoice-form-actions {
    flex-wrap: wrap;
    justify-content: stretch;
    gap: 0.65rem;
  }
  .invoice-form-actions .btn-reset,
  .invoice-form-actions .btn-cancel,
  .invoice-form-actions .btn-submit {
    flex: 1 1 auto;
  }
}

/* ---- buttons ---- */
.btn-cancel,
.btn-submit {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 46px;
  padding: 0 1.6rem;
  font-size: 0.9375rem;
  font-weight: 600;
  border-radius: 10px;
  transition: transform 0.15s ease, box-shadow 0.15s ease, background-color 0.15s ease;
}
.btn-reset {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 46px;
  padding: 0 1.4rem;
  font-size: 0.9375rem;
  font-weight: 600;
  color: #9a3412;
  background: #fff7ed;
  border: 1.5px solid #fdba74;
  border-radius: 10px;
  cursor: pointer;
}
.btn-reset:hover { background: #ffedd5; }
.btn-cancel { color: #334155; background: #ffffff; border: 1.5px solid #cbd5e1; }
.btn-cancel:hover { background: #f1f5f9; border-color: #94a3b8; }
.btn-submit {
  color: #ffffff;
  background-image: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%);
  border: none;
  box-shadow: 0 6px 14px -6px rgba(37, 99, 235, 0.7);
}
.btn-submit:hover:not(:disabled) { transform: translateY(-1px); box-shadow: 0 10px 20px -8px rgba(37, 99, 235, 0.75); }
.btn-submit:focus-visible,
.btn-cancel:focus-visible { outline: none; box-shadow: 0 0 0 4px rgba(37, 99, 235, 0.25); }
.btn-submit:disabled { opacity: 0.55; box-shadow: none; }

/* Desktop-matched Product & Payment Details card */
.product-payment-section {
  border-radius: 12px;
  overflow: visible;
  border: 1px solid #a7d7b5;
  background: #f3faf5;
}
.product-payment-header {
  margin: 0;
  padding: 0.7rem 1.15rem;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  color: #ffffff;
  background: linear-gradient(135deg, #1e7e4c 0%, #17663d 100%);
}
.product-payment-body {
  padding: 1.25rem 1.15rem 1.35rem;
}
.stock-hint {
  margin-top: 0.35rem;
  font-size: 0.75rem;
  color: #1e7e4c;
  font-weight: 600;
}
.qty-spin {
  cursor: not-allowed;
}

.fbr-advanced {
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid #c4b5fd;
}
.fbr-advanced-toggle {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 0.5rem;
  padding: 0.85rem 1.15rem;
  border: none;
  cursor: pointer;
  text-align: left;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.08em;
  color: #ffffff;
  background: linear-gradient(135deg, #6d28d9 0%, #5b21b6 100%);
}
.fbr-advanced-toggle:hover { filter: brightness(1.05); }
.fbr-advanced-body {
  display: grid;
  grid-template-columns: 1fr;
  gap: 1.25rem;
  padding: 1.25rem 1.15rem 1.35rem;
  background: #faf5ff;
  border-top: 1px solid #ddd6fe;
}
@media (min-width: 640px) {
  .fbr-advanced-body { grid-template-columns: 1fr 1fr; }
}
</style>

<style>
/* Teleported onto body; keep the float even if scoped attributes are missing. */
#invoice-receipt.fiscal-receipt {
  position: fixed;
  z-index: 48;
  right: 1.25rem;
  bottom: 1.25rem;
  left: auto;
  top: auto;
  width: min(40rem, calc(100vw - 2.5rem));
  max-width: min(40rem, calc(100vw - 2.5rem));
  max-height: calc(100vh - 6.5rem);
  overflow: auto;
  margin: 0;
}

.invoice-confirm-overlay {
  position: fixed;
  inset: 0;
  z-index: 200;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: 1.25rem;
  overflow: auto;
  background: rgba(15, 23, 42, 0.45);
}
.invoice-confirm-card {
  width: min(52rem, 100%);
  margin: auto;
  background: #fff;
  border-radius: 16px;
  box-shadow: 0 24px 64px -20px rgba(15, 23, 42, 0.45);
}
.invoice-confirm-head {
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  align-items: flex-start;
  padding: 1.25rem 1.35rem 1rem;
  border-bottom: 1px solid #e2e8f0;
}
.invoice-confirm-kicker {
  margin: 0 0 0.2rem;
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #166534;
}
.invoice-confirm-head h2 {
  margin: 0;
  font-size: 1.35rem;
  font-weight: 800;
  color: #0f172a;
}
.invoice-confirm-note {
  margin: 0.35rem 0 0;
  font-size: 0.9rem;
  color: #475569;
}
.invoice-confirm-env {
  flex-shrink: 0;
  padding: 0.35rem 0.7rem;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 800;
}
.invoice-confirm-env.is-prod { background: #dcfce7; color: #166534; border: 1px solid #86efac; }
.invoice-confirm-env.is-sand { background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; }
.invoice-confirm-paper { padding: 1.15rem 1.35rem 0.5rem; }
.invoice-confirm-meta {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.75rem;
  margin-bottom: 1rem;
  padding: 0.85rem 1rem;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
}
.invoice-confirm-meta span {
  display: block;
  font-size: 0.7rem;
  font-weight: 800;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #64748b;
}
.invoice-confirm-meta strong { font-size: 1.05rem; color: #0f172a; }
.invoice-confirm-paper h3 {
  margin: 1rem 0 0.55rem;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: #1d4ed8;
}
.invoice-confirm-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.65rem 1rem;
  margin: 0;
}
.invoice-confirm-grid .span-2 { grid-column: 1 / -1; }
.invoice-confirm-grid dt, .invoice-confirm-totals dt {
  font-size: 0.7rem;
  font-weight: 800;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: #64748b;
}
.invoice-confirm-grid dd, .invoice-confirm-totals dd {
  margin: 0.1rem 0 0;
  font-size: 0.95rem;
  font-weight: 700;
  color: #0f172a;
  word-break: break-word;
}
.invoice-confirm-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}
.invoice-confirm-table th, .invoice-confirm-table td {
  border: 1px solid #e2e8f0;
  padding: 0.5rem 0.6rem;
  text-align: left;
}
.invoice-confirm-table th {
  background: #f1f5f9;
  font-size: 0.7rem;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #475569;
}
.invoice-confirm-totals {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0.45rem 1rem;
  margin: 0 0 0.5rem;
}
.invoice-confirm-totals .is-total {
  grid-column: 1 / -1;
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 0.4rem;
  padding: 0.7rem 0.85rem;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 10px;
}
.invoice-confirm-totals .is-total dt, .invoice-confirm-totals .is-total dd {
  margin: 0;
  font-size: 1.05rem;
  color: #1e3a8a;
}
.invoice-confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 0.75rem;
  padding: 1rem 1.35rem 1.2rem;
  border-top: 1px solid #e2e8f0;
}
.invoice-confirm-cancel, .invoice-confirm-upload {
  padding: 0.7rem 1.1rem;
  border-radius: 10px;
  font-weight: 800;
  cursor: pointer;
}
.invoice-confirm-cancel { border: 1px solid #cbd5e1; background: #fff; color: #334155; }
.invoice-confirm-upload {
  border: 0;
  color: #fff;
  background: linear-gradient(135deg, #16a34a, #15803d);
}
.invoice-confirm-upload:disabled { opacity: 0.6; cursor: not-allowed; }
@media (max-width: 640px) {
  .invoice-confirm-grid, .invoice-confirm-totals, .invoice-confirm-meta { grid-template-columns: 1fr; }
  .invoice-confirm-actions { flex-direction: column-reverse; }
  .invoice-confirm-table { display: block; overflow-x: auto; }
}
</style>
