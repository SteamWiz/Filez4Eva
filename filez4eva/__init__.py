from argparse import RawDescriptionHelpFormatter

from wizlib.app import WizApp
from wizlib.stream_handler import StreamHandler
from wizlib.config_handler import ConfigHandler
from wizlib.ui_handler import UIHandler

from filez4eva.command import Filez4EvaCommand


class Filez4EvaApp(WizApp):

    base = Filez4EvaCommand
    name = 'filez4eva'
    handlers = [StreamHandler, ConfigHandler, UIHandler]

    # The stage commands, in stage order, for `filez4eva --help`
    stages = ('ingest', 'transcribe', 'classify', 'review', 'stow')

    # Every command, as listed in `filez4eva --help`: the stages, then
    # unstow, which undoes a stow
    commands = stages + ('unstow',)

    @classmethod
    def initialize(cls):
        super().initialize()

        def line(name):
            command = cls.base.family_member('name', name)
            return f"  {name:<12}{command.summary}"
        stages = [line(name) for name in cls.stages]
        others = [line(name) for name in cls.commands
                  if name not in cls.stages]
        cls.parser.formatter_class = RawDescriptionHelpFormatter
        cls.parser.description = '\n'.join([
            'Shift scans, photos and other files into structured folders,',
            'in stages:', '', *stages, '',
            'Ingest takes new files. After that, a document is known by its',
            'ID, the stamp at the start of its name in the intake (e.g.',
            '20261025-140307-042). Each stage but ingest takes IDs or',
            'nothing (every document in the intake), and runs the earlier',
            'stages a document lacks first, unless --only is given.', '',
            'To undo a stow, e.g. to file a document again with other',
            'values:', '', *others, '',
            'Main use: `filez4eva ingest ~/Scans`, then',
            '`filez4eva classify -c NAME`, then `filez4eva stow`. With',
            'several cabinets and no -c, classify prompts for each',
            'document\'s cabinet.', '',
            '`filez4eva COMMAND --help` describes a command.'])
