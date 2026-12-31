/**
 * Customer portal: My Motorcycles page (purchases from this dealer).
 * Injects a sidebar item and page until the Vue route is in the built SPA.
 */
(function () {
  if (window.__customerMotorcyclesPage) return;
  window.__customerMotorcyclesPage = true;

  var HASH = 'motorcycles';
  var PAGE_ID = 'customer-motorcycles-page';
  var NAV_ATTR = 'data-customer-motorcycles-nav';

  function path() {
    return String(location.pathname || '').replace(/\/+$/, '') || '/';
  }

  function isCustomerArea() {
    var p = path();
    if (p.indexOf('/custom-admin') === 0 || p === '/login' || p.indexOf('/login') === 0) return false;
    return !!document.querySelector('.customer-sidebar');
  }

  function vueHasPage() {
    return !!document.querySelector('.customer-sidebar a[href="/motorcycles"]');
  }

  function wantsPage() {
    return location.hash.replace(/^#/, '') === HASH || path() === '/motorcycles';
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtMoney(n) {
    return Number(n || 0).toFixed(2);
  }

  function fmtDate(d) {
    if (!d) return '—';
    var dt = new Date(d);
    if (isNaN(dt.getTime())) return '—';
    return dt.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function typeClass(type) {
    if (type === 'Finance') return 'bg-green-100 text-green-800';
    if (type === 'Credit') return 'bg-yellow-100 text-yellow-800';
    return 'bg-blue-100 text-blue-800';
  }

  function contentBox() {
    return document.querySelector('main .p-4.md\\:p-8') || document.querySelector('main div.p-4');
  }

  function setVueHidden(hide) {
    var box = contentBox();
    if (!box) return;
    Array.prototype.forEach.call(box.children, function (el) {
      if (el.id === PAGE_ID) return;
      if (hide) {
        if (!el.hasAttribute('data-cm-prev-display')) {
          el.setAttribute('data-cm-prev-display', el.style.display || '');
        }
        el.style.display = 'none';
      } else if (el.hasAttribute('data-cm-prev-display')) {
        el.style.display = el.getAttribute('data-cm-prev-display');
        el.removeAttribute('data-cm-prev-display');
      }
    });
  }

  function orgName() {
    var el = document.querySelector('.customer-brand-name');
    var text = el ? String(el.textContent || '').trim() : '';
    return text || 'Ehsan Traders';
  }

  var allBikes = [];
  var filters = { search: '', type: '', model: '', color: '', year: '' };

  function uniqueSorted(values) {
    var seen = {};
    var out = [];
    (values || []).forEach(function (raw) {
      var text = String(raw == null ? '' : raw).trim();
      if (!text) return;
      var key = text.toUpperCase();
      if (seen[key]) return;
      seen[key] = 1;
      out.push(text);
    });
    out.sort(function (a, b) {
      return String(a).localeCompare(String(b), undefined, { numeric: true });
    });
    return out;
  }

  function optionList(values, current, allLabel) {
    var html = '<option value="">' + escapeHtml(allLabel) + '</option>';
    uniqueSorted(values).forEach(function (value) {
      html += '<option value="' + escapeHtml(value) + '"' + (String(current) === String(value) ? ' selected' : '') + '>' + escapeHtml(value) + '</option>';
    });
    return html;
  }

  function matches(bike) {
    var q = String(filters.search || '').trim().toUpperCase();
    if (q) {
      var hay = [
        bike.model, bike.chassis, bike.engine, bike.color, bike.year,
        bike.invoice_number, bike.fbr_invoice_number, bike.purchase_type,
      ].join(' ').toUpperCase();
      if (hay.indexOf(q) === -1) return false;
    }
    if (filters.type && (bike.purchase_type || 'Cash') !== filters.type) return false;
    if (filters.model && String(bike.model || '') !== filters.model) return false;
    if (filters.color && String(bike.color || '').toUpperCase() !== String(filters.color).toUpperCase()) return false;
    if (filters.year && String(bike.year || '') !== String(filters.year)) return false;
    return true;
  }

  function filteredBikes() {
    return allBikes.filter(matches);
  }

  function filtersActive() {
    return !!(String(filters.search || '').trim() || filters.type || filters.model || filters.color || filters.year);
  }

  function readFiltersFromPage() {
    var page = document.getElementById(PAGE_ID);
    if (!page) return;
    var search = page.querySelector('[data-cm-filter="search"]');
    var type = page.querySelector('[data-cm-filter="type"]');
    var model = page.querySelector('[data-cm-filter="model"]');
    var color = page.querySelector('[data-cm-filter="color"]');
    var year = page.querySelector('[data-cm-filter="year"]');
    filters.search = search ? search.value : '';
    filters.type = type ? type.value : '';
    filters.model = model ? model.value : '';
    filters.color = color ? color.value : '';
    filters.year = year ? year.value : '';
  }

  function bikeRow(bike) {
    var type = bike.purchase_type || 'Cash';
    var action = '—';
    if (bike.loan_type && bike.loan_id) {
      action =
        '<a href="/loan/' + encodeURIComponent(bike.loan_type) + '/' + encodeURIComponent(bike.loan_id) + '" class="inline-flex items-center px-4 py-2 bg-gradient-to-r from-primary-500 to-primary-600 text-white text-sm font-medium rounded-lg hover:shadow-lg transition">' +
        '<i class="fas fa-eye mr-2"></i>View</a>';
    }
    var fbr = bike.fbr_invoice_number
      ? '<div class="text-xs text-gray-500 mt-1">FBR ' + escapeHtml(bike.fbr_invoice_number) + '</div>'
      : '';
    return (
      '<tr class="hover:bg-gray-50">' +
      '<td class="py-4 px-6 text-gray-800 font-medium">' + escapeHtml(bike.model || '—') + '</td>' +
      '<td class="py-4 px-6"><code class="text-primary-600 bg-primary-50 px-2 py-1 rounded">' + escapeHtml(bike.chassis || '—') + '</code></td>' +
      '<td class="py-4 px-6 font-mono text-gray-700">' + escapeHtml(bike.engine || '—') + '</td>' +
      '<td class="py-4 px-6 text-gray-800">' + escapeHtml(bike.color || '—') + '</td>' +
      '<td class="py-4 px-6 text-gray-800">' + escapeHtml(bike.year || '—') + '</td>' +
      '<td class="py-4 px-6 text-gray-600">' + escapeHtml(fmtDate(bike.sale_date)) + '</td>' +
      '<td class="py-4 px-6"><span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium ' + typeClass(type) + '">' + escapeHtml(type) + '</span></td>' +
      '<td class="py-4 px-6 text-gray-700"><div>' + escapeHtml(bike.invoice_number || '—') + '</div>' + fbr + '</td>' +
      '<td class="py-4 px-6 text-gray-800">Rs. ' + escapeHtml(fmtMoney(bike.amount)) + '</td>' +
      '<td class="py-4 px-6">' + action + '</td>' +
      '</tr>'
    );
  }

  function filterBarHtml() {
    if (!allBikes.length) return '';
    return (
      '<div class="bg-white rounded-xl p-4 card-shadow mb-6">' +
      '<div class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">' +
      '<input data-cm-filter="search" type="text" value="' + escapeHtml(filters.search) + '" placeholder="Search chassis, engine, model, invoice..." class="md:col-span-2 px-3 py-2 border border-gray-300 rounded-lg">' +
      '<select data-cm-filter="type" class="px-3 py-2 border border-gray-300 rounded-lg">' + optionList(allBikes.map(function (b) { return b.purchase_type || 'Cash'; }), filters.type, 'All types') + '</select>' +
      '<select data-cm-filter="model" class="px-3 py-2 border border-gray-300 rounded-lg">' + optionList(allBikes.map(function (b) { return b.model; }), filters.model, 'All models') + '</select>' +
      '<select data-cm-filter="color" class="px-3 py-2 border border-gray-300 rounded-lg">' + optionList(allBikes.map(function (b) { return b.color; }), filters.color, 'All colors') + '</select>' +
      '<select data-cm-filter="year" class="px-3 py-2 border border-gray-300 rounded-lg">' + optionList(allBikes.map(function (b) { return b.year; }), filters.year, 'All years') + '</select>' +
      '<button type="button" data-cm-clear class="px-3 py-2 border border-gray-300 rounded-lg text-gray-700">Clear filters</button>' +
      '</div></div>'
    );
  }

  function resultsHtml(rows) {
    if (!allBikes.length) {
      return (
        '<div class="bg-white rounded-xl card-shadow"><div class="p-12 text-center">' +
        '<i class="fas fa-motorcycle fa-4x text-gray-300 mb-4"></i>' +
        '<h4 class="text-xl font-semibold text-gray-500 mb-2">No Motorcycles Found</h4>' +
        '<p class="text-gray-400">No credit motorcycles from ' + escapeHtml(orgName()) + ' are on your account yet.</p>' +
        '</div></div>'
      );
    }
    if (!rows.length) {
      return (
        '<div class="bg-white rounded-xl card-shadow"><div class="p-12 text-center">' +
        '<i class="fas fa-filter fa-4x text-gray-300 mb-4"></i>' +
        '<h4 class="text-xl font-semibold text-gray-500 mb-2">No Matching Motorcycles</h4>' +
        '<p class="text-gray-400">Try a different search or clear the filters.</p>' +
        '</div></div>'
      );
    }
    return (
      '<div class="bg-white rounded-xl card-shadow"><div class="overflow-x-auto"><table class="w-full">' +
      '<thead><tr class="bg-gray-50">' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Model</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Chassis No.</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Engine No.</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Color</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Year</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Purchased</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Type</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Invoice</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Amount</th>' +
      '<th class="text-left py-4 px-6 text-sm font-semibold text-gray-600">Action</th>' +
      '</tr></thead><tbody class="divide-y divide-gray-100">' +
      rows.map(bikeRow).join('') +
      '</tbody></table></div></div>'
    );
  }

  function paintResults() {
    var page = document.getElementById(PAGE_ID);
    if (!page) return;
    var rows = filteredBikes();
    var count = page.querySelector('[data-cm-count]');
    var label = page.querySelector('[data-cm-count-label]');
    var sub = page.querySelector('[data-cm-count-sub]');
    var results = page.querySelector('[data-cm-results]');
    if (count) count.textContent = String(rows.length);
    if (label) label.textContent = filtersActive() ? 'Showing' : 'Purchased';
    if (sub) {
      sub.textContent = filtersActive()
        ? (rows.length + ' of ' + allBikes.length + ' motorcycle' + (allBikes.length === 1 ? '' : 's'))
        : '';
      sub.style.display = filtersActive() ? '' : 'none';
    }
    if (results) results.innerHTML = resultsHtml(rows);
  }

  function bindFilterEvents(page) {
    if (page.getAttribute('data-cm-bound') === '1') return;
    page.setAttribute('data-cm-bound', '1');
    page.addEventListener('input', function (ev) {
      var field = ev.target && ev.target.getAttribute && ev.target.getAttribute('data-cm-filter');
      if (!field) return;
      readFiltersFromPage();
      paintResults();
    });
    page.addEventListener('change', function (ev) {
      var field = ev.target && ev.target.getAttribute && ev.target.getAttribute('data-cm-filter');
      if (!field) return;
      readFiltersFromPage();
      paintResults();
    });
    page.addEventListener('click', function (ev) {
      var btn = ev.target && ev.target.closest ? ev.target.closest('[data-cm-clear]') : null;
      if (!btn || !page.contains(btn)) return;
      filters = { search: '', type: '', model: '', color: '', year: '' };
      var search = page.querySelector('[data-cm-filter="search"]');
      if (search) search.value = '';
      ['type', 'model', 'color', 'year'].forEach(function (key) {
        var el = page.querySelector('[data-cm-filter="' + key + '"]');
        if (el) el.value = '';
      });
      paintResults();
    });
  }

  function renderPage(state) {
    var box = contentBox();
    if (!box) return;
    var page = document.getElementById(PAGE_ID);
    if (!page) {
      page = document.createElement('div');
      page.id = PAGE_ID;
      box.appendChild(page);
    }
    var body = '';
    if (state.loading) {
      body = '<p class="text-gray-500">Loading your motorcycles…</p>';
    } else if (state.error) {
      body = '<p class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">' + escapeHtml(state.error) + '</p>';
    } else {
      var rows = filteredBikes();
      body =
        '<div class="grid grid-cols-1 md:grid-cols-3 gap-6 mb-2">' +
        '<div class="bg-white rounded-xl p-6 card-shadow">' +
        '<div class="flex items-center justify-between"><div>' +
        '<p class="text-sm text-gray-500 mb-1" data-cm-count-label>' + (filtersActive() ? 'Showing' : 'Purchased') + '</p>' +
        '<h3 class="text-3xl font-bold text-gray-800" data-cm-count>' + rows.length + '</h3>' +
        '</div><div class="w-14 h-14 rounded-xl bg-gradient-to-br from-primary-500 to-primary-600 flex items-center justify-center">' +
        '<i class="fas fa-motorcycle text-white text-2xl"></i></div></div></div></div>' +
        '<p class="text-sm text-gray-500 mb-6" data-cm-count-sub' + (filtersActive() ? '' : ' style="display:none"') + '>' +
        (filtersActive() ? (rows.length + ' of ' + allBikes.length + ' motorcycle' + (allBikes.length === 1 ? '' : 's')) : '') +
        '</p>' +
        filterBarHtml() +
        '<div data-cm-results>' + resultsHtml(rows) + '</div>';
    }
    page.innerHTML =
      '<div class="mb-8">' +
      '<h1 class="text-3xl font-bold text-gray-800 mb-2">' +
      '<i class="fas fa-motorcycle mr-3 text-primary-600"></i>My Motorcycles</h1>' +
      '<p class="text-gray-600">Motorcycles you received on credit from ' + escapeHtml(orgName()) + '</p>' +
      '</div>' + body;
    bindFilterEvents(page);
  }

  var loadToken = 0;
  function loadAndShow() {
    var token = (loadToken += 1);
    setVueHidden(true);
    allBikes = [];
    filters = { search: '', type: '', model: '', color: '', year: '' };
    renderPage({ loading: true, error: '' });
    fetch('/api/v1/customer/motorcycles/', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (res) {
        if (!res.ok) throw new Error('Could not load your motorcycles.');
        return res.json();
      })
      .then(function (data) {
        if (token !== loadToken || !wantsPage()) return;
        allBikes = data.motorcycles || [];
        renderPage({ loading: false, error: '' });
        setVueHidden(true);
      })
      .catch(function (err) {
        if (token !== loadToken || !wantsPage()) return;
        allBikes = [];
        renderPage({ loading: false, error: (err && err.message) || 'Could not load your motorcycles.' });
        setVueHidden(true);
      });
  }

  function hidePage() {
    loadToken += 1;
    var page = document.getElementById(PAGE_ID);
    if (page && page.parentNode) page.parentNode.removeChild(page);
    setVueHidden(false);
  }

  function markNav(on) {
    var link = document.querySelector('[' + NAV_ATTR + '] .customer-nav-link, a[' + NAV_ATTR + ']');
    document.querySelectorAll('.customer-sidebar .customer-nav-link').forEach(function (el) {
      if (on && (el === link || (link && el.contains(link)))) return;
      if (on) el.classList.remove('active');
    });
    if (link) {
      if (on) link.classList.add('active');
      else link.classList.remove('active');
    }
  }

  function openPage(ev) {
    if (ev) ev.preventDefault();
    if (path() === '/motorcycles') {
      location.hash = HASH;
    } else if (location.hash.replace(/^#/, '') !== HASH) {
      location.hash = HASH;
    }
    markNav(true);
    loadAndShow();
  }

  function sync() {
    if (!isCustomerArea() || vueHasPage()) {
      hidePage();
      return;
    }
    if (path() === '/motorcycles' && location.hash.replace(/^#/, '') !== HASH) {
      history.replaceState(null, '', '/dashboard#' + HASH);
    }
    ensureNav();
    if (wantsPage()) {
      markNav(true);
      if (!document.getElementById(PAGE_ID)) loadAndShow();
      else setVueHidden(true);
    } else {
      markNav(false);
      hidePage();
    }
  }

  function ensureNav() {
    var nav = document.querySelector('.customer-sidebar nav');
    if (!nav || vueHasPage() || nav.querySelector('[' + NAV_ATTR + ']')) return;
    var rows = nav.querySelectorAll('.customer-nav-row');
    var after = rows[0] || null;
    var row = document.createElement('div');
    row.className = 'customer-nav-row';
    row.setAttribute(NAV_ATTR, '1');
    var collapsed = !!document.querySelector('.customer-sidebar.md\\:w-\\[4\\.75rem\\], .customer-sidebar[class*="w-[4.75rem]"]');
    var drag = after && after.querySelector('.customer-drag');
    row.innerHTML =
      (drag ? '<span class="customer-drag" title="Drag to reorder"><i class="fas fa-grip-vertical"></i></span>' : '') +
      '<a href="#motorcycles" class="customer-nav-link' + (collapsed ? ' is-collapsed' : '') + '" title="My Motorcycles">' +
      '<span class="customer-nav-icon"><i class="fas fa-motorcycle"></i></span>' +
      (collapsed ? '' : '<span>My Motorcycles</span>') +
      '</a>';
    var link = row.querySelector('a');
    link.addEventListener('click', openPage);
    if (after && after.parentNode) after.parentNode.insertBefore(row, after.nextSibling);
    else nav.appendChild(row);
  }

  window.addEventListener('hashchange', sync);
  window.addEventListener('popstate', sync);
  window.addEventListener('customer-overlay-sync', sync);
  if (!history.pushState.__customerOverlaySync) {
    var push = history.pushState;
    history.pushState = function () {
      var result = push.apply(this, arguments);
      window.dispatchEvent(new Event('customer-overlay-sync'));
      return result;
    };
    history.pushState.__customerOverlaySync = true;
    var replace = history.replaceState;
    history.replaceState = function () {
      var result = replace.apply(this, arguments);
      window.dispatchEvent(new Event('customer-overlay-sync'));
      return result;
    };
  }
  document.addEventListener('click', function (ev) {
    var a = ev.target && ev.target.closest ? ev.target.closest('.customer-sidebar .customer-nav-link') : null;
    if (!a) return;
    if (a.getAttribute('href') === '#motorcycles' || a.closest('[' + NAV_ATTR + ']')) return;
    if (location.hash.replace(/^#/, '') === HASH) {
      history.replaceState(null, '', path() + location.search);
    }
    hidePage();
    markNav(false);
  }, true);

  setInterval(function () {
    if (!isCustomerArea()) return;
    if (vueHasPage()) {
      hidePage();
      return;
    }
    ensureNav();
    if (wantsPage()) {
      markNav(true);
      if (!document.getElementById(PAGE_ID) && contentBox()) loadAndShow();
    } else {
      hidePage();
      markNav(false);
    }
  }, 500);

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', sync);
  } else {
    window.setTimeout(sync, 80);
  }
})();
