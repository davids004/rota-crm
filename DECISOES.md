# Decisions and AI use

## Why the workflow changed

The first implementation reported rejected records and expected spreadsheet edits. Product review exposed the cost of returning to the spreadsheet. Managers can now fix retained rows, review original evidence and see outstanding work in navigation, alerts and the team page. Batch results remain stable as the live backlog changes.

## Six retrospective questions

1. **Tools.** ChatGPT and Dot helped organize the work and review results. Codex implemented the application, tests and documentation. AI was used during development. Queue decisions run locally without an AI service.
2. **Context and tasks.** The brief, simulated Monday morning, two operational clarifications and privacy constraints informed acceptance criteria. Work moved through import, identity, queue, workflows, management, testing and packaging.
3. **AI error.** Testing a name-only registration exposed a generic file-format error. The corrected form keeps the draft and explains that the seller needs a valid email or phone. Incomplete email addresses were checked again.
4. **Rejected suggestion.** A proposal to finish development after the initial workflow left the manager dependent on Excel. The user challenged that assumption with the actual import scenario and requested an in-app correction flow.
5. **Key decision.** Separate automatic normalization from human decisions. A corrected date format and an unresolved ownership conflict can coexist. Treating them as one success count hides work and risks duplicate outreach.
6. **Learning.** Testing expanded from individual screens to repeated imports, transfers, recovery and browser walkthroughs. A future iteration should start with a full import-to-resolution exercise and an observed first-minute session.
