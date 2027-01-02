"""What the Go engine asks of the repo."""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

from ....languages.go_build_constraints import Expr


class Repo(NamedTuple):
    #: The home of the types of a file.
    home: Callable[[str], str]
    #: The home of the package an import path means in a file, "" for one of another module
    #: and None for one of the repo that nobody read.
    package: Callable[[str, str], str | None]
    #: When a build holds a file, by its name and its constraint lines; None where nobody can
    #: read them.
    constraint: Callable[[str], Expr | None]
