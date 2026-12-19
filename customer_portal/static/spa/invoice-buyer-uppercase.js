/**
 * Buyer letter fields on Create Invoice accept uppercase only.
 * Capture-phase input so Vue v-model stores the uppercased value.
 */
(function () {
  function toUpper(text) {
    return Array.from(String(text || '')).map(function (ch) {
      return /[A-Za-z]/.test(ch) ? ch.toUpperCase() : ch;
    }).join('');
  }
  function nameOnly(text) {
    return toUpper(String(text || '').replace(/[^A-Za-z ]/g, ''));
  }
  function isInvoicePage() {
    return !!document.querySelector('.invoice-form h3.section-title');
  }
  function formatterFor(el) {
    if (el.id === 'invoice-business-name') return toUpper;
    var field = el.closest('[data-field]');
    var name = field && field.getAttribute('data-field');
    if (name === 'buyer_name' || name === 'buyer_father_name') return nameOnly;
    if (name === 'buyer_address') return toUpper;
    return null;
  }
  document.addEventListener('input', function (event) {
    var el = event.target;
    if (!el || el.tagName !== 'INPUT' || !isInvoicePage()) return;
    var format = formatterFor(el);
    if (!format) return;
    var next = format(el.value);
    if (next !== el.value) el.value = next;
  }, true);
})();
