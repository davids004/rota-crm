"""Tempo comercial e medidas observáveis, sem inferir eventos da planilha."""
from datetime import datetime, timedelta

DAYS = ['Seg','Ter','Qua','Qui','Sex','Sáb','Dom']
LOSSES = ['Preço','Sem interesse','Sem resposta','Concorrência','Sem disponibilidade','Outro']
OUTCOMES = ['Contato efetivo','Sem resposta','Canal inválido']
DEFAULT_POLICY = dict(mode='Corridos', opening='08:00', closing='18:00', days=[0,1,2,3,4],
                      retry=30, capacity=5, critical=60, forgotten=48, excellent=95, good=85, regular=70, sample=5)


def policy(s):
    return {**DEFAULT_POLICY, **s.get('policy',{})}


def configure(s,p):
    if 'mode' not in p:
        return
    new={k:int(p[k]) for k in ('critical','forgotten','excellent','good','regular','sample')}
    new['retry']=int(p.get('retry',policy(s)['retry']))
    if not 1<=new['retry']<=43200:
        raise ValueError('Informe de 1 a 43200 minutos entre tentativas.')
    new['capacity']=int(p.get('capacity',policy(s)['capacity']))
    if not 1<=new['capacity']<=1000:
        raise ValueError('Informe um limite de 1 a 1000 urgências por carteira.')
    new.update(mode=p['mode'],opening=p['opening'],closing=p['closing'],
               days=[i for i in range(7) if p.get('day'+str(i))=='yes'])
    for k in ('opening','closing'):
        value=new[k]
        if datetime.strptime(value,'%H:%M').strftime('%H:%M')!=value:
            raise ValueError('Informe horas válidas')
    if new['mode'] not in ('Corridos','Expediente') or not new['days'] or new['opening']>=new['closing']:
        raise ValueError('Confira o expediente. Escolha dias e um término após a abertura.')
    if not (0<new['regular']<new['good']<new['excellent']<=100 and 1<=new['sample']<=1000):
        raise ValueError('Confira as faixas. Excelente deve superar Bom, que deve superar Regular.')
    if not (1<=new['critical']<=43200 and 1<=new['forgotten']<=720):
        raise ValueError('Confira os limites de atraso.')
    if datetime.strptime(new['closing'],'%H:%M')-datetime.strptime(new['opening'],'%H:%M')<timedelta(hours=1):
        raise ValueError('Informe ao menos uma hora de expediente')
    s['policy']=new


def windows(start,rule):
    date=start.replace(hour=0,minute=0)
    def minutes(t):
        return int(t[:2])*60+int(t[3:])
    begin=minutes(rule['opening'])
    end=minutes(rule['closing'])
    while True:
        if date.weekday() in rule['days']:
            yield max(start,date+timedelta(minutes=begin)),date+timedelta(minutes=end)
        date+=timedelta(days=1)


def deadline(start,minutes,rule):
    if rule['mode']=='Corridos':
        return start+timedelta(minutes=minutes)
    for a,b in windows(start,rule):
        available=max(0,int((b-a).total_seconds()/60))
        if minutes<=available:
            return a+timedelta(minutes=minutes)
        minutes-=available


def elapsed(start,end,rule):
    if rule['mode']=='Corridos':
        return max(0,int((end-start).total_seconds()/60))
    total=0
    for a,b in windows(start,rule):
        if a>=end:
            return total
        total+=max(0,int((min(b,end)-a).total_seconds()/60))
        if b>=end:
            return total


def record(s,l,kind,detail='',minutes=None,on_time=None):
    s.setdefault('facts',[]).append([l['id'],s['now'],l['owner'],kind,detail,minutes,on_time])


def grade(n,ok,rule):
    if n<rule['sample']:
        return 'Dados insuficientes'
    rate=100*ok/n
    for field,title in [('excellent','Excelente'),('good','Bom'),('regular','Regular')]:
        if rate>=rule[field]:
            return title
    return 'Ruim'


def forgotten(s,l):
    if l.get('follow') or l['appointment']:
        return False
    r=policy(s)
    return deadline(datetime.fromisoformat(l['last'] or l['start']),r['forgotten']*60,r)<=datetime.fromisoformat(s['now'])


def critical(s,l,due):
    if due==datetime.min:
        return False
    r=policy(s)
    if l.get('follow') or l['appointment']:
        r['mode']='Corridos'
    return deadline(due,r['critical'],r)<=datetime.fromisoformat(s['now'])
