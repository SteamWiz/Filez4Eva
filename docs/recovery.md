# Recovery

## Finding what is in the intake

A document can stay in the intake part-way through the pipeline: a run
stopped with `--through`, a run with no terminal that stopped before
review, a skip or quit at review, or a stage that failed. To see what is
there and how far each document got, run `list`:

```bash
filez4eva list
```

```text
20261025-140307-042  pdf  -         ingest
20261025-140512-310  jpg  -         transcribe  Receipt from the hardware store
20261026-090114-007  pdf  accounts  classify    Invoice 1234
20261026-090117-552  txt  notes     review      Shopping list
20261027-181502-900  pdf  -         ?
```

One line per document in the intake, oldest first (in ID order), with:

- its ID (see
  [Which documents, in what order](pipeline.md#which-documents-in-what-order));
- its file type: the extension of the original file (e.g. `pdf`), or `-`
  if it has none;
- its cabinet, once one is saved (given, or chosen at classify), or `-`;
- the last stage it completed: `ingest`, `transcribe`, `classify` or
  `review`;
- once it is transcribed, its heading: the first heading in its transcript
  `X.md` (or a [text document](transcribe.md#text-documents)'s own text),
  else its first line of text, shortened to fit the line.

On stderr, a count follows (e.g. `5 files in the intake`).
A document whose `X.yml` sidecar is missing or can't be read is still
listed, with `?` as its stage (and its type from its name in the intake);
the rest of the list prints as usual. Stowed documents are not listed. An
empty intake prints `Intake is empty`. `list` changes nothing (no file,
sidecar or learned value) and calls no AI model; it fails only if the
intake itself can't be read (e.g. it doesn't exist yet).

To carry a document on, name its ID to the stage command after its last
stage, e.g. `filez4eva review 20261026-090114-007` (or run the stage
command with no IDs to take every document at that stage). A stage command
never runs an earlier stage, so a document only moves on from where it
is: one listed at `ingest` (e.g. its transcription failed) needs
`filez4eva transcribe`, one at `transcribe` needs `filez4eva classify`, one
at `classify` needs `filez4eva review`, and one at `review` (e.g. it failed
to stow) `filez4eva review` or `filez4eva stow`. Naming a document to a
later command fails it, unchanged, with the command to run, e.g.
`Not classified yet: run filez4eva classify 20261025-140512-310`.

## Reviewing a document again

To change the record of a document that was already reviewed, name it to
`review`. This section is about a document still in the intake (not
stowed yet); for one already stowed, see
[Re-filing a document stowed with the wrong values](#re-filing-a-document-stowed-with-the-wrong-values).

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
quit). Nothing is transcribed or classified first: a document that was
never classified (e.g. one reviewed with `--manual`, or recorded from
complete given data) is reviewed as with `--manual`. Add `--manual` to
re-review any document without the AI: the prompts start blank (or with
the given values), as in [Filing without the AI](#filing-without-the-ai).
To have the AI propose a record for it, use `classify ID`.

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
- `review` with no IDs re-opens the review of every document still in the
  intake the same way (e.g. one that failed to stow), most advanced first,
  along with the classified documents not reviewed yet.
- An `ID` that matches no document is an error and nothing changes. A
  stowed document is taken out of storage and re-filed (see
  [Re-filing a document stowed with the wrong values](#re-filing-a-document-stowed-with-the-wrong-values)).
  A document with no review yet is reviewed as usual.
- The [learned values](learned-values.md) of the new record are recorded when
  it is saved, as for any review.

`classify ID` goes one step further back: it classifies the document again
(with its saved cabinet and given data), then re-opens its review and
stows it. `transcribe ID` transcribes it again too.

## Recovering a document that failed to stow

If stowing fails for a document, e.g. with
`Failed to stow 20261025-140307-042.pdf: File already exists at .../20261002-receipt.pdf`
because another file already has its destination, the document stays in
the intake with its review, at the `review` stage (as `filez4eva list`
shows), and every `stow` fails it the same way. To give it a free
destination, re-open its review and change the values (e.g. the part):

```bash
filez4eva review                        # every document still to review, this one included
filez4eva review 20261025-140307-042   # just this one
```

Either way its review is re-opened with the usual menu: (u)pdate the
values, and the document is stowed with the new record as soon as you
confirm it. Until then (quit, skip, Ctrl-C), the old review stays.
`review` with no IDs takes the documents in the intake that are reviewed
already first, then the classified ones not reviewed yet; it never
transcribes or classifies anything. If the new stow fails too,
`filez4eva stow 20261025-140307-042` (or `filez4eva stow`) tries again later
without reviewing it again.

## Re-filing a document stowed with the wrong values

If a document was stowed with the wrong values (a wrong date, account or
title, so the file and its transcript have the wrong name, or are in the
wrong folder or cabinet), name it to `review`, by its ID or by where it
went:

```bash
filez4eva review 20261025-140307-042
filez4eva review --stowed ~/Dropbox/accounts/2026/amazon/20261002-receipt.pdf
```

That's the one command: the document is taken back out of storage (as
`unstow` does), its review is re-opened with the usual menu (update the
values; redo to change the cabinet), and it is stowed again as soon as you
confirm, where the corrected record says. Afterwards:

- the file and its transcript are at the corrected destination, and
  nothing is left at the old one (folders left empty there stay, as with
  `unstow`);
- the sidecar is archived again in `<intake>/archive/`, with the new
  review and `results.stow`;
- the [learned values](learned-values.md) count the corrected record only,
  as if the document had only ever been reviewed with it.

If the record you confirm gives the same destination (e.g. you confirm it
unchanged), the document ends up where it was; that's no
`File already exists` error. `filez4eva stow ID` stows a stowed document
again with the record it has, where it was.

Any stage command works this way on a stowed document, redoing it from
its stage and every later one: `classify ID` classifies it again (with its
saved cabinet and given data), then re-opens its review and stows it;
`transcribe ID` transcribes it again first. Name documents as for
[unstow](#undoing-a-stow): any form of the ID, or `--stowed PATH` with one
or more paths where a document or its transcript was stowed (so a shell
glob works). IDs and `--stowed` can be combined, stowed documents can be
mixed with documents in the intake in one run, and a document named twice
counts once. A stage command with no documents named never picks up
stowed documents.

**If it isn't stowed again, nothing changes for it.** Quit, skip, empty
input at a prompt, Ctrl-C, or a failure at any stage (stow included, e.g.
another file already at the new destination) leaves the document stowed
where it was, saying `Left ID stowed at PATH` on stderr: its file and
transcript (with its old text, if it was transcribed again), its archived
sidecar (the old review and transcript record) and the learned values are
as they were before the run. Quit ends the run (every stowed document not
stowed again yet goes back); after a skip or a failure, the run carries on
with the next document. Delete is refused for a stowed document: skip or
quit leaves it stowed.

**A run that can't stow it again is refused for that document** before it
is touched, and nothing changes for it: `--through` a stage before stow
(e.g. `review --through review ID`), or a run with no terminal when the
document needs a review (any stage command but `stow`). The message says
`filez4eva unstow ID` takes it out of storage instead. The rest of the run
carries on. As with `unstow`, the document also fails, unchanged, if its
files aren't where its archived sidecar says, or its name is taken in the
intake. An ID or `--stowed` path that matches no document, or more than
one, is an error before anything moves for any document.

## Undoing a stow

`unstow` is the plain undo: it takes stowed documents back out of storage
and leaves them in the intake, reviewed, to file later. (To correct a
stowed document's values and file it again, you don't need it: see
[Re-filing a document stowed with the wrong values](#re-filing-a-document-stowed-with-the-wrong-values).)
Name each document by its ID:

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
filez4eva review --manual -c accounts 20261025-140307-042
```

The run prompts for each field of the `accounts` cabinet
(as [update](review.md) does, but with blank prompts), shows the
record and the review menu, and on confirm stows the file. No model is
called and no API key is needed, so any file type will do (e.g. a `.zip`
that can't be transcribed).

- **Which documents:** the new files for `ingest`, or the documents in the
  intake (or the ones named by ID) at the command's stage; with
  `--manual`, a document needs no transcript or classification to be at
  review. `stow` never reviews: `stow --manual` stows a document that was
  never transcribed or classified only when its
  [given data](given-data.md) is complete (e.g.
  `filez4eva stow --manual -c accounts -d 20261002 -f account=amazon -f part=receipt ID`).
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
`--manual`, instead of failing it. It counts as needing neither
transcription nor classification, so `review` and `stow` (and `classify`
going on to review) take it in the intake. In the transcribe batch (or,
for `classify`, `review` and `stow`, when the run starts), it gets one line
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
again. A `transcribe` (or `ingest`) run that stops before review
(`--through transcribe` or `--through classify`) still fails such a
document as an unsupported file type; `classify --through classify` leaves
it alone, as not transcribed (and fails it, named by ID, with
`Not transcribed yet`).
