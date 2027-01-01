/**
 * Admin: authority letter requests from credit customers + unread badge.
 */
(function () {
  if (window.__adminAuthorityLetterRequests) return;
  window.__adminAuthorityLetterRequests = true;

  var PATH = '/custom-admin/authority-letter-requests';
  var page = null;
  var loading = false;
  var saving = false;
  var routeReady = false;
  var replaced = false;
  var unread = 0;
  var mutating = false;
  var lastBellHtml = null;

  function csrf() {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function isAdminArea() {
    var path = location.pathname.replace(/\/$/, '') || '/';
    return path.indexOf('/custom-admin') === 0 && path !== '/custom-admin/login';
  }

  function isPage() {
    return location.pathname.replace(/\/$/, '') === PATH;
  }

  function getRouter() {
    var el = document.querySelector('#app');
    var app = el && el.__vue_app__;
    return (app && app.config && app.config.globalProperties && app.config.globalProperties.$router) || null;
  }

  function nativeVuePage() {
    return document.querySelector('.authority-letter-requests');
  }

  function vueOutlet() {
    var main = document.querySelector('#app main.flex-1') || document.querySelector('#app main');
    if (!main) return null;
    for (var i = 0; i < main.children.length; i += 1) {
      var el = main.children[i];
      if (el.id === 'authority-letter-requests-page' || el.tagName === 'HEADER') continue;
      return el;
    }
    return null;
  }

  function fetchJson(url, options) {
    var opts = options || {};
    var headers = { Accept: 'application/json' };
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

  function esc(text) {
    return String(text == null ? '' : text)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtDate(d) {
    if (!d) return '—';
    var dt = new Date(d);
    if (isNaN(dt.getTime())) return String(d).slice(0, 10);
    return dt.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function ensureRoute() {
    if (routeReady) return true;
    var router = getRouter();
    if (!router) return false;
    if (router.hasRoute && router.hasRoute('admin-authority-letter-requests')) {
      routeReady = true;
      return true;
    }
    try {
      router.addRoute('admin-layout', {
        path: 'authority-letter-requests',
        name: 'admin-authority-letter-requests',
        component: { name: 'AuthorityLetterRequestsPlaceholder', render: function () { return null; } },
        meta: { area: 'admin', perms: ['view_print_document', 'view_sales'] },
      });
      routeReady = true;
    } catch (err) {
      return false;
    }
    return true;
  }

  function rematchIfNeeded() {
    if (replaced || !isPage()) return;
    var router = getRouter();
    if (!router || !routeReady) return;
    if (document.querySelector('#app aside')) return;
    replaced = true;
    Promise.resolve(router.replace(location.pathname + location.search + location.hash)).catch(function () {
      replaced = false;
    });
  }

  function cloneMenu(list) {
    return (list || []).map(function (item) {
      var copy = {};
      Object.keys(item).forEach(function (key) { copy[key] = item[key]; });
      if (item.children) copy.children = cloneMenu(item.children);
      return copy;
    });
  }

  function isFbrGroup(item) {
    if (!item) return false;
    if (item.openKey === 'fbr') return true;
    return item.type === 'group' && /FBR\s*Invoices/i.test(String(item.label || ''));
  }

  function findFbrGroup(list) {
    for (var i = 0; i < (list || []).length; i += 1) {
      var item = list[i];
      if (isFbrGroup(item)) return item;
      var nested = findFbrGroup(item && item.children);
      if (nested) return nested;
    }
    return null;
  }

  function groupHasItem(group) {
    return ((group && group.children) || []).some(function (child) {
      return child.routeName === 'admin-authority-letter-requests' || child.label === 'Authority Letter Requests';
    });
  }

  function authorityMenuItem() {
    return {
      perm: 'view_print_document',
      perms: ['view_print_document', 'view_sales'],
      label: 'Authority Letter Requests',
      icon: 'fas fa-file-signature',
      routeName: 'admin-authority-letter-requests',
      href: PATH + '/',
    };
  }

  function insertAuthorityChild(group) {
    if (!group) return false;
    if (groupHasItem(group)) return true;
    var kids = (group.children || []).slice();
    var insertAt = kids.length;
    for (var i = 0; i < kids.length; i += 1) {
      if (kids[i].routeName === 'admin-print-document' || kids[i].label === 'Print Document') {
        insertAt = i + 1;
        break;
      }
    }
    kids.splice(insertAt, 0, authorityMenuItem());
    group.children = kids;
    return true;
  }

  function menuListOf(raw) {
    if (!raw) return null;
    if (Array.isArray(raw)) return raw;
    if (Array.isArray(raw.value)) return raw.value;
    return null;
  }

  function assignMenu(raw, next) {
    if (!raw) return false;
    if (Array.isArray(raw)) {
      raw.splice.apply(raw, [0, raw.length].concat(next));
      return true;
    }
    if ('value' in raw) {
      raw.value = next;
      return true;
    }
    return false;
  }

  function holderFromState(state) {
    if (!state) return null;
    var raw = state.mainItems;
    var list = menuListOf(raw);
    if (list && findFbrGroup(list)) return raw;
    return null;
  }

  function walkVueForMenu(inst, depth) {
    if (!inst || depth > 30) return null;
    var found = holderFromState(inst.setupState)
      || holderFromState(inst.devtoolsRawSetupState)
      || holderFromState(inst.ctx)
      || holderFromState(inst.exposed);
    if (found) return found;
    var tree = inst.subTree;
    if (tree && tree.component) {
      found = walkVueForMenu(tree.component, depth + 1);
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
    } else if (children && children.component) {
      found = walkVueForMenu(children.component, depth + 1);
      if (found) return found;
    }
    if (inst.parent) return walkVueForMenu(inst.parent, depth + 1);
    return null;
  }

  function patchVueMenu() {
    var aside = document.querySelector('#app aside');
    var menuRef = null;
    if (aside && aside.__vueParentComponent) menuRef = walkVueForMenu(aside.__vueParentComponent, 0);
    if (!menuRef) {
      var app = document.querySelector('#app');
      var root = app && app.__vue_app__ && app.__vue_app__._instance;
      menuRef = walkVueForMenu(root, 0);
    }
    if (!menuRef) return false;
    var live = menuListOf(menuRef);
    if (!live) return false;
    if (groupHasItem(findFbrGroup(live))) {
      insertAuthorityChild(findFbrGroup(live));
      return true;
    }
    var next = cloneMenu(live);
    if (!insertAuthorityChild(findFbrGroup(next))) return false;
    assignMenu(menuRef, next);
    insertAuthorityChild(findFbrGroup(live));
    return groupHasItem(findFbrGroup(menuListOf(menuRef)));
  }

  function badgeHtml(count) {
    if (!count) return '';
    return '<span data-al-badge class="al-nav-badge">' + count + '</span>';
  }

  function ensureLinkLayout(link) {
    if (!link || link.querySelector('[data-al-label]')) return;
    var icon = link.querySelector('i');
    var label = document.createElement('span');
    label.setAttribute('data-al-label', '1');
    label.className = 'min-w-0 flex-1 leading-snug';
    Array.prototype.slice.call(link.childNodes).forEach(function (node) {
      if (node === icon) return;
      if (node.nodeType === 1 && node.getAttribute && node.getAttribute('data-al-badge') != null) return;
      label.appendChild(node);
    });
    if (icon && icon.nextSibling) link.insertBefore(label, icon.nextSibling);
    else link.appendChild(label);
    link.classList.add('min-w-0');
  }

  function navMenuLink(aside) {
    var root = aside || document;
    return root.querySelector('nav a[href*="authority-letter-requests"], a[data-al-req-link]');
  }

  function addMenuLink() {
    ensureRoute();
    patchVueMenu();
    var aside = document.querySelector('#app aside.sidebar-gradient, #app aside');
    if (!aside) return;
    var existing = navMenuLink(aside);
    if (existing) {
      paintBadgeOnLink(existing);
      return;
    }
    var printLink = aside.querySelector('nav a[href*="print-document"]');
    if (!printLink || !printLink.parentNode) return;
    if (printLink.closest('[data-al-req-item]')) return;
    var item = printLink.closest('.sidebar-item') || printLink.parentNode;
    if (item.parentNode && item.parentNode.querySelector('[data-al-req-item]')) return;
    var wrap = document.createElement('div');
    wrap.className = item.className;
    wrap.setAttribute('data-al-req-item', '1');
    var link = document.createElement('a');
    link.setAttribute('data-al-req-link', '1');
    link.href = PATH + '/';
    link.className = printLink.className.replace(/\bactive\b/g, '').replace(/bg-white\/15/g, '').trim();
    link.innerHTML = '<i class="fas fa-file-signature w-5 mr-2 shrink-0"></i><span data-al-label class="min-w-0 flex-1 leading-snug">Authority Letter Requests</span>' + badgeHtml(unread);
    if (isPage()) link.classList.add('active', 'bg-white/15');
    wrap.appendChild(link);
    if (item.nextSibling) item.parentNode.insertBefore(wrap, item.nextSibling);
    else item.parentNode.appendChild(wrap);
  }

  function paintBadgeOnLink(link) {
    ensureLinkLayout(link);
    var badge = link.querySelector('[data-al-badge]');
    if (!unread) {
      if (badge) badge.remove();
      return;
    }
    if (badge) {
      badge.classList.add('al-nav-badge');
      if (badge.textContent !== String(unread)) badge.textContent = String(unread);
      return;
    }
    link.insertAdjacentHTML('beforeend', badgeHtml(unread));
  }

  function paintBell() {
    var aside = document.querySelector('#app aside');
    if (!aside) return;
    var vueBell = aside.querySelector('[data-al-header-bell]');
    var injected = document.getElementById('al-notify-bell');
    if (vueBell) {
      if (injected) injected.remove();
      return;
    }
    var brand = aside.querySelector('.p-6.border-b, .p-6');
    if (!brand) return;
    var html = '<i class="fas fa-bell"></i>' + (unread
      ? '<span style="position:absolute;top:-6px;right:-8px;background:#ef4444;color:#fff;border-radius:999px;font-size:10px;font-weight:700;min-width:16px;height:16px;display:inline-flex;align-items:center;justify-content:center;padding:0 4px;">' + unread + '</span>'
      : '');
    var bell = injected;
    if (!bell) {
      bell = document.createElement('a');
      bell.id = 'al-notify-bell';
      bell.href = PATH + '/';
      bell.title = 'Authority letter requests';
      if (!brand.style.position) brand.style.position = 'relative';
      brand.appendChild(bell);
    }
    bell.style.cssText = 'position:absolute;right:0.75rem;top:1.55rem;color:#fff;text-decoration:none;';
    var title = brand.querySelector('h1');
    if (title) title.style.paddingRight = '1.75rem';
    if (lastBellHtml === html && bell.innerHTML === html) return;
    lastBellHtml = html;
    bell.innerHTML = html;
  }

  function pollUnread() {
    if (!isAdminArea()) return;
    fetchJson('/api/v1/admin/authority-letter-requests/unread/').then(function (data) {
      unread = Number(data.unread || 0);
      paintBell();
      var link = navMenuLink();
      if (link) paintBadgeOnLink(link);
    }).catch(function () { /* stay quiet if staff lacks permission */ });
  }

  function hidePage() {
    if (page) page.style.display = 'none';
    var outlet = vueOutlet();
    if (outlet) outlet.style.display = '';
  }

  function rowsHtml(rows) {
    if (!rows || !rows.length) {
      return '<tr><td colspan="10" class="py-10 text-center text-gray-500">No authority letter requests yet.</td></tr>';
    }
    return rows.map(function (row, i) {
      var issued = row.status === 'ISSUED';
      var badge = issued
        ? '<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-green-100 text-green-800">Issued</span>'
        : '<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-yellow-100 text-yellow-800">Pending</span>';
      var printHref = '/custom-admin/print-document/?chassis=' + encodeURIComponent(row.chassis_number || '') +
        '&al=' + encodeURIComponent(row.id || '');
      var printBtn = '<a href="' + printHref + '" class="al-print inline-flex items-center px-3 py-2 bg-blue-600 text-white text-sm font-medium rounded-lg" data-i="' + i + '">Print</a>';
      var issueBtn = issued
        ? '<span class="text-sm text-gray-400">Done</span>'
        : '<button type="button" class="al-issue inline-flex items-center px-3 py-2 bg-green-600 text-white text-sm font-medium rounded-lg" data-i="' + i + '">Mark issued</button>';
      var action = '<div class="flex flex-wrap items-center gap-2">' + printBtn + issueBtn + '</div>';
      return '<tr class="border-b border-gray-100 hover:bg-gray-50">' +
        '<td class="py-3 px-4 text-sm text-gray-600">' + esc(fmtDate(row.created_at)) + '</td>' +
        '<td class="py-3 px-4 text-sm">' + esc(row.customer_account_name) + '</td>' +
        '<td class="py-3 px-4"><code class="text-primary-600 bg-primary-50 px-2 py-1 rounded">' + esc(row.chassis_number) + '</code></td>' +
        '<td class="py-3 px-4 text-sm">' + esc(row.engine_number) + '</td>' +
        '<td class="py-3 px-4 text-sm font-semibold">' + esc(row.name) + '</td>' +
        '<td class="py-3 px-4 text-sm">' + esc(row.father_name) + '</td>' +
        '<td class="py-3 px-4 text-sm text-gray-700">' + esc(row.address) + '</td>' +
        '<td class="py-3 px-4 text-sm">' + esc(row.phone || '—') + '</td>' +
        '<td class="py-3 px-4">' + badge + '</td>' +
        '<td class="py-3 px-4">' + action + '</td></tr>';
    }).join('');
  }

  function bindPage(root, state) {
    var rows = state.requests || [];
    var msg = root.querySelector('#al-admin-msg');
    var err = root.querySelector('#al-admin-err');
    var body = root.querySelector('#al-admin-rows');
    body.innerHTML = rowsHtml(rows);
    body.addEventListener('click', function (event) {
      var print = event.target.closest('.al-print');
      if (print) {
        var printRow = rows[Number(print.getAttribute('data-i'))];
        if (printRow) {
          try { sessionStorage.setItem('al_print_request', JSON.stringify(printRow)); } catch (err) { /* ignore */ }
        }
        return;
      }
      var btn = event.target.closest('.al-issue');
      if (!btn || saving) return;
      var row = rows[Number(btn.getAttribute('data-i'))];
      if (!row) return;
      saving = true;
      fetchJson('/api/v1/admin/authority-letter-requests/' + row.id + '/issue/', { method: 'POST', body: '{}' })
        .then(function () { return fetchJson('/api/v1/admin/authority-letter-requests/'); })
        .then(function (data) {
          rows = data.requests || [];
          unread = Number(data.unread || 0);
          body.innerHTML = rowsHtml(rows);
          if (msg) {
            msg.textContent = 'Marked ' + row.chassis_number + ' as issued.';
            msg.style.display = '';
          }
          if (err) err.style.display = 'none';
          paintBell();
        })
        .catch(function (ex) {
          if (err) {
            err.textContent = ex.message || 'Could not update this request.';
            err.style.display = '';
          }
        })
        .then(function () { saving = false; });
    });
  }

  function buildPage(state) {
    var wrap = document.createElement('div');
    wrap.id = 'authority-letter-requests-page';
    wrap.className = 'p-4 md:p-8';
    wrap.innerHTML = [
      '<div class="mb-8">',
      '  <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-signature mr-3"></i>Authority Letter Requests</h1>',
      '  <p class="text-gray-600">Customers on credit can request an authority letter from their portal. New requests show as a notification until you open this page.</p>',
      '</div>',
      '<p id="al-admin-msg" class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg" style="display:none"></p>',
      '<p id="al-admin-err" class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg" style="display:none"></p>',
      '<div class="bg-white rounded-xl p-6 card-shadow"><div class="overflow-x-auto"><table class="w-full"><thead><tr class="border-b border-gray-200">',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Date</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Account</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Engine</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Name</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Father</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Address</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Phone</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Status</th>',
      '  <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Action</th>',
      '</tr></thead><tbody id="al-admin-rows"></tbody></table></div></div>',
    ].join('');
    bindPage(wrap, state);
    return wrap;
  }

  function attachPage(host, data) {
    if (!host) return;
    if (page && page.parentNode) page.parentNode.removeChild(page);
    page = buildPage(data || { requests: [] });
    host.appendChild(page);
  }

  function loadInto(host) {
    if (!host || loading) return;
    if (page && page.parentNode === host) {
      page.style.display = '';
      return;
    }
    loading = true;
    fetchJson('/api/v1/admin/authority-letter-requests/').then(function (data) {
      loading = false;
      unread = Number(data.unread || 0);
      if (!isPage()) return;
      attachPage(host, data);
      paintBell();
    }).catch(function (ex) {
      loading = false;
      if (!isPage()) return;
      attachPage(host, { requests: [] });
      var err = page && page.querySelector('#al-admin-err');
      if (err) {
        err.textContent = ex.message || 'Could not load authority letter requests.';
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
    if (mutating) return;
    mutating = true;
    try {
      if (!isAdminArea()) {
        hidePage();
        return;
      }
      ensureRoute();
      addMenuLink();
      if (!isPage()) {
        hidePage();
        return;
      }
      rematchIfNeeded();
      if (nativeVuePage()) {
        if (page) page.style.display = 'none';
        return;
      }
      var existingPage = document.getElementById('authority-letter-requests-page');
      if (existingPage) {
        page = existingPage;
        existingPage.style.display = '';
        var outlet = vueOutlet();
        if (outlet) outlet.style.display = 'none';
        return;
      }
      showInVueLayout();
    } finally {
      mutating = false;
    }
  }

  var queued = false;
  function schedule() {
    if (queued || mutating) return;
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

  function watchSidebar() {
    var aside = document.querySelector('#app aside');
    if (!aside || aside.getAttribute('data-al-menu-watch') === '1') return;
    aside.setAttribute('data-al-menu-watch', '1');
    new MutationObserver(function () {
      if (mutating) return;
      addMenuLink();
    }).observe(aside, { childList: true, subtree: true });
    aside.addEventListener('click', function (event) {
      var btn = event.target && event.target.closest && event.target.closest('button.sidebar-parent-btn, button.sidebar-link');
      if (!btn) return;
      window.setTimeout(addMenuLink, 0);
      window.setTimeout(addMenuLink, 50);
    });
  }

  function start() {
    if (!document.body) return;
    new MutationObserver(function () {
      if (mutating) return;
      watchSidebar();
      schedule();
    }).observe(document.body, { childList: true, subtree: false });
    window.addEventListener('popstate', schedule);
    watchSidebar();
    tick();
    pollUnread();
    setInterval(pollUnread, 20000);
    var n = 0;
    var iv = setInterval(function () {
      n += 1;
      watchSidebar();
      tick();
      if (n > 60) clearInterval(iv);
    }, 80);
    setInterval(function () {
      if (!isAdminArea()) return;
      watchSidebar();
      addMenuLink();
      if (isPage() && !nativeVuePage() && !document.getElementById('authority-letter-requests-page')) {
        showInVueLayout();
      }
    }, 2000);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
