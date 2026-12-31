import re

from filez4eva import Filez4EvaApp


Filez4EvaApp.initialize()


# The colour codes WizLib's shell UI puts around a line it sends
COLOUR = re.compile(r'\x1b\[[0-9;]*m')


def plain(text: str) -> str:
    """stderr text without colour codes"""
    return COLOUR.sub('', text)


def run(command):
    """Run a command as WizLib does (WizApp.perform): prepare(), then, if
    it needs nothing, execute(). Return what execute() returns; errors are
    raised as the command raises them."""
    command.prepare()
    if command.issues:
        raise AssertionError(f"The command needs: {command.issues}")
    return command.execute()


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


def stage_command(command_class, app, intake, path=None, new=None, **vals):
    """The stage command a test runs: command_class on path (see
    documents), or, for new files (new: a file or directory), the run
    that `filez4eva ingest` starts after ingesting them: a transcribe run
    on their IDs, carried forward through the same options. Stages never
    run backwards (#131), so only that run takes a new file through every
    stage."""
    if new is not None:
        # Imported here: the stage module imports the commands
        from filez4eva.command.transcribe_command import TranscribeCommand
        return TranscribeCommand(
            app, documents=documents(new_documents(new, intake)), **vals)
    return command_class(app, documents=documents(path), **vals)
