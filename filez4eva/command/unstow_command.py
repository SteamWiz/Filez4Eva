"""Undo a stow: put stowed documents back in the intake, as they were just
before they were stowed (reviewed, with the review saved), so they can be
reviewed again and stowed with the right values."""

from contextlib import nullcontext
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
    ARCHIVE, SIDECAR_SUFFIX, files, intake_lock, intake_path, sidecar_path,
    write_sidecar)
from filez4eva.command.stow_command import confirmed
from filez4eva.command.transcribe_command import is_raw, transcript_path
from filez4eva.documents import Documents, NotIngested, document_id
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
    # The archived sidecar's text, to put back if a later step fails
    text: str = None

    @property
    def name(self) -> str:
        """The document's name in the intake"""
        return self.sidecar.name[:-len(SIDECAR_SUFFIX)]

    @property
    def id(self) -> str:
        return document_id(self.name)

    def matches(self, given: Path) -> bool:
        return same_path(given, self.location) or (
            self.transcript is not None
            and same_path(given, self.transcript))


@dataclass
class Store:
    """A cabinet's learned values store, read once for every document of
    the run that takes values out of it"""

    # Where it is
    path: Path
    # Its content, with the values of the run's documents taken out
    data: dict
    # Its text before, to put back if a later step fails; None if it
    # holds nothing (it is then never written)
    before: str = None
    # True if a document's values were taken out
    changed: bool = False


@dataclass
class Plan:
    """What unstowing one document does, worked out before anything
    changes"""

    document: Stowed
    # Its path in the intake
    path: Path
    # Its transcript's path in the intake
    transcript: Path
    # Its sidecar for the intake: without results.stow
    data: dict


def check_stowed(document: Stowed, intake: Path, cabinets: dict) -> Plan:
    """Check that nothing stands in the way of taking a stowed document
    back out to the intake (its review is usable, its files are where they
    were stowed, and its name, X.yml and X.md are free in the intake), and
    return what that does. Raises Filez4EvaError if something stands in
    the way. Shared by unstow and the stage commands' redo of a stowed
    document (see filez4eva.restow)."""
    results = document.data['results']
    confirmed(results, cabinets)
    if document.problem is not None:
        raise Filez4EvaError(
            f"Can't tell where its transcript was stowed: "
            f"{document.problem}")
    where = f"where its sidecar {document.sidecar} says it was stowed"
    for stowed in (document.location, document.transcript):
        if stowed is not None and (stowed.is_symlink()
                                   or not stowed.is_file()):
            raise Filez4EvaError(f"{stowed} is not {where}")
    path = intake / document.name
    transcript = transcript_path(path)
    for taken in (path, sidecar_path(path), transcript):
        if taken.exists() or taken.is_symlink():
            raise Filez4EvaError(
                f"{taken} already exists in the intake")
    data = dict(document.data, results={
        stage: result for stage, result in results.items()
        if stage != 'stow'})
    return Plan(document, path, transcript, data)


class StowedDocuments:
    """The stowed documents of an intake (each a sidecar in
    <intake>/archive/ with results.stow.location), read once (on first
    use) for every lookup of a run, and the lookups by ID and by where a
    document was stowed. verb (e.g. 'unstowed') says what the run does
    with them, for its errors."""

    def __init__(self, app, intake: Path, cabinets: dict,
                 verb: str = 'unstowed'):
        self.app = app
        self.archive = intake / ARCHIVE
        self.cabinets = cabinets
        self.verb = verb
        self._all = None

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

    @property
    def all(self) -> list:
        """The stowed documents with a readable sidecar in the archive, in
        name order"""
        if self._all is None:
            self._all = self.read()
        return self._all

    def read(self) -> list:
        """Read every archived sidecar that records a stow location"""
        found = []
        if not self.archive.is_dir():
            return found
        for sidecar in sorted(self.archive.glob('*' + SIDECAR_SUFFIX)):
            if sidecar.name == SIDECAR_SUFFIX or sidecar.is_symlink() \
                    or not sidecar.is_file():
                continue
            try:
                text = sidecar.read_text(encoding='utf-8')
                data = yaml.safe_load(text)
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
            document = Stowed(sidecar, data, Path(location), text=text)
            try:
                document.transcript = self.stowed_transcript(
                    results, document.location)
            except Filez4EvaError as error:
                document.problem = error
            found.append(document)
        return found

    def named(self, document) -> Stowed:
        """The stowed document that a Document found by ID (see
        Documents.find) is. Raises Filez4EvaError if its archived sidecar
        can't be read or records no stow."""
        found = next((stowed for stowed in self.all
                      if stowed.sidecar.name == document.sidecar.name), None)
        if found is None:
            raise Filez4EvaError(
                f"{document.id} can't be {self.verb}: its sidecar "
                f"{document.sidecar} can't be read or records no stow "
                "location (results.stow.location)")
        return found

    def matching(self, given: Path) -> list:
        """The stowed documents recorded as stowed at given (where the
        original or its transcript was stowed)"""
        return [document for document in self.all
                if document.matches(given)]

    def find(self, path: str) -> Stowed:
        """The stowed document that a --stowed PATH (where a document or
        its transcript was stowed; ~ expanded, made absolute against the
        working directory) names. Raises Filez4EvaError if none does, or
        more than one."""
        given = Path(path).expanduser().absolute()
        matches = self.matching(given)
        if not matches:
            raise Filez4EvaError(
                f"No sidecar in {self.archive} records {given} as stowed "
                "(a document stowed before sidecars were archived can't be "
                f"{self.verb})")
        if len(matches) > 1:
            raise Filez4EvaError(
                f"{given} is recorded as stowed by more than one sidecar: "
                + ', '.join(str(d.sidecar) for d in matches))
        return matches[0]


class UnstowCommand(Filez4EvaCommand):
    """Put stowed documents back in the intake, reviewed, so they can be
    reviewed again and stowed again (review ID). A stage command redoes a
    stowed document in one run instead (see filez4eva.restow)."""

    name = 'unstow'
    summary = 'put stowed documents back in the intake, to file them again'
    description = """
        Undo a stow. Name each document by its ID (the stamp at the start
        of its name in the intake, e.g. 20261025-140307-042; its name, its
        transcript's or its sidecar's, or a path to its archived sidecar,
        will do too), or with --stowed PATH, where the document or its
        transcript was stowed (one or more, so a shell glob works:
        --stowed ~/Filed/2026/amazon/*.pdf). IDs and --stowed can be
        combined; a document named twice counts once. With nothing named,
        it is an error: unstow never unstows everything.

        Each document's sidecar in <intake>/archive/ must still be there,
        and the file and its transcript must still be where they were
        stowed. The file and its transcript move back to the intake under
        the document's name there, its X.yml sidecar moves back out of the
        archive without results.stow (the rest, including the saved
        review, is kept), and the values of the review's learned fields
        are taken back out of the cabinet's learned values. Prints each
        document's name in the intake. Folders left empty are left alone.

        To re-file a document stowed with the wrong values, there is no
        need to unstow it: `filez4eva review ID` (or `filez4eva review
        --stowed PATH`) takes it out, re-opens its review and stows it
        again in one run, and leaves it where it was if you quit. Unstow is
        the plain undo: the document stays in the intake, and `filez4eva
        review ID` files it again later.

        All or nothing, for the whole run: if any named document can't be
        found or isn't stowed, if no archived sidecar, or more than one,
        records a --stowed PATH, if a file isn't where the sidecar says it
        was stowed, or if a document's name (or its sidecar or transcript)
        is already taken in the intake, nothing changes for any
        document."""

    # The documents named by ID (any form; see Documents.find)
    documents: list = None

    # Paths where a document, or its transcript, was stowed (--stowed)
    stowed: list = None

    @classmethod
    def add_args(cls, parser: WizParser):
        super().add_args(parser)
        parser.add_argument(
            'documents', nargs='*', metavar='ID',
            help="a stowed document: its ID, its name in the intake, its "
            "transcript's or sidecar's, or a path to its archived sidecar")
        parser.add_argument(
            '--stowed', action='extend', nargs='+', metavar='PATH',
            help="where a document, or its transcript, was stowed (one or "
            "more; repeatable)")

    def handle_vals(self):
        super().handle_vals()
        if not self.documents and not self.stowed:
            raise Filez4EvaError(
                "unstow needs the documents to unstow: IDs, or --stowed "
                "PATH (where a document or its transcript was stowed); it "
                "never unstows everything")
        # Check the configuration before any file is touched
        intake_path(self.app.config)
        self.cabinets = load_cabinets(self.app.config)

    def select(self, intake: Path) -> list:
        """The stowed documents named, by ID and then with --stowed, in
        the order given, each once. Every one is looked up before any is
        used. Raises Filez4EvaError, naming the argument, if one can't be
        found, isn't stowed, or has an archived sidecar that records no
        stow."""
        stowed = StowedDocuments(self.app, intake, self.cabinets)
        chosen = []
        try:
            named = Documents(intake).find_all(self.documents or [])
        except NotIngested as error:
            if error.in_intake:
                raise
            # A file outside the intake is most likely where a document
            # was stowed (unstow PATH before version 7): ingesting it would
            # orphan its archived sidecar
            raise Filez4EvaError(
                f"{error.arg} is not a document ID; to unstow the document "
                f"stowed there: filez4eva unstow --stowed {error.path}") \
                from error
        for document in named:
            if not document.stowed:
                raise Filez4EvaError(
                    f"{document.id} is not stowed: it is in the intake as "
                    f"{document.path(intake)}")
            found = stowed.named(document)
            if found not in chosen:
                chosen.append(found)
        for path in self.stowed or []:
            found = stowed.find(path)
            if found not in chosen:
                chosen.append(found)
        return chosen

    def store(self, cabinet, stores: dict) -> Store:
        """The cabinet's learned values store, read once per run (cabinets
        can share a target, and so a store). Raises Filez4EvaError if it
        can't be read."""
        path = values_path(cabinet.targetdir)
        key = os.path.normpath(path)
        if key not in stores:
            try:
                data = read_store(path)
            except (OSError, UnicodeDecodeError, yaml.YAMLError,
                    ValueError) as error:
                raise Filez4EvaError(
                    f"Could not read learned values {path}: "
                    f"{error}") from error
            # A store that doesn't exist yet (or is empty) holds nothing to
            # take out, so it is never written
            before = path.read_text(encoding='utf-8') if data else None
            stores[key] = Store(path, data, before)
        return stores[key]

    def check(self, document: Stowed, intake: Path, stores: dict) -> Plan:
        """Check that nothing stands in the way of unstowing the
        document, take its learned values out of its cabinet's store (in
        memory), and return what unstowing it does. Raises Filez4EvaError
        if something stands in the way."""
        plan = check_stowed(document, intake, self.cabinets)
        review = confirmed(document.data['results'], self.cabinets)
        cabinet = self.cabinets[review['cabinet']]
        store = self.store(cabinet, stores)
        if forget_values(store.data,
                         learned_values(cabinet, review['data'])):
            store.changed = True
        return plan

    def plan(self, documents: list, intake: Path) -> tuple:
        """Check every document before anything changes (see check), and
        that no two of them move from, or to, the same place. Return
        (plans, stores). Raises Filez4EvaError naming the document if one
        can't be unstowed."""
        plans = []
        stores = {}
        sources = set()
        targets = set()
        for document in documents:
            try:
                plan = self.check(document, intake, stores)
                moves = [(document.location, plan.path)]
                if document.transcript is not None:
                    moves.append((document.transcript, plan.transcript))
                for source, target in moves:
                    source = os.path.normpath(source)
                    if source in sources:
                        raise Filez4EvaError(
                            f"{source} is where another document named "
                            "was stowed too")
                    sources.add(source)
                for taken in (plan.path, sidecar_path(plan.path),
                              plan.transcript):
                    if taken in targets:
                        raise Filez4EvaError(
                            f"{taken} is wanted in the intake by another "
                            "document named too")
                    targets.add(taken)
            except Filez4EvaError as error:
                raise Filez4EvaError(
                    f"Can't unstow {document.id}: {error}") from error
            plans.append(plan)
        return plans, [store for store in stores.values() if store.changed]

    @staticmethod
    def unstow(plans: list, stores: list):
        """Move every document back to the intake, all or nothing: the
        files and transcripts, then each new X.yml, then the learned values
        stores, and last the archived sidecars. If any step fails, the
        steps done are undone, for every document."""
        undo = []
        current = None
        try:
            for plan in plans:
                document = plan.document
                current = document.id
                move(document.location, plan.path)
                undo.append(lambda p=plan: move(p.path, p.document.location))
                if document.transcript is not None:
                    move(document.transcript, plan.transcript)
                    undo.append(lambda p=plan: move(
                        p.transcript, p.document.transcript))
                write_sidecar(plan.path, plan.data, exclusive=True)
                undo.append(lambda p=plan: sidecar_path(p.path).unlink())
            for store in stores:
                current = f"learned values {store.path}"
                save_store(store.path, store.data)
                undo.append(lambda s=store: write_atomically(s.path,
                                                             s.before))
            for plan in plans:
                current = plan.document.id
                plan.document.sidecar.unlink()
                undo.append(lambda p=plan: write_atomically(
                    p.document.sidecar, p.document.text))
        except (OSError, yaml.YAMLError) as error:
            failed = []
            for step in reversed(undo):
                try:
                    step()
                except OSError as problem:
                    failed.append(str(problem))
            message = f"Could not unstow {current}: {error}; nothing was " \
                "unstowed"
            if failed:
                message = f"Could not unstow {current}: {error}; and could " \
                    "not undo every step: " + '; '.join(failed)
            raise Filez4EvaError(message) from error

    @Filez4EvaCommand.wrap
    def execute(self):
        intake = intake_path(self.app.config)
        # The lock is on the intake directory; with no intake nothing is
        # stowed, so select raises the lookup error without it
        with intake_lock(intake) if intake.is_dir() else nullcontext():
            documents = self.select(intake)
            plans, stores = self.plan(documents, intake)
            self.unstow(plans, stores)
        for plan in plans:
            self.app.ui.send(
                f"Unstowed {plan.document.location} to {plan.path}",
                Emphasis.INFO)
        self.status = f"Unstowed {files(len(plans))}"
        return '\n'.join(plan.path.name for plan in plans)
