# Code map

| Module | Responsibility |
| --- | --- |
| app.py, ux.py, style.css | Local HTTP, sessions, forms, navigation and alerts |
| rota.py | Identity, validation, import repair, priority and commercial changes |
| business.py, reports.py | Business calendars, outcomes and manager metrics |
| planilha.py | Spreadsheet conversion |
| storage.py, vault.py | SQLite transactions and private encrypted persistence |
| governance.py | Accounts, authorization workflows, privacy and audit |
| cenario.py, test_*.py | Synthetic exercises and automated checks |

The demo uses temporary local state. The private server serializes changes and checks form revisions. The application relies on a trusted operating system account and loopback networking. See [storage](BANCO.md) for recovery boundaries.
