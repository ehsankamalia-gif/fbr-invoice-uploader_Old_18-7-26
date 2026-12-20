/**
 * After FBR invoice create, show chassis next to the buyer name on the receipt.
 * Always rewrite the chassis span so a later invoice does not keep the previous one.
 */
(function () {
  var lastChassis = '';

  function chassisFromPayload(data) {
    if (!data || typeof data !== 'object') return '';
    if (data.chassis_number) return String(data.chassis_number).trim();
    var item = Array.isArray(data.items) ? data.items[0] : null;
    return (item && item.chassis_number) ? String(item.chassis_number).trim() : '';
  }

  function chassisFromBody(body) {
    if (!body) return '';
    try {
      var data = typeof body === 'string' ? JSON.parse(body) : body;
      return chassisFromPayload(data);
    } catch (e) {
      return '';
    }
  }

  function isInvoiceSpan(el) {
    return /^\s*Invoice\s/i.test(el.textContent || '');
  }

  function isAmountSpan(el) {
    return /^\s*Rs\./i.test(el.textContent || '');
  }

  function paint() {
    var meta = document.querySelector('.fiscal-meta');
    if (!meta) return;

    var tag = meta.querySelector('[data-receipt-chassis]');
    if (!lastChassis) {
      if (tag) tag.remove();
      return;
    }

    if (tag) {
      if (tag.textContent !== lastChassis) tag.textContent = lastChassis;
      return;
    }

    var spans = meta.querySelectorAll('span');
    var i;
    for (i = 0; i < spans.length; i++) {
      if (isInvoiceSpan(spans[i]) || isAmountSpan(spans[i])) continue;
      if ((spans[i].textContent || '').trim() === lastChassis) return;
    }

    // Vue already rendered a chassis slot as the third span — replace it.
    if (spans.length >= 3 && !isInvoiceSpan(spans[2]) && !isAmountSpan(spans[2])) {
      var maybeChassis = (spans[2].textContent || '').trim();
      if (maybeChassis && maybeChassis.indexOf(' ') === -1) {
        spans[2].setAttribute('data-receipt-chassis', '1');
        spans[2].textContent = lastChassis;
        return;
      }
    }

    tag = document.createElement('span');
    tag.setAttribute('data-receipt-chassis', '1');
    tag.textContent = lastChassis;
    if (spans.length >= 2) meta.insertBefore(tag, spans[2]);
    else meta.appendChild(tag);
  }

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__invUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  var xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (body) {
    var posted = chassisFromBody(body);
    if (this.__invUrl && this.__invUrl.indexOf('admin/invoices/create/') !== -1) {
      if (posted) lastChassis = posted.toUpperCase();
      this.addEventListener('load', function () {
        try {
          var fromResp = chassisFromPayload(JSON.parse(this.responseText));
          if (fromResp) lastChassis = fromResp;
          window.setTimeout(paint, 50);
          window.setTimeout(paint, 250);
        } catch (e) {
          window.setTimeout(paint, 50);
        }
      });
    }
    return xhrSend.apply(this, arguments);
  };

  var origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      var posted = chassisFromBody(init && init.body);
      var req = origFetch.apply(this, arguments);
      if (url.indexOf('admin/invoices/create/') !== -1) {
        if (posted) lastChassis = posted.toUpperCase();
        return req.then(function (res) {
          var copy = res.clone();
          copy.json().then(function (data) {
            var fromResp = chassisFromPayload(data);
            if (fromResp) lastChassis = fromResp;
            window.setTimeout(paint, 50);
            window.setTimeout(paint, 250);
          }).catch(function () {
            window.setTimeout(paint, 50);
          });
          return res;
        });
      }
      return req;
    };
  }

  var mo = new MutationObserver(function () { paint(); });
  if (document.body) mo.observe(document.body, { childList: true, subtree: true });
  else document.addEventListener('DOMContentLoaded', function () {
    mo.observe(document.body, { childList: true, subtree: true });
  });
})();
