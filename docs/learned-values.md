# Learned values

For fields with `values: learned`, filez4eva remembers the values it files,
in `.filez4eva/values.yaml` inside each cabinet's target:

```yaml
account:
  amazon:
    count: 3
    last_used: '2026-10-15'
```

- The values are recorded when a document's record is accepted, that is
  when `results.review` is saved: at [review](review.md) (in
  `review`, or in the run of an earlier stage command that goes on to
  review) on confirm or update, or from [complete given data](given-data.md) (`input: true`).
  Wherever a value came from (the model, flags, stdin or a prompt), each
  document counts once. `classify` without complete given data records
  nothing, and `stow` records nothing: a document's values stay counted
  even if stowing it later fails or it is deleted after review. Existing
  files aren't scanned, so the list starts empty.
- [`unstow`](recovery.md#undoing-a-stow) takes a stowed document's values back out
  (one use each; a value left with none is removed, and `last_used` is left
  as it is), so re-filing it with corrected values counts those instead.
- [Re-filing a stowed document](recovery.md#re-filing-a-document-stowed-with-the-wrong-values)
  (e.g. `review ID` on a stowed document) leaves the values alone until it
  is stowed again: then its old record's values are taken out (as by
  `unstow`) and its new record's are recorded, so they count the new record
  only (nothing changes if they are the same). If it isn't stowed again,
  the values are as they were.
- Tab completion, and the AI model, are offered a value from its first
  use, most-used first (then alphabetically), at most 100 per field.
- The file is read afresh for every document, so a value accepted at review
  during a run (e.g. typed at update) is offered for the next document in
  the same run, to the model and at the prompts.
- You can seed or prune the list by editing the file. Values that aren't
  hyphen-separated-lower are never offered.
- The file is written to a temporary file and renamed, so a synced target
  never sees a half-written file. If it can't be read or written, the
  review is still saved, a warning is shown, and the existing file is left
  as it was.
