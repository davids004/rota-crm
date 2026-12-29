# Verification and limits

The Windows release run passed 73 automated tests. The Windows launcher check uses a local HTTP client in place of the default browser. The Edge walkthrough used synthetic data at widths of 1366 and 375 CSS pixels. Two rejected rows and two ownership decisions were resolved. The required count reached zero while optional fields remained visible.

Earlier private import checks used the same 60-row source. One row was accepted unchanged, 55 had adjustments or warnings and four were rejected. There were 54 identities and three ownership reviews. Reimport produced 56 repeated rows and four rejections with lead state unchanged. The source file is excluded from this repository.

Run `python -B -m unittest -q` with the pinned private dependencies installed. A missing cryptography package can skip vault checks. The Windows launcher test skips on other platforms.

Physical macOS, desktop Excel and live SMTP were not verified. Browser timings do not establish whether a person understands the queue within one minute. Use the [walkthrough](ROTEIRO.md) to measure that goal. No security or legal certification is claimed.
