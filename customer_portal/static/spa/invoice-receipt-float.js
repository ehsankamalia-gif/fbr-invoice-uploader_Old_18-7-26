/**
 * FBR result card floats over Create Invoice and can be dragged anywhere.
 */
(function () {
  var POS_KEY = 'invoice_receipt_pos_v1';
  var drag = null;

  var style = document.createElement('style');
  style.setAttribute('data-invoice-receipt-float', '1');
  style.textContent = [
    '#invoice-receipt.fiscal-receipt{',
    'position:fixed!important;',
    'z-index:48!important;',
    'right:1.25rem!important;',
    'bottom:1.25rem!important;',
    'left:auto!important;',
    'top:auto!important;',
    'width:min(40rem,calc(100vw - 2.5rem))!important;',
    'max-width:min(40rem,calc(100vw - 2.5rem))!important;',
    'max-height:calc(100vh - 6.5rem)!important;',
    'overflow:auto!important;',
    'margin:0!important;',
    'cursor:grab;',
    'user-select:none;',
    '-webkit-user-select:none;',
    'box-shadow:0 10px 40px -12px rgba(15,23,42,.35),0 12px 28px -18px rgba(21,128,61,.55)!important;',
    '}',
    '#invoice-receipt.fiscal-receipt.is-placed{',
    'right:auto!important;',
    'bottom:auto!important;',
    '}',
    '#invoice-receipt.fiscal-receipt.is-dragging{',
    'cursor:grabbing;',
    'z-index:60!important;',
    'touch-action:none;',
    '}',
    '#invoice-receipt.fiscal-receipt button,',
    '#invoice-receipt.fiscal-receipt a,',
    '#invoice-receipt.fiscal-receipt input{cursor:pointer;user-select:auto;-webkit-user-select:auto;}',
    '@media (max-width:640px){',
    '#invoice-receipt.fiscal-receipt{',
    'right:.75rem!important;',
    'bottom:.75rem!important;',
    'width:calc(100vw - 1.5rem)!important;',
    'max-width:calc(100vw - 1.5rem)!important;',
    'max-height:42vh!important;',
    '}',
    '#invoice-receipt.fiscal-receipt.is-placed{right:auto!important;bottom:auto!important;}',
    '#invoice-receipt.fiscal-receipt .fiscal-qr img{width:88px!important;height:88px!important;}',
    '}',
  ].join('');
  document.head.appendChild(style);

  function readPos() {
    try {
      var raw = JSON.parse(localStorage.getItem(POS_KEY) || 'null');
      if (raw && Number.isFinite(raw.left) && Number.isFinite(raw.top)) return raw;
    } catch (e) { /* ignore */ }
    return null;
  }

  function savePos(left, top) {
    try {
      localStorage.setItem(POS_KEY, JSON.stringify({ left: left, top: top }));
    } catch (e) { /* ignore */ }
  }

  function clamp(left, top, el) {
    var w = el.offsetWidth || 320;
    var h = el.offsetHeight || 160;
    var margin = 8;
    var minL = margin - Math.max(0, w - 48);
    var minT = margin - Math.max(0, h - 48);
    var maxL = window.innerWidth - Math.min(w, 48) - margin;
    var maxT = window.innerHeight - Math.min(h, 48) - margin;
    return {
      left: Math.min(Math.max(left, minL), maxL),
      top: Math.min(Math.max(top, minT), maxT),
    };
  }

  function applyPos(el, left, top) {
    var next = clamp(left, top, el);
    el.style.setProperty('left', next.left + 'px', 'important');
    el.style.setProperty('top', next.top + 'px', 'important');
    el.style.setProperty('right', 'auto', 'important');
    el.style.setProperty('bottom', 'auto', 'important');
    el.classList.add('is-placed');
    return next;
  }

  function ignoreTarget(target) {
    return !!(target && target.closest && target.closest('button, a, input, textarea, select'));
  }

  function onDown(e) {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (ignoreTarget(e.target)) return;
    var el = e.currentTarget;
    var rect = el.getBoundingClientRect();
    drag = {
      el: el,
      startX: e.clientX,
      startY: e.clientY,
      origLeft: rect.left,
      origTop: rect.top,
      moved: false,
      id: e.pointerId,
    };
    try { el.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  }

  function onMove(e) {
    if (!drag) return;
    var dx = e.clientX - drag.startX;
    var dy = e.clientY - drag.startY;
    if (!drag.moved && (dx * dx + dy * dy) < 25) return;
    drag.moved = true;
    drag.el.classList.add('is-dragging');
    applyPos(drag.el, drag.origLeft + dx, drag.origTop + dy);
    e.preventDefault();
  }

  function onUp(e) {
    if (!drag) return;
    var el = drag.el;
    if (drag.moved) {
      var rect = el.getBoundingClientRect();
      var next = applyPos(el, rect.left, rect.top);
      savePos(next.left, next.top);
      e.preventDefault();
    }
    el.classList.remove('is-dragging');
    try { el.releasePointerCapture(drag.id); } catch (err) { /* ignore */ }
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onUp);
    drag = null;
  }

  function bind(el) {
    if (!el || el.getAttribute('data-receipt-drag') === '1') return;
    el.setAttribute('data-receipt-drag', '1');
    if (!el.getAttribute('title')) el.setAttribute('title', 'Drag to move');
    var saved = readPos();
    if (saved) applyPos(el, saved.left, saved.top);
    el.addEventListener('pointerdown', onDown);
  }

  function scan() {
    bind(document.getElementById('invoice-receipt'));
  }

  window.addEventListener('resize', function () {
    var el = document.getElementById('invoice-receipt');
    if (!el || !el.classList.contains('is-placed')) return;
    var rect = el.getBoundingClientRect();
    applyPos(el, rect.left, rect.top);
  });

  var mo = new MutationObserver(scan);
  if (document.body) {
    mo.observe(document.body, { childList: true, subtree: true });
    scan();
  } else {
    document.addEventListener('DOMContentLoaded', function () {
      mo.observe(document.body, { childList: true, subtree: true });
      scan();
    });
  }
})();
