# The X.yml sidecar

Each document in the intake, `X`, has a sidecar file `X.yml` next to it (the
full name plus `.yml`, so `20261025-140307-042.pdf` has
`20261025-140307-042.pdf.yml`). Each stage that works on the document
records its results under `results`, keyed by the stage. `ingest` writes:

```yaml
results:
  ingest:
    at: '2026-10-25T14:03:07-07:00'
    original-name: Report.DOCX.pdf
    created: '2026-10-02T09:15:00-07:00'
    modified: '2026-10-20T11:42:31-07:00'
    source:
      from: email
      via: scanner
```

- `at`: when the file was ingested, in ISO-8601 local time with its UTC
  offset, to the second. It is the same moment as the file's new name
  (unless the stamp had to move on a millisecond or more).
- `original-name`: the file's name before it was ingested.
- `created`: the original file's creation (birth) time, read before it was
  moved, in ISO-8601 local time with its UTC offset, to the second. It is
  recorded only where the operating system provides it (e.g. macOS, and
  Windows); on most Linux filesystems it is absent.
- `modified`: the original file's modified time, read before it was moved,
  in the same form.
- `source`: the metadata from `--meta` and stdin, as text. It is `{}` when
  there is none.

`transcribe` adds:

```yaml
results:
  ingest: ...
  transcribe:
    at: '2026-10-25T14:03:12-07:00'
    model: claude-opus-4-6
    transcript: 20261025-140307-042.pdf.md
    length: 5321
```

- `at`: when the transcript was written or found up to date, in ISO-8601
  local time with its UTC offset, to the second.
- `model`: the model that made the transcript (from its header).
- `transcript`: the transcript's file name, next to the document. It is
  always `X.md`; `classify` fails a document whose sidecar names any other
  file, and `review`'s delete removes `X.md` whatever the sidecar says.
- `length`: the length of the transcribed Markdown in characters, without
  the header and disclaimer.

For a [text document](transcribe.md#text-documents), which is its own transcript,
`transcribe` adds instead:

```yaml
results:
  ingest: ...
  transcribe:
    at: '2026-10-25T14:03:12-07:00'
    raw: true
    length: 812
```

- `at`: when the document was found to be text, as above.
- `raw`: `true`: the document is its own transcript. There is no `X.md`:
  `classify` reads the document itself and `stow` moves no transcript, even
  if an `X.md` is there.
- `length`: the length of the document's text in characters.

Before a document is classified (by `classify`, or by `ingest` or
`transcribe` carrying it forward), its cabinet is chosen (see
[How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen))
and saved as `results.given`, with any [given](given-data.md) field values,
before the model is asked:

```yaml
results:
  ingest: ...
  transcribe: ...
  given:
    at: '2026-10-25T14:03:14-07:00'
    cabinet: accounts
    data:
      date: '20240213'
```

- `at`: when the cabinet and values were given, in ISO-8601 local time with
  its UTC offset, to the second.
- `cabinet`: the document's cabinet. Later commands use it without asking,
  and a `--cabinet` that differs from it fails the document. If the
  document is skipped at the `Cabinet:` prompt, nothing is saved.
- `data` (only when values are given): the given values of the cabinet's
  fields, in pattern order, with `date` as YYYYMMDD. The model isn't asked
  for them, and a later run that gives a different value fails the
  document.

`results.given` holds what is given for a document rather than proposed by
the model.

`classify` then adds:

```yaml
results:
  ingest: ...
  transcribe: ...
  given: ...
  classify:
    at: '2026-10-25T14:03:15-07:00'
    model: claude-haiku-4-5
    doctype: receipt
    summary: Amazon.ca order receipt for a USB hub
    data:
      date: '20261002'
      title: usb-hub-receipt
```

- `at`: when the document was classified, in ISO-8601 local time with its
  UTC offset, to the second.
- `model`: the model that classified it.
- `doctype`, `summary` and `data`: the classification (see
  [Classifying Files](classify.md)). `data` has a value for each of
  the fields of the cabinet in `results.given`, in pattern order, with
  `date` as YYYYMMDD or `null`.

Sidecars written before `results.given` was introduced have none, and hold
the cabinet in `results.classify.cabinet` instead. They keep working: that cabinet (or, for a reviewed document,
`results.review.cabinet`) is taken as the saved cabinet. They aren't
rewritten.

`review` adds, when you confirm or update the record:

```yaml
results:
  ingest: ...
  transcribe: ...
  given: ...
  classify: ...
  review:
    at: '2026-10-25T15:20:41-07:00'
    cabinet: accounts
    data:
      date: '20261002'
      title: usb-hub-receipt
```

- `at`: when the record was confirmed or updated, in ISO-8601 local time with its UTC
  offset, to the second.
- `cabinet`: the document's cabinet, from `results.given` (only redo at
  review changes it).
- `data`: the confirmed value of each of that cabinet's fields, in pattern
  order, with `date` as YYYYMMDD.

With [complete given data](given-data.md) (the cabinet and every field),
`classify`, `review` or `stow` writes `results.review` itself, in the same
shape, with `input: true`, together with `results.given`, and there is no
`results.classify`:

```yaml
results:
  ingest: ...
  transcribe: ...
  given: ...
  review:
    at: '2026-10-25T15:20:41-07:00'
    input: true
    cabinet: accounts
    data:
      date: '20261002'
      title: usb-hub-receipt
```

`stow` adds, once the file is in the cabinet, and then moves the sidecar to
`<intake>/archive/`:

```yaml
results:
  ingest: ...
  transcribe: ...
  given: ...
  classify: ...
  review: ...
  stow:
    at: '2026-10-25T15:20:42-07:00'
    location: /Users/me/Dropbox/accounts/20261002-usb-hub-receipt.pdf
```

- `at`: when the document was stowed, in ISO-8601 local time with its UTC
  offset, to the second.
- `location`: the absolute path of the stowed file.

`stow` stows with the cabinet and data in `results.review`. A hand-edited
sidecar is checked first: an unknown cabinet or an invalid value fails the
document without moving anything.

Keys use hyphens. A file in the intake counts as ingested only if its
sidecar exists; the sidecar is written before the file is moved in, so a
failure never leaves a file in the intake without one.
