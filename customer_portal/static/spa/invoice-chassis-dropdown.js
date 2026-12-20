/**
 * Pin the chassis suggestion list to the chassis input.
 * The live SPA still renders the list as position:absolute inside the
 * product grid, which drops it under Payment Mode. Mirror it on document.body
 * so it always sits on the input.
 */
(function () {
  var style = document.createElement('style');
  style.textContent = [
    '.product-payment-section,.product-payment-body,#field-chassis_number,',
    '#field-chassis_number .relative,.invoice-card{overflow:visible!important;}',
    '.invoice-chassis-panel{position:fixed!important;z-index:9999!important;',
    'margin:0!important;overflow-x:hidden;overflow-y:auto;',
    'background:#fff;border:1px solid #e2e8f0;border-radius:12px;',
    'box-shadow:0 16px 32px -12px rgba(15,23,42,.28);}',
    '.invoice-chassis-panel .cursor-pointer,',
    '.invoice-chassis-panel .searchable-select-option{padding:.6rem 1rem;font-size:.875rem;',
    'color:#334155;border-bottom:1px solid #f1f5f9;cursor:pointer;}',
    '.invoice-chassis-panel .cursor-pointer:last-child,',
    '.invoice-chassis-panel .searchable-select-option:last-child{border-bottom:none;}',
    '.invoice-chassis-panel .cursor-pointer.is-active,',
    '.invoice-chassis-panel .cursor-pointer:hover,',
    '.invoice-chassis-panel .searchable-select-option.is-active,',
    '.invoice-chassis-panel .searchable-select-option:hover{color:#1d4ed8;background:#eff6ff;}',
    '.invoice-chassis-empty{min-height:2.4rem;}',
  ].join('');
  document.head.appendChild(style);

  var DATE_FIG = /\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)\b/i;
  var panel = null;
  var placeQueued = false;
  var lastSignature = '';
  var activeIdx = 0;

  function field() {
    return document.getElementById('field-chassis_number');
  }
  function input() {
    var wrap = field();
    return wrap ? wrap.querySelector('input') : null;
  }
  function sourceList() {
    var wrap = field();
    if (wrap) {
      var nested = wrap.querySelector('.absolute, .searchable-select-panel');
      if (nested && nested !== panel) return nested;
    }
    var all = document.querySelectorAll('[data-chassis-dropdown], .searchable-select-panel, .absolute.z-20');
    for (var i = 0; i < all.length; i += 1) {
      if (all[i] !== panel) return all[i];
    }
    return null;
  }
  function sourceRows(list) {
    if (!list) return [];
    return Array.prototype.slice.call(list.querySelectorAll('.cursor-pointer, [role="option"], .searchable-select-option'))
      .filter(function (row) {
        if (row.style.display === 'none') return false;
        var label = (row.textContent || '').trim();
        if (DATE_FIG.test(label)) return false;
        return true;
      });
  }
  function ensurePanel() {
    if (panel && document.body.contains(panel)) return panel;
    panel = document.createElement('div');
    panel.className = 'invoice-chassis-panel';
    panel.setAttribute('data-chassis-dropdown', '1');
    panel.setAttribute('role', 'listbox');
    panel.style.display = 'none';
    panel.addEventListener('mousedown', function (event) {
      event.preventDefault();
      event.stopPropagation();
      var row = event.target.closest('.cursor-pointer, [role="option"], .searchable-select-option');
      if (!row || !panel.contains(row)) return;
      if (row.classList.contains('invoice-chassis-empty')) {
        clearChassis();
        return;
      }
      var panelRows = visiblePanelRows().filter(function (item) {
        return !item.classList.contains('invoice-chassis-empty');
      });
      var idx = panelRows.indexOf(row);
      var rows = sourceRows(sourceList());
      if (idx >= 0 && rows[idx]) pick(rows[idx]);
    });
    document.body.appendChild(panel);
    return panel;
  }

  function hidePanel() {
    if (panel) panel.style.display = 'none';
  }

  function clearChassis() {
    var el = input();
    if (el) {
      var setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
      if (setter && setter.set) setter.set.call(el, '');
      else el.value = '';
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }
    hidePanel();
  }

  function positionPanel() {
    var el = input();
    var host = panel;
    if (!el || !host || host.style.display === 'none') return;
    var r = el.getBoundingClientRect();
    var gap = 4;
    var maxH = 280;
    var spaceBelow = window.innerHeight - r.bottom - 8;
    var spaceAbove = r.top - 8;
    var openUp = spaceBelow < 140 && spaceAbove > spaceBelow;
    var height = Math.min(maxH, Math.max(openUp ? spaceAbove : spaceBelow, 96));
    host.style.left = Math.round(r.left) + 'px';
    host.style.width = Math.round(r.width) + 'px';
    host.style.maxHeight = Math.round(height) + 'px';
    if (openUp) {
      host.style.top = 'auto';
      host.style.bottom = Math.round(window.innerHeight - r.top + gap) + 'px';
    } else {
      host.style.bottom = 'auto';
      host.style.top = Math.round(r.bottom + gap) + 'px';
    }
  }

  function place(forceRebuild) {
    var el = input();
    var source = sourceList();
    var host = ensurePanel();
    if (!el) {
      hidePanel();
      return;
    }
    var rows = sourceRows(source);
    if (source) source.style.setProperty('display', 'none', 'important');
    var signature = rows.map(function (row) { return (row.textContent || '').trim(); }).join('\n');
    var open = host.style.display !== 'none';
    if (!forceRebuild && open && signature === lastSignature) {
      positionPanel();
      return;
    }
    lastSignature = signature;
    host.innerHTML = '';
    var blank = document.createElement('div');
    blank.className = 'searchable-select-option invoice-chassis-empty';
    blank.setAttribute('role', 'option');
    blank.innerHTML = '&nbsp;';
    host.appendChild(blank);
    rows.forEach(function (row) {
      host.appendChild(row.cloneNode(true));
    });
    host.style.display = 'block';
    positionPanel();
    var max = visiblePanelRows().length;
    if (activeIdx >= max) activeIdx = 0;
    setActive(activeIdx);
  }

  function requestPlace() {
    if (placeQueued) return;
    placeQueued = true;
    window.requestAnimationFrame(function () {
      placeQueued = false;
      place();
    });
  }

  function pick(row) {
    if (!row) return;
    row.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    row.click();
    hidePanel();
  }

  function visiblePanelRows() {
    if (!panel) return [];
    return Array.prototype.slice.call(panel.querySelectorAll('.cursor-pointer, [role="option"], .searchable-select-option'))
      .filter(function (row) { return row.style.display !== 'none'; });
  }
  function activeIndex() {
    var rows = visiblePanelRows();
    return rows.findIndex(function (row) { return row.classList.contains('is-active'); });
  }
  function setActive(index) {
    var rows = visiblePanelRows();
    if (!rows.length) return;
    var next = ((index % rows.length) + rows.length) % rows.length;
    activeIdx = next;
    rows.forEach(function (row, i) {
      row.classList.toggle('is-active', i === next);
      row.classList.toggle('bg-blue-50', i === next);
    });
    rows[next].scrollIntoView({ block: 'nearest' });
  }

  function isChassisKeyTarget(el) {
    if (!el) return false;
    if (el === input()) return true;
    if (el === panel || (panel && panel.contains(el))) return true;
    return !!(el.closest && el.closest('#field-chassis_number'));
  }

  document.addEventListener('keydown', function (event) {
    if (!isChassisKeyTarget(event.target) && document.activeElement !== input()) return;
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp' && event.key !== 'Enter' && event.key !== 'Escape') return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      event.stopPropagation();
      if (typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();
      if (!panel || panel.style.display === 'none') place(true);
      var rows = visiblePanelRows();
      if (!rows.length) return;
      var current = activeIndex();
      if (event.key === 'ArrowDown') setActive(current < 0 ? 0 : current + 1);
      else setActive(current <= 0 ? rows.length - 1 : current - 1);
      return;
    }
    var rows = visiblePanelRows();
    if (event.key === 'Enter') {
      if (!panel || panel.style.display === 'none' || !rows.length) return;
      event.preventDefault();
      event.stopPropagation();
      if (typeof event.stopImmediatePropagation === 'function') event.stopImmediatePropagation();
      var idx = activeIndex();
      var hostRows = visiblePanelRows();
      var chosen = hostRows[idx >= 0 ? idx : 0];
      if (chosen && chosen.classList.contains('invoice-chassis-empty')) {
        clearChassis();
        return;
      }
      var source = sourceRows(sourceList());
      var offset = hostRows[0] && hostRows[0].classList.contains('invoice-chassis-empty') ? 1 : 0;
      pick(source[(idx >= 0 ? idx : 0) - offset] || source[0]);
      window.setTimeout(function () {
        var engine = document.querySelector('#field-engine_number input');
        if (engine) {
          engine.focus();
          if (typeof engine.select === 'function') engine.select();
        }
      }, 0);
      return;
    }
    if (event.key === 'Escape') {
      event.preventDefault();
      hidePanel();
    }
  }, true);

  document.addEventListener('focusin', function (event) {
    if (event.target && event.target.closest && event.target.closest('#field-chassis_number')) {
      requestPlace();
    }
  }, true);

  document.addEventListener('focusout', function (event) {
    var next = event.relatedTarget;
    if (next && (next === panel || (panel && panel.contains(next)))) return;
    window.setTimeout(function () {
      var el = input();
      if (el && document.activeElement === el) return;
      hidePanel();
    }, 180);
  }, true);

  var chassisObs = null;
  function watchChassisField() {
    var wrap = field();
    if (!wrap) return;
    if (chassisObs) chassisObs.disconnect();
    chassisObs = new MutationObserver(function () { requestPlace(); });
    chassisObs.observe(wrap, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'style'] });
  }
  if (document.body) watchChassisField();
  else document.addEventListener('DOMContentLoaded', watchChassisField);
  window.setTimeout(watchChassisField, 500);
  window.setInterval(function () {
    if (!field()) return;
    watchChassisField();
    var el = input();
    if (el && document.activeElement === el) positionPanel();
  }, 400);

  window.addEventListener('resize', requestPlace);
  window.addEventListener('scroll', requestPlace, true);
})();
