# Product specification

## Problem and acceptance

Separate spreadsheets reward the most memorable lead. A change of seller can also erase the context of the last conversation. Within one minute of opening the application, a seller should identify whom to contact, what to do and why. The reference clock starts on Monday, 11 January 2027 at 08:00 in São Paulo local time. The manager can move the simulated clock.

## Questions and assumptions

Two operational answers shaped the model. Each customer has one responsible seller. The same seller arranges the presentation and continues after it. A spreadsheet conflict therefore requires review before assigning an uncertain identity. A confirmed owner changes through an audited transfer or explicit staff reassignment.

Response times, work hours and ownership of import decisions were open questions. We assumed a manager would resolve conflicting evidence across portfolios and configure the following starting values. These are proposals for evaluation.

## Users and workflows

1. **Gestor** imports one CSV or XLSX, checks counts and reasons, corrects rejected rows and compares conflicting records. The manager can filter the team by seller.
2. **Ana, Bruno and Carla** see their own active leads. They can also consult closed records, filter the queue and open a history.
3. The seller records a call, message or meeting, its outcome and any agreed return. An unsuccessful attempt preserves the original delay. The default retry interval is 30 minutes.
4. The seller updates the stage and confirms closure. Converted and lost leads leave the active queue. Reopening keeps the history.
5. The manager selects a new owner, records a reason and confirms. The prior seller loses access on subsequent requests. The recipient sees prior events and commitments.
6. The queue displays action, reason and deadline. A saved interaction recalculates priority. Administrative changes do not count as conversations.

## Why this order

A promised time is a commitment. A new inquiry loses value while waiting. Both must remain visible. Default elapsed-time deadlines are 15 minutes for first contact, 24 hours in contact, 48 hours awaiting a response and 12 hours in negotiation. The manager can adjust these and choose business hours.

- Due or imminent appointments and agreed returns receive first priority by default. The alert window is 30 minutes. Overdue first contacts take the other urgent band. The manager can reverse their precedence.
- Overdue follow-ups need attention. A critical delay can move them into the second urgent band. Upcoming routine work follows. Within a band, earlier deadlines win, then stable internal ID.
- An agreed return and meeting can coexist. The earlier commitment guides the next action. A missing meeting time calls for confirmation. An invalid channel calls for checking the contact details.
- The system uses explicit rules. It does not infer purchase probability, fabricate meeting hours or generate conversations.

## Import and exceptions

Use the nine columns and order in [demo.csv](demo.csv). CSV accepts UTF-8 with or without BOM or Windows-1252, with comma or semicolon. XLSX accepts a single sheet without formulas. Keep uploads within 480 KB and 1,000 rows.

| Condition | Decision |
| --- | --- |
| Mixed capitalization, recognized stages, date formats or phone punctuation | Normalize recognized values and list adjustments. A date without a time uses midnight for calculation and is marked as estimated. |
| Local phone without area code or bad email | Keep the valid alternative and flag missing information. Never guess a region. |
| Impossible last interaction, earlier than entry or later than the clock | Exclude it from timing and explain the omission. |
| Missing name or ID, invalid or future entry, unknown stage or no usable channel | Hold the row outside the queue. The manager can correct it with a reason. |
| Missing seller or conflicting owners | Compare source records. Recent valid interaction and then entry date inform a suggestion. Confirmation belongs to the manager. |
| Same identity, conflicting commercial data | Review the first batch before contact. A later disagreement preserves the existing portfolio while the manager reviews changes. |
| A row links two established identities | Require channel verification. Avoid an automatic merge. |
| Suppression, unsafe file or discarded oversized field | Respect contact restrictions. A damaged file or discarded field requires a safe new export. |

The last batch totals describe rows. The live correction center counts unresolved rows and ownership decisions across batches. A normalized row can still require attention. Completed corrections retain the original source and audit trail subject to removal policy. Reimporting an identical source preserves history and skips completed repairs. A stale form requires a fresh review.

## Scope

The demo covers one company on a trusted computer. Internal accounts, private storage and manager controls are optional for evaluation. Public hosting, multiple tenants, automatic campaigns and external calendars require separate integration and access policies. The demonstration keeps the first decision independent of those services. Privacy controls support operator review and require organizational policies.
