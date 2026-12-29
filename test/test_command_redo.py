"""Tests for redoing a stowed document from any stage and stowing it again
in one run (#118): a stage command named a stowed document (by ID or with
--stowed PATH) takes it back out, redoes it from that stage, and stows it
again; if it isn't stowed again, it is left where it was, as it was"""

from pathlib import Path
import shutil
from unittest.mock import patch

from kwark.ai import APIError
import yaml

from filez4eva import Filez4EvaApp
from filez4eva.command.classify_command import ClassifyCommand
from filez4eva.command.review_command import ReviewCommand
from filez4eva.command.stow_command import StowCommand
from filez4eva.command.transcribe_command import TranscribeCommand
from filez4eva.error import Filez4EvaError
from filez4eva.fields import values_path

from test import plain
from test.test_command_review import ANSWERS, CLASSIFY, PATTERN, RESULT, \
    SECOND, STAMP
from test.test_command_unstow import FIXED, NAME, OTHER, UnstowTestCase


# The corrected record, as the model proposes it at a redone classify
FIXED_RESULT = dict(RESULT, data=dict(zip(['date', 'account', 'part'],
                                          FIXED)))


class RedoTestCase(UnstowTestCase):
    """The unstow test setup (a document stowed through every stage, its
    values recorded at review), running a stage command through stow on
    stowed documents"""

    @property
    def fixed(self) -> Path:
        """Where the document goes with the corrected values (FIXED)"""
        return self.target / '2026' / 'ebay' / '20261003-invoice.pdf'

    @property
    def other(self) -> Path:
        """Where the second document (OTHER) goes"""
        return self.target / '2026' / 'amazon' / '20261003-invoice.pdf'

    def stow_two(self):
        """Stow two documents through every stage; return where they
        went"""
        first = self.stow_new()
        second = self.stow_new('Scan 2.PDF', result=dict(RESULT, data=dict(
            zip(['date', 'account', 'part'], OTHER))))
        self.assertEqual(second, self.other)
        return first, second

    def redo(self, command_class, path=None, **kwargs):
        """Run command_class through stow (unless a test gives through) on
        path (IDs) and stowed (--stowed paths); return run_command's
        result"""
        kwargs.setdefault('through', None)
        self.command_class = command_class
        try:
            return self.run_command(path, **kwargs)
        finally:
            self.command_class = StowCommand

    def assert_left_alone(self, before, *args, error=None, **kwargs):
        """Redo, which fails with error (a regex) if given; check every
        file under the test directory is as it was (before, a snapshot):
        the stowed files, the archived sidecars and the learned values.
        Return run_command's result, or None if it raised."""
        result = None
        if error:
            with self.assertRaisesRegex(Filez4EvaError, error):
                self.redo(*args, **kwargs)
        else:
            result = self.redo(*args, **kwargs)
        self.assertEqual(self.snapshot(), before)
        return result


class TestRedoFromEachStage(RedoTestCase):
    """AC 1 and 2: a redo from each stage, stowed again where the new
    record says"""

    def assert_refiled(self, old, new, counts):
        self.assertEqual(self.intake_names(), ['archive'])
        self.assertTrue(new.is_file())
        self.assertTrue(Path(f'{new}.md').is_file())
        if old != new:
            self.assertFalse(old.exists())
            self.assertFalse(Path(f'{old}.md').exists())
        results = self.archived()
        self.assertEqual(results['stow']['location'], str(new))
        self.assertEqual(self.counts(), counts)

    def test_review_id(self):
        old = self.stow_new()
        out, command, _, e, t = self.redo(ReviewCommand, STAMP, keys='u',
                                          answers=FIXED)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(self.fixed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assert_refiled(old, self.fixed, {
            'account': {'amazon': 3, 'ebay': 1}, 'part': {'invoice': 1}})
        self.assertEqual(self.archived()['review']['data'], {
            'date': '20261003', 'account': 'ebay', 'part': 'invoice'})
        # Folders left empty stay, as with unstow
        self.assertEqual(list(old.parent.iterdir()), [])

    def test_review_stowed_path(self):
        old = self.stow_new()
        out, command, _, _, _ = self.redo(ReviewCommand, keys='u',
                                          answers=FIXED, stowed=[old])
        self.assertEqual(out, str(self.fixed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assert_refiled(old, self.fixed, {
            'account': {'amazon': 3, 'ebay': 1}, 'part': {'invoice': 1}})

    def test_classify_id(self):
        # Classified again, then reviewed and stowed
        old = self.stow_new()
        out, command, _, e, t = self.redo(ClassifyCommand, STAMP, keys='c',
                                          result=FIXED_RESULT)
        t.assert_not_called()
        e.assert_called_once()
        self.assertEqual(out, str(self.fixed))
        self.assertEqual(
            command.status,
            'Classified 1 file | Reviewed 1 file | Stowed 1 file')
        self.assertEqual(self.archived()['classify']['data'],
                         FIXED_RESULT['data'])
        self.assert_refiled(old, self.fixed, {
            'account': {'amazon': 3, 'ebay': 1}, 'part': {'invoice': 1}})

    def test_transcribe_id(self):
        # Transcribed again (sent to the model), classified, reviewed and
        # stowed
        old = self.stow_new()
        out, command, _, e, t = self.redo(
            TranscribeCommand, STAMP, keys='c', result=FIXED_RESULT,
            transcribe=lambda *a, **k: '# Invoice')
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(out, str(self.fixed))
        self.assertEqual(
            command.status, 'Transcribed 1 file | Classified 1 file | '
            'Reviewed 1 file | Stowed 1 file')
        self.assertIn('# Invoice', Path(f'{self.fixed}.md').read_text())
        self.assert_refiled(old, self.fixed, {
            'account': {'amazon': 3, 'ebay': 1}, 'part': {'invoice': 1}})

    def test_stow_id_same_destination(self):
        # AC 4: stowed again where it was, with no file-exists error
        old = self.stow_new()
        archived = (self.archive / f'{NAME}.yml').read_text()
        store = values_path(self.target).read_text()
        out, command, gt, e, t = self.redo(StowCommand, STAMP)
        gt.assert_not_called()
        self.assertEqual(out, str(old))
        self.assertEqual(command.status, 'Stowed 1 file')
        self.assert_refiled(old, old, {
            'account': {'amazon': 4}, 'part': {'receipt': 1}})
        self.assertEqual((self.archive / f'{NAME}.yml').read_text(),
                         archived)
        # The learned values aren't touched at all
        self.assertEqual(values_path(self.target).read_text(), store)

    def test_review_confirmed_unchanged(self):
        # AC 4
        old = self.stow_new()
        store = values_path(self.target).read_text()
        out, command, _, _, _ = self.redo(ReviewCommand, STAMP, keys='c')
        self.assertEqual(out, str(old))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assert_refiled(old, old, {
            'account': {'amazon': 4}, 'part': {'receipt': 1}})
        self.assertEqual(values_path(self.target).read_text(), store)

    def test_review_into_another_cabinet(self):
        # The values move to the other cabinet's store
        config = self.two_cabinets()
        source = self.make('Scan 1.PDF')
        self.run_command(new=source, keys='c', answers=['accounts'] + ANSWERS,
                         config=config)
        old = self.target / '2026' / 'amazon' / '20261002-receipt.pdf'
        self.assertTrue(old.is_file())
        self.assertEqual(self.counts(), {
            'account': {'amazon': 4}, 'part': {'receipt': 1}})
        memory = ['20261002', 'grandma-bday', 'cake']
        out, _, _, _, _ = self.redo(
            ReviewCommand, STAMP, keys='rc', config=config,
            answers=['memories'], result=dict(RESULT, data=dict(
                zip(['date', 'event', 'part'], memory))))
        new = self.memories / '2026' / 'grandma-bday' / '20261002-cake.pdf'
        self.assertEqual(out, str(new))
        self.assertFalse(old.exists())
        self.assertEqual(self.counts(), {'account': {'amazon': 3}})
        self.assertEqual(self.counts(self.memories), {
            'event': {'grandma-bday': 3}, 'part': {'cake': 1}})

    def test_manual_review(self):
        old = self.stow_new()
        out, command, _, e, t = self.redo(ReviewCommand, STAMP, keys='c',
                                          answers=FIXED, manual=True)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(self.fixed))
        self.assert_refiled(old, self.fixed, {
            'account': {'amazon': 3, 'ebay': 1}, 'part': {'invoice': 1}})

    def test_text_document(self):
        # No transcript moves either way
        source = self.make('notes.txt', 'notes')
        old, _, _, _, _ = self.run_command(new=source, keys='c',
                                           answers=ANSWERS)
        old = Path(old)
        self.assertEqual(old.name, '20261002-receipt.txt')
        out, _, _, _, _ = self.redo(ReviewCommand, f'{STAMP}.txt',
                                    keys='u', answers=FIXED)
        new = self.target / '2026' / 'ebay' / '20261003-invoice.txt'
        self.assertEqual(out, str(new))
        self.assertEqual(new.read_text(), 'notes')
        self.assertFalse(old.exists())
        self.assertEqual(self.intake_names(), ['archive'])


class TestRedoSelection(RedoTestCase):
    """AC 1, 7 and 8: which documents, and errors before anything
    moves"""

    def test_every_form_of_id(self):
        old = self.stow_new()
        for form in [STAMP, NAME, f'{NAME}.md', f'{NAME}.yml',
                     str(self.archive / f'{NAME}.yml')]:
            with self.subTest(form=form):
                out, command, _, _, _ = self.redo(StowCommand, form)
                self.assertEqual(out, str(old))
                self.assertEqual(command.status, 'Stowed 1 file')

    def test_named_twice_counts_once(self):
        old = self.stow_new()
        out, command, _, _, _ = self.redo(
            ReviewCommand, [STAMP, f'{NAME}.yml'], keys='c',
            stowed=[old, f'{old}.md', old])
        self.assertEqual(out, str(old))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')

    def test_stowed_takes_a_glob(self):
        first, second = self.stow_two()
        paths = sorted(first.parent.iterdir())
        self.assertEqual(len(paths), 4)
        out, command, _, _, _ = self.redo(StowCommand, stowed=paths)
        self.assertEqual(out.splitlines(), [str(first), str(second)])
        self.assertEqual(command.status, 'Stowed 2 files')
        self.assertEqual(self.counts(), {
            'account': {'amazon': 5}, 'part': {'receipt': 1, 'invoice': 1}})

    def test_mixed_intake_and_stowed(self):
        # In the order given: the intake document, then the stowed one
        old = self.stow_new()
        self.make_document(f'{SECOND}.pdf', classify=dict(
            CLASSIFY, data=dict(zip(['date', 'account', 'part'], OTHER))))
        out, command, _, _, _ = self.redo(
            ReviewCommand, [SECOND], stowed=[old], keys='cu', answers=FIXED)
        self.assertEqual(out.splitlines(), [str(self.other),
                                            str(self.fixed)])
        self.assertEqual(command.status, 'Reviewed 2 files | Stowed 2 files')
        self.assertFalse(old.exists())
        self.assertEqual(self.intake_names(), ['archive'])
        self.assertEqual(self.counts(), {
            'account': {'amazon': 4, 'ebay': 1},
            'part': {'invoice': 2}})

    def test_ids_mixed_in_order(self):
        old = self.stow_new()
        self.make_document(f'{SECOND}.pdf', classify=dict(
            CLASSIFY, data=dict(zip(['date', 'account', 'part'], OTHER))))
        out, _, _, _, _ = self.redo(ReviewCommand, [STAMP, SECOND],
                                    keys='uc', answers=FIXED)
        self.assertEqual(out.splitlines(), [str(self.fixed),
                                            str(self.other)])
        self.assertFalse(old.exists())

    def test_no_id_never_picks_up_stowed_documents(self):
        # AC 7
        self.stow_new()
        before = self.snapshot()
        for command_class in (TranscribeCommand, ClassifyCommand,
                              ReviewCommand, StowCommand):
            with self.subTest(command=command_class.name):
                _, command, _, _, _ = self.assert_left_alone(
                    before, command_class)
                self.assertIn('Nothing to', command.status)

    def test_unknown_stowed_path(self):
        # AC 8: nothing moves for any document
        self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(
            before, ReviewCommand, STAMP, stowed=[self.target / 'nope.pdf'],
            error='No sidecar in .*archive records .*nope.pdf as stowed')

    def test_stowed_path_matching_two_sidecars(self):
        old = self.stow_new()
        shutil.copy(self.archive / f'{NAME}.yml',
                    self.archive / f'{SECOND}.pdf.yml')
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, stowed=[old],
                               error='more than one sidecar')

    def test_unknown_id(self):
        self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand,
                               [STAMP, '20261025-140307'],
                               error='20261025-140307: no such document')

    def test_ambiguous_id(self):
        self.stow_new()
        self.make_document(f'{STAMP}.png')
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, STAMP,
                               error=f'{STAMP} matches more than one '
                               'document')

    def test_stowed_file_given_as_an_id_points_to_stowed(self):
        old = self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(
            before, ReviewCommand, str(old),
            error=f'{old} is not a document ID; to review the document '
            f'stowed there: filez4eva review --stowed {old}$')

    def test_new_file_given_as_an_id_points_to_ingest(self):
        self.stow_new()
        source = self.make('bill.pdf')
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, str(source),
                               error=f'filez4eva ingest {source}')


class TestRedoLeftAsItWas(RedoTestCase):
    """AC 5: quit, skip, empty input, Ctrl-C or a failure leaves a stowed
    document where it was, as it was"""

    def test_quit(self):
        old = self.stow_new()
        before = self.snapshot()
        _, command, _, _, _ = self.assert_left_alone(
            before, ReviewCommand, STAMP, keys='q')
        self.assertEqual(command.status, 'Quit')
        self.assertIn(f'Left {STAMP} stowed at {old}', plain(self.err))

    def test_quit_after_a_changed_classify(self):
        # The archived sidecar keeps its old classify and review
        self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(before, ClassifyCommand, STAMP, keys='q',
                               result=FIXED_RESULT)

    def test_quit_after_a_new_transcript(self):
        # The stowed transcript keeps its old text
        self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(before, TranscribeCommand, STAMP, keys='q',
                               transcribe=lambda *a, **k: '# Other')

    def test_quit_after_a_first_transcript(self):
        # A document stowed without a transcript gets none
        self.stow_new(manual=True)
        self.assertEqual(sorted(p.name for p in self.stowed.parent.iterdir()),
                         ['20261002-receipt.pdf'])
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, STAMP, keys='q')

    def test_quit_ends_the_run_and_leaves_the_rest(self):
        self.stow_two()
        before = self.snapshot()
        _, command, _, _, _ = self.assert_left_alone(
            before, ReviewCommand, [STAMP, SECOND], keys='q')
        self.assertEqual(command.status, 'Quit')

    def test_skip_carries_on(self):
        first, second = self.stow_two()
        out, command, _, _, _ = self.redo(ReviewCommand, [STAMP, SECOND],
                                          keys='xc')
        self.assertEqual(out, str(second))
        self.assertEqual(command.status,
                         'Reviewed 1 file | Stowed 1 file | Skipped 1 file')
        self.assertTrue(first.is_file())
        self.assertEqual(self.archived()['stow']['location'], str(first))
        self.assertEqual(self.intake_names(), ['archive'])

    def test_skip(self):
        self.stow_new()
        before = self.snapshot()
        _, command, _, _, _ = self.assert_left_alone(
            before, ReviewCommand, STAMP, keys='x')
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_empty_input(self):
        # Empty input at update's prompts goes back to the menu; then quit
        self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, STAMP, keys='uq',
                               answers=[''])

    def test_empty_cabinet_at_redo(self):
        config = self.two_cabinets()
        source = self.make('Scan 1.PDF')
        self.run_command(new=source, keys='c', answers=['accounts'] + ANSWERS,
                         config=config)
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, STAMP, keys='rq',
                               answers=[''], config=config)

    def test_ctrl_c(self):
        self.stow_new()
        before = self.snapshot()
        with patch.object(ReviewCommand, 'update',
                          side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.redo(ReviewCommand, STAMP, keys='u')
        self.assertEqual(self.snapshot(), before)

    def test_ctrl_c_puts_back_every_document(self):
        # The second was taken out too, before any stage started
        self.stow_two()
        before = self.snapshot()
        with patch.object(ReviewCommand, 'update',
                          side_effect=KeyboardInterrupt), \
                self.assertRaises(KeyboardInterrupt):
            self.redo(ReviewCommand, [STAMP, SECOND], keys='u')
        self.assertEqual(self.snapshot(), before)

    def test_delete_refused(self):
        self.stow_new()
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, STAMP, keys='dq')
        self.assertIn("A stowed document can't be deleted here",
                      plain(self.err))

    def test_failure_at_stow(self):
        # Another file already at the new destination: the new review is
        # dropped, and the learned values never counted it
        old = self.stow_new()
        self.make(self.fixed.name, 'someone else', self.fixed.parent)
        before = self.snapshot()
        self.assert_left_alone(before, ReviewCommand, STAMP, keys='u',
                               answers=FIXED,
                               error='1 of 1 file failed to review')
        err = plain(self.err)
        self.assertIn(f'Failed to review {STAMP} (stowed at {old}): ', err)
        self.assertIn('already exists', err)
        self.assertIn(f'Left {STAMP} stowed at {old}', err)

    def test_failure_carries_on(self):
        first, second = self.stow_two()
        self.make(self.fixed.name, 'someone else', self.fixed.parent)
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed to review'):
            self.redo(ReviewCommand, [STAMP, SECOND], keys='uu',
                      answers=FIXED + ['20261004', 'amazon', 'invoice'])
        self.assertTrue(first.is_file())
        moved = self.target / '2026' / 'amazon' / '20261004-invoice.pdf'
        self.assertTrue(moved.is_file())
        self.assertFalse(second.exists())
        self.assertEqual(self.intake_names(), ['archive'])
        self.assertEqual(self.counts(), {
            'account': {'amazon': 5},
            'part': {'receipt': 1, 'invoice': 1}})

    def test_failure_at_transcribe(self):
        self.stow_new()
        before = self.snapshot()

        def transcribe(*args, **kwargs):
            raise APIError('overloaded')
        self.assert_left_alone(before, TranscribeCommand, STAMP,
                               transcribe=transcribe,
                               error='1 of 1 file failed to transcribe')

    def test_failure_at_classify(self):
        self.stow_new()
        before = self.snapshot()

        def extract(*args, **kwargs):
            raise APIError('overloaded')
        self.assert_left_alone(before, ClassifyCommand, STAMP,
                               extract=extract,
                               error='1 of 1 file failed to classify')

    def test_document_in_the_way_in_the_intake(self):
        # It can't be taken out: it fails, and the rest carry on
        first, second = self.stow_two()
        self.make(NAME, where=self.intake)
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed to stow'):
            self.redo(StowCommand, [STAMP, SECOND])
        self.assertIn(f'{NAME} already exists in the intake',
                      plain(self.err))
        self.assertTrue(first.is_file())
        self.assertTrue(second.is_file())
        self.assertEqual(self.intake_names(), [NAME, 'archive'])

    def test_failure_to_put_back_is_reported(self):
        old = self.stow_new()
        real = shutil.move

        def move(source, target):
            if Path(target) == old:
                raise OSError('read-only')
            return real(source, target)
        with patch('filez4eva.command.unstow_command.shutil.move',
                   side_effect=move), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 1 file failed to review'):
            self.redo(ReviewCommand, STAMP, keys='q')
        self.assertIn(f'Could not put {STAMP} back where it was stowed: '
                      f'could not move {self.intake / NAME} back to {old}',
                      plain(self.err))
        # Still in the intake, with its sidecar
        self.assertTrue((self.intake / NAME).is_file())
        self.assertTrue((self.intake / f'{NAME}.yml').is_file())


class TestRedoRefused(RedoTestCase):
    """AC 6: a run that can't stow a stowed document again fails it before
    it is touched"""

    def test_through_before_stow(self):
        self.stow_new()
        before = self.snapshot()
        for command_class, through in [
                (TranscribeCommand, 'transcribe'),
                (ClassifyCommand, 'classify'), (ReviewCommand, 'review')]:
            with self.subTest(through=through):
                self.assert_left_alone(
                    before, command_class, STAMP, through=through,
                    error=f'1 of 1 file failed to {command_class.name}')
                err = plain(self.err)
                self.assertIn(
                    f'Failed to {command_class.name} {STAMP} (stowed at '
                    f'{self.stowed}): it is stowed, and --through {through} '
                    'would leave it out of storage; `filez4eva unstow '
                    f'{STAMP}` takes it out of storage instead', err)

    def test_no_terminal_and_a_review_needed(self):
        self.stow_new()
        before = self.snapshot()
        for command_class in (TranscribeCommand, ClassifyCommand,
                              ReviewCommand):
            with self.subTest(command=command_class.name):
                self.assert_left_alone(
                    before, command_class, STAMP, tty=False,
                    error=f'1 of 1 file failed to {command_class.name}')
                self.assertIn(
                    'it is stowed and needs a review to be stowed again, '
                    'but there is no terminal to review it at; `filez4eva '
                    f'unstow {STAMP}` takes it out of storage instead',
                    plain(self.err))

    def test_no_terminal_stow_needs_no_review(self):
        old = self.stow_new()
        out, command, _, _, _ = self.redo(StowCommand, STAMP, tty=False)
        self.assertEqual(out, str(old))
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_refused_document_while_the_rest_carry_on(self):
        old = self.stow_new()
        self.make_document(f'{SECOND}.pdf', classify=dict(
            CLASSIFY, data=dict(zip(['date', 'account', 'part'], OTHER))))
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed to review'):
            self.redo(ReviewCommand, [STAMP, SECOND], keys='c',
                      through='review')
        self.assertTrue(old.is_file())
        self.assertEqual(self.results(self.intake / f'{SECOND}.pdf')[
            'review']['data'], dict(zip(['date', 'account', 'part'], OTHER)))


class TestRedoProblems(RedoTestCase):
    """Failures taking a document out, putting it back, and updating the
    learned values"""

    def test_in_the_intake_and_stowed_too(self):
        old = self.stow_new()
        self.make_document(NAME)
        before = self.snapshot()
        self.assert_left_alone(
            before, ReviewCommand, str(self.intake / NAME), stowed=[old],
            error=f'{NAME} is in the intake and stowed too')

    def test_failure_taking_out_is_undone(self):
        self.stow_new()
        before = self.snapshot()
        real = shutil.move
        calls = []

        def move(source, target):
            calls.append(source)
            # The transcript, after the original is out
            if len(calls) == 2:
                raise OSError('disk full')
            return real(source, target)
        with patch('filez4eva.command.unstow_command.shutil.move',
                   side_effect=move):
            self.assert_left_alone(before, ReviewCommand, STAMP,
                                   error='1 of 1 file failed to review')
        self.assertIn('Could not take it out of storage: disk full',
                      plain(self.err))

    def test_failure_to_undo_taking_out_is_reported(self):
        self.stow_new()
        real = shutil.move
        calls = []

        def move(source, target):
            calls.append(source)
            if len(calls) > 1:
                raise OSError('disk full')
            return real(source, target)
        with patch('filez4eva.command.unstow_command.shutil.move',
                   side_effect=move), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 1 file failed to review'):
            self.redo(ReviewCommand, STAMP)
        self.assertIn('and could not undo every step: disk full',
                      plain(self.err))

    def test_failure_to_put_back_the_transcript(self):
        old = self.stow_new()
        with patch.object(Path, 'write_bytes',
                          side_effect=OSError('denied')), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 1 file failed to transcribe'):
            self.redo(TranscribeCommand, STAMP, keys='q',
                      transcribe=lambda *a, **k: '# Other')
        self.assertIn(f'moved back to {old}, but could not put back its '
                      'transcript: denied', plain(self.err))
        self.assertTrue(old.is_file())

    def test_failure_to_put_back_the_sidecar(self):
        old = self.stow_new()
        with patch('filez4eva.restow.write_atomically',
                   side_effect=OSError('denied')), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 1 file failed to review'):
            self.redo(ReviewCommand, STAMP, keys='q')
        self.assertIn(f'moved back to {old}, but could not put back its '
                      'sidecar: denied', plain(self.err))

    def test_unreadable_store_is_a_warning(self):
        # The document is stowed again; the new values are still recorded
        self.stow_new()
        with patch('filez4eva.restow.read_store',
                   side_effect=ValueError('bad store')):
            out, _, _, _, _ = self.redo(ReviewCommand, STAMP, keys='u',
                                        answers=FIXED)
        self.assertEqual(out, str(self.fixed))
        self.assertIn(f'Could not take the old values of {STAMP} out of '
                      f'{values_path(self.target)}: bad store',
                      plain(self.err))
        self.assertEqual(self.counts(), {
            'account': {'amazon': 4, 'ebay': 1},
            'part': {'receipt': 1, 'invoice': 1}})

    def test_unreadable_new_review_is_a_warning(self):
        self.stow_new()
        before = values_path(self.target).read_text()
        from filez4eva import restow
        real = restow.confirmed
        calls = []

        def confirmed(*args):
            calls.append(args)
            if len(calls) == 2:
                raise Filez4EvaError('results.review must be a mapping')
            return real(*args)
        with patch('filez4eva.restow.confirmed', side_effect=confirmed):
            out, _, _, _, _ = self.redo(ReviewCommand, STAMP, keys='u',
                                        answers=FIXED)
        self.assertEqual(out, str(self.fixed))
        self.assertIn(f'Could not read the new review of {STAMP} for its '
                      'learned values', plain(self.err))
        self.assertEqual(values_path(self.target).read_text(), before)

    def test_gone_from_the_intake_is_reported(self):
        # e.g. stowed, but its sidecar couldn't be archived
        self.stow_new()

        def act(command, path):
            path.unlink()
            raise Filez4EvaError('could not archive')
        with patch.object(ReviewCommand, 'act', act), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 1 file failed to review'):
            self.redo(ReviewCommand, STAMP)
        err = plain(self.err)
        self.assertIn(f'Failed to review {STAMP}', err)
        self.assertIn(f'Could not put {STAMP} back where it was stowed: '
                      f'{self.intake / NAME} is no longer in the intake',
                      err)


class TestRedoFromApp(RedoTestCase):
    """--stowed on the command line"""

    def test_stow_stowed_from_app(self):
        old = self.stow_new()
        config = self.dir / 'config.yml'
        config.write_text(yaml.safe_dump({'filez4eva': {
            'intake': str(self.intake), 'target': str(self.target),
            'pattern': PATTERN}}))
        code = 0
        with self.patch_stream(''), self.patchout() as o, \
                self.patcherr() as e:
            try:
                Filez4EvaApp.start('--config', str(config), 'stow',
                                   '--stowed', str(old), f'{old}.md')
            except SystemExit as exit:
                code = exit.code
            o.seek(0)
            e.seek(0)
            out, err = o.read(), e.read()
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [str(old)])
        self.assertIn('Stowed 1 file', err)
        self.assertEqual(self.intake_names(), ['archive'])
