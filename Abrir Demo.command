#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! python3 -c "import sys,sqlite3;sys.exit(sys.version_info < (3,11))" 2>/dev/null; then
    echo "Instale Python 3.11 ou superior com SQLite em python.org e abra novamente."
    exit 1
fi
exec python3 -B app.py --demo --open
