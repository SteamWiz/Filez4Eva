# Classifying Files

To have an AI model classify documents so they can be filed, and stop
there (the unattended batch):

```bash
filez4eva ingest --through classify -c NAME ~/Scans
```

or, for documents already in the intake:

```bash
filez4eva classify --through classify -c NAME
```

Like every stage command, `classify` runs its stage and every later one,
so without `--through classify` it goes on to review and stow each
document (see [Everything forward](pipeline.md#everything-forward)); a run
with no terminal stops before review on its own.

`classify` works on documents in the [intake](configuration.md#intake), selected as in
[Which documents, in what order](pipeline.md#which-documents-in-what-order): the
documents in the intake that are [transcribed](transcribe.md) and not
classified yet (no IDs), or the ones named by ID. New files go through
[`ingest`](ingest.md) first. `classify` never transcribes: with no IDs, a
document not transcribed yet (e.g. its transcription failed) is left
alone, and one named by ID fails, unchanged, with
`Not transcribed yet: run filez4eva transcribe ID`. So after `filez4eva ingest --through classify -c NAME ~/Scans`,
every file that was in `~/Scans` is in the intake with its transcript
`X.md` and its sidecar `X.yml`, classified and ready for
`filez4eva review`.

Each document's [cabinet](cabinets.md) is chosen just before it is
classified, and saved as `results.given` in its sidecar; the model never
picks it. It is the cabinet already saved for the document, otherwise
`--cabinet NAME` (or `-c NAME`), otherwise the only cabinet when just one is
configured. **With several cabinets and no `-c`, `classify` prompts
`Cabinet:` for each document**, before classifying it (see
[How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen)).
So to start a batch and walk away, give the cabinet:
`filez4eva ingest --through classify -c NAME ~/Scans`. With `-c`, or a
single cabinet, classifying never prompts.

Values you already know for every document in the run can be given too,
with `--date`, `--field NAME=VALUE` or a record on stdin (see
[Given data](given-data.md)): e.g.
`filez4eva classify --through classify -c accounts -d 20240213`. They are saved with
each document (`results.given.data`), and the model is asked only for the
other fields. With the cabinet and every field given, nothing is asked of
the model: the record is saved as reviewed (`results.review`, with
`input: true`).

The model is given the transcript (for a [text document](transcribe.md#text-documents),
the file's own text), along with the file's original name and source
(`results.ingest.original-name` and `results.ingest.source`) and the
original file's date: `File created: 2026-10-02` from
`results.ingest.created`, or `File modified: 2026-10-02` from
`results.ingest.modified` when there's no creation time (no line when
neither was recorded). Only the first
100,000 characters of the transcript or text are given, to protect the
model's context from large logs or CSV files; when more are cut, the model
is told (e.g. `Document text (cut: only the first 100,000 of 250,000
characters are shown)`). The result is recorded under `results.classify` in the document's
[sidecar](sidecar.md):

```yaml
results:
  ingest: ...
  transcribe: ...
  given:
    at: '2026-10-25T14:03:08-07:00'
    cabinet: accounts
  classify:
    at: '2026-10-25T14:03:09-07:00'
    model: claude-haiku-4-5
    doctype: receipt
    summary: Amazon.ca order receipt for a USB hub
    data:
      account: amazon
      date: '20261002'
      title: usb-hub-receipt
```

- `given.cabinet` is the [cabinet](cabinets.md) the document is classified
  for, saved before the model is asked (see above). `given.data`, if
  present, holds the [given](given-data.md) field values.
- `data` holds a value for each of the cabinet's [fields](fields.md), in
  pattern order (here the pattern is `{account}/{date}-{title}`): the given
  values as they are, and the model's for the rest.
- `date` is given as YYYYMMDD. A date field's configured `guidance` comes
  first; after it, the model is told to prefer the document's own date. If
  the document has none, the model may use the file date it was shown when
  it judges that a reasonable stand-in (for example, for a photo).
  Otherwise `date` is `null` rather than a guess. Today's date is never
  used. The file date is never applied by Filez4Eva itself: it reaches the
  record only through the model's answer (or what you type at review).
- Every other field is normalized to hyphen-separated-lower (see
  [Given data](given-data.md)).
- `doctype` is one of the configured [doctypes](ai-settings.md#classification-settings),
  or `other`.
- `summary` is a single line.
- The model is told the cabinet's `description` and each field's `guidance`
  (see [Fields](fields.md)). For fields with
  [learned values](learned-values.md), it is also given the common values
  (the same ones offered by tab completion) and asked to reuse one when it
  fits. It is also given the doctype names and descriptions.

With `--through classify`, for each document it classifies, `classify`
prints the document's path in the intake on stdout. The status on stderr
counts the files, e.g. `Transcribed 3 files | Classified 3 files`.

Other rules:

- With no IDs, a document that already has `results.classify` (or a
  review) is left alone; if every document has it, the status is
  `Nothing to classify (1 file already classified)`.
- Named by ID, a document is classified again, with its saved cabinet and
  given data, e.g. `filez4eva classify 20261025-140307-042`, then
  reviewed (its review re-opened, if it has one) and stowed. Given data in
  the run must match what it already has.
- If a document fails (transcription or classification fails, the model's
  answer is missing a field, has a field value with no letters or digits,
  or has an unknown doctype, the saved cabinet isn't configured, a
  `--cabinet` differs from the cabinet saved for it, given data conflicts
  with it or names a field its cabinet doesn't have (see
  [Given data](given-data.md)), or the sidecar can't be read), the
  error is reported on stderr and the run carries on with the next file.
  The document gets no `results.classify`, so a later run tries it again.
  At the end, the documents that were classified are printed and
  `classify` exits non-zero. This also applies to a single file. A date
  that isn't a valid YYYYMMDD date becomes `null` instead of an error.
- Empty input at the `Cabinet:` prompt skips the document: nothing is
  saved, it is counted as `Skipped`, and a later run asks again.
- The whole configuration (cabinets and doctypes) and the given data are
  checked before any file is touched.

By default `classify` runs on through review and stow, so each document
ends up stowed (see [Everything forward](pipeline.md#everything-forward)).
The document stays in the intake only with `--through classify` or
`--through review`, or when a run with no terminal stops it before review
(see [No terminal, no review](pipeline.md#no-terminal-no-review)).
