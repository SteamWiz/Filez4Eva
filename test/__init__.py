import re

from filez4eva import Filez4EvaApp


Filez4EvaApp.initialize()


# The colour codes WizLib's shell UI puts around a line it sends
COLOUR = re.compile(r'\x1b\[[0-9;]*m')


def plain(text: str) -> str:
    """stderr text without colour codes"""
    return COLOUR.sub('', text)


def documents(path) -> list:
    """The documents argument of a stage command from a test's path: None
    for none, a list of each as text for a list, else a list of one"""
    if path is None:
        return None
    if isinstance(path, (list, tuple)):
        return [str(p) for p in path]
    return [str(path)]


def ingest(source, intake):
    """Ingest a new file into the intake (as `filez4eva ingest` does) and
    return its path there"""
    from filez4eva.command.ingest_command import ingest_file
    intake.mkdir(parents=True, exist_ok=True)
    return ingest_file(source, intake, {})


def ingest_dir(directory, intake) -> list:
    """Ingest the new files at the top level of a directory, in name order
    (as `filez4eva ingest DIR` does); return their paths in the intake"""
    from filez4eva.command.ingest_command import top_level_documents
    intake.mkdir(parents=True, exist_ok=True)
    return [ingest(path, intake)
            for path in top_level_documents(directory, intake)[1]]


def new_documents(new, intake) -> list:
    """Ingest new files (a file, or the top level of a directory) as
    `filez4eva ingest` does, and return their paths in the intake, for a
    stage command to name"""
    from pathlib import Path
    new = Path(new)
    return ingest_dir(new, intake) if new.is_dir() else [ingest(new, intake)]
