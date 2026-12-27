# Reviewing Files

To confirm, update or redo the proposed records of classified documents:

```bash
filez4eva review
```

`review` works on documents in the [intake](configuration.md#intake), selected as in
[Which documents, in what order](pipeline.md#which-documents-in-what-order): the new
files given as the path, the documents already in the intake (no path), or
the ones named with `--ingested`. Every document that needs it is
[transcribed](transcribe.md) first, in one batch (new files are
[ingested](ingest.md) before that). Then the documents come one at a
time: each is [classified](classify.md) if it hasn't been, then
reviewed, before the next one; its cabinet is chosen before it is
classified, as for `classify` (`--cabinet NAME` or `-c NAME` is accepted
here too, as are `--date`, `--field` and a record on stdin; see
[Given data](given-data.md)). With no path, the documents already classified come first. So
the usual flow is `filez4eva classify -c NAME ~/Scans` (unattended), then
`filez4eva review`; to review just one document, give
`filez4eva review --ingested NAME`.

For each document, `review` shows a heading with its name and original
name (e.g. `Reviewing 20261025-140307-042.pdf (Scan 10.14.03.pdf)`), then the
proposed record from `results.classify`: the summary, doctype, the
document's saved cabinet and the value of each of that cabinet's fields
(`(none)` for a field without a value, e.g. a document without a date).
Values [given](given-data.md) for the document are marked, e.g.
`Date: 20240213 (given)`. Then it asks:

```
(c)onfirm (u)pdate (r)edo (x)skip (p)review (d)elete (q)uit
```

- Confirm (c): the classification is right; save it as it is. The proposed
  record (the cabinet and every field value, given ones included) is saved as `results.review`,
  without any prompts, and the document's path is printed on stdout. If a
  field has no value (e.g. no date was found), confirm refuses with a
  message naming the missing fields, e.g. `Missing: date. Use (u)pdate.`,
  and asks again; a value that can't be used (e.g. a date that isn't
  YYYYMMDD in a hand-edited sidecar) is refused the same way, e.g.
  `Invalid: date. Use (u)pdate.`
- Update (u): edit the field values. There is a prompt for each of the
  cabinet's fields, in pattern order, pre-filled with the proposed value
  (empty if there is none); given values are pre-filled the same way and
  can be changed. Press Enter to accept a value, or type a new
  one; tab completion offers the [learned values](learned-values.md) of the
  field. An invalid value is rejected and the prompt asks again. Empty
  input goes back to the menu without saving anything. There is no
  `Cabinet:` prompt; to change the cabinet, use redo. Once every field has
  a value, the record is saved as `results.review` and the document's path
  is printed on stdout.
- Redo (r): change the cabinet and classify the document again. With
  several cabinets, it prompts `Cabinet:`, pre-filled with the current
  cabinet, with tab completion of the names (an unknown name is rejected
  and the prompt asks again; empty input goes back to the menu with nothing
  changed). With one cabinet, there is no prompt. The chosen cabinet is
  saved as the document's cabinet (`results.given`, keeping the given
  values of the fields the new cabinet has), the old `results.classify` is
  dropped, and the document is classified again straight away for that
  cabinet's other fields. The new proposal is shown and
  the menu asked again, so you can redo as often as you like. Redo is
  useful with one cabinet too, e.g. after a value was learned from an
  earlier file. If classifying fails, the document fails (see below) and is
  left with the new cabinet and no `results.classify`; the next run
  classifies it again.
- Skip (x): the document is left in the intake as it is, and a later run
  offers it again.
- Preview (p): opens the document with the `preview` command, then asks
  again.
- Delete (d): asks `Delete? [No] (Y)es` and, on `Y`, removes the document,
  its transcript `X.md` and its sidecar `X.yml`.
- Quit (q): ends the run. This document and the rest are left as they are.

Only redo changes the cabinet or `results.classify`. A document classified
before the cabinet was saved separately (its sidecar has
`results.classify.cabinet` and no `results.given`) is reviewed for that
cabinet.

When a record is saved as `results.review` (confirm, update, or complete
given data), the values of the cabinet's fields with
[learned values](learned-values.md) are recorded straight away, so tab
completion and classification of the next documents in the same run can
use them straight away. If they can't be recorded, a
warning is shown and the review is kept.

The status on stderr counts the files, e.g.
`Reviewed 2 files | Skipped 1 file | Deleted 1 file`, with `Quit` at the end
if you quit.

Other rules:

- A document that already has `results.review` isn't offered again
  (counted as `Already reviewed 1 file`; if every document has it, the
  status is `Nothing to review (1 file already reviewed)`). To review it
  again, use `--again` (see
  [Reviewing a document again](recovery.md#reviewing-a-document-again)).
- With [complete given data](given-data.md) (the cabinet and every field),
  a document isn't classified or shown: the record is saved as
  `results.review` with `input: true`, and counted as `Given`.
- `--only` reviews only documents that are already ingested, transcribed
  and classified; nothing is ingested, transcribed or classified. Any other
  file is left as it is, with a note on stderr
  (e.g. `Skipped FILE: not classified yet`), and counted in the status, e.g.
  `Skipped 1 file (not classified)`.
- If a document fails (an earlier stage fails, its `results.classify` can't
  be used, its saved cabinet isn't configured when you confirm or update
  (redo can choose a configured one), a `--cabinet` differs from the
  cabinet saved for it, given data conflicts with it, classifying it again
  at redo fails, or its
  sidecar can't be read), the error is
  reported on stderr
  and the run carries on with the next file. At the end, the documents that
  were reviewed are printed and `review` exits non-zero.
- The whole configuration (cabinets and doctypes) and the given data are
  checked before any file is touched.

Nothing is stowed: the document stays in the intake. To review and stow in
one pass, use [`stow`](stow.md). To type a record in without the
AI, use `review --manual` (see
[Filing without the AI](recovery.md#filing-without-the-ai)).
