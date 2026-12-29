"""Persistência SQLite v1. Somente o adaptador conhece o formato legado."""
import json
import sqlite3
from pathlib import Path
from datetime import datetime
from contextlib import closing

DDL = """
CREATE TABLE users(name TEXT PRIMARY KEY, role TEXT NOT NULL CHECK(role IN ('seller','manager')));
CREATE TABLE settings(id INTEGER PRIMARY KEY CHECK(id=1), clock TEXT, precedence TEXT, revision INTEGER);
CREATE TABLE deadlines(stage TEXT PRIMARY KEY, minutes INTEGER CHECK(minutes BETWEEN 1 AND 43200));
CREATE TABLE leads(id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT, mail TEXT, start TEXT,
 last TEXT, owner TEXT REFERENCES users, stage TEXT NOT NULL, origin TEXT, review INTEGER NOT NULL,
 edited INTEGER NOT NULL, pending INTEGER, manual_last INTEGER, CHECK(owner IS NOT NULL OR review=1));
CREATE INDEX portfolio ON leads(owner,stage);
CREATE TABLE schedule(lead INTEGER REFERENCES leads, kind TEXT CHECK(kind IN ('meeting','callback')),
 due TEXT, reason TEXT, PRIMARY KEY(lead,kind));
CREATE INDEX agenda ON schedule(due);
CREATE TABLE events(id INTEGER PRIMARY KEY, lead INTEGER REFERENCES leads, stamp TEXT,
 actor TEXT REFERENCES users, kind TEXT, description TEXT NOT NULL);
CREATE INDEX timeline ON events(lead,id);
CREATE TABLE sources(id INTEGER PRIMARY KEY, lead INTEGER REFERENCES leads, original TEXT UNIQUE, normalized TEXT);
CREATE TABLE rejected(id INTEGER PRIMARY KEY, original TEXT);
CREATE TABLE report(line INTEGER PRIMARY KEY, result TEXT, reason TEXT);
CREATE TABLE audit(id INTEGER PRIMARY KEY, stamp TEXT, actor TEXT REFERENCES users, description TEXT, lead INTEGER REFERENCES leads);
"""

def create(db, sellers, manager):
    for stmt in DDL.split(';'):
        if stmt.strip():
            db.execute(stmt)
    db.executemany('INSERT INTO users VALUES(?,?)', [(x,'seller') for x in sellers]+[(manager,'manager')])
    db.execute('PRAGMA user_version=1')


def load(db):
    clock,first,rev = db.execute('SELECT clock,precedence,revision FROM settings').fetchone()
    leads = {}
    for row in db.execute('SELECT * FROM leads ORDER BY id'):
        l = dict(row)
        l['owner'] = l['owner'] or ''
        for k in ('review','edited','pending','manual_last'):
            if l[k] is None:
                del l[k]
            else:
                l[k] = bool(l[k])
        l.update(appointment='',variants=[],history=[])
        leads[l['id']] = l
    for ident,kind,due,reason in db.execute('SELECT * FROM schedule'):
        if kind=='meeting':
            leads[ident]['appointment']=due
        else:
            leads[ident].update(follow=due,reason=reason)
    for ident,stamp,actor,msg in db.execute('SELECT lead,stamp,actor,description FROM events ORDER BY id'):
        leads[ident]['history'].append([stamp,actor,msg])
    sources=[]
    for ident,raw,attrs in db.execute('SELECT lead,original,normalized FROM sources ORDER BY id'):
        original=json.loads(raw)
        sources.append(original)
        leads[ident]['variants'].append(dict(json.loads(attrs),raw=original))
    state=dict(now=clock,first=first,rev=rev,leads=list(leads.values()),sources=sources,
                limits=dict(db.execute('SELECT * FROM deadlines ORDER BY rowid')),
                rejected=[json.loads(r[0]) for r in db.execute('SELECT original FROM rejected ORDER BY id')],
                report=[list(r) for r in db.execute('SELECT * FROM report ORDER BY line')],
                audit=[[t,a,m,i or '—'] for t,a,m,i in db.execute('SELECT stamp,actor,description,lead FROM audit ORDER BY id')])


    config=db.execute('SELECT config FROM policy WHERE id=1').fetchone()
    if config:
        state['policy']=json.loads(config[0])
    facts=[list(r) for r in db.execute('SELECT lead,stamp,owner,kind,detail,minutes,on_time FROM facts ORDER BY id')]
    if facts:
        state['facts']=facts
    extra=db.execute('SELECT payload FROM governance WHERE id=1').fetchone()
    if extra:
        state['control']=json.loads(extra[0])
    return state


def store(db,s,previous=None):
    if 'control' in s:
        db.execute('INSERT OR REPLACE INTO governance VALUES(1,?)',(json.dumps(s['control']),))
        db.executemany('INSERT OR IGNORE INTO users VALUES(?,?)',[(name,account['role']) for name,account in s['control']['accounts'].items()])
    db.execute('INSERT OR REPLACE INTO settings VALUES(1,?,?,?)',(s['now'],s['first'],s['rev']))
    db.executemany('INSERT OR REPLACE INTO deadlines VALUES(?,?)',s['limits'].items())
    db.execute('DELETE FROM report')
    db.executemany('INSERT INTO report VALUES(?,?,?)',s['report'])
    def count(table):
        return db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
    old_sources=count('sources')
    new_sources={}
    sizes=dict(db.execute('SELECT lead,count(*) FROM events GROUP BY lead'))
    for l in s['leads']:
        ident=l['id']
        if previous and previous.get(ident)==l:
            continue
        db.execute("""INSERT INTO leads VALUES(:id,:name,:phone,:mail,:start,:last,:owner,:stage,:origin,
                     :review,:edited,:pending,:manual_last)
                     ON CONFLICT(id) DO UPDATE SET name=:name,phone=:phone,mail=:mail,start=:start,
                     last=:last,owner=:owner,stage=:stage,origin=:origin,review=:review,
                     edited=:edited,pending=:pending,manual_last=:manual_last""",
                   dict(l,owner=l['owner'] or None,pending=l.get('pending'),manual_last=l.get('manual_last')))
        db.execute('DELETE FROM schedule WHERE lead=?',(ident,))
        if l['appointment']:
            db.execute("INSERT INTO schedule VALUES(?,'meeting',?,'')",(ident,l['appointment']))
        if 'follow' in l:
            db.execute("INSERT INTO schedule VALUES(?,'callback',?,?)",(ident,l['follow'],l['reason']))
        for stamp,actor,msg in l['history'][sizes.get(ident,0):]:
            kind=msg.split(' · ')[0]
            if kind not in ('Mensagem','Ligação','Reunião','Transferência'):
                kind='registro'
            db.execute('INSERT INTO events(lead,stamp,actor,kind,description) VALUES(?,?,?,?,?)',
                       (ident,stamp,actor,kind,msg))
        for source in l['variants']:
            if source.get('originals'):
                attrs = {k:v for k,v in source.items() if k != 'raw'}
                db.execute('UPDATE sources SET normalized=? WHERE lead=? AND original=?',
                           (json.dumps(attrs), ident, json.dumps(source['raw'])))
        if old_sources<len(s['sources']):
            for v in l['variants']:
                new_sources[tuple(v['raw'])]=(ident,{k:x for k,x in v.items() if k!='raw'})
    for raw in s['sources'][old_sources:]:
        ident,attrs=new_sources[tuple(raw)]
        db.execute('INSERT INTO sources(lead,original,normalized) VALUES(?,?,?)',
                   (ident,json.dumps(raw),json.dumps(attrs)))
    db.execute('DELETE FROM rejected')
    for raw in s['rejected']:
        db.execute('INSERT INTO rejected(original) VALUES(?)',(json.dumps(raw),))
    for stamp,actor,msg,ident in s['audit'][count('audit'):]:
        db.execute('INSERT INTO audit(stamp,actor,description,lead) VALUES(?,?,?,?)',
                   (stamp,actor,msg,None if ident=='—' else ident))
    if 'policy' in s:
        db.execute('INSERT OR REPLACE INTO policy VALUES(1,?)',(json.dumps(s['policy']),))
    db.executemany('INSERT INTO facts VALUES(NULL,?,?,?,?,?,?,?)',s.get('facts',[])[count('facts'):])
    if load(db)!=s:
        raise ValueError('Estado inconsistente. Alteração cancelada.')


def snapshot(source,dest):
    dest=Path(dest)
    dest.touch(mode=0o600,exist_ok=False)
    with closing(sqlite3.connect(dest)) as out:
        source.backup(out)
        if out.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or out.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Cópia inconsistente')


def transaction(path,fn,initial,sellers,manager):
    if hasattr(path,'transact'):
        return path.transact(lambda db:execute(db,path,fn,initial,sellers,manager))
    if str(path)!=':memory:' and not Path(path).exists():
        try:
            Path(path).touch(mode=0o600,exist_ok=False)
        except FileExistsError:
            pass
    with closing(sqlite3.connect(path)) as db:
        return execute(db,path,fn,initial,sellers,manager)


def execute(db,path,fn,initial,sellers,manager):
    with db:
        db.execute('PRAGMA secure_delete=ON')
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS governance(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS policy(id INTEGER PRIMARY KEY, config TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS facts(id INTEGER PRIMARY KEY, lead INTEGER REFERENCES leads, stamp TEXT, owner TEXT REFERENCES users, kind TEXT, detail TEXT, minutes INTEGER, on_time INTEGER)')
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version==0:
            legacy=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rota'").fetchone()
            if legacy:
                with closing(sqlite3.connect(path)) as src:
                    snapshot(src,str(path)+datetime.now().strftime('.%Y%m%d%H%M%S%f.bak'))
                state=json.loads(db.execute('SELECT data FROM rota WHERE id=1').fetchone()[0])
                for lead in state['leads']:
                    if 'follow' in lead:
                        lead.setdefault('reason','')
                state.setdefault('rejected',[])
            else:
                state=initial()
            create(db,sellers,manager)
            store(db,state)
            if legacy:
                db.execute('DROP TABLE rota')
        elif version==1:
            state=load(db)
        else:
            raise ValueError('Versão incompatível')
        result=fn(state)
        if result:
            previous={lead['id']:lead for lead in load(db)['leads']}
            if result=='purge':
                for table in ('audit','facts','events','sources','schedule','rejected','leads'):
                    db.execute('DELETE FROM '+table)
                previous={}
            if result!='access':
                state['rev']+=1
            store(db,state,previous)
        return state
