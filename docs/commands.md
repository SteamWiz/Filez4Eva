# Command Line Options

`filez4eva --help` lists the commands, and `filez4eva COMMAND --help`
describes a command and its options.

Global options:
- `--config PATH`: Specify path to config file
- `--debug`: Enable debug output

ingest command:
- `--meta, -m KEY=VALUE`: Record source metadata (repeatable)
- `path`: Path to the file, or directory of files, to ingest

The stage commands (`transcribe`, `classify`, `review` and `stow`) all take
(see [Which documents, in what order](pipeline.md#which-documents-in-what-order)):
- `ID ...`: Zero or more documents in the intake, worked on in the order
  given. Each can be the document's ID (e.g. `20261025-140307-042`), its
  name in the intake (`20261025-140307-042.pdf`), its transcript's
  (`20261025-140307-042.pdf.md`) or its sidecar's
  (`20261025-140307-042.pdf.yml`), or a path to any of those. Without any,
  every document in the intake. New files go through
  [`ingest`](ingest.md) first; a stowed document is an error
  (`filez4eva unstow ID` takes it back out).

`classify`, `review` and `stow` also take [given data](given-data.md) for
every document in the run (and a YAML record on stdin):
- `--cabinet, -c NAME`: The cabinet of every document in the run that has
  none saved yet, instead of a `Cabinet:` prompt for each one (see
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen))
- `--date, -d DATE`: The date of every document in the run, as YYYYMMDD
- `--field, -f NAME=VALUE`: The value of a field for every document in the
  run (repeatable)

transcribe command:
- `--only`: Transcribe only documents already ingested

classify command:
- `--only`: Classify only documents already ingested and transcribed; skip
  other files

review command:
- `--only`: Review only documents already ingested, transcribed and
  classified; skip other files (with `--manual`: ingested)
- `--manual`: No transcription or classification; type each record in at
  blank (or given) prompts (see
  [Filing without the AI](recovery.md#filing-without-the-ai))
- `--again ID`: Re-open the saved review of this document in the intake
  (any form of ID, as above); the old review is kept until the new one is
  saved. Not with other IDs, `--only` or given data (see
  [Reviewing a document again](recovery.md#reviewing-a-document-again))

stow command:
- `--only`: Stow only documents already ingested, transcribed, classified
  and reviewed; skip other files (with complete given data: ingested and
  transcribed)
- `--manual`: No transcription or classification; type each record in at
  blank (or given) prompts, then stow it, e.g.
  `filez4eva stow --manual -c accounts 20261025-140307-042` (see
  [Filing without the AI](recovery.md#filing-without-the-ai))

unstow command (see [Undoing a stow](recovery.md#undoing-a-stow)); each
document named goes back to the intake, reviewed, all or nothing for the
run, and at least one must be named:
- `ID ...`: Stowed documents, by ID (any form, as above, or a path to the
  archived sidecar in `<intake>/archive/`)
- `--stowed PATH ...`: Where a document, or its transcript, was stowed;
  one or more, so a shell glob works (`--stowed ~/Filed/2026/amazon/*.pdf`).
  Can be combined with IDs, given before `--stowed` (everything after it
  is taken as a path)
