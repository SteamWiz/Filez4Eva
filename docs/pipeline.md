# The staged pipeline

## Which documents, in what order

This applies to the stage commands, `transcribe`, `classify`, `review` and
`stow`. (`ingest` always takes a path; see [Ingesting Files](ingest.md).)

Which documents a run works on:

- **A path (a file, or a directory):** those files only, which are new
  files. In a directory, the new files are the non-hidden regular files at
  its top level, in name order; subdirectories, hidden files (names
  starting with `.`) and symbolic links are left alone. They are all
  ingested, then all transcribed, then each one goes through the later
  stages (see below). No document already in the intake is touched.
- **A path in the intake** (the intake itself, a file in it, or anything
  under it, such as `archive/`, also through a symbolic link or `..`) is an
  error before anything moves. The message points to `--ingested`.
- **No path:** the documents already in the intake, that is, the files
  there with an `X.yml` [sidecar](sidecar.md) (`X.yml` and the
  transcript `X.md` belong to `X` and are not documents themselves).
  Nothing is ingested: a file in the intake with no sidecar (one dropped in
  by hand) is left alone, with a note on stderr
  (`Not ingested: FILE (left alone; filez4eva ingest INTAKE ingests it)`).
  Subdirectories of the intake, such as `archive/`, are never touched.
- **`--ingested NAME`** (repeatable): just those documents, where NAME is
  the document's file name in the intake (e.g. `20261025-140307-042.pdf`)
  or a path to it. They are taken in the order given; a name given twice
  counts once. Other documents in the intake aren't touched, not even for
  transcription. A NAME that isn't a document ingested in the intake, or
  `--ingested` together with a path, is an error before anything moves.

The order of work:

1. **Ingest** (path runs only): every new file is moved into the intake.
2. **Transcribe, in one batch:** every selected document that still needs
   a transcript is transcribed before any later stage starts on any
   document. For `transcribe`, that's the whole run.
3. **One document at a time:** for `classify`, `review` and `stow`, each
   document then goes through its remaining stages, from classify up to the
   command's stage, before the next document starts. Before a document is
   classified, its cabinet is chosen (prompting for it if needed; see
   [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen)).
   With `stow`, file 1 is classified, reviewed and stowed, then file 2 is
   classified, reviewed and stowed, and so on.

With no path, the most advanced documents come first in step 3: those
already reviewed, then those classified, then those only transcribed, in
name order within each group. So `filez4eva stow` first stows the documents
already reviewed, then reviews and stows the classified ones, then
classifies, reviews and stows the rest. With a path, the order is name
order; with `--ingested`, the order given.

If there is nothing to do (no documents, or every one already has the
command's stage), the command says so on stderr and exits 0, e.g.
`Nothing to classify (2 files already classified)`,
`Nothing to stow: the intake is empty` or
`Nothing to review: no files in /home/me/Scans`.

A document that fails at any stage is reported on stderr and drops out of
the run, which carries on with the others; quitting at review ends the run.
Under `--only`, nothing is ingested, and `classify`, `review` and `stow`
transcribe nothing: a file or document that lacks an earlier stage is
skipped with a note.

`filez4eva --help` lists the commands, and `filez4eva COMMAND --help`
describes one. Running `filez4eva` with no command is an error. The older
`stow-file`, `scan-dir` and `process` commands have been removed: see
[Migrating from stow-file, scan-dir and process](upgrading.md#migrating-from-stow-file-scan-dir-and-process).

## Progress output

Every command says on stderr which stage is running on which file, so a
long run never looks frozen. Stdout keeps only the result lines (paths),
so a script can still capture them.

- **Before each stage starts on a document**, a line names the stage and
  the document. For ingest, the file's path as given:
  `Ingesting /Users/me/Scans/Scan 10.14.03.pdf`. For the later stages, the
  document's name in the intake and its original name:
  `Transcribing 20261025-140307-042.pdf (Scan 10.14.03.pdf)`, then
  `Classifying ...`, `Reviewing ...` (the heading of the review display)
  and `Stowing ...`. With several cabinets, the `Classifying` line comes
  before the document's `Cabinet:` prompt. A document that already has the
  stage gets no line, and neither do classify and review when
  [complete given data](given-data.md) stands in for them.
- **After stowing**, a line with the stowed file's absolute path, e.g.
  `Stowed to /Users/me/Dropbox/accounts/2026/amazon/20261002-receipt.pdf`.
  Stdout still has just the path.
- **While the model is transcribing or classifying a document**, and
  stderr is a terminal, a spinner and the seconds elapsed are shown on one
  line, redrawn in place several times a second (e.g.
  `/ Transcribing... 12s`). When the call ends, the line is replaced with
  e.g. `Transcribed in 23s`; when it fails or is interrupted (Ctrl-C), the
  line is cleared and the error is reported as usual. When stderr isn't a
  terminal (piped or redirected), there's no spinner; the stage line is
  enough.

Errors and the status line at the end are as described above.
