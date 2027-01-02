"""What Go and its standard library say that no file of the repo writes."""

from __future__ import annotations

from ...types import Type

BASIC = frozenset(
    """
    string bool byte rune error any comparable int int8 int16 int32 int64
    uint uint8 uint16 uint32 uint64 uintptr float32 float64 complex64 complex128
    """.split()  # noqa: SIM905
)
BUILTINS = frozenset(
    """
    append cap clear close complex copy delete imag len make max min new panic print println
    real recover
    """.split()  # noqa: SIM905
)
#: The first part of an import path of the standard library.
STANDARD_ROOTS = frozenset(
    """
    C archive bufio bytes cmp compress container context crypto database debug embed encoding
    errors expvar flag fmt go hash html image index internal io iter log maps math mime net os
    path plugin reflect regexp runtime slices sort strconv strings structs sync syscall testing
    text time unicode unique unsafe weak
    """.split()  # noqa: SIM905
)

INT: Type = ("x", "int", ())
BOOL: Type = ("x", "bool", ())
ANY: Type = ("x", "any", ())
#: A value that code of another module made: a call on it leaves the repo.
ELSEWHERE: Type = ("x", "?", ())
#: An interface without a name, whose methods are no symbols.
UNNAMED: Type = ("x", "interface", ())
#: No value.
NOTHING: Type = ("t", (), ())

#: What the generic functions of the standard library give: the type of their first argument
#: (``same``), one element of it (``item``), a list of them (``list``), a loop over it
#: (``keys``, ``values``, ``both``), or what their type argument says.
GIVES = {
    "errors.AsType": "found",
    "maps.All": "both",
    "maps.Clone": "same",
    "maps.Keys": "keys",
    "maps.Values": "values",
    "slices.All": "both",
    "slices.Backward": "both",
    "slices.Clip": "same",
    "slices.Clone": "same",
    "slices.Collect": "list",
    "slices.Compact": "same",
    "slices.CompactFunc": "same",
    "slices.Concat": "same",
    "slices.Delete": "same",
    "slices.DeleteFunc": "same",
    "slices.Grow": "same",
    "slices.Insert": "same",
    "slices.Max": "item",
    "slices.MaxFunc": "item",
    "slices.Min": "item",
    "slices.MinFunc": "item",
    "slices.Replace": "same",
    "slices.Sorted": "list",
    "slices.SortedFunc": "list",
    "slices.SortedStableFunc": "list",
    "slices.Values": "values",
    "sync.OnceFunc": "same",
    "sync.OnceValue": "same",
    "sync.OnceValues": "same",
    "sync/atomic.Pointer.Load": "held",
    "sync/atomic.Pointer.Swap": "held",
}
#: The fields of its generic types that hold what their type argument says.
HOLDS = frozenset({"database/sql.Null.V"})


def basic(name: str) -> Type:
    return ("x", name, ())


def function(params: tuple[Type, ...], gives: Type) -> Type:
    return ("f", params, gives, False, None)


def settled(t: Type) -> Type:
    """The type a constant without one (``l``) has once a variable holds it."""
    return t[1] if t is not None and t[0] == "l" else t


def may_hold_repo_type(t: Type) -> bool:
    """Whether a *t* may have a type of the repo inside, as one that is not known may."""
    if t is None or t[0] in ("c", "v"):
        return True
    match t[0]:
        case "a":
            inside = (t[1],)
        case "t":
            inside = t[1]
        case "x":
            inside = t[2]
        case "f":
            inside = (t[2], *(t[1] or ()))
        case _:
            return True
    return any(map(may_hold_repo_type, inside))


def package_names(path: str) -> list[str]:
    """What the package of another module at *path* may be called: nobody read its clause."""
    *above, last = path.split("/")
    names = [last]
    if above and last[:1] == "v" and last[1:].isdigit():
        names.append(above[-1])
    found = []
    for name in names:
        name = name.partition(".v")[0]  # gopkg.in/yaml.v3
        found += [
            name,
            name.removeprefix("go-"),
            name.removesuffix("-go"),
            name.rpartition("-")[2],
            name.rpartition(".")[2],
        ]
    return found
