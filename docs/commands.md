# Command Line Options

`filez4eva --help` lists the commands, and `filez4eva COMMAND --help`
describes a command and its options.

Global options:
- `--config PATH`: Specify path to config file
- `--debug`: Enable debug output

Every stage command runs its stage and every later one, through stow
(see [Everything forward](pipeline.md#everything-forward)).

ingest command:
- `--meta, -m KEY=VALUE`: Record source metadata (repeatable)
- `path`: Path to the file, or directory of files, to ingest
- the later stages' options below: `--through`, `--cabinet`, `--date`,
  `--field` and `--manual`, e.g.
  `filez4eva ingest --manual -c accounts ~/Desktop/bill.pdf`. Stdin stays
  the source metadata, so a [given-data](given-data.md) record on stdin
  works only on the other stage commands, after ingest.

The other stage commands (`transcribe`, `classify`, `review` and `stow`)
all take (see [Which documents, in what order](pipeline.md#which-documents-in-what-order)):
- `ID ...`: Zero or more documents in the intake, worked on in the order
  given, each carried on from the command's stage (done again if it's
  done). Each can be the document's ID (e.g. `20261025-140307-042`), its
  name in the intake (`20261025-140307-042.pdf`), its transcript's
  (`20261025-140307-042.pdf.md`) or its sidecar's
  (`20261025-140307-042.pdf.yml`), or a path to any of those. Without any,
  every document in the intake that doesn't have the command's stage yet
  (for `stow`, every document in the intake). New files go through
  [`ingest`](ingest.md) first; a stowed document is an error
  (`filez4eva unstow ID` takes it back out).

Every stage command, `ingest` included, also takes:
- `--through STAGE`: Stop each document after STAGE (`ingest`,
  `transcribe`, `classify`, `review` or `stow`; default `stow`). A STAGE
  before the command's own is an error, e.g.
  `filez4eva ingest --through classify ~/Scans` (the unattended batch) or
  `filez4eva classify --through classify`
- [given data](given-data.md) for every document in the run (and, except
  for `ingest`, a YAML record on stdin):
  - `--cabinet, -c NAME`: The cabinet of every document in the run that has
    none saved yet, instead of a `Cabinet:` prompt for each one (see
    [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen))
  - `--date, -d DATE`: The date of every document in the run, as YYYYMMDD
  - `--field, -f NAME=VALUE`: The value of a field for every document in
    the run (repeatable)

`ingest`, `review` and `stow` also take:
- `--manual`: No transcription or classification; type each record in at
  blank (or given) prompts, then confirm it at the review menu and stow
  it, e.g. `filez4eva stow --manual -c accounts 20261025-140307-042` (see
  [Filing without the AI](recovery.md#filing-without-the-ai)). Not with a
  `--through` before review.

A run with no terminal stops before review (see
[No terminal, no review](pipeline.md#no-terminal-no-review)).

`review ID` re-opens a document's saved review (see
[Reviewing a document again](recovery.md#reviewing-a-document-again)).
The old `review --again ID` and `--only` are gone; see
[Upgrading from version 6](upgrading.md#upgrading-from-version-6).

unstow command (see [Undoing a stow](recovery.md#undoing-a-stow)); each
document named goes back to the intake, reviewed, all or nothing for the
run, and at least one must be named:
- `ID ...`: Stowed documents, by ID (any form, as above, or a path to the
  archived sidecar in `<intake>/archive/`)
- `--stowed PATH ...`: Where a document, or its transcript, was stowed;
  one or more, so a shell glob works (`--stowed ~/Filed/2026/amazon/*.pdf`).
  Can be combined with IDs, given before `--stowed` (everything after it
  is taken as a path)
