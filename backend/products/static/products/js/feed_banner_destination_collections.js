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
      if (productRow) productRow.hidden = ['category','collection'].includes(type.value) && !product.value;
      if (categoryRow) categoryRow.hidden = ['product','collection'].includes(type.value) && !category.value;
      const name=document.getElementById('id_collection_name');
      if(name)name.closest('.form-row').hidden=type.value!=='collection';
      const group=document.getElementById('collection_items-group');
      if(group)group.hidden=type.value!=='collection';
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

(function(){
 function init(){
  const group=document.getElementById('collection_items-group');if(!group)return;
  const count=document.createElement('p');count.setAttribute('aria-live','polite');group.prepend(count);
  function rows(){return [...group.querySelectorAll('tr.form-row')].filter(row=>!row.classList.contains('empty-form'));}
  function refresh(renumber=false){
   let selected=0;
   rows().forEach((row,index)=>{
    const product=row.querySelector('select[id$="-product"]');
    const deleted=row.querySelector('input[id$="-DELETE"]')?.checked;
    if(product?.value&&!deleted)selected++;
    const position=row.querySelector('input[id$="-position"]');if(!position)return;
    if(renumber)position.value=index;
    if(row.querySelector('[data-collection-move]'))return;
    for(const [label,delta] of [['↑',-1],['↓',1]]){
     const button=document.createElement('button');button.type='button';button.textContent=label;
     button.dataset.collectionMove=String(delta);button.setAttribute('aria-label',delta<0?'Yuqoriga':'Pastga');
     button.addEventListener('click',()=>{const list=rows(),at=list.indexOf(row),other=list[at+delta];if(!other)return;if(delta<0)other.before(row);else other.after(row);refresh(true);});
     position.parentElement.append(button);
    }
   });count.textContent=`${selected} ta mahsulot tanlangan`;
  }
  group.addEventListener('change',()=>refresh());
  const jq=window.django?.jQuery;if(jq)jq(group).on('change','select',()=>refresh());
  document.addEventListener('formset:added',event=>{if(event.detail?.formsetName==='collection_items')refresh(true);});
  document.addEventListener('formset:removed',()=>refresh(true));
  refresh();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
