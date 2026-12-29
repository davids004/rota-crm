import unittest
import tempfile
import threading
import http.client
from urllib.parse import urlencode
from app import *


class Rules(unittest.TestCase):
    def setUp(self):
        self.s = initial()
        seed(self.s)

    def test_dates(self):
        self.assertEqual(date('11/01/27 8h00'), CLOCK)
        with self.assertRaises(ValueError):
            date('31/02/2027')
        row = ['1','Exemplo','+55 (11) 98765-4321','erro','Site','11/01/2027','ANA','Contato','10/01/2027']
        v,issues = parse(row,CLOCK)
        self.assertEqual((v['last'],v['phone'],v['mail']),('','11987654321',''))
        row[5]='12/01/2027'
        with self.assertRaises(ValueError):
            parse(row,CLOCK)

    def test_conflict(self):
        l = self.s['leads'][7]
        self.assertTrue(l['review'])
        self.assertEqual(suggestion(l)['owner'],'Ana')
        with self.assertRaises(PermissionError):
            visible(self.s,'Ana','8')
        change(self.s,ADMIN,dict(op='resolve',source='0',owner='Carla',id='8',rev='0',note='Confirmado'))
        ingest(self.s,(BASE/'demo.csv').read_text(encoding='utf8'))
        self.assertEqual(visible(self.s,'Carla','8')['owner'],'Carla')
        self.assertEqual(len(l['variants']),2)

    def test_order(self):
        a,b = self.s['leads'][:2]
        self.assertLess(priority(self.s,a)[0],priority(self.s,b)[0])
        self.s['first']='Novos'
        self.assertGreater(priority(self.s,a)[0],priority(self.s,b)[0])
        a['appointment']=''
        self.assertEqual(priority(self.s,a)[3],'Revisar')

    def test_rollback(self):
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            path=Path(d)/'test.db'
            transaction(path,seed)
            with self.assertRaises(csv.Error):
                transaction(path,lambda s:ingest(s,HEADER+'\n2,X,,x@example.invalid,Site,11/01/2027,Ana,Novo,\n"'))
            self.assertFalse(transaction(path,lambda s:False)['leads'][1]['review'])


class HTTP(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(dir=BASE)
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'test.db'
        transaction(self.path,seed)
        self.pwd=secrets.token_hex()
        digest=password(self.pwd,'test')
        self.server=serve(self.path,{u:('test',digest) for u in TEAM+[ADMIN]},'Teste',0)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever,args=(0.02,),daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.cookie=''

    def req(self,path='/',data=None,status=200,origin=None):
        port=self.server.server_port
        c=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
        headers={'Cookie':self.cookie,'Origin':origin or f'http://127.0.0.1:{port}'}
        if isinstance(data,dict):
            data=urlencode(data)
            headers['Content-Type']='application/x-www-form-urlencoded'
        elif data:
            headers['Content-Type']='multipart/form-data; boundary=abc'
        c.request('GET' if data is None else 'POST',path,data,headers)
        r=c.getresponse()
        self.location=r.getheader('Location')
        html=r.read().decode()
        if r.getheader('Set-Cookie'):
            self.flags=r.getheader('Set-Cookie')
            self.cookie=r.getheader('Set-Cookie').split(';')[0]
        c.close()
        self.assertEqual(r.status,status,html[:100])
        return html

    def login(self,user):
        self.req('/login',dict(user=user,pwd=self.pwd),303)
        return self.req()

    def fields(self,page):
        return dict(re.findall(r'name=(csrf|rev) value="([^"]+)"',page))

    def test_ana(self):
        start=time.monotonic()
        self.assertIn('Entrar',self.req())
        page=self.login('Ana')
        for term in ['Lia Aurora','Preparar reunião','08:10','Rui Solar','Fazer primeiro contato','Atraso de 15 min']:
            self.assertIn(term,page)
        self.assertNotIn('Caio Lua',page)
        elapsed=time.monotonic()-start
        print('Login + fila HTTP %.3fs'%elapsed)
        self.assertLess(elapsed,60)
        self.req('/lead?id=6',status=403)
        self.req('/settings',status=403)
        fields=self.fields(page)
        self.req('/',dict(**fields,op='transfer',confirm='yes',id='1',owner='Carla',note='teste'),403)
        self.req('/',dict(op='contact'),403)
        self.req('/',fields,403,'http://example.invalid')
        data=dict(**fields,op='contact',id='2',channel='Mensagem',note='<script>alert(1)</script>')
        self.req('/',data,303)
        self.req('/',data,400)
        detail=self.req('/lead?id=2')
        self.assertIn('&lt;script&gt;',detail)
        self.assertIn('Em contato',detail)
        self.assertIn('12/01/2027 08:00',detail)

    def test_transfer(self):
        self.login('Ana')
        self.req('/',dict(**self.fields(self.req('/lead?id=1')),op='contact',id='1',channel='Reunião',meeting='finish',note='Apresentado'),303)
        page=self.login(ADMIN)
        self.req('/',dict(**self.fields(page),op='transfer',confirm='yes',id='1',owner='Bruno',note='Férias'),303)
        self.login('Ana')
        self.req('/lead?id=1',status=403)
        self.login('Bruno')
        detail=self.req('/lead?id=1')
        self.assertIn('Apresentado',detail)
        self.assertIn('Ana → Bruno',detail)
        self.req('/',dict(**self.fields(detail),op='stage',id='1',stage=WON,confirm='yes'),303)
        self.assertNotIn('Lia Aurora',self.req())
        self.assertIn('Lia Aurora',self.req('/all'))
        s=transaction(self.path,lambda s:False)
        self.assertEqual(s['leads'][0]['owner'],'Bruno')

    def test_file(self):
        self.login(ADMIN)
        for expected in ['Aceito 1','Repetido 1']:
            fields=dict(**self.fields(self.req('/manage')),op='import',csv=HEADER+'\n100,Demo,11912345678,d@example.invalid,Site,2027-01-11 07:00,Bruno,Novo,\n')
            parts=[]
            for k,v in fields.items():
                extra='; filename="demo.csv"' if k=='csv' else ''
                parts.append(f'--abc\r\nContent-Disposition: form-data; name="{k}"{extra}\r\n\r\n{v}\r\n')
            self.req('/',(''.join(parts)+'--abc--\r\n').encode(),303)
            self.assertIn(expected,self.req('/manage'))
        p=self.fields(self.req('/settings'))
        self.req('/',dict(**p,op='settings',now='2027-01-11T10:30',first='Novos',**DEFAULT),303)
        self.assertIn('10:30',self.req())

    def test_review(self):
        self.login(ADMIN)
        page=self.req('/manage')
        self.assertIn('Sugestão · Ana',page)
        self.req('/',dict(**self.fields(page),op='resolve',id='8',source='0',owner='Carla',note='Conferido'),303)
        self.assertIn('Ivo Céu',self.req('/?seller=Carla'))
        self.assertNotIn('Ivo Céu',self.req('/?seller=Ana'))
        self.login('Carla')
        self.assertIn('Conferido',self.req('/lead?id=8'))
        self.req('/',dict(**self.fields(self.req()),op='contact',id='1',channel='Ligação',note='Teste'),403)

    def test_session(self):
        page=self.login('Ana')
        self.assertIn('HttpOnly',self.flags)
        self.assertIn('SameSite=Strict',self.flags)
        sid=self.cookie
        self.req('/',dict(**self.fields(page),op='logout'),303)
        self.cookie=sid
        self.assertIn('Entrar',self.req())
        self.req('/login',dict(user='Ana',pwd='x'*129),400)
        for i in range(8):
            self.req('/login',dict(user='Ana',pwd='errada'),403)
        self.req('/login',dict(user='Ana',pwd=self.pwd),429)

    def test_malformed(self):
        self.login(ADMIN)
        self.req('/',b'--abc\r\ninvalid',400)
        self.req('/?q='+'x'*4097,status=400)
        self.req('/',dict(op='stage',stage='x'*13000),400)
        self.assertIn('Por onde começar',self.req())

    def test_confirm(self):
        p=self.fields(self.login(ADMIN))
        self.req('/',dict(**p,op='stage',id='1',stage=LOST),400)
        self.req('/',dict(**p,op='transfer',id='1',owner='Carla',note='Teste'),400)
        self.assertIn('Lia Aurora',self.req('/?seller=Ana'))



    def test_agenda_team(self):
        page=self.login('Ana')
        self.req('/team',status=403)
        self.assertIn('Apresentar opções',self.req('/agenda'))
        self.assertIn('Também urgente',page)
        self.login(ADMIN)
        self.assertIn('seller=Ana&amp;stage=Novo',self.req('/team'))
        selection=self.req('/all?seller=Ana&stage=Novo')
        self.assertIn('Rui Solar',selection)
        self.assertNotIn('Lia Aurora',selection)

    def test_callback(self):
        fields=self.fields(self.login('Ana'))
        data=dict(**fields,op='contact',id='2',channel='Mensagem',note='Combinado')
        self.req('/',dict(**data,follow=CLOCK,reason='Hoje'),400)
        self.req('/',dict(**data,follow='2027-01-11T08:05'),400)
        self.req('/',dict(**data,follow='2027-01-11T08:05',reason='<b>Condições</b>'),303)
        self.assertIn('&lt;b&gt;Condições',self.req('/agenda'))
        page=self.login(ADMIN)
        self.req('/',dict(**self.fields(page),op='transfer',confirm='yes',id='2',owner='Carla',note='Troca'),303)
        self.login('Ana')
        self.assertNotIn('Rui Solar',self.req('/agenda'))
        self.login('Carla')
        self.assertIn('Rui Solar',self.req('/agenda'))
        self.req('/',dict(**self.fields(self.req()),op='contact',id='2',channel='Mensagem',note='Feito',done='yes',early='yes'),303)
        self.assertNotIn('Rui Solar',self.req('/agenda'))
        self.assertIn('Retorno concluído',self.req('/lead?id=2'))

    def test_meeting_and_callback(self):
        s=initial()
        seed(s)
        lead=s['leads'][0]
        change(s,'Ana',dict(op='contact',channel='Mensagem',note='Confirmado',id='1',
                            follow='2027-01-11T08:04',reason='Enviar link',rev='0'))
        self.assertEqual(lead['appointment'],'2027-01-11T08:10')
        s['now']='2027-01-11T08:05'
        self.assertEqual(priority(s,lead)[1],'Retomar contato')
        change(s,'Ana',dict(op='stage',id='1',stage=WON,confirm='yes',rev='0'))
        self.assertFalse(lead['follow'] or lead['appointment'])
        self.assertIn('cancelado',lead['history'][-1][-1])


    def test_idle(self):
        self.login('Ana')
        key=self.cookie.split('=',1)[1]
        user,token,expires,_=self.server.sessions[key]
        self.server.sessions[key]=(user,token,expires,0)
        self.assertIn('Entrar',self.req())
        self.assertNotIn(key,self.server.sessions)

    def test_preconnect(self):
        import socket
        with socket.create_connection(self.server.server_address,timeout=2):
            self.assertIn('Entrar',self.req())


    def test_name_only_recovery(self):
        self.login('Ana')
        args=dict(self.fields(self.req('/new')),op='create',name='Teste "<tag>',origin='Site')
        page=self.req('/',args,400)
        self.assertIn('Informe um telefone com DDD ou um e-mail válido',page)
        self.assertIn('value="Teste &quot;&lt;tag&gt;"',page)
        self.assertIn('value="Site"',page)
        self.assertNotIn('formato do arquivo',page)
        self.assertEqual(self.fields(page),self.fields(self.req('/new')))
        self.req('/',dict(args,mail='novo@example.invalid'),303)
        self.assertIn('Ficha do cliente',self.req(self.location))
        args.update(self.fields(self.req('/new')),mail='novo@example.invalid')
        self.assertIn('já estar cadastrado',self.req('/',args,400))

    def test_edit_reopen(self):
        self.login('Ana')
        old=transaction(self.path,lambda _:False)['leads'][0]
        args=dict(self.fields(self.req('/edit?id=1')),op='edit',id='1',name='Cenário Azul',owner='Bruno',
                  phone='11900000123',mail='azul@example.invalid',origin='Site',note='Revisão')
        self.req('/',args,303)
        self.req('/',dict(args,name='Conflito'),400)
        lead=transaction(self.path,lambda _:False)['leads'][0]
        for field in ('owner','stage','appointment','start','last'):
            self.assertEqual(old[field],lead[field])
        self.assertIn('Revisão',lead['history'][-1][2])
        self.assertEqual(lead['variants'][:-1],old['variants'])
        for query in ('cenario','AZUL@EXAMPLE','(11) 90000-0123'):
            self.assertIn('Cenário Azul',self.req('/all?'+urlencode(dict(q=query))))
        self.login('Bruno')
        self.req('/edit?id=1',status=403)
        args.update(self.fields(self.req('/')))
        self.req('/',args,403)
        self.assertNotIn('Cenário Azul',self.req('/all?q=cenario'))

    def test_form_retry(self):
        self.login('Ana')
        args=dict(self.fields(self.req('/lead?id=1')),id='1',op='contact',channel='Ligação',
                  note='</textarea><script>teste</script>',reason='Teste "A"')
        page=self.req('/',args,400)
        self.assertIn('Informe horário e motivo juntos',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertNotIn('<script>',page)
        self.assertIn('value="Teste &quot;A&quot;"',page)
        self.assertIn('<option selected>Ligação',page)
        self.req('/',dict(args,follow='2027-01-11T11:00'),303)

    def test_rules_retry(self):
        self.login(ADMIN)
        args=dict(self.fields(self.req('/settings')),op='settings',now=CLOCK,first='Novos',simulate='yes',**DEFAULT)
        page=self.req('/',dict(args,**{NEW:'800','unit_'+NEW:'horas'}),400)
        self.assertIn('value="800"',page)
        self.assertIn('atendimentos afetados',self.req('/',args))

    def test_private_search(self):
        page=self.login('Ana')
        self.assertIn('class=filters method=post',page)
        data=dict(self.fields(page),op='search',q='demo0@example.invalid',seller='Bruno')
        self.assertIn('Lia Aurora',self.req('/all',data))
        self.assertIsNone(self.location)
        self.assertNotIn('Caio Lua',self.req('/all',dict(data,q='Caio')))
        self.req('/all',dict(data,csrf='wrong'),403)

    def test_clash_and_capacity(self):
        page=self.login('Ana')
        self.assertNotIn('Conflito de horário',page)
        self.req('/',dict(self.fields(page),op='stage',id='2',stage=MEET,when='2027-01-11T08:10'),303)
        self.assertIn('Conflito de horário',self.req('/agenda?q=Lia'))
        self.assertIn('Conflito de horário',self.req('/lead?id=1'))
        self.login('Bruno')
        self.assertNotIn('Conflito de horário',self.req('/agenda'))
        self.login(ADMIN)
        self.assertIn('Conflito de horário',self.req('/team'))
        args=dict(self.fields(self.req('/settings')),op='settings',first='Agenda',now=CLOCK,**DEFAULT,**policy(initial()))
        args.update(day0='yes',capacity='2')
        args.pop('days')
        self.assertIn('avaliar apoio',self.req('/',dict(args,simulate='yes')))
        self.assertNotIn('Avaliar apoio',self.req('/team'))
        self.req('/',args,303)
        self.assertIn('Avaliar apoio',self.req('/team'))

    def test_two_writers(self):
        from concurrent.futures import ThreadPoolExecutor
        rev=self.fields(self.login('Ana'))['rev']
        barrier=threading.Barrier(2)
        def attempt(i):
            barrier.wait(timeout=5)
            cmd=dict(op='contact',id='2',channel='Mensagem',note='Tentativa '+str(i),rev=rev)
            try:
                transaction(self.path,lambda s:change(s,'Ana',cmd))
                return True
            except ValueError as err:
                self.assertIn('outra tela',str(err))
                return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt,[1,2])),1)
        self.assertEqual(transaction(self.path,lambda _:False)['rev'],int(rev)+1)

    def test_guidance_and_log(self):
        self.login('Ana')
        page=self.req('/lead?id=2')
        data=dict(self.fields(page),op='contact',id='2',channel='Ligação',note='Teste')
        self.req('/',dict(data,outcome='Sem resposta'),303)
        page=self.req(self.location)
        self.assertIn('O prazo original foi mantido',page)
        self.assertIn('07:45',page)
        self.assertIn('Por que a prioridade mudou? (1)',page)
        self.assertIn('Tentativa · Sem resposta',page)
        self.assertIn('08:30',page)
        data.update(self.fields(page))
        self.req('/',dict(data,follow='2027-01-11T12:00',reason='<teste>'),303)
        page=self.req(self.location)
        self.assertIn('Por que a prioridade mudou? (2)',page)
        self.assertIn('Retorno combinado · Ana',page)
        self.assertIn('12:00',page)
        self.assertNotIn('<teste>',page)
        self.assertIn('&lt;teste&gt;',page)
        self.assertNotIn('O prazo original foi mantido',page)
        self.login('Bruno')
        self.req('/lead?id=2',status=403)

    def test_priority_clock(self):
        self.login(ADMIN)
        args=dict(self.fields(self.req('/settings')),op='settings',first='Agenda',now='2027-01-11T09:00',**DEFAULT)
        self.req('/',dict(args,simulate='yes'))
        self.assertNotIn('Relógio avançado',self.req('/lead?id=2'))
        self.req('/',args,303)
        page=self.req('/lead?id=2')
        self.assertIn('Relógio avançado',page)
        self.assertIn('(crítico)',page)
        args.update(self.fields(page))
        self.req('/',args,303)
        self.assertEqual(self.req('/lead?id=2').count('Relógio avançado'),1)

    def test_after_meeting(self):
        self.login('Ana')
        page=self.req('/lead?id=1')
        self.req('/',dict(self.fields(page),op='contact',id='1',channel='Reunião',meeting='finish',note='Teste'),303)
        page=self.req(self.location)
        self.assertIn('Confirme a decisão',page)
        self.req('/',dict(self.fields(page),op='stage',id='1',stage=WON,confirm='yes'),303)
        page=self.req(self.location)
        self.assertIn('Fora da fila',page)
        self.assertNotIn('Próximo passo',page)

    def test_notices(self):
        page=self.login('Ana')
        self.assertIn('data-home="1"',page)
        self.assertIn('id=badge>3',page)
        self.assertIn('Janela de alerta · 66%',page)
        self.assertIn('Prazo consumido · 100%',page)
        self.assertNotIn('Caio Lua',page)
        self.assertIn('data-home="0"',self.req('/new'))
        week_page=self.req('/agenda')
        self.assertIn('Próximos 7 dias',week_page)
        self.assertIn('Dom · 17/01',week_page)
        self.assertNotIn('Lia Aurora',self.login('Bruno'))

    def test_notices_escaping(self):
        self.login('Ana')
        page=self.req('/edit?id=1')
        self.req('/',dict(self.fields(page),op='edit',id='1',name='<svg onload=alert(1)>',
                          mail='alert@example.invalid',note='Teste'),303)
        page=self.req('/')
        self.assertNotIn('<svg onload=',page)
        self.assertIn('&lt;svg onload=alert(1)&gt;',page)
        self.assertNotEqual(re.search(r'<script nonce="([^"]+)',page)[1],
                            re.search(r'<script nonce="([^"]+)',self.req('/'))[1])

    def test_business_http(self):
        self.login('Ana')
        self.req('/insights',status=403)
        p=self.fields(self.req('/new'))
        self.req('/',dict(**p,op='create',name='Cenário',mail='scenario@example.invalid',origin='Teste'),303)
        ident=self.location.split('id=')[-1]
        page=self.req(self.location)
        self.assertIn('Cenário',page)
        for result in ('Sem resposta','Contato efetivo'):
            self.req('/',dict(**self.fields(page),op='contact',note='Simulação',channel='Mensagem',outcome=result,id=ident),303)
            page=self.req(self.location)
        self.login(ADMIN)
        page=self.req('/settings')
        p=dict(**self.fields(page),op='settings',now=CLOCK,first='Agenda',**DEFAULT)
        p.update(mode='Expediente',day0='yes',opening='08:00',closing='18:00',sample='1',
                 excellent='95',good='85',regular='70',critical='60',forgotten='48')
        self.assertIn('Críticos de',self.req('/',dict(p,simulate='yes')))
        self.req('/',p,303)
        self.assertIn('Excelente',self.req('/insights?seller=Ana'))
        self.assertNotIn('Cenário',self.req('/insights?seller=Bruno'))
        self.req('/insights?start=2027-01-12',status=400)

    def test_settings_preview(self):
        self.login(ADMIN)
        args=dict(**self.fields(self.req('/settings')),op='settings',first='Novos',now=CLOCK,**DEFAULT)
        args[NEW]='45'
        args['unit_'+TALK]='horas'
        args[TALK]='12'
        before=transaction(self.path,lambda _:False)
        page=self.req('/',dict(**args,simulate='yes'))
        self.assertIn('Urgentes de 4 para 3',page)
        self.assertIn('Atrasados de 3 para 2',page)
        self.assertEqual(before,transaction(self.path,lambda _:False))
        self.req('/',args,303)
        self.assertEqual(transaction(self.path,lambda _:False)['limits'][TALK],720)
        self.assertIn('Prioridade · Novos',self.req('/settings'))
        args.update(self.fields(self.req('/settings')))
        args[TALK]='721'
        self.req('/',args,400)

    def test_import_rights(self):
        page=self.login('Ana')
        for path in ['/settings','/manage','/team']:
            self.req(path,status=403)
        for op in ('settings','resolve','import','transfer'):
            self.req('/',dict(**self.fields(page),op=op),403)
        self.assertNotIn('Importar e revisar',page)

    def test_manager_views(self):
        self.req('/login',dict(user=ADMIN,pwd=self.pwd),303)
        self.assertEqual(self.location,'/team')
        self.assertIn('Gestão comercial',self.req('/team'))
        self.assertIn('Responsável · Ana · Em 10 min',self.req())
        self.assertNotIn('Atender agora',self.req())
        self.assertIn('Cadastro #1 · Responsável exclusivo Ana',re.sub('<[^>]+>', '',self.req('/lead?id=1')))
        self.assertIn('Rui Solar',self.req('/?late=1&seller=Ana'))
        self.assertNotIn('Lia Aurora',self.req('/?late=1&seller=Ana'))

    def test_demo_inventory(self):
        s=transaction(self.path,lambda _:False)
        self.assertEqual(len(s['leads']),9)
        self.assertEqual(len(s['sources']),10)
        self.assertEqual(len(s['rejected']),1)
        self.assertEqual(sum(l['review'] for l in s['leads']),2)
        self.assertEqual([l['id'] for l in s['leads'] if l['name']=='Lia Aurora'],[1])
        for l in s['leads']:
            self.assertEqual(l['mail'],l['variants'][0]['raw'][3])
            self.assertEqual(l['owner'],l['variants'][0]['raw'][6])
            viewers=[]
            for seller in TEAM:
                if l['name'] in screen(s,seller,'','/all',{}):
                    viewers.append(seller)
            self.assertEqual(viewers,[] if l['review'] else [l['owner']])

    def test_visible_links(self):
        from html import unescape
        for actor in TEAM+[ADMIN]:
            self.login(actor)
            todo=['/']
            visited=set()
            while todo:
                url=todo.pop()
                if url in visited:
                    continue
                visited.add(url)
                html=self.req(url)
                self.assertNotIn('Entre na sua carteira',html)
                for target in re.findall(r'<a [^>]*href="([^"]+)"',html):
                    target=unescape(target).split('#')[0]
                    self.assertTrue(target.startswith('/') and not target.startswith('//'))
                    if target not in visited:
                        todo.append(target)
            self.assertEqual('/manage' in visited,actor==ADMIN)
            self.assertEqual('/settings' in visited,actor==ADMIN)
            print(actor,len(visited),'rotas navegadas')


class ImportCases(unittest.TestCase):
    def test_sixty(self):
        from cenario import batch
        s=initial()
        ingest(s,batch())
        self.assertEqual(len(s['report']),60)
        self.assertEqual(len(s['leads']),54)
        self.assertEqual(sum(l['review'] for l in s['leads']),3)
        pairs=[l for l in s['leads'] if len(l['variants'])==2]
        self.assertEqual(len(pairs),2)
        for l in pairs:
            ident=str(l['id'])
            change(s,ADMIN,dict(op='resolve',source='0',owner='Ana',id=ident,rev='0',note='Validação'))
            change(s,'Ana',dict(op='stage',id=ident,stage=DEAL,rev='0'))
            change(s,ADMIN,dict(op='transfer',confirm='yes',owner='Carla',id=ident,rev='0',note='Troca'))
            with self.assertRaises(PermissionError):
                visible(s,'Ana',ident)
        before=json.dumps(s['leads'])
        ingest(s,batch())
        self.assertEqual(before,json.dumps(s['leads']))
        self.assertEqual(Counter(row[1] for row in s['report']),{'Repetido':56,'Rejeitado':4})
        for l in s['leads']:
            if not l['review'] and l['stage'] not in CLOSED:
                priority(s,l)

    def test_changed(self):
        s=initial()
        seed(s)
        l=s['leads'][0]
        row=l['variants'][0]['raw'].copy()
        row[4]='Evento'
        ingest(s,HEADER+'\n'+','.join(row))
        self.assertFalse(l.get('pending'))
        row[6]='Carla'
        ingest(s,HEADER+'\n'+','.join(row))
        self.assertTrue(l['pending'])
        self.assertIs(visible(s,'Ana','1'),l)
        with self.assertRaises(ValueError):
            change(s,ADMIN,dict(op='resolve',rev='0',id='1',owner='Carla',source='2',note='Teste'))
        change(s,ADMIN,dict(op='resolve',rev='0',id='1',owner='Ana',source='0',note='Teste'))
        self.assertEqual(l['stage'],MEET)
        self.assertEqual(l['appointment'],'2027-01-11T08:10')
        self.assertEqual(len(l['variants']),3)

    def test_precision_and_limits(self):
        s=initial()
        row='1,Teste,900000000,a@example.invalid,Site,10/01/2027,Ana,Novo,'
        ingest(s,HEADER+'\n'+row)
        l=s['leads'][0]
        self.assertIn('sem hora',shown(l,'start'))
        self.assertIn('sem hora',l['history'][0][2])
        self.assertIn('sem hora',s['report'][0][2])
        self.assertFalse(l['phone'])
        ingest(s,HEADER+'\n'+row.replace('Teste','x'*255))
        self.assertEqual(s['report'][0][1],'Rejeitado')
        with self.assertRaises(ValueError):
            date('9999-12-31T23:59')

    def test_distinct(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(dir=BASE) as d:
            file=Path(d)/'users.json'
            value=secrets.token_hex()
            for inputs in ([value,value,value],['x'*129],['x'*9]):
                with patch('app.getpass',side_effect=inputs),self.assertRaises(ValueError):
                    setup(file)
                self.assertFalse(file.exists())
