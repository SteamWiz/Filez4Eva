from pathlib import Path

from wizlib.ui.shell_ui import Emphasis

from filez4eva.command import Filez4EvaCommand
from filez4eva.command import ingest_command
from filez4eva.command.ingest_command import archived_sidecar, sidecar_path
from filez4eva.command.transcribe_command import is_raw
from filez4eva.error import Filez4EvaError
from filez4eva.forward import manual_input, through_input
from filez4eva.stage import (
    StageCommand, documents_input, load_sidecar, record_result)
from filez4eva.stow import Stower


def confirmed(results: dict, cabinets: dict) -> dict:
    """Return results.review from a document's results, checked: a mapping
    with the name of a configured cabinet and data. Raises Filez4EvaError
    if it can't be used."""
    review = results.get('review')
    if not isinstance(review, dict):
        raise Filez4EvaError("results.review must be a mapping")
    cabinet = review.get('cabinet')
    if not isinstance(cabinet, str) or not cabinet.strip():
        raise Filez4EvaError("results.review has no cabinet")
    cabinet = cabinet.strip()
    if cabinet not in cabinets:
        raise Filez4EvaError(
            f"Unknown cabinet {cabinet} in results.review; known: "
            + ', '.join(sorted(cabinets)))
    data = review.get('data')
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise Filez4EvaError("results.review data must be a mapping")
    return dict(review, cabinet=cabinet, data=data)


def text(value):
    """A recorded value as text, or None if there is none"""
    return None if value is None else str(value)


class StowCommand(StageCommand):
    """
        Move each reviewed document, with its transcript (a text document
        has none: it is its own transcript), into its cabinet, named by the
        cabinet's pattern, then record results.stow and move its X.yml
        sidecar to <intake>/archive/. Stow never transcribes, classifies
        or reviews: with no IDs, it takes every document in the intake
        that is ready to stow (reviewed, or with complete given data) and
        leaves the rest alone; a document named by ID that isn't ready
        fails with the command to run (e.g. filez4eva review ID). Review
        stows each document as soon as it's confirmed. Learned values are
        recorded when a record is reviewed, not when it is stowed. Prints
        each destination.

        Given data (--cabinet, --date, --field, or a YAML record on stdin
        with `cabinet` and the fields under `data`) applies to every
        document in the run. With the cabinet and every field given, each
        document is stowed with that record, with no model call and no
        prompt, e.g. `dest=$(filez4eva stow -d 20240213 -f title=receipt
        ID)` for a transcribed document, `filez4eva transcribe -d 20240213
        -f title=receipt ID` for one just ingested, or for a new file
        `filez4eva ingest -d 20240213 -f title=receipt file.pdf`. Without
        every field, a document that isn't reviewed yet isn't ready to
        stow: review it (see Given data below).

        With --manual, a document needs no transcript or classify result
        to be ready to stow with complete given data, e.g. `filez4eva stow
        --manual -c accounts -d 20240213 -f title=receipt ID`; to type the
        fields in at prompts, use `filez4eva review --manual ID` (see
        Manual below). A reviewed document needs no transcript to be
        stowed. A document of a type transcribe can't handle (e.g. .docx)
        is treated the same way without --manual.
    """

    # Stow the documents in the intake that are ready to stow (reviewed,
    # or with complete given data), or the ones named by ID, into their
    # cabinets, never running an earlier stage. The file and its transcript
    # move to the cabinet chosen at review, results.stow is recorded, and
    # X.yml moves to <intake>/archive/. In other commands' runs, each
    # document is stowed as soon as it is confirmed.
    #
    # Given data (--cabinet, --date, --field NAME=VALUE, or a record on
    # stdin) applies to every document in the run, as for classify and
    # review; with the cabinet and every field given, the record is saved as
    # results.review (with `input: true`) without the model or the menu (see
    # StageCommand.give), and the document is stowed with it.

    name = 'stow'
    summary = 'move confirmed documents into their cabinets'
    stage = 'stow'
    done = 'Stowed'
    doing = 'Stowing'
    manual_ok = True

    through: str = through_input('stow')
    manual: bool = manual_input('stow')
    documents: list[str] = documents_input('stow')

    def stower(self, path: Path, review: dict, raw: bool = False) -> Stower:
        """A Stower for the document, with the reviewed cabinet, date and
        other fields, so it never prompts. With raw (a text document, its
        own transcript), no transcript moves with it."""
        cabinet = self.cabinets[review['cabinet']]
        date = None
        data = {}
        for field in cabinet.fields:
            value = text(review['data'].get(field.name))
            if field.is_date:
                date = value
            else:
                data[field.name] = value
        return Stower(self.app, use_stdin=False, file=str(path),
                      cabinet=cabinet.name, date=date, data=data,
                      transcript=not raw)

    def act(self, path: Path) -> str:
        """Stow a reviewed document with the cabinet and data from
        results.review: move the file and its transcript to the cabinet
        (never overwriting anything), record results.stow, then move X.yml
        to the archive. A text document (results.transcribe with `raw:
        true`), or one never transcribed, moves without a transcript.
        Return the destination path."""
        results = load_sidecar(path)['results']
        review = confirmed(results, self.cabinets)
        sidecar = sidecar_path(path)
        archived = archived_sidecar(path)
        # Checked before the file moves, so a stowed document's sidecar
        # always has somewhere to go
        if archived.exists():
            raise Filez4EvaError(f"File already exists at {archived}")
        archived.parent.mkdir(exist_ok=True)
        # A text document is its own transcript; a document reviewed
        # without one (e.g. with --manual) has none to move
        untranscribed = is_raw(results) or results.get('transcribe') is None
        targetpath = self.stower(path, review, untranscribed).stow()
        try:
            record_result(path, self.stage, {
                'at': ingest_command.now().isoformat(timespec='seconds'),
                'location': str(targetpath)})
            sidecar.rename(archived)
        except (Filez4EvaError, OSError) as error:
            raise Filez4EvaError(
                f"Stowed to {targetpath}, but could not archive {sidecar}: "
                f"{error}") from error
        self.app.ui.send(f"Stowed to {targetpath}", Emphasis.INFO)
        return str(targetpath)

    @Filez4EvaCommand.wrap
    def execute(self):
        return self.run()
