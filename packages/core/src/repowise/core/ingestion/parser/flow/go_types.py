"""Go types and type declarations, as written.

A pointer reads as what it points to, for a call through either finds the same method.
Type parameters are named by place (``$0``, a function's own ``$f0``), since each
receiver of a generic type names them anew. A type of a body is ``Func/Name#n``.

Forms besides the shared ones: ``("map", key, value)``, ``("chan", elem)``,
``("struct", ((name, type), ...))`` and ``("iface",)``, an interface without a name.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ...type_engine.facts import REST, UNREAD, Bound, Member, Param, TRef, TypeDecl
from ...type_engine.limits import MAX_NESTING
from .symbols import SymbolIds

#: What a function without a result gives.
NOTHING: TRef = ("tup", (), ())
ANY: TRef = ("n", "any", (), None)
TYPE_NODES = frozenset(
    {
        "type_identifier",
        "pointer_type",
        "slice_type",
        "array_type",
        "implicit_length_array_type",
        "map_type",
        "channel_type",
        "function_type",
        "struct_type",
        "interface_type",
        "generic_type",
        "qualified_type",
        "parenthesized_type",
        "negated_type",
        "type_elem",
        "type_constraint",
    }
)
_WRAPPERS = frozenset({"pointer_type", "parenthesized_type"})


def text(node: Any) -> str:
    return node.text.decode("utf-8", "replace") if node is not None else ""


def named(node: Any) -> list[Any]:
    """The named children of *node*, which may be None, without comments."""
    return [c for c in node.named_children if c.type != "comment"] if node is not None else []


def names_of(node: Any) -> list[str]:
    """The names the declaration *node* gives, whose commas the grammar calls names too."""
    return [text(n) for n in node.children_by_field_name("name") if n.is_named]


def specs(node: Any, kind: str) -> list[Any]:
    """The declarations of type *kind* in *node*, with or without parentheses around them."""
    found = []
    for child in node.named_children:
        if child.type == kind:
            found.append(child)
        elif child.type == f"{kind}_list":
            found += [c for c in child.named_children if c.type == kind]
    return found


def _last_name(node: Any) -> str:
    """The name that embedding the type *node* gives the field."""
    while node is not None and node.type in (*_WRAPPERS, "generic_type", "qualified_type"):
        inner = node.child_by_field_name("name") or node.child_by_field_name("type")
        node = inner or next(iter(named(node)), None)
    return text(node)


def _name(name: str, args: tuple[TRef, ...] = (), package: str | None = None) -> TRef:
    return ("n", name, args, ("n", package, (), None) if package is not None else None)


class TypeReader:
    """Reads the types of one file, and keeps what it declares."""

    def __init__(self, ids: SymbolIds) -> None:
        self.ids = ids
        self.declared: list[TypeDecl] = []
        #: The names that mean something else here, innermost scope last: a type parameter or
        #: a type of the body. None where a variable has the name.
        self._scopes: list[dict[str, str | None]] = []
        self._local_types: Counter[str] = Counter()
        self._depth = 0

    # -- Scopes --------------------------------------------------------------

    @contextmanager
    def scope(self, names: dict[str, str | None] | None = None) -> Iterator[dict[str, str | None]]:
        held = names if names is not None else {}
        self._scopes.append(held)
        try:
            yield held
        finally:
            self._scopes.pop()

    def renamed(self, name: str) -> str | None:
        """What the type *name* of this scope is called in the facts, None for any other."""
        for scope in reversed(self._scopes):
            if name in scope:
                return scope[name]
        return None

    def declare_variable(self, name: str) -> bool:
        """Put the variable *name* in this scope. False where it is in it already."""
        scope = self._scopes[-1]
        is_new = scope.get(name, "") is not None
        scope[name] = None
        return is_new

    def is_variable(self, name: str) -> bool:
        return any(name in scope for scope in self._scopes) and self.renamed(name) is None

    def parameters(self, node: Any, mark: str) -> tuple[tuple[str, ...], tuple[Bound, ...]]:
        """The type parameters of *node*, put in the scope that was opened last."""
        scope = self._scopes[-1]
        written = []
        for declaration in named(node.child_by_field_name("type_parameters")):
            for name in names_of(declaration):
                place = f"{mark}{len(written)}"
                scope[name] = place
                written.append((place, declaration.child_by_field_name("type")))
        bounds = tuple(Bound(place, self.read(node)) for place, node in written)
        return tuple(place for place, _ in written), bounds

    # -- Types ---------------------------------------------------------------

    def read(self, node: Any) -> TRef:
        """The type *node* writes, None for no node."""
        if node is None:
            return None
        reader = getattr(self, f"_read_{node.type}", None)
        if reader is None or self._depth >= MAX_NESTING:
            return UNREAD
        self._depth += 1
        try:
            read: TRef = reader(node)
            return read
        finally:
            self._depth -= 1

    def _read_type_identifier(self, node: Any) -> TRef:
        name = text(node)
        return _name(self.renamed(name) or name)

    _read_identifier = _read_type_identifier

    def _read_pointer_type(self, node: Any) -> TRef:
        return self.read(next(iter(named(node)), None))

    _read_parenthesized_type = _read_negated_type = _read_pointer_type

    def _read_type_elem(self, node: Any) -> TRef:
        held = named(node)
        return self.read(held[0]) if len(held) == 1 else UNREAD

    _read_type_constraint = _read_type_elem

    def _read_qualified_type(self, node: Any) -> TRef:
        package = text(node.child_by_field_name("package"))
        return _name(text(node.child_by_field_name("name")), package=package)

    def _read_generic_type(self, node: Any) -> TRef:
        base = self.read(node.child_by_field_name("type"))
        args = tuple(map(self.read, named(node.child_by_field_name("type_arguments"))))
        return ("n", base[1], args, base[3]) if base is not None and base[0] == "n" else UNREAD

    def _read_slice_type(self, node: Any) -> TRef:
        return ("arr", self.read(node.child_by_field_name("element")))

    _read_array_type = _read_implicit_length_array_type = _read_slice_type

    def _read_map_type(self, node: Any) -> TRef:
        field = node.child_by_field_name
        return ("map", self.read(field("key")), self.read(field("value")))

    def _read_channel_type(self, node: Any) -> TRef:
        return ("chan", self.read(node.child_by_field_name("value")))

    def _read_function_type(self, node: Any) -> TRef:
        params = self.params(node.child_by_field_name("parameters"))
        given, _ = self.result(node.child_by_field_name("result"))
        return ("fn", tuple(("arr", p.type) if p.mode else p.type for p in params), given)

    def _read_struct_type(self, node: Any) -> TRef:
        fields = self._fields(node)
        if any("embedded" in field.mods for field in fields):
            return UNREAD
        return ("struct", tuple((field.name, field.ret) for field in fields))

    def _read_interface_type(self, node: Any) -> TRef:
        return ("iface",) if named(node) else ANY

    # Types that stand where the grammar expects a value.

    def _read_selector_expression(self, node: Any) -> TRef:
        package = node.child_by_field_name("operand")
        if package.type != "identifier":
            return UNREAD
        return _name(text(node.child_by_field_name("field")), package=text(package))

    def _read_unary_expression(self, node: Any) -> TRef:
        return self.read(next(reversed(named(node)), None))

    _read_parenthesized_expression = _read_unary_expression

    # -- Functions -----------------------------------------------------------

    def params(self, node: Any) -> tuple[Param, ...]:
        found: list[Param] = []
        for declaration in named(node):
            mode = REST if declaration.type == "variadic_parameter_declaration" else None
            written = self.read(declaration.child_by_field_name("type"))
            names = names_of(declaration)
            found += [Param(n, written, mode) for n in names] or [Param("", written, mode)]
        return tuple(found)

    def result(self, node: Any) -> tuple[TRef, tuple[tuple[str, TRef], ...]]:
        """What a function gives, and its results that have a name."""
        if node is None:
            return NOTHING, ()
        if node.type != "parameter_list":
            return self.read(node), ()
        params = self.params(node)
        given = params[0].type if len(params) == 1 else ("tup", tuple(p.type for p in params), ())
        return given, tuple((p.name, p.type) for p in params if p.name not in ("", "_"))

    def receiver(self, node: Any) -> tuple[str, dict[str, str | None]]:
        """The type a method is declared on, and what the receiver calls its parameters."""
        while node is not None and node.type in _WRAPPERS:
            node = next(iter(named(node)), None)
        params: dict[str, str | None] = {}
        if node is not None and node.type == "generic_type":
            for place, arg in enumerate(named(node.child_by_field_name("type_arguments"))):
                # Several may be ``_``. They count, under what is no name.
                params[text(arg) if text(arg) != "_" else f"#{place}"] = f"${place}"
            node = node.child_by_field_name("type")
        return text(node), params

    def signature(self, node: Any, name: str, kind: str = "method") -> Member:
        """The function *node* declares as *name*, without its body."""
        given, _ = self.result(node.child_by_field_name("result"))
        return Member(
            name,
            kind,
            self.params(node.child_by_field_name("parameters")),
            ret=given,
            symbol_id=self.ids.at(node, name),
            line=node.start_point[0] + 1,
        )

    # -- Declarations --------------------------------------------------------

    def declare(self, node: Any, function: str = "") -> None:
        """Keep the types of the declaration *node*, which stands in *function* if anywhere."""
        for spec in node.named_children:
            if spec.type == "type_spec_list":
                self.declare(spec, function)
            elif spec.type in ("type_spec", "type_alias"):
                self._declare(spec, function)

    def _declare(self, spec: Any, function: str) -> None:
        name = written = text(spec.child_by_field_name("name"))
        if function:
            name = f"{function}/{written}#{self._local_types[function]}"
            self._local_types[function] += 1
            self._scopes[-1][written] = name
        with self.scope():
            params, bounds = self.parameters(spec, "$")
            made = self._declared_as(spec)
        self.declared.append(
            made._replace(
                name=name,
                tparams=params,
                bounds=bounds,
                symbol_id=self.ids.at(spec, written),
                line=spec.start_point[0] + 1,
            )
        )

    def _declared_as(self, spec: Any) -> TypeDecl:
        node = spec.child_by_field_name("type")
        if spec.type == "type_alias":
            return TypeDecl("", "same", target=self.read(node))
        if node is not None and node.type == "struct_type":
            return TypeDecl("", "struct", members=tuple(self._fields(node)))
        if node is not None and node.type == "interface_type":
            return self._interface(node)
        return TypeDecl("", "defined", target=self.read(node))

    def _interface(self, node: Any) -> TypeDecl:
        held = named(node)
        # Several types in one element (``int | string``) are a choice, and embed nothing.
        embedded = [e for e in held if e.type == "type_elem" and len(named(e)) == 1]
        methods = [m for m in held if m.type == "method_elem"]
        return TypeDecl(
            "",
            "interface",
            bases=tuple(map(self.read, embedded)),
            members=tuple(self.signature(m, text(m.child_by_field_name("name"))) for m in methods),
        )

    def _fields(self, struct: Any) -> list[Member]:
        found = []
        for declaration in named(next(iter(named(struct)), None)):
            written = self.read(declaration.child_by_field_name("type"))
            names = names_of(declaration)
            found += [Member(n, "field", ret=written) for n in names]
            if not names and written is not None:
                name = _last_name(declaration.child_by_field_name("type"))
                found.append(Member(name, "field", ret=written, mods=("embedded",)))
        return found
