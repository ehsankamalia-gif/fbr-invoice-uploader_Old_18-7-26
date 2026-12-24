/**
 * Credit Sale (and invoice) chassis dropdowns must list frame numbers only.
 * Date-like stock rows (02-OCT-2026, etc.) are hidden even if the built SPA
 * still has an older unfiltered list.
 */
(function () {
  function looksLikeStockChassis(value) {
    var text = String(value || '').trim().toUpperCase();
    if (text.length < 4 || /\s/.test(text)) return false;
    if (/^\d{1,2}[-/]([A-Z]{3,9}|\d{1,2})[-/]\d{2,4}$/.test(text)) return false;
    if (/(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)/.test(text)) return false;
    return /[A-Z]/.test(text) && /\d/.test(text);
  }

  function looksLikeDateEntry(text) {
    var raw = String(text || '').trim().toUpperCase();
    if (!raw) return false;
    if (/(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|SEPT|OCT|NOV|DEC)-\d{2,4}/.test(raw)) return true;
    if (/^\d{1,2}[-/]([A-Z]{3,9}|\d{1,2})[-/]\d{2,4}/.test(raw)) return true;
    return false;
  }

  function hideDateRows() {
    var lists = document.querySelectorAll('ul.fixed, [data-chassis-dropdown]');
    for (var i = 0; i < lists.length; i += 1) {
      var buttons = lists[i].querySelectorAll('button, li');
      for (var b = 0; b < buttons.length; b += 1) {
        if (looksLikeDateEntry(buttons[b].textContent || '')) {
          buttons[b].style.display = 'none';
        }
      }
    }
  }

  function filterPayload(data) {
    if (!data || typeof data !== 'object') return data;
    if (Array.isArray(data.chassis)) {
      data.chassis = data.chassis.filter(function (hit) {
        return looksLikeStockChassis(hit && (hit.chassis || hit.chassis_number));
      });
    }
    if (Array.isArray(data.motorcycles)) {
      data.motorcycles = data.motorcycles.filter(function (m) {
        return looksLikeStockChassis(m && m.chassis_number);
      });
    }
    return data;
  }

  var origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__csChassisUrl = String(url || '');
    return origOpen.apply(this, arguments);
  };
  var origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    this.addEventListener('load', function () {
      var url = this.__csChassisUrl || '';
      if (url.indexOf('credit-sales/chassis') === -1 && url.indexOf('invoices/options') === -1) return;
      try {
        var data = JSON.parse(this.responseText);
        var filtered = filterPayload(data);
        Object.defineProperty(this, 'responseText', { configurable: true, get: function () { return JSON.stringify(filtered); } });
        Object.defineProperty(this, 'response', { configurable: true, get: function () { return JSON.stringify(filtered); } });
      } catch (e) { /* leave original */ }
    });
    return origSend.apply(this, arguments);
  };

  var queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    window.requestAnimationFrame(function () {
      queued = false;
      hideDateRows();
    });
  }

  if (document.body) {
    new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
  } else {
    document.addEventListener('DOMContentLoaded', function () {
      new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
    });
  }
})();
