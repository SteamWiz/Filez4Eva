"""What the commands that run stages forward share: the stage commands
(see filez4eva.stage) and ingest, which takes the new documents on through
the later stages. The stages, the declared inputs of the later stages'
options (--through, --cabinet, --date, --field and --manual) and the
paragraphs of `filez4eva COMMAND --help` about them. Kept apart from
filez4eva.stage, which imports the ingest command, so that the ingest
command can declare the same inputs."""

from wizlib.inputs import Input


# Every stage, in pipeline order. A document's progress is the latest one
# recorded in its results.
STAGES = ('ingest', 'transcribe', 'classify', 'review', 'stow')

# The last stage, where every run ends unless --through says otherwise
STOW = 'stow'

# Line width of the generated paragraphs of `filez4eva COMMAND --help`
HELP_WIDTH = 68


def through_input(stage: str = None) -> Input:
    """--through STAGE for a command whose own stage is stage (None for
    every stage): the last stage of the run (None for stow). Any stage
    parses; one before the command's own is refused before anything moves
    (see filez4eva.stage.check_through)."""
    later = STAGES[STAGES.index(stage):] if stage else STAGES
    return Input(
        choices=list(STAGES),
        help="stop each document after this stage (one of "
        + ', '.join(later) + "). Default: stow")


def cabinet_input() -> Input:
    """--cabinet/-c NAME: given data, the cabinet of every document in the
    run"""
    return Input(
        short='c',
        help="the cabinet of every document in the run that has none saved "
        "yet, instead of a prompt for each one")


def date_input() -> Input:
    """--date/-d DATE: given data, the date of every document in the run,
    as YYYYMMDD"""
    return Input(
        short='d',
        help="given data: the date of every document in the run, as "
        "YYYYMMDD")


def field_input() -> Input:
    """--field/-f NAME=VALUE (repeatable): given data, the value of a field
    for every document in the run"""
    return Input(
        short='f',
        help="given data: the value of a field for every document in the "
        "run (repeatable)")


def manual_input(stage: str = None) -> Input:
    """--manual: file without the AI. Stow's prompts for nothing; the
    others' (review's, and ingest's) type the record in at the field
    prompts."""
    if stage == STOW:
        return Input(
            help="file without the AI: a document with complete given "
            "data is ready to stow with no transcript or classify result "
            "(no API key needed, any file type); nothing is prompted for")
    return Input(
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
