/**
 * Print Document: father/husband (S/O, D/O, W/O) and address on the reprint card.
 * Runs only after a chassis lookup. Does not watch the whole document (that froze the page).
 */
(function () {
  if (window.__printDocumentExtra) return;
  window.__printDocumentExtra = true;

  var last = { buyer: '', father: '', address: '', color: '' };
  var relation = 'S/O';
  var painting = false;

  function isPrintPage() {
    return /print-document/i.test(location.pathname || '');
  }

  function isLookupUrl(url) {
    var s = String(url || '');
    return s.indexOf('print-document') !== -1 && s.indexOf('/chassis') === -1;
  }

  function clean(value) {
    var text = String(value || '').trim();
    if (!text || /^n\/a$/i.test(text) || text === '—') return '';
    return text;
  }

  function buyerLine() {
    var name = clean(last.buyer);
    var father = clean(last.father);
    if (!name) return '—';
    if (!father) return name;
    return name + ' ' + relation + ' ' + father;
  }

  function parseBody(raw) {
    if (!raw) return null;
    try {
      return typeof raw === 'string' ? JSON.parse(raw) : raw;
    } catch (e) {
      return null;
    }
  }

  function capture(data) {
    if (!data || typeof data !== 'object') return;
    if (!(data.buyer || data.invoice_number || data.father_name)) return;
    last.buyer = data.buyer || '';
    last.father = data.father_name || '';
    last.address = data.address || '';
    last.color = data.color || '';
    window.setTimeout(paint, 30);
    window.setTimeout(paint, 200);
    window.setTimeout(paint, 600);
  }

  function resultDl() {
    var dls = document.querySelectorAll('dl');
    for (var i = 0; i < dls.length; i += 1) {
      if (/Buyer/i.test(dls[i].textContent || '')) return dls[i];
    }
    return null;
  }

  function hasColorField(dl) {
    var dts = dl.querySelectorAll('dt');
    for (var i = 0; i < dts.length; i += 1) {
      if ((dts[i].textContent || '').trim() === 'Color') return true;
    }
    return false;
  }

  function paintColor(dl) {
    if (hasColorField(dl)) {
      var colorEl = dl.querySelector('[data-print-color-value]');
      if (colorEl) colorEl.textContent = clean(last.color) || '—';
      return;
    }
    var dts = dl.querySelectorAll('dt');
    var after = null;
    for (var i = 0; i < dts.length; i += 1) {
      var label = (dts[i].textContent || '').trim();
      if (label === 'Engine' || label === 'Chassis') after = dts[i].parentNode;
      if (label === 'Engine') break;
    }
    var colorWrap = document.createElement('div');
    colorWrap.setAttribute('data-print-color', '1');
    colorWrap.innerHTML = '<dt class="text-gray-500">Color</dt><dd class="font-semibold" data-print-color-value></dd>';
    colorWrap.querySelector('[data-print-color-value]').textContent = clean(last.color) || '—';
    if (after && after.nextSibling) dl.insertBefore(colorWrap, after.nextSibling);
    else if (after) dl.appendChild(colorWrap);
    else dl.appendChild(colorWrap);
  }

  function paint() {
    if (painting || !isPrintPage()) return;
    var dl = resultDl();
    if (!dl) return;
    painting = true;
    try {
      var vueExtras = !!document.querySelector('[data-print-extra="vue"]');
      var dts = dl.querySelectorAll('dt');
      for (var i = 0; i < dts.length; i += 1) {
        if ((dts[i].textContent || '').trim() === 'Buyer') {
          var buyerDd = dts[i].parentNode && dts[i].parentNode.querySelector('dd');
          if (buyerDd && !vueExtras) buyerDd.textContent = buyerLine();
          break;
        }
      }
      paintColor(dl);
      if (!vueExtras && !dl.querySelector('[data-print-extra="1"]')) {
        if (!document.getElementById('print-document-extra-style')) {
          var style = document.createElement('style');
          style.id = 'print-document-extra-style';
          style.textContent = '@media print{[data-print-relation]{border:0!important;background:transparent!important;padding:0!important;appearance:none;-webkit-appearance:none}}';
          document.head.appendChild(style);
        }
        var fatherWrap = document.createElement('div');
        fatherWrap.setAttribute('data-print-extra', '1');
        fatherWrap.innerHTML = [
          '<dt class="text-gray-500">Father / Husband</dt>',
          '<dd class="font-semibold flex flex-wrap items-center gap-2">',
          '<select data-print-relation class="border rounded-md px-2 py-1 text-sm font-semibold">',
          '<option value="S/O">S/O</option><option value="D/O">D/O</option><option value="W/O">W/O</option>',
          '</select>',
          '<span data-print-father></span>',
          '</dd>',
        ].join('');
        var addrWrap = document.createElement('div');
        addrWrap.setAttribute('data-print-extra', '1');
        addrWrap.className = 'md:col-span-2';
        addrWrap.innerHTML = '<dt class="text-gray-500">Address</dt><dd class="font-semibold" data-print-address></dd>';
        var insertBeforeEl = dl.children[2] || null;
        dl.insertBefore(fatherWrap, insertBeforeEl);
        dl.insertBefore(addrWrap, insertBeforeEl);
        var select = fatherWrap.querySelector('[data-print-relation]');
        if (select) {
          select.value = relation;
          select.addEventListener('change', function () {
            relation = select.value || 'S/O';
            painting = false;
            paint();
          });
        }
      }
      var fatherEl = dl.querySelector('[data-print-father]');
      var addrEl = dl.querySelector('[data-print-address]');
      var relEl = dl.querySelector('[data-print-relation]');
      if (fatherEl) fatherEl.textContent = clean(last.father) || '—';
      if (addrEl) addrEl.textContent = clean(last.address) || '—';
      if (relEl && relEl.value !== relation) relEl.value = relation;
    } finally {
      painting = false;
    }
  }

  if (!XMLHttpRequest.prototype.open.__printDocPatched) {
    var xhrOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
      this.__printLookup = isLookupUrl(url);
      return xhrOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.open.__printDocPatched = true;
    var xhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function () {
      if (this.__printLookup) {
        this.addEventListener('load', function () {
          if (this.status >= 200 && this.status < 300) capture(parseBody(this.responseText));
        });
      }
      return xhrSend.apply(this, arguments);
    };
  }
})();
