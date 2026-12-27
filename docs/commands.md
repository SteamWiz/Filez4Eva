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
- `path`: Optional new files: a file, or a directory (top level only),
  outside the intake. Without it, the documents already in the intake.
- `--ingested NAME`: Work on this document already in the intake (its file
  name there, or a path to it) and no other; repeatable, taken in the order
  given; not with a path

`classify`, `review` and `stow` also take [given data](given-data.md) for
every document in the run (and a YAML record on stdin):
- `--cabinet, -c NAME`: The cabinet of every document in the run that has
  none saved yet, instead of a `Cabinet:` prompt for each one (see
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen))
- `--date, -d DATE`: The date of every document in the run, as YYYYMMDD
- `--field, -f NAME=VALUE`: The value of a field for every document in the
  run (repeatable)

transcribe command:
- `--only`: Transcribe only documents already ingested; skip other files

classify command:
- `--only`: Classify only documents already ingested and transcribed; skip
  other files

review command:
- `--only`: Review only documents already ingested, transcribed and
  classified; skip other files (with `--manual`: ingested)
- `--manual`: No transcription or classification; type each record in at
  blank (or given) prompts (see
  [Filing without the AI](recovery.md#filing-without-the-ai))
- `--again NAME`: Re-open the saved review of this document in the intake
  (its file name there, or a path to it); the old review is kept until the
  new one is saved. Not with a path, `--ingested`, `--only` or given data
  (see [Reviewing a document again](recovery.md#reviewing-a-document-again))

stow command:
- `--only`: Stow only documents already ingested, transcribed, classified
  and reviewed; skip other files (with complete given data: ingested and
  transcribed)
- `--manual`: No transcription or classification; type each record in at
  blank (or given) prompts, then stow it, e.g.
  `filez4eva stow --manual -c accounts ~/Desktop/bill.pdf` (see
  [Filing without the AI](recovery.md#filing-without-the-ai))

unstow command:
- `PATH`: Where a document, or its transcript, was stowed; the document
  goes back to the intake, reviewed (see [Undoing a stow](recovery.md#undoing-a-stow))
