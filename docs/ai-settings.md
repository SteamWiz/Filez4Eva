# AI settings

## Transcription settings

`transcribe` uses these optional keys:

```yaml
filez4eva:
  transcribe:
    model: claude-opus-4-6              # Anthropic model ID
  anthropic:
    key: op://vault/anthropic/credential
```

- `transcribe: model:` defaults to `claude-opus-4-6`.
- `anthropic: key:` is the Anthropic API key. Like other config values, it
  may be a 1Password secret reference (`op://vault/item/field`, as copied
  with 1Password's "Copy Secret Reference"), which is read using the `op`
  CLI. This needs `op` installed and signed in. If `op` is missing or fails,
  Filez4Eva reports a config error and stops.
- `$(...)` command substitution in config values is no longer supported;
  such a value is now used as literal text. To migrate, replace
  `$(op read op://...)` with just `op://...`.
- The key can also be set with the `FILEZ4EVA_ANTHROPIC_KEY` environment
  variable, which takes precedence over the config file. Its value is used
  as given; an `op://` reference there is not read. If neither is set, the
  Anthropic SDK's own `ANTHROPIC_API_KEY` environment variable is used.

Filez4Eva only reads its own configuration; Kwark's configuration is never
used.

## Classification settings

`classify` uses these optional keys, as well as the `transcribe` model and
the `anthropic` key above:

```yaml
filez4eva:
  classify:
    model: claude-haiku-4-5     # Anthropic model ID (the default)
  doctypes:
    receipt:
      description: Proof of purchase or payment
    bill:
      description: A request for payment, usually with a due date
```

- `classify: model:` defaults to `claude-haiku-4-5`. Transcription still
  uses `transcribe: model:`.
- `doctypes` maps each document type to an optional `description`, which is
  shown to the model. Names must be single words (letters, digits, `-` and
  `_`). `other` is always available; configure it only to change its
  description. With no `doctypes`, every document's doctype is `other`.
- A `doctypes` value that isn't a mapping, a name that isn't a single word,
  or a description that isn't text is a configuration error, and `classify`
  exits before calling the model.
