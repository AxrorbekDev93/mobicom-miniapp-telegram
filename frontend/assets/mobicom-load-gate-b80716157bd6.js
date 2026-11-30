/* Explicit pre-admission overload retry only; network/checkout errors are never replayed. */
(() => {
  if(window.__mobicomLoadGateInstalled)return;
  window.__mobicomLoadGateInstalled=true;
  const original=window.fetch.bind(window), waiting=new Map();
  let dialog,interval,sequence=0;
  const excluded=/^\/api\/(?:tracking\/|mobile\/|health(?:\/|$)|entry-promotion\/events\/|feed-banners\/events\/|telegram\/webhook\/)/;
  function update(){
    if(!waiting.size){if(dialog?.open)dialog.close();if(interval){clearInterval(interval);interval=null;}return;}
    if(!document.body)return;
    if(!dialog){
      dialog=document.createElement('dialog');dialog.id='mobicom-busy-overlay';
      dialog.setAttribute('aria-labelledby','mobicom-busy-title');
      dialog.innerHTML='<div class="mobicom-busy-card"><span class="mobicom-busy-spinner" aria-hidden="true"></span><h2 id="mobicom-busy-title">Mijozlar ko‘paygan, biroz kuting</h2><p>So‘rovingiz qayta yuboriladi. Sahifani yangilashingiz shart emas.</p><strong id="mobicom-busy-count" aria-live="polite"></strong><p class="mobicom-busy-note">Bu keyingi urinishgacha bo‘lgan vaqt.</p></div>';
      dialog.addEventListener('cancel',event=>event.preventDefault());document.body.appendChild(dialog);
    }
    if(!dialog.open){if(typeof dialog.showModal==='function')dialog.showModal();else{dialog.open=true;dialog.style.display='flex';}}
    const remaining=Math.max(0,Math.ceil((Math.min(...waiting.values())-Date.now())/1000));
    dialog.querySelector('#mobicom-busy-count').textContent=remaining?`${remaining} soniyadan keyin qayta urinamiz`:'Qayta urinilmoqda…';
  }
  function enter(id,until){waiting.set(id,until);update();if(!interval)interval=setInterval(update,150);}
  function leave(id){waiting.delete(id);update();}
  function sleep(ms,signal){return new Promise((resolve,reject)=>{
    if(signal?.aborted){reject(signal.reason||new DOMException('Aborted','AbortError'));return;}
    const abort=()=>{clearTimeout(timer);signal?.removeEventListener('abort',abort);reject(signal.reason||new DOMException('Aborted','AbortError'));};
    const timer=setTimeout(()=>{signal?.removeEventListener('abort',abort);resolve();},ms);signal?.addEventListener('abort',abort,{once:true});
  });}
  window.fetch=async function(input,options){
    let url;
    try{url=new URL(input instanceof Request?input.url:input,location.href);}catch{return original(input,options);}
    if(url.origin!==location.origin||!url.pathname.startsWith('/api/')||excluded.test(url.pathname))return original(input,options);
    const template=new Request(input,options),signal=template.signal,id=++sequence,started=Date.now();
    let attempt=0;
    try{
      while(true){
        if(signal.aborted)throw signal.reason||new DOMException('Aborted','AbortError');
        const response=await original(template.clone());
        if(![429,503].includes(response.status)||response.headers.get('X-Mobicom-Busy')!=='1')return response;
        const raw=Number(response.headers.get('Retry-After'));
        const delay=(Number.isFinite(raw)&&raw>0?Math.min(5,Math.max(.5,raw)):2)*1000+Math.floor(Math.random()*800);
        if(++attempt>12||Date.now()-started+delay>30000)return response;
        try{await response.body?.cancel();}catch{}
        enter(id,Date.now()+delay);await sleep(delay,signal);
      }
    }finally{leave(id);}
  };
  window.__mobicomLoadGate={active:()=>waiting.size};
})();
