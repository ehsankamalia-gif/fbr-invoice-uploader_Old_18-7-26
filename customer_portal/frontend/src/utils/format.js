export function fmt(n) {
  return Number(n || 0).toFixed(2);
}

/** Pakistani CNIC: 13 digits shown as 33302-0085847-5. */
export function formatCnicValue(raw) {
  const digits = String(raw || '').replace(/\D/g, '').slice(0, 13);
  if (digits.length > 12) return `${digits.slice(0, 5)}-${digits.slice(5, 12)}-${digits.slice(12)}`;
  if (digits.length > 5) return `${digits.slice(0, 5)}-${digits.slice(5)}`;
  return digits;
}

/** Pakistani mobile: 11 digits, 03XXXXXXXXX. */
export function formatPhoneValue(raw) {
  return String(raw || '').replace(/\D/g, '').slice(0, 11);
}

export function cnicError(value) {
  const digits = String(value || '').replace(/\D/g, '');
  if (digits.length !== 13) return 'CNIC must be 13 digits in the form 33302-0085847-5.';
  return '';
}

export function phoneError(value, { required = false } = {}) {
  const digits = formatPhoneValue(value);
  if (!digits) return required ? 'Phone number is required.' : '';
  if (!/^03\d{9}$/.test(digits)) return 'Enter an 11-digit mobile number starting with 03.';
  return '';
}

export function formatMoney(n) {
  const value = Number(n || 0);
  return value.toLocaleString('en-PK', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function fmtDate(d) {
  if (!d) return '-';
  return new Date(d).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
}

export function fmtDateTime(d) {
  if (!d) return '-';
  const dt = new Date(d);
  return `${dt.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' })} ${dt.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })}`;
}
