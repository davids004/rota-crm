# Rota Cursos

At 08:00 on Monday, 11 January 2027, Ana has a meeting in ten minutes and a new lead whose first contact is overdue. The queue shows both deadlines, explains the order and suggests the next action. The product goal is a decision in under one minute.

## Try the demo

Download and extract the repository. Use Python 3.11 with SQLite (tested with 3.11.9). The demo runs offline with synthetic records and the Python standard library.

| Platform | Start in the extracted folder |
| --- | --- |
| Windows | Double-click **Abrir Demo.cmd** or run `python -B app.py --demo --open` |
| macOS | Run `python3 -B app.py --demo --open` in Terminal. **Abrir Demo.command** is an alternative when permitted by macOS. |
| Linux | Run `python3 -B app.py --demo --open` |

Keep the terminal open. If the browser does not open, copy the local URL printed there. Select **Ana** and enter the temporary password next to her name. Use **Sair** to switch to **Gestor**. Closing the server ends the temporary session. Restart to reset the scenario.

The interface is in Portuguese. [Try the six flows](ROTEIRO.md) or read the [product specification](ESPECIFICACAO.md) and [decisions and AI use](DECISOES.md).

## Private evaluation

Use a separate clean folder and follow [Private operation](PRIVACY.md) for pinned dependencies, initial setup, internal accounts and recovery. Create Ana, Bruno and Carla as seller logins before importing a matching file. Use Gestor to open **Importar e revisar**. The private input file is intentionally excluded.

Deployment is local on 127.0.0.1. No environment variables are needed for the demo or ordinary private use. Optional SMTP configuration is described in the private guide. Keep databases, keys, backups, exports and source spreadsheets outside version control. Never expose this local HTTP service to the public internet.

## Engineering

Python handles HTTP and server-rendered HTML. SQLite stores the work history. CSS and small browser scripts support the interface. See the [code map](TECHNICAL.md), [storage guide](BANCO.md) and [verification notes](VERIFICACAO.md). Run `python -B -m unittest -q` after installing the private dependencies to exercise the complete Windows suite.
