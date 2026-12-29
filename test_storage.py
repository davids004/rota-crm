import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from app import BASE, seed
from backup import backup, restore
from rota import initial, transaction, ingest, HEADER, change, ADMIN


class Database(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory(dir=BASE)
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        self.db=self.root/'private.db'

    def legacy(self,s):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('CREATE TABLE rota(id INTEGER PRIMARY KEY,data TEXT)')
            db.execute('INSERT INTO rota VALUES(1,?)',(json.dumps(s),))

    def test_upgrade(self):
        s=initial()
        seed(s)
        self.legacy(s)
        self.assertEqual(transaction(self.db,lambda _:False),s)
        self.assertEqual(len(list(self.root.glob('*.bak'))),1)
        self.assertEqual(transaction(self.db,lambda _:False),s)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],1)
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
            self.assertEqual(db.execute('SELECT COUNT(*) FROM leads').fetchone()[0],9)

    def test_restore(self):
        before=transaction(self.db,seed)
        file=backup(self.root)
        current=transaction(self.db,lambda s:change(s,ADMIN,dict(op='transfer',id='1',
            owner='Bruno',confirm='yes',note='Teste',rev=str(s['rev']))))
        dest=restore(self.root,file.name)
        self.assertEqual(transaction(dest,lambda _:False),before)
        self.assertEqual(transaction(self.db,lambda _:False),current)
        with self.assertRaises(FileExistsError):
            restore(self.root,file.name)
        with self.assertRaises(ValueError):
            restore(self.root,'../fora.bak')

    def test_rollback_migration(self):
        s=initial()
        seed(s)
        s['leads'][0]['owner']='Inexistente'
        self.legacy(s)
        with self.assertRaises(sqlite3.IntegrityError):
            transaction(self.db,lambda _:False)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(json.loads(db.execute('SELECT data FROM rota').fetchone()[0]),s)
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],0)

    def test_volume(self):
        def batch(s):
            ingest(s,HEADER+'\n'+'\n'.join(
                f'{i},Exemplo {i},,teste{i}@example.invalid,Site,2027-01-11 07:00,Ana,Novo,'
                for i in range(1000)))
            return True
        transaction(self.db,batch)
        self.assertEqual(len(transaction(self.db,lambda _:False)['leads']),1000)
