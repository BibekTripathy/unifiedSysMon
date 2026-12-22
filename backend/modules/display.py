"""Make text that came from other programs safe to print in the terminal.

Any local user chooses their own process names, so a name must never be read as
`rich` markup ("[/x]" crashes the table) or carry terminal escape sequences.
"""
import re

from rich.markup import escape

# C0, DEL and C1: everything a terminal may treat as a command instead of a character.
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def strip_controls(value):
    """Text without control characters, for output that is not read as markup."""
    # A name that is not valid UTF-8 cannot be printed at all, so bad characters become "?".
    text = str(value).encode("utf-8", errors="replace").decode("utf-8")
    return CONTROL_CHARS.sub("", text)


def safe_text(value):
    """Text that `rich` prints literally: valid, no control characters, markup escaped."""
    return escape(strip_controls(value))
