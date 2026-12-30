# Reviewing Files

To confirm, update or redo the proposed records of classified documents,
and stow each one as soon as it's confirmed:

```bash
filez4eva review
```

Like every stage command, `review` runs its stage and every later one, so
each confirmed document is [stowed](stow.md) straight away (see
[Everything forward](pipeline.md#everything-forward)); with
`--through review`, nothing is stowed. Review needs a terminal: a run with
no terminal stops before review (see
[No terminal, no review](pipeline.md#no-terminal-no-review)).

`review` works on documents in the [intake](configuration.md#intake), selected as in
[Which documents, in what order](pipeline.md#which-documents-in-what-order): the
documents in the intake that are [classified](classify.md) and not
reviewed yet, and those reviewed already but still in the intake (e.g. one
that failed to stow), whose review is re-opened (no IDs); or the ones named
by ID (new files go through [`ingest`](ingest.md) first). `review` never
runs an earlier stage: it never transcribes or classifies a document. With
no IDs, a document not classified yet (or whose transcription failed) is
left alone; named by ID, it fails, unchanged, with the command to run
(e.g. `Not classified yet: run filez4eva classify ID`). A file of a type
transcribe can't handle, or a run with `--manual`, needs no
classification: it is reviewed at blank prompts (see
[Filing without the AI](recovery.md#filing-without-the-ai)). The documents
come one at a time: each is reviewed and stowed, before the next one
(`--cabinet NAME` or `-c NAME` is accepted here too, as are `--date`,
`--field` and a record on stdin; see [Given data](given-data.md)). With no
IDs, the documents reviewed already come first. So
the usual unattended flow is
`filez4eva ingest --through classify -c NAME ~/Scans`, then
`filez4eva review`; to review just one document, give its ID:
`filez4eva review 20261025-140307-042`.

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
  without any prompts, and the document is stowed (with `--through review`,
  its path is printed on stdout instead). If a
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
  a value, the record is saved as `results.review` and the document is
  stowed, as for confirm.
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
- Quit (q): ends the run. This document and the rest are left as they are
  (each keeps the stages it finished).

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
`Reviewed 2 files | Stowed 2 files | Skipped 1 file | Deleted 1 file`, with
`Quit` at the end if you quit.

Other rules:

- With no IDs, a document that already has `results.review` but is still
  in the intake (e.g. it failed to stow) is offered again: its review is
  re-opened, as `filez4eva review ID` does (see
  [Reviewing a document again](recovery.md#reviewing-a-document-again)).
  The old review stays until the new one is saved.
- A stowed document can be named too, by ID or with `--stowed PATH`: it
  is taken out of storage, its review re-opened, and it is stowed again
  where the confirmed record says; quit, skip or a failure leaves it
  stowed where it was, as it was, and delete is refused for it (see
  [Re-filing a document stowed with the wrong values](recovery.md#re-filing-a-document-stowed-with-the-wrong-values)).
- With [complete given data](given-data.md) (the cabinet and every field),
  a document isn't classified or shown: the record is saved as
  `results.review` with `input: true`, and counted as `Given`.
- If a document fails (it isn't classified yet, its `results.classify` can't
  be used, its saved cabinet isn't configured when you confirm or update
  (redo can choose a configured one), a `--cabinet` differs from the
  cabinet saved for it, given data conflicts with it, classifying it again
  at redo fails, or its
  sidecar can't be read), the error is
  reported on stderr, naming the stage that failed (`Failed to review ...`,
  or `Failed to stow ...` when stowing it fails),
  and the run carries on with the next file. At the end, the result paths
  are printed and `review` exits non-zero.
- The whole configuration (cabinets and doctypes) and the given data are
  checked before any file is touched.

Each confirmed or updated document is then stowed (see
[Everything forward](pipeline.md#everything-forward)). With
`--through review`, nothing is stowed: the document stays in the intake
and its path is printed, ready for [`stow`](stow.md). To type a record in without the
AI, use `review --manual` (see
[Filing without the AI](recovery.md#filing-without-the-ai)).
