/**
 * After a successful invoice create, the form is cleared and CNIC is focused.
 * The blur of Engine Number must not count as a user edit, or the empty
 * form shows a validation banner.
 */
(function () {
  var suppressUntil = 0;

  function isCreateUrl(url) {
    return String(url || '').indexOf('admin/invoices/create/') !== -1;
  }

  function invoiceForm() {
    return document.querySelector('.invoice-form form');
  }

  function beginSuppress() {
    suppressUntil = Date.now() + 1000;
  }

  function hideStaleBanner() {
    var form = invoiceForm();
    if (!form) return;
    var banner = form.querySelector('.validation-banner');
    if (banner) banner.remove();
    form.querySelectorAll('p.text-red-600').forEach(function (el) { el.remove(); });
  }

  document.addEventListener('focusout', function (event) {
    if (Date.now() > suppressUntil) return;
    var form = invoiceForm();
    if (!form || !form.contains(event.target)) return;
    event.stopImmediatePropagation();
  }, true);

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__postSubmitUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  var xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    if (isCreateUrl(this.__postSubmitUrl)) {
      this.addEventListener('load', function () {
        if (this.status >= 200 && this.status < 300) {
          beginSuppress();
          window.setTimeout(hideStaleBanner, 0);
          window.setTimeout(hideStaleBanner, 50);
        }
      });
    }
    return xhrSend.apply(this, arguments);
  };

  var origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      var req = origFetch.apply(this, arguments);
      if (!isCreateUrl(url)) return req;
      return req.then(function (res) {
        if (res.ok) {
          beginSuppress();
          window.setTimeout(hideStaleBanner, 0);
          window.setTimeout(hideStaleBanner, 50);
        }
        return res;
      });
    };
  }
})();
