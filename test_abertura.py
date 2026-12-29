"""Teste do iniciador Windows com navegador substituído por cliente HTTP local."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app


class Opening(unittest.TestCase):
    def test_temporary(self):
        with tempfile.TemporaryDirectory(dir=app.BASE) as temp:
            root = Path(temp)
            shutil.copy(app.BASE/'demo.csv',root)
            for name in ('private.json','private.db','demo.db'):
                (root/name).write_bytes(b'isolado')
            with patch.object(app,'BASE',root),patch.object(app,'launch') as launch,patch('builtins.print'):
                app.demo_session()
                app.demo_session()
            a,b = [x.args for x in launch.call_args_list]
            self.assertEqual(set(a[1]),set(app.TEAM+[app.ADMIN]))
            self.assertNotEqual(a[0],b[0])
            self.assertFalse(a[0].exists() or b[0].exists())
            for key in a[1]:
                self.assertNotEqual(a[1][key],b[1][key])
            for name in ('private.json','private.db','demo.db'):
                self.assertEqual((root/name).read_bytes(),b'isolado')

    @unittest.skipUnless(os.name=='nt','Iniciador de Windows')
    def test_windows_cmd(self):
        with tempfile.TemporaryDirectory(dir=app.BASE,prefix='teste local ') as temp:
            root=Path(temp)
            for name in ('Abrir Demo.cmd','app.py','governance.py','planilha.py','ux.py','business.py','reports.py','storage.py','rota.py','style.css','demo.csv'):
                shutil.copy(app.BASE/name,root)
            # Somente na cópia descartável. Evita tocar no navegador pessoal.
            (root/'webbrowser.py').write_text("""
import _thread
import threading
import http.client
from pathlib import Path

def open(url):
    from urllib.parse import urlsplit
    endpoint = urlsplit(url)
    assert endpoint.hostname=='127.0.0.1' and endpoint.port and endpoint.path=='/'
    def visit():
        try:
            conn=http.client.HTTPConnection('127.0.0.1',endpoint.port,timeout=4)
            conn.request('GET','/')
            r=conn.getresponse()
            html=r.read().decode()
            conn.close()
            if r.status==200 and 'senha temporária' in html and 'Entrar' in html:
                Path('ok').touch()
        finally:
            _thread.interrupt_main()
    threading.Thread(target=visit).start()
    return True
""",encoding='utf8')
            env=dict(os.environ,PYTHONIOENCODING='utf-8')
            result=subprocess.run('cmd.exe /d /c call "Abrir Demo.cmd"',
                                  cwd=root,env=env,input=b'\r\n',stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE,timeout=20)
            self.assertEqual(result.returncode,0,result.stderr[:500])
            self.assertTrue((root/'ok').exists())
            self.assertFalse((root/'private.json').exists())
            self.assertFalse((root/'private.db').exists())
