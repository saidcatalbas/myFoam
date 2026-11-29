# Contributing

myFoam is public domain ([The Unlicense](LICENSE)): you can fork it, change it and publish your own version
without asking. Pull requests, bug reports and ideas are welcome here too.

## Reporting a bug

Open an issue with:

- what you did (steps), what you expected and what happened,
- the myFoam version (About dialog) and Windows / Linux version,
- the relevant log: the **Konsol** panel, `logs/log.<application>` of the case, or the launcher log in
  `%LOCALAPPDATA%\myFoam`. Remove anything private before posting.

Security problems: please follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Working on the code

- **No build step and no dependencies** beyond Python 3 + numpy (server) and plain ES modules (UI). Please keep
  it that way; no npm packages, no CDN.
- Run the server from your checkout: `tools\dev-native.cmd 8643 <runtime folder>` on Windows, `./start.sh` on
  Linux/WSL with OpenFOAM v2606.
- Tests: see the *Testler* section of [docs/REFERANS.md](docs/REFERANS.md#testler). On Windows,
  `tools\test-native.ps1 -Sandbox <dir> -Port <port> tests\test_x.py` runs a test in an isolated home folder.
- Python files use LF line endings and UTF-8; dictionary edits go through `server/foamdict.py` so comments and
  formatting in users' files are kept.
- The UI text is Turkish. If you add an English (or other) UI, keep the strings in one place so others can
  translate them.
- Never commit build outputs (`myFoam.exe`, zips, the `runtime\` folder) — they belong in a GitHub Release.

## Manuals and screenshots

- `tools/manual/build_manual.py` builds the Word manuals in `docs/manual/` from `tools/manual/manual_content.py`.
- Screenshots in `docs/screenshots/` are 1920×1080 captures of the app.
