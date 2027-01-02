"""How the Go files of a repo make up packages, for the type engine."""

from __future__ import annotations

import posixpath
from collections.abc import Mapping
from functools import cache, cached_property
from typing import Any

from ..languages.go_build_constraints import (
    ConstraintError,
    Expr,
    file_expr,
    satisfiable,
)
from ..models import ParsedFile
from ..type_engine.engine import TypeEngine
from ..type_engine.languages.go.frontend import go_engine
from ..type_engine.languages.go.known import STANDARD_ROOTS
from ..type_engine.languages.go.repo import Repo


class GoPackages:
    """What the package index and the import resolver found, asked by file and import path."""

    def __init__(self, files: Mapping[str, ParsedFile], index: Any) -> None:
        #: The Go files.
        self._files = files
        #: The :class:`~..resolvers.go_workspace.GoPackageIndex`, None without a repo.
        self._index = index
        #: The package clause and the build constraints of each file.
        self._heads: dict[str, tuple[str, tuple[str, ...]]] = {}
        for package in index.packages.values() if index is not None else ():
            self._heads.update(package.file_heads)
        self._package = cache(self._find_package)
        self.constraint = cache(self._read_expr)
        self._is_alone = cache(self._left_out)

    def home(self, path: str) -> str:
        """``<folder>#<package clause>``: a folder may hold a package and its outside tests."""
        if self._is_alone(path):
            return f"{path}#"
        clause, _ = self._heads.get(path, ("", ()))
        return f"{posixpath.dirname(path)}#{clause}"

    def package(self, path: str, at: str) -> str | None:
        """See :class:`~..type_engine.languages.go.repo.Repo`."""
        modules = self._index.modules if self._index is not None else ()
        name = max((n for _, n in modules if f"{path}/".startswith(f"{n}/")), key=len, default="")
        folders = {folder for folder, other in modules if other == name}
        if len(folders) < 2:
            return self._package(path)
        # Inside one of several modules of a name it means that one. From elsewhere nobody
        # can tell.
        own = [folder for folder in folders if not folder or at.startswith(f"{folder}/")]
        if not own:
            return None
        return self._home_in(posixpath.join(max(own, key=len), path[len(name) + 1 :]).rstrip("/"))

    def _find_package(self, path: str) -> str | None:
        folder = self._index.import_path_to_dir.get(path) if self._index is not None else None
        if folder is None:
            folder = self._linked.get(path)
        if folder is None:
            return None if self._is_of_repo(path) else ""
        return self._home_in(folder)

    def _home_in(self, folder: str) -> str | None:
        """The home of the package in *folder*."""
        # ``package main`` beside it is a tool that no build of the package holds.
        homes = (self.home(f) for f in self._folders.get(folder, ()) if not f.endswith("_test.go"))
        return next((home for home in homes if not home.endswith("#main")), None)

    def _is_of_repo(self, path: str) -> bool:
        modules = self._index.modules if self._index is not None else ()
        return any(path == name or path.startswith(f"{name}/") for _, name in modules)

    @cached_property
    def _folders(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for path in sorted(self._files):
            if not self._is_alone(path):
                found.setdefault(posixpath.dirname(path), []).append(path)
        return found

    @cached_property
    def _linked(self) -> dict[str, str]:
        """The folders of import paths in a repo without a ``go.mod``, which alone says what
        such a path means: there the import resolver's own answer is taken, where the folder
        or its package has the name."""
        found: dict[str, str] = {}
        if self._index is not None and self._index.modules:
            return found
        for path in sorted(self._files):
            for held in self._files[path].imports:
                target, written = held.resolved_file, held.module_path
                if target not in self._files or written.partition("/")[0] in STANDARD_ROOTS:
                    continue
                folder, _, clause = self.home(target).rpartition("#")
                if written.rpartition("/")[2] in (posixpath.basename(folder), clause):
                    found.setdefault(written, folder)
        return found

    def _read_expr(self, path: str) -> Expr | None:
        try:
            return file_expr(path, self._heads.get(path, ("", ()))[1])
        except ConstraintError:
            return None

    def _left_out(self, path: str) -> bool:
        """Whether no build of its folder's package holds the file (``//go:build ignore``)."""
        if posixpath.basename(path).startswith(("_", ".")):
            return True
        expr = self.constraint(path)
        return expr is not None and satisfiable(expr) is False


class GoTypes:
    def _go_engine(self) -> TypeEngine:
        """The engine that answers every Go call (``_LanguageCallStrategies.engine``)."""
        files: dict[str, ParsedFile] = {
            path: parsed
            for path, parsed in self._parsed_files.items()  # type: ignore[attr-defined]
            if parsed.file_info.language == "go"
        }
        packages = GoPackages(files, self._get_go_index())  # type: ignore[attr-defined]
        facts = {path: parsed.flow for path, parsed in files.items() if parsed.flow is not None}
        return go_engine(facts, Repo(packages.home, packages.package, packages.constraint))
