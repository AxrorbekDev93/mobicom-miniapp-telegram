(function(){'use strict';
function init(root){
 const hidden=root.querySelector('[data-slot-value]'),list=root.querySelector('[data-ps-list]'),total=root.querySelector('[data-ps-total]'),error=root.querySelector('[data-ps-error]');
 const date=root.querySelector('[data-ps-date]'),time=root.querySelector('[data-ps-time]');
 let slots=[];try{slots=JSON.parse(hidden.value);if(!Array.isArray(slots))slots=[];}catch(e){}
 let statuses={};try{statuses=JSON.parse(root.dataset.statuses);}catch(e){}
 const today=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Tashkent',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
 const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Tashkent',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date());
 const stamp=Object.fromEntries(parts.map(p=>[p.type,p.value]));
 const now=stamp.year+'-'+stamp.month+'-'+stamp.day+'T'+stamp.hour+':'+stamp.minute;
 date.value=/^\d{4}-\d{2}-\d{2}$/.test(today)?today:stamp.year+'-'+stamp.month+'-'+stamp.day;
 function fail(text){error.textContent=text;error.hidden=!text;}
 function text(tag,value,cls){const el=document.createElement(tag);el.textContent=value;if(cls)el.className=cls;return el;}
 function removeButton(label,action,aria){const button=text('button',label);button.type='button';if(aria)button.setAttribute('aria-label',aria);button.addEventListener('click',action);return button;}
 function render(){
  slots=Array.from(new Set(slots)).sort();hidden.value=JSON.stringify(slots);list.replaceChildren();
  const groups={};slots.forEach(slot=>{const day=slot.split('T')[0];(groups[day]||(groups[day]=[])).push(slot);});
  Object.entries(groups).forEach(([day,values])=>{
   const block=text('div','','ps-day'),heading=text('div','','ps-day-title');
   const [y,m,d]=day.split('-');heading.append(text('strong',d+'.'+m+'.'+y));
   heading.append(removeButton('Sanani olib tashlash',()=>{slots=slots.filter(s=>!s.startsWith(day+'T'));render();}));
   const chips=text('div','','ps-chips');values.forEach(slot=>{const chip=text('span','','ps-chip');chip.append(text('b',slot.split('T')[1]));
    const status=statuses[slot]||(slot<now?'Vaqti o‘tgan':'Kutilmoqda');chip.append(text('small',status));
    chip.append(removeButton('×',()=>{slots=slots.filter(s=>s!==slot);render();},slot.replace('T',' ')+' vaqtini olib tashlash'));chips.append(chip);
   });block.append(heading,chips);list.append(block);
  });
  if(!slots.length)list.append(text('p','Hali vaqt qo‘shilmagan. Sana va vaqtni tanlab, “Vaqtni qo‘shish”ni bosing.','ps-empty'));
  total.textContent='Jami '+slots.length+' ta yuborish vaqti · '+Object.keys(groups).length+' kun';
 }
 function validDate(){if(!date.value||!date.checkValidity()){fail('Avval to‘g‘ri sanani tanlang.');return false;}return true;}
 function add(values){if(new Set([...slots,...values]).size>500){fail('Bitta qoida uchun 500 tagacha vaqt qo‘shish mumkin.');return;}slots.push(...values);fail('');render();}
 root.querySelector('[data-ps-add]').addEventListener('click',()=>{if(!validDate())return;if(!time.value||!time.checkValidity()){fail('Vaqtni tanlang.');return;}add([date.value+'T'+time.value]);});
 root.querySelector('[data-ps-range]').addEventListener('click',()=>{
  if(!validDate())return;const start=root.querySelector('[data-ps-start]').value,end=root.querySelector('[data-ps-end]').value,step=Number(root.querySelector('[data-ps-step]').value);
  if(!start||!end||end<start){fail('Tugash vaqti boshlanishidan keyin bo‘lishi kerak.');return;}
  const minutes=t=>Number(t.split(':')[0])*60+Number(t.split(':')[1]);const values=[];
  for(let n=minutes(start);n<=minutes(end);n+=step)values.push(date.value+'T'+String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0'));
  add(values);
 });
 const mode=document.getElementById('id_schedule_type');
 function visibility(){if(!mode)return;const custom=mode.value==='dated_times';
  const field=root.closest('.form-row')||root.closest('[class*=field-scheduled_slots]');if(field)field.classList.toggle('ps-hidden',!custom);
  const single=document.querySelector('.field-schedule_time');if(single)single.classList.toggle('ps-hidden',custom||mode.value==='manual');
  ['monday','tuesday','wednesday','thursday','friday','saturday','sunday'].forEach(day=>{const row=document.querySelector('.field-run_on_'+day);if(row)row.classList.toggle('ps-hidden',mode.value!=='selected_days');});
 }
 if(mode)mode.addEventListener('change',visibility);render();visibility();
}
function boot(){document.querySelectorAll('[data-post-schedule]').forEach(init);}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',boot);else boot();
})();
