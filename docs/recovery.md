# Recovery

## Reviewing a document again

To change the record of a document that was already reviewed but is still
in the intake (not stowed yet), re-open its review by name:

```bash
filez4eva review --again 20261025-140307-042.pdf
```

`NAME` is the document's file name in the intake, or a path to it, as for
`--ingested`. The document is shown as if it had never been reviewed: the
proposed record from `results.classify` (with the [given](given-data.md)
values marked), then the usual menu (confirm, update, redo, skip, preview,
delete, quit). A document that was never classified (e.g. one reviewed with
`--manual`, or recorded from complete given data) is transcribed and
classified first, as for any document without a review. Add `--manual` to
re-review without the AI: the prompts start blank (or with the given
values), as in [Filing without the AI](#filing-without-the-ai).

- The confirmed or updated record replaces `results.review` in the sidecar,
  and the document's path is printed on stdout. The transcript,
  `results.classify`, the given data and the ingest record stay as they
  are; redo still classifies the document again, as usual.
- The old review is kept until the new one is saved: quit, skip, empty
  input at a prompt or Ctrl-C leave the old `results.review` in place (and,
  unless you chose redo, the sidecar as it was).
- `--again` works on that one document only and always needs a `NAME`; it
  never re-opens the whole intake. It can't be combined with a path,
  `--ingested`, `--only` or given data (`--cabinet`, `--date`, `--field` or
  a record on stdin); change the values at the menu instead.
- A `NAME` that isn't a document in the intake (e.g. one already stowed),
  or a document with no saved review, is an error and nothing changes
  (review a document with no review with `--ingested NAME`). To re-open a
  stowed document, [unstow](#undoing-a-stow) it first.
- The [learned values](learned-values.md) of the new record are recorded when
  it is saved, as for any review.

Without `--again`, `review` still reports an already reviewed document as
`Already reviewed`.

## Recovering a document that failed to stow

If `stow` fails for a document, e.g. with
`File already exists at .../20261002-receipt.pdf` because another file
already has its destination, the document stays in the intake with its
review, and every `stow` fails it the same way. To give it a free
destination, re-open its review and change the values (e.g. the part):

```bash
filez4eva review --again 20261025-140307-042.pdf   # (u)pdate the values
filez4eva stow --ingested 20261025-140307-042.pdf  # stowed, no questions
```

`stow` then stows it with the new record, without reviewing it again.

## Undoing a stow

If a document was stowed with the wrong values (a wrong date, account or
title, so the file and its transcript have the wrong name, or are in the
wrong folder or cabinet), undo the stow by naming where it went:

```bash
filez4eva unstow ~/Dropbox/accounts/2026/amazon/20261002-receipt.pdf
```

`PATH` is where the file was stowed, or where its transcript was stowed
(e.g. `.../20261002-receipt.pdf.md`); either one names the document. It is
put back in the intake as it was just before it was stowed:

- the file moves back to the intake under its name there (e.g.
  `20261025-140307-042.pdf`), and its transcript `X.md` with it (a
  [text document](transcribe.md#text-documents), or one never transcribed, has none);
- its sidecar `X.yml` moves back from `<intake>/archive/` to the intake,
  without `results.stow`. Everything else in it stays as it was: the saved
  review, the transcript record, `results.classify`, the
  [given](given-data.md) data and the ingest record;
- the values the review recorded in the cabinet's
  [learned values](learned-values.md) are taken back out: a value only this
  document used is removed, and a value others used too counts one less.

The document's name in the intake is printed on stdout (and, on stderr,
`Unstowed PATH to` its path in the intake). Folders left empty where the
file was stowed are left alone.

### Re-filing a document stowed with the wrong values

Unstow it, re-open its review and correct the values, then stow it again:

```bash
filez4eva unstow ~/Dropbox/accounts/2026/amazon/20261002-receipt.pdf
# prints 20261025-140307-042.pdf
filez4eva review --again 20261025-140307-042.pdf   # (u)pdate the values
filez4eva stow --ingested 20261025-140307-042.pdf  # stowed, no questions
```

The file and its transcript end up at the corrected destination, nothing is
left at the old one, the sidecar is archived again, and the learned values
count the corrected record only, as if the document had only ever been
reviewed with it. To change the cabinet, choose redo at the review menu.
See [Reviewing a document again](#reviewing-a-document-again).

### When unstow refuses

`unstow` is all or nothing: on any of these it exits with an error and
changes nothing (files, sidecars and the learned values are left as they
were):

- No sidecar in `<intake>/archive/` records `PATH` as stowed: e.g. a
  mistyped path, or a document stowed before sidecars were archived (or
  whose sidecar was removed), which can't be unstowed.
- More than one archived sidecar records `PATH`.
- The file or its transcript isn't where the sidecar says it was stowed,
  e.g. it was renamed or moved by hand afterwards. `unstow` can't recover
  it; move it back by hand.
- The document's name, its `X.yml` or its `X.md` already exists in the
  intake.
- The sidecar's cabinet is no longer configured, or no longer holds the
  stowed file (its target changed), or the learned values file can't be
  read.

`unstow` takes one `PATH` per run.

## Filing without the AI

When you already know where a file goes, `--manual` on `review` or `stow`
skips transcription and classification and goes straight to the field
prompts:

```bash
filez4eva stow --manual -c accounts ~/Desktop/bill.pdf
```

This ingests the file, prompts for each field of the `accounts` cabinet
(as [update](review.md) does, but with blank prompts), shows the
record and the review menu, and on confirm stows the file. No model is
called and no API key is needed, so any file type will do (e.g. a `.zip`
that can't be transcribed).

- **Which documents:** the same as without the flag: a path (new files),
  the documents in the intake, or `--ingested NAME`.
- **Cabinet:** chosen as usual: the one already saved for the document,
  `-c NAME`, the only cabinet, or a `Cabinet:` prompt.
- **Prompts:** every field starts blank, except values
  [given](given-data.md) with `--date`, `--field` or stdin, which pre-fill
  their prompts. With the cabinet and every field given, there are no
  prompts: the record is saved as reviewed, as without the flag. Empty
  input at a prompt goes to the menu with nothing entered.
- **Menu:** after the fields are entered, the record is shown with the
  usual menu. Confirm and update work as usual (confirm refuses a missing
  value, e.g. `Missing: date. Use (u)pdate.`). Redo changes the cabinet and
  prompts again for the new cabinet's fields, without classifying.
- **Already classified:** a document's `results.classify` isn't used to
  fill the prompts, and is kept in its sidecar. A transcript it already
  has stays as it is.
- **Afterwards:** the document is like any other reviewed one:
  `results.review` in its sidecar (and the [learned values](learned-values.md)
  recorded), no `results.classify` and no transcript. `review --manual`
  doesn't stow; a later `stow` (or `stow --only`) stows it without prompts
  and without transcribing it. A later `transcribe --ingested NAME` can
  still transcribe it before it is stowed.

`transcribe` and `classify` don't take `--manual`.

### Files transcribe can't handle

`review` and `stow` (without `--manual`) file a document of a type that
transcribe can't handle (e.g. `.docx`, `.heic`, or a binary file with no
extension; see [Transcribing Files](transcribe.md)) the same way as
`--manual`, instead of failing it. In the transcribe batch, it gets one line
on stderr:

```
Can't transcribe 20261025-140307-042.docx (unsupported file type .docx); classification skipped
```

and then, in its turn, no classification (no model call at all) but the
cabinet choice, the field prompts (blank, or with given values) and the
review menu, as described above. On confirm, `stow` stows it without a
transcript; `review` saves `results.review` (no `results.classify`, no
transcript) and a later `stow` stows it without prompts. The other
documents in the run are transcribed and classified as usual.

Only an unsupported file type falls back this way, since it can't change on
a later run. Any other transcription error (an API or network error, a
missing API key) fails the document as before, so a later run tries it
again. `transcribe` and `classify` on their own still fail such a document
as an unsupported file type, and `--only` (which transcribes nothing)
skips it as not transcribed.
