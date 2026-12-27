/**
 * Ask for confirmation and show the full invoice before uploading to FBR.
 * Skipped when the Vue Create Invoice page already owns this dialog.
 */
(function () {
  var FLAG = '__invoiceConfirmOk';

  function vueOwnsConfirm() {
    return !!window.__invoiceVueConfirm;
  }

  function invoiceForm() {
    return document.querySelector('.invoice-form form');
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function fieldValue(id) {
    var root = document.getElementById(id);
    if (!root) return '';
    var el = root.matches('input, select, textarea')
      ? root
      : root.querySelector('input, select, textarea');
    return el ? String(el.value || '').trim() : '';
  }

  function fieldLabel(id) {
    var root = document.getElementById(id);
    if (!root) return '';
    var select = root.matches('select') ? root : root.querySelector('select');
    if (select && select.selectedIndex >= 0) {
      var opt = select.options[select.selectedIndex];
      var text = (opt && opt.textContent || '').trim();
      if (text && text.toUpperCase() !== 'SELECT') return text;
    }
    return fieldValue(id);
  }

  function dash(value) {
    return value ? value : '—';
  }

  function collect() {
    var nextNo = document.querySelector('[data-next-invoice]');
    var envEl = document.querySelector('.invoice-page-toolbar [title*="FBR environment"]');
    var env = (envEl && envEl.textContent || '').replace(/^\s*FBR:\s*/i, '').trim();
    var totalEl = document.querySelector('.invoice-form .total-bar strong');
    var typeSelect = document.querySelector('.invoice-form .fbr-advanced-body select');
    var buyerTypeVal = fieldValue('field-buyer_type');
    var buyerType = document.querySelector('#field-buyer_type input[readonly]')
      ? 'Customer'
      : (buyerTypeVal === 'DEALER' ? 'Dealer' : 'Customer');
    return {
      invoiceNumber: (nextNo && nextNo.textContent || '').trim() || '—',
      environment: env || '—',
      dated: new Date().toLocaleString('en-GB', {
        day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
      }),
      businessName: fieldValue('invoice-business-name'),
      buyerName: fieldValue('field-buyer_name'),
      fatherName: fieldValue('field-buyer_father_name'),
      cnic: fieldValue('field-buyer_cnic'),
      ntn: fieldValue('field-buyer_ntn'),
      phone: fieldValue('field-buyer_phone'),
      address: fieldValue('field-buyer_address'),
      buyerType: buyerType,
      model: fieldLabel('field-product_model_id'),
      color: fieldLabel('field-color'),
      chassis: fieldValue('field-chassis_number'),
      engine: fieldValue('field-engine_number'),
      quantity: fieldValue('field-quantity') || '1',
      paymentMode: (function () {
        var selects = document.querySelectorAll('.product-payment-body select');
        for (var i = 0; i < selects.length; i += 1) {
          var val = selects[i].value || '';
          if (/cash|card|cheque|mixed|gift|loyalty/i.test(val)) {
            var opt = selects[i].options[selects[i].selectedIndex];
            return (opt && opt.textContent || val).trim();
          }
        }
        return 'Cash';
      })(),
      invoiceType: typeSelect ? (typeSelect.options[typeSelect.selectedIndex] || {}).textContent || typeSelect.value : '—',
      refUsin: fieldValue('field-ref_usin'),
      saleValue: fieldValue('field-sale_value'),
      taxRate: (function () {
        var input = document.querySelector('.invoice-form input[readonly][class*="bg-gray-50"]');
        return input ? String(input.value || '').trim() : '';
      })(),
      taxCharged: fieldValue('field-tax_charged'),
      furtherTax: fieldValue('field-further_tax'),
      discount: fieldValue('field-discount'),
      total: (totalEl && totalEl.textContent || '').replace(/^Rs\.\s*/i, '').trim() || '0.00',
    };
  }

  function closeDialog() {
    var el = document.getElementById('invoice-confirm-dialog');
    if (el) el.remove();
  }

  function confirmNow() {
    closeDialog();
    window[FLAG] = true;
    var form = invoiceForm();
    if (!form) return;
    var btn = form.querySelector('.btn-submit');
    if (btn && !btn.disabled) btn.click();
    else if (typeof form.requestSubmit === 'function') form.requestSubmit();
  }

  function showDialog() {
    closeDialog();
    var d = collect();
    var envClass = d.environment === 'PRODUCTION' ? 'is-prod' : 'is-sand';
    var wrap = document.createElement('div');
    wrap.id = 'invoice-confirm-dialog';
    wrap.className = 'invoice-confirm-overlay';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.innerHTML = [
      '<div class="invoice-confirm-card">',
      '<header class="invoice-confirm-head"><div>',
      '<p class="invoice-confirm-kicker">Review before FBR upload</p>',
      '<h2>Confirm this invoice</h2>',
      '<p class="invoice-confirm-note">Check every field. Confirming will submit this invoice to FBR.</p>',
      '</div><span class="invoice-confirm-env ' + envClass + '">FBR ' + escapeHtml(d.environment) + '</span></header>',
      '<div class="invoice-confirm-paper">',
      '<div class="invoice-confirm-meta"><div><span>Invoice</span><strong>' + escapeHtml(d.invoiceNumber) + '</strong></div>',
      '<div><span>Date</span><strong>' + escapeHtml(d.dated) + '</strong></div></div>',
      '<h3>Buyer</h3><dl class="invoice-confirm-grid">',
      '<div><dt>Business Name</dt><dd>' + escapeHtml(dash(d.businessName)) + '</dd></div>',
      '<div><dt>Name</dt><dd>' + escapeHtml(dash(d.buyerName)) + '</dd></div>',
      '<div><dt>Father Name</dt><dd>' + escapeHtml(dash(d.fatherName)) + '</dd></div>',
      '<div><dt>CNIC</dt><dd>' + escapeHtml(dash(d.cnic)) + '</dd></div>',
      '<div><dt>NTN</dt><dd>' + escapeHtml(dash(d.ntn)) + '</dd></div>',
      '<div><dt>Phone</dt><dd>' + escapeHtml(dash(d.phone)) + '</dd></div>',
      '<div class="span-2"><dt>Address</dt><dd>' + escapeHtml(dash(d.address)) + '</dd></div>',
      '<div><dt>Buyer Type</dt><dd>' + escapeHtml(d.buyerType) + '</dd></div>',
      '</dl>',
      '<h3>Product &amp; Payment</h3>',
      '<table class="invoice-confirm-table"><thead><tr><th>Model</th><th>Color</th><th>Chassis</th><th>Engine</th><th>Qty</th></tr></thead>',
      '<tbody><tr><td>' + escapeHtml(dash(d.model)) + '</td><td>' + escapeHtml(dash(d.color)) + '</td><td>' + escapeHtml(dash(d.chassis)) + '</td><td>' + escapeHtml(dash(d.engine)) + '</td><td>' + escapeHtml(d.quantity || '1') + '</td></tr></tbody></table>',
      '<dl class="invoice-confirm-grid">',
      '<div><dt>Payment Mode</dt><dd>' + escapeHtml(dash(d.paymentMode)) + '</dd></div>',
      '<div><dt>Invoice Type</dt><dd>' + escapeHtml(dash(d.invoiceType)) + '</dd></div>',
      d.refUsin ? '<div class="span-2"><dt>Reference USIN</dt><dd>' + escapeHtml(d.refUsin) + '</dd></div>' : '',
      '</dl>',
      '<h3>Pricing</h3><dl class="invoice-confirm-totals">',
      '<div><dt>Sale Value</dt><dd>Rs. ' + escapeHtml(dash(d.saleValue)) + '</dd></div>',
      '<div><dt>Tax Rate</dt><dd>' + escapeHtml(dash(d.taxRate)) + '%</dd></div>',
      '<div><dt>Tax Charged</dt><dd>Rs. ' + escapeHtml(dash(d.taxCharged)) + '</dd></div>',
      '<div><dt>Further Tax</dt><dd>Rs. ' + escapeHtml(dash(d.furtherTax)) + '</dd></div>',
      '<div><dt>Discount</dt><dd>Rs. ' + escapeHtml(dash(d.discount)) + '</dd></div>',
      '<div class="is-total"><dt>Total Amount</dt><dd>Rs. ' + escapeHtml(d.total) + '</dd></div>',
      '</dl></div>',
      '<footer class="invoice-confirm-actions">',
      '<button type="button" class="invoice-confirm-cancel">Cancel</button>',
      '<button type="button" class="invoice-confirm-upload" id="invoice-confirm-upload"><i class="fas fa-paper-plane" style="margin-right:.4rem"></i>Confirm &amp; Upload to FBR</button>',
      '</footer></div>',
    ].join('');
    wrap.addEventListener('click', function (event) {
      if (event.target === wrap) closeDialog();
    });
    wrap.querySelector('.invoice-confirm-cancel').addEventListener('click', closeDialog);
    wrap.querySelector('.invoice-confirm-upload').addEventListener('click', confirmNow);
    document.body.appendChild(wrap);
    wrap.querySelector('.invoice-confirm-upload').focus();
  }

  var style = document.createElement('style');
  style.setAttribute('data-invoice-confirm', '1');
  style.textContent = [
    '.invoice-confirm-overlay{position:fixed;inset:0;z-index:200;display:flex;align-items:flex-start;justify-content:center;padding:1.25rem;overflow:auto;background:rgba(15,23,42,.45)}',
    '.invoice-confirm-card{width:min(52rem,100%);margin:auto;background:#fff;border-radius:16px;box-shadow:0 24px 64px -20px rgba(15,23,42,.45)}',
    '.invoice-confirm-head{display:flex;justify-content:space-between;gap:1rem;align-items:flex-start;padding:1.25rem 1.35rem 1rem;border-bottom:1px solid #e2e8f0}',
    '.invoice-confirm-kicker{margin:0 0 .2rem;font-size:.72rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#166534}',
    '.invoice-confirm-head h2{margin:0;font-size:1.35rem;font-weight:800;color:#0f172a}',
    '.invoice-confirm-note{margin:.35rem 0 0;font-size:.9rem;color:#475569}',
    '.invoice-confirm-env{flex-shrink:0;padding:.35rem .7rem;border-radius:999px;font-size:.78rem;font-weight:800}',
    '.invoice-confirm-env.is-prod{background:#dcfce7;color:#166534;border:1px solid #86efac}',
    '.invoice-confirm-env.is-sand{background:#fef3c7;color:#92400e;border:1px solid #fcd34d}',
    '.invoice-confirm-paper{padding:1.15rem 1.35rem .5rem}',
    '.invoice-confirm-meta{display:grid;grid-template-columns:1fr 1fr;gap:.75rem;margin-bottom:1rem;padding:.85rem 1rem;background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px}',
    '.invoice-confirm-meta span{display:block;font-size:.7rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#64748b}',
    '.invoice-confirm-meta strong{font-size:1.05rem;color:#0f172a}',
    '.invoice-confirm-paper h3{margin:1rem 0 .55rem;font-size:.78rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:#1d4ed8}',
    '.invoice-confirm-grid{display:grid;grid-template-columns:1fr 1fr;gap:.65rem 1rem;margin:0}',
    '.invoice-confirm-grid .span-2{grid-column:1/-1}',
    '.invoice-confirm-grid dt,.invoice-confirm-totals dt{font-size:.7rem;font-weight:800;letter-spacing:.05em;text-transform:uppercase;color:#64748b}',
    '.invoice-confirm-grid dd,.invoice-confirm-totals dd{margin:.1rem 0 0;font-size:.95rem;font-weight:700;color:#0f172a;word-break:break-word}',
    '.invoice-confirm-table{width:100%;border-collapse:collapse;font-size:.88rem}',
    '.invoice-confirm-table th,.invoice-confirm-table td{border:1px solid #e2e8f0;padding:.5rem .6rem;text-align:left}',
    '.invoice-confirm-table th{background:#f1f5f9;font-size:.7rem;letter-spacing:.04em;text-transform:uppercase;color:#475569}',
    '.invoice-confirm-totals{display:grid;grid-template-columns:1fr 1fr;gap:.45rem 1rem;margin:0 0 .5rem}',
    '.invoice-confirm-totals .is-total{grid-column:1/-1;display:flex;justify-content:space-between;align-items:center;margin-top:.4rem;padding:.7rem .85rem;background:#eff6ff;border:1px solid #bfdbfe;border-radius:10px}',
    '.invoice-confirm-totals .is-total dt,.invoice-confirm-totals .is-total dd{margin:0;font-size:1.05rem;color:#1e3a8a}',
    '.invoice-confirm-actions{display:flex;justify-content:flex-end;gap:.75rem;padding:1rem 1.35rem 1.2rem;border-top:1px solid #e2e8f0}',
    '.invoice-confirm-cancel,.invoice-confirm-upload{padding:.7rem 1.1rem;border-radius:10px;font-weight:800;cursor:pointer}',
    '.invoice-confirm-cancel{border:1px solid #cbd5e1;background:#fff;color:#334155}',
    '.invoice-confirm-upload{border:0;color:#fff;background:linear-gradient(135deg,#16a34a,#15803d)}',
    '@media (max-width:640px){.invoice-confirm-grid,.invoice-confirm-totals,.invoice-confirm-meta{grid-template-columns:1fr}.invoice-confirm-actions{flex-direction:column-reverse}}',
  ].join('');
  document.head.appendChild(style);

  document.addEventListener('submit', function (event) {
    if (vueOwnsConfirm()) return;
    if (window[FLAG]) {
      window[FLAG] = false;
      return;
    }
    var form = invoiceForm();
    if (!form || event.target !== form) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    showDialog();
  }, true);

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape') return;
    if (document.getElementById('invoice-confirm-dialog')) {
      event.preventDefault();
      closeDialog();
    }
  });
})();
