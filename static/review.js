(() => {
 const $ = id => document.getElementById(id); let token = '';
 const node = (tag, text) => { const e = document.createElement(tag); e.textContent = text; return e; };
 const msg = t => $('message').textContent = t;
 async function call(path, method='GET', body) {
  const r = await fetch(path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},...(body ? {body:JSON.stringify(body)} : {})});
  if (!r.ok) { if(r.status===401 && token) reset(); throw Error(r.status===401?'Invalid credentials or expired session.': 'Request failed ('+r.status+'). Check server settings.'); }
  return r.json();
 }
 function reset(){token=''; $('dashboard').hidden=true; $('signin').hidden=false; $('queue').replaceChildren();}
 async function load(){
  $('queue').replaceChildren();
  try {
   const status=await call('/api/review-status');
   if(!status.enabled || !status.key_configured){$('count').textContent='Queue not configured'; msg('Enable CLINASSIST_QUEUE and set CLINASSIST_PASSPHRASE before starting the server.');return;}
   const items=await call('/api/review'); $('count').textContent=`Pending reviews (${items.length})`; msg(items.length?'Select a decision after checking the source.':'No pending reviews.');
   for(const it of items){
    const card=node('article',''); card.className='card flag'; card.append(node('h3',`Case #${it.id} — Pending`),node('p',it.masked_text),node('h4','Review reasons'));
    const ul=node('ul',''); for(const reason of it.reasons) ul.append(node('li',reason)); card.append(ul);
    for(const [label,key] of [['English','simple_english'],['Bengali','bengali'],['Hindi','hindi']]) card.append(node('h4',label),node('p',it.payload[key]||''));
    const row=node('div',''); row.className='row';
    for(const action of ['approve','reject']){const b=node('button',action==='approve'?'Approve draft':'Reject draft'); b.onclick=async()=>{if(!confirm(`${action} case #${it.id}?`))return; for(const x of row.children)x.disabled=true; try{await call('/api/review/'+it.id,'POST',{action});await load();}catch(e){msg(e.message);for(const x of row.children)x.disabled=false;}};row.append(b);} card.append(row); $('queue').append(card);
   }
  }catch(e){msg(e.message);}
 }
 $('loginform').onsubmit=async e=>{e.preventDefault();try{const r=await call('/api/login','POST',{username:$('u').value,password:$('p').value});token=r.token;$('signin').hidden=true;$('dashboard').hidden=false;await load();}catch(e){msg(e.message);}finally{$('p').value='';}};
 $('refresh').onclick=load; $('logout').onclick=async()=>{try{await call('/api/logout','POST');reset();msg('Signed out.');}catch(e){reset();msg(e.message);}};
})();
