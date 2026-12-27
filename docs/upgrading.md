# Upgrading

## Migrating from stow-file, scan-dir and process

The `stow-file`, `scan-dir` and `process` commands have been removed, with
no aliases: running one gives the usual error for an unknown command.
Running `filez4eva` with no command no longer scans a directory; it is an
error too. Use the [five commands](getting-started.md#the-five-commands) instead:

| Instead of | Use |
|------------|-----|
| `filez4eva stow-file FILE` with `--date`, `--field NAME=VALUE` or a record on stdin (and possibly `--cabinet`) giving every value | `filez4eva stow FILE` with the same flags or stdin record: no model call and no prompts, and only the destination is printed. The same works for a directory or the intake. See [Given data](given-data.md). |
| `filez4eva stow-file FILE` with some values given, typing the rest at the prompts | `filez4eva stow FILE` with the values you know (e.g. `filez4eva stow -c CABINET -d DATE FILE`): the model proposes the rest, and you confirm or update the record. Nothing is prompted for before the run. |
| `filez4eva stow-file FILE`, typing every value at the prompts | `filez4eva stow -c CABINET FILE` to have the model propose the values for that cabinet, which you confirm or update (update edits every value). |
| `filez4eva scan-dir DIR`, or `filez4eva` on its own with `source:` configured | `filez4eva classify -c NAME DIR` (unattended), then `filez4eva stow`; or `filez4eva stow DIR` for one interactive pass. The menu offers confirm, update, redo, skip, preview, delete and quit. |
| `filez4eva process FILE` | `filez4eva stow FILE`: it asks for the cabinet if there are several, transcribes and classifies the file, asks you to confirm or update the record, then stows it. |
| `filez4eva process --cabinet NAME FILE` | `filez4eva stow --cabinet NAME FILE`, or `filez4eva classify --cabinet NAME FILE`, then `filez4eva stow`. |
| `filez4eva process --dry-run FILE` | `filez4eva review FILE`, which saves the confirmed record without moving the file into a cabinet; then `filez4eva stow`. |

Differences to be aware of:

- **You choose the cabinet; the model never picks it.** With several
  cabinets and no `-c NAME`, `classify` (and `review` and `stow`, for a
  document they classify) prompts `Cabinet:` for each document before
  classifying it. The unattended main use is now
  `filez4eva classify -c NAME ~/Scans`. See
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).
- `review` no longer has a `Cabinet:` prompt when you accept a record:
  the cabinet saved before classify is used. Confirm (c) now saves the
  proposed record as it is, without prompts; update (u) edits the values,
  and redo (r) changes the cabinet and classifies again.
- [Given data](given-data.md) (`--cabinet`, `--date`, `--field` and a record
  on stdin) works on `classify`, `review` and `stow`, for every document in
  the run: a file, a directory, the intake or `--ingested`. Only the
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
- `stow FILE` transcribes the file before stowing it, even with every value
  given, so it needs an Anthropic API key (see
  [Transcription settings](ai-settings.md#transcription-settings)) and a supported file
  type, which `stow-file` didn't.
- A directory is handled at its top level only: unlike `scan-dir`,
  subdirectories are left alone.
- The `source:` configuration key is no longer used and can be removed.
- Directory paths in the configuration must be absolute or start with `~`:
  the top-level and cabinet `target`, `intake` (and `FILEZ4EVA_INTAKE`) and
  the `transcripts` `root`. A relative one, which used to be taken from the
  directory the command ran in, is now a configuration error naming the
  key. To migrate, write each such path in full, e.g. `target:
  ~/Dropbox/accounts` rather than `target: Dropbox/accounts`. See
  [Configuration](configuration.md).
- Status lines on stderr count the files of each stage, e.g.
  `Ingested 1 file | Transcribed 1 file | Stowed 1 file`, instead of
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
