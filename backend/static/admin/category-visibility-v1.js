(function () {
  function setup() {
    const mode = document.querySelector('[name="visibility_mode"]');
    if (!mode) return;
    function show(name, enabled) {
      const field = document.querySelector('[name="' + name + '"]');
      const row = field && field.closest('.form-row');
      if (row) row.hidden = !enabled;
    }
    function refresh() {
      show('visible_customers', mode.value !== 'public');
      show('public_at', mode.value === 'scheduled');
    }
    mode.addEventListener('change', refresh);
    refresh();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup);
  else setup();
})();
