/**
 * Keep the Create Invoice title, FBR badge, and today/month/total cards
 * visible while the rest of the page scrolls — without covering the form.
 */
(function () {
  var style = document.createElement('style');
  style.textContent = [
    '.invoice-form{position:relative;}',
    '.invoice-form .invoice-page-toolbar{',
    'position:sticky;top:0;z-index:45;width:100%;box-sizing:border-box;',
    'margin:0 0 1.25rem!important;padding:.15rem 0 .9rem!important;',
    'background:#f9fafb!important;border-bottom:1px solid transparent;',
    'box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none;',
    '}',
    '@media (max-width:767px){',
    '.invoice-form .invoice-page-toolbar{top:4.25rem;}',
    '}',
    '.invoice-form .invoice-page-toolbar.is-stuck{',
    'border-bottom-color:#e5e7eb;',
    'box-shadow:0 10px 24px -16px rgba(15,23,42,.3);',
    '}',
    '.invoice-form .invoice-page-toolbar.is-stuck h1{font-size:1.35rem;margin-bottom:0;}',
    '.invoice-form .invoice-page-toolbar.is-stuck .invoice-toolbar-lede,',
    '.invoice-form .invoice-page-toolbar.is-stuck > div > p.text-gray-600{display:none;}',
    '.invoice-form .invoice-card,',
    '.invoice-form .fiscal-receipt{position:relative;z-index:1;}',
    '.invoice-form .fiscal-receipt{scroll-margin-top:7.5rem;}',
  ].join('');
  document.head.appendChild(style);

  function toolbar() {
    var page = document.querySelector('.invoice-form');
    if (!page) return null;
    var bar = page.querySelector('.invoice-page-toolbar');
    if (!bar) {
      bar = page.querySelector(':scope > .mb-8.flex, :scope > .mb-8');
      if (bar) bar.classList.add('invoice-page-toolbar');
    }
    return bar || null;
  }

  function sync() {
    var bar = toolbar();
    if (!bar) return;
    var stickAt = window.matchMedia('(max-width: 767px)').matches ? 68 : 0;
    bar.classList.toggle('is-stuck', bar.getBoundingClientRect().top <= stickAt + 1);
  }

  window.addEventListener('scroll', sync, { passive: true });
  window.addEventListener('resize', sync);
  window.setTimeout(sync, 200);
  var mo = new MutationObserver(function () { window.setTimeout(sync, 0); });
  if (document.body) mo.observe(document.body, { childList: true, subtree: true });
  else document.addEventListener('DOMContentLoaded', function () {
    mo.observe(document.body, { childList: true, subtree: true });
    sync();
  });
})();
