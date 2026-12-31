# Ingesting Files

`ingest` takes new files: it moves them into the intake, the holding area
where documents wait to be processed, then carries them on through every
later stage (transcribe, classify, review and stow; see
[Everything forward](pipeline.md#everything-forward)):

```bash
filez4eva ingest ~/Desktop/Report.DOCX.pdf
```

To just move a file into the intake, stop after ingest:

```bash
filez4eva ingest --through ingest ~/Desktop/Report.DOCX.pdf
```

The path is required. Without one, `ingest` asks for it at a terminal (`File or directory to ingest:`); in a script, with no terminal, it says `missing path: File or directory to ingest` on stderr and exits with status 2, and nothing moves.

The file is moved into the [intake directory](configuration.md#intake) and renamed after the
current local time as `YYYYMMDD-HHMMSS-mmm` (`mmm` is milliseconds), followed
by its original extensions in lower case, with `Ingesting FILE` before it on
stderr (see [Progress output](pipeline.md#progress-output)). With
`--through ingest`, the new path is printed on stdout and the status is
`Ingested`; otherwise stdout has what the run's last stage prints (the
stowed path, by default), and the status counts every stage, e.g.
`Ingested 1 file | Transcribed 1 file | Classified 1 file | Reviewed 1 file | Stowed 1 file`.
For example, at 14:03:07.042:

| Original name       | Name in the intake             |
|---------------------|--------------------------------|
| `Report.DOCX.pdf`   | `20261025-140307-042.docx.pdf` |
| `Scan 10.14.03.pdf` | `20261025-140307-042.pdf`      |
| `README`            | `20261025-140307-042`          |

From then on, the document is known by its **ID**, the stamp at the start
of its name (`20261025-140307-042` in each example above): the stage
commands and `unstow` name documents by ID (see
[Which documents, in what order](pipeline.md#which-documents-in-what-order)).
`ingest` is the only command that takes new files.

`ingest` takes the later stages' options, as the stage commands do:

- `--through STAGE` stops each new document after STAGE (`ingest`,
  `transcribe`, `classify`, `review` or `stow`, the default). For example,
  `filez4eva ingest --through classify -c accounts ~/Scans` is the
  unattended batch: ingest, transcribe and classify, no review; run
  `filez4eva review` later to review and stow the documents.
- `--cabinet NAME`, `--date DATE` and `--field NAME=VALUE`
  ([given data](given-data.md)) for every new document, e.g.
  `filez4eva ingest -d 20240213 -f title=receipt bill.pdf`.
- `--manual` to file without the AI, e.g.
  `filez4eva ingest --manual -c accounts ~/Desktop/bill.pdf` (see
  [Filing without the AI](recovery.md#filing-without-the-ai)).

Stdin stays the source metadata (below), so a given-data record on stdin
works only on the other stage commands, after ingest. Every option is
checked before any file moves. A run with no terminal stops each new
document before review, ready for `filez4eva review` (see
[No terminal, no review](pipeline.md#no-terminal-no-review)).

- Extensions are the trailing suffixes that are 1-5 letters or digits and
  contain at least one letter, so `.03` and `.123` are not extensions, and
  nor is anything before them.
- Each document gets a stamp that no other file in the intake uses. A stamp
  is taken if any file in the intake is named `<stamp>` or starts with
  `<stamp>.` (another document, its `X.yml` sidecar or its `X.md`
  transcript). If it's taken, the next millisecond is used, until a free
  stamp is found. So ingesting `notes` and `notes.md` together gives
  `20261025-140307-042` and `20261025-140307-043.md`, and a later
  transcript of the first can never land on the second. A name whose
  sidecar is in the intake's `archive/` (a document stowed earlier) is
  passed over in the same way. An existing file is never overwritten.
- This also holds when several `ingest` runs into the same intake overlap on
  one machine: each run locks the intake while it checks and claims a
  stamp, so documents from different runs never share one. The lock is
  held only for that moment, not for the whole run, and no lock file is
  left in the intake. It doesn't cover runs on different machines sharing a
  network intake.
- `ingest` writes a [sidecar](sidecar.md), `X.yml`, next to the
  ingested file `X`, recording when it was ingested, its original name,
  the original file's creation time (where the operating system provides
  one) and modified time, and any source metadata.

Source metadata can be given with a repeatable `--meta KEY=VALUE` (or
`-m KEY=VALUE`) and as a YAML mapping on stdin. Both go into
`results.ingest.source`; a `--meta` value wins over the same key from
stdin:

```bash
printf 'from: email\nsubject: Your bill\n' \
  | filez4eva ingest --through ingest --meta via=scanner ~/Desktop/bill.pdf
```

- Values from stdin are read as plain text, so `0123` stays `0123`.
- Stdin that is empty, isn't valid YAML, or isn't a mapping is ignored.
- A `--meta` value without `=`, or with an empty key, is an error and
  nothing is moved.

To ingest every file in a directory:

```bash
filez4eva ingest ~/Desktop/scans
```

- Only non-hidden regular files at the top level are ingested, in name
  order. Subdirectories, hidden files (names starting with `.`) and symbolic
  links are left alone.
- The same source metadata (flags and stdin) is recorded for every file.
- Every file is ingested first, then the new documents are transcribed in
  one batch, then taken one at a time through classify, review and stow.
- The status on stderr counts the files, e.g.
  `Ingested 2 files | Already ingested 1 file` with `--through ingest`.

A document already in the intake, a file `X` with `X.yml` next to it, is
left alone: it isn't renamed or given a second sidecar. Its sidecar, and its
transcript `X.md` if there is one, are left alone too. Given as the argument,
such a file gives the status `Already ingested`, which is not an error, and
nothing on stdout. So running `ingest` on the intake directory itself only
picks up files that were dropped into it by hand. This pairing only counts
in the intake: elsewhere, `X` and `X.yml` are two ordinary files, and both
are ingested.

If a file can't be ingested, it stays where it was and nothing is left in
the intake for it. In a directory run, the error is reported on stderr and
the run carries on with the next file (and the files that were ingested
go on to the later stages); at the end the result paths are printed and
`ingest` exits non-zero. Ingesting a single file that fails also exits
non-zero. A document that fails at a later stage stays in the intake with
the stages it finished, and counts as failed in the same way; the message
names the stage that failed, e.g. `Failed to stow ...` (only a file that
couldn't be ingested gets `Failed to ingest ...`).
