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
    # unstow, which undoes a stow, then list, which shows the intake
    commands = stages + ('unstow', 'list')

    @classmethod
    def initialize(cls):
        super().initialize()

        def line(name):
            command = cls.base.family_member('name', name)
            return f"  {name:<12}{command.summary}"
        stages = [line(name) for name in cls.stages]
        undo = line('unstow')
        show = line('list')
        cls.parser.formatter_class = RawDescriptionHelpFormatter
        cls.parser.description = '\n'.join([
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
