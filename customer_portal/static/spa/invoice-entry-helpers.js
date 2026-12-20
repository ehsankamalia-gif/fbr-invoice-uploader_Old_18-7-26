/**
 * Faster invoice data entry on the live (un-rebuilt) Create Invoice page:
 * keep buyer after submit, existing-customer hint, recent customers (F3),
 * name search, refresh next invoice number.
 */
(function () {
  var PRESERVE_KEY = 'invoice_preserve_buyer';
  var style = document.createElement('style');
  style.textContent = [
    '.invoice-meta-row{display:flex;flex-wrap:wrap;align-items:center;gap:.85rem 1.25rem;}',
    '.invoice-meta-refresh{margin-left:.35rem;padding:.1rem .35rem;color:#64748b;',
    'background:transparent;border:0;cursor:pointer;}',
    '.invoice-meta-refresh:hover{color:#1d4ed8;}',
    '.preserve-buyer{display:inline-flex;align-items:center;gap:.45rem;font-size:.85rem;',
    'font-weight:700;color:#1e293b;cursor:pointer;user-select:none;}',
    '.preserve-buyer input{width:1rem;height:1rem;accent-color:#2563eb;}',
    '.existing-customer-note{margin-top:.35rem;font-size:.78rem;font-weight:700;color:#15803d;}',
    '#field-buyer_name{position:relative;}',
    '.recent-customers-btn{position:absolute;top:0;right:0;z-index:2;padding:.15rem .55rem;',
    'font-size:.72rem;font-weight:800;letter-spacing:.04em;text-transform:uppercase;',
    'color:#1d4ed8;background:#eff6ff;border:1px solid #bfdbfe;border-radius:999px;cursor:pointer;}',
    '.recent-panel{position:absolute;z-index:40;left:0;right:0;margin-top:.25rem;max-height:18rem;',
    'overflow-y:auto;background:#fff;border:1px solid #e2e8f0;border-radius:12px;',
    'box-shadow:0 16px 32px -12px rgba(15,23,42,.28);}',
    '.recent-panel-head{display:flex;align-items:center;justify-content:space-between;',
    'padding:.55rem .85rem;font-size:.78rem;border-bottom:1px solid #e2e8f0;}',
    '.recent-panel-head button{background:none;border:0;color:#64748b;cursor:pointer;}',
    '.recent-panel > button,.name-suggest-menu > button{display:flex;flex-direction:column;',
    'align-items:flex-start;width:100%;padding:.55rem .9rem;text-align:left;background:#fff;',
    'border:0;border-bottom:1px solid #f1f5f9;cursor:pointer;}',
    '.recent-panel > button.is-active,.recent-panel > button:hover,',
    '.name-suggest-menu > button.is-active,.name-suggest-menu > button:hover{background:#eff6ff;}',
    '.btn-reset{display:inline-flex;align-items:center;justify-content:center;min-height:46px;',
    'padding:0 1.4rem;font-size:.9375rem;font-weight:600;color:#9a3412;background:#fff7ed;',
    'border:1.5px solid #fdba74;border-radius:10px;cursor:pointer;}',
    '.btn-reset:hover{background:#ffedd5;}',
    '.name-suggest-menu{position:absolute;z-index:35;left:0;right:0;margin-top:.25rem;max-height:16rem;',
    'overflow-y:auto;background:#fff;border:1px solid #e2e8f0;border-radius:10px;',
    'box-shadow:0 12px 28px -16px rgba(15,23,42,.45);}',
  ].join('');
  document.head.appendChild(style);

  function page() { return document.querySelector('.invoice-form'); }
  function formEl() { return document.querySelector('.invoice-form form'); }
  function fieldInput(id) {
    var wrap = document.getElementById(id);
    return wrap ? wrap.querySelector('input, textarea, select') : null;
  }
  function setNative(el, value) {
    if (!el) return;
    var setter = Object.getOwnPropertyDescriptor(el.__proto__, 'value')
      || Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    if (setter && setter.set) setter.set.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  function preserveOn() {
    try { return localStorage.getItem(PRESERVE_KEY) === '1'; } catch (e) { return false; }
  }
  function setPreserve(on) {
    try { localStorage.setItem(PRESERVE_KEY, on ? '1' : '0'); } catch (e) {}
  }

  function resetForm() {
    var form = formEl();
    if (!form) return;
    var filled = Array.prototype.some.call(form.querySelectorAll('input, select, textarea'), function (el) {
      if (el.disabled || el.readOnly) return false;
      if (el.type === 'checkbox' || el.type === 'button' || el.type === 'submit') return false;
      return !!(el.value || '').trim() && el.value !== 'Cash' && el.value !== 'INDIVIDUAL';
    });
    if (filled && !window.confirm('This will clear all entered invoice data. Continue?')) return;
    setPreserve(false);
    var keep = document.querySelector('.preserve-buyer input');
    if (keep) keep.checked = false;
    Array.prototype.forEach.call(form.querySelectorAll('input, select, textarea'), function (el) {
      if (el.disabled || el.type === 'checkbox' || el.type === 'button' || el.type === 'submit') return;
      if (el.tagName === 'SELECT') {
        if (el.closest('#field-buyer_type')) setNative(el, 'INDIVIDUAL');
        else if ((el.options[0] && el.options[0].value === 'Cash') || /payment/i.test(el.name || '')) setNative(el, 'Cash');
        else setNative(el, '');
        return;
      }
      setNative(el, el.id === 'field-quantity' ? '1' : '');
    });
    var qty = form.querySelector('input[type="number"][readonly], .qty-spin');
    if (qty) qty.value = '1';
    showExisting('');
    closeMenus();
    var cnic = fieldInput('field-buyer_cnic');
    if (cnic) cnic.focus();
  }

  function captureBuyer() {
    return {
      cnic: fieldInput('field-buyer_cnic') && fieldInput('field-buyer_cnic').value,
      name: fieldInput('field-buyer_name') && fieldInput('field-buyer_name').value,
      father: fieldInput('field-buyer_father_name') && fieldInput('field-buyer_father_name').value,
      ntn: fieldInput('field-buyer_ntn') && fieldInput('field-buyer_ntn').value,
      phone: fieldInput('field-buyer_phone') && fieldInput('field-buyer_phone').value,
      address: fieldInput('field-buyer_address') && fieldInput('field-buyer_address').value,
      type: fieldInput('field-buyer_type') && fieldInput('field-buyer_type').value,
      business: (document.getElementById('invoice-business-name') || {}).value || '',
    };
  }
  function restoreBuyer(snap) {
    if (!snap) return;
    var biz = document.getElementById('invoice-business-name');
    if (biz) setNative(biz, snap.business || '');
    setNative(fieldInput('field-buyer_cnic'), snap.cnic || '');
    setNative(fieldInput('field-buyer_name'), snap.name || '');
    setNative(fieldInput('field-buyer_father_name'), snap.father || '');
    setNative(fieldInput('field-buyer_ntn'), snap.ntn || '');
    setNative(fieldInput('field-buyer_phone'), snap.phone || '');
    setNative(fieldInput('field-buyer_address'), snap.address || '');
    var typeEl = fieldInput('field-buyer_type');
    if (typeEl && snap.type) setNative(typeEl, snap.type);
  }

  function ensureChrome() {
    var root = page();
    if (!root) return;
    var meta = root.querySelector('.invoice-meta');
    if (meta && !meta.querySelector('.invoice-meta-refresh')) {
      var row = meta.parentElement;
      if (row && !row.classList.contains('invoice-meta-row')) {
        var wrap = document.createElement('div');
        wrap.className = 'invoice-meta-row';
        meta.parentNode.insertBefore(wrap, meta);
        wrap.appendChild(meta);
        row = wrap;
      }
      var refresh = document.createElement('button');
      refresh.type = 'button';
      refresh.className = 'invoice-meta-refresh';
      refresh.title = 'Refresh next invoice number';
      refresh.innerHTML = '<i class="fas fa-sync-alt"></i>';
      refresh.addEventListener('click', function () {
        fetch('/api/v1/admin/invoices/stats/', { credentials: 'same-origin' })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            if (!data || !data.next_invoice_number) return;
            var el = document.querySelector('[data-next-invoice], .invoice-meta strong');
            if (el) el.textContent = data.next_invoice_number;
          }).catch(function () {});
      });
      meta.appendChild(refresh);
      if (row && !row.querySelector('.preserve-buyer')) {
        var lab = document.createElement('label');
        lab.className = 'preserve-buyer';
        lab.innerHTML = '<input type="checkbox" /> Keep buyer details after submit';
        var box = lab.querySelector('input');
        box.checked = preserveOn();
        box.addEventListener('change', function () {
          setPreserve(box.checked);
          focusEntryField();
        });
        row.appendChild(lab);
      }
    }
    var cnic = document.getElementById('field-buyer_cnic');
    if (cnic && !cnic.querySelector('.existing-customer-note')) {
      var note = document.createElement('p');
      note.className = 'existing-customer-note';
      note.style.display = 'none';
      cnic.appendChild(note);
    }
    var actions = root.querySelector('.btn-submit') && root.querySelector('.btn-submit').parentElement;
    if (actions && !actions.querySelector('.btn-reset')) {
      var reset = document.createElement('button');
      reset.type = 'button';
      reset.className = 'btn-reset';
      reset.innerHTML = '<i class="fas fa-undo"></i>&nbsp;Reset Form';
      reset.addEventListener('click', resetForm);
      actions.insertBefore(reset, actions.querySelector('.btn-cancel') || actions.querySelector('.btn-submit'));
    }
    var name = document.getElementById('field-buyer_name');
    if (name && !name.querySelector('.recent-customers-btn')) {
      var btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'recent-customers-btn';
      btn.title = 'Recent customers (F3)';
      btn.innerHTML = '<i class="fas fa-clock"></i> Recent';
      btn.addEventListener('click', function () { openRecent(''); });
      name.appendChild(btn);
    }
  }

  function showExisting(name) {
    var note = document.querySelector('#field-buyer_cnic .existing-customer-note');
    if (!note) return;
    if (name) {
      note.innerHTML = '<i class="fas fa-check-circle"></i> Existing customer: ' + name;
      note.style.display = 'block';
    } else {
      note.textContent = '';
      note.style.display = 'none';
    }
  }

  var lastCnic = '';
  function maybeLookupCnic() {
    var el = fieldInput('field-buyer_cnic');
    if (!el) return;
    var val = (el.value || '').trim();
    if (val.replace(/\D/g, '').length !== 13) {
      lastCnic = '';
      showExisting('');
      return;
    }
    if (val === lastCnic) return;
    lastCnic = val;
    fetch('/api/v1/admin/invoices/customer-lookup/?cnic=' + encodeURIComponent(val), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        showExisting(data && data.customer && data.customer.name ? data.customer.name : '');
      }).catch(function () {});
  }

  function fillCustomer(c) {
    if (!c) return;
    var biz = document.getElementById('invoice-business-name');
    if (biz && c.business_name) setNative(biz, c.business_name);
    if (c.cnic) setNative(fieldInput('field-buyer_cnic'), c.cnic);
    if (c.name) setNative(fieldInput('field-buyer_name'), c.name);
    if (c.father_name) setNative(fieldInput('field-buyer_father_name'), c.father_name);
    if (c.ntn) setNative(fieldInput('field-buyer_ntn'), c.ntn);
    if (c.phone) setNative(fieldInput('field-buyer_phone'), c.phone);
    if (c.address) setNative(fieldInput('field-buyer_address'), c.address);
    showExisting(c.name || '');
    closeMenus();
    var chassis = fieldInput('field-chassis_number');
    if (chassis) chassis.focus();
  }

  function closeMenus() {
    document.querySelectorAll('.recent-panel, .name-suggest-menu').forEach(function (el) { el.remove(); });
  }

  function renderMenu(host, items, extraClass) {
    closeMenus();
    if (!host) return;
    var box = document.createElement('div');
    box.className = extraClass;
    if (!items.length) {
      box.innerHTML = '<p class="business-empty" style="margin:0;padding:.7rem .9rem;font-size:.85rem;color:#64748b;">No matching customers</p>';
    } else {
      items.forEach(function (hit, index) {
        var b = document.createElement('button');
        b.type = 'button';
        if (index === 0) b.className = 'is-active';
        b.innerHTML = '<span class="business-title">' + (hit.name || '') + '</span>'
          + '<span class="business-meta">' + (hit.cnic || '') + (hit.phone ? ' · ' + hit.phone : '') + '</span>';
        b.addEventListener('mousedown', function (event) {
          event.preventDefault();
          fillCustomer(hit);
        });
        box.appendChild(b);
      });
    }
    host.appendChild(box);
  }

  function openRecent(q) {
    var host = document.getElementById('field-buyer_name');
    if (!host) return;
    var url = '/api/v1/admin/invoices/recent-customers/' + (q ? ('?q=' + encodeURIComponent(q)) : '');
    fetch(url, { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        var items = (data && data.results) || [];
        renderMenu(host, items, q ? 'name-suggest-menu business-menu' : 'recent-panel');
        if (!q) {
          var head = document.createElement('div');
          head.className = 'recent-panel-head';
          head.innerHTML = '<strong>Recent customers</strong><button type="button" aria-label="Close"><i class="fas fa-times"></i></button>';
          head.querySelector('button').addEventListener('click', closeMenus);
          var panel = host.querySelector('.recent-panel');
          if (panel) panel.insertBefore(head, panel.firstChild);
        }
      }).catch(function () {});
  }

  var nameTimer = null;
  var pendingSnap = null;

  document.addEventListener('input', function (event) {
    if (!page()) return;
    ensureChrome();
    if (event.target && event.target.closest && event.target.closest('#field-buyer_cnic')) {
      maybeLookupCnic();
    }
    if (event.target && event.target.closest && event.target.closest('#field-buyer_name')) {
      window.clearTimeout(nameTimer);
      var q = (event.target.value || '').trim();
      if (q.length < 2) { closeMenus(); return; }
      nameTimer = window.setTimeout(function () { openRecent(q); }, 200);
    }
  }, true);

  document.addEventListener('keydown', function (event) {
    if (!page()) return;
    if (event.key === 'F3') {
      event.preventDefault();
      openRecent('');
    }
    if (event.key === 'Escape') closeMenus();
  }, true);

  document.addEventListener('click', function (event) {
    if (!page()) return;
    ensureChrome();
    if (event.target && event.target.closest && event.target.closest('.btn-submit')) {
      pendingSnap = preserveOn() ? captureBuyer() : null;
    }
    if (!event.target.closest('#field-buyer_name')) closeMenus();
  }, true);

  function focusEntryField() {
    var chassis = fieldInput('field-chassis_number');
    var cnic = fieldInput('field-buyer_cnic');
    var target = preserveOn() ? chassis : cnic;
    if (!target) return;
    target.focus();
    if (typeof target.select === 'function') target.select();
  }

  function onCreated() {
    var snap = pendingSnap;
    pendingSnap = null;
    window.setTimeout(function () {
      if (snap) restoreBuyer(snap);
      focusEntryField();
    }, 200);
    window.setTimeout(function () {
      if (snap) restoreBuyer(snap);
      focusEntryField();
    }, 700);
  }

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__entryUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  var xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    if (this.__entryUrl && this.__entryUrl.indexOf('admin/invoices/create/') !== -1) {
      this.addEventListener('load', function () {
        if (this.status >= 200 && this.status < 300) onCreated();
      });
    }
    return xhrSend.apply(this, arguments);
  };

  window.setInterval(ensureChrome, 800);
  window.setTimeout(ensureChrome, 400);
})();
