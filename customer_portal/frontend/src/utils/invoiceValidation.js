/** Same acceptance rules as the desktop invoice form (app/qt_ui/form_validation.py). */

const CNIC_RE = /^\d{5}-\d{7}-\d$/;
const PHONE_RE = /^03\d{9}$/;
const NTN_COMPLETE = /^\d{7}(?:-\d)?$/;

export function formatNtnValue(raw) {
  const text = String(raw || '');
  const stripped = text.trim();
  if (stripped === '' || [...stripped].every((ch) => ch === '-')) {
    return stripped.includes('-') ? '-' : '';
  }
  const digits = text.replace(/\D/g, '').slice(0, 8);
  return digits.length <= 7 ? digits : `${digits.slice(0, 7)}-${digits.slice(7)}`;
}

export function cnicRule(text) {
  const value = String(text || '').trim();
  if (!value) return 'CNIC is required.';
  if (!CNIC_RE.test(value)) return 'Format must be 12345-1234567-1.';
  const digits = value.replace(/\D/g, '');
  if (new Set(digits).size === 1) return 'CNIC cannot be the same digit repeated.';
  return '';
}

export function personNameRule(label, text) {
  const letters = [...String(text || '')].filter((ch) => /[A-Za-z]/.test(ch)).length;
  if (letters === 0) return `${label} is required.`;
  if (letters < 3) return `${label} must be at least 3 letters.`;
  return '';
}

export function phoneRule(text) {
  const value = String(text || '').trim();
  if (!value) return 'Cell number is required.';
  if (!PHONE_RE.test(value)) return 'Format must be 03XXXXXXXXX.';
  return '';
}

export function addressRule(text) {
  const value = String(text || '').trim();
  if (!value) return 'Address is required.';
  if (value.length < 5) return 'Address must be at least 5 characters.';
  return '';
}

export function requiredRule(message, text) {
  return String(text || '').trim() ? '' : message;
}

export function colorRule(value, allowed) {
  const text = String(value || '').trim();
  if (!text) return 'Color is required.';
  const options = (allowed || []).map((color) => String(color || '').trim().toUpperCase()).filter(Boolean);
  if (options.length && !options.includes(text.toUpperCase())) return 'Select a color for this model.';
  return '';
}

export function machineNumberRule(label, text) {
  const value = String(text || '').trim();
  if (!value) return `${label} is required.`;
  if (/\s/.test(value)) return `${label} cannot contain spaces.`;
  if (value.length < 4) return `${label} must be at least 4 characters.`;
  if (![...value].some((ch) => /[A-Za-z0-9]/.test(ch))) return `${label} must include letters or digits.`;
  return '';
}

export function referenceUsinRule(invoiceType, text) {
  const label = String(invoiceType || '').toLowerCase();
  if (!label.includes('debit') && !label.includes('credit')) return '';
  if (String(text || '').trim()) return '';
  return 'Reference USIN is required for a debit or credit note.';
}

export function amountRule(value) {
  return Number(value) > 0 ? '' : 'Sale value must be greater than zero.';
}

export function moneyNonNegativeRule(label, value) {
  if (value === '' || value === null || value === undefined) return '';
  const number = Number(value);
  if (Number.isNaN(number)) return `${label} must be a number.`;
  if (number < 0) return `${label} cannot be negative.`;
  return '';
}

export function discountRule(discount, saleValue, taxCharged, furtherTax, quantity) {
  const number = Number(discount) || 0;
  if (number < 0) return 'Discount cannot be negative.';
  const qty = Number(quantity) || 1;
  const gross = ((Number(saleValue) || 0) + (Number(taxCharged) || 0) + (Number(furtherTax) || 0)) * qty;
  if (number > gross) return 'Discount cannot be greater than the sale, tax, and further tax.';
  return '';
}

export function ntnIsBlank(text) {
  const value = String(text || '').trim();
  return value === '' || [...value].every((ch) => ch === '-');
}

export function ntnForFbr(text) {
  const value = String(text || '').trim();
  if (ntnIsBlank(value) || !NTN_COMPLETE.test(value)) return '';
  const digits = value.replace(/\D/g, '');
  if (new Set(digits).size === 1) return '';
  return value;
}

export function ntnNote(text) {
  const value = String(text || '').trim();
  if (ntnIsBlank(value) || ntnForFbr(value)) return '';
  if (NTN_COMPLETE.test(value)) return 'This NTN is not sent. Enter a real NTN, or leave the field blank.';
  return 'Incomplete NTN is not sent. Leave it blank, or enter 1234567-8.';
}
