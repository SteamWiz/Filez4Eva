# Filez4Eva

⚠️ DISCLAIMER: This is a hobby/personal project. Not a commercial product. Not for production use.

## Shift scans, photos, and other files into structured folders for permanent safekeeping

Filez4Eva is a command-line tool that helps you organize files by naming them correctly and placing them in the right directory structure. It's especially useful for managing account documents, scanned files, photos, and other personal records. Each destination ("cabinet") has its own naming pattern, whose placeholders are the data fields you (or an AI model) fill in for each file.

## Installation

It's best to install using `pipx`:

```bash
pipx install filez4eva
```

If you don't have pipx installed, visit [the pipx site](https://pypa.github.io/pipx/) for installation instructions.

## The five commands

Filez4Eva works in stages, one command for each. Every stage command runs
its stage **and every later one**, through stow (see
[Everything forward](pipeline.md#everything-forward)):

| Command | What it does, then carries on through stow | Prompts? |
|---------|--------------|----------|
| [`ingest`](ingest.md) | Moves files into the intake under a time-stamped name, each with an `X.yml` sidecar | Only at the later stages |
| [`transcribe`](transcribe.md) | Transcribes each document to Markdown, `X.md`, with an AI model ([text documents](transcribe.md#text-documents) are their own transcript) | Only at the later stages |
| [`classify`](classify.md) | Has an AI model propose a value for each field of the document's cabinet that isn't [given](given-data.md), for each document | For a document's cabinet, with several cabinets and no `-c` |
| [`review`](review.md) | Shows each proposed record, to confirm, update or redo with another cabinet | Yes, unless every value is [given](given-data.md) |
| [`stow`](stow.md) | Moves each confirmed document and its transcript (if it has one) into its cabinet, named by the cabinet's pattern | No: it takes only documents already reviewed (or with every value [given](given-data.md)) |

`--through STAGE` stops each document after STAGE, e.g.
`--through classify` for no review.

To file a stowed document again with corrected values, name it to a stage
command: `filez4eva review ID` re-opens its review and stows it again (see
[Re-filing a document stowed with the wrong values](recovery.md#re-filing-a-document-stowed-with-the-wrong-values)).
One more command undoes a stow: [`unstow ID`](recovery.md#undoing-a-stow) puts a
stowed document back in the intake, reviewed. And
[`list`](recovery.md#finding-what-is-in-the-intake) shows what is in the
intake: one line per document not yet stowed, with its ID, file type,
cabinet, the last stage it completed and its heading.

The main use case is one command:

```bash
filez4eva ingest ~/Scans       # ingest, transcribe, classify, review and stow every new file
```

Or in two steps, the slow part unattended:

```bash
filez4eva ingest --through classify -c NAME ~/Scans   # unattended: ingest, transcribe and classify for cabinet NAME
filez4eva review                                      # interactive: confirm or update each record, then stow it
```

A run with no terminal (e.g. from a scheduler) stops before review on its
own, leaving each document ready for `filez4eva review`.

**The cabinet comes first, and you choose it.** A document's
[cabinet](cabinets.md) is chosen before it is classified, so the model fills
in that cabinet's fields; the model never picks the cabinet. With a single
cabinet configured, it is used without asking. With several cabinets and no
`-c NAME` (`--cabinet NAME`), classify prompts `Cabinet:` for each
document, so to run it unattended give `-c`:
`filez4eva ingest --through classify -c NAME ~/Scans`. See
[How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).

How the stages fit together:

- **The intake** is the holding area where documents wait between stages: a
  directory, `~/.filez4eva/intake` unless you set the `intake:` key in the
  [configuration](configuration.md#intake). `ingest` moves files into it and renames them.
- **New files go through `ingest`; after that, a document is known by its
  ID.** The ID is the stamp at the start of its name in the intake, e.g.
  `20261025-140307-042` for `20261025-140307-042.pdf`. `transcribe`,
  `classify`, `review` and `stow` (the stage commands) work on the
  documents in the intake at their stage, or on the ones named by ID (its name in the intake, or its transcript's or sidecar's, or
  a path to any of those, works too). See
  [Which documents, in what order](pipeline.md#which-documents-in-what-order).
- **Everything forward, never backwards.** Each command runs its stage and
  every later stage, never an earlier one: `filez4eva review` reviews and
  stows the classified documents (and re-opens the review of any still in
  the intake, e.g. one that failed to stow), and `filez4eva stow` stows
  the reviewed ones. A document that hasn't reached a command's stage is
  left alone; named by ID, it fails with the command to run next (e.g.
  `Not classified yet: run filez4eva classify ID`). `ingest` takes a new
  file through every stage. Transcription is done for every document
  first, in one batch; the later stages then go one document at a time.
- **Named documents start over from the named stage.** `classify ID`
  classifies the document again, then reviews and stows it; `review ID`
  re-opens its review, e.g. one that failed to stow because its
  destination exists. See
  [Reviewing a document again](recovery.md#reviewing-a-document-again).
- **The `X.yml` sidecar** next to each document `X` in the intake records
  the result of each stage under `results.<stage>` (see
  [The X.yml sidecar](sidecar.md)). A stage that's already recorded
  isn't run again (unless you name the document), so you can stop at any
  point and carry on later. Once a document is stowed, its sidecar moves to
  `<intake>/archive/`.
- **`--through STAGE`** on any of the five commands stops each document
  after STAGE, e.g. `filez4eva classify --through classify` classifies the
  intake and stops.
- **`--cabinet NAME` (`-c NAME`)** gives the cabinet of every document in
  the run that has none saved yet; see
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).
- **Given data:** `--date`, `--field NAME=VALUE` and (except on `ingest`)
  a record on stdin give values for every document in the run;
  classification fills in only the rest, and with every value given there
  is no model call and no review, e.g.
  `filez4eva ingest -d 20240213 -f title=receipt bill.pdf`. See
  [Given data](given-data.md).
- **`--manual`** on `ingest`, `review` or `stow` files documents without
  the AI: no transcription or classification, just prompts for the
  cabinet's fields. See [Filing without the AI](recovery.md#filing-without-the-ai).
  A file transcribe can't handle (e.g. `.docx`) is filed that way by any
  run that goes on to review, even without the flag. See
  [Files transcribe can't handle](recovery.md#files-transcribe-cant-handle).
- **`review ID`** on a stowed document re-files it in one run: it is taken
  out, its review is re-opened, and it is stowed again where the corrected
  record says (or left where it was if you quit). `review --stowed PATH...`
  names documents by where they were stowed. See
  [Re-filing a document stowed with the wrong values](recovery.md#re-filing-a-document-stowed-with-the-wrong-values).
- **`unstow ID`** undoes a stow: the stowed document goes back to the
  intake, reviewed, to file later. `unstow --stowed PATH...` names
  documents by where they were stowed, several at once. See
  [Undoing a stow](recovery.md#undoing-a-stow).
- **`list`** shows the documents in the intake (ingested, not yet
  stowed), oldest first, one line each: ID, file type, cabinet, last stage
  completed and, once transcribed, heading. It changes nothing. See
  [Finding what is in the intake](recovery.md#finding-what-is-in-the-intake).
