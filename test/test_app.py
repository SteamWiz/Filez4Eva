"""The command set: the five stage commands, unstow and list, no default
command, and no stow-file, scan-dir or process"""

from io import StringIO
from unittest.mock import patch

from wizlib.test_case import WizLibTestCase

from filez4eva import Filez4EvaApp


def start(*args):
    """Run the app as the CLI does; return (stdout, stderr, exit code)"""
    code = 0
    with patch('sys.stdout', out := StringIO()), \
            patch('sys.stderr', err := StringIO()):
        try:
            Filez4EvaApp.start(*args)
        except SystemExit as exit:
            code = exit.code
    return out.getvalue(), err.getvalue(), code


class TestCommands(WizLibTestCase):

    def test_the_commands(self):
        names = {c.name for c in Filez4EvaApp.base.family_members('name')}
        self.assertEqual(names, {'ingest', 'transcribe', 'classify',
                                 'review', 'stow', 'unstow', 'list'})

    def test_no_default_command(self):
        self.assertIsNone(Filez4EvaApp.base.default)

    def test_removed_commands_are_unknown(self):
        # The same error as for any name that was never a command
        _, expected, code = start('no-such-command', 'x')
        self.assertEqual(code, 1)
        self.assertIn('unrecognized arguments: no-such-command x', expected)
        for name in ['stow-file', 'scan-dir', 'process']:
            with self.subTest(name=name):
                out, err, code = start(name, 'x')
                self.assertEqual(out, '')
                self.assertEqual(code, 1)
                self.assertEqual(
                    err, expected.replace('no-such-command', name))

    def test_no_command_is_an_error(self):
        # WizLib's handling of a missing command when there is no default
        out, err, code = start()
        self.assertEqual(out, '')
        self.assertEqual(code, 1)
        self.assertIn('Unknown command None', err)

    def test_help_lists_the_commands(self):
        out, _, code = start('--help')
        self.assertEqual(code, 0)
        self.assertEqual(set(Filez4EvaApp.commands), {
            c.name for c in Filez4EvaApp.base.family_members('name')})
        for name in Filez4EvaApp.commands:
            command = Filez4EvaApp.base.family_member('name', name)
            self.assertIn(f'  {name:<12}{command.summary}\n', out)
        self.assertLess(out.index('  ingest '), out.index('  stow '))
        self.assertLess(out.index('  stow '), out.index('To undo a stow'))
        self.assertLess(out.index('To undo a stow'), out.index('  unstow '))
        self.assertLess(out.index('  unstow '),
                        out.index('To see what is in the intake'))
        self.assertLess(out.index('To see what is in the intake'),
                        out.index('  list '))
        self.assertLess(out.index('  list '), out.index('Main use'))
        self.assertIn('Main use: `filez4eva ingest ~/Scans` files every '
                      'new scan, reviewing each one. Unattended: `filez4eva '
                      'ingest --through classify -c NAME ~/Scans`, then '
                      '`filez4eva review` later.', ' '.join(out.split()))
        self.assertIn('Every stage command runs its stage and every later '
                      'one, through stow; --through STAGE stops each '
                      'document after STAGE.', ' '.join(out.split()))
        self.assertIn('Each stage but ingest takes IDs',
                      ' '.join(out.split()))
        self.assertIn('A run with no terminal stops before review.',
                      ' '.join(out.split()))
        self.assertNotIn('--only', out)
        for name in ['stow-file', 'scan-dir', 'process']:
            self.assertNotIn(name, out)

    def test_command_help(self):
        for name, text in [
                ('ingest', 'into the intake under a time-stamped name'),
                ('transcribe', 'Transcribe documents to Markdown'),
                ('classify', 'With several cabinets and no --cabinet, '
                 'classify prompts for each document'),
                ('review', 'With --through review, nothing is stowed'),
                ('stow', 'Given data (--cabinet, --date, --field'),
                ('unstow', 'Undo a stow. Name each document by its ID'),
                ('list', 'List the documents in the intake (ingested but '
                 'not yet stowed), one line each, oldest first')]:
            with self.subTest(name=name):
                out, _, code = start(name, '--help')
                self.assertEqual(code, 0)
                self.assertTrue(out.startswith(f'usage: filez4eva {name} '))
                # Ignore where argparse wraps the lines
                out = ' '.join(out.split())
                self.assertIn(text, out)
                if name == 'list':
                    self.assertIn('Read-only: nothing is changed and no AI '
                                  'model is called', out)
                    self.assertIn('with ? for its stage', out)
                elif name == 'unstow':
                    self.assertIn('there is no need to unstow it: '
                                  '`filez4eva review ID` (or `filez4eva '
                                  'review --stowed PATH`) takes it out', out)
                    self.assertIn('--stowed PATH [PATH ...]', out)
                    self.assertIn('it is an error: unstow never unstows '
                                  'everything', out)
                elif name != 'ingest':
                    self.assertIn('Default: every document in the intake',
                                  out)
                    self.assertIn('given IDs, just those documents in the '
                                  'intake or stowed, in the order given',
                                  out)
                    self.assertIn('New files go through `filez4eva ingest '
                                  'PATH`', out)
                    self.assertIn('--stowed PATH [PATH ...]', out)
                    self.assertIn('Each one is taken back out of storage as '
                                  '`filez4eva unstow` does', out)
                    self.assertIn('`filez4eva unstow ID` takes a document '
                                  'out of storage instead', out)
                    self.assertNotIn('--ingested', out)
                    self.assertNotIn('--only', out)
                    self.assertIn(f'Everything forward: {name} runs its '
                                  'stage and every later one', out)
                    # #131: never backwards
                    if name != 'transcribe':
                        self.assertIn(f'Never backwards: {name} never runs '
                                      'an earlier stage', out)
                        self.assertIn("one that hasn't reached it yet "
                                      'fails, untouched, naming the stage '
                                      'it needs next and the command to '
                                      'run', out)
                    if name == 'review':
                        self.assertIn('every document still in the intake '
                                      'that was reviewed already (e.g. one '
                                      'that failed to stow), whose review '
                                      'is re-opened', out)
                    self.assertIn('--through STAGE stop each document after '
                                  'this stage', out)
                    self.assertIn('Progress: on stderr, a line before each '
                                  'stage starts on a document', out)
                    self.assertIn('Stdout has only the paths from the '
                                  "run's last stage", out)
                    self.assertIn('Stowed to PATH', out)
                    self.assertIn('No terminal: a run that can\'t prompt',
                                  out)
                else:
                    self.assertIn('An Ingesting FILE line goes to stderr',
                                  out)
                    self.assertIn('Everything forward: the new documents '
                                  'are then transcribed', out)
                    self.assertIn('--through STAGE stop each document after '
                                  'this stage (one of ingest, transcribe, '
                                  'classify, review, stow)', out)
                    self.assertIn('stdin stays the source metadata', out)
                if name in ['ingest', 'unstow', 'list']:
                    self.assertNotIn('Order:', out)
                else:
                    self.assertIn('transcribed first, in one batch', out)
                    self.assertIn('the most advanced documents come first',
                                  out)

    def test_cabinet_flag_on_every_stage_command(self):
        # #117: every stage command, ingest included, runs through classify
        for name in ['ingest', 'transcribe', 'classify', 'review', 'stow']:
            with self.subTest(name=name):
                out, _, code = start(name, '--help')
                self.assertEqual(code, 0)
                out = ' '.join(out.split())
                self.assertIn('--cabinet, -c NAME the cabinet of every '
                              'document in the run that has none saved yet',
                              out)
                self.assertIn('The model never picks the cabinet.', out)
                self.assertIn('--date, -d DATE given data: the date of every '
                              'document in the run', out)
                self.assertIn('--field, -f NAME=VALUE given data: the value '
                              'of a field for every document in the run '
                              '(repeatable)', out)
                # Ingest's stdin is its source metadata
                self.assertEqual(
                    'Given data: --cabinet, --date, --field NAME=VALUE '
                    '(repeatable) and a YAML record on stdin' in out,
                    name != 'ingest')
                self.assertEqual('--manual' in out,
                                 name in ['ingest', 'review', 'stow'])

    def test_forward_help_names_the_later_stages(self):
        for name, later in [
                ('transcribe', 'transcribe, classify, review, stow'),
                ('classify', 'classify, review, stow'),
                ('review', 'review, stow'), ('stow', 'stow')]:
            with self.subTest(name=name):
                out, _, _ = start(name, '--help')
                out = ' '.join(out.split())
                self.assertIn(f'runs its stage and every later one '
                              f'({later})', out)
                self.assertIn('(one of ' + later + '). Default: stow', out)

    def test_unstow_needs_documents(self):
        out, err, code = start('unstow')
        self.assertEqual(out, '')
        self.assertEqual(code, 1)
        self.assertIn('unstow needs the documents to unstow', err)
        self.assertIn('it never unstows everything', err)

    def test_ingested_flag_is_gone(self):
        for name in ['transcribe', 'classify', 'review', 'stow']:
            with self.subTest(name=name):
                out, err, code = start(name, '--ingested', 'x')
                self.assertEqual(code, 1)
                self.assertIn('unrecognized arguments', err)
                self.assertIn('--ingested x', err)

    def test_ingest_needs_a_path(self):
        out, err, code = start('ingest')
        self.assertEqual(out, '')
        self.assertEqual(code, 1)
        self.assertIn('ingest needs a path', err)

    def test_help_on_text_documents(self):
        expected = {
            'transcribe': 'is a text document: it is its own transcript, '
            'so there is no model call and no X.md',
            'classify': "or a text document's own text (it has no "
            'transcript)',
            'stow': 'a text document has none: it is its own transcript'}
        for name, text in expected.items():
            with self.subTest(name=name):
                out, _, _ = start(name, '--help')
                self.assertIn(text, ' '.join(out.split()))
        out, _, _ = start('classify', '--help')
        self.assertIn('Only the first 100,000 characters',
                      ' '.join(out.split()))
