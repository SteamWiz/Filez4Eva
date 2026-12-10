"""Undo a stow: put a stowed document back in the intake, as it was just
before it was stowed (reviewed, with its review saved), so it can be
reviewed again and stowed with the right values."""

from dataclasses import dataclass
import os
from pathlib import Path
import shutil

import yaml
from wizlib.parser import WizParser
from wizlib.ui.shell_ui import Emphasis

from filez4eva.atomic import write_atomically
from filez4eva.command import Filez4EvaCommand
from filez4eva.command.ingest_command import (
    ARCHIVE, SIDECAR_SUFFIX, intake_lock, intake_path, sidecar_path,
    write_sidecar)
from filez4eva.command.stow_command import confirmed
from filez4eva.command.transcribe_command import is_raw, transcript_path
from filez4eva.error import Filez4EvaError
from filez4eva.fields import forget_values, read_store, save_store, \
    values_path
from filez4eva.stow import Stower, learned_values, load_cabinets


def same_path(given: Path, recorded: Path) -> bool:
    """True if a path given on the command line names a recorded one:
    the same path once normalized, or the same existing file (e.g. through
    a symbolic link)"""
    if os.path.normpath(given) == os.path.normpath(recorded):
        return True
    try:
        return os.path.samefile(given, recorded)
    except OSError:
        return False


def move(source: Path, target: Path):
    """Move a file (across filesystems if need be). If the move fails and
    the source is still there, a partial copy at target is removed (nothing
    was there before)."""
    try:
        shutil.move(source, target)
    except OSError:
        if source.is_file() and target.is_file():
            target.unlink()
        raise


@dataclass
class Stowed:
    """A stowed document, from its sidecar in <intake>/archive/"""

    # The archived sidecar
    sidecar: Path
    # The whole sidecar
    data: dict
    # Where the original was stowed (results.stow.location)
    location: Path
    # Where its transcript was stowed; None if none moved with it
    transcript: Path = None
    # Why the transcript's location can't be worked out, if it can't
    problem: Filez4EvaError = None

    @property
    def name(self) -> str:
        """The document's name in the intake"""
        return self.sidecar.name[:-len(SIDECAR_SUFFIX)]

    def matches(self, given: Path) -> bool:
        return same_path(given, self.location) or (
            self.transcript is not None
            and same_path(given, self.transcript))


class UnstowCommand(Filez4EvaCommand):
    """Put a stowed document back in the intake, reviewed, so it can be
    reviewed again (review --again NAME) and stowed again"""

    name = 'unstow'
    summary = 'put a stowed document back in the intake, to file it again'
    description = """
        Undo a stow. PATH is where a document, or its transcript, was
        stowed. Its sidecar in <intake>/archive/ (whose results.stow
        records PATH) must still be there, and the file and its transcript
        must still be where they were stowed. The file and its transcript
        move back to the intake under the document's name there, its X.yml
        sidecar moves back out of the archive without results.stow (the
        rest, including the saved review, is kept), and the values of the
        review's learned fields are taken back out of the cabinet's learned
        values. Prints the document's name in the intake. Folders left
        empty are left alone.

        To re-file a document stowed with the wrong values:
        `filez4eva unstow PATH`, then `filez4eva review --again NAME`
        (update the values), then `filez4eva stow --ingested NAME`.

        All or nothing: if no archived sidecar, or more than one, records
        PATH, if a file isn't where the sidecar says it was stowed, or if
        the document's name (or its sidecar or transcript) is already
        taken in the intake, nothing changes."""

    # Where the original or its transcript was stowed (required, but
    # optional to the parser so that `filez4eva unstow --help` works)
    path: str = None

    @classmethod
    def add_args(cls, parser: WizParser):
        super().add_args(parser)
        parser.add_argument(
            'path', nargs='?', metavar='PATH',
            help="where the document, or its transcript, was stowed")

    def handle_vals(self):
        super().handle_vals()
        if not self.path:
            raise Filez4EvaError(
                "unstow needs a PATH: where a document, or its transcript, "
                "was stowed")
        # Check the configuration before any file is touched
        intake_path(self.app.config)
        self.cabinets = load_cabinets(self.app.config)

    def stowed_transcript(self, results: dict, location: Path):
        """Where stow put the document's transcript, or None if none moved
        with it (a text document, or one never transcribed). Raises
        Filez4EvaError if it can't be worked out (e.g. the cabinet in
        results.review is no longer configured)."""
        review = confirmed(results, self.cabinets)
        if is_raw(results) or results.get('transcribe') is None:
            return None
        cabinet = self.cabinets[review['cabinet']]
        base = os.path.normpath(cabinet.targetdir)
        dest = os.path.normpath(location)
        if os.path.commonpath([base, dest]) != base or dest == base:
            raise Filez4EvaError(
                f"{location} is not in the target {cabinet.targetdir} of "
                f"cabinet {cabinet.name}")
        stower = Stower(self.app, use_stdin=False, cabinet=cabinet.name,
                        cabinets=self.cabinets)
        return stower.target_transcript(os.path.relpath(dest, base),
                                        location)

    def stowed(self, archive: Path) -> list:
        """The stowed documents with a readable sidecar in the archive, in
        name order"""
        found = []
        for sidecar in sorted(archive.glob('*' + SIDECAR_SUFFIX)):
            if sidecar.name == SIDECAR_SUFFIX or sidecar.is_symlink() \
                    or not sidecar.is_file():
                continue
            try:
                data = yaml.safe_load(sidecar.read_text(encoding='utf-8'))
            except (OSError, UnicodeDecodeError, yaml.YAMLError):
                continue
            results = data.get('results') if isinstance(data, dict) \
                else None
            stow = results.get('stow') if isinstance(results, dict) \
                else None
            location = stow.get('location') if isinstance(stow, dict) \
                else None
            if not isinstance(location, str) or not location:
                continue
            document = Stowed(sidecar, data, Path(location))
            try:
                document.transcript = self.stowed_transcript(
                    results, document.location)
            except Filez4EvaError as error:
                document.problem = error
            found.append(document)
        return found

    def find(self, given: Path, archive: Path) -> Stowed:
        """The stowed document that given names. Raises Filez4EvaError if
        none does, or more than one."""
        matches = [document for document in self.stowed(archive)
                   if document.matches(given)] if archive.is_dir() else []
        if not matches:
            raise Filez4EvaError(
                f"No sidecar in {archive} records {given} as stowed "
                "(a document stowed before sidecars were archived can't be "
                "unstowed)")
        if len(matches) > 1:
            raise Filez4EvaError(
                f"{given} is recorded as stowed by more than one sidecar: "
                + ', '.join(str(d.sidecar) for d in matches))
        return matches[0]

    def unstow(self, document: Stowed, intake: Path) -> Path:
        """Check that nothing stands in the way, then move the document
        back to the intake, all or nothing. Return its path there."""
        results = document.data['results']
        review = confirmed(results, self.cabinets)
        if document.problem is not None:
            raise Filez4EvaError(
                f"Can't tell where the transcript of {document.name} was "
                f"stowed: {document.problem}")
        where = f"where its sidecar {document.sidecar} says it was stowed"
        for stowed in (document.location, document.transcript):
            if stowed is not None and (stowed.is_symlink()
                                       or not stowed.is_file()):
                raise Filez4EvaError(f"{stowed} is not {where}")
        path = intake / document.name
        sidecar = sidecar_path(path)
        transcript = transcript_path(path)
        for taken in (path, sidecar, transcript):
            if taken.exists() or taken.is_symlink():
                raise Filez4EvaError(
                    f"{taken} already exists in the intake")
        cabinet = self.cabinets[review['cabinet']]
        store_path = values_path(cabinet.targetdir)
        try:
            store = read_store(store_path)
        except (OSError, UnicodeDecodeError, yaml.YAMLError,
                ValueError) as error:
            raise Filez4EvaError(
                f"Could not read learned values {store_path}: "
                f"{error}") from error
        # Kept to put back if a later step fails; a store that doesn't
        # exist yet holds nothing to take out, so it is never written
        before = store_path.read_text(encoding='utf-8') if store else None
        forget = forget_values(store,
                               learned_values(cabinet, review['data']))
        data = dict(document.data, results={
            stage: result for stage, result in results.items()
            if stage != 'stow'})

        undo = []
        try:
            move(document.location, path)
            undo.append(lambda: move(path, document.location))
            if document.transcript is not None:
                move(document.transcript, transcript)
                undo.append(lambda: move(transcript, document.transcript))
            write_sidecar(path, data, exclusive=True)
            undo.append(lambda: sidecar.unlink())
            if forget:
                save_store(store_path, store)
                undo.append(lambda: write_atomically(store_path, before))
            document.sidecar.unlink()
        except (OSError, yaml.YAMLError) as error:
            failed = []
            for step in reversed(undo):
                try:
                    step()
                except OSError as problem:
                    failed.append(str(problem))
            message = f"Could not unstow {document.location}: {error}"
            if failed:
                message += "; and could not undo every step: " + \
                    '; '.join(failed)
            raise Filez4EvaError(message) from error
        return path

    @Filez4EvaCommand.wrap
    def execute(self):
        given = Path(self.path).expanduser().absolute()
        intake = intake_path(self.app.config)
        archive = intake / ARCHIVE
        if not archive.is_dir():
            self.find(given, archive)
        with intake_lock(intake):
            document = self.find(given, archive)
            path = self.unstow(document, intake)
        self.app.ui.send(f"Unstowed {document.location} to {path}",
                         Emphasis.INFO)
        self.status = 'Unstowed 1 file'
        return path.name
