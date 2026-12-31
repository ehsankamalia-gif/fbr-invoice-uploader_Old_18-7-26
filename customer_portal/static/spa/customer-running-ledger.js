/**
 * Customer Running Ledger: keep the table without a totals footer.
 */
(function () {
  if (window.__customerRunningLedgerTotals) return;
  window.__customerRunningLedgerTotals = true;

  function isLedgerPage() {
    var path = String(location.pathname || '').replace(/\/+$/, '');
    if (path !== '/running-ledger') return false;
    return !!document.querySelector('.customer-sidebar');
  }

  function paint() {
    if (!isLedgerPage()) return;
    var table = document.querySelector('main table');
    if (!table) return;
    var tfoot = table.querySelector('tfoot');
    if (tfoot && tfoot.parentNode) tfoot.parentNode.removeChild(tfoot);
  }

  setInterval(paint, 400);
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', paint);
  } else {
    window.setTimeout(paint, 80);
  }
})();
