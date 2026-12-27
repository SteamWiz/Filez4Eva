# Classifying Files

To have an AI model classify documents so they can be filed:

```bash
filez4eva classify -c NAME ~/Scans
```

`classify` works on documents in the [intake](configuration.md#intake), selected as in
[Which documents, in what order](pipeline.md#which-documents-in-what-order): the new
files given as the path, the documents already in the intake (no path), or
the ones named with `--ingested`. New files are
[ingested](ingest.md), and every document that needs it is
[transcribed](transcribe.md), all before the first one is classified.
So after `filez4eva classify -c NAME ~/Scans` every file that was in
`~/Scans` is in the intake with its transcript `X.md` and its sidecar
`X.yml`, and the documents already in the intake are left as they were.

Each document's [cabinet](cabinets.md) is chosen just before it is
classified, and saved as `results.given` in its sidecar; the model never
picks it. It is the cabinet already saved for the document, otherwise
`--cabinet NAME` (or `-c NAME`), otherwise the only cabinet when just one is
configured. **With several cabinets and no `-c`, `classify` prompts
`Cabinet:` for each document**, before classifying it (see
[How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen)).
So to start `classify` and walk away, give the cabinet:
`filez4eva classify -c NAME ~/Scans`. With `-c`, or a single cabinet,
`classify` never prompts.

Values you already know for every document in the run can be given too,
with `--date`, `--field NAME=VALUE` or a record on stdin (see
[Given data](given-data.md)): e.g.
`filez4eva classify -c accounts -d 20240213 ~/Scans`. They are saved with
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

For each document it classifies, `classify` prints the document's path in
the intake on stdout. The status on stderr counts the files, e.g.
`Ingested 3 files | Transcribed 3 files | Classified 3 files`.

Other rules:

- A document that already has `results.classify` isn't classified again
  (counted as `Already classified 1 file`; if every document has it, the
  status is `Nothing to classify (1 file already classified)`). There is no
  option to classify it again.
- `--only` classifies only documents that are already ingested and
  transcribed; nothing is ingested or transcribed. Any other file is left
  as it is, with a note on stderr (`Skipped FILE: not ingested yet` or
  `Skipped FILE: not transcribed yet`), and counted in the status, e.g.
  `Skipped 1 file (not transcribed)`.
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

Nothing is stowed: the document stays in the intake.
