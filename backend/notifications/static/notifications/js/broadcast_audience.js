(function(){
 function init(){
  const output=document.getElementById('broadcast-audience-preview');if(!output)return;
  const region=document.getElementById('id_region'),store=document.getElementById('id_store_code');if(!region||!store)return;
  const regions=JSON.parse(output.dataset.regions||'{}');let timer,controller,adjusting=false;
  const jq=window.django?.jQuery;
  function set(field,value){field.value=value;if(jq)jq(field).trigger('change.select2');}
  function sync(source){
   if(adjusting)return;adjusting=true;
   const code=store.value,hasRegion=!!regions[code];
   if(source===region&&code&&regions[code]!==region.value)set(store,'');
   if(store.value&&!regions[store.value]){set(region,'');region.disabled=true;}
   else {region.disabled=false;if(source===store&&store.value)set(region,regions[store.value]);}
   adjusting=false;
  }
  async function refresh(){
   controller?.abort();controller=new AbortController();const params=new URLSearchParams();
   for(const id of ['region','store_code','customer','target_all','target_active','target_has_orders']){
    const field=document.getElementById('id_'+id);if(field)params.set(id,field.type==='checkbox'?(field.checked?'1':'0'):(field.disabled?'':field.value));
   }
   output.textContent='Auditoriya hisoblanmoqda…';
   try{const r=await fetch(output.dataset.url+'?'+params,{credentials:'same-origin',signal:controller.signal});if(!r.ok)throw Error();const data=await r.json();output.textContent=`Tanlangan auditoriya: ${data.count} ta mijoz`+(store.value&&!regions[store.value]?' · Ushbu do‘kon uchun viloyat qo‘llanmaydi':'');}
   catch(error){if(error.name!=='AbortError')output.textContent='Auditoriyani hisoblab bo‘lmadi. Filtrlarni tekshiring.';}
  }
  function changed(event){sync(event.target);clearTimeout(timer);timer=setTimeout(refresh,200);}
  for(const id of ['region','store_code','customer','target_all','target_active','target_has_orders']){
   const el=document.getElementById('id_'+id);if(el){if(jq)jq(el).on('change.broadcastAudience',changed);else el.addEventListener('change',changed);}
  }
  sync();void refresh();
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',init,{once:true});else init();
})();
