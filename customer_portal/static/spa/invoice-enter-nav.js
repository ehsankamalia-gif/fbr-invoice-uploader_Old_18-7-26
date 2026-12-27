/**
 * Enter-key navigation on Create Invoice, matching the desktop app:
 * Enter moves to the next field; Enter on Engine Number submits.
 */
(function () {
  var ORDER = [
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

  function invoiceForm() {
    return document.querySelector('.invoice-form form');
  }

  function controlFor(id) {
    var el = document.getElementById(id);
    if (!el) return null;
    var control = el.matches('input, select, textarea')
      ? el
      : el.querySelector('input:not([disabled]):not([readonly]), select:not([disabled])');
    if (!control || control.disabled || control.readOnly) return null;
    if (control.offsetParent === null) return null;
    return control;
  }

  function focusNext(current) {
    var list = ORDER.map(controlFor).filter(Boolean);
    var index = list.indexOf(current);
    var next = index >= 0 ? list[index + 1] : null;
    if (!next) return;
    next.focus();
    if (next.tagName === 'INPUT' && typeof next.select === 'function') next.select();
  }

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Enter' || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.isComposing) return;
    var form = invoiceForm();
    if (!form || !form.contains(event.target)) return;
    var el = event.target;
    if (!el || (el.tagName !== 'INPUT' && el.tagName !== 'SELECT')) return;
    if (el.type === 'button' || el.type === 'submit') return;

    var businessMenu = form.querySelector('.business-menu');
    if (el.id === 'invoice-business-name' && businessMenu) return;
    if (el.closest('#field-buyer_name') && (
      document.querySelector('#field-buyer_name .business-menu')
      || document.querySelector('.recent-panel')
    )) return;

    var chassisMenu = document.querySelector('[data-chassis-dropdown]')
      || document.querySelector('#field-chassis_number .absolute.z-20');
    if (el.closest('#field-chassis_number') && chassisMenu) return;

    if (el.closest('#field-buyer_address') && typeof window.__expandAddressShortcode === 'function') {
      if (window.__expandAddressShortcode(el)) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
    }

    if (el.closest('#field-engine_number')) {
      event.preventDefault();
      event.stopPropagation();
      var submitBtn = form.querySelector('.btn-submit');
      if (submitBtn && !submitBtn.disabled) submitBtn.click();
      else if (typeof form.requestSubmit === 'function') form.requestSubmit();
      return;
    }

    event.preventDefault();
    event.stopPropagation();
    if (el.closest('#field-chassis_number')) {
      window.setTimeout(function () {
        var engine = controlFor('field-engine_number');
        if (engine) {
          engine.focus();
          if (typeof engine.select === 'function') engine.select();
        }
      }, 0);
      return;
    }
    focusNext(el);
  }, true);
})();
