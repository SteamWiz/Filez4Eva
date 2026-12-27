# Stowing Files

To review and stow every document in the intake:

```bash
filez4eva stow
```

`stow` selects documents as in
[Which documents, in what order](pipeline.md#which-documents-in-what-order): the new
files given as the path, the documents already in the [intake](configuration.md#intake) (no
path), or the ones named with `--ingested`. New files are
[ingested](ingest.md), and every document that needs it is
[transcribed](transcribe.md), all up front. Then the documents come
one at a time: each is [classified](classify.md) and
[reviewed](review.md) if it hasn't been, then stowed, before the next
one starts. With no path, the most advanced come first: `filez4eva stow`
stows the documents already reviewed (without asking), then reviews and
stows the classified ones, then classifies, reviews and stows the rest. So
the main use case is:

```bash
filez4eva classify -c NAME ~/Scans   # unattended: ingest, transcribe, classify
filez4eva stow                       # interactive: confirm or update, then stow
```

As for `classify`, a document's cabinet is chosen before it is classified:
`--cabinet NAME` (or `-c NAME`) gives it for every document in the run that
has none saved yet; without it, and with several cabinets, `stow` prompts
`Cabinet:` for each such document. A `--cabinet` that differs from the
cabinet already saved for a document fails that document (e.g.
`filez4eva classify -c accounts ~/Scans`, then
`filez4eva stow -c memories`); the run carries on with the others.
`--date`, `--field` and a record on stdin give values for every document
too; with the cabinet and every field given, each document is stowed
without the model or any prompt (see [Given data](given-data.md)).

To review and stow every file in a directory in one interactive pass, give
the directory: `filez4eva stow ~/Scans`. That leaves the documents already
in the intake alone. To stow some of those, name them:
`filez4eva stow --ingested 20261025-140307-042.pdf`.

For each document that hasn't been reviewed, `stow` shows the proposed
record and offers the same menu as [`review`](review.md): confirm,
update, redo, skip, preview, delete or quit. A confirmed or updated
document is stowed
straight away, before the next one is shown. A document that was already
reviewed is stowed without asking. A skipped document stays in the intake
with its results, and the next `stow` offers it again.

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
`dest=$(filez4eva stow -d 20240213 -f title=receipt file.pdf)` (with
[complete given data](given-data.md), nothing else is printed on stdout and
nothing is asked).

- The cabinet and field values come from `results.review`.
- An existing file is never overwritten. If something already exists where
  the file, its transcript or its archived `X.yml` would go, the document
  fails before anything moves and stays in the intake (see
  [Recovering a document that failed to stow](recovery.md#recovering-a-document-that-failed-to-stow)).
- `--only` stows only documents already ingested, transcribed, classified
  and reviewed (a reviewed document needs no transcript, e.g. one reviewed
  with [`--manual`](recovery.md#filing-without-the-ai)). Any other file is left as it
  is, with a note on stderr (e.g. `Skipped FILE: not reviewed yet`), and counted in the status, e.g.
  `Skipped 1 file (not reviewed)`. Nothing is ingested, transcribed,
  classified or reviewed. So `filez4eva review --ingested NAME` followed by
  `filez4eva stow --only` stows just the reviewed documents, without any
  prompts and without dealing with the others.
- If a document fails, the error is reported on stderr and the run carries
  on with the next file. At the end, the documents that were stowed are
  printed and `stow` exits non-zero. If the file was stowed but its sidecar
  couldn't be archived, the error says where the file went.
- The whole configuration (cabinets and doctypes) and the given data are
  checked before any file is touched.

The status on stderr counts the files, e.g.
`Reviewed 2 files | Stowed 3 files | Skipped 1 file`, with `Quit` at the end
if you quit.
