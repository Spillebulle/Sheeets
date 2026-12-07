"""Libraries brought in from other sheet-music apps.

Each module reads one app's own export into plain data (songs and their
files, set lists in order, annotations in the app's own units) and knows
nothing of the server; `sheeets.server.importer` turns that into pieces,
set lists and markings.  `docs/import-formats.md` says what each app's
format is and where that was learned.
"""
