# Stowing Files

To stow every document in the intake that is ready to stow:

```bash
filez4eva stow
```

`stow` selects documents as in
[Which documents, in what order](pipeline.md#which-documents-in-what-order): the
documents in the [intake](configuration.md#intake) that are ready to stow
(no IDs), or the ones named by ID. A document is ready to stow when it is
[reviewed](review.md), or its [given data](given-data.md) is complete
(after it is [transcribed](transcribe.md), unless `--manual`). `stow` never
runs an earlier stage: with no IDs, the documents not ready are left
alone (`Nothing to stow (2 files at an earlier stage)` if none is ready),
and a document named by ID that isn't ready fails, unchanged, with the
command to run (e.g. `Not reviewed yet: run filez4eva review ID`). To
review documents and stow them, run [`filez4eva review`](review.md), which
stows each one as soon as it's confirmed. New files go through
[`ingest`](ingest.md) first. Every stage command ends with stow (see
[Everything forward](pipeline.md#everything-forward)), so the main use
case is just:

```bash
filez4eva ingest ~/Scans       # ingest, transcribe, classify, review and stow every new file
```

or, with the slow part unattended:

```bash
filez4eva ingest --through classify -c NAME ~/Scans   # unattended: ingest, transcribe, classify
filez4eva review                                      # interactive: confirm or update, then stow
```

As for `classify`, a document's cabinet is chosen before it is classified:
`--cabinet NAME` (or `-c NAME`) gives it for every document in the run that
has none saved yet; without it, and with several cabinets, `stow` prompts
`Cabinet:` for each such document. A `--cabinet` that differs from the
cabinet already saved for a document fails that document (e.g.
`filez4eva classify --through classify -c accounts`, then
`filez4eva review -c memories`); the run carries on with the others.
`--date`, `--field` and a record on stdin give values for every document
too; with the cabinet and every field given, each document is stowed
without the model or any prompt (see [Given data](given-data.md)).

To review and stow every file in a directory in one interactive pass,
ingest it: `filez4eva ingest ~/Scans`. To stow just some documents in the
intake, name them by ID:
`filez4eva stow 20261025-140307-042 20261025-140307-043`. `stow` never
prompts: every document it takes is stowed without asking, so it runs
the same with no terminal.

To review documents, use [`review`](review.md): it shows each proposed
record with the menu (confirm, update, redo, skip, preview, delete or
quit) and stows each confirmed or updated document straight away, before
the next one is shown. A skipped document stays in the intake with its
results, and the next `review` offers it again.

Stowing a document:

1. moves the file into the cabinet's target, named by the cabinet's
   [pattern](pattern.md) with the file's extension kept, and its
   transcript `X.md` with it, named after the stowed file: by default next
   to it (`.../20261002-receipt.pdf` gets `.../20261002-receipt.pdf.md`),
   or in a parallel tree (see [Transcript location](transcripts.md)).
   A [text document](transcribe.md#text-documents) is its own transcript, so it moves
   alone. Missing directories are created. If the transcript can't be
   moved, the file is moved back. Stowing records no
   [learned values](learned-values.md): they were recorded when the record
   was reviewed.
2. records `results.stow` in its sidecar `X.yml`: when it was stowed and
   where the file went (see [The X.yml sidecar](sidecar.md)).
3. moves `X.yml` to `<intake>/archive/`, for later reference.

The absolute destination path is printed on stdout (and, on stderr,
`Stowed to` the same path; see [Progress output](pipeline.md#progress-output)), so a
script can capture it, e.g.
`dest=$(filez4eva ingest -d 20240213 -f title=receipt file.pdf)`, or
`dest=$(filez4eva stow -d 20240213 -f title=receipt ID)` for a document
already transcribed in the intake (for one only ingested,
`dest=$(filez4eva transcribe -d 20240213 -f title=receipt ID)`) (with
[complete given data](given-data.md), nothing else is printed on stdout and
nothing is asked).

- The cabinet and field values come from `results.review`.
- An existing file is never overwritten. If something already exists where
  the file, its transcript or its archived `X.yml` would go, the document
  fails before anything moves and stays in the intake (see
  [Recovering a document that failed to stow](recovery.md#recovering-a-document-that-failed-to-stow)).
- A reviewed document needs no transcript to be stowed (e.g. one reviewed
  with [`--manual`](recovery.md#filing-without-the-ai)): it isn't
  transcribed first.
- If a document fails, the error is reported on stderr, naming the stage
  that failed (e.g. `Failed to stow 20261025-140307-042.pdf: File already exists at ...`),
  and the run carries on with the next file. At the end, the documents that were stowed are
  printed and `stow` exits non-zero. If the file was stowed but its sidecar
  couldn't be archived, the error says where the file went.
- The whole configuration (cabinets and doctypes) and the given data are
  checked before any file is touched.

The status on stderr counts the files, e.g.
`Reviewed 2 files | Stowed 3 files | Skipped 1 file`, with `Quit` at the end
if you quit.
