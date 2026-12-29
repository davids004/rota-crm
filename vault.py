"""Encrypted local SQLite container. Only private mode imports cryptography."""
import os
import sys
import sqlite3
import secrets
import tempfile
from pathlib import Path
from getpass import getpass
from datetime import datetime
from contextlib import closing

ROOT=Path(__file__).resolve().parent
MAGIC=b'ROTA7.1:'

def load_crypto():
    if (ROOT/'.rc7lib').is_dir():
        sys.path.insert(0,str(ROOT/'.rc7lib'))
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        from cryptography.exceptions import InvalidTag
    except ImportError:
        raise SystemExit('Instale as dependências do modo privado conforme README.md.')
    return AESGCM,Scrypt,InvalidTag


def guard_value(data):
    import hashlib,json
    with closing(sqlite3.connect(':memory:')) as db:
        db.deserialize(data)
        db.execute('PRAGMA trusted_schema=OFF')
        row=db.execute('SELECT payload FROM governance WHERE id=1').fetchone()
        if not row:
            return b'initial'
        c=json.loads(row[0])
        fields={k:v for k,v in c.items() if k!='log'}
        fields['ownership']=db.execute('SELECT id,owner,name,phone,mail,origin FROM leads ORDER BY id').fetchall()
        return hashlib.sha256(json.dumps(fields,sort_keys=True).encode()).digest()


def validate_guard(path,data):
    if not path.is_file() or not secrets.compare_digest(path.read_bytes(),guard_value(data)):
        raise ValueError('Revisão de privacidade necessária antes da restauração.')


def replace_bytes(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        temp=Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


class Vault:
    def __init__(self,path,phrase):
        self.path=Path(path)
        self.guard=self.path.parent/'rota.guard'
        self.primary=self.path.name=='rota.safe'
        self.pending=self.guard.with_suffix('.pending')
        if self.primary and not self.path.exists() and (self.guard.exists() or self.pending.exists()):
            raise ValueError('Recupere o cofre antes de continuar.')
        self.lock=self.path.with_suffix('.lock').open('a+b')
        try:
            if os.name=='nt':
                import msvcrt
                self.lock.seek(0)
                msvcrt.locking(self.lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            AESGCM,Scrypt,self.invalid=load_crypto()
            if self.path.exists():
                with self.path.open('rb') as source:
                    self.header=source.read(len(MAGIC)+16)
                if not self.header.startswith(MAGIC) or len(self.header)!=len(MAGIC)+16:
                    raise ValueError
            else:
                self.header=MAGIC+secrets.token_bytes(16)
            self.cipher=AESGCM(Scrypt(salt=self.header[-16:],length=32,n=2**17,r=8,p=1).derive(phrase.encode()))
            if self.path.exists():
                data=self.decode(self.path.read_bytes())
                if self.primary:
                    self.checkpoint(data)
        except BaseException:
            self.close()
            raise

    def checkpoint(self,data):
        if self.pending.is_file():
            if secrets.compare_digest(self.pending.read_bytes(),guard_value(data)):
                os.replace(self.pending,self.guard)
            else:
                validate_guard(self.guard,data)
                self.pending.unlink()
        else:
            validate_guard(self.guard,data)

    def close(self):
        self.lock.close()

    def decode(self,raw):
        index=len(self.header)
        try:
            if raw[:index]!=self.header or len(raw)<index+28:
                raise ValueError
            return self.cipher.decrypt(raw[index:index+12],raw[index+12:],self.header)
        except self.invalid:
            raise ValueError('Chave incorreta ou arquivo alterado') from None

    def commit(self,data):
        nonce=secrets.token_bytes(12)
        raw=self.header+nonce+self.cipher.encrypt(nonce,data,self.header)
        if self.primary:
            value=guard_value(data)
            if not self.guard.exists() or self.guard.read_bytes()!=value:
                replace_bytes(self.pending,value)
                replace_bytes(self.path,raw)
                os.replace(self.pending,self.guard)
                return
        replace_bytes(self.path,raw)

    def transact(self,fn):
        with closing(sqlite3.connect(':memory:')) as db:
            exists=self.path.exists()
            if exists:
                data=self.decode(self.path.read_bytes())
                if self.primary:
                    self.checkpoint(data)
                db.deserialize(data)
            elif self.primary and self.guard.exists():
                raise ValueError('Arquivo do cofre ausente.')
            db.execute('PRAGMA temp_store=MEMORY')
            result=fn(db)
            if not exists or db.total_changes:
                self.commit(db.serialize())
            return result


def open_private(root=ROOT):
    load_crypto()
    path=root/'rota.safe'
    if not path.exists() and (root/'private.db').exists():
        raise SystemExit('Base anterior detectada. Preserve-a e use uma pasta nova para a RC8.')
    phrase=getpass('Frase do cofre local (guarde em local seguro): ')
    if not path.exists() and (len(phrase.strip())<16 or phrase!=getpass('Confirme a nova frase de 16 ou mais caracteres: ')):
        raise SystemExit('Frase curta ou confirmação diferente.')
    try:
        return Vault(path,phrase)
    except (OSError,ValueError):
        raise SystemExit('Confira a frase, a janela ativa e o arquivo rota.guard atual. Divergências exigem conciliação antes de abrir.')


def backup(source,dest,phrase):
    if not source.is_file():
        raise ValueError
    with closing(Vault(source,phrase)) as vault:
        raw=source.read_bytes()
        with closing(sqlite3.connect(':memory:')) as db:
            data=vault.decode(raw)
            if source.name!='rota.safe':
                if (dest.parent/'rota.pending').exists():
                    raise ValueError('Verifique primeiro o cofre ativo.')
                validate_guard(dest.parent/'rota.guard',data)
            db.deserialize(data)
            db.execute('PRAGMA trusted_schema=OFF')
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchone():
                raise ValueError
        with os.fdopen(os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'wb') as output:
            output.write(raw)


if __name__=='__main__':
    src=ROOT/'rota.safe'
    dest=ROOT/datetime.now().strftime('backup-%Y%m%d-%H%M%S.safe')
    if len(sys.argv)==2:
        src=ROOT/sys.argv[1]
        if src.resolve().parent!=ROOT or src.suffix!='.safe' or not src.name.startswith('backup-'):
            raise SystemExit('Escolha um backup desta pasta.')
        dest=ROOT/'restaurado.safe'
    try:
        backup(src,dest,getpass('Frase do cofre: '))
        print('Cópia validada:',dest.name)
    except (OSError,ValueError,sqlite3.Error):
        raise SystemExit('Confira a frase, o destino e o rota.guard atual. Uma cópia divergente exige conciliação. Feche o CRM primeiro.')
