"""Tests for the stow command (Stower, the stow logic it uses, is in
test_stow.py)"""

import os
import shutil
from pathlib import Path
from unittest.mock import patch

import yaml

from filez4eva import Filez4EvaApp
from filez4eva.command.classify_command import ClassifyCommand
from filez4eva.command.review_command import ReviewCommand
from filez4eva.command.stow_command import StowCommand
from filez4eva.command.transcribe_command import TranscribeCommand
from filez4eva.error import Filez4EvaError
from filez4eva.command.ingest_command import read_sidecar, write_sidecar
from filez4eva.fields import load_store
from filez4eva.stage import stage_line

from kwark.ai import APIError

from test import ingest, plain
from test.test_command_review import (
    ANSWERS, AT, CLASSIFY, DATA, EXTRACT, PATTERN, SECOND, STAMP,
    TRANSCRIBE, ReviewTestCase)


REVIEW = {'at': AT, 'cabinet': 'default', 'data': DATA}

MEMORY = {'date': '20261002', 'event': 'grandma-bday', 'part': 'cake'}


def recording(calls: list, command_class):
    """Patch a stage command's act to note (stage, document name) in calls
    before running it"""
    original = command_class.act

    def act(self, path):
        calls.append((command_class.stage, Path(path).name))
        return original(self, path)
    return patch.object(command_class, 'act', act)


class StowTestCase(ReviewTestCase):
    """The review test setup, running stow"""

    command_class = StowCommand

    @property
    def stowed(self) -> Path:
        """Where the default document goes in the default cabinet"""
        return self.target / '2026' / 'amazon' / '20261002-receipt.pdf'

    @property
    def archive(self) -> Path:
        return self.intake / 'archive'

    def archived(self, name=f'{STAMP}.pdf') -> dict:
        """The results in an archived sidecar"""
        text = (self.archive / f'{name}.yml').read_text()
        return yaml.safe_load(text)['results']

    def run_review(self, path=None, **kwargs):
        """Run review through stow: #131: stow takes only documents
        already reviewed, so a review then a stow is review's run"""
        self.command_class = ReviewCommand
        kwargs.setdefault('through', None)
        try:
            return self.run_command(path, **kwargs)
        finally:
            self.command_class = StowCommand

    def run_classify(self, path=None, **kwargs):
        self.command_class = ClassifyCommand
        try:
            return self.run_command(path, **kwargs)
        finally:
            self.command_class = StowCommand

    def memories_cabinets(self):
        return self.config(filez4eva_cabinets={
            'accounts': {'target': str(self.target), 'pattern': PATTERN},
            'memories': {'target': str(self.memories),
                         'pattern': '{date.year}/{event}/{date}-{part}'}})


class TestStowSelection(StowTestCase):
    """Documents named by ID (#116) or the intake; #131: only the ones
    ready to stow, never running an earlier stage"""

    def test_no_path_is_the_intake(self):
        self.make_document(review=REVIEW)
        out, command, gt, e, t = self.run_command()
        gt.assert_not_called()
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_file_outside_intake_runs_every_stage(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, t = self.run_command(new=source, keys='c',
                                                 answers=ANSWERS)
        self.assertFalse(source.exists())
        t.assert_called_once()
        e.assert_called_once()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(list(self.archived()), [
            'ingest', 'transcribe', 'given', 'classify', 'review', 'stow'])
        self.assertEqual(
            command.status, 'Transcribed 1 file | '
            'Classified 1 file | Reviewed 1 file | Stowed 1 file')

    def test_directory_top_level_only(self):
        self.make('a.pdf')
        self.make('b.pdf', content='other')
        self.make('.hidden')
        self.make('inner.pdf', where=self.source / 'sub')
        out, command, _, _, _ = self.run_command(
            new=self.source, keys='uu',
            answers=ANSWERS + ['20261003', 'amazon', 'receipt'])
        self.assertEqual(out.splitlines(), [
            str(self.stowed),
            str(self.target / '2026' / 'amazon' / '20261003-receipt.pdf')])
        self.assertEqual(sorted(p.name for p in self.source.iterdir()),
                         ['.hidden', 'sub'])
        self.assertEqual(sorted(p.name for p in self.archive.iterdir()),
                         [f'{STAMP}.pdf.yml', f'{SECOND}.pdf.yml'])

    def test_document_given_by_id(self):
        document = self.make_document(review=REVIEW)
        other = self.make_document(f'{SECOND}.pdf', review=REVIEW)
        out, _, _, _, _ = self.run_command(path=[document.name])
        self.assertEqual(out, str(self.stowed))
        self.assertTrue(other.is_file())
        self.assertNotIn('stow', self.results(other))

    def run_app(self, *args):
        """Run stow via the app with a configuration file; return (stdout,
        stderr, exit code)"""
        config = self.dir / 'config.yml'
        config.write_text(yaml.safe_dump({'filez4eva': {
            'intake': str(self.intake), 'target': str(self.target),
            'pattern': PATTERN}}))
        code = 0
        with patch(TRANSCRIBE) as t, patch(EXTRACT) as e, \
                self.patch_stream(''), self.patchout() as o, \
                self.patcherr() as err:
            try:
                Filez4EvaApp.start('--config', str(config), 'stow',
                                   *[str(a) for a in args])
            except SystemExit as exit:
                code = exit.code
            o.seek(0)
            err.seek(0)
            t.assert_not_called()
            e.assert_not_called()
            return o.read(), err.read(), code

    def test_reviewed_document_is_not_offered(self):
        self.make_document(review=REVIEW)
        _, command, gt, _, _ = self.run_command()
        gt.assert_not_called()
        self.assertNotIn('(c)onfirm', self.err)

    def test_unreviewed_document_is_left_alone(self):
        # #131 AC 1: stow never reviews; review then stows it
        document = self.make_document()
        before = Path(f'{document}.yml').read_text()
        out, command, gt, e, t = self.run_command()
        gt.assert_not_called()
        e.assert_not_called()
        t.assert_not_called()
        self.assertNotIn('(c)onfirm', self.err)
        self.assertEqual(out, '')
        self.assertEqual(command.status,
                         'Nothing to stow (1 file at an earlier stage)')
        self.assertEqual(Path(f'{document}.yml').read_text(), before)
        out, command, _, _, _ = self.run_review(keys='c')
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assertEqual(self.archived()['review'], REVIEW)

    def test_each_document_stowed_straight_after_review(self):
        self.make_document()
        self.make_document(f'{SECOND}.pdf')
        seen = []

        def answers():
            for answer in ANSWERS + ['20261003', 'amazon', 'receipt']:
                seen.append(self.stowed.is_file())
                yield answer

        self.run_review(keys='uu', answers=answers())
        # The first document is in the cabinet before the second is asked
        self.assertEqual(seen, [False] * 3 + [True] * 3)

    def test_bad_config_fails_before_anything_moves(self):
        document = self.make_document(review=REVIEW)
        with self.assertRaisesRegex(Filez4EvaError, 'No target'):
            self.run_command(STAMP, config={
                'filez4eva_intake': str(self.intake)})
        self.assertTrue(document.is_file())

    def test_archive_is_never_a_document(self):
        self.make('old.pdf', where=self.archive)
        out, command, _, _, _ = self.run_command()
        self.assertEqual(command.status,
                         'Nothing to stow: the intake is empty')
        with self.assertRaisesRegex(Filez4EvaError,
                                    'not an ingested document'):
            self.run_command(self.archive)

    def test_no_path_ingests_nothing(self):
        self.make_document(review=REVIEW)
        stray = self.make('stray.pdf', where=self.intake)
        source = self.make('new.pdf')
        out, command, _, _, t = self.run_command()
        t.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Stowed 1 file')
        self.assertIn(f'Not ingested: {stray}', self.err)
        self.assertTrue(stray.is_file())
        self.assertTrue(source.is_file())
        self.assertEqual(self.intake_names(), ['archive', 'stray.pdf'])

    def test_path_run_leaves_intake_documents_alone(self):
        reviewed = self.make_document(review=REVIEW)
        transcribed = self.make_document(f'{SECOND}.pdf', classify=None,
                                         transcript=None)
        self.make('new.pdf', content='new')
        out, command, _, e, t = self.run_command(
            new=self.source, keys='u',
            answers=['20261003', 'amazon', 'receipt'])
        new = '20261025-140307-044.pdf'
        self.assertEqual(out, str(self.target / '2026' / 'amazon' /
                                  '20261003-receipt.pdf'))
        t.assert_called_once()
        self.assertEqual(t.call_args.args[0].name, new)
        e.assert_called_once()
        self.assertEqual(command.status,
                         'Transcribed 1 file | '
                         'Classified 1 file | Reviewed 1 file | '
                         'Stowed 1 file')
        self.assertTrue(reviewed.is_file())
        self.assertNotIn('stow', self.results(reviewed))
        self.assertEqual(list(self.results(transcribed)), ['ingest'])

    def test_path_in_intake_from_app(self):
        document = self.make_document(review=REVIEW)
        out, err, code = self.run_app(document)
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(self.stowed))
        self.assertFalse(document.exists())

    def test_new_file_from_app_is_an_error(self):
        # AC 8
        source = self.make('bill.pdf')
        document = self.make_document(review=REVIEW)
        out, err, code = self.run_app(STAMP, source)
        self.assertEqual(code, 1)
        self.assertIn(f'{source} is not an ingested document; new files go '
                      f'through ingest first: filez4eva ingest {source}',
                      ' '.join(err.split()))
        self.assertTrue(document.is_file())
        self.assertTrue(source.is_file())
        self.assertFalse(self.stowed.exists())

    def test_stowed_document_is_stowed_again(self):
        # #118: stow ID on a stowed document takes it out and stows it
        # again with its record, where it was, by any form of its ID
        self.make_document(review=REVIEW)
        self.run_command()
        archived = (self.archive / f'{STAMP}.pdf.yml').read_text()
        for form in [STAMP, f'{STAMP}.pdf', f'{STAMP}.pdf.yml',
                     str(self.archive / f'{STAMP}.pdf.yml'),
                     str(self.archive / f'{STAMP}.pdf.md')]:
            with self.subTest(form=form):
                out, command, _, _, _ = self.run_command([form])
                self.assertEqual(out, str(self.stowed))
                self.assertEqual(command.status, 'Stowed 1 file')
                self.assertTrue(self.stowed.is_file())
                self.assertEqual(self.intake_names(), ['archive'])
                self.assertEqual(
                    (self.archive / f'{STAMP}.pdf.yml').read_text(),
                    archived)

    def test_two_documents_by_id(self):
        first = self.make_document(review=REVIEW)
        second = self.make_document(f'{SECOND}.pdf', review=dict(
            REVIEW, data=dict(DATA, date='20261003')))
        other = self.make_document('20261025-140307-044.pdf',
                                   review=dict(REVIEW, data=dict(
                                       DATA, date='20261005')))
        calls = []
        with recording(calls, StowCommand):
            out, command, _, _, _ = self.run_command(
                path=[second.name, str(first)])
        # In the order given
        self.assertEqual(calls, [('stow', second.name),
                                 ('stow', first.name)])
        self.assertEqual(out.splitlines(), [
            str(self.target / '2026' / 'amazon' / '20261003-receipt.pdf'),
            str(self.stowed)])
        self.assertTrue(other.is_file())
        self.assertNotIn('stow', self.results(other))

    def test_named_document_not_ready_fails(self):
        # #131 AC 3: stow ID never runs an earlier stage
        reviewed = self.make_document(review=REVIEW)
        for document, message in [
                (self.make_document(f'{SECOND}.pdf', classify=None,
                                    transcript=None),
                 f'Not transcribed yet: run filez4eva transcribe {SECOND}'),
                (self.make_document('20261025-140307-044.pdf'),
                 'Not reviewed yet: run filez4eva review '
                 '20261025-140307-044')]:
            with self.subTest(document=document.name):
                before = Path(f'{document}.yml').read_text()
                with self.assertRaisesRegex(Filez4EvaError,
                                            '1 of 1 file failed'):
                    self.run_command(path=[document.name],
                                     transcribe=AssertionError,
                                     extract=AssertionError)
                self.assertIn(f'Failed to stow {document}: {message}',
                              self.err)
                self.assertNotIn('(c)onfirm', self.err)
                self.assertEqual(Path(f'{document}.yml').read_text(), before)
        self.assertTrue(reviewed.is_file())

    def test_nothing_to_stow_from_app(self):
        out, err, code = self.run_app()
        self.assertEqual(code, 0)
        self.assertEqual(out, '')
        self.assertEqual(err, 'Nothing to stow: the intake is empty\n')


class TestStowing(StowTestCase):
    """AC 2: move the file and transcript, write results.stow, archive
    X.yml, never overwrite, use the reviewed cabinet and data"""

    def test_moves_file_and_transcript_and_archives_sidecar(self):
        document = self.make_document(review=REVIEW)
        self.run_command()
        self.assertEqual(self.stowed.read_text(), '%PDF fake')
        self.assertTrue(Path(f'{self.stowed}.md').is_file())
        self.assertFalse(document.exists())
        self.assertEqual(self.intake_names(), ['archive'])
        results = self.archived()
        self.assertEqual(results['stow'], {'at': AT,
                                           'location': str(self.stowed)})
        self.assertEqual(results['review'], REVIEW)
        self.assertEqual(results['classify'], CLASSIFY)

    def test_parallel_transcript(self):
        self.make_document(review=REVIEW)
        root = self.dir / 'transcripts'
        self.run_command(config=self.config(
            filez4eva_transcripts_location='parallel',
            filez4eva_transcripts_root=str(root)))
        self.assertTrue(self.stowed.is_file())
        self.assertTrue((root / 'default' / '2026' / 'amazon' /
                         '20261002-receipt.pdf.md').is_file())
        self.assertFalse(Path(f'{self.stowed}.md').exists())

    def test_reviewed_document_needs_no_transcript(self):
        # #100: e.g. reviewed with --manual; stowed with no transcript,
        # and never transcribed
        document = self.make_document(transcript=None, classify=None,
                                      review=REVIEW)
        _, command, _, e, t = self.run_command(
            transcribe=AssertionError, extract=AssertionError)
        t.assert_not_called()
        e.assert_not_called()
        self.assertEqual(command.status, 'Stowed 1 file')
        self.assertTrue(self.stowed.is_file())
        self.assertFalse(Path(f'{self.stowed}.md').exists())
        self.assertFalse(document.exists())

    def test_stowing_a_reviewed_document_leaves_counts_alone(self):
        # #75: values are counted when the record is reviewed, not here
        self.make_document(review=dict(REVIEW, data=dict(
            DATA, account='royal-bank')))
        before = load_store(self.target)
        _, command, _, _, _ = self.run_command()
        self.assertEqual(command.status, 'Stowed 1 file')
        self.assertTrue(self.stowed.parent.parent.joinpath(
            'royal-bank', '20261002-receipt.pdf').is_file())
        self.assertEqual(load_store(self.target), before)

    def test_confirmed_then_stowed_counts_once(self):
        self.make_document()
        _, command, _, _, _ = self.run_review(keys='c')
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assertEqual(load_store(self.target)['account']['amazon']['count'],
                         4)

    def test_complete_given_data_counts_once(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, _ = self.run_command(
            new=source, date='20261002',
            field=['account=amazon', 'part=receipt'])
        e.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        store = load_store(self.target)
        self.assertEqual(store['account']['amazon']['count'], 4)
        self.assertEqual(store['part']['receipt']['count'], 1)

    def test_values_stay_counted_when_stow_fails(self):
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        document = self.make_document()
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
            self.run_review(keys='c')
        # #131 AC 4: the stage that failed
        self.assertIn(f'Failed to stow {document}: File already exists',
                      self.err)
        self.assertIn('review', self.results(document))
        self.assertEqual(load_store(self.target)['account']['amazon']['count'],
                         4)

    def test_uses_reviewed_cabinet_not_classified_one(self):
        # A sidecar from before results.given, whose cabinet was changed
        # at review
        self.make_document(
            classify=dict(CLASSIFY, cabinet='accounts'), given=None,
            review={'at': AT, 'cabinet': 'memories', 'data': MEMORY})
        out, _, _, _, _ = self.run_command(config=self.memories_cabinets(),
                                           cabinet='memories')
        expected = self.memories / '2026' / 'grandma-bday' / \
            '20261002-cake.pdf'
        self.assertEqual(out, str(expected))
        self.assertTrue(expected.is_file())
        self.assertFalse((self.target / '2026').exists())

    def test_old_shape_sidecar_is_reviewed_and_stowed(self):
        # Classified before results.given: the cabinet is in
        # results.classify, and review doesn't ask for it
        self.make_document(classify=dict(CLASSIFY, cabinet='memories'),
                           given=None)
        out, _, gt, e, _ = self.run_review(
            config=self.memories_cabinets(), keys='u',
            answers=['20261002', 'grandma-bday', 'cake'])
        e.assert_not_called()
        self.assertNotIn('Cabinet: ', [p[0] for p in self.prompts(gt)])
        expected = self.memories / '2026' / 'grandma-bday' / \
            '20261002-cake.pdf'
        self.assertEqual(out, str(expected))
        self.assertEqual(self.archived()['review']['cabinet'], 'memories')
        self.assertEqual(self.archived()['classify']['cabinet'], 'memories')

    def test_hand_edited_number_is_used_as_text(self):
        self.make_document(review=dict(REVIEW, data=dict(
            DATA, date=20261002)))
        out, _, _, _, _ = self.run_command()
        self.assertEqual(out, str(self.stowed))

    def test_existing_file_in_cabinet_is_not_overwritten(self):
        document = self.make_document(review=REVIEW)
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command()
        self.assertIn('File already exists', self.err)
        self.assertEqual(self.stowed.read_text(), 'already here')
        self.assertTrue(document.is_file())
        self.assertEqual(self.intake_names(), [
            f'{STAMP}.pdf', f'{STAMP}.pdf.md', f'{STAMP}.pdf.yml',
            'archive'])
        self.assertNotIn('stow', self.results(document))

    def test_existing_transcript_in_cabinet_is_not_overwritten(self):
        document = self.make_document(review=REVIEW)
        transcript = Path(f'{self.stowed}.md')
        transcript.parent.mkdir(parents=True)
        transcript.write_text('old')
        with self.assertRaises(Filez4EvaError):
            self.run_command()
        self.assertEqual(transcript.read_text(), 'old')
        self.assertFalse(self.stowed.exists())
        self.assertTrue(document.is_file())

    def test_existing_archived_sidecar_fails_before_moving(self):
        document = self.make_document(review=REVIEW)
        self.make(f'{STAMP}.pdf.yml', content='old', where=self.archive)
        with self.assertRaises(Filez4EvaError):
            self.run_command()
        self.assertIn(f'File already exists at {self.archive}', self.err)
        self.assertEqual((self.archive / f'{STAMP}.pdf.yml').read_text(),
                         'old')
        self.assertTrue(document.is_file())
        self.assertFalse(self.stowed.exists())

    def test_archive_failure_after_stowing_is_reported(self):
        self.make_document(review=REVIEW)
        with patch('filez4eva.command.stow_command.record_result',
                   side_effect=OSError('disk full')), \
                self.assertRaises(Filez4EvaError):
            self.run_command()
        self.assertIn(f'Stowed to {self.stowed}, but could not archive',
                      self.err)
        self.assertIn('disk full', self.err)
        self.assertTrue(self.stowed.is_file())

    def test_bad_review_results(self):
        for review, message in [
                ('yes', 'results.review must be a mapping'),
                ({'data': DATA}, 'results.review has no cabinet'),
                ({'cabinet': 'nope', 'data': DATA}, 'Unknown cabinet nope'),
                ({'cabinet': 'default', 'data': 'x'},
                 'results.review data must be a mapping'),
                ({'cabinet': 'default'}, 'Date must match'),
                ({'cabinet': 'default', 'data': dict(DATA, account=None)},
                 'No value for field account')]:
            with self.subTest(review=review):
                document = self.make_document(review=review)
                with self.assertRaises(Filez4EvaError):
                    self.run_command()
                self.assertIn(message, self.err)
                self.assertTrue(document.is_file())
                self.assertNotIn('stow', self.results(document))


class TestStowErrors(StowTestCase):
    """AC 4: a failure is reported, the run carries on, and the exit code
    is non-zero"""

    def test_failure_carries_on(self):
        failing = self.make_document(review=REVIEW)
        self.make_document(f'{SECOND}.pdf', review=dict(REVIEW, data=dict(
            DATA, date='20261003')))
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_command()
        self.assertIn(f'Failed to stow {failing}', self.err)
        self.assertTrue(failing.is_file())
        self.assertTrue((self.target / '2026' / 'amazon' /
                         '20261003-receipt.pdf').is_file())
        self.assertTrue((self.archive / f'{SECOND}.pdf.yml').is_file())

    def test_failing_classification_carries_on(self):
        self.make_document(classify=None)
        self.make_document(f'{SECOND}.pdf', review=REVIEW)
        with self.assertRaises(Filez4EvaError):
            self.run_review(new=self.make('Scan 1.PDF'),
                            extract=Filez4EvaError('bad'))
        self.assertIn('Failed to classify', self.err)
        # Stow then takes only the reviewed one
        _, command, _, e, _ = self.run_command(extract=AssertionError)
        e.assert_not_called()
        self.assertEqual(command.status, 'Stowed 1 file')
        self.assertTrue(self.stowed.is_file())


class TestStowMenu(StowTestCase):
    """AC 5: skip, preview, delete and quit at review"""

    def test_skip_leaves_document_and_second_run_offers_it(self):
        document = self.make_document()
        _, command, _, _, _ = self.run_review(keys='x')
        self.assertEqual(command.status, 'Skipped 1 file')
        self.assertTrue(document.is_file())
        self.assertEqual(self.results(document)['classify'], CLASSIFY)
        self.assertNotIn('review', self.results(document))
        out, command, _, _, _ = self.run_review(keys='c', answers=ANSWERS)
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')

    def test_quit(self):
        first = self.make_document()
        second = self.make_document(f'{SECOND}.pdf')
        out, command, _, _, _ = self.run_review(keys='q')
        self.assertEqual(out, '')
        self.assertEqual(command.status, 'Quit')
        self.assertTrue(first.is_file())
        self.assertTrue(second.is_file())

    def test_delete(self):
        self.make_document()
        _, command, _, _, _ = self.run_review(keys='dY')
        self.assertEqual(command.status, 'Deleted 1 file')
        self.assertEqual(self.intake_names(), [])

    def test_preview(self):
        document = self.make_document()
        with patch('filez4eva.command.review_command.run') as run:
            out, _, _, _, _ = self.run_review(keys='pc', answers=ANSWERS)
        run.assert_called_once_with(['preview', document])
        self.assertEqual(out, str(self.stowed))

    def test_confirm_stows_without_prompting(self):
        self.make_document()
        out, command, gt, _, _ = self.run_review(keys='c')
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')

    def test_redo_then_stow_in_the_new_cabinet(self):
        self.make_document(given='accounts')
        memory = {'data': {'date': '20261002', 'event': 'grandma-bday',
                           'part': 'cake'},
                  'doctype': 'other', 'summary': 'Photo'}
        out, command, gt, e, _ = self.run_review(
            keys='rc', answers=['memories'],
            config=self.memories_cabinets(), result=memory)
        e.assert_called_once()
        self.assertEqual(self.prompts(gt), [
            ('Cabinet: ', ['accounts', 'memories'], 'accounts')])
        stowed = self.memories / '2026' / 'grandma-bday' / \
            '20261002-cake.pdf'
        self.assertEqual(out, str(stowed))
        self.assertTrue(stowed.is_file())
        archived = self.archived()
        self.assertEqual(archived['given']['cabinet'], 'memories')
        self.assertEqual(archived['review']['cabinet'], 'memories')
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')


class TestStowOrder(StowTestCase):
    """The transcribe batch, then one document at a time, the most advanced
    first"""

    def test_every_transcription_before_the_first_classification(self):
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        self.make('c.pdf', content='third')
        calls = []
        with recording(calls, TranscribeCommand), \
                recording(calls, ClassifyCommand), \
                recording(calls, ReviewCommand), \
                recording(calls, StowCommand):
            self.run_command(
                new=self.source, keys='uuu',
                answers=ANSWERS + ['20261003', 'amazon', 'receipt']
                + ['20261004', 'amazon', 'receipt'])
        third = '20261025-140307-044.pdf'
        documents = [f'{STAMP}.pdf', f'{SECOND}.pdf', third]
        self.assertEqual(calls, [('transcribe', d) for d in documents] + [
            (stage, d) for d in documents
            for stage in ['classify', 'review', 'stow']])

    def test_most_advanced_first(self):
        transcribed = self.make_document(classify=None)
        classified = self.make_document(f'{SECOND}.pdf')
        reviewed = self.make_document(
            '20261025-140307-044.pdf',
            review=dict(REVIEW, data=dict(DATA, date='20261005')))
        ingested = self.make_document('20261025-140307-045.pdf',
                                      classify=None, transcript=None)
        calls = []
        with recording(calls, TranscribeCommand), \
                recording(calls, ClassifyCommand), \
                recording(calls, ReviewCommand), \
                recording(calls, StowCommand):
            _, command, _, _, _ = self.run_review(
                keys='uu',
                answers=['20261005', 'amazon', 'receipt']
                + ['20261003', 'amazon', 'receipt'])
        # #131: review re-opens the reviewed one first; nothing earlier
        # than review runs
        self.assertEqual(calls, [
            ('review', reviewed.name), ('stow', reviewed.name),
            ('review', classified.name), ('stow', classified.name)])
        self.assertEqual(command.status, 'Reviewed 2 files | Stowed 2 files')
        self.assertEqual(list(self.results(transcribed)),
                         ['ingest', 'transcribe'])
        self.assertEqual(list(self.results(ingested)), ['ingest'])

    def test_review_ingested_then_stow_it(self):
        first = self.make_document()
        second = self.make_document(f'{SECOND}.pdf')
        self.command_class = ReviewCommand
        self.run_command(keys='c', answers=ANSWERS, path=[first.name])
        self.command_class = StowCommand
        out, command, gt, _, _ = self.run_command(path=[first.name])
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertTrue(second.is_file())
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_transcription_failure_drops_the_document(self):
        self.make('a.pdf')
        self.make('b.pdf', content='second')
        calls = iter([APIError('nope'), '# Hi'])

        def transcribe(*args, **kwargs):
            value = next(calls)
            if isinstance(value, Exception):
                raise value
            return value
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            self.run_command(new=self.source, keys='c', answers=ANSWERS,
                             transcribe=transcribe)
        self.assertIn('Transcription failed: nope', self.err)
        failed = self.intake / f'{STAMP}.pdf'
        self.assertEqual(list(self.results(failed)), ['ingest'])
        self.assertTrue((self.archive / f'{SECOND}.pdf.yml').is_file())

    def test_bad_sidecar_is_reported_in_its_turn(self):
        bad = self.make_document()
        Path(f'{bad}.yml').write_text('- a list')
        self.make_document(f'{SECOND}.pdf', review=REVIEW)
        with self.assertRaisesRegex(Filez4EvaError, '1 of 2 files failed'):
            self.run_command()
        self.assertIn(f'Failed to stow {bad}', self.err)
        self.assertTrue((self.archive / f'{SECOND}.pdf.yml').is_file())


class TestMainUseCase(StowTestCase):
    """AC 5: classify a folder, then stow the intake"""

    def test_classify_then_stow(self):
        self.make('Scan 1.PDF')
        self.make('Scan 2.PDF', content='second')
        self.make('Scan 3.PDF', content='third')
        out, command, gt, _, _ = self.run_classify(new=self.source)
        gt.assert_not_called()
        self.assertEqual(command.status,
                         'Transcribed 3 files | '
                         'Classified 3 files')
        self.assertEqual(list(self.source.iterdir()), [])
        third = f'{STAMP[:-3]}044.pdf'
        # Stow takes none: none is reviewed yet (#131)
        _, command, _, _, _ = self.run_command()
        self.assertEqual(command.status,
                         'Nothing to stow (3 files at an earlier stage)')
        # Confirm the first, skip the second, update the third
        out, command, _, e, t = self.run_review(
            keys='cxu', answers=['20261004', 'amazon', 'invoice'])
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out.splitlines(), [
            str(self.stowed),
            str(self.target / '2026' / 'amazon' / '20261004-invoice.pdf')])
        self.assertEqual(command.status,
                         'Reviewed 2 files | Stowed 2 files | '
                         'Skipped 1 file')
        self.assertEqual(self.intake_names(), [
            f'{SECOND}.pdf', f'{SECOND}.pdf.md', f'{SECOND}.pdf.yml',
            'archive'])
        self.assertEqual(sorted(p.name for p in self.archive.iterdir()),
                         [f'{STAMP}.pdf.yml', f'{third}.yml'])
        # The skipped one is offered again
        out, command, _, _, _ = self.run_review(
            keys='u', answers=['20261003', 'amazon', 'receipt'])
        self.assertEqual(out, str(self.target / '2026' / 'amazon' /
                                  '20261003-receipt.pdf'))
        self.assertEqual(self.intake_names(), ['archive'])
        self.assertEqual(self.archived(SECOND + '.pdf')['ingest'][
            'original-name'], 'Scan 2.PDF')


FLAGS = {'date': '20261002', 'field': ['account=amazon', 'part=receipt']}

INPUT = {'at': AT, 'input': True, 'cabinet': 'default', 'data': DATA}

GIVEN = {'at': AT, 'cabinet': 'default', 'data': DATA}

STDIN = ('cabinet: default\n'
         'data:\n  date: 2026-10-02\n  account: amazon\n  part: receipt\n')


class StowInputTestCase(StowTestCase):
    """Run stow with given data"""

    def assert_stowed_with_input(self, review=INPUT, given=GIVEN):
        self.assertTrue(self.stowed.is_file())
        results = self.archived()
        self.assertEqual(list(results), [
            'ingest', 'transcribe', 'given', 'review', 'stow'])
        self.assertEqual(results['given'], given)
        self.assertEqual(results['review'], review)
        self.assertEqual(results['stow'], {'at': AT,
                                           'location': str(self.stowed)})


class TestStowInput(StowInputTestCase):
    """#74 behaviour 5: complete given data from flags or stdin skips the
    model and the review menu"""

    def test_flags_skip_classify_and_review(self):
        source = self.make('Scan 1.PDF')
        out, command, gt, e, t = self.run_command(new=source, **FLAGS)
        t.assert_called_once()
        e.assert_not_called()
        gt.assert_not_called()
        self.assertNotIn('(c)onfirm', self.err)
        self.assertFalse(source.exists())
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(Path(f'{self.stowed}.md').read_text().count('# Hi'),
                         1)
        self.assertEqual(self.intake_names(), ['archive'])
        self.assert_stowed_with_input()
        self.assertEqual(command.status,
                         'Transcribed 1 file | Given 1 file | Stowed 1 file')

    def test_classify_config_not_needed(self):
        source = self.make('Scan 1.PDF')
        config = self.config()
        del config['filez4eva_doctypes']
        self.run_command(new=source, config=config, **FLAGS)
        self.assert_stowed_with_input()

    def test_stdin_record(self):
        source = self.make('Scan 1.PDF')
        out, _, gt, e, _ = self.run_command(new=source, stdin=STDIN)
        e.assert_not_called()
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assert_stowed_with_input()

    def test_flags_win_over_stdin(self):
        source = self.make('Scan 1.PDF')
        out, _, gt, _, _ = self.run_command(
            new=source, stdin=STDIN.replace('receipt', 'invoice').replace(
                '2026-10-02', '2026-10-09'),
            date='20261002', field=['part=receipt'])
        gt.assert_not_called()
        self.assert_stowed_with_input()

    def test_cabinet_from_flag(self):
        source = self.make('Scan 1.PDF')
        out, _, gt, e, _ = self.run_command(
            new=source, config=self.memories_cabinets(), cabinet='memories',
            date='20261002', field=['event=grandma-bday', 'part=cake'])
        gt.assert_not_called()
        e.assert_not_called()
        expected = self.memories / '2026' / 'grandma-bday' / \
            '20261002-cake.pdf'
        self.assertEqual(out, str(expected))
        self.assertEqual(self.archived()['review'], {
            'at': AT, 'input': True, 'cabinet': 'memories', 'data': MEMORY})

    def test_partial_data_classifies_the_rest(self):
        """Behaviour 8: a missing value is no longer prompted for; the
        model fills it in and the record is reviewed"""
        source = self.make('Scan 1.PDF')
        out, command, gt, e, t = self.run_command(
            new=source, stdin='data:\n  date: 20261002\n  account: amazon\n',
            keys='c', result={'data': {'part': 'receipt'},
                              'doctype': 'receipt', 'summary': 'Receipt'})
        gt.assert_not_called()
        e.assert_called_once()
        schema = e.call_args.args[1]
        self.assertEqual(list(schema['properties']['data']['properties']),
                         ['part'])
        self.assertIn('Date: 20261002 (given)', self.err)
        self.assertIn('Account: amazon (given)', self.err)
        self.assertIn('Part: receipt', self.err)
        self.assertNotIn('Part: receipt (given)', self.err)
        self.assertEqual(out, str(self.stowed))
        results = self.archived()
        self.assertEqual(results['given'], {
            'at': AT, 'cabinet': 'default',
            'data': {'date': '20261002', 'account': 'amazon'}})
        self.assertEqual(results['classify']['data'], DATA)
        self.assertEqual(results['review'], REVIEW)
        self.assertEqual(command.status,
                         'Transcribed 1 file | '
                         'Classified 1 file | Reviewed 1 file | '
                         'Stowed 1 file')

    def test_ingested_document_is_not_ingested_again(self):
        document = self.make_document(classify=None)
        out, command, _, e, t = self.run_command(
            path=[document.name], **FLAGS)
        t.assert_not_called()
        e.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assert_stowed_with_input()
        self.assertEqual(command.status, 'Given 1 file | Stowed 1 file')

    def test_untranscribed_document_is_not_transcribed(self):
        # #131: complete given data stands in for classify and review, but
        # stow never transcribes; transcribe ID carries it on to stow
        document = self.make_document(classify=None, transcript=None)
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(path=[document.name], **FLAGS)
        self.assertIn(f'Not transcribed yet: run filez4eva transcribe '
                      f'{STAMP}', self.err)
        self.assertEqual(list(self.results(document)), ['ingest'])
        self.command_class = TranscribeCommand
        _, command, _, e, t = self.run_command(path=[document.name],
                                               through=None, **FLAGS)
        t.assert_called_once()
        e.assert_not_called()
        self.assertEqual(command.status,
                         'Transcribed 1 file | Given 1 file | Stowed 1 file')

    def test_complete_data_stows(self):
        document = self.make_document(classify=None)
        out, command, gt, e, _ = self.run_command(
            path=[document.name], **FLAGS)
        e.assert_not_called()
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Given 1 file | Stowed 1 file')

    def test_complete_data_and_several_cabinets(self):
        document = self.make_document(classify=None)
        vals = dict(path=[document.name],
                    config=self.memories_cabinets(), date='20261002',
                    field=['event=grandma-bday', 'part=cake'])
        out, command, gt, e, _ = self.run_command(cabinet='memories', **vals)
        gt.assert_not_called()
        e.assert_not_called()
        self.assertEqual(Path(out), self.memories / '2026' / 'grandma-bday' /
                         '20261002-cake.pdf')

    def test_equal_values_on_a_reviewed_document(self):
        document = self.make_document(review=REVIEW)
        out, command, _, e, _ = self.run_command(path=[document.name],
                                                 **FLAGS)
        e.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.archived()['review'], REVIEW)
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_equal_values_on_a_classified_document(self):
        """Every value given, equal to the classified ones: no menu, the
        record is saved as given (named, or with no IDs)"""
        for vals in [{'path': [f'{STAMP}.pdf']}, {}]:
            with self.subTest(**vals):
                document = self.make_document()
                out, command, gt, e, _ = self.run_command(**vals, **FLAGS)
                gt.assert_not_called()
                e.assert_not_called()
                self.assertNotIn('(c)onfirm', self.err)
                self.assertEqual(out, str(self.stowed))
                results = self.archived()
                self.assertEqual(results['given'], GIVEN)
                self.assertEqual(results['classify'], CLASSIFY)
                self.assertEqual(results['review'], INPUT)
                self.assertEqual(command.status,
                                 'Given 1 file | Stowed 1 file')
                self.assertFalse(document.exists())
                shutil.rmtree(self.target / '2026')
                shutil.rmtree(self.archive)

    def test_scripted_stow_of_a_classified_document(self):
        document = self.make_document()
        out, _, _, _, _ = self.run_command(path=[document.name],
                                           stdin=STDIN)
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.archived()['review'], INPUT)

    def test_existing_file_in_cabinet_is_not_overwritten(self):
        source = self.make('Scan 1.PDF')
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(new=source, **FLAGS)
        self.assertIn('File already exists', self.err)
        self.assertEqual(self.stowed.read_text(), 'already here')
        document = self.intake / f'{STAMP}.pdf'
        self.assertTrue(document.is_file())
        self.assertEqual(self.results(document)['review'], INPUT)

    def test_failed_stow_keeps_existing_review(self):
        document = self.make_document(review=REVIEW)
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(path=[document.name], **FLAGS)
        self.assertEqual(self.results(document)['review'], REVIEW)
        self.assertNotIn('stow', self.results(document))

    def test_rerun_after_failed_stow(self):
        """A failed stow with complete data leaves the document reviewed
        (the record from the given data), so a later stow stows it
        without prompts"""
        source = self.make('Scan 1.PDF')
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(new=source, **FLAGS)
        self.stowed.unlink()
        out, command, gt, e, t = self.run_command()
        t.assert_not_called()
        e.assert_not_called()
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assert_stowed_with_input()
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_rerun_with_input_after_failed_stow(self):
        source = self.make('Scan 1.PDF')
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(new=source, **FLAGS)
        self.stowed.unlink()
        out, command, gt, e, t = self.run_command(
            path=[str(self.intake / f'{STAMP}.pdf')], **FLAGS)
        t.assert_not_called()
        e.assert_not_called()
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assert_stowed_with_input()
        self.assertEqual(command.status, 'Stowed 1 file')


class TestStowGivenDataForEveryDocument(StowInputTestCase):
    """#74 behaviours 1 and 5: given data applies to a directory, the
    intake and several documents named by ID"""

    def test_directory_stows_every_file(self):
        # The extension is kept, so the destinations differ
        for name in ['a.pdf', 'b.jpg', 'c.png']:
            self.make(name)
        for vals in [FLAGS, {'stdin': STDIN}]:
            with self.subTest(vals=vals):
                out, command, gt, e, _ = self.run_command(new=self.source,
                                                          **vals)
                e.assert_not_called()
                gt.assert_not_called()
                self.assertNotIn('(c)onfirm', self.err)
                base = self.target / '2026' / 'amazon' / '20261002-receipt'
                self.assertEqual(out.splitlines(), [
                    f'{base}.pdf', f'{base}.jpg', f'{base}.png'])
                self.assertEqual(command.status,
                                 'Transcribed 3 files | '
                                 'Given 3 files | Stowed 3 files')
                self.assertEqual(list(self.source.iterdir()), [])
                for name in [f'{STAMP}.pdf', f'{SECOND}.jpg']:
                    self.assertEqual(self.archived(name)['review'], INPUT)
                for path in self.target.glob('2026/amazon/*'):
                    path.unlink()
                for path in self.archive.iterdir():
                    path.unlink()
                for name in ['a.pdf', 'b.jpg', 'c.png']:
                    self.make(name)

    def test_no_path_stows_every_document_in_the_intake(self):
        self.make_document(classify=None)
        self.make_document(f'{SECOND}.jpg', classify=None)
        out, command, gt, e, _ = self.run_command(**FLAGS)
        e.assert_not_called()
        gt.assert_not_called()
        self.assertEqual(out.splitlines(), [
            str(self.stowed), str(self.stowed.with_suffix('.jpg'))])
        self.assertEqual(self.intake_names(), ['archive'])
        self.assertEqual(command.status, 'Given 2 files | Stowed 2 files')

    def test_several_ingested(self):
        first = self.make_document(classify=None)
        second = self.make_document(f'{SECOND}.jpg', classify=None)
        out, _, _, e, _ = self.run_command(
            path=[second.name, first.name], stdin=STDIN)
        e.assert_not_called()
        self.assertEqual(out.splitlines(), [
            str(self.stowed.with_suffix('.jpg')), str(self.stowed)])

    def test_same_ingested_twice_is_one_document(self):
        document = self.make_document(classify=None)
        out, _, _, _, _ = self.run_command(
            path=[document.name, str(document)], **FLAGS)
        self.assertEqual(out, str(self.stowed))


class TestStowInputErrors(StowInputTestCase):
    """#74 behaviours 6 and 7: bad given data moves nothing; a conflict
    fails only that document"""

    def test_bad_input_fails_before_anything_moves(self):
        source = self.make('Scan 1.PDF')
        document = self.make_document(f'{SECOND}.pdf', classify=None)
        before = Path(f'{document}.yml').read_text()
        for vals, message in [
                ({'cabinet': 'nope'}, 'Unknown cabinet nope'),
                ({'stdin': 'cabinet: nope\n'}, 'Unknown cabinet nope'),
                (dict(FLAGS, date='20261332'), 'Date must match'),
                (dict(FLAGS, date='2026-10-02'), 'Date must match'),
                ({'stdin': 'data:\n  date: 2 Oct\n'}, 'Date from stdin'),
                (dict(FLAGS, field=['colour=red']), 'Unknown field colour'),
                (dict(FLAGS, field=['account']), '--field must be'),
                (dict(FLAGS, field=['date=20261002']), 'Use --date'),
                (dict(FLAGS, field=['account=../']), 'from --field'),
                ({'stdin': 'data:\n  account: "--"\n'}, 'from stdin'),
                ({'stdin': 'data: [a]\n'}, 'Data from stdin must be'),
                ({'stdin': 'cabinet: [a]\n'},
                 'Cabinet from stdin must be a single value'),
                ({'stdin': 'data:\n  account: [a]\n'},
                 'Field account from stdin must be a single value')]:
            for path in [source, None]:
                with self.subTest(vals=vals, path=path):
                    with self.assertRaisesRegex(Filez4EvaError, message):
                        self.run_command(path, **vals)
                    self.assertTrue(source.is_file())
                    self.assertEqual(self.intake_names(), [
                        document.name, f'{document.name}.md',
                        f'{document.name}.yml'])
                    self.assertEqual(Path(f'{document}.yml').read_text(),
                                     before)

    def test_stdin_keys_that_are_not_field_names_are_ignored(self):
        source = self.make('Scan 1.PDF')
        self.run_command(new=source, stdin=STDIN + '  Not A Name: x\n'
                         '  title: ~\n')
        self.assert_stowed_with_input()

    def test_saved_cabinet_no_longer_configured(self):
        document = self.make_document(classify=None)
        self.command_class = ClassifyCommand
        results = self.results(document)
        results['given'] = {'at': AT, 'cabinet': 'gone'}
        Path(f'{document}.yml').write_text(yaml.safe_dump(
            {'results': results}))
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(through=None, **FLAGS)
        self.assertIn(f'Unknown cabinet gone for {document.name}', self.err)
        self.assertNotIn('review', self.results(document))

    def test_stray_file_is_an_error(self):
        document = self.make_document()
        stray = self.make('stray.pdf', where=self.intake)
        with self.assertRaisesRegex(Filez4EvaError,
                                    'not an ingested document'):
            self.run_command([f'{document}.yml', stray], **FLAGS)
        self.assertNotIn('review', self.results(document))

    def test_conflict_with_a_reviewed_document(self):
        reviewed = self.make_document(review={
            'at': AT, 'cabinet': 'default',
            'data': dict(DATA, part='invoice')})
        other = self.make_document(f'{SECOND}.jpg', classify=None)
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_command(**FLAGS)
        self.assertIn(f'Failed to stow {reviewed}: Part receipt given, but '
                      f'{reviewed.name} is already reviewed with part '
                      'invoice', self.err)
        self.assertTrue(reviewed.is_file())
        self.assertNotIn('stow', self.results(reviewed))
        self.assertFalse(other.exists())
        self.assertTrue(self.stowed.with_suffix('.jpg').is_file())

    def test_conflict_with_a_given_value(self):
        document = self.make_document(classify=None)
        self.run_classify(path=[document.name], date='20261001')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(**FLAGS)
        self.assertIn('Date 20261002 given, but '
                      f'{document.name} already has date 20261001', self.err)
        self.assertTrue(document.is_file())


class TestStowWithoutInput(StowInputTestCase):
    """No given data, or stdin that isn't a record, behaves as before"""

    def test_stdin_without_record_is_no_input(self):
        for stdin in ['', '   \n', 'just text', '- a\n- b\n', ': [',
                      'cabinet: ~\ndata: ~\n', 'other: x\n']:
            with self.subTest(stdin=stdin):
                self.make_document()
                out, command, _, _, _ = self.run_review(
                    stdin=stdin, keys='c', answers=ANSWERS)
                self.assertEqual(out, str(self.stowed))
                self.assertEqual(command.status,
                                 'Reviewed 1 file | Stowed 1 file')
                self.assertNotIn('input', self.archived()['review'])
                self.stowed.unlink()
                Path(f'{self.stowed}.md').unlink()
                (self.archive / f'{STAMP}.pdf.yml').unlink()


class TestStowInputCommandLine(StowInputTestCase):
    """The scripted single-file stow, with flags and stdin, from the
    command line: only the destination is printed. #131: for a document
    just ingested, that is a transcribe run, which carries it on to stow
    (stow never transcribes)"""

    def start(self, source, stdin, *args):
        config = self.dir / 'config.yml'
        config.write_text(yaml.safe_dump({'filez4eva': {
            'intake': str(self.intake), 'target': str(self.target),
            'pattern': PATTERN}}))
        with patch(TRANSCRIBE, return_value='# Hi'), \
                patch(EXTRACT) as e, \
                self.patch_stream(stdin), \
                self.patch_ttyin(''), self.patchout() as o, self.patcherr():
            Filez4EvaApp.start('--config', str(config), 'transcribe',
                               *args, str(source), debug=True)
        e.assert_not_called()
        o.seek(0)
        return o.read()

    def test_command_line(self):
        source = ingest(self.make('Scan 1.PDF'), self.intake)
        out = self.start(source, 'data:\n  part: receipt\n', '-d',
                         '20261002', '-f', 'account=amazon')
        self.assertEqual(out.strip(), str(self.stowed))
        self.assert_stowed_with_input()

    def test_flags_only(self):
        source = ingest(self.make('Scan 1.PDF'), self.intake)
        out = self.start(source, '', '-d', '20261002', '-f',
                         'account=amazon', '-f', 'part=receipt')
        self.assertEqual(out.strip(), str(self.stowed))
        self.assert_stowed_with_input()

    def test_stdin_only(self):
        source = ingest(self.make('Scan 1.PDF'), self.intake)
        out = self.start(source, STDIN)
        self.assertEqual(out.strip(), str(self.stowed))
        self.assert_stowed_with_input()


class TestStowCabinet(StowTestCase):
    """#72: --cabinet on stow gives the cabinet of documents that have none
    saved, and is checked against the saved one"""

    def test_cabinet_alone_is_not_input_data(self):
        source = self.make('Scan 1.PDF')
        out, command, gt, e, t = self.run_command(
            new=source, config=self.memories_cabinets(), cabinet='accounts',
            keys='c', answers=ANSWERS)
        t.assert_called_once()
        e.assert_called_once()
        self.assertNotIn('Cabinet: ', [p[0] for p in self.prompts(gt)])
        self.assertEqual(out, str(self.stowed))
        results = self.archived()
        self.assertEqual(results['given'], {'at': AT, 'cabinet': 'accounts'})
        self.assertNotIn('input', results['review'])
        self.assertEqual(
            command.status, 'Transcribed 1 file | '
            'Classified 1 file | Reviewed 1 file | Stowed 1 file')

    def test_prompt_before_classify_then_review_and_stow(self):
        source = self.make('Scan 1.PDF')
        out, _, gt, e, _ = self.run_command(
            new=source, config=self.memories_cabinets(), keys='u',
            answers=['accounts'] + ANSWERS)
        self.assertEqual(self.prompts(gt)[0],
                         ('Cabinet: ', ['accounts', 'memories']))
        self.assertEqual([p[0] for p in self.prompts(gt)[1:]],
                         ['Date: ', 'Account: ', 'Part: '])
        self.assertEqual(out, str(self.stowed))

    def test_classify_then_stow_with_another_cabinet(self):
        # classify -c accounts, then stow -c memories with no path
        first = self.make_document(classify=None)
        self.run_classify(config=self.memories_cabinets(), cabinet='accounts')
        self.assertEqual(self.results(first)['given']['cabinet'], 'accounts')
        second = self.make_document(f'{SECOND}.pdf')
        data = read_sidecar(second)
        data['results']['given']['cabinet'] = 'memories'
        data['results']['classify'] = dict(CLASSIFY, data=MEMORY)
        write_sidecar(second, data)
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_review(
                config=self.memories_cabinets(), cabinet='memories',
                keys='c', answers=['20261002', 'grandma-bday', 'cake'],
                result={'data': MEMORY, 'doctype': 'other',
                        'summary': 'Cake'})
        self.assertIn(f'Failed to review {first}: Cabinet memories given, '
                      f'but {first.name} already has cabinet accounts',
                      self.err)
        self.assertTrue(first.is_file())
        self.assertNotIn('review', self.results(first))
        self.assertEqual(self.archived(f'{SECOND}.pdf')['given']['cabinet'],
                         'memories')
        self.assertFalse(second.exists())
        # The same cabinet is fine
        out, command, _, _, _ = self.run_review(
            config=self.memories_cabinets(), cabinet='accounts', keys='c',
            answers=ANSWERS)
        self.assertEqual(out, str(self.stowed))

    def test_conflict_with_a_reviewed_document(self):
        document = self.make_document(review=REVIEW)
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command(config=self.memories_cabinets(),
                             cabinet='memories')
        self.assertIn('already has cabinet default', self.err)
        self.assertTrue(document.is_file())

    def test_unknown_cabinet_touches_nothing(self):
        source = self.make('scan.pdf')
        document = self.make_document()
        before = Path(f'{document}.yml').read_text()
        for path in [source, None]:
            with self.subTest(path=path), \
                    self.assertRaisesRegex(Filez4EvaError,
                                           'Unknown cabinet nope'):
                self.run_command(path, cabinet='nope')
        self.assertTrue(source.is_file())
        self.assertEqual(Path(f'{document}.yml').read_text(), before)

    def test_input_data_uses_the_saved_cabinet(self):
        document = self.make_document(classify=None, given=None)
        data = yaml.safe_load(Path(f'{document}.yml').read_text())
        data['results']['given'] = {'at': AT, 'cabinet': 'memories'}
        Path(f'{document}.yml').write_text(yaml.safe_dump(data))
        out, _, gt, _, _ = self.run_command(
            config=self.memories_cabinets(), path=[document.name],
            date='20261002', field=['event=grandma-bday', 'part=cake'])
        gt.assert_not_called()
        self.assertEqual(self.archived()['review'], {
            'at': AT, 'input': True, 'cabinet': 'memories', 'data': MEMORY})
        self.assertTrue(Path(out).is_file())

    def test_input_data_with_a_conflicting_cabinet(self):
        document = self.make_document(given='accounts')
        for vals in [{'cabinet': 'memories'},
                     {'stdin': 'cabinet: memories\n'}]:
            with self.subTest(vals=vals):
                with self.assertRaisesRegex(Filez4EvaError,
                                            '1 of 1 file failed'):
                    self.run_command(
                        config=self.memories_cabinets(),
                        path=[document.name], date='20261002',
                        field=['event=grandma-bday', 'part=cake'], **vals)
                self.assertIn('Cabinet memories given, but '
                              f'{document.name} already has cabinet '
                              'accounts', self.err)
        self.assertTrue(document.is_file())
        self.assertNotIn('review', self.results(document))

    def test_field_unknown_to_the_chosen_cabinet_fails_that_document(self):
        """With several cabinets and no -c, the cabinet is chosen per
        document, so a -f name it lacks fails that document only"""
        self.make('a.pdf')
        self.make('b.jpg')
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_command(
                new=self.source, config=self.memories_cabinets(),
                answers=['memories', 'accounts'], date='20261002',
                field=['account=amazon', 'part=receipt'])
        first = self.intake / f'{STAMP}.pdf'
        self.assertIn(f'Failed to classify {first}: Unknown field account '
                      'for cabinet memories', self.err)
        self.assertNotIn('given', self.results(first))
        self.assertTrue(self.stowed.with_suffix('.jpg').is_file())


# The start of each progress line on stderr
PROGRESS = ('Ingesting ', 'Transcribing ', 'Classifying ', 'Reviewing ',
            'Stowing ', 'Stowed to ')


class TestStowProgress(StowTestCase):
    """#44: a line on stderr before each stage starts on a document, naming
    the stage and the document (its name in the intake and its original
    name), and the stowed path after stowing; stdout has only the result
    paths"""

    def progress(self):
        return [line for line in plain(self.err).splitlines()
                if line.startswith(PROGRESS)]

    def test_every_stage_names_the_document(self):
        source = self.make('Scan 1.PDF')
        out, _, _, _, _ = self.run_command(new=source, keys='c',
                                           answers=ANSWERS)
        name = f'{STAMP}.pdf'
        self.assertEqual(self.progress(), [
            f'Transcribing {name} (Scan 1.PDF)',
            f'Classifying {name} (Scan 1.PDF)',
            f'Reviewing {name} (Scan 1.PDF)',
            f'Stowing {name} (Scan 1.PDF)',
            f'Stowed to {self.stowed}'])
        self.assertEqual(out, str(self.stowed))

    def test_each_document_in_turn(self):
        self.make('a.pdf')
        self.make('b.pdf')
        out, _, _, _, _ = self.run_command(
            new=self.source, keys='uu',
            answers=ANSWERS + ['20261003', 'amazon', 'receipt'])
        first, second = f'{STAMP}.pdf', f'{SECOND}.pdf'
        self.assertEqual(self.progress()[:2], [
            f'Transcribing {first} (a.pdf)',
            f'Transcribing {second} (b.pdf)'])
        self.assertEqual(self.progress()[2:6], [
            f'Classifying {first} (a.pdf)', f'Reviewing {first} (a.pdf)',
            f'Stowing {first} (a.pdf)', f'Stowed to {self.stowed}'])
        self.assertEqual(self.progress()[6:9], [
            f'Classifying {second} (b.pdf)', f'Reviewing {second} (b.pdf)',
            f'Stowing {second} (b.pdf)'])
        stowed = self.stowed.with_name('20261003-receipt.pdf')
        self.assertEqual(self.progress()[9:], [f'Stowed to {stowed}'])
        self.assertTrue(stowed.is_absolute())
        self.assertTrue(stowed.is_file())
        # stdout: just the two destinations
        self.assertEqual(out.splitlines(), [str(self.stowed), str(stowed)])

    def test_reviewed_document_is_just_stowed(self):
        self.make_document(review=REVIEW)
        out, _, _, _, _ = self.run_command()
        self.assertEqual(self.progress(), [
            f'Stowing {STAMP}.pdf (Scan 1.PDF)', f'Stowed to {self.stowed}'])
        self.assertEqual(out, str(self.stowed))

    def test_complete_given_data_has_no_classify_or_review_line(self):
        source = self.make('Scan 1.PDF')
        out, _, _, _, _ = self.run_command(
            new=source, date='20261002',
            field=['account=amazon', 'part=receipt'])
        name = f'{STAMP}.pdf'
        self.assertEqual(self.progress(), [
            f'Transcribing {name} (Scan 1.PDF)',
            f'Stowing {name} (Scan 1.PDF)', f'Stowed to {self.stowed}'])
        self.assertEqual(out, str(self.stowed))

    def test_no_original_name(self):
        document = self.make_document(review=REVIEW)
        data = read_sidecar(document)
        del data['results']['ingest']['original-name']
        write_sidecar(document, data)
        self.run_command()
        self.assertEqual(self.progress()[0], f'Stowing {STAMP}.pdf')

    def test_cabinet_prompt_comes_after_the_classify_line(self):
        self.make_document(classify=None)
        self.run_classify(config=self.memories_cabinets(), keys='c',
                          answers=['accounts', *ANSWERS], through=None)
        err = plain(self.err)
        line = f'Classifying {STAMP}.pdf (Scan 1.PDF)\n'
        self.assertEqual(err.count(line), 1)
        self.assertLess(err.index(line), err.index('Cabinet: '))
        self.assertNotIn(f'\n{STAMP}.pdf (Scan 1.PDF)', err)

    def test_redo_names_the_document(self):
        self.command_class = ReviewCommand
        self.make_document()
        self.run_command(keys='rc')
        name = f'{STAMP}.pdf (Scan 1.PDF)'
        self.assertEqual(self.progress(), [
            f'Reviewing {name}', f'Classifying {name}', f'Reviewing {name}'])

    def test_failed_document_is_named_before_the_error(self):
        document = self.make_document(review=REVIEW)
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaises(Filez4EvaError):
            self.run_command()
        lines = plain(self.err).splitlines()
        self.assertEqual(lines[0], f'Stowing {STAMP}.pdf (Scan 1.PDF)')
        self.assertTrue(lines[1].startswith(f'Failed to stow {document}'))

    def test_failure_names_the_stage(self):
        # #131 AC 4: each failure names the stage that failed, also in a
        # run that started at an earlier stage
        for stage, vals in [
                ('transcribe', {'transcribe': APIError('nope')}),
                ('classify', {'extract': Filez4EvaError('bad')})]:
            with self.subTest(stage=stage):
                with self.assertRaisesRegex(Filez4EvaError,
                                            '1 of 1 file failed$'):
                    self.run_command(new=self.make('Scan 1.PDF'), **vals)
                document = self.intake / f'{STAMP}.pdf'
                self.assertIn(f'Failed to {stage} {document}', self.err)
                for path in list(self.intake.iterdir()):
                    path.unlink()
        document = self.make_document(classify=dict(CLASSIFY, data='bad'))
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed$'):
            self.run_review()
        self.assertIn(f'Failed to review {document}: results.classify data '
                      'must be a mapping', self.err)

    def test_unreadable_sidecar_gives_just_the_name(self):
        document = self.make_document()
        Path(f'{document}.yml').write_text('- a list')
        self.assertEqual(stage_line('Stowing', document),
                         f'Stowing {STAMP}.pdf')


class TestStowTextDocuments(StowTestCase):
    """A text document goes through every stage with no transcription call
    and no X.md, is classified from its own text, and reaches the cabinet
    alone"""

    def cabinet_files(self):
        return sorted(p for p in self.target.rglob('*') if p.is_file())

    def test_text_files_end_to_end(self):
        cases = [('notes.txt', 'Amazon order\nUSB hub\n'),
                 ('readme.md', '# Amazon\n\nUSB hub receipt\n'),
                 ('order.json', '{"vendor": "amazon"}\n'),
                 ('RECEIPT', 'Amazon receipt, no extension\n')]
        before = self.cabinet_files()
        for name, content in cases:
            with self.subTest(name=name):
                source = self.make(name, content)
                suffix = ''.join(Path(name).suffixes)
                out, command, _, e, t = self.run_command(
                    new=source, keys='c', answers=ANSWERS)
                t.assert_not_called()
                e.assert_called_once()
                self.assertTrue(e.call_args.args[0].endswith(
                    '\n\nDocument text:\n\n' + content))
                stowed = self.target / '2026' / 'amazon' / \
                    f'20261002-receipt{suffix}'
                self.assertEqual(out, str(stowed))
                self.assertEqual(stowed.read_text(), content)
                self.assertEqual(self.cabinet_files(),
                                 sorted(before + [stowed]))
                before = self.cabinet_files()
                self.assertEqual(self.intake_names(), ['archive'])
                results = self.archived(STAMP + suffix)
                self.assertEqual(list(results), [
                    'ingest', 'transcribe', 'given', 'classify', 'review',
                    'stow'])
                self.assertEqual(results['transcribe'], {
                    'at': AT, 'raw': True, 'length': len(content)})
                self.assertEqual(
                    command.status, 'Not transcribed 1 '
                    'file (text) | Classified 1 file | Reviewed 1 file | '
                    'Stowed 1 file')

    def test_stale_transcript_stays_behind(self):
        document = self.make(f'{STAMP}.txt', 'text', self.intake)
        stale = Path(f'{document}.md')
        stale.write_text('stale')
        write_sidecar(document, {'results': {
            'ingest': {'at': AT, 'original-name': 'a.txt', 'source': {}},
            'transcribe': {'at': AT, 'raw': True, 'length': 4},
            'review': REVIEW}})
        out, _, _, _, _ = self.run_command()
        stowed = self.target / '2026' / 'amazon' / '20261002-receipt.txt'
        self.assertEqual(out, str(stowed))
        self.assertFalse(Path(f'{stowed}.md').exists())
        self.assertEqual(stale.read_text(), 'stale')


# #94: the date only through {date.year}
YEAR_ONLY = '{date.year}/{project}/{label}'

YEAR_DATA = {'date': '20261002', 'project': 'garden', 'label': 'plan'}

YEAR_RESULT = {'data': YEAR_DATA, 'doctype': 'receipt',
               'summary': 'A garden plan'}


class TestStowYearOnlyPattern(StowTestCase):
    """#94: a pattern that uses the date only through {date.year} keeps the
    date as a field of the cabinet"""

    @property
    def stowed(self) -> Path:
        return self.target / '2026' / 'garden' / 'plan.pdf'

    def year_config(self, **extra):
        return self.config(filez4eva_pattern=YEAR_ONLY, **extra)

    def year_cabinets(self):
        return self.config(filez4eva_cabinets={
            'accounts': {'target': str(self.memories), 'pattern': PATTERN},
            'projects': {'target': str(self.target),
                         'pattern': YEAR_ONLY}})

    def test_classify_proposes_the_date_and_review_shows_it(self):
        source = self.make('Scan 1.PDF')
        out, command, _, e, _ = self.run_command(
            new=source, config=self.year_config(), keys='c',
            result=YEAR_RESULT)
        schema = e.call_args.args[1]['properties']['data']
        self.assertEqual(schema['required'], ['date', 'project', 'label'])
        self.assertEqual(schema['properties']['date']['pattern'],
                         r'^(\d{8})?$')
        for line in ['Date: 20261002', 'Project: garden', 'Label: plan']:
            self.assertIn(line, self.err)
        self.assertEqual(out, str(self.stowed))
        results = self.archived()
        self.assertEqual(results['classify']['data'], YEAR_DATA)
        self.assertEqual(results['review'],
                         {'at': AT, 'cabinet': 'default', 'data': YEAR_DATA})

    def test_update_prompts_for_the_date_and_checks_it(self):
        self.make_document(classify=dict(CLASSIFY, data=YEAR_DATA))
        out, _, gt, _, _ = self.run_review(
            config=self.year_config(), keys='u',
            answers=['2026-13-01', '20251231', 'garden', 'plan'])
        self.assertEqual([p[0] for p in self.prompts(gt)],
                         ['Date: ', 'Date: ', 'Project: ', 'Label: '])
        self.assertIn('Date must match format YYYYMMDD', self.err)
        self.assertEqual(out, str(self.target / '2025' / 'garden' /
                                  'plan.pdf'))

    def test_date_flag_sets_the_date(self):
        source = self.make('Scan 1.PDF')
        out, _, gt, e, _ = self.run_command(
            new=source, config=self.year_config(), date='20261002',
            field=['project=garden', 'label=plan'])
        gt.assert_not_called()
        e.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.archived()['review'], {
            'at': AT, 'input': True, 'cabinet': 'default',
            'data': YEAR_DATA})

    def test_invalid_date_flag_fails_before_anything_moves(self):
        source = self.make_document(classify=None, transcript=None)
        with self.assertRaisesRegex(Filez4EvaError, 'Date must match format '
                                    "YYYYMMDD: '20260231'"):
            self.run_command(STAMP, config=self.year_config(),
                             date='20260231',
                             field=['project=garden', 'label=plan'])
        self.assertTrue(source.is_file())
        self.assertFalse((self.target / '2026').exists())

    def test_per_cabinet_pattern(self):
        source = self.make('Scan 1.PDF')
        out, _, _, _, _ = self.run_command(
            new=source, config=self.year_cabinets(), cabinet='projects',
            date='20261002', field=['project=garden', 'label=plan'])
        self.assertEqual(out, str(self.stowed))

    def test_stows_file_and_adjacent_transcript(self):
        document = self.make_document(review={
            'at': AT, 'cabinet': 'default', 'data': YEAR_DATA})
        out, _, _, _, _ = self.run_command(config=self.year_config())
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(self.stowed.read_text(), '%PDF fake')
        self.assertTrue(Path(f'{self.stowed}.md').is_file())
        self.assertFalse(document.exists())

    def test_parallel_transcript(self):
        self.make_document(review={
            'at': AT, 'cabinet': 'default', 'data': YEAR_DATA})
        root = self.dir / 'transcripts'
        self.run_command(config=self.year_config(
            filez4eva_transcripts_location='parallel',
            filez4eva_transcripts_root=str(root)))
        self.assertTrue(self.stowed.is_file())
        self.assertFalse(Path(f'{self.stowed}.md').exists())
        self.assertTrue((root / 'default' / '2026' / 'garden' /
                         'plan.pdf.md').is_file())

    def test_text_document_has_no_transcript(self):
        document = self.make(f'{STAMP}.txt', 'notes', self.intake)
        write_sidecar(document, {'results': {
            'ingest': {'at': AT, 'original-name': 'a.txt', 'source': {}},
            'transcribe': {'at': AT, 'raw': True, 'length': 5},
            'review': {'at': AT, 'cabinet': 'default', 'data': YEAR_DATA}}})
        out, _, _, _, _ = self.run_command(config=self.year_config())
        stowed = self.target / '2026' / 'garden' / 'plan.txt'
        self.assertEqual(out, str(stowed))
        self.assertEqual(sorted(p.name for p in stowed.parent.iterdir()),
                         ['plan.txt'])

    def test_same_destination_is_never_overwritten(self):
        # Another date in the same year lands on the same path
        review = {'at': AT, 'cabinet': 'default', 'data': YEAR_DATA}
        self.make_document(review=review)
        second = self.make_document(f'{SECOND}.pdf', review=dict(
            review, data=dict(YEAR_DATA, date='20260503')))
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 2 files failed'):
            self.run_command(config=self.year_config())
        self.assertIn('File already exists', self.err)
        self.assertEqual(self.stowed.read_text(), '%PDF fake')
        self.assertTrue(second.is_file())
        self.assertNotIn('stow', self.results(second))
        self.assertEqual(sorted(p.name for p in self.stowed.parent.iterdir()),
                         ['plan.pdf', 'plan.pdf.md'])


class TestStowManual(StowTestCase):
    """#100: stow --manual files a document without the AI"""

    def run_manual(self, path=None, new=None, **kwargs):
        """Run with --manual and an AI that fails if called"""
        return self.run_command(path, new, manual=True,
                                transcribe=AssertionError,
                                extract=AssertionError, **kwargs)

    def test_new_file(self):
        # AC 1, 3: `ingest FILE`, then `stow --manual -c accounts ID`
        source = self.make('bill.pdf')
        out, command, gt, e, t = self.run_manual(
            new=source, keys='c', answers=ANSWERS,
            config=self.memories_cabinets(), cabinet='accounts')
        e.assert_not_called()
        t.assert_not_called()
        self.assertNotIn('FILEZ4EVA_ANTHROPIC_KEY', os.environ)
        self.assertEqual(out, str(self.stowed))
        self.assertTrue(self.stowed.is_file())
        self.assertFalse(Path(f'{self.stowed}.md').exists())
        self.assertFalse(source.exists())
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        results = self.archived()
        self.assertEqual(list(results),
                         ['ingest', 'given', 'review', 'stow'])
        self.assertEqual(results['review']['cabinet'], 'accounts')
        self.assertEqual(command.status,
                         'Reviewed 1 file | Stowed 1 file')

    def test_unsupported_file_type(self):
        # AC 4
        source = self.source / 'bundle.zip'
        source.write_bytes(b'PK\x03\x04\x00\xff\x00')
        out, _, _, _, _ = self.run_manual(new=source, keys='c',
                                          answers=ANSWERS)
        stowed = self.target / '2026' / 'amazon' / '20261002-receipt.zip'
        self.assertEqual(out, str(stowed))
        self.assertEqual(stowed.read_bytes(), b'PK\x03\x04\x00\xff\x00')

    def test_review_manual_then_stow(self):
        # AC 2: a later stow stows with no prompt and no AI
        source = self.make('bill.pdf')
        self.command_class = ReviewCommand
        try:
            self.run_manual(new=source, keys='c', answers=ANSWERS)
        finally:
            self.command_class = StowCommand
        out, command, gt, e, t = self.run_command(
            transcribe=AssertionError, extract=AssertionError)
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_complete_given_data(self):
        source = self.make('bill.pdf')
        out, command, gt, _, _ = self.run_manual(
            new=source, date='20261002',
            field=['account=amazon', 'part=receipt'])
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed))
        self.assertEqual(command.status,
                         'Given 1 file | Stowed 1 file')

    def test_quit_stows_nothing(self):
        document = self.make_document(classify=None, transcript=None)
        # #131: stow takes only documents ready to stow
        _, command, _, _, _ = self.run_manual()
        self.assertEqual(command.status,
                         'Nothing to stow (1 file at an earlier stage)')
        self.command_class = ReviewCommand
        try:
            _, command, _, _, _ = self.run_manual(keys='q', answers=ANSWERS,
                                                  through=None)
        finally:
            self.command_class = StowCommand
        self.assertTrue(document.is_file())
        self.assertNotIn('review', self.results(document))
        self.assertEqual(command.status, 'Quit')


class TestStowAfterReviewAgain(StowTestCase):
    """#102: a document that failed to stow because its destination exists
    is unstuck with review ID (it was review --again ID)"""

    def test_review_again_then_stow(self):
        # AC 3
        document = self.make_document(review=REVIEW)
        self.stowed.parent.mkdir(parents=True)
        self.stowed.write_text('already here')
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command()
        self.assertIn('File already exists', self.err)
        # Stowing again fails the same way; review re-opens it (#131), as
        # review ID does
        with self.assertRaisesRegex(Filez4EvaError, '1 of 1 file failed'):
            self.run_command()
        self.command_class = ReviewCommand
        _, command, _, _, _ = self.run_command(keys='q')
        self.assertEqual(command.status, 'Quit')
        _, command, _, e, _ = self.run_command(
            keys='u', answers=['20261002', 'amazon', 'receipt-2'],
            path=document.name)
        e.assert_not_called()
        self.assertEqual(command.status, 'Reviewed 1 file')
        self.command_class = StowCommand
        free = self.stowed.with_name('20261002-receipt-2.pdf')
        out, command, gt, e, _ = self.run_command()
        gt.assert_not_called()
        e.assert_not_called()
        self.assertNotIn('(c)onfirm', self.err)
        self.assertEqual(out, str(free))
        self.assertTrue(free.is_file())
        self.assertEqual(self.stowed.read_text(), 'already here')
        self.assertEqual(command.status, 'Stowed 1 file')
        self.assertEqual(self.archived()['review']['data']['part'],
                         'receipt-2')


class TestStowUnsupportedFileType(StowTestCase):
    """#106: a file transcribe can't handle (e.g. .docx) skips transcribe
    and classify, and is reviewed as with --manual, then stowed without a
    transcript"""

    DOCX = b'PK\x03\x04\x00\xff\x00'

    NOTICE = (f"Can't transcribe {STAMP}.docx (unsupported file type "
              ".docx); classification skipped")

    @property
    def stowed_docx(self) -> Path:
        return self.stowed.with_suffix('.docx')

    def make_docx(self, name='letter.docx'):
        source = self.source / name
        source.write_bytes(self.DOCX)
        return source

    def test_stowed_after_review(self):
        # AC 1, 4, 6: one notice, blank prompts, confirm, stowed; no AI
        source = self.make_docx()
        out, command, gt, e, t = self.run_command(
            new=source, keys='c', answers=ANSWERS, transcribe=AssertionError,
            extract=AssertionError)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(out, str(self.stowed_docx))
        self.assertEqual(self.stowed_docx.read_bytes(), self.DOCX)
        self.assertEqual(list(self.stowed_docx.parent.iterdir()),
                         [self.stowed_docx])
        self.assertFalse(source.exists())
        self.assertEqual(plain(self.err).count(self.NOTICE), 1)
        self.assertEqual(self.prompts(gt), [
            ('Date: ', []), ('Account: ', ['amazon']), ('Part: ', [])])
        results = self.archived(f'{STAMP}.docx')
        self.assertEqual(list(results),
                         ['ingest', 'given', 'review', 'stow'])
        self.assertEqual(results['review'], {
            'at': AT, 'cabinet': 'default', 'data': DATA})
        self.assertEqual(sorted(p.name for p in self.intake.iterdir()),
                         ['archive'])
        self.assertEqual(command.status,
                         'Reviewed 1 file | Stowed 1 file')

    def test_cabinet_prompt_with_several_cabinets(self):
        # Decisions: the cabinet is chosen as today
        source = self.make_docx()
        out, _, gt, _, _ = self.run_command(
            new=source, keys='c', answers=['accounts'] + ANSWERS,
            config=self.memories_cabinets(), extract=AssertionError)
        self.assertEqual(self.prompts(gt)[0],
                         ('Cabinet: ', ['accounts', 'memories']))
        self.assertEqual(out, str(self.stowed_docx))
        self.assertEqual(
            self.archived(f'{STAMP}.docx')['review']['cabinet'], 'accounts')

    def test_mixed_run(self):
        # AC 3, 4: the pdf is transcribed and classified, the docx isn't,
        # and neither stops the other
        self.make('a.pdf')
        self.make_docx('b.docx')

        def extract(text, *args, **kwargs):
            self.assertNotIn('b.docx', text)
            self.assertNotIn(f'{SECOND}.docx', text)
            return {'data': DATA, 'doctype': 'receipt', 'summary': 'x'}
        calls = []
        with recording(calls, TranscribeCommand), \
                recording(calls, ClassifyCommand), \
                recording(calls, ReviewCommand), \
                recording(calls, StowCommand):
            out, command, _, e, t = self.run_command(
                new=self.source, keys='cc',
                answers=['20261003', 'amazon', 'letter'], extract=extract)
        pdf, docx = f'{STAMP}.pdf', f'{SECOND}.docx'
        self.assertEqual(calls, [
            ('transcribe', pdf), ('transcribe', docx),
            ('classify', pdf), ('review', pdf), ('stow', pdf),
            ('review', docx), ('stow', docx)])
        t.assert_called_once()
        e.assert_called_once()
        letter = self.target / '2026' / 'amazon' / '20261003-letter.docx'
        self.assertEqual(out.splitlines(), [str(self.stowed), str(letter)])
        self.assertTrue(Path(f'{self.stowed}.md').is_file())
        self.assertFalse(Path(f'{letter}.md').exists())
        self.assertIn('classify', self.archived(pdf))
        self.assertNotIn('classify', self.archived(docx))
        self.assertEqual(command.status,
                         'Transcribed 1 file | '
                         'Classified 1 file | Reviewed 2 files | '
                         'Stowed 2 files')

    def test_binary_without_extension(self):
        # A non-UTF-8 file with no extension is unsupported too
        source = self.source / 'blob'
        source.write_bytes(b'\xff\xfe\x00binary')
        out, _, _, _, _ = self.run_command(
            new=source, keys='c', answers=ANSWERS, extract=AssertionError)
        stowed = self.stowed.with_suffix('')
        self.assertEqual(out, str(stowed))
        self.assertIn(f"Can't transcribe {STAMP} (unsupported file type "
                      "(none)); classification skipped", plain(self.err))

    def test_given_values_prefill(self):
        # AC 5
        source = self.make_docx()
        out, _, gt, _, _ = self.run_command(
            new=source, keys='c', answers=ANSWERS, date='20261002',
            field=['part=receipt'], extract=AssertionError)
        self.assertEqual(self.prompts(gt), [
            ('Date: ', [], '20261002'), ('Account: ', ['amazon']),
            ('Part: ', [], 'receipt')])
        self.assertEqual(out, str(self.stowed_docx))

    def test_complete_given_data_skips_review(self):
        # Decisions: complete given data skips review, as today
        source = self.make_docx()
        out, command, gt, _, _ = self.run_command(
            new=source, date='20261002',
            field=['account=amazon', 'part=receipt'],
            extract=AssertionError)
        gt.assert_not_called()
        self.assertEqual(out, str(self.stowed_docx))
        self.assertEqual(command.status,
                         'Given 1 file | Stowed 1 file')

    def test_redo_prompts_for_new_cabinet_without_ai(self):
        # AC 5
        source = self.make_docx()
        out, _, gt, _, _ = self.run_command(
            new=source, keys='rc', config=self.memories_cabinets(),
            cabinet='accounts', extract=AssertionError,
            answers=ANSWERS + ['memories'] + list(MEMORY.values()))
        self.assertEqual(self.prompts(gt)[3:], [
            ('Cabinet: ', ['accounts', 'memories'], 'accounts'),
            ('Date: ', []), ('Event: ', ['grandma-bday']), ('Part: ', [])])
        stowed = self.memories / '2026' / 'grandma-bday' / '20261002-cake.docx'
        self.assertEqual(out, str(stowed))
        results = self.archived(f'{STAMP}.docx')
        self.assertEqual(results['review']['cabinet'], 'memories')
        self.assertNotIn('classify', results)

    def test_review_then_stow_without_prompting(self):
        # AC 2
        source = self.make_docx()
        self.command_class = ReviewCommand
        try:
            out, command, _, e, _ = self.run_command(
                new=source, keys='c', answers=ANSWERS, extract=AssertionError)
        finally:
            self.command_class = StowCommand
        document = self.intake / f'{STAMP}.docx'
        self.assertEqual(out, str(document))
        self.assertEqual(command.status, 'Reviewed 1 file')
        self.assertFalse(self.stowed_docx.exists())
        self.assertEqual(plain(self.err).count(self.NOTICE), 1)
        results = self.results(document)
        self.assertEqual(list(results), ['ingest', 'given', 'review'])
        out, command, gt, e, t = self.run_command(
            transcribe=AssertionError, extract=AssertionError)
        gt.assert_not_called()
        self.assertNotIn(self.NOTICE, plain(self.err))
        self.assertEqual(out, str(self.stowed_docx))
        self.assertEqual(command.status, 'Stowed 1 file')

    def test_other_transcription_errors_fail_as_before(self):
        # AC 7: an API error is not a reason to file by hand
        source = self.make('a.pdf')
        with self.assertRaisesRegex(Filez4EvaError,
                                    '1 of 1 file failed'):
            self.run_command(new=source, transcribe=APIError('nope'),
                             extract=AssertionError)
        self.assertIn('Transcription failed: nope', self.err)
        self.assertNotIn("Can't transcribe", self.err)
        self.assertEqual(list(self.results(self.intake / f'{STAMP}.pdf')),
                         ['ingest'])
