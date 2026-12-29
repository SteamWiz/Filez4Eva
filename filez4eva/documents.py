"""Finding ingested documents by what the user calls them on the command
line. After ingest, a document is known by its ID, the stamp at the start
of its name in the intake (e.g. 20261025-140307-042 for
20261025-140307-042.pdf). A document is in the intake (its X.yml sidecar
next to it there) or stowed (its sidecar in <intake>/archive/)."""

from dataclasses import dataclass
from pathlib import Path

from filez4eva.command.ingest_command import (
    ARCHIVE, SIDECAR_SUFFIX, extensions, top_level_documents)
from filez4eva.error import Filez4EvaError


# The suffix of a document's transcript in the intake (X.md)
TRANSCRIPT_SUFFIX = '.md'


def document_id(name: str) -> str:
    """The ID of a document from its name in the intake: the name without
    its trailing extensions (see extensions), e.g. 20261025-140307-042 for
    20261025-140307-042.pdf"""
    exts = extensions(name)
    return name[:len(name) - len(exts)] if exts else name


@dataclass(frozen=True)
class Document:
    """An ingested document, in the intake or stowed. Two Documents are
    equal when they are the same document."""

    # Its name in the intake, e.g. 20261025-140307-042.pdf
    name: str
    # True if it is stowed (its sidecar is in <intake>/archive/)
    stowed: bool
    # Its sidecar: X.yml in the intake, or <intake>/archive/X.yml
    sidecar: Path

    @property
    def id(self) -> str:
        return document_id(self.name)

    @property
    def forms(self) -> set:
        """The names that find the document: its ID, its name, and the
        names of its transcript and sidecar"""
        return {self.id, self.name, self.name + TRANSCRIPT_SUFFIX,
                self.name + SIDECAR_SUFFIX}

    def path(self, intake: Path) -> Path:
        """The document's path in the intake (where it is, or was before it
        was stowed)"""
        return intake / self.name

    @property
    def shown(self) -> str:
        """The document, for a list of candidates: its path in the intake,
        or its archived sidecar if it is stowed"""
        return str(self.sidecar) if self.stowed \
            else str(self.sidecar)[:-len(SIDECAR_SUFFIX)]


def same_dir(path: Path, directory: Path) -> bool:
    """True if path is directly in directory"""
    try:
        return path.parent.samefile(directory)
    except OSError:
        return False


class NotIngested(Filez4EvaError):
    """An argument that is an existing file but not an ingested document.
    The message suggests ingesting it; a command can catch it to suggest
    something else (unstow suggests --stowed for a file outside the
    intake)."""

    def __init__(self, arg: str, path: Path, in_intake: bool):
        # The argument as given, the file it names, and whether that file
        # is directly in the intake or its archive
        self.arg = arg
        self.path = path
        self.in_intake = in_intake
        super().__init__(
            f"{arg} is not an ingested document; new files go through "
            f"ingest first: filez4eva ingest {path}")


class Documents:
    """The documents in an intake and its archive, listed once (on first
    use) for every lookup of a run, so every argument is looked up before
    anything moves"""

    def __init__(self, intake: Path):
        self.intake = intake
        self.archive = intake / ARCHIVE
        self._all = None

    @property
    def all(self) -> list:
        """Every document: the ones in the intake (a non-hidden regular
        file X with X.yml next to it), then the stowed ones (a non-hidden
        regular file X.yml in the archive), each in name order"""
        if self._all is None:
            found = []
            if self.intake.is_dir():
                for path in top_level_documents(self.intake, self.intake)[0]:
                    found.append(Document(
                        path.name, False,
                        self.intake / (path.name + SIDECAR_SUFFIX)))
            if self.archive.is_dir():
                for sidecar in sorted(self.archive.iterdir()):
                    name = sidecar.name[:-len(SIDECAR_SUFFIX)]
                    if not sidecar.name.endswith(SIDECAR_SUFFIX) \
                            or not name or name.startswith('.') \
                            or sidecar.is_symlink() or not sidecar.is_file():
                        continue
                    found.append(Document(name, True, sidecar))
            self._all = found
        return self._all

    def find(self, arg: str) -> Document:
        """The document an argument names: its ID, its name in the intake,
        its transcript's or its sidecar's, or a path to any of those in the
        intake or in <intake>/archive/. A bare name is looked for in both;
        a path only where it points. Matching is exact. Raises
        Filez4EvaError, naming the argument, if no document matches (with a
        hint to ingest it if it is an existing file), or if more than one
        does (listing them)."""
        given = Path(arg).expanduser()
        if len(given.parts) == 1 and not given.is_absolute():
            name = given.name
            places = (False, True)
            existing = given if given.exists() else self.intake / given
        else:
            path = given.absolute()
            name = path.name
            places = (False,) if same_dir(path, self.intake) \
                else (True,) if same_dir(path, self.archive) else ()
            existing = path
        matches = [document for document in self.all
                   if document.stowed in places and name in document.forms]
        if len(matches) > 1:
            raise Filez4EvaError(
                f"{arg} matches more than one document: "
                + ', '.join(document.shown for document in matches))
        if matches:
            return matches[0]
        if existing.exists() or existing.is_symlink():
            raise NotIngested(arg, existing, same_dir(
                existing.absolute(), self.intake) or same_dir(
                    existing.absolute(), self.archive))
        raise Filez4EvaError(
            f"{arg}: no such document in the intake {self.intake} or its "
            f"archive {self.archive}")

    def find_all(self, args: list) -> list:
        """The documents the arguments name, in the order given, each
        once (see find). Every argument is looked up before any is
        used."""
        found = []
        for arg in args:
            document = self.find(arg)
            if document not in found:
                found.append(document)
        return found
