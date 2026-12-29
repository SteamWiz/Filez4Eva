"""Redo a stowed document from any stage and stow it again in one run: a
stage command named a stowed document (by ID, or with --stowed PATH)
takes it back out to the intake as unstow does (take_out), runs it
forward from its stage like a document in the intake, and when the run is
over for it, either it was stowed again (relearn: the learned values then
count its new record instead of its old one), or it goes back where it
was, as it was (put_back).

The learned values are left alone until the document is stowed again, so
quitting, skipping or a failure has nothing to undo there: review doesn't
record the values of a document being redone (StageCommand.remember)."""

from dataclasses import dataclass
import os
from pathlib import Path

import yaml
from wizlib.ui.shell_ui import Emphasis

from filez4eva.atomic import write_atomically
from filez4eva.command.ingest_command import (
    archived_sidecar, sidecar_path, write_sidecar)
from filez4eva.command.stow_command import confirmed
from filez4eva.command.unstow_command import Plan, Stowed, check_stowed, move
from filez4eva.error import Filez4EvaError
from filez4eva.fields import forget_values, read_store, save_store, \
    values_path
from filez4eva.stow import learned_values, remember_values


@dataclass
class Restow:
    """A stowed document taken out to the intake to be redone"""

    # What taking it out did (see check_stowed)
    plan: Plan
    # Its stowed transcript's content (None if it has none), to put back if
    # the run transcribes it again
    transcript: bytes = None
    # True once it is stowed again or put back
    settled: bool = False

    @property
    def document(self) -> Stowed:
        return self.plan.document

    @property
    def path(self) -> Path:
        """Its path in the intake"""
        return self.plan.path

    @property
    def id(self) -> str:
        return self.document.id


def take_out(document: Stowed, intake: Path, cabinets: dict) -> Restow:
    """Take a stowed document back out to the intake, as unstow does but
    leaving the learned values alone: its file and transcript move back,
    its X.yml is written there without results.stow, and its archived
    sidecar is removed (stow archives the new one). Raises Filez4EvaError,
    with nothing changed, if something stands in the way (see
    check_stowed) or a step fails (the steps done are undone)."""
    plan = check_stowed(document, intake, cabinets)
    transcript = document.transcript.read_bytes() \
        if document.transcript is not None else None
    undo = []
    try:
        move(document.location, plan.path)
        undo.append(lambda: move(plan.path, document.location))
        if document.transcript is not None:
            move(document.transcript, plan.transcript)
            undo.append(lambda: move(plan.transcript, document.transcript))
        write_sidecar(plan.path, plan.data, exclusive=True)
        undo.append(lambda: sidecar_path(plan.path).unlink())
        document.sidecar.unlink()
    except (OSError, yaml.YAMLError) as error:
        failed = []
        for step in reversed(undo):
            try:
                step()
            except OSError as problem:
                failed.append(str(problem))
        message = f"Could not take it out of storage: {error}"
        if failed:
            message += "; and could not undo every step: " + \
                '; '.join(failed)
        raise Filez4EvaError(message) from error
    return Restow(plan, transcript)


def restowed(restow: Restow) -> bool:
    """True if the document was stowed again: its sidecar is archived and
    gone from the intake"""
    return not sidecar_path(restow.path).exists() \
        and archived_sidecar(restow.path).is_file()


def put_back(restow: Restow):
    """Put a document that wasn't stowed again back where it was stowed, as
    it was: its file and transcript (with the transcript's old content, if
    the run transcribed it again; a transcript the run made for a document
    stowed without one is removed), and its archived sidecar (its old text:
    old review, old transcript record). Its sidecar in the intake goes
    last. Raises Filez4EvaError, saying where things are, if a step
    fails."""
    document = restow.document
    path = restow.path
    location = document.location
    if not path.is_file():
        raise Filez4EvaError(
            f"{path} is no longer in the intake; its sidecar "
            f"{sidecar_path(path)} says where it went")
    try:
        location.parent.mkdir(parents=True, exist_ok=True)
        move(path, location)
    except OSError as error:
        raise Filez4EvaError(
            f"could not move {path} back to {location}: {error}; it is "
            "still in the intake, with its sidecar") from error
    problems = []
    current = restow.plan.transcript
    try:
        if document.transcript is None:
            current.unlink(missing_ok=True)
        elif current.is_file() \
                and current.read_bytes() == restow.transcript:
            move(current, document.transcript)
        else:
            document.transcript.parent.mkdir(parents=True, exist_ok=True)
            document.transcript.write_bytes(restow.transcript)
            current.unlink(missing_ok=True)
    except OSError as error:
        problems.append(f"its transcript: {error}")
    try:
        write_atomically(document.sidecar, document.text)
        sidecar_path(path).unlink()
    except OSError as error:
        problems.append(f"its sidecar: {error}")
    if problems:
        raise Filez4EvaError(
            f"moved back to {location}, but could not put back "
            + '; '.join(problems))


def relearn(app, restow: Restow, cabinets: dict):
    """Once a document is stowed again: take its old review's values out
    of the learned values and record its new review's, so they count the
    new record only. Nothing changes if the learned values are the same
    (e.g. the review was confirmed unchanged). A failure is a warning, as
    for remember_values."""
    old = confirmed(restow.document.data['results'], cabinets)
    try:
        data = yaml.safe_load(
            archived_sidecar(restow.path).read_text(encoding='utf-8'))
        new = confirmed(data['results'], cabinets)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, TypeError,
            KeyError, Filez4EvaError) as error:
        app.ui.send(f"Could not read the new review of {restow.id} for "
                    f"its learned values: {error}", Emphasis.ERROR)
        return
    before = cabinets[old['cabinet']]
    after = cabinets[new['cabinet']]
    forget = learned_values(before, old['data'])
    if os.path.normpath(values_path(before.targetdir)) == \
            os.path.normpath(values_path(after.targetdir)) \
            and forget == learned_values(after, new['data']):
        return
    path = values_path(before.targetdir)
    try:
        store = read_store(path)
        if forget_values(store, forget):
            save_store(path, store)
    except (OSError, UnicodeDecodeError, yaml.YAMLError,
            ValueError) as error:
        app.ui.send(f"Could not take the old values of {restow.id} out of "
                    f"{path}: {error}", Emphasis.ERROR)
    remember_values(app, after, new['data'])
