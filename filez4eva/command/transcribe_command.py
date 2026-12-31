from datetime import datetime, timezone
import hashlib
from pathlib import Path

import yaml
from kwark.ai import KwarkAIError, TRANSCRIBE_DISCLAIMER, transcribe
from wizlib.inputs import NO_INPUT

from filez4eva.atomic import write_atomically
from filez4eva.command import Filez4EvaCommand
from filez4eva.command import ingest_command
from filez4eva.error import Filez4EvaError
from filez4eva.progress import ai_progress
from filez4eva.forward import through_input
from filez4eva.stage import StageCommand, documents_input, record_result


# Model used when `filez4eva: transcribe: model:` is not configured
DEFAULT_MODEL = 'claude-opus-4-6'

# The transcript header: a fenced YAML block at the very top of X.md
HEADER_OPEN = '```yaml'
HEADER_CLOSE = '```'

# Transcripts written before the fenced header have YAML front matter,
# opened and closed by this line; they are still read
FRONT_MATTER_DELIMITER = '---'

CHUNK_SIZE = 1024 * 1024

# The binary file types the model transcribes (lower-case suffixes): PDF
# and images. Any other file that decodes as UTF-8 text is a text document,
# its own transcript (see read_text).
TRANSCRIBABLE = ('.pdf', '.png', '.jpg', '.jpeg', '.gif', '.webp')

# Key in results.transcribe of a text document: the document is its own
# transcript, so no X.md is written and later stages read the file itself
RAW = 'raw'

# Status label for text documents (`Not transcribed 1 file (text)`)
TEXT_DONE = ('Not transcribed', 'text')

# Key in each YAML data block of a transcript that maps every other key in
# the block to the label as it appeared in the document
LABELS_KEY = 'key-labels'

# The instructions sent with every file the model transcribes, in place of
# Kwark's default prompt: the same full transcription, but with all
# structured data as YAML (see docs/transcribe.md). Best-effort:
# the model's output is not checked or rewritten.
TRANSCRIBE_PROMPT = f"""\
Transcribe the contents of the file to Markdown, verbatim and in full. \
Keep headings and running prose as Markdown. If there are visual elements \
such as diagrams, describe them precisely. If the file is mostly or \
entirely an image, the Markdown may consist exclusively of description.

Transcribe all structured data as fenced YAML code blocks (```yaml ... \
```), instead of Markdown tables or lists. Structured data means tables, \
form-style label/value fields (e.g. "Invoice No.: 1234", "Total: $56.00") \
and line items. Never write a Markdown table. Leave out none of the data: \
every row, column and value goes into the YAML.

Rules for each YAML block:

- The block is a YAML mapping.
- Represent tabular data (tables, line items) as a YAML array, one item \
per row, under a key that names the table (e.g. `line-items`). Each item \
is a mapping from the column keys to that row's values.
- Write label/value fields as keys and values of the mapping.
- Use hyphen-separated-lower keys: lower-case words joined by hyphens, \
with no spaces, underscores, punctuation or capitals (e.g. \
`invoice-number`, `unit-price`, `due-date`). Derive each key from the \
label, column heading or table title in the document.
- End the block with a `{LABELS_KEY}` mapping from each key used in the \
block (table names included) to the label as it appeared in the document, \
quoted (e.g. `invoice-number: "Invoice No."`). For a key with no label in \
the document, describe what it holds instead.
- Copy values as they appear in the document; quote any value that YAML \
would otherwise change or misread (amounts with currency signs, \
leading zeros, dates, codes, values containing `: ` or `#`).

Example. A document with this label/value block and table:

    Invoice No.: 1234
    Date: 2026-03-01

    Item        Qty   Unit Price
    USB hub     2     $10.00
    Cable       1     $5.50

is transcribed as:

```yaml
invoice-number: "1234"
date: "2026-03-01"
{LABELS_KEY}:
  invoice-number: "Invoice No."
  date: "Date"
```

```yaml
line-items:
  - item: "USB hub"
    qty: 2
    unit-price: "$10.00"
  - item: "Cable"
    qty: 1
    unit-price: "$5.50"
{LABELS_KEY}:
  line-items: "Line items (untitled table)"
  item: "Item"
  qty: "Qty"
  unit-price: "Unit Price"
```
"""


def file_sha256(path: Path) -> str:
    """Return the hex SHA-256 digest of a file, read in chunks"""
    digest = hashlib.sha256()
    with open(path, 'rb') as file:
        while chunk := file.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def transcript_path(path: Path) -> Path:
    """Return the transcript path for a file: the full name plus '.md', so
    scan.pdf becomes scan.pdf.md"""
    return Path(str(path) + '.md')


def transcribable(path: Path) -> bool:
    """True if the file's extension is one of the binary types the model
    transcribes (TRANSCRIBABLE, any case)"""
    return path.suffix.lower() in TRANSCRIBABLE


def read_text(path: Path):
    """Return the content of a text document, or None if the file isn't
    one: its extension is a type the model transcribes, or its content
    doesn't decode as UTF-8 or has a NUL byte. Raises OSError if the file
    can't be read."""
    if transcribable(path):
        return None
    data = path.read_bytes()
    if b'\x00' in data:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return None


class UnsupportedFileType(Filez4EvaError):
    """A file that is neither a type the model transcribes nor UTF-8 text:
    a permanent failure for that file. review and stow file such a
    document without transcribe or classify (see
    StageCommand.transcribe_all)."""

    def __init__(self, path: Path):
        self.suffix = path.suffix or '(none)'
        super().__init__(
            f"Unsupported file type {self.suffix}: transcribe supports "
            f"{', '.join(TRANSCRIBABLE)} and UTF-8 text")


def unsupported(path: Path) -> UnsupportedFileType:
    """The error for a file that is neither a type the model transcribes
    nor UTF-8 text"""
    return UnsupportedFileType(path)


def cannot_transcribe(path: Path) -> bool:
    """True if transcribe can't handle the file: it is neither a type the
    model transcribes nor UTF-8 text (see unsupported). False if the file
    is missing or can't be read (the stage that reads it reports that)."""
    if not path.is_file() or transcribable(path):
        return False
    try:
        return read_text(path) is None
    except OSError:
        return False


def is_raw(results: dict) -> bool:
    """True if a document's results.transcribe says it is its own
    transcript (a text document: `raw: true`)"""
    transcribed = results.get('transcribe')
    return isinstance(transcribed, dict) and transcribed.get(RAW) is True


def recorded_transcript(path: Path, results: dict) -> Path:
    """Return a document's transcript X.md, checked against the name in its
    results.transcribe. Raises Filez4EvaError if that names another file,
    so a sidecar can never point a stage at a different file."""
    target = transcript_path(path)
    transcribed = results.get('transcribe')
    name = transcribed.get('transcript') \
        if isinstance(transcribed, dict) else None
    if name is not None and name != target.name:
        raise Filez4EvaError(
            f"results.transcribe names transcript {name!r}, not "
            f"{target.name!r}")
    return target


def split_header(text: str) -> tuple:
    """Return (header, rest) for a transcript: the header as a dict and the
    lines after it. The header is a fenced YAML block (```yaml ... ```) or,
    for older transcripts, YAML front matter (--- ... ---), and only counts
    if it opens on the very first line, so a YAML block later in the body
    is never taken for it. With no header, or one that is never closed,
    return ({}, every line). A closed header that isn't a valid YAML
    mapping still ends at its closing line, with an empty dict."""
    lines = text.splitlines()
    if not lines:
        return {}, lines
    first = lines[0].strip()
    if first == HEADER_OPEN:
        close = HEADER_CLOSE
    elif first == FRONT_MATTER_DELIMITER:
        close = FRONT_MATTER_DELIMITER
    else:
        return {}, lines
    for index, line in enumerate(lines[1:], start=1):
        if line.strip() == close:
            try:
                data = yaml.safe_load('\n'.join(lines[1:index]))
            except yaml.YAMLError:
                data = None
            return (data if isinstance(data, dict) else {},
                    lines[index + 1:])
    return {}, lines


def read_transcript_header(path: Path) -> dict:
    """Return the header of a transcript file as a dict (see split_header),
    or an empty dict if the file is missing, unreadable, has no header, or
    the header isn't a valid YAML mapping"""
    try:
        text = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return {}
    return split_header(text)[0]


def format_transcript(source: str, sha256: str, model: str,
                      transcribed: str, markdown: str) -> str:
    """Return the transcript file content: the header as a fenced YAML
    block, the disclaimer comment, a blank line, then the Markdown with a
    trailing newline"""
    header = yaml.safe_dump(
        {'source': source, 'sha256': sha256, 'model': model,
         'transcribed': transcribed},
        sort_keys=False, allow_unicode=True, default_flow_style=False)
    body = markdown.strip('\n')
    return (f"{HEADER_OPEN}\n{header}{HEADER_CLOSE}\n"
            f"<!-- {TRANSCRIBE_DISCLAIMER} -->\n\n"
            f"{body}\n")


def transcript_body(text: str) -> str:
    """Return a transcript's Markdown without its header (fenced YAML block
    or older front matter) and AI disclaimer comment"""
    _, lines = split_header(text)
    if lines and lines[0].strip() == f'<!-- {TRANSCRIBE_DISCLAIMER} -->':
        lines = lines[1:]
    return '\n'.join(lines).strip('\n')


def transcribe_model(config) -> str:
    """Model from `filez4eva: transcribe: model:`, or the default"""
    return config.get('filez4eva-transcribe-model') or DEFAULT_MODEL


def transcribe_file(path: Path, model: str, api_key=None,
                    fresh: bool = False) -> tuple:
    """Transcribe a file in place, writing FILE.md next to it, unless that
    transcript's sha256 already matches the file (with fresh, it is
    transcribed again all the same). Return (transcript path,
    'Transcribed' or 'Unchanged'). Nothing is ingested or moved. Raises
    Filez4EvaError if the file is missing, isn't a type the model
    transcribes (TRANSCRIBABLE; checked before any model call), or
    transcription fails, leaving any existing transcript as it was."""
    if not path.is_file():
        raise Filez4EvaError(f"File {path} must exist")
    if not transcribable(path):
        raise unsupported(path)
    sha256 = file_sha256(path)
    target = transcript_path(path)
    if target.is_file() and not fresh:
        cached = read_transcript_header(target).get('sha256')
        if cached is not None and str(cached) == sha256:
            return target, 'Unchanged'
    try:
        with ai_progress('Transcribing', 'Transcribed'):
            markdown = transcribe(path, model=model, api_key=api_key,
                                  prompt=TRANSCRIBE_PROMPT)
    except KwarkAIError as err:
        raise Filez4EvaError(f"Transcription failed: {err}") from err
    transcribed = datetime.now(timezone.utc).isoformat(timespec='seconds')
    write_atomically(target, format_transcript(
        path.name, sha256, model, transcribed, markdown))
    return target, 'Transcribed'


class TranscribeCommand(StageCommand):
    """
        Transcribe documents to Markdown with an AI model, writing X.md next
        to each document X in the intake and recording results.transcribe
        in its X.yml sidecar, then classify, review and stow them (see
        Everything forward below). With --through transcribe, prints each
        transcript's path. `filez4eva transcribe ID` transcribes a
        document again, with a new model call, and carries it on.

        The model transcribes PDF and image files (.pdf, .png, .jpg,
        .jpeg, .gif, .webp). Any other file whose content is UTF-8 text
        (e.g. .txt, .md, .csv, .json, or no extension) is a text document:
        it is its own transcript, so there is no model call and no X.md;
        results.transcribe records `raw: true`, later stages read the file
        itself, and its path is printed. Any other file fails as an
        unsupported file type, unless the run goes on to review, where it
        is filed by hand (see Manual in `filez4eva review --help`).
    """

    # Transcribe the documents in the intake, or the ones named by ID, to
    # Markdown with Claude, then take them on through classify, review and
    # stow (see StageCommand.run). Writes X.md next to each document X in the
    # intake and records results.transcribe in X.yml. A text document is its
    # own transcript: no model call and no X.md, just results.transcribe with
    # `raw: true`. ingest's run after it ingests is a TranscribeCommand too
    # (see IngestCommand).

    name = 'transcribe'
    summary = 'transcribe documents to Markdown (X.md) with an AI model'
    stage = 'transcribe'
    done = 'Transcribed'
    doing = 'Transcribing'
    outcomes = (TEXT_DONE,)

    through: str = through_input('transcribe')
    manual = NO_INPUT
    documents: list[str] = documents_input('transcribe')

    @property
    def model(self) -> str:
        """Model from `filez4eva: transcribe: model:`, or the default"""
        return transcribe_model(self.app.config)

    @property
    def api_key(self):
        """Key from `filez4eva: anthropic: key:` (or the
        FILEZ4EVA_ANTHROPIC_KEY environment variable). None if unset, so the
        Anthropic SDK falls back to ANTHROPIC_API_KEY."""
        return self.app.config.get('filez4eva-anthropic-key') or None

    def act(self, path: Path) -> str:
        """Transcribe an ingested document (reusing a transcript whose
        sha256 matches), record results.transcribe, and return the
        transcript path. A text document (see read_text) is its own
        transcript: record results.transcribe with `raw: true` and its
        length, with no model call and no X.md (one already there is left
        alone and never used), count it as TEXT_DONE, and return its
        path. A document named to be transcribed again (see
        StageCommand.redone) is sent to the model again, whatever its
        transcript."""
        if not path.is_file():
            raise Filez4EvaError(f"File {path} must exist")
        text = read_text(path)
        if text is not None:
            record_result(path, self.stage, {
                'at': ingest_command.now().isoformat(timespec='seconds'),
                RAW: True,
                'length': len(text),
            })
            self.outcome = TEXT_DONE
            return str(path)
        # A document named to be transcribed again gets a new transcript
        target, _ = transcribe_file(path, self.model, self.api_key,
                                    fresh=path in self.redone)
        at = ingest_command.now()
        try:
            text = target.read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError) as err:
            raise Filez4EvaError(
                f"Could not read transcript {target}: {err}") from err
        model = read_transcript_header(target).get('model') or self.model
        record_result(path, self.stage, {
            'at': at.isoformat(timespec='seconds'),
            'model': str(model),
            'transcript': target.name,
            'length': len(transcript_body(text)),
        })
        return str(target)

    @Filez4EvaCommand.wrap
    def execute(self):
        return self.run()
