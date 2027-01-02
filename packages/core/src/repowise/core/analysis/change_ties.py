"""How each file is tied to one symbol or file, from stored graph rows alone.

:func:`scope_of` finds what the target stands for in its file, :func:`ties_of` follows the
rows from there. What a tie means for a change is :mod:`.change_plan`'s to say.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Literal

from repowise.core.ids import SYMBOL_SEP
from repowise.core.ingestion.barrels import BARREL_FILENAMES
from repowise.core.ingestion.resolution_basis import is_guess
from repowise.core.ingestion.symbol_identity import base_symbol_id, file_of_symbol, is_constructor

#: The closest way a file is tied to the target.
Tie = Literal[
    "passes_it_on",
    "imports_it_directly",
    "names_it",
    "passes_everything_on",
    "through_a_re_export",
    "everything_through_a_re_export",
    "member_only",
    "same_contract",
    "calls_same_contract",
    "guessed_call",
    "imports_everything",
    "import_names_unknown",
    "doc_link",
]
#: Closest first. ``names_it`` beside ``through_a_re_export`` is settled in ``_closest``.
_ORDER: tuple[Tie, ...] = (
    "passes_it_on",
    "imports_it_directly",
    "names_it",
    "passes_everything_on",
    "through_a_re_export",
    "member_only",
    "same_contract",
    "calls_same_contract",
    "guessed_call",
    "imports_everything",
    "everything_through_a_re_export",
    "import_names_unknown",
    "doc_link",
)

#: Edges that hold no use of their target.
IGNORED_EDGES = frozenset({"defines", "has_method", "co_changes"})
#: From a method to one that can answer for it: an implementation or an override.
DISPATCH_EDGE = "dispatches_to"
_CONTRACT_EDGES = frozenset({DISPATCH_EDGE, "method_implements"})
#: Kinds only ever declared inside a type, which may stand in another file.
_MEMBER_KINDS = frozenset({"method", "property"})
#: Methods followed through one contract.
MAX_FAMILY = 200
#: Re-export files followed one behind the other, so a long chain costs few reads.
MAX_RE_EXPORTS = 10


@dataclass(frozen=True)
class StoredSymbol:
    """A symbol of the target's file."""

    id: str
    name: str
    kind: str = ""
    line: int | None = None
    #: Whether its package hands it to code outside.
    exported: bool = False


@dataclass(frozen=True)
class StoredLink:
    """One edge of the stored graph. ``origin`` is how a call was resolved."""

    source: str
    target: str
    edge_type: str
    imported_names: tuple[str, ...] = ()
    call_lines: tuple[int, ...] = ()
    origin: str | None = None


@dataclass(frozen=True)
class StoredLinks:
    """What the index holds round one target. Rows that do not touch it change nothing,
    so a caller may pass more; :func:`ids_to_read` says which rows are needed."""

    symbols: tuple[StoredSymbol, ...] = ()
    links: tuple[StoredLink, ...] = ()
    #: Whether the index knows the target's file at all.
    file_indexed: bool = True
    #: Symbols of other files that have the target's name.
    same_name: int = 0
    #: The linked files that are tests.
    tests: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Scope:
    """What a target stands for: its file, and the symbols that change with it."""

    home: str
    #: The symbol part of the target, "" for a file.
    symbol: str
    ids: frozenset[str]
    names: frozenset[str]
    #: Symbols declared inside ``ids``.
    members: frozenset[str] = frozenset()
    constructors: frozenset[str] = frozenset()
    is_member: bool = False
    #: Whether the whole file is meant, so each import of it counts, whatever it names.
    whole_file: bool = False


@dataclass(frozen=True)
class Ties:
    """Files by their closest tie, with the lines of their calls."""

    by_file: dict[str, Tie] = field(default_factory=dict)
    lines: dict[str, tuple[int, ...]] = field(default_factory=dict)
    #: Files that import the target's file for something else.
    other: frozenset[str] = frozenset()
    #: Other methods under one contract with the target.
    family: frozenset[str] = frozenset()
    #: Whether :data:`MAX_FAMILY` or :data:`MAX_RE_EXPORTS` ended the walk early, so that
    #: files behind it are not listed.
    family_cut: bool = False
    re_exports_cut: bool = False


def _plain(symbol_id: str) -> str:
    """An id without overload and generic marks: the name every member of a set shares."""
    return SYMBOL_SEP.join(
        part.partition("`")[0] for part in base_symbol_id(symbol_id).split(SYMBOL_SEP)
    )


def _owners(symbols: Sequence[StoredSymbol]) -> dict[str, str]:
    """The plain id of the symbol each one stands in, "" at the top level. A namespace is
    no symbol, so what stands in one is at the top level."""
    known = {_plain(s.id) for s in symbols}
    out = {}
    for s in symbols:
        above = _plain(s.id).rpartition(SYMBOL_SEP)[0]
        in_type = above in known or (SYMBOL_SEP in above and s.kind in _MEMBER_KINDS)
        out[s.id] = above if in_type else ""
    return out


def _inside(
    chosen: Sequence[StoredSymbol], symbols: Sequence[StoredSymbol]
) -> list[StoredSymbol]:
    """The symbols declared inside one of *chosen*, at any depth."""
    above = tuple(f"{_plain(s.id)}{SYMBOL_SEP}" for s in chosen)
    return [s for s in symbols if _plain(s.id).startswith(above)]


def scope_of(
    target: str, symbols: Sequence[StoredSymbol], *, parts: Collection[str] = ()
) -> Scope | None:
    """What *target* stands for among *symbols*, or None when they do not hold it.

    All overloads of a name belong together. *parts* narrows a file to some of its
    top-level names, or a class to some of its members. Parts nobody knows are left out;
    with no other left the target counts as a whole.
    """
    home, _, symbol = target.partition(SYMBOL_SEP)
    owners = _owners(symbols)
    wanted = _plain(target) if symbol else ""
    inside = [s for s in symbols if owners[s.id] == wanted]
    leaving = [s for s in inside if s.name in parts]
    whole = [s for s in symbols if _plain(s.id) == wanted] if symbol else inside
    if symbol and not whole:
        return None
    chosen = leaving or whole
    members = _inside(chosen, symbols)
    names = frozenset(s.name for s in chosen if s.name)
    return Scope(
        home=home,
        symbol=symbol,
        ids=frozenset(s.id for s in chosen),
        names=names,
        members=frozenset(s.id for s in members),
        constructors=frozenset(s.id for s in members if is_constructor(s.id)),
        is_member=any(owners[s.id] for s in chosen),
        whole_file=not symbol and not leaving,
    )


def _is_barrel(path: str) -> bool:
    return PurePosixPath(path).name in BARREL_FILENAMES


def _family(scope: Scope, links: Iterable[StoredLink]) -> tuple[frozenset[str], bool]:
    """The methods linked to a method by one contract, up and down, nearest first, and
    whether there are more than :data:`MAX_FAMILY`."""
    if not scope.is_member:
        return frozenset(), False
    linked: dict[str, set[str]] = defaultdict(set)
    for link in links:
        if link.edge_type == DISPATCH_EDGE:
            linked[link.source].add(link.target)
            linked[link.target].add(link.source)
    family: set[str] = set()
    todo = sorted(scope.ids)
    while todo:
        found = sorted(linked[todo.pop(0)] - family - scope.ids)
        room = MAX_FAMILY - len(family)
        family.update(found[:room])
        todo += found[:room]
        if len(found) > room:
            return frozenset(family), True
    return frozenset(family), False


def _re_exports(
    scope: Scope, into: dict[str, list[StoredLink]]
) -> tuple[dict[str, frozenset[str]], bool]:
    """Re-export files that pass the target on, with the names they offer it under, and
    whether the chain goes on past :data:`MAX_RE_EXPORTS`."""
    offers: dict[str, frozenset[str]] = {}
    level = {} if scope.is_member else {scope.home: scope.names}
    for _ in range(MAX_RE_EXPORTS):
        level = _next_re_exports(scope, into, level, offers)
        for barrel, names in level.items():
            offers[barrel] = offers.get(barrel, frozenset()) | names
    return offers, bool(_next_re_exports(scope, into, level, offers))


def _next_re_exports(
    scope: Scope,
    into: dict[str, list[StoredLink]],
    level: dict[str, frozenset[str]],
    offers: dict[str, frozenset[str]],
) -> dict[str, frozenset[str]]:
    """The re-export files that import from one of *level*, with the names new to them."""
    out: dict[str, frozenset[str]] = {}
    for file, names in level.items():
        for link in into[file]:
            barrel = file_of_symbol(link.source)
            if link.edge_type == "documents" or barrel == scope.home or not _is_barrel(barrel):
                continue
            said = frozenset(link.imported_names)
            # Every name taken from a file that changes as a whole, its module name too.
            all_count = scope.whole_file and file == scope.home
            taken = said - {"*"} if all_count else said & names
            if "*" in said or (not said and link.edge_type == "imports"):
                # Which names is unknown: a file that takes one of ours from it tells.
                taken |= names
            if new := taken - offers.get(barrel, frozenset()):
                out[barrel] = out.get(barrel, frozenset()) | new
    return out


def ids_to_read(
    target: str, stored: StoredLinks, *, parts: Collection[str] = ()
) -> frozenset[str]:
    """The nodes whose incoming rows, and whose :data:`DISPATCH_EDGE` rows both ways, the
    answer needs as far as *stored* shows. Read them and ask again until nothing is new.
    """
    scope = scope_of(target, stored.symbols, parts=parts)
    if scope is None:
        return frozenset()
    family, _ = _family(scope, stored.links)
    barrels = _re_exports(scope, _by_target(stored.links))[0]
    return frozenset({scope.home, *scope.ids, *scope.members, *family, *barrels})


def _by_target(links: Iterable[StoredLink]) -> dict[str, list[StoredLink]]:
    into: dict[str, list[StoredLink]] = defaultdict(list)
    for link in links:
        if link.edge_type not in IGNORED_EDGES:
            into[link.target].append(link)
    return into


def ties_of(scope: Scope, stored: StoredLinks) -> Ties:
    """Every file tied to *scope*, by its closest tie."""
    into = _by_target(stored.links)
    family, family_cut = _family(scope, stored.links)
    offers, re_exports_cut = _re_exports(scope, into)
    found: dict[str, set[Tie]] = defaultdict(set)
    lines: dict[str, set[int]] = defaultdict(set)
    tied_by: tuple[tuple[Iterable[str], Tie], ...] = (
        (scope.ids | scope.constructors, "names_it"),
        (scope.members - scope.constructors, "member_only"),
        (family, "calls_same_contract"),
    )
    for ids, tie in tied_by:
        for link in _uses(ids, into):
            file = file_of_symbol(link.source)
            found[file].add(_use_tie(link, tie))
            lines[file].update(link.call_lines)
    for method in family:
        found[file_of_symbol(method)].add("same_contract")
    for file, tie in () if scope.is_member else _import_ties(scope, into, offers):
        found[file].add(tie)
    found.pop(scope.home, None)
    by_file = {file: _closest(ties) for file, ties in found.items()}
    importers = {file_of_symbol(k.source) for k in into[scope.home] if k.edge_type == "imports"}
    return Ties(
        by_file=by_file,
        lines={file: tuple(sorted(at)) for file, at in lines.items() if at},
        other=frozenset(importers - by_file.keys() - {scope.home}),
        family=family,
        family_cut=family_cut,
        re_exports_cut=re_exports_cut,
    )


def names_used(stored: StoredLinks, home: str) -> dict[str, frozenset[str]]:
    """The top-level names of the file *home* that other files use, each with those files.
    *stored* holds the rows read for the whole file. Only what :func:`ties_of` takes for
    proof counts: no guess, no document and no import that leaves the name open."""
    scope = scope_of(home, stored.symbols)
    if scope is None:
        return {}
    into = _by_target(stored.links)
    owners = _owners(stored.symbols)
    top = {_plain(s.id): s.name for s in stored.symbols if not owners[s.id] and s.name}
    used: dict[str, set[str]] = defaultdict(set)
    for s in stored.symbols:
        name = top.get(owners[s.id] if s.id in scope.constructors else _plain(s.id))
        for link in _uses([s.id], into) if name else ():
            if _use_tie(link, "names_it") == "names_it":
                used[name].add(file_of_symbol(link.source))
    offers, _ = _re_exports(scope, into)
    for file, names in {**offers, home: scope.names}.items():
        for link in into[file]:
            for name in scope.names & names & frozenset(link.imported_names):
                used[name].add(file_of_symbol(link.source))
    return {name: frozenset(files) for name, by in used.items() if (files := by - {home})}


def exported_names(stored: StoredLinks) -> tuple[str, ...]:
    """The top-level names of the target's file that its package hands to code outside."""
    owners = _owners(stored.symbols)
    return tuple(dict.fromkeys(s.name for s in stored.symbols if s.exported and not owners[s.id]))


def _uses(ids: Iterable[str], into: dict[str, list[StoredLink]]) -> Iterator[StoredLink]:
    """Calls, types, references and the like of *ids*; what answers for a method is no use."""
    for each in ids:
        for link in into[each]:
            if link.edge_type not in _CONTRACT_EDGES:
                yield link


def _use_tie(link: StoredLink, tie: Tie) -> Tie:
    """*tie*, unless the row is no proof that the file uses the target."""
    if link.edge_type == "documents":
        return "doc_link"
    return "guessed_call" if is_guess(link.origin, link.source) else tie


def _import_ties(
    scope: Scope, into: dict[str, list[StoredLink]], offers: dict[str, frozenset[str]]
) -> Iterator[tuple[str, Tie]]:
    """Files tied by an import of the target's file, or of a file that passes it on."""
    for link in into[scope.home]:
        if tie := _import_tie(link, scope, link.source in offers):
            yield file_of_symbol(link.source), tie
    for barrel, names in offers.items():
        for link in into[barrel]:
            if names.intersection(link.imported_names):
                yield file_of_symbol(link.source), "through_a_re_export"
            elif "*" in link.imported_names:
                yield file_of_symbol(link.source), "everything_through_a_re_export"
            elif link.edge_type == "imports" and not link.imported_names:
                yield file_of_symbol(link.source), "import_names_unknown"


def _import_tie(link: StoredLink, scope: Scope, is_barrel: bool) -> Tie | None:
    """How a file-level row into the target's file ties its source to the target."""
    if link.edge_type == "documents":
        return "doc_link"
    if scope.whole_file or scope.names.intersection(link.imported_names):
        if link.edge_type != "imports":
            return "names_it"
        return "passes_it_on" if is_barrel else "imports_it_directly"
    if "*" in link.imported_names:
        return "passes_everything_on" if is_barrel else "imports_everything"
    return "import_names_unknown" if link.edge_type == "imports" and not link.imported_names else None


def _closest(ties: Collection[Tie]) -> Tie:
    """The tie that decides. A use whose name came through a re-export is tied by that
    import, unless the file also passes the name on itself."""
    if "through_a_re_export" in ties and "passes_everything_on" not in ties:
        ties = [tie for tie in ties if tie != "names_it"]
    return min(ties, key=_ORDER.index)
