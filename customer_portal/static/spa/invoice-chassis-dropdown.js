/**
 * Pin the chassis suggestion list to the input and restore
 * Arrow / Enter / click selection on the live (un-rebuilt) SPA.
 */
(function () {
  var style = document.createElement('style');
  style.textContent = [
    '.product-payment-section{overflow:visible!important;}',
    '#field-chassis_number{position:relative;z-index:40;}',
    '#field-chassis_number .relative{overflow:visible;}',
    '.invoice-chassis-panel{position:fixed!important;z-index:9999!important;',
    'margin-top:0!important;overflow-x:hidden;overflow-y:auto;',
    'background:#fff;border:1px solid #e2e8f0;border-radius:12px;',
    'box-shadow:0 16px 32px -12px rgba(15,23,42,.28);}',
    '.invoice-chassis-panel .cursor-pointer.is-active,',
    '.invoice-chassis-panel .cursor-pointer:hover{color:#1d4ed8;background:#eff6ff;}',
  ].join('');
  document.head.appendChild(style);

  var lastBox = '';
  var placeQueued = false;

  function field() {
    return document.getElementById('field-chassis_number');
  }
  function input() {
    var wrap = field();
    return wrap ? wrap.querySelector('input') : null;
  }
  function menu() {
    var tele = document.querySelector('[data-chassis-dropdown]');
    if (tele && tele.offsetParent !== null) return tele;
    var wrap = field();
    if (!wrap) return null;
    var list = wrap.querySelector('.absolute');
    if (!list) return null;
    var hidden = list.style.display === 'none' || list.offsetHeight === 0;
    return hidden ? null : list;
  }
  function items(list) {
    if (!list) return [];
    return Array.prototype.slice.call(list.querySelectorAll('.cursor-pointer, [role="option"], .searchable-select-option'))
      .filter(function (row) { return row.style.display !== 'none'; });
  }

  var DATE_FIG = /\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)\b/i;
  function hideDateFigures(list) {
    if (!list) return;
    Array.prototype.forEach.call(list.querySelectorAll('.cursor-pointer, [role="option"], .searchable-select-option'), function (row) {
      var label = (row.textContent || '').trim();
      if (DATE_FIG.test(label) || /^\d{1,2}[-/]/.test(label) && DATE_FIG.test(label)) {
        row.style.display = 'none';
      }
    });
  }

  function place() {
    var el = input();
    var list = menu();
    if (!el || !list) {
      lastBox = '';
      return;
    }
    hideDateFigures(list);
    var r = el.getBoundingClientRect();
    var gap = 4;
    var maxH = 280;
    var spaceBelow = window.innerHeight - r.bottom - 8;
    var spaceAbove = r.top - 8;
    var openUp = spaceBelow < 140 && spaceAbove > spaceBelow;
    var height = Math.min(maxH, Math.max(openUp ? spaceAbove : spaceBelow, 96));
    var box = [Math.round(r.left), Math.round(r.bottom), Math.round(r.width), openUp ? 1 : 0, Math.round(height)].join(',');
    if (box === lastBox && list.classList.contains('invoice-chassis-panel')) return;
    lastBox = box;
    list.classList.add('invoice-chassis-panel');
    list.setAttribute('data-chassis-dropdown', '1');
    list.style.position = 'fixed';
    list.style.left = Math.round(r.left) + 'px';
    list.style.width = Math.round(r.width) + 'px';
    list.style.maxHeight = Math.round(height) + 'px';
    list.style.zIndex = '9999';
    if (openUp) {
      list.style.top = 'auto';
      list.style.bottom = Math.round(window.innerHeight - r.top + gap) + 'px';
    } else {
      list.style.bottom = 'auto';
      list.style.top = Math.round(r.bottom + gap) + 'px';
    }
  }

  function requestPlace() {
    if (placeQueued) return;
    placeQueued = true;
    window.requestAnimationFrame(function () {
      placeQueued = false;
      place();
    });
  }

  function activeIndex(list) {
    var rows = items(list);
    return rows.findIndex(function (row) { return row.classList.contains('is-active'); });
  }

  function setActive(list, index) {
    var rows = items(list);
    if (!rows.length) return;
    var next = (index + rows.length) % rows.length;
    rows.forEach(function (row, i) {
      row.classList.toggle('is-active', i === next);
      row.classList.toggle('bg-blue-50', i === next);
    });
    rows[next].scrollIntoView({ block: 'nearest' });
  }

  function pick(row) {
    if (!row) return;
    row.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }));
    row.click();
  }

  document.addEventListener('keydown', function (event) {
    var el = input();
    if (!el || document.activeElement !== el) return;
    var list = menu();
    var rows = items(list);
    if (event.key === 'ArrowDown') {
      if (!list || !rows.length) return;
      event.preventDefault();
      event.stopPropagation();
      var down = activeIndex(list);
      setActive(list, down < 0 ? 0 : down + 1);
      return;
    }
    if (event.key === 'ArrowUp') {
      if (!list || !rows.length) return;
      event.preventDefault();
      event.stopPropagation();
      var up = activeIndex(list);
      setActive(list, up <= 0 ? rows.length - 1 : up - 1);
      return;
    }
    if (event.key === 'Enter') {
      if (!list || !rows.length) return;
      event.preventDefault();
      event.stopPropagation();
      var idx = activeIndex(list);
      pick(rows[idx >= 0 ? idx : 0]);
      window.setTimeout(function () {
        var engine = document.querySelector('#field-engine_number input');
        if (engine) {
          engine.focus();
          if (typeof engine.select === 'function') engine.select();
        }
      }, 0);
      return;
    }
    if (event.key === 'Escape' && list) {
      event.preventDefault();
      list.style.display = 'none';
      lastBox = '';
    }
  }, true);

  document.addEventListener('mouseover', function (event) {
    var list = menu();
    if (!list || !list.contains(event.target)) return;
    var rows = items(list);
    var row = event.target.closest('.cursor-pointer, [role="option"], .searchable-select-option');
    if (!row) return;
    setActive(list, rows.indexOf(row));
  }, true);

  document.addEventListener('focusin', function (event) {
    if (event.target && event.target.closest && event.target.closest('#field-chassis_number')) {
      requestPlace();
    }
  }, true);

  var chassisObs = null;
  function watchChassisField() {
    var wrap = field();
    if (!wrap || chassisObs) return;
    chassisObs = new MutationObserver(function () { requestPlace(); });
    chassisObs.observe(wrap, { childList: true, subtree: true });
  }
  if (document.body) watchChassisField();
  else document.addEventListener('DOMContentLoaded', watchChassisField);
  window.setTimeout(watchChassisField, 500);

  window.addEventListener('resize', requestPlace);
  window.addEventListener('scroll', requestPlace, true);
})();
