@echo off
setlocal
title Rota Cursos - mantenha esta janela aberta
cd /d "%~dp0" || exit /b 1
echo Iniciando o Rota Cursos...
python -c "import sys,sqlite3;sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 (
  python -B app.py --demo --open
) else (
  py -3 -c "import sys,sqlite3;sys.exit(sys.version_info < (3,11))" >nul 2>&1
  if errorlevel 1 (
    echo Instale Python 3.11 ou superior com SQLite em python.org e abra novamente.
    pause
    exit /b 1
  )
  py -3 -B app.py --demo --open
)
echo O site foi encerrado. Abra este arquivo novamente para reiniciar.
pause
