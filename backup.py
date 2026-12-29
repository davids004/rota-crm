"""Cópia consistente e restauração sem sobrescrever o banco em uso."""
from pathlib import Path
from datetime import datetime
from contextlib import closing
import sqlite3
import argparse
from storage import snapshot
from rota import transaction

BASE=Path(__file__).resolve().parent


def copy_database(source,dest):
    with closing(sqlite3.connect(source.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF')
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version==0:
            db.execute('SELECT data FROM rota WHERE id=1').fetchone()
        elif version==1:
            db.execute('SELECT revision FROM settings WHERE id=1').fetchone()
        else:
            raise ValueError
        snapshot(db,dest)


def backup(root):
    dest=root/datetime.now().strftime('private-%Y%m%d-%H%M%S-%f.bak')
    copy_database(root/'private.db',dest)
    return dest


def restore(root,name):
    if Path(name).name!=name or not name.endswith('.bak') or ':' in name:
        raise ValueError
    source=root/name
    if source.resolve().parent!=root.resolve():
        raise ValueError
    dest=root/'restaurado.db'
    copy_database(source,dest)
    transaction(dest,lambda s:False)
    return dest


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--restaurar',metavar='ARQUIVO.bak')
    args=parser.parse_args()
    try:
        output=restore(BASE,args.restaurar) if args.restaurar else backup(BASE)
        print('Cópia verificada:',output.name)
    except (OSError,sqlite3.Error,ValueError,KeyError,TypeError):
        raise SystemExit('Não foi possível validar a cópia. Confira a origem e se o destino já existe. Não use cópias sem confirmação.')
