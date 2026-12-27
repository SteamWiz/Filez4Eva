# Transcript location

When `stow` stows a document, its transcript goes next to the stowed file
by default (`adjacent`). To keep transcripts in a
parallel tree instead:

```yaml
filez4eva:
  transcripts:
    location: parallel           # or 'adjacent' (the default)
    root: ~/Dropbox/transcripts
```

With `location: parallel`, the transcript goes under the root at the same
path as the stowed file under the cabinet target, with `.md` added to the
file's name. Where exactly depends on whose `root` it is:

- The top-level `root` is shared by every cabinet that doesn't set its own,
  so each cabinet gets a folder named after it:
  `<root>/<cabinet>/<path under the cabinet target>.md`. For example, stowing
  into the `finances` cabinet at `2026/amazon/20261002_receipt.pdf` puts the
  transcript at
  `~/Dropbox/transcripts/finances/2026/amazon/20261002_receipt.pdf.md`.
  Without a `cabinets` section the single cabinet is named `default`, so
  transcripts go under `<root>/default/`.
- A `root` set in a cabinet's own `transcripts` block belongs to that cabinet
  alone and mirrors its target directly, with no cabinet folder:
  `<root>/<path under the cabinet target>.md`.

Missing directories are created, and the root may be on another filesystem.

A cabinet can override either key with its own `transcripts` block; a key it
doesn't set falls back to the top-level value:

```yaml
filez4eva:
  transcripts:
    location: parallel
    root: ~/Dropbox/transcripts
  cabinets:
    accounts:
      target: ~/Dropbox/accounts         # ~/Dropbox/transcripts/accounts/...
    memories:
      target: ~/Dropbox/memories
      transcripts:
        location: adjacent               # transcripts next to the files
    hickory:
      target: ~/clients/hickory/files
      pattern: '{date.year}/{date}-{description}'
      transcripts:
        root: ~/clients/hickory/sources  # ~/clients/hickory/sources/...
```

Here a document stowed in `hickory` at `2026/20261106-acme-invoice.pdf` has
its transcript at `~/clients/hickory/sources/2026/20261106-acme-invoice.pdf.md`.

The `root` must be an absolute path or start with `~`. A `location` other
than `adjacent` or `parallel`, `parallel` without a `root`, a relative
`root` (even with `location: adjacent`), or a `transcripts` value (top-level or in a cabinet) that isn't a
mapping is a configuration error, and `classify`, `review` and `stow` exit
before prompting or touching any file. An error in a top-level setting names the top level rather
than a cabinet. An empty `transcripts:` block, or an empty `location`, counts
as unset, but other values such as `no` or `0` are rejected as invalid
locations.

This only affects `stow`. Until a document is stowed, `transcribe` keeps
its transcript next to it in the intake (also when `classify` or another
command transcribes it).
