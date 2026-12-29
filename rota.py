from business import policy, configure, deadline, elapsed, critical, forgotten, record, LOSSES, OUTCOMES, DAYS
import secrets
import hashlib
import csv
import io
import re
import json
import sqlite3
import unicodedata
from datetime import datetime, timedelta

TEAM = ['Ana', 'Bruno', 'Carla']
ADMIN = 'Gestor'
NEW, TALK, WAIT, DEAL, MEET, WON, LOST = STAGES = [
    'Novo', 'Em contato', 'Aguardando retorno', 'Em negociação',
    'Reunião agendada', 'Convertido', 'Perdido']
CLOSED = (WON, LOST)
CLOCK = '2027-01-11T08:00'
HEADER = 'id,nome,telefone,email,origem,data_entrada,vendedor,etapa,ultima_interacao'
DEFAULT = {NEW: 15, TALK: 1440, WAIT: 2880, DEAL: 720, 'Alerta': 30}
CHANNELS = ['Mensagem', 'Ligação', 'Reunião']


def initial():
    return dict(now=CLOCK, limits=DEFAULT.copy(), first='Agenda', leads=[],
                sources=[], rejected=[], audit=[], report=[], rev=0)


def transaction(path, fn):
    from storage import transaction as persist
    return persist(path, fn, initial, TEAM, ADMIN)


def check(test, reason='Dados inválidos'):
    if not test:
        raise ValueError(reason)


def matches_query(l,q):
    q=q.strip()
    digits=re.sub(r'[\s()+.-]', '', q)
    return (not q or (key(q) and key(q) in key(l['name'])) or
            q.casefold() in l['mail'].casefold() or
            (digits.isdecimal() and bool(l['phone']) and
             (digits in l['phone'] or '55'+l['phone']==digits)))


def key(x):
    return unicodedata.normalize('NFKD', x).encode('ascii', 'ignore').decode().lower().strip()


def date(value):
    check(0 < len(value) <= 32, 'Data inválida')
    for fmt in ('%Y-%m-%d %H:%M', '%d/%m/%Y %H:%M', '%d/%m/%y %H:%M',
                '%d/%m/%Y', '%Y-%m-%d', '%Y-%m-%d %H:%M:%S'):
        try:
            parsed = datetime.strptime(value.replace('T', ' ').replace('h', ':'), fmt)
            if 2000 <= parsed.year <= 2099:
                return parsed.isoformat(timespec='minutes')
        except ValueError:
            pass
    raise ValueError('Data inválida')


def display(x):
    return datetime.fromisoformat(x).strftime('%d/%m/%Y %H:%M') if x else '—'


def event(s, lead, actor, note):
    entry = [s['now'], actor, note]
    lead['history'].append(entry)
    s['audit'].append(entry + [lead['id']])


def sellers(s):
    return [name for name,a in s['control']['accounts'].items() if a['active'] and a['role']=='seller'] if 'control' in s else TEAM


def restricted(s,ident):
    return s.get('control',{}).get('records',{}).get(str(ident),{}).get('blocked',False)


def parse(row, now, team=None):
    rid, name, phone, email, origin, entered, owner, stage, last = [v.strip() for v in row]
    check(rid and name, 'Falta ID ou nome')
    issues = []
    digits = re.sub(r'[\s()+.-]', '', phone)
    if len(digits) in (12, 13):
        digits = digits.removeprefix('55')
    if not re.fullmatch(r'[1-9]\d[2-9]\d{7,8}', digits) or len(set(digits)) < 3:
        digits = ''
        issues.append('telefone ausente ou inválido com DDD')
    mail = email.lower()
    local, _, domain = mail.partition('@')
    if (len(mail)>254 or len(local)>64 or not re.fullmatch(r'[\w+-]+(?:\.[\w+-]+)*',local)
            or not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}',domain)):
        mail = ''
        issues.append('email ausente ou inválido')
    check(digits or mail, 'Sem canal válido')
    start = date(entered)
    check(start <= now, 'Entrada futura')
    try:
        recent = date(last) if last else ''
        check(not recent or start <= recent <= now)
    except ValueError:
        recent = ''
        issues.append('interação inválida, anterior à entrada ou futura desconsiderada')
    for label, original, value in [('entrada', entered, start), ('interação', last, recent)]:
        if value and not re.search('[:h]', original):
            issues.append(label + ' sem hora (00h apenas para cálculo)')
    aliases = {key(x): x for x in STAGES}
    aliases.update({'contato': TALK, 'ganho': WON, 'perdeu': LOST, 'reuniao marcada': MEET})
    status = aliases.get(key(stage))
    check(status, 'Etapa desconhecida')
    seller = next((x for x in (TEAM if team is None else team) if key(x) == key(owner)), '')
    if status == NEW and recent:
        status = TALK
        issues.append('novo com interação válida tratado como em contato')
    if not seller:
        issues.append('confirmar vendedor')
    if status == MEET:
        issues.append('reunião sem horário')
    if not origin:
        issues.append('origem ausente')
    for field, before, after in zip(HEADER.split(','), row,
                                    [rid, name, digits, mail, origin, start.replace('T',' '),
                                     seller, status, recent.replace('T',' ')]):
        if before != after and after:
            issues.append(field + ' normalizado')
    return dict(name=name, phone=digits, mail=mail, start=start, last=recent,
                owner=seller, stage=status, origin=origin), issues


def commercial_differences(rows):
    fields = [('stage','etapa'), ('last','última interação'), ('start','entrada')]
    return [title for field,title in fields if len({row[field] for row in rows})>1]


def shared_channel(a,b):
    return any(a[k] and a[k]==b[k] for k in ('phone','mail'))


def reserved_sources(lead):
    yield lead
    if lead['review']:
        yield from lead['variants']
    elif lead.get('pending'):
        count = 0
        for _, _, message in reversed(lead['history']):
            if message.startswith(('Confirmação da fonte #', 'Cadastro atual mantido', 'Correção de ')):
                break
            if message.startswith('Importação #'):
                count += 1
        if count:
            yield from lead['variants'][-count:]


def reserves_channel(lead,data):
    return any(shared_channel(v,data) for v in reserved_sources(lead))


def connected_rows(leads, entries):
    parent = {}
    def root(k):
        parent.setdefault(k,k)
        while parent[k]!=k:
            parent[k]=parent[parent[k]]
            k=parent[k]
        return k

    def channels(data):
        return [(k,data[k]) for k in ('phone','mail') if data[k]]

    def connect(anchor,keys):
        for k in keys:
            parent[root(k)]=root(anchor)

    for lead in leads:
        anchor=('lead',lead['id'])
        for v in reserved_sources(lead):
            connect(anchor,channels(v))
        connect(anchor,[('id',v['raw'][0].strip()) for v in lead['variants']])
    for n,row,data,_ in entries:
        connect(('row',n),channels(data)+[('id',row[0].strip())])
    groups={}
    for lead in leads:
        groups.setdefault(root(('lead',lead['id'])),[]).append(lead)
    return {n:groups.setdefault(root(('row',n)),[]) for n,*_ in entries}


def repair_queue(s):
    from governance import suppressed
    return [(i, row) for i, row in enumerate(s['rejected'], 1) if not suppressed(s, row)]


def repair_reason(s, row):
    if len(row) != 9:
        return 'Confira a posição dos nove campos.'
    try:
        data, _ = parse(row, s['now'], sellers(s))
    except ValueError as error:
        return str(error)
    return 'Confira os canais e a identidade antes de validar novamente.'


def repair(s, actor, p):
    from governance import suppressed
    index = int(p['id'])
    check(1 <= index <= len(s['rejected']), 'Confira a lista atual de pendências.')
    original = s['rejected'][index - 1]
    row = [p.get(f'field{i}', '').strip() for i in range(9)]
    check(not suppressed(s, original) and not suppressed(s, row), 'Confira a restrição de privacidade.')
    check(all(len(x) <= 254 and (not x or x.isprintable()) for x in row), 'Confira o tamanho e formato dos campos.')
    note = p.get('note', '').strip()
    check(0 < len(note) <= 600 and note.isprintable(), 'Informe a justificativa da correção.')
    try:
        data, _ = parse(row, s['now'], sellers(s))
    except ValueError as error:
        raise ValueError('Confira o cadastro. ' + str(error)) from None
    check(not row[2] or data['phone'], 'Informe telefone com DDD ou deixe o campo vazio se houver e-mail válido.')
    check(not row[3] or data['mail'], 'Informe e-mail válido ou deixe o campo vazio se houver telefone válido.')
    check(not row[8] or data['last'], 'Confira a interação. Use uma data entre a entrada e o relógio atual ou deixe em branco.')
    check(data['owner'], 'Escolha um vendedor ativo.')
    stream = io.StringIO()
    csv.writer(stream).writerows([HEADER.split(','), row])
    report = s['report']
    ingest(s, stream.getvalue())
    _, status, reason = s['report'][0]
    check(status != 'Rejeitado', 'Confira a correção. ' + reason)
    s['report'] = report
    pair = next(((lead, source) for lead in s['leads'] for source in lead['variants'] if source['raw'] == row), None)
    check(pair, 'Confira os dados. Esta linha já foi corrigida anteriormente.')
    lead, source = pair
    check(not restricted(s, lead['id']), 'Confira a restrição de privacidade.')
    source.setdefault('originals', []).append(original)
    event(s, lead, actor, 'Correção de importação · ' + note)
    if original in s['rejected']:
        s['rejected'].remove(original)
    p['result'] = lead['id']


def ingest(s, content):
    reader = csv.reader(io.StringIO(content.lstrip('\ufeff'), newline=''),
                        delimiter=';' if ';' in content.split('\n')[0] else ',', strict=True)
    check([key(x) for x in next(reader, [])] == HEADER.split(','), 'Confira o cabeçalho')
    report = []
    entries=[]
    seen=set()
    repaired={tuple(raw) for l in s['leads'] for v in l['variants'] for raw in v.get('originals', [])}
    blocked_lines=set()
    prior = len(s['leads'])
    for n, row in enumerate(reader, 2):
        check(n <= 1001, 'Limite de mil linhas')
        if not row:
            continue
        if any(len(v)>254 or '\x00' in v for v in row):
            report.append([n, 'Rejeitado', 'Campo acima de 254 caracteres ou com byte nulo'])
            continue
        from governance import suppressed
        if suppressed(s,row):
            blocked_lines.add(n)
            if len(row)==9:
                digits=re.sub(r'[\s()+.-]', '', row[2])
                if len(digits) in (12,13):
                    digits=digits.removeprefix('55')
                entries.append((n,row,dict(phone=digits if len(digits) in (10,11) else '',mail=row[3].strip().lower() if '@' in row[3] else ''),[]))
            else:
                report.append([n,'Rejeitado','Restrição de privacidade. Não contactar.'])
            continue
        if tuple(row) in repaired or row in s['sources'] or tuple(row) in seen:
            report.append([n, 'Repetido', 'Fonte já processada'])
            continue
        try:
            check(len(row) == 9, 'Esperadas nove colunas')
            data, issues = parse(row, s['now'],sellers(s))
        except ValueError as exc:
            if row not in s['rejected']:
                s['rejected'].append(row)
            report.append([n, 'Rejeitado', str(exc)])
            continue
        entries.append((n,row,data,issues))
        seen.add(tuple(row))
    groups=connected_rows(s['leads'],entries)
    withheld={id(groups[n]) for n in blocked_lines if n in groups}
    for n,row,data,issues in entries:
        matches=groups[n]
        if id(matches) in withheld or any(restricted(s,m['id']) for m in matches):
            report.append([n,'Rejeitado','Restrição de privacidade. Não contactar.'])
            continue
        if len(matches) > 1:
            if row not in s['rejected']:
                s['rejected'].append(row)
            report.append([n, 'Rejeitado', 'Cruza identidades distintas. Confira os canais na central de correções'])
            continue
        if matches:
            lead = matches[0]
            same = all(data[k] == lead[k] for k in ('phone','mail','owner'))
            if same and key(data['name']) == key(lead['name']):
                differences = commercial_differences([lead,data])
                if differences and lead['id'] > prior:
                    lead['review'] = True
                    issues.append('Divergência comercial em '+', '.join(differences)+'. Conferir fontes antes de atender.')
                elif differences:
                    known=any(not commercial_differences([v,data]) for v in lead['variants'])
                    if not known:
                        lead['pending']=True
                    issues.append('Divergência em '+', '.join(differences)+'. Cadastro anterior preservado.'+
                                  (' Fonte já conferida.' if known else ' Revisão do gestor pendente.'))
                else:
                    if not lead['origin']:
                        lead['origin'] = data['origin']
                    issues.append('fonte equivalente, cadastro preservado')
            else:
                if lead['id'] <= prior and not lead['review']:
                    lead['pending'] = True
                    issues.append('divergência em nova fonte, carteira atual mantida')
                elif not lead.get('pending'):
                    lead['review'] = True
                    issues.append('identidade repetida, confirmar carteira e canais')
                else:
                    issues.append('divergência pendente')
        else:
            lead = dict(**data, id=len(s['leads'])+1, review=not data['owner'],
                        variants=[], history=[], appointment='', edited=False)
            s['leads'].append(lead)
            matches.append(lead)
        lead['variants'].append(dict(**data, raw=row))
        s['sources'].append(row)
        event(s, lead, ADMIN, 'Importação #' + row[0] + ' · ' + (' · '.join(issues) or 'válida'))
        report.append([n, 'Corrigido' if issues else 'Aceito', ' · '.join(issues) or 'Válido'])
    accepted = set(map(tuple, s['sources']))
    s['rejected'] = [row for row in s['rejected'] if tuple(row) not in accepted]
    check(report, 'Arquivo vazio')
    s['report'] = sorted(report)
    s['audit'].append([s['now'], ADMIN, 'Importação de %d linhas' % len(report), '—'])


def suggestion(l):
    return max(l['variants'], key=lambda v: (bool(v['owner']), v['last'], v['start']))


def shown(l, field):
    value = l[field]
    index = 5 if field=='start' else 8
    if value and not (field=='last' and l.get('manual_last')):
        if any(v[field]==value and not re.search('[:h]',v['raw'][index]) for v in l['variants']):
            return display(value)[:10]+' (sem hora, 00h apenas para cálculo)'
    return display(value)


def awaiting_first(l):
    if l['last']:
        return False
    # Uma alteração manual de etapa não substitui uma conversa.
    return l['stage']==NEW or any(msg.startswith(NEW+' → ') for _,_,msg in l.get('history',[]))



def priority(s, l):
    now = datetime.fromisoformat(s['now'])
    stage = l['stage']
    limits = s['limits']
    follow = l.get('follow')
    callback = follow and (not l['appointment'] or follow <= l['appointment'])
    agenda = stage == MEET or bool(l['appointment']) or bool(callback)
    fresh = awaiting_first(l)
    if fresh and agenda and l['appointment'] and not callback:
        meeting_time=datetime.fromisoformat(l['appointment'])
        first_time=deadline(datetime.fromisoformat(l['start']),limits[NEW],policy(s))
        if first_time<=meeting_time and meeting_time>now+timedelta(minutes=limits['Alerta']):
            agenda=False
    if stage == MEET and not l['appointment'] and not follow:
        return (2, datetime.min, l['id']), 'Confirmar horário', 'Reunião sem data', 'Revisar'
    if callback:
        due = datetime.fromisoformat(follow)
        action = 'Retomar contato' if due < now else 'Retorno combinado'
        why = l['reason']
    elif agenda:
        due = datetime.fromisoformat(l['appointment'])
        action = 'Verificar resultado' if due < now else 'Preparar reunião'
        why = 'Compromisso'
    else:
        base = l['last'] or l['start']
        mins = limits[NEW if fresh else TALK if stage == NEW else stage]
        due = deadline(datetime.fromisoformat(base),mins,policy(s))
        action = 'Fazer primeiro contato' if fresh else 'Retomar negociação' if stage == DEAL else 'Dar retorno'
        why = ('Sem contato' if fresh else 'Última interação' if l['last'] else 'Sem registro desde a entrada')
        span = f'{mins//60} h' if not mins%60 else f'{mins} min'
        why += ' · ' + shown(l, 'last' if l['last'] else 'start') + ' · prazo de ' + span + (' de expediente' if policy(s)['mode']=='Expediente' else '')
    if agenda and fresh and not callback:
        if 'sem hora' in shown(l,'start'):
            why+=' · Estimativa do primeiro prazo'
        why+=(' · Primeiro contato vencido em ' if first_time<now else ' · Primeiro contato até ')+display(first_time.isoformat())
    if callback and l['appointment']:
        why+=' · Reunião '+display(l['appointment'])
    if agenda and not callback and follow:
        why+=(' · Retorno vencido ' if follow<s['now'] else ' · Retorno ')+display(follow)
    if callback and stage==MEET and not l['appointment']:
        why+=' · Confirmar também o horário da reunião'
    if (not agenda or callback) and invalid_channel(s,l):
        action='Conferir canal de contato'
    estimated=not agenda and 'sem hora' in shown(l,'last' if l['last'] else 'start')
    if not agenda or callback:
        recent=next((f for f in reversed(s.get('facts',())) if f[0]==l['id'] and f[3] in ('attempt','contact','channel_updated')),None)
        if recent and recent[3]=='attempt' and recent[4]=='Sem resposta' and (not callback or recent[1]>=follow):
            retry=deadline(datetime.fromisoformat(recent[1]),policy(s)['retry'],policy(s))
            if retry>now and retry>due and l['appointment'] and retry>=datetime.fromisoformat(l['appointment']):
                meeting=datetime.fromisoformat(l['appointment'])
                why='Sem resposta · reunião antes da nova tentativa · '+('Retorno' if callback else 'Primeiro contato')+' '+display(due.isoformat())
                meeting_band=int(s['first']!='Agenda') if meeting<=now+timedelta(minutes=limits['Alerta']) else 3
                return (meeting_band,meeting,l['id']), 'Preparar reunião', why+' → '+display(l['appointment']), 'Reunião às '+display(l['appointment'])
            if retry>now and retry>due:
                delay=int((now-due).total_seconds()/60)
                original=('Atraso de '+str(delay)+' min' if delay>0 else 'Prazo original')+(' (estimado)' if estimated else '')
                return (3,retry,l['id']), 'Aguardar nova tentativa', 'Sem resposta · '+original+' · '+display(due.isoformat())+' → '+display(retry.isoformat()), 'Tentar a partir de '+display(retry.isoformat())
    delta = int((due-now).total_seconds()/60)
    urgent = delta <= (limits['Alerta'] if agenda else 0)
    band = int(agenda != (s['first']=='Agenda')) if urgent and (agenda or fresh) else 2 if urgent else 3
    if band==2 and critical(s,l,due):
        band=1
    label = 'Agora' if not delta else ('Atraso de %d min' % -delta if delta < 0 else 'Em %d min' % delta)
    if abs(delta)>=60:
        hours, minutes = divmod(abs(delta),60)
        label = ('Atraso de ' if delta<0 else 'Em ') + f'{hours} h' + (f' {minutes} min' if minutes else '')
    if estimated:
        label='Estimativa · '+label
    return (band, due, l['id']), action, why + ' → ' + display(due.isoformat()), label

def invalid_channel(s,l):
    last=next((f for f in reversed(s.get('facts',())) if f[0]==l['id'] and f[3] in ('attempt','contact','channel_updated')),None)
    return bool(last and last[3]=='attempt' and last[4]=='Canal inválido')


def overdue(s,l):
    (_,due,_),action,_,_=priority(s,l)
    if l.get('follow') and l['follow']<s['now']:
        return True
    if action=='Aguardar nova tentativa' and not l.get('follow'):
        due=deadline(datetime.fromisoformat(l['last'] or l['start']),s['limits'][NEW if awaiting_first(l) else TALK if l['stage']==NEW else l['stage']],policy(s))
    now=datetime.fromisoformat(s['now'])
    return (datetime.min<due<now or
            (awaiting_first(l) and deadline(datetime.fromisoformat(l['start']),s['limits'][NEW],policy(s))<now))


def visible(s, actor, ident):
    for l in s['leads']:
        if not restricted(s,l['id']) and str(l['id']) == ident and (actor == ADMIN or (actor == l['owner'] and not l['review'])):
            return l
    raise PermissionError


PRIORITY_PREFIX='Prioridade · '


def priority_summary(s,l):
    if l['review']:
        return 'Aguardando revisão'
    if l['stage'] in CLOSED:
        return l['owner']+' · Fora da fila · '+l['stage']
    (band,due,_),action,_,label=priority(s,l)
    if due==datetime.min:
        return l['owner']+' · Confirmar horário'
    level=['Urgente 1','Urgente 2','Atenção','Planejado'][band]
    if critical(s,l,due):
        level+=' (crítico)'
    status='vencido' if due<datetime.fromisoformat(s['now']) else 'prazo'
    if label.startswith('Estimativa'):
        status+=' (estimativa)'
    return f'{l["owner"]} · {level} · {action} · {status} {display(due.isoformat())}'


def change(s,actor,p):
    op=p['op']
    if op in ('settings','import','repair','transfer','resolve') and actor!=ADMIN:
        raise PermissionError
    if op in ('settings','import','repair'):
        targets=s['leads']
    elif op=='create':
        targets=[]
    else:
        targets=[visible(s,actor,p['id'])]
    before={l['id']:priority_summary(s,l) for l in targets}
    old_time=s['now']
    old_rules=(s['limits'],s['first'],policy(s))
    result=_apply_change(s,actor,p)
    if op=='create':
        targets=[s['leads'][-1]]
    reason={'repair':'Correção da importação','create':'Cadastro','import':'Importação','resolve':'Revisão confirmada',
            'stage':'Etapa ou reunião atualizada','transfer':'Transferência',
            'edit':'Cadastro corrigido','contact':'Contato efetivo'}.get(op,'Regras comerciais')
    if op=='contact' and p.get('outcome') in ('Sem resposta','Canal inválido'):
        reason='Tentativa · '+p['outcome']
    if op=='settings' and s['now']!=old_time:
        reason='Relógio avançado desde '+display(old_time)
        if old_rules!=(s['limits'],s['first'],policy(s)):
            reason+=' e regras alteradas'
    if op=='contact' and p.get('follow'):
        reason='Retorno combinado'
    elif op=='contact' and p.get('done')=='yes':
        reason='Retorno realizado'
    for lead in targets:
        ident=lead['id']
        previous=before.get(ident,'Sem cadastro')
        current=priority_summary(s,lead)
        if previous!=current:
            msg=PRIORITY_PREFIX+reason+' · '+previous+' → '+current
            s['audit'].append([s['now'],actor,msg,ident])
    return result


def next_step(s,l):
    if l['stage'] in CLOSED or l['review']:
        return ''
    (_,due,_),action,_,label=priority(s,l)
    if action=='Aguardar nova tentativa':
        return 'Sem resposta. Aguarde até '+display(due.isoformat())+' para tentar de novo. O prazo original foi mantido.'
    if due==datetime.min:
        return 'Confirme dia e hora com o cliente e atualize a reunião na etapa comercial.'
    latest=next((f for f in reversed(s.get('facts',[]))
                 if f[0]==l['id'] and f[3] in ('contact','attempt',WON,LOST)),None)
    tip=''
    if l['appointment'] and l.get('follow') and action in ('Preparar reunião','Verificar resultado'):
        return action+' · '+display(l['appointment'])+'. Retorno separado em '+display(l['follow'])+' · '+l['reason']+'. Confirme cada resultado na ficha.'
    if invalid_channel(s,l) and action not in ('Preparar reunião','Verificar resultado'):
        return 'Confira e corrija o canal antes de insistir. Use outro contato válido se disponível. '+action+' · '+display(due.isoformat())+'.'
    if latest and latest[3]=='attempt':
        tip=latest[4]+'. O prazo original foi mantido. '
        if latest[4]=='Canal inválido':
            tip+='Confira os dados antes de usar esse canal novamente. '
        elif not (l.get('follow') or l['appointment']):
            tip+='Tente outro canal disponível. ' if l['mail'] and l['phone'] else 'Tente de novo pelo canal cadastrado. '
    stamp=display(due.isoformat())+(' (estimativa)' if label.startswith('Estimativa') else '')
    if l.get('follow') and l['follow']==due.isoformat(timespec='minutes'):
        reminder=' Reunião também marcada para '+display(l['appointment'])+'.' if l['appointment'] else ''
        return tip+action+' · '+stamp+' · '+l['reason']+'.'+reminder+' Registre a conclusão quando falar com o cliente.'
    if l['appointment'] and due.isoformat(timespec='minutes')!=l['appointment']:
        return tip+action+' · '+stamp+'. Reunião mantida para '+display(l['appointment'])+'.'
    if l['appointment']:
        return tip+action+' · '+stamp+'. Se a reunião aconteceu, registre o resultado pelo canal Reunião.'
    if latest and latest[3:5]==['contact','Reunião']:
        tip+='Confirme a decisão do cliente e atualize a etapa comercial. '
    elif latest and latest[3]=='contact' and l['stage']==TALK:
        tip+='Se combinaram uma apresentação, selecione Reunião agendada e informe a data. '
    if latest and latest[3]=='attempt':
        action='Nova tentativa'
    timing='agora · prazo vencido em ' if due<datetime.fromisoformat(s['now']) else 'até '
    return tip+action+' '+timing+stamp+'.'


def version(s,lead):
    snapshot=[lead,s['now'],s['limits'],s['first'],policy(s)]
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True).encode()).hexdigest()


def _apply_change(s, actor, p):
    op = p['op']
    if op in ('settings','import','repair','transfer','resolve') and actor != ADMIN:
        raise PermissionError
    if p['rev']!=str(s['rev']):
        same=op in ('edit','contact','stage','transfer') and p.get('version')==version(s,visible(s,actor,p['id']))
        check(same,'Dados atualizados em outra tela. Reabra a fila.')
    if op in ('create','edit'):
        current=visible(s,actor,p['id']) if op=='edit' else None
        if current:
            check(not current['review'] and not current.get('pending'),'Confira as fontes pendentes com a gestão antes de editar.')
            check(0<len(p.get('note','').strip())<=600,'Informe o motivo da correção.')
        owner=current['owner'] if current else (p.get('owner') if actor==ADMIN else actor)
        fields=[p.get(k,'').strip() for k in ('name','phone','mail','origin')]
        check(owner in sellers(s) and fields[0] and all(len(x)<=254 and x.isprintable() for x in fields if x),'Confira nome e responsável')
        row=['manual-'+secrets.token_hex(12),*fields,s['now'],owner,NEW,'']
        data,_=parse(row,s['now'],sellers(s))
        from governance import suppressed
        check(not suppressed(s,row),'Confira os canais com a gestão. Possível cadastro existente.')
        check(all(not fields[i] or data[k] for i,k in [(1,'phone'),(2,'mail')]),'Confira telefone com DDD e e-mail')
        check(not any(l is not current and reserves_channel(l,data) for l in s['leads']),
              'Confira os canais com a gestão. Possível cadastro existente.')
        if current:
            changed=[(k,t) for k,t in [('name','nome'),('mail','e-mail'),('phone','telefone'),('origin','origem')] if current[k]!=data[k]]
            check(changed,'Confira os campos. Nenhum dado foi alterado.')
            for k,_ in changed:
                current[k]=data[k]
            row[5:]=[current['start'],owner,current['stage'],current['last']]
            data.update(start=current['start'],stage=current['stage'],last=current['last'])
            if any(k in ('phone','mail') for k,_ in changed):
                record(s,current,'channel_updated')
            current['variants'].append(dict(**data,raw=row))
            s['sources'].append(row)
            event(s,current,actor,'Correção de '+', '.join(t for _,t in changed)+' · '+p['note'].strip())
            return True
        l=dict(**data,id=len(s['leads'])+1,review=False,variants=[dict(**data,raw=row)],history=[],appointment='',edited=False)
        s['leads'].append(l)
        s['sources'].append(row)
        event(s,l,actor,'Cadastro manual · '+owner)
    elif op == 'repair':
        repair(s, actor, p)
    elif op == 'import':
        ingest(s, p['csv'])
    elif op == 'settings':
        limits = {k:int(p[k]) for k in DEFAULT}
        check(all(1 <= x <= 43200 for x in limits.values()))
        check(p['first'] in ('Agenda','Novos'))
        check(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d\d:\d\d',p['now']), 'Informe dia e hora')
        now = date(p['now'])
        check(now >= max([v['last'] or v['start'] for l in s['leads'] for v in l['variants']] +
                         [l['last'] for l in s['leads']] + [t for t,_,_,_ in s['audit']] + ['2000']), 'Relógio anterior ao histórico. Use uma base nova para voltar.')
        configure(s,p)
        s.update(now=now, limits=limits, first=p['first'])
        details = ' · '.join(f'{k} {v} min' for k,v in limits.items())
        s['audit'].append([now, actor, 'Regras atualizadas · '+details+' · Prioridade · '+p['first']+' · '+json.dumps(policy(s),ensure_ascii=False), '—'])
    else:
        l = visible(s, actor, p['id'])
        check((l['review'] or l.get('pending')) if op=='resolve' else not l['review'], 'Verifique a revisão')
        old = l['owner'] or 'Sem vendedor'
        note = p.get('note','').strip()
        check(len(note) <= 600)
        if op in ('resolve','transfer'):
            owner = p['owner']
            check(owner in sellers(s) and note, 'Informe responsável e justificativa')
            if op == 'resolve':
                index = int(p['source'])
                keep=index==-1 and l.get('pending')
                check(keep or 0 <= index < len(l['variants']))
                v = l if keep else l['variants'][index]
                commercial = p.get('commercial')=='yes'
                contacts = not l.get('pending') or p.get('contacts')=='yes'
                if keep:
                    check(not commercial and not contacts,'Desmarque as atualizações para manter o cadastro ou selecione uma fonte.')
                if l.get('pending') and not keep:
                    check(commercial or contacts or all(l[k]==v[k] for k in ('name','phone','mail','origin')),
                          'Escolha os dados a aplicar ou mantenha o cadastro atual.')
                if not keep and contacts:
                    check(not any(other is not l and reserves_channel(other,v) for other in s['leads']),
                          'Confira os canais. Outra ficha já utiliza um dos contatos.')
                if l.get('pending'):
                    check(owner == old, 'Use a transferência para mudar o responsável')
                if not keep:
                    from governance import suppressed
                    check(not suppressed(s,v['raw']),'Confira a restrição de privacidade.')
                if contacts and not keep:
                    if any(l[k]!=v[k] for k in ('phone','mail')):
                        record(s,dict(l,owner=owner),'channel_updated')
                    for k in ('name','phone','mail','origin'):
                        l[k] = v[k]
                    if l.get('pending'):
                        event(s,l,actor,'Dados cadastrais confirmados · fonte #'+v['raw'][0])
                if l.get('pending') and not keep and commercial:
                    check(not l['edited'] and l['stage'] not in CLOSED and v['stage'] not in CLOSED
                          and not (l['appointment'] or l.get('follow')),
                          'Preserve o histórico e ajuste a etapa pela ficha.')
                    check(v['last']>=l['last'], 'Escolha uma fonte com interação igual ou mais recente.')
                    l['start']=min(l['start'],v['start'])
                    l['last']=v['last']
                    l['stage']=TALK if v['stage']==NEW and l['last'] else v['stage']
                    event(s,l,actor,'Dados comerciais confirmados · '+l['stage']+' · '+shown(l,'last'))
                if not l.get('pending'):
                    l['start'] = min(x['start'] for x in l['variants'])
                    l['last'] = max(x['last'] for x in l['variants'])
                if not l['edited'] and not l.get('pending'):
                    l['stage'] = TALK if v['stage']==NEW and l['last'] else v['stage']
                    if commercial_differences(l['variants']):
                        event(s,l,actor,'Conferência comercial · '+l['stage']+' · Entrada '+shown(l,'start')+' · Última interação '+shown(l,'last'))
                l['review'] = l['pending'] = False
                msg = 'Cadastro atual mantido' if keep else 'Confirmação da fonte #'+v['raw'][0]
            else:
                check(p.get('confirm')=='yes', 'Confirme a transferência')
                check(old != owner, 'Escolha outro vendedor')
                msg = 'Transferência'
            l['owner'] = owner
            if op=='transfer' or (op=='resolve' and not l['last'] and old!=owner):
                record(s,l,'assigned',old)
            event(s,l,actor,f'{msg} · {old} → {owner} · {note}')
        elif op == 'stage':
            status = p['stage']
            check(status in STAGES)
            check(status!=NEW or not l['last'],'Escolha uma etapa de acompanhamento. Já existe contato válido.')
            if l['stage'] in CLOSED and status not in CLOSED:
                record(s,l,'reopened',l['stage'])
            check(status not in CLOSED or p.get('confirm')=='yes', 'Confirme o encerramento')
            if status in CLOSED:
                check(l['stage'] not in CLOSED,'Confira a etapa. Reabra antes de encerrar novamente.')
                if status==LOST:
                    check(p.get('loss') in LOSSES,'Escolha um motivo de perda')
                    event(s,l,actor,'Motivo da perda · '+p['loss'])
                    record(s,l,'loss',p['loss'])
                record(s,l,status,l['origin'])
            if status == MEET:
                check(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d\d:\d\d',p['when']), 'Informe dia e hora da reunião')
            when = date(p['when']) if status == MEET else ''
            check(not when or when >= s['now'], 'Agende a partir de agora')
            if l['appointment'] and status not in CLOSED and status!=MEET and p.get('cancel')=='keep':
                when=l['appointment']
            if l['appointment'] and when!=l['appointment']:
                check(p.get('cancel')=='yes' or (status in CLOSED and p.get('confirm')=='yes'),
                      'Confirme a retirada da reunião anterior ou mantenha o horário.')
                event(s,l,actor,('Reunião remarcada · ' if when else 'Reunião cancelada · ')+display(l['appointment']))
            event(s,l,actor,l['stage']+' → '+status+(' · '+display(when) if when else ''))
            if status in CLOSED and l.get('follow'):
                record(s,l,'cancelled',l['follow'],None,s['now']<=l['follow'])
                event(s,l,actor,'Retorno cancelado pelo encerramento · '+display(l['follow']))
                l.update(follow='',reason='')
            l.update(stage=status, appointment=when, edited=True)
        elif op == 'contact':
            check(l['stage'] not in CLOSED and note and p['channel'] in CHANNELS)
            check(p['channel']!='Ligação' or l['phone'],'Informe um telefone com DDD no cadastro antes de registrar uma ligação.')
            follow = p.get('follow','')
            reason = p.get('reason','').strip()
            check(bool(follow)==bool(reason) and len(reason)<=160, 'Informe horário e motivo juntos')
            result=p.get('outcome',OUTCOMES[0])
            check(result in OUTCOMES)
            if result!=OUTCOMES[0]:
                check(not follow and not p.get('done'),'Confira a tentativa. Só uma conversa efetiva permite combinar ou concluir retorno.')
                event(s,l,actor,p['channel']+' · '+result+' · '+note)
                record(s,l,'attempt',result)
                return True
            if follow:
                check(re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d\d:\d\d',follow) and date(follow)>s['now'],
                      'Informe data e hora futuras para o retorno')
            meeting=bool(l['stage']==MEET or l['appointment']) and p['channel']=='Reunião'
            early_meeting=meeting and l['appointment']>s['now']
            early_return=p.get('done')=='yes' and l.get('follow','')>s['now']
            if p.get('done')=='yes':
                check(l.get('follow'),'Confira o retorno. Não existe horário pendente.')
            if early_meeting and p.get('meeting')!='keep':
                check(p.get('meeting')=='finish','Escolha manter a reunião futura ou confirmar que ela foi antecipada.')
                event(s,l,actor,'Reunião antecipada · '+display(l['appointment']))
            if early_return:
                check(p.get('early')=='yes','Confirme a antecipação do retorno ou desmarque Retorno realizado.')
                event(s,l,actor,'Retorno antecipado · '+display(l['follow']))
            record(s,l,'contact',p['channel'])
            if awaiting_first(l) and 'sem hora' not in shown(l,'start'):
                a,b=map(datetime.fromisoformat,(l['start'],s['now']))
                r=policy(s)
                assigned=next((f[1] for f in reversed(s.get('facts',[])) if f[0]==l['id'] and f[3]=='assigned'),None)
                if assigned:
                    since=max(a,datetime.fromisoformat(assigned))
                    record(s,l,'first_owner',r['mode'],elapsed(since,b,r),b<=deadline(since,s['limits'][NEW],r))
                record(s,l,'first',r['mode'],elapsed(a,b,r),b<=deadline(a,s['limits'][NEW],r))
            if l.get('follow') and (follow or p.get('done')=='yes'):
                record(s,l,'returned' if p.get('done')=='yes' else 'rescheduled',l['follow'],None,s['now']<=l['follow'])
                event(s,l,actor,('Retorno substituído' if follow and not p.get('done') else 'Retorno concluído')+' · '+display(l['follow']))
                l.update(follow='',reason='')
            l['manual_last'] = True
            l['last'] = s['now']
            l['edited'] = True
            completed=meeting and not (early_meeting and p.get('meeting')=='keep')
            if l['stage']==NEW or (completed and l['stage']==MEET):
                event(s,l,actor,l['stage']+' → '+TALK)
                l['stage']=TALK
            if completed:
                event(s,l,actor,'Reunião concluída · '+l['stage'])
                l['appointment']=''
            event(s,l,actor,p['channel']+' · '+note+' · '+l['stage'])
            if follow:
                l.update(follow=follow, reason=reason)
                event(s,l,actor,'Retorno combinado · '+display(follow)+' · '+reason)
        else:
            raise ValueError
    return True
