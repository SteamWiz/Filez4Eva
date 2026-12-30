# Cabinets

To file into more than one destination, configure named cabinets:

```yaml
filez4eva:
  fields:
    date:
      guidance: The date the document was issued
  cabinets:
    finances:
      target: ~/Dropbox/finances
      pattern: '{date.year}/{account}/{date}_{part}'
      description: Personal financial records
      fields:
        account:
          guidance: The organization on the other side of the transaction, never me
    memories:
      target: ~/Dropbox/memories
      pattern: '{event}/{date}'
      fields:
        date:
          guidance: When the photo was taken
        event:
          guidance: The occasion, such as grandma-80th-birthday
    linkedin:
      target: ~/Dropbox/linkedin
```

Each cabinet has:
- `target` (required): the directory files are stowed under, an absolute
  path or one starting with `~`
- `pattern` (optional): the layout under the target, as described in
  [Destination pattern](pattern.md),
  which also sets the cabinet's fields. Defaults to the top-level `pattern`
  if set, otherwise `'{date}-{title}'`. The set of fields always comes from
  one pattern as a whole; patterns are never combined.
- `fields` (optional): settings for the fields in the cabinet's pattern,
  which win over the top-level `fields`; see [Fields](fields.md)
- `description` (optional): a note on what the cabinet holds, shown to the
  AI model
- `transcripts` (optional): where transcripts of files stowed in this cabinet
  go, with `location` and `root` keys. Each key defaults to the top-level
  `transcripts` value; see [Transcript location](transcripts.md)

## How a document's cabinet is chosen

You choose each document's cabinet; the AI model never picks it. It is
chosen before the document is classified, so the model fills in that
cabinet's fields, guided by its description, field guidance and learned
values. This happens one document at a time, in the per-document part of
`ingest`, `transcribe`, `classify`, `review` and `stow` (whichever runs
classify for it, since each one goes on through classify). The
first of these that applies wins:

1. **The cabinet already saved for the document** (`results.given.cabinet`
   in its [sidecar](sidecar.md); for a sidecar from before
   `results.given`, the cabinet in `results.review` or `results.classify`).
2. **`--cabinet NAME` (or `-c NAME`)** on `ingest`, `transcribe`,
   `classify`, `review` or `stow`, for every document in the run (or
   `cabinet` in a record on stdin, on every stage command but `ingest`).
3. **The only cabinet**, when just one is configured: no prompt.
4. **A `Cabinet:` prompt** for that document, after its `Classifying NAME
   (ORIGINAL NAME)` line (see [Progress output](pipeline.md#progress-output)), with tab completion of the cabinet names. An unknown
   name is rejected and the prompt asks again. Empty input skips the
   document: nothing is saved, it is counted as `Skipped`, and a later run
   asks again.

The cabinet is saved as `results.given` before the model is asked, so later
commands use it without asking: `review` and `stow` don't prompt for the
cabinet of a classified document (unless you choose redo at review). So with several cabinets and no `-c`,
classify prompts for each document; to run it unattended, give the cabinet,
e.g. `filez4eva ingest --through classify -c NAME ~/Scans`.

- An unknown `--cabinet` name is an error before any file is touched.
- A `--cabinet` that differs from the cabinet already saved for a document
  fails that document, with an error such as
  `Cabinet memories given, but 20261025-140307-042.pdf already has cabinet accounts`;
  the run carries on with the others. For example,
  `filez4eva classify --through classify -c accounts` followed by
  `filez4eva review -c memories` fails every document classified. The
  same cabinet is fine.
- A `cabinet` key in a record on stdin (see [Given data](given-data.md))
  counts as `--cabinet NAME` when there is no `--cabinet`. An unknown name
  from stdin is an error before any file is touched.
- At review, redo (r) changes the cabinet: it saves the chosen one as
  `results.given` and classifies the document again (see
  [Reviewing Files](review.md)).

Prompts, tab completion and learned values use the chosen cabinet's fields
and target.

If there is no `cabinets` section (or it is empty), the top-level `target`,
`pattern` and `fields` form a single cabinet named `default`. If `cabinets`
is present, the top-level `target` is ignored.

The whole configuration is checked before any prompt: a cabinet with no
`target`, a relative `target`, or an invalid pattern, fields or
transcripts setting, is an error even if it isn't the one being used.
