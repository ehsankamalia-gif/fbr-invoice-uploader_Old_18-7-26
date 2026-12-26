/**
 * Professional import summary for Inventory from Web.
 * Chassis already in stock are never imported. This overlay shows
 * added chassis vs skipped chassis after the import API returns.
 */
(function () {
  function tableRows(rows, skipped) {
    if (!rows || !rows.length) {
      return '<tr><td colspan="' + (skipped ? 5 : 6) + '" class="py-6 text-center text-gray-500">' +
        (skipped ? 'Every scraped unit was new and was imported.' : 'No new chassis were added.') +
        '</td></tr>';
    }
    return rows.map(function (row, index) {
      if (skipped) {
        return '<tr class="border-b border-gray-100"><td class="py-2 pr-2 text-gray-500">' + (index + 1) +
          '</td><td class="py-2 pr-2 font-semibold">' + (row.chassis_number || '—') +
          '</td><td class="py-2 pr-2">' + (row.engine_number || '—') +
          '</td><td class="py-2 pr-2">' + (row.model_code || '—') +
          '</td><td class="py-2 text-amber-800">' + (row.reason || 'Not imported') + '</td></tr>';
      }
      return '<tr class="border-b border-gray-100"><td class="py-2 pr-2 text-gray-500">' + (index + 1) +
        '</td><td class="py-2 pr-2 font-bold">' + (row.chassis_number || '—') +
        '</td><td class="py-2 pr-2">' + (row.engine_number || '—') +
        '</td><td class="py-2 pr-2">' + (row.model_code || '—') +
        '</td><td class="py-2 pr-2">' + (row.color_code || '—') +
        '</td><td class="py-2">' + (row.purchase_order || '—') + '</td></tr>';
    }).join('');
  }

  function showSummary(data) {
    if (!data || typeof data !== 'object' || data.imported == null) return;
    var existing = document.getElementById('inventory-import-summary');
    if (existing) existing.remove();
    var wrap = document.createElement('div');
    wrap.id = 'inventory-import-summary';
    wrap.className = 'bg-white rounded-xl p-6 card-shadow mb-6';
    wrap.innerHTML = [
      '<div class="flex flex-wrap items-start justify-between gap-3 mb-5">',
      '  <div><h2 class="text-xl font-bold text-gray-800">Import Summary</h2>',
      '  <p class="text-gray-600 mt-1">' + (data.message || '') + '</p></div>',
      '  <a href="/custom-admin/inventory" class="px-4 py-2 bg-blue-600 text-white font-semibold rounded-lg">View Motorcycle Stock</a>',
      '</div>',
      '<div class="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">',
      '  <div class="rounded-xl p-4 border-l-4 border-green-500 bg-green-50"><p class="text-xs font-bold uppercase tracking-wide text-gray-500">Added to inventory</p><p class="text-3xl font-extrabold text-green-700">' + (data.imported || 0) + '</p></div>',
      '  <div class="rounded-xl p-4 border-l-4 border-amber-500 bg-amber-50"><p class="text-xs font-bold uppercase tracking-wide text-gray-500">Already in inventory</p><p class="text-3xl font-extrabold text-amber-700">' + (data.already_in_inventory || 0) + '</p></div>',
      '  <div class="rounded-xl p-4 border-l-4 border-gray-400 bg-gray-50"><p class="text-xs font-bold uppercase tracking-wide text-gray-500">Incomplete records</p><p class="text-3xl font-extrabold text-gray-700">' + (data.incomplete || 0) + '</p></div>',
      '</div>',
      '<h3 class="font-semibold text-gray-800 mb-2">Imported chassis</h3>',
      '<div class="overflow-x-auto mb-6"><table class="w-full text-sm"><thead><tr class="text-left text-gray-500 border-b"><th class="py-2 pr-2">Sr.</th><th class="py-2 pr-2">Chassis</th><th class="py-2 pr-2">Engine</th><th class="py-2 pr-2">Model</th><th class="py-2 pr-2">Color</th><th class="py-2">Purchase Order</th></tr></thead><tbody>',
      tableRows(data.imported_items, false),
      '</tbody></table></div>',
      '<h3 class="font-semibold text-gray-800 mb-2">Not imported</h3>',
      '<div class="overflow-x-auto"><table class="w-full text-sm"><thead><tr class="text-left text-gray-500 border-b"><th class="py-2 pr-2">Sr.</th><th class="py-2 pr-2">Chassis</th><th class="py-2 pr-2">Engine</th><th class="py-2 pr-2">Model</th><th class="py-2">Reason</th></tr></thead><tbody>',
      tableRows(data.skipped_items, true),
      '</tbody></table></div>',
    ].join('');

    var host = document.querySelector('#app main .p-4, #app main .md\\:p-8, #app main');
    if (host) {
      var first = host.querySelector('.bg-white.rounded-xl');
      if (first && first.parentNode) first.parentNode.insertBefore(wrap, first.nextSibling);
      else host.insertBefore(wrap, host.firstChild);
    } else {
      document.body.appendChild(wrap);
    }
    wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  window.addEventListener('inventory-import-summary', function (event) {
    showSummary(event.detail);
  });

  var open = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__inventoryImport = String(url || '').indexOf('inventory/scrape/import') !== -1;
    return open.apply(this, arguments);
  };
  var send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    if (this.__inventoryImport) {
      this.addEventListener('load', function () {
        if (this.status < 200 || this.status >= 300) return;
        try {
          showSummary(JSON.parse(this.responseText));
        } catch (e) { /* ignore non-JSON */ }
      });
    }
    return send.apply(this, arguments);
  };
})();
