/**
 * Live FBR submission counts on Create Invoice (today / this month / total).
 * Polls the shared invoices table so desktop uploads appear without a refresh.
 */
(function () {
  var style = document.createElement('style');
  style.textContent = [
    '.invoice-stats{display:flex;flex-wrap:wrap;align-items:stretch;gap:.65rem;}',
    '.invoice-stat{min-width:7.5rem;padding:.55rem .85rem .6rem;border-radius:12px;',
    'border:1px solid #e2e8f0;background:#fff;box-shadow:0 1px 2px rgba(15,23,42,.04);}',
    '.invoice-stat-label{display:flex;align-items:center;gap:.4rem;font-size:.68rem;',
    'font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#64748b;}',
    '.invoice-stat strong{display:block;margin-top:.15rem;font-size:1.45rem;font-weight:800;',
    'line-height:1.15;font-variant-numeric:tabular-nums;}',
    '.invoice-stat.today{border-left:4px solid #2578b5;}',
    '.invoice-stat.today strong{color:#1d4ed8;}',
    '.invoice-stat.month{border-left:4px solid #8340a0;}',
    '.invoice-stat.month strong{color:#7e22ce;}',
    '.invoice-stat.total{border-left:4px solid #17934d;}',
    '.invoice-stat.total strong{color:#15803d;}',
  ].join('');
  document.head.appendChild(style);

  var box = null;

  function ensure() {
    var page = document.querySelector('.invoice-form');
    if (!page) {
      box = null;
      return null;
    }
    if (box && page.contains(box)) return box;
    var existing = page.querySelector('.invoice-stats');
    if (existing) {
      box = existing;
      return box;
    }
    var header = page.querySelector('.mb-8');
    if (!header) return null;
    box = document.createElement('div');
    box.className = 'invoice-stats';
    box.setAttribute('data-invoice-stats', '1');
    box.innerHTML = [
      '<div class="invoice-stat today"><span class="invoice-stat-label"><i class="fas fa-calendar-day"></i> Today</span><strong data-stat="today">0</strong></div>',
      '<div class="invoice-stat month"><span class="invoice-stat-label"><i class="fas fa-calendar-alt"></i> This month</span><strong data-stat="month">0</strong></div>',
      '<div class="invoice-stat total"><span class="invoice-stat-label"><i class="fas fa-cloud-upload-alt"></i> Total</span><strong data-stat="total">0</strong></div>',
    ].join('');
    header.appendChild(box);
    return box;
  }

  function paint(data) {
    var host = ensure();
    if (!host || !data) return;
    ['today', 'month', 'total'].forEach(function (key) {
      var el = host.querySelector('[data-stat="' + key + '"]');
      if (el) el.textContent = String(data[key] || 0);
    });
    if (data.next_invoice_number) {
      var nextEl = document.querySelector('[data-next-invoice], .invoice-meta strong');
      if (nextEl) nextEl.textContent = String(data.next_invoice_number);
    }
  }

  function load() {
    if (!document.querySelector('.invoice-form')) return;
    fetch('/api/v1/admin/invoices/stats/', { credentials: 'same-origin' })
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (data) { if (data) paint(data); })
      .catch(function () {});
  }

  window.setInterval(load, 5000);
  window.setTimeout(load, 400);
  document.addEventListener('click', function (event) {
    if (event.target && event.target.closest && event.target.closest('.btn-submit')) {
      window.setTimeout(load, 800);
      window.setTimeout(load, 2500);
    }
  }, true);
})();
