/**
 * Print Document: father/husband (S/O, D/O, W/O) and address on the reprint card.
 * Runs only after a chassis lookup. Does not watch the whole document (that froze the page).
 */
(function () {
  if (window.__printDocumentExtra) return;
  window.__printDocumentExtra = true;

  var last = {
    buyer: '', father: '', address: '', color: '', year: '',
    invoice_number: '', datetime: '', date: '', chassis: '', engine: '', model: '',
    sale_value: '', tax: '', further_tax: '', total: '',
    fbr: '', qr: '', serial: '', dealer: '',
  };
  var relation = 'S/O';
  var painting = false;
  var printTab = 'form';

  function isPrintPage() {
    return /print-document/i.test(location.pathname || '');
  }

  function ensurePrintPageStyles() {
    var inv = document.getElementById('honda-print-page-invoice');
    var auth = document.getElementById('honda-print-page-authority');
    if (!inv) {
      inv = document.createElement('style');
      inv.id = 'honda-print-page-invoice';
      inv.textContent = '@page{size:A4 portrait;margin:0;}';
      document.head.appendChild(inv);
    }
    if (!auth) {
      auth = document.createElement('style');
      auth.id = 'honda-print-page-authority';
      auth.textContent = '@page{size:210mm 11.7in;margin:0;}';
      document.head.appendChild(auth);
    }
    return { inv: inv, auth: auth };
  }

  function applyPrintPaperSize(sheet) {
    var styles = ensurePrintPageStyles();
    if (sheet === 'authority') {
      styles.inv.setAttribute('media', 'not all');
      styles.auth.setAttribute('media', 'print');
    } else {
      styles.auth.setAttribute('media', 'not all');
      styles.inv.setAttribute('media', 'print');
    }
  }

  function currentPrintSheet() {
    var attr = document.body.getAttribute('data-print-sheet');
    if (attr === 'authority' || attr === 'invoice') return attr;
    var on = document.querySelector('[data-print-tab].is-on, .print-doc-tabs > button.is-on');
    if (on && /authority/i.test((on.getAttribute('data-print-tab') || on.textContent || ''))) return 'authority';
    return 'invoice';
  }

  function printAuthorityCustomPage(origPrint) {
    var sheet = document.getElementById('honda-authority-print');
    if (!sheet) {
      applyPrintPaperSize('authority');
      window.setTimeout(origPrint, 80);
      return;
    }
    applyPrintPaperSize('authority');
    var old = document.getElementById('honda-authority-print-frame');
    if (old) old.remove();
    var iframe = document.createElement('iframe');
    iframe.id = 'honda-authority-print-frame';
    iframe.setAttribute('title', 'Authority letter');
    iframe.style.cssText = 'position:fixed;left:-12000px;top:0;width:210mm;height:11.7in;border:0;';
    document.body.appendChild(iframe);
    var cssLink = document.querySelector('link[href*="honda-invoice-print"]');
    var cssHref = cssLink ? cssLink.getAttribute('href') : '/static/spa/honda-invoice-print.css';
    var doc = iframe.contentDocument;
    doc.open();
    doc.write(
      '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Authority letter</title>' +
      '<link rel="stylesheet" href="' + cssHref + '">' +
      '<style>@page{size:210mm 11.7in;margin:0;}' +
      'html,body{margin:0;padding:0;background:#fff;}' +
      '#honda-authority-print{position:absolute;left:0;top:0;width:210mm;height:11.7in;margin:0;box-shadow:none;overflow:visible;background:transparent;}' +
      '#honda-authority-print .hp-value{text-transform:uppercase!important;}' +
      '#honda-authority-print .hp-value.hp-off,#honda-authority-print .hp-value.hp-off *{display:none!important;visibility:hidden!important;}' +
      '</style></head><body data-print-sheet="authority"></body></html>'
    );
    doc.close();
    function cleanup() {
      window.setTimeout(function () {
        if (iframe.parentNode) iframe.remove();
        applyPrintPaperSize('invoice');
      }, 400);
    }
    function runPrint() {
      try {
        iframe.contentWindow.addEventListener('afterprint', cleanup);
      } catch (err) { /* ignore */ }
      iframe.contentWindow.focus();
      iframe.contentWindow.print();
      window.setTimeout(cleanup, 120000);
    }
    function go() {
      doc.body.innerHTML = '';
      doc.body.appendChild(sheet.cloneNode(true));
      if (doc.fonts && doc.fonts.ready) {
        doc.fonts.ready.then(function () { window.setTimeout(runPrint, 50); }).catch(runPrint);
      } else {
        window.setTimeout(runPrint, 200);
      }
    }
    window.setTimeout(go, 80);
  }

  function bindPrintPaperSize() {
    if (!isPrintPage() || window.__hondaPrintPaperBound) return;
    window.__hondaPrintPaperBound = true;
    ensurePrintPageStyles();
    applyPrintPaperSize('invoice');
    var origPrint = window.print.bind(window);
    window.print = function () {
      var sheet = currentPrintSheet();
      document.body.setAttribute('data-print-sheet', sheet);
      if (sheet === 'authority') {
        printAuthorityCustomPage(origPrint);
        return;
      }
      applyPrintPaperSize('invoice');
      origPrint();
    };
    window.addEventListener('afterprint', function () {
      applyPrintPaperSize('invoice');
    });
  }

  function isLookupUrl(url) {
    var s = String(url || '');
    return s.indexOf('print-document') !== -1 && s.indexOf('/chassis') === -1;
  }

  function clean(value) {
    var text = String(value || '').trim();
    if (!text || /^n\/a$/i.test(text) || text === '—') return '';
    return text;
  }

  function hasUrdu(value) {
    return /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/.test(String(value || ''));
  }

  function usableFather(value) {
    var text = clean(value);
    if (!text) return '';
    if (/date\s*of\s*birth|age\s*group|father\s*\/?\s*husband|^s\/o$|^d\/o$|^w\/o$/i.test(text)) return '';
    if (hasUrdu(text)) return text;
    var letters = (text.match(/[A-Za-z]/g) || []).length;
    if (letters < 3) return '';
    return text;
  }

  function relationWord() {
    if (!(hasUrdu(last.buyer) || hasUrdu(last.father))) return relation;
    if (relation === 'D/O') return 'بنت';
    if (relation === 'W/O') return 'زوجہ';
    return 'ولد';
  }

  function buyerLine() {
    var name = clean(last.buyer);
    var father = clean(last.father);
    if (!name) return '—';
    if (!father) return name;
    return name + ' ' + relationWord() + ' ' + father;
  }

  function setDir(el, urdu) {
    if (!el) return;
    el.setAttribute('dir', urdu ? 'rtl' : 'ltr');
  }

  function applyUrduFont(el, urdu) {
    if (!el) return;
    var keepSize = el.style.fontSize;
    var fam = String(el.style.fontFamily || '').replace(/['"]/g, '').toLowerCase();
    var isJameel = fam.indexOf('jameel noori nastaleeq') !== -1;
    var isDefault = !fam || fam.indexOf('arial') === 0;
    if (urdu) {
      if (isDefault || isJameel) el.style.fontFamily = '"Jameel Noori Nastaleeq", serif';
    } else if (isJameel) {
      el.style.fontFamily = '';
    }
    if (keepSize) el.style.fontSize = keepSize;
  }

  function applyNameAddressDir() {
    var nameUrdu = hasUrdu(last.buyer) || hasUrdu(last.father);
    var addrUrdu = hasUrdu(last.address);
    var nameInput = document.querySelector('[data-print-name], input[aria-label="Name"]');
    var addrInput = document.querySelector('[data-print-address], [data-address-shortcode]');
    setDir(nameInput, hasUrdu(last.buyer));
    setDir(addrInput, addrUrdu);
    applyUrduFont(nameInput, hasUrdu(last.buyer));
    applyUrduFont(addrInput, addrUrdu);
    ['name', 'addr'].forEach(function (key) {
      var node = document.querySelector('#honda-invoice-print [data-hp-key="' + key + '"]');
      var urdu = key === 'name' ? nameUrdu : addrUrdu;
      setDir(node, urdu);
      applyUrduFont(node, urdu);
    });
    ['nameTop', 'nameBot', 'addrTop', 'addrBot'].forEach(function (key) {
      var node = document.querySelector('#honda-authority-print [data-hp-key="' + key + '"]');
      var urdu = key.indexOf('name') === 0 ? nameUrdu : addrUrdu;
      setDir(node, urdu);
      applyUrduFont(node, urdu);
    });
    window.dispatchEvent(new CustomEvent('honda-sheet-ready'));
    window.dispatchEvent(new CustomEvent('honda-authority-ready'));
  }

  function parseBody(raw) {
    if (!raw) return null;
    try {
      return typeof raw === 'string' ? JSON.parse(raw) : raw;
    } catch (e) {
      return null;
    }
  }

  function capture(data) {
    if (!data || typeof data !== 'object') return;
    if (!(data.buyer || data.invoice_number || data.father_name)) return;
    last.buyer = data.buyer || '';
    last.father = usableFather(data.father_name);
    last.address = data.address || '';
    last.color = data.color || '';
    last.year = data.year || '';
    last.invoice_number = data.invoice_number || '';
    last.datetime = data.datetime || '';
    last.date = fmtDate(data.datetime);
    last.chassis = data.chassis || '';
    last.engine = data.engine || '';
    last.model = data.model || '';
    last.sale_value = data.sale_value != null ? data.sale_value : '';
    last.tax = data.tax_charged != null ? data.tax_charged : '';
    last.further_tax = data.further_tax != null ? data.further_tax : '';
    last.total = data.total != null ? data.total : '';
    last.fbr = data.fbr_invoice_number || '';
    last.qr = data.qr_code_base64 || '';
    last.serial = data.serial_number || data.invoice_number || '';
    last.dealer = (data.organization && data.organization.name) || '';
    showYear = false;
    printTab = 'form';
    window.setTimeout(paint, 30);
    window.setTimeout(paint, 200);
    window.setTimeout(paint, 600);
    window.setTimeout(buildHondaSheet, 80);
    window.setTimeout(buildHondaSheet, 400);
    window.setTimeout(buildAuthoritySheet, 90);
    window.setTimeout(buildAuthoritySheet, 420);
    window.setTimeout(ensurePrintTabs, 120);
    window.setTimeout(ensurePrintTabs, 500);
  }

  function resultDl() {
    var dls = document.querySelectorAll('dl');
    for (var i = 0; i < dls.length; i += 1) {
      var text = dls[i].textContent || '';
      if (/Chassis/i.test(text) && /(Buyer|Father \/ Husband|\bName\b)/i.test(text)) return dls[i];
    }
    return null;
  }

  function hasColorField(dl) {
    var dts = dl.querySelectorAll('dt');
    for (var i = 0; i < dts.length; i += 1) {
      if ((dts[i].textContent || '').trim() === 'Color') return true;
    }
    return false;
  }

  function paintColor(dl) {
    if (hasColorField(dl)) {
      var colorEl = dl.querySelector('[data-print-color-value]');
      if (colorEl) colorEl.textContent = clean(last.color) || '—';
      return;
    }
    var dts = dl.querySelectorAll('dt');
    var after = null;
    for (var i = 0; i < dts.length; i += 1) {
      var label = (dts[i].textContent || '').trim();
      if (label === 'Engine' || label === 'Chassis') after = dts[i].parentNode;
      if (label === 'Engine') break;
    }
    var colorWrap = document.createElement('div');
    colorWrap.setAttribute('data-print-color', '1');
    colorWrap.innerHTML = '<dt class="text-gray-500">Color</dt><dd class="font-semibold" data-print-color-value></dd>';
    colorWrap.querySelector('[data-print-color-value]').textContent = clean(last.color) || '—';
    if (after && after.nextSibling) dl.insertBefore(colorWrap, after.nextSibling);
    else if (after) dl.appendChild(colorWrap);
    else dl.appendChild(colorWrap);
  }

  function fieldOf(dl, label) {
    var dts = dl.querySelectorAll('dt');
    for (var i = 0; i < dts.length; i += 1) {
      var text = (dts[i].textContent || '').trim();
      if (text === label || (label === 'Name' && text === 'Buyer')) return dts[i].parentNode;
    }
    return null;
  }

  function bindEdit(el, field) {
    if (!el || el.__printBound) return;
    el.__printBound = true;
    el.addEventListener('input', function () {
      if (field === 'relation') {
        relation = el.value || 'S/O';
      } else {
        last[field] = el.value;
      }
      updatePadFields();
    });
  }

  function setEditValue(el, value) {
    if (!el) return;
    if (document.activeElement === el) return;
    var next = value == null ? '' : String(value);
    if (el.value !== next) el.value = next;
  }

  function ensureInput(dd, attr, field, multiline) {
    var el = dd.querySelector('[' + attr + ']');
    if (!el) {
      el = document.createElement(multiline ? 'textarea' : 'input');
      el.setAttribute(attr, '1');
      el.className = 'print-edit-input' + (multiline ? ' print-edit-area' : '');
      if (!multiline) el.type = 'text';
      else el.rows = 2;
      dd.innerHTML = '';
      dd.appendChild(el);
      bindEdit(el, field);
    }
    setEditValue(el, last[field] || '');
    return el;
  }

  function bindYearField(dl) {
    if (!dl) return;
    var yearRow = fieldOf(dl, 'Year');
    if (!yearRow) {
      yearRow = document.createElement('div');
      yearRow.setAttribute('data-print-year-row', '1');
      yearRow.innerHTML = '<dt class="text-gray-500">Year</dt><dd></dd>';
      var dateRow = fieldOf(dl, 'Date');
      if (dateRow && dateRow.nextSibling) dl.insertBefore(yearRow, dateRow.nextSibling);
      else if (dateRow) dl.appendChild(yearRow);
      else dl.appendChild(yearRow);
    }
    var yearDd = yearRow.querySelector('dd');
    if (!yearDd) return;
    var yearInp = yearDd.querySelector('input, textarea');
    if (yearInp) {
      bindEdit(yearInp, 'year');
      setEditValue(yearInp, last.year || '');
      return;
    }
    ensureInput(yearDd, 'data-print-year', 'year', false);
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

  function setPadPlain(el, next) {
    if (!el) return;
    if (el.classList && (el.classList.contains('hp-qr') || el.classList.contains('hp-fbr-logo'))) return;
    var want = String(next == null ? '' : next).toUpperCase();
    var have = String(el.textContent || '');
    if (have.trim().toUpperCase() === want.trim()) {
      uppercaseTextNodes(el);
      return;
    }
    el.textContent = want;
  }

  function updatePadFields() {
    var sheet = document.getElementById('honda-invoice-print');
    if (!sheet) return;
    if (!sheet.querySelector('[data-hp-key="fbrLogo"]')) {
      var logo = document.createElement('span');
      logo.className = 'hp-value hp-fbr-logo';
      logo.setAttribute('data-hp-key', 'fbrLogo');
      logo.innerHTML = '<img src="/static/spa/fbr-pos-logo.png" alt="FBR POS">';
      sheet.insertBefore(logo, sheet.firstChild);
      window.dispatchEvent(new CustomEvent('honda-sheet-ready'));
    }
    var amts = invoiceAmounts();
    var invMap = {
      name: buyerLine() === '—' ? '' : buyerLine(),
      addr: clean(last.address),
      date: clean(last.date) || fmtDate(last.datetime),
      model: clean(last.year),
      engine: clean(last.engine),
      chassis: clean(last.chassis),
      color: clean(last.color),
      moto: motorcycleShort(last.model, last.color),
      fbr: clean(last.fbr),
      no: last.invoice_number,
      excl: money(amts.sale),
      st: money(amts.tax),
      nev: money(amts.nev),
      incl: money(amts.incl),
      totIncl: money(amts.incl),
    };
    Object.keys(invMap).forEach(function (key) {
      setPadPlain(sheet.querySelector('[data-hp-key="' + key + '"]'), invMap[key]);
    });
    var al = document.getElementById('honda-authority-print');
    if (al) {
      ['sno', 'modelTop', 'dealerBot', 'modelBot', 'ccTop', 'ccBot'].forEach(function (key) {
        var drop = al.querySelector('[data-hp-key="' + key + '"]');
        if (drop) drop.remove();
      });
      var map = {
        dateTop: clean(last.date) || fmtDate(last.datetime),
        dateBot: clean(last.date) || fmtDate(last.datetime),
        yearTop: last.year,
        yearBot: last.year,
        nameTop: buyerLine() === '—' ? '' : buyerLine(),
        nameBot: buyerLine() === '—' ? '' : buyerLine(),
        addrTop: last.address,
        addrBot: last.address,
      };
      Object.keys(map).forEach(function (key) {
        var node = al.querySelector('[data-hp-key="' + key + '"]');
        if (!node) return;
        setPadPlain(node, clean(map[key]));
      });
      applyAuthorityYear();
    }
    applyNameAddressDir();
  }

  function paint() {
    if (painting || !isPrintPage()) return;
    var dl = resultDl();
    if (!dl) return;
    painting = true;
    try {
      var vueExtras = !!document.querySelector('[data-print-extra="vue"]');
      paintColor(dl);
      if (!vueExtras) {
        var nameRow = fieldOf(dl, 'Name') || fieldOf(dl, 'Buyer');
        if (nameRow) {
          var nameDt = nameRow.querySelector('dt');
          if (nameDt) nameDt.textContent = 'Name';
          var nameDd = nameRow.querySelector('dd');
          if (nameDd) ensureInput(nameDd, 'data-print-name', 'buyer', false);
        }
        if (!dl.querySelector('[data-print-extra="1"]')) {
          var fatherWrap = document.createElement('div');
          fatherWrap.setAttribute('data-print-extra', '1');
          fatherWrap.innerHTML = [
            '<dt class="text-gray-500">Father / Husband</dt>',
            '<dd class="font-semibold flex flex-wrap items-center gap-2">',
            '<select data-print-relation class="print-edit-input print-edit-select">',
            '<option value="S/O">S/O</option><option value="D/O">D/O</option><option value="W/O">W/O</option>',
            '</select>',
            '<input type="text" data-print-father class="print-edit-input flex-1 min-w-[12rem]" />',
            '</dd>',
          ].join('');
          var addrWrap = document.createElement('div');
          addrWrap.setAttribute('data-print-extra', '1');
          addrWrap.className = 'md:col-span-2';
          addrWrap.innerHTML = '<dt class="text-gray-500">Address</dt><dd><textarea rows="2" data-print-address data-address-shortcode="1" class="print-edit-input print-edit-area uppercase" placeholder="Type KT, then press Space or Enter"></textarea></dd>';
          var insertBeforeEl = dl.children[2] || null;
          dl.insertBefore(fatherWrap, insertBeforeEl);
          dl.insertBefore(addrWrap, insertBeforeEl);
          bindEdit(fatherWrap.querySelector('[data-print-relation]'), 'relation');
          bindEdit(fatherWrap.querySelector('[data-print-father]'), 'father');
          bindEdit(addrWrap.querySelector('[data-print-address]'), 'address');
        }
        var dateRow = fieldOf(dl, 'Date');
        if (dateRow) {
          var dateDd = dateRow.querySelector('dd');
          if (dateDd) ensureInput(dateDd, 'data-print-date', 'date', false);
        }
        var fatherEl = dl.querySelector('[data-print-father]');
        var addrEl = dl.querySelector('[data-print-address]');
        var relEl = dl.querySelector('[data-print-relation]');
        setEditValue(fatherEl, last.father || '');
        setEditValue(addrEl, last.address || '');
        if (relEl && document.activeElement !== relEl) relEl.value = relation;
      }
      bindYearField(dl);
      loadShortcodes();
      paintQr(dl);
      ensureAuthorityButton();
      ensureAuthorityYearToggle();
      updatePadFields();
      applyNameAddressDir();
      ensurePrintTabs();
    } finally {
      painting = false;
    }
  }

  function paintQr(dl) {
    if (!dl) return;
    var card = dl.parentNode;
    if (!card) return;
    if (card.querySelector('[data-print-qr="vue"]')) return;
    var box = card.querySelector('[data-print-qr="1"]');
    if (!box) {
      box = document.createElement('div');
      box.setAttribute('data-print-qr', '1');
      box.className = 'mb-6 flex flex-wrap items-start gap-6';
      box.innerHTML = [
        '<div class="text-center">',
        '<p class="text-gray-500 text-sm font-semibold mb-2">FBR Generated ID QR Code</p>',
        '<img data-print-qr-img alt="FBR invoice QR code" class="object-contain border rounded-lg p-1 bg-white mx-auto" style="width:1in;height:1in" />',
        '<p class="font-semibold font-mono text-sm mt-2 max-w-[12rem] break-all mx-auto" data-print-fbr></p>',
        '</div>',
      ].join('');
      card.insertBefore(box, dl);
    }
    var img = box.querySelector('[data-print-qr-img]');
    var fbrEl = box.querySelector('[data-print-fbr]');
    if (img) {
      if (last.qr) {
        img.src = 'data:image/png;base64,' + last.qr;
        img.style.display = '';
      } else {
        img.removeAttribute('src');
        img.style.display = 'none';
      }
    }
    if (fbrEl) fbrEl.textContent = clean(last.fbr) || '—';
    var dts = dl.querySelectorAll('dt');
    var fbrRow = null;
    for (var i = 0; i < dts.length; i += 1) {
      if ((dts[i].textContent || '').trim() === 'FBR Invoice Number') {
        fbrRow = dts[i].parentNode;
        break;
      }
    }
    if (!fbrRow) {
      fbrRow = document.createElement('div');
      fbrRow.setAttribute('data-print-fbr-row', '1');
      fbrRow.innerHTML = '<dt class="text-gray-500">FBR Invoice Number</dt><dd class="font-semibold font-mono break-all" data-print-fbr-dl></dd>';
      var after = null;
      for (var j = 0; j < dts.length; j += 1) {
        if ((dts[j].textContent || '').trim() === 'Model') after = dts[j].parentNode;
      }
      if (after && after.nextSibling) dl.insertBefore(fbrRow, after.nextSibling);
      else if (after) dl.appendChild(fbrRow);
      else dl.appendChild(fbrRow);
    }
    var fbrDl = fbrRow.querySelector('[data-print-fbr-dl]');
    if (fbrDl) fbrDl.textContent = clean(last.fbr) || '—';
  }

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (ch) {
      return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch];
    });
  }

  function money(n) {
    var v = Number(n);
    if (!isFinite(v)) return '';
    return v.toLocaleString('en-PK', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function fmtDate(raw) {
    if (!raw) return '';
    var dt = new Date(raw);
    if (isNaN(dt.getTime())) {
      var match = String(raw).match(/^(\d{4})-(\d{2})-(\d{2})/);
      if (match) return match[3] + '-' + match[2] + '-' + match[1];
      return String(raw);
    }
    var dd = String(dt.getDate()).padStart(2, '0');
    var mm = String(dt.getMonth() + 1).padStart(2, '0');
    return dd + '-' + mm + '-' + dt.getFullYear();
  }

  function modelColor() {
    var model = motorcycleShort(last.model, last.color);
    var col = clean(last.color);
    if (model && col && model.toUpperCase().indexOf(col.toUpperCase()) === -1) return (model + ' ' + col).trim();
    return model || col;
  }

  var showYear = false;

  function setAuthorityShowYear(on) {
    showYear = !!on;
    applyAuthorityYear();
  }

  function applyAuthorityYear() {
    var al = document.getElementById('honda-authority-print');
    if (!al) return;
    var on = !!showYear;
    ['yearTop', 'yearBot'].forEach(function (key) {
      var node = al.querySelector('[data-hp-key="' + key + '"]');
      if (!node) return;
      if (on) node.classList.remove('hp-off');
      else node.classList.add('hp-off');
    });
    var box = document.querySelector('[data-authority-show-year]');
    if (box && document.activeElement !== box) box.checked = on;
  }

  function bindAuthorityYearToggle(box) {
    if (!box || box.__bound) return;
    box.__bound = true;
    box.checked = !!showYear;
    box.addEventListener('change', function () {
      setAuthorityShowYear(box.checked);
      window.dispatchEvent(new CustomEvent('honda-authority-ready'));
    });
  }

  function printButtonsHost() {
    return document.querySelector('.print-doc-tabs-print');
  }

  function authorityPrintButton(host) {
    if (!host) return null;
    var marked = host.querySelector('[data-print-tab-print-btn="authority"]');
    if (marked) return marked;
    var buttons = host.querySelectorAll('button');
    for (var i = 0; i < buttons.length; i += 1) {
      if (/Print Authority letter/i.test((buttons[i].textContent || '').replace(/\s+/g, ' '))) return buttons[i];
    }
    return buttons.length ? buttons[buttons.length - 1] : null;
  }

  function ensureAuthorityYearToggle() {
    var host = printButtonsHost();
    var wrap = document.getElementById('honda-authority-preview-wrap');
    var box = document.querySelector('[data-authority-show-year]');
    var label = box && box.closest('label');
    if (!host) {
      if (!wrap) return;
      if (!box) {
        var hint = wrap.querySelector('.honda-print-hint');
        label = document.createElement('label');
        label.className = 'honda-print-hint honda-authority-opt print:hidden';
        label.innerHTML = '<input type="checkbox" data-authority-show-year> Show year';
        if (hint && hint.nextSibling) hint.parentNode.insertBefore(label, hint.nextSibling);
        else if (hint) hint.parentNode.appendChild(label);
        else wrap.insertBefore(label, wrap.firstChild);
        box = label.querySelector('input');
      }
      bindAuthorityYearToggle(box);
      return;
    }
    if (!label) {
      label = document.createElement('label');
      label.className = 'honda-authority-opt print:hidden';
      label.innerHTML = '<input type="checkbox" data-authority-show-year> Show year';
      box = label.querySelector('input');
    } else {
      label.classList.remove('honda-print-hint');
      label.classList.add('honda-authority-opt', 'print:hidden');
    }
    var authorityBtn = authorityPrintButton(host);
    if (label.parentNode !== host || (authorityBtn && label.nextElementSibling !== authorityBtn)) {
      if (authorityBtn) host.insertBefore(label, authorityBtn);
      else host.appendChild(label);
    }
    bindAuthorityYearToggle(box);
  }

  function motorcycleShort(model, color) {
    var text = String(model || '').trim();
    text = text.replace(/^honda\s+motorcycle\s*:?\s*/i, '');
    var col = String(color || '').trim();
    if (col) {
      var escaped = col.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      text = text.replace(new RegExp('\\s+' + escaped + '\\s*$', 'i'), '');
    }
    return text.trim();
  }

  function nevLevy(sale) {
    var v = Number(sale);
    if (!isFinite(v)) return 0;
    return Math.round(v * 0.01 * 100) / 100;
  }

  function invoiceAmounts() {
    var sale = Number(last.sale_value || 0);
    var tax = Number(last.tax || 0);
    var nev;
    if (last.further_tax !== '' && last.further_tax != null && isFinite(Number(last.further_tax))) {
      nev = Number(last.further_tax);
    } else {
      nev = nevLevy(sale);
    }
    var incl;
    if (last.total !== '' && last.total != null && isFinite(Number(last.total)) && Number(last.total) > 0) {
      incl = Number(last.total);
    } else {
      incl = sale + tax + nev;
    }
    return { sale: sale, tax: tax, nev: nev, incl: incl };
  }

  function setPrintTab(tab) {
    printTab = tab === 'invoice' || tab === 'authority' ? tab : 'form';
    var root = document.querySelector('[data-print-tabs]');
    if (!root) return;
    var buttons = root.querySelectorAll('[data-print-tab]');
    for (var i = 0; i < buttons.length; i += 1) {
      buttons[i].classList.toggle('is-on', buttons[i].getAttribute('data-print-tab') === printTab);
    }
    var panels = document.querySelectorAll('[data-print-tab-panel]');
    for (var j = 0; j < panels.length; j += 1) {
      var on = panels[j].getAttribute('data-print-tab-panel') === printTab;
      panels[j].classList.toggle('is-on', on);
      panels[j].style.display = on ? '' : 'none';
    }
    if (printTab === 'invoice') window.dispatchEvent(new CustomEvent('honda-sheet-ready'));
    if (printTab === 'authority') window.dispatchEvent(new CustomEvent('honda-authority-ready'));
  }

  function findPrintButtons() {
    var honda = null;
    var authority = null;
    var buttons = document.querySelectorAll('button');
    for (var i = 0; i < buttons.length; i += 1) {
      var t = (buttons[i].textContent || '').replace(/\s+/g, ' ').trim();
      if (!honda && /Print Honda pad|Print Invoice/i.test(t)) honda = buttons[i];
      if (!authority && /Print Authority letter/i.test(t)) authority = buttons[i];
    }
    return { honda: honda, authority: authority };
  }

  function relabelInvoicePrintButton() {
    var buttons = document.querySelectorAll('.print-doc-tabs-print button, [data-print-tab-print-btn="invoice"]');
    for (var i = 0; i < buttons.length; i += 1) {
      var t = (buttons[i].textContent || '').replace(/\s+/g, ' ').trim();
      if (/^Print Honda pad$/i.test(t)) {
        buttons[i].innerHTML = '<i class="fas fa-print mr-2"></i>Print Invoice';
      }
    }
  }

  function fixPadStyleHints() {
    function patch(sel, next) {
      var el = document.querySelector(sel);
      if (!el) return;
      var text = el.textContent || '';
      if (/those styles stay until you change them/i.test(text)) return;
      el.textContent = next;
    }
    patch(
      '#honda-print-preview-wrap > p.honda-print-hint',
      'Edit name, father, address, or date above if needed. Layout is locked so fields cannot be dragged by accident. Unlock layout to reposition, then lock again. Click any pad value to set size, color, and font; those styles stay until you change them. Highlight part of the name or address to style only that text. Then print (A4, 100%, no margins).'
    );
    patch(
      '#honda-authority-preview-wrap > p.honda-print-hint',
      'Authority letter pad. Layout is locked so fields cannot be dragged by accident. Unlock layout to reposition, then lock again. Click any pad value to set size, color, and font; those styles stay until you change them. Highlight part of the name or address to style only that text. Year is optional. Then print (210 mm × 11.7 in, 100%, no margins).'
    );
  }

  function fixAuthorityPrintHint() {
    var wrap = document.getElementById('honda-authority-preview-wrap');
    if (!wrap) return;
    var hints = wrap.querySelectorAll('p.honda-print-hint');
    for (var i = 0; i < hints.length; i += 1) {
      var text = hints[i].textContent || '';
      if (!/A4/i.test(text)) continue;
      hints[i].textContent = text.replace(/\(A4,\s*100%,\s*no margins\)/ig, '(210 mm × 11.7 in, 100%, no margins)');
    }
  }

  function ensurePrintTabs() {
    if (!isPrintPage() || !last.invoice_number) return;
    if (document.querySelector('[data-print-tabs="vue"]')) {
      var vueBar = document.querySelector('[data-print-tabs="vue"] .print-doc-tabs');
      if (vueBar) {
        var vueBtns = vueBar.querySelectorAll(':scope > button');
        var names = ['form', 'invoice', 'authority'];
        for (var t = 0; t < vueBtns.length && t < names.length; t += 1) {
          if (!vueBtns[t].getAttribute('data-print-tab')) vueBtns[t].setAttribute('data-print-tab', names[t]);
        }
      }
      relabelInvoicePrintButton();
      ensureAuthorityYearToggle();
      fixAuthorityPrintHint();
      fixPadStyleHints();
      return;
    }
    var card = document.querySelector('.print\\:shadow-none');
    if (!card) return;
    var parent = card.parentNode;
    if (!parent) return;
    var bar = document.querySelector('[data-print-tabs="js"]');
    if (!bar) {
      bar = document.createElement('div');
      bar.setAttribute('data-print-tabs', 'js');
      bar.className = 'print-doc-tabs';
      bar.innerHTML = [
        '<button type="button" data-print-tab="form">Form</button>',
        '<button type="button" data-print-tab="invoice">Invoice</button>',
        '<button type="button" data-print-tab="authority">Authority letter</button>',
        '<span class="print-doc-tabs-print">',
        '<button type="button" class="px-4 py-2 border rounded-lg" data-print-tab-print-btn="invoice"><i class="fas fa-print mr-2"></i>Print Invoice</button>',
        '<label class="honda-authority-opt print:hidden"><input type="checkbox" data-authority-show-year> Show year</label>',
        '<button type="button" class="px-4 py-2 border rounded-lg" data-print-tab-print-btn="authority"><i class="fas fa-print mr-2"></i>Print Authority letter</button>',
        '</span>',
      ].join('');
      bar.addEventListener('click', function (event) {
        var tabBtn = event.target.closest('[data-print-tab]');
        if (tabBtn) {
          setPrintTab(tabBtn.getAttribute('data-print-tab'));
          return;
        }
        var printBtn = event.target.closest('[data-print-tab-print-btn]');
        if (!printBtn) return;
        document.body.setAttribute(
          'data-print-sheet',
          printBtn.getAttribute('data-print-tab-print-btn') === 'authority' ? 'authority' : 'invoice'
        );
        window.print();
      });
      parent.insertBefore(bar, card);
    }
    card.setAttribute('data-print-tab-panel', 'form');
    var invoiceWrap = document.getElementById('honda-print-preview-wrap');
    var authorityWrap = document.getElementById('honda-authority-preview-wrap');
    if (invoiceWrap) invoiceWrap.setAttribute('data-print-tab-panel', 'invoice');
    if (authorityWrap) authorityWrap.setAttribute('data-print-tab-panel', 'authority');
    var found = findPrintButtons();
    if (found.honda && !found.honda.hasAttribute('data-print-tab-print-btn')) found.honda.style.display = 'none';
    if (found.authority && !found.authority.hasAttribute('data-print-tab-print-btn')) found.authority.style.display = 'none';
    var cardButtons = card.querySelectorAll('button');
    for (var b = 0; b < cardButtons.length; b += 1) {
      if (cardButtons[b].hasAttribute('data-print-tab-print-btn')) continue;
      var label = (cardButtons[b].textContent || '').replace(/\s+/g, ' ').trim();
      if (/^Print( Honda pad| Invoice)?$/i.test(label) || /Print Authority letter/i.test(label)) {
        cardButtons[b].style.display = 'none';
      }
    }
    ensureAuthorityYearToggle();
    fixAuthorityPrintHint();
    fixPadStyleHints();
    setPrintTab(printTab);
  }

  function buildHondaSheet() {
    if (!isPrintPage() || !last.invoice_number) return;
    if (document.querySelector('[data-honda-print="vue"]')) {
      ensurePrintTabs();
      return;
    }
    var wrap = document.getElementById('honda-print-preview-wrap');
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.id = 'honda-print-preview-wrap';
      wrap.className = 'honda-print-preview-wrap';
      wrap.setAttribute('data-print-tab-panel', 'invoice');
      wrap.innerHTML = '<p class="honda-print-hint">Edit name, father, address, or date above if needed. Layout is locked so fields cannot be dragged by accident. Unlock layout to reposition, then lock again. Click any pad value to set size, color, and font; those styles stay until you change them. Then print (A4, 100%, no margins).</p><div id="honda-invoice-print"></div>';
      var card = document.querySelector('.print\\:shadow-none');
      if (card && card.parentNode) card.parentNode.appendChild(wrap);
      else document.body.appendChild(wrap);
    }
    var amts = invoiceAmounts();
    var sale = amts.sale;
    var tax = amts.tax;
    var nev = amts.nev;
    var incl = amts.incl;
    var sheet = document.getElementById('honda-invoice-print');
    if (!sheet) return;
    sheet.innerHTML = [
      '<span class="hp-value hp-fbr-logo" data-hp-key="fbrLogo"><img src="/static/spa/fbr-pos-logo.png" alt="FBR POS"></span>',
      '<span class="hp-value hp-qr" data-hp-key="qr">' + (last.qr ? '<img src="data:image/png;base64,' + last.qr + '" alt="">' : '') + '</span>',
      '<span class="hp-value hp-fbr hp-wrap" data-hp-key="fbr">' + esc(clean(last.fbr)) + '</span>',
      '<span class="hp-value hp-date" data-hp-key="date">' + esc(clean(last.date) || fmtDate(last.datetime)) + '</span>',
      '<span class="hp-value hp-no" data-hp-key="no">' + esc(last.invoice_number) + '</span>',
      '<span class="hp-value hp-name" data-hp-key="name">' + esc(buyerLine()) + '</span>',
      '<span class="hp-value hp-addr hp-wrap" data-hp-key="addr">' + esc(clean(last.address)) + '</span>',
      '<span class="hp-value hp-moto" data-hp-key="moto">' + esc(motorcycleShort(last.model, last.color)) + '</span>',
      '<span class="hp-value hp-engine" data-hp-key="engine">' + esc(clean(last.engine)) + '</span>',
      '<span class="hp-value hp-chassis" data-hp-key="chassis">' + esc(clean(last.chassis)) + '</span>',
      '<span class="hp-value hp-model" data-hp-key="model">' + esc(clean(last.year)) + '</span>',
      '<span class="hp-value hp-color" data-hp-key="color">' + esc(clean(last.color)) + '</span>',
      '<span class="hp-value hp-reg" data-hp-key="reg"></span>',
      '<span class="hp-value hp-excl" data-hp-key="excl">' + esc(money(sale)) + '</span>',
      '<span class="hp-value hp-st" data-hp-key="st">' + esc(money(tax)) + '</span>',
      '<span class="hp-value hp-nev" data-hp-key="nev">' + esc(money(nev)) + '</span>',
      '<span class="hp-value hp-incl" data-hp-key="incl">' + esc(money(incl)) + '</span>',
      '<span class="hp-value hp-tot-incl" data-hp-key="totIncl">' + esc(money(incl)) + '</span>',
    ].join('');
    applyNameAddressDir();
    ensurePrintTabs();
    window.dispatchEvent(new CustomEvent('honda-sheet-ready'));
  }

  function ensureAuthorityButton() {
    if (document.querySelector('[data-print-tabs]')) return;
    if (document.querySelector('[data-print-authority-btn]')) return;
    var buttons = document.querySelectorAll('button');
    var hondaBtn = null;
    for (var i = 0; i < buttons.length; i += 1) {
      if (/Print Honda pad|Print Invoice|Print\s*$/i.test((buttons[i].textContent || '').trim())) {
        hondaBtn = buttons[i];
        break;
      }
    }
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.setAttribute('data-print-authority-btn', '1');
    btn.className = 'px-4 py-2 border rounded-lg';
    btn.innerHTML = '<i class="fas fa-print mr-2"></i>Print Authority letter';
    btn.addEventListener('click', function () {
      document.body.setAttribute('data-print-sheet', 'authority');
      window.print();
    });
    if (hondaBtn && hondaBtn.parentNode) {
      hondaBtn.addEventListener('click', function () {
        document.body.setAttribute('data-print-sheet', 'invoice');
      }, true);
      hondaBtn.parentNode.appendChild(btn);
    }
    ensurePrintTabs();
  }

  function buildAuthoritySheet() {
    if (!isPrintPage() || !last.invoice_number) return;
    if (document.querySelector('[data-honda-authority="vue"]')) {
      ensurePrintTabs();
      return;
    }
    var wrap = document.getElementById('honda-authority-preview-wrap');
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.id = 'honda-authority-preview-wrap';
      wrap.className = 'honda-print-preview-wrap';
      wrap.setAttribute('data-print-tab-panel', 'authority');
      wrap.innerHTML = '<p class="honda-print-hint">Authority letter pad. Layout is locked so fields cannot be dragged by accident. Unlock layout to reposition, then lock again. Click any pad value to set size, color, and font; those styles stay until you change them. Year is optional. Then print (210 mm × 11.7 in, 100%, no margins).</p><div id="honda-authority-print"></div>';
      var invoiceWrap = document.getElementById('honda-print-preview-wrap');
      if (invoiceWrap && invoiceWrap.parentNode) invoiceWrap.parentNode.appendChild(wrap);
      else document.body.appendChild(wrap);
    }
    var sheet = document.getElementById('honda-authority-print');
    if (!sheet) return;
    var name = buyerLine() === '—' ? '' : buyerLine();
    var date = clean(last.date) || fmtDate(last.datetime);
    sheet.innerHTML = [
      '<span class="hp-value" data-hp-key="dateTop">' + esc(date) + '</span>',
      '<span class="hp-value hp-off" data-hp-key="yearTop">' + esc(clean(last.year)) + '</span>',
      '<span class="hp-value" data-hp-key="nameTop">' + esc(name) + '</span>',
      '<span class="hp-value hp-wrap" data-hp-key="addrTop">' + esc(clean(last.address)) + '</span>',
      '<span class="hp-value" data-hp-key="dateBot">' + esc(date) + '</span>',
      '<span class="hp-value hp-off" data-hp-key="yearBot">' + esc(clean(last.year)) + '</span>',
      '<span class="hp-value" data-hp-key="nameBot">' + esc(name) + '</span>',
      '<span class="hp-value hp-wrap" data-hp-key="addrBot">' + esc(clean(last.address)) + '</span>',
    ].join('');
    ensureAuthorityYearToggle();
    applyAuthorityYear();
    applyNameAddressDir();
    ensureAuthorityButton();
    ensurePrintTabs();
    window.dispatchEvent(new CustomEvent('honda-authority-ready'));
  }

  var shortcodes = { KT: 'TEHSIL KAMALIA DISTRICT TOBA TEK SINGH' };
  var shortcodesLoaded = false;

  function loadShortcodes() {
    if (shortcodesLoaded) return;
    shortcodesLoaded = true;
    fetch('/api/v1/admin/address-shortcodes/', { credentials: 'same-origin' })
      .then(function (res) { return res.ok ? res.json() : null; })
      .then(function (data) {
        var next = { KT: 'TEHSIL KAMALIA DISTRICT TOBA TEK SINGH' };
        var map = data && data.shortcodes ? data.shortcodes : {};
        Object.keys(map).forEach(function (code) {
          var key = String(code || '').trim().toUpperCase();
          var value = String(map[code] || '').trim().toUpperCase();
          if (key && value) next[key] = value;
        });
        shortcodes = next;
      })
      .catch(function () { /* keep built-in KT */ });
  }

  function expandAddressShortcode(value, key) {
    var text = String(value || '').trim();
    if (!text) return null;
    var words = text.split(/\s+/);
    var lastRaw = words[words.length - 1].toUpperCase();
    var lastWord = lastRaw.replace(/,+$/, '');
    var expansion = shortcodes[lastWord];
    if (!expansion) return null;
    var prefix = words.slice(0, -1).join(' ');
    var next = prefix ? (prefix + ' ' + expansion) : expansion;
    if (lastRaw.slice(-1) === ',') next += ',';
    if (key === ' ') next += ' ';
    if (key === ',') {
      if (next.slice(-1) !== ',') next += ',';
      next += ' ';
    }
    return next.toUpperCase();
  }

  function isAddressField(el) {
    if (!el || !el.tagName) return false;
    if (!/^(INPUT|TEXTAREA)$/i.test(el.tagName)) return false;
    if (el.getAttribute('data-print-address') || el.getAttribute('data-address-shortcode')) return true;
    var aria = (el.getAttribute('aria-label') || '').toLowerCase();
    if (aria === 'address') return true;
    var wrap = el.closest('div');
    if (!wrap) return false;
    var dt = wrap.querySelector('dt');
    return !!(dt && (dt.textContent || '').trim() === 'Address');
  }

  document.addEventListener('keydown', function (event) {
    if (!isPrintPage()) return;
    if (event.isComposing) return;
    var el = event.target;
    if (!isAddressField(el)) return;
    var trigger = null;
    if (event.key === ' ' || event.code === 'Space') trigger = ' ';
    else if (event.key === ',') trigger = ',';
    else if (event.key === 'Enter' && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey) trigger = 'Enter';
    if (!trigger) return;
    var next = expandAddressShortcode(el.value, trigger);
    if (!next) return;
    event.preventDefault();
    event.stopPropagation();
    el.value = next;
    last.address = next;
    try { el.setSelectionRange(next.length, next.length); } catch (e) { /* ignore */ }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    updatePadFields();
  }, true);

  bindPrintPaperSize();
  loadShortcodes();

  if (!XMLHttpRequest.prototype.open.__printDocPatched) {
    var xhrOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
      this.__printLookup = isLookupUrl(url);
      return xhrOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.open.__printDocPatched = true;
    var xhrSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function () {
      if (this.__printLookup) {
        this.addEventListener('load', function () {
          if (this.status >= 200 && this.status < 300) capture(parseBody(this.responseText));
        });
      }
      return xhrSend.apply(this, arguments);
    };
  }
})();
