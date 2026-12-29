# Storage and recovery

The demo creates a temporary SQLite database for each session. Closing the server ends that session. The private application works with SQLite in memory and persists an encrypted vault. Source records, event history, schedules and portfolio changes are stored transactionally.

Keep the latest trusted recovery marker separately. A matching encrypted backup can be checked for integrity before use. Changes to account, suppression or ownership state may require manual reconciliation. Replacing both a vault and its marker can defeat local rollback detection.

Use the [private backup procedure](PRIVACY.md#storage-backups-and-restoration). The legacy backup.py utility is unsuitable for the private vault. Never commit a populated installation.
