# Configuration

Create a `filez4eva.yml` file with:

```yaml
filez4eva:
  intake: '~/Dropbox/intake'   # Optional; default ~/.filez4eva/intake
  target: '~/Dropbox/accounts' # Target directory for stowed files
```

Directory paths in the configuration (the top-level `target`, each
cabinet's `target`, `intake`, and the `transcripts` `root`, top-level and in
a cabinet) must be absolute, or start with `~` or `~user`, which is
expanded first. A relative path, such as `Dropbox/accounts` or
`./accounts`, is a configuration error naming the key (and the cabinet),
and the command exits before touching any file or asking anything: every
command checks `intake`, and `classify`, `review` and `stow` check the
targets and transcript roots. This holds for every cabinet, not just the
one being used, and for the top-level `target` even when `cabinets` makes
it unused.

By default, files are stowed directly under the target, named after their
date and a title, keeping their extension:
```
~/Dropbox/accounts/<date>-<title>.<extension>
```

## Intake

The intake is the directory where documents wait between stages. `ingest`
(or any other command, given a file outside the intake) moves files into
it. Given no path, the stage commands work on the documents already in it
(or, with `--ingested NAME`, on the ones named). It is set with the
optional `intake` key:

```yaml
filez4eva:
  intake: '~/Dropbox/intake'   # Default: ~/.filez4eva/intake
```

It defaults to `~/.filez4eva/intake`, and is created (with any missing
parent directories) if it doesn't exist. It can also be set with the
`FILEZ4EVA_INTAKE` environment variable. Either way it must be an absolute
path or start with `~`; a relative one is an error, and every command exits
before the intake is created or any file is moved.

When [`stow`](stow.md) stows a document, its sidecar `X.yml` moves to
`<intake>/archive/`. The stage commands only look at the top level of the
intake, so archived sidecars are never documents. Nothing removes them,
except [`unstow`](recovery.md#undoing-a-stow), which moves one back to the intake.
