"""Tests for the lookup of ingested documents by ID (#116)"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from wizlib.test_case import WizLibTestCase

from filez4eva.documents import Document, Documents, document_id
from filez4eva.error import Filez4EvaError


STAMP = '20261025-140307-042'
SECOND = '20261025-140307-043'


class DocumentsTestCase(WizLibTestCase):
    """An intake with an archive"""

    def setUp(self):
        super().setUp()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.intake = self.dir / 'intake'
        self.archive = self.intake / 'archive'
        self.archive.mkdir(parents=True)

    def ingested(self, name):
        """A document in the intake: the file and its sidecar"""
        path = self.intake / name
        path.write_text('x')
        Path(f'{path}.yml').write_text('results: {}')
        return Document(name, False, Path(f'{path}.yml'))

    def stowed(self, name):
        """A stowed document: its sidecar in the archive"""
        sidecar = self.archive / f'{name}.yml'
        sidecar.write_text('results: {}')
        return Document(name, True, sidecar)

    def find(self, arg):
        return Documents(self.intake).find(str(arg))


class TestDocumentId(DocumentsTestCase):

    def test_document_id(self):
        for name, expected in [(f'{STAMP}.pdf', STAMP),
                               (f'{STAMP}.docx.pdf', STAMP),
                               (STAMP, STAMP),
                               (f'{STAMP}.tar.gz', STAMP),
                               ('notes.2026', 'notes.2026')]:
            with self.subTest(name=name):
                self.assertEqual(document_id(name), expected)

    def test_forms(self):
        document = Document(f'{STAMP}.pdf', False, Path('x'))
        self.assertEqual(document.id, STAMP)
        self.assertEqual(document.forms, {
            STAMP, f'{STAMP}.pdf', f'{STAMP}.pdf.md', f'{STAMP}.pdf.yml'})
        self.assertEqual(document.path(self.intake),
                         self.intake / f'{STAMP}.pdf')


class TestFind(DocumentsTestCase):
    """AC 1, 2 and 7"""

    def test_each_form_in_the_intake(self):
        document = self.ingested(f'{STAMP}.pdf')
        path = self.intake / f'{STAMP}.pdf'
        for arg in [STAMP, f'{STAMP}.pdf', f'{STAMP}.pdf.md',
                    f'{STAMP}.pdf.yml', path, f'{path}.md', f'{path}.yml',
                    self.intake / 'archive' / '..' / f'{STAMP}.pdf']:
            with self.subTest(arg=arg):
                self.assertEqual(self.find(arg), document)

    def test_each_form_stowed(self):
        document = self.stowed(f'{STAMP}.pdf')
        path = self.archive / f'{STAMP}.pdf'
        for arg in [STAMP, f'{STAMP}.pdf', f'{STAMP}.pdf.md',
                    f'{STAMP}.pdf.yml', path, f'{path}.md', f'{path}.yml']:
            with self.subTest(arg=arg):
                found = self.find(arg)
                self.assertEqual(found, document)
                self.assertTrue(found.stowed)

    def test_path_only_where_it_points(self):
        self.ingested(f'{STAMP}.pdf')
        self.stowed(f'{SECOND}.pdf')
        for arg in [self.archive / f'{STAMP}.pdf',
                    self.intake / f'{SECOND}.pdf']:
            with self.subTest(arg=arg), self.assertRaisesRegex(
                    Filez4EvaError, 'no such document'):
                self.find(arg)

    def test_tilde_is_expanded(self):
        document = self.ingested(f'{STAMP}.pdf')
        home = os.environ['HOME']
        os.environ['HOME'] = str(self.dir)
        self.addCleanup(os.environ.__setitem__, 'HOME', home)
        self.assertEqual(self.find(f'~/intake/{STAMP}.pdf'), document)

    def test_exact_matching_only(self):
        self.ingested(f'{STAMP}.pdf')
        for arg in ['20261025', STAMP[:-1], f'{STAMP}.PDF', f'{STAMP}.p',
                    f' {STAMP}', f'{STAMP}.pdf.md.yml']:
            with self.subTest(arg=arg), self.assertRaisesRegex(
                    Filez4EvaError, f'{arg}: no such document in the intake '
                    f'{self.intake} or its archive {self.archive}'):
                self.find(arg)

    def test_more_than_one_match(self):
        first = self.ingested(f'{STAMP}.pdf')
        self.stowed(f'{STAMP}.jpg')
        self.stowed(f'{STAMP}.png')
        with self.assertRaisesRegex(
                Filez4EvaError,
                f'{STAMP} matches more than one document: '
                f'{self.intake / STAMP}.pdf, {self.archive / STAMP}.jpg.yml, '
                f'{self.archive / STAMP}.png.yml'):
            self.find(STAMP)
        self.assertEqual(self.find(f'{STAMP}.pdf'), first)

    def test_existing_file_that_is_not_a_document(self):
        outside = self.dir / 'bill.pdf'
        outside.write_text('x')
        stray = self.intake / 'stray.pdf'
        stray.write_text('x')
        hidden = self.ingested('.hidden.pdf')
        for arg, shown in [(outside, outside), (self.dir, self.dir),
                           (stray, stray), ('stray.pdf', stray),
                           (hidden.name, self.intake / hidden.name)]:
            with self.subTest(arg=arg), self.assertRaisesRegex(
                    Filez4EvaError,
                    f'{arg} is not an ingested document; new files go '
                    f'through ingest first: filez4eva ingest {shown}$'):
                self.find(arg)

    def test_bare_name_of_a_file_in_the_working_directory(self):
        cwd = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, cwd)
        (self.dir / 'bill.pdf').write_text('x')
        with self.assertRaisesRegex(
                Filez4EvaError, 'filez4eva ingest bill.pdf$'):
            self.find('bill.pdf')

    def test_symbolic_links_and_odd_names_are_not_documents(self):
        target = self.ingested(f'{STAMP}.pdf')
        (self.intake / f'{SECOND}.pdf').symlink_to(
            self.intake / f'{STAMP}.pdf')
        Path(f'{self.intake / SECOND}.pdf.yml').write_text('x')
        (self.archive / f'{SECOND}.png.yml').symlink_to(target.sidecar)
        (self.archive / '.yml').write_text('x')
        (self.archive / '.hidden.yml').write_text('x')
        (self.archive / 'dir.yml').mkdir()
        (self.archive / 'notes.txt').write_text('x')
        self.assertEqual(Documents(self.intake).all, [target])

    def test_no_intake(self):
        documents = Documents(self.dir / 'none')
        self.assertEqual(documents.all, [])
        with self.assertRaisesRegex(Filez4EvaError, 'no such document'):
            documents.find(STAMP)

    def test_find_all_in_order_each_once(self):
        first = self.ingested(f'{STAMP}.pdf')
        second = self.stowed(f'{SECOND}.pdf')
        documents = Documents(self.intake)
        self.assertEqual(
            documents.find_all([SECOND, f'{STAMP}.pdf.md', STAMP,
                                str(self.archive / f'{SECOND}.pdf.yml')]),
            [second, first])

    def test_find_all_looks_up_every_argument(self):
        self.ingested(f'{STAMP}.pdf')
        with self.assertRaisesRegex(Filez4EvaError, 'nope: no such'):
            Documents(self.intake).find_all([STAMP, 'nope'])
