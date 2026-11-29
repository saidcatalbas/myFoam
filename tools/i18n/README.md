# Interface translations

The interface is written in Turkish; `web/js/i18n.js` translates it to English at run time from
`web/js/i18n/en.json`.

1. `py -3 tools/i18n/extract.py` collects the Turkish strings of `web/` and `server/` into `strings.json`
   (template literals and f-strings become patterns with `{0}`, `{1}` …).
2. New strings go into a batch (`batches.py split`, or a list of the missing ones), are translated into
   `work/en_<n>.json`, and are checked with `py -3 tools/i18n/batches.py check work/en_<n>.json`.
3. `py -3 tools/i18n/batches.py merge` builds `web/js/i18n/en.json` from `work/en_*.json` and the manual
   additions in `extra.json` (short pieces built in code, plural forms).

`glossary.md` fixes the terminology. Another language can be added the same way with its own JSON file.
