/**
 * Customer portal sidebar: only one menu group stays open at a time.
 * Opening FBR Invoices closes Credit Sales, Spare Parts, etc.
 */
(function () {
  function groupBlock(btn) {
    return btn.closest('.mb-1.rounded-lg') || btn.parentElement;
  }

  function siblingButtons(btn) {
    var block = groupBlock(btn);
    if (!block || !block.parentElement) return [];
    return Array.prototype.filter.call(block.parentElement.children, function (el) {
      return el !== block && el.querySelector && el.querySelector('button.sidebar-link .fa-chevron-down');
    }).map(function (el) {
      return el.querySelector('button.sidebar-link');
    }).filter(Boolean);
  }

  function isOpen(btn) {
    var chevron = btn && btn.querySelector('.fa-chevron-down');
    return !!(chevron && chevron.classList.contains('rotate-180'));
  }

  document.addEventListener('click', function (event) {
    var aside = event.target && event.target.closest && event.target.closest('aside[data-sidebar-accordion], aside.sidebar-gradient');
    if (!aside) return;
    var btn = event.target.closest('button.sidebar-link');
    if (!btn || !btn.querySelector('.fa-chevron-down')) return;
    window.setTimeout(function () {
      if (!isOpen(btn)) return;
      siblingButtons(btn).forEach(function (other) {
        if (isOpen(other)) other.click();
      });
    }, 0);
  }, false);
})();
