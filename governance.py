import secrets
import hmac
import re
import json
import time
from datetime import date,datetime,timedelta,timezone
from html import escape as e
from rota import ADMIN, TEAM, CLOSED, check, key, sellers, restricted, event, visible, display
from business import record

BASES=['A definir','Consentimento','Execução de contrato','Legítimo interesse','Obrigação legal ou regulatória','Outra base documentada']
RIGHTS=['Acesso','Correção','Exportação','Anonimização','Exclusão','Oposição','Revogação de consentimento']
STATES=['Recebida','Em análise','Atendida','Negada com justificativa']
REAUTH='<label>Confirme sua senha<input type=password required name=reauth maxlength=128 autocomplete=current-password></label>'
NEWPASS='<label>Nova senha<input type=password required name=newpwd minlength=12 maxlength=128 autocomplete=new-password></label><label>Repita a senha<input type=password required name=repeat maxlength=128 autocomplete=new-password></label>'
IDENTITY='<label><input type=checkbox name=verified value=yes required> Identidade e autorização verificadas</label>'
CONFIRM='<label><input type=checkbox name=approve value=yes required> Confirmo a operação</label>'
ACTIONS={'profile','password','enroll','reset','offboard','revoke','enable','account','protect','block','request','finish','erase','personal','rectify','retention','incident','reveal','factor','activate','disable_factor','resolve_incident'}
PUBLIC={'profile','password','reveal','block','factor','activate','disable_factor'}


def otp_lib():
    try:
        import pyotp
        return pyotp
    except ImportError:
        return None


def valid_factor(a,value):
    if not a.get('factor'):
        return True
    lib=otp_lib()
    slot=int(time.time())//30
    return bool(lib and slot>a.get('last_slot',-1) and re.fullmatch('[0-9]{6}',value) and lib.TOTP(a['factor']).verify(value,for_time=slot*30))


def mail_enabled():
    import os
    return all(os.environ.get('ROTA_SMTP_'+k) for k in ('HOST','USER','PASSWORD','FROM'))


def deliver(address,code):
    import os,ssl,smtplib
    from email.message import EmailMessage
    check(mail_enabled() and re.fullmatch(r'[a-zA-Z0-9._+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}',address),'Confira o endereço profissional.')
    env=os.environ
    message=EmailMessage()
    message['From']=env['ROTA_SMTP_FROM']
    message['To']=address
    message['Subject']='Rota · acesso temporário'
    message.set_content('Sua senha temporária vale por 24 horas. Troque no primeiro acesso.\n'+code)
    try:
        with smtplib.SMTP_SSL(env['ROTA_SMTP_HOST'],465,timeout=8,context=ssl.create_default_context()) as smtp:
            smtp.login(env['ROTA_SMTP_USER'],env['ROTA_SMTP_PASSWORD'])
            smtp.send_message(message)
    except (OSError,smtplib.SMTPException):
        raise ValueError('Confira o serviço de e-mail. A redefinição não foi salva.') from None


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def initialize(users,company):
    accounts={name:dict(role='manager' if name==ADMIN else 'seller',active=True,full=name,email='',auth=list(auth),temporary=False)
              for name,auth in users.items()}
    return dict(company=company,accounts=accounts,records={},requests=[],log=[],incidents=[],retention=180,
                secret=secrets.token_hex(32),denied=[])


LABELS={'login':'Entrada','logout':'Saída','setup':'Empresa configurada','offboard':'Desativação','enroll':'Criação de conta','reveal':'Consulta de contato','personal':'Exportação individual','account':'Edição de perfil','password':'Senha alterada','revoke':'Sessões encerradas','reset':'Senha redefinida','enable':'Reativação','protect':'Tratamento atualizado','block':'Contato bloqueado','request':'Solicitação registrada','finish':'Solicitação atualizada','incident':'Incidente registrado','factor':'Configuração de autenticador','activate':'Autenticador ativado','disable_factor':'Autenticador desativado','profile':'Perfil atualizado','/lead':'Consulta de ficha','/edit':'Consulta para correção','/manage':'Consulta de fontes','/privacy':'Consulta de privacidade','/users':'Consulta da equipe','/security':'Consulta de auditoria'}


def log(c,user,action,ident=''):
    action=LABELS.get(action,action)
    c['log'].append([stamp(),user,action,str(ident)])


def tokens(c,row):
    if len(row)<4:
        return set()
    phone=re.sub(r'[^0-9]','',row[2])
    if len(phone) in (12,13):
        phone=phone.removeprefix('55')
    fields={'id':row[0].strip(),'phone':phone if len(phone) in (10,11) else '', 'mail':row[3].strip().lower() if '@' in row[3] else ''}
    return {hmac.digest(bytes.fromhex(c['secret']),(k+':'+v).encode(),'sha256').hex() for k,v in fields.items() if v}


def suppressed(s,row):
    c=s.get('control')
    return bool(c and c['denied'] and tokens(c,row).intersection(c['denied']))


def clean(p,k,limit=100,required=True):
    value=p.get(k,'').strip()
    check((value or not required) and len(value)<=limit and (not value or value.isprintable()),'Confira os campos obrigatórios.')
    return value


def identity(c,p,name):
    full=clean(p,'full')
    mail=clean(p,'email',160).lower()
    check(re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,63}',mail) and all(n==name or a['email']!=mail for n,a in c['accounts'].items()),'Confira o e-mail. Use um endereço válido e exclusivo.')
    return dict(full=full,email=mail)


def credential(p,password):
    value=p.get('newpwd','')
    check(value==p.get('repeat') and 12<=len(value.strip())<=128 and len(value)<=128,'Confira a confirmação e use de 12 a 128 caracteres.')
    salt=secrets.token_hex()
    return [salt,password(value,salt)]


def subject(s,ident):
    for l in s['leads']:
        if str(l['id'])==ident and not s['control']['records'].get(ident,{}).get('erased'):
            return l
    raise PermissionError


def stop(s,l):
    c=s['control']
    r=c['records'].setdefault(str(l['id']),{})
    r['blocked']=True
    r['stopped']=stamp()
    denied=set(c['denied'])
    for v in l['variants']:
        denied.update(tokens(c,v['raw']))
        for original in v.get('originals', []):
            denied.update(tokens(c,original))
    denied.update(tokens(c,['','',l['phone'],l['mail']]))
    c['denied']=sorted(denied)
    if l.get('follow') and l['owner']:
        record(s,l,'cancelled',l['follow'],None,s['now']<=l['follow'])
    l.update(appointment='',follow='',reason='')


def erase(s,l,mode):
    stop(s,l)
    c=s['control']
    i=l['id']
    c['records'][str(i)]={'blocked':True,'erased':True,'mode':mode}
    originals=[v['raw'] for v in l['variants']]
    s['sources']=[r for r in s['sources'] if r not in originals]
    s['rejected']=[r for r in s['rejected'] if not suppressed(s,r)]
    s['audit']=[r for r in s['audit'] if r[3]!=i]
    if 'facts' in s:
        s['facts']=[r for r in s['facts'] if r[0]!=i]
        if not s['facts']:
            del s['facts']
    for req in c['requests']:
        if req['id']==str(i):
            req['resolution']='Dados removidos · '+mode
            if req['kind']==mode and req['status'] in STATES[:2]:
                req.update(status='Atendida',closed=stamp())
    l.clear()
    l.update(id=i,name='Registro removido',phone='',mail='',owner='',origin='',stage='Perdido',start='2000-01-01T00:00',last='',review=True,edited=True,variants=[],history=[],appointment='')


def apply(s,user,p,password,result):
    c=s['control']
    accounts=c['accounts']
    op=p['op']
    if op not in PUBLIC and user!=ADMIN:
        raise PermissionError
    check(p.get('rev')==str(s['rev']),'Dados atualizados. Reabra a página.')
    target=p.get('target','')
    ident=p.get('id','')
    action=op
    check(not accounts[user]['temporary'] or op=='password')
    if op in ('factor','activate','disable_factor'):
        target=user
        a=accounts[user]
        lib=otp_lib()
        check(lib and c.get('private'),'Confira as dependências do modo privado.')
        if op=='factor':
            check(not a.get('factor'))
            a['pending_factor']=lib.random_base32()
            result['seed']=a['pending_factor']
        elif op=='activate':
            check(not a.get('factor') and a.get('pending_factor') and valid_factor({'factor':a['pending_factor']},p.get('otp','')),'Confira o código do autenticador.')
            a['factor']=a.pop('pending_factor')
            a['last_slot']=int(time.time())//30
            result['revoke']=user
        else:
            check(a.get('factor') and valid_factor(a,p.get('otp','')),'Confira o código do autenticador.')
            del a['factor']
            a.pop('last_slot',None)
            result['revoke']=user
    elif op=='profile':
        accounts[user].update(identity(c,p,user))
        target=user
    elif op=='password':
        check(not secrets.compare_digest(accounts[user]['auth'][1],password(p.get('newpwd',''),accounts[user]['auth'][0])),'Escolha uma senha diferente.')
        accounts[user].update(auth=credential(p,password),temporary=False)
        accounts[user].pop('expires',None)
        result['revoke']=user
        target=user
    elif op in ('enroll','account','reset','offboard','enable','revoke'):
        if op=='enroll':
            target=clean(p,'target',32)
            check(re.fullmatch(r'[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ0-9._-]*',target) and key(target) not in {key(x) for x in list(accounts)+['Todos','Todas','Sem vendedor']},'Escolha um login único, sem espaços.')
            accounts[target]=dict(role='seller',active=True,**identity(c,p,target))
        check(target in accounts and (target!=ADMIN or op=='revoke'),'Escolha um vendedor. O gestor principal é protegido.')
        a=accounts[target]
        if op=='account':
            a.update(identity(c,p,target))
        if op in ('enroll','reset','enable'):
            check(op=='enable' or a['active'],'Escolha uma conta ativa.')
            code=secrets.token_urlsafe(15)
            salt=secrets.token_hex()
            a.update(active=True,auth=[salt,password(code,salt)],temporary=True,expires=int(time.time())+86400)
            if op=='reset' and p.get('email_reset')=='yes' and c.get('private'):
                deliver(a['email'],code)
                action='Redefinição por e-mail'
            else:
                result['code']=code
        if op=='offboard':
            dest=p.get('dest')
            check(a['active'] and p.get('approve')=='yes','Confirme a desativação.')
            owned=[l for l in s['leads'] if l['owner']==target]
            check(not owned or (dest in sellers(s) and dest!=target),'Escolha outro vendedor ativo para receber a carteira.')
            for l in owned:
                l['owner']=dest
                record(s,l,'assigned',target)
                event(s,l,user,f'Transferência · {target} → {dest} · Desativação')
            a['active']=False
            action='Desativação · '+str(len(owned))+' fichas · '+str(dest or '')
        if op!='account':
            result['revoke']=target
    elif op=='retention':
        days=int(p['days'])
        check(1<=days<=3650)
        c['retention']=days
        action='Retenção · '+str(days)+' dias'
    elif op=='resolve_incident':
        n=int(p['index'])
        check(0<=n<len(c['incidents']) and len(c['incidents'][n])==3)
        c['incidents'][n].extend([stamp(),clean(p,'resolution',300)])
        action='Incidente encerrado #'+str(n+1)
    elif op=='incident':
        c['incidents'].append([stamp(),clean(p,'category',80),clean(p,'measure',300)])
    elif op=='finish':
        index=int(p['index'])
        check(0<=index<len(c['requests']) and p['status'] in STATES[1:])
        req=c['requests'][index]
        check(req['status'] in STATES[:2],'Confira a situação da solicitação.')
        req.update(status=p['status'],resolution=clean(p,'resolution',250))
        if p['status'] in STATES[2:]:
            req['closed']=stamp()
        ident=req['id']
    else:
        l=subject(s,ident)
        if user!=ADMIN:
            visible(s,user,ident)
        r=c['records'].setdefault(ident,{})
        if op=='rectify':
            check(r.get('blocked') and p.get('verified')=='yes')
            from rota import parse,shared_channel
            fields=[clean(p,k,254,k=='name') for k in ('name','phone','mail','origin')]
            raw=['manual-'+secrets.token_hex(12),*fields,s['now'],l['owner'],'Novo','']
            data,_=parse(raw,s['now'],sellers(s))
            check((not fields[1] or data['phone']) and (not fields[2] or data['mail']),'Confira os canais.')
            check(not any(other is not l and shared_channel(other,data) for other in s['leads']),'Confira os canais com outra ficha.')
            for k in ('name','phone','mail','origin'):
                l[k]=data[k]
            l['variants'].append(dict(**data,raw=raw))
            s['sources'].append(raw)
            stop(s,l)
            event(s,l,user,'Correção do titular com bloqueio preservado')
        elif op=='reveal':
            check(not r.get('blocked'))
            result['reveal']=(l['phone'],l['mail'])
        elif op=='protect':
            check(p['basis'] in BASES)
            collected=p.get('collected','')
            check(not collected or date.fromisoformat(collected)<=date.fromisoformat(s['now'][:10]),'Confira a data de coleta.')
            r.update(purpose=clean(p,'purpose',160),basis=p['basis'],collected=collected,preference=clean(p,'preference',120,False))
        elif op=='request':
            check(p['kind'] in RIGHTS and p.get('verified')=='yes')
            check(date.fromisoformat(p['due'])>=date.fromisoformat(s['now'][:10]),'Confira o prazo da solicitação.')
            c['requests'].append(dict(id=ident,kind=p['kind'],due=p['due'],owner=user,opened=s['now'],status=STATES[0]))
            if p['kind'] in RIGHTS[-2:]:
                stop(s,l)
        elif op=='block':
            check(p.get('approve')=='yes','Confirme a oposição ao contato.')
            stop(s,l)
            event(s,l,user,'Bloqueio comercial · compromissos cancelados')
        elif op=='personal':
            check(p.get('verified')=='yes','Confirme a identidade.')
            result['personal']=json.dumps(dict(cliente={k:l[k] for k in ('name','phone','mail','origin','stage','start','last')},privacidade=r,solicitacoes=[{k:q[k] for k in ('kind','opened','status','due')} for q in c['requests'] if q['id']==ident]),ensure_ascii=False,indent=2).encode()
        elif op=='erase':
            check(p.get('verified')=='yes' and p.get('approve')=='yes' and p.get('mode') in RIGHTS[3:5] and p.get('confirmid')==ident,'Confirme a autorização e digite o número da ficha.')
            erase(s,l,p['mode'])
            action=p['mode']
        else:
            raise PermissionError
    log(c,user,action,target if op in ('profile','password','enroll','account','reset','offboard','enable','revoke') else ident)
    return 'purge' if op=='erase' else 'access' if op in ('personal','reveal') else True

def field(label,name,value='',kind='text',limit=100,required=True):
    return f'<label>{label}<input type="{kind}" name="{name}" value="{e(str(value))}" maxlength="{limit}" {"required" if required else ""}></label>'


def profile(a):
    return field('Nome completo','full',a.get('full',''))+field('E-mail profissional','email',a.get('email',''),'email',160)


def bootstrap():
    return '<section class=login><h1>Configurar empresa</h1><p>Primeiro acesso · gestor principal</p><form method=post action="/setup">'+field('Código exibido no terminal','code','','password')+field('Empresa','company')+profile({})+NEWPASS+'<button>Criar conta do gestor</button></form></section>'


def account_page(s,user,route,form,select):
    c=s['control']
    accounts=c['accounts']
    a=accounts[user]
    if route=='/profile':
        title='Crie sua senha para continuar' if a['temporary'] else 'Meu perfil'
        out=f'<h1>{title}</h1><p>{e(c["company"])} · {e(user)}</p>'
        if not a['temporary']:
            out+='<section>'+form('profile',profile(a)+REAUTH,'Salvar perfil')+'</section>'
        if c.get('private') and not a['temporary'] and otp_lib():
            out+='<section><h2>Verificação em duas etapas</h2>'
            if a.get('factor'):
                out+=form('disable_factor',field('Código atual','otp',limit=6)+REAUTH,'Desativar autenticador')
            else:
                out+=form('factor',REAUTH,'Configurar aplicativo autenticador')
                if a.get('pending_factor'):
                    out+=form('activate',field('Código de 6 dígitos','otp',limit=6)+REAUTH,'Confirmar e sair')
            out+='</section>'
        return out+'<section><h2>Segurança</h2>'+form('password',REAUTH+NEWPASS,'Trocar senha e encerrar sessões')+'</section>'
    if user!=ADMIN:
        raise PermissionError
    if route=='/users':
        out='<h1>Usuários e permissões</h1><p>Vendedores veem a própria carteira. O gestor administra a equipe, os dados e as regras. O login permanece no histórico.</p>'
        out+='<section><h2>Novo vendedor</h2>'+form('enroll',field('Login sem espaços','target',limit=32)+profile({})+REAUTH,'Criar e gerar senha temporária')+'</section>'
        for name,a in accounts.items():
            target=f'<input type=hidden name=target value="{e(name)}">'
            status='Inativo' if not a['active'] else 'Troca de senha pendente' if a['temporary'] else 'Ativo'
            out+=f'<section><h2>{e(name)} · {status}</h2><p>{e(a["full"])} · {e(a["email"])}</p>'
            if name!=ADMIN:
                out+='<details><summary>Editar perfil</summary>'+form('account',target+profile(a)+REAUTH,'Atualizar')+'</details>'
                if a['active']:
                    destinations=[n for n in sellers(s) if n!=name]
                    count=sum(l['owner']==name for l in s['leads'])
                    out+=f'<details><summary>Desativar e redistribuir · {count} fichas</summary>'+form('offboard',target+select('dest',['']+destinations,title='Transferir carteira para')+CONFIRM+REAUTH,'Desativar')+'</details>'
                op='reset' if a['active'] else 'enable'
                label='Redefinir senha' if a['active'] else 'Reativar e redefinir senha'
                mail='<label><input type=checkbox name=email_reset value=yes> Enviar senha temporária para '+e(a['email'])+'</label>' if op=='reset' and a['email'] and c.get('private') and mail_enabled() else ''
                out+=f'<details><summary>{label}</summary>'+form(op,target+mail+REAUTH,label)+'</details>'
            if a['active']:
                out+='<details><summary>Encerrar sessões</summary>'+form('revoke',target+REAUTH,'Encerrar todas as sessões deste perfil')+'</details>'
            out+='</section>'
        return out
    if route=='/security':
        out='<h1>Segurança e auditoria</h1><section><h2>Registrar incidente</h2><p>Evite dados pessoais e senhas. Avalie os deveres de comunicação com o responsável pela privacidade.</p>'+form('incident',field('Tipo de ocorrência','category',limit=80)+field('Medidas adotadas','measure',limit=300),'Registrar')+'</section>'
        for i,row in reversed(list(enumerate(c['incidents']))):
            out+='<section><b>Incidente #'+str(i+1)+(' · Aberto' if len(row)==3 else ' · Encerrado')+'</b><p>'+e(' · '.join(row))+'</p>'
            if len(row)==3:
                out+=form('resolve_incident',f'<input type=hidden name=index value={i}>'+field('Conclusão e providências','resolution',limit=300)+REAUTH,'Encerrar incidente')
            out+='</section>'
        out+='<h2>Atividade de segurança · UTC</h2>'+''.join('<p>'+e(' · '.join(row))+'</p>' for row in reversed(c['log']))
        return out+'<details><summary>Histórico comercial · horário simulado</summary>'+''.join('<p>'+e(' · '.join(map(str,row)))+'</p>' for row in reversed(s['audit']))+'</details>'
    raise PermissionError


def privacy(s,p,form,select):
    c=s['control']
    ident=p.get('id','')
    out='<h1>Central de privacidade</h1><p>Use dados somente para a finalidade autorizada. Confirme a identidade por um canal seguro. A empresa define a base legal, os prazos e as obrigações de conservação.</p>'
    if ident:
        l=subject(s,ident)
        r=c['records'].get(ident,{})
        out+=f'<a href="/privacy">Ver solicitações e retenção</a><section><h2>#{ident} · {e(l["name"])}</h2><p>Origem · {e(l["origin"] or "Desconhecida")}</p>'
        if r.get('blocked'):
            out+='<p class=fieldError>Contato comercial bloqueado</p>'
        elif not l['review']:
            out+=f'<a href="/edit?id={ident}">Corrigir cadastro</a>'
        out+=form('protect',field('Finalidade','purpose',r.get('purpose',''),limit=160)+select('basis',BASES,r.get('basis',''),'Base legal')+field('Data de coleta, se conhecida','collected',r.get('collected',''),'date',required=False)+field('Preferências informadas','preference',r.get('preference',''),limit=120,required=False),'Salvar tratamento',ident)+'</section>'
        if not r.get('blocked'):
            out+='<section><h2>Oposição ao contato</h2><p>Retira da fila, cancela compromissos e bloqueia reimportação pelos identificadores conhecidos.</p>'+form('block',CONFIRM+REAUTH,'Bloquear contato comercial',ident)+'</section>'
        if r.get('blocked'):
            fields=''.join(field(label,k,l[k],limit=254,required=k=='name') for label,k in [('Nome','name'),('Telefone','phone'),('E-mail','mail'),('Origem','origin')])
            out+='<details><summary>Corrigir cadastro mantendo o bloqueio</summary>'+form('rectify',fields+IDENTITY+REAUTH,'Corrigir sem reativar',ident)+'</details>'
        out+='<section><h2>Solicitação do titular</h2><p>Oposição ou revogação também bloqueia contato. Responsável · Gestor</p>'+form('request',select('kind',RIGHTS,title='Direito solicitado')+field('Prazo definido pela empresa','due','','date')+IDENTITY+REAUTH,'Abrir solicitação',ident)+'</section>'
        out+='<details><summary>Exportar dados individuais</summary><p>JSON com cadastro e solicitações. Revise notas e informações de terceiros separadamente antes de responder.</p>'+form('personal',IDENTITY+REAUTH,'Baixar JSON',ident)+'</details>'
        out+='<details><summary>Remover dados pessoais</summary><p>Operação irreversível nesta base. Apaga cadastro, fontes, agenda e histórico vinculados e altera indicadores. Preserva protocolo mínimo e bloqueio por identificadores protegidos. Revise textos livres, arquivos externos e backups separadamente.</p>'+form('erase',select('mode',RIGHTS[3:5],title='Motivo da remoção')+field('Digite o número da ficha','confirmid')+IDENTITY+CONFIRM+REAUTH,'Remover dados desta base',ident)+'</details>'
        return out
    out+='<section><h2>Solicitações</h2>'
    if not c['requests']:
        out+='<p>Nenhuma solicitação registrada. Selecione uma ficha abaixo.</p>'
    for i,q in reversed(list(enumerate(c['requests']))):
        line=f"#{q['id']} · {q['kind']} · {q['owner']} · {q['opened'][:10]} · prazo {q['due']} · {q['status']}"
        out+='<p>'+e(line)+' '+e(q.get('resolution',''))+'</p>'
        if not c['records'].get(q['id'],{}).get('erased'):
            out+='<a href="/privacy?id='+str(int(q['id']))+'">Ver ficha e providências</a>'
        if q['status'] in STATES[:2]:
            if q['due']<s['now'][:10]:
                out+='<strong>Prazo vencido</strong>'
            out+=form('finish',f'<input type=hidden name=index value={i}>'+select('status',STATES[1:],title='Novo estado')+field('Decisão sem dados pessoais','resolution',limit=250),'Atualizar solicitação')
    out+='</section><details><summary>Retenção · revisar após '+str(c['retention'])+' dias sem atividade</summary><p>Aviso interno. Confirme obrigações legais antes de remover dados.</p>'+form('retention',field('Dias','days',c['retention'],'number')+REAUTH,'Alterar prazo')+'</details><h2>Fichas e restrições</h2>'
    for l in s['leads']:
        i=l['id']
        r=c['records'].get(str(i),{})
        if r.get('erased'):
            continue
        age=(date.fromisoformat(s['now'][:10])-date.fromisoformat((l['last'] or l['start'])[:10])).days
        status='Bloqueado' if r.get('blocked') else r.get('basis','Base a definir')
        if age>=c['retention']:
            status+=' · Revisar retenção'
        out+=f'<a class=slot href="/privacy?id={i}">#{i} · {e(l["name"])} · {e(status)}</a>'
    return out
