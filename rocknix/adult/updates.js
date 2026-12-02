(() => {
  'use strict';
  const token=document.querySelector('meta[name="cubby-session"]').content;
  const $=id=>document.getElementById(id);
  const ACTIONS={idle:['check','Check for updates'],rolled_back:['check','Check for updates'],error:['check','Try again'],
    available:['download','Download update'],staged:['apply','Install and restart'],
    unconfigured:[null,'Updates unavailable'],
    checking:[null,'Checking…'],downloading:[null,'Downloading…'],trial:[null,'Restarting…']};
  const TONES={available:'warn',staged:'warn',rolled_back:'bad',error:'bad'};
  let busy=false, pending=false, polling=false, checked=false, next=null, generation=0, actionError=null, errorPhase=null, retryAction=null, phase=null;
  async function request(action) {
    const r=await fetch('/api/update',{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-Cubby-Session':token},body:JSON.stringify({action})});
    const value=await r.json(); if(!r.ok) throw Error(value.error||'Update unavailable'); return value;
  }
  function say(text,tone) { $('status').textContent=text; if(tone)$('status').dataset.tone=tone; else delete $('status').dataset.tone; }
  function render(r) {
    const labels={unconfigured:'Updates are not configured on this installation.',
      idle:checked?'Cubby is up to date.':'Cubby is ready. Check for updates when online.',
      checking:'Checking for updates…',available:'An update is available.',downloading:'Downloading and verifying update…',
      staged:'Update verified. Install when ready.',trial:'Restarting Cubby…',
      rolled_back:'The last update could not start. The previous Cubby was restored.',error:r.error||'Update failed. Please retry.'};
    // An idle status is not evidence that a failed request succeeded. Keep the
    // failure visible until an intentional retry or an authoritative new phase.
    const failed=actionError && (r.phase===errorPhase || r.phase==='idle');
    phase=r.phase;
    say(failed?actionError:labels[r.phase]||r.phase,failed?'bad':TONES[r.phase]||(r.phase==='idle'&&checked?'ok':''));
    busy=r.phase in {checking:1,downloading:1,trial:1};
    document.body.classList.toggle('busy',pending||busy);
    const incoming=['available','staged'].includes(r.phase)?r.version:null;
    $('version').textContent='Cubby'+(incoming?' '+incoming:r.installed?' '+r.installed:'');
    const [action,label]=failed?[retryAction,'Try again']:ACTIONS[r.phase]||[null,'Updates unavailable'];
    next=action;
    // Always retain this focus target, including unavailable installations.
    $('action').hidden=false;
    if($('action').textContent!==label)$('action').textContent=label;
    $('action').setAttribute('aria-disabled',String(pending||!action));
  }
  async function status() {
    if(pending||polling)return false;
    const version=generation; polling=true;
    try {
      const r=await request('status');
      if(version!==generation)return false;
      render(r); return true;
    } catch(e) { if(version===generation)say(e.message,'bad'); return false; }
    finally {polling=false;}
  }
  $('action').onclick=async()=>{
    if(pending||!next)return;
    const action=next; pending=true; generation++; actionError=null;
    errorPhase=phase; retryAction=action;
    $('action').setAttribute('aria-disabled','true');
    document.body.classList.toggle('busy',true);
    try {
      const r=await request(action);
      if(action==='check')checked=true;
      render(r.phase?r:{phase:{check:'checking',download:'downloading',apply:'trial'}[action]});
    } catch(e) {
      actionError=e.message; say(actionError,'bad'); next=action;
      $('action').textContent='Try again';
    } finally {
      pending=false;
      $('action').setAttribute('aria-disabled',String(!next));
      document.body.classList.toggle('busy',busy);
      await status();
    }
  };
  $('back').onclick=()=>{if(!pending)location.replace('/#options');};
  function buttons(){return [...document.querySelectorAll('button')].filter(b=>!b.hidden);}
  function move(direction){const b=buttons(),i=b.indexOf(document.activeElement);b[(i+direction+b.length)%b.length]?.focus();}
  document.addEventListener('keydown',e=>{
    if(pending)return;
    if(['ArrowDown','ArrowRight','ArrowUp','ArrowLeft'].includes(e.key)){e.preventDefault();move(['ArrowDown','ArrowRight'].includes(e.key)?1:-1);}
    if(e.key==='Escape')$('back').click();
  });
  window.HandheldInput.createInput({repeat:true,keyboard:false,onAction:event=>{
    if(pending)return;
    if(event.button==='a')document.activeElement?.click();
    else if(event.button==='b'||event.button==='exit')$('back').click();
    else if(['up','left'].includes(event.button))move(-1);
    else if(['down','right'].includes(event.button))move(1);
  }});
  setInterval(status,1500);$('action').focus();
  status().then(initialized=>{if(initialized)window.CubbyUIReady?.();});
})();
