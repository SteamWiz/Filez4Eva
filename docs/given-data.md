# Given data

When you already know some of the values for a batch of documents (their
cabinet, their date, a field), give them on the command line or on stdin.
`classify`, `review` and `stow` all take given data, and it applies to every
document the run works on: the documents in the intake (no IDs), or the
ones named by ID. Classification then fills in only the rest.

- `--cabinet NAME` (or `-c NAME`): the cabinet.
- `--date DATE` (or `-d DATE`): the date, as YYYYMMDD, e.g. `20240213`.
- `--field NAME=VALUE` (or `-f NAME=VALUE`, repeatable): the value of any
  other field.
- A YAML record on stdin, with the cabinet under `cabinet` and the fields
  (`date` included) under `data`.

For example, for a cabinet `accounts` whose pattern is
`{date.year}/{account}/{date}_{part}`:

```bash
# Every scan in ~/Scans is from the bank, dated 13 Feb 2024: the model
# proposes only the part, and review shows the rest marked (given)
filez4eva ingest ~/Scans
filez4eva classify -c accounts -d 20240213 -f account=royal-bank
filez4eva stow

# Everything given: no model call, no review menu, no prompts
doc=$(filez4eva ingest ~/Desktop/statement.pdf)
dest=$(filez4eva stow -c accounts -d 20240213 -f account=royal-bank \
  -f part=visa "$doc")

doc=$(filez4eva ingest ~/Desktop/statement.pdf)
printf 'cabinet: accounts\ndata:\n  date: 2024-02-13\n  account: royal-bank\n  part: visa\n' \
  | filez4eva stow "$doc"
```

How given data is used, for each document in the run:

1. **Saved with the document.** Before the document is classified, its
   cabinet is chosen as usual (the cabinet already saved for it, then the
   given cabinet, then the only cabinet, then a `Cabinet:` prompt; see
   [How a document's cabinet is chosen](cabinets.md#how-a-documents-cabinet-is-chosen)),
   and the given values of that cabinet's fields are saved with it as
   `results.given.data` in its [sidecar](sidecar.md), so later
   commands use them. Values given by an earlier run are kept, and new ones
   are added.
2. **Classification fills in only the rest.** The model is asked only for
   the cabinet's fields that weren't given (plus the doctype and summary);
   it is told the given values. The proposed record in `results.classify` is
   the given values plus the classified ones.
3. **Review shows them, marked.** At [review](review.md), the given
   values are shown with the rest, marked as given, e.g.
   `Date: 20240213 (given)`. Confirm accepts them. Update pre-fills them
   like any other value and can change them (the record saved is what you
   enter; `results.given` keeps what was given). Redo keeps the given values
   of the fields the new cabinet has.
4. **Complete given data skips the model and the menu.** With the cabinet
   and every one of its fields given (by this run, or saved by an earlier
   one), there is no model call and no review menu: the record is saved as
   `results.review`, with `input: true`, its
   [learned values](learned-values.md) are recorded (once per document), and
   it is counted as `Given` in the status (e.g. `Transcribed 3 files | Given 3 files | Stowed 3 files`). `stow` then stows the document without prompts and
   prints only its destination, so
   `dest=$(filez4eva stow -d 20240213 -f title=receipt "$doc")` works in
   a script (with `doc=$(filez4eva ingest file.pdf)` before it). `classify` and `review` record it the same way, print the
   document's path and don't prompt. A later `stow` (even `stow --only`)
   stows it. Under `--only`, complete given data stands in for classify and
   review when the cabinet is known without asking. The same goes for a
   document already classified but not reviewed, when every value given
   equals its classified one (see Conflicts below): `review` and `stow`
   record it as `results.review` with `input: true` and show no menu.

Nothing is prompted for before the run: a missing value is what
classification fills in, and review covers the rest. The cabinet is still
prompted for, per document, if it isn't given and there are several.

Checks:

- **Before anything moves:** an unknown cabinet (from `--cabinet` or
  stdin), an invalid date, a malformed `--field`, or a value with nothing
  left once normalized (see below) is an error before any file is touched.
  When the run's cabinet is known up front (given, or the only one), a
  `--field` name that isn't one of its fields is an error too. Use
  `--date`, not `--field date=...`, for the date.
- **Per document:** with several cabinets and no `-c`, the cabinet is chosen
  per document, so a `--field` name that the chosen cabinet doesn't have
  fails that document only (`Unknown field account for cabinet memories;
  known: event`); the run carries on with the others. Nothing is saved for
  that document, not even a cabinet chosen at the `Cabinet:` prompt, so the
  next run asks for it again (and a wrong choice can be corrected).
- **Conflicts fail that document only:** a given value that differs from
  the value already given for the document (e.g.
  `Date 20240213 given, but 20261025-140307-042.pdf already has date 20240101`),
  a given cabinet that differs from its saved cabinet, or a given value for
  a document that is already classified or reviewed (e.g.
  `Part visa given, but 20261025-140307-042.pdf is already classified with part receipt`)
  is reported and the run carries on. Equal values are fine: giving a
  reviewed document the values it already has stows it as reviewed.

The flags and stdin:

- Flags win over stdin.
- `--date` must be YYYYMMDD, e.g. `20240213`. On stdin, `date` may be
  `20240213`, `'20240213'` or `2024-02-13`.
- On stdin, the recognised keys are `cabinet` and `data`; any other
  top-level keys are ignored. Under `data`, keys that aren't fields of the
  document's cabinet are ignored (unlike `--field` names).
- Stdin that is empty, isn't valid YAML, isn't a mapping, or has neither a
  `cabinet` nor `data` is ignored (so the command runs as usual). A `data`
  value that isn't a mapping, or a value that isn't a single value, is an
  error.
- Values on stdin are read as plain text, so `0123` stays `0123` and `yes`
  stays `yes`. `~` and `null` are treated as missing, so that value is left
  to classification.
- A given value applies to every document in the run; there is no way to
  give a different record for each file of a directory.

However the values are supplied (flags, stdin, prompts or the AI), every
field other than `date` ends up hyphen-separated-lower: accents are
stripped, letters are lowercased, and each run of anything other than `a-z`
and `0-9` becomes a single hyphen, trimmed at both ends. So
`Royal Bank of Canada` becomes `royal-bank-of-canada`, and the value can
never contain `/` or `..`. A value with nothing left (such as `../`) is
rejected: from a flag or stdin, the command exits with an error before
anything moves; typed at a prompt, the prompt asks again. A normalized value
typed at a prompt is used without asking again.
