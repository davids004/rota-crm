import secrets
import os
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import RLock
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from email.parser import BytesParser
from email.policy import default
from collections import Counter
from getpass import getpass
import hashlib
import sys
from rota import *
import planilha
import governance as gov
from ux import alerts, progress, week, SCRIPT
from reports import controls as policy_fields, insights


def e(x):
    return escape(str(x))


def select(name, values, current='', title=''):
    options = ''.join(f'<option {"selected" if x==current else ""}>{e(x)}</option>' for x in values)
    return f'<label>{title or name}<select name="{name}">{options}</select></label>'


from html.parser import HTMLParser


class Draft(HTMLParser):
    """Reaplica apenas controles visíveis do formulário que falhou."""
    def __init__(self, data):
        super().__init__()
        self.data=data
        self.parts=[]
        self.choice=None
        self.option=False

    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        name=a.get('name')
        value=self.data.get(name)
        if tag=='select':
            self.choice=value
        elif tag=='option' and self.choice is not None:
            self.option=True
            return
        elif tag=='input':
            kind=a.get('type','text')
            if kind in ('radio','checkbox'):
                a.pop('checked',None)
                if a.get('value')==value and name not in ('confirm','early','meeting','cancel','commercial','contacts'):
                    a['checked']=None
            elif kind not in ('hidden','file','password') and value is not None:
                a['value']=value
        attrs=''.join(' '+k+('' if v is None else f'="{e(v)}"') for k,v in a.items())
        self.parts.append(f'<{tag}{attrs}>')
        if tag=='textarea' and value:
            self.parts.append(e(value))

    def handle_data(self,data):
        if self.option:
            self.parts.append('<option selected>' if self.choice==data else '<option>')
            self.option=False
        self.parts.append(e(data))

    def handle_endtag(self,tag):
        if tag=='select':
            self.choice=None
        self.parts.append(f'</{tag}>')


def conflicts(s,owner):
    slots=Counter(at for l in s['leads'] if l['owner']==owner and not l['review'] and l['stage'] not in CLOSED
                  for at in (l['appointment'],l.get('follow')) if at and at>=s['now'])
    return {at for at,n in slots.items() if n>1}


def screen(s, actor, token, route, p):
    admin = actor == ADMIN
    team=sellers(s)
    original=s
    if 'control' in s:
        s=dict(s,leads=[l for l in s['leads'] if not restricted(s,l['id'])])
    def form(op, body, label, ident=''):
        if op in ('edit','contact','stage','transfer'):
            stamp=version(s,visible(s,actor,str(ident)))
            body=f'<input type=hidden name=version value="{stamp}">'+body
        draft=p.get('_retry')
        if isinstance(draft,dict) and draft.get('op')==op and draft.get('id','')==str(ident):
            parser=Draft(draft)
            parser.feed(body)
            parser.close()
            body='<div class=fieldError role=alert tabindex="-1" autofocus>'+e(p['_message'])+'</div>'+''.join(parser.parts)
        return f"""<form method=post action="/" {'enctype="multipart/form-data"' if op=='import' else ''}>
        <input type=hidden name=csrf value="{token}"><input type=hidden name=rev value="{s['rev']}">
        <input type=hidden name=id value="{ident}"><input type=hidden name=op value="{op}">
        {body}<button>{label}</button></form>"""
    now = datetime.fromisoformat(s['now'])
    queue = repair_queue(original) if admin else []
    decisions = [l for l in s['leads'] if l['review'] or l.get('pending')] if admin else []
    incomplete = [l for l in s['leads'] if not (l['review'] or l.get('pending')) and l['stage'] not in CLOSED and (not l['phone'] or not l['mail'] or (l['stage']==MEET and not l['appointment']))] if admin else []
    count = len(queue) + len(decisions)
    overview = ''
    if admin:
        overview = '<div id=review class="reviewBox '+('pending' if count else 'clear')+'" role=status>'
        overview += '<strong>'+('Atenção necessária · '+str(count)+' pendências obrigatórias' if count>1 else 'Atenção necessária · 1 pendência obrigatória' if count else 'Tudo certo com as pendências obrigatórias')+'</strong>'
        overview += '<div class=jumpLinks>'
        for amount, label, anchor in [(len(queue),'Corrigir linhas','repairs'),(len(decisions),'Revisar carteiras','decisions'),(len(incomplete),'Completar dados','optional')]:
            if amount:
                overview += f'<a href="/manage#{anchor}">{label} ({amount}) →</a>'
        overview += '</div><small>Todos os lotes · Os dados a completar ficam fora do total obrigatório.</small></div>'
    links = [('/', 'Fila', 'M3 5h18M3 12h12M3 19h6'),
             ('/agenda','Agenda','M3 5h18v16H3zM3 10h18M8 3v4m8-4v4M8 15h3'),
             ('/all','Carteira','M3 6h7l2 2h9v12H3zM3 11h18')]
    if admin:
        links += [('/team','Equipe','M4 20V10h4v10zm6 0V4h4v16zm6 0V8h4v12z'),
                  ('/manage','Importar e revisar'+(f'<b class=issueBadge>{count}</b>' if count else ''),'M12 16V3m-6 6 6-6 6 6M3 15v6h18v-6'),
                  ('/settings','Regras','M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-7 2v4')]
        links = [links[3],('/', 'Fila da equipe',links[0][2]),links[1],links[2],('/settings','Regras comerciais',links[5][2]),links[4]]
        links.insert(1,('/insights','Indicadores','M4 20V9m7 11V4m7 16v-7'))
    links.append(('/new','Novo cliente','M12 4v16M4 12h16'))
    if 'control' in s:
        icon='M3 4h18v16H3zM7 9h10M7 14h8'
        if admin:
            links.extend([('/users','Usuários',icon),('/privacy','Privacidade',icon),('/security','Auditoria',icon)])
        links.append(('/profile','Meu perfil',icon))
        if s['control']['accounts'][actor]['temporary']:
            links=links[-1:]
    tabs = ''
    for url,name,path in links:
        active = 'aria-current=page' if route==url else ''
        tabs += f'<a href="{url}" {active}><svg aria-hidden="true" viewBox="0 0 24 24"><path d="{path}"/></svg>{name}</a>'
    head = f'<nav><strong><i>R</i> rota<span>cursos</span></strong>{tabs}<footer>{actor} · '+('Gestão' if admin else 'Vendas')+form('logout','','Sair')+'</footer></nav>'
    day = ['Segunda-feira','Terça-feira','Quarta-feira','Quinta-feira','Sexta-feira','Sábado','Domingo'][now.weekday()]
    if 'control' in s:
        if s['control']['accounts'][actor]['temporary']:
            return head+gov.account_page(original,actor,'/profile',form,select)
        if route in ('/profile','/users','/security','/privacy'):
            if route=='/privacy' and not admin:
                raise PermissionError
            status='<p role=status>Alteração salva.</p>' if p.get('saved') else ''
            return head+status+(gov.privacy(original,p,form,select) if route=='/privacy' else gov.account_page(original,actor,route,form,select))
    scope=s
    if route in ('/','/agenda','/all','/insights'):
        scope=dict(s,leads=[l for l in s['leads'] if not l['review'] and (admin or actor==l['owner'])
            and (not admin or p.get('seller','Todos') in ('Todos',l['owner']))
            and p.get('stage','Todas') in ('Todas',l['stage']) and matches_query(l,p.get('q',''))
            and (route!='/agenda' or l.get('follow') or l['appointment'])
            and (route!='/' or not admin or p.get('late')!='1' or
                 (l['stage'] not in CLOSED and overdue(s,l)))])
    head += f'<header>{day}, {now:%d/%m/%Y} <span>Simulação · São Paulo &nbsp; <b>{now:%H:%M}</b></span>'+alerts(scope,actor,token,route in ('/','/team') and not p, 'Agenda' if route=='/agenda' else 'Seleção' if scope is not s and any(p.get(key) for key in ('seller','late','q','stage')) else 'Equipe' if admin else 'Carteira',count,len(incomplete))+'</header>'
    if admin and route in ('/team','/') and (count or incomplete):
        head += overview
    if p.get('saved') and route != '/manage':
        head += '<p role=status>Alteração salva. Prioridades recalculadas.</p>'

    def card(l, rank=0):
        ident = l['id']
        order = f'<span class=rank>{rank:02}</span>' if rank else ''
        initials=''.join(word[0] for word in l['name'].split()[:2]).upper()
        title = f'<div class=person><span class=avatar aria-hidden=true>{e(initials)}</span><div><h3><a href="/lead?id={ident}">{e(l["name"])}</a></h3><small>Responsável · {l["owner"]} · {l["stage"]}</small></div></div>'
        info = '<em>Encerrado</em>'
        if l['stage'] not in CLOSED:
            (band,stamp,_), action, why, label = priority(s,l)
            level = ['Urgente','Urgente','Atenção','Planejado'][band]
            reason,_,due = why.rpartition(' → ')
            if critical(s,l,stamp):
                level='Crítico'
            if forgotten(s,l):
                level+=' · Sem atividade'
            info = f'<div><b>{action}</b><br><small>{e(reason)}</small></div><div><b>{due}</b><br><em class=b{band}>{level} · {label}</em>{progress(s,l,stamp)}</div>'
        return f'<article>{order}<div>{title}</div>{info}</article>'

    def history(rows):
        return '<div class=timeline>'+''.join(f'<p><small>{display(t)} · {a} {("#"+str(i[0])) if i else ""}</small><br>{e(msg)}</p>'
                       for t,a,msg,*i in reversed(rows))+'</div>'

    note = '<label>Justificativa<input name=note maxlength=600 required></label>'
    if route=='/new' and admin and not team:
        return head+'<section><h1>Novo cliente</h1><a href="/users">Cadastre primeiro um vendedor</a></section>'
    if route in ('/', '/all', '/agenda'):
        seller = p.get('seller','Todos') if admin else actor
        stage = p.get('stage','Todas')
        leads = [l for l in s['leads'] if not l['review'] and seller in ('Todos',l['owner'])
                 and stage in ('Todas',l['stage']) and matches_query(l,p.get('q',''))]
        if route != '/all':
            leads = sorted([l for l in leads if l['stage'] not in CLOSED],key=lambda l:priority(s,l)[0])
        if admin and route=='/' and p.get('late')=='1':
            leads=[l for l in leads if overdue(s,l)]
            head += '<p role=status>Somente atrasados · <a href="/">Ver fila completa</a></p>'
        filters = select('seller',['Todos']+team,seller,'Vendedor') if admin else ''
        if admin and route=='/' and p.get('late')=='1':
            filters += '<input type=hidden name=late value=1>'
        filters += select('stage',['Todas']+STAGES,stage,'Etapa')
        controls = f'<form class=filters method=post action="{route}"><input type=hidden name=op value=search><input type=hidden name=csrf value="{token}">{filters}<label>Buscar cliente<input placeholder="Nome, telefone ou e-mail" type=search name=q value="{e(p.get("q",""))}"></label><button>Filtrar</button><a href="{route}">Limpar</a></form>'
        empty = '<section>Nenhum lead nesta seleção. Limpe os filtros ou consulte a carteira.</section>'
        rows=empty
        if route!='/agenda' and leads:
            size=25
            page=min(max(int(p.get('page','1')),1),(len(leads)-1)//size+1)
            start=(page-1)*size
            rows=''.join(card(l,i) for i,l in enumerate(leads[start:start+size],start+1))
            if len(leads)>size:
                hidden=''.join(f'<input type=hidden name="{k}" value="{e(p[k])}">' for k in ('q','seller','late','stage') if k in p)
                pager=f'<form class="filters pager" method=post action="{route}#results"><input type=hidden name=op value=search><input type=hidden name=csrf value="{token}">'+hidden
                if page>1:
                    pager+=f'<button name=page value="{page-1}">Anterior</button>'
                pager+=f'<span>{start+1} a {min(start+size,len(leads))} de {len(leads)}</span>'
                if start+size<len(leads):
                    pager+=f'<button name=page value="{page+1}">Próxima</button>'
                rows='<div id=results>'+rows+pager+'</form></div>'
        if route=='/all':
            return head+'<h1>Carteira</h1>'+controls+rows
        appointments = []
        for l in leads:
            if l['appointment']:
                appointments.append((l['appointment'],l['id'],'Reunião',l))
            if l.get('follow'):
                appointments.append((l['follow'],l['id'],'Retorno · '+l['reason'],l))
        groups = {'Em atraso':[], 'Hoje':[], 'Próximos dias':[]}
        clashes={owner:conflicts(s,owner) for owner in (team if admin else [actor])}
        for at,ident,description,l in sorted(appointments):
            if at in clashes[l['owner']]:
                description='Conflito de horário · '+description
            group = 'Em atraso' if at<s['now'] else 'Hoje' if at[:10]==s['now'][:10] else 'Próximos dias'
            stamp = at[11:] if at[:10]==s['now'][:10] else display(at)
            groups[group].append(f'<a class=slot href="/lead?id={ident}"><time>{stamp}</time><div>{e(l["name"])}<small>{e(description)} · {l["owner"]}</small></div></a>')
        agenda = ''.join('<h3>'+k+'</h3>'+''.join(v if route=='/agenda' else v[:3]) for k,v in groups.items() if v)
        agenda = agenda or '<p>Sem compromissos marcados. Registre uma conversa para combinar o próximo retorno.</p>'
        if route=='/agenda':
            return head+'<h1>Agenda</h1>'+controls+week(now,appointments)+'<section>'+agenda+'</section>'
        greeting = 'Bom dia' if now.hour<12 else 'Boa tarde' if now.hour<18 else 'Boa noite'
        head += ('<h1>Fila da equipe</h1><p>Supervisão das carteiras. Cada cliente permanece com o vendedor indicado.</p>' if admin else f'<h1>{greeting}, {actor}.</h1>')
        ranked = [priority(s,l) for l in leads]
        metrics = [('Ativos',len(leads)), ('Em atraso',sum(overdue(s,l) for l in leads)),
                   ('Sem 1º contato',sum(awaiting_first(l) for l in leads)),
                   ('Na agenda hoje',sum(a[0][:10]==s['now'][:10] for a in appointments)),
                   ('Sem horário',sum(l['stage']==MEET and not l['appointment'] for l in leads))]
        if leads and not admin:
            urgent=sum(r[0][0]<2 for r in ranked)
            today=sum(at[:10]==s['now'][:10] for at,*_ in appointments)
            completed=len({f[0] for f in s.get('facts',[]) if f[1][:10]==s['now'][:10] and f[2]==actor and f[3]=='contact'})
            head+=f'<p class=brief>Urgências na seleção <b>{urgent}</b> · Compromissos de hoje <b>{today}</b> · Clientes atendidos hoje na carteira <b>{completed}</b> · <a href="/agenda">Ver agenda →</a></p>'
        head += '<div class=metrics>'+''.join(f'<div>{k}<b>{v:02}</b></div>' for k,v in metrics)+'</div>'
        if not leads:
            return head+controls+empty
        if all(r[0][0]==3 for r in ranked):
            head+='<p class=guidance>Confira a próxima ação programada abaixo.</p>'
        head += '<div class=desk><div>'
        picks = [0]
        def category(lead):
            if awaiting_first(lead) and priority(s,lead)[1]=='Fazer primeiro contato':
                return 'novo'
            if lead['appointment'] or lead.get('follow'):
                return 'agenda'
            return 'novo' if awaiting_first(lead) else 'cadência'
        for i,l in enumerate(leads[1:],1):
            if ranked[i][0][0]<2 and category(l)!=category(leads[0]) and category(l)!='cadência':
                picks.append(i)
                break
        if category(leads[0])=='cadência':
            for i,l in enumerate(leads):
                if ranked[i][0][0]<2 and category(l) not in [category(leads[x]) for x in picks]:
                    picks.append(i)
                    break
        for i in picks:
            l = leads[i]
            (band,_,_),action,why,label = ranked[i]
            heading = ('Atender agora' if band<3 else 'Próxima ação') if i==0 else 'Também urgente'
            if admin:
                heading = 'Responsável · '+l['owner']
            if critical(s,l,ranked[i][0][1]):
                heading+=' · Crítico'
            head += f'<aside class="focus{i==0}"><div><small>{heading} · {label}</small><h2>{e(l["name"])}</h2><b>{action}</b><br>{e(why)}</div><a href="/lead?id={l["id"]}">Abrir ficha →</a></aside>'
        head += '<h2>Por onde começar</h2>'+controls+rows+'</div>'
        return head+'<div class=rail><section class=diary><h2>Agenda</h2>'+agenda+'<a href="/agenda">Ver agenda completa →</a></section></div></div>'
    if route in ('/new','/edit'):
        current=visible(s,actor,p['id']) if route=='/edit' else None
        if current:
            check(not current['review'])
        draft=p.get('_draft',current or {})
        if not isinstance(draft,dict):
            draft={}
        issue=p.get('_issue') if draft else None
        fields=select('owner',team,draft.get('owner',''),'Responsável') if admin and not current else ''
        for k,title in [('name','Nome obrigatório'),('phone','Telefone com DDD'),('mail','E-mail'),('origin','Origem (opcional)')]:
            if k=='phone':
                fields+='<fieldset><legend>Como falar com o cliente?</legend><small>Preencha o telefone ou o e-mail. Basta um dos dois.</small>'
            attrs='required' if k=='name' else ''
            if issue and issue[0]==k:
                fields+=f'<div role=alert class=fieldError id=problem>{e(issue[1])}</div>'
                attrs+=' autofocus aria-invalid=true aria-describedby=problem'
            fields+=f'<label>{title}<input maxlength=254 name={k} value="{e(draft.get(k,""))}" {attrs}></label>'
            if k=='mail':
                fields+='</fieldset>'
        if current:
            fields+=f'<label>Motivo da correção<input required name=note maxlength=600 value="{e(draft.get("note",""))}"></label>'
            return head+'<h1>Corrigir cadastro</h1><p>Etapa, responsável e compromissos serão mantidos.</p>'+form('edit',fields,'Salvar correção',current['id'])+f'<a href="/lead?id={current["id"]}">Cancelar</a>'
        return head+'<h1>Novo cliente</h1><p>O horário de entrada será o da simulação.</p>'+form('create',fields,'Cadastrar')
    if route == '/lead':
        l = visible(s,actor,p['id'])
        check(not l['review'])
        ident = l['id']
        head += f'<h1>Ficha do cliente</h1><p>Cadastro #{ident} · Responsável exclusivo <b>{l["owner"]}</b></p>'
        if l['appointment']:
            head += '<p>Reunião · '+display(l['appointment'])+'</p>'
        head+=card(l)+'<section class=channels>'
        for field,title in [('phone','Telefone'),('mail','E-mail')]:
            if l[field]:
                masked='•••• '+l[field][-4:] if field=='phone' else l[field][0]+'•••@•••'
                head+=f'<div>{title} · <b>{e(masked)}</b></div>'
        if 'control' in s:
            head+=form('reveal','','Ver contatos',ident)
            if admin:
                head+=f'<a href="/privacy?id={ident}">Dados e privacidade</a>'
            head+='<details><summary>Cliente pediu para parar o contato</summary><p>Bloqueia atendimento e cancela compromissos comerciais.</p>'+form('block',gov.CONFIRM+gov.REAUTH,'Confirmar bloqueio',ident)+'</details>'
        head+='<small>Origem · '+e(l['origin'] or 'Não informada')+'</small></section>'
        suggestion_text=next_step(s,l)
        if suggestion_text:
            head+=f'<section class=guidance><h2>Próximo passo</h2><p>{e(suggestion_text)}</p><a href="/">Voltar à fila →</a></section>'
        changes=[(t,a,m[len(PRIORITY_PREFIX):]) for t,a,m,i in s['audit']
                 if i==ident and m.startswith(PRIORITY_PREFIX)]
        if changes:
            head+=f'<details><summary>Por que a prioridade mudou? ({len(changes)})</summary><small>Urgente 1 vem antes de Urgente 2. As faixas não indicam a posição exata na fila.</small>'+history(changes)+'</details>'
        if conflicts(s,l['owner']).intersection((l['appointment'],l.get('follow'))):
            head+=f'<p class=fieldError>Conflito de horário · <a href="/agenda?seller={l["owner"]}">Conferir agenda de {l["owner"]} →</a></p>'
        if not l.get('pending'):
            head+=f'<p><a href="/edit?id={ident}">Corrigir cadastro →</a></p>'
        else:
            head+='<p>Correção disponível após a gestão revisar as fontes.</p>'
        if not l['phone'] and not invalid_channel(s,l):
            head += '<p>Use o e-mail. Não há telefone válido com DDD.</p>'
        if invalid_channel(s,l):
            head+='<p class=fieldError>Canal inválido. Confira os dados antes de tentar novamente.</p>'
        head += '<small>Entrada '+shown(l,'start')+' · Última interação '+shown(l,'last')+'</small>'
        if l['stage'] not in CLOSED:
            done = ''
            if l.get('follow'):
                head += '<section><b>Retorno · '+display(l['follow'])+'</b><p>'+e(l['reason'])+'</p></section>'
                done = '<label><input type=checkbox name=done value=yes> Retorno realizado</label>'
                if l['follow']>s['now']:
                    done+='<label><input type=checkbox name=early value=yes> Confirmo que antecipei o retorno de '+display(l['follow'])+'</label>'
            if l['appointment']>s['now']:
                done+='<fieldset><legend>Se o canal for reunião · '+display(l['appointment'])+'</legend><label><input type=radio name=meeting value=keep checked> Manter o compromisso futuro</label><label><input type=radio name=meeting value=finish> Já realizei essa reunião antes do horário</label></fieldset>'
            head += '<h2>Registrar interação</h2>'+form('contact',select('channel',CHANNELS if l['phone'] else [c for c in CHANNELS if c!='Ligação'],title='Canal')+select('outcome',OUTCOMES,title='Resultado')+'<small>Tentativas preservam o prazo e a agenda. Só conclua ou combine retorno com contato efetivo.</small>'+
                '<label>O que aconteceu?<textarea required maxlength=600 name=note rows=3></textarea></label>'+done+
                '<fieldset><legend>Próximo retorno · opcional</legend><label>Data e hora<input name=follow type=datetime-local></label><label>Motivo<input name=reason maxlength=160></label><small>Um novo horário substitui o retorno anterior. A reunião fica separada.</small></fieldset>', 'Registrar',ident)
        head += '<h2 id=stage>Etapa comercial</h2>'+form('stage',select('stage',[stage for stage in STAGES if stage!=NEW or not l['last']],l['stage'],'Etapa')+select('loss',['']+LOSSES,title='Motivo se perdido')+
            ('<fieldset class=meetingChoice><legend>Reunião de '+display(l['appointment'])+'</legend><label><input type=radio name=cancel value=keep checked> Manter na agenda ao mudar de etapa</label><label><input type=radio name=cancel value=yes> Cancelar ao trocar de etapa ou confirmar o novo horário</label></fieldset>' if l['appointment'] else '')+
            '<label><input type=checkbox name=confirm value=yes> Confirmo o encerramento e o cancelamento dos compromissos pendentes</label>'+
            f'<label>Data e hora se reunião<input type=datetime-local name=when value="{l["appointment"]}"></label>', 'Atualizar etapa',ident)
        if admin:
            expanded=' open' if isinstance(p.get('_retry'),dict) and p['_retry'].get('op')=='transfer' else ''
            head += '<details'+expanded+'><summary>Transferência</summary>'+form('transfer',select('owner',[x for x in team if x!=l['owner']],title='Destino')+note+'<label><input type=checkbox required name=confirm value=yes> Confirmo a troca de carteira</label>','Transferir',ident)+'</details>'
            head += '<details><summary>Fontes originais</summary>'+''.join('<p>'+e(' · '.join(v['raw']))+'</p>'+''.join('<p>Antes da correção · '+e(' · '.join(raw))+'</p>' for raw in v.get('originals', [])) for v in l['variants'])+'</details>'
        return head+'<h2>Histórico</h2>'+history(l['history'])
    if not admin:
        raise PermissionError
    if route == '/insights':
        return head+insights(s,p,select)
    if route == '/team' and not team:
        return head+'<h1>Configure a equipe</h1><section><p>Cadastre vendedores com os mesmos logins da coluna vendedor da planilha.</p><a href="/users">Adicionar vendedor</a></section>'
    if route == '/team':
        from urllib.parse import urlencode
        active = [l for l in s['leads'] if not l['review'] and l['stage'] not in CLOSED]
        late = sum(overdue(s,l) for l in active)
        needs=sum(bool(l.get('follow') and l['follow']<s['now']) for l in active)
        head += f"""<h1>Gestão comercial</h1>
        <p>Retornos combinados vencidos · <b>{needs}</b> · <a href="/agenda">Abrir agenda da equipe →</a></p><div class=actions><a href="/settings">Ajustar regras comerciais →</a><a href="/manage">Importar planilha →</a></div>
        <div class=overview><a href="/">Clientes ativos<b>{len(active)}</b></a>
        <a href="/?late=1">Atendimentos em atraso<b>{late}</b></a>
        <a href="/manage#review">Revisões pendentes<b>{count}</b></a></div>
        <h2>Carteiras por vendedor</h2><p>Abra uma etapa para ver os clientes. O gestor acompanha todas as carteiras e não recebe clientes.</p><div class=team>"""
        for owner in team:
            portfolio = [l for l in s['leads'] if not l['review'] and l['owner']==owner]
            active = [l for l in portfolio if l['stage'] not in CLOSED]
            late = sum(overdue(s,l) for l in active)
            head += f'<section><h2>{owner}</h2><a href="/?seller={owner}">{len(active)} ativos · {late} em atraso →</a>'
            urgent=sum(priority(s,l)[0][0]<2 for l in active)
            cap=policy(s)['capacity']
            if urgent>=cap:
                head+=f'<p class=fieldError><a href="/?seller={owner}">Avaliar apoio · {urgent} urgentes</a><br>Alerta a partir de {cap}.</p>'
            overlap=conflicts(s,owner)
            if overlap:
                head+=f'<p class=fieldError><a href="/agenda?seller={owner}">Conflito de horário · {len(overlap)} na agenda →</a></p>'
            for stage in STAGES:
                total = sum(l['stage']==stage for l in portfolio)
                query = urlencode(dict(seller=owner,stage=stage))
                head += f'<a class=slot href="/all?{e(query)}"><div>{stage}<progress aria-label="{stage}" value={total} max={max(1,len(portfolio))}></progress></div><b>{total}</b></a>'
            head += '</section>'
        return head+f'</div><a href="/manage">Conferir {count} pendências de importação →</a>'
    if route == '/manage':
        report = s['report']
        totals = Counter(status for _,status,_ in report)
        head += '<h1>Importar e revisar</h1>'+overview
        if p.get('saved'):
            head += '<p role=status>Alteração salva. Confira os totais atualizados.</p>'
        if report:
            head += f'<div class=batch><strong>Último arquivo · {len(report)} linhas analisadas</strong><div class=fileTotals>'
            for status, title, tone in [('Aceito','Sem alterações','safe'),('Corrigido','Com ajustes ou avisos','adjusted'),('Rejeitado','Rejeitadas','danger'),('Repetido','Já importadas','')]:
                head += f'<div class="{tone}" aria-label="{status} {totals[status]}"><b>{totals[status]}</b>{title}</div>'
            head += '</div>'
            changes = Counter()
            for _, status, reason in report:
                if status != 'Corrigido':
                    continue
                for part in reason.split(' · '):
                    if part.endswith(' normalizado'):
                        changes[part.split()[0].replace('data_entrada','entrada').replace('ultima_interacao','última interação').replace('email','e-mail')] += 1
                    elif part.startswith('novo com interação'):
                        changes['etapa após interação'] += 1
            if changes:
                head += '<p class=done><b>Ajustes automáticos</b> · '+ ' · '.join(f'{e(k)} ({v})' for k,v in changes.items())+'</p>'
            protected = sum(status == 'Rejeitado' and 'privacidade' in reason for _,status,reason in report)
            unsafe = sum(status == 'Rejeitado' and 'byte nulo' in reason for _,status,reason in report)
            if protected:
                head += f'<p class=fieldError>Bloqueios de privacidade · {protected}. Contato proibido. Linhas fora da central.</p>'
            if unsafe:
                head += f'<p class=fieldError>Linhas descartadas · {unsafe}. Remova bytes nulos e limite cada campo a 254 caracteres no arquivo.</p>'
            head += '<small>Uma linha pode ter vários ajustes e ainda precisar de atenção. O resumo do arquivo permanece após as correções.</small></div>'
        head += '<div class=importTools>'
        head += form('import','<label>CSV UTF-8 ou Windows-1252 · Excel XLSX<input type=file required name=csv accept=".csv,.xlsx"></label>','Importar')
        head+='<details><summary>Formato do arquivo</summary><p>Na demonstração, use somente dados fictícios. Até 1.000 linhas e 480 KB. Excel com uma aba, sem fórmulas. Use estas colunas na ordem indicada.</p><code>'+HEADER+'</code></details>'
        head+='<details><summary>Exportar carteira</summary><p>Inclui dados de contato de todas as carteiras, inclusive encerrados. Exclui pendências e histórico. Guarde o arquivo em local privado. Use o backup para restaurar a base.</p>'+form('export',select('format',['xlsx','csv'],title='Formato')+gov.REAUTH,'Baixar carteira')+'</details>'
        head += '<details><summary>Resultado por linha</summary>'+''.join(f'<p>{n} · {res} · {e(reason)}</p>' for n,res,reason in s['report'])+'</details>'
        head += '</div><h2 id=repairs>Central de correções</h2>'
        if p.get('repaired'):
            fixed = next((l for l in s['leads'] if str(l['id']) == p['repaired']), None)
            if fixed:
                link = '<a href="/manage#decisions">Conferir fontes e responsável</a>' if fixed['review'] or fixed.get('pending') else f'<a href="/lead?id={fixed["id"]}">Abrir cadastro</a>'
                head += f'<section role=status>Correção salva · {e(fixed["name"])} · {link}</section>'
        retry = p.get('_retry')
        target = retry.get('id') if isinstance(retry,dict) and retry.get('op') == 'repair' else p.get('fix')
        labels = ['ID de origem','Nome','Telefone com DDD','E-mail','Origem','Entrada','Vendedor','Etapa','Última interação']
        if target and not isinstance(retry,dict) and p.get('revision') != str(s['rev']):
            head += '<p role=alert>A lista mudou. Escolha a linha novamente.</p>'
            target = None
        for index, row in queue:
            reason = repair_reason(s,row)
            marks, tip = {
                'Data inválida': ([5], 'Confira o dia e o mês. Use uma data existente.'),
                'Entrada futura': ([5], 'Confirme a data de entrada. O relógio está em '+now.strftime('%d/%m/%Y às %H:%M')+'.'),
                'Falta ID ou nome': ([i for i in (0,1) if i>=len(row) or not row[i].strip()], 'Complete a identificação com os dados da fonte.'),
                'Etapa desconhecida': ([7], 'Escolha uma etapa comercial reconhecida.'),
                'Sem canal válido': ([2,3], 'Informe telefone com DDD ou e-mail válido. Remova o canal incorreto.')
            }.get(reason, ([], 'Compare com a linha original antes de salvar.'))
            head += f'<section class=fixCard id="fix{index}"><div><small>CADASTRO BLOQUEADO</small><br><strong>{e((row[1] if len(row)>1 else "") or "Nome ausente")}</strong> · {e(reason)}<p>{e(tip)}</p></div>'
            if str(index) != target:
                head += f'<a href="/manage?fix={index}&amp;revision={s["rev"]}#fix{index}">Corrigir agora →</a></section>'
                continue
            fields = '<div class=repairGrid>'
            for i, label in enumerate(labels):
                value = row[i] if i < len(row) else ''
                if i in marks:
                    label = '<span class=badField>'+label+' · conferir</span>'
                if i in (6,7):
                    options = team if i == 6 else list(STAGES)
                    current = next((x for x in options if key(x)==key(value)), '')
                    fields += select(f'field{i}', ['']+options, current, label)
                else:
                    required = 'required' if i in (0,1,5) else ''
                    fields += f'<label>{label}<input name=field{i} maxlength=254 {required} value="{e(value)}"></label>'
            fields += '</div><p>Confira a identidade e informe um canal válido. Use DD/MM/AAAA com hora opcional (HH:MM). Sem hora, o cálculo usa o início do dia. Deixe a última interação vazia se for desconhecida.</p>'
            head += '<details><summary>Ver linha original</summary><p>'+e(' · '.join(row))+'</p></details>'
            head += form('repair',fields+note,'Salvar e ir para o próximo' if count>1 else 'Salvar correção',index)+'<a href="/manage#review">Resolver depois</a></section>'
        head += '<h2 id=decisions>Decisões de carteira</h2>'
        if count == len(queue):
            head += '<p>Nenhuma decisão de carteira pendente.</p>'
        if decisions:
            head += '<div class=jumpLinks>'+''.join(f'<a href="/manage#decision{l["id"]}">{e(l["name"])} · '+('Comparar registros' if len(l['variants'])>1 else 'Definir responsável')+' →</a>' for l in decisions)+'</div>'
        for l in decisions:
            v = suggestion(l)
            action = 'Comparar registros' if len(l['variants'])>1 else 'Definir responsável'
            head += f'<section class=decisionCard id="decision{l["id"]}"><small>{action}</small><h3>{e(l["name"])}</h3>Responsável anterior ou inicial · {l["owner"] or "—"}'
            if l.get('pending'):
                differences=commercial_differences([l,*l['variants']])
                if differences:
                    head+='<p class=fieldError>Conferir '+', '.join(differences)+'. A planilha não altera prazos ou etapa automaticamente.</p>'
                head += '<p>Atendimento preservado. Selecione uma fonte e marque o que deseja aplicar. Os campos desmarcados permanecem como estão. Para ajustes manuais ou transferência, abra a <a href="/lead?id='+str(l['id'])+'">ficha atual</a>.</p>'
            if v['owner']:
                head += f'<p>Sugestão · {v["owner"]} pela interação mais recente ou, em empate, entrada mais recente entre vendedores conhecidos. Confirme com a equipe.</p>'
            if not l.get('pending'):
                differences = commercial_differences(l['variants'])
                if differences:
                    head += '<p class=fieldError>Divergência comercial em '+', '.join(differences)+'. Confira os registros abaixo.</p>'
                    head += '<p>Será mantida a entrada mais antiga e a última interação válida mais recente. Com interação, Novo passa para Em contato.</p>'
                head += '<p>Selecione a fonte dos dados de contato e da etapa inicial. Confirme o responsável e justifique a decisão.</p>'
            radios = '<label class=source><input type=radio required name=source value="-1"> Manter o cadastro atual · '+e(l['stage'])+' · '+shown(l,'last')+'</label>' if l.get('pending') else ''
            if l.get('pending'):
                radios+='<label><input type=checkbox name=contacts value=yes> Atualizar nome, telefone, e-mail e origem da fonte escolhida</label>'
            if l.get('pending') and not l['edited'] and l['stage'] not in CLOSED and not (l['appointment'] or l.get('follow')):
                radios+='<label><input type=checkbox name=commercial value=yes> Aplicar a etapa ativa e a última interação válida da fonte escolhida. A entrada mais antiga será preservada. Para manter o cadastro atual, deixe as opções desmarcadas.</label>'
            for i,x in enumerate(l['variants']):
                cols = ['ID','Nome','Telefone','E-mail','Origem','Entrada','Vendedor','Etapa','Última interação']
                raw = ''.join(f'<span><small>{k}</small>{e(value or "—")}</span>' for k,value in zip(cols,x['raw']))
                radios += f'<label class=source><input type=radio required name=source value={i}> Usar fonte {i+1}<span class=sourcegrid>{raw}</span></label>'
            head += form('resolve','<div class=sourceCompare>'+radios+'</div>'+select('owner',[l['owner']] if l.get('pending') else ['']+team,title='Responsável')+note,'Confirmar',l['id'])+'</section>'
        incomplete = [l for l in s['leads'] if not (l['review'] or l.get('pending')) and (not l['phone'] or not l['mail'] or (l['stage']==MEET and not l['appointment']))]
        if incomplete:
            head += f'<h2 id=optional>Dados a completar · {len(incomplete)}</h2><div class=optionalList>'
            for l in incomplete:
                missing = [label for field,label in [('phone','telefone com DDD'),('mail','e-mail')] if not l[field]]
                if l['stage']==MEET and not l['appointment']:
                    missing.append('horário da reunião')
                head += f'<div><span><b>{e(l["name"])}</b> · {", ".join(missing)}</span>'
                if 'horário da reunião' in missing:
                    head += f'<a href="/lead?id={l["id"]}#stage">Marcar horário →</a>'
                if not l['phone'] or not l['mail']:
                    head += f'<a href="/edit?id={l["id"]}">Completar contato →</a>'
                head += '</div>'
            head += '</div>'
        return head
    if route == '/settings':
        head += '<h1>Regras comerciais</h1><p>Valem para toda a equipe. Escolha a contagem de tempo na seção 3.</p>'
        values = s
        if isinstance(p.get('preview'),dict):
            values=p['preview']
            active=[l for l in s['leads'] if not l['review'] and l['stage'] not in CLOSED]
            def counts(state):
                rows=[priority(state,l) for l in active]
                return sum(r[0][0]<2 for r in rows),sum(overdue(state,l) for l in active)
            old,new=counts(s),counts(values)
            def severe(state):
                return sum(critical(state,l,priority(state,l)[0][1]) for l in active)
            head += f'<section role=status><b>Simulação · nada salvo</b><p>Urgentes de {old[0]} para {new[0]} · Atrasados de {old[1]} para {new[1]} · Críticos de {severe(s)} para {severe(values)}</p><a href="/settings">Descartar simulação</a></section>'
            for seller in team:
                affected=[]
                for lead in active:
                    if lead['owner']!=seller:
                        continue
                    before,after=[priority(st,lead) for st in (s,values)]
                    if before!=after or critical(s,lead,before[0][1])!=critical(values,lead,after[0][1]):
                        affected.append(f'<p><b>{e(lead["name"])}</b> · {e(after[1])}<br>{e(before[3])} → {e(after[3])}<br><small>{e(after[2])}</small></p>')
                def load_status(st):
                    n=sum(priority(st,l)[0][0]<2 for l in active if l['owner']==seller)
                    return f'{n} urgentes'+(' · avaliar apoio' if n>=policy(st)['capacity'] else '')
                head+=f'<p>{seller} · {load_status(s)} → {load_status(values)}</p>'
                head+=f'<details><summary>{seller} · {len(affected)} atendimentos afetados</summary>'+''.join(affected)+'</details>'
        head+='<div class=actions><a href="/settings#service" data-jump="service">Atendimento</a><a href="/settings#management" data-jump="management">Gestão</a><a href="/settings#clock" data-jump="clock">Simulação</a></div>'
        fields = '<fieldset id=service><legend>1. Prazos de atendimento</legend>'
        for k,title in [(NEW,'Primeiro contato'),(TALK,'Em contato'),(DEAL,'Em negociação'),(WAIT,'Aguardando retorno')]:
            v=values['limits'][k]
            unit='horas' if v%60==0 else 'minutos'
            fields += f'<div class=duration><label>{title}<input required type=number min=1 max=43200 name="{k}" value="{v//60 if unit=="horas" else v}"></label>'+select('unit_'+k,['minutos','horas'],unit,'Unidade · '+title)+'</div>'
        fields += '</fieldset><fieldset><legend>2. O que entra primeiro na fila?</legend>'
        fields += select('first',['Agenda','Novos'],values['first'],'Prioridade entre urgentes')
        fields += f'<label>Antecedência do alerta em minutos<input required type=number min=1 max=43200 name="Alerta" value="{values["limits"]["Alerta"]}"></label>'
        fields += '<small>Agenda inclui reuniões e retornos combinados. Novos ficam urgentes ao atingir o prazo do primeiro contato. Retornos automáticos vencidos ficam em Atenção e sobem para Urgente no limite crítico. Limite de 30 dias por prazo.</small></fieldset>'
        fields += policy_fields(values,select)
        fields += f'<fieldset id=clock><legend>5. Relógio da simulação</legend><label>São Paulo<input required type=datetime-local name=now value="{values["now"]}"></label><small>O relógio fica parado. Depois de salvar, não pode voltar para antes do histórico.</small></fieldset>'
        fields += '<button class=secondary name=simulate value=yes>Simular impacto</button>'
        return head+form('settings',fields,'Salvar regras')+'<details><summary>Histórico de alterações e auditoria</summary>'+history(s['audit'])+'</details>'
    raise ValueError


BASE = Path(__file__).resolve().parent


def password(raw, salt):
    return hashlib.pbkdf2_hmac('sha256',raw.encode(),salt.encode(),600000).hex()


def setup(path):
    users = {}
    seen = set()
    for user in TEAM+[ADMIN]:
        raw = getpass(user+' · senha com pelo menos 10 caracteres: ')
        check(10 <= len(raw) <= 128 and raw.strip() and raw not in seen, 'Use senhas distintas de 10 a 128 caracteres')
        check(raw==getpass('Confirme: '),'Confirmação diferente')
        seen.add(raw)
        salt = secrets.token_hex()
        users[user] = [salt,password(raw,salt)]
    with os.fdopen(os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600),'w') as f:
        json.dump(users,f)


def seed(s):
    if not s['leads']:
        ingest(s,(BASE/'demo.csv').read_text(encoding='utf8'))
        change(s,'Ana',dict(op='stage',id='1',stage=MEET,when='2027-01-11T08:10',rev=str(s['rev'])))
        for ident,at,reason in [('3','2027-01-11T10:30','Apresentar opções de parcelamento'),
                                 ('4','2027-01-12T14:00','Conferir disponibilidade para a turma')]:
            change(s,'Ana',dict(op='contact',id=ident,channel='Mensagem',note='Combinado novo contato',
                                follow=at,reason=reason,rev=str(s['rev'])))
        return True


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def version_string(self):
        return 'Rota'

    def end_headers(self):
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Cross-Origin-Opener-Policy','same-origin')
        self.send_header('Permissions-Policy','camera=(), microphone=(), geolocation=(), payment=(), usb=()')
        self.send_header('X-Frame-Options','DENY')
        super().end_headers()

    def send_error(self, code, message=None, explain=None):
        self.close_connection = True
        self.send_page('Solicitação inválida.',code)

    def log_message(self,*args):
        pass

    def send_page(self,body,code=200,location='',sid=''):
        nonce=secrets.token_hex(16)
        if 'Demonstração' in self.server.mode and 'id=bell data-now=' in body:
            body=body.replace('</header>','</header><small class=demo>Simulação com dados fictícios e atividades de exemplo. Não envie mensagens ou ligações reais.</small>',1)
        enhancement=f'<script nonce="{nonce}">{SCRIPT}</script>' if 'id=bell data-now=' in body or 'class=copy hidden' in body else ''
        data = ('<!doctype html><html lang=pt-BR><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1"><title>Rota Cursos</title>'+f'<style nonce="{nonce}">'+
                self.server.css+'</style><main>'+body+'</main>'+enhancement+'</html>').encode()
        self.send_response(code)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('Content-Security-Policy',f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        self.send_header('Content-Length',str(len(data)))
        if location:
            self.send_header('Location',location)
        if sid:
            self.send_header('Set-Cookie',self.server.cookie+sid+'; HttpOnly; SameSite=Strict; Path=/'+('; Max-Age=0' if sid=='expired' else ''))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        try:
            with self.server.lock:
                self.handle_app()
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except PermissionError:
            self.send_page('Acesso negado. Verifique o perfil, a senha e a sessão. <a href="/">Voltar</a>',403)
        except (KeyError,ValueError,csv.Error,IndexError,OverflowError,TypeError,RecursionError) as exc:
            msg = str(exc) if type(exc)==ValueError and exc.__traceback__.tb_next and str(exc).startswith(
                ('Confirme','Use a transferência','Dados','Verifique','Informe','Escolha','Agende','Relógio','Confira','Arquivo','Limite','Data inválida')) else 'Não foi possível validar a solicitação. Confira os dados e tente novamente.'
            self.send_page(e(msg)+' <a href="/">Voltar à fila</a>',400)



        except Exception:
            self.send_page('Não foi possível concluir. Reabra a fila e confira o resultado.',500)

    do_POST = do_GET

    def access(self,user,action,ident=''):
        def write(s):
            if action in ('/lead','/edit'):
                visible(s,user,ident)
            gov.log(s['control'],user,action,ident)
            return 'access'
        return transaction(self.server.path,write)

    def verify_password(self,user,value):
        server=self.server
        now=time.monotonic()
        server.fails=[x for x in server.fails if x>now-60]
        if len(server.fails)>=8:
            raise PermissionError
        salt,digest=server.users.get(user,('',''))
        if not 1<=len(value)<=128 or not secrets.compare_digest(password(value,salt),digest):
            server.fails.append(now)
            raise PermissionError

    def govern(self,user,p):
        server=self.server
        op=p['op']
        if user!=ADMIN and op not in gov.PUBLIC:
            raise PermissionError
        if op not in ('protect','finish','incident','reveal'):
            self.verify_password(user,p.get('reauth',''))
        if op in ('activate','disable_factor') and not gov.valid_factor(dict(factor=server.accounts[user].get('pending_factor' if op=='activate' else 'factor',''),last_slot=server.accounts[user].get('last_slot',-1)),p.get('otp','')):
            server.fails.append(time.monotonic())
            raise PermissionError
        result={}
        s=transaction(server.path,lambda state:gov.apply(state,user,p,password,result))
        sync(server,s)
        target=result.get('revoke')
        if target:
            server.sessions={k:v for k,v in server.sessions.items() if v[0]!=target}
        if target==user:
            return self.send_page('',303,'/','expired')
        if 'seed' in result:
            return self.send_page('<section><h1>Configurar autenticador</h1><p>Guarde esta chave em local seguro. Cadastre-a como TOTP no aplicativo autenticador e confirme o código no perfil.</p><code>'+e(result['seed'])+'</code><p><a href="/profile">Confirmar no perfil</a></p></section>')
        if 'code' in result:
            return self.send_page('<section><h1>Senha temporária</h1><p>Entregue por canal seguro. Validade de 24 horas. A troca é obrigatória.</p><code>'+e(result['code'])+'</code><p><a href="/users">Voltar aos usuários</a></p></section>')
        if 'reveal' in result:
            values=''.join('<p><b>'+e(value)+'</b> <button class=copy hidden>Copiar</button></p>' for value in result['reveal'] if value)
            return self.send_page('<section><h1>Contato autorizado</h1>'+values+'<a href="/lead?id='+str(int(p['id']))+'">Ocultar e voltar à ficha</a></section>')
        if 'personal' in result:
            data=result['personal']
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Content-Disposition','attachment; filename="titular.json"')
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            return self.wfile.write(data)
        dest='/privacy' if user==ADMIN else '/'
        if op=='profile':
            dest='/profile'
        if op in ('account','offboard','revoke'):
            dest='/users'
        if op in ('incident','resolve_incident'):
            dest='/security'
        return self.send_page('',303,dest+'?saved=1')

    def handle_app(self):
        server = self.server
        check(len(self.path)<=4096 and not self.headers.get('Transfer-Encoding'))
        host = '127.0.0.1:'+str(server.server_port)
        if self.headers.get_all('Host',[]) != [host]:
            raise PermissionError
        if self.command=='POST' and self.headers.get_all('Origin',[])!=['http://'+host]:
            raise PermissionError
        now = time.monotonic()
        server.sessions = {k:v for k,v in server.sessions.items() if min(v[2],v[3])>now}
        sid = next((x.strip()[len(server.cookie):] for x in self.headers.get('Cookie','').split(';') if x.strip().startswith(server.cookie)), '')
        user,token,expiry,_ = server.sessions.get(sid,('','',0,0))
        if user and server.accounts[user].get('expires',float('inf'))<time.time():
            server.sessions.pop(sid,None)
            user=''
        if user and (self.command=='GET' or self.headers.get('Origin')=='http://'+host):
            server.sessions[sid]=(user,token,expiry,now+1800)
        url = urlsplit(self.path)
        if self.command == 'GET':
            if server.setup_code:
                return self.send_page(gov.bootstrap())
            if not user:
                otp='<label>Código, se ativado<input name=otp inputmode=numeric maxlength=6 autocomplete=one-time-code></label>' if any(a.get('factor') for a in server.accounts.values()) else ''
                return self.send_page('<section class=login><strong><i>R</i> rota<span>cursos</span></strong><h1>Entre na sua carteira</h1><p>'+server.mode+'</p><form method=post action="/login">'+select('user',list(server.users),title='Perfil')+
                    '<label>Senha<input type=password name=pwd maxlength=128 required></label>'+otp+'<button>Entrar</button></form></section>')
            params=dict(parse_qsl(url.query,max_num_fields=20))
            if server.accounts[user]['temporary']:
                params={}
                url=urlsplit('/profile')
            if url.path in ('/lead','/edit','/privacy','/manage','/security','/users'):
                if user!=ADMIN and url.path not in ('/lead','/edit'):
                    raise PermissionError
                state=self.access(user,url.path,str(int(params.get('id') or '0')))
            else:
                state=transaction(server.path,lambda s:False)
            return self.send_page(screen(state,user,token,url.path,params))
        check(len(self.headers.get_all('Content-Length',[]))==1)
        length = int(self.headers.get('Content-Length','0'))
        if length>500000 and user==ADMIN and self.headers.get('Content-Type','').startswith('multipart/form-data') and self.headers.get('Origin')=='http://'+host:
            self.close_connection=True
            state=transaction(server.path,lambda _:False)
            return self.send_page(screen(state,user,token,'/manage',{'_retry':{'op':'import'},'_message':'Arquivo grande demais. Divida a planilha em lotes de até 480 KB e 1.000 linhas.'}),413)
        check(0 < length <= 500000)
        raw = self.rfile.read(length)
        check(len(raw)==length)
        kind = self.headers.get('Content-Type','')
        if kind.startswith('multipart/form-data'):
            if user!=ADMIN:
                raise PermissionError
            check(len(kind)<256)
            msg = BytesParser(policy=default).parsebytes(b'Content-Type: '+kind.encode()+b'\r\n\r\n'+raw)
            check(msg.is_multipart() and not msg.defects)
            p = {}
            for part in msg.iter_parts():
                name = part.get_param('name',header='content-disposition')
                check(name in ('csv','op','csrf','id','rev') and name not in p and not part.is_multipart())
                payload = part.get_payload(decode=True)
                if name=='csv':
                    p[name]=(part.get_filename() or '',payload)
                else:
                    p[name]=payload.decode('utf-8-sig')
        else:
            check(kind.split(';')[0]=='application/x-www-form-urlencoded' and length<=12000)
            pairs = parse_qsl(raw.decode(),keep_blank_values=True,max_num_fields=50,strict_parsing=True,errors='strict')
            p = dict(pairs)
            check(len(p)==len(pairs))
        if server.setup_code:
            if url.path!='/setup' or not secrets.compare_digest(server.setup_code.encode(),p.get('code','').encode()):
                raise PermissionError
            def setup_company(s):
                check('control' not in s)
                c=gov.initialize({ADMIN:gov.credential(p,password)},gov.clean(p,'company'))
                c['accounts'][ADMIN].update(gov.identity(c,p,ADMIN))
                c['private']=True
                s['control']=c
                gov.log(c,ADMIN,'setup')
                return True
            sync(server,transaction(server.path,setup_company))
            server.setup_code=''
            return self.send_page('',303,'/')
        if url.path == '/login':
            server.fails = [x for x in server.fails if x>now-60]
            if len(server.fails)>=8:
                return self.send_page('Aguarde um minuto.',429)
            check(1 <= len(p['pwd']) <= 128)
            salt,digest = server.users.get(p['user'],('',''))
            if not secrets.compare_digest(password(p['pwd'],salt),digest):
                server.fails.append(now)
                raise PermissionError
            if server.accounts[p['user']].get('expires',float('inf'))<time.time():
                raise PermissionError
            account=server.accounts[p['user']]
            if not gov.valid_factor(account,p.get('otp','')):
                server.fails.append(now)
                raise PermissionError
            if account.get('factor'):
                def consume(s):
                    a=s['control']['accounts'][p['user']]
                    if not gov.valid_factor(a,p.get('otp','')):
                        raise PermissionError
                    a['last_slot']=int(time.time())//30
                    gov.log(s['control'],p['user'],'login')
                    return 'access'
                sync(server,transaction(server.path,consume))
            else:
                self.access(p['user'],'login')
            server.sessions.pop(sid,None)
            sid = secrets.token_hex()
            server.sessions[sid] = (p['user'],secrets.token_hex(),now+14400,now+1800)
            return self.send_page('',303,'/team' if p['user']==ADMIN else '/',sid)
        if not user or not secrets.compare_digest(p.get('csrf','').encode(),token.encode()):
            raise PermissionError
        if server.accounts[user]['temporary'] and p['op'] not in ('password','logout'):
            raise PermissionError
        if p['op'] in gov.ACTIONS:
            try:
                return self.govern(user,p)
            except ValueError as exc:
                message=str(exc)
                if not message.startswith(('Confira','Escolha','Confirme','Dados','Informe','Use a')):
                    message='Confira os dados enviados.'
                dest='/profile'
                if user==ADMIN and p['op'] in ('account','enroll','offboard','reset','enable','revoke'):
                    dest='/users'
                elif user==ADMIN and p['op'] in ('request','erase','protect','finish','retention','block','personal'):
                    dest='/privacy'
                return self.send_page('<section role=alert><h1>Revise a solicitação</h1><p>'+e(message)+'</p><a href="'+dest+'">Voltar</a></section>',400)
        if p['op']=='export':
            if user!=ADMIN:
                raise PermissionError
            self.verify_password(user,p.get('reauth',''))
            fmt=p['format']
            check(fmt in ('csv','xlsx'))
            def prepare(state):
                data=planilha.export(state,fmt)
                state['audit'].append([state['now'],user,'Exportação gerada · '+fmt.upper(),'—'])
                result.append(data)
                return True
            result=[]
            transaction(server.path,prepare)
            self.send_response(200)
            self.send_header('Content-Type','text/csv; charset=utf-8' if fmt=='csv' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            self.send_header('Content-Disposition','attachment; filename="carteira.'+fmt+'"')
            self.send_header('Content-Length',str(len(result[0])))
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Cache-Control','no-store')
            self.end_headers()
            return self.wfile.write(result[0])
        if p['op']=='search':
            check(url.path in ('/','/all','/agenda'))
            state=transaction(server.path,lambda _:False)
            params={k:p[k] for k in ('q','seller','stage','late','page') if k in p}
            return self.send_page(screen(state,user,token,url.path,params))
        if p['op']=='logout':
            self.access(user,'logout')
            del server.sessions[sid]
            return self.send_page('',303,'/','expired')
        if p['op'] not in ('create','edit','stage','contact','import','repair','resolve','transfer','settings'):
            raise PermissionError
        submitted=p.copy()
        ident=int(p.get('id') or 0)
        try:
            if p['op']=='import':
                if user!=ADMIN:
                    raise PermissionError
                check(isinstance(p.get('csv'),tuple),'Confira o arquivo selecionado.')
                p['csv']=planilha.decode_file(*p['csv'])
                submitted.pop('csv',None)
            if p['op']=='settings':
                if user!=ADMIN:
                    raise PermissionError
                for key in DEFAULT:
                    unit=p.get('unit_'+key,'minutos')
                    check(unit in ('minutos','horas') and p[key].isdigit() and len(p[key])<=5)
                    value=int(p[key])*(60 if unit=='horas' else 1)
                    check(1<=value<=43200,'Informe prazos de 1 minuto a 30 dias.')
                    p[key]=str(value)
                if p.get('simulate')=='yes':
                    from copy import deepcopy
                    state=transaction(server.path,lambda _:False)
                    proposed=deepcopy(state)
                    change(proposed,user,p)
                    return self.send_page(screen(state,user,token,'/settings',{'preview':proposed}))
            state=transaction(server.path,lambda s: change(s,user,p))
        except (csv.Error,ValueError) as exc:
            state=transaction(server.path,lambda _:False)
            if str(exc).startswith('Dados atualizados em outra tela') and p['op']!='import':
                warning='Dados atualizados em outra tela. Confira o rascunho e a ficha atual antes de salvar novamente.'
                if p['op']=='repair':
                    return self.send_page(screen(state,user,token,'/manage',{'fix':'expired'}),400)
                if p['op'] in ('edit','contact','stage','transfer'):
                    lead=visible(state,user,str(ident))
                    if lead['review'] or (p['op']=='transfer' and user!=ADMIN):
                        raise PermissionError
                    if p['op']=='contact' and lead['stage'] in CLOSED:
                        return self.send_page('<main><h1>Ficha encerrada</h1>Copie seu rascunho antes de sair.<textarea readonly>'+e(p.get('note',''))+'</textarea><a href="/all">Carteira</a></main>',400)
                if p['op'] in ('create','edit'):
                    return self.send_page(screen(state,user,token,'/edit' if p['op']=='edit' else '/new',{'id':str(ident),'_draft':p,'_issue':('name',warning)}),400)
                if p['op'] in ('contact','stage','transfer'):
                    for key in ('done','early','meeting','confirm','cancel'):
                        submitted.pop(key,None)
                    return self.send_page(screen(state,user,token,'/lead',{'id':str(ident),'_retry':submitted,'_message':warning}),400)
                raise
            if p['op'] not in ('create','edit'):
                route={'settings':'/settings','import':'/manage','repair':'/manage','resolve':'/manage',
                       'contact':'/lead','transfer':'/lead','stage':'/lead'}.get(p['op'])
                if not route:
                    raise
                msg='Confira a versão atual da carteira e selecione a planilha novamente.' if str(exc).startswith('Dados atualizados') else str(exc)
                if not msg.startswith(('Confirme','Use a transferência','Verifique','Informe','Escolha','Agende','Relógio','Confira','Arquivo','Limite','Data inválida')):
                    msg={'settings':'Confira os prazos e horários. Nenhuma regra foi alterada.',
                         'contact':'Escolha o canal e descreva o que aconteceu.',
                         'import':'Selecione novamente um CSV ou XLSX com o cabeçalho esperado.'}.get(p['op'],'Confira os dados antes de salvar.')
                page=screen(state,user,token,route,{'id':str(ident),'_retry':submitted,'_message':msg})
                return self.send_page(page,400)
            issues={
                'Sem canal válido':('phone','Informe um telefone com DDD ou um e-mail válido para continuar.'),
                'Confira nome e responsável':('name','Confira o nome, o responsável e o tamanho dos campos.'),
                'Confira telefone com DDD e e-mail':('phone','Confira o telefone com DDD e o e-mail. Você pode apagar o contato inválido e deixar apenas o válido.'),
                'Confira os canais com a gestão. Possível cadastro existente.':('phone','Este contato pode já estar cadastrado. Confira os dados ou procure a gestão.')}
            if str(exc).startswith(('Confira as fontes','Confira os campos','Informe o motivo')):
                issues[str(exc)]=('name',str(exc))
            if str(exc) not in issues:
                raise
            return self.send_page(screen(state,user,token,'/edit' if p['op']=='edit' else '/new',{'id':str(ident),'_draft':p,'_issue':issues[str(exc)]}),400)
        if p['op']=='create':
            ident=state['leads'][-1]['id']
        if p['op']=='repair':
            remaining = repair_queue(state)
            destination = '/manage?repaired='+str(p['result'])
            if remaining:
                next_id = remaining[0][0]
                destination += f'&fix={next_id}&revision={state["rev"]}#repairs'
            else:
                waiting = any((l['review'] or l.get('pending')) and not restricted(state,l['id']) for l in state['leads'])
                destination += '#repairs' if waiting else '#review'
            return self.send_page('',303,destination)
        if p['op']=='resolve':
            return self.send_page('',303,'/manage?saved=1#review')
        dest = {'settings':'/settings','import':'/manage','repair':'/manage','resolve':'/manage'}.get(p['op'],'/lead')
        self.send_page('',303,dest+'?saved=1&id='+str(ident))


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = False


def sync(server,s):
    server.accounts=s.get('control',{}).get('accounts',{})
    server.users={u:a['auth'] for u,a in server.accounts.items() if a['active']}


def serve(path, users, mode, port=8765):
    server = LocalServer(('127.0.0.1',port),Handler)
    server.lock = RLock()
    server.path,server.users,server.mode = path,users,mode
    def init_control(s):
        if 'control' not in s and users:
            s['control']=gov.initialize(users,'Rota Cursos')
            return 'access'
    sync(server,transaction(path,init_control))
    server.setup_code='' if server.users else secrets.token_urlsafe(16)
    if server.setup_code:
        print('Código exclusivo para criar o gestor:',server.setup_code,flush=True)
    server.cookie = f'rota_{server.server_port}='
    server.sessions,server.fails = {},[]
    server.css = (BASE/'style.css').read_text(encoding='utf8')
    return server


def launch(path, users, mode, auto_open=False, port=8765):
    try:
        server = serve(path, users, mode, port)
    except OSError:
        if port != 8787:
            raise
        server = serve(path, users, mode, 0)
    with server as app:
        url = f'http://127.0.0.1:{app.server_port}/'
        print('CRM pronto. Abra', url, flush=True)
        print('Mantenha esta janela aberta durante o uso. Ctrl+C encerra o site.', flush=True)
        if auto_open:
            import webbrowser
            from threading import Thread
            def open_demo():
                try:
                    if webbrowser.open(url):
                        return
                except (OSError, webbrowser.Error):
                    pass
                print('Abra manualmente o endereço acima no navegador.', flush=True)
            Thread(target=open_demo,daemon=True).start()
        app.serve_forever()


def demo_session():
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=BASE, prefix='demo-') as folder:
        path = Path(folder)/'demo.db'
        transaction(path, seed)
        users = {}
        print('DEMONSTRAÇÃO | Somente dados fictícios. Comece com Ana.')
        print('Senhas temporárias desta sessão. Não as salve no navegador.')
        for user in TEAM+[ADMIN]:
            code = secrets.token_hex(6)
            salt = secrets.token_hex()
            users[user] = [salt,password(code,salt)]
            print(f'  {user:8} {code}')
        launch(path, users, 'Demonstração · use a senha temporária da janela do terminal. Somente dados fictícios. Ao reiniciar, o cenário volta ao início.', '--open' in sys.argv, port=8787)


def private_session():
    from vault import open_private
    from contextlib import closing
    with closing(open_private(BASE)) as vault:
        if '--recover-manager' in sys.argv:
            if input('Digite RECUPERAR para redefinir senha e segundo fator do gestor neste cofre: ')!='RECUPERAR':
                return
            def recover(s):
                check('control' in s)
                account=s['control']['accounts'][ADMIN]
                account['auth']=gov.credential(dict(newpwd=getpass('Nova senha: '),repeat=getpass('Confirme: ')),password)
                for k in ('factor','last_slot','pending_factor'):
                    account.pop(k,None)
                gov.log(s['control'],ADMIN,'Recuperação local por chave do cofre')
                return True
            try:
                transaction(vault,recover)
            except ValueError:
                sys.exit('Confira a senha e o cofre selecionado.')
            print('Gestor recuperado. Reabra o CRM e configure o segundo fator.')
            return
        launch(vault,{},'Base privada · cofre local','--open' in sys.argv)


if __name__=='__main__':
    try:
        if '--demo' in sys.argv:
            demo_session()
        else:
            private_session()
    except KeyboardInterrupt:
        print('Sessão encerrada.')
    except OSError:
        sys.exit('Verifique se outra janela do Rota já está aberta ou se a pasta permite gravação.')
