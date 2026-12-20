/**
 * Keep CNIC typing responsive: restore caret after hyphen formatting,
 * and do not steal focus to Chassis while the ID number is still being typed.
 */
(function () {
  function cnicInput() {
    var wrap = document.getElementById('field-buyer_cnic');
    return wrap ? wrap.querySelector('input') : null;
  }

  function formatCnic(raw) {
    var digits = String(raw || '').replace(/\D/g, '').slice(0, 13);
    if (digits.length > 12) return digits.slice(0, 5) + '-' + digits.slice(5, 12) + '-' + digits.slice(12);
    if (digits.length > 5) return digits.slice(0, 5) + '-' + digits.slice(5);
    return digits;
  }

  function caretPos(raw, caret, formatted) {
    var digitsBefore = (String(raw || '').slice(0, Math.max(0, caret || 0)).match(/\d/g) || []).length;
    if (!digitsBefore) return 0;
    var seen = 0;
    for (var i = 0; i < formatted.length; i += 1) {
      if (/\d/.test(formatted[i])) {
        seen += 1;
        if (seen === digitsBefore) return i + 1;
      }
    }
    return formatted.length;
  }

  var holdCnicUntil = 0;

  function isCnic(el) {
    return !!(el && el.closest && el.closest('#field-buyer_cnic'));
  }

  document.addEventListener('keydown', function (event) {
    if (!isCnic(event.target)) return;
    if (event.key === 'Enter' || event.key === 'Tab') holdCnicUntil = 0;
  }, true);

  document.addEventListener('input', function (event) {
    var el = event.target;
    if (!isCnic(el)) return;
    holdCnicUntil = Date.now() + 2500;
    var raw = el.value;
    var caret = el.selectionStart;
    window.setTimeout(function () {
      var current = cnicInput();
      if (!current) return;
      var formatted = formatCnic(current.value);
      var pos = caretPos(raw, caret, formatted);
      try { current.setSelectionRange(pos, pos); } catch (e) {}
    }, 0);
  }, true);

  document.addEventListener('focusin', function (event) {
    if (Date.now() > holdCnicUntil) return;
    try {
      if (localStorage.getItem('invoice_preserve_buyer') === '1') return;
    } catch (e) {}
    var el = event.target;
    if (!el || !el.closest || !el.closest('#field-chassis_number')) return;
    var cnic = cnicInput();
    if (cnic) cnic.focus();
  }, true);

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__cnicUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  var xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    if (this.__cnicUrl && this.__cnicUrl.indexOf('admin/invoices/create/') !== -1) {
      this.addEventListener('load', function () {
        if (this.status >= 200 && this.status < 300) holdCnicUntil = 0;
      });
    }
    return xhrSend.apply(this, arguments);
  };
})();
