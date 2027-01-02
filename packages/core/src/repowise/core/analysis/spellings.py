"""The other ways a name is written, as one search: ``client-ID`` and ``CLIENT_ID`` for
``client_id``.

A list of uses of the exact name leaves those out. Only text is made here; the caller
runs the search or hands it on.
"""

from __future__ import annotations

import re
import shlex

#: Names shorter than this, all words together, match too much in any case.
MIN_LETTERS = 6
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+")


def name_words(name: str) -> list[str]:
    """The lowercase words of *name*: ``XMLHttp_client-id2`` gives xml, http, client, id, 2."""
    return [word.lower() for word in _WORD.findall(name)]


def spelling_pattern(name: str) -> str | None:
    """An extended regex for every spelling of *name*, to be matched in any case.

    ``None`` where there is none worth searching for: one word, under ``MIN_LETTERS``
    letters, or letters outside ASCII, which the word split does not read.
    """
    words = name_words(name)
    if not name.isascii() or len(words) < 2 or sum(map(len, words)) < MIN_LETTERS:
        return None
    return "[-_ ]?".join(words)


def search_command(pattern: str) -> str:
    """The command that prints every tracked line matching *pattern*, in any case."""
    return f"git grep -niE {shlex.quote(pattern)}"
