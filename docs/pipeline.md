# The staged pipeline

## Which documents, in what order

This applies to the stage commands, `transcribe`, `classify`, `review` and
`stow`. New files go through [`ingest`](ingest.md) first: the stage
commands never take new files. So filing a new file takes two commands,
e.g. `filez4eva ingest ~/Desktop/bill.pdf`, then `filez4eva stow`.

After ingest, a document is known by its **ID**: the stamp at the start of
its name in the intake, e.g. `20261025-140307-042` for
`20261025-140307-042.pdf`. A document is either in the intake (its `X.yml`
[sidecar](sidecar.md) next to it there) or stowed (its sidecar in
`<intake>/archive/`).

Which documents a run works on:

- **No IDs:** the documents in the intake, that is, the files there with
  an `X.yml` sidecar (`X.yml` and the transcript `X.md` belong to `X` and
  are not documents themselves). A file in the intake with no sidecar (one
  dropped in by hand) is left alone, with a note on stderr
  (`Not ingested: FILE (left alone; filez4eva ingest INTAKE ingests it)`).
  Subdirectories of the intake, such as `archive/`, are never touched.
- **IDs** (zero or more, after the options): just those documents, in the
  order given. Each can be given as any of:
  - the ID (`20261025-140307-042`);
  - the document's name in the intake (`20261025-140307-042.pdf`), its
    transcript's (`20261025-140307-042.pdf.md`) or its sidecar's
    (`20261025-140307-042.pdf.yml`);
  - a path to any of those, in the intake or in `<intake>/archive/`.

  All forms find the same document, and a document named twice, in any
  form, counts once. Other documents in the intake aren't touched, not
  even for transcription.

Every ID is looked up before anything moves, and the run stops with an
error, changing nothing, if one:

- matches no document, or more than one (the message names the ID and,
  for more than one, the candidates; name one of them in full, e.g.
  `20261025-140307-042.pdf`). Matching is exact: there is no prefix or
  fuzzy matching;
- is an existing file that isn't an ingested document, such as
  `~/Desktop/bill.pdf` or a file dropped in the intake by hand: the
  message suggests `filez4eva ingest PATH`;
- is a stowed document: the message says that `filez4eva unstow ID` takes
  it back out (see [Undoing a stow](recovery.md#undoing-a-stow)).

The order of work:

1. **Transcribe, in one batch:** every selected document that still needs
   a transcript is transcribed before any later stage starts on any
   document. For `transcribe`, that's the whole run.
2. **One document at a time:** for `classify`, `review` and `stow`, each
   document then goes through its remaining stages, from classify up to the
   command's stage, before the next document starts. Before a document is
   classified, its cabinet is chosen (prompting for it if needed; see
   [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen)).
   With `stow`, file 1 is classified, reviewed and stowed, then file 2 is
   classified, reviewed and stowed, and so on.

With no IDs, the most advanced documents come first in step 2: those
already reviewed, then those classified, then those only transcribed, in
name order within each group. So `filez4eva stow` first stows the documents
already reviewed, then reviews and stows the classified ones, then
classifies, reviews and stows the rest. With IDs, the order given.

If there is nothing to do (no documents, or every one already has the
command's stage), the command says so on stderr and exits 0, e.g.
`Nothing to classify (2 files already classified)` or
`Nothing to stow: the intake is empty`.

A document that fails at any stage is reported on stderr and drops out of
the run, which carries on with the others; quitting at review ends the run.
Under `--only`, `classify`, `review` and `stow` transcribe nothing: a
document that lacks an earlier stage is skipped with a note.

`filez4eva --help` lists the commands, and `filez4eva COMMAND --help`
describes one. Running `filez4eva` with no command is an error. The older
`stow-file`, `scan-dir` and `process` commands have been removed: see
[Migrating from stow-file, scan-dir and process](upgrading.md#migrating-from-stow-file-scan-dir-and-process).

## Progress output

Every command says on stderr which stage is running on which file, so a
long run never looks frozen. Stdout keeps only the result lines (paths),
so a script can still capture them.

- **Before each stage starts on a document**, a line names the stage and
  the document. For `ingest`, the file's path as given:
  `Ingesting /Users/me/Scans/Scan 10.14.03.pdf`. For the stage commands,
  the document's name in the intake and its original name:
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
