from datetime import date, datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from unittest.mock import patch

import yaml
from kwark.ai import APIError
from wizlib.config_handler import ConfigHandler
from wizlib.test_case import WizLibTestCase

from filez4eva import Filez4EvaApp
from filez4eva.command.ingest_command import read_sidecar, write_sidecar
from filez4eva.command.review_command import ReviewCommand
from filez4eva.command.transcribe_command import format_transcript
from filez4eva.error import Filez4EvaError
from filez4eva.fields import values_path
from test import documents, ingest, new_documents, run, stage_command


EXTRACT = 'filez4eva.command.classify_command.extract'
TRANSCRIBE = 'filez4eva.command.transcribe_command.transcribe'
NOW = 'filez4eva.command.ingest_command.now'
TTYIN = 'wizlib.io.ttyin'
RUN = 'filez4eva.command.review_command.run'
TERMINAL = 'filez4eva.stage.terminal'

CLOCK = datetime(2026, 10, 25, 14, 3, 7, 42000,
                 tzinfo=timezone(timedelta(hours=-7)))
AT = '2026-10-25T14:03:07-07:00'
STAMP = '20261025-140307-042'
SECOND = '20261025-140307-043'

PATTERN = '{date.year}/{account}/{date}-{part}'

DATA = {'date': '20261002', 'account': 'amazon', 'part': 'receipt'}

RESULT = {'data': DATA, 'doctype': 'receipt',
          'summary': 'Amazon.ca order receipt for a USB hub'}

CLASSIFY = {'at': AT, 'model': 'claude-haiku-4-5', 'doctype': 'receipt',
            'summary': 'Amazon.ca order receipt for a USB hub',
            'data': DATA}

# results.classify as written before results.given (#72): it held the
# cabinet
OLD_CLASSIFY = dict(CLASSIFY, cabinet='default')

ANSWERS = ['20261002', 'amazon', 'receipt']


def write_store(target, store):
    path = values_path(Path(target))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(store))


class ReviewTestCase(WizLibTestCase):
    """A temporary intake (also set in FILEZ4EVA_INTAKE, so nothing ever
    touches the real one), a source directory, a cabinet target with
    learned values, and a frozen clock"""

    # The stage command run_command runs
    command_class = ReviewCommand

    def setUp(self):
        super().setUp()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.intake = self.dir / 'intake'
        self.intake.mkdir()
        self.source = self.dir / 'in'
        self.source.mkdir()
        self.target = self.dir / 'target'
        write_store(self.target, {'account': {'amazon': {'count': 3}}})
        self.memories = self.dir / 'memories'
        write_store(self.memories, {'event': {'grandma-bday': {'count': 2}}})
        for patcher in [patch(NOW, return_value=CLOCK),
                        patch.dict(os.environ,
                                   {'FILEZ4EVA_INTAKE': str(self.intake)})]:
            patcher.start()
            self.addCleanup(patcher.stop)
        for name in ['FILEZ4EVA_CLASSIFY_MODEL', 'FILEZ4EVA_ANTHROPIC_KEY',
                     'FILEZ4EVA_TRANSCRIBE_MODEL']:
            os.environ.pop(name, None)

    def make(self, name, content='%PDF fake', where=None):
        path = (where or self.source) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def make_document(self, name=f'{STAMP}.pdf', classify=CLASSIFY,
                      transcript='# Hi', review=None, given='default'):
        """Create an ingested document in the intake with its sidecar and
        transcript; classified unless classify is None (and transcribed
        unless transcript is None too). A classified document has
        results.given with the given cabinet, unless given is None (as in
        sidecars from before results.given)."""
        path = self.make(name, where=self.intake)
        results = {'ingest': {'at': AT, 'original-name': 'Scan 1.PDF',
                              'source': {}}}
        if transcript is not None:
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            Path(f'{path}.md').write_text(format_transcript(
                name, sha, 'm', AT, transcript))
            results['transcribe'] = {'at': AT, 'model': 'm',
                                     'transcript': f'{name}.md',
                                     'length': len(transcript)}
        if classify is not None:
            if given is not None:
                results['given'] = {'at': AT, 'cabinet': given}
            results['classify'] = classify
        if review is not None:
            results['review'] = review
        write_sidecar(path, {'results': results})
        return path

    def config(self, **extra):
        values = {'filez4eva_intake': str(self.intake),
                  'filez4eva_target': str(self.target),
                  'filez4eva_pattern': PATTERN,
                  'filez4eva_doctypes': {'receipt': None}}
        values.update(extra)
        return values

    def two_cabinets(self):
        return self.config(filez4eva_cabinets={
            'accounts': {'target': str(self.target), 'pattern': PATTERN},
            'memories': {'target': str(self.memories),
                         'pattern': '{date.year}/{event}/{date}-{part}'}})

    def run_command(self, path=None, new=None, keys='', answers=(),
                    config=None, result=RESULT, extract=None,
                    transcribe=None, stdin='', tty=True, **vals):
        """Run command_class (review) directly on path (one document, or a
        list; any form of ID), or on new files (new: a file or directory,
        ingested first, as with `filez4eva ingest`), with fake config,
        menu keys (one character each), answers to the text prompts and
        stdin text (none by default, so a record piped to the test run is
        never read). Return (output, command, get_text mock, extract mock,
        transcribe mock); stderr is kept in self.err, also when the command
        raises."""
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(**(config or self.config()))
        # Just the command's own stage, unless a test says otherwise
        vals.setdefault('through', self.command_class.stage)
        command = stage_command(self.command_class, app, self.intake, path,
                                new, **vals)
        effect = {'side_effect': extract} if extract \
            else {'return_value': result}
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

    def results(self, document):
        return read_sidecar(document)['results']

    def intake_names(self):
        return sorted(p.name for p in self.intake.iterdir())

    @staticmethod
    def prompts(gt):
        return [c.args for c in gt.call_args_list]


class TestReviewSelection(ReviewTestCase):
    """Documents named by ID (#116) or the intake; #131: only the ones at
    review, never running an earlier stage"""

    def test_no_path_is_the_intake(self):
        document = self.make_document()
        self.make('old.pdf', where=self.intake / 'archive')
        out, command, _, e, t = self.run_command(keys='c', answers=ANSWERS)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(command.status, 'Reviewed 1 file')
        self.assertTrue((self.intake / 'archive' / 'old.pdf').is_file())

    def test_file_outside_intake_runs_earlier_stages(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, t = self.run_command(new=source, keys='c',
                                                 answers=ANSWERS)
        document = self.intake / f'{STAMP}.pdf'
        self.assertFalse(source.exists())
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(out, str(document))
        self.assertEqual(list(self.results(document)), [
            'ingest', 'transcribe', 'given', 'classify', 'review'])
        self.assertEqual(
            command.status, 'Transcribed 1 file | '
            'Classified 1 file | Reviewed 1 file')

    def test_directory_top_level_only(self):
        self.make('a.pdf')
        self.make('b.pdf')
        self.make('.hidden')
        self.make('inner.pdf', where=self.source / 'sub')
        out, command, _, e, _ = self.run_command(
            new=self.source, keys='cc', answers=ANSWERS + ANSWERS)
        self.assertEqual(out.splitlines(), [
            str(self.intake / f'{STAMP}.pdf'),
            str(self.intake / f'{SECOND}.pdf')])
        self.assertEqual(e.call_count, 2)
        self.assertEqual(sorted(p.name for p in self.source.iterdir()),
                         ['.hidden', 'sub'])

    def test_ingested_but_not_classified(self):
        # #131 AC 1: review never transcribes or classifies
        document = self.make_document(classify=None)
        failed = self.make_document(f'{SECOND}.pdf', classify=None,
                                    transcript=None)
        _, command, gt, e, t = self.run_command(keys='c', answers=ANSWERS)
        t.assert_not_called()
        e.assert_not_called()
        gt.assert_not_called()
        self.assertEqual(list(self.results(document)),
                         ['ingest', 'transcribe'])
        self.assertEqual(list(self.results(failed)), ['ingest'])
        self.assertEqual(command.status,
                         'Nothing to review (2 files at an earlier stage)')

    def test_named_document_not_classified_fails(self):
        # #131 AC 3
        document = self.make_document(classify=None)
        other = self.make_document(f'{SECOND}.pdf')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            self.run_command([STAMP, SECOND], keys='c')
        self.assertIn(f'Failed to review {document}: Not classified yet: '
                      f'run filez4eva classify {STAMP}', self.err)
        self.assertEqual(list(self.results(document)),
                         ['ingest', 'transcribe'])
        self.assertIn('review', self.results(other))

    def test_document_given_by_id(self):
        document = self.make_document()
        self.make_document(f'{SECOND}.pdf')
        out, command, _, _, _ = self.run_command(
            keys='c', answers=ANSWERS, path=STAMP)
        self.assertEqual(out, str(document))
        self.assertNotIn('review', self.results(self.intake /
                                                f'{SECOND}.pdf'))

    def test_bad_config_fails_before_anything_changes(self):
        document = self.make_document(classify=None, transcript=None)
        before = Path(f'{document}.yml').read_text()
        with self.assertRaisesRegex(Filez4EvaError, 'No target'):
            self.run_command(STAMP, config={
                'filez4eva_intake': str(self.intake)})
        self.assertEqual(Path(f'{document}.yml').read_text(), before)

    def test_reviewed_documents_are_reopened(self):
        # #131 AC 2: reviewed documents still in the intake (e.g. after a
        # failed stow) are reviewed again
        review = {'at': AT, 'cabinet': 'default', 'data': DATA}
        first = self.make_document(review=review)
        second = self.make_document(f'{SECOND}.pdf', review=review)
        out, command, _, e, t = self.run_command(keys='cc')
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out.splitlines(), [str(first), str(second)])
        self.assertEqual(command.status, 'Reviewed 2 files')


class TestReviewConfirm(ReviewTestCase):
    """AC 2, 3 and 5: show the proposed record, confirm or update it, save
    results.review, don't stow"""

    def test_shows_proposed_record(self):
        self.make_document()
        self.run_command(keys='c')
        for line in [f'Reviewing {STAMP}.pdf (Scan 1.PDF)',
                     'Summary: Amazon.ca order receipt for a USB hub',
                     'Doctype: receipt', 'Cabinet: default',
                     'Date: 20261002', 'Account: amazon', 'Part: receipt',
                     '(c)onfirm (u)pdate (r)edo (x)skip (p)review '
                     '(d)elete (q)uit', 'Reviewed']:
            self.assertIn(line, self.err)

    def test_menu_prompt(self):
        self.assertEqual(
            ReviewCommand.ACTION_CHOOSER.prompt_string,
            '(c)onfirm (u)pdate (r)edo (x)skip (p)review (d)elete (q)uit: ')

    def test_update_prefilled(self):
        document = self.make_document()
        _, _, gt, _, _ = self.run_command(keys='u', answers=ANSWERS)
        # One cabinet: no cabinet prompt; fields pre-filled
        self.assertEqual(self.prompts(gt), [
            ('Date: ', [], '20261002'),
            ('Account: ', ['amazon'], 'amazon'),
            ('Part: ', [], 'receipt')])
        results = self.results(document)
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(list(results['review']['data']),
                         ['date', 'account', 'part'])
        self.assertEqual(results['classify'], CLASSIFY)

    def test_update_edited(self):
        document = self.make_document()
        self.run_command(keys='u', answers=['20261003', 'Royal Bank',
                                            'statement'])
        self.assertEqual(self.results(document)['review']['data'], {
            'date': '20261003', 'account': 'royal-bank',
            'part': 'statement'})
        self.assertEqual(self.results(document)['classify'], CLASSIFY)

    def test_no_date_prompt_starts_empty(self):
        document = self.make_document(
            classify=dict(CLASSIFY, data=dict(DATA, date=None)))
        _, _, gt, _, _ = self.run_command(keys='u', answers=ANSWERS)
        self.assertEqual(self.prompts(gt)[0], ('Date: ', []))
        self.assertIn('Date: (none)', self.err)
        self.assertEqual(self.results(document)['review']['data'], DATA)

    def test_hand_edited_number_prefilled_as_text(self):
        # An unquoted date in a hand-edited X.yml loads as a number
        self.make_document(classify=dict(CLASSIFY,
                                         data=dict(DATA, date=20261002)))
        _, _, gt, _, _ = self.run_command(keys='u', answers=ANSWERS)
        self.assertEqual(self.prompts(gt)[0], ('Date: ', [], '20261002'))

    def test_invalid_value_asks_again(self):
        document = self.make_document()
        self.run_command(keys='u', answers=['2026-13-01', '20261002', '//',
                                            'amazon', 'receipt'])
        self.assertIn('Date must match format YYYYMMDD', self.err)
        self.assertIn('Account must contain letters or digits', self.err)
        self.assertEqual(self.results(document)['review']['data'], DATA)

    def test_empty_answer_returns_to_menu(self):
        document = self.make_document()
        _, command, _, _, _ = self.run_command(
            keys='ux', answers=['20261002', ''])
        self.assertIn('Account required', self.err)
        self.assertNotIn('review', self.results(document))
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_unknown_key_asks_again(self):
        self.make_document()
        _, command, _, _, _ = self.run_command(keys='z\nc', answers=ANSWERS)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_does_not_stow(self):
        document = self.make_document()
        self.run_command(keys='c', answers=ANSWERS)
        self.assertEqual(self.intake_names(), [
            f'{STAMP}.pdf', f'{STAMP}.pdf.md', f'{STAMP}.pdf.yml'])
        self.assertTrue(document.is_file())
        self.assertFalse((self.target / '2026').exists())
        self.assertNotIn('stow', self.results(document))


class TestReviewMenu(ReviewTestCase):
    """AC 4 and 6: skip, preview, delete, quit; reviewed documents aren't
    offered again"""

    def test_skip_leaves_document_and_is_offered_again(self):
        document = self.make_document()
        before = Path(f'{document}.yml').read_text()
        _, command, _, _, _ = self.run_command(keys='x')
        self.assertEqual(command.status, 'Skipped 1 file')
        self.assertEqual(Path(f'{document}.yml').read_text(), before)
        _, command, _, _, _ = self.run_command(keys='c', answers=ANSWERS)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_quit_leaves_the_rest(self):
        first = self.make_document()
        second = self.make_document(f'{SECOND}.pdf')
        third = self.make_document('20261025-140307-044.pdf')
        out, command, _, _, _ = self.run_command(keys='cq', answers=ANSWERS)
        self.assertEqual(out, str(first))
        self.assertIn('review', self.results(first))
        self.assertNotIn('review', self.results(second))
        self.assertNotIn('review', self.results(third))
        self.assertEqual(command.status, 'Reviewed 1 file | Quit')

    def test_quit_straight_away(self):
        self.make_document()
        out, command, _, _, _ = self.run_command(keys='q')
        self.assertEqual(out, '')
        self.assertEqual(command.status, 'Quit')

    def test_delete_removes_document_sidecar_and_transcript(self):
        self.make_document()
        other = self.make_document(f'{SECOND}.pdf')
        _, command, _, _, _ = self.run_command(keys='dYx')
        self.assertEqual(self.intake_names(), [
            f'{SECOND}.pdf', f'{SECOND}.pdf.md', f'{SECOND}.pdf.yml'])
        self.assertNotIn('review', self.results(other))
        self.assertEqual(command.status, 'Deleted 1 file | Skipped 1 file')

    def test_delete_ignores_recorded_transcript_name(self):
        document = self.make_document()
        other = self.make_document(f'{SECOND}.pdf')
        data = read_sidecar(document)
        data['results']['transcribe']['transcript'] = other.name
        write_sidecar(document, data)
        _, command, _, _, _ = self.run_command(keys='dYx')
        self.assertEqual(self.intake_names(), [
            f'{SECOND}.pdf', f'{SECOND}.pdf.md', f'{SECOND}.pdf.yml'])
        self.assertEqual(command.status, 'Deleted 1 file | Skipped 1 file')

    def test_delete_with_parent_as_recorded_transcript(self):
        document = self.make_document()
        data = read_sidecar(document)
        data['results']['transcribe']['transcript'] = '..'
        write_sidecar(document, data)
        _, command, _, _, _ = self.run_command(keys='dY')
        self.assertEqual(self.intake_names(), [])
        self.assertTrue(self.intake.is_dir())
        self.assertEqual(command.status, 'Deleted 1 file')

    def test_delete_without_transcript(self):
        document = self.make_document()
        Path(f'{document}.md').unlink()
        _, command, _, _, _ = self.run_command(keys='dY')
        self.assertEqual(self.intake_names(), [])
        self.assertEqual(command.status, 'Deleted 1 file')

    def test_delete_without_recorded_transcript_name(self):
        document = self.make_document()
        data = read_sidecar(document)
        del data['results']['transcribe']['transcript']
        write_sidecar(document, data)
        self.run_command(keys='dY')
        self.assertEqual(self.intake_names(), [])

    def test_delete_declined(self):
        document = self.make_document()
        _, command, _, _, _ = self.run_command(keys='d\ndNx')
        self.assertTrue(document.is_file())
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_delete_prompt(self):
        self.assertEqual(ReviewCommand.DELETE_CHOOSER.prompt_string,
                         'Delete? [No] (Y)es: ')

    def test_preview(self):
        document = self.make_document()
        with patch(RUN) as run:
            _, command, _, _, _ = self.run_command(keys='pc',
                                                   answers=ANSWERS)
        run.assert_called_once_with(['preview', document])
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_preview_failure_is_reported(self):
        self.make_document()
        with patch(RUN, side_effect=FileNotFoundError('no preview')):
            _, command, _, _, _ = self.run_command(keys='px')
        self.assertIn('Could not preview', self.err)
        self.assertEqual(command.status, 'Skipped 1 file')

    NEW = ['20261002', 'amazon', 'receipt-2']

    def test_already_reviewed_is_reopened(self):
        review = {'at': AT, 'cabinet': 'default', 'data': DATA}
        reviewed = self.make_document(review=review)
        self.make_document(f'{SECOND}.pdf')
        out, command, _, _, _ = self.run_command(keys='uc',
                                                 answers=self.NEW)
        # #131 AC 2: a reviewed document is re-opened, most advanced first
        self.assertEqual(out.splitlines(), [
            str(reviewed), str(self.intake / f'{SECOND}.pdf')])
        self.assertEqual(self.results(reviewed)['review']['data']['part'],
                         'receipt-2')
        self.assertEqual(command.status, 'Reviewed 2 files')


class TestReviewOnlyIsGone(ReviewTestCase):
    """#117 AC 7: --only is gone; IDs and --through replace it"""

    def test_only_is_an_unknown_option(self):
        from test.test_app import start
        for name in ['ingest', 'transcribe', 'classify', 'review', 'stow']:
            with self.subTest(name=name):
                _, expected, _ = start(name, '--no-such-option')
                out, err, code = start(name, '--only')
                self.assertEqual(out, '')
                # WizLib 5: a usage error exits with status 2
                self.assertEqual(code, 2)
                self.assertIn('unrecognized arguments: --only', err)
                self.assertEqual(err, expected.replace('--no-such-option',
                                                       '--only'))


class TestReviewFailures(ReviewTestCase):
    """AC 8: a failure is reported, the run carries on, and the exit code
    is non-zero"""

    def test_failure_carries_on(self):
        self.make('a.pdf')
        self.make('b.pdf')
        calls = iter([APIError('nope'), '# Hi'])

        def transcribe(*args, **kwargs):
            value = next(calls)
            if isinstance(value, Exception):
                raise value
            return value
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            self.run_command(new=self.source, keys='c', answers=ANSWERS,
                             transcribe=transcribe)
        self.assertIn('Failed to transcribe', self.err)
        self.assertIn('Transcription failed: nope', self.err)
        self.assertIn('review', self.results(self.intake / f'{SECOND}.pdf'))
        self.assertNotIn('classify',
                         self.results(self.intake / f'{STAMP}.pdf'))

    def test_bad_classify_result_is_a_failure(self):
        for classify, given, message in [
                ('text', 'default', 'must be a mapping'),
                (dict(CLASSIFY, cabinet=''), None, 'No cabinet saved'),
                (dict(CLASSIFY, data='x'), 'default',
                 'data must be a mapping')]:
            with self.subTest(message):
                for path in self.intake.iterdir():
                    path.unlink()
                self.make_document(classify=classify, given=given)
                with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
                    self.run_command()
                self.assertIn(message, self.err)

    def test_classify_without_data_prompts_empty(self):
        document = self.make_document(
            classify={'data': None})
        _, _, gt, _, _ = self.run_command(keys='u', answers=ANSWERS)
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        self.assertEqual(self.results(document)['review']['data'], DATA)

    def test_exit_code_from_app(self):
        ingest(self.make('a.pdf'), self.intake)
        code = 0
        with patch(EXTRACT, return_value=RESULT), \
                patch(TRANSCRIBE, side_effect=APIError('nope')), \
                self.patchout(), self.patcherr() as e, \
                self.patch_stream(''), \
                NamedTemporaryFile('w+', suffix='.yml') as cf:
            cf.write(f"filez4eva:\n  intake: {self.intake}\n"
                     f"  target: {self.target}\n"
                     "  doctypes:\n    receipt:\n")
            cf.flush()
            try:
                Filez4EvaApp.start('--config', cf.name, 'review', STAMP)
            except SystemExit as exit:
                code = exit.code
            e.seek(0)
            err = e.read()
        self.assertEqual(code, 1)
        self.assertIn('1 of 1 file failed', err)


class TestReviewCabinet(ReviewTestCase):
    """#72: review never prompts for the cabinet; it uses the one saved
    for the document, chosen before it is classified"""

    def test_saved_cabinet_no_prompt(self):
        document = self.make_document(given='accounts')
        _, _, gt, _, _ = self.run_command(keys='u', answers=ANSWERS,
                                          config=self.two_cabinets())
        self.assertEqual(self.prompts(gt), [
            ('Date: ', [], '20261002'),
            ('Account: ', ['amazon'], 'amazon'),
            ('Part: ', [], 'receipt')])
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'accounts', 'data': DATA})

    def test_old_shape_sidecar(self):
        # Written before results.given: the cabinet is in results.classify
        classify = dict(CLASSIFY, cabinet='memories')
        document = self.make_document(classify=classify, given=None)
        _, _, gt, _, _ = self.run_command(
            keys='u', answers=['20261002', 'grandma-bday', 'receipt'],
            config=self.two_cabinets())
        self.assertEqual(self.prompts(gt), [
            ('Date: ', [], '20261002'),
            ('Event: ', ['grandma-bday']),
            ('Part: ', [], 'receipt')])
        results = self.results(document)
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'memories',
            'data': {'date': '20261002', 'event': 'grandma-bday',
                     'part': 'receipt'}})
        self.assertEqual(results['classify'], classify)
        self.assertNotIn('given', results)

    def test_saved_cabinet_no_longer_configured(self):
        document = self.make_document(given='old')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
            self.run_command(keys='c', answers=ANSWERS,
                             config=self.two_cabinets())
        self.assertIn('Unknown cabinet old', self.err)
        self.assertNotIn('review', self.results(document))

    def test_cabinet_flag_on_review(self):
        source = self.make('photo.jpg')
        memory = {'data': {'date': '20261002', 'event': 'Grandma Bday',
                           'part': 'photo'},
                  'doctype': 'other', 'summary': 'Photo'}
        _, command, gt, e, _ = self.run_command(
            new=source, keys='c',
            answers=['20261002', 'grandma-bday', 'photo'],
            config=self.two_cabinets(), result=memory, cabinet='memories')
        e.assert_called_once()
        self.assertNotIn('Cabinet: ', [p[0] for p in self.prompts(gt)])
        document = self.intake / f'{STAMP}.jpg'
        results = self.results(document)
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'memories'})
        self.assertEqual(results['review']['cabinet'], 'memories')

    def test_prompt_for_unclassified_before_classify(self):
        source = self.make('photo.jpg')
        memory = {'data': {'date': '20261002', 'event': 'Grandma Bday',
                           'part': 'photo'},
                  'doctype': 'other', 'summary': 'Photo'}
        _, _, gt, e, _ = self.run_command(
            new=source, keys='c',
            answers=['memories', '20261002', 'grandma-bday', 'photo'],
            config=self.two_cabinets(), result=memory)
        # The cabinet prompt has no pre-filled value: the model proposes
        # none
        self.assertEqual(self.prompts(gt)[0], (
            'Cabinet: ', ['accounts', 'memories']))
        e.assert_called_once()
        self.assertNotIn('cabinet', e.call_args.args[1]['properties'])
        document = self.intake / f'{STAMP}.jpg'
        self.assertEqual(self.results(document)['review']['cabinet'],
                         'memories')

    def test_empty_cabinet_skips_unclassified(self):
        _, command, _, e, _ = self.run_command(
            new=self.make('Scan 1.PDF'), answers=[''],
            config=self.two_cabinets())
        e.assert_not_called()
        self.assertEqual(command.status,
                         'Transcribed 1 file | Skipped 1 file')
        self.assertEqual(list(self.results(self.intake / f'{STAMP}.pdf')),
                         ['ingest', 'transcribe'])

    def test_conflicting_cabinet_fails_that_document_only(self):
        first = self.make_document(given='accounts')
        second = self.make_document(f'{SECOND}.pdf', given='memories')
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_command(keys='u', config=self.two_cabinets(),
                             answers=['20261002', 'grandma-bday', 'x'],
                             cabinet='memories')
        self.assertIn(f'Failed to review {first}: Cabinet memories given, '
                      f'but {first.name} already has cabinet accounts',
                      self.err)
        self.assertNotIn('review', self.results(first))
        self.assertEqual(self.results(second)['review']['cabinet'],
                         'memories')

    def test_unknown_cabinet_flag_touches_nothing(self):
        source = self.make('scan.pdf')
        document = self.make_document()
        before = Path(f'{document}.yml').read_text()
        for path in [source, None]:
            with self.subTest(path=path), \
                    self.assertRaisesRegex(Filez4EvaError,
                                           'Unknown cabinet nope'):
                self.run_command(path, config=self.two_cabinets(),
                                 cabinet='nope')
        self.assertTrue(source.is_file())
        self.assertEqual(Path(f'{document}.yml').read_text(), before)


# What the model proposes for the memories cabinet
MEMORY = {'data': {'date': '20261002', 'event': 'Grandma Bday',
                   'part': 'cake'},
          'doctype': 'other', 'summary': 'Photo of a birthday cake'}

MEMORY_DATA = {'date': '20261002', 'event': 'grandma-bday', 'part': 'cake'}


class TestReviewActions(ReviewTestCase):
    """#73: (c)onfirm saves as is, (u)pdate edits, (r)edo changes the
    cabinet and classifies again"""

    def test_confirm_saves_without_prompting(self):
        document = self.make_document()
        out, command, gt, e, _ = self.run_command(keys='c')
        gt.assert_not_called()
        e.assert_not_called()
        self.assertEqual(out, str(document))
        results = self.results(document)
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(list(results['review']['data']),
                         ['date', 'account', 'part'])
        self.assertEqual(results['classify'], CLASSIFY)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_confirm_with_saved_cabinet(self):
        document = self.make_document(given='accounts')
        _, _, gt, _, _ = self.run_command(keys='c',
                                          config=self.two_cabinets())
        gt.assert_not_called()
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'accounts', 'data': DATA})

    def test_confirm_hand_edited_values_as_text(self):
        # An unquoted date in a hand-edited X.yml loads as a number; other
        # values are normalized
        document = self.make_document(classify=dict(
            CLASSIFY, data=dict(DATA, date=20261002, account='Amazon CA')))
        _, _, gt, _, _ = self.run_command(keys='c')
        gt.assert_not_called()
        self.assertEqual(self.results(document)['review']['data'],
                         dict(DATA, account='amazon-ca'))

    def test_confirm_with_missing_date_refuses_and_asks_again(self):
        document = self.make_document(
            classify=dict(CLASSIFY, data=dict(DATA, date=None)))
        _, command, gt, _, _ = self.run_command(keys='cx')
        gt.assert_not_called()
        self.assertIn('Missing: date. Use (u)pdate.', self.err)
        self.assertEqual(self.err.count('(c)onfirm'), 2)
        self.assertNotIn('review', self.results(document))
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_confirm_refused_then_update(self):
        document = self.make_document(
            classify=dict(CLASSIFY, data={'date': '', 'account': 'amazon'}))
        _, command, gt, _, _ = self.run_command(
            keys='cu', answers=['20261002', 'amazon', 'receipt'])
        self.assertIn('Missing: date, part. Use (u)pdate.', self.err)
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon'], 'amazon'),
            ('Part: ', [])])
        self.assertEqual(self.results(document)['review']['data'], DATA)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_confirm_with_invalid_values_refuses(self):
        document = self.make_document(classify=dict(
            CLASSIFY, data=dict(DATA, date='2026-13-01', account='//')))
        self.run_command(keys='cx')
        self.assertIn('Invalid: date, account. Use (u)pdate.', self.err)
        self.assertNotIn('review', self.results(document))

    def test_confirm_unknown_saved_cabinet_fails(self):
        document = self.make_document(given='old')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
            self.run_command(keys='c', config=self.two_cabinets())
        self.assertIn('Unknown cabinet old', self.err)
        self.assertNotIn('review', self.results(document))

    def test_update_prefills_and_saves_edited_values(self):
        document = self.make_document()
        _, command, gt, e, _ = self.run_command(
            keys='u', answers=['20261003', 'Royal Bank', 'statement'])
        e.assert_not_called()
        self.assertEqual(self.prompts(gt), [
            ('Date: ', [], '20261002'),
            ('Account: ', ['amazon'], 'amazon'),
            ('Part: ', [], 'receipt')])
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'default',
            'data': {'date': '20261003', 'account': 'royal-bank',
                     'part': 'statement'}})
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_update_with_empty_input_saves_nothing(self):
        document = self.make_document()
        before = Path(f'{document}.yml').read_text()
        _, command, gt, _, _ = self.run_command(keys='ux', answers=[''])
        self.assertEqual(len(gt.call_args_list), 1)
        self.assertEqual(self.err.count('(c)onfirm'), 2)
        self.assertEqual(Path(f'{document}.yml').read_text(), before)
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_redo_with_several_cabinets_changes_cabinet(self):
        document = self.make_document(given='accounts')
        _, command, gt, e, _ = self.run_command(
            keys='rc', answers=['memories'], config=self.two_cabinets(),
            result=MEMORY)
        # Pre-filled with the current cabinet, completing the names
        self.assertEqual(self.prompts(gt), [
            ('Cabinet: ', ['accounts', 'memories'], 'accounts')])
        # Classified again, for the new cabinet's fields
        e.assert_called_once()
        schema = e.call_args.args[1]
        self.assertEqual(list(schema['properties']['data']['properties']),
                         ['date', 'event', 'part'])
        self.assertIn('"memories"', e.call_args.kwargs['instructions'])
        results = self.results(document)
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'memories'})
        self.assertEqual(results['classify']['data'], MEMORY_DATA)
        self.assertNotIn('cabinet', results['classify'])
        # The new proposal is shown and the menu asked again
        self.assertIn('Cabinet: memories', self.err)
        self.assertIn('Event: grandma-bday', self.err)
        self.assertEqual(self.err.count('(c)onfirm'), 2)
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'memories', 'data': MEMORY_DATA})
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_redo_again(self):
        document = self.make_document(given='accounts')
        _, _, gt, e, _ = self.run_command(
            keys='rrc', answers=['memories', 'accounts'],
            config=self.two_cabinets(),
            extract=[MEMORY, RESULT])
        self.assertEqual(self.prompts(gt), [
            ('Cabinet: ', ['accounts', 'memories'], 'accounts'),
            ('Cabinet: ', ['accounts', 'memories'], 'memories')])
        self.assertEqual(e.call_count, 2)
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'accounts', 'data': DATA})

    def test_redo_with_one_cabinet_reclassifies_without_prompt(self):
        document = self.make_document()
        result = dict(RESULT, data=dict(DATA, part='invoice'))
        _, command, gt, e, _ = self.run_command(keys='rc', result=result)
        gt.assert_not_called()
        e.assert_called_once()
        results = self.results(document)
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'default'})
        self.assertEqual(results['classify']['data']['part'], 'invoice')
        self.assertIn('Part: invoice', self.err)
        self.assertEqual(results['review']['data'],
                         dict(DATA, part='invoice'))
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_redo_with_empty_input_changes_nothing(self):
        document = self.make_document(given='accounts')
        before = Path(f'{document}.yml').read_text()
        _, command, gt, e, _ = self.run_command(
            keys='rx', answers=[''], config=self.two_cabinets())
        self.assertEqual(len(gt.call_args_list), 1)
        e.assert_not_called()
        self.assertEqual(self.err.count('(c)onfirm'), 2)
        self.assertEqual(Path(f'{document}.yml').read_text(), before)
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_redo_unknown_cabinet_asks_again(self):
        document = self.make_document(given='accounts')
        _, _, gt, e, _ = self.run_command(
            keys='rc', answers=['nope', 'memories'],
            config=self.two_cabinets(), result=MEMORY)
        self.assertEqual(len(gt.call_args_list), 2)
        self.assertIn('Cabinet must be one of: accounts, memories',
                      self.err)
        e.assert_called_once()
        self.assertEqual(self.results(document)['review']['cabinet'],
                         'memories')

    def test_redo_replaces_unconfigured_saved_cabinet(self):
        document = self.make_document(given='old')
        _, _, gt, _, _ = self.run_command(
            keys='rc', answers=['memories'], config=self.two_cabinets(),
            result=MEMORY)
        self.assertEqual(self.prompts(gt), [
            ('Cabinet: ', ['accounts', 'memories'], 'old')])
        self.assertEqual(self.results(document)['review']['cabinet'],
                         'memories')

    def test_redo_old_shape_sidecar(self):
        # Written before results.given: the old results.classify held the
        # cabinet; redo saves results.given and replaces results.classify
        document = self.make_document(
            classify=dict(CLASSIFY, cabinet='accounts'), given=None)
        self.run_command(keys='rc', answers=['memories'],
                         config=self.two_cabinets(), result=MEMORY)
        results = self.results(document)
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'memories'})
        self.assertNotIn('cabinet', results['classify'])
        self.assertEqual(results['review']['cabinet'], 'memories')

    def test_redo_failure_fails_the_document(self):
        document = self.make_document(given='accounts')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
            self.run_command(keys='r', answers=['memories'],
                             config=self.two_cabinets(),
                             extract=APIError('nope'))
        self.assertIn('Classification failed: nope', self.err)
        results = self.results(document)
        self.assertEqual(results['given']['cabinet'], 'memories')
        self.assertNotIn('classify', results)
        self.assertNotIn('review', results)


class TestReviewGivenData(ReviewTestCase):
    """#74 behaviour 4: given values are shown marked (given); confirm
    accepts them, update can change them, redo keeps those the new cabinet
    has"""

    def given_document(self, data, given='default', **kwargs):
        """A classified document with values given for it"""
        document = self.make_document(given=given, **kwargs)
        results = self.results(document)
        results['given']['data'] = data
        write_sidecar(document, {'results': results})
        return document

    def test_classify_with_given_date_then_review_shows_given(self):
        source = self.make('Scan 1.PDF')
        out, command, gt, e, _ = self.run_command(
            new=source, keys='c', date='20240213', cabinet='default',
            result={'data': {'account': 'amazon', 'part': 'receipt'},
                    'doctype': 'receipt', 'summary': 'A receipt'})
        gt.assert_not_called()
        schema = e.call_args.args[1]['properties']['data']
        self.assertNotIn('date', schema['properties'])
        self.assertIn('Date: 20240213 (given)', self.err)
        self.assertIn('Account: amazon', self.err)
        self.assertNotIn('Account: amazon (given)', self.err)
        document = self.intake / f'{STAMP}.pdf'
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'default',
            'data': dict(DATA, date='20240213')})
        self.assertEqual(command.status, 'Transcribed 1 '
                         'file | Classified 1 file | Reviewed 1 file')

    def test_given_value_shown_over_a_classified_one(self):
        document = self.given_document({'part': 'visa'})
        self.run_command(keys='c')
        self.assertIn('Part: visa (given)', self.err)
        self.assertEqual(self.results(document)['review']['data'],
                         dict(DATA, part='visa'))

    def test_update_can_change_a_given_value(self):
        document = self.given_document({'date': '20261002'})
        _, _, gt, _, _ = self.run_command(
            keys='u', answers=['20240213', 'amazon', 'receipt'])
        # Pre-filled like any other value
        self.assertEqual(self.prompts(gt)[0], ('Date: ', [], '20261002'))
        results = self.results(document)
        self.assertEqual(results['review']['data'],
                         dict(DATA, date='20240213'))
        # What was given stays on record
        self.assertEqual(results['given']['data'], {'date': '20261002'})

    def test_redo_keeps_the_given_values_the_new_cabinet_has(self):
        document = self.given_document(
            {'date': '20261002', 'account': 'amazon'}, given='accounts')
        _, _, _, e, _ = self.run_command(
            keys='rc', answers=['memories'], config=self.two_cabinets(),
            result={'data': {'event': 'party', 'part': 'cake'},
                    'doctype': 'other', 'summary': 'Cake'})
        schema = e.call_args.args[1]['properties']['data']
        self.assertEqual(list(schema['properties']), ['event', 'part'])
        results = self.results(document)
        self.assertEqual(results['given'], {
            'at': AT, 'cabinet': 'memories', 'data': {'date': '20261002'}})
        self.assertEqual(results['review']['data'], {
            'date': '20261002', 'event': 'party', 'part': 'cake'})
        self.assertIn('Date: 20261002 (given)', self.err)

    def test_complete_data_needs_no_menu(self):
        document = self.make_document(classify=None)
        out, command, gt, e, _ = self.run_command(
            stdin='data:\n  date: 20261002\n  account: amazon\n'
            '  part: receipt\n')
        gt.assert_not_called()
        e.assert_not_called()
        self.assertNotIn('(c)onfirm', self.err)
        self.assertEqual(out, str(document))
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'input': True, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(command.status, 'Given 1 file')

    def test_conflict_fails_only_that_document(self):
        first = self.given_document({'part': 'visa'})
        second = self.make_document(f'{SECOND}.pdf')
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_command(keys='c', field=['part=receipt'])
        self.assertIn(f'Failed to review {first}: Part receipt given, but '
                      f'{first.name} already has part visa', self.err)
        self.assertNotIn('review', self.results(first))
        self.assertEqual(self.results(second)['review']['data'], DATA)

    def test_complete_equal_data_on_a_classified_document_needs_no_menu(self):
        """Behaviour 5 with behaviour 7: every value given, equal to the
        classified ones, records the review without the menu"""
        document = self.make_document()
        fresh = self.results(document)
        for only in [False, True]:
            with self.subTest(only=only):
                write_sidecar(document, {'results': fresh})
                out, command, gt, e, _ = self.run_command(
                    only=only, date='20261002',
                    field=['account=amazon', 'part=receipt'])
                gt.assert_not_called()
                e.assert_not_called()
                self.assertNotIn('(c)onfirm', self.err)
                self.assertEqual(out, str(document))
                results = self.results(document)
                self.assertEqual(results['review'], {
                    'at': AT, 'input': True, 'cabinet': 'default',
                    'data': DATA})
                self.assertEqual(results['given'], {
                    'at': AT, 'cabinet': 'default', 'data': DATA})
                self.assertEqual(results['classify'], CLASSIFY)
                self.assertEqual(command.status, 'Given 1 file')

    def test_partial_equal_data_on_a_classified_document_shows_menu(self):
        document = self.make_document()
        out, command, _, e, _ = self.run_command(keys='c', date='20261002')
        e.assert_not_called()
        self.assertIn('(c)onfirm', self.err)
        self.assertNotIn('input', self.results(document)['review'])
        self.assertEqual(command.status, 'Reviewed 1 file')


class TestReviewLearnedValues(ReviewTestCase):
    """#75: the values of the learned fields are recorded when the record
    is accepted at review, so later documents in the same run can use
    them straight away (#110: from the first use)"""

    def store(self, target=None):
        return yaml.safe_load(values_path(target or self.target).read_text())

    def test_value_offered_for_the_next_document_after_one_use(self):
        for name in ['a.pdf', 'b.pdf']:
            self.make(name)
        answers = ['20261002', 'Telus', 'statement']
        _, command, gt, e, _ = self.run_command(
            new=self.source, keys='uu', answers=answers * 2)
        # Classified one at a time, each after the one before was reviewed
        self.assertEqual(e.call_count, 2)
        instructions = [c.kwargs['instructions'] for c in e.call_args_list]
        self.assertNotIn('telus', instructions[0])
        self.assertIn('telus', instructions[1])
        accounts = [p for p in self.prompts(gt) if p[0] == 'Account: ']
        self.assertEqual(accounts, [
            ('Account: ', ['amazon'], 'amazon'),
            ('Account: ', ['amazon', 'telus'], 'amazon')])
        self.assertEqual(self.store()['account']['telus'],
                         {'count': 2, 'last_used': date.today().isoformat()})
        self.assertEqual(command.status, 'Transcribed 2 '
                         'files | Classified 2 files | Reviewed 2 files')

    def test_confirm_records(self):
        self.make_document()
        self.run_command(keys='c')
        self.assertEqual(self.store()['account']['amazon']['count'], 4)
        self.assertEqual(self.store()['part']['receipt']['count'], 1)

    def test_only_the_learned_fields_of_the_cabinet(self):
        self.make_document(given='memories', classify=dict(
            CLASSIFY, data=MEMORY_DATA))
        self.run_command(keys='c', config=self.config(
            filez4eva_cabinets={
                'memories': {'target': str(self.memories),
                             'pattern': '{date.year}/{event}/{date}-{part}',
                             'fields': {'part': {'values': 'none'}}}}))
        self.assertEqual(self.store(self.memories), {'event': {
            'grandma-bday': {'count': 3,
                             'last_used': date.today().isoformat()}}})

    def test_skip_redo_and_delete_record_nothing(self):
        before = values_path(self.target).read_text()
        for keys in ['x', 'rx', 'dY']:
            with self.subTest(keys=keys):
                self.make_document()
                self.run_command(keys=keys)
                self.assertEqual(values_path(self.target).read_text(),
                                 before)

    def test_values_failure_keeps_the_review(self):
        document = self.make_document()
        path = values_path(self.target)
        path.write_text('account: [unclosed\n')
        out, command, _, _, _ = self.run_command(keys='c')
        self.assertEqual(out, str(document))
        self.assertIn(f'Could not record values in {path}', self.err)
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(path.read_text(), 'account: [unclosed\n')
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_complete_given_data_counts_once(self):
        document = self.make_document(classify=None)
        stdin = 'data:\n  date: 20261002\n  account: amazon\n  part: receipt\n'
        self.run_command(stdin=stdin)
        self.assertIn('input', self.results(document)['review'])
        store = self.store()
        self.assertEqual(store['account']['amazon']['count'], 4)
        # A second run re-opens it (#131), with the menu: quit leaves the
        # review, and the store, as they were
        _, command, _, _, _ = self.run_command(stdin=stdin, keys='q',
                                               answers=[''])
        self.assertEqual(command.status, 'Quit')
        self.assertIn('input', self.results(document)['review'])
        self.assertEqual(self.store(), store)


class TestReviewManual(ReviewTestCase):
    """#100: review --manual skips transcribe and classify and goes
    straight to the field prompts, blank or with the given values"""

    def run_manual(self, path=None, new=None, **kwargs):
        """Run with --manual and an AI that fails if called"""
        return self.run_command(path, new, manual=True,
                                transcribe=AssertionError,
                                extract=AssertionError, **kwargs)

    def test_new_file(self):
        # AC 2, 3, 5: ingested, prompted blank, reviewed; no AI, no key
        source = self.make('Scan 1.PDF')
        out, command, gt, e, t = self.run_manual(new=source, keys='c',
                                                 answers=ANSWERS)
        document = self.intake / f'{STAMP}.pdf'
        e.assert_not_called()
        t.assert_not_called()
        self.assertNotIn('FILEZ4EVA_ANTHROPIC_KEY', os.environ)
        self.assertEqual(out, str(document))
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        results = self.results(document)
        self.assertEqual(list(results), ['ingest', 'given', 'review'])
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'default'})
        self.assertEqual(self.intake_names(),
                         [f'{STAMP}.pdf', f'{STAMP}.pdf.yml'])
        self.assertEqual(command.status, 'Reviewed 1 file')
        for line in ['Date: (none)', 'Date: 20261002', 'Account: amazon',
                     'Reviewed']:
            self.assertIn(line, self.err)

    def test_no_ai_configuration_needed(self):
        # AC 3: classify's configuration (doctypes) is never checked
        self.make_document(classify=None, transcript=None)
        config = self.config()
        del config['filez4eva_doctypes']
        _, command, _, e, t = self.run_manual(keys='c', answers=ANSWERS,
                                              config=config)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_unsupported_file_type(self):
        # AC 4: transcribe can't handle a zip; manual review doesn't need it
        source = self.source / 'bundle.zip'
        source.write_bytes(b'PK\x03\x04\x00\xff\x00')
        out, command, _, _, _ = self.run_manual(new=source, keys='c',
                                                answers=ANSWERS)
        document = self.intake / f'{STAMP}.zip'
        self.assertEqual(out, str(document))
        self.assertEqual(self.results(document)['review']['data'], DATA)

    def test_transcribe_later(self):
        # AC 5: a later transcribe run still works on the document
        from filez4eva.command.transcribe_command import TranscribeCommand
        document = self.make_document(classify=None, transcript=None)
        self.run_manual(keys='c', answers=ANSWERS)
        self.command_class = TranscribeCommand
        _, command, _, _, t = self.run_command(STAMP)
        t.assert_called_once()
        self.assertEqual(command.status, 'Transcribed 1 file')
        results = self.results(document)
        self.assertIn('transcribe', results)
        self.assertEqual(results['review']['data'], DATA)
        self.assertTrue(Path(f'{document}.md').is_file())

    def test_given_values_prefill(self):
        # AC 6
        document = self.make_document(classify=None, transcript=None)
        _, _, gt, _, _ = self.run_manual(
            keys='c', answers=ANSWERS, date='20261002',
            field=['part=receipt'])
        self.assertEqual(self.prompts(gt), [
            ('Date: ', [], '20261002'), ('Account: ', ['amazon']),
            ('Part: ', [], 'receipt')])
        results = self.results(document)
        self.assertEqual(results['given']['data'],
                         {'date': '20261002', 'part': 'receipt'})
        self.assertEqual(results['review']['data'], DATA)
        self.assertIn('Date: 20261002 (given)', self.err)

    def test_complete_given_data_skips_review(self):
        document = self.make_document(classify=None, transcript=None)
        out, command, gt, _, _ = self.run_manual(
            date='20261002', field=['account=amazon', 'part=receipt'])
        gt.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(command.status, 'Given 1 file')
        self.assertTrue(self.results(document)['review']['input'])

    def test_existing_classify_ignored_and_kept(self):
        # AC 6: a value differing from results.classify isn't a conflict
        document = self.make_document()
        _, command, gt, _, _ = self.run_manual(
            keys='c', answers=['20261003', 'Royal Bank', 'statement'],
            field=['part=statement'])
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']),
            ('Part: ', [], 'statement')])
        results = self.results(document)
        self.assertEqual(results['classify'], CLASSIFY)
        self.assertEqual(results['transcribe']['transcript'],
                         f'{STAMP}.pdf.md')
        self.assertEqual(results['review']['data'], {
            'date': '20261003', 'account': 'royal-bank',
            'part': 'statement'})
        self.assertNotIn('Summary:', self.err)

    def test_given_value_still_checked_against_review(self):
        review = {'at': AT, 'cabinet': 'default', 'data': DATA}
        document = self.make_document(review=review)
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_manual(document.name, date='20261003')
        self.assertIn('already reviewed', self.err)

    def test_redo_prompts_for_new_cabinet_without_ai(self):
        # AC 6
        document = self.make_document(classify=None, transcript=None)
        _, command, gt, _, _ = self.run_manual(
            keys='rc', config=self.two_cabinets(), cabinet='accounts',
            date='20261002',
            answers=ANSWERS + ['memories', '20261002', 'grandma-bday',
                               'cake'])
        self.assertEqual(self.prompts(gt)[3:], [
            ('Cabinet: ', ['accounts', 'memories'], 'accounts'),
            ('Date: ', [], '20261002'),
            ('Event: ', ['grandma-bday']), ('Part: ', [])])
        results = self.results(document)
        self.assertEqual(results['given'], {
            'at': AT, 'cabinet': 'memories', 'data': {'date': '20261002'}})
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'memories',
            'data': {'date': '20261002', 'event': 'grandma-bday',
                     'part': 'cake'}})
        self.assertNotIn('classify', results)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_redo_keeps_existing_classify(self):
        document = self.make_document()
        self.run_manual(keys='rc', answers=ANSWERS + ANSWERS)
        results = self.results(document)
        self.assertEqual(results['classify'], CLASSIFY)
        self.assertEqual(results['review']['data'], DATA)

    def test_empty_answer_then_confirm_refused(self):
        # AC 6: the confirm rules are the same as for update
        document = self.make_document(classify=None, transcript=None)
        _, command, _, _, _ = self.run_manual(
            keys='cu', answers=['', '2026-13-01'] + ANSWERS)
        self.assertIn('Date required', self.err)
        self.assertIn('Missing: date, account, part. Use (u)pdate.',
                      self.err)
        self.assertIn('Date must match format YYYYMMDD', self.err)
        self.assertEqual(self.results(document)['review']['data'], DATA)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_update_prefilled_with_entered_values(self):
        document = self.make_document(classify=None, transcript=None)
        _, _, gt, _, _ = self.run_manual(
            keys='uc', answers=ANSWERS + ['20261003', 'amazon', 'receipt'])
        self.assertEqual(self.prompts(gt)[3:], [
            ('Date: ', [], '20261002'), ('Account: ', ['amazon'], 'amazon'),
            ('Part: ', [], 'receipt')])
        self.assertEqual(self.results(document)['review']['data']['date'],
                         '20261003')

    def test_skip(self):
        document = self.make_document(classify=None, transcript=None)
        _, command, _, _, _ = self.run_manual(keys='x', answers=ANSWERS)
        self.assertNotIn('review', self.results(document))
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_learned_values_recorded(self):
        # AC 7
        self.make_document(classify=None, transcript=None)
        self.run_manual(keys='c', answers=['20261002', 'Royal Bank', 'x'])
        store = yaml.safe_load(values_path(self.target).read_text())
        self.assertEqual(store['account']['royal-bank']['count'], 1)

    def test_only_reviews_untranscribed_documents(self):
        document = self.make_document(classify=None, transcript=None)
        _, command, _, _, _ = self.run_manual(keys='c', answers=ANSWERS,
                                              only=True)
        self.assertEqual(command.status, 'Reviewed 1 file')
        self.assertIn('review', self.results(document))

    def test_flag_only_on_review_and_stow(self):
        from filez4eva.command.classify_command import ClassifyCommand
        from filez4eva.command.stow_command import StowCommand
        from filez4eva.command.transcribe_command import TranscribeCommand
        self.assertTrue(ReviewCommand.manual_ok)
        self.assertTrue(StowCommand.manual_ok)
        self.assertFalse(ClassifyCommand.manual_ok)
        self.assertFalse(TranscribeCommand.manual_ok)


class TestReviewAgain(ReviewTestCase):
    """#102, #117: review ID re-opens a document's saved review (it was
    review --again ID)"""

    REVIEW = {'at': '2026-10-01T09:00:00-07:00', 'cabinet': 'default',
              'data': {'date': '20261001', 'account': 'amazon',
                       'part': 'old'}}

    NEW = ['20261002', 'amazon', 'receipt-2']

    def reviewed(self, name=f'{STAMP}.pdf', **kwargs):
        return self.make_document(name, review=self.REVIEW, **kwargs)

    def sidecar(self, document):
        return Path(f'{document}.yml').read_text()

    def test_update_replaces_the_review(self):
        # AC 1: shown as a proposal from classify, with the menu
        document = self.reviewed()
        out, command, gt, e, t = self.run_command(
            keys='u', answers=self.NEW, path=document.name)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(command.status, 'Reviewed 1 file')
        self.assertEqual(self.prompts(gt)[0], ('Date: ', [], '20261002'))
        for line in [f'Reviewing {STAMP}.pdf (Scan 1.PDF)',
                     'Summary: Amazon.ca order receipt for a USB hub',
                     'Part: receipt',
                     '(c)onfirm (u)pdate (r)edo (x)skip (p)review '
                     '(d)elete (q)uit', 'Reviewed']:
            self.assertIn(line, self.err)
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'default',
            'data': {'date': '20261002', 'account': 'amazon',
                     'part': 'receipt-2'}})

    def test_confirm_replaces_the_review(self):
        document = self.reviewed()
        _, command, gt, _, _ = self.run_command(keys='c',
                                                path=document.name)
        gt.assert_not_called()
        self.assertEqual(self.results(document)['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})

    def test_other_results_kept(self):
        # AC 2
        document = self.reviewed()
        before = self.results(document)
        self.run_command(keys='u', answers=self.NEW, path=document.name)
        after = self.results(document)
        self.assertEqual(list(after), list(before))
        for stage in ['ingest', 'transcribe', 'given', 'classify']:
            self.assertEqual(after[stage], before[stage])

    def test_given_data_kept_and_shown(self):
        # AC 2: given values stay as they are, marked (given)
        document = self.make_document(review=self.REVIEW)
        data = read_sidecar(document)
        data['results']['given']['data'] = {'date': '20261002'}
        write_sidecar(document, data)
        self.run_command(keys='u', answers=self.NEW, path=document.name)
        self.assertIn('Date: 20261002 (given)', self.err)
        self.assertEqual(self.results(document)['given'], {
            'at': AT, 'cabinet': 'default', 'data': {'date': '20261002'}})

    def test_redo_still_reclassifies(self):
        # AC 2
        document = self.reviewed()
        _, command, _, e, _ = self.run_command(keys='rc',
                                               path=document.name)
        e.assert_called_once()
        self.assertEqual(self.results(document)['review']['data'], DATA)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_only_the_named_document(self):
        document = self.reviewed()
        other = self.make_document(f'{SECOND}.pdf')
        out, command, _, _, _ = self.run_command(keys='c',
                                                 path=document.name)
        self.assertEqual(out, str(document))
        self.assertNotIn('review', self.results(other))

    def test_every_form_of_id(self):
        # AC 9: --again takes any form from AC 1
        for form in [STAMP, f'{STAMP}.pdf', f'{STAMP}.pdf.md',
                     f'{STAMP}.pdf.yml', 'intake', 'intake.md',
                     'intake.yml']:
            with self.subTest(form=form):
                document = self.reviewed()
                if form.startswith('intake'):
                    form = str(document) + form[len('intake'):]
                out, command, _, _, _ = self.run_command(keys='c',
                                                         path=form)
                self.assertEqual(out, str(document))
                self.assertEqual(command.status, 'Reviewed 1 file')
                for path in self.intake.iterdir():
                    path.unlink()

    def test_stowed_document(self):
        self.reviewed()
        archive = self.intake / 'archive'
        archive.mkdir()
        sidecar = archive / f'{SECOND}.pdf.yml'
        sidecar.write_text('results: {}')
        # #118: a stowed document is redone, if its archived sidecar
        # records where it was stowed
        with self.assertRaisesRegex(
                Filez4EvaError, f"{SECOND} can't be redone: its sidecar "
                f"{sidecar} can't be read or records no stow location"):
            self.run_command(path=SECOND)

    def test_recorded_from_given_data_is_reviewed_by_hand(self):
        # A review recorded straight from complete given data has no
        # classify: #131: nothing is classified, the review is re-opened as
        # under --manual, with the given values, and no give
        document = self.make_document(classify=None)
        data = read_sidecar(document)
        data['results']['given'] = {'at': AT, 'cabinet': 'default',
                                    'data': DATA}
        data['results']['review'] = {'at': AT, 'input': True,
                                     'cabinet': 'default', 'data': DATA}
        write_sidecar(document, data)
        _, command, gt, e, t = self.run_command(
            keys='c', answers=self.NEW, path=document.name)
        t.assert_not_called()
        e.assert_not_called()
        self.assertEqual(self.prompts(gt)[0], ('Date: ', [], '20261002'))
        self.assertIn('Part: receipt (given)', self.err)
        results = self.results(document)
        self.assertEqual(results['review']['data']['part'], 'receipt-2')
        self.assertNotIn('input', results['review'])
        self.assertNotIn('classify', results)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_reviewed_without_transcript_is_reviewed_by_hand(self):
        # Reviewed with --manual: #131: re-opened as under --manual, with
        # nothing transcribed or classified
        document = self.make_document(classify=None, transcript=None,
                                      review=self.REVIEW)
        _, command, gt, e, t = self.run_command(keys='c', answers=self.NEW,
                                                path=document.name)
        t.assert_not_called()
        e.assert_not_called()
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        results = self.results(document)
        self.assertNotIn('transcribe', results)
        self.assertEqual(results['review']['data']['part'], 'receipt-2')
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_manual(self):
        # AC 4: no AI; blank prompts; classify ignored and kept
        document = self.reviewed()
        _, command, gt, e, t = self.run_command(
            keys='c', answers=self.NEW, path=document.name, manual=True,
            extract=AssertionError, transcribe=AssertionError)
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        results = self.results(document)
        self.assertEqual(results['review']['data']['part'], 'receipt-2')
        self.assertEqual(results['classify'], CLASSIFY)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_manual_without_transcript(self):
        document = self.make_document(classify=None, transcript=None,
                                      review=self.REVIEW)
        _, command, _, _, _ = self.run_command(
            keys='c', answers=self.NEW, path=document.name, manual=True,
            extract=AssertionError, transcribe=AssertionError)
        self.assertNotIn('transcribe', self.results(document))
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_quit_keeps_the_old_review(self):
        # AC 5
        document = self.reviewed()
        before = self.sidecar(document)
        out, command, _, _, _ = self.run_command(keys='q',
                                                 path=document.name)
        self.assertEqual(out, '')
        self.assertEqual(command.status, 'Quit')
        self.assertEqual(self.sidecar(document), before)

    def test_skip_keeps_the_old_review(self):
        document = self.reviewed()
        before = self.sidecar(document)
        _, command, _, _, _ = self.run_command(keys='x',
                                               path=document.name)
        self.assertEqual(command.status, 'Skipped 1 file')
        self.assertEqual(self.sidecar(document), before)

    def test_empty_update_then_quit_keeps_the_old_review(self):
        document = self.reviewed()
        before = self.sidecar(document)
        self.run_command(keys='uq', answers=[''], path=document.name)
        self.assertEqual(self.sidecar(document), before)

    def test_interrupt_keeps_the_old_review(self):
        document = self.reviewed()
        before = self.sidecar(document)
        with patch.object(ReviewCommand, 'update',
                          side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.run_command(keys='u', path=document.name)
        self.assertEqual(self.sidecar(document), before)

    def test_manual_quit_keeps_the_old_review(self):
        document = self.reviewed()
        before = self.sidecar(document)
        self.run_command(keys='q', answers=[''], path=document.name,
                         manual=True)
        self.assertEqual(self.sidecar(document), before)

    def test_not_in_intake(self):
        # AC 6
        document = self.reviewed()
        before = self.sidecar(document)
        with self.assertRaisesRegex(
                Filez4EvaError, 'nope.pdf: no such document in the intake'):
            self.run_command(path='nope.pdf')
        self.assertEqual(self.sidecar(document), before)

    def test_outside_intake(self):
        source = self.make('scan.pdf')
        with self.assertRaisesRegex(Filez4EvaError, '.* is not an '
                                    'ingested document; new files go through '
                                    'ingest'):
            self.run_command(path=str(source))
        self.assertTrue(source.is_file())

    def test_no_saved_review_is_reviewed(self):
        # review ID on a document with no review reviews it as usual
        document = self.make_document()
        out, command, _, e, _ = self.run_command(path=document.name,
                                                 keys='c')
        e.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(self.results(document)['review']['data'], DATA)
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_several_documents(self):
        # Every named document is re-opened, in the order given, with
        # those never reviewed reviewed as usual
        document = self.reviewed()
        other = self.make_document(f'{SECOND}.pdf')
        out, command, _, _, _ = self.run_command(
            path=[other.name, document.name], keys='cu', answers=self.NEW)
        self.assertEqual(out.splitlines(), [str(other), str(document)])
        self.assertEqual(self.results(other)['review']['data'], DATA)
        self.assertEqual(self.results(document)['review']['data']['part'],
                         'receipt-2')
        self.assertEqual(command.status, 'Reviewed 2 files')

    def test_equal_given_data_is_fine(self):
        # The re-opened review keeps its saved cabinet and given data;
        # values equal to the saved review are fine, and never skip the
        # menu
        document = self.reviewed()
        _, command, gt, _, _ = self.run_command(
            path=document.name, keys='c', cabinet='default',
            date='20261001')
        self.assertIn('(c)onfirm', self.err)
        self.assertEqual(self.results(document)['review']['data'], DATA)
        self.assertNotIn('data', self.results(document)['given'])

    def test_different_given_data_fails_the_document(self):
        document = self.reviewed()
        before = self.sidecar(document)
        for vals in [{'date': '20261003'}, {'field': ['part=x']},
                     {'stdin': 'data:\n  part: x\n'}]:
            with self.subTest(vals=vals):
                with self.assertRaisesRegex(Filez4EvaError,
                                            '1 of 1 file failed'):
                    self.run_command(path=document.name, **vals)
                self.assertIn('is already reviewed with', self.err)
        self.assertEqual(self.sidecar(document), before)

    def test_again_is_gone(self):
        # #117 AC 7: the usual error for an unknown option
        from test.test_app import start
        _, expected, _ = start('review', '--no-such-option', STAMP)
        _, err, code = start('review', '--again', STAMP)
        # WizLib 5: a usage error exits with status 2
        self.assertEqual(code, 2)
        self.assertIn('unrecognized arguments: --again', err)
        self.assertEqual(err, expected.replace('--no-such-option',
                                               '--again'))

    def test_without_an_id_reopened_too(self):
        # #131 AC 2: with no IDs, a review still in the intake is
        # re-opened as with its ID
        document = self.reviewed()
        before = self.sidecar(document)
        _, command, _, _, _ = self.run_command(keys='q')
        self.assertIn('Part: receipt', self.err)
        self.assertEqual(command.status, 'Quit')
        self.assertEqual(self.sidecar(document), before)

    def test_help(self):
        from test.test_app import start
        out, _, code = start('review', '--help')
        self.assertEqual(code, 0)
        out = ' '.join(out.split())
        self.assertNotIn('--again', out)
        self.assertIn('`filez4eva review ID` re-opens the review a '
                      'document already has', out)
        for name in ['classify', 'stow']:
            with self.subTest(name=name):
                out, _, _ = start(name, '--help')
                self.assertNotIn('--again', out)


class TestReviewUnsupportedFileType(ReviewTestCase):
    """#106: review of a file transcribe can't handle skips transcribe and
    classify and prompts as with --manual"""

    DOCX = b'PK\x03\x04\x00\xff\x00'

    def docx_document(self):
        document = self.intake / f'{STAMP}.docx'
        document.write_bytes(self.DOCX)
        write_sidecar(document, {'results': {'ingest': {
            'at': AT, 'original-name': 'letter.docx', 'source': {}}}})
        return document

    def test_reviewed_without_ai(self):
        # AC 2, 4, 6
        document = self.docx_document()
        out, command, gt, e, t = self.run_command(
            keys='c', answers=ANSWERS, transcribe=AssertionError,
            extract=AssertionError)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        results = self.results(document)
        self.assertEqual(list(results), ['ingest', 'given', 'review'])
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(self.intake_names(),
                         [f'{STAMP}.docx', f'{STAMP}.docx.yml'])
        self.assertEqual(command.status, 'Reviewed 1 file')
        self.assertEqual(self.err.count("Can't transcribe"), 1)
        self.assertIn(f"Can't transcribe {STAMP}.docx (unsupported file "
                      "type .docx); classification skipped", self.err)

    def test_update(self):
        # AC 5: the normal menu follows the prompts
        document = self.docx_document()
        _, command, gt, _, _ = self.run_command(
            keys='u', answers=ANSWERS + ['20261003', 'amazon', 'receipt'],
            extract=AssertionError)
        self.assertEqual(self.prompts(gt)[3:], [
            ('Date: ', [], '20261002'), ('Account: ', ['amazon'], 'amazon'),
            ('Part: ', [], 'receipt')])
        self.assertEqual(self.results(document)['review']['data']['date'],
                         '20261003')
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_skip(self):
        document = self.docx_document()
        _, command, _, _, _ = self.run_command(
            keys='x', answers=ANSWERS, extract=AssertionError)
        self.assertNotIn('review', self.results(document))
        self.assertEqual(command.status, 'Skipped 1 file')

    def test_redo_with_one_cabinet_prompts_again(self):
        # AC 5: no AI on redo
        document = self.docx_document()
        _, _, gt, _, _ = self.run_command(
            keys='rc', answers=['20261003', 'amazon', 'letter'] + ANSWERS,
            extract=AssertionError)
        self.assertEqual(len(self.prompts(gt)), 6)
        self.assertEqual(self.results(document)['review']['data'], DATA)
        self.assertNotIn('classify', self.results(document))

    def test_reopened_by_id(self):
        document = self.docx_document()
        self.run_command(keys='c', answers=ANSWERS, extract=AssertionError)
        _, command, gt, _, _ = self.run_command(
            keys='c', answers=['20261003', 'amazon', 'receipt'],
            path=document.name, extract=AssertionError)
        self.assertEqual(self.results(document)['review']['data']['date'],
                         '20261003')
        self.assertEqual(command.status, 'Reviewed 1 file')

    def test_classify_still_fails(self):
        # Out of scope: classify through classify never files it by hand;
        # #131: it isn't at classify, so it is left alone, and fails named
        from filez4eva.command.classify_command import ClassifyCommand
        self.docx_document()
        self.command_class = ClassifyCommand
        _, command, _, _, _ = self.run_command(extract=AssertionError)
        self.assertEqual(command.status,
                         'Nothing to classify (1 file at an earlier stage)')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(STAMP, extract=AssertionError)
        self.assertIn(f'Not transcribed yet: run filez4eva transcribe '
                      f'{STAMP}', self.err)
        self.assertNotIn("Can't transcribe", self.err)

    def test_other_transcription_errors_fail_as_before(self):
        # AC 7, in a run that starts at transcribe and goes on to review
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(new=self.make('Scan 1.PDF'),
                             transcribe=APIError('nope'),
                             extract=AssertionError)
        self.assertIn('Failed to transcribe', self.err)
        self.assertIn('Transcription failed: nope', self.err)
        self.assertNotIn("Can't transcribe", self.err)
