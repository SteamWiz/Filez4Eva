# Upgrading

## Upgrading from version 6

After ingest, a document is known by its **ID**, the stamp at the start of
its name in the intake (e.g. `20261025-140307-042` for
`20261025-140307-042.pdf`), and every command that works on ingested
documents names them by ID. See
[Which documents, in what order](pipeline.md#which-documents-in-what-order).

- **`--ingested NAME` is replaced by IDs.** `transcribe`, `classify`,
  `review` and `stow` take zero or more documents as arguments: the ID,
  the document's name in the intake, its transcript's (`X.md`) or its
  sidecar's (`X.yml`), or a path to any of those. So
  `filez4eva stow --ingested 20261025-140307-042.pdf` is now
  `filez4eva stow 20261025-140307-042` (the name still works too). They
  are taken in the order given, as with `--ingested`; with none, the
  command works on every document in the intake, as before.
  `review --again` takes any of the same forms.
- **New files go through `ingest`.** The stage commands no longer take a
  file or directory of new files: a file that isn't an ingested document
  (e.g. `~/Desktop/bill.pdf`) is an error suggesting
  `filez4eva ingest PATH`. Filing a new file now takes two commands:

  | Instead of | Use |
  |------------|-----|
  | `filez4eva stow FILE` | `filez4eva ingest FILE`, then `filez4eva stow` (or `filez4eva stow ID`, with the ID from the path `ingest` prints) |
  | `filez4eva classify -c NAME ~/Scans` | `filez4eva ingest ~/Scans`, then `filez4eva classify -c NAME` |
  | `filez4eva stow --manual -c NAME FILE` | `filez4eva ingest FILE`, then `filez4eva stow --manual -c NAME ID` |
  | `dest=$(filez4eva stow -d DATE -f NAME=VALUE FILE)` | `doc=$(filez4eva ingest FILE)`, then `dest=$(filez4eva stow -d DATE -f NAME=VALUE "$doc")` |

  `ingest` itself is unchanged.
- **A stowed document named to a stage command is an error**, which says
  that `filez4eva unstow ID` takes it back out. Nothing changes for any
  document.
- **`unstow` takes IDs, or `--stowed PATH`, several at once.**
  `filez4eva unstow PATH` is now `filez4eva unstow --stowed PATH` (or
  `filez4eva unstow ID`); the old form, with a path outside the intake,
  is an error that suggests it. `--stowed` takes one or more paths, so a shell
  glob works (`--stowed ~/Filed/2026/amazon/*.pdf`), and IDs and
  `--stowed` can be combined. It is all or nothing for the whole run: if
  any document named can't be unstowed, nothing changes for any of them.
  `unstow` with no documents named is an error. See
  [Undoing a stow](recovery.md#undoing-a-stow).
- **Lookup errors change nothing.** An ID that matches no document, or
  more than one, is an error before anything moves; the message names it
  and, for more than one, the candidates. Matching is exact: no prefix or
  fuzzy matching.

## Migrating from stow-file, scan-dir and process

The `stow-file`, `scan-dir` and `process` commands have been removed, with
no aliases: running one gives the usual error for an unknown command.
Running `filez4eva` with no command no longer scans a directory; it is an
error too. Use the [five commands](getting-started.md#the-five-commands) instead:

| Instead of | Use |
|------------|-----|
In the table, `ID` is the document's ID, from the path `filez4eva ingest
FILE` prints (see [Upgrading from version 6](#upgrading-from-version-6)).
Leaving it out works on every document in the intake.

| Instead of | Use |
|------------|-----|
| `filez4eva stow-file FILE` with `--date`, `--field NAME=VALUE` or a record on stdin (and possibly `--cabinet`) giving every value | `filez4eva ingest FILE`, then `filez4eva stow ID` with the same flags or stdin record: no model call and no prompts, and only the destination is printed. See [Given data](given-data.md). |
| `filez4eva stow-file FILE` with some values given, typing the rest at the prompts | `filez4eva ingest FILE`, then `filez4eva stow ID` with the values you know (e.g. `filez4eva stow -c CABINET -d DATE ID`): the model proposes the rest, and you confirm or update the record. Nothing is prompted for before the run. |
| `filez4eva stow-file FILE`, typing every value at the prompts | `filez4eva ingest FILE`, then `filez4eva stow -c CABINET ID` to have the model propose the values for that cabinet, which you confirm or update (update edits every value). |
| `filez4eva scan-dir DIR`, or `filez4eva` on its own with `source:` configured | `filez4eva ingest DIR`, then `filez4eva classify -c NAME` (unattended), then `filez4eva stow`; or `filez4eva stow` for one interactive pass. The menu offers confirm, update, redo, skip, preview, delete and quit. |
| `filez4eva process FILE` | `filez4eva ingest FILE`, then `filez4eva stow ID`: it asks for the cabinet if there are several, transcribes and classifies the file, asks you to confirm or update the record, then stows it. |
| `filez4eva process --cabinet NAME FILE` | `filez4eva ingest FILE`, then `filez4eva stow --cabinet NAME ID`, or `filez4eva classify --cabinet NAME ID`, then `filez4eva stow`. |
| `filez4eva process --dry-run FILE` | `filez4eva ingest FILE`, then `filez4eva review ID`, which saves the confirmed record without moving the file into a cabinet; then `filez4eva stow`. |

Differences to be aware of:

- **You choose the cabinet; the model never picks it.** With several
  cabinets and no `-c NAME`, `classify` (and `review` and `stow`, for a
  document they classify) prompts `Cabinet:` for each document before
  classifying it. The unattended main use is now
  `filez4eva ingest ~/Scans`, then `filez4eva classify -c NAME`. See
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).
- `review` no longer has a `Cabinet:` prompt when you accept a record:
  the cabinet saved before classify is used. Confirm (c) now saves the
  proposed record as it is, without prompts; update (u) edits the values,
  and redo (r) changes the cabinet and classifies again.
- [Given data](given-data.md) (`--cabinet`, `--date`, `--field` and a record
  on stdin) works on `classify`, `review` and `stow`, for every document in
  the run: the intake, or the documents named by ID. Only the
  values you don't give are classified, and with every value given there
  is no model call and no review. Missing values are never prompted for:
  the model proposes them and you confirm or update them at review. `-c
  CABINET` on its own gives the cabinet, and the file is classified and
  reviewed as usual.
- A given value that conflicts with what a document already has (a
  different given value, or any different value for a document already
  classified) fails that document; equal values are fine.
- Every file now goes through the [intake](configuration.md#intake) on its way to a
  cabinet: it is moved there and renamed when it is ingested, and its
  transcript `X.md` is written there, rather than next to the original
  file. Where it ends up in the cabinet is the same as before.
- `stow` transcribes the file before stowing it, even with every value
  given, so it needs an Anthropic API key (see
  [Transcription settings](ai-settings.md#transcription-settings)) and a supported file
  type, which `stow-file` didn't.
- `ingest DIR` handles a directory at its top level only: unlike
  `scan-dir`, subdirectories are left alone.
- The `source:` configuration key is no longer used and can be removed.
- Directory paths in the configuration must be absolute or start with `~`:
  the top-level and cabinet `target`, `intake` (and `FILEZ4EVA_INTAKE`) and
  the `transcripts` `root`. A relative one, which used to be taken from the
  directory the command ran in, is now a configuration error naming the
  key. To migrate, write each such path in full, e.g. `target:
  ~/Dropbox/accounts` rather than `target: Dropbox/accounts`. See
  [Configuration](configuration.md).
- Status lines on stderr count the files of each stage, e.g.
  `Transcribed 1 file | Stowed 1 file`, instead of
  `stow-file`'s `Done`. The destination path is still printed on stdout.

## Upgrading from version 5

Version 6 replaces the fixed `account` and `part` with fields named by each
cabinet's pattern:
- The default pattern is now `{date}-{title}`, directly under the target. To
  keep the old layout, set `pattern: '{date.year}/{account}/{date}-{part}'`.
  The prompts then come in the same order as before: date, account, part.
- `{year}` is now `{date.year}`, and `{ext}` is no longer used: the
  extension is always added. In a version 6 pattern, `{year}` or `{ext}`
  would be an ordinary field that you are prompted for.
- `stow-file --account/-a` and `--part/-p` are replaced by `--field/-f
  NAME=VALUE` (`stow-file` has since been removed; `stow` takes the same
  flags: see
  [Migrating from stow-file, scan-dir and process](#migrating-from-stow-file-scan-dir-and-process)).
- In a record on stdin, the fields (including `date`) are under `data:`.
- Field values are normalized to hyphen-separated-lower, so existing
  directories with capitals or spaces won't match new values.
- Tab completion no longer scans existing folders; it offers
  [learned values](learned-values.md) instead. Existing files are not moved.
