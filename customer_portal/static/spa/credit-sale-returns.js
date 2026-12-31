/**
 * Credit Sales → Credit Sale Returns.
 * Live app.js has no returns child route, so register it on the running
 * Vue router and draw the return desk in main.
 */
(function () {
  var PATH = '/custom-admin/credit-sale-returns';
  var page = null;
  var loading = false;
  var saving = false;
  var routeReady = false;
  var replaced = false;
  var searchTimer = null;
  var lastQuery = '';

  function csrf() {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function money(n) {
    return 'Rs. ' + Number(n || 0).toFixed(2);
  }

  function fmtDate(d) {
    if (!d) return '—';
    var dt = new Date(d);
    if (isNaN(dt.getTime())) return String(d).slice(0, 10);
    return dt.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function esc(text) {
    return String(text == null ? '' : text)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function isReturnsPage() {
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

  function nativeVuePage() {
    return document.querySelector('.credit-sale-returns');
  }

  function vueOutlet() {
    var main = document.querySelector('#app main.flex-1') || document.querySelector('#app main');
    if (!main) return null;
    for (var i = 0; i < main.children.length; i += 1) {
      var el = main.children[i];
      if (el.id === 'credit-sale-returns-page' || el.tagName === 'HEADER') continue;
      return el;
    }
    return null;
  }

  function ensureRoute() {
    if (routeReady) return true;
    var router = getRouter();
    if (!router) return false;
    if (router.hasRoute && router.hasRoute('admin-credit-sale-returns')) {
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
        name: 'admin-layout-credit-sale-returns',
        component: parent.component,
        meta: parent.meta || { area: 'admin', requiresAuth: true },
        children: [{
          path: 'credit-sale-returns',
          name: 'admin-credit-sale-returns',
          component: {
            name: 'CreditSaleReturnsPlaceholder',
            render: function () { return null; },
          },
          meta: { area: 'admin', perms: ['manage_finance_sales', 'view_sales'] },
        }],
      });
      routeReady = true;
    } catch (err) {
      return false;
    }
    return true;
  }

  function rematchIfNeeded() {
    if (replaced || !isReturnsPage()) return;
    var router = getRouter();
    if (!router || !routeReady) return;
    if (document.querySelector('#app aside')) return;
    replaced = true;
    var dest = location.pathname + location.search + location.hash;
    Promise.resolve(router.replace(dest)).catch(function () {
      replaced = false;
    });
  }

  function returnsMenuItem() {
    return {
      perms: ['manage_finance_sales', 'view_sales'],
      label: 'Credit Sale Returns',
      icon: 'fas fa-undo',
      routeName: 'admin-credit-sale-returns',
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

  function findCreditGroup(list) {
    for (var i = 0; i < (list || []).length; i += 1) {
      var item = list[i];
      if (item && item.openKey === 'credit') return item;
      var nested = findCreditGroup(item && item.children);
      if (nested) return nested;
    }
    return null;
  }

  function groupHasReturns(group) {
    return ((group && group.children) || []).some(function (child) {
      return child.routeName === 'admin-credit-sale-returns' || child.label === 'Credit Sale Returns';
    });
  }

  function walkVueForMenu(inst, depth) {
    if (!inst || depth > 25) return null;
    var state = inst.setupState;
    if (state && state.mainItems && Array.isArray(state.mainItems.value)) {
      if (findCreditGroup(state.mainItems.value)) return state.mainItems;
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
    if (groupHasReturns(findCreditGroup(menuRef.value))) return true;
    var next = cloneMenu(menuRef.value);
    var group = findCreditGroup(next);
    if (!group) return false;
    var kids = group.children || [];
    var insertAt = 0;
    for (var i = 0; i < kids.length; i += 1) {
      if (kids[i].routeName === 'admin-credit-sale-entry' || kids[i].label === 'New Credit Sale') {
        insertAt = i + 1;
        break;
      }
    }
    kids = kids.slice();
    kids.splice(insertAt, 0, returnsMenuItem());
    group.children = kids;
    menuRef.value = next;
    return true;
  }

  function addMenuLink() {
    patchVueMenu();
    var aside = document.querySelector('#app aside.sidebar-gradient, #app aside');
    if (!aside) return;
    if (aside.querySelector('a[href*="credit-sale-returns"]')) return;
    var entry = aside.querySelector('a[href*="credit-sale-entry"]');
    if (!entry || !entry.parentNode) return;
    var item = entry.closest('.sidebar-item') || entry.parentNode;
    var wrap = document.createElement('div');
    wrap.className = item.className;
    wrap.setAttribute('data-credit-return-item', '1');
    var link = document.createElement('a');
    link.setAttribute('data-credit-return-link', '1');
    link.href = PATH + '/';
    link.className = entry.className.replace(/\bactive\b/g, '').replace(/bg-white\/15/g, '').trim();
    link.innerHTML = '<i class="fas fa-undo w-5 mr-2"></i>Credit Sale Returns';
    if (isReturnsPage()) link.classList.add('active', 'bg-white/15');
    wrap.appendChild(link);
    if (item.nextSibling) item.parentNode.insertBefore(wrap, item.nextSibling);
    else item.parentNode.appendChild(wrap);
  }

  function hidePage() {
    if (page) page.style.display = 'none';
    var outlet = vueOutlet();
    if (outlet) outlet.style.display = '';
  }

  function fetchJson(url, options) {
    var opts = options || {};
    var headers = { 'Accept': 'application/json' };
    if (opts.body) headers['Content-Type'] = 'application/json';
    if (opts.method && opts.method !== 'GET') headers['X-CSRFToken'] = csrf();
    return fetch(url, {
      method: opts.method || 'GET',
      credentials: 'same-origin',
      headers: headers,
      body: opts.body || undefined,
    }).then(function (res) {
      return res.json().then(function (data) {
        if (!res.ok) throw new Error(data.detail || 'Request failed.');
        return data;
      });
    });
  }

  function loadAll(query) {
    var q = (query == null ? lastQuery : query);
    lastQuery = q;
    var openUrl = '/api/v1/admin/credit-returns/open/' + (q ? ('?q=' + encodeURIComponent(q)) : '');
    return Promise.all([
      fetchJson(openUrl),
      fetchJson('/api/v1/admin/credit-returns/'),
    ]).then(function (pair) {
      return {
        sales: (pair[0] && pair[0].sales) || [],
        returns: (pair[1] && pair[1].returns) || [],
      };
    });
  }

  function kindBadge(sale) {
    var finance = sale.kind === 'finance';
    var cls = finance ? 'bg-green-100 text-green-800' : 'bg-yellow-100 text-yellow-800';
    return '<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium ' + cls + '">' + esc(sale.kind_label || sale.kind) + '</span>';
  }

  function statusBadge(status) {
    var raw = String(status || '').toUpperCase();
    var cls = raw === 'CLOSED' ? 'bg-gray-100 text-gray-700' : (raw === 'OVERDUE' ? 'bg-red-100 text-red-700' : 'bg-blue-100 text-blue-800');
    return '<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium ' + cls + '">' + esc(status || '—') + '</span>';
  }

  function paintSales(body, sales) {
    if (!body) return;
    if (!sales || !sales.length) {
      body.innerHTML = '<tr><td colspan="10" class="py-10 text-center text-gray-500">No credit motorcycles waiting to be returned.</td></tr>';
      return;
    }
    body.innerHTML = sales.map(function (sale, i) {
      return [
        '<tr class="border-b border-gray-100 hover:bg-gray-50">',
        '  <td class="py-3 px-4">' + kindBadge(sale) + '</td>',
        '  <td class="py-3 px-4 text-sm font-semibold text-gray-800">' + esc(sale.sale_label) + '</td>',
        '  <td class="py-3 px-4 text-sm text-gray-800">' + esc(sale.customer_name) + '</td>',
        '  <td class="py-3 px-4"><code class="text-primary-600 bg-primary-50 px-2 py-1 rounded">' + esc(sale.chassis_number) + '</code></td>',
        '  <td class="py-3 px-4 text-sm text-gray-700">' + esc(sale.model || '—') + '</td>',
        '  <td class="py-3 px-4 text-sm text-gray-800">' + money(sale.credit_price) + '</td>',
        '  <td class="py-3 px-4 text-sm text-green-600">' + money(sale.amount_paid) + '</td>',
        '  <td class="py-3 px-4 text-sm font-bold text-red-600">' + money(sale.remaining) + '</td>',
        '  <td class="py-3 px-4">' + statusBadge(sale.status) + '</td>',
        '  <td class="py-3 px-4"><button type="button" class="csr-return inline-flex items-center px-3 py-2 bg-red-600 text-white text-sm font-medium rounded-lg hover:bg-red-700 disabled:opacity-50" data-i="' + i + '"><i class="fas fa-undo mr-2"></i>Return</button></td>',
        '</tr>',
      ].join('');
    }).join('');
  }

  function paintHistory(body, rows) {
    if (!body) return;
    if (!rows || !rows.length) {
      body.innerHTML = '<tr><td colspan="8" class="py-10 text-center text-gray-500">No returns recorded yet.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(function (row) {
      return [
        '<tr class="border-b border-gray-100">',
        '  <td class="py-3 px-4 text-sm text-gray-600">' + esc(fmtDate(row.return_date)) + '</td>',
        '  <td class="py-3 px-4 text-sm">' + esc(row.kind_label) + '</td>',
        '  <td class="py-3 px-4 text-sm font-semibold">' + esc(row.sale_label) + '</td>',
        '  <td class="py-3 px-4 text-sm">' + esc(row.customer_name) + '</td>',
        '  <td class="py-3 px-4"><code class="bg-gray-100 px-2 py-1 rounded">' + esc(row.chassis_number) + '</code></td>',
        '  <td class="py-3 px-4 text-sm">' + money(row.credit_price) + '</td>',
        '  <td class="py-3 px-4 text-sm text-green-600">' + money(row.amount_paid) + '</td>',
        '  <td class="py-3 px-4 text-sm text-gray-600">' + esc(row.reason || '—') + '</td>',
        '</tr>',
      ].join('');
    }).join('');
  }

  function bindPage(root, state) {
    var search = root.querySelector('#csr-search');
    var msg = root.querySelector('#csr-msg');
    var err = root.querySelector('#csr-err');
    var salesBody = root.querySelector('#csr-sales');
    var histBody = root.querySelector('#csr-history');
    var sales = state.sales || [];
    var returns = state.returns || [];

    function showMsg(text) {
      msg.textContent = text;
      msg.style.display = text ? '' : 'none';
    }
    function showErr(text) {
      err.textContent = text;
      err.style.display = text ? '' : 'none';
    }

    paintSales(salesBody, sales);
    paintHistory(histBody, returns);

    search.addEventListener('input', function () {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(function () {
        loadAll(search.value.trim()).then(function (data) {
          sales = data.sales;
          returns = data.returns;
          paintSales(salesBody, sales);
          paintHistory(histBody, returns);
        }).catch(function (ex) {
          showErr(ex.message || 'Could not search credit sales.');
        });
      }, 250);
    });

    salesBody.addEventListener('click', function (event) {
      var btn = event.target.closest('.csr-return');
      if (!btn || saving) return;
      var sale = sales[Number(btn.getAttribute('data-i'))];
      if (!sale) return;
      var reason = window.prompt(
        'Return ' + sale.chassis_number + ' for ' + sale.customer_name + '?\nOptional reason:',
        ''
      );
      if (reason === null) return;
      saving = true;
      btn.disabled = true;
      showErr('');
      showMsg('');
      fetchJson('/api/v1/admin/credit-returns/', {
        method: 'POST',
        body: JSON.stringify({
          kind: sale.kind,
          sale_id: sale.sale_id,
          chassis_number: sale.chassis_number,
          reason: reason,
        }),
      }).then(function (data) {
        showMsg(data.message || ('Returned ' + sale.chassis_number + '.'));
        return loadAll(search.value.trim());
      }).then(function (data) {
        sales = data.sales;
        returns = data.returns;
        paintSales(salesBody, sales);
        paintHistory(histBody, returns);
      }).catch(function (ex) {
        showErr(ex.message || 'Could not return this credit sale.');
      }).then(function () {
        saving = false;
      });
    });
  }

  function pageHtml() {
    return [
      '<div class="mb-8">',
      '  <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-undo mr-3"></i>Credit Sale Returns</h1>',
      '  <p class="text-gray-600">Return a motorcycle from an old running or finance credit sale. The ledger is reversed and the chassis can be sold again.</p>',
      '</div>',
      '<p id="csr-msg" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg" style="display:none"></p>',
      '<p id="csr-err" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg" style="display:none"></p>',
      '<div class="bg-white rounded-xl p-4 card-shadow mb-6">',
      '  <input id="csr-search" type="text" placeholder="Search chassis, customer, model or sale ID..." class="w-full sm:w-[32rem] px-4 py-3 border border-gray-300 rounded-lg" />',
      '</div>',
      '<div class="bg-white rounded-xl p-6 card-shadow mb-8">',
      '  <h2 class="text-lg font-semibold text-gray-800 mb-4">Open for return</h2>',
      '  <div class="overflow-x-auto"><table class="w-full"><thead><tr class="border-b border-gray-200">',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Type</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Sale</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Customer</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Model</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Credit</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Paid</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Remaining</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Status</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Action</th>',
      '  </tr></thead><tbody id="csr-sales"></tbody></table></div>',
      '</div>',
      '<div class="bg-white rounded-xl p-6 card-shadow">',
      '  <h2 class="text-lg font-semibold text-gray-800 mb-4">Return history</h2>',
      '  <div class="overflow-x-auto"><table class="w-full"><thead><tr class="border-b border-gray-200">',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Date</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Type</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Sale</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Customer</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Credit reversed</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Paid at return</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Reason</th>',
      '  </tr></thead><tbody id="csr-history"></tbody></table></div>',
      '</div>',
    ].join('');
  }

  function buildPage(state) {
    var wrap = document.createElement('div');
    wrap.id = 'credit-sale-returns-page';
    wrap.className = 'p-4 md:p-8';
    wrap.innerHTML = pageHtml();
    bindPage(wrap, state);
    return wrap;
  }

  function attachPage(host, data) {
    if (!host) return;
    if (page && page.parentNode) page.parentNode.removeChild(page);
    page = buildPage(data || { sales: [], returns: [] });
    host.appendChild(page);
  }

  function loadInto(host) {
    if (!host || loading) return;
    if (page && page.parentNode === host) {
      page.style.display = '';
      return;
    }
    loading = true;
    loadAll('').then(function (data) {
      loading = false;
      if (!isReturnsPage()) return;
      attachPage(host, data);
    }).catch(function (ex) {
      loading = false;
      if (!isReturnsPage()) return;
      attachPage(host, { sales: [], returns: [] });
      var err = page && page.querySelector('#csr-err');
      if (err) {
        err.textContent = ex.message || 'Could not load credit sale returns.';
        err.style.display = '';
      }
    });
  }

  function showInVueLayout() {
    var main = document.querySelector('#app main.flex-1') || document.querySelector('#app main');
    if (!main) return false;
    var outlet = vueOutlet();
    if (outlet) outlet.style.display = 'none';
    loadInto(main);
    return true;
  }

  function tick() {
    if (!isAdminArea()) {
      hidePage();
      return;
    }
    ensureRoute();
    addMenuLink();
    if (!isReturnsPage()) {
      hidePage();
      return;
    }
    rematchIfNeeded();
    if (nativeVuePage()) {
      if (page) page.style.display = 'none';
      return;
    }
    showInVueLayout();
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
