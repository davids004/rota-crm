# Private operation and privacy controls

## Deployment

Local, single-organization evaluation on a trusted machine. Python 3.11 with SQLite serialization is required. The offline demo uses the standard library, temporary credentials and synthetic data. Use the demo launcher or `python -B app.py --demo --open`. Never import personal data into the demo.

Private mode requires the pinned packages in requirements.txt. From a fresh extracted folder, run these commands. On macOS use python3 in place of python.

```sh
python -m pip install --only-binary=:all: --target .rc7lib -r requirements.txt
python -B app.py --open
```

Choose a unique vault passphrase of at least 16 characters. Keep a protected recovery copy separate from the machine. The terminal displays a one-time bootstrap code. Use it to register the company, manager name, work email and password. Choose Gestor to sign in. Add sellers in Usuários, choosing unique immutable login names that match the seller column of the import. Full names can change independently. The original sample expects Ana, Bruno and Carla. Account provisioning is internal only.

Use an empty installation directory. This application does not convert legacy private.db or private.json. Keep the complete earlier installation and its protected backup. Demo and private databases are separate. Do not use old backup.py for the new private vault.

## Access policy

| Action | Seller | Manager |
| --- | --- | --- |
| View, correct and interact | Own portfolio only | All active portfolios |
| Reveal contact or record commercial objection | Own portfolio only | All |
| Change profile and password | Self | Self |
| Transfer, import, bulk export, change rules | No | Yes |
| Account lifecycle, privacy requests, incidents and audit | No | Yes |

There is one protected manager. A manager cannot disable that account. Login names identify historical events. Disabling a seller requires a destination for existing records. The same transaction reassigns all their records, including closed accounts, preserves history, marks the login inactive and invalidates server sessions. Existing browser content, clipboard contents and downloaded files require separate protection. Role changes require a separate account. No public registration.

Temporary passwords expire after 24 real hours. Deliver once via a secure channel. A first sign-in requires a password change. Password changes, resets and manual revocation invalidate active sessions. Reauthenticate for sensitive account operations, suppression, removal and exports. The primary contact view masks email and phone. Reveal, edit and manager source review are authorized access paths. The log records UTC time, actor, action and reference. Commercial events use the simulated clock.

Enable optional TOTP in Meu perfil in private mode. Save the setup secret securely before confirming the first code. Each accepted code is valid once per 30-second time step. Wait for a new code after enrollment. Keep device time synchronized. Resetting a password retains the second factor. If a seller loses that factor and its recovery copy, deactivate and reassign the portfolio before provisioning a replacement login. For emergency manager recovery, close the server and run `python -B app.py --recover-manager`. This requires the vault passphrase, resets manager credentials and clears the manager's second factor. Re-enroll immediately. The vault passphrase grants administrative control. There is no recovery without it.

Optional email delivery is off by default. A trusted administrator can configure ROTA_SMTP_HOST, ROTA_SMTP_USER, ROTA_SMTP_PASSWORD and ROTA_SMTP_FROM in the private process environment. Use a provider supporting authenticated SMTP over TLS on port 465. Never put secrets in source files. The manager must explicitly select delivery when resetting an active seller and verify the recipient first. No automatic marketing messages. If delivery is uncertain, issue another reset. A successful SMTP submission cannot guarantee delivery.

## Proposed privacy notice and operational process

Before collecting real customer information the controller must identify itself and its privacy contact, communicate the purpose, legal basis, retention criteria, processors, sharing and applicable rights. The sample workflow uses identity, contact, lead origin and interaction data to arrange requested sales conversations and maintain accountability. Avoid special-category data, personal details in free text and unnecessary collection. No external AI service receives CRM content. Optional email delivery involves the configured provider. Document that processor separately.

Privacidade lists records, pending legal-basis decisions, restrictions and retention reminders. Record the purpose, basis, known collection date and communication preferences. A basis label is not evidence of consent. Keep supporting evidence under the controller's policy. Free-text preferences are advisory. Use the explicit block for a stop request. The default 180-day review threshold is a configurable example, not a legal deadline. Review before deletion. Resolve legal holds first. No automatic removal.

Verify the requester through an independent channel. Do not store verification documents here. Register a request, deadline and status, assign the manager and record the decision. Dates use the simulation clock. The controller determines and tracks actual statutory deadlines independently. Review the JSON export before secure delivery. It contains core account and request data. Review third-party data, notes and other systems separately. Rectification of a restricted record preserves suppression. Objections and consent withdrawals suppress commercial contact, remove the record from operational views and cancel appointments. There is no automatic reactivation.

Deletion and anonymization requests share a conservative removal procedure. Confirm identity, legal authorization, lead number and manager password. The application removes linked active data, sources, events, schedules and measurements. This may change historical totals. A minimal tombstone, request status and keyed matches for known IDs, valid phones and emails remain for suppression. These are pseudonymous data. No claim of irreversible anonymization or total erasure is made. Review the separate lawful basis and retention of suppression data, text in unrelated records, exports, workstations and backups. Different identifiers may evade matching and shared identifiers may cause false positives. Review these cases manually.

In Auditoria record an incident without personal details, contain access, protect evidence, assess risk with the controller and privacy lead, document notification decisions and close with measures taken. Follow current ANPD requirements. This is an operational proposal, not legal certification.

## Storage, backups and restoration

vault.py uses cryptography AES-256-GCM, a random nonce per save and scrypt with a unique salt. SQLite works in memory. An exclusive local lock prevents concurrent private instances. Writes use encrypted temporary files and atomic replacement. Protect OS accounts, memory, paging, backups, downloads and terminal output. Local HTTP on 127.0.0.1 is for a trusted machine. No public hosting. This model targets small datasets and rewrites the vault on persistent changes.

Start private operation in a fresh folder. Keep previous installations intact. There is no automatic migration from an unmarked vault.

Close the server. Run `python -B vault.py` to create an encrypted backup. Store the latest trusted rota.guard separately and refresh it after changes. Keep both files private. If rota.pending exists, reopen the current vault first to finish an interrupted write. Never delete markers to bypass a mismatch.

Place the backup alongside the latest trusted rota.guard and run `python -B vault.py backup-YYYYMMDD-HHMMSS.safe` using its actual filename. A successful integrity and checkpoint check creates restaurado.safe without overwriting active data. In a separate clean installation copy it as rota.safe alongside the current rota.guard. Verify account access, suppression, counts, ownership, requests and history before use.

The marker covers governance except the event log, plus identities, contacts, origin and ownership. Missing or differing markers require manual reconciliation by an authorized operator. Changes to notes, activity or logs alone can roll back. Reverting both files together defeats local rollback detection. Protect the latest marker independently. Recovery without the phrase is unavailable.

## Code map

app.py handles local HTTP and sessions. governance.py owns accounts, requests and access decisions. rota.py handles the queue and identity matching. storage.py persists transactional SQLite state. vault.py handles private encryption and backups. reports.py, business.py and planilha.py implement reporting, deadlines and spreadsheet conversion. Run `python -B -m unittest -q` from the extracted package. Private-mode checks additionally need the pinned packages.
