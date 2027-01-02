"""The other ways a name is written, as one search: ``client-ID`` and ``CLIENT_ID`` for
``client_id``.

A list of uses of the exact name leaves those out. Only text is made here; the caller
runs the search or hands it on.
"""

from __future__ import annotations

import re

#: Names shorter than this, all words together, match too much in any case.
MIN_LETTERS = 6
#: What a command handed to somebody else does not print: the usual files with credentials.
#: Few and exact, as a file left out here is one the reader does not hear of.
LEFT_OUT = ("**/.env*", "**/*.env", "**/*.pem", "**/*.key")
# Means itself inside double quotes in bash, PowerShell and cmd.exe alike.
_QUOTABLE = re.compile(r"[\w ./,:;#@+=~*?<>|&()\[\]{}'^-]+")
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
    """The command that prints every tracked line matching *pattern*, in any case, outside
    the files :data:`LEFT_OUT`. Double quotes, which bash, PowerShell and cmd.exe all read."""
    return f'git grep -niE "{pattern}"{without_left_out()}'


def without_left_out() -> str:
    """The end of a git command that keeps the files :data:`LEFT_OUT` out of it."""
    return " --" + "".join(f' ":(exclude,icase,glob){spec}"' for spec in LEFT_OUT)


def shell_word(text: str) -> str | None:
    """*text* as one argument for bash, PowerShell and cmd.exe; ``None`` when one of them
    would read something else in it."""
    if re.fullmatch(r"[\w./-]+", text):
        return text
    return f'"{text}"' if _QUOTABLE.fullmatch(text) else None
