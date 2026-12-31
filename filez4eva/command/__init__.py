from inspect import cleandoc

import yaml
from wizlib.command import WizCommand


def stdin_mapping(app) -> dict:
    """Return the YAML mapping piped on stdin, or an empty dict if stdin
    is absent, empty, malformed, or not a mapping. BaseLoader keeps every
    scalar as a string, so values like 0123 or yes are not converted."""
    stream = getattr(app, 'stream', None)
    text = getattr(stream, 'text', None) if stream else None
    if not isinstance(text, str) or not text.strip():
        return {}
    try:
        record = yaml.load(text, Loader=yaml.BaseLoader)
    except yaml.YAMLError:
        return {}
    return record if isinstance(record, dict) else {}


class Filez4EvaCommand(WizCommand):

    # A command's docstring is its description: the text of `filez4eva
    # COMMAND --help` before the arguments (WizLib renders it, and gives it
    # to other programs as the command's description). A command can add
    # generated paragraphs after it (see more_help).

    # One line for the list of commands in `filez4eva --help`
    summary: str = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        doc = vars(cls).get('__doc__')
        more = cls.more_help() if doc else ''
        if more:
            cls.__doc__ = cleandoc(doc) + '\n\n' + more

    @classmethod
    def more_help(cls) -> str:
        """Generated paragraphs of `filez4eva COMMAND --help`, after the
        command's docstring (override); empty for none"""
        return ''

    def stdin_mapping(self) -> dict:
        """Return the YAML mapping piped on stdin; see stdin_mapping"""
        return stdin_mapping(self.app)
