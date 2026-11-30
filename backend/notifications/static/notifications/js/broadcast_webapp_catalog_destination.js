(function(){
 function init(){
  const button=document.getElementById('id_include_webapp_button'),kind=document.getElementById('id_webapp_destination');
  const product=document.getElementById('id_webapp_product'),category=document.getElementById('id_catalog_destination');
  if(!button||!kind||!product||!category)return;
  function show(){
   for(const [field,visible] of [[kind,button.checked],[product,button.checked&&kind.value==='product'],[category,button.checked&&kind.value==='category']]){
    const row=field.closest('.form-row');if(row)row.hidden=!visible;
   }
  }
  function clear(field){if(window.django?.jQuery)window.django.jQuery(field).val(null).trigger('change');else field.value='';}
  function changed(){if(kind.value!=='product')clear(product);if(kind.value!=='category')clear(category);show();}
  button.addEventListener('change',show);kind.addEventListener('change',changed);
  if(window.django?.jQuery)window.django.jQuery(kind).on('change.broadcastTarget',changed);
  show();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
