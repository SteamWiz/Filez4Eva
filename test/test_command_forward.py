"""#117: every stage command runs forward through stow, --through STAGE
stops a run early, and a run with no terminal stops before review. #131:
forward only: a stage command never runs a stage before its own"""

import hashlib
import io
from pathlib import Path
from unittest.mock import patch

from wizlib.config_handler import ConfigHandler

from filez4eva import Filez4EvaApp
from filez4eva.command import ingest_command
from filez4eva.command.classify_command import ClassifyCommand
from filez4eva.command.ingest_command import (
    IngestCommand, read_sidecar, write_sidecar)
from filez4eva.command.review_command import ReviewCommand
from filez4eva.command.stow_command import StowCommand
from filez4eva.command.transcribe_command import (
    TranscribeCommand, format_transcript)
from filez4eva.error import Filez4EvaError
from filez4eva.stage import terminal
from test import plain, run
from test.test_app import start
from test.test_command_review import (
    ANSWERS, AT, DATA, EXTRACT, SECOND, STAMP, TERMINAL, TRANSCRIBE,
    TTYIN)
from test.test_command_stow_stage import REVIEW, StowTestCase, recording


THIRD = '20261025-140307-044'

# Every field of the default cabinet, given
FLAGS = {'date': '20261002', 'field': ['account=amazon', 'part=receipt']}

# Answers at update for a second and a third document, so each one has its
# own destination
SECOND_ANSWERS = ['20261003', 'amazon', 'receipt']
THIRD_ANSWERS = ['20261004', 'amazon', 'receipt']

EVERY_STAGE = (TranscribeCommand, ClassifyCommand, ReviewCommand,
               StowCommand)


class ForwardTestCase(StowTestCase):
    """The stow test setup; run_command runs command_class through stow
    unless a test gives through, and run_ingest runs ingest"""

    def run_stage(self, command_class, path=None, **kwargs):
        """Run a stage command (through stow unless through is given)"""
        self.command_class = command_class
        kwargs.setdefault('through', None)
        try:
            return self.run_command(path, **kwargs)
        finally:
            self.command_class = StowCommand

    def run_ingest(self, path, keys='', answers=(), result=None,
                   extract=None, transcribe=None, stdin='', tty=True,
                   config=None, **vals):
        """Run ingest on a file or directory (through stow unless through
        is given), as run_command runs a stage command. Return (output,
        command, get_text mock, extract mock, transcribe mock); stderr is
        kept in self.err."""
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(**(config or self.config()))
        command = IngestCommand(app, path=str(path), **vals)
        effect = {'side_effect': extract} if extract else \
            {'return_value': result or {
                'data': DATA, 'doctype': 'receipt', 'summary': 'A receipt'}}
        teffect = {'side_effect': transcribe} if transcribe \
            else {'return_value': '# Hi'}
        answers = iter(answers)
        self.err = ''
        with patch(EXTRACT, **effect) as e, \
                patch(TRANSCRIBE, **teffect) as t, \
                patch(TTYIN, side_effect=list(keys)), \
                self.patch_stream(stdin), \
                patch(TERMINAL, return_value=tty), \
                patch.object(app.ui, 'get_text',
                             side_effect=lambda *a: next(answers)) as gt, \
                self.patchout(), self.patcherr() as err:
            try:
                out = run(command)
            finally:
                err.seek(0)
                self.err = err.read()
            return out, command, gt, e, t

    def destination(self, date):
        return self.target / date[:4] / 'amazon' / f'{date}-receipt.pdf'


class TestIngestForward(ForwardTestCase):
    """AC 1, 6: ingest takes new files all the way to stow, with the later
    stages' options"""

    def test_file_goes_through_stow(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, t = self.run_ingest(source, keys='c')
        # The extension is lower case in the intake, and so stowed
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(out, str(self.stowed))
        self.assertFalse(source.exists())
        self.assertTrue(self.stowed.is_file())
        self.assertEqual(self.intake_names(), ['archive'])
        self.assertEqual(command.status,
                         'Ingested 1 file | Transcribed 1 file | '
                         'Classified 1 file | Reviewed 1 file | '
                         'Stowed 1 file')
        err = plain(self.err)
        for line in [f'Ingesting {source}',
                     f'Transcribing {STAMP}.pdf (Scan 1.PDF)',
                     f'Classifying {STAMP}.pdf (Scan 1.PDF)',
                     f'Reviewing {STAMP}.pdf (Scan 1.PDF)',
                     f'Stowed to {self.stowed}']:
            self.assertIn(line, err)

    def test_directory_order_of_work(self):
        # As `stow ~/Scans` did: ingest all, transcribe in one batch, then
        # one document at a time through classify, review and stow
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        self.make('c.pdf', content='third')
        calls = []
        with recording(calls, TranscribeCommand), \
                recording(calls, ClassifyCommand), \
                recording(calls, ReviewCommand), \
                recording(calls, StowCommand):
            out, command, _, _, _ = self.run_ingest(
                self.source, keys='cuu',
                answers=SECOND_ANSWERS + THIRD_ANSWERS)
        documents = [f'{STAMP}.pdf', f'{SECOND}.pdf', f'{THIRD}.pdf']
        self.assertEqual(calls, [('transcribe', d) for d in documents] + [
            (stage, d) for d in documents
            for stage in ['classify', 'review', 'stow']])
        self.assertEqual(out.splitlines(), [
            str(self.destination(date))
            for date in ['20261002', '20261003', '20261004']])
        self.assertEqual(command.status,
                         'Ingested 3 files | Transcribed 3 files | '
                         'Classified 3 files | Reviewed 3 files | '
                         'Stowed 3 files')

    def test_already_ingested_counted(self):
        self.make_document(classify=None, transcript=None)
        source = self.make('Scan 2.pdf', content='second')
        moved = self.intake / 'Scan 2.pdf'
        source.rename(moved)
        out, command, _, _, _ = self.run_ingest(self.intake, keys='c')
        self.assertEqual(out, str(self.stowed))
        # The document already in the intake is left alone
        self.assertTrue((self.intake / f'{STAMP}.pdf').is_file())
        self.assertEqual(command.status,
                         'Ingested 1 file | Already ingested 1 file | '
                         'Transcribed 1 file | Classified 1 file | '
                         'Reviewed 1 file | Stowed 1 file')

    def test_through_ingest_just_ingests(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, t = self.run_ingest(source, through='ingest')
        t.assert_not_called()
        e.assert_not_called()
        self.assertEqual(out, str(self.intake / f'{STAMP}.pdf'))
        self.assertEqual(command.status, 'Ingested')
        self.assertIsNone(command.runner)

    def test_through_transcribe_prints_the_transcripts(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, _ = self.run_ingest(source,
                                                through='transcribe')
        e.assert_not_called()
        self.assertEqual(out, f'{self.intake / STAMP}.pdf.md')
        self.assertEqual(command.status,
                         'Ingested 1 file | Transcribed 1 file')

    def test_through_classify_is_the_unattended_batch(self):
        # AC 4: `ingest --through classify ~/Scans`
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        out, command, gt, e, _ = self.run_ingest(
            self.source, through='classify', cabinet='default', tty=False)
        gt.assert_not_called()
        self.assertEqual(e.call_count, 2)
        self.assertEqual(out.splitlines(), [
            str(self.intake / f'{STAMP}.pdf'),
            str(self.intake / f'{SECOND}.pdf')])
        self.assertNotIn('Stopped before review', self.err)
        self.assertEqual(command.status,
                         'Ingested 2 files | Transcribed 2 files | '
                         'Classified 2 files')
        for name in [STAMP, SECOND]:
            results = self.results(self.intake / f'{name}.pdf')
            self.assertIn('classify', results)
            self.assertNotIn('review', results)
        # review then reviews and stows them
        out, command, _, e, _ = self.run_stage(
            ReviewCommand, keys='cu', answers=SECOND_ANSWERS)
        e.assert_not_called()
        self.assertEqual(command.status, 'Reviewed 2 files | Stowed 2 files')
        self.assertEqual(self.intake_names(), ['archive'])

    def test_manual(self):
        # AC 6: `ingest --manual -c accounts ~/Desktop/bill.pdf`
        source = self.make('bill.pdf')
        out, command, gt, _, _ = self.run_ingest(
            source, manual=True, cabinet='default', keys='c',
            answers=ANSWERS, extract=AssertionError,
            transcribe=AssertionError)
        self.assertEqual([c.args[0] for c in gt.call_args_list],
                         ['Date: ', 'Account: ', 'Part: '])
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status,
                         'Ingested 1 file | Reviewed 1 file | Stowed 1 file')
        self.assertNotIn('transcribe', self.archived())

    def test_complete_given_data(self):
        # The scripted single-file stow: just the destination, no model
        # call and no prompt
        source = self.make('bill.pdf')
        out, command, gt, e, _ = self.run_ingest(source, **FLAGS)
        gt.assert_not_called()
        e.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status,
                         'Ingested 1 file | Transcribed 1 file | '
                         'Given 1 file | Stowed 1 file')
        self.assertTrue(self.archived()['review']['input'])

    def test_given_data_for_classify(self):
        source = self.make('bill.pdf')
        _, _, _, e, _ = self.run_ingest(source, date='20261002', keys='c')
        self.assertIn('Already given for this document',
                      e.call_args.kwargs['instructions'])
        self.assertEqual(self.archived()['given']['data'],
                         {'date': '20261002'})

    def test_stdin_stays_the_source_metadata(self):
        # AC 6: a given-data record on stdin isn't given data on ingest
        source = self.make('bill.pdf')
        stdin = 'cabinet: nope\ndata:\n  part: x\n'
        out, command, _, e, _ = self.run_ingest(source, stdin=stdin,
                                                keys='c')
        e.assert_called_once()
        self.assertEqual(out, str(self.stowed))
        results = self.archived()
        self.assertEqual(results['ingest']['source'],
                         {'cabinet': 'nope', 'data': {'part': 'x'}})
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'default'})

    def test_options_checked_before_anything_moves(self):
        source = self.make('bill.pdf')
        for vals, message in [
                ({'cabinet': 'nope'}, 'Unknown cabinet nope'),
                ({'date': '2026'}, 'YYYYMMDD'),
                ({'field': ['part']}, '--field must be NAME=VALUE'),
                ({'manual': True, 'through': 'classify'},
                 '--manual files documents by hand at review')]:
            with self.subTest(vals=vals):
                with self.assertRaisesRegex(Filez4EvaError, message):
                    self.run_ingest(source, **vals)
                self.assertTrue(source.is_file())
        self.assertFalse(any(self.intake.iterdir()))

    def test_options_from_the_app(self):
        source = self.make('bill.pdf')
        config = self.dir / 'config.yml'
        config.write_text(
            f"filez4eva:\n  intake: {self.intake}\n  target: {self.target}\n"
            "  pattern: '{date.year}/{account}/{date}-{part}'\n")
        with self.patchout() as o, self.patcherr(), \
                patch(TRANSCRIBE, return_value='# Hi'), \
                patch(EXTRACT) as e:
            Filez4EvaApp.start(
                '--config', str(config), 'ingest', '-c', 'default', '-d',
                '20261002', '-f', 'account=amazon', '-f', 'part=receipt',
                str(source))
        e.assert_not_called()
        o.seek(0)
        self.assertEqual(o.read().strip(), str(self.stowed))

    def test_quit_ends_the_run(self):
        # AC 8: each document keeps the stages it finished
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        out, command, _, _, _ = self.run_ingest(self.source, keys='q')
        self.assertEqual(out, '')
        self.assertEqual(command.status,
                         'Ingested 2 files | Transcribed 2 files | '
                         'Classified 1 file | Quit')
        first = self.results(self.intake / f'{STAMP}.pdf')
        self.assertIn('classify', first)
        self.assertNotIn('review', first)
        second = self.results(self.intake / f'{SECOND}.pdf')
        self.assertIn('transcribe', second)
        self.assertNotIn('given', second)

    def test_skip_moves_on(self):
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        out, command, _, _, _ = self.run_ingest(self.source, keys='xc')
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status,
                         'Ingested 2 files | Transcribed 2 files | '
                         'Classified 2 files | Reviewed 1 file | '
                         'Stowed 1 file | Skipped 1 file')
        self.assertTrue((self.intake / f'{STAMP}.pdf').is_file())

    def test_failure_drops_out_and_the_run_carries_on(self):
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        results = iter([Filez4EvaError('boom'),
                        {'data': DATA, 'doctype': 'receipt',
                         'summary': 'A receipt'}])

        def extract(*args, **kwargs):
            value = next(results)
            if isinstance(value, Exception):
                raise value
            return value
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            self.run_ingest(self.source, keys='c', extract=extract)
        # #131: the message names the stage that failed
        self.assertIn(f'Failed to classify {self.intake / STAMP}.pdf: boom',
                      self.err)
        self.assertNotIn('Failed to ingest', self.err)
        self.assertEqual(list(self.results(self.intake / f'{STAMP}.pdf')),
                         ['ingest', 'transcribe', 'given'])
        self.assertTrue(self.stowed.is_file())

    def test_ingest_failure_counted_with_the_rest(self):
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        real = ingest_command.ingest_file

        def ingest_file(path, *args):
            if path.name == 'a.pdf':
                raise OSError('locked')
            return real(path, *args)
        with patch.object(ingest_command, 'ingest_file', ingest_file), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 2 files failed'):
            self.run_ingest(self.source, keys='c')
        self.assertIn(f"Failed to ingest {self.source / 'a.pdf'}: locked",
                      self.err)
        self.assertTrue((self.source / 'a.pdf').is_file())
        self.assertTrue(self.stowed.is_file())

    def test_ingest_failure_with_nothing_ingested(self):
        self.make('a.pdf')
        with patch.object(ingest_command, 'ingest_file',
                          side_effect=OSError('locked')), \
                self.assertRaisesRegex(Filez4EvaError,
                                       '1 of 1 file failed to ingest'):
            self.run_ingest(self.source)

    def test_nothing_new(self):
        _, command, _, _, _ = self.run_ingest(self.source)
        self.assertEqual(command.status, 'No files to ingest')


class TestStageCommandsForward(ForwardTestCase):
    """AC 1, 3: each stage command runs its stage and every later one, on
    the documents in the intake that haven't had its stage yet"""

    def test_transcribe_runs_through_stow(self):
        self.make_document(classify=None, transcript=None)
        out, command, _, e, t = self.run_stage(TranscribeCommand, keys='c')
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status,
                         'Transcribed 1 file | Classified 1 file | '
                         'Reviewed 1 file | Stowed 1 file')

    def test_classify_runs_through_stow(self):
        self.make_document(classify=None)
        out, command, _, e, t = self.run_stage(ClassifyCommand, keys='c')
        t.assert_not_called()
        e.assert_called_once()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status,
                         'Classified 1 file | Reviewed 1 file | '
                         'Stowed 1 file')

    def test_review_runs_through_stow(self):
        self.make_document()
        out, command, _, _, _ = self.run_stage(ReviewCommand, keys='c')
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')

    def test_only_documents_at_the_stage(self):
        # #131 AC 1: only documents at the command's stage that haven't had
        # it yet (review also re-opens a review still in the intake)
        ingested = self.make_document(f'{THIRD}.pdf', classify=None,
                                      transcript=None)
        transcribed = self.make_document(f'{SECOND}.pdf', classify=None)
        classified = self.make_document()
        reviewed = self.make_document('20261025-140307-045.pdf',
                                      review=REVIEW)
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(**self.config())
        for command_class, chosen in [
                (TranscribeCommand, [ingested]),
                (ClassifyCommand, [transcribed]),
                (ReviewCommand, [classified, reviewed]),
                (StowCommand, [reviewed])]:
            with self.subTest(command=command_class.name):
                command = command_class(app)
                command.prepare()
                command.by_hand = set()
                todo, _ = command.select(self.intake)
                self.assertEqual(todo, chosen)

    def test_earlier_stages_never_run(self):
        # #131 AC 1: classify, review and stow with no IDs leave documents
        # that haven't reached their stage alone, one whose transcription
        # failed included
        failed = self.make_document(f'{THIRD}.pdf', classify=None,
                                    transcript=None)
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_stage(TranscribeCommand, transcribe=Filez4EvaError(
                'Transcription failed: nope'))
        self.assertIn(f'Failed to transcribe {failed}: Transcription '
                      'failed: nope', self.err)
        transcribed = self.make_document(f'{SECOND}.pdf', classify=None)
        befores = {document: Path(f'{document}.yml').read_text()
                   for document in [failed, transcribed]}
        for command_class in [ReviewCommand, StowCommand]:
            with self.subTest(command=command_class.name):
                out, command, gt, e, t = self.run_stage(
                    command_class, transcribe=AssertionError,
                    extract=AssertionError)
                t.assert_not_called()
                e.assert_not_called()
                gt.assert_not_called()
                self.assertEqual(out, '')
                self.assertEqual(
                    command.status, f'Nothing to {command_class.name} '
                    '(2 files at an earlier stage)')
                for document, before in befores.items():
                    self.assertEqual(Path(f'{document}.yml').read_text(),
                                     before)
        # Classify takes just the transcribed one (stopped before review)
        out, command, gt, e, t = self.run_stage(
            ClassifyCommand, transcribe=AssertionError, tty=False)
        t.assert_not_called()
        e.assert_called_once()
        self.assertNotIn('Transcribing', self.err)
        self.assertIn(f'Classifying {transcribed.name}', self.err)
        self.assertEqual(command.status, 'Classified 1 file')
        self.assertEqual(Path(f'{failed}.yml').read_text(), befores[failed])

    def test_review_reopens_a_document_that_failed_to_stow(self):
        # #131 AC 2: a reviewed document still in the intake (its stow
        # failed) is reviewed again, then stowed; the old review is kept
        # until the new one is saved
        reviewed = self.make_document(review=REVIEW)
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_stage(StowCommand)
        self.assertIn(f'Failed to stow {reviewed}: File already exists',
                      self.err)
        before = Path(f'{reviewed}.yml').read_text()
        other = self.make_document(f'{SECOND}.pdf', classify=None)
        # Quit: the old review stays
        _, command, _, _, _ = self.run_stage(ReviewCommand, keys='q')
        self.assertEqual(command.status, 'Quit')
        self.assertEqual(Path(f'{reviewed}.yml').read_text(), before)
        out, command, _, e, t = self.run_stage(
            ReviewCommand, keys='u', answers=SECOND_ANSWERS)
        e.assert_not_called()
        t.assert_not_called()
        self.assertIn(f'Reviewing {reviewed.name}', self.err)
        self.assertEqual(out, str(self.destination('20261003')))
        self.assertFalse(reviewed.exists())
        self.assertEqual(self.archived()['review']['data']['date'],
                         '20261003')
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        # Left alone: not classified yet
        self.assertEqual(list(self.results(other)),
                         ['ingest', 'transcribe'])

    def test_review_reopens_a_review_with_no_classify_by_hand(self):
        # Reviewed by hand (or from given data): nothing classified to
        # propose, so it is reviewed as under --manual (blank prompts, or
        # the given values), and nothing is transcribed or classified
        document = self.make_document(transcript=None, classify=None,
                                      review=REVIEW)
        out, command, gt, e, t = self.run_stage(
            ReviewCommand, keys='c', answers=ANSWERS)
        t.assert_not_called()
        e.assert_not_called()
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assertFalse(document.exists())

    def test_most_advanced_first(self):
        transcribed = self.make_document(classify=None)
        classified = self.make_document(f'{SECOND}.pdf')
        calls = []
        with recording(calls, ClassifyCommand), \
                recording(calls, ReviewCommand), \
                recording(calls, StowCommand):
            self.run_stage(ClassifyCommand, keys='cu',
                           answers=SECOND_ANSWERS)
        # Only the transcribed one lacked classify
        self.assertEqual(calls, [('classify', transcribed.name),
                                 ('review', transcribed.name),
                                 ('stow', transcribed.name)])
        self.assertIn('classify', self.results(classified))

    def test_nothing_to_do(self):
        self.make_document(review=REVIEW)
        _, command, _, _, _ = self.run_stage(ClassifyCommand)
        self.assertEqual(command.status,
                         'Nothing to classify (1 file already classified)')
        self.make_document(f'{SECOND}.pdf', classify=None, transcript=None)
        _, command, _, _, _ = self.run_stage(ClassifyCommand)
        self.assertEqual(command.status, 'Nothing to classify (1 file '
                         'already classified, 1 file at an earlier stage)')

    def test_empty_intake(self):
        for command_class in EVERY_STAGE:
            with self.subTest(command=command_class.name):
                _, command, _, _, _ = self.run_stage(command_class)
                self.assertEqual(command.status, f'Nothing to '
                                 f'{command_class.name}: the intake is '
                                 'empty')

    def test_unsupported_file_type_is_filed_by_hand(self):
        # A run of transcribe that goes on to review files a .docx by hand
        document = self.intake / f'{STAMP}.docx'
        document.write_bytes(b'PK\x03\x04\x00\xff\x00')
        write_sidecar(document, {'results': {'ingest': {
            'at': AT, 'original-name': 'letter.docx', 'source': {}}}})
        out, command, _, e, t = self.run_stage(
            TranscribeCommand, keys='c', answers=ANSWERS,
            extract=AssertionError)
        self.assertIn("Can't transcribe", self.err)
        self.assertEqual(out, str(self.stowed.with_suffix('.docx')))
        t.assert_not_called()
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')


class TestNamedDocumentsAgain(ForwardTestCase):
    """AC 2: a document named by ID carries on from the named stage, which
    is done again if it's done"""

    def reviewed(self, **kwargs):
        return self.make_document(review=dict(REVIEW, data=dict(
            DATA, part='old')), **kwargs)

    def test_transcribe_id_transcribes_again(self):
        document = self.reviewed()
        # The transcript matches the file: transcribed again all the same
        before = Path(f'{document}.md').read_text()
        out, command, _, e, t = self.run_stage(
            TranscribeCommand, STAMP, keys='c', transcribe=None)
        t.assert_called_once()
        e.assert_called_once()
        self.assertNotEqual(Path(f'{self.stowed}.md').read_text(), before)
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.archived()['review']['data'], DATA)
        self.assertEqual(command.status,
                         'Transcribed 1 file | Classified 1 file | '
                         'Reviewed 1 file | Stowed 1 file')

    def test_transcribe_id_through_transcribe(self):
        document = self.reviewed()
        out, command, _, e, t = self.run_stage(
            TranscribeCommand, STAMP, through='transcribe')
        t.assert_called_once()
        e.assert_not_called()
        self.assertEqual(out, f'{document}.md')
        self.assertEqual(self.results(document)['review']['data']['part'],
                         'old')
        self.assertEqual(command.status, 'Transcribed 1 file')

    def test_transcribe_id_on_a_manual_review(self):
        # Never transcribed, but past transcribe: all of it again
        document = self.make_document(transcript=None, classify=None,
                                      review=REVIEW)
        _, command, _, e, t = self.run_stage(TranscribeCommand,
                                             document.name, keys='c')
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(command.status,
                         'Transcribed 1 file | Classified 1 file | '
                         'Reviewed 1 file | Stowed 1 file')

    def test_transcribe_id_never_classified_is_given_a_cabinet(self):
        # Transcribed but never classified (e.g. after --through
        # transcribe): no cabinet saved, so it is given one as without an ID
        document = self.make_document(classify=None)
        out, command, _, e, t = self.run_stage(TranscribeCommand,
                                               document.name, keys='c')
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.archived()['given']['cabinet'], 'default')
        self.assertEqual(command.status,
                         'Transcribed 1 file | Classified 1 file | '
                         'Reviewed 1 file | Stowed 1 file')

    def test_transcribe_id_never_classified_with_given_data(self):
        # The run's given data counts for it too
        document = self.make_document(classify=None)
        out, command, _, e, t = self.run_stage(
            TranscribeCommand, document.name, cabinet='default', **FLAGS)
        t.assert_called_once()
        e.assert_not_called()
        self.assertEqual(out, str(self.destination(FLAGS['date'])))
        self.assertTrue(self.archived()['review']['input'])

    def test_classify_id_classifies_again(self):
        # With its saved cabinet (no prompt) and given data
        document = self.reviewed()
        data = read_sidecar(document)
        data['results']['given'] = {'at': AT, 'cabinet': 'memories',
                                    'data': {'part': 'cake'}}
        data['results']['review'] = dict(
            REVIEW, cabinet='memories',
            data={'date': '20261001', 'event': 'old', 'part': 'cake'})
        write_sidecar(document, data)
        result = {'data': {'date': '20261002', 'event': 'grandma-bday'},
                  'doctype': 'receipt', 'summary': 'A cake'}
        out, command, gt, e, t = self.run_stage(
            ClassifyCommand, document.name, keys='c', result=result,
            config=self.memories_cabinets())
        t.assert_not_called()
        e.assert_called_once()
        self.assertIn('Already given for this document (not asked for):\n'
                      '- part: cake', e.call_args.kwargs['instructions'])
        self.assertIn('"memories"', e.call_args.kwargs['instructions'])
        gt.assert_not_called()
        self.assertEqual(Path(out), self.memories / '2026' / 'grandma-bday' /
                         '20261002-cake.pdf')
        self.assertEqual(command.status,
                         'Classified 1 file | Reviewed 1 file | '
                         'Stowed 1 file')

    def test_classify_id_through_classify(self):
        document = self.reviewed()
        before = self.results(document)['review']
        out, command, _, e, _ = self.run_stage(
            ClassifyCommand, STAMP, through='classify',
            result={'data': dict(DATA, part='new'), 'doctype': 'receipt',
                    'summary': 'New'})
        e.assert_called_once()
        self.assertEqual(out, str(document))
        results = self.results(document)
        self.assertEqual(results['classify']['data']['part'], 'new')
        # The old review is kept until a new one is saved
        self.assertEqual(results['review'], before)

    def test_classify_id_with_complete_given_data_shows_the_menu(self):
        # Done again: never recorded straight from the given data
        document = self.make_document(classify=None)
        self.run_stage(ClassifyCommand, document.name, through='review',
                       **FLAGS)
        self.assertTrue(self.results(document)['review']['input'])
        _, command, _, e, _ = self.run_stage(
            ClassifyCommand, document.name, keys='c', **FLAGS)
        e.assert_called_once()
        self.assertIn('(c)onfirm', self.err)
        self.assertNotIn('input', self.archived()['review'])
        self.assertEqual(command.status,
                         'Classified 1 file | Reviewed 1 file | '
                         'Stowed 1 file')

    def test_review_id_reopens_and_stows(self):
        document = self.reviewed()
        out, command, _, e, t = self.run_stage(ReviewCommand, document.name,
                                               keys='c')
        e.assert_not_called()
        t.assert_not_called()
        self.assertIn('Part: receipt', self.err)
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.archived()['review']['data'], DATA)
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')

    def test_named_document_not_at_the_stage_fails(self):
        # #131 AC 3: named, a document that hasn't reached the stage fails
        # untouched, naming the stage it needs next and the command; the
        # run carries on with the others
        ingested = self.make_document(f'{THIRD}.pdf', classify=None,
                                      transcript=None)
        transcribed = self.make_document(f'{SECOND}.pdf', classify=None)
        classified = self.make_document()
        befores = {document: Path(f'{document}.yml').read_text()
                   for document in [ingested, transcribed, classified]}
        for command_class, document, message in [
                (ClassifyCommand, ingested,
                 f'Not transcribed yet: run filez4eva transcribe {THIRD}'),
                (ReviewCommand, ingested,
                 f'Not transcribed yet: run filez4eva transcribe {THIRD}'),
                (ReviewCommand, transcribed,
                 f'Not classified yet: run filez4eva classify {SECOND}'),
                (StowCommand, transcribed,
                 f'Not classified yet: run filez4eva classify {SECOND}'),
                (StowCommand, classified,
                 f'Not reviewed yet: run filez4eva review {STAMP}')]:
            with self.subTest(command=command_class.name,
                              document=document.name):
                with self.assertRaisesRegex(Filez4EvaError,
                                            '1 of 1 file failed'):
                    self.run_stage(command_class, document.name,
                                   transcribe=AssertionError,
                                   extract=AssertionError)
                self.assertIn(f'Failed to {command_class.name} {document}: '
                              f'{message}', self.err)
                self.assertEqual(Path(f'{document}.yml').read_text(),
                                 befores[document])

    def test_named_document_not_at_the_stage_the_run_carries_on(self):
        unreviewed = self.make_document()
        reviewed = self.make_document(
            f'{SECOND}.pdf',
            review=dict(REVIEW, data=dict(DATA, date='20261003')))
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            self.run_stage(StowCommand, [unreviewed.name, reviewed.name])
        self.assertIn(f'Failed to stow {unreviewed}: Not reviewed yet: run '
                      f'filez4eva review {STAMP}', self.err)
        self.assertNotIn('(c)onfirm', self.err)
        self.assertTrue(self.destination('20261003').is_file())
        self.assertNotIn('review', self.results(unreviewed))

    def test_named_document_with_a_bad_sidecar_fails_in_its_turn(self):
        document = self.make_document()
        Path(f'{document}.yml').write_text('- a list')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_stage(ReviewCommand, document.name)
        self.assertIn(f'Failed to review {document}: Sidecar', self.err)

    def test_given_data_conflict_named_over_the_stage(self):
        # Complete given data stands in for review; when it conflicts
        # with the document, that is the failure (at review, where the
        # record would be made), not a missing stage
        document = self.make_document()
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_stage(StowCommand, document.name, date='20261002',
                           field=['account=other', 'part=receipt'])
        self.assertIn(f'Failed to review {document}: Account other given, '
                      f'but {document.name} is already classified with '
                      'account amazon', self.err)
        self.assertNotIn('review', self.results(document))

    def test_an_earlier_stage_never_runs_in_the_cycle(self):
        # Defensive: a document that isn't at the stage by the time the
        # cycle gets to it fails, with nothing run on it
        document = self.make_document(classify=None)
        with patch.object(StowCommand, 'needs', return_value=None), \
                self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_stage(StowCommand, extract=AssertionError)
        self.assertIn(f'Failed to stow {document}: Not classified yet: '
                      f'run filez4eva classify {STAMP}', self.err)
        self.assertEqual(list(self.results(document)),
                         ['ingest', 'transcribe'])

    def test_review_id_quit_keeps_the_old_review(self):
        document = self.reviewed()
        before = Path(f'{document}.yml').read_text()
        _, command, _, _, _ = self.run_stage(ReviewCommand, document.name,
                                             keys='q')
        self.assertEqual(command.status, 'Quit')
        self.assertEqual(Path(f'{document}.yml').read_text(), before)


class TestThrough(ForwardTestCase):
    """AC 4: --through STAGE stops each document after STAGE"""

    def test_classify_through_classify(self):
        document = self.make_document(classify=None)
        out, command, gt, e, _ = self.run_stage(ClassifyCommand,
                                                through='classify')
        e.assert_called_once()
        gt.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(command.status, 'Classified 1 file')
        self.assertNotIn('review', self.results(document))

    def test_transcribe_through_review(self):
        document = self.make_document(classify=None, transcript=None)
        out, command, _, _, _ = self.run_stage(
            TranscribeCommand, through='review', keys='c')
        self.assertEqual(out, str(document))
        self.assertEqual(command.status,
                         'Transcribed 1 file | Classified 1 file | '
                         'Reviewed 1 file')
        self.assertTrue(document.is_file())

    def test_through_review_with_complete_given_data(self):
        document = self.make_document(classify=None)
        out, command, _, _, _ = self.run_stage(
            ClassifyCommand, through='review', **FLAGS)
        self.assertEqual(out, str(document))
        self.assertEqual(command.status, 'Given 1 file')

    def test_a_stage_before_the_command_is_an_error(self):
        document = self.make_document(classify=None, transcript=None)
        before = Path(f'{document}.yml').read_text()
        for command_class, through in [
                (ClassifyCommand, 'transcribe'), (ReviewCommand, 'classify'),
                (StowCommand, 'ingest'), (StowCommand, 'review'),
                (TranscribeCommand, 'ingest')]:
            with self.subTest(command=command_class.name, through=through):
                with self.assertRaisesRegex(
                        Filez4EvaError, f'--through {through} comes before '
                        f'{command_class.stage}; use one of: '):
                    self.run_stage(command_class, through=through,
                                   extract=AssertionError,
                                   transcribe=AssertionError)
        self.assertEqual(Path(f'{document}.yml').read_text(), before)

    def test_from_the_app(self):
        _, err, code = start('review', '--through', 'classify')
        self.assertEqual(code, 1)
        self.assertIn('--through classify comes before review; use one '
                      'of: review, stow', err)
        _, err, code = start('stow', '--through', 'nope')
        # WizLib 5: a usage error exits with status 2
        self.assertEqual(code, 2)
        self.assertIn('nope', err)


class TestNoTerminal(ForwardTestCase):
    """AC 5: a run that can't prompt stops before review"""

    def test_stops_before_review(self):
        first = self.make_document(classify=None)
        second = self.make_document(f'{SECOND}.pdf', classify=None)
        before = Path(f'{second}.yml').read_text()
        out, command, gt, e, _ = self.run_stage(ClassifyCommand, tty=False)
        self.assertEqual(e.call_count, 2)
        gt.assert_not_called()
        self.assertEqual(out, '')
        self.assertNotEqual(Path(f'{second}.yml').read_text(), before)
        for document in [first, second]:
            results = self.results(document)
            self.assertIn('classify', results)
            self.assertNotIn('review', results)
        self.assertIn('Stopped before review: 2 files (no terminal); run '
                      'filez4eva review', plain(self.err))
        self.assertNotIn('(c)onfirm', self.err)
        self.assertEqual(command.status, 'Classified 2 files')

    def test_review_with_nothing_else_to_do(self):
        document = self.make_document()
        before = Path(f'{document}.yml').read_text()
        out, command, _, _, _ = self.run_stage(ReviewCommand, tty=False)
        self.assertEqual(out, '')
        self.assertEqual(command.status, '')
        self.assertIn('Stopped before review: 1 file (no terminal)',
                      self.err)
        self.assertEqual(Path(f'{document}.yml').read_text(), before)

    def test_complete_given_data_still_stows(self):
        self.make_document(classify=None)
        partial = self.make_document(f'{SECOND}.pdf', classify=None,
                                     review=None)
        data = read_sidecar(partial)
        data['results']['given'] = {'at': AT, 'cabinet': 'default',
                                    'data': {'account': 'other'}}
        write_sidecar(partial, data)
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            # The second has another account given: it conflicts
            self.run_stage(StowCommand, tty=False, **FLAGS)
        self.assertTrue(self.stowed.is_file())

    def test_complete_given_data_from_ingest(self):
        source = self.make('bill.pdf')
        out, command, _, _, _ = self.run_ingest(source, tty=False, **FLAGS)
        self.assertEqual(out, str(self.stowed))
        self.assertNotIn('Stopped before review', self.err)

    def test_partial_given_data_stops(self):
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        out, command, _, _, _ = self.run_ingest(self.source, tty=False,
                                                date='20261002')
        self.assertEqual(out, '')
        self.assertIn('Stopped before review: 2 files (no terminal); run '
                      'filez4eva review', plain(self.err))
        self.assertEqual(command.status,
                         'Ingested 2 files | Transcribed 2 files | '
                         'Classified 2 files')

    def test_terminal(self):
        # stdin is a terminal; a record piped on stdin doesn't count
        # against it once WizLib has reopened stdin from the terminal
        class Stream(io.StringIO):
            def __init__(self, tty):
                super().__init__()
                self.tty = tty

            def isatty(self):
                return self.tty
        for stream, expected in [(Stream(True), True),
                                 (Stream(False), False), (None, False)]:
            with self.subTest(expected=expected, stream=stream):
                with patch('sys.stdin', stream):
                    self.assertEqual(terminal(), expected)
        closed = io.StringIO()
        closed.close()
        with patch('sys.stdin', closed):
            self.assertFalse(terminal())

    def test_given_data_on_stdin_with_a_terminal(self):
        # A record on stdin, and a terminal for the prompts: reviewed
        document = self.make_document()
        out, command, _, _, _ = self.run_stage(
            ReviewCommand, document.name, keys='c', tty=True,
            stdin='data:\n  date: 20261002\n')
        self.assertIn('(c)onfirm', self.err)
        self.assertEqual(out, str(self.stowed))


class TestRemovedOptions(ForwardTestCase):
    """AC 7: review --again and --only are gone"""

    def test_unknown_options(self):
        for name, option in [('review', '--again'), ('stow', '--only'),
                             ('ingest', '--only')]:
            with self.subTest(name=name, option=option):
                _, err, code = start(name, option, STAMP)
                # WizLib 5: a usage error exits with status 2
                self.assertEqual(code, 2)
                self.assertIn(f'unrecognized arguments: {option}', err)


class TestDoneTranscriptCache(ForwardTestCase):
    """A document named to be transcribed again gets a new model call, but
    one with no transcript recorded reuses a matching one (the cache)"""

    def test_cache_still_used_for_new_documents(self):
        document = self.make_document(classify=None, transcript=None)
        sha = hashlib.sha256(document.read_bytes()).hexdigest()
        Path(f'{document}.md').write_text(format_transcript(
            document.name, sha, 'm', AT, '# Cached'))
        _, _, _, _, t = self.run_stage(TranscribeCommand,
                                       through='transcribe')
        t.assert_not_called()
        self.assertEqual(self.results(document)['transcribe']['model'], 'm')


class TestHelpers(ForwardTestCase):
    """Corners of the helpers the forward runs share"""

    def test_known_cabinet(self):
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(**self.memories_cabinets())
        command = ClassifyCommand(app)
        command.check_settings()
        self.assertEqual(command.known_cabinet(
            {'given': {'cabinet': 'accounts'}}), 'accounts')
        self.assertIsNone(command.known_cabinet({}))
        command.cabinet = 'memories'
        self.assertEqual(command.known_cabinet({}), 'memories')

    def test_blank_needs_a_saved_cabinet(self):
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(**self.config())
        with self.assertRaisesRegex(Filez4EvaError, 'No cabinet saved'):
            ReviewCommand(app).blank({})

    def test_empty_classify_block_means_the_default_model(self):
        from filez4eva.command.classify_command import (
            DEFAULT_MODEL, classify_model)

        class Config:
            def get(self, key):
                raise TypeError(key)
        self.assertEqual(classify_model(Config()), DEFAULT_MODEL)
