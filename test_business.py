import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import datetime
from app import screen
from rota import initial, change, transaction, ADMIN, CLOCK, DEFAULT, LOST, priority
from business import deadline, elapsed, policy, grade, critical, forgotten


class Commercial(unittest.TestCase):
    def setUp(self):
        self.s=initial()
        self.create=dict(op='create',name='Teste',mail='teste@example.invalid',phone='10900000099',origin='<teste>',owner='Bruno',rev='0')
        change(self.s,'Ana',self.create)
        self.l=self.s['leads'][0]
        self.msg=dict(op='contact',channel='Ligação',note='Teste',id='1',rev='0')
        self.conf=dict(op='settings',first='Agenda',now=CLOCK,rev='0',**DEFAULT,**policy(self.s))
        self.conf.update(mode='Expediente',day0='yes',day4='yes')

    def test_schedule(self):
        change(self.s,ADMIN,self.conf)
        a=datetime(2027,1,8,17,55)
        b=datetime(2027,1,11,8,10)
        r=policy(self.s)
        self.assertEqual(deadline(a,15,r),b)
        self.assertEqual(elapsed(a,b,r),15)
        self.assertEqual(deadline(datetime(2027,1,9),10,r),b)

    def test_access(self):
        self.assertEqual(self.l['owner'],'Ana')
        with self.assertRaises(ValueError):
            change(self.s,'Bruno',self.create)
        with self.assertRaises(PermissionError):
            screen(self.s,'Ana','','/insights',{})
        with self.assertRaises(PermissionError):
            change(self.s,'Ana',self.conf)
        with self.assertRaises(ValueError):
            change(self.s,ADMIN,dict(self.conf,excellent=85))

    def test_attempt(self):
        change(self.s,'Ana',dict(self.msg,outcome='Sem resposta'))
        self.assertFalse(self.l['last'])
        self.s['now']='2027-01-11T09:15'
        self.assertTrue(critical(self.s,self.l,priority(self.s,self.l)[0][1]))
        change(self.s,'Ana',self.msg)
        self.assertEqual(self.s['facts'][-1][-2:],[75,False])
        self.s['now']='2027-01-13T09:15'
        self.assertTrue(forgotten(self.s,self.l))

    def test_period_and_loss(self):
        cmd=dict(op='stage',id='1',stage=LOST,confirm='yes',rev='0')
        with self.assertRaises(ValueError):
            change(self.s,'Ana',cmd)
        change(self.s,'Ana',dict(cmd,loss='Preço'))
        view=lambda **p:screen(self.s,ADMIN,'','/insights',p)
        self.assertIn('Preço',view())
        self.assertIn('&lt;teste&gt;',view())
        self.assertNotIn('Preço',view(seller='Bruno'))
        self.assertNotIn('Preço',view(end='2027-01-10'))

    def test_grades(self):
        self.assertEqual([grade(100,n,policy(self.s)) for n in (95,85,70,69)],['Excelente','Bom','Regular','Ruim'])
        self.assertEqual(grade(1,1,policy(self.s)),'Dados insuficientes')

    def test_persistence(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as d:
            db=Path(d)/'crm.db'
            for i,p in enumerate([self.create,self.conf,dict(self.msg,follow='2027-01-11T10:00',reason='Teste'),dict(self.msg,done='yes',early='yes')]):
                transaction(db,lambda s:change(s,ADMIN if i==1 else 'Ana',dict(p,rev=str(i))))
            s=transaction(db,lambda s:False)
            self.assertEqual(s['policy']['days'],[0,4])
            self.assertEqual([f[3] for f in s['facts']],['contact','first','contact','returned'])
            self.assertTrue(s['facts'][-1][-1])
