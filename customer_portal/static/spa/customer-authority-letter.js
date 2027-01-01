/**
 * Customer portal: request an authority letter for a credit motorcycle.
 */
(function () {
  if (window.__customerAuthorityLetterPage) return;
  window.__customerAuthorityLetterPage = true;

  var HASH = 'authority-letter';
  var PAGE_ID = 'customer-authority-letter-page';
  var NAV_ATTR = 'data-customer-authority-letter-nav';
  var dataCache = null;
  var saving = false;

  function path() {
    return String(location.pathname || '').replace(/\/+$/, '') || '/';
  }

  function isCustomerArea() {
    var p = path();
    if (p.indexOf('/custom-admin') === 0 || p === '/login' || p.indexOf('/login') === 0) return false;
    return !!document.querySelector('.customer-sidebar');
  }

  function vueHasPage() {
    return !!document.querySelector('.customer-sidebar a[href="/authority-letter"]');
  }

  function wantsPage() {
    return location.hash.replace(/^#/, '') === HASH || path() === '/authority-letter';
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtDate(d) {
    if (!d) return '—';
    var dt = new Date(d);
    if (isNaN(dt.getTime())) return '—';
    return dt.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  }

  function csrf() {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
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
        if (!el.hasAttribute('data-al-prev-display')) {
          el.setAttribute('data-al-prev-display', el.style.display || '');
        }
        el.style.display = 'none';
      } else if (el.hasAttribute('data-al-prev-display')) {
        el.style.display = el.getAttribute('data-al-prev-display');
        el.removeAttribute('data-al-prev-display');
      }
    });
  }

  function hidePage() {
    closeModal();
    var page = document.getElementById(PAGE_ID);
    if (page) page.style.display = 'none';
    setVueHidden(false);
  }

  function chassisKey(value) {
    return String(value || '').trim().toUpperCase();
  }

  function requestedSet(list) {
    var set = {};
    (list || []).forEach(function (chassis) {
      var key = chassisKey(chassis);
      if (key) set[key] = true;
    });
    return set;
  }

  function bikeOptions(bikes, selected, requested) {
    var taken = requestedSet(requested);
    return ['<option value="">Select chassis</option>'].concat((bikes || []).map(function (bike) {
      var ch = bike.chassis || '';
      var already = !!taken[chassisKey(ch)];
      var label = ch + (bike.model ? (' · ' + bike.model) : '') + (already ? ' · already requested' : '');
      return '<option value="' + escapeHtml(ch) + '"' + (ch === selected ? ' selected' : '') + (already ? ' disabled' : '') + '>' + escapeHtml(label) + '</option>';
    })).join('');
  }

  function statusBadge(row) {
    var issued = row && row.status === 'ISSUED';
    return issued
      ? '<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-green-100 text-green-800">Issued</span>'
      : '<span class="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-yellow-100 text-yellow-800">Pending</span>';
  }

  function requestRows(rows) {
    if (!rows || !rows.length) {
      return '<tr><td colspan="5" class="py-10 text-center text-gray-500">No authority letter requests yet.</td></tr>';
    }
    return rows.map(function (row, i) {
      return '<tr class="border-b border-gray-100 hover:bg-blue-50 cursor-pointer" data-al-row="' + i + '">' +
        '<td class="py-3 px-4 text-sm text-gray-600">' + escapeHtml(fmtDate(row.created_at)) + '</td>' +
        '<td class="py-3 px-4"><code class="bg-gray-100 px-2 py-1 rounded">' + escapeHtml(row.chassis_number) + '</code></td>' +
        '<td class="py-3 px-4 text-sm">' + escapeHtml(row.engine_number) + '</td>' +
        '<td class="py-3 px-4 text-sm">' + escapeHtml(row.name) + '</td>' +
        '<td class="py-3 px-4">' + statusBadge(row) + '</td></tr>';
    }).join('');
  }

  function ensureModalStyle() {
    if (document.getElementById('al-request-modal-style')) return;
    var style = document.createElement('style');
    style.id = 'al-request-modal-style';
    style.textContent = [
      '#al-request-modal{position:fixed;inset:0;z-index:10050;display:flex;align-items:center;justify-content:center;padding:1.25rem;background:rgba(15,23,42,.52);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}',
      '.al-detail-card{width:min(32rem,100%);max-height:90vh;overflow:auto;flex:0 0 auto;margin:0 auto;background:#fff;border-radius:18px;box-shadow:0 28px 60px -18px rgba(15,23,42,.5),0 0 0 1px rgba(15,23,42,.06)}',
      '.al-detail-head{display:flex;align-items:center;gap:.85rem;padding:1.1rem 1.25rem;background:linear-gradient(135deg,#1e3a8a 0%,#1d4ed8 100%);color:#fff}',
      '.al-detail-icon{width:2.55rem;height:2.55rem;flex-shrink:0;display:flex;align-items:center;justify-content:center;border-radius:12px;background:rgba(255,255,255,.16);font-size:1.05rem}',
      '.al-detail-titles{min-width:0;flex:1}',
      '.al-detail-titles h3{margin:0;font-size:1.08rem;font-weight:800;letter-spacing:.01em}',
      '.al-detail-titles p{margin:.18rem 0 0;font-size:.8rem;color:rgba(255,255,255,.82)}',
      '.al-detail-badge{flex-shrink:0;padding:.28rem .7rem;border-radius:999px;font-size:.68rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase}',
      '.al-detail-badge.is-pending{background:#fef3c7;color:#92400e}',
      '.al-detail-badge.is-issued{background:#dcfce7;color:#166534}',
      '.al-detail-x{width:2rem;height:2rem;flex-shrink:0;border:0;border-radius:8px;background:rgba(255,255,255,.14);color:#fff;cursor:pointer;font-size:.95rem}',
      '.al-detail-x:hover{background:rgba(255,255,255,.24)}',
      '.al-detail-body{padding:1.15rem 1.25rem .35rem}',
      '.al-detail-section{margin:0 0 .55rem;font-size:.7rem;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:#1d4ed8}',
      '.al-detail-grid{display:grid;grid-template-columns:1fr 1fr;gap:.65rem;margin:0 0 1.1rem}',
      '.al-detail-field{padding:.75rem .85rem;background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px}',
      '.al-detail-field.wide{grid-column:1/-1}',
      '.al-detail-field span{display:block;font-size:.68rem;font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:#64748b}',
      '.al-detail-field strong{display:block;margin-top:.28rem;font-size:.95rem;font-weight:700;color:#0f172a;word-break:break-word;line-height:1.35}',
      '.al-detail-field strong.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.03em;color:#1e3a8a}',
      '.al-detail-foot{display:flex;justify-content:flex-end;padding:.85rem 1.25rem 1.15rem}',
      '.al-detail-close{padding:.62rem 1.2rem;border:0;border-radius:10px;font-size:.9rem;font-weight:700;color:#fff;background:linear-gradient(135deg,#2563eb,#1d4ed8);cursor:pointer;box-shadow:0 8px 16px -8px rgba(29,78,216,.7)}',
      '.al-detail-close:hover{filter:brightness(1.05)}',
      '@media (max-width:520px){.al-detail-grid{grid-template-columns:1fr}.al-detail-head{flex-wrap:wrap}}',
    ].join('');
    document.head.appendChild(style);
  }

  function detailField(label, value, opts) {
    var extra = opts && opts.wide ? ' wide' : '';
    var mono = opts && opts.mono ? ' class="mono"' : '';
    return '<div class="al-detail-field' + extra + '"><span>' + escapeHtml(label) + '</span><strong' + mono + '>' + escapeHtml(value || '—') + '</strong></div>';
  }

  function closeModal() {
    var modal = document.getElementById('al-request-modal');
    if (modal && modal.parentNode) modal.parentNode.removeChild(modal);
    document.removeEventListener('keydown', onModalKey);
  }

  function onModalKey(event) {
    if (event.key === 'Escape') closeModal();
  }

  function openModal(row) {
    if (!row) return;
    closeModal();
    ensureModalStyle();
    var issued = row.status === 'ISSUED';
    var wrap = document.createElement('div');
    wrap.id = 'al-request-modal';
    wrap.innerHTML = [
      '<div class="al-detail-card" role="dialog" aria-modal="true" aria-labelledby="al-detail-title">',
      '  <header class="al-detail-head">',
      '    <div class="al-detail-icon"><i class="fas fa-file-signature"></i></div>',
      '    <div class="al-detail-titles"><h3 id="al-detail-title">Request details</h3><p>Sent ' + escapeHtml(fmtDate(row.created_at)) + '</p></div>',
      '    <span class="al-detail-badge ' + (issued ? 'is-issued' : 'is-pending') + '">' + (issued ? 'Issued' : 'Pending') + '</span>',
      '    <button type="button" data-al-close class="al-detail-x" aria-label="Close"><i class="fas fa-times"></i></button>',
      '  </header>',
      '  <div class="al-detail-body">',
      '    <p class="al-detail-section">Motorcycle</p>',
      '    <div class="al-detail-grid">',
      detailField('Chassis number', row.chassis_number, { mono: true }),
      detailField('Engine number', row.engine_number, { mono: true }),
      '    </div>',
      '    <p class="al-detail-section">Applicant</p>',
      '    <div class="al-detail-grid">',
      detailField('Name', row.name),
      detailField('Father name', row.father_name),
      detailField('Address', row.address, { wide: true }),
      detailField('Phone', row.phone),
      issued && row.issued_at ? detailField('Issued on', fmtDate(row.issued_at)) : '',
      '    </div>',
      '  </div>',
      '  <footer class="al-detail-foot"><button type="button" data-al-close class="al-detail-close">Close</button></footer>',
      '</div>',
    ].join('');
    wrap.addEventListener('click', function (event) {
      if (event.target === wrap || event.target.closest('[data-al-close]')) closeModal();
    });
    document.addEventListener('keydown', onModalKey);
    document.body.appendChild(wrap);
  }

  function toUppercasePreserving(raw) {
    return Array.from(String(raw || '')).map(function (ch) {
      return /[A-Za-z]/.test(ch) ? ch.toUpperCase() : ch;
    }).join('');
  }

  function formatNameValue(raw) {
    return toUppercasePreserving(String(raw || '').replace(/[^A-Za-z ]/g, ''));
  }

  function formatAddressValue(raw) {
    return toUppercasePreserving(raw);
  }

  function formatPhoneValue(raw) {
    return String(raw || '').replace(/\D/g, '').slice(0, 11);
  }

  function letterCount(text) {
    return Array.from(String(text || '')).filter(function (ch) { return /[A-Za-z]/.test(ch); }).length;
  }

  function applicantError(payload) {
    if (letterCount(payload.name) < 3) return 'Name must be at least 3 letters.';
    if (letterCount(payload.father_name) < 3) return 'Father name must be at least 3 letters.';
    if (!(payload.address || '').trim()) return 'Address is required.';
    if (payload.phone && !/^03\d{9}$/.test(payload.phone)) return 'Format must be 03XXXXXXXXX.';
    return '';
  }

  function formValues(root) {
    return {
      chassis_number: (root.querySelector('#al-chassis') || {}).value || '',
      engine_number: (root.querySelector('#al-engine') || {}).value || '',
      name: formatNameValue((root.querySelector('#al-name') || {}).value || ''),
      father_name: formatNameValue((root.querySelector('#al-father') || {}).value || ''),
      address: formatAddressValue((root.querySelector('#al-address') || {}).value || ''),
      phone: formatPhoneValue((root.querySelector('#al-phone') || {}).value || ''),
    };
  }

  function fillEngineFromChassis(root, bikes) {
    var chassis = (root.querySelector('#al-chassis') || {}).value || '';
    var bike = (bikes || []).find(function (b) { return (b.chassis || '') === chassis; });
    var engine = root.querySelector('#al-engine');
    if (engine && bike && bike.engine) engine.value = bike.engine;
  }

  function pageHtml(state) {
    var bikes = state.bikes || [];
    var selected = state.form && state.form.chassis_number
      ? state.form.chassis_number
      : (bikes.length === 1 ? (bikes[0].chassis || '') : '');
    var bike = bikes.find(function (b) { return (b.chassis || '') === selected; }) || bikes[0] || {};
    var form = state.form || {
      chassis_number: selected,
      engine_number: bike.engine || '',
      name: '',
      father_name: '',
      address: '',
      phone: '',
    };
    var requested = state.requested_chassis || ((state.requests || []).map(function (row) { return row.chassis_number; }));
    var alreadyRequested = !!requestedSet(requested)[chassisKey(form.chassis_number || selected)];
    var formBlock = !bikes.length
      ? '<p class="mb-6 p-4 bg-yellow-50 text-yellow-800 rounded-lg">Authority letters can be requested only for motorcycles on your credit account.</p>'
      : [
        '<form id="al-form" class="bg-white rounded-xl p-6 card-shadow mb-8">',
        alreadyRequested ? '<p class="mb-5 p-4 bg-yellow-50 text-yellow-800 rounded-lg">A request for ' + escapeHtml(form.chassis_number || selected) + ' has already been sent. The same chassis cannot be requested again.</p>' : '',
        '  <div class="grid grid-cols-1 md:grid-cols-2 gap-5">',
        '    <div><label class="block text-sm font-semibold text-gray-700 mb-2">Chassis number</label>',
        '      <select id="al-chassis" required class="w-full px-4 py-3 border border-gray-300 rounded-lg">' + bikeOptions(bikes, form.chassis_number || selected, requested) + '</select></div>',
        '    <div><label class="block text-sm font-semibold text-gray-700 mb-2">Engine number</label>',
        '      <input id="al-engine" type="text" required class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase" value="' + escapeHtml(form.engine_number || bike.engine || '') + '" /></div>',
        '    <div><label class="block text-sm font-semibold text-gray-700 mb-2">Name</label>',
        '      <input id="al-name" type="text" required maxlength="150" autocomplete="off" placeholder="E.G. MUHAMMAD ALI" class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase" value="' + escapeHtml(formatNameValue(form.name || '')) + '" /></div>',
        '    <div><label class="block text-sm font-semibold text-gray-700 mb-2">Father name</label>',
        '      <input id="al-father" type="text" required maxlength="150" autocomplete="off" placeholder="E.G. AHMED KHAN" class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase" value="' + escapeHtml(formatNameValue(form.father_name || '')) + '" /></div>',
        '    <div class="md:col-span-2"><label class="block text-sm font-semibold text-gray-700 mb-2">Address</label>',
        '      <textarea id="al-address" rows="2" required maxlength="255" placeholder="E.G. LARY ADA RAJANA ROAD KAMALIA" class="w-full px-4 py-3 border border-gray-300 rounded-lg uppercase">' + escapeHtml(formatAddressValue(form.address || '')) + '</textarea></div>',
        '    <div><label class="block text-sm font-semibold text-gray-700 mb-2">Phone number <span class="font-normal text-gray-500">(optional)</span></label>',
        '      <input id="al-phone" type="text" inputmode="numeric" maxlength="11" autocomplete="off" placeholder="03XXXXXXXXX" class="w-full px-4 py-3 border border-gray-300 rounded-lg" value="' + escapeHtml(formatPhoneValue(form.phone || '')) + '" /></div>',
        '  </div>',
        '  <button type="submit" class="mt-6 px-6 py-3 bg-blue-600 text-white font-semibold rounded-lg" ' + ((saving || alreadyRequested) ? 'disabled' : '') + '><i class="fas fa-paper-plane mr-2"></i>' + (saving ? 'Sending…' : 'Send request') + '</button>',
        '</form>',
      ].join('');
    return [
      '<div class="mb-8">',
      '  <h1 class="text-3xl font-bold text-gray-800 mb-2"><i class="fas fa-file-signature mr-3"></i>Authority Letter</h1>',
      '  <p class="text-gray-600">Request an authority letter for a motorcycle you bought on credit. The office is notified as soon as you send it.</p>',
      '</div>',
      state.message ? '<p class="mb-4 p-4 bg-green-50 text-green-700 rounded-lg">' + escapeHtml(state.message) + '</p>' : '',
      state.error ? '<p class="mb-4 p-4 bg-red-50 text-red-700 rounded-lg">' + escapeHtml(state.error) + '</p>' : '',
      state.loading ? '<p class="text-gray-500">Loading…</p>' : formBlock,
      '<div class="bg-white rounded-xl p-6 card-shadow">',
      '  <h2 class="text-lg font-semibold text-gray-800 mb-1">Your requests</h2>',
      '  <p class="text-sm text-gray-500 mb-4">Click a request to see the details you sent.</p>',
      '  <div class="overflow-x-auto"><table class="w-full"><thead><tr class="border-b border-gray-200">',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Date</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Chassis</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Engine</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Name</th>',
      '    <th class="text-left py-3 px-4 text-sm font-semibold text-gray-600">Status</th>',
      '  </tr></thead><tbody>' + requestRows(state.requests) + '</tbody></table></div>',
      '</div>',
    ].join('');
  }

  function bindPage(root, state) {
    var rows = state.requests || [];
    root.addEventListener('click', function (event) {
      var tr = event.target.closest('[data-al-row]');
      if (!tr || !root.contains(tr)) return;
      openModal(rows[Number(tr.getAttribute('data-al-row'))]);
    });
    var chassis = root.querySelector('#al-chassis');
    if (chassis) {
      chassis.addEventListener('change', function () {
        fillEngineFromChassis(root, state.bikes || []);
        var payload = formValues(root);
        renderPage({
          loading: false,
          customer: state.customer || {},
          bikes: state.bikes || [],
          requests: state.requests || [],
          requested_chassis: state.requested_chassis || [],
          form: payload,
          message: '',
          error: '',
        });
      });
    }
    function bindFormat(selector, format) {
      var el = root.querySelector(selector);
      if (!el) return;
      el.addEventListener('input', function () {
        var next = format(el.value);
        if (next !== el.value) el.value = next;
      });
    }
    bindFormat('#al-name', formatNameValue);
    bindFormat('#al-father', formatNameValue);
    bindFormat('#al-address', formatAddressValue);
    bindFormat('#al-phone', formatPhoneValue);
    var form = root.querySelector('#al-form');
    if (!form) return;
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      if (saving) return;
      var payload = formValues(root);
      var requested = (dataCache && dataCache.requested_chassis) || state.requested_chassis || [];
      if (requestedSet(requested)[chassisKey(payload.chassis_number)]) {
        renderPage({
          loading: false,
          customer: (dataCache && dataCache.customer) || {},
          bikes: (dataCache && dataCache.bikes) || state.bikes || [],
          requests: (dataCache && dataCache.requests) || state.requests || [],
          requested_chassis: requested,
          form: payload,
          message: '',
          error: 'A request for ' + chassisKey(payload.chassis_number) + ' has already been sent. The same chassis cannot be requested again.',
        });
        return;
      }
      var invalid = applicantError(payload);
      if (invalid) {
        renderPage({
          loading: false,
          customer: (dataCache && dataCache.customer) || {},
          bikes: (dataCache && dataCache.bikes) || state.bikes || [],
          requests: (dataCache && dataCache.requests) || state.requests || [],
          requested_chassis: (dataCache && dataCache.requested_chassis) || state.requested_chassis || [],
          form: payload,
          message: '',
          error: invalid,
        });
        return;
      }
      saving = true;
      fetch('/api/v1/customer/authority-letter-requests/', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf(), Accept: 'application/json' },
        body: JSON.stringify(payload),
      }).then(function (res) {
        return res.json().then(function (body) {
          if (!res.ok) throw new Error(body.detail || 'Could not send this request.');
          return body;
        });
      }).then(function (body) {
        saving = false;
        dataCache = dataCache || {};
        dataCache.requests = body.requests || [];
        dataCache.requested_chassis = body.requested_chassis || dataCache.requested_chassis || [];
        dataCache.form = {
          chassis_number: payload.chassis_number,
          engine_number: payload.engine_number,
          name: '',
          father_name: '',
          address: '',
          phone: '',
        };
        renderPage({
          loading: false,
          customer: dataCache.customer,
          bikes: dataCache.bikes,
          requests: dataCache.requests,
          requested_chassis: dataCache.requested_chassis,
          form: dataCache.form,
          message: body.message,
          error: '',
        });
        window.setTimeout(function () {
          var list = document.querySelector('#' + PAGE_ID + ' h2');
          if (list && list.scrollIntoView) list.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 50);
      }).catch(function (err) {
        saving = false;
        renderPage({
          loading: false,
          customer: (dataCache && dataCache.customer) || {},
          bikes: (dataCache && dataCache.bikes) || [],
          requests: (dataCache && dataCache.requests) || [],
          requested_chassis: (dataCache && dataCache.requested_chassis) || [],
          form: payload,
          message: '',
          error: (err && err.message) || 'Could not send this request.',
        });
      });
    });
  }

  function renderPage(state) {
    var box = contentBox();
    if (!box) return;
    setVueHidden(true);
    var page = document.getElementById(PAGE_ID);
    if (!page) {
      page = document.createElement('div');
      page.id = PAGE_ID;
      page.className = 'customer-authority-letter';
      box.appendChild(page);
    }
    page.style.display = '';
    page.innerHTML = pageHtml(state);
    bindPage(page, state);
  }

  function loadAndShow() {
    renderPage({ loading: true, bikes: [], requests: [], customer: {}, form: {} });
    fetch('/api/v1/customer/authority-letter-requests/', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (res) {
        if (!res.ok) throw new Error('Could not load authority letter requests.');
        return res.json();
      })
      .then(function (data) {
        dataCache = data;
        if (!wantsPage()) return;
        renderPage({
          loading: false,
          customer: data.customer || {},
          bikes: data.bikes || [],
          requests: data.requests || [],
          requested_chassis: data.requested_chassis || [],
          form: null,
          message: '',
          error: '',
        });
      })
      .catch(function (err) {
        if (!wantsPage()) return;
        renderPage({
          loading: false,
          customer: {},
          bikes: [],
          requests: [],
          form: {},
          message: '',
          error: (err && err.message) || 'Could not load authority letter requests.',
        });
      });
  }

  function markNav(on) {
    var link = document.querySelector('[' + NAV_ATTR + '] .customer-nav-link');
    document.querySelectorAll('.customer-sidebar .customer-nav-link').forEach(function (el) {
      if (on && el === link) return;
      if (on) el.classList.remove('active');
    });
    if (link) {
      if (on) link.classList.add('active');
      else link.classList.remove('active');
    }
  }

  function openPage(ev) {
    if (ev) ev.preventDefault();
    if (path() === '/authority-letter') location.hash = HASH;
    else if (location.hash.replace(/^#/, '') !== HASH) location.hash = HASH;
    markNav(true);
    loadAndShow();
  }

  function ensureNav() {
    var nav = document.querySelector('.customer-sidebar nav');
    if (!nav || vueHasPage() || nav.querySelector('[' + NAV_ATTR + ']')) return;
    var motor = nav.querySelector('[data-customer-motorcycles-nav]');
    var rows = nav.querySelectorAll('.customer-nav-row');
    var after = motor || rows[1] || rows[0] || null;
    var row = document.createElement('div');
    row.className = 'customer-nav-row';
    row.setAttribute(NAV_ATTR, '1');
    var collapsed = !!document.querySelector('.customer-sidebar[class*="w-[4.75rem]"]');
    var drag = after && after.querySelector('.customer-drag');
    row.innerHTML =
      (drag ? '<span class="customer-drag" title="Drag to reorder"><i class="fas fa-grip-vertical"></i></span>' : '') +
      '<a href="#authority-letter" class="customer-nav-link' + (collapsed ? ' is-collapsed' : '') + '" title="Authority Letter">' +
      '<span class="customer-nav-icon"><i class="fas fa-file-signature"></i></span>' +
      (collapsed ? '' : '<span>Authority Letter</span>') +
      '</a>';
    row.querySelector('a').addEventListener('click', openPage);
    if (after && after.parentNode) after.parentNode.insertBefore(row, after.nextSibling);
    else nav.appendChild(row);
  }

  function sync() {
    if (!isCustomerArea() || vueHasPage()) {
      hidePage();
      return;
    }
    if (path() === '/authority-letter' && location.hash.replace(/^#/, '') !== HASH) {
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
    if (a.getAttribute('href') === '#authority-letter' || a.closest('[' + NAV_ATTR + ']')) return;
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

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else window.setTimeout(sync, 80);
})();
