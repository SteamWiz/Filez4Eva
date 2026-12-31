from argparse import RawDescriptionHelpFormatter

from wizlib.app import WizApp
from wizlib.config_handler import ConfigHandler
from wizlib.parser import WizParser
from wizlib.stream_handler import StreamHandler
from wizlib.ui_handler import UIHandler

from filez4eva.command import Filez4EvaCommand


# The metavars of `filez4eva COMMAND --help`, by input attribute (WizLib
# would show an option's name in capitals, and a positional's name)
METAVARS = {
    'documents': 'ID',
    'stowed': 'PATH',
    'through': 'STAGE',
    'cabinet': 'NAME',
    'field': 'NAME=VALUE',
    'meta': 'KEY=VALUE',
}

# List inputs whose option takes one or more values each time, extending
# the list (`--stowed PATH ...`, so a shell glob works). WizLib renders a
# list option as one value per option (`--stowed A --stowed B`), which
# still works.
SEVERAL = ('stowed',)


class CommandParser(WizParser):
    """The parser of one command, as WizLib renders it from the command's
    declared inputs, with the help as Filez4Eva shows it: the description
    (the command's docstring) keeps its paragraphs and line breaks, the
    arguments have the metavars in METAVARS, and the inputs in SEVERAL take
    one or more values after their option"""

    def __init__(self, **vals):
        vals.setdefault('formatter_class', RawDescriptionHelpFormatter)
        super().__init__(**vals)

    def add_argument(self, *names, **options):
        dest = options.get('dest') or names[0]
        if dest in METAVARS:
            options['metavar'] = METAVARS[dest]
        if dest in SEVERAL and options.get('action') == 'append':
            options['action'] = 'extend'
            options['nargs'] = '+'
        return super().add_argument(*names, **options)


class AppParser(WizParser):
    """The app's parser, whose commands' parsers are CommandParsers. The
    commands are listed in its description (see Filez4EvaApp.parser_for),
    so not again under the positional arguments."""

    def add_subparsers(self, **kwargs):
        kwargs.setdefault('parser_class', CommandParser)
        action = super().add_subparsers(**kwargs)
        add_parser = action.add_parser

        def add_command(name, **kwargs):
            kwargs.pop('help', None)
            return add_parser(name, **kwargs)
        action.add_parser = add_command
        return action


class AppType(type):
    """The type of Filez4EvaApp. WizLib's command line sets the app's
    `parser` to a new WizParser and then adds the commands' parsers and the
    app's options to it, with no hook to change how the help looks; this
    puts the parser from Filez4EvaApp.parser_for in its place first."""

    def __setattr__(cls, name, value):
        if name == 'parser' and type(value) is WizParser:
            value = cls.parser_for(value.prog)
        super().__setattr__(name, value)


class Filez4EvaApp(WizApp, metaclass=AppType):
    """Shift scans, photos, and other files into structured folders for
    permanent safekeeping"""

    base = Filez4EvaCommand
    name = 'filez4eva'
    handlers = [StreamHandler, ConfigHandler, UIHandler]

    # The stage commands, in stage order, for `filez4eva --help`
    stages = ('ingest', 'transcribe', 'classify', 'review', 'stow')

    # Every command, as listed in `filez4eva --help`: the stages, then
    # unstow, which undoes a stow, then list, which shows the intake
    commands = stages + ('unstow', 'list')

    @classmethod
    def parser_for(cls, prog: str) -> AppParser:
        """The app's parser, before WizLib adds the commands and options,
        with the description of `filez4eva --help`, listing the commands"""
        def line(name):
            command = cls.base.family_member('name', name)
            return f"  {name:<12}{command.summary}"
        stages = [line(name) for name in cls.stages]
        undo = line('unstow')
        show = line('list')
        description = '\n'.join([
            'Shift scans, photos and other files into structured folders,',
            'in stages:', '', *stages, '',
            'Every stage command runs its stage and every later one,',
            'through stow; --through STAGE stops each document after',
            'STAGE. Ingest takes new files. After that, a document is',
            'known by its ID, the stamp at the start of its name in the',
            'intake (e.g. 20261025-140307-042). Each stage but ingest',
            'takes IDs (carrying those documents on from that stage, doing',
            'it again if it is done) or nothing (every document in the',
            'intake that has not had that stage yet). A run with no',
            'terminal stops before review.', '',
            'To file a stowed document again with other values, name it',
            'to a stage command: `filez4eva review ID`, or `filez4eva',
            'review --stowed PATH` (where it was stowed), re-opens its',
            'review and stows it again. To undo a stow:', '', undo, '',
            'To see what is in the intake:', '', show, '',
            'Main use: `filez4eva ingest ~/Scans` files every new scan,',
            'reviewing each one. Unattended: `filez4eva ingest --through',
            'classify -c NAME ~/Scans`, then `filez4eva review` later.', '',
            '`filez4eva COMMAND --help` describes a command.'])
        return AppParser(prog=prog, description=description,
                         formatter_class=RawDescriptionHelpFormatter)
