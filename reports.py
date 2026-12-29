from collections import Counter
from html import escape
from datetime import date
from rota import TEAM, CLOSED, DEAL, WON, LOST, check, priority
from business import DAYS, grade, policy, forgotten, critical


def controls(s,select):
    r=policy(s)
    out='<fieldset><legend>3. Contagem dos prazos automáticos</legend>'
    out+=select('mode',['Corridos','Expediente'],r['mode'],'Minutos')
    for k,title in [('opening','Abertura'),('closing','Fim')]:
        out+=f'<label>{title}<input required type=time name={k} value="{r[k]}"></label>'
    out+='<div class=weekdays>'
    for i,d in enumerate(DAYS):
        out+=f'<label><input type=checkbox name=day{i} value=yes {"checked" if i in r["days"] else ""}>{d}</label>'
    out+='</div><small>Selecione ao menos um dia e uma janela de uma hora ou mais. Reuniões e retornos combinados mantêm o horário marcado.</small></fieldset>'
    out+='<fieldset id=management><legend>4. Alertas e qualidade do primeiro contato</legend>'
    for k,title,cap in [('retry','Intervalo após tentativa sem resposta (min)',43200),('critical','Crítico após atraso de (min)',43200),('forgotten','Sem atividade há (h)',720),
                       ('capacity','Avisar a partir de quantos urgentes por vendedor?',1000),('sample','Amostra mínima',1000),('excellent','Excelente a partir de (%)',100),
                       ('good','Bom a partir de (%)',100),('regular','Regular a partir de (%)',100)]:
        out+=f'<label>{title}<input required type=number min=1 max={cap} name={k} value="{r[k]}"></label>'
    return out+'<small>Abaixo de Regular, a classificação é Ruim. A nota mede a proporção de primeiros contatos no prazo.</small></fieldset>'


def outcomes(events,end):
    latest={}
    reasons={}
    for event in events:
        ident,stamp,owner,kind,*_=event
        if stamp[:10]>end:
            continue
        if kind=='reopened':
            latest.pop(ident,None)
            reasons.pop(ident,None)
        elif kind in CLOSED:
            latest[ident]=event
        elif kind=='loss':
            reasons[ident]=event
    return latest,reasons


def insights(s,p,select):
    from rota import sellers
    team=[n for n,v in s['control']['accounts'].items() if v['role']=='seller'] if 'control' in s else sellers(s)
    seller=p.get('seller','Todos')
    today=s['now'][:10]
    a=p.get('start',today[:8]+'01')
    b=p.get('end',today)
    check(seller in team+['Todos'] and date.fromisoformat(a).isoformat()==a and date.fromisoformat(b).isoformat()==b and a<=b<=today,'Confira o período até a data simulada')
    html='<h1>Indicadores comerciais</h1><form action="/insights">'+select('seller',['Todos']+team,seller,'Carteira')
    for k,title,v in [('start','De',a),('end','Até',b)]:
        html+=f'<label>{title}<input type=date required name={k} value="{v}" max="{today}"></label>'
    html+='<button>Aplicar</button></form><h2>Carteira agora</h2><p>O período se aplica somente aos resultados abaixo.</p>'
    leads={l['id']:l for l in s['leads']}
    def links(ids):
        return ''.join(f'<a class=slot href="/lead?id={i}">{escape(leads[i]["name"])} →</a>' for i in dict.fromkeys(ids) if i in leads)
    def group(title,rows):
        count=str(len(rows))
        if len(set(rows))!=len(rows):
            count+=f' registros em {len(set(rows))} cliente(s)'
        return f'<details><summary>{escape(title)} · {count}</summary>'+links(rows)+'</details>' if rows else '<p>'+escape(title)+' · 0</p>'
    for owner in team:
        if seller not in ('Todos',owner):
            continue
        active=[l for l in leads.values() if not l['review'] and l['owner']==owner and l['stage'] not in CLOSED]
        active.sort(key=lambda l:priority(s,l)[0])
        idle=[l for l in active if forgotten(s,l)]
        html+=f'<section><h3><a href="/?seller={owner}">{owner} · {len(active)} ativos →</a></h3>'
        html+=group('Críticos',[l['id'] for l in active if critical(s,l,priority(s,l)[0][1])])
        html+=group('Sem atividade e sem agendamento',[l['id'] for l in idle])
        html+=group('Destes, em negociação',[l['id'] for l in idle if l['stage']==DEAL])
        html+=group('Retornos vencidos',[l['id'] for l in active if l.get('follow') and l['follow']<s['now']])+'</section>'
    html+='<h2>Resultados do período</h2><p>Atividade por data do registro. Cumprimento por data combinada. Só eventos medidos no CRM. Abra cada grupo para ver as fichas únicas.</p>'
    facts=[f for f in s.get('facts',[]) if a<=f[1][:10]<=b and seller in ('Todos',f[2])]
    assignments={}
    for f in s.get('facts',[]):
        if f[3]=='assigned':
            assignments.setdefault(f[0],[]).append(f)
    def in_period(ident,due,owner):
        for assignment in reversed(assignments.get(ident,[])):
            if assignment[1]>due and assignment[4] in team:
                owner=assignment[4]
        return a<=due[:10]<=b and seller in ('Todos',owner)
    commitments=[f for f in s.get('facts',[]) if f[3] in ('returned','rescheduled','cancelled')
                 and in_period(f[0],f[4],f[2])]
    overdue_ids=[l['id'] for l in leads.values() if not l['review'] and l['stage'] not in CLOSED
                 and l.get('follow') and l['follow']<s['now'] and in_period(l['id'],l['follow'],l['owner'])]
    if not facts and not overdue_ids and not commitments:
        return html+'<section>Sem eventos medidos neste período.</section>'
    def rows(kind):
        return [f for f in facts if f[3]==kind]
    r=policy(s)
    personal={f[0]:f for f in rows('first_owner')}
    first_events=rows('first')
    if seller!='Todos':
        first_events=[personal.get(f[0],f) for f in first_events]
    baseline='Espera do cliente desde a entrada' if seller=='Todos' else 'Tempo do vendedor desde a última atribuição ou entrada'
    html+=f'<section><h3>Primeiro contato efetivo</h3><p>{baseline}. Só entradas com hora conhecida. Meta vigente no registro.</p>'
    if seller!='Todos' and personal:
        html+='<small>Entre os transferidos, '+str(sum(not f[6] for f in rows('first') if f[0] in personal))+' fora do prazo total da empresa. A avaliação individual usa o tempo na carteira.</small>'
    for mode in ['Corridos','Expediente']:
        first=[f for f in first_events if f[4]==mode]
        n=len(first)
        if n:
            ok=sum(f[6] for f in first)
            html+=f'<b>{mode} · média de {sum(f[5] for f in first)/n:.1f} min · {ok}/{n} no prazo ({100*ok/n:.1f}%) · {grade(n,ok,r)}</b>'
            html+=group('Dentro do prazo',[f[0] for f in first if f[6]])+group('Fora do prazo',[f[0] for f in first if not f[6]])
    html+=f'<small>Amostra mínima de {r["sample"]} por modo de contagem.</small>' if rows('first') else 'Sem primeiros contatos mensuráveis.'
    html+='</section><section><h3>Atividade e compromissos</h3>'
    for k,title in [('contact','Conversas efetivas'),('attempt','Tentativas sem contato'),('rescheduled','Retornos substituídos')]:
        html+=group(title,[f[0] for f in rows(k)])
    returned=[f for f in commitments if f[3]=='returned']
    missed=[f[0] for f in commitments if f[3] in ('rescheduled','cancelled') and f[6]==False]
    total=len(returned)+len(missed)+len(overdue_ids)
    if total:
        ok_count=sum(f[6] for f in returned)
        html+=f'<p><b>Promessas cumpridas no prazo · {ok_count}/{total} ({100*ok_count/total:.1f}%)</b></p>'
        html+='<small>Por data combinada. Atrasos continuam no dia do vencimento, com o responsável daquele prazo.</small>'
        html+=group('Vencidos antes de remarcar ou cancelar',missed)+group('Ainda em atraso',overdue_ids)
    for ok,title in [(True,'Retornos concluídos no prazo'),(False,'Retornos concluídos em atraso')]:
        html+=group(title,[f[0] for f in returned if f[6]==ok])
    html+='</section><section><h3>Vendas por origem</h3><p>Uma oportunidade por cliente. Conta o último encerramento válido até o fim do período. Reabertura desfaz o resultado anterior.</p>'
    latest,reasons=outcomes(s.get('facts',[]),b)
    closed=[f for f in latest.values() if f[1][:10]>=a and seller in ('Todos',f[2])]
    losses=[reasons[f[0]] for f in closed if f[3]==LOST and f[0] in reasons]
    for origin in sorted(set(f[4] for f in closed)):
        subset=[f for f in closed if f[4]==origin]
        wins=sum(f[3]==WON for f in subset)
        html+=group(f'{origin or "Sem origem"} · {wins}/{len(subset)} vendas ({100*wins/len(subset):.1f}%)',[f[0] for f in subset])
    if not closed:
        html+='Sem encerramentos.'
    html+='<h3>Motivos de perda</h3>'
    for reason in Counter(f[4] for f in losses):
        html+=group(reason,[f[0] for f in losses if f[4]==reason])
    return html+('</section>' if losses else 'Sem perdas.</section>')
