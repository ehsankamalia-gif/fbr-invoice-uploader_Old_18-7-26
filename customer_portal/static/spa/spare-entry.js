/**
 * Spare Parts → Enter Amount.
 * Live app.js has no spare-entry child route, so Vue never mounts AdminLayout
 * and the page stays blank. Register the route on the running Vue router so
 * the current grouped sidebar appears, then draw the amount form in main.
 */
(function () {
  var PATH = '/custom-admin/spare-entry';
  var page = null;
  var loading = false;
  var routeReady = false;
  var replaced = false;
  var standaloneTries = 0;

  function csrf() {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function todayIso() {
    var d = new Date();
    return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
  }

  function money(n) {
    return 'Rs. ' + Number(n || 0).toFixed(2);
  }

  function isEntryPage() {
    return location.pathname.replace(/\/$/, '') === PATH;
  }

  function isAdminArea() {
    var path = location.pathname.replace(/\/$/, '') || '/';
    return path.indexOf('/custom-admin') === 0 && path !== '/custom-admin/login';
  }

  function getRouter() {
    var el = document.querySelector('#app');
    var app = el && el.__vue_app__;
    return (app && app.config && app.config.globalProperties && app.config.globalProperties.$router) || null;
  }

  function nativeVueForm() {
    return document.querySelector('.spare-entry');
  }

  function vueOutlet() {
    var main = document.querySelector('#app main.flex-1') || document.querySelector('#app main');
    if (!main) return null;
    for (var i = 0; i < main.children.length; i += 1) {
      var el = main.children[i];
      if (el.id === 'spare-entry-page' || el.tagName === 'HEADER') continue;
      return el;
    }
    return null;
  }

  function ensureSpareRoute() {
    if (routeReady) return true;
    var router = getRouter();
    if (!router) return false;
    if (router.hasRoute && router.hasRoute('admin-spare-entry')) {
      routeReady = true;
      return true;
    }
    var parent = null;
    var routes = (router.options && router.options.routes) || [];
    for (var i = 0; i < routes.length; i += 1) {
      if (routes[i].path === '/custom-admin' && routes[i].component) parent = routes[i];
    }
    if (!parent || !parent.component) return false;
    try {
      router.addRoute({
        path: '/custom-admin',
        name: 'admin-layout-spare-entry',
        component: parent.component,
        meta: parent.meta || { area: 'admin', requiresAuth: true },
        children: [{
          path: 'spare-entry',
          name: 'admin-spare-entry',
          component: {
            name: 'SpareEntryPlaceholder',
            render: function () { return null; },
          },
          meta: { area: 'admin', perm: 'view_spare_ledger' },
        }],
      });
      routeReady = true;
    } catch (err) {
      return false;
    }
    return true;
  }

  function rematchIfNeeded() {
    if (replaced || !isEntryPage()) return;
    var router = getRouter();
    if (!router || !routeReady) return;
    if (document.querySelector('#app aside')) return;
    replaced = true;
    var dest = location.pathname + location.search + location.hash;
    Promise.resolve(router.replace(dest)).catch(function () {
      replaced = false;
    });
  }

  function entryMenuItem() {
    return {
      perm: 'view_spare_ledger',
      label: 'Enter Amount',
      icon: 'fas fa-rupee-sign',
      routeName: 'admin-spare-entry',
    };
  }

  function cloneMenu(list) {
    return (list || []).map(function (item) {
      var copy = {};
      Object.keys(item).forEach(function (key) { copy[key] = item[key]; });
      if (item.children) copy.children = cloneMenu(item.children);
      return copy;
    });
  }

  function findSpareGroup(list) {
    for (var i = 0; i < (list || []).length; i += 1) {
      var item = list[i];
      if (item && item.openKey === 'spare') return item;
      var nested = findSpareGroup(item && item.children);
      if (nested) return nested;
    }
    return null;
  }

  function groupHasEntry(group) {
    return ((group && group.children) || []).some(function (child) {
      return child.routeName === 'admin-spare-entry' || child.label === 'Enter Amount';
    });
  }

  function walkVueForMenu(inst, depth) {
    if (!inst || depth > 25) return null;
    var state = inst.setupState;
    if (state && state.mainItems && Array.isArray(state.mainItems.value)) {
      if (findSpareGroup(state.mainItems.value)) return state.mainItems;
    }
    var tree = inst.subTree;
    if (tree && tree.component) {
      var found = walkVueForMenu(tree.component, depth + 1);
      if (found) return found;
    }
    var children = tree && tree.children;
    if (Array.isArray(children)) {
      for (var i = 0; i < children.length; i += 1) {
        if (children[i] && children[i].component) {
          var nested = walkVueForMenu(children[i].component, depth + 1);
          if (nested) return nested;
        }
      }
    }
    if (inst.parent) return walkVueForMenu(inst.parent, depth + 1);
    return null;
  }

  function patchVueMenu() {
    var aside = document.querySelector('#app aside');
    var menuRef = null;
    if (aside && aside.__vueParentComponent) {
      menuRef = walkVueForMenu(aside.__vueParentComponent, 0);
    }
    if (!menuRef) {
      var app = document.querySelector('#app');
      var root = app && app.__vue_app__ && app.__vue_app__._instance;
      menuRef = walkVueForMenu(root, 0);
    }
    if (!menuRef) return false;
    if (groupHasEntry(findSpareGroup(menuRef.value))) return true;
    var next = cloneMenu(menuRef.value);
    var group = findSpareGroup(next);
    if (!group) return false;
    group.children = [entryMenuItem()].concat(group.children || []);
    menuRef.value = next;
    return true;
  }

  function addMenuLink() {
    patchVueMenu();
    var aside = document.querySelector('#app aside.sidebar-gradient, #app aside');
    if (!aside) return;
    if (aside.querySelector('a[href*="spare-entry"]')) return;
    var tx = aside.querySelector('a[href*="spare-ledger-transactions"]');
    if (!tx || !tx.parentNode) return;
    var item = tx.closest('.sidebar-item') || tx.parentNode;
    var wrap = document.createElement('div');
    wrap.className = item.className;
    wrap.setAttribute('data-spare-entry-item', '1');
    var link = document.createElement('a');
    link.setAttribute('data-spare-entry-link', '1');
    link.href = PATH + '/';
    link.className = tx.className;
    link.innerHTML = '<i class="fas fa-rupee-sign w-5 mr-2"></i>Enter Amount';
    if (isEntryPage()) link.classList.add('active', 'bg-white/15');
    wrap.appendChild(link);
    item.parentNode.insertBefore(wrap, item);
  }

  function hideForm() {
    if (page) page.style.display = 'none';
    var outlet = vueOutlet();
    if (outlet) outlet.style.display = '';
    var stand = document.getElementById('spare-entry-shell');
    if (stand) stand.style.display = 'none';
    var app = document.getElementById('app');
    if (app) app.style.display = '';
  }

  function paintRecent(body, rows) {
    if (!body) return;
    if (!rows || !rows.length) {
      body.innerHTML = '<tr><td colspan="6" class="py-8 text-center text-gray-500">No spare amounts yet. Save the first one above.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (row, i) {
      var kind = row.trans_type === 'CREDIT' ? 'In' : 'Order';
      var color = row.trans_type === 'CREDIT' ? 'text-green-700' : 'text-red-600';
      return '<tr class="border-b border-gray-100"><td class="py-2 text-gray-500">' + (i + 1) + '</td><td class="py-2 font-semibold ' + color + '">' + kind + '</td><td class="py-2 font-bold">' + money(row.amount) + '</td><td class="py-2">' + (row.cash_type_display || '') + '</td><td class="py-2">' + (row.reference_number || '—') + '</td><td class="py-2">' + (row.description || '—') + '</td></tr>';
    }).join('');
  }

  function bindForm(root, state) {
    var type = 'CREDIT';
    var cash = 'HARD_CASH';
    var amount = root.querySelector('#sp-amount');
    var srcBox = root.querySelector('#sp-src');
    var srcNote = root.querySelector('#sp-src-note');

    function paintType() {
      root.querySelectorAll('.sp-type').forEach(function (btn) {
        btn.classList.remove('on-in', 'on-out');
        if (btn.getAttribute('data-type') === type) btn.classList.add(type === 'CREDIT' ? 'on-in' : 'on-out');
      });
      srcBox.style.display = type === 'CREDIT' ? '' : 'none';
      srcNote.style.display = type === 'CREDIT' ? 'none' : '';
    }

    paintType();
    paintRecent(root.querySelector('#sp-recent'), state.recent);

    root.querySelectorAll('.sp-type').forEach(function (btn) {
      btn.addEventListener('click', function () {
        type = btn.getAttribute('data-type');
        if (type === 'DEBIT') cash = 'HARD_CASH';
        paintType();
        amount.focus();
      });
    });
    root.querySelectorAll('.sp-src').forEach(function (btn) {
      btn.addEventListener('click', function () {
        cash = btn.getAttribute('data-cash');
        root.querySelectorAll('.sp-src').forEach(function (el) { el.classList.toggle('on', el === btn); });
      });
    });
    amount.addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { event.preventDefault(); root.querySelector('#sp-ref').focus(); }
    });
    root.querySelector('#sp-ref').addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { event.preventDefault(); root.querySelector('#sp-desc').focus(); }
    });
    root.querySelector('#sp-desc').addEventListener('keydown', function (event) {
      if (event.key === 'Enter') { event.preventDefault(); root.querySelector('#sp-form').requestSubmit(); }
    });
    root.querySelector('#sp-clear').addEventListener('click', function () {
      amount.value = '';
      root.querySelector('#sp-ref').value = '';
      root.querySelector('#sp-desc').value = '';
      root.querySelector('#sp-msg').style.display = 'none';
      root.querySelector('#sp-err').style.display = 'none';
      amount.focus();
    });
    root.querySelector('#sp-form').addEventListener('submit', function (event) {
      event.preventDefault();
      var err = root.querySelector('#sp-err');
      var msg = root.querySelector('#sp-msg');
      err.style.display = 'none';
      var value = Number(amount.value);
      if (!value || value <= 0) {
        err.textContent = 'Type an amount greater than zero.';
        err.style.display = '';
        amount.focus();
        return;
      }
      fetch('/api/v1/admin/spare-ledger/entry/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
        body: JSON.stringify({
          trans_type: type,
          cash_type: cash,
          amount: value,
          txn_date: root.querySelector('#sp-date').value,
          reference_number: root.querySelector('#sp-ref').value.trim(),
          description: root.querySelector('#sp-desc').value.trim(),
        }),
      }).then(function (res) {
        return res.json().then(function (data) {
          if (!res.ok) throw new Error(data.detail || 'Could not save this amount.');
          return data;
        });
      }).then(function (data) {
        msg.textContent = data.message;
        msg.style.display = '';
        root.querySelector('#sp-bal').textContent = money(data.balance);
        paintRecent(root.querySelector('#sp-recent'), data.recent);
        amount.value = '';
        root.querySelector('#sp-ref').value = '';
        root.querySelector('#sp-desc').value = '';
        amount.focus();
      }).catch(function (ex) {
        err.textContent = ex.message || 'Could not save this amount.';
        err.style.display = '';
      });
    });
    setTimeout(function () { amount.focus(); }, 50);
  }

  function formHtml(state) {
    return [
      '<div class="max-w-4xl">',
      '  <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-rupee-sign mr-3"></i>Spare Parts Amount</h1>',
      '  <p class="text-gray-600 mb-6">Type the amount, press Enter, save. The next amount is ready immediately.</p>',
      '  <div class="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-6">',
      '    <div class="bg-white rounded-xl p-4 card-shadow border-l-4 border-blue-500"><p class="text-xs font-bold uppercase tracking-wide text-gray-500">Current balance</p><p class="text-2xl font-extrabold text-blue-700" id="sp-bal">' + money(state.balance) + '</p></div>',
      '    <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs font-bold uppercase tracking-wide text-gray-500">Tip</p><p class="text-sm text-gray-700 mt-1">Enter jumps to the next box. After save, amount is focused again.</p></div>',
      '    <div class="bg-white rounded-xl p-4 card-shadow"><p class="text-xs font-bold uppercase tracking-wide text-gray-500">Same book</p><p class="text-sm text-gray-700 mt-1">Goes into Spare Parts Transactions and monthly reports.</p></div>',
      '  </div>',
      '  <p id="sp-msg" class="mb-4 p-4 bg-green-50 text-green-800 rounded-lg font-semibold" style="display:none"></p>',
      '  <p id="sp-err" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg" style="display:none"></p>',
      '  <form id="sp-form" class="bg-white rounded-2xl p-6 card-shadow">',
      '    <div class="grid grid-cols-2 gap-3 mb-5">',
      '      <button type="button" data-type="CREDIT" class="sp-type on-in">Money In<small>Credit / Deposit</small></button>',
      '      <button type="button" data-type="DEBIT" class="sp-type">Spare Order<small>Debit / Out</small></button>',
      '    </div>',
      '    <div id="sp-src" class="grid grid-cols-2 gap-3 mb-5">',
      '      <button type="button" data-cash="HARD_CASH" class="sp-src on">Hard Cash</button>',
      '      <button type="button" data-cash="BANK" class="sp-src">Bank</button>',
      '    </div>',
      '    <p id="sp-src-note" class="mb-5 text-sm font-semibold text-orange-700" style="display:none">Source: Spare Part Order</p>',
      '    <label class="block text-sm font-semibold text-gray-700 mb-2">Amount</label>',
      '    <input id="sp-amount" type="number" min="0" step="0.01" inputmode="decimal" placeholder="0.00" class="sp-amount" />',
      '    <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mt-5">',
      '      <div><label class="block text-sm font-semibold text-gray-700 mb-2">Date</label><input id="sp-date" type="date" class="w-full px-4 py-3 border rounded-lg" value="' + (state.today || todayIso()) + '" /></div>',
      '      <div><label class="block text-sm font-semibold text-gray-700 mb-2">Reference</label><input id="sp-ref" placeholder="Optional" class="w-full px-4 py-3 border rounded-lg" /></div>',
      '      <div><label class="block text-sm font-semibold text-gray-700 mb-2">Description</label><input id="sp-desc" placeholder="Optional" class="w-full px-4 py-3 border rounded-lg" /></div>',
      '    </div>',
      '    <div class="mt-6 flex flex-wrap gap-3">',
      '      <button type="submit" class="px-6 py-3 bg-green-600 text-white font-semibold rounded-lg">Save &amp; next</button>',
      '      <button type="button" id="sp-clear" class="px-6 py-3 bg-gray-200 rounded-lg">Clear amount</button>',
      '    </div>',
      '  </form>',
      '  <div class="mt-8 bg-white rounded-xl p-6 card-shadow">',
      '    <h2 class="font-semibold text-gray-800 mb-3">Just saved</h2>',
      '    <div class="overflow-x-auto"><table class="w-full text-sm"><thead><tr class="text-left text-gray-500 border-b"><th class="py-2">Sr.</th><th class="py-2">Type</th><th class="py-2">Amount</th><th class="py-2">Source</th><th class="py-2">Reference</th><th class="py-2">Description</th></tr></thead><tbody id="sp-recent"></tbody></table></div>',
      '  </div>',
      '</div>',
    ].join('');
  }

  function ensureCss() {
    if (document.getElementById('sp-live-css')) return;
    var css = document.createElement('style');
    css.id = 'sp-live-css';
    css.textContent = [
      '.sp-amount{width:100%;font-size:2.4rem;font-weight:800;padding:.85rem 1rem;border:2px solid #cbd5e1;border-radius:1rem}',
      '.sp-amount:focus{outline:none;border-color:#2563eb;box-shadow:0 0 0 4px rgba(37,99,235,.15)}',
      '.sp-type,.sp-src{display:flex;flex-direction:column;align-items:flex-start;padding:.9rem 1rem;border-radius:.9rem;border:2px solid #e2e8f0;background:#fff;font-weight:800;text-align:left;cursor:pointer}',
      '.sp-type small{font-weight:600;color:#64748b}',
      '.sp-type.on-in{border-color:#16a34a;background:#f0fdf4;color:#166534}',
      '.sp-type.on-out{border-color:#dc2626;background:#fef2f2;color:#991b1b}',
      '.sp-src.on{border-color:#2563eb;background:#eff6ff;color:#1d4ed8}',
    ].join('');
    document.head.appendChild(css);
  }

  function buildPage(state) {
    var wrap = document.createElement('div');
    wrap.id = 'spare-entry-page';
    wrap.className = 'p-4 md:p-8';
    wrap.innerHTML = formHtml(state);
    ensureCss();
    bindForm(wrap, state);
    return wrap;
  }

  function navItem(href, icon, label, active) {
    return '<a href="' + href + '" class="sidebar-link flex-1 flex items-center pr-4 py-2 rounded-lg sidebar-sub-link text-sm' + (active ? ' active bg-white/15' : '') + '"><i class="fas ' + icon + ' w-5 mr-2"></i>' + label + '</a>';
  }

  function group(key, icon, label, open, inner) {
    return [
      '<div class="sidebar-group sidebar-group-parent mb-1 rounded-lg' + (open ? ' sidebar-group-open' : '') + '" data-sp-group="' + key + '">',
      '  <div class="flex items-center">',
      '    <button type="button" class="sidebar-link sidebar-parent-btn flex-1 flex items-center justify-between px-3 py-3 rounded-lg" data-sp-toggle="' + key + '">',
      '      <span class="flex items-center"><i class="fas ' + icon + ' sidebar-parent-icon w-6 mr-3"></i>' + label + '</span>',
      '      <i class="fas fa-chevron-down text-xs transition-transform' + (open ? ' rotate-180' : '') + '"></i>',
      '    </button>',
      '  </div>',
      '  <div class="sidebar-sub-panel" style="' + (open ? '' : 'display:none') + '">' + inner + '</div>',
      '</div>',
    ].join('');
  }

  function sub(href, icon, label, active) {
    return '<div class="sidebar-item sidebar-sub-item flex items-center rounded-lg mb-1" style="margin-left:8px">' + navItem(href, icon, label, active) + '</div>';
  }

  function buildStandaloneShell() {
    var shell = document.createElement('div');
    shell.id = 'spare-entry-shell';
    shell.className = 'flex min-h-screen bg-gray-50';
    shell.innerHTML = [
      '<aside data-sidebar-accordion="1" class="sidebar-gradient text-white flex flex-col relative z-50 h-screen w-64">',
      '  <div class="p-6 border-b border-white/10"><h1 class="text-2xl font-bold flex items-center" id="spare-entry-brand"><i class="fas fa-motorcycle mr-3"></i><span class="truncate">' + (document.title || 'Organization') + '</span></h1><p class="text-sm text-white/60 mt-1">Admin Portal</p></div>',
      '  <nav class="flex-1 p-4 overflow-y-auto">',
      '    <div class="sidebar-item flex items-center rounded-lg mb-1"><a href="/custom-admin/" class="sidebar-link flex-1 flex items-center px-4 py-3 rounded-lg sidebar-root-link"><i class="fas fa-tachometer-alt w-6 mr-3"></i>Dashboard</a></div>',
      group('fbr', 'fa-file-invoice', 'FBR Invoices', false,
        sub('/custom-admin/invoices/create', 'fa-file-invoice-dollar', 'Create Invoice', false) +
        sub('/custom-admin/invoices', 'fa-file-invoice', 'All Invoices', false) +
        sub('/custom-admin/sales-reports', 'fa-chart-line', 'Sales Reports', false) +
        sub('/custom-admin/print-document', 'fa-print', 'Print Document', false) +
        sub('/custom-admin/authority-letter-requests', 'fa-file-signature', 'Authority Letter Requests', false) +
        sub('/custom-admin/manage/customers', 'fa-address-book', 'Manage Customers', false)
      ),
      group('credit', 'fa-hand-holding-usd', 'Credit Sales', false,
        sub('/custom-admin/credit-sale-dashboard', 'fa-chart-pie', 'Credit Sale Dashboard', false) +
        sub('/custom-admin/credit-sale-entry', 'fa-plus-circle', 'New Credit Sale', false) +
        sub('/custom-admin/sales', 'fa-shopping-cart', 'Credit Sales List', false) +
        sub('/custom-admin/payments', 'fa-credit-card', 'Payments', false) +
        sub('/custom-admin/customers', 'fa-users', 'Customers', false) +
        sub('/custom-admin/dealers', 'fa-handshake', 'Dealers', false) +
        sub('/custom-admin/old-credit-ledger', 'fa-book-open', 'Old Credit Ledger', false) +
        sub('/custom-admin/finance-credit-ledger', 'fa-wallet', 'Finance Credit Ledger', false) +
        sub('/custom-admin/combined-credit-ledger', 'fa-layer-group', 'Combined Ledger', false) +
        sub('/custom-admin/bank-statement', 'fa-receipt', 'Bank Statement', false) +
        sub('/custom-admin/manage/finance-installments', 'fa-calendar-day', 'Installments', false) +
        sub('/custom-admin/manage/finance-ledger', 'fa-book', 'Ledger Entries', false) +
        sub('/custom-admin/transactions', 'fa-history', 'Transactions', false) +
        sub('/custom-admin/portal-auths', 'fa-user-shield', 'Portal Accounts', false)
      ),
      group('spare', 'fa-wrench', 'Spare Parts', true,
        sub(PATH + '/', 'fa-rupee-sign', 'Enter Amount', true) +
        sub('/custom-admin/spare-ledger-transactions', 'fa-exchange-alt', 'Transactions', false) +
        sub('/custom-admin/spare-ledger-monthly-report', 'fa-calendar-alt', 'Monthly Report', false) +
        sub('/custom-admin/spare-ledger-monthly-summary', 'fa-list-alt', 'Monthly Summary', false)
      ),
      group('bookings', 'fa-calendar-check', 'Bookings & Quotes', false,
        sub('/custom-admin/advance-bookings', 'fa-calendar-check', 'Advance Bookings', false) +
        sub('/custom-admin/quotations', 'fa-file-alt', 'Quotations', false)
      ),
      group('inventory', 'fa-warehouse', 'Inventory', false,
        sub('/custom-admin/inventory', 'fa-motorcycle', 'Motorcycle Stock', false) +
        sub('/custom-admin/prices', 'fa-tags', 'Prices', false) +
        sub('/custom-admin/manage/product-models', 'fa-cogs', 'Product Models', false) +
        sub('/custom-admin/captured-data', 'fa-camera', 'Captured Data', false)
      ),
      group('communication', 'fa-comments', 'Communication', false,
        sub('/custom-admin/sms-bulk', 'fa-paper-plane', 'Bulk SMS', false) +
        sub('/custom-admin/sms-campaigns', 'fa-list', 'SMS Campaigns', false) +
        sub('/custom-admin/whatsapp-campaigns', 'fa-bullhorn', 'WhatsApp Campaigns', false)
      ),
      group('settings', 'fa-cog', 'Settings', false,
        sub('/custom-admin/organization', 'fa-building', 'Organization Configuration', false) +
        sub('/custom-admin/invoices/fbr-config', 'fa-sliders-h', 'FBR Settings', false) +
        sub('/custom-admin/address-shortcodes', 'fa-keyboard', 'Address Shortcodes', false) +
        sub('/custom-admin/sms-config', 'fa-sms', 'SMS Configuration', false) +
        sub('/custom-admin/whatsapp-connection', 'fa-comment-dots', 'WhatsApp Connection', false) +
        sub('/custom-admin/backup', 'fa-database', 'Professional Backup', false)
      ),
      '  </nav>',
      '</aside>',
      '<main class="flex-1" id="spare-entry-main"><div class="p-4 md:p-8" id="spare-entry-standalone-host"></div></main>',
    ].join('');
    shell.querySelectorAll('[data-sp-toggle]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var key = btn.getAttribute('data-sp-toggle');
        var groupEl = shell.querySelector('[data-sp-group="' + key + '"]');
        if (!groupEl) return;
        var panel = groupEl.querySelector('.sidebar-sub-panel');
        var chevron = btn.querySelector('.fa-chevron-down');
        var open = panel.style.display === 'none';
        panel.style.display = open ? '' : 'none';
        groupEl.classList.toggle('sidebar-group-open', open);
        if (chevron) chevron.classList.toggle('rotate-180', open);
      });
    });
    fetch('/api/v1/organization/', { credentials: 'same-origin' })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (data) {
        if (!data) return;
        var brand = shell.querySelector('#spare-entry-brand');
        if (!brand) return;
        var name = String(data.name || document.title || 'Organization');
        document.title = name;
        if (data.logo_data_url) {
          brand.innerHTML = '<img src="' + data.logo_data_url + '" alt="" class="w-8 h-8 mr-3 rounded object-contain bg-white/10" /><span class="truncate"></span>';
          brand.querySelector('span').textContent = name;
        } else {
          brand.innerHTML = '<i class="fas fa-motorcycle mr-3"></i><span class="truncate"></span>';
          brand.querySelector('span').textContent = name;
        }
      })
      .catch(function () {});
    return shell;
  }

  function attachPage(host, data) {
    if (!host) return;
    if (page && page.parentNode) page.parentNode.removeChild(page);
    page = buildPage(data || {});
    page.className = host.id === 'spare-entry-standalone-host' ? '' : 'p-4 md:p-8';
    host.appendChild(page);
  }

  function loadInto(host) {
    if (!host || loading) return;
    if (page && page.parentNode === host) {
      page.style.display = '';
      return;
    }
    loading = true;
    fetch('/api/v1/admin/spare-ledger/entry/', { credentials: 'same-origin' })
      .then(function (res) { return res.json(); })
      .then(function (data) {
        loading = false;
        if (!isEntryPage()) return;
        attachPage(host, data || {});
      })
      .catch(function () {
        loading = false;
        if (!isEntryPage()) return;
        attachPage(host, { balance: 0, recent: [], today: todayIso() });
      });
  }

  function showInVueLayout() {
    var main = document.querySelector('#app main.flex-1') || document.querySelector('#app main');
    if (!main) return false;
    var stand = document.getElementById('spare-entry-shell');
    if (stand) stand.style.display = 'none';
    var app = document.getElementById('app');
    if (app) app.style.display = '';
    var outlet = vueOutlet();
    if (outlet) outlet.style.display = 'none';
    loadInto(main);
    return true;
  }

  function showStandalone() {
    var app = document.getElementById('app');
    if (app) app.style.display = 'none';
    var shell = document.getElementById('spare-entry-shell');
    if (!shell) {
      shell = buildStandaloneShell();
      document.body.appendChild(shell);
    }
    shell.style.display = '';
    loadInto(document.getElementById('spare-entry-standalone-host'));
  }

  function tick() {
    if (!isAdminArea()) {
      hideForm();
      return;
    }
    ensureSpareRoute();
    addMenuLink();
    if (!isEntryPage()) {
      hideForm();
      return;
    }
    rematchIfNeeded();
    if (nativeVueForm()) {
      if (page) page.style.display = 'none';
      return;
    }
    if (showInVueLayout()) return;
    standaloneTries += 1;
    if (standaloneTries >= 12) showStandalone();
  }

  var queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(function () {
      queued = false;
      tick();
    });
  }

  var push = history.pushState;
  history.pushState = function () {
    var result = push.apply(this, arguments);
    schedule();
    return result;
  };
  var replace = history.replaceState;
  history.replaceState = function () {
    var result = replace.apply(this, arguments);
    schedule();
    return result;
  };

  function start() {
    if (!document.body) return;
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    window.addEventListener('popstate', schedule);
    tick();
    var n = 0;
    var iv = setInterval(function () {
      n += 1;
      tick();
      if (n > 40) clearInterval(iv);
    }, 80);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
