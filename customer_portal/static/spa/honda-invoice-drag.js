/**
 * Drag Honda pad fields and set font size, color, and style.
 * Last position and style are saved (local + server) until changed again.
 * Invoice pad and authority-letter pad each keep their own layout.
 */
(function () {
  if (window.__hondaPadDrag) return;
  window.__hondaPadDrag = true;

  var URDU_FONT = '"Jameel Noori Nastaleeq", serif';
  var URDU_NAME_ADDR = { name: 1, addr: 1, nameTop: 1, addrTop: 1, nameBot: 1, addrBot: 1 };
  var FONT_FAMILIES = [
    ['Arial, Helvetica, sans-serif', 'Arial'],
    ['"Jameel Noori Nastaleeq", serif', 'Jameel Noori Nastaleeq'],
    ['Calibri, Arial, sans-serif', 'Calibri'],
    ['Times New Roman, Times, serif', 'Times New Roman'],
    ['Georgia, serif', 'Georgia'],
    ['Verdana, Geneva, sans-serif', 'Verdana'],
    ['Consolas, "Courier New", monospace', 'Consolas'],
    ['"Courier New", Courier, monospace', 'Courier New'],
  ];

  function isUrduNameAddr(el) {
    var key = el && el.getAttribute ? el.getAttribute('data-hp-key') : '';
    return !!(key && URDU_NAME_ADDR[key] && el.getAttribute('dir') === 'rtl');
  }

  function isDefaultFamily(fam) {
    var text = String(fam || '').replace(/['"]/g, '').toLowerCase();
    return !text || text.indexOf('arial') === 0;
  }

  function csrf() {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function isQrKey(key, el) {
    if (key === 'qr' || key === 'qrTop' || key === 'qrBot') return true;
    return !!(el && el.classList && el.classList.contains('hp-qr'));
  }

  function isLogoKey(key, el) {
    return key === 'fbrLogo' || !!(el && el.classList && el.classList.contains('hp-fbr-logo'));
  }

  function createPad(cfg) {
    var STORAGE_KEY = cfg.storageKey;
    var LAYOUT_URL = cfg.layoutUrl;
    var LABELS = cfg.labels || {};
    var SHEET_ID = cfg.sheetId;
    var BAR_ID = cfg.barId || (SHEET_ID + '-style-bar');
    var READY_EVENT = cfg.readyEvent || 'honda-sheet-ready';
    var positions = {};
    var loaded = false;
    var saveTimer = null;
    var selectedKey = '';
    var dragging = false;
    var layoutLocked = true;
    var savedRange = null;
    var CENTER_KEYS = cfg.centerKeys || {};

    function isNameAddrKey(key) {
      return !!(key && URDU_NAME_ADDR[key]);
    }

    function fieldSelection(el) {
      if (!el || !isNameAddrKey(el.getAttribute('data-hp-key'))) return null;
      var range = null;
      var sel = window.getSelection();
      if (sel && sel.rangeCount && !sel.isCollapsed) {
        var live = sel.getRangeAt(0);
        if (el.contains(live.commonAncestorContainer) && String(live)) range = live;
      }
      if (!range && savedRange && el.contains(savedRange.commonAncestorContainer) && String(savedRange)) {
        range = savedRange;
      }
      if (!range) return null;
      return { sel: sel, range: range };
    }

    function pxToPt(px) {
      var n = parseFloat(px);
      if (!isFinite(n) || n <= 0) return 11;
      return Math.max(6, Math.min(36, Math.round(n * 72 / 96)));
    }

    function readFontSize(node, cs) {
      var inline = node && node.style && node.style.fontSize;
      if (inline) {
        var n = parseFloat(inline);
        if (isFinite(n) && /pt/i.test(inline)) return Math.max(6, Math.min(36, Math.round(n)));
      }
      return pxToPt((cs || (node && window.getComputedStyle(node)) || {}).fontSize);
    }

    function selectionFontSize(range) {
      var node = selectionNode(range);
      if (!node) return 11;
      return readFontSize(node, window.getComputedStyle(node));
    }

    function selectionNode(range) {
      var node = range && range.startContainer;
      if (node && node.nodeType === 3) node = node.parentElement;
      if (!node || node.nodeType !== 1) return null;
      return (node.closest && node.closest('.hp-run')) || node;
    }

    function selectionComputedStyle(range) {
      var node = selectionNode(range);
      if (!node) return null;
      var cs = window.getComputedStyle(node);
      var weight = String(cs.fontWeight || '');
      var deco = String(cs.textDecorationLine || cs.textDecoration || '');
      return {
        fontSize: readFontSize(node, cs),
        fontFamily: matchFamily(cs.fontFamily),
        color: rgbToHex(cs.color),
        fontWeight: (weight === 'bold' || Number(weight) >= 700) ? 'bold' : 'normal',
        fontStyle: cs.fontStyle === 'italic' ? 'italic' : 'normal',
        textDecoration: deco.indexOf('underline') !== -1 ? 'underline' : 'none',
      };
    }

    function uppercaseTextNodes(el) {
      if (!el) return;
      var walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
      var node;
      while ((node = walk.nextNode())) {
        var t = node.nodeValue;
        if (!t) continue;
        var up = t.toUpperCase();
        if (up !== t) node.nodeValue = up;
      }
    }

    function saveRichHtml(el) {
      var key = el && el.getAttribute('data-hp-key');
      if (!key || !isNameAddrKey(key)) return;
      uppercaseTextNodes(el);
      var hasRun = !!el.querySelector('.hp-run');
      patchField(key, {
        richHtml: hasRun ? el.innerHTML : '',
        richText: String(el.textContent || '').trim(),
      });
    }

    function styleFieldSelection(el, extra) {
      var hit = fieldSelection(el);
      if (!hit) return false;
      var span = document.createElement('span');
      span.className = 'hp-run';
      if (typeof extra.fontSize === 'number') span.style.fontSize = extra.fontSize + 'pt';
      if (extra.color) span.style.color = extra.color;
      if (extra.fontFamily) span.style.fontFamily = extra.fontFamily;
      if (extra.fontWeight) span.style.fontWeight = extra.fontWeight;
      if (extra.fontStyle) span.style.fontStyle = extra.fontStyle;
      if (extra.textDecoration) span.style.textDecoration = extra.textDecoration;
      try {
        hit.range.surroundContents(span);
      } catch (err) {
        span.appendChild(hit.range.extractContents());
        hit.range.insertNode(span);
      }
      saveRichHtml(el);
      try {
        var next = document.createRange();
        next.selectNodeContents(span);
        savedRange = next.cloneRange();
        if (hit.sel) {
          hit.sel.removeAllRanges();
          hit.sel.addRange(next);
        }
      } catch (err2) {
        savedRange = null;
      }
      return true;
    }

    function rememberSelection() {
      var el = fieldEl(selectedKey);
      var hit = fieldSelection(el);
      savedRange = hit ? hit.range.cloneRange() : null;
    }

    function isCenterKey(key) {
      return !!(key && CENTER_KEYS[key]);
    }

    function readLocal() {
      try {
        var raw = localStorage.getItem(STORAGE_KEY);
        var data = raw ? JSON.parse(raw) : {};
        return data && typeof data === 'object' ? data : {};
      } catch (e) {
        return {};
      }
    }

    function writeLocal(data) {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
      } catch (e) { /* ignore */ }
    }

    function loadFromServer() {
      return fetch(LAYOUT_URL, { credentials: 'same-origin' })
        .then(function (res) { return res.ok ? res.json() : {}; })
        .then(function (data) {
          if (data && typeof data === 'object' && Object.keys(data).length) {
            positions = data;
            writeLocal(data);
          } else {
            positions = readLocal();
          }
          loaded = true;
        })
        .catch(function () {
          positions = readLocal();
          loaded = true;
        });
    }

    function saveToServer() {
      fetch(LAYOUT_URL, {
        method: 'PUT',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': csrf(),
        },
        body: JSON.stringify(positions),
      }).catch(function () { /* local copy already saved */ });
    }

    function scheduleSave() {
      writeLocal(positions);
      window.clearTimeout(saveTimer);
      saveTimer = window.setTimeout(saveToServer, 250);
    }

    function patchField(key, extra) {
      if (!key) return;
      positions[key] = Object.assign({}, positions[key] || {}, extra);
      scheduleSave();
    }

    function sheetEl() {
      return document.getElementById(SHEET_ID);
    }

    function fieldEl(key) {
      var sheet = sheetEl();
      if (!sheet || !key) return null;
      return sheet.querySelector('[data-hp-key="' + key + '"]');
    }

    function pxToMm(sheet, px) {
      var width = sheet.getBoundingClientRect().width || 1;
      return px * 210 / width;
    }

    function readMm(sheet, el, prop) {
      var inline = el.style[prop];
      if (inline && /mm$/i.test(inline)) return parseFloat(inline) || 0;
      var px = parseFloat(window.getComputedStyle(el)[prop]) || 0;
      return pxToMm(sheet, px);
    }

    function defaultFontSize(el) {
      if (el && el.classList.contains('hp-fbr')) return 8;
      if (el && el.classList.contains('hp-small')) return 10;
      return 11;
    }

    function qrInch(pos) {
      var n = pos && typeof pos.sizeInch === 'number' ? pos.sizeInch : 1;
      return Math.round(Math.max(0.7, Math.min(1, n)) * 100) / 100;
    }

    function logoMm(pos) {
      var n = pos && typeof pos.widthMm === 'number' ? pos.widthMm : 22;
      return Math.round(Math.max(12, Math.min(45, n)) * 10) / 10;
    }

    function matchFamily(raw) {
      var text = String(raw || '').replace(/['"]/g, '').toLowerCase();
      for (var i = 0; i < FONT_FAMILIES.length; i += 1) {
        var first = FONT_FAMILIES[i][0].replace(/['"]/g, '').split(',')[0].trim().toLowerCase();
        if (text.indexOf(first) !== -1) return FONT_FAMILIES[i][0];
      }
      return FONT_FAMILIES[0][0];
    }

    function rgbToHex(value) {
      var m = String(value || '').match(/^rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
      if (!m) return /^#[0-9A-Fa-f]{6}$/.test(value) ? value : '#111111';
      function hex(n) { return ('0' + Number(n).toString(16)).slice(-2); }
      return ('#' + hex(m[1]) + hex(m[2]) + hex(m[3])).toLowerCase();
    }

    function currentStyle(el) {
      var key = el && el.getAttribute('data-hp-key');
      var saved = (key && positions[key]) || {};
      var cs = el ? window.getComputedStyle(el) : null;
      var size = typeof saved.fontSize === 'number' ? saved.fontSize : defaultFontSize(el);
      var color = saved.color || (cs && rgbToHex(cs.color)) || '#111111';
      var family = saved.fontFamily || matchFamily(cs && cs.fontFamily) || FONT_FAMILIES[0][0];
      if (isUrduNameAddr(el) && isDefaultFamily(family)) family = URDU_FONT;
      var weight = saved.fontWeight || ((cs && (cs.fontWeight === '700' || cs.fontWeight === 'bold')) ? 'bold' : 'normal');
      var italic = saved.fontStyle || ((cs && cs.fontStyle === 'italic') ? 'italic' : 'normal');
      var deco = saved.textDecoration || ((cs && String(cs.textDecorationLine || cs.textDecoration || '').indexOf('underline') !== -1) ? 'underline' : 'none');
      return {
        fontSize: size,
        sizeInch: qrInch(saved),
        widthMm: logoMm(saved),
        color: color,
        fontFamily: family,
        fontWeight: weight,
        fontStyle: italic,
        textDecoration: deco,
      };
    }

    function applyStyle(el, pos) {
      if (!el || !pos) return;
      var key = el.getAttribute('data-hp-key');
      if (isQrKey(key, el)) {
        var inch = qrInch(pos);
        el.style.width = inch + 'in';
        el.style.height = inch + 'in';
        var img = el.querySelector('img');
        if (img) {
          img.style.width = '100%';
          img.style.height = '100%';
        }
        return;
      }
      if (isLogoKey(key, el)) {
        el.style.width = logoMm(pos) + 'mm';
        el.style.height = 'auto';
        var logoImg = el.querySelector('img');
        if (logoImg) {
          logoImg.style.width = '100%';
          logoImg.style.height = 'auto';
        }
        return;
      }
      var size = typeof pos.fontSize === 'number' ? pos.fontSize : defaultFontSize(el);
      el.style.fontSize = size + 'pt';
      if (pos.color) el.style.color = pos.color;
      if (isUrduNameAddr(el) && isDefaultFamily(pos.fontFamily)) {
        el.style.fontFamily = URDU_FONT;
      } else if (pos.fontFamily) {
        el.style.fontFamily = pos.fontFamily;
      }
      if (pos.fontWeight) el.style.fontWeight = pos.fontWeight;
      if (pos.fontStyle) el.style.fontStyle = pos.fontStyle;
      if (pos.textDecoration) el.style.textDecoration = pos.textDecoration;
    }

    function applyLayout() {
      var sheet = sheetEl();
      if (!sheet) return;
      var nodes = sheet.querySelectorAll('[data-hp-key]');
      for (var i = 0; i < nodes.length; i += 1) {
        var key = nodes[i].getAttribute('data-hp-key');
        var pos = positions[key] || {};
        if (isCenterKey(key)) {
          nodes[i].style.left = '0mm';
          nodes[i].style.width = '210mm';
          nodes[i].style.textAlign = 'center';
        } else if (typeof pos.left === 'number') {
          nodes[i].style.left = pos.left + 'mm';
        }
        if (typeof pos.top === 'number') nodes[i].style.top = pos.top + 'mm';
        applyStyle(nodes[i], pos);
        if (isNameAddrKey(key) && pos.richHtml && String(nodes[i].textContent || '').trim().toUpperCase() === String(pos.richText || '').trim().toUpperCase()) {
          nodes[i].innerHTML = pos.richHtml;
          uppercaseTextNodes(nodes[i]);
        } else {
          uppercaseTextNodes(nodes[i]);
        }
      }
    }

    function bindDrag() {
      var sheet = sheetEl();
      if (!sheet) return;
      var nodes = sheet.querySelectorAll('.hp-value[data-hp-key]');
      for (var i = 0; i < nodes.length; i += 1) {
        if (nodes[i].__hpDragBound) continue;
        nodes[i].__hpDragBound = true;
        nodes[i].addEventListener('pointerdown', onPointerDown);
      }
    }

    function applyLockClass() {
      var sheet = sheetEl();
      var wrap = sheet && sheet.closest('.honda-print-preview-wrap');
      if (wrap) wrap.classList.toggle('hp-layout-locked', layoutLocked);
      if (sheet) sheet.classList.toggle('hp-layout-locked', layoutLocked);
      var bar = document.getElementById(BAR_ID);
      if (!bar) return;
      var btn = bar.querySelector('[data-hp-lock]');
      if (!btn) return;
      btn.classList.toggle('is-locked', layoutLocked);
      btn.setAttribute('aria-pressed', layoutLocked ? 'true' : 'false');
      btn.title = layoutLocked
        ? 'Unlock to reposition fields'
        : 'Lock fields so they cannot be dragged';
      btn.innerHTML = layoutLocked
        ? '<i class="fas fa-lock" aria-hidden="true"></i> Layout locked'
        : '<i class="fas fa-lock-open" aria-hidden="true"></i> Lock layout';
    }

    function setLayoutLocked(on) {
      layoutLocked = !!on;
      applyLockClass();
    }

    function onPointerDown(event) {
      if (event.button != null && event.button !== 0) return;
      if (event.target && event.target.closest && event.target.closest('.honda-style-bar')) return;
      var el = event.currentTarget;
      var sheet = sheetEl();
      if (!sheet || !el) return;
      var key = el.getAttribute('data-hp-key');
      selectField(el);
      if (layoutLocked && isNameAddrKey(key)) return;
      event.preventDefault();
      if (layoutLocked) return;
      var startX = event.clientX;
      var startY = event.clientY;
      var startLeft = readMm(sheet, el, 'left');
      var startTop = readMm(sheet, el, 'top');
      var moved = false;
      dragging = true;
      el.classList.add('hp-dragging');
      try { el.setPointerCapture(event.pointerId); } catch (e) { /* ignore */ }

      function onMove(ev) {
        var dx = pxToMm(sheet, ev.clientX - startX);
        var dy = pxToMm(sheet, ev.clientY - startY);
        if (Math.abs(dx) + Math.abs(dy) > 0.4) moved = true;
        var left = Math.min(200, Math.max(0, startLeft + dx));
        var top = Math.min(290, Math.max(0, startTop + dy));
        if (isCenterKey(key)) {
          el.style.left = '0mm';
          el.style.width = '210mm';
          el.style.textAlign = 'center';
        } else {
          el.style.left = left + 'mm';
        }
        el.style.top = top + 'mm';
      }

      function onUp() {
        dragging = false;
        el.classList.remove('hp-dragging');
        document.removeEventListener('pointermove', onMove);
        document.removeEventListener('pointerup', onUp);
        if (key && moved) {
          var next = {
            top: Math.round(readMm(sheet, el, 'top') * 100) / 100,
          };
          if (isCenterKey(key)) next.left = 0;
          else next.left = Math.round(readMm(sheet, el, 'left') * 100) / 100;
          patchField(key, next);
        }
      }

      document.addEventListener('pointermove', onMove);
      document.addEventListener('pointerup', onUp);
    }

    function selectField(el) {
      var sheet = sheetEl();
      if (sheet) {
        var nodes = sheet.querySelectorAll('.hp-value');
        for (var i = 0; i < nodes.length; i += 1) nodes[i].classList.remove('hp-selected');
      }
      selectedKey = el ? (el.getAttribute('data-hp-key') || '') : '';
      if (el) el.classList.add('hp-selected');
      syncToolbar();
    }

    function restoreSelection() {
      if (!selectedKey) {
        syncToolbar();
        return;
      }
      var el = fieldEl(selectedKey);
      if (el) el.classList.add('hp-selected');
      syncToolbar();
    }

    function ensureToolbar() {
      var sheet = sheetEl();
      var wrap = sheet && sheet.closest('.honda-print-preview-wrap');
      if (!wrap) return null;
      var bar = document.getElementById(BAR_ID);
      if (bar) return bar;
      bar = document.createElement('div');
      bar.id = BAR_ID;
      bar.className = 'honda-style-bar';
      var familyOpts = FONT_FAMILIES.map(function (row) {
        return '<option value="' + row[0].replace(/"/g, '&quot;') + '">' + row[1] + '</option>';
      }).join('');
      bar.innerHTML = [
        '<button type="button" class="honda-layout-lock is-locked" data-hp-lock aria-pressed="true" title="Unlock to reposition fields">',
        '<i class="fas fa-lock" aria-hidden="true"></i> Layout locked',
        '</button>',
        '<span class="honda-style-target" data-hp-target>Select a field. Highlight name or address text to style part of it.</span>',
        '<div class="honda-style-controls">',
        '<span class="honda-style-group">',
        '<button type="button" data-hp-size="-1" title="Smaller">A−</button>',
        '<input type="number" min="6" max="36" step="1" value="11" data-hp-font-size title="Font size (pt)">',
        '<span data-hp-size-unit>pt</span>',
        '<button type="button" data-hp-size="1" title="Larger">A+</button>',
        '</span>',
        '<select data-hp-font-family title="Font style">' + familyOpts + '</select>',
        '<span class="honda-style-group">',
        '<button type="button" data-hp-toggle="bold" title="Bold"><b>B</b></button>',
        '<button type="button" data-hp-toggle="italic" title="Italic"><i>I</i></button>',
        '<button type="button" data-hp-toggle="underline" title="Underline"><u>U</u></button>',
        '</span>',
        '<label class="honda-style-color">Color <input type="color" value="#111111" data-hp-color></label>',
        '<button type="button" data-hp-reset title="Reset this field style">Reset</button>',
        '</div>',
      ].join('');
      var hint = wrap.querySelector('.honda-print-hint');
      if (hint && hint.nextSibling) wrap.insertBefore(bar, hint.nextSibling);
      else wrap.insertBefore(bar, wrap.firstChild);
      bindToolbar(bar);
      return bar;
    }

    function bindToolbar(bar) {
      bar.addEventListener('pointerdown', function (event) {
        event.stopPropagation();
        rememberSelection();
      });
      bar.addEventListener('mousedown', function () {
        rememberSelection();
      });
      bar.addEventListener('click', function (event) {
        var lockBtn = event.target.closest('[data-hp-lock]');
        if (lockBtn) {
          setLayoutLocked(!layoutLocked);
          return;
        }
        var sizeBtn = event.target.closest('[data-hp-size]');
        if (sizeBtn) {
          bumpSize(Number(sizeBtn.getAttribute('data-hp-size')));
          return;
        }
        var toggle = event.target.closest('[data-hp-toggle]');
        if (toggle) {
          toggleStyle(toggle.getAttribute('data-hp-toggle'));
          return;
        }
        if (event.target.closest('[data-hp-reset]')) resetStyle();
      });
      bar.querySelector('[data-hp-font-size]').addEventListener('change', function (event) {
        var n = Number(event.target.value);
        if (!isFinite(n)) return;
        var el = fieldEl(selectedKey);
        if (isQrKey(selectedKey, el)) setStyle({ sizeInch: Math.max(0.7, Math.min(1, n)) });
        else if (isLogoKey(selectedKey, el)) setStyle({ widthMm: Math.max(12, Math.min(45, n)) });
        else if (el && styleFieldSelection(el, { fontSize: Math.max(6, Math.min(36, n)) })) syncToolbar();
        else setStyle({ fontSize: Math.max(6, Math.min(36, n)) });
      });
      bar.querySelector('[data-hp-font-family]').addEventListener('change', function (event) {
        setStyle({ fontFamily: event.target.value });
      });
      bar.querySelector('[data-hp-color]').addEventListener('input', function (event) {
        var el = fieldEl(selectedKey);
        if (el && styleFieldSelection(el, { color: event.target.value })) {
          syncToolbar();
          return;
        }
        setStyle({ color: event.target.value });
      });
    }

    function syncToolbar() {
      var bar = ensureToolbar();
      if (!bar) return;
      var target = bar.querySelector('[data-hp-target]');
      var sizeInput = bar.querySelector('[data-hp-font-size]');
      var family = bar.querySelector('[data-hp-font-family]');
      var color = bar.querySelector('[data-hp-color]');
      var el = fieldEl(selectedKey);
      var enabled = !!el;
      bar.classList.toggle('is-idle', !enabled);
      applyLockClass();
      var controls = bar.querySelectorAll('input, select, button');
      for (var i = 0; i < controls.length; i += 1) {
        if (controls[i].hasAttribute('data-hp-lock')) {
          controls[i].disabled = false;
          continue;
        }
        controls[i].disabled = !enabled;
      }
      if (!enabled) {
        if (target) target.textContent = 'Select a field. Highlight name or address text to style part of it.';
        var idleToggles = bar.querySelectorAll('[data-hp-toggle]');
        for (var t = 0; t < idleToggles.length; t += 1) idleToggles[t].classList.remove('is-on');
        return;
      }
      var style = currentStyle(el);
      var hit = fieldSelection(el);
      if (hit) {
        var selStyle = selectionComputedStyle(hit.range);
        if (selStyle) {
          style.fontSize = selStyle.fontSize;
          style.fontFamily = selStyle.fontFamily;
          style.color = selStyle.color;
          style.fontWeight = selStyle.fontWeight;
          style.fontStyle = selStyle.fontStyle;
          style.textDecoration = selStyle.textDecoration;
        }
      }
      var isQr = isQrKey(selectedKey, el);
      var isLogo = isLogoKey(selectedKey, el);
      var isImage = isQr || isLogo;
      bar.classList.toggle('is-qr', isImage);
      if (target) {
        var label = isQr ? 'QR code (v2 25×25)' : (isLogo ? 'FBR POS logo' : (LABELS[selectedKey] || selectedKey));
        if (hit && isNameAddrKey(selectedKey)) label += ' (selection)';
        target.textContent = label;
      }
      var unit = bar.querySelector('[data-hp-size-unit]');
      if (unit) unit.textContent = isQr ? 'in' : (isLogo ? 'mm' : 'pt');
      if (sizeInput) {
        if (isQr) {
          sizeInput.min = '0.7';
          sizeInput.max = '1';
          sizeInput.step = '0.05';
          sizeInput.title = 'QR size (0.70–1.00 inch)';
          sizeInput.value = style.sizeInch.toFixed(2);
        } else if (isLogo) {
          sizeInput.min = '12';
          sizeInput.max = '45';
          sizeInput.step = '1';
          sizeInput.title = 'Logo width (mm)';
          sizeInput.value = String(Math.round(style.widthMm));
        } else {
          sizeInput.min = '6';
          sizeInput.max = '36';
          sizeInput.step = '1';
          sizeInput.title = 'Font size (pt)';
          sizeInput.value = String(Math.round(style.fontSize));
        }
      }
      if (family) {
        family.disabled = isImage || !enabled;
        family.value = style.fontFamily;
      }
      if (color) {
        color.disabled = isImage || !enabled;
        color.value = style.color;
      }
      var boldBtn = bar.querySelector('[data-hp-toggle="bold"]');
      var italicBtn = bar.querySelector('[data-hp-toggle="italic"]');
      var underBtn = bar.querySelector('[data-hp-toggle="underline"]');
      if (boldBtn) {
        boldBtn.disabled = isImage || !enabled;
        boldBtn.classList.toggle('is-on', !isImage && style.fontWeight === 'bold');
      }
      if (italicBtn) {
        italicBtn.disabled = isImage || !enabled;
        italicBtn.classList.toggle('is-on', !isImage && style.fontStyle === 'italic');
      }
      if (underBtn) {
        underBtn.disabled = isImage || !enabled;
        underBtn.classList.toggle('is-on', !isImage && style.textDecoration === 'underline');
      }
    }

    function setStyle(extra) {
      var el = fieldEl(selectedKey);
      if (!el) return;
      if (styleFieldSelection(el, extra)) {
        syncToolbar();
        return;
      }
      var next = Object.assign({}, currentStyle(el), extra);
      applyStyle(el, next);
      patchField(selectedKey, next);
      syncToolbar();
    }

    function bumpSize(delta) {
      var el = fieldEl(selectedKey);
      if (!el) return;
      if (isQrKey(selectedKey, el)) {
        var inch = Math.round((currentStyle(el).sizeInch + delta * 0.05) * 100) / 100;
        setStyle({ sizeInch: Math.max(0.7, Math.min(1, inch)) });
        return;
      }
      if (isLogoKey(selectedKey, el)) {
        setStyle({ widthMm: Math.max(12, Math.min(45, currentStyle(el).widthMm + delta)) });
        return;
      }
      var hit = fieldSelection(el);
      if (hit) {
        var selSize = Math.max(6, Math.min(36, selectionFontSize(hit.range) + delta));
        styleFieldSelection(el, { fontSize: selSize });
        syncToolbar();
        return;
      }
      var size = currentStyle(el).fontSize + delta;
      setStyle({ fontSize: Math.max(6, Math.min(36, size)) });
    }

    function toggleStyle(kind) {
      var el = fieldEl(selectedKey);
      if (!el) return;
      var hit = fieldSelection(el);
      var style = (hit && selectionComputedStyle(hit.range)) || currentStyle(el);
      if (kind === 'bold') setStyle({ fontWeight: style.fontWeight === 'bold' ? 'normal' : 'bold' });
      if (kind === 'italic') setStyle({ fontStyle: style.fontStyle === 'italic' ? 'normal' : 'italic' });
      if (kind === 'underline') setStyle({ textDecoration: style.textDecoration === 'underline' ? 'none' : 'underline' });
    }

    function resetStyle() {
      var el = fieldEl(selectedKey);
      if (!el || !selectedKey) return;
      var keep = positions[selectedKey] || {};
      var next = {};
      if (typeof keep.left === 'number') next.left = keep.left;
      if (typeof keep.top === 'number') next.top = keep.top;
      positions[selectedKey] = next;
      el.style.fontSize = '';
      el.style.color = '';
      el.style.fontFamily = '';
      el.style.fontWeight = '';
      el.style.fontStyle = '';
      el.style.textDecoration = '';
      if (el.querySelector && el.querySelector('.hp-run')) el.textContent = el.textContent;
      if (isQrKey(selectedKey, el) || isLogoKey(selectedKey, el)) {
        el.style.width = '';
        el.style.height = '';
        var img = el.querySelector('img');
        if (img) {
          img.style.width = '';
          img.style.height = '';
        }
      }
      scheduleSave();
      syncToolbar();
    }

    function ready() {
      if (!sheetEl()) return;
      var go = function () {
        ensureToolbar();
        applyLockClass();
        applyLayout();
        bindDrag();
        restoreSelection();
      };
      if (loaded) go();
      else loadFromServer().then(go);
    }

    document.addEventListener('pointerdown', function (event) {
      if (dragging) return;
      var t = event.target;
      if (!t || !t.closest) return;
      if (t.closest('.honda-style-bar')) return;
      if (t.closest('#' + SHEET_ID + ' .hp-value')) return;
      if (t.closest('#' + SHEET_ID)) selectField(null);
    });

    document.addEventListener('selectionchange', function () {
      if (!layoutLocked) return;
      var sheet = sheetEl();
      if (!sheet) return;
      var sel = window.getSelection();
      if (!sel || !sel.rangeCount || sel.isCollapsed) {
        savedRange = null;
        if (selectedKey && isNameAddrKey(selectedKey)) syncToolbar();
        return;
      }
      var node = sel.anchorNode;
      if (!node) return;
      var host = (node.nodeType === 1 ? node : node.parentElement);
      host = host && host.closest && host.closest('#' + SHEET_ID + ' .hp-value[data-hp-key]');
      if (!host || !isNameAddrKey(host.getAttribute('data-hp-key'))) return;
      if (selectedKey !== host.getAttribute('data-hp-key')) selectField(host);
      else syncToolbar();
    });

    window.addEventListener(READY_EVENT, ready);
    window.addEventListener('honda-sheet-ready', ready);
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', ready);
    } else {
      ready();
    }
  }

  createPad({
    sheetId: 'honda-invoice-print',
    barId: 'honda-style-bar',
    storageKey: 'honda_invoice_pos_v1',
    layoutUrl: '/api/v1/admin/print-document/layout/',
    readyEvent: 'honda-sheet-ready',
    centerKeys: { name: 1, addr: 1 },
    labels: {
      qr: 'QR code', fbrLogo: 'FBR POS logo', fbr: 'FBR invoice #', date: 'Date', no: 'Invoice no.',
      name: 'Name', addr: 'Address', moto: 'Motorcycle', engine: 'Engine',
      chassis: 'Chassis', model: 'Model / Year', color: 'Colour',
      excl: 'Exclusive', st: 'Sales tax', nev: 'NEV', incl: 'Inclusive',
      totIncl: 'Total inclusive',
    },
  });

  createPad({
    sheetId: 'honda-authority-print',
    barId: 'honda-authority-style-bar',
    storageKey: 'honda_authority_pos_v1',
    layoutUrl: '/api/v1/admin/print-document/authority-layout/',
    readyEvent: 'honda-authority-ready',
    centerKeys: { nameTop: 1, addrTop: 1, nameBot: 1, addrBot: 1 },
    labels: {
      dateTop: 'Date (top)',
      yearTop: 'Year (top)', nameTop: 'Name (top)',
      addrTop: 'Address (top)',
      dateBot: 'Date (bottom)',
      yearBot: 'Year (bottom)', nameBot: 'Name (bottom)',
      addrBot: 'Address (bottom)',
    },
  });
})();
