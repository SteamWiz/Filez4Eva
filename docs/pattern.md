# Destination pattern

The layout under `target` can be changed with the optional `pattern` key:

```yaml
filez4eva:
  target: '~/Dropbox/accounts'
  pattern: '{date.year}/{account}/{date}_{part}'
```

The default is `'{date}-{title}'`. Quote the pattern in YAML, since it
starts with `{`.

The pattern is the only place the cabinet's fields are named: each
placeholder is a field, and the fields are prompted for (and shown to the
AI) in the order they first appear. A field's first placeholder sets its
position, whether or not it has a modifier, so with
`'{date.year}/{account}/{date}_{part}'` the order is date, account, part.
Placeholders:
- `{date}`: the date as YYYYMMDD, e.g. `20240213`.
- `{date.year}`: the date's four-digit year, e.g. `2024`. It sets the
  date's position in the field order like `{date}` does.

Every pattern must contain a date placeholder, `{date}` or `{date.year}`
(or both). Either way the date is a field of the cabinet: it is proposed
by `classify`, shown by `review`, set with `--date` and must be a valid
YYYYMMDD date. With only `{date.year}`, such as
`'{date.year}/{project}/{label}'`, the full date isn't in the destination,
so two documents with the same values land on the same path, and the
second is refused (`stow` never overwrites).
- `{name}`: any other field, where `name` is lowercase letters, digits and
  underscores, starting with a letter (e.g. `{title}`, `{account}`,
  `{event}`). Its value is hyphen-separated-lower.

The source file's extension (e.g. `.pdf`) is always added to the end, so
don't put it in the pattern. Use `/` to create subdirectories; missing
directories are created. `{{` and `}}` are literal braces, and any other
text is used literally. Since field values contain hyphens, use another
separator such as `_` between two fields if you want to tell them apart
later.

A pattern is a configuration error, and `classify`, `review` and `stow` exit
before touching any file or prompting, if it:
- doesn't contain a date placeholder (`{date}` or `{date.year}`)
- has a placeholder that isn't a valid field name, such as `{}`, `{0}`,
  `{Title}`, `{title:>4}`, `{title!r}` or `{title[0]}`
- has a modifier other than `{date.year}`
- has unbalanced braces
- is absolute, starts with `~`, or contains `..`
