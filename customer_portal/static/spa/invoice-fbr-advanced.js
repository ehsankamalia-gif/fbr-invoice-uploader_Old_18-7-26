/**
 * Adds Advanced FBR Fields to Create Invoice when the bundled SPA does not
 * yet include that section. After a Vite rebuild of InvoiceFormView.vue,
 * the Vue markup (.fbr-advanced) is used instead and this script stays idle.
 */
(function () {
  const DEFAULT_TYPE = '11 - 3rd Schedule New';
  const OPTIONS = [
    '1 - New (Standard)',
    '2 - Debit Note',
    '3 - Credit Note',
    '11 - 3rd Schedule New',
    '12 - 3rd Schedule Credit',
  ];
  const state = { invoice_type: DEFAULT_TYPE, ref_usin: '', open: false };

  function needsRef(label) {
    const text = (label || '').toLowerCase();
    return text.includes('debit') || text.includes('credit');
  }

  function ensureStyle() {
    if (document.getElementById('fbr-advanced-inject-style')) return;
    const style = document.createElement('style');
    style.id = 'fbr-advanced-inject-style';
    style.textContent = `
      .fbr-advanced-inject { border-radius: 14px; overflow: hidden; border: 1px solid #c4b5fd; margin: 0 0 2rem; }
      .fbr-advanced-inject button.toggle {
        display: flex; width: 100%; align-items: center; gap: 0.5rem;
        padding: 0.85rem 1.15rem; border: none; cursor: pointer; text-align: left;
        font-size: 0.78rem; font-weight: 800; letter-spacing: 0.08em; color: #fff;
        background: linear-gradient(135deg, #6d28d9 0%, #5b21b6 100%);
      }
      .fbr-advanced-inject .body {
        display: grid; grid-template-columns: 1fr; gap: 1.25rem;
        padding: 1.25rem 1.15rem 1.35rem; background: #faf5ff; border-top: 1px solid #ddd6fe;
      }
      @media (min-width: 640px) { .fbr-advanced-inject .body { grid-template-columns: 1fr 1fr; } }
      .fbr-advanced-inject label { display: block; margin-bottom: 0.4rem; font-size: 0.8125rem; font-weight: 600; color: #334155; }
      .fbr-advanced-inject select, .fbr-advanced-inject input {
        width: 100%; min-height: 46px; padding: 0.65rem 0.95rem; font-size: 0.9375rem;
        border: 1.5px solid #cbd5e1; border-radius: 10px; background: #fff;
      }
      .fbr-advanced-inject .err { margin-top: 0.35rem; font-size: 0.78rem; font-weight: 500; color: #dc2626; }
    `;
    document.head.appendChild(style);
  }

  function ensurePanel() {
    if (document.querySelector('.fbr-advanced')) return;
    const form = document.querySelector('.invoice-card form');
    if (!form) return;
    if (form.querySelector('.fbr-advanced-inject')) return;

    const titles = Array.from(form.querySelectorAll('.section-title'));
    const pricing = titles.find((el) => (el.textContent || '').toUpperCase().includes('PRICING'));
    if (!pricing) return;

    ensureStyle();
    const wrap = document.createElement('div');
    wrap.className = 'fbr-advanced-inject';
    wrap.innerHTML =
      '<button type="button" class="toggle"></button>' +
      '<div class="body"></div>';
    const toggle = wrap.querySelector('.toggle');
    const body = wrap.querySelector('.body');
    body.innerHTML =
      '<div><label>Invoice Type</label><select class="inv-type"></select></div>' +
      '<div><label class="ref-label">Reference USIN (RefUSIN)</label>' +
      '<input class="ref-usin" type="text" maxlength="50" ' +
      'placeholder="Required for Debit/Credit notes. Leave blank for New invoices.">' +
      '<p class="err" hidden></p></div>';
    const select = body.querySelector('.inv-type');
    OPTIONS.forEach((label) => {
      const opt = document.createElement('option');
      opt.value = label;
      opt.textContent = label;
      select.appendChild(opt);
    });
    const input = body.querySelector('.ref-usin');
    const err = body.querySelector('.err');
    const refLabel = body.querySelector('.ref-label');

    function render() {
      toggle.textContent = (state.open ? '▼' : '▶') + '  ADVANCED FBR FIELDS (OPTIONAL)';
      body.hidden = !state.open;
      select.value = state.invoice_type;
      input.value = state.ref_usin;
      refLabel.innerHTML = 'Reference USIN (RefUSIN)' + (needsRef(state.invoice_type) ? ' <span style="color:#dc2626">*</span>' : '');
    }

    toggle.addEventListener('click', () => {
      state.open = !state.open;
      render();
    });
    select.addEventListener('change', () => {
      state.invoice_type = select.value;
      if (needsRef(state.invoice_type)) state.open = true;
      err.hidden = true;
      render();
    });
    input.addEventListener('input', () => {
      state.ref_usin = input.value;
      if (state.ref_usin.trim()) err.hidden = true;
    });

    wrap._showRefError = function (message) {
      state.open = true;
      err.textContent = message;
      err.hidden = false;
      render();
    };

    pricing.parentNode.insertBefore(wrap, pricing);
    window.__fbrAdvancedInjected = true;
    render();
  }

  function currentPanel() {
    return document.querySelector('.fbr-advanced-inject');
  }

  function blockIfMissingRef(event) {
    if (!window.__fbrAdvancedInjected) return;
    const btn = event.target && event.target.closest && event.target.closest('.btn-submit');
    if (!btn) return;
    if (!needsRef(state.invoice_type)) return;
    if ((state.ref_usin || '').trim()) return;
    event.preventDefault();
    event.stopPropagation();
    const panel = currentPanel();
    if (panel && panel._showRefError) {
      panel._showRefError('Reference USIN is required for a debit or credit note.');
    }
  }

  function mergeBody(raw) {
    if (!window.__fbrAdvancedInjected || raw == null) return raw;
    if (typeof raw !== 'string') return raw;
    try {
      const data = JSON.parse(raw);
      data.invoice_type = state.invoice_type;
      data.ref_usin = (state.ref_usin || '').trim();
      return JSON.stringify(data);
    } catch (e) {
      return raw;
    }
  }

  const xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__fbrUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  const xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function (body) {
    if (this.__fbrUrl && this.__fbrUrl.indexOf('admin/invoices/create/') !== -1) {
      body = mergeBody(body);
    }
    return xhrSend.call(this, body);
  };

  const origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      const url = typeof input === 'string' ? input : (input && input.url) || '';
      if (url.indexOf('admin/invoices/create/') !== -1 && init && typeof init.body === 'string') {
        init = Object.assign({}, init, { body: mergeBody(init.body) });
      }
      return origFetch.call(this, input, init);
    };
  }

  document.addEventListener('click', blockIfMissingRef, true);
  const mo = new MutationObserver(ensurePanel);
  if (document.body) {
    mo.observe(document.body, { childList: true, subtree: true });
    ensurePanel();
  } else {
    document.addEventListener('DOMContentLoaded', () => {
      mo.observe(document.body, { childList: true, subtree: true });
      ensurePanel();
    });
  }
})();
