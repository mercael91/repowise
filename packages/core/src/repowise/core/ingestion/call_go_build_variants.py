"""Go build variants: one function written once per platform, in separate files.

``newOSMon`` in ``netmon_linux.go``, ``netmon_darwin.go`` and a
``//go:build !linux && !darwin`` fallback are one name to Go, and a build
compiles exactly one of them. A call resolved to any copy therefore stands
for every copy the calling file can be built with: an unconstrained caller
reaches all of them, a caller in ``x_linux.go`` only the copy whose
constraint holds together with ``linux``.

A copy whose constraint cannot be read keeps the single edge. A file that imports
``"C"`` builds only with ``cgo`` set.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import PurePosixPath

from .languages.go_build_constraints import ConstraintError, Expr, compatible, file_expr
from .resolved_call import ResolvedCall
from .symbol_identity import SYMBOL_SEP, file_of_symbol

#: What a call can name: a type in a conversion, a variable that holds a function.
_VARIANT_KINDS = frozenset(
    ("function", "method", "struct", "interface", "type_alias", "variable")
)


# ``import `C``` written as a raw string, which the import list may not carry.
_RAW_CGO_IMPORT = re.compile(rb"(?m)^[ \t]*(?:import[ \t]*)?\(?[ \t]*(?:/\*.*?\*/[ \t]*)?`C`")


class GoBuildVariantsMixin:
    """Fan a Go call out to the build variants its caller can be built with."""

    _go_variant_groups: dict[str, tuple[str, ...]] | None = None
    _go_file_exprs: dict[str, Expr | None]

    def _go_variant_group(self, sym_id: str) -> tuple[str, ...] | None:
        """Every copy of *sym_id* in its package's other files, itself included; None if alone."""
        if self._go_variant_groups is None:
            self._go_variant_groups = self._index_go_variants()
        return self._go_variant_groups.get(sym_id)

    def _index_go_variants(self) -> dict[str, tuple[str, ...]]:
        """Group same-named declarations per (package dir, package clause)."""
        self._go_file_exprs = {}
        index = self._get_go_index()  # type: ignore[attr-defined]
        if index is None:
            return {}
        parsed_files = self._parsed_files  # type: ignore[attr-defined]
        groups: dict[str, tuple[str, ...]] = {}
        for pkg in index.packages.values():
            if len(pkg.files) < 2:
                continue
            by_key: dict[tuple[str, str], list[str]] = defaultdict(list)
            for path in pkg.files:
                parsed = parsed_files.get(path)
                if parsed is None:
                    continue
                clause = pkg.file_heads.get(path, ("", ()))[0]
                if not clause:
                    continue  # an unread clause cannot tell a test package apart
                for sym in parsed.symbols:
                    if sym.kind in _VARIANT_KINDS:
                        by_key[(clause, sym.id.partition(SYMBOL_SEP)[2])].append(sym.id)
            for ids in by_key.values():
                if len({file_of_symbol(i) for i in ids}) < 2:
                    continue
                group = tuple(ids)
                for sym_id in group:
                    groups[sym_id] = group
        return groups

    def _go_constraint(self, path: str) -> Expr | None:
        """*path*'s build constraint, or None when it cannot be read with certainty."""
        if path in self._go_file_exprs:
            return self._go_file_exprs[path]
        expr: Expr | None = None
        index = self._get_go_index()  # type: ignore[attr-defined]
        pkg = index.package_for_file(path) if index is not None else None
        parsed = self._parsed_files.get(path)  # type: ignore[attr-defined]
        if pkg is not None and parsed is not None and path in pkg.file_heads:
            cgo = any(imp.module_path == "C" for imp in parsed.imports) or bool(
                _RAW_CGO_IMPORT.search(self._raw_source(path))  # type: ignore[attr-defined]
            )
            try:
                expr = file_expr(path, pkg.file_heads[path][1])
            except ConstraintError:
                expr = None
            if expr is not None and cgo:
                expr = ("&&", expr, "cgo")
        self._go_file_exprs[path] = expr
        return expr

    def _go_buildable_variants(
        self, caller_file: str, group: tuple[str, ...]
    ) -> tuple[str, ...] | None:
        """The copies in *group* a file in *caller_file* can be built with.

        None when any constraint cannot be read or decided, or when no copy
        fits: the caller then keeps the one copy the tiers chose.
        """
        if not caller_file.endswith(".go") or PurePosixPath(caller_file).name.startswith(
            ("_", ".")
        ):
            return None
        caller_expr = self._go_constraint(caller_file)
        if caller_expr is None:
            return None
        kept: list[str] = []
        caller_dir = PurePosixPath(caller_file).parent
        for sym_id in group:
            path = file_of_symbol(sym_id)
            # Test files build only into their own package's tests, and go
            # build skips a file whose name starts with ``_`` or ``.``.
            if path.endswith("_test.go") and not (
                caller_file.endswith("_test.go") and PurePosixPath(path).parent == caller_dir
            ):
                continue
            if PurePosixPath(path).name.startswith(("_", ".")):
                continue
            expr = self._go_constraint(path)
            if expr is None:
                return None
            fits = compatible(caller_expr, expr)
            if fits is None:
                return None
            if fits:
                kept.append(sym_id)
        return tuple(kept) or None

    def _go_build_variants(self, resolved: ResolvedCall) -> tuple[str, ...] | None:
        """The Go copies *resolved* fans out to, or None when it is not a Go variant call."""
        declared_in, caller_file = map(file_of_symbol, (resolved.callee_id, resolved.caller_id))
        # A build with the caller holds what the caller's own file declares, and no copy.
        if not declared_in.endswith(".go") or declared_in == caller_file:
            return None
        group = self._go_variant_group(resolved.callee_id)
        return self._go_buildable_variants(caller_file, group) if group is not None else None

    def _go_variant_choice(self, caller_file: str, candidates: set[str]) -> str | None:
        """One copy standing for *candidates* when they are all variants of one name.

        A repository-wide lookup sees each copy as a rival; when every
        candidate is a copy of one Go function, the call means that function
        and :meth:`_go_build_variants` fans it out to the copies that fit.
        """
        first = next(iter(candidates))
        if not first.partition(SYMBOL_SEP)[0].endswith(".go"):
            return None
        group = self._go_variant_group(first)
        if group is None or not candidates <= set(group):
            return None
        fitting = self._go_buildable_variants(caller_file, group)
        return fitting[0] if fitting else None
