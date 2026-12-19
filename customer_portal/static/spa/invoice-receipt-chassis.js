/**
 * After FBR invoice create, show chassis next to the buyer name on the receipt.
 */
(function () {
  var lastChassis = '';

  function chassisFromPayload(data) {
    if (!data || typeof data !== 'object') return '';
    if (data.chassis_number) return String(data.chassis_number);
    var item = Array.isArray(data.items) ? data.items[0] : null;
    return (item && item.chassis_number) ? String(item.chassis_number) : '';
  }

  function paint() {
    var meta = document.querySelector('.fiscal-meta');
    if (!meta || !lastChassis) return;
    if (meta.querySelector('[data-receipt-chassis]')) return;
    var spans = meta.querySelectorAll('span');
    var tag = document.createElement('span');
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
  XMLHttpRequest.prototype.send = function () {
    if (this.__invUrl && this.__invUrl.indexOf('admin/invoices/create/') !== -1) {
      this.addEventListener('load', function () {
        try {
          lastChassis = chassisFromPayload(JSON.parse(this.responseText));
          window.setTimeout(paint, 50);
        } catch (e) {}
      });
    }
    return xhrSend.apply(this, arguments);
  };

  var origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      var req = origFetch.apply(this, arguments);
      if (url.indexOf('admin/invoices/create/') !== -1) {
        return req.then(function (res) {
          var copy = res.clone();
          copy.json().then(function (data) {
            lastChassis = chassisFromPayload(data);
            window.setTimeout(paint, 50);
          }).catch(function () {});
          return res;
        });
      }
      return req;
    };
  }

  var mo = new MutationObserver(paint);
  if (document.body) mo.observe(document.body, { childList: true, subtree: true });
  else document.addEventListener('DOMContentLoaded', function () {
    mo.observe(document.body, { childList: true, subtree: true });
  });
})();
