"""Shared logic for the stage commands (transcribe, classify, review and
stow, and ingest's run after it ingests): which documents a run works on
(the documents in the intake at the command's stage, or the ones named by
ID, stowed ones included), the stages it runs (its own and every later
one, through stow or --through STAGE; never an earlier one), the order of
work (a transcribe batch, then a per-file cycle through the later
stages), the `results` in each document's X.yml sidecar, and per-file
errors, each naming the stage that failed."""

from pathlib import Path
import sys
from textwrap import fill

import yaml
from wizlib.parser import WizParser
from wizlib.ui.shell_ui import Emphasis

from filez4eva.command import Filez4EvaCommand
from filez4eva.command import ingest_command
from filez4eva.command.ingest_command import (
    ARCHIVE, files, intake_dir, intake_lock, intake_path, sidecar_path,
    top_level_documents, write_sidecar)
from filez4eva.documents import Documents, NotIngested, document_id
from filez4eva.error import Filez4EvaError
from filez4eva.fields import DATE_FIELD, FIELD_NAME, Field, check_value


# Every stage, in pipeline order. A document's progress is the latest one
# recorded in its results.
STAGES = ('ingest', 'transcribe', 'classify', 'review', 'stow')

# The stage before which a document's cabinet must be known
CLASSIFY = 'classify'

# The stage that prompts: a run with no terminal stops before it
REVIEW = 'review'

# The last stage, where every run ends unless --through says otherwise
STOW = 'stow'

# Stage of the batch that runs on every selected document before any later
# stage starts on any of them
BATCH_STAGE = 'transcribe'

# The classify stage's progress line (see stage_line), also before its
# cabinet prompt
CLASSIFY_DOING = 'Classifying'

# Key under `results` of what is given for a document before it is
# classified: when, its cabinet, and the field values given for it (data)
GIVEN = 'given'

# Stages that given data can stand in for: a document with its cabinet and
# every field given is recorded as reviewed without the model or the menu
GIVEN_STAGES = (CLASSIFY, REVIEW)

# Status label for documents recorded straight from complete given data
GIVEN_DONE = 'Given'

# Line width of the generated paragraphs of `filez4eva COMMAND --help`
HELP_WIDTH = 68


def load_sidecar(path: Path) -> dict:
    """Return the sidecar of an ingested document, with `results` always a
    mapping. Unlike read_sidecar, raises Filez4EvaError if the sidecar can't
    be read or isn't a mapping, so a stage never overwrites it."""
    sidecar = sidecar_path(path)
    try:
        data = yaml.safe_load(sidecar.read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise Filez4EvaError(
            f"Could not read sidecar {sidecar}: {error}") from error
    if not isinstance(data, dict):
        raise Filez4EvaError(f"Sidecar {sidecar} must be a YAML mapping")
    results = data.get('results')
    if results is None:
        results = data['results'] = {}
    if not isinstance(results, dict):
        raise Filez4EvaError(
            f"results in sidecar {sidecar} must be a mapping")
    return data


def saved_cabinet(results: dict):
    """Return the cabinet saved for a document, from its results: the
    cabinet given before classify (results.given.cabinet). Sidecars from
    before results.given have none; for them, the cabinet confirmed at
    review (results.review.cabinet), then the one chosen at classify
    (results.classify.cabinet), stand in for it. None if there is none."""
    for stage in (GIVEN, 'review', 'classify'):
        record = results.get(stage)
        cabinet = record.get('cabinet') if isinstance(record, dict) \
            else None
        if isinstance(cabinet, str) and cabinet.strip():
            return cabinet.strip()
    return None


def given_values(results: dict) -> dict:
    """Return the field values given for a document (results.given.data),
    by field name, as text; empty if there are none"""
    given = results.get(GIVEN)
    data = given.get('data') if isinstance(given, dict) else None
    if not isinstance(data, dict):
        return {}
    return {str(name): str(value) for name, value in data.items()
            if value is not None}


def reached(results: dict, stage: str) -> bool:
    """True if a document has results.<stage>, or, for classify, a review:
    a record from complete given data is a review with no classify"""
    if results.get(stage) is not None:
        return True
    return stage == CLASSIFY and results.get('review') is not None


def original_name(results: dict):
    """The document's original file name (results.ingest.original-name),
    or None if none is recorded"""
    ingest = results.get('ingest')
    name = ingest.get('original-name') if isinstance(ingest, dict) else None
    return str(name) if name else None


def stage_line(doing: str, path: Path, results: dict = None) -> str:
    """The progress line on stderr before a stage starts on an ingested
    document: what the stage is doing, the document's name in the intake
    and its original name, e.g. `Transcribing 20261025-140307-042.pdf (Scan
    10.14.03.pdf)`. results are read from the sidecar if not given; if it
    can't be read, the line has just the name (the stage reports the
    error)."""
    if results is None:
        try:
            results = load_sidecar(path)['results']
        except Filez4EvaError:
            results = {}
    original = original_name(results)
    return f"{doing} {path.name} ({original})" if original \
        else f"{doing} {path.name}"


def record_result(path: Path, stage: str, result: dict):
    """Save results.<stage> in a document's sidecar, keeping the rest"""
    data = load_sidecar(path)
    data['results'][stage] = result
    write_sidecar(path, data)


def status_label(label, count: int) -> str:
    """A part of the status: a label and its count of files, e.g.
    `Transcribed 2 files`. A label can also be a (label, note) pair, e.g.
    ('Not transcribed', 'text') for `Not transcribed 1 file (text)`."""
    if isinstance(label, tuple):
        label, note = label
        return f"{label} {files(count)} ({note})"
    return f"{label} {files(count)}"


def progress(path: Path) -> int:
    """The position in STAGES of the latest stage recorded for a document,
    or -1 if none is, or its sidecar can't be read (the run reports that
    when it gets to the document)"""
    try:
        results = load_sidecar(path)['results']
    except Filez4EvaError:
        return -1
    return latest(results)


def latest(results: dict) -> int:
    """The position in STAGES of the latest stage in a document's results,
    or -1 if there is none"""
    return max((index for index, stage in enumerate(STAGES)
                if results.get(stage) is not None), default=-1)


def terminal() -> bool:
    """True if the run can prompt: stdin is a terminal. A record piped on
    stdin doesn't count against it: WizLib's StreamHandler reads it, then
    reopens stdin from the controlling terminal when there is one. Tests
    patch this."""
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def stage_classes() -> dict:
    """The stage command classes after ingest, by stage"""
    # Imported here: each command module imports this one
    from filez4eva.command.classify_command import ClassifyCommand
    from filez4eva.command.review_command import ReviewCommand
    from filez4eva.command.stow_command import StowCommand
    from filez4eva.command.transcribe_command import TranscribeCommand
    return {command.stage: command for command in (
        TranscribeCommand, ClassifyCommand, ReviewCommand, StowCommand)}


def check_through(stage: str, through: str, manual: bool = False):
    """Raise Filez4EvaError, before anything moves, if --through names a
    stage before the command's own, or if --manual (which files documents
    by hand at review) stops before review"""
    position = STAGES.index(stage)
    if STAGES.index(through) < position:
        raise Filez4EvaError(
            f"--through {through} comes before {stage}; use one of: "
            + ', '.join(STAGES[position:]))
    if manual and STAGES.index(through) < STAGES.index(REVIEW):
        raise Filez4EvaError(
            "--manual files documents by hand at review; use --through "
            "review or stow with it")


def add_forward_args(parser: WizParser, stage: str, manual_ok: bool):
    """Add the options of the stages after a command's own: --through,
    --cabinet, --date, --field and (for manual_ok) --manual"""
    parser.add_argument(
        '--through', metavar='STAGE', choices=STAGES,
        help="stop each document after this stage (one of "
        + ', '.join(STAGES[STAGES.index(stage):]) + "). Default: stow")
    parser.add_argument(
        '--cabinet', '-c', metavar='NAME',
        help="the cabinet of every document in the run that has none saved "
        "yet, instead of a prompt for each one")
    parser.add_argument(
        '--date', '-d', metavar='DATE',
        help="given data: the date of every document in the run, as "
        "YYYYMMDD")
    parser.add_argument(
        '--field', '-f', action='append', metavar='NAME=VALUE',
        help="given data: the value of a field for every document in the "
        "run (repeatable)")
    if manual_ok and stage == STOW:
        parser.add_argument(
            '--manual', action='store_true',
            help="file without the AI: a document with complete given "
            "data is ready to stow with no transcript or classify result "
            "(no API key needed, any file type); nothing is prompted for")
    elif manual_ok:
        parser.add_argument(
            '--manual', action='store_true',
            help="file without the AI: no transcribe or classify (no API "
            "key needed, any file type); type the record in at the field "
            "prompts, which start blank (or with the given values), then "
            "confirm it at the review menu")


def forward_help(manual_ok: bool, stdin: bool = True,
                 stage: str = None) -> list:
    """Paragraphs of `filez4eva COMMAND --help` on the later stages,
    shared by the stage commands and ingest: no terminal, the cabinet,
    given data, --manual (for manual_ok) and progress. Without stdin,
    given data doesn't come from stdin (ingest's stdin is source
    metadata). stage is the command's own stage: stow's --manual
    prompts for nothing."""
    record = " and a YAML record on stdin (`cabinet`, and the fields " \
        "under `data`)" if stdin else ""
    flags = "; flags win over stdin" if stdin else ""
    paragraphs = [
        "No terminal: a run that can't prompt (no terminal) stops each "
        "document that needs a review before review, ready for "
        "`filez4eva review`, says so on stderr and exits 0. A document "
        "whose given data is complete needs no review, so it is still "
        "stowed.",
        "Cabinet: each document's cabinet is chosen before it is "
        "classified, and saved in its X.yml sidecar: the cabinet "
        "already saved for it; otherwise --cabinet; otherwise the "
        "only cabinet, if just one is configured; otherwise a "
        "Cabinet prompt for that document (empty input skips it). "
        "The model never picks the cabinet. A --cabinet that "
        "differs from the one saved for a document fails that "
        "document.",
        f"Given data: --cabinet, --date, --field NAME=VALUE "
        f"(repeatable){record} apply to every document in the "
        f"run{flags}. The values are saved with each document before "
        "it is classified, and the model is asked only for the "
        "cabinet's other fields. Review shows them marked (given). "
        "With the cabinet and every field given, the record is saved "
        "as reviewed with no model call and no menu. A value that "
        "differs from one already given for a document, or any value "
        "for a document already classified, fails that document "
        "(equal values are fine)."]
    if manual_ok and stage == STOW:
        paragraphs.append(
            "Manual: with --manual, a document whose given data is "
            "complete (the cabinet and every field) is ready to stow even "
            "if it has no transcript or classify result, so no API key is "
            "needed and any file type will do; it is stowed with the "
            "given record. Nothing is prompted for: a document without "
            "complete given data still needs a review, and to type its "
            "fields in, run filez4eva review --manual ID. A reviewed "
            "document needs no transcript to be stowed.")
    elif manual_ok:
        paragraphs.append(
            "Manual: with --manual, nothing is transcribed or "
            "classified, so no API key is needed and any file type "
            "will do. The cabinet is chosen as above, then each field "
            "of the cabinet is prompted for, blank or with its given "
            "value, before the review menu; redo changes the cabinet "
            "and prompts again. A classify result the document already "
            "has is ignored and kept. In a run that goes on to review, a "
            "file of a type transcribe can't handle (e.g. .docx) is filed "
            "this way without --manual, after a note on stderr, and has "
            "no transcript.")
    paragraphs.append(
        "Progress: on stderr, a line before each stage starts on a "
        "document, naming it and its original name (e.g. Transcribing "
        "NAME (ORIGINAL NAME)), and Stowed to PATH after stowing. While "
        "the model transcribes or classifies a document, a spinner shows "
        "the seconds elapsed if stderr is a terminal. Stdout has only the "
        "paths from the run's last stage: the stowed paths, unless "
        "--through stops earlier.")
    return paragraphs


class NotDone(Exception):
    """Raised by act when a document was dealt with but the stage didn't
    run on it, e.g. the operator skipped or deleted it at review. The
    document gets no results.<stage>; label (e.g. 'Skipped') is counted in
    the status."""

    def __init__(self, label: str):
        super().__init__(label)
        self.label = label


class StopRun(Exception):
    """Raised by act to end the run early (the operator quit). The current
    document and the rest are left as they are; 'Quit' ends the status."""


class StageCommand(Filez4EvaCommand):
    """Base for the stage commands. A subclass sets `name`, `stage` (its
    key under `results`), `done` (the status label, e.g. 'Transcribed') and
    `doing`, and implements `act`. A run of any stage command takes each
    document at its stage through it and every later one, through stow (or
    --through STAGE), and never runs an earlier stage: see run."""

    # Key under `results` in X.yml
    stage: str = None

    # Status label for documents the stage acted on
    done: str = None

    # Other status labels act may count a document under instead of done
    # (by setting outcome), in the order they appear in the status
    outcomes: tuple = ()

    # Set by act to count the document under one of outcomes; reset
    # before each act
    outcome = None

    # What the stage is doing, for the progress line on stderr before it
    # starts on a document (e.g. 'Transcribing')
    doing: str = None

    # True if act shows its own stage line (review's heading), so the run
    # doesn't announce it
    heading: bool = False

    # The last stage line sent, so the same line isn't sent twice in a row
    announced: str = None

    # --through STAGE: the last stage of the run (None for stow)
    through: str = None

    # True for the commands that take --manual (review and stow)
    manual_ok: bool = False

    # --manual: no transcribe or classify; the record is typed in at
    # blank (or given) prompts
    manual: bool = False

    # The documents of this run filed as under --manual (see manual_for):
    # the ones transcribe can't handle (an unsupported file type) in a run
    # that goes on to review, and the ones whose review is re-opened with
    # no classify result to propose from (reviewed by hand, or from
    # complete given data). Set by run() and shared with the run's other
    # stage commands.
    by_hand: frozenset = frozenset()

    # The named documents in the intake that haven't reached this stage,
    # with the error each one fails with (see select and needs)
    waiting: dict = None

    # The documents named on the command line (each an ID, a name in the
    # intake, or a path; see Documents.find), in the intake or stowed, to
    # work on in the order given. None or empty (and no --stowed) for every
    # document in the intake.
    documents: list = None

    # --stowed PATH: where stowed documents (or their transcripts) were
    # stowed, to redo them, after the documents named by ID
    stowed: list = None

    # The stowed documents named (by ID or --stowed), by their path in the
    # intake, set by select (see filez4eva.unstow_command.Stowed)
    stowed_named: dict = None

    # The stowed documents taken out to the intake for this run, by their
    # path there (see filez4eva.restow.Restow), until they are stowed
    # again or put back. Set by run() and shared with the run's other
    # stage commands: review records no learned values for them (see
    # remember) and won't delete them.
    restowing: dict = None

    # The named documents that already have this stage or a later one, set
    # by select: the run does this stage again, and every later one (see
    # outstanding)
    redone: frozenset = frozenset()

    # False when the run is ingest's (see IngestCommand): stdin holds the
    # source metadata, not a given-data record
    use_stdin: bool = True

    # Status labels and counts that come before the stages' (ingest's)
    leading: dict = None

    # Files that failed before the run (to ingest), and how many there were
    # in all (None: the documents selected)
    prior_failed: int = 0
    prior_total: int = None

    # The stage commands of the run, from transcribe to its last stage
    # (self for this command's own stage), set by prepare
    pipeline: list = None

    # Cabinet given with --cabinet (or `cabinet` on stdin) for every
    # document in the run (stages after transcribe only)
    cabinet: str = None

    # Given data for every document in the run (stages after transcribe
    # only): the date, as YYYYMMDD, from --date
    date: str = None

    # NAME=VALUE strings from repeated --field flags
    field: list = None

    # The field values given for every document in the run, by name (date
    # included), checked and normalized; set by read_given
    given_data: dict = None

    # Names in given_data from flags, which the document's cabinet must
    # have; names only on stdin that its cabinet lacks are ignored
    flagged: tuple = ()

    # The cabinets, by name, loaded by handle_vals when the run reaches
    # classify
    cabinets: dict = None

    @classmethod
    def selection_help(cls) -> str:
        """The part of `filez4eva COMMAND --help` on which documents a run
        works on, which stages it runs and in what order, shared by the
        stage commands"""
        later = STAGES[STAGES.index(cls.stage):]
        earlier = STAGES[1:STAGES.index(cls.stage)]
        if cls.stage == STOW:
            ready = ("every document in the intake that is ready to stow: "
                     "reviewed, or with complete given data")
        elif earlier:
            ready = (f"every document in the intake at {cls.stage} (it has "
                     f"had {' and '.join(earlier)}, or doesn't need "
                     f"{'it' if len(earlier) == 1 else 'them'}) that hasn't "
                     f"had {cls.stage} yet")
        else:
            ready = f"every document in the intake that hasn't had " \
                f"{cls.stage} yet"
        if cls.stage == REVIEW:
            ready += (", and every document still in the intake that was "
                      "reviewed already (e.g. one that failed to stow), "
                      "whose review is re-opened as with its ID")
        paragraphs = [
            f"Everything forward: {cls.name} runs its stage and every "
            f"later one ({', '.join(later)}), so each document ends up "
            "stowed. --through STAGE stops each document after STAGE "
            f"(e.g. --through {cls.stage} for just this stage); a STAGE "
            "before this one is an error."
            + (f" Never backwards: {cls.name} never runs an earlier stage "
               f"({', '.join(earlier)}). A file of a type transcribe can't "
               "handle needs neither transcribe nor classify in a run that "
               "goes on to review, and complete given data stands in for "
               "classify and review." if earlier else ""),
            "Which documents: given IDs, just those documents in the "
            "intake or stowed, in the order given, each carried on from "
            "this stage: "
            "a document that already had it (or a later one) has it done "
            "again, and every later stage too"
            + (", while one that hasn't reached it yet fails, untouched, "
               "naming the stage it needs next and the command to run "
               "(e.g. Not classified yet: run filez4eva classify ID), and "
               "the run carries on with the others" if earlier else "")
            + ". An ID is the stamp at the start "
            "of a document's name in the intake (e.g. 20261025-140307-042 "
            "for 20261025-140307-042.pdf); its name there, its "
            "transcript's or its sidecar's, or a path to any of those, "
            f"will do too. With no IDs, {ready}"
            + (" (documents already past it are left alone)"
               if not earlier else
               " (documents at an earlier stage are left alone)"
               if cls.stage in (REVIEW, STOW) else
               " (documents at an earlier stage, or already past it, are "
               "left alone)")
            + ", taken from where it is; a file there without an X.yml "
            "sidecar is left alone with a note (stowed documents are only "
            "ever redone when named). New files go through `filez4eva "
            "ingest PATH`, which takes them through every stage.",
            "Stowed documents: name them by ID, or with --stowed PATH "
            "(where the document or its transcript was stowed; one or "
            "more, so a shell glob works), mixed with documents in the "
            "intake if you like; a document named twice counts once. Each "
            "one is taken back out of storage as `filez4eva unstow` does, "
            "redone from this stage, and stowed again where its new record "
            "says (the same place is fine), with the learned values "
            "counting the new record instead of the old one. If it isn't "
            "stowed again (quit, skip, Ctrl-C, or a failure at any stage, "
            "stow included), it goes back where it was, as it was: its "
            "files, its archived sidecar and the learned values. A run "
            "that can't stow it again (--through a stage before stow, or "
            "no terminal when it needs a review) fails it before it is "
            "touched; `filez4eva unstow ID` takes a document out of storage "
            "instead."]
        paragraphs.extend(forward_help(cls.manual_ok, stage=cls.stage))
        paragraphs.append(
            "Order: every document that needs it is transcribed first, "
            "in one batch (only in a run that starts at transcribe). Then "
            "the documents are taken one at a time "
            "through the remaining stages, each one finishing before the "
            "next one starts. With no IDs, the most advanced documents "
            "come first (the latest stage they've had, then name order).")
        return '\n\n'.join(fill(text, HELP_WIDTH) for text in paragraphs)

    @classmethod
    def add_args(cls, parser: WizParser):
        super().add_args(parser)
        parser.description = (parser.description or '') + '\n\n' + \
            cls.selection_help()
        add_forward_args(parser, cls.stage, cls.manual_ok)
        parser.add_argument(
            'documents', nargs='*', metavar='ID',
            help="a document in the intake or stowed: its ID, its name in "
            "the intake, its transcript's or sidecar's, or a path to any of "
            "those in the intake or its archive (taken in the order given). "
            "Default: every document in the intake "
            + ("ready to stow" if cls.stage == STOW
               else "not reviewed yet or still in the intake after review"
               if cls.stage == REVIEW
               else f"at {cls.stage} that hasn't had it yet"))
        parser.add_argument(
            '--stowed', action='extend', nargs='+', metavar='PATH',
            help="a stowed document to redo, by where it, or its "
            "transcript, was stowed (one or more; repeatable)")

    @property
    def last(self) -> str:
        """The last stage of the run: --through, or stow"""
        return self.through or STOW

    def reaches(self, stage: str) -> bool:
        """True if the run goes as far as the stage"""
        return STAGES.index(self.last) >= STAGES.index(stage)

    def handle_vals(self):
        super().handle_vals()
        check_through(self.stage, self.last, self.manual)
        # Check the intake setting before any file is touched
        intake_path(self.app.config)
        if self.reaches(CLASSIFY):
            # Imported here: filez4eva.stow imports the transcribe command,
            # which imports this module
            from filez4eva.stow import load_cabinets
            # Check the cabinets before any file is touched (read_given
            # checks the --cabinet name, also before)
            self.cabinets = load_cabinets(self.app.config)

    def prepare(self):
        """Build the run's stage commands (see pipeline), from transcribe to
        the last stage, check their configuration and read the given data,
        before any file is touched. Under --manual, there is no transcribe
        or classify (so no AI configuration to check). Done once."""
        if self.pipeline is not None:
            return
        classes = stage_classes()
        pipeline = []
        for stage in STAGES[1:STAGES.index(self.last) + 1]:
            if self.manual and stage in (BATCH_STAGE, CLASSIFY):
                continue
            if stage == self.stage:
                pipeline.append(self)
                continue
            command = classes[stage](self.app)
            command.manual = self.manual
            command.handle_vals()
            pipeline.append(command)
        self.pipeline = pipeline
        if self.reaches(CLASSIFY):
            self.read_given()

    def read_given(self):
        """Read the given data for the run, before any file is touched:
        the cabinet (--cabinet, else `cabinet` on stdin) and the field
        values (--date and --field, else `data` on stdin; flags win), into
        self.cabinet, self.given_data and self.flagged. Stdin isn't read
        for ingest's run (see use_stdin). Raises Filez4EvaError on an
        unknown cabinet, a malformed flag, an invalid date, a value with
        nothing left once normalized, or, when the run's cabinet is known
        (given, or the only one), a --field name it doesn't have."""
        # Imported here: filez4eva.stow imports the transcribe command,
        # which imports this module
        from filez4eva.stow import DATE_RULE, Stower, stdin_null, valid_date
        record = self.stdin_mapping() if self.use_stdin else {}
        cabinet = record.get('cabinet')
        if not self.provided('cabinet') and not stdin_null(cabinet):
            if not isinstance(cabinet, str):
                raise Filez4EvaError(
                    "Cabinet from stdin must be a single value")
            self.cabinet = cabinet.strip()
        if self.provided('cabinet') and self.cabinet not in self.cabinets:
            raise Filez4EvaError(
                f"Unknown cabinet {self.cabinet}; known: "
                + ', '.join(sorted(self.cabinets)))
        values = {}
        data = record.get('data')
        if not stdin_null(data):
            if not isinstance(data, dict):
                raise Filez4EvaError("Data from stdin must be a mapping")
            for name, value in data.items():
                if stdin_null(value) or not isinstance(name, str) \
                        or not FIELD_NAME.fullmatch(name):
                    continue
                if not isinstance(value, str):
                    raise Filez4EvaError(
                        f"Field {name} from stdin must be a single value")
                if name == DATE_FIELD:
                    values[name] = Stower.normalize_stdin_date(value.strip())
                else:
                    values[name] = check_value(Field(name), value,
                                               'from stdin')
        flagged = []
        if self.provided('date'):
            if not valid_date(self.date):
                raise Filez4EvaError(f"{DATE_RULE}: {self.date!r}")
            values[DATE_FIELD] = self.date
            flagged.append(DATE_FIELD)
        for flag in self.field or []:
            name, equals, value = flag.partition('=')
            name = name.strip()
            if not equals or not FIELD_NAME.fullmatch(name):
                raise Filez4EvaError(f"--field must be NAME=VALUE: {flag!r}")
            if name == DATE_FIELD:
                raise Filez4EvaError("Use --date for the date")
            values[name] = check_value(Field(name), value, 'from --field')
            flagged.append(name)
        self.given_data = values
        self.flagged = tuple(flagged)
        known = self.cabinet if self.provided('cabinet') else (
            next(iter(self.cabinets)) if len(self.cabinets) == 1 else None)
        if known is not None:
            self.given_for(self.cabinets[known])

    def given_for(self, cabinet) -> dict:
        """The run's given field values that are fields of the cabinet, by
        name. Raises Filez4EvaError if a flag names a field the cabinet
        doesn't have (names only on stdin are ignored)."""
        values = {}
        for name, value in (self.given_data or {}).items():
            if cabinet.field(name) is not None:
                values[name] = value
            elif name in self.flagged:
                raise Filez4EvaError(
                    f"Unknown field {name} for cabinet {cabinet.name}; "
                    "known: " + ', '.join(f.name for f in cabinet.fields
                                          if not f.is_date))
        return values

    def manual_for(self, path: Path) -> bool:
        """True if the document is filed without transcribe or classify:
        the run is --manual, or the document is in by_hand (transcribe
        can't handle it, or its review is re-opened with no classify
        result)"""
        return self.manual or path in self.by_hand

    def complete_given(self, results: dict) -> bool:
        """given_complete, but False where it would raise (a --field the
        document's cabinet lacks fails the document in its turn)"""
        try:
            return self.given_complete(results)
        except Filez4EvaError:
            return False

    def needs(self, document: Path, results: dict, file: Path = None):
        """The first stage before this command's own that the document
        still needs, or None if it is at this command's stage: every stage
        before it is done, or isn't needed. Transcribe isn't needed under
        --manual, for a document with a review (when the run starts at
        review or later: classify needs a transcript), or for a file
        transcribe can't handle in a run that goes on to review (#106).
        Classify isn't needed for a document with a review, under
        --manual, for such a file, or when the document's given data is
        complete (see given_complete). Review isn't needed when the given
        data is complete. A document at the stage that is to be filed by
        hand (see by_hand) is added there, with a note on stderr for a file
        transcribe can't handle. file is where the document's file is (its
        stowed location, for a stowed one); by default, document."""
        # Imported here: the transcribe command imports this module
        from filez4eva.command.transcribe_command import (
            cannot_transcribe, unsupported)
        position = STAGES.index(self.stage)
        reviewed = results.get(REVIEW) is not None
        file = file or document
        unsupported_file = False
        if position > STAGES.index(BATCH_STAGE) \
                and results.get(BATCH_STAGE) is None and not reviewed \
                and not self.manual and self.reaches(REVIEW):
            unsupported_file = cannot_transcribe(file)
        by_hand = self.manual or unsupported_file
        if position > STAGES.index(BATCH_STAGE) \
                and results.get(BATCH_STAGE) is None and not by_hand \
                and not (reviewed and position >= STAGES.index(REVIEW)):
            return BATCH_STAGE
        if position > STAGES.index(CLASSIFY) \
                and not reached(results, CLASSIFY) and not by_hand \
                and not self.complete_given(results):
            return CLASSIFY
        if position > STAGES.index(REVIEW) and not reviewed \
                and not self.complete_given(results):
            return REVIEW
        if unsupported_file:
            self.app.ui.send(
                f"Can't transcribe {document.name} (unsupported file type "
                f"{unsupported(file).suffix}); classification skipped",
                Emphasis.INFO)
            self.by_hand.add(document)
        elif self.stage == REVIEW and reviewed and not self.manual \
                and results.get(CLASSIFY) is None:
            # Nothing classified to propose: the review is re-opened as
            # under --manual
            self.by_hand.add(document)
        return None

    def given_error(self, document: Path, results: dict):
        """The error the run's given data gives for a document (see
        check_given and given_complete), or None: a named document that
        isn't at this stage fails with it rather than with not_yet, as the
        given data is what kept it from counting as reviewed"""
        try:
            self.check_given(document, results)
            self.given_complete(results)
        except Filez4EvaError as error:
            return error
        return None

    def not_yet(self, stage: str, document: Path) -> Filez4EvaError:
        """The error for a document that hasn't reached this command's
        stage: the stage it needs next and the command that runs it"""
        done = stage_classes()[stage].done.lower()
        return Filez4EvaError(
            f"Not {done} yet: run filez4eva {stage} "
            f"{document_id(document.name)}")

    def check_given(self, path: Path, results: dict):
        """Raise Filez4EvaError if the run's given data conflicts with the
        document: a cabinet (--cabinet or stdin) that differs from the one
        saved for it, a value that differs from one already given for it,
        or a value for a document already classified that differs from
        (or is missing in) its record. Equal values are fine."""
        saved = saved_cabinet(results)
        if self.provided('cabinet') and saved is not None \
                and saved != self.cabinet:
            raise Filez4EvaError(
                f"Cabinet {self.cabinet} given, but {path.name} already has "
                f"cabinet {saved}")
        if not self.given_data:
            return
        values = self.given_data
        if saved in self.cabinets:
            values = self.given_for(self.cabinets[saved])
        before = given_values(results)
        # Under --manual (or for a document transcribe can't handle),
        # results.classify is ignored (and kept)
        records = ('review',) if self.manual_for(path) \
            else ('review', CLASSIFY)
        done = next((stage for stage in records
                     if isinstance(results.get(stage), dict)), None)
        record = results[done].get('data') if done else None
        record = record if isinstance(record, dict) else {}
        for name, value in values.items():
            label = Field(name).label
            if name in before:
                if before[name] != value:
                    raise Filez4EvaError(
                        f"{label} {value} given, but {path.name} already "
                        f"has {name} {before[name]}")
            elif done is not None:
                had = record.get(name)
                if had is None or str(had) != value:
                    state = 'reviewed' if done == 'review' else 'classified'
                    had = '' if had is None else f" with {name} {had}"
                    raise Filez4EvaError(
                        f"{label} {value} given, but {path.name} is already "
                        f"{state}{had}")

    def ask_cabinet(self, path: Path, results: dict) -> str:
        """Prompt for a document's cabinet, with tab completion of the
        names, until a configured one is entered. Empty input skips the
        document (NotDone)."""
        # The cabinet is chosen as part of classifying the document
        self.announce(CLASSIFY_DOING, path, results)
        name = self.prompt_cabinet()
        if name is None:
            self.app.ui.send('Skipped', Emphasis.INFO)
            raise NotDone('Skipped')
        return name

    def prompt_cabinet(self, default: str = None):
        """Prompt `Cabinet: ` with tab completion of the names (pre-filled
        with default, if given) until a configured one is entered, and
        return it. Empty input returns None."""
        names = sorted(self.cabinets)
        # Only pass a default when there is one
        extra = (default,) if default else ()
        while True:
            name = (self.app.ui.get_text('Cabinet: ', names, *extra)
                    or '').strip()
            if not name:
                return None
            if name in self.cabinets:
                return name
            self.app.ui.send('Cabinet must be one of: ' + ', '.join(names),
                             Emphasis.PRINCIPAL)

    def known_cabinet(self, results: dict):
        """The document's cabinet if it is known without asking: the one
        saved for it, else the run's (--cabinet or stdin), else the only
        one; None otherwise"""
        saved = saved_cabinet(results)
        if saved is not None:
            return saved
        if self.provided('cabinet'):
            return self.cabinet
        if len(self.cabinets) == 1:
            return next(iter(self.cabinets))
        return None

    def complete(self, name, values: dict) -> bool:
        """True if name is a configured cabinet and values has every one of
        its fields"""
        cabinet = self.cabinets.get(name)
        return cabinet is not None and \
            all(field.name in values for field in cabinet.fields)

    def given_complete(self, results: dict) -> bool:
        """True if the document's cabinet is known without asking (see
        known_cabinet) and every one of its fields is given, by this run or
        before"""
        name = self.known_cabinet(results)
        if name not in self.cabinets:
            return False
        values = dict(given_values(results),
                      **self.given_for(self.cabinets[name]))
        return self.complete(name, values)

    def give(self, path: Path, results: dict) -> bool:
        """Before a document is classified, save what is given for it as
        results.given: its cabinet (the one already saved for it, otherwise
        --cabinet or stdin, otherwise the only cabinet, otherwise a prompt,
        where empty input skips the document, writing nothing) and the
        run's given values for that cabinet's fields, merged with any given
        before. With the cabinet and every field given, also save the
        record as results.review (with `input: true`), in the same write,
        then record the values of the cabinet's learned fields (if the
        document had no review yet), and return True. Raises Filez4EvaError
        if a --field names a field the cabinet doesn't have, writing
        nothing: a cabinet chosen at the prompt isn't saved then, so the
        next run asks again (a mistyped choice is not kept)."""
        name = saved_cabinet(results)
        if name is None:
            if self.provided('cabinet'):
                name = self.cabinet
            elif len(self.cabinets) == 1:
                name = next(iter(self.cabinets))
            else:
                name = self.ask_cabinet(path, results)
        cabinet = self.cabinets.get(name)
        if cabinet is None:
            if self.given_data:
                raise Filez4EvaError(
                    f"Unknown cabinet {name} for {path.name}; known: "
                    + ', '.join(sorted(self.cabinets)))
            # Left for classify to report
            return False
        before = given_values(results)
        merged = dict(before, **self.given_for(cabinet))
        data = {field.name: merged[field.name] for field in cabinet.fields
                if field.name in merged}
        sidecar = load_sidecar(path)
        now = ingest_command.now().isoformat(timespec='seconds')
        changed = False
        if not isinstance(results.get(GIVEN), dict) or data != before:
            record = {'at': now, 'cabinet': name}
            if data:
                record['data'] = data
            sidecar['results'][GIVEN] = record
            changed = True
        full = self.complete(name, data)
        # Learned values count once per document: only when this write
        # creates the review
        new_review = full and sidecar['results'].get('review') is None
        if full:
            sidecar['results']['review'] = {
                'at': now, 'input': True, 'cabinet': name, 'data': data}
            changed = True
        if changed:
            write_sidecar(path, sidecar)
        if new_review:
            self.remember(path, cabinet, data)
        return full

    def remember(self, path: Path, cabinet, data: dict):
        """Record the values of the cabinet's learned fields in a record
        just saved as results.review (see remember_values), unless the
        document is a stowed one being redone: its values are recorded,
        in place of its old record's, once it is stowed again (see
        filez4eva.restow.relearn), so nothing is left to undo if it isn't"""
        if path in (self.restowing or {}):
            return
        # Imported here: filez4eva.stow imports the transcribe command,
        # which imports this module
        from filez4eva.stow import remember_values
        remember_values(self.app, cabinet, data)

    def announce(self, doing: str, path: Path, results: dict = None):
        """Send the stage line for a document on stderr (see stage_line),
        unless it is the line sent last"""
        line = stage_line(doing, path, results)
        if line != self.announced:
            self.app.ui.send(line, Emphasis.INFO)
        self.announced = line

    def act(self, path: Path) -> str:  # pragma: no cover
        """Run the stage on an ingested document that hasn't had it yet,
        record results.<stage>, and return the line to print on stdout.
        May set self.outcome to one of outcomes to count the document
        under that label instead of done, raise NotDone to leave the
        document without the stage, or StopRun to end the run."""
        raise NotImplementedError

    def perform(self, command, path: Path) -> str:
        """Run command's act on a document and count it in the status,
        under the outcome act set, or command.done. Return act's line."""
        command.outcome = None
        line = command.act(path)
        label = command.outcome or command.done
        self.counts[label] = self.counts.get(label, 0) + 1
        return line

    def select(self, intake: Path) -> tuple:
        """Return (documents, message): the documents the run works on,
        listed before anything moves, and what to say if there are none.
        With documents named (by ID or --stowed), those documents in the
        order given, each once, as paths in the intake (see named): the
        ones that already had this stage or a later one, stowed ones
        included, are to have it again (redone), and each one in the
        intake that hasn't reached this stage (see needs) is kept in
        waiting, to fail without being touched. Otherwise the documents
        in the intake at this stage (see needs) that haven't had it yet
        (for stow, all those reviewed), and for review also the ones
        reviewed already (e.g. after a failed stow), whose review is
        re-opened (redone); in name order, with a note on stderr for each
        file there that isn't ingested (it is left alone). Documents at
        an earlier stage are left alone: no earlier stage runs. Raises
        Filez4EvaError, before anything moves, if a named document can't
        be found (see Documents.find and StowedDocuments)."""
        position = STAGES.index(self.stage)
        self.stowed_named = {}
        self.waiting = {}
        if self.is_named:
            named = self.named(intake)
            redone = set()
            for document in named:
                stowed = self.stowed_named.get(document)
                if stowed is not None:
                    redone.add(document)
                    # Checked when it was looked up: a mapping with a stow
                    results = stowed.data['results']
                    file = stowed.location
                else:
                    try:
                        results = load_sidecar(document)['results']
                    except Filez4EvaError:
                        # Reported when the run gets to it
                        continue
                    file = document
                    if latest(results) >= position:
                        redone.add(document)
                missing = self.needs(document, results, file)
                if missing is not None:
                    self.waiting[document] = self.given_error(
                        document, results) or self.not_yet(missing, document)
            self.redone = frozenset(redone)
            return named, None
        found, strays = top_level_documents(intake, intake)
        for stray in strays:
            self.app.ui.send(
                f"Not ingested: {stray} (left alone; filez4eva ingest "
                f"{intake} ingests it)", Emphasis.INFO)
        todo, redone, past, behind = [], set(), 0, 0
        for document in found:
            try:
                results = load_sidecar(document)['results']
            except Filez4EvaError:
                # Reported when the run gets to it
                todo.append(document)
                continue
            done = latest(results)
            if done >= position:
                # Review re-opens a review still in the intake (e.g. after
                # a failed stow)
                if self.stage != REVIEW or done > position:
                    past += 1
                    continue
                redone.add(document)
            if self.needs(document, results) is not None:
                behind += 1
                redone.discard(document)
                continue
            todo.append(document)
        self.redone = frozenset(redone)
        if found and not todo:
            counts = []
            if past:
                counts.append(f"{files(past)} already {self.done.lower()}")
            if behind:
                counts.append(f"{files(behind)} at an earlier stage")
            return todo, f"Nothing to {self.name} ({', '.join(counts)})"
        reason = 'no documents ingested in the intake' if strays \
            else 'the intake is empty'
        return todo, f"Nothing to {self.name}: {reason}"

    # The stowed documents of the intake, read on first use (see
    # stowed_lookup)
    _stowed_lookup = None

    @property
    def is_named(self) -> bool:
        """True if documents are named, by ID or with --stowed"""
        return bool(self.documents or self.stowed)

    def stowed_lookup(self, intake: Path):
        """The stowed documents of the intake, to look named ones up in
        (see StowedDocuments), read on first use"""
        # Imported here: the unstow command imports the stow command,
        # which imports this module
        from filez4eva.command.unstow_command import StowedDocuments
        if self._stowed_lookup is None:
            if self.cabinets is None:
                from filez4eva.stow import load_cabinets
                self.cabinets = load_cabinets(self.app.config)
            self._stowed_lookup = StowedDocuments(
                self.app, intake, self.cabinets, verb='redone')
        return self._stowed_lookup

    def recorded(self, intake: Path, path: Path) -> bool:
        """True if a file outside the intake is where a stowed document
        (or its transcript) was stowed. False if that can't be told (no
        archive, or no cabinets configured)."""
        if not (intake / ARCHIVE).is_dir():
            return False
        try:
            return bool(self.stowed_lookup(intake).matching(path.absolute()))
        except Filez4EvaError:
            return False

    def named(self, intake: Path) -> list:
        """The documents that the IDs and then the --stowed paths name, in
        the order given, each once, as paths in the intake (where a stowed
        one goes when it is taken out; those are kept in stowed_named).
        Every argument is looked up before any is used. Raises
        Filez4EvaError if one can't be found, or more than one matches; a
        file outside the intake that is recorded as stowed points to
        --stowed."""
        try:
            documents = Documents(intake).find_all(self.documents or [])
        except NotIngested as error:
            if not error.in_intake and self.recorded(intake, error.path):
                raise Filez4EvaError(
                    f"{error.arg} is not a document ID; to {self.name} the "
                    f"document stowed there: filez4eva {self.name} "
                    f"--stowed {error.path}") from error
            raise
        paths = []

        def add(path: Path, stowed=None):
            # A stowed document has one archived sidecar per name
            if stowed is not None and path in self.stowed_named:
                return
            if path in paths:
                raise Filez4EvaError(
                    f"{path.name} is in the intake and stowed too (its "
                    f"sidecar is {self.stowed_named.get(path, stowed).sidecar}"
                    ")")
            paths.append(path)
            if stowed is not None:
                self.stowed_named[path] = stowed
        for document in documents:
            add(document.path(intake), self.stowed_lookup(intake).named(
                document) if document.stowed else None)
        for given in self.stowed or []:
            found = self.stowed_lookup(intake).find(given)
            add(intake / found.name, found)
        return paths

    def fail(self, entry: list, error: Exception, stage: str = None):
        """Report a document that failed at a stage (by default, this
        command's); the run carries on without it"""
        document, current = entry
        self.failed += 1
        self.failing.add(document)
        moved = f" (now {current})" if current != document else ''
        stowed = (self.stowed_named or {}).get(document)
        if stowed is not None:
            document, moved = stowed.id, f" (stowed at {stowed.location})"
        self.app.ui.send(
            f"Failed to {stage or self.stage} {document}{moved}: {error}",
            Emphasis.ERROR)

    def refuse(self, stowed):
        """Raise Filez4EvaError if the run can't stow a stowed document
        again: it stops before stow (--through), or the document needs a
        review (it is redone from review or before) and there is no
        terminal"""
        instead = f"`filez4eva unstow {stowed.id}` takes it out of " \
            "storage instead"
        if not self.reaches(STOW):
            raise Filez4EvaError(
                f"it is stowed, and --through {self.last} would leave it "
                f"out of storage; {instead}")
        if not self.tty and STAGES.index(self.stage) <= STAGES.index(REVIEW):
            raise Filez4EvaError(
                "it is stowed and needs a review to be stowed again, but "
                f"there is no terminal to review it at; {instead}")

    def take_out(self, work: list, intake: Path) -> list:
        """Take each stowed document named back out to the intake (see
        filez4eva.restow.take_out), into restowing, under the intake lock,
        before any stage starts. One the run can't stow again (see refuse)
        or can't take out fails, with nothing changed for it. Return the
        entries that didn't fail."""
        if not self.stowed_named:
            return work
        # Imported here: it imports the stow command, which imports this
        # module
        from filez4eva.restow import take_out
        kept = []
        with intake_lock(intake):
            for entry in work:
                stowed = self.stowed_named.get(entry[1])
                if stowed is not None:
                    try:
                        self.refuse(stowed)
                        self.restowing[entry[1]] = take_out(
                            stowed, intake, self.cabinets)
                    except Filez4EvaError as error:
                        self.fail(entry, error)
                        continue
                kept.append(entry)
        return kept

    def settle(self, entry: list):
        """When the run is over for a stowed document taken out (see
        take_out): if it was stowed again, have the learned values count
        its new record instead of its old one; otherwise put it back where
        it was, as it was (see filez4eva.restow.put_back). Never raises: a
        failure to put it back is reported, and fails the document."""
        restow = (self.restowing or {}).get(entry[1])
        if restow is None or restow.settled:
            return
        restow.settled = True
        # Imported here: it imports the stow command, which imports this
        # module
        from filez4eva.restow import put_back, relearn, restowed
        if restowed(restow):
            relearn(self.app, restow, self.cabinets)
            return
        try:
            put_back(restow)
        except Filez4EvaError as error:
            self.app.ui.send(
                f"Could not put {restow.id} back where it was stowed: "
                f"{error}", Emphasis.ERROR)
            if entry[0] not in self.failing:
                self.failed += 1
                self.failing.add(entry[0])
            return
        self.app.ui.send(
            f"Left {restow.id} stowed at {restow.document.location}",
            Emphasis.INFO)

    def outstanding(self, path: Path, results: dict) -> dict:
        """A document's results as the run sees them: for a document named
        to have this stage again (see redone), without the results of this
        stage and every later one, so the run takes it through them again;
        otherwise as they are. The sidecar keeps the old results until new
        ones are saved, e.g. a review until the new one is confirmed."""
        if path not in self.redone:
            return results
        again = STAGES[STAGES.index(self.stage):]
        return {stage: result for stage, result in results.items()
                if stage not in again}

    def transcribe_all(self, work: list, transcriber, lines: list) -> list:
        """The transcribe batch, in a run that starts at transcribe (in any
        other, nothing is transcribed): transcribe every document that
        still needs it, before any later stage starts. A document with a
        review needs
        no transcript to be stowed. In a run that goes on to review, a
        document of a type transcribe can't handle (UnsupportedFileType)
        doesn't fail: it is noted once on stderr and added to
        by_hand, so the rest of the run files it as under --manual
        (no classify, no transcript). Every other error fails the
        document. Return the entries that didn't fail."""
        # Imported here: the transcribe command imports this module
        from filez4eva.command.transcribe_command import UnsupportedFileType
        # Only a run that starts at transcribe transcribes: no earlier
        # stage ever runs
        if transcriber is None or self.stage != BATCH_STAGE:
            return work
        # Files transcribe can't handle are filed by hand at review
        fallback = self.reaches(REVIEW)
        kept = []
        for entry in work:
            current = entry[1]
            try:
                results = self.outstanding(
                    current, load_sidecar(current)['results'])
                if results.get(BATCH_STAGE) is None \
                        and results.get(REVIEW) is None:
                    self.announce(transcriber.doing, current)
                    line = self.perform(transcriber, current)
                    if self.last == BATCH_STAGE:
                        lines.append(line)
            except UnsupportedFileType as error:
                if not fallback:
                    self.fail(entry, error, BATCH_STAGE)
                    continue
                self.app.ui.send(
                    f"Can't transcribe {current.name} (unsupported file type "
                    f"{error.suffix}); classification skipped", Emphasis.INFO)
                self.by_hand.add(current)
            except (Filez4EvaError, OSError) as error:
                self.fail(entry, error, BATCH_STAGE)
                continue
            kept.append(entry)
        return kept

    def order(self, work: list) -> list:
        """The order of the per-file cycle: as given for documents named
        on the command line, and otherwise the most advanced first (by the
        latest stage they've had), in name order within each group"""
        if self.is_named:
            return work
        return sorted(work, key=lambda entry: (-progress(entry[1]),
                                               entry[1].name))

    def cycle(self, work: list, chain: list, lines: list):
        """The per-file cycle: take each document through the stages of
        chain (the run's commands after transcribe) it still lacks, before
        the next document starts. Given data that conflicts with the
        document fails it (check_given), and what is given is saved before
        it is classified (give). With complete given data, the record
        stands in for classify and review, and for review alone on a
        document already classified with the same values. A document
        named to have this stage again (see outstanding) goes through it
        and every later stage, with no give if it has a cabinet saved, so
        it always reaches the review menu; with none saved (e.g. transcribe
        ID on a document never classified), it is given one first, as
        without an ID. A stage before this command's never runs (select
        takes only documents at this stage): a document that would need one
        fails, untouched, unless complete given data stands in for it. When
        the run can't prompt (no terminal), a document stops before review,
        ready for `filez4eva review`. A failure names the stage it happened
        at (given data that conflicts counts at the first stage left). Each
        line of the run's last stage is kept for stdout. StopRun from act
        ends the run."""
        position = STAGES.index(self.stage)
        for entry in work:
            document, current = entry
            self.announced = None
            # The stage a failure is reported at
            stage = self.stage
            try:
                saved = load_sidecar(current)['results']
                # A document done again keeps the cabinet saved for it; one
                # with none saved yet (never classified or reviewed) is
                # given one as any other document is
                redo = current in self.redone \
                    and saved_cabinet(saved) is not None
                results = self.outstanding(current, saved)
                # A document transcribe can't handle is filed as under
                # --manual: no classify
                manual = self.manual_for(current)
                todo = [command for command in chain
                        if not reached(results, command.stage)
                        and not (manual and command.stage == CLASSIFY)]
                stages = [command.stage for command in todo]
                # Forward only: a stage before this command's never runs
                # (select takes only documents at this stage), except
                # classify and review when complete given data stands in
                # for them
                early = [name for name in stages
                         if STAGES.index(name) < position]
                if early and (redo or not set(early) <= set(GIVEN_STAGES)
                              or not self.given_complete(results)):
                    raise self.not_yet(early[0], current)
                if stages:
                    stage = stages[0]
                self.check_given(current, saved)
                # A classified document still needing review gets the
                # record too when its given data is complete (check_given
                # passed, so it equals the classified values)
                # Under --manual, nothing is classified: what is given is
                # saved before review
                # A document done again with a saved cabinet keeps it and
                # its given values as they are, and is never recorded
                # without the menu
                gives = not redo and (
                    CLASSIFY in stages or (REVIEW in stages and (
                        manual or self.given_complete(results))))
                if gives and self.give(current, results):
                    self.counts[GIVEN_DONE] += 1
                    todo = [command for command in todo
                            if command.stage not in GIVEN_STAGES]
                    if self.last in GIVEN_STAGES:
                        lines.append(str(current))
                for command in todo:
                    stage = command.stage
                    if command.stage == REVIEW and not self.tty:
                        self.stopped += 1
                        break
                    if not command.heading:
                        self.announce(command.doing, current)
                    line = self.perform(command, current)
                    if command.stage == self.last:
                        lines.append(line)
            except NotDone as outcome:
                self.counts[outcome.label] = \
                    self.counts.get(outcome.label, 0) + 1
            except (Filez4EvaError, OSError) as error:
                self.fail(entry, error, stage)
            finally:
                # A stowed document taken out is stowed again or put back
                # before the next document starts (also on quit or
                # Ctrl-C)
                self.settle(entry)

    def run(self) -> str:
        """Run the stage, and every later one up to the last (see
        prepare), on the selected documents (see select): fail the named
        ones that haven't reached this stage (see waiting), untouched,
        transcribe every document that needs it (a run of transcribe),
        then take each document in turn through
        the remaining stages (see cycle). If there is nothing to do, say so
        in the status. Set the status and return the lines of the last
        stage. If any document fails, it is reported and the run carries
        on; at the end the lines are printed and Filez4EvaError is raised.
        act may leave a document without its stage (NotDone, counted under
        its label) or end the run early (StopRun). Documents stopped before
        review for want of a terminal are noted on stderr."""
        self.prepare()
        # Documents filed by hand (see by_hand), shared with the run's
        # other commands (review files them as under --manual)
        self.by_hand = set()
        # Stowed documents taken out to be redone, shared too (review
        # records no learned values for them)
        self.restowing = {}
        for command in self.pipeline:
            command.by_hand = self.by_hand
            command.restowing = self.restowing
        intake = intake_dir(self.app.config)
        todo, empty = self.select(intake)
        if not todo:
            self.status = empty
            return ''
        transcriber = next((command for command in self.pipeline
                            if command.stage == BATCH_STAGE), None)
        chain = [command for command in self.pipeline
                 if command.stage != BATCH_STAGE]
        self.counts = dict(self.leading or {})
        for command in self.pipeline:
            # Documents recorded from complete given data come before the
            # stages that record stands in for
            if command.stage in GIVEN_STAGES \
                    and GIVEN_DONE not in self.counts:
                self.counts[GIVEN_DONE] = 0
            self.counts[command.done] = 0
            for label in command.outcomes:
                self.counts[label] = 0
        self.failed = 0
        # The documents that failed
        self.failing = set()
        # Documents stopped before review: no terminal to prompt at
        self.stopped = 0
        self.tty = terminal() if self.reaches(REVIEW) else True
        lines = []
        # [document as selected, its current path]
        work = [[document, document] for document in todo]
        everything = list(work)
        quitted = False
        # Named documents that haven't reached this stage fail untouched
        for entry in list(work):
            if entry[0] in self.waiting:
                self.fail(entry, self.waiting[entry[0]])
                work.remove(entry)
        try:
            work = self.take_out(work, intake)
            kept = self.transcribe_all(work, transcriber, lines)
            for entry in work:
                if entry not in kept:
                    self.settle(entry)
            if chain:
                try:
                    self.cycle(self.order(kept), chain, lines)
                except StopRun:
                    quitted = True
        finally:
            # Every stowed document taken out and not stowed again goes
            # back where it was, whatever ended the run
            for entry in everything:
                self.settle(entry)
        if self.stopped:
            self.app.ui.send(
                f"Stopped before review: {files(self.stopped)} (no "
                "terminal); run filez4eva review", Emphasis.INFO)
        failed = self.failed + self.prior_failed
        if failed:
            if lines:
                print('\n'.join(lines))
            total = len(todo) if self.prior_total is None \
                else self.prior_total
            # Each failure names its stage: the run's may have several
            raise Filez4EvaError(f"{failed} of {files(total)} failed")
        labels = [status_label(label, count)
                  for label, count in self.counts.items() if count]
        if quitted:
            labels.append('Quit')
        self.status = ' | '.join(labels) or (
            '' if self.stopped else f"No files to {self.name}")
        return '\n'.join(lines)
