"""What a name stands for in a Go file: a declaration of its package, an import, a type.

The key of a type is ``<folder>#<package clause>|Name``, and the package itself is the type
without a name there. Files of one package may declare one name several times, for builds
that never hold both, so every question says which file asks.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from posixpath import dirname
from typing import Any, NamedTuple, TypeVar

from ...facts import REST, TRef
from ...frontend import Place
from ...index import Fragment, Index, MemberInfo, TypeInfo
from ...types import Type, substitute
from .builds import Builds
from .known import BASIC, UNNAMED, basic, function, package_names, settled
from .repo import Repo

T = TypeVar("T")

#: More links from a defined type to what it is made of than this are not followed.
MAX_DEPTH = 8
#: No type of the repo has more type parameters, where one is looked for by name alone.
_MAX_ARITY = 5


class Found(NamedTuple):
    """What a name or an expression stands for. The kinds::

    value     a value of *type*; *member* is the field or variable that holds it
    func      the function *member*, its type parameters *fixed* so far
    bound     a value that is the function *member* and nothing else
    type      *type* itself
    package   the package at the import path *name*, whose home is *home*
    builtin   the function *name* of the language
    outside   *name* of another module, "" where only that much is known
    method    the method or field *name* of *type*, a type of another module
    unknown
    """

    kind: str
    type: Type = None
    member: MemberInfo | None = None
    name: str = ""
    home: str | None = None
    fixed: Mapping[Any, Type] = {}
    #: The declaration that a type was named by, which may be another name for *type*.
    info: TypeInfo | None = None


UNKNOWN = Found("unknown")


class Imported(NamedTuple):
    path: str
    #: As :attr:`Repo.package` gives it.
    home: str | None


class Imports(NamedTuple):
    by_name: Mapping[str, Imported]
    #: Those whose names need no package in front (``import . "x"``).
    dotted: tuple[Imported, ...] = ()


class Names:
    def __init__(
        self, index: Index, repo: Repo, builds: Builds, value_of: Callable[[MemberInfo], Type]
    ) -> None:
        self.index = index
        self.repo = repo
        self.builds = builds
        #: The type of a variable that writes none.
        self._value_of = value_of

    # -- Builds --------------------------------------------------------------

    def present(self, held: Sequence[T], path_of: Callable[[T], str], at: str) -> list[T]:
        """Those of *held*, declarations of one name, that code of the file *at* can mean in
        the build that is read."""
        seen = [one for one in held if self._sees(at, path_of(one))]
        if len(seen) > 1:
            # Programs of one file each may share a folder.
            own = [one for one in seen if path_of(one) == at]
            if own:
                return own
        return [one for one in seen if self.builds.holds(at, path_of(one))]

    def chosen(self, held: Sequence[T], path_of: Callable[[T], str], at: str) -> T | None:
        """The one of *held* that code of the file *at* means, None where one build holds
        several. The first while no build is chosen (:mod:`.builds`)."""
        present = self.present(held, path_of, at)
        if not present:
            return None
        first, *others = present
        if any(self.builds.clash(path_of(first), path_of(other)) for other in others):
            return None
        return first

    @staticmethod
    def _sees(at: str, path: str) -> bool:
        """Only the tests of a folder see what its test files declare."""
        return not path.endswith("_test.go") or (
            at.endswith("_test.go") and dirname(at) == dirname(path)
        )

    def members(self, held: Sequence[MemberInfo], at: str) -> list[MemberInfo]:
        return self.present(held, lambda m: m.place.path, at)

    def member(self, held: Sequence[MemberInfo], at: str) -> MemberInfo | None:
        return self.chosen(held, lambda m: m.place.path, at)

    def declaration(self, info: TypeInfo, at: str) -> Fragment | None:
        """Where *info* is declared itself, which its methods do not say."""
        held = [f for f in info.fragments if f.decl.kind != "part"]
        return self.chosen(held, lambda f: f.path, at) if held else None

    # -- Packages ------------------------------------------------------------

    def info(self, home: str, name: str, arity: int) -> TypeInfo | None:
        self.index.declared(name, arity)
        return self.index.types.get(f"{home}|{name}" + (f"`{arity}" if arity else ""))

    def declared(self, home: str, name: str, at: str) -> Found | None:
        """What the package *home* declares as *name*, None for nothing."""
        self.index.log.ask(("member", f"{home}|", name))
        package = self.index.types.get(f"{home}|")
        held = self.members(package.members.of(name), at) if package is not None else ()
        if held:
            member = self.member(held, at)
            if member is None:
                return UNKNOWN
            if member.decl.kind == "function":
                return Found("func", member=member)
            return Found("value", self.variable(member), member)
        for arity in range(_MAX_ARITY):
            info = self.info(home, name, arity)
            if info is not None and self._declares(home, name, arity, at):
                # One with parameters gets its arguments later (:meth:`applied`).
                bare: Type = ("c", info.key, ())
                t = bare if arity else self.named(home, name, (), at)
                return Found("type", t, info=info)
        return None

    def variable(self, member: MemberInfo) -> Type:
        """The type of a variable or constant of a package."""

        def compute() -> Type:
            if member.decl.ret is not None:
                return self.index.resolve(member.decl.ret, member.place)
            return settled(self._value_of(member)) if member.decl.value is not None else None

        return self.index.answer(("value", member.id), compute, None)

    def function(self, found: Found) -> Type:
        """The type of the function that was *found*."""
        member = found.member
        assert member is not None
        signature = self.index.signature(member)
        taken = zip(member.decl.params, signature.params, strict=True)
        params = tuple([("a", t) if p.mode == REST else t for p, t in taken])
        return substitute(function(params, signature.ret), found.fixed)

    def imports(self, path: str) -> Imports:
        """What the file *path* imports. One of another module that gets no name stands
        under each that its path allows."""

        def compute() -> Imports:
            log = self.index.log
            log.ask(("imports", path))
            names: dict[str, Imported] = {}
            dotted = []
            guessed: dict[str, Imported] = {}
            for member in self.index.in_file(path):
                full = member.decl.value[1]  # type: ignore[index]
                one = Imported(full, self.repo.package(full, path))
                if member.name == ".":
                    dotted.append(one)
                elif member.name:
                    names[member.name] = one
                elif one.home:
                    names[one.home.rpartition("#")[2]] = one
                else:
                    for name in package_names(full):
                        guessed.setdefault(name, one)
            return Imports({**guessed, **names}, tuple(dotted))

        return self.index.answer(("gofile", path), compute, Imports({}))

    # -- Types ---------------------------------------------------------------

    def type_named(self, ref: tuple[Any, ...], at: Place) -> Type:
        _, name, written, qualifier = ref
        if name in at.params:
            return at.params[name]
        args = tuple([self.index.resolve(arg, at) for arg in written])
        if qualifier is not None:
            imported = self.imports(at.path).by_name.get(qualifier[1])
            if imported is None or imported.home is None:
                return None
            if not imported.home:
                return ("x", f"{imported.path}.{name}", args)
            return self.named(imported.home, name, args, at.path)
        home = self.repo.home(at.path)
        if self._declares(home, name, len(args), at.path):
            return self.named(home, name, args, at.path)
        if name in BASIC:
            return basic(name)
        for path, other in self.imports(at.path).dotted:
            if other == "":
                return ("x", f"{path}.{name}", args)
            if other is None:
                return None
            if self._declares(other, name, len(args), at.path):
                return self.named(other, name, args, at.path)
        return None

    def _declares(self, home: str, name: str, arity: int, at: str) -> bool:
        info = self.info(home, name, arity)
        held = [f for f in info.fragments if f.decl.kind != "part"] if info is not None else []
        return bool(self.present(held, lambda f: f.path, at))

    def named(self, home: str, name: str, args: tuple[Type, ...], at: str) -> Type:
        """The type *name* of the package *home*, or what it is another name for."""
        info = self.info(home, name, len(args))
        fragment = self.declaration(info, at) if info is not None else None
        if info is None or fragment is None:
            return None
        made: Type = ("c", info.key, args)
        if fragment.decl.kind != "same":
            return made
        return substitute(self._target(info, fragment), self.index.bindings(info, made))

    def receiver(self, info: TypeInfo, at: str) -> Type:
        """The type of the receiver of a method that is written on *info*."""
        t = self.index.instance(info)
        if not any(f.decl.kind == "same" for f in info.fragments):
            return t
        return self.named(info.home, info.name, self.index.parameters(info), at)

    def on_alias(self, info: TypeInfo, name: str, at: str) -> list[MemberInfo]:
        """The methods *name* of *info* that are written on another name for it
        (``type A = T; func (A) Run()``)."""
        return [
            member
            for alias in self._aliases(info.home, name)
            if self._is_same(self.receiver(alias, at), info)
            for member in self.members(self.index.own(alias, name), at)
        ]

    @staticmethod
    def _is_same(t: Type, info: TypeInfo) -> bool:
        return t is not None and t[0] == "c" and t[1] == info.key

    def _aliases(self, home: str, name: str) -> list[TypeInfo]:
        """The other names of types of *home* that a method *name* is written on."""

        def compute() -> list[TypeInfo]:
            beside = [info for info in self.index.declaring(name) if info.home == home]
            for info in beside:
                self.index.log.ask(("type", info.name))  # it may turn into one
            return [info for info in beside if any(f.decl.kind == "same" for f in info.fragments)]

        return self.index.answer(("aliases", home, name), compute, [])

    def applied(self, t: Type, args: tuple[Type, ...], at: str) -> Type:
        """The generic type *t* with its arguments."""
        info = self.index.info(t)
        return self.named(info.home, info.name, args, at) if info is not None else None

    def _target(self, info: TypeInfo, fragment: Fragment) -> Type:
        """What the declaration *fragment* says *info* is made of or is the same as."""
        return self.index.answer(
            ("made of", info.key, fragment.path),
            lambda: self.index.resolve(fragment.decl.target, place_in(info, fragment)),
            None,
        )

    def written(self, ref: TRef, at: Place) -> Type:
        """The type of a form that only Go has."""
        assert ref is not None
        match ref[0]:
            case "map" | "chan":
                return ("x", ref[0], self._all(ref[1:], at))
            case "fn":
                return function(self._all(ref[1], at), self.index.resolve(ref[2], at))
            case "struct":
                names = tuple(name for name, _ in ref[1])
                return ("t", self._all([t for _, t in ref[1]], at), names)
            case "iface":
                return UNNAMED
        return None

    def _all(self, refs: Iterable[TRef], at: Place) -> tuple[Type, ...]:
        return tuple([self.index.resolve(ref, at) for ref in refs])

    def underlying(self, t: Type, at: str) -> Type:
        """What *t* is made of. A struct and an interface are made of themselves."""
        t = settled(t)
        for _ in range(MAX_DEPTH):
            if t is None or t[0] != "c":
                return t
            info = self.index.info(t)
            fragment = self.declaration(info, at) if info is not None else None
            if info is None or fragment is None:
                return None
            if fragment.decl.kind != "defined":
                return t
            t = substitute(self._target(info, fragment), self.index.bindings(info, t))
        return None


def place_in(info: TypeInfo, fragment: Fragment) -> Place:
    """Where the types that *fragment* writes are read."""
    params = {p[2]: p for p in info.all_params if p is not None}
    return Place(fragment.path, fragment.line, info.space, info, params)
