import http.client
import io
import re
import unittest
from urllib.parse import urlencode
import test_rota
from rota import ADMIN, TEAM, HEADER, TALK, DEAL, MEET, change, priority, transaction, ingest, initial
import planilha


class Checks(unittest.TestCase):
    setUp=test_rota.HTTP.setUp
    req=test_rota.HTTP.req
    login=test_rota.HTTP.login
    fields=test_rota.HTTP.fields

    def state(self):
        return transaction(self.path,lambda _:False)

    def form(self,i=2):
        page=self.req('/lead?id='+str(i))
        return dict(self.fields(page),version=re.search('name=version value="([^"]+)',page)[1],id=str(i))

    def send(self,form,status=303,**kw):
        return self.req('/',dict(form,**kw),status)

    def test_first(self):
        self.login('Ana')
        self.send(self.form(),op='stage',stage=TALK)
        self.send(self.form(),op='stage',stage=DEAL)
        self.send(self.form(),op='contact',channel='Mensagem',outcome='Sem resposta',note='Tentativa')
        self.login(ADMIN)
        self.send(self.form(),op='transfer',owner='Bruno',note='Teste',confirm='yes')
        self.login('Bruno')
        self.assertIn('Atraso de 15 min',self.req('/lead?id=2'))
        for _ in range(2):
            self.send(self.form(),op='contact',channel='Mensagem',note='Conversa')
        events=[r for r in self.state()['facts'] if r[0]==2 and r[3]=='first']
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][2],'Bruno')
        self.assertEqual(events[0][5:],[30,False])

    def test_unknown(self):
        s=initial()
        ingest(s,HEADER+'\n1,Teste,,a@example.invalid,Web,2027-01-11 07:00,Ana,Em negociação,\n')
        self.assertNotEqual(priority(s,s['leads'][0])[1],'Fazer primeiro contato')

    def test_parallel(self):
        self.login('Ana')
        a,b=self.form(1),self.form()
        self.send(b,op='stage',stage=TALK)
        self.send(a,op='contact',channel='Mensagem',note='Independente')
        page=self.send(b,400,op='contact',channel='Mensagem',note='Resumo <teste>')
        self.assertIn('Resumo &lt;teste&gt;',page)
        self.assertIn('rascunho',page)
        self.assertNotIn('Resumo <teste>',page)
        self.assertIn('Independente',self.req('/lead?id=1'))

    def test_transferred_draft(self):
        self.login('Ana')
        a=self.form()
        cookie=self.cookie
        self.cookie=''
        self.login(ADMIN)
        self.send(self.form(),op='transfer',owner='Bruno',note='Mudança',confirm='yes')
        self.cookie=cookie
        page=self.send(a,403,op='contact',channel='Mensagem',note='Rascunho privado')
        self.assertNotIn('Rascunho privado',page)
        self.assertNotIn('Rui Solar',page)

    def test_early(self):
        self.login('Ana')
        a=self.form(1)
        msg=dict(op='contact',channel='Reunião',note='Outra conversa')
        self.send(a,400,**msg)
        self.send(a,meeting='keep',**msg)
        self.assertTrue(self.state()['leads'][0]['appointment'])
        self.send(self.form(1),meeting='finish',**msg)
        self.assertFalse(self.state()['leads'][0]['appointment'])
        self.assertIn('Reunião antecipada',self.req('/lead?id=1'))
        b=self.form(3)
        msg.update(channel='Mensagem',done='yes')
        before=self.state()
        self.send(b,400,**msg)
        self.assertEqual(before,self.state())
        self.send(b,early='yes',**msg)
        self.assertIn('Retorno antecipado',self.req('/lead?id=3'))

    def test_mail(self):
        self.login('Ana')
        for address in ['a..b@example.invalid','a@-domain.invalid','a@domain-.invalid','.a@example.invalid','a@b','a@b_c.invalid']:
            self.send(self.fields(self.req()),400,op='create',name='Teste',mail=address)
        self.send(self.fields(self.req()),op='create',name='Teste',mail='a.b+ok@my-domain.invalid')

    def download(self,fmt):
        port=self.server.server_port
        headers={'Cookie':self.cookie,'Origin':f'http://127.0.0.1:{port}','Content-Type':'application/x-www-form-urlencoded'}
        conn=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
        try:
            conn.request('POST','/',urlencode(dict(self.fields(self.req('/manage')),op='export',format=fmt,reauth=self.pwd)),headers)
            response=conn.getresponse()
            self.assertEqual(response.status,200)
            self.assertEqual(response.getheader('Cache-Control'),'no-store')
            self.assertIn('carteira.'+fmt,response.getheader('Content-Disposition'))
            return response.read()
        finally:
            conn.close()

    def test_files(self):
        self.login(ADMIN)
        self.send(self.fields(self.req()),op='create',name='=Teste',mail='extra@example.invalid',owner='Ana')
        for fmt in ['csv','xlsx']:
            data=self.download(fmt)
            text=planilha.decode_file('file.'+fmt,data)
            self.assertIn("'=Teste" if fmt=='csv' else '=Teste',text)
            self.assertNotIn('Luz Rosa',text)
            s=initial()
            ingest(s,text)
            self.assertEqual(len(s['leads']),8)
            self.assertFalse(s['rejected'])
            self.assertIn('Exportação gerada',self.state()['audit'][-1][2])

    def test_export_rights(self):
        for user in TEAM:
            self.login(user)
            for fmt in ('xlsx','csv'):
                self.send(self.fields(self.req()),403,op='export',format=fmt)
        self.login(ADMIN)
        self.send({'csrf':'x'},403,op='export',format='csv')

    def test_sheet_limits(self):
        book=planilha.workbook([HEADER.split(',')])
        for raw in (b'',b'abc',book[:50],planilha.workbook([['a']*10])):
            with self.assertRaises(ValueError):
                planilha.decode_file('sample.xlsx',raw)
        import zipfile
        for piece in (b'<f>1</f>',b'<!DOCTYPE sample>'):
            out=io.BytesIO()
            with zipfile.ZipFile(io.BytesIO(book)) as src,zipfile.ZipFile(out,'w') as dst:
                for name in src.namelist():
                    data=src.read(name)
                    if name.endswith('sheet1.xml'):
                        data=data.replace(b'<is>',piece+b'<is>',1)
                    dst.writestr(name,data)
            with self.assertRaises(ValueError):
                planilha.decode_file('sample.xlsx',out.getvalue())

    def upload(self,data,name,status=303):
        params=dict(self.fields(self.req('/manage')),op='import',id='',csv=data)
        raw=b''
        for key,value in params.items():
            extra='; filename="'+name+'"' if key=='csv' else ''
            raw+=f'--abc\r\nContent-Disposition: form-data; name="{key}"{extra}\r\n\r\n'.encode()
            raw+=(value if isinstance(value,bytes) else value.encode())+b'\r\n'
        return self.req('/',raw+b'--abc--\r\n',status)

    def test_cross_format(self):
        import csv
        from cenario import batch
        from collections import Counter
        data=batch()
        book=planilha.workbook(csv.reader(io.StringIO(data)))
        a,b=initial(),initial()
        ingest(a,data)
        ingest(b,planilha.decode_file('batch.XLSX',book))
        self.assertEqual(a,b)
        self.assertEqual(len(a['leads']),54)
        self.assertEqual(sum(l['review'] for l in b['leads']),3)
        self.login(ADMIN)
        self.upload(book,'batch.xlsx')
        before=self.state()
        self.upload(data.encode(),'batch.csv')
        after=self.state()
        self.assertEqual(before['leads'],after['leads'])
        self.assertEqual(Counter(row[1] for row in after['report']),{'Repetido':56,'Rejeitado':4})

    def test_invalid_upload_inline(self):
        self.login(ADMIN)
        before=self.state()
        for data,name in [(b'abc','test.xlsx'),(b'abc','test.xls'),(b'"','test.csv'),(b'','test.csv')]:
            page=self.upload(data,name,400)
            self.assertIn('Importar e revisar',page)
            self.assertIn('role=alert',page)
            after=self.state()
            audit=after['control']['log']
            self.assertEqual(audit[-1][2],'Consulta de fontes')
            after['control']['log']=audit[:len(before['control']['log'])]
            self.assertEqual(before,after)

    def test_dates_shared_strings(self):
        import zipfile
        from datetime import datetime
        rows=[HEADER.split(','),['1','Sample','','x@example.invalid','Site','DATE','Ana','Novo','']]
        n=(datetime(2027,1,11)-datetime(1899,12,30)).days
        out=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(planilha.workbook(rows))) as src,zipfile.ZipFile(out,'w') as dst:
            for path in src.namelist():
                x=src.read(path).decode()
                if path.endswith('sheet1.xml'):
                    x=re.sub('<c r="F2".*?</c>',f'<c r="F2"><v>{n+0.25}</v></c>',x)
                    x=re.sub('<c r="B2".*?</c>','<c r="B2" t="s"><v>0</v></c>',x)
                dst.writestr(path,x)
            dst.writestr('xl/sharedStrings.xml',f'<sst xmlns="{planilha.NS[1:-1]}"><si><t>Sample</t></si></sst>')
        s=initial()
        ingest(s,planilha.from_excel(out.getvalue()))
        self.assertEqual(s['leads'][0]['start'],'2027-01-11T06:00')
        self.assertEqual(s['leads'][0]['name'],'Sample')

    def test_initial_commercial_conflict(self):
        import csv
        base='Sample,,pair@example.invalid,Site,2027-01-10 09:00,Ana,'
        first='101,'+base+'Novo,'
        second='102,'+base+'Em contato,2027-01-11 07:30'
        for rows in ((first,second),(second,first)):
            text=HEADER+'\n'+'\n'.join(rows)
            book=planilha.workbook(csv.reader(io.StringIO(text)))
            for content in (text,planilha.decode_file('sample.xlsx',book)):
                state=initial()
                ingest(state,content)
                lead,=state['leads']
                self.assertTrue(lead['review'])
                self.assertIn('etapa, última interação',state['report'][-1][2])
                self.assertEqual(len(lead['variants']),2)
                change(state,ADMIN,dict(op='resolve',id='1',rev='0',source=str(rows.index(second)),owner='Ana',note='Verified'))
                self.assertFalse(lead['review'])
                self.assertEqual((lead['stage'],lead['last']),(TALK,'2027-01-11T07:30'))
                self.assertEqual(priority(state,lead)[0][1].isoformat(timespec='minutes'),'2027-01-12T07:30')
                change(state,'Ana',dict(op='stage',id='1',rev='0',stage=DEAL))
                history=list(lead['history'])
                ingest(state,content)
                self.assertEqual(lead['history'],history)
                self.assertEqual(lead['stage'],DEAL)

    def test_independent_differences(self):
        row='1,Demo,,demo@example.invalid,Site,2027-01-10 09:00,Ana,Em contato,2027-01-11 07:30'
        for old,new,expected in [('Em contato','Em negociação',True),('07:30','07:00',True),
                                 ('09:00','10:00',True),('Em contato','Contato',False)]:
            state=initial()
            ingest(state,HEADER+'\n'+row+'\n'+row.replace(old,new))
            self.assertEqual(state['leads'][0]['review'],expected)
            state=initial()
            ingest(state,HEADER+'\n'+row)
            ingest(state,HEADER+'\n'+row.replace(old,new))
            lead,=state['leads']
            self.assertFalse(lead['review'])
            self.assertEqual((lead['stage'],lead['last']),(TALK,'2027-01-11T07:30'))

    def test_review_commercial_http(self):
        self.login(ADMIN)
        base='Sample,,pair@example.invalid,Site,2027-01-10 09:00,Ana,'
        data=(HEADER+'\n101,'+base+'Novo,\n102,'+base+'Em contato,2027-01-11 07:30').encode()
        self.upload(data,'sample.csv')
        page=self.req('/manage')
        self.assertIn('Divergência comercial em etapa, última interação',page)
        self.assertNotIn('Sample',self.login('Ana'))
        self.login(ADMIN)
        self.send(self.fields(self.req('/manage')),op='resolve',id='10',owner='Ana',source='0',note='Verified')
        self.login('Ana')
        page=self.req('/lead?id=10')
        self.assertIn('Conferência comercial',page)
        self.assertIn('12/01/2027 07:30',page)
        self.assertIn('Responsável · Ana · Em contato',page)

    def test_commercial_only_after_channel_correction(self):
        self.login(ADMIN)
        first='101,Sample,,old@example.invalid,Site,2027-01-10 09:00,Ana,'
        self.upload((HEADER+'\n'+first+'Novo,').encode(),'first.csv')
        self.send(self.form(10),op='edit',name='Corrected',mail='new@example.invalid',note='Correction')
        self.upload((HEADER+'\n'+first+'Em contato,2027-01-11 07:30').encode(),'second.csv')
        page=self.req('/manage')
        self.assertIn('name=contacts',page)
        self.assertIn('name=commercial',page)
        self.send(self.fields(page),op='resolve',id='10',owner='Ana',source='2',commercial='yes',note='Verified')
        lead=self.state()['leads'][9]
        self.assertEqual((lead['stage'],lead['last'],lead['name'],lead['mail']),
                         (TALK,'2027-01-11T07:30','Corrected','new@example.invalid'))


class CombinedScenarios(unittest.TestCase):
    def setUp(self):
        self.state=initial()
        ingest(self.state,HEADER+'\n1,Sample,,sample@example.invalid,Site,2027-01-11 07:55,Ana,Novo,')
        self.lead=self.state['leads'][0]
        self.contact(follow='2027-01-11T09:00',reason='Send link')

    def apply(self,op,actor='Ana',**fields):
        change(self.state,actor,dict(id='1',rev=str(self.state['rev']),op=op,**fields))

    def contact(self,actor='Ana',**fields):
        self.apply('contact',actor,channel='Mensagem',note='Sample',**fields)

    def test_retry_around_meeting(self):
        from rota import next_step, overdue
        self.apply('stage',stage=MEET,when='2027-01-11T09:10')
        self.state['now']='2027-01-11T08:59'
        self.contact(outcome='Sem resposta')
        self.assertEqual(priority(self.state,self.lead)[1],'Retorno combinado')
        self.state['now']='2027-01-11T09:05'
        self.assertIn('09:10',next_step(self.state,self.lead))
        self.contact(outcome='Sem resposta')
        self.assertTrue(overdue(self.state,self.lead))
        self.assertEqual(priority(self.state,self.lead)[1],'Preparar reunião')
        self.assertIn('09:00',next_step(self.state,self.lead))

    def test_callback_breakdown_after_handoff(self):
        from app import screen
        self.state['now']='2027-01-12T08:00'
        self.apply('transfer',ADMIN,owner='Bruno',confirm='yes',note='Handoff')
        self.contact('Bruno',done='yes')
        for day,owner,expected in [('2027-01-11','Ana',True),('2027-01-12','Bruno',False)]:
            html=screen(self.state,ADMIN,'token','/insights',dict(start=day,end=day,seller=owner))
            self.assertEqual('Promessas cumpridas no prazo · 0/1' in html,expected)
            self.assertEqual('Retornos concluídos em atraso · 1' in html,expected)

    def test_callback_retry_expires(self):
        from rota import overdue
        self.state['now']='2027-01-11T09:05'
        self.contact(outcome='Sem resposta')
        self.assertTrue(overdue(self.state,self.lead))
        self.assertEqual(priority(self.state,self.lead)[1],'Aguardar nova tentativa')
        self.state['now']='2027-01-11T09:35'
        self.assertEqual(priority(self.state,self.lead)[1],'Retomar contato')
