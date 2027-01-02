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
    authority_request_id: '',
  };
  var relation = 'S/O';
  var painting = false;
  var printTab = 'form';

  function isPrintPage() {
    return /print-document/i.test(location.pathname || '');
  }

  function hasPrintRecord() {
    return !!(last.chassis || last.invoice_number || last.buyer || last.father);
  }

  /* 210 mm × 11.7 in. Use millimetres only — mixed 210mm 11.7in makes Chrome emit a short second page. */
  var AUTH_PAGE_SIZE = '@page{size:210mm 297.18mm;margin:0;}';
  var INV_PAGE_SIZE = '@page{size:A4 portrait;margin:0;}';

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
      auth.textContent = AUTH_PAGE_SIZE;
      document.head.appendChild(auth);
    } else if ((auth.textContent || '').indexOf('11.7in') !== -1) {
      auth.textContent = AUTH_PAGE_SIZE;
    }
    return { inv: inv, auth: auth };
  }

  function applyPrintPaperSize(sheet) {
    var styles = ensurePrintPageStyles();
    if (sheet === 'authority') {
      styles.inv.setAttribute('media', 'not all');
      styles.auth.setAttribute('media', 'print');
    } else if (sheet === 'none') {
      styles.inv.setAttribute('media', 'not all');
      styles.auth.setAttribute('media', 'not all');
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

  function authorityCssHref() {
    var cssLink = document.querySelector('link[href*="honda-invoice-print"]');
    return cssLink ? cssLink.href : '/static/spa/honda-invoice-print.css';
  }

  function authorityPrintCss() {
    return AUTH_PAGE_SIZE +
      'html,body{margin:0;padding:0;width:210mm;height:297.18mm;background:#fff;overflow:hidden;}' +
      '#honda-authority-print{position:absolute;left:0;top:0;width:210mm;height:297.18mm;margin:0;box-shadow:none;overflow:hidden;background:transparent;}' +
      '#honda-authority-print .hp-chrome{display:none!important;}' +
      '#honda-authority-print .hp-value{position:absolute;text-transform:uppercase!important;}' +
      '#honda-authority-print .hp-value.hp-off,#honda-authority-print .hp-value.hp-off *{display:none!important;visibility:hidden!important;}' +
      '#hp-print-probe{position:absolute;left:0;top:0;width:1px;height:1px;overflow:hidden;opacity:0;pointer-events:none;}' +
      '@media print{#hp-print-probe{animation:hp-print-probe .01s linear forwards;}}' +
      '@keyframes hp-print-probe{0%{transform:translateX(0)}100%{transform:translateX(1px)}}';
  }

  function cloneAuthoritySheet(sheet, doc) {
    var clone = doc.importNode(sheet.cloneNode(true), true);
    var src = sheet.querySelectorAll('.hp-value');
    var dst = clone.querySelectorAll('.hp-value');
    var i;
    for (i = 0; i < src.length && i < dst.length; i += 1) {
      var cs = window.getComputedStyle(src[i]);
      dst[i].style.position = 'absolute';
      dst[i].style.left = src[i].style.left || cs.left;
      dst[i].style.top = src[i].style.top || cs.top;
      dst[i].style.width = src[i].style.width || cs.width;
      dst[i].style.maxWidth = src[i].style.maxWidth || cs.maxWidth;
      dst[i].style.fontSize = src[i].style.fontSize || cs.fontSize;
      dst[i].style.color = src[i].style.color || cs.color;
      dst[i].style.fontFamily = src[i].style.fontFamily || cs.fontFamily;
      dst[i].style.fontWeight = src[i].style.fontWeight || cs.fontWeight;
      dst[i].style.fontStyle = src[i].style.fontStyle || cs.fontStyle;
      dst[i].style.textAlign = cs.textAlign;
      dst[i].style.whiteSpace = cs.whiteSpace;
      dst[i].style.lineHeight = cs.lineHeight;
      dst[i].style.direction = cs.direction;
    }
    return clone;
  }

  function fillAuthorityPrintDoc(doc, sheet) {
    doc.open();
    doc.write(
      '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Authority letter</title>' +
      '<link rel="stylesheet" href="' + authorityCssHref() + '">' +
      '<style>' + authorityPrintCss() + '</style></head>' +
      '<body data-print-sheet="authority"></body></html>'
    );
    doc.close();
    doc.body.appendChild(cloneAuthoritySheet(sheet, doc));
    var probe = doc.createElement('div');
    probe.id = 'hp-print-probe';
    doc.body.appendChild(probe);
  }

  function watchPrintJob(win, onSent, onClosed) {
    if (!win) return;
    var first = 0;
    var last = 0;
    var hits = 0;
    var done = false;
    var mql = null;
    function note() {
      var now = Date.now();
      hits += 1;
      if (!first) first = now;
      last = now;
    }
    function onBefore() { note(); }
    function onMedia(e) { if (e && e.matches) note(); }
    function onAnim(e) {
      var t = e && e.target;
      if (t && t.id === 'hp-print-probe') note();
    }
    function sentJob(now) {
      now = now || Date.now();
      if (hits < 2) return false;
      if ((last - first) < 450) return false;
      if ((now - last) > 1500) return false;
      return true;
    }
    function detach() {
      try { win.removeEventListener('beforeprint', onBefore); } catch (e) { /* ignore */ }
      try { win.removeEventListener('afterprint', onAfter); } catch (e2) { /* ignore */ }
      try {
        if (win.document) win.document.removeEventListener('animationstart', onAnim, true);
      } catch (e3) { /* ignore */ }
      try {
        if (!mql) return;
        if (mql.removeEventListener) mql.removeEventListener('change', onMedia);
        else if (mql.removeListener) mql.removeListener(onMedia);
      } catch (e4) { /* ignore */ }
    }
    function finish() {
      if (done) return;
      done = true;
      var ok = sentJob();
      detach();
      if (onSent) onSent(ok);
      if (onClosed) onClosed();
    }
    function onAfter() { window.setTimeout(finish, 80); }
    try { win.addEventListener('beforeprint', onBefore); } catch (err) { /* ignore */ }
    try { win.addEventListener('afterprint', onAfter); } catch (err2) { /* ignore */ }
    try {
      if (win.document) win.document.addEventListener('animationstart', onAnim, true);
    } catch (err3) { /* ignore */ }
    try {
      mql = win.matchMedia && win.matchMedia('print');
      if (mql) {
        if (mql.addEventListener) mql.addEventListener('change', onMedia);
        else if (mql.addListener) mql.addListener(onMedia);
      }
    } catch (err4) { /* ignore */ }
  }

  function runAuthorityDocPrint(win, onDone, onPrinted) {
    var closed = false;
    function finish() {
      if (closed) return;
      closed = true;
      if (onDone) onDone();
    }
    watchPrintJob(win, onPrinted, finish);
    function go() {
      try { win.focus(); } catch (err) { /* ignore */ }
      try { win.print(); } catch (err2) { /* ignore */ }
      window.setTimeout(finish, 120000);
    }
    var doc = win.document;
    if (doc.fonts && doc.fonts.ready) {
      doc.fonts.ready.then(function () { window.setTimeout(go, 50); }).catch(go);
    } else {
      window.setTimeout(go, 200);
    }
  }

  function printAuthorityViaIframe(sheet) {
    var old = document.getElementById('honda-authority-print-frame');
    if (old) old.remove();
    document.documentElement.classList.add('hp-auth-print-only');
    applyPrintPaperSize('none');
    var iframe = document.createElement('iframe');
    iframe.id = 'honda-authority-print-frame';
    iframe.setAttribute('title', 'Authority letter');
    iframe.style.cssText = 'position:fixed;left:0;top:0;width:210mm;height:297.18mm;border:0;z-index:2147483647;background:#fff;';
    document.body.appendChild(iframe);
    fillAuthorityPrintDoc(iframe.contentDocument, sheet);
    function cleanup() {
      document.documentElement.classList.remove('hp-auth-print-only');
      applyPrintPaperSize('invoice');
      if (iframe.parentNode) iframe.remove();
    }
    runAuthorityDocPrint(iframe.contentWindow, cleanup, onAuthorityPrintJob);
    window.setTimeout(cleanup, 120000);
  }

  function csrf() {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  var issuedLock = {};
  function requestIdToIssue() {
    if (last.authority_request_id) return String(last.authority_request_id);
    var fromQuery = (function () {
      try { return (new URLSearchParams(location.search || '').get('al') || '').trim(); }
      catch (e) { return ''; }
    })();
    if (fromQuery) return fromQuery;
    try {
      var row = JSON.parse(sessionStorage.getItem('al_print_request') || 'null');
      if (row && row.id) return String(row.id);
    } catch (e) { /* ignore */ }
    return '';
  }

  function markAuthorityIssued() {
    if (!isPrintPage()) return;
    var id = requestIdToIssue();
    var chassis = (last.chassis || '').trim().toUpperCase();
    if (!chassis) {
      try { chassis = (new URLSearchParams(location.search || '').get('chassis') || '').trim().toUpperCase(); }
      catch (e) { chassis = ''; }
    }
    var key = id ? ('id:' + id) : (chassis ? ('ch:' + chassis) : '');
    if (!key || issuedLock[key]) return;
    issuedLock[key] = true;
    var url = id
      ? '/api/v1/admin/authority-letter-requests/' + encodeURIComponent(id) + '/issue/'
      : '/api/v1/admin/authority-letter-requests/issue-by-chassis/';
    fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        Accept: 'application/json',
        'Content-Type': 'application/json',
        'X-CSRFToken': csrf(),
      },
      body: id ? '{}' : JSON.stringify({ chassis: chassis }),
    }).then(function (res) {
      if (!res.ok) issuedLock[key] = false;
    }).catch(function () {
      issuedLock[key] = false;
    });
  }

  function closeIssuedBanner() {
    var bar = document.getElementById('al-issued-banner');
    if (bar && bar.parentNode) bar.parentNode.removeChild(bar);
  }

  function showIssuedBanner() {
    if (!isPrintPage()) return;
    var id = requestIdToIssue();
    var chassis = (last.chassis || '').trim().toUpperCase();
    if (!id && !chassis) return;
    closeIssuedBanner();
    var wrap = document.createElement('div');
    wrap.id = 'al-issued-banner';
    wrap.style.cssText = 'position:fixed;right:1.25rem;bottom:1.25rem;z-index:10060;width:min(22.5rem,calc(100% - 2rem));background:#fff;border-radius:14px;box-shadow:0 18px 40px -12px rgba(15,23,42,.4);padding:1rem 1.1rem;border:1px solid #e2e8f0';
    wrap.innerHTML = [
      '<p style="margin:0 0 .85rem;font-size:.9rem;line-height:1.45;color:#334155"><strong style="color:#0f172a">Print preview closed.</strong> Mark issued only if the letter was sent to the printer.</p>',
      '<div style="display:flex;justify-content:flex-end;gap:.5rem">',
      '  <button type="button" data-al-keep style="padding:.45rem .85rem;border:1px solid #cbd5e1;border-radius:8px;background:#fff;font-weight:700;color:#334155;cursor:pointer">Keep pending</button>',
      '  <button type="button" data-al-issue style="padding:.45rem .85rem;border:0;border-radius:8px;background:linear-gradient(135deg,#2563eb,#1d4ed8);font-weight:700;color:#fff;cursor:pointer">Mark issued</button>',
      '</div>',
    ].join('');
    wrap.addEventListener('click', function (event) {
      if (event.target.closest('[data-al-keep]')) {
        closeIssuedBanner();
        return;
      }
      if (event.target.closest('[data-al-issue]')) {
        markAuthorityIssued();
        closeIssuedBanner();
      }
    });
    document.body.appendChild(wrap);
    window.setTimeout(function () {
      if (document.getElementById('al-issued-banner') === wrap) closeIssuedBanner();
    }, 20000);
  }

  function onAuthorityPrintJob(sent) {
    if (sent) markAuthorityIssued();
    else showIssuedBanner();
  }

  function printAuthorityCustomPage(origPrint) {
    closeIssuedBanner();
    updatePadFields();
    var sheet = document.getElementById('honda-authority-print');
    if (!sheet) {
      applyPrintPaperSize('authority');
      watchPrintJob(window, onAuthorityPrintJob, null);
      window.setTimeout(origPrint, 80);
      return;
    }
    /* Open synchronously so the print preview is this document only (custom size), not the A4 parent. */
    var win = window.open('', 'hondaAuthorityPrint');
    if (!win) {
      printAuthorityViaIframe(sheet);
      return;
    }
    fillAuthorityPrintDoc(win.document, sheet);
    runAuthorityDocPrint(win, function () {
      try { win.close(); } catch (err) { /* ignore */ }
    }, onAuthorityPrintJob);
  }

  function invoicePrintCss() {
    return INV_PAGE_SIZE +
      'html,body{margin:0;padding:0;width:210mm;height:297mm;background:#fff;overflow:hidden;}' +
      '#honda-invoice-print{position:absolute;left:0;top:0;width:210mm;height:297mm;margin:0;box-shadow:none;overflow:hidden;background:transparent;}' +
      '#honda-invoice-print .hp-chrome{display:none!important;}' +
      '#honda-invoice-print .hp-value{position:absolute;text-transform:uppercase!important;}';
  }

  function fillInvoicePrintDoc(doc, sheet) {
    doc.open();
    doc.write(
      '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Invoice</title>' +
      '<link rel="stylesheet" href="' + authorityCssHref() + '">' +
      '<style>' + invoicePrintCss() + '</style></head>' +
      '<body data-print-sheet="invoice"></body></html>'
    );
    doc.close();
    doc.body.appendChild(cloneAuthoritySheet(sheet, doc));
  }

  function printInvoiceViaIframe(sheet) {
    var old = document.getElementById('honda-invoice-print-frame');
    if (old) old.remove();
    document.documentElement.classList.add('hp-inv-print-only');
    applyPrintPaperSize('none');
    var iframe = document.createElement('iframe');
    iframe.id = 'honda-invoice-print-frame';
    iframe.setAttribute('title', 'Invoice');
    iframe.style.cssText = 'position:fixed;left:0;top:0;width:210mm;height:297mm;border:0;z-index:2147483647;background:#fff;';
    document.body.appendChild(iframe);
    fillInvoicePrintDoc(iframe.contentDocument, sheet);
    function cleanup() {
      document.documentElement.classList.remove('hp-inv-print-only');
      applyPrintPaperSize('invoice');
      if (iframe.parentNode) iframe.remove();
    }
    runAuthorityDocPrint(iframe.contentWindow, cleanup);
    window.setTimeout(cleanup, 120000);
  }

  function printInvoiceA4Page(origPrint) {
    updatePadFields();
    var sheet = document.getElementById('honda-invoice-print');
    if (!sheet) {
      applyPrintPaperSize('invoice');
      window.setTimeout(origPrint, 80);
      return;
    }
    var win = window.open('', 'hondaInvoicePrint');
    if (!win) {
      printInvoiceViaIframe(sheet);
      return;
    }
    fillInvoicePrintDoc(win.document, sheet);
    runAuthorityDocPrint(win, function () {
      try { win.close(); } catch (err) { /* ignore */ }
    });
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
      printInvoiceA4Page(origPrint);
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
    if (!(data.buyer || data.invoice_number || data.father_name || data.chassis)) return;
    last.buyer = data.buyer || '';
    last.father = usableFather(data.father_name);
    last.address = data.address || '';
    last.color = data.color || '';
    last.year = data.year || '';
    last.invoice_number = data.invoice_number || '';
    last.datetime = data.datetime || '';
    last.date = todayDate();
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
    last.authority_request_id = data.authority_request_id || last.authority_request_id || '';
    showYear = false;
    printTab = 'form';
    applyStoredRequest();
    window.setTimeout(applyStoredRequest, 30);
    window.setTimeout(paint, 30);
    window.setTimeout(paint, 200);
    window.setTimeout(function () { applyStoredRequest(); paint(); }, 250);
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
    function onChange() {
      if (field === 'relation') {
        relation = el.value || 'S/O';
      } else {
        last[field] = el.value;
      }
      updatePadFields();
    }
    el.addEventListener('input', onChange);
    el.addEventListener('change', onChange);
  }

  function rowControl(dl, label, selector) {
    var row = fieldOf(dl, label);
    if (!row) return null;
    return row.querySelector(selector || 'input, textarea, select');
  }

  function rowText(dl, label) {
    var row = fieldOf(dl, label);
    if (!row) return '';
    var inp = row.querySelector('input, textarea');
    if (inp) return String(inp.value || '').trim();
    var dd = row.querySelector('dd');
    return dd ? String(dd.textContent || '').replace(/\s+/g, ' ').trim() : '';
  }

  function readFormIntoLast() {
    var dl = resultDl();
    if (!dl) return;
    var nameEl = dl.querySelector('[data-print-name], input[aria-label="Name"], input[aria-label="Buyer name"]')
      || rowControl(dl, 'Name') || rowControl(dl, 'Buyer');
    var fatherEl = dl.querySelector('[data-print-father], input[aria-label="Father or husband name"]')
      || rowControl(dl, 'Father / Husband', 'input:not([type="checkbox"])');
    var relEl = dl.querySelector('[data-print-relation], select[aria-label="Relation"]')
      || rowControl(dl, 'Father / Husband', 'select');
    var addrEl = dl.querySelector('[data-print-address], [data-address-shortcode]')
      || rowControl(dl, 'Address', 'textarea, input');
    var dateEl = dl.querySelector('[data-print-date], input[aria-label="Date"]') || rowControl(dl, 'Date');
    var yearEl = dl.querySelector('[data-print-year], input[aria-label="Year"]') || rowControl(dl, 'Year');
    if (nameEl) last.buyer = nameEl.value;
    if (fatherEl) last.father = fatherEl.value;
    if (relEl && relEl.value) relation = relEl.value;
    if (addrEl) last.address = addrEl.value;
    if (dateEl && dateEl.value) last.date = dateEl.value;
    if (yearEl) last.year = yearEl.value;
    var chassis = rowText(dl, 'Chassis');
    var engine = rowText(dl, 'Engine');
    var color = rowText(dl, 'Color');
    var model = rowText(dl, 'Model');
    var fbr = rowText(dl, 'FBR Invoice Number');
    var invNo = rowText(dl, 'Invoice Number');
    if (chassis && chassis !== '—') last.chassis = chassis;
    if (engine && engine !== '—') last.engine = engine;
    if (color && color !== '—') last.color = color;
    if (model && model !== '—') last.model = model;
    if (fbr && fbr !== '—') last.fbr = fbr;
    if (invNo && invNo !== '—') last.invoice_number = invNo;
  }

  function bindFormControls(dl) {
    if (!dl) return;
    var nameEl = dl.querySelector('[data-print-name], input[aria-label="Name"], input[aria-label="Buyer name"]')
      || rowControl(dl, 'Name') || rowControl(dl, 'Buyer');
    var fatherEl = dl.querySelector('[data-print-father], input[aria-label="Father or husband name"]')
      || rowControl(dl, 'Father / Husband', 'input:not([type="checkbox"])');
    var relEl = dl.querySelector('[data-print-relation], select[aria-label="Relation"]')
      || rowControl(dl, 'Father / Husband', 'select');
    var addrEl = dl.querySelector('[data-print-address], [data-address-shortcode]')
      || rowControl(dl, 'Address', 'textarea, input');
    bindEdit(nameEl, 'buyer');
    bindEdit(fatherEl, 'father');
    bindEdit(relEl, 'relation');
    bindEdit(addrEl, 'address');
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
    readFormIntoLast();
    var sheet = document.getElementById('honda-invoice-print');
    if (sheet && !sheet.querySelector('[data-hp-key="fbrLogo"]')) {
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
    if (sheet) {
      Object.keys(invMap).forEach(function (key) {
        setPadPlain(sheet.querySelector('[data-hp-key="' + key + '"]'), invMap[key]);
      });
    }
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
        var fatherEl = dl.querySelector('[data-print-father]');
        var addrEl = dl.querySelector('[data-print-address]');
        var relEl = dl.querySelector('[data-print-relation]');
        setEditValue(fatherEl, last.father || '');
        setEditValue(addrEl, last.address || '');
        if (relEl && document.activeElement !== relEl) relEl.value = relation;
      }
      bindFormControls(dl);
      bindDateField(dl);
      bindYearField(dl);
      loadShortcodes();
      paintQr(dl);
      ensurePrintTabs();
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

  function todayDate() {
    var d = new Date();
    return String(d.getDate()).padStart(2, '0') + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + d.getFullYear();
  }

  function bindDateField(dl) {
    if (!dl) return;
    var dateRow = fieldOf(dl, 'Date');
    if (!dateRow) {
      dateRow = document.createElement('div');
      dateRow.setAttribute('data-print-date-row', '1');
      dateRow.innerHTML = '<dt class="text-gray-500">Date</dt><dd></dd>';
      var after = fieldOf(dl, 'FBR Invoice Number') || fieldOf(dl, 'Model') || fieldOf(dl, 'Color');
      if (after && after.nextSibling) dl.insertBefore(dateRow, after.nextSibling);
      else if (after) dl.appendChild(dateRow);
      else dl.appendChild(dateRow);
    }
    var dateDd = dateRow.querySelector('dd');
    if (!dateDd) return;
    var inp = dateDd.querySelector('input, textarea');
    if (!inp) {
      ensureInput(dateDd, 'data-print-date', 'date', false);
      return;
    }
    bindEdit(inp, 'date');
    var next = last.date || todayDate();
    if (document.activeElement === inp) return;
    if (inp.value !== next) {
      inp.value = next;
      try {
        inp.dispatchEvent(new Event('input', { bubbles: true }));
      } catch (err) { /* ignore */ }
    }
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
    updatePadFields();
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
    if (!isPrintPage() || !hasPrintRecord()) return;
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
    if (!isPrintPage() || !hasPrintRecord()) return;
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
    if (!isPrintPage() || !hasPrintRecord()) return;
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

  function queryParams() {
    try {
      return new URLSearchParams(location.search || '');
    } catch (e) {
      return new URLSearchParams();
    }
  }

  function chassisFromQuery() {
    return (queryParams().get('chassis') || '').trim().toUpperCase();
  }

  function requestIdFromQuery() {
    return (queryParams().get('al') || queryParams().get('request_id') || '').trim();
  }

  function storedRequest() {
    var al = requestIdFromQuery();
    if (!al) return null;
    var ch = chassisFromQuery();
    var row = null;
    try {
      row = JSON.parse(sessionStorage.getItem('al_print_request') || 'null');
    } catch (e) {
      row = null;
    }
    if (!row || typeof row !== 'object') return null;
    if (row.id != null && String(row.id) !== String(al)) return null;
    if (ch && row.chassis_number && String(row.chassis_number).toUpperCase() !== ch) return null;
    return row;
  }

  function setVueRef(state, key, value) {
    if (!state) return;
    var raw = state[key];
    if (raw && typeof raw === 'object' && 'value' in raw) {
      raw.value = value;
      return;
    }
    try { state[key] = value; } catch (e) { /* ignore */ }
  }

  function applyStoredRequest() {
    if (!isPrintPage()) return;
    if (!requestIdFromQuery()) return;
    var row = storedRequest();
    if (!row) return;
    var current = String((last.chassis || chassisFromQuery() || '')).trim().toUpperCase();
    var rowCh = String(row.chassis_number || '').trim().toUpperCase();
    if (current && rowCh && current !== rowCh) return;
    if (row.name) last.buyer = row.name;
    if (row.father_name) last.father = usableFather(row.father_name) || row.father_name;
    if (row.address) last.address = row.address;
    if (row.engine_number) last.engine = row.engine_number;
    if (row.chassis_number) last.chassis = String(row.chassis_number).toUpperCase();
    if (row.id) last.authority_request_id = row.id;
    var input = findChassisInput();
    var app = document.querySelector('#app');
    var root = (input && input.__vueParentComponent) || (app && app.__vue_app__ && app.__vue_app__._instance);
    var state = vuePrintState(root, 0);
    if (row.name) setVueRef(state, 'editName', row.name);
    if (row.father_name) setVueRef(state, 'editFather', row.father_name);
    if (row.address) setVueRef(state, 'editAddress', row.address);
    var nameInput = document.querySelector('#app input[aria-label="Buyer name"], #app input[aria-label="Name"]');
    var fatherInput = document.querySelector('#app input[aria-label="Father or husband name"]');
    var addrInput = document.querySelector('#app [data-print-address], #app textarea[aria-label="Address"], #app input[aria-label="Address"]');
    if (!nameInput || !fatherInput || !addrInput) {
      var labeled = document.querySelectorAll('#app dt');
      for (var i = 0; i < labeled.length; i += 1) {
        var label = (labeled[i].textContent || '').trim();
        var field = labeled[i].parentNode && labeled[i].parentNode.querySelector('input, textarea');
        if (!field) continue;
        if (!nameInput && label === 'Name') nameInput = field;
        if (!fatherInput && /Father/.test(label)) fatherInput = field;
        if (!addrInput && label === 'Address') addrInput = field;
      }
    }
    if (nameInput && row.name) setNativeValue(nameInput, row.name);
    if (fatherInput && row.father_name) setNativeValue(fatherInput, row.father_name);
    if (addrInput && row.address) setNativeValue(addrInput, row.address);
  }

  function chassisFromLookupUrl(url) {
    try {
      return (new URL(String(url), location.origin).searchParams.get('chassis') || '').trim().toUpperCase();
    } catch (e) {
      var m = String(url || '').match(/[?&]chassis=([^&]*)/i);
      return m ? decodeURIComponent(m[1]).trim().toUpperCase() : '';
    }
  }

  function withRequestId(url) {
    var lookupCh = chassisFromLookupUrl(url);
    var pageCh = chassisFromQuery();
    var al = requestIdFromQuery();
    var row = null;
    try {
      row = JSON.parse(sessionStorage.getItem('al_print_request') || 'null');
    } catch (e) {
      row = null;
    }
    var rowCh = row && row.chassis_number ? String(row.chassis_number).trim().toUpperCase() : '';
    if (lookupCh && pageCh && lookupCh !== pageCh) return url;
    if (lookupCh && rowCh && lookupCh !== rowCh) return url;
    if (!al || !url || String(url).indexOf('al=') !== -1) return url;
    if (lookupCh && pageCh && lookupCh !== pageCh) return url;
    return String(url) + (String(url).indexOf('?') >= 0 ? '&' : '?') + 'al=' + encodeURIComponent(al);
  }

  function findChassisInput() {
    var inputs = document.querySelectorAll('#app input[type="text"]');
    for (var i = 0; i < inputs.length; i += 1) {
      var ph = (inputs[i].getAttribute('placeholder') || '').toLowerCase();
      if (ph.indexOf('chassis') !== -1) return inputs[i];
    }
    return null;
  }

  function findLookupButton() {
    var buttons = document.querySelectorAll('#app button');
    for (var i = 0; i < buttons.length; i += 1) {
      var text = (buttons[i].textContent || '').replace(/\s+/g, ' ').trim();
      if (/^lookup$/i.test(text) || /searching/i.test(text)) return buttons[i];
    }
    return null;
  }

  function setNativeValue(el, value) {
    var desc = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
    if (desc && desc.set) desc.set.call(el, value);
    else el.value = value;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function vuePrintState(inst, depth) {
    if (!inst || depth > 25) return null;
    var state = inst.setupState || inst.devtoolsRawSetupState || inst.ctx;
    if (state && state.lookup && (state.chassis !== undefined)) return state;
    var tree = inst.subTree;
    if (tree && tree.component) {
      var found = vuePrintState(tree.component, depth + 1);
      if (found) return found;
    }
    var children = tree && tree.children;
    if (Array.isArray(children)) {
      for (var i = 0; i < children.length; i += 1) {
        if (children[i] && children[i].component) {
          var nested = vuePrintState(children[i].component, depth + 1);
          if (nested) return nested;
        }
      }
    }
    if (inst.parent) return vuePrintState(inst.parent, depth + 1);
    return null;
  }

  function assignChassis(state, value) {
    if (!state) return false;
    var raw = state.chassis;
    if (raw && typeof raw === 'object' && 'value' in raw) {
      raw.value = value;
      return true;
    }
    try {
      state.chassis = value;
      return true;
    } catch (e) {
      return false;
    }
  }

  var lastAutoChassis = '';
  function autoLookupFromQuery() {
    if (!isPrintPage()) {
      lastAutoChassis = '';
      return;
    }
    var ch = chassisFromQuery();
    if (!ch || lastAutoChassis === ch) return;
    var input = findChassisInput();
    var app = document.querySelector('#app');
    var root = (input && input.__vueParentComponent) || (app && app.__vue_app__ && app.__vue_app__._instance);
    var state = vuePrintState(root, 0);
    if (state && assignChassis(state, ch)) {
      lastAutoChassis = ch;
      if (typeof state.lookup === 'function') {
        try { state.lookup(); } catch (e) { /* ignore */ }
      }
      window.setTimeout(applyStoredRequest, 200);
      window.setTimeout(applyStoredRequest, 600);
      return;
    }
    if (!input) return;
    lastAutoChassis = ch;
    setNativeValue(input, ch);
    var btn = findLookupButton();
    if (btn && !btn.disabled) btn.click();
    window.setTimeout(applyStoredRequest, 200);
    window.setTimeout(applyStoredRequest, 600);
  }

  bindPrintPaperSize();
  loadShortcodes();
  autoLookupFromQuery();
  var autoN = 0;
  var autoIv = setInterval(function () {
    autoN += 1;
    autoLookupFromQuery();
    if (autoN > 40) clearInterval(autoIv);
  }, 80);
  window.addEventListener('popstate', function () {
    lastAutoChassis = '';
    autoLookupFromQuery();
  });
  if (!history.pushState.__printDocQuery) {
    var push = history.pushState;
    history.pushState = function () {
      var result = push.apply(this, arguments);
      lastAutoChassis = '';
      window.setTimeout(autoLookupFromQuery, 80);
      return result;
    };
    history.pushState.__printDocQuery = true;
    var replace = history.replaceState;
    history.replaceState = function () {
      var result = replace.apply(this, arguments);
      window.setTimeout(autoLookupFromQuery, 80);
      return result;
    };
  }

  if (!XMLHttpRequest.prototype.open.__printDocPatched) {
    var xhrOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
      if (isLookupUrl(url)) url = withRequestId(url);
      this.__printLookup = isLookupUrl(url);
      return xhrOpen.call(this, method, url);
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
