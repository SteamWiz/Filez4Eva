"""Tests for the list command (#127): what is in the intake, one line per
document, read-only"""

from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml
from wizlib.config_handler import ConfigHandler
from wizlib.test_case import WizLibTestCase

from filez4eva import Filez4EvaApp
from filez4eva.command.list_command import (
    ListCommand, file_type, heading, shorten)
from filez4eva.error import Filez4EvaError

from test import run


# Documents in the intake, oldest first
FIRST = '20261025-140307-042'
SECOND = '20261025-140308-001'
THIRD = '20261025-140309-500'
FOURTH = '20261026-090000-000'
FIFTH = '20261027-100000-000'

INGEST = {'at': '2026-10-25T14:03:07-07:00',
          'original-name': 'Scan 1.PDF', 'source': {}}
TRANSCRIBE = {'at': '2026-10-25T14:04:00-07:00',
              'transcript': 'unused', 'model': 'm'}
GIVEN = {'at': '2026-10-25T14:05:00-07:00', 'cabinet': 'accounts',
         'data': {}}
CLASSIFY = {'at': '2026-10-25T14:05:01-07:00', 'cabinet': 'accounts',
            'data': {'date': '20261002', 'title': 'invoice'}}
REVIEW = {'at': '2026-10-25T14:06:00-07:00', 'cabinet': 'accounts',
          'data': {'date': '20261002', 'title': 'invoice'}}

TRANSCRIPT = """\
```yaml
source: Scan 1.PDF
sha256: abc
model: m
transcribed: '2026-10-25T14:04:00-07:00'
```
<!-- Transcribed by AI -->

```yaml
invoice-number: "1234"
key-labels:
  invoice-number: "Invoice No."
```

# Invoice   1234

Some text.
"""


def start(*args, intake=None, columns=200):
    """Run the app as the CLI does; return (stdout, stderr, exit code)"""
    code = 0
    env = {'COLUMNS': str(columns)}
    if intake is not None:
        env['FILEZ4EVA_INTAKE'] = str(intake)
    with patch.dict(os.environ, env), \
            patch('sys.stdout', out := StringIO()), \
            patch('sys.stderr', err := StringIO()):
        try:
            Filez4EvaApp.start(*args)
        except SystemExit as exit:
            code = exit.code
    return out.getvalue(), err.getvalue(), code


class ListTestCase(WizLibTestCase):

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.intake = Path(self.tmp.name) / 'intake'
        self.intake.mkdir()
        self.archive = self.intake / 'archive'

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, name, results=None, content='%PDF fake', transcript=None,
            sidecar=None):
        """Put a document in the intake, with a sidecar of results (or the
        raw sidecar text given), and a transcript X.md if given"""
        path = self.intake / name
        path.write_text(content)
        if sidecar is not None:
            Path(f'{path}.yml').write_text(sidecar)
        elif results is not None:
            Path(f'{path}.yml').write_text(
                yaml.safe_dump({'results': results}))
        if transcript is not None:
            Path(f'{path}.md').write_text(transcript)
        return path

    def stow(self, name, results):
        """A stowed document: its sidecar in the archive"""
        self.archive.mkdir(exist_ok=True)
        (self.archive / f'{name}.yml').write_text(yaml.safe_dump(
            {'results': dict(results, stow={'location': '/x/y.pdf'})}))

    def list(self, columns=200):
        out, err, code = start('list', intake=self.intake, columns=columns)
        self.assertEqual(code, 0, err)
        return out.splitlines(), err

    def rows(self, columns=200):
        """Each line of the list, split into its columns (the heading as
        one)"""
        lines, _ = self.list(columns)
        return [line.split(None, 4) for line in lines]


class TestList(ListTestCase):

    def test_documents_at_each_stage(self):
        # AC 1 and 2: one line each, by ID, oldest first
        self.add(f'{FOURTH}.pdf', {'ingest': INGEST, 'transcribe': TRANSCRIBE,
                                   'given': GIVEN, 'classify': CLASSIFY,
                                   'review': REVIEW},
                 transcript=TRANSCRIPT)
        self.add(f'{FIRST}.pdf', {'ingest': INGEST})
        self.add(f'{THIRD}.pdf', {'ingest': INGEST, 'transcribe': TRANSCRIBE,
                                  'given': GIVEN, 'classify': CLASSIFY},
                 transcript=TRANSCRIPT)
        self.add(f'{SECOND}.pdf', {'ingest': INGEST,
                                   'transcribe': TRANSCRIBE},
                 transcript=TRANSCRIPT)
        self.assertEqual(self.rows(), [
            [FIRST, 'pdf', '-', 'ingest'],
            [SECOND, 'pdf', '-', 'transcribe', 'Invoice 1234'],
            [THIRD, 'pdf', 'accounts', 'classify', 'Invoice 1234'],
            [FOURTH, 'pdf', 'accounts', 'review', 'Invoice 1234']])

    def test_columns_are_aligned(self):
        self.add(f'{FIRST}.jpeg', {'ingest': dict(
            INGEST, **{'original-name': 'photo.jpeg'})})
        self.add(f'{SECOND}.pdf', {'ingest': INGEST, 'given': GIVEN})
        lines, err = self.list()
        self.assertEqual(lines, [
            f'{FIRST}  jpeg  -         ingest',
            f'{SECOND}  pdf   accounts  ingest'])
        self.assertEqual(err.strip(), '2 files in the intake')

    def test_file_type_is_the_original_extension(self):
        self.add(f'{FIRST}.docx.pdf', {'ingest': dict(
            INGEST, **{'original-name': 'Report.DOCX.PDF'})})
        self.add(SECOND, {'ingest': dict(
            INGEST, **{'original-name': 'README'})})
        self.assertEqual(self.rows(), [[FIRST, 'pdf', '-', 'ingest'],
                                       [SECOND, '-', '-', 'ingest']])

    def test_review_without_classify(self):
        # A record from complete given data, or --manual
        self.add(f'{FIRST}.pdf', {'ingest': INGEST, 'given': GIVEN,
                                  'review': REVIEW})
        self.assertEqual(self.rows(), [[FIRST, 'pdf', 'accounts', 'review']])

    def test_cabinet_from_an_older_sidecar(self):
        # Before results.given, the review's or classify's cabinet
        self.add(f'{FIRST}.pdf', {'ingest': INGEST, 'classify': dict(
            CLASSIFY, cabinet='taxes')})
        self.assertEqual(self.rows(), [[FIRST, 'pdf', 'taxes', 'classify']])

    def test_text_document_is_its_own_transcript(self):
        self.add(f'{FIRST}.txt', {
            'ingest': dict(INGEST, **{'original-name': 'notes.txt'}),
            'transcribe': {'at': 'x', 'raw': True}},
            content='\n\nShopping list\nmilk\n')
        self.assertEqual(self.rows(), [
            [FIRST, 'txt', '-', 'transcribe', 'Shopping list']])

    def test_no_heading_line_uses_the_first_line(self):
        self.add(f'{FIRST}.pdf', {'ingest': INGEST,
                                  'transcribe': TRANSCRIBE},
                 transcript=TRANSCRIPT.replace('# Invoice', 'Invoice'))
        self.assertEqual(self.rows()[0][4], 'Invoice 1234')

    def test_untranscribed_document_has_no_heading(self):
        # Even with an X.md lying next to it
        self.add(f'{FIRST}.pdf', {'ingest': INGEST}, transcript=TRANSCRIPT)
        lines, _ = self.list()
        self.assertEqual(lines, [f'{FIRST}  pdf  -  ingest'])

    def test_unreadable_transcript_has_no_heading(self):
        self.add(f'{FIRST}.pdf', {'ingest': INGEST,
                                  'transcribe': TRANSCRIBE})
        lines, _ = self.list()
        self.assertEqual(lines, [f'{FIRST}  pdf  -  transcribe'])

    def test_heading_is_shortened_to_fit(self):
        long = 'Statement ' * 30
        self.add(f'{FIRST}.pdf', {'ingest': INGEST,
                                  'transcribe': TRANSCRIBE},
                 transcript=f'# {long}\n')
        lines, _ = self.list(columns=71)
        self.assertEqual(len(lines), 1)
        self.assertEqual(len(lines[0]), 71)
        self.assertTrue(lines[0].endswith('Statement Statement\u2026'))

    def test_heading_is_shown_however_narrow(self):
        self.add(f'{FIRST}.pdf', {'ingest': INGEST,
                                  'transcribe': TRANSCRIBE},
                 transcript='# ' + 'x' * 50)
        lines, _ = self.list(columns=10)
        self.assertTrue(lines[0].endswith('  ' + 'x' * 19 + '\u2026'))

    def test_stowed_documents_are_not_listed(self):
        # AC 6
        self.add(f'{SECOND}.pdf', {'ingest': INGEST})
        self.stow(f'{FIRST}.pdf', {'ingest': INGEST, 'review': REVIEW})
        self.assertEqual(self.rows(), [[SECOND, 'pdf', '-', 'ingest']])

    def test_stowed_only_is_an_empty_intake(self):
        self.stow(f'{FIRST}.pdf', {'ingest': INGEST, 'review': REVIEW})
        out, err, code = start('list', intake=self.intake)
        self.assertEqual((out, code), ('', 0))
        self.assertEqual(err.strip(), 'Intake is empty')

    def test_hidden_files_and_folders_are_not_listed(self):
        self.add(f'{FIRST}.pdf', {'ingest': INGEST})
        (self.intake / '.DS_Store').write_text('x')
        (self.intake / 'folder').mkdir()
        self.assertEqual(self.rows(), [[FIRST, 'pdf', '-', 'ingest']])


class TestBrokenSidecars(ListTestCase):
    """AC 4"""

    def test_missing_sidecar(self):
        self.add(f'{FIRST}.pdf', {'ingest': INGEST})
        self.add(f'{SECOND}.PDF', transcript=TRANSCRIPT)
        self.add(f'{THIRD}.pdf', {'ingest': INGEST})
        self.assertEqual(self.rows(), [
            [FIRST, 'pdf', '-', 'ingest'],
            [SECOND, 'pdf', '-', '?'],
            [THIRD, 'pdf', '-', 'ingest']])

    def test_broken_sidecars(self):
        self.add(f'{FIRST}.pdf', sidecar='results: [unclosed\n')
        self.add(f'{SECOND}.png', sidecar='- a list\n')
        self.add(f'{THIRD}.pdf', sidecar='results: 3\n')
        self.add(f'{FOURTH}.pdf', sidecar='')
        (self.intake / f'{FIFTH}.pdf').write_text('x')
        (self.intake / f'{FIFTH}.pdf.yml').write_bytes(b'\xff\xfe')
        self.assertEqual(self.rows(), [
            [FIRST, 'pdf', '-', '?'],
            [SECOND, 'png', '-', '?'],
            [THIRD, 'pdf', '-', '?'],
            [FOURTH, 'pdf', '-', '?'],
            [FIFTH, 'pdf', '-', '?']])

    def test_stray_sidecar_and_transcript_are_not_documents(self):
        # An X.yml or an X.md without X is not a document of its own
        (self.intake / f'{FIRST}.pdf.yml').write_text('results: {}\n')
        (self.intake / f'{SECOND}.pdf.md').write_text('# Hello\n')
        self.add(f'{THIRD}.md', content='# A Markdown document\n')
        self.assertEqual(self.rows(), [[SECOND, 'md', '-', '?'],
                                       [THIRD, 'md', '-', '?']])

    def test_file_without_extension(self):
        self.add(FIRST)
        lines, _ = self.list()
        self.assertEqual(lines, [f'{FIRST}  -  -  ?'])


class TestIntake(ListTestCase):

    def test_empty_intake(self):
        # AC 5
        out, err, code = start('list', intake=self.intake)
        self.assertEqual((out, code), ('', 0))
        self.assertEqual(err.strip(), 'Intake is empty')

    def test_missing_intake(self):
        out, err, code = start('list', intake=self.intake / 'nope')
        self.assertEqual((out, code), ('', 1))
        self.assertIn(f"Could not read intake {self.intake / 'nope'}: no "
                      "such directory", err)
        self.assertFalse((self.intake / 'nope').exists())

    def test_intake_is_a_file(self):
        path = self.intake / 'file'
        path.write_text('x')
        out, err, code = start('list', intake=path)
        self.assertEqual((out, code), ('', 1))
        self.assertIn('not a directory', err)

    def test_unreadable_intake(self):
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(filez4eva_intake=str(self.intake))
        with patch('filez4eva.command.list_command.top_level_documents',
                   side_effect=PermissionError('denied')):
            with self.assertRaises(Filez4EvaError) as raised:
                run(ListCommand(app))
        self.assertIn('Could not read intake', str(raised.exception))
        self.assertIn('denied', str(raised.exception))

    def test_takes_no_arguments(self):
        out, err, code = start('list', FIRST, intake=self.intake)
        # WizLib 5: a usage error exits with status 2
        self.assertEqual((out, code), ('', 2))
        self.assertIn(f'unrecognized arguments: {FIRST}', err)

    def test_bad_intake_setting(self):
        out, err, code = start('list', intake='relative/intake')
        self.assertEqual((out, code), ('', 1))
        self.assertIn('intake', err)


class TestReadOnly(ListTestCase):
    """AC 3"""

    def snapshot(self):
        return {str(p): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in sorted(Path(self.tmp.name).rglob('*'))
                if p.is_file()}

    def test_nothing_changes_and_no_ai(self):
        self.add(f'{FIRST}.pdf', {'ingest': INGEST})
        self.add(f'{SECOND}.pdf', {'ingest': INGEST,
                                   'transcribe': TRANSCRIBE},
                 transcript=TRANSCRIPT)
        self.add(f'{THIRD}.pdf', sidecar='[broken')
        self.add(f'{FOURTH}.pdf')
        self.stow(f'{FIFTH}.pdf', {'ingest': INGEST, 'review': REVIEW})
        names = sorted(os.listdir(self.intake))
        before = self.snapshot()
        with patch('filez4eva.command.transcribe_command.transcribe_file') \
                as transcribe, \
                patch('filez4eva.command.classify_command.ask_model') \
                as classify:
            lines, _ = self.list()
        self.assertEqual(len(lines), 4)
        transcribe.assert_not_called()
        classify.assert_not_called()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(sorted(os.listdir(self.intake)), names)


class TestHelpers(WizLibTestCase):

    def test_heading(self):
        for text, expected in [
                ('# Title\n', 'Title'),
                ('\n\n## Second level ##\n', 'Second level'),
                ('Intro line\n# Title\n', 'Title'),
                ('#hashtag\nline', '#hashtag'),
                ('#\n# \n##  ##\nText', 'Text'),
                ('```yaml\n# not: a heading\n```\nAfter', 'After'),
                ('~~~~\nx\n~~~\nstill fenced\n~~~~\nOut', 'Out'),
                ('<!-- comment -->\n\nBody', 'Body'),
                ('```yaml\nunclosed: true\n', ''),
                ('', '')]:
            with self.subTest(text=text):
                self.assertEqual(heading(text), expected)

    def test_shorten(self):
        self.assertEqual(shorten('a  b\n c', 10), 'a b c')
        self.assertEqual(shorten('abcdef', 4), 'abc\u2026')
        self.assertEqual(shorten('ab cdef', 4), 'ab\u2026')

    def test_file_type(self):
        self.assertEqual(file_type('Scan.PDF'), 'pdf')
        self.assertEqual(file_type('README'), '-')
