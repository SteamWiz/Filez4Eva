"""List what is in the intake: one line per document not yet stowed, with
its ID, file type, cabinet, the last stage it completed and, once it is
transcribed, its heading. Read-only: nothing is written, no lock is taken
and no model is called."""

from dataclasses import dataclass
from pathlib import Path
import re
import shutil

from filez4eva.command import Filez4EvaCommand
from filez4eva.command.ingest_command import (
    SIDECAR_SUFFIX, files, intake_path, top_level_documents)
from filez4eva.command.transcribe_command import (
    is_raw, transcript_body, transcript_path)
from filez4eva.documents import TRANSCRIPT_SUFFIX, document_id
from filez4eva.error import Filez4EvaError
from filez4eva.stage import STAGES, load_sidecar, original_name, \
    saved_cabinet


# Shown for a column with no value (no cabinet, no file type)
NONE = '-'

# Shown as the stage of a document whose sidecar is missing or can't be
# read
UNKNOWN = '?'

# The stages a document in the intake can have completed (stow takes it
# out of the intake)
LISTED_STAGES = STAGES[:-1]

# The terminal width when it can't be told (e.g. output to a pipe)
DEFAULT_WIDTH = 80

# The fewest characters of a heading shown, however narrow the terminal
MIN_HEADING = 20

ELLIPSIS = '\u2026'

# A Markdown ATX heading: 1-6 #s, then a space or the end of the line
HEADING = re.compile(r'#{1,6}(?:\s+(.*))?$')

# The opening of a fenced code block
FENCE = re.compile(r'(`{3,}|~{3,})')


@dataclass
class Entry:
    """One line of the list"""

    id: str
    type: str
    cabinet: str = NONE
    stage: str = UNKNOWN
    heading: str = ''

    @property
    def columns(self) -> tuple:
        return (self.id, self.type, self.cabinet, self.stage)


def file_type(name: str) -> str:
    """The type of a file from its name: its last extension, lower case,
    without the dot, or '-' if it has none"""
    return Path(name).suffix.lstrip('.').lower() or NONE


def heading(text: str) -> str:
    """A document's heading from its Markdown: the first heading line (#s
    stripped) or, if there is none, the first non-blank line, leaving out
    fenced code blocks (the YAML of structured data) and HTML comments.
    '' if there is neither."""
    first = ''
    fence = None
    for line in text.splitlines():
        stripped = line.strip()
        if fence:
            if stripped.startswith(fence) and not stripped.strip(fence[0]):
                fence = None
            continue
        opening = FENCE.match(stripped)
        if opening:
            fence = opening.group(1)
            continue
        if not stripped or stripped.startswith('<!--'):
            continue
        found = HEADING.match(stripped)
        if found:
            title = re.sub(r'\s+#+$', '', found.group(1) or '').strip()
            if title and title.strip('#'):
                return title
            continue
        if not first:
            first = stripped
    return first


def read_heading(path: Path, results: dict) -> str:
    """The heading of a transcribed document (see heading): from its own
    text if it is a text document, otherwise from its transcript X.md
    without the header. '' if it isn't transcribed or the text can't be
    read."""
    if results.get('transcribe') is None:
        return ''
    try:
        if is_raw(results):
            text = path.read_text(encoding='utf-8')
        else:
            text = transcript_body(
                transcript_path(path).read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError):
        return ''
    return heading(text)


def shorten(text: str, width: int) -> str:
    """Text on one line (whitespace collapsed), cut to width characters
    with an ellipsis if it is longer"""
    text = ' '.join(text.split())
    if len(text) <= width:
        return text
    return text[:max(width - 1, 0)].rstrip() + ELLIPSIS


def last_stage(results: dict) -> str:
    """The latest stage of the intake (ingest to review) recorded in a
    document's results, or '?' if none is"""
    done = [stage for stage in LISTED_STAGES
            if results.get(stage) is not None]
    return done[-1] if done else UNKNOWN


def entry(path: Path) -> Entry:
    """The line for a document in the intake, from its sidecar. A sidecar
    that is missing or can't be read gives just the ID, the type of the
    file in the intake, and '?' for the stage."""
    found = Entry(document_id(path.name), file_type(path.name))
    try:
        results = load_sidecar(path)['results']
    except Filez4EvaError:
        return found
    original = original_name(results)
    if original:
        found.type = file_type(original)
    found.cabinet = saved_cabinet(results) or NONE
    found.stage = last_stage(results)
    found.heading = read_heading(path, results)
    return found


def is_document(path: Path, names: set) -> bool:
    """True if a file in the intake without a sidecar next to it is a
    document whose sidecar is missing, rather than a stray sidecar
    (X.yml) or the transcript of a file X in the intake (X.md)"""
    name = path.name
    if name.endswith(SIDECAR_SUFFIX):
        return False
    return not (name.endswith(TRANSCRIPT_SUFFIX)
                and name[:-len(TRANSCRIPT_SUFFIX)] in names)


def intake_documents(intake: Path) -> list:
    """Every document in the intake, in name order (so ID order, oldest
    first): the files with a sidecar next to them, and the ones whose
    sidecar is missing. Stowed documents (sidecars in the archive),
    subdirectories, hidden files and symbolic links are left out. Raises
    Filez4EvaError if the intake can't be read."""
    if not intake.is_dir():
        problem = 'not a directory' if intake.exists() \
            else 'no such directory'
        raise Filez4EvaError(f"Could not read intake {intake}: {problem}")
    try:
        ingested, other = top_level_documents(intake, intake)
    except OSError as error:
        raise Filez4EvaError(
            f"Could not read intake {intake}: {error}") from error
    names = {path.name for path in ingested + other}
    return sorted(ingested + [path for path in other
                              if is_document(path, names)])


def format_lines(entries: list, width: int) -> list:
    """The lines of the list: the columns aligned, then each heading cut to
    fit the width"""
    widths = [max(len(column) for column in columns)
              for columns in zip(*(e.columns for e in entries))]
    lines = []
    for item in entries:
        start = '  '.join(column.ljust(size) for column, size
                          in zip(item.columns, widths))
        room = max(width - len(start) - 2, MIN_HEADING)
        title = shorten(item.heading, room)
        lines.append(f"{start}  {title}".rstrip() if title
                     else start.rstrip())
    return lines


class ListCommand(Filez4EvaCommand):
    """Show the documents in the intake (ingested, not yet stowed), one
    line each, without changing anything"""

    name = 'list'
    summary = 'show the documents in the intake and how far each got'
    description = """
        List the documents in the intake (ingested but not yet stowed), one
        line each, oldest first (in ID order): the document's ID, its file
        type (the extension of the original file, e.g. pdf), its cabinet
        (- if none is saved yet), the last stage it completed (ingest,
        transcribe, classify or review) and, once it is transcribed, its
        heading from the transcript (or a text document's own text),
        shortened to fit the line.

        A document whose X.yml sidecar is missing or can't be read is
        listed too, with ? for its stage. Stowed documents are not listed.
        An empty intake prints `Intake is empty`. Read-only: nothing is
        changed and no AI model is called. It fails only if the intake
        itself can't be read."""

    @Filez4EvaCommand.wrap
    def execute(self):
        intake = intake_path(self.app.config)
        documents = intake_documents(intake)
        if not documents:
            self.status = 'Intake is empty'
            return None
        width = shutil.get_terminal_size((DEFAULT_WIDTH, 24)).columns
        lines = format_lines([entry(path) for path in documents], width)
        self.status = f"{files(len(lines))} in the intake"
        return '\n'.join(lines)
