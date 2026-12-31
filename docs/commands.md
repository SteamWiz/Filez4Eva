# Command Line Options

`filez4eva --help` lists the commands, and `filez4eva COMMAND --help` describes a command and its options. Always name the command: `filez4eva` with no command doesn't run one (it starts the [app protocol](#the-app-protocol) for other programs). A mistyped command, an unknown option, or arguments left over are a usage error: one line on stderr, exit status 2, and nothing runs.

Global options (before the command):
- `--config, -c CONFIG`: Path to the configuration file (see
  [Configuration](configuration.md))
- `--stream, -s STREAM`: A file to read instead of stdin (the source
  metadata for `ingest`, a given-data record for the other stage commands)
- `--ui, -u UI`: The user interface for prompts and menus (`shell`, the
  default, is the only one)

Every stage command runs its stage and every later one, through stow, and
never an earlier one: it only takes documents that have reached its stage
(see [Everything forward](pipeline.md#everything-forward)). Each failure
names the stage that failed, e.g. `Failed to stow ...` or
`Failed to classify ...`.

ingest command:
- `--meta, -m KEY=VALUE`: Record source metadata (repeatable)
- `path`: Path to the file, or directory of files, to ingest. If it's missing, `ingest` asks for it (`File or directory to ingest:`) at a terminal; without one, it says `missing path: File or directory to ingest` on stderr and exits with status 2, before anything moves.
- the later stages' options below: `--through`, `--cabinet`, `--date`,
  `--field` and `--manual`, e.g.
  `filez4eva ingest --manual -c accounts ~/Desktop/bill.pdf`. Stdin stays
  the source metadata, so a [given-data](given-data.md) record on stdin
  works only on the other stage commands, after ingest.

The other stage commands (`transcribe`, `classify`, `review` and `stow`)
all take (see [Which documents, in what order](pipeline.md#which-documents-in-what-order)):
- `ID ...`: Zero or more documents, in the intake or stowed, worked on
  in the order given, each carried on from the command's stage (done
  again if it's done). A document in the intake that hasn't reached the
  stage fails, untouched, with the command to run, e.g.
  `Not classified yet: run filez4eva classify 20261025-140307-042`, and
  the run carries on with the others. Each can be the document's ID (e.g.
  `20261025-140307-042`), its name in the intake
  (`20261025-140307-042.pdf`), its transcript's
  (`20261025-140307-042.pdf.md`) or its sidecar's
  (`20261025-140307-042.pdf.yml`), or a path to any of those (in the
  intake, or in `<intake>/archive/` for a stowed one). Without any (and
  no `--stowed`), every document in the intake at the command's stage
  that doesn't have it yet: `transcribe` takes the documents not
  transcribed, `classify` the transcribed ones not classified, `review`
  the classified ones not reviewed and also the reviewed ones still in
  the intake (e.g. after a failed stow, re-opening their review), and
  `stow` the ones ready to stow (reviewed, or with complete given data).
  Documents at an earlier stage are left alone, and stowed documents are
  never picked up. New files go through [`ingest`](ingest.md) first,
  which takes them through every stage.
- `--stowed PATH ...`: Stowed documents, by where the document or its
  transcript was stowed; one or more, so a shell glob works, as for
  `unstow`. Can be combined with IDs, given before `--stowed`.

A stowed document named either way is taken back out of storage, redone
from the command's stage, and stowed again where its new record says, all
in one run, e.g. `filez4eva review --stowed ~/Filed/2026/amazon/20261002-receipt.pdf`
to correct its values. If it isn't stowed again (quit, skip, Ctrl-C or a
failure), it stays where it was, as it was. A run that can't stow it again
(`--through` a stage before stow, or no terminal when it needs a review)
fails it before it is touched. See
[Re-filing a document stowed with the wrong values](recovery.md#re-filing-a-document-stowed-with-the-wrong-values).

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
  it, e.g. `filez4eva review --manual -c accounts 20261025-140307-042` (see
  [Filing without the AI](recovery.md#filing-without-the-ai)). `stow`
  never reviews, so `stow --manual` stows a document not transcribed or
  classified only with complete given data. Not with a `--through` before
  review.

A run with no terminal stops before review (see
[No terminal, no review](pipeline.md#no-terminal-no-review)).

`review ID` re-opens a document's saved review (see
[Reviewing a document again](recovery.md#reviewing-a-document-again)),
and re-files a stowed document. `review` with no IDs re-opens the review of
every document still in the intake too (e.g. one that failed to stow).
The old `review --again ID` and `--only` are gone; see
[Upgrading from version 6](upgrading.md#upgrading-from-version-6).

unstow command, the plain undo of a stow (see
[Undoing a stow](recovery.md#undoing-a-stow); to correct a stowed
document and file it again, name it to `review` instead); each document
named goes back to the intake, reviewed, all or nothing for the run, and
at least one must be named:
- `ID ...`: Stowed documents, by ID (any form, as above, or a path to the
  archived sidecar in `<intake>/archive/`)
- `--stowed PATH ...`: Where a document, or its transcript, was stowed;
  one or more, so a shell glob works (`--stowed ~/Filed/2026/amazon/*.pdf`).
  Can be combined with IDs, given before `--stowed` (everything after it
  is taken as a path)

list command, which shows what is in the intake and changes nothing (see
[Finding what is in the intake](recovery.md#finding-what-is-in-the-intake)):
takes no arguments; prints one line per document in the intake (ingested,
not yet stowed), oldest first, with its ID, file type, cabinet (`-` if
none), the last stage it completed (`?` if its sidecar is missing or
can't be read) and, once transcribed, its heading, e.g.
`20261025-140307-042  pdf  accounts  classify  Invoice 1234`

## The app protocol

Started with no command (`filez4eva`, or with just the global options, e.g. `filez4eva --config ~/filez4eva.yml`), Filez4Eva reads requests from other programs on stdin instead, in [WizLib's app protocol](https://wizlib.steamwiz.io/protocol.html) (JSON-RPC, one request per line), until stdin ends. `describe` lists the commands and their options. The stage commands and `ingest` can prompt in the middle of a run (for a document's cabinet, and at review), so they are marked `interactive` and only run on the command line; `list` and `unstow` can be run this way too.
