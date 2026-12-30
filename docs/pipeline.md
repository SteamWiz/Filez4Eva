# The staged pipeline

## Everything forward

A document goes through five stages: **ingest**, **transcribe**,
**classify**, **review** and **stow**. Each stage has a command, and every
stage command means "this stage and everything after it": it runs its own
stage, then every later one, through stow.

- `filez4eva ingest ~/Desktop/bill.pdf` takes a new file all the way: it is
  ingested, transcribed, classified, reviewed and stowed.
- `filez4eva ingest ~/Scans` does the same for every new file in a folder.
- `filez4eva review` reviews every document in the intake that needs it,
  and stows each one as soon as it's confirmed.
- `filez4eva stow` stows every document in the intake, transcribing,
  classifying and reviewing it first where needed.

**`--through STAGE`** stops each document after STAGE. It works on every
stage command, `ingest` included, and STAGE is one of `ingest`,
`transcribe`, `classify`, `review` or `stow` (the default). A STAGE before
the command's own is an error, before anything moves (e.g.
`review --through classify`). For example:

- `filez4eva ingest --through classify -c accounts ~/Scans` ingests,
  transcribes and classifies, with no review: the unattended batch. Run
  `filez4eva review` later to review and stow the documents.
- `filez4eva classify --through classify` classifies the intake and stops.
- `filez4eva ingest --through ingest ~/Scans` just ingests.

Stdout has the paths from the run's last stage: the stowed paths, unless
`--through` stops earlier (then the transcripts, the classified or
reviewed documents, or the ingested files).

### No terminal, no review

Review is the one stage that needs you. When a run can't prompt, because
there is no terminal (e.g. it runs from a scheduler or with its input from
a file), it **stops before review** for every document that needs one: the
document keeps the stages it finished and is ready for `filez4eva review`.
The run says so on stderr, e.g.
`Stopped before review: 3 files (no terminal); run filez4eva review`, and
exits 0. A document whose [given data](given-data.md) is complete needs no
review, so it still goes on to stow. A YAML record piped on stdin doesn't,
by itself, count as no terminal: when a terminal is there, the prompts use
it.

## Which documents, in what order

New files go through [`ingest`](ingest.md), which takes a file or a
folder, then carries the new documents on. The other stage commands,
`transcribe`, `classify`, `review` and `stow`, work on documents already
in the intake and never take new files.

After ingest, a document is known by its **ID**: the stamp at the start of
its name in the intake, e.g. `20261025-140307-042` for
`20261025-140307-042.pdf`. A document is either in the intake (its `X.yml`
[sidecar](sidecar.md) next to it there) or stowed (its sidecar in
`<intake>/archive/`).

Which documents a stage command works on:

- **No IDs:** every document in the intake that doesn't have the command's
  stage yet, each one carried from where it is through stow. Documents
  already past that stage are left alone: `classify` doesn't touch
  classified documents, `review` doesn't touch reviewed ones, and `stow`
  takes every document in the intake. The documents in the intake are the
  files there with an `X.yml` sidecar (`X.yml` and the transcript `X.md`
  belong to `X` and are not documents themselves). A file in the intake
  with no sidecar (one dropped in by hand) is left alone, with a note on
  stderr (`Not ingested: FILE (left alone; filez4eva ingest INTAKE ingests
  it)`). Subdirectories of the intake, such as `archive/`, are never
  touched.
- **IDs** (zero or more, after the options): just those documents, in the
  order given, each carried on from the command's stage. A stowed
  document can be named too, by ID or with `--stowed PATH` (see
  [Stowed documents](#stowed-documents) below). A stage the
  document has already had is **done again**, and so is every later one:
  - `transcribe ID` transcribes it again (a new model call), then
    classifies, reviews and stows it;
  - `classify ID` classifies it again, with its saved cabinet and given
    data, then reviews and stows it;
  - `review ID` re-opens its review (see
    [Reviewing a document again](recovery.md#reviewing-a-document-again)),
    then stows it;
  - `stow ID` stows it, reviewing it first if it has no review.

  Stages the document is missing before the named one run first, e.g.
  `review ID` on a document that was never classified classifies it first.
  The old results stay in its sidecar until new ones are saved, so quitting
  or skipping at review leaves its review as it was.

  Each ID can be given as any of:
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
- is a file outside the intake where a document was stowed: the message
  suggests `--stowed PATH` instead.

The same goes for a `--stowed PATH` that no archived sidecar records as
stowed, or more than one does.

### Stowed documents

A stage command takes stowed documents as well as documents in the intake,
by ID (any form above, e.g. a path to the sidecar in `<intake>/archive/`)
or with `--stowed PATH ...` (one or more paths where a document or its
transcript was stowed, so a shell glob works). Both can be mixed with
documents in the intake in one run, and a document named twice counts
once. With no IDs and no `--stowed`, a stage command never picks up a
stowed document.

Each stowed document is taken back out of storage (its file and transcript
move back to the intake, as with [`unstow`](recovery.md#undoing-a-stow))
before the transcribe batch, redone from the command's stage and every
later one like any document named, and stowed again at the destination its
new record gives: `review ID` re-opens its review, `classify ID`
classifies it again and then reviews it, `transcribe ID` transcribes it
again first, and `stow ID` stows it again with the record it has. Once it
is stowed again, the [learned values](learned-values.md) count its new
record instead of its old one. The same destination as before is fine.

If it isn't stowed again (quit, skip, empty input at a prompt, Ctrl-C, or
a failure at any stage, stow included), it goes back where it was, as it
was: its files, its archived sidecar and the learned values. Quit ends the
run; after a skip or a failure the run carries on with the next document.

A run that can't stow it again fails it before it is touched, with a
message saying `filez4eva unstow ID` takes it out of storage instead:
`--through` a stage before stow, or no terminal when it needs a review
(it does for every stage command but `stow`). See
[Re-filing a document stowed with the wrong values](recovery.md#re-filing-a-document-stowed-with-the-wrong-values).

The order of work:

1. **Ingest** (`ingest` only): every new file is moved into the intake.
2. **Transcribe, in one batch:** every selected document that still needs
   a transcript is transcribed before any later stage starts on any
   document. A reviewed document needs no transcript to be stowed.
3. **One document at a time:** each document then goes through its
   remaining stages, classify, review and stow (up to `--through`), before
   the next document starts. Before a document is classified, its cabinet
   is chosen (prompting for it if needed; see
   [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen)).
   So file 1 is classified, reviewed and stowed, then file 2 is
   classified, reviewed and stowed, and so on.

With no IDs, the most advanced documents come first in step 3: those
already reviewed, then those classified, then those only transcribed, in
name order within each group. So `filez4eva stow` first stows the documents
already reviewed, then reviews and stows the classified ones, then
classifies, reviews and stows the rest. With IDs (and for `ingest`), the
order given.

If there is nothing to do (no documents, or every one is already past the
command's stage), the command says so on stderr and exits 0, e.g.
`Nothing to classify (2 files already classified)` or
`Nothing to stow: the intake is empty`.

Quitting or failing part-way: a document in the intake keeps the stages it
finished. Quitting at review ends the run; skipping a document moves on to
the next one; a document that fails at any stage is reported on stderr and
drops out of the run, which carries on with the others (and exits
non-zero at the end).

To see which documents are left in the intake and the last stage each one
completed, run `filez4eva list` (see
[Finding what is in the intake](recovery.md#finding-what-is-in-the-intake)).

`filez4eva --help` lists the commands, and `filez4eva COMMAND --help`
describes one. Running `filez4eva` with no command is an error. The older
`stow-file`, `scan-dir` and `process` commands have been removed: see
[Migrating from stow-file, scan-dir and process](upgrading.md#migrating-from-stow-file-scan-dir-and-process).

## Progress output

Every command says on stderr which stage is running on which file, so a
long run never looks frozen. Stdout keeps only the result lines (paths
from the run's last stage), so a script can still capture them.

- **Before each stage starts on a document**, a line names the stage and
  the document. For `ingest`, the file's path as given:
  `Ingesting /Users/me/Scans/Scan 10.14.03.pdf`. For the stage commands,
  the document's name in the intake and its original name:
  `Transcribing 20261025-140307-042.pdf (Scan 10.14.03.pdf)`, then
  `Classifying ...`, `Reviewing ...` (the heading of the review display)
  and `Stowing ...`. With several cabinets, the `Classifying` line comes
  before the document's `Cabinet:` prompt. A stage that doesn't run on a
  document gets no line, so neither do classify and review when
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
