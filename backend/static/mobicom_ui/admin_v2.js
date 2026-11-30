(function () {
  'use strict';
  const ready = fn => document.readyState === 'loading' ? document.addEventListener('DOMContentLoaded', fn, {once:true}) : fn();
  const normalize = value => String(value || '').toLocaleLowerCase().normalize('NFKD').replace(/[‘’ʻʼ'`]/g, '').replace(/\s+/g, ' ').trim();
  const matches = (value, query) => normalize(query).split(' ').every(word => normalize(value).includes(word));
  const icon = name => {const e=document.createElement('span');e.className='material-symbols-outlined';e.textContent=name;return e;};
  const labels = {
    'name':'Nomi','title':'Sarlavha','customer':'Mijoz','customers':'Mijozlar','product':'Mahsulot','products':'Mahsulotlar',
    'category':'Kategoriya','categories':'Kategoriyalar','status':'Holat','created at':'Yaratilgan sana','updated at':'Yangilangan sana','sent at':'Yuborilgan sana',
    'store':'Do‘kon','store code':'Do‘kon kodi','store name':'Do‘kon nomi','region':'Hudud','quantity':'Miqdor','total qty':'Jami miqdor','amount':'Summa','total amount':'Jami summa',
    'price':'Narx','final price':'Yakuniy narx','is active':'Faol','active':'Faol','full name':'To‘liq ism','phone':'Telefon','email':'Email',
    'message':'Xabar matni','image':'Rasm','description':'Tavsif','note':'Izoh','notes':'Izohlar','comment':'Izoh','order':'Buyurtma','orders':'Buyurtmalar',
    'order number':'Buyurtma raqami','order date':'Buyurtma sanasi','discount':'Chegirma','percentage':'Foiz','date':'Sana','date joined':'Qo‘shilgan sana',
    'last login':'Oxirgi kirish','username':'Login','password':'Parol','groups':'Guruhlar','permissions':'Huquqlar','user permissions':'Foydalanuvchi huquqlari',
    'first name':'Ism','last name':'Familiya','is staff':'Panelga kirish','is superuser':'To‘liq boshqaruv huquqi','staff status':'Panelga kirish','superuser status':'To‘liq boshqaruv huquqi',
    'select all rows':'Barcha yozuvlarni tanlash','select record':'Tanlash','select all':'Barchasini tanlash','search':'Qidirish','type to search':'Qidirish uchun yozing',
    'filters':'Filtrlar','clear all filters':'Filtrlarni tozalash','all':'Barchasi','yes':'Ha','no':'Yo‘q','unknown':'Noma’lum',
    'save':'Saqlash','save and continue editing':'Saqlab davom etish','save and add another':'Saqlash va yana qo‘shish','save as new':'Yangi nusxa sifatida saqlash','save and view':'Saqlash va ko‘rish',
    'close':'Yopish','cancel':'Bekor qilish','delete':'O‘chirish','history':'O‘zgarishlar tarixi','view on site':'Saytda ko‘rish','view site':'Saytni ochish','show all':'Barchasini ko‘rish',
    'log out':'Chiqish','change password':'Parolni almashtirish','light':'Yorug‘','dark':'Qorong‘i','system':'Avtomatik','go':'Bajarish','action':'Amal',
    'add another':'Yana qo‘shish','remove':'Olib tashlash','choose':'Tanlash','available':'Mavjud','chosen':'Tanlangan',
    'any date':'Barcha sanalar','today':'Bugun','past 7 days':'Oxirgi 7 kun','this month':'Shu oy','this year':'Shu yil','no date':'Sana yo‘q','has date':'Sana bor',
    'include webapp button':'Mini app tugmasi','webapp destination':'Tugma manzili','webapp product':'Mahsulot','file':'Fayl','source type':'Manba turi',
    'draft':'Qoralama','sending':'Yuborilmoqda','sent':'Yuborilgan','failed':'Xatolik','queued':'Navbatda','pending':'Kutilmoqda','password change':'Parolni almashtirish',
    'is published':'Chop etilgan','sort order':'Tartib','position':'O‘rni','url':'Havola','code':'Kod','balance':'Balans','debt':'Qarzdorlik','limit':'Limit'
  };
  function translated(text) {
    const trimmed=text.trim(),colon=trimmed.endsWith(':');
    const label=labels[trimmed.replace(/:$/, '').toLocaleLowerCase()];
    return label ? text.replace(trimmed, label+(colon?':':'')) : text;
  }
  function translateElement(element) {
    const walker=document.createTreeWalker(element,NodeFilter.SHOW_TEXT);
    const nodes=[];while(walker.nextNode())nodes.push(walker.currentNode);
    for(const node of nodes){if(!node.parentElement.closest('.material-symbols-outlined,.material-icons'))node.nodeValue=translated(node.nodeValue);}
  }
  function navigation() {
    const input=document.getElementById('mobi-nav-search');if(!input)return;
    const links=[...document.querySelectorAll('#mobi-nav-links a[data-mobi-search]')];
    const groups=[...document.querySelectorAll('.mobi-nav-group')];
    let snapshot=null;
    input.addEventListener('input',()=>{
      const query=input.value;
      if(query&&!snapshot)snapshot=groups.map(g=>g.open);
      let visible=0;for(const link of links){link.hidden=!matches(link.dataset.mobiSearch,query);if(!link.hidden)visible++;}
      groups.forEach((group,i)=>{group.hidden=![...group.querySelectorAll('a')].some(a=>!a.hidden);if(query)group.open=true;else if(snapshot)group.open=snapshot[i];});
      if(!query)snapshot=null;
      document.getElementById('mobi-nav-empty').hidden=visible>0;
    });
  }
  function hub() {
    const input=document.getElementById('mobi-hub-search');if(!input)return;
    const groups=[...document.querySelectorAll('[data-mobi-directory-group]')],quick=[...document.querySelectorAll('.mobi-quick-card')];
    const tabs=[...document.querySelectorAll('[data-mobi-group]')];let selected='all';
    function filter(){
      const query=input.value;let count=0;
      for(const card of quick){card.hidden=selected!=='all'||!matches(card.dataset.mobiSearch,query);if(!card.hidden)count++;}
      for(const group of groups){
        const allowed=selected==='all'||group.dataset.mobiDirectoryGroup===selected;let found=0;
        for(const link of group.querySelectorAll('[data-mobi-search]')){link.hidden=!allowed||!matches(link.dataset.mobiSearch,query);if(!link.hidden)found++;}
        group.hidden=!found;group.classList.toggle('is-searching',Boolean(query));
        const more=group.querySelector('.mobi-group-more');if(more)more.hidden=Boolean(query);
        count+=found;
      }
      document.getElementById('mobi-hub-result-count').textContent=count+' ta sahifa';
      document.getElementById('mobi-hub-empty').hidden=count>0;
    }
    input.addEventListener('input',filter);
    for(const tab of tabs)tab.addEventListener('click',()=>{selected=tab.dataset.mobiGroup;tabs.forEach(t=>t.setAttribute('aria-pressed',String(t===tab)));filter();});
    document.querySelectorAll('.mobi-group-more').forEach(button=>button.addEventListener('click',()=>{const group=button.closest('.mobi-directory-group'),expanded=group.classList.toggle('is-expanded');button.setAttribute('aria-expanded',String(expanded));}));
    filter();
  }
  function finder() {
    const dialog=document.getElementById('mobi-finder'),source=document.getElementById('mobi-page-catalog');if(!dialog||!source)return;
    const pages=JSON.parse(source.textContent),input=document.getElementById('mobi-finder-input'),results=document.getElementById('mobi-finder-results');let selected=0,lastFocus;
    function highlight(){const links=[...results.querySelectorAll('a')];selected=Math.max(0,Math.min(selected,links.length-1));links.forEach((a,i)=>a.classList.toggle('is-selected',i===selected));links[selected]?.scrollIntoView({block:'nearest'});}
    function draw(){
      results.replaceChildren();const rows=pages.filter(p=>matches(p.search+' '+p.group_title,input.value));
      for(const page of rows){
        const link=document.createElement('a');link.href=page.url;link.appendChild(icon(page.icon));
        const content=document.createElement('div'),title=document.createElement('span'),group=document.createElement('small');title.textContent=page.title;group.textContent=page.group_title;content.append(title,group);link.append(content,icon('north_east'));results.appendChild(link);
      }
      if(!rows.length){const empty=document.createElement('p');empty.textContent='Bu nomdagi sahifa topilmadi.';results.appendChild(empty);}
      selected=0;highlight();
    }
    function open(){lastFocus=document.activeElement;input.value='';draw();if(!dialog.open)dialog.showModal();input.focus();}
    document.querySelectorAll('[data-mobi-open-finder]').forEach(b=>b.addEventListener('click',open));
    document.querySelector('[data-mobi-close-finder]')?.addEventListener('click',()=>dialog.close());
    dialog.addEventListener('close',()=>lastFocus?.focus());
    dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close();}});
    input.addEventListener('input',draw);
    dialog.addEventListener('keydown',e=>{if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();selected+=e.key==='ArrowDown'?1:-1;highlight();}else if(e.key==='Enter'){const link=results.querySelectorAll('a')[selected];if(link){e.preventDefault();link.click();}}});
    document.addEventListener('keydown',e=>{
      const editing=e.target.closest('input,textarea,select,[contenteditable=true]');
      if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();open();}
      else if(e.key==='/'&&!editing&&!dialog.open){e.preventDefault();const search=document.getElementById('mobi-hub-search');if(search)search.focus();else open();}
    });
  }
  function headingsAndControls() {
    document.querySelectorAll('.mobi-account a,.mobi-account button,.mobi-page-heading h1,#submit-row button,#submit-row a,#content fieldset label,#content thead th,#content #changelist-filter a,#content #changelist-filter h3,#content #toolbar button,#content .action-counter,#content .actions label,#content select[name=status] option,#content .datetimeshortcuts a').forEach(translateElement);
    document.querySelectorAll('#content [data-label]').forEach(e=>{e.dataset.label=translated(e.dataset.label);});
    document.querySelectorAll('#content input[type=submit]').forEach(e=>{e.value=translated(e.value);});
    document.querySelectorAll('#content input[placeholder]').forEach(e=>{e.placeholder=translated(e.placeholder);});
    document.querySelectorAll('#submit-row a[href$="/delete/"]').forEach(link=>{for(const node of link.childNodes){if(node.nodeType===Node.TEXT_NODE&&/^Delete\s/i.test(node.textContent.trim()))node.textContent=' O‘chirish ';}});
    const seen=new Map();
    document.querySelectorAll('.mobi-page-actions a[href]').forEach(link=>{
      const url=new URL(link.href,location.origin),identity=url.pathname+url.search;
      if(seen.has(identity)){
        const previous=seen.get(identity);
        if(/^Add\s/i.test(previous.textContent.trim())){previous.hidden=true;seen.set(identity,link);}else link.hidden=true;
      }else seen.set(identity,link);
    });
    document.querySelectorAll('.mobi-page-actions a[href]').forEach(link=>{
      if(/\/add\/$/.test(new URL(link.href).pathname)&&/^Add\s/i.test(link.textContent.trim())){
        const nodes=[...link.childNodes].filter(n=>n.nodeType===Node.TEXT_NODE&&n.textContent.trim());if(nodes.length)nodes[0].textContent=' Qo‘shish ';
      }else translateElement(link);
    });
  }
  function lists() {
    const table=document.getElementById('result_list');if(!table)return;
    table.classList.toggle('mobi-has-select',Boolean(table.querySelector('.action-select')));
    const rows=[...table.querySelectorAll('tr.data-row')];
    for(const row of rows){
      const cells=[...row.children].filter(c=>!c.classList.contains('action-checkbox'));
      const editable=row.querySelector('input:not([type=checkbox]):not([type=hidden]),select,textarea');
      if(cells.length<=6||editable)continue;
      const main=row.querySelector('th')||cells[0],keep=new Set([main]);
      cells.filter(c=>/field-(status|total_amount|created_at|admin_actions|actions|action_links)/.test(c.className)).slice(0,4).forEach(c=>keep.add(c));
      for(const cell of cells){if(keep.size>=5)break;keep.add(cell);}
      const extra=cells.filter(c=>!keep.has(c));if(!extra.length)continue;
      extra.forEach(cell=>cell.dataset.mobiDetail='true');
      const cell=document.createElement('td');cell.className='mobi-row-more';
      const button=document.createElement('button');button.type='button';button.setAttribute('aria-expanded','false');
      const text=document.createElement('span');text.textContent='Batafsil · yana '+extra.length+' ta maydon';button.append(text,icon('expand_more'));
      button.addEventListener('click',()=>{const expanded=row.classList.toggle('mobi-row-expanded');button.setAttribute('aria-expanded',String(expanded));text.textContent=expanded?'Qisqartirish':'Batafsil · yana '+extra.length+' ta maydon';});
      cell.appendChild(button);row.appendChild(cell);
    }
    table.querySelectorAll('img').forEach(img=>{
      const yes=img.src.endsWith('/icon-yes.svg'),no=img.src.endsWith('/icon-no.svg');if(!yes&&!no)return;
      const badge=document.createElement('span');badge.className='mobi-bool '+(yes?'is-yes':'is-no');badge.textContent=yes?'Ha':'Yo‘q';badge.setAttribute('aria-label',badge.textContent);img.replaceWith(badge);
    });
    const bulk=document.querySelector('.mobi-bulk-bar');if(bulk){const update=()=>bulk.classList.toggle('is-visible',Boolean(table.querySelector('.action-select:checked')));document.addEventListener('change',e=>{if(e.target.matches('.action-select,#action-toggle'))setTimeout(update,0);});update();}
  }
  function safePreview(text,target) {
    const template=document.createElement('template');template.innerHTML=text;
    const tags={B:'strong',STRONG:'strong',I:'em',EM:'em',U:'u',S:'s',CODE:'code',PRE:'pre',BR:'br',A:'a'};
    const walk=node=>{
      if(node.nodeType===Node.TEXT_NODE)return document.createTextNode(node.textContent);
      if(node.nodeType!==Node.ELEMENT_NODE||['SCRIPT','STYLE','IFRAME','OBJECT'].includes(node.tagName))return document.createTextNode('');
      const el=document.createElement(tags[node.tagName]||'span');if(node.tagName==='A'&&/^https?:\/\//i.test(node.getAttribute('href')||'')){el.href=node.getAttribute('href');el.target='_blank';el.rel='noopener noreferrer';}
      for(const child of node.childNodes)el.appendChild(walk(child));return el;
    };
    target.replaceChildren();for(const child of template.content.childNodes)target.appendChild(walk(child));if(!text.trim())target.textContent='Xabaringiz shu yerda ko‘rinadi…';
  }
  function direct() {
    const root=document.getElementById('mobi-direct');if(!root)return;
    const text=document.getElementById('id_message'),target=document.getElementById('mobi-direct-preview-text'),file=document.getElementById('id_image');let blob;
    const update=()=>{safePreview(text.value,target);document.getElementById('mobi-direct-counter').textContent=text.value.length+' belgi';};
    text.addEventListener('input',update);update();
    root.querySelectorAll('[data-mobi-format]').forEach(button=>button.addEventListener('click',()=>{const a=text.selectionStart,b=text.selectionEnd,tag=button.dataset.mobiFormat,value=text.value;text.value=value.slice(0,a)+'<'+tag+'>'+value.slice(a,b)+'</'+tag+'>'+value.slice(b);text.focus();text.setSelectionRange(a+tag.length+2,b+tag.length+2);update();}));
    file?.addEventListener('change',()=>{const chosen=file.files[0];if(!chosen)return;if(blob)URL.revokeObjectURL(blob);blob=URL.createObjectURL(chosen);const image=document.getElementById('mobi-direct-preview-image');image.src=blob;image.hidden=false;});
    document.getElementById('image-clear_id')?.addEventListener('change',e=>document.getElementById('mobi-direct-preview-image').hidden=e.target.checked);
    const include=document.getElementById('id_include_webapp_button');const buttonPreview=()=>document.getElementById('mobi-direct-preview-button').hidden=!include.checked;include?.addEventListener('change',buttonPreview);buttonPreview();
  }
  ready(()=>{
    navigation();hub();finder();
    if(!document.body.classList.contains('mobi-keep-content')){headingsAndControls();lists();direct();}
  });
})();
