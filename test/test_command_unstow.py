"""Tests for the unstow command (#104): put a stowed document back in the
intake, reviewed, so it can be reviewed again and stowed again"""

import os
from pathlib import Path
import shutil
from unittest.mock import patch

import yaml
from wizlib.config_handler import ConfigHandler

from filez4eva import Filez4EvaApp
from filez4eva.command.ingest_command import write_sidecar
from filez4eva.command.review_command import ReviewCommand
from filez4eva.command.stow_command import StowCommand
from filez4eva.command.unstow_command import UnstowCommand, same_path
from filez4eva.error import Filez4EvaError
from filez4eva.fields import forget_values, values_path

from test import run
from test.test_command_review import ANSWERS, AT, RESULT, STAMP, SECOND, \
    write_store
from test.test_command_stow_stage import REVIEW, StowTestCase


NAME = f'{STAMP}.pdf'

# The corrected values, typed at review ID's update
FIXED = ['20261003', 'ebay', 'invoice']


class UnstowTestCase(StowTestCase):
    """The stow test setup, with a document stowed through every stage
    (its values recorded at review) and unstow to run"""

    def stow_new(self, name='Scan 1.PDF', answers=ANSWERS, **kwargs):
        """Ingest, transcribe, classify, review (confirm) and stow a new
        file; return where it went"""
        source = self.make(name)
        out, _, _, _, _ = self.run_command(new=source, keys='c',
                                           answers=answers, **kwargs)
        return Path(out)

    def unstow(self, *ids, stowed=None, config=None):
        """Run unstow on the IDs and the --stowed paths; return (output,
        command). stderr is kept in self.err, also when it raises."""
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(**(config or self.config()))
        command = UnstowCommand(
            app, documents=[str(i) for i in ids],
            stowed=None if stowed is None else [str(p) for p in stowed])
        self.err = ''
        with self.patch_stream(''), self.patchout(), \
                self.patcherr() as err:
            try:
                out = run(command)
            finally:
                err.seek(0)
                self.err = err.read()
        return out, command

    def run_review(self, **kwargs):
        self.command_class = ReviewCommand
        try:
            return self.run_command(**kwargs)
        finally:
            self.command_class = StowCommand

    def counts(self, target=None) -> dict:
        """The learned values store as field -> value -> count"""
        path = values_path(target or self.target)
        store = yaml.safe_load(path.read_text()) or {}
        return {field: {value: entry['count']
                        for value, entry in entries.items()}
                for field, entries in store.items()}

    def snapshot(self) -> dict:
        """Every file and folder under the test directory, with its
        content"""
        return {str(p.relative_to(self.dir)):
                p.read_bytes() if p.is_file() else None
                for p in sorted(self.dir.rglob('*'))}

    def intake_results(self, name=NAME) -> dict:
        return yaml.safe_load(
            (self.intake / f'{name}.yml').read_text())['results']


class TestUnstow(UnstowTestCase):
    """AC 1, 2, 5 and 7"""

    def test_by_the_stowed_original(self):
        # AC 1
        stowed = self.stow_new()
        self.assertEqual(stowed, self.stowed)
        archived = self.archived()
        out, command = self.unstow(stowed=[stowed])
        self.assertEqual(out, NAME)
        self.assertEqual(command.status, 'Unstowed 1 file')
        self.assertIn(f'Unstowed {stowed} to {self.intake / NAME}',
                      self.err)
        self.assertEqual(self.intake_names(),
                         [NAME, f'{NAME}.md', f'{NAME}.yml', 'archive'])
        self.assertEqual((self.intake / NAME).read_text(), '%PDF fake')
        self.assertFalse(stowed.exists())
        self.assertFalse(Path(f'{stowed}.md').exists())
        self.assertEqual(list(self.archive.iterdir()), [])
        results = self.intake_results()
        self.assertNotIn('stow', results)
        self.assertEqual(results['review'], archived['review'])

    def test_by_the_stowed_transcript(self):
        # AC 2
        stowed = self.stow_new()
        transcript = Path(f'{stowed}.md').read_text()
        out, _ = self.unstow(stowed=[f'{stowed}.md'])
        self.assertEqual(out, NAME)
        self.assertEqual(self.intake_names(),
                         [NAME, f'{NAME}.md', f'{NAME}.yml', 'archive'])
        self.assertEqual((self.intake / f'{NAME}.md').read_text(),
                         transcript)
        self.assertFalse(stowed.exists())
        self.assertFalse(Path(f'{stowed}.md').exists())

    def test_relative_path(self):
        stowed = self.stow_new()
        cwd = os.getcwd()
        os.chdir(stowed.parent)
        self.addCleanup(os.chdir, cwd)
        out, _ = self.unstow(stowed=[f'../amazon/{stowed.name}'])
        self.assertEqual(out, NAME)

    def test_through_a_symbolic_link(self):
        stowed = self.stow_new()
        link = self.dir / 'link'
        link.symlink_to(stowed.parent, target_is_directory=True)
        out, _ = self.unstow(stowed=[link / stowed.name])
        self.assertEqual(out, NAME)
        self.assertTrue((self.intake / NAME).is_file())

    def test_other_results_kept(self):
        # AC 5
        self.stow_new()
        archived = self.archived()
        self.unstow(stowed=[self.stowed])
        results = self.intake_results()
        self.assertEqual(list(results), [
            'ingest', 'transcribe', 'given', 'classify', 'review'])
        for stage in results:
            self.assertEqual(results[stage], archived[stage])

    def test_empty_folders_left_alone(self):
        # AC 7
        self.stow_new()
        self.unstow(stowed=[self.stowed])
        folder = self.target / '2026' / 'amazon'
        self.assertTrue(folder.is_dir())
        self.assertEqual(list(folder.iterdir()), [])

    def test_parallel_transcript(self):
        root = self.dir / 'transcripts'
        config = self.config(filez4eva_transcripts_location='parallel',
                             filez4eva_transcripts_root=str(root))
        self.make_document(review=REVIEW)
        self.run_command(config=config)
        transcript = root / 'default' / '2026' / 'amazon' / \
            '20261002-receipt.pdf.md'
        self.assertTrue(transcript.is_file())
        out, _ = self.unstow(stowed=[transcript], config=config)
        self.assertEqual(out, NAME)
        self.assertFalse(transcript.exists())
        self.assertFalse(self.stowed.exists())
        self.assertEqual(self.intake_names(),
                         [NAME, f'{NAME}.md', f'{NAME}.yml', 'archive'])

    def test_text_document_has_no_transcript(self):
        document = self.make(f'{STAMP}.txt', 'notes', self.intake)
        write_sidecar(document, {'results': {
            'ingest': {'at': AT, 'original-name': 'a.txt', 'source': {}},
            'transcribe': {'at': AT, 'raw': True, 'length': 5},
            'review': REVIEW}})
        out, _, _, _, _ = self.run_command()
        out, _ = self.unstow(stowed=[out])
        self.assertEqual(out, f'{STAMP}.txt')
        self.assertEqual(self.intake_names(),
                         [f'{STAMP}.txt', f'{STAMP}.txt.yml', 'archive'])
        self.assertEqual(document.read_text(), 'notes')

    def test_never_transcribed(self):
        # e.g. stowed with --manual
        self.make_document(transcript=None, classify=None, review=REVIEW)
        self.run_command()
        out, _ = self.unstow(stowed=[self.stowed])
        self.assertEqual(out, NAME)
        self.assertEqual(self.intake_names(),
                         [NAME, f'{NAME}.yml', 'archive'])

    def test_only_the_named_document(self):
        self.make_document(review=REVIEW)
        self.make_document(f'{SECOND}.pdf', review=dict(
            REVIEW, data=dict(REVIEW['data'], part='other')))
        self.run_command()
        out, _ = self.unstow(stowed=[self.stowed])
        self.assertEqual(out, NAME)
        self.assertEqual(sorted(p.name for p in self.archive.iterdir()),
                         [f'{SECOND}.pdf.yml'])
        self.assertTrue((self.target / '2026' / 'amazon' /
                         '20261002-other.pdf').is_file())

    def test_other_files_in_the_archive_passed_over(self):
        self.stow_new()
        for name, text in [('junk.yml', '[a, b'), ('list.yml', '- a'),
                           ('nostow.yml', 'results: {review: {}}'),
                           ('.yml', 'results: {}')]:
            (self.archive / name).write_text(text)
        (self.archive / 'dir.yml').mkdir()
        out, _ = self.unstow(stowed=[self.stowed])
        self.assertEqual(out, NAME)

    def test_needs_documents(self):
        # AC 6: never everything
        self.stow_new()
        before = self.snapshot()
        with self.assertRaisesRegex(Filez4EvaError,
                                    'unstow needs the documents to unstow.*'
                                    'it never unstows everything'):
            self.unstow()
        self.assertEqual(self.snapshot(), before)


class TestUnstowValues(UnstowTestCase):
    """AC 3: the review's learned values are taken back out"""

    def test_single_use_entry_gone_shared_entry_down(self):
        self.stow_new()
        self.assertEqual(self.counts(), {
            'account': {'amazon': 4}, 'part': {'receipt': 1}})
        self.unstow(stowed=[self.stowed])
        self.assertEqual(self.counts(), {'account': {'amazon': 3}})

    def test_last_used_kept(self):
        self.stow_new()
        before = yaml.safe_load(values_path(self.target).read_text())
        self.unstow(stowed=[self.stowed])
        after = yaml.safe_load(values_path(self.target).read_text())
        self.assertEqual(after['account']['amazon']['last_used'],
                         before['account']['amazon']['last_used'])

    def test_value_missing_from_store_passed_over(self):
        self.make_document(review=REVIEW)
        self.run_command()
        write_store(self.target, {'account': {'ebay': {'count': 2}}})
        self.unstow(stowed=[self.stowed])
        self.assertEqual(self.counts(), {'account': {'ebay': 2}})

    def test_no_store(self):
        self.make_document(review=REVIEW)
        self.run_command()
        values_path(self.target).unlink()
        self.unstow(stowed=[self.stowed])
        self.assertFalse(values_path(self.target).exists())

    def test_forget_values(self):
        store = {'a': {'x': {'count': 2, 'last_used': 'd'}, 'y': 'odd'},
                 'b': {'z': {'count': 1}}, 'c': 'odd'}
        self.assertTrue(forget_values(store, {'a': 'x', 'b': 'z'}))
        self.assertEqual(store, {'a': {'x': {'count': 1, 'last_used': 'd'},
                                       'y': 'odd'}, 'c': 'odd'})
        self.assertTrue(forget_values(store, {'a': 'y'}))
        self.assertEqual(store['a'], {'x': {'count': 1, 'last_used': 'd'}})
        self.assertFalse(forget_values(store, {'c': 'x', 'd': 'x',
                                               'a': 'q'}))


class TestRefile(UnstowTestCase):
    """AC 4: unstow, review ID (it was review --again ID), stow"""

    def test_refile_with_corrected_values(self):
        old = self.stow_new()
        out, _ = self.unstow(stowed=[old])
        _, command, _, e, t = self.run_review(keys='u', answers=FIXED,
                                              path=out)
        e.assert_not_called()
        t.assert_not_called()
        self.assertEqual(command.status, 'Reviewed 1 file')
        stowed, command, _, _, _ = self.run_command(path=[out])
        new = self.target / '2026' / 'ebay' / '20261003-invoice.pdf'
        self.assertEqual(stowed, str(new))
        self.assertTrue(new.is_file())
        self.assertTrue(Path(f'{new}.md').is_file())
        self.assertFalse(old.exists())
        self.assertFalse(Path(f'{old}.md').exists())
        self.assertEqual(self.intake_names(), ['archive'])
        results = self.archived()
        self.assertEqual(results['stow']['location'], str(new))
        self.assertEqual(results['review']['data'], {
            'date': '20261003', 'account': 'ebay', 'part': 'invoice'})
        # As if only ever reviewed with the corrected values
        self.assertEqual(self.counts(), {
            'account': {'amazon': 3, 'ebay': 1}, 'part': {'invoice': 1}})

    def test_review_id_refiles_in_one_run(self):
        # #117: review ID re-opens the review and stows the document
        old = self.stow_new()
        out, _ = self.unstow(stowed=[old])
        stowed, command, _, e, _ = self.run_review(
            keys='u', answers=FIXED, path=out, through=None)
        e.assert_not_called()
        new = self.target / '2026' / 'ebay' / '20261003-invoice.pdf'
        self.assertEqual(stowed, str(new))
        self.assertEqual(command.status, 'Reviewed 1 file | Stowed 1 file')
        self.assertEqual(self.intake_names(), ['archive'])

    def test_review_again_names_the_unstowed_document(self):
        old = self.stow_new()
        out, _ = self.unstow(stowed=[old])
        self.run_review(keys='c', path=out)
        stowed, _, _, _, _ = self.run_command()
        self.assertEqual(stowed, str(old))


class TestUnstowErrors(UnstowTestCase):
    """AC 6: each error changes nothing"""

    def assert_unchanged(self, path, message, config=None):
        before = self.snapshot()
        with self.assertRaisesRegex(Filez4EvaError, message):
            self.unstow(stowed=[path], config=config)
        self.assertEqual(self.snapshot(), before)

    def test_no_sidecar_matches(self):
        self.stow_new()
        self.assert_unchanged(self.target / 'nope.pdf',
                              'No sidecar in .*archive records .*nope.pdf '
                              'as stowed')

    def test_no_archive(self):
        self.assert_unchanged(self.target / 'nope.pdf',
                              'stowed before sidecars were archived')

    def test_stowed_before_sidecars_were_archived(self):
        stowed = self.stow_new()
        (self.archive / f'{NAME}.yml').unlink()
        self.assert_unchanged(stowed, 'stowed before sidecars were '
                              'archived')

    def test_more_than_one_sidecar_matches(self):
        stowed = self.stow_new()
        shutil.copy(self.archive / f'{NAME}.yml',
                    self.archive / f'{SECOND}.pdf.yml')
        self.assert_unchanged(stowed, 'more than one sidecar')

    def test_original_renamed(self):
        stowed = self.stow_new()
        stowed.rename(stowed.with_name('renamed.pdf'))
        self.assert_unchanged(stowed, 'is not where its sidecar .* says '
                              'it was stowed')

    def test_transcript_moved(self):
        stowed = self.stow_new()
        Path(f'{stowed}.md').rename(self.dir / 'moved.md')
        self.assert_unchanged(stowed, f'{stowed}.md is not where')

    def test_name_taken_in_intake(self):
        stowed = self.stow_new()
        self.make(NAME, where=self.intake)
        self.assert_unchanged(stowed, f'{NAME} already exists in the '
                              'intake')

    def test_sidecar_taken_in_intake(self):
        stowed = self.stow_new()
        self.make(f'{NAME}.yml', 'x', where=self.intake)
        self.assert_unchanged(stowed, f'{NAME}.yml already exists')

    def test_transcript_taken_in_intake(self):
        stowed = self.stow_new()
        self.make(f'{NAME}.md', 'x', where=self.intake)
        self.assert_unchanged(stowed, f'{NAME}.md already exists')

    def test_unknown_cabinet(self):
        stowed = self.stow_new()
        self.assert_unchanged(
            stowed, 'Unknown cabinet default',
            config=self.two_cabinets())

    def test_not_in_the_cabinet_target(self):
        stowed = self.stow_new()
        config = self.config(filez4eva_target=str(self.dir / 'elsewhere'))
        self.assert_unchanged(stowed, 'is not in the target', config)

    def test_unreadable_values(self):
        stowed = self.stow_new()
        values_path(self.target).write_text('[a, b')
        self.assert_unchanged(stowed, 'Could not read learned values')

    def test_failure_part_way_is_undone(self):
        stowed = self.stow_new()
        before = self.snapshot()
        real = Path.unlink

        def unlink(path, *args, **kwargs):
            # Only removing the archived sidecar fails: the last step
            if path.parent == self.archive:
                raise OSError('denied')
            return real(path, *args, **kwargs)
        with patch.object(Path, 'unlink', unlink), \
                self.assertRaisesRegex(
                    Filez4EvaError, f'Could not unstow {STAMP}: denied; '
                    'nothing was unstowed'):
            self.unstow(stowed=[stowed])
        self.assertEqual(self.snapshot(), before)

    def test_failure_to_undo_is_reported(self):
        stowed = self.stow_new()
        with patch('pathlib.Path.unlink', side_effect=OSError('denied')), \
                self.assertRaisesRegex(
                    Filez4EvaError, 'could not undo every step: denied'):
            self.unstow(stowed=[stowed])

    def test_failed_move_removes_partial_copy(self):
        stowed = self.stow_new()
        before = self.snapshot()

        def partial(source, target):
            Path(target).write_text('partial')
            raise OSError('disk full')
        with patch('filez4eva.command.unstow_command.shutil.move',
                   side_effect=partial), \
                self.assertRaisesRegex(Filez4EvaError, 'disk full'):
            self.unstow(stowed=[stowed])
        self.assertEqual(self.snapshot(), before)


class TestSamePath(UnstowTestCase):

    def test_same_path(self):
        self.assertTrue(same_path(Path('/a/b/../c'), Path('/a/c')))
        self.assertFalse(same_path(Path('/a/b'), Path('/a/c')))


# The second document's values, so it is stowed somewhere else
OTHER = ['20261003', 'amazon', 'invoice']


class TestUnstowSeveral(UnstowTestCase):
    """#116: unstow by ID or --stowed, several at once, all or nothing"""

    @property
    def other(self) -> Path:
        """Where the second document (OTHER) is stowed"""
        return self.target / '2026' / 'amazon' / '20261003-invoice.pdf'

    def stow_two(self):
        """Stow two documents through every stage; return where they
        went"""
        first = self.stow_new()
        second = self.stow_new('Scan 2.PDF', result=dict(RESULT, data=dict(
            zip(['date', 'account', 'part'], OTHER))))
        self.assertEqual(second, self.other)
        return first, second

    def archived_document(self, name, location, stowed=True):
        """An archived sidecar for a text document (no transcript) stowed
        at location, written by hand"""
        location.parent.mkdir(parents=True, exist_ok=True)
        location.write_text(name)
        self.archive.mkdir(exist_ok=True)
        results = {'ingest': {'at': AT, 'original-name': 'a.txt',
                              'source': {}},
                   'transcribe': {'at': AT, 'raw': True, 'length': 1},
                   'review': REVIEW}
        if stowed:
            results['stow'] = {'at': AT, 'location': str(location)}
        sidecar = self.archive / f'{name}.yml'
        sidecar.write_text(yaml.safe_dump({'results': results}))
        return sidecar

    def assert_unchanged(self, message, *ids, stowed=None):
        before = self.snapshot()
        with self.assertRaisesRegex(Filez4EvaError, message):
            self.unstow(*ids, stowed=stowed)
        self.assertEqual(self.snapshot(), before)

    def test_by_id(self):
        stowed = self.stow_new()
        out, command = self.unstow(STAMP)
        self.assertEqual(out, NAME)
        self.assertEqual(command.status, 'Unstowed 1 file')
        self.assertIn(f'Unstowed {stowed} to {self.intake / NAME}', self.err)
        self.assertEqual(self.intake_names(),
                         [NAME, f'{NAME}.md', f'{NAME}.yml', 'archive'])
        self.assertFalse(stowed.exists())
        self.assertNotIn('stow', self.intake_results())

    def test_every_form_of_id(self):
        # AC 1: the ID, the names, and paths in the archive
        for form in [STAMP, NAME, f'{NAME}.md', f'{NAME}.yml',
                     'archive', 'archive.md', 'archive.yml']:
            with self.subTest(form=form):
                self.stow_new()
                if form.startswith('archive'):
                    form = str(self.archive / NAME) + form[len('archive'):]
                out, _ = self.unstow(form)
                self.assertEqual(out, NAME)
                self.assertFalse(self.stowed.exists())
                for path in self.intake.iterdir():
                    if path.is_file():
                        path.unlink()

    def test_several_ids(self):
        first, second = self.stow_two()
        self.assertEqual(self.counts(), {
            'account': {'amazon': 5}, 'part': {'receipt': 1, 'invoice': 1}})
        out, command = self.unstow(SECOND, STAMP)
        # In the order given, one name per line
        self.assertEqual(out.splitlines(), [f'{SECOND}.pdf', NAME])
        self.assertEqual(command.status, 'Unstowed 2 files')
        self.assertEqual(self.intake_names(), sorted([
            NAME, f'{NAME}.md', f'{NAME}.yml', f'{SECOND}.pdf',
            f'{SECOND}.pdf.md', f'{SECOND}.pdf.yml', 'archive']))
        self.assertEqual(list(self.archive.iterdir()), [])
        self.assertFalse(first.exists())
        self.assertFalse(second.exists())
        # Both documents' values out of the one store they share
        self.assertEqual(self.counts(), {'account': {'amazon': 3}})

    def test_stowed_takes_several_paths_and_counts_each_once(self):
        # AC 5: as from a shell glob, with the transcripts too
        first, second = self.stow_two()
        folder = first.parent
        paths = sorted(folder.iterdir())
        self.assertEqual(len(paths), 4)
        out, command = self.unstow(stowed=paths + [first])
        self.assertEqual(out.splitlines(), [NAME, f'{SECOND}.pdf'])
        self.assertEqual(command.status, 'Unstowed 2 files')
        self.assertEqual(list(folder.iterdir()), [])

    def test_ids_and_stowed_combined(self):
        first, second = self.stow_two()
        out, command = self.unstow(f'{NAME}.yml', STAMP,
                                   stowed=[second, first])
        self.assertEqual(out.splitlines(), [NAME, f'{SECOND}.pdf'])
        self.assertEqual(command.status, 'Unstowed 2 files')

    def test_from_app(self):
        first, second = self.stow_two()
        config = self.dir / 'config.yml'
        config.write_text(yaml.safe_dump({'filez4eva': {
            'intake': str(self.intake), 'target': str(self.target),
            'pattern': '{date.year}/{account}/{date}-{part}'}}))
        code = 0
        with self.patch_stream(''), self.patchout() as o, \
                self.patcherr() as e:
            try:
                Filez4EvaApp.start('--config', str(config), 'unstow',
                                   STAMP, '--stowed', str(second),
                                   f'{second}.md')
            except SystemExit as exit:
                code = exit.code
            o.seek(0)
            e.seek(0)
            out, err = o.read(), e.read()
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [NAME, f'{SECOND}.pdf'])
        self.assertIn('Unstowed 2 files', err)

    def test_document_in_the_intake_is_an_error(self):
        # AC 6: not stowed; the other one stays stowed too
        self.stow_new()
        self.make_document(f'{SECOND}.pdf', review=REVIEW)
        self.assert_unchanged(
            f'{SECOND} is not stowed: it is in the intake as '
            f'{self.intake / SECOND}.pdf', STAMP, SECOND)

    def test_unknown_id_is_an_error(self):
        # AC 7
        self.stow_new()
        self.assert_unchanged('20261025-140307: no such document',
                              STAMP, '20261025-140307')

    def test_unknown_stowed_path_is_an_error(self):
        self.stow_new()
        self.assert_unchanged('No sidecar .* records .*nope.pdf as stowed',
                              STAMP, stowed=[self.target / 'nope.pdf'])

    def test_file_outside_the_intake_points_to_stowed(self):
        # unstow PATH (before IDs) points to --stowed, not to ingest, which
        # would orphan the archived sidecar
        source = self.make('bill.pdf')
        stowed = self.stow_new()
        for path in (source, stowed):
            self.assert_unchanged(
                f'{path} is not a document ID; to unstow the document '
                f'stowed there: filez4eva unstow --stowed {path}$',
                STAMP, str(path))

    def test_file_outside_the_intake_by_name_points_to_stowed(self):
        stowed = self.stow_new()
        cwd = os.getcwd()
        os.chdir(stowed.parent)
        try:
            self.assert_unchanged(
                f'filez4eva unstow --stowed {stowed.name}$', stowed.name)
        finally:
            os.chdir(cwd)

    def test_new_file_in_the_intake_points_to_ingest(self):
        self.stow_new()
        source = self.make('bill.pdf', where=self.intake)
        self.assert_unchanged(f'filez4eva ingest {source}', STAMP,
                              str(source))

    def test_stowed_hint_works(self):
        stowed = self.stow_new()
        with self.assertRaisesRegex(Filez4EvaError, '--stowed'):
            self.unstow(stowed)
        out, _ = self.unstow(stowed=[stowed])
        self.assertEqual(out, NAME)

    def test_ambiguous_id_is_an_error(self):
        self.stow_new()
        self.archived_document(f'{STAMP}.txt', self.target / 'other.txt')
        self.assert_unchanged(
            f'{STAMP} matches more than one document: '
            f'{self.archive / NAME}.yml, {self.archive / STAMP}.txt.yml',
            STAMP)
        out, _ = self.unstow(f'{STAMP}.txt')
        self.assertEqual(out, f'{STAMP}.txt')

    def test_archived_sidecar_without_a_stow_is_an_error(self):
        self.stow_new()
        self.archived_document(f'{SECOND}.txt', self.target / 'other.txt',
                               stowed=False)
        self.assert_unchanged(
            f"{SECOND} can't be unstowed: its sidecar .* can't be read or "
            'records no stow location', STAMP, SECOND)

    def test_one_document_refused_none_moved(self):
        # AC 6: one transcript moved by hand: neither is unstowed, and the
        # store is untouched
        first, second = self.stow_two()
        Path(f'{second}.md').rename(self.dir / 'moved.md')
        before = values_path(self.target).read_text()
        self.assert_unchanged(f"Can't unstow {SECOND}: {second}.md is not "
                              'where its sidecar', STAMP, SECOND)
        self.assertTrue(first.is_file())
        self.assertEqual(values_path(self.target).read_text(), before)

    def test_name_taken_for_one_document_none_moved(self):
        self.stow_two()
        self.make(f'{SECOND}.pdf', where=self.intake)
        self.assert_unchanged(f"Can't unstow {SECOND}: .*{SECOND}.pdf "
                              'already exists in the intake',
                              stowed=[self.stowed, self.other])

    def test_two_sidecars_recording_one_location(self):
        location = self.target / 'one.txt'
        self.archived_document(f'{STAMP}.txt', location)
        self.archived_document(f'{SECOND}.txt', location)
        self.assert_unchanged(f"Can't unstow {SECOND}: .*one.txt is where "
                              'another document named was stowed too',
                              STAMP, SECOND)

    def test_two_documents_wanting_one_name_in_the_intake(self):
        # A document X with no extension and a text document X.md: X's
        # transcript would be X.md
        self.archived_document(STAMP, self.target / 'a.txt')
        self.archived_document(f'{STAMP}.md', self.target / 'b.txt')
        self.assert_unchanged(f"Can't unstow {STAMP}: .*{STAMP}.md is "
                              'wanted in the intake by another document',
                              f'{STAMP}.yml', f'{STAMP}.md.yml')

    def test_failure_on_a_later_document_undoes_the_earlier(self):
        self.stow_two()
        before = self.snapshot()
        real = shutil.move
        calls = []

        def move(source, target):
            calls.append(source)
            # The second document's original: after the first is back
            if len(calls) == 3:
                raise OSError('disk full')
            return real(source, target)
        with patch('filez4eva.command.unstow_command.shutil.move',
                   side_effect=move), \
                self.assertRaisesRegex(
                    Filez4EvaError, f'Could not unstow {SECOND}: disk full; '
                    'nothing was unstowed'):
            self.unstow(STAMP, SECOND)
        self.assertEqual(self.snapshot(), before)

    def test_failure_saving_the_store_undoes_everything(self):
        self.stow_two()
        before = self.snapshot()
        with patch('filez4eva.command.unstow_command.save_store',
                   side_effect=OSError('read-only')), \
                self.assertRaisesRegex(
                    Filez4EvaError, 'Could not unstow learned values .*: '
                    'read-only; nothing was unstowed'):
            self.unstow(STAMP, SECOND)
        self.assertEqual(self.snapshot(), before)

    def test_failure_removing_a_later_sidecar_restores_the_earlier(self):
        self.stow_two()
        before = self.snapshot()
        real = Path.unlink

        def unlink(path, *args, **kwargs):
            if path == self.archive / f'{SECOND}.pdf.yml':
                raise OSError('denied')
            return real(path, *args, **kwargs)
        with patch.object(Path, 'unlink', unlink), \
                self.assertRaisesRegex(
                    Filez4EvaError, f'Could not unstow {SECOND}: denied'):
            self.unstow(STAMP, SECOND)
        self.assertEqual(self.snapshot(), before)
