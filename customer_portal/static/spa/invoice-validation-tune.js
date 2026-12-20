/**
 * Fine-tune Create Invoice validation to match a professional
 * "reward early, punish late" pattern:
 *  - no summary banner until Submit is clicked
 *  - empty required fields stay quiet until submit
 *  - do not nag a field while it is focused
 *  - incomplete values show an error after the user leaves the field
 */
(function () {
  function formEl() {
    return document.querySelector('.invoice-form form');
  }

  function submitted(form) {
    return form && form.getAttribute('data-invoice-submitted') === '1';
  }

  function isEmpty(el) {
    if (!el) return true;
    var value = String(el.value || '').trim();
    if (el.type === 'number' && (value === '' || value === '0' || value === '0.00')) {
      return el.getAttribute('placeholder') === '0.00' || Number(value) === 0;
    }
    return !value;
  }

  function isRequiredText(text) {
    var t = String(text || '');
    return /is required/i.test(t)
      || /must be greater than zero/i.test(t)
      || /please fix \d+ item/i.test(t);
  }

  function tune() {
    var form = formEl();
    if (!form) return;
    var done = submitted(form);
    var banner = form.querySelector('.validation-banner');
    if (banner) banner.style.display = done ? '' : 'none';

    form.querySelectorAll('p.text-red-600, p.text-xs.text-red-600').forEach(function (p) {
      var wrap = p.closest('[data-field], [id^="field-"]') || p.parentElement;
      var input = wrap ? wrap.querySelector('input:not([type="checkbox"]), select, textarea') : null;
      var active = document.activeElement;
      var focused = !!(input && active && (active === input || (wrap && wrap.contains(active))));
      var text = p.textContent || '';
      if (!done && focused) {
        p.setAttribute('data-validation-hidden', '1');
        p.style.display = 'none';
        return;
      }
      if (!done && isRequiredText(text) && isEmpty(input)) {
        p.setAttribute('data-validation-hidden', '1');
        p.style.display = 'none';
        return;
      }
      p.removeAttribute('data-validation-hidden');
      p.style.display = '';
    });
  }

  function markSubmitted() {
    var form = formEl();
    if (form) form.setAttribute('data-invoice-submitted', '1');
    window.setTimeout(tune, 0);
    window.setTimeout(tune, 50);
  }

  function clearSubmitted() {
    var form = formEl();
    if (form) form.removeAttribute('data-invoice-submitted');
    window.setTimeout(tune, 0);
    window.setTimeout(tune, 80);
  }

  document.addEventListener('click', function (event) {
    var t = event.target;
    if (!t || !t.closest) return;
    if (t.closest('.btn-submit')) markSubmitted();
    if (t.closest('.btn-reset')) clearSubmitted();
  }, true);

  document.addEventListener('focusin', function () { tune(); }, true);
  document.addEventListener('focusout', function () { window.setTimeout(tune, 0); }, true);
  document.addEventListener('input', function () { tune(); }, true);
  document.addEventListener('change', function () { tune(); }, true);

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__valUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  var xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    if (this.__valUrl && this.__valUrl.indexOf('admin/invoices/create/') !== -1) {
      this.addEventListener('load', function () {
        if (this.status >= 200 && this.status < 300) clearSubmitted();
      });
    }
    return xhrSend.apply(this, arguments);
  };

  var mo = new MutationObserver(function () { tune(); });
  if (document.body) mo.observe(document.body, { childList: true, subtree: true });
  else document.addEventListener('DOMContentLoaded', function () {
    mo.observe(document.body, { childList: true, subtree: true });
  });
  window.setTimeout(tune, 300);
})();
