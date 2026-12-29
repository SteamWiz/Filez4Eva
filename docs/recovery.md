# Recovery

## Reviewing a document again

To change the record of a document that was already reviewed but is still
in the intake (not stowed yet), name it to `review`:

```bash
filez4eva review 20261025-140307-042
```

(This was `review --again ID` before version 7.) `ID` is any form of the
document's ID (its ID, its name in the intake, its transcript's or
sidecar's, or a path to any of those; see
[Which documents, in what order](pipeline.md#which-documents-in-what-order)),
and you can name several. A document named to `review` has its review
re-opened: it is shown as if it had never been reviewed, with the proposed
record from `results.classify` (with the [given](given-data.md) values
marked), then the usual menu (confirm, update, redo, skip, preview, delete,
quit). A document that was never classified (e.g. one reviewed with
`--manual`, or recorded from complete given data) is transcribed and
classified first, as for any document without a review. Add `--manual` to
re-review without the AI: the prompts start blank (or with the given
values), as in [Filing without the AI](#filing-without-the-ai).

- The confirmed or updated record replaces `results.review` in the sidecar,
  and the document is then stowed, as `review` stows every document it
  reviews (add `--through review` to keep it in the intake; then its path
  is printed on stdout). The transcript, `results.classify`, the given data
  and the ingest record stay as they are; redo still classifies the
  document again, as usual.
- The old review is kept until the new one is saved: quit, skip, empty
  input at a prompt or Ctrl-C leave the old `results.review` in place (and,
  unless you chose redo, the sidecar as it was).
- The re-opened document keeps its saved cabinet and given data. Given
  data in the run (`--cabinet`, `--date`, `--field` or a record on stdin)
  must match its saved review, or the document fails; change the values
  at the menu instead. Complete given data never skips the menu for it.
- `review` with no IDs never re-opens anything: it leaves reviewed
  documents alone (`Nothing to review (1 file already reviewed)`).
- An `ID` that isn't a document in the intake is an error and nothing
  changes. A stowed document is an error too: to re-open it,
  [unstow](#undoing-a-stow) it first. A document with no review yet is
  reviewed as usual.
- The [learned values](learned-values.md) of the new record are recorded when
  it is saved, as for any review.

`classify ID` goes one step further back: it classifies the document again
(with its saved cabinet and given data), then re-opens its review and
stows it. `transcribe ID` transcribes it again too.

## Recovering a document that failed to stow

If `stow` fails for a document, e.g. with
`File already exists at .../20261002-receipt.pdf` because another file
already has its destination, the document stays in the intake with its
review, and every `stow` fails it the same way. To give it a free
destination, re-open its review and change the values (e.g. the part):

```bash
filez4eva review 20261025-140307-042   # (u)pdate the values; then it is stowed
```

The document is stowed with the new record as soon as you confirm it. If
that stow fails too, `filez4eva stow 20261025-140307-042` tries again later
without reviewing it again.

## Undoing a stow

If a document was stowed with the wrong values (a wrong date, account or
title, so the file and its transcript have the wrong name, or are in the
wrong folder or cabinet), undo the stow by naming the document by its ID:

```bash
filez4eva unstow 20261025-140307-042
```

or by where it went:

```bash
filez4eva unstow --stowed ~/Dropbox/accounts/2026/amazon/20261002-receipt.pdf
```

An `ID` is any form of a stowed document's ID: its ID, its name in the
intake, its transcript's or sidecar's, or a path to its sidecar in
`<intake>/archive/` (see
[Which documents, in what order](pipeline.md#which-documents-in-what-order)).
`--stowed` takes one or more paths where a document, or its transcript
(e.g. `.../20261002-receipt.pdf.md`), was stowed, so a shell glob works:

```bash
filez4eva unstow --stowed ~/Dropbox/accounts/2026/amazon/*.pdf
```

IDs and `--stowed` can be combined (give the IDs first: everything after
`--stowed` is taken as a path), and a document named twice, in any form,
counts once. `unstow` with no documents named is an error: it never
unstows everything.

Each document named is put back in the intake as it was just before it was
stowed:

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

Each document's name in the intake is printed on stdout, one per line (and,
on stderr, `Unstowed PATH to` its path in the intake). Folders left empty
where the files were stowed are left alone.

### Re-filing a document stowed with the wrong values

Unstow it, then re-open its review and correct the values; it is stowed
again as soon as you confirm:

```bash
filez4eva unstow 20261025-140307-042   # prints 20261025-140307-042.pdf
filez4eva review 20261025-140307-042   # (u)pdate the values; stowed
```

The file and its transcript end up at the corrected destination, nothing is
left at the old one, the sidecar is archived again, and the learned values
count the corrected record only, as if the document had only ever been
reviewed with it. To change the cabinet, choose redo at the review menu.
See [Reviewing a document again](#reviewing-a-document-again).

### When unstow refuses

`unstow` is all or nothing for the whole run: if any document named can't
be unstowed, it exits with an error naming it and changes nothing for any
document (files, sidecars and the learned values are left as they were).
That happens when:

- An ID matches no document, or more than one, or names a document that
  isn't stowed (it is in the intake).
- No sidecar in `<intake>/archive/` records a `--stowed` path as stowed:
  e.g. a mistyped path, or a document stowed before sidecars were archived
  (or whose sidecar was removed), which can't be unstowed. Or more than one
  archived sidecar records it.
- The file or its transcript isn't where the sidecar says it was stowed,
  e.g. it was renamed or moved by hand afterwards. `unstow` can't recover
  it; move it back by hand.
- The document's name, its `X.yml` or its `X.md` already exists in the
  intake.
- The sidecar's cabinet is no longer configured, or no longer holds the
  stowed file (its target changed), or the learned values file can't be
  read.

If something fails part way (e.g. a disk error), the documents already
moved are moved back, so nothing is left half done.

## Filing without the AI

When you already know where a file goes, `--manual` on `ingest`, `review`
or `stow` skips transcription and classification and goes straight to the
field prompts:

```bash
filez4eva ingest --manual -c accounts ~/Desktop/bill.pdf
```

or, for a document already in the intake:

```bash
filez4eva stow --manual -c accounts 20261025-140307-042
```

The run prompts for each field of the `accounts` cabinet
(as [update](review.md) does, but with blank prompts), shows the
record and the review menu, and on confirm stows the file. No model is
called and no API key is needed, so any file type will do (e.g. a `.zip`
that can't be transcribed).

- **Which documents:** the same as without the flag: the new files for
  `ingest`, the documents in the intake, or the ones named by ID.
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
  recorded), no `results.classify` and no transcript. Like any run, it goes
  on to stow; with `--through review` it stops there, and a later `stow`
  stows it without prompts and without transcribing it.

`transcribe` and `classify` don't take `--manual`, and `--manual` needs a
run that goes on to review (not `--through transcribe` or `classify`).

### Files transcribe can't handle

A run that goes on to review (without `--manual`) files a document of a
type that transcribe can't handle (e.g. `.docx`, `.heic`, or a binary file with no
extension; see [Transcribing Files](transcribe.md)) the same way as
`--manual`, instead of failing it. In the transcribe batch, it gets one line
on stderr:

```
Can't transcribe 20261025-140307-042.docx (unsupported file type .docx); classification skipped
```

and then, in its turn, no classification (no model call at all) but the
cabinet choice, the field prompts (blank, or with given values) and the
review menu, as described above. On confirm, it is stowed without a
transcript (with `--through review`, `results.review` is saved, with no
`results.classify` and no transcript, and a later `stow` stows it without
prompts). The other documents in the run are transcribed and classified as
usual.

Only an unsupported file type falls back this way, since it can't change on
a later run. Any other transcription error (an API or network error, a
missing API key) fails the document as before, so a later run tries it
again. A run that stops before review (`--through transcribe` or
`--through classify`) still fails such a document as an unsupported file
type.
