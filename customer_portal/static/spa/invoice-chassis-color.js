/**
 * When a stock chassis is chosen, select its Model and Color even if the
 * colour is not on the price row (CG125 GOLD, extra Pridor colours).
 */
(function () {
  var bikes = [];
  var models = [];

  function isOptionsUrl(url) {
    return String(url || '').indexOf('admin/invoices/options/') !== -1;
  }

  function loadPayload(data) {
    if (!data || typeof data !== 'object') return;
    bikes = data.motorcycles || [];
    models = data.product_models || [];
  }

  function ensureOption(select, value, label) {
    if (!select || value == null || value === '') return;
    var asString = String(value);
    var found = false;
    for (var i = 0; i < select.options.length; i += 1) {
      if (select.options[i].value === asString) {
        found = true;
        break;
      }
    }
    if (!found) {
      var opt = document.createElement('option');
      opt.value = asString;
      opt.textContent = label || asString;
      select.appendChild(opt);
    }
  }

  function matchModel(name) {
    var upper = String(name || '').trim().toUpperCase();
    if (!upper) return null;
    return models.find(function (pm) { return String(pm.model_name || '').toUpperCase() === upper; })
      || models.find(function (pm) {
        var listed = String(pm.model_name || '').toUpperCase();
        return listed.indexOf(upper) !== -1 || upper.indexOf(listed) !== -1;
      })
      || null;
  }

  function apply() {
    var input = document.querySelector('#field-chassis_number input');
    var colorSelect = document.querySelector('#field-color select');
    var modelSelect = document.querySelector('#field-product_model_id select');
    if (!input || !colorSelect) return;
    var chassis = String(input.value || '').trim();
    if (!chassis) return;
    var bike = bikes.find(function (m) { return String(m.chassis_number || '') === chassis; });
    if (!bike) return;
    var color = String(bike.color || '').trim().toUpperCase();
    var pm = matchModel(bike.model_name);
    if (modelSelect && pm) {
      ensureOption(modelSelect, pm.id, pm.model_name);
      if (String(modelSelect.value) !== String(pm.id)) {
        modelSelect.value = String(pm.id);
        modelSelect.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }
    if (!color) return;
    window.setTimeout(function () {
      var select = document.querySelector('#field-color select');
      if (!select) return;
      ensureOption(select, color, color);
      if (select.value !== color) {
        select.value = color;
        select.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }, 0);
  }

  function scheduleApply() {
    window.setTimeout(apply, 0);
    window.setTimeout(apply, 80);
  }

  document.addEventListener('change', function (event) {
    var t = event.target;
    if (!t || !t.closest || !t.closest('#field-chassis_number')) return;
    scheduleApply();
  }, true);
  document.addEventListener('input', function (event) {
    var t = event.target;
    if (!t || !t.closest || !t.closest('#field-chassis_number')) return;
    scheduleApply();
  }, true);
  document.addEventListener('mousedown', function (event) {
    var t = event.target;
    if (!t || !t.closest) return;
    if (t.closest('[data-chassis-dropdown]')) {
      window.setTimeout(scheduleApply, 0);
      return;
    }
    if (!t.closest('#field-chassis_number')) return;
    scheduleApply();
  }, true);

  var xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__chassisColorUrl = String(url || '');
    return xhrOpen.apply(this, arguments);
  };
  var xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    if (isOptionsUrl(this.__chassisColorUrl)) {
      this.addEventListener('load', function () {
        try { loadPayload(JSON.parse(this.responseText)); } catch (e) {}
      });
    }
    return xhrSend.apply(this, arguments);
  };

  var origFetch = window.fetch;
  if (typeof origFetch === 'function') {
    window.fetch = function (input, init) {
      var url = typeof input === 'string' ? input : (input && input.url) || '';
      var req = origFetch.apply(this, arguments);
      if (!isOptionsUrl(url)) return req;
      return req.then(function (res) {
        var copy = res.clone();
        copy.json().then(loadPayload).catch(function () {});
        return res;
      });
    };
  }
})();
