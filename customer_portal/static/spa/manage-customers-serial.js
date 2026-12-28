/**
 * Serial number column on FBR list tables (live SPA, no Vite rebuild):
 * Manage Customers, All Invoices, Sales Reports, and a customer's invoices.
 * Numbers follow the current page: page 2 / 25 rows starts at 26.
 */
(function () {
  function pageText(selector) {
    var nodes = document.querySelectorAll(selector);
    var out = [];
    for (var i = 0; i < nodes.length; i += 1) {
      out.push((nodes[i].textContent || '').replace(/\s+/g, ' ').trim());
    }
    return out;
  }

  function isTargetPage() {
    var headings = pageText('h1');
    for (var i = 0; i < headings.length; i += 1) {
      var t = headings[i];
      if (/Manage Customers/i.test(t)) return true;
      if (/Sales/i.test(t) && /Report/i.test(t)) return true;
      if (/^Invoices$/i.test(t)) return true;
    }
    var paras = pageText('p');
    for (var p = 0; p < paras.length; p += 1) {
      if (/Invoices attached to this customer/i.test(paras[p])) return true;
      if (/Sales invoices submitted to FBR/i.test(paras[p])) return true;
    }
    return false;
  }

  function startNumber(scope) {
    var nodes = (scope || document).querySelectorAll('span, p, div, label');
    for (var i = 0; i < nodes.length; i += 1) {
      var match = (nodes[i].textContent || '').match(/Showing\s+(\d+)/i);
      if (match) return parseInt(match[1], 10) || 1;
    }
    return 1;
  }

  function firstHeaderLabel(th) {
    return ((th && th.textContent) || '').replace(/\s+/g, ' ').trim();
  }

  function isSerialLabel(label) {
    return label === 'Sr.' || label === 'S. No.' || label === 'Serial';
  }

  function isListFirstColumn(label) {
    return label === 'ID' || label === 'Invoice #' || label === 'Date';
  }

  function looksLikeSerialCell(td) {
    return /^\d{1,6}$/.test(((td && td.textContent) || '').trim());
  }

  function rowCells(tr) {
    return tr.querySelectorAll(':scope > td');
  }

  function dropDuplicateSerial(tr) {
    var cells = rowCells(tr);
    if (cells.length < 2) return;
    if (!looksLikeSerialCell(cells[0]) || !looksLikeSerialCell(cells[1])) return;
    if (cells[0].getAttribute('data-cust-sr') === '1') cells[0].remove();
    else if (cells[1].getAttribute('data-cust-sr') === '1') cells[1].remove();
    else cells[0].remove();
  }

  function patchTable(table) {
    var headRow = table.querySelector('thead tr');
    var firstTh = headRow && headRow.querySelector('th');
    if (!firstTh) return;
    var label = firstHeaderLabel(firstTh);
    if (isListFirstColumn(label)) {
      var th = document.createElement('th');
      th.className = firstTh.className;
      th.setAttribute('data-cust-sr', '1');
      th.textContent = 'Sr.';
      headRow.insertBefore(th, firstTh);
    } else if (!isSerialLabel(label)) {
      return;
    }

    var colCount = table.querySelectorAll('thead th').length;
    var empty = table.querySelector('tbody td[colspan]');
    if (empty) empty.setAttribute('colspan', String(colCount));

    var card = table.closest('.bg-white') || table.parentElement;
    var start = startNumber(card && card.parentElement ? card.parentElement : card);
    var rows = table.querySelectorAll('tbody tr');
    var n = 0;
    for (var r = 0; r < rows.length; r += 1) {
      var tr = rows[r];
      if (tr.querySelector('td[colspan]')) continue;
      dropDuplicateSerial(tr);
      var cells = rowCells(tr);
      var first = cells[0];
      if (!first) continue;
      n += 1;
      var serial = String(start + n - 1);
      if (first.getAttribute('data-cust-sr') === '1' || looksLikeSerialCell(first)) {
        first.setAttribute('data-cust-sr', '1');
        if (first.textContent !== serial) first.textContent = serial;
        continue;
      }
      var td = document.createElement('td');
      td.className = first.className;
      td.style.color = '#64748b';
      td.setAttribute('data-cust-sr', '1');
      td.textContent = serial;
      tr.insertBefore(td, first);
    }
  }

  function patch() {
    if (!isTargetPage()) return;
    var tables = document.querySelectorAll('table.w-full');
    for (var i = 0; i < tables.length; i += 1) patchTable(tables[i]);
  }

  var queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(function () {
      queued = false;
      patch();
    });
  }

  function start() {
    if (!document.body) return;
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    schedule();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
