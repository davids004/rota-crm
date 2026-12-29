"""Componentes de atendimento. O servidor define os prazos e a visibilidade."""
from datetime import datetime, timedelta
from hashlib import sha256
from html import escape
from rota import ADMIN, CLOSED, NEW, TALK, awaiting_first, priority, display
from business import DAYS, critical, policy, elapsed


def alerts(s,actor,token,home,scope='Carteira',pending=0,optional=0):
    now=datetime.fromisoformat(s['now'])
    rows=[]
    for l in s['leads']:
        if l['review'] or l['stage'] in CLOSED or actor not in (ADMIN,l['owner']):
            continue
        (band,due,ident),action,_,label=priority(s,l)
        named=due!=datetime.min
        scheduled=l['appointment'] or l.get('follow')
        if band==3 and not (scheduled and due.date()==now.date()):
            continue
        urgent=band<2 and named
        level=('Crítico' if critical(s,l,due) else 'Atrasado' if due<now else 'Urgente') if urgent else ('Atenção' if band==2 and named else 'Hoje' if named else 'Revisar')
        key=sha256(f'{token}:{ident}:{l["owner"]}:{due}:{action}:{level}'.encode()).hexdigest()[:24]
        stamp=display(due.isoformat()) if named else 'Sem horário'
        timing=level+' · '+label if named else level
        rows.append(((band,due,ident),f"""<div class="notice n{band}" data-key="{key}" data-urgent="{int(urgent)}">
        <small>{escape(timing)} · {l['owner']}</small>
        <a href="/lead?id={ident}">{escape(l['name'])} →</a>
        <div>{escape(action)} · {stamp}</div>
        <div class=noticeTools hidden><button type=button data-minutes="5">Adiar 5 min</button>
        <button type=button data-minutes="0">Dispensar</button></div></div>"""))
    if actor == ADMIN and (pending or optional):
        rows.append(((-1,datetime.min,0),f'<div class="notice importNotice" data-key="imports"><small>Importação · Equipe</small><a href="/manage#review">Revisar importações →</a><div>Obrigatórias · {pending} | Complementares · {optional}</div></div>'))
    remaining=max(0,len(rows)-25)
    rows=sorted(rows)[:25]
    items=''.join(x for _,x in sorted(rows)) or '<p>Tudo em dia. Nenhum aviso agora.</p>'
    if remaining:
        items+=f'<p>Mais {remaining} avisos. Use os filtros na fila para refinar a seleção.</p>'
        scope+=' · Top 25'
    return f"""<details class=bell id=bell data-now="{now.toordinal()*1440+now.hour*60+now.minute}" data-home="{int(home)}">
    <summary><svg aria-hidden=true viewBox="0 0 24 24"><path d="M5 10a7 7 0 0 1 14 0v5l2 3H3l2-3zM10 21h4"/></svg>Avisos · {scope} <b id=badge>{len(rows)}</b></summary>
    <div class=drawer><div class=drawerTitle><b>Avisos · {scope}</b><button hidden type=button id=closeBell>Fechar</button></div>
    <small>Atualizados a cada tela. Adiar usa o relógio simulado nesta aba. A fila não muda.</small>
    <p id=feedback role=status></p>{items}</div></details>"""


def progress(s,l,due):
    if due==datetime.min:
        return ''
    now=datetime.fromisoformat(s['now'])
    if (l['appointment'] or l.get('follow')) and priority(s,l)[1]!='Fazer primeiro contato':
        total=s['limits']['Alerta']
        spent=max(0,total-(due-now).total_seconds()/60)
        title='Janela de alerta'
    else:
        stage=l['stage']
        total=s['limits'][NEW if awaiting_first(l) else TALK if stage==NEW else stage]
        spent=elapsed(datetime.fromisoformat(l['last'] or l['start']),min(now,due),policy(s))
        title='Prazo consumido'
    pct=min(100,int(100*spent/total))
    return f'<progress aria-label="{title}" title="{title} · {pct}%" max=100 value={pct}></progress>'


def week(now,appointments):
    out='<details class=weekly><summary>Próximos 7 dias</summary><div class=days>'
    for offset in range(7):
        day=now+timedelta(days=offset)
        title='Hoje' if not offset else DAYS[day.weekday()]
        out+=f'<div><b>{title} · {day:%d/%m}</b>'
        out+=''.join(f'<a href="/lead?id={ident}">{at[11:]} · {escape(l["name"])}<small>{escape(desc)} · {l["owner"]}</small></a>'
                     for at,ident,desc,l in sorted(appointments) if at[:10]==day.date().isoformat()) or '<small>Livre</small>'
        out+='</div>'
    return out+'</div></details>'


SCRIPT="""(()=>{
for(const link of document.querySelectorAll('[data-jump]')){
 link.onclick=event=>{
  const target=document.getElementById(link.dataset.jump);
  if(target){event.preventDefault();target.scrollIntoView();target.querySelector('input,select')?.focus({preventScroll:true})}
 };
}
for(const button of document.querySelectorAll('button.copy')){
 button.hidden=false;
 button.onclick=async()=>{
  const target=button.previousElementSibling;
  try{await navigator.clipboard.writeText(target.textContent);button.textContent='Copiado'}
  catch{const selection=window.getSelection();selection.selectAllChildren(target);button.textContent='Use Ctrl+C ou ⌘C'}
 };
}
for(const form of document.querySelectorAll('form')){
 const channel=form.elements.namedItem('channel'),stage=form.elements.namedItem('stage');
 const show=(name,visible)=>{
  const field=form.elements.namedItem(name);
  if(field && field.closest)field.closest('label').hidden=!visible;
 };
 if(channel){
  const sync=()=>{
   const effective=form.elements.namedItem('outcome').selectedIndex===0;
   const meeting=form.querySelector('input[name=meeting]');
   if(meeting)meeting.closest('fieldset').hidden=!effective||channel.value!=='Reunião';
   const callback=form.elements.namedItem('follow').closest('fieldset');
   callback.hidden=!effective;
   callback.disabled=!effective;
   const done=form.elements.namedItem('done');
   show('done',effective);
   show('early',effective&&done&&done.checked);
   if(done)done.disabled=!effective;
   const early=form.elements.namedItem('early');
   if(early&&(!effective||!done.checked))early.checked=false;
  };
  form.addEventListener('change',sync);sync();
 }
 if(stage&&form.elements.namedItem('loss')){
  const sync=()=>{
   show('loss',stage.value==='Perdido');
   show('when',stage.value==='Reunião agendada');
   show('confirm',['Perdido','Convertido'].includes(stage.value));
   const choice=form.querySelector('.meetingChoice');
   if(choice)choice.hidden=['Perdido','Convertido'].includes(stage.value);
   for(const name of ['confirm']){
    const box=form.elements.namedItem(name);
    if(box&&box.closest('label').hidden)box.checked=false;
   }
  };
  form.addEventListener('change',sync);sync();
 }
}
const bell=document.querySelector('#bell');
if(!bell)return;
const panel=bell.querySelector('.drawer'), badge=bell.querySelector('#badge'),
rows=[...panel.querySelectorAll('.notice')], now=Number(bell.dataset.now);
const popup=document.createElement('div');
popup.className='headsUp';
popup.setAttribute('role','status');
popup.hidden=true;
const agenda=document.querySelector('.diary');
if(agenda && matchMedia('(min-width:1151px)').matches){
 popup.classList.add('attached');
 agenda.parentNode.prepend(popup);
}else{popup.classList.add('inlineNotice');bell.after(popup)}
const read=r=>{try{return Number(sessionStorage.getItem('rota:'+r.dataset.key))||0}catch{return 0}};
const write=(r,v)=>{try{sessionStorage.setItem('rota:'+r.dataset.key,String(v))}catch{}};
function update(){
 let count=0;
 for(const r of rows){
  if(r.dataset.key==='imports'){count++;continue}
  const v=read(r), muted=v>now;
  if(!muted)count++;
  const tools=r.querySelector('.noticeTools');
  tools.hidden=false;
  tools.children[0].hidden=muted;
  tools.children[1].textContent=muted?(v===Infinity?'Reativar aviso':'Adiado · reativar'):'Dispensar';
  r.classList.toggle('muted',muted);
 }
 badge.textContent=count;
}
function closePopup(){popup.hidden=true}
function toggle(open){bell.open=open;closePopup();bell.querySelector('summary').focus()}
bell.querySelector('#closeBell').hidden=false;
bell.querySelector('#closeBell').onclick=()=>toggle(false);
bell.ontoggle=closePopup;
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'){if(bell.open)toggle(false);closePopup()}});
document.addEventListener('pointerdown',ev=>{if(!bell.contains(ev.target))bell.open=false});
document.addEventListener('focusin',ev=>{if(!bell.contains(ev.target))bell.open=false});
function choose(ev){
 const btn=ev.target.closest('button[data-minutes]');
 if(!btn)return;
 const r=rows.find(x=>x.dataset.key===btn.closest('.notice').dataset.key);
 const restore=read(r)>now;
 write(r,restore?0:(Number(btn.dataset.minutes)?now+5:Infinity));
 update();
 const message=read(r)!==(restore?0:(Number(btn.dataset.minutes)?now+5:Infinity))?'O navegador bloqueou as preferências da aba.':restore?'Aviso reativado.':Number(btn.dataset.minutes)?'Adiado por 5 minutos simulados.':'Aviso dispensado. A fila continua igual.';
 bell.querySelector('#feedback').textContent=message;
 if(popup.contains(btn)){popup.textContent=message;setTimeout(closePopup,2800)}
}
panel.onclick=choose;
popup.onclick=choose;
update();
const fresh=rows.filter(r=>r.dataset.urgent==='1' && read(r)!==-1 && read(r)<=now);
if(bell.dataset.home==='1' && fresh.length){
 const top=fresh[0];
 const dismiss=document.createElement('button');
 dismiss.className='hidePopup';dismiss.textContent='Fechar';dismiss.onclick=closePopup;
 const compact=window.matchMedia('(max-width: 760px)').matches;
 popup.append(dismiss);
 if(!compact&&!document.querySelector('.desk'))popup.append(top.cloneNode(true));
 if(compact || document.querySelector('.desk') || fresh.length>1){
  const more=document.createElement('button');
  more.textContent=compact || document.querySelector('.desk') ? 'Ver urgências · '+fresh.length : 'Ver todos os avisos ('+fresh.length+' urgentes)';more.onclick=()=>toggle(true);popup.append(more);
 }
 popup.hidden=false;
 fresh.forEach(r=>write(r,-1));
}
})();"""
