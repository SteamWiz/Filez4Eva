# Upgrading

## Upgrading from version 7

**Stage commands never run an earlier stage.** Each stage command still
runs its own stage and every later one, through stow, but it only takes
documents that have reached its stage: `review` never transcribes or
classifies, and `stow` never transcribes, classifies or reviews. See
[Everything forward](pipeline.md#everything-forward).

| Instead of | Use |
|------------|-----|
| `filez4eva stow` (review what needs it, then stow everything) | `filez4eva review`, which reviews and stows; `filez4eva stow` stows just the documents already reviewed |
| `filez4eva review` on documents not classified yet | `filez4eva classify` (or `transcribe`, for documents not transcribed yet), which goes on to review and stow |
| `dest=$(filez4eva stow -d DATE -f NAME=VALUE ID)` for a document just ingested | `dest=$(filez4eva transcribe -d DATE -f NAME=VALUE ID)` (`stow` still works for a transcribed document) |
| `filez4eva stow --manual -c NAME ID` | `filez4eva review --manual -c NAME ID` |

- **With no IDs**, a stage command takes only the documents at its stage
  and leaves the others alone, e.g.
  `Nothing to stow (2 files at an earlier stage)`. `filez4eva list` shows
  where each document is.
- **Named documents** that haven't reached the command's stage fail,
  untouched, with the command to run, e.g.
  `Not classified yet: run filez4eva classify 20261025-140307-042`; the
  run carries on with the others.
- **`review` with no IDs re-opens reviews still in the intake**, e.g. a
  document that failed to stow, as `review ID` does, then stows it. A
  document reviewed without a classification (with `--manual`, or from
  complete given data) is re-opened as with `--manual` rather than being
  classified first.
- **Failure messages name the stage that failed**, e.g.
  `Failed to stow ...` for a stow failure in a `review` or `ingest` run
  (it used to name the command, e.g. `Failed to ingest ...`), and the
  count at the end says `1 of 3 files failed`.
- `ingest` is unchanged: it takes a new file through every stage.

**Filez4Eva now runs on WizLib 5** (and Kwark 5). The commands, their options and the review menu work as before; a few things around them change:

| Instead of | Now |
|------------|-----|
| `filez4eva` with no command: an error (`Unknown command None`, exit status 1) | Name the command. `filez4eva` with no command (or only `--config`, `--stream` or `--ui`) runs none: it reads requests from other programs on stdin until stdin ends (see [The app protocol](commands.md#the-app-protocol)) |
| A mistyped command, an unknown option or arguments left over: exit status 1 | One line on stderr, e.g. `filez4eva: error: unrecognized arguments: --again`, exit status 2, and nothing runs |
| `filez4eva ingest` with no path: an error (`ingest needs a path`, exit status 1) | At a terminal, `ingest` asks for it (`File or directory to ingest:`); with no terminal, `missing path: File or directory to ingest` on stderr, exit status 2 |

- Scripts that check for exit status 1 after a usage error should check for a non-zero status (2) instead. Errors while a command runs (a bad setting, a document that fails) still exit with status 1.
- `--stowed PATH ...` still takes one or more paths, so a shell glob works; `--stowed A --stowed B` works too.

## Upgrading from version 6

**Every stage command now runs forward, through stow.** `ingest`,
`transcribe`, `classify`, `review` and `stow` run their stage and every
later one, so `filez4eva ingest FILE` files a new file all the way, and
`filez4eva review` reviews and stows every document in the intake that
needs it. `--through STAGE` stops each document after STAGE, and a run with
no terminal stops before review on its own. See
[Everything forward](pipeline.md#everything-forward).

| Instead of | Use |
|------------|-----|
| `filez4eva stow FILE` | `filez4eva ingest FILE` |
| `filez4eva stow ~/Scans` | `filez4eva ingest ~/Scans` |
| `filez4eva classify -c NAME ~/Scans` | `filez4eva ingest --through classify -c NAME ~/Scans` |
| `filez4eva stow --manual -c NAME FILE` | `filez4eva ingest --manual -c NAME FILE` |
| `dest=$(filez4eva stow -d DATE -f NAME=VALUE FILE)` | `dest=$(filez4eva ingest -d DATE -f NAME=VALUE FILE)` |
| `filez4eva ingest ~/Scans` (just ingest) | `filez4eva ingest --through ingest ~/Scans` |
| `filez4eva classify -c NAME` (the intake, then stop) | `filez4eva classify --through classify -c NAME` |
| `filez4eva review` (review, don't stow) | `filez4eva review --through review` |
| `filez4eva review --again ID` | `filez4eva review ID` (it then stows the document; add `--through review` to keep it in the intake) |
| `filez4eva review --again ID`, then `filez4eva stow ID` | `filez4eva review ID` |
| `filez4eva stow --only` (just the reviewed documents) | `filez4eva stow ID ...` with their IDs |
| `filez4eva classify --only` | `filez4eva classify --through classify ID ...` with the IDs of the transcribed documents |

- **`review --again` and `--only` are gone**, and using either gives the
  usual error for an unknown option. Naming a document to a stage command
  replaces `--again`: `review ID` re-opens its review, `classify ID`
  classifies it again (with its saved cabinet and given data), and
  `transcribe ID` transcribes it again, each then carrying on through
  stow. Several IDs work, and given data that matches the saved record is
  fine. See
  [Reviewing a document again](recovery.md#reviewing-a-document-again).
- **With no IDs, a stage command takes only the documents that don't have
  its stage yet.** `review` leaves reviewed documents alone and `classify`
  classified ones (`Already reviewed` and the like are no longer counted
  in the status); `stow` still takes every document in the intake.
- **`ingest` takes the later stages' options:** `--through`, `--cabinet`,
  `--date`, `--field` and `--manual`. Its stdin is still the source
  metadata, so a given-data record on stdin works only on the other stage
  commands, after ingest. With `--through ingest` it prints the new paths
  as before; otherwise it prints what the run's last stage prints (the
  stowed paths, by default).
- **`transcribe` takes `--cabinet`, `--date` and `--field`** too, since it
  now goes on through classify. A run that goes on to review files a file
  transcribe can't handle (e.g. `.docx`) by hand, as `review` and `stow`
  did; `--through transcribe` or `--through classify` still fails it.
- **No terminal, no review:** a run that can't prompt (e.g. from cron)
  stops each document that needs a review before review, says
  `Stopped before review: N files (no terminal); run filez4eva review` on
  stderr, and exits 0.

Also in version 7: after ingest, a document is known by its **ID**, the stamp at the start of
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
  command works on the documents in the intake.
- **New files go through `ingest`.** The stage commands no longer take a
  file or directory of new files: a file that isn't an ingested document
  (e.g. `~/Desktop/bill.pdf`) is an error suggesting
  `filez4eva ingest PATH`, which now carries the new files on through stow
  (see the table above).
- **A stowed document named to a stage command is redone and stowed
  again in one run.** `transcribe`, `classify`, `review` and `stow` take
  stowed documents by ID or with `--stowed PATH ...` (as on `unstow`),
  mixed with documents in the intake if you like. Each is taken back out
  of storage, redone from the command's stage, and stowed again where its
  new record says, with the learned values counting the new record only;
  if you quit or anything fails, it stays where it was, as it was. A run
  that can't stow it again (`--through` a stage before stow, or no
  terminal when it needs a review) fails it before it is touched. See
  [Re-filing a document stowed with the wrong values](recovery.md#re-filing-a-document-stowed-with-the-wrong-values).

  | Instead of | Use |
  |------------|-----|
  | `filez4eva unstow ID`, then `filez4eva review ID` | `filez4eva review ID` |
  | `filez4eva unstow PATH`, then `filez4eva review ID` | `filez4eva review --stowed PATH` |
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
error too. Use the [five commands](getting-started.md#the-five-commands) instead.
`ingest` takes each file all the way to its cabinet (see
[Upgrading from version 6](#upgrading-from-version-6)); `ID` is a
document's ID in the intake.

| Instead of | Use |
|------------|-----|
| `filez4eva stow-file FILE` with `--date`, `--field NAME=VALUE` or a record on stdin (and possibly `--cabinet`) giving every value | `filez4eva ingest FILE` with the same flags (or `filez4eva ingest --through ingest FILE`, then `filez4eva stow ID` with the stdin record): no model call and no prompts, and only the destination is printed. See [Given data](given-data.md). |
| `filez4eva stow-file FILE` with some values given, typing the rest at the prompts | `filez4eva ingest FILE` with the values you know (e.g. `filez4eva ingest -c CABINET -d DATE FILE`): the model proposes the rest, and you confirm or update the record. Nothing is prompted for before the run. |
| `filez4eva stow-file FILE`, typing every value at the prompts | `filez4eva ingest -c CABINET FILE` to have the model propose the values for that cabinet, which you confirm or update (update edits every value), or `filez4eva ingest --manual -c CABINET FILE` to type them in. |
| `filez4eva scan-dir DIR`, or `filez4eva` on its own with `source:` configured | `filez4eva ingest DIR` for one interactive pass; or `filez4eva ingest --through classify -c NAME DIR` (unattended), then `filez4eva review`. The menu offers confirm, update, redo, skip, preview, delete and quit. |
| `filez4eva process FILE` | `filez4eva ingest FILE`: it asks for the cabinet if there are several, transcribes and classifies the file, asks you to confirm or update the record, then stows it. |
| `filez4eva process --cabinet NAME FILE` | `filez4eva ingest --cabinet NAME FILE`. |
| `filez4eva process --dry-run FILE` | `filez4eva ingest --through review FILE`, which saves the confirmed record without moving the file into a cabinet; then `filez4eva stow`. |

Differences to be aware of:

- **You choose the cabinet; the model never picks it.** With several
  cabinets and no `-c NAME`, `classify` (and `review` and `stow`, for a
  document they classify) prompts `Cabinet:` for each document before
  classifying it. The unattended main use is now
  `filez4eva ingest --through classify -c NAME ~/Scans`. See
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).
- `review` no longer has a `Cabinet:` prompt when you accept a record:
  the cabinet saved before classify is used. Confirm (c) now saves the
  proposed record as it is, without prompts; update (u) edits the values,
  and redo (r) changes the cabinet and classifies again.
- [Given data](given-data.md) (`--cabinet`, `--date` and `--field`, and a
  record on stdin on every stage command but `ingest`) works on every stage
  command, for every document in the run: the new files on `ingest`, and
  on the other stage commands the documents in the intake or the ones
  named by ID. Only the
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
