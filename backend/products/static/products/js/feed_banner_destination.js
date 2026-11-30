/* Keep Django/Select2 destination selectors consistent before form submission. */
(function () {
  function init() {
    const type = document.getElementById('id_destination_type');
    const product = document.getElementById('id_destination_product');
    const category = document.getElementById('id_destination_category');
    if (!type || !product || !category) return;
    const jq = window.django && window.django.jQuery;
    let updating = false;
    function setValue(field, value) {
      if (jq) jq(field).val(value || null).trigger('change');
      else { field.value = value; field.dispatchEvent(new Event('change', {bubbles: true})); }
    }
    function showRelevant() {
      // NONE keeps both empty selectors available for target-first selection.
      // Initial rendering never mutates saved data or conceals invalid input.
      const productRow = product.closest('.form-row');
      const categoryRow = category.closest('.form-row');
      if (productRow) productRow.hidden = type.value === 'category' && !product.value;
      if (categoryRow) categoryRow.hidden = type.value === 'product' && !category.value;
    }
    function selectTarget(kind, target, other) {
      if (updating || !target.value) return;
      updating = true;
      setValue(type, kind);
      setValue(other, '');
      showRelevant();
      updating = false;
    }
    function selectType() {
      if (updating) return;
      updating = true;
      if (type.value !== 'product') setValue(product, '');
      if (type.value !== 'category') setValue(category, '');
      showRelevant();
      updating = false;
    }
    function on(field, handler) {
      if (jq) jq(field).on('change.feedBannerDestination', handler);
      else field.addEventListener('change', handler);
    }
    on(product, () => selectTarget('product', product, category));
    on(category, () => selectTarget('category', category, product));
    on(type, selectType);
    showRelevant();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, {once: true});
  else init();
})();
