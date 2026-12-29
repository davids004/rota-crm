"""Cenário fictício. Não contém cópias de linhas do anexo."""
from collections import Counter
from rota import *


def batch():
    lines = [HEADER]
    for i in range(1,61):
        identity = {45:4,16:15}.get(i,i)
        mail = f'perfil{identity}@example.invalid'
        phone = '11900000000' if i==1 else ''
        owner = TEAM[i%3]
        entered = {2:'10/01/2027',3:'10/01/2027 07:30',4:'10/01/27 7h30',
                   5:'2027-01-10T12:30',6:'2027-01-10 12:00:00',7:'31/02/2027',
                   8:'2027-01-12',9:'',16:'10/01/27 11h30',45:'11/01/27 7h45'}.get(i,'2027-01-09 08:00')
        last = {4:'10/01/2027 15:00',15:'10/01/2027 16:00',10:'2027-01-12',
                11:'2027-01-01',12:'10/01/2027',13:'31/02/2027'}.get(i,'')
        if i==14:
            owner=''
        if i==17:
            mail='invalido'
        if i==18:
            phone='1234567'
        if i==19:
            phone='+55 (11) 90000-0019'
            mail='sem-arroba'
        stage = (STAGES+['novo','NOVO','em contato','reuniao agendada','Reunião marcada',
                         'ganho','perdido','Contato','Perdeu','aguardando retorno'])[i%17]
        lines.append(','.join([str(i),f'Pessoa fictícia {identity}',phone,mail,'Site',entered,owner,stage,last]))
    return '\n'.join(lines)


def summary(s):
    print('Cadastros',len(s['leads']),'Revisões',sum(l['review'] for l in s['leads']))
    print(dict(Counter(r[1] for r in s['report'])))
    for reason,n in Counter(reason for _,_,msg in s['report'] for reason in msg.split(' · ')).items():
        print(n,reason)


if __name__=='__main__':
    state=initial()
    ingest(state,batch())
    summary(state)
