from datetime import datetime, timedelta, timezone
import hashlib
import os
import re
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from unittest.mock import patch

import yaml
from kwark.ai import APIError, TRANSCRIBE_DISCLAIMER
from kwark.ai import TRANSCRIBE_PROMPT as KWARK_PROMPT
from wizlib.config_handler import ConfigHandler
from wizlib.error import ConfigHandlerError
from wizlib.test_case import WizLibTestCase

from filez4eva import Filez4EvaApp
from filez4eva.command.ingest_command import read_sidecar, write_sidecar
from filez4eva.command.transcribe_command import (
    DEFAULT_MODEL, LABELS_KEY, TRANSCRIBE_PROMPT, TranscribeCommand,
    cannot_transcribe, format_transcript, read_transcript_header, split_header,
    transcribe_file, transcript_body, write_atomically)
from filez4eva.error import Filez4EvaError

from test import documents, ingest, plain, run


TRANSCRIBE = 'filez4eva.command.transcribe_command.transcribe'
OP_RUN = 'wizlib.config_handler.subprocess.run'
NOW = 'filez4eva.command.ingest_command.now'

# A fixed local time with an offset, so names and `at` are predictable
CLOCK = datetime(2026, 10, 25, 14, 3, 7, 42000,
                 tzinfo=timezone(timedelta(hours=-7)))
AT = '2026-10-25T14:03:07-07:00'
STAMP = '20261025-140307-042'


def split_transcript(text):
    """Return (header dict, rest of the file) for a transcript with a
    fenced YAML header"""
    assert text.startswith('```yaml\n')
    end = text.index('\n```\n', 8)
    return yaml.safe_load(text[8:end]), text[end + 5:]


DISCLAIMER = f'<!-- {TRANSCRIBE_DISCLAIMER} -->'


def old_transcript(sha256, model='old-model', body='# Old\n\nBody'):
    """A transcript in the earlier format, with YAML front matter"""
    return (f"---\nsource: scan.pdf\nsha256: {sha256}\nmodel: {model}\n"
            f"transcribed: '2026-10-01T00:00:00+00:00'\n---\n"
            f"{DISCLAIMER}\n\n{body}\n")


YAML_TABLE = '```yaml\n- item: USB hub\n  price: 10\n```'

# The expected output in the prompt's example: its YAML data blocks
PROMPT_EXAMPLE_OUTPUT = TRANSCRIBE_PROMPT.split('is transcribed as:\n\n')[1]

HYPHEN_LOWER = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')


def yaml_blocks(markdown):
    """Return the parsed content of each fenced YAML block in Markdown"""
    return [yaml.safe_load(block) for block in
            re.findall(r'^```yaml\n(.*?)^```$', markdown, re.M | re.S)]


class TestTranscribePrompt(WizLibTestCase):
    """The prompt Filez4Eva sends with every file the model transcribes"""

    def assertSays(self, *phrases):
        flat = ' '.join(TRANSCRIBE_PROMPT.split())
        for phrase in phrases:
            self.assertIn(phrase, flat)

    def test_differs_from_kwark_default(self):
        self.assertNotEqual(TRANSCRIBE_PROMPT, KWARK_PROMPT)

    def test_full_transcription_as_before(self):
        self.assertSays('verbatim and in full',
                        'describe them precisely',
                        'may consist exclusively of description')

    def test_structured_data_as_yaml_instead_of_markdown(self):
        self.assertSays(
            'Transcribe all structured data as fenced YAML code blocks',
            'instead of Markdown tables or lists',
            'tables, form-style label/value fields',
            'line items',
            'Never write a Markdown table')

    def test_tabular_data_as_arrays(self):
        self.assertSays('as a YAML array, one item per row')

    def test_hyphen_separated_lower_keys(self):
        self.assertSays('hyphen-separated-lower keys', '`invoice-number`',
                        '`unit-price`')

    def test_key_label_mapping(self):
        self.assertSays(f'`{LABELS_KEY}` mapping from each key used',
                        'the label as it appeared in the document',
                        'invoice-number: "Invoice No."')

    def test_headings_and_prose_stay_markdown(self):
        self.assertSays('Keep headings and running prose as Markdown')

    def test_example_shows_the_expected_form(self):
        self.assertNotIn('|', PROMPT_EXAMPLE_OUTPUT)
        fields, table = yaml_blocks(PROMPT_EXAMPLE_OUTPUT)
        self.assertEqual(fields['invoice-number'], '1234')
        self.assertEqual(fields[LABELS_KEY]['invoice-number'], 'Invoice No.')
        self.assertIsInstance(table['line-items'], list)
        self.assertEqual(len(table['line-items']), 2)
        self.assertEqual(table['line-items'][0]['unit-price'], '$10.00')
        for block in (fields, table):
            labels = block[LABELS_KEY]
            keys = {k for k in block if k != LABELS_KEY}
            for value in block.values():
                if isinstance(value, list):
                    keys |= {k for row in value for k in row}
            self.assertEqual(set(labels), keys)
            for key in keys | {LABELS_KEY}:
                self.assertRegex(key, HYPHEN_LOWER)


class TestTranscribeFile(WizLibTestCase):
    """The in-place transcription with the sha256 cache, used by the
    transcribe stage"""

    def setUp(self):
        self.tempdir = TemporaryDirectory()
        self.dir = Path(self.tempdir.name)
        self.source = self.dir / 'scan.pdf'
        self.source.write_bytes(b'%PDF-1.4 fake')
        self.sha = hashlib.sha256(b'%PDF-1.4 fake').hexdigest()
        self.target = self.dir / 'scan.pdf.md'

    def tearDown(self):
        self.tempdir.cleanup()

    def run_file(self, model=DEFAULT_MODEL, api_key=None):
        return transcribe_file(self.source, model, api_key)

    def test_writes_transcript_with_fenced_header(self):
        with patch(TRANSCRIBE, return_value='# Hello\n\nWorld\n') as t:
            target, status = self.run_file()
        self.assertEqual(target, self.target)
        self.assertEqual(status, 'Transcribed')
        t.assert_called_once_with(self.source, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        front, rest = split_transcript(self.target.read_text())
        self.assertEqual(list(front), ['source', 'sha256', 'model',
                                       'transcribed'])
        self.assertEqual(front['source'], 'scan.pdf')
        self.assertEqual(front['sha256'], self.sha)
        self.assertEqual(front['model'], DEFAULT_MODEL)
        stamp = datetime.fromisoformat(front['transcribed'])
        self.assertIsNotNone(stamp.tzinfo)
        self.assertEqual(
            rest, f"<!-- {TRANSCRIBE_DISCLAIMER} -->\n\n# Hello\n\nWorld\n")

    def test_model_and_key_passed(self):
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_file('claude-x', 'sk-test')
        t.assert_called_once_with(self.source, model='claude-x',
                                  api_key='sk-test', prompt=TRANSCRIBE_PROMPT)
        front, _ = split_transcript(self.target.read_text())
        self.assertEqual(front['model'], 'claude-x')

    def test_adds_trailing_newline(self):
        with patch(TRANSCRIBE, return_value='Text'):
            self.run_file()
        self.assertTrue(self.target.read_text().endswith('\n\nText\n'))

    def test_odd_file_name_is_valid_yaml(self):
        self.source = self.dir / "it's: #1 - 'odd'\".pdf"
        self.source.write_bytes(b'x')
        with patch(TRANSCRIBE, return_value='x'):
            target, _ = self.run_file()
        self.assertEqual(read_transcript_header(target)['source'],
                         self.source.name)

    def test_cache_hit_skips_transcription(self):
        with patch(TRANSCRIBE, return_value='first'):
            self.run_file()
        before = self.target.read_text()
        with patch(TRANSCRIBE, return_value='second') as t:
            target, status = self.run_file()
        t.assert_not_called()
        self.assertEqual(target, self.target)
        self.assertEqual(status, 'Unchanged')
        self.assertEqual(self.target.read_text(), before)

    def test_sha_mismatch_retranscribes(self):
        with patch(TRANSCRIBE, return_value='first'):
            self.run_file()
        self.source.write_bytes(b'changed')
        with patch(TRANSCRIBE, return_value='second') as t:
            self.run_file()
        t.assert_called_once()
        front, rest = split_transcript(self.target.read_text())
        self.assertEqual(front['sha256'],
                         hashlib.sha256(b'changed').hexdigest())
        self.assertTrue(rest.endswith('\nsecond\n'))

    def test_unparseable_transcript_retranscribes(self):
        for content in ['no header', '---\n: [bad\n---\nx',
                        '---\nunterminated', '---\n- a list\n---\n',
                        '```yaml\n: [bad\n```\nx', '```yaml\nunterminated',
                        '```yaml\n- a list\n```\n', '']:
            self.target.write_text(content)
            with patch(TRANSCRIBE, return_value='new') as t:
                self.run_file()
            t.assert_called_once()
            self.assertTrue(self.target.read_text().endswith('\nnew\n'))

    def test_read_front_matter_missing_file(self):
        self.assertEqual(read_transcript_header(self.dir / 'missing.md'), {})

    def test_kwark_error_raises(self):
        with patch(TRANSCRIBE, side_effect=APIError('boom')), \
                self.assertRaises(Filez4EvaError) as raised:
            self.run_file()
        self.assertIn('boom', str(raised.exception))
        self.assertIsInstance(raised.exception.__cause__, APIError)
        self.assertFalse(self.target.exists())

    def test_kwark_error_keeps_existing_transcript(self):
        self.target.write_text('old')
        with patch(TRANSCRIBE, side_effect=APIError('boom')), \
                self.assertRaises(Filez4EvaError):
            self.run_file()
        self.assertEqual(self.target.read_text(), 'old')

    def test_missing_file(self):
        self.source = self.dir / 'missing.pdf'
        with patch(TRANSCRIBE) as t, self.assertRaises(Filez4EvaError):
            self.run_file()
        t.assert_not_called()

    def test_directory_is_not_a_file(self):
        self.source = self.dir
        with patch(TRANSCRIBE) as t, self.assertRaises(Filez4EvaError):
            self.run_file()
        t.assert_not_called()

    def test_transcript_body(self):
        text = format_transcript('a.pdf', 'abc', 'm', 't', '# Title\n\nBody')
        self.assertEqual(transcript_body(text), '# Title\n\nBody')
        self.assertEqual(transcript_body('plain\ntext\n'), 'plain\ntext')

    def test_writes_fenced_header_exactly(self):
        text = format_transcript('a.pdf', 'abc', 'm', 't', 'Body')
        self.assertEqual(text, "```yaml\nsource: a.pdf\nsha256: abc\n"
                               "model: m\ntranscribed: t\n```\n"
                               f"{DISCLAIMER}\n\nBody\n")

    def test_old_front_matter_transcript_is_reused(self):
        self.target.write_text(old_transcript(self.sha))
        before = self.target.read_text()
        with patch(TRANSCRIBE) as t:
            target, status = self.run_file()
        t.assert_not_called()
        self.assertEqual(status, 'Unchanged')
        self.assertEqual(self.target.read_text(), before)
        self.assertEqual(read_transcript_header(target)['model'],
                         'old-model')

    def test_old_front_matter_transcript_body(self):
        self.assertEqual(transcript_body(old_transcript('abc')),
                         '# Old\n\nBody')

    def test_yaml_table_at_start_of_body_stays_in_body(self):
        markdown = f'{YAML_TABLE}\n\nTotal: 10'
        text = format_transcript('a.pdf', 'abc', 'm', 't', markdown)
        header, _ = split_header(text)
        self.assertEqual(header['sha256'], 'abc')
        self.assertEqual(transcript_body(text), markdown)
        old = old_transcript('abc', body=markdown)
        self.assertEqual(transcript_body(old), markdown)

    def test_body_of_yaml_data_blocks_round_trips(self):
        markdown = PROMPT_EXAMPLE_OUTPUT
        with patch(TRANSCRIBE, return_value=markdown):
            self.run_file()
        text = self.target.read_text()
        self.assertEqual(read_transcript_header(self.target)['sha256'],
                         self.sha)
        self.assertEqual(transcript_body(text), markdown.strip('\n'))

    def test_header_only_counts_on_the_first_line(self):
        late = (f"{DISCLAIMER}\n```yaml\nsource: a.pdf\nsha256: abc\n```\n"
                "Body\n")
        self.target.write_text(late)
        self.assertEqual(read_transcript_header(self.target), {})
        self.assertEqual(transcript_body(late),
                         "```yaml\nsource: a.pdf\nsha256: abc\n```\nBody")
        blank_first = '\n```yaml\nsha256: abc\n```\nBody'
        self.assertEqual(split_header(blank_first), ({}, blank_first.split(
            '\n')))

    def test_unterminated_header_keeps_the_body(self):
        text = '```yaml\nsha256: abc\nBody\n'
        self.assertEqual(split_header(text), ({}, text.splitlines()))
        self.assertEqual(transcript_body(text), text.strip('\n'))

    def test_new_transcript_reused_with_header_values(self):
        with patch(TRANSCRIBE, return_value=f'{YAML_TABLE}\nx'):
            self.run_file('claude-x')
        header = read_transcript_header(self.target)
        self.assertEqual(header['sha256'], self.sha)
        self.assertEqual(header['model'], 'claude-x')
        self.assertEqual(transcript_body(self.target.read_text()),
                         f'{YAML_TABLE}\nx')

    def test_write_atomically_cleans_up_on_write_error(self):
        target = self.dir / 'out.md'
        with self.assertRaises(TypeError):
            write_atomically(target, None)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                         ['scan.pdf'])

    def test_write_atomically_cleans_up_on_replace_error(self):
        target = self.dir / 'out.md'
        with patch('os.replace', side_effect=OSError('nope')), \
                self.assertRaises(OSError):
            write_atomically(target, 'x')
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                         ['scan.pdf'])


class TranscribeTestCase(WizLibTestCase):
    """A temporary intake (also set in FILEZ4EVA_INTAKE, so nothing ever
    touches the real one), a temporary source directory and a frozen
    clock"""

    def setUp(self):
        super().setUp()
        intake_tmp = TemporaryDirectory()
        source_tmp = TemporaryDirectory()
        self.addCleanup(intake_tmp.cleanup)
        self.addCleanup(source_tmp.cleanup)
        self.intake = Path(intake_tmp.name) / 'intake'
        self.source = Path(source_tmp.name)
        for patcher in [patch(NOW, return_value=CLOCK),
                        patch.dict(os.environ,
                                   {'FILEZ4EVA_INTAKE': str(self.intake)})]:
            patcher.start()
            self.addCleanup(patcher.stop)

    def make(self, name, content='%PDF-1.4 fake', where=None):
        path = (where or self.source) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def make_document(self, name, results=None, content='%PDF-1.4 fake'):
        """Create an ingested document in the intake, with its sidecar"""
        path = self.make(name, content, self.intake)
        write_sidecar(path, {'results': results or {
            'ingest': {'at': AT, 'original-name': 'orig.pdf',
                       'source': {}}}})
        return path

    def run_command(self, path=None, config=None, **vals):
        """Run the command directly with fake config; return (result,
        command, stderr)"""
        app = Filez4EvaApp()
        app.config = ConfigHandler.fake(filez4eva_intake=str(self.intake),
                                        **(config or {}))
        # Just this stage, unless a test says otherwise
        vals.setdefault('through', 'transcribe')
        command = TranscribeCommand(app, documents=documents(path), **vals)
        with self.patchout(), self.patcherr() as e:
            result = run(command)
            e.seek(0)
            return result, command, e.read()

    def run_app(self, *args, config_text='', debug=False):
        """Run via the app with a config file; return (stdout, stderr,
        exit code)"""
        code = 0
        with self.patchout() as o, self.patcherr() as e, \
                self.patch_stream(''), \
                NamedTemporaryFile('w+', suffix='.yml') as cf:
            cf.write(config_text)
            cf.flush()
            try:
                Filez4EvaApp.start('--config', cf.name, 'transcribe',
                                   '--through', 'transcribe',
                                   *[str(a) for a in args], debug=debug)
            except SystemExit as exit:
                code = exit.code
            o.seek(0)
            e.seek(0)
            return o.read(), e.read(), code

    def intake_names(self):
        return sorted(p.name for p in self.intake.iterdir())


class TestTranscribeCommand(TranscribeTestCase):

    def test_ingested_file_by_id(self):
        source = self.make('Scan 1.PDF')
        document = ingest(source, self.intake)
        with patch(TRANSCRIBE, return_value='# Hello\n\nWorld\n') as t:
            result, command, _ = self.run_command(STAMP)
        transcript = self.intake / f'{STAMP}.pdf.md'
        self.assertEqual(document, self.intake / f'{STAMP}.pdf')
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertEqual(result, str(transcript))
        self.assertEqual(command.status, 'Transcribed 1 file')
        self.assertEqual(self.intake_names(), [
            f'{STAMP}.pdf', f'{STAMP}.pdf.md', f'{STAMP}.pdf.yml'])
        front, rest = split_transcript(transcript.read_text())
        self.assertEqual(front['source'], f'{STAMP}.pdf')
        self.assertTrue(rest.endswith('\n# Hello\n\nWorld\n'))
        results = read_sidecar(document)['results']
        self.assertEqual(list(results), ['ingest', 'transcribe'])
        self.assertEqual(results['ingest']['original-name'], 'Scan 1.PDF')
        self.assertEqual(results['transcribe'], {
            'at': AT, 'model': DEFAULT_MODEL,
            'transcript': f'{STAMP}.pdf.md',
            'length': len('# Hello\n\nWorld')})

    def test_new_file_or_directory_is_an_error(self):
        # AC 8: new files go through ingest
        source = self.make('bill.pdf')
        for path in [source, self.source]:
            with self.subTest(path=path), patch(TRANSCRIBE) as t, \
                    self.assertRaisesRegex(
                        Filez4EvaError,
                        f'{path} is not an ingested document; new files go '
                        f'through ingest first: filez4eva ingest {path}'):
                self.run_command(path)
            t.assert_not_called()
        self.assertTrue(source.is_file())
        self.assertFalse(self.intake.exists() and self.intake_names())

    def test_no_path_is_the_intake(self):
        document = self.make_document(f'{STAMP}.pdf')
        archived = self.make('old.pdf.yml', 'x', self.intake / 'archive')
        self.make('old.pdf', where=self.intake / 'archive')
        with patch(TRANSCRIBE, return_value='Body') as t:
            result, command, _ = self.run_command()
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertEqual(result, f'{document}.md')
        self.assertEqual(command.status, 'Transcribed 1 file')
        self.assertEqual(sorted(p.name for p in archived.parent.iterdir()),
                         ['old.pdf', 'old.pdf.yml'])
        self.assertEqual(archived.read_text(), 'x')
        results = read_sidecar(document)['results']
        self.assertEqual(results['ingest']['original-name'], 'orig.pdf')
        self.assertEqual(results['transcribe']['length'], 4)

    def test_file_in_intake_that_is_not_a_document_is_an_error(self):
        document = self.make_document(f'{STAMP}.pdf')
        stray = self.make('stray.pdf', where=self.intake)
        sub = self.intake / 'sub'
        inner = self.make('inner.pdf', where=sub)
        for path in [self.intake, stray, sub, inner]:
            with self.subTest(path=path.name), patch(TRANSCRIBE) as t, \
                    self.assertRaisesRegex(Filez4EvaError,
                                           'is not an ingested document; '
                                           'new files go through ingest'):
                self.run_command([document, path])
            t.assert_not_called()
        self.assertEqual(self.intake_names(), [
            f'{STAMP}.pdf', f'{STAMP}.pdf.yml', 'stray.pdf', 'sub'])
        self.assertEqual(list(read_sidecar(document)['results']), ['ingest'])

    def test_companions_in_intake_are_not_documents(self):
        document = self.make_document(f'{STAMP}.png')
        transcript = self.make(f'{STAMP}.png.md', 'stale', self.intake)
        self.make('.hidden', where=self.intake)
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_command()
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertTrue(transcript.read_text().endswith('\nx\n'))
        self.assertEqual(self.intake_names(), [
            '.hidden', f'{STAMP}.png', f'{STAMP}.png.md', f'{STAMP}.png.yml'])

    def test_no_path_ingests_nothing(self):
        document = self.make_document(f'{STAMP}.pdf')
        stray = self.make('Dropped.PDF', where=self.intake)
        with patch(TRANSCRIBE, return_value='x') as t:
            _, command, err = self.run_command()
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertTrue(stray.exists())
        self.assertFalse(Path(f'{stray}.yml').exists())
        self.assertIn(f'Not ingested: {stray}', err)
        self.assertEqual(command.status, 'Transcribed 1 file')

    def test_no_path_with_only_strays(self):
        stray = self.make('Dropped.PDF', where=self.intake)
        with patch(TRANSCRIBE) as t:
            out, err, code = self.run_app()
        t.assert_not_called()
        self.assertEqual(code, 0)
        self.assertEqual(out, '')
        self.assertIn(f'Not ingested: {stray}', err)
        self.assertIn('Nothing to transcribe: no documents ingested in the '
                      'intake', err)
        self.assertTrue(stray.exists())

    def test_empty_intake(self):
        with patch(TRANSCRIBE) as t:
            out, err, code = self.run_app()
        t.assert_not_called()
        self.assertEqual(code, 0)
        self.assertEqual(out, '')
        self.assertEqual(err, 'Nothing to transcribe: the intake is empty\n')

    def test_documents_by_id_in_the_order_given(self):
        first = self.make_document(f'{STAMP}.pdf')
        second = self.make_document('20261025-140307-043.pdf')
        third = self.make_document('20261025-140307-044.pdf')
        with patch(TRANSCRIBE, return_value='x') as t:
            result, command, _ = self.run_command(
                ['20261025-140307-044', str(first)])
        self.assertEqual([c.args[0] for c in t.call_args_list],
                         [third, first])
        self.assertEqual(result.splitlines(), [f'{third}.md', f'{first}.md'])
        self.assertEqual(command.status, 'Transcribed 2 files')
        self.assertNotIn('transcribe', read_sidecar(second)['results'])

    def test_every_form_finds_the_document(self):
        # AC 1
        for form in [STAMP, f'{STAMP}.pdf', f'{STAMP}.pdf.md',
                     f'{STAMP}.pdf.yml', 'intake', 'intake.md', 'intake.yml']:
            with self.subTest(form=form):
                document = self.make_document(f'{STAMP}.pdf')
                if form.startswith('intake'):
                    form = str(document) + form[len('intake'):]
                with patch(TRANSCRIBE, return_value='x') as t:
                    result, _, _ = self.run_command(form)
                t.assert_called_once_with(
                    document, model=DEFAULT_MODEL, api_key=None,
                    prompt=TRANSCRIBE_PROMPT)
                self.assertEqual(result, f'{document}.md')
                for path in self.intake.iterdir():
                    path.unlink()

    def test_document_named_twice_is_done_once(self):
        document = self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE, return_value='x') as t:
            _, command, _ = self.run_command(
                [STAMP, document.name, f'{document}.yml', STAMP])
        t.assert_called_once()
        self.assertEqual(command.status, 'Transcribed 1 file')

    def test_ids_from_app(self):
        document = self.make_document(f'{STAMP}.pdf')
        self.make_document('20261025-140307-043.pdf')
        with patch(TRANSCRIBE, return_value='x') as t:
            out, err, code = self.run_app(STAMP)
        self.assertEqual(code, 0)
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertEqual(out.strip(), f'{document}.md')
        self.assertEqual(plain(err), f'Transcribing {document.name} '
                         '(orig.pdf)\nTranscribed 1 file\n')

    def test_argument_that_is_not_a_document_is_an_error(self):
        # AC 7: nothing is transcribed, not even the good one
        document = self.make_document(f'{STAMP}.pdf')
        good = document.name
        stray = self.make('stray.pdf', where=self.intake)
        outside = self.make('outside.pdf', where=self.source)
        Path(f'{outside}.yml').write_text('results: {}')
        hidden = self.make('.hidden.pdf', where=self.intake)
        self.make('.hidden.pdf.yml', 'x', self.intake)
        new = 'new files go through ingest first'
        for name, message in [
                ('missing.pdf', 'missing.pdf: no such document in the '
                 'intake'),
                ('20261025-140307', 'no such document'),
                ('20261025-140307-04', 'no such document'),
                (STAMP + '.png', 'no such document'),
                (stray.name, f'{stray.name} is not an ingested document; '
                 f'{new}: filez4eva ingest {stray}'),
                (str(stray), new), (str(outside), new),
                (str(self.source / f'{STAMP}.pdf'), 'no such document'),
                ('archive', 'no such document'), (hidden.name, new)]:
            with self.subTest(name=name), patch(TRANSCRIBE) as t, \
                    self.assertRaisesRegex(Filez4EvaError, message):
                self.run_command([good, name])
            t.assert_not_called()
        self.assertNotIn('transcribe', read_sidecar(document)['results'])

    def test_stowed_document_without_a_stow_location_is_an_error(self):
        # #118: a stowed document can be redone, but only one whose
        # archived sidecar records where it was stowed
        document = self.make_document(f'{STAMP}.pdf')
        archive = self.intake / 'archive'
        sidecar = self.make('20261025-140307-043.pdf.yml', 'results: {}',
                            archive)
        config = {'filez4eva_target': str(self.source / 'target')}
        for name in ['20261025-140307-043', '20261025-140307-043.pdf',
                     str(archive / '20261025-140307-043.pdf'),
                     str(sidecar)]:
            with self.subTest(name=name), patch(TRANSCRIBE) as t, \
                    self.assertRaisesRegex(
                        Filez4EvaError,
                        "20261025-140307-043 can't be redone: its sidecar "
                        ".* records no stow location"):
                self.run_command([STAMP, name], config=config)
            t.assert_not_called()
        self.assertNotIn('transcribe', read_sidecar(document)['results'])
        self.assertEqual(sidecar.read_text(), 'results: {}')

    def test_ambiguous_id_is_an_error(self):
        # A stamp reused after its document was stowed (another extension)
        document = self.make_document(f'{STAMP}.pdf')
        archive = self.intake / 'archive'
        self.make(f'{STAMP}.png.yml', 'results: {}', archive)
        with patch(TRANSCRIBE) as t, self.assertRaisesRegex(
                Filez4EvaError,
                f'{STAMP} matches more than one document: {document}, '
                f'{archive / STAMP}.png.yml'):
            self.run_command(STAMP)
        t.assert_not_called()
        # The name tells them apart
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_command(document.name)
        t.assert_called_once()

    def test_new_file_from_app_is_an_error(self):
        source = self.make('a.pdf')
        with patch(TRANSCRIBE) as t:
            out, err, code = self.run_app(source)
        t.assert_not_called()
        self.assertEqual(code, 1)
        self.assertIn(f'filez4eva ingest {source}', err)
        self.assertTrue(source.exists())

    def test_already_transcribed_is_skipped(self):
        document = self.make_document(f'{STAMP}.pdf', {
            'ingest': {'at': AT}, 'transcribe': {'at': AT}})
        before = Path(f'{document}.yml').read_text()
        with patch(TRANSCRIBE) as t:
            result, command, _ = self.run_command()
        t.assert_not_called()
        self.assertEqual(result, '')
        self.assertEqual(command.status,
                         'Nothing to transcribe (1 file already transcribed)')
        self.assertEqual(Path(f'{document}.yml').read_text(), before)
        self.assertEqual(self.intake_names(),
                         [f'{STAMP}.pdf', f'{STAMP}.pdf.yml'])

    def test_already_transcribed_counted_with_others(self):
        self.make_document(f'{STAMP}.pdf', {'ingest': {}, 'transcribe': {}})
        self.make_document('20261025-140307-099.pdf')
        with patch(TRANSCRIBE, return_value='x') as t:
            _, command, _ = self.run_command()
        t.assert_called_once()
        # #117: the transcribed document is left alone, not counted
        self.assertEqual(command.status, 'Transcribed 1 file')

    def test_existing_transcript_with_matching_sha_is_reused(self):
        document = self.make_document(f'{STAMP}.pdf')
        sha = hashlib.sha256(document.read_bytes()).hexdigest()
        Path(f'{document}.md').write_text(format_transcript(
            document.name, sha, 'claude-earlier', 'then', 'Cached text'))
        with patch(TRANSCRIBE) as t:
            result, command, _ = self.run_command(
                config={'filez4eva_transcribe_model': 'claude-now'})
        t.assert_not_called()
        self.assertEqual(result, f'{document}.md')
        self.assertEqual(command.status, 'Transcribed 1 file')
        transcribe = read_sidecar(document)['results']['transcribe']
        self.assertEqual(transcribe['model'], 'claude-earlier')
        self.assertEqual(transcribe['length'], len('Cached text'))

    def test_existing_front_matter_transcript_is_reused(self):
        document = self.make_document(f'{STAMP}.pdf')
        sha = hashlib.sha256(document.read_bytes()).hexdigest()
        body = f'{YAML_TABLE}\n\nCached text'
        Path(f'{document}.md').write_text(
            old_transcript(sha, 'claude-earlier', body))
        with patch(TRANSCRIBE) as t:
            result, command, _ = self.run_command(
                config={'filez4eva_transcribe_model': 'claude-now'})
        t.assert_not_called()
        self.assertEqual(result, f'{document}.md')
        transcribe = read_sidecar(document)['results']['transcribe']
        self.assertEqual(transcribe['model'], 'claude-earlier')
        self.assertEqual(transcribe['length'], len(body))

    def test_only_in_intake(self):
        document = self.make_document(f'{STAMP}.pdf')
        stray = self.make('stray.pdf', where=self.intake)
        with patch(TRANSCRIBE, return_value='x') as t:
            _, command, err = self.run_command(only=True)
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertTrue(stray.exists())
        self.assertIn(f'Not ingested: {stray}', err)
        self.assertEqual(command.status, 'Transcribed 1 file')

    def test_id_from_app(self):
        document = self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE, return_value='x') as t:
            out, err, code = self.run_app(STAMP)
        t.assert_called_once()
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), f'{document}.md')

    def test_failure_is_reported_and_run_carries_on(self):
        self.make_document(f'{STAMP}.pdf')
        failed = self.make_document('20261025-140307-043.png')
        self.make_document('20261025-140307-044.pdf')

        def fake(path, **kwargs):
            if path.suffix == '.png':
                raise APIError('unsupported')
            return 'x'
        with patch(TRANSCRIBE, side_effect=fake) as t:
            out, err, code = self.run_app()
        self.assertEqual(t.call_count, 3)
        self.assertEqual(code, 1)
        self.assertIn(f"Failed to transcribe {failed}: Transcription failed: "
                      "unsupported", err)
        self.assertIn('1 of 3 files failed', err)
        self.assertEqual(out.splitlines(), [
            str(self.intake / f'{STAMP}.pdf.md'),
            str(self.intake / '20261025-140307-044.pdf.md')])
        self.assertNotIn('transcribe', read_sidecar(failed)['results'])
        self.assertFalse(Path(f'{failed}.md').exists())

    def test_failed_document_is_done_on_next_run(self):
        self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE, side_effect=APIError('boom')), \
                self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
            self.run_command()
        with patch(TRANSCRIBE, return_value='x'):
            _, command, _ = self.run_command()
        self.assertEqual(command.status, 'Transcribed 1 file')

    def test_single_file_failure_exits_non_zero(self):
        self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE, side_effect=APIError('boom')):
            out, err, code = self.run_app(STAMP)
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('boom', err)

    def test_bad_sidecar_is_a_failure_and_left_alone(self):
        for content in [': [bad', '- a list', 'results: [1]', b'\xff']:
            with self.subTest(content=content):
                document = self.make_document(f'{STAMP}.pdf')
                sidecar = Path(f'{document}.yml')
                if isinstance(content, bytes):
                    sidecar.write_bytes(content)
                else:
                    sidecar.write_text(content)
                with patch(TRANSCRIBE, return_value='x') as t, \
                        self.assertRaises(Filez4EvaError):
                    self.run_command()
                t.assert_not_called()
                self.assertEqual(sidecar.read_bytes(),
                                 content if isinstance(content, bytes)
                                 else content.encode())

    def test_sidecar_with_empty_results(self):
        document = self.make_document(f'{STAMP}.pdf')
        Path(f'{document}.yml').write_text('results:\nnote: kept\n')
        with patch(TRANSCRIBE, return_value='x'):
            self.run_command()
        data = read_sidecar(document)
        self.assertEqual(data['note'], 'kept')
        self.assertIn('transcribe', data['results'])

    def test_unreadable_transcript_is_a_failure(self):
        document = self.make_document(f'{STAMP}.pdf')
        missing = self.intake / 'missing.md'
        with patch('filez4eva.command.transcribe_command.transcribe_file',
                   return_value=(missing, 'Transcribed')), \
                self.assertRaisesRegex(Filez4EvaError, '1 of 1 file'):
            self.run_command()
        self.assertNotIn('transcribe', read_sidecar(document)['results'])

    def test_missing_path(self):
        with patch(TRANSCRIBE) as t, \
                self.assertRaisesRegex(Filez4EvaError, 'no such document'):
            self.run_command(self.source / 'missing.pdf')
        t.assert_not_called()

    def test_missing_path_from_app(self):
        out, err, code = self.run_app(self.source / 'missing.pdf')
        self.assertEqual(code, 1)
        self.assertIn('no such document', err)

    def test_intake_subdirectory_is_never_touched(self):
        self.make_document(f'{STAMP}.pdf')
        archive = self.intake / 'archive'
        old = self.make('old.pdf', where=archive)
        for path in [archive, old]:
            with self.subTest(path=path.name), patch(TRANSCRIBE) as t, \
                    self.assertRaisesRegex(Filez4EvaError,
                                           'not an ingested document'):
                self.run_command(path)
            t.assert_not_called()
        self.assertEqual(sorted(p.name for p in archive.iterdir()),
                         ['old.pdf'])

    def test_symlink_to_intake_subdirectory_is_never_touched(self):
        archive = self.intake / 'archive'
        old = self.make('old.pdf', where=archive)
        self.make('old.pdf.yml', 'x', archive)
        link = self.source / 'link'
        link.symlink_to(archive, target_is_directory=True)
        with patch(TRANSCRIBE) as t, \
                self.assertRaisesRegex(Filez4EvaError,
                                       'not an ingested document'):
            self.run_command(link)
        t.assert_not_called()
        self.assertEqual(sorted(p.name for p in archive.iterdir()),
                         ['old.pdf', 'old.pdf.yml'])
        self.assertEqual(sorted(p.name for p in self.intake.iterdir()),
                         ['archive'])
        self.assertTrue(old.is_file())

    def test_intake_through_dot_dot_is_an_error(self):
        document = self.make_document(f'{STAMP}.pdf')
        (self.intake / 'archive').mkdir()
        with patch(TRANSCRIBE) as t, \
                self.assertRaisesRegex(Filez4EvaError,
                                       'not an ingested document'):
            self.run_command(self.intake / 'archive' / '..')
        t.assert_not_called()
        self.assertFalse(Path(f'{document}.md').exists())

    def test_symlink_to_intake_document_is_an_error(self):
        document = self.make_document(f'{STAMP}.pdf')
        link = self.source / 'link.pdf'
        link.symlink_to(document)
        with patch(TRANSCRIBE) as t, \
                self.assertRaisesRegex(Filez4EvaError,
                                       'not an ingested document'):
            self.run_command(link)
        t.assert_not_called()

    def test_force_is_not_an_option(self):
        source = self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE) as t:
            out, err, code = self.run_app('--force', source)
        # WizLib 5: a usage error exits with status 2
        self.assertEqual(code, 2)
        self.assertRegex(err, 'unrecognized arguments: .*--force')
        t.assert_not_called()
        self.assertTrue(source.exists())

    def test_stdout_and_status_from_app(self):
        ingest(self.make('scan.pdf'), self.intake)
        with patch(TRANSCRIBE, return_value='x'):
            out, err, code = self.run_app(STAMP)
        self.assertEqual(code, 0)
        # stdout has only the result path; progress goes to stderr
        self.assertEqual(out, str(self.intake / f'{STAMP}.pdf.md'))
        self.assertEqual(plain(err), f'Transcribing {STAMP}.pdf (scan.pdf)\n'
                         'Transcribed 1 file\n')
        with patch(TRANSCRIBE) as t:
            out, err, code = self.run_app()
        t.assert_not_called()
        self.assertEqual(out, '')
        self.assertEqual(
            err, 'Nothing to transcribe (1 file already transcribed)\n')


class TestTranscribeThroughSymlink(TranscribeTestCase):
    """Source and intake reached through a symbolic link, as the macOS
    temporary directory is (/var is a link to /private/var): messages and
    output use the paths as given, never a mix of resolved and unresolved
    ones. Holds without the symlinked temporary directory of conftest.py."""

    def setUp(self):
        super().setUp()
        real = self.source / 'real'
        (real / 'in').mkdir(parents=True)
        link = self.source / 'link'
        link.symlink_to(real, target_is_directory=True)
        self.source = link / 'in'
        self.intake = link / 'intake'
        os.environ['FILEZ4EVA_INTAKE'] = str(self.intake)

    def test_failure_names_the_document_as_given(self):
        self.make_document(f'{STAMP}.pdf')
        failed = self.make_document('20261025-140307-043.png')

        def fake(path, **kwargs):
            if path.suffix == '.png':
                raise APIError('unsupported')
            return 'x'
        with patch(TRANSCRIBE, side_effect=fake):
            out, err, code = self.run_app()
        self.assertEqual(code, 1)
        self.assertIn(f"Failed to transcribe {failed}: Transcription failed: "
                      "unsupported", err)
        self.assertEqual(out.strip(), str(self.intake / f'{STAMP}.pdf.md'))

    def test_intake_given_as_path_through_link_is_an_error(self):
        self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE) as t, \
                self.assertRaisesRegex(Filez4EvaError,
                                       'not an ingested document'):
            self.run_command(self.intake)
        t.assert_not_called()

    def test_path_names_document_as_given(self):
        document = self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE, return_value='x'):
            result, _, _ = self.run_command(str(document))
        self.assertEqual(result, f'{document}.md')

    def test_id_names_document_as_given(self):
        document = self.make_document(f'{STAMP}.pdf')
        with patch(TRANSCRIBE, return_value='x') as t:
            result, _, _ = self.run_command(STAMP)
        t.assert_called_once_with(document, model=DEFAULT_MODEL,
                                  api_key=None, prompt=TRANSCRIBE_PROMPT)
        self.assertEqual(result, f'{document}.md')


class TestTranscribeSettings(TranscribeTestCase):

    def setUp(self):
        super().setUp()
        self.file = ingest(self.make('scan.pdf'), self.intake)
        self.document = self.intake / f'{STAMP}.pdf'

    def test_default_model(self):
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_command(self.file)
        self.assertEqual(t.call_args.kwargs['model'], 'claude-opus-4-6')

    def test_configured_model(self):
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_command(self.file,
                             {'filez4eva_transcribe_model': 'claude-x'})
        self.assertEqual(t.call_args.kwargs['model'], 'claude-x')
        front, _ = split_transcript(Path(f'{self.document}.md').read_text())
        self.assertEqual(front['model'], 'claude-x')
        self.assertEqual(
            read_sidecar(self.document)['results']['transcribe']['model'],
            'claude-x')

    def test_configured_key(self):
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_command(self.file,
                             {'filez4eva_anthropic_key': 'sk-test'})
        self.assertEqual(t.call_args.kwargs['api_key'], 'sk-test')

    def test_empty_key_is_none(self):
        with patch(TRANSCRIBE, return_value='x') as t:
            self.run_command(self.file, {'filez4eva_anthropic_key': ''})
        self.assertIsNone(t.call_args.kwargs['api_key'])

    def test_model_and_key_from_config_file(self):
        config = ("filez4eva:\n"
                  "  transcribe:\n"
                  "    model: claude-from-file\n"
                  "  anthropic:\n"
                  "    key: op://vault/anthropic/credential\n")
        done = CompletedProcess([], returncode=0, stdout='sk-from-op\n')
        with patch.dict(os.environ), \
                patch(OP_RUN, return_value=done) as op, \
                patch(TRANSCRIBE, return_value='x') as t:
            os.environ.pop('FILEZ4EVA_ANTHROPIC_KEY', None)
            os.environ.pop('FILEZ4EVA_TRANSCRIBE_MODEL', None)
            self.run_app(self.file, config_text=config, debug=True)
        t.assert_called_once_with(self.document, model='claude-from-file',
                                  api_key='sk-from-op',
                                  prompt=TRANSCRIBE_PROMPT)
        op.assert_called_once()
        self.assertEqual(op.call_args.args[0],
                         ['op', 'read', 'op://vault/anthropic/credential'])

    def test_command_substitution_in_config_is_literal(self):
        config = "filez4eva:\n  anthropic:\n    key: $(echo sk-cmd)\n"
        with patch.dict(os.environ), \
                patch(OP_RUN) as run, \
                patch(TRANSCRIBE, return_value='x') as t:
            os.environ.pop('FILEZ4EVA_ANTHROPIC_KEY', None)
            self.run_app(self.file, config_text=config, debug=True)
        self.assertEqual(t.call_args.kwargs['api_key'], '$(echo sk-cmd)')
        run.assert_not_called()

    def test_op_reference_in_environment_is_not_resolved(self):
        ref = 'op://vault/anthropic/credential'
        with patch.dict(os.environ, {'FILEZ4EVA_ANTHROPIC_KEY': ref}), \
                patch(OP_RUN) as run, \
                patch(TRANSCRIBE, return_value='x') as t:
            self.run_app(self.file, config_text="filez4eva:\n  target: /tmp\n",
                         debug=True)
        self.assertEqual(t.call_args.kwargs['api_key'], ref)
        run.assert_not_called()

    def test_op_failure_is_config_error(self):
        config = ("filez4eva:\n  anthropic:\n"
                  "    key: op://vault/anthropic/credential\n")
        failed = CompletedProcess([], returncode=1, stdout='',
                                  stderr='not signed in')
        with patch.dict(os.environ), \
                patch(OP_RUN, return_value=failed), \
                patch(TRANSCRIBE, return_value='x') as t, \
                self.assertRaises(ConfigHandlerError) as raised:
            os.environ.pop('FILEZ4EVA_ANTHROPIC_KEY', None)
            self.run_app(self.file, config_text=config, debug=True)
        self.assertIn('not signed in', str(raised.exception))
        self.assertIn('anthropic', str(raised.exception))
        t.assert_not_called()
        self.assertFalse(Path(f'{self.document}.md').exists())

    def test_key_from_environment(self):
        with patch.dict(os.environ,
                        {'FILEZ4EVA_ANTHROPIC_KEY': 'sk-env'}), \
                patch(TRANSCRIBE, return_value='x') as t:
            self.run_app(self.file, debug=True, config_text=(
                "filez4eva:\n  anthropic:\n    key: sk-file\n"))
        self.assertEqual(t.call_args.kwargs['api_key'], 'sk-env')

    def test_key_unset_from_app(self):
        with patch.dict(os.environ), \
                patch(TRANSCRIBE, return_value='x') as t:
            os.environ.pop('FILEZ4EVA_ANTHROPIC_KEY', None)
            self.run_app(self.file, config_text="filez4eva:\n  target: /tmp\n",
                         debug=True)
        self.assertIsNone(t.call_args.kwargs['api_key'])
        self.assertEqual(t.call_args.kwargs['model'], DEFAULT_MODEL)

    def test_intake_from_config_file(self):
        other = self.intake.parent / 'other'
        ingest(self.make('other.pdf'), other)
        with patch.dict(os.environ), patch(TRANSCRIBE, return_value='x'):
            os.environ.pop('FILEZ4EVA_INTAKE', None)
            out, _, code = self.run_app(
                STAMP, config_text=f"filez4eva:\n  intake: {other}\n")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), str(other / f'{STAMP}.pdf.md'))


SUPPORTED = ('transcribe supports .pdf, .png, .jpg, .jpeg, .gif, .webp '
             'and UTF-8 text')


class TestTextDocuments(TranscribeTestCase):
    """A text document is its own transcript: no model call, no X.md, and
    results.transcribe with raw: true. Other files the model can't
    transcribe fail."""

    def make_bytes(self, name, data, where=None):
        path = (where or self.source) / name
        path.write_bytes(data)
        return path

    def test_text_files_are_not_transcribed(self):
        cases = [('notes.txt', 'Invoice 42\nTotal: 10\n'),
                 ('readme.md', '---\ntitle: x\n---\n# Readme\n'),
                 ('data.csv', 'a,b\n1,2\n'),
                 ('data.json', '{"a": 1}\n'),
                 ('conf.yaml', 'a: 1\n'),
                 ('page.html', '<p>caf\u00e9</p>\n'),
                 ('server.log', 'started\n'),
                 ('NOTES', 'no extension\n'),
                 ('empty.txt', '')]
        for name, content in cases:
            with self.subTest(name=name):
                ingest(self.make(name, content), self.intake)
                with patch(TRANSCRIBE) as t:
                    out, command, _ = self.run_command(STAMP)
                t.assert_not_called()
                document = self.intake / (
                    STAMP + ''.join(Path(name).suffixes))
                self.assertEqual(out, str(document))
                self.assertEqual(
                    command.status, 'Not transcribed 1 file (text)')
                self.assertFalse(Path(f'{document}.md').exists())
                self.assertEqual(
                    read_sidecar(document)['results']['transcribe'],
                    {'at': AT, 'raw': True, 'length': len(content)})
                for path in self.intake.iterdir():
                    path.unlink()

    def test_text_and_binary_counted_apart(self):
        ingest(self.make('a.pdf'), self.intake)
        ingest(self.make('b.txt', 'text'), self.intake)
        with patch(TRANSCRIBE, return_value='x') as t:
            out, command, _ = self.run_command()
        t.assert_called_once()
        self.assertEqual(out.splitlines(), [
            str(self.intake / f'{STAMP}.pdf.md'),
            str(self.intake / '20261025-140307-043.txt')])
        self.assertEqual(command.status,
                         'Transcribed 1 file | Not transcribed 1 file (text)')

    def test_text_document_is_done_once(self):
        self.make_document(f'{STAMP}.txt', content='hello')
        with patch(TRANSCRIBE) as t:
            self.run_command()
            _, command, _ = self.run_command()
        t.assert_not_called()
        self.assertEqual(command.status,
                         'Nothing to transcribe (1 file already transcribed)')

    def test_stale_transcript_of_text_document_is_left_alone(self):
        document = self.make_document(f'{STAMP}.txt', content='hello')
        stale = self.make(f'{STAMP}.txt.md', 'stale', self.intake)
        with patch(TRANSCRIBE) as t:
            out, _, _ = self.run_command()
        t.assert_not_called()
        self.assertEqual(out, str(document))
        self.assertEqual(stale.read_text(), 'stale')
        self.assertNotIn('transcript',
                         read_sidecar(document)['results']['transcribe'])

    def test_binary_types_go_to_the_model_whatever_the_content(self):
        for name in ['a.PDF', 'b.png', 'c.jpg', 'd.jpeg', 'e.gif', 'f.WEBP']:
            ingest(self.make(name, 'decodes as text'), self.intake)
        with patch(TRANSCRIBE, return_value='x') as t:
            _, command, _ = self.run_command()
        self.assertEqual(t.call_count, 6)
        self.assertEqual(command.status, 'Transcribed 6 files')

    def test_unsupported_binary_files_fail(self):
        cases = [('blob.bin', b'\x00\x01\x02', '.bin'),
                 ('report.docx', b'PK\x03\x04\x14\x00\x00\x00', '.docx'),
                 ('photo.heic', b'\x00\x00\x00\x18ftypheic', '.heic'),
                 ('BLOB', b'abc\x00def', '(none)'),
                 ('latin.txt', 'caf\u00e9'.encode('latin-1'), '.txt')]
        for name, data, suffix in cases:
            with self.subTest(name=name):
                ingest(self.make_bytes(name, data), self.intake)
                with patch(TRANSCRIBE) as t:
                    out, err, code = self.run_app(STAMP)
                t.assert_not_called()
                self.assertEqual(code, 1)
                self.assertIn(
                    f'Unsupported file type {suffix}: {SUPPORTED}', err)
                document = self.intake / (
                    STAMP + ''.join(Path(name).suffixes))
                self.assertEqual(list(read_sidecar(document)['results']),
                                 ['ingest'])
                self.assertFalse(Path(f'{document}.md').exists())
                for path in self.intake.iterdir():
                    path.unlink()

    def test_transcribe_file_refuses_other_types(self):
        source = self.make('notes.txt', 'hello')
        with patch(TRANSCRIBE) as t, \
                self.assertRaisesRegex(Filez4EvaError, SUPPORTED):
            transcribe_file(source, DEFAULT_MODEL)
        t.assert_not_called()
        self.assertFalse(Path(f'{source}.md').exists())

    def test_missing_document_is_a_failure(self):
        document = self.make_document(f'{STAMP}.txt', content='hello')
        command = TranscribeCommand(Filez4EvaApp())
        document.unlink()
        with self.assertRaisesRegex(Filez4EvaError, 'must exist'):
            command.act(document)


class TestCannotTranscribe(WizLibTestCase):
    """#131: whether transcribe can handle a file, told without running
    it (review and stow file such a document by hand)"""

    def test_cannot_transcribe(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            cases = [('scan.pdf', b'%PDF', False),
                     ('notes.txt', b'text', False),
                     ('letter.docx', b'PK\x03\x04\x00\xff\x00', True),
                     ('missing.docx', None, False)]
            for name, content, expected in cases:
                with self.subTest(name=name):
                    path = folder / name
                    if content is not None:
                        path.write_bytes(content)
                    self.assertEqual(cannot_transcribe(path), expected)
            path = folder / 'letter.docx'
            with patch('filez4eva.command.transcribe_command.read_text',
                       side_effect=OSError('locked')):
                self.assertFalse(cannot_transcribe(path))
