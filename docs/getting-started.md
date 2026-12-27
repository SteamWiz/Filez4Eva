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

Filez4Eva works in stages, one command for each:

| Command | What it does | Prompts? |
|---------|--------------|----------|
| [`ingest`](ingest.md) | Moves files into the intake under a time-stamped name, each with an `X.yml` sidecar | No |
| [`transcribe`](transcribe.md) | Transcribes each document to Markdown, `X.md`, with an AI model ([text documents](transcribe.md#text-documents) are their own transcript) | No |
| [`classify`](classify.md) | Has an AI model propose a value for each field of the document's cabinet that isn't [given](given-data.md), for each document | Only for a document's cabinet, with several cabinets and no `-c` |
| [`review`](review.md) | Shows each proposed record, to confirm, update or redo with another cabinet | Yes, unless every value is [given](given-data.md) |
| [`stow`](stow.md) | Moves each confirmed document and its transcript (if it has one) into its cabinet, named by the cabinet's pattern | For documents not yet reviewed, unless every value is [given](given-data.md) |

One more command undoes a stow: [`unstow PATH`](recovery.md#undoing-a-stow) puts a
stowed document back in the intake, reviewed, e.g. to file it again after it
was stowed with the wrong values.

The main use case is two commands:

```bash
filez4eva classify -c NAME ~/Scans   # unattended: ingest, transcribe and classify every file for cabinet NAME
filez4eva stow                       # interactive: confirm or update each record, then stow it
```

**The cabinet comes first, and you choose it.** A document's
[cabinet](cabinets.md) is chosen before it is classified, so the model fills
in that cabinet's fields; the model never picks the cabinet. With a single
cabinet configured, it is used without asking. With several cabinets and no
`-c NAME` (`--cabinet NAME`), `classify` prompts `Cabinet:` for each
document, so to run it unattended give `-c`:
`filez4eva classify -c NAME ~/Scans`. See
[How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).

How the stages fit together:

- **The intake** is the holding area where documents wait between stages: a
  directory, `~/.filez4eva/intake` unless you set the `intake:` key in the
  [configuration](configuration.md#intake). `ingest` moves files into it and renames them.
- **A path means new files.** For `transcribe`, `classify`, `review` and
  `stow` (the stage commands), a path (a file, or a directory, top level
  only) names new files, which are ingested first. With no path, they work
  on the documents already in the intake, and `--ingested NAME` picks some
  of those. See [Which documents, in what order](pipeline.md#which-documents-in-what-order).
- **Earlier stages run as needed.** Each command runs any earlier stage a
  document hasn't had yet, so `filez4eva stow ~/Scans` alone ingests,
  transcribes, classifies, reviews and stows every file in `~/Scans`.
  Transcription is done for every document first, in one batch; the later
  stages then go one document at a time.
- **The `X.yml` sidecar** next to each document `X` in the intake records
  the result of each stage under `results.<stage>` (see
  [The X.yml sidecar](sidecar.md)). A stage that's already recorded
  isn't run again, so you can stop at any point and carry on later. Once a
  document is stowed, its sidecar moves to `<intake>/archive/`.
- **`--only`** makes `transcribe`, `classify`, `review` or `stow` act only on
  documents that have had every earlier stage, and skip the rest with a note
  on stderr, instead of running the missing stages. For example,
  `filez4eva review --ingested X` followed by `filez4eva stow --only` stows
  just the reviewed documents without any prompts, leaving the others as
  they are.
- **`--cabinet NAME` (`-c NAME`)** on `classify`, `review` or `stow` gives
  the cabinet of every document in the run that has none saved yet; see
  [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen).
- **Given data:** `--date`, `--field NAME=VALUE` and a record on stdin give
  values for every document in the run (a file, a directory, the intake or
  `--ingested`); classification fills in only the rest, and with every
  value given there is no model call and no review. See
  [Given data](given-data.md).
- **`--manual`** on `review` or `stow` files documents without the AI: no
  transcription or classification, just prompts for the cabinet's fields.
  See [Filing without the AI](recovery.md#filing-without-the-ai). A file transcribe
  can't handle (e.g. `.docx`) is filed that way by `review` and `stow`
  even without the flag. See
  [Files transcribe can't handle](recovery.md#files-transcribe-cant-handle).
- **`review --again NAME`** re-opens the saved review of one document in the
  intake, e.g. one that failed to stow because its destination exists. See
  [Reviewing a document again](recovery.md#reviewing-a-document-again).
- **`unstow PATH`** undoes a stow: the document stowed at `PATH` goes back
  to the intake, reviewed, so you can review it again and stow it with
  other values. See [Undoing a stow](recovery.md#undoing-a-stow).
