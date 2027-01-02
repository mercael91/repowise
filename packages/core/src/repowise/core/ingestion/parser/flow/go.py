"""Go files as type-engine facts.

A package is a type without a name (kind ``package``): its functions, variables and
constants are members, so that the files of one package are fragments of one
declaration. Its ``mods`` are the package clause, then the build constraints of the
file. The methods of a type stand in a ``part`` of it, for they may be in another file.
The other kinds are ``struct``, ``interface``, ``defined`` (``type A B``) and ``same``
(``type A = B``).

A variable that writes no type keeps the shape of its value.
"""

from __future__ import annotations

from typing import Any

from ...resolvers.go_workspace import go_build_lines
from ...type_engine.facts import Body, Expr, FlowFacts, Header, Member, TRef, TypeDecl
from .go_body import BodyReader, ShapeReader
from .go_types import TypeReader, named, names_of, specs, text
from .symbols import SymbolIds


def lower_go(root: Any, source: bytes, ids: SymbolIds) -> FlowFacts:
    file = _File(ids, source)
    file.read(root)
    return file.facts()


class _File:
    def __init__(self, ids: SymbolIds, source: bytes) -> None:
        self.ids = ids
        self.source = source
        self.types = TypeReader(ids)
        self.mods: tuple[str, ...] = ("",)
        self.package: list[Member] = []
        self.imports: list[Member] = []
        #: The methods by the name and the number of parameters of the type they are on.
        self.methods: dict[tuple[str, int], list[Member]] = {}
        self.bodies: list[Body] = []

    def facts(self) -> FlowFacts:
        package = TypeDecl("", "package", mods=self.mods, members=tuple(self.package))
        parts = (
            TypeDecl(
                name, "part", tparams=tuple(f"${i}" for i in range(count)), members=tuple(held)
            )
            for (name, count), held in self.methods.items()
        )
        types = (package, *self.types.declared, *parts)
        return FlowFacts(Header(types, tuple(self.imports)), tuple(self.bodies))

    def read(self, root: Any) -> None:
        for node in root.children:
            reader = getattr(self, f"_{node.type}", None)
            if reader is not None:
                reader(node)

    def _package_clause(self, node: Any) -> None:
        # Constraints stand in front of the clause.
        above = self.source[: node.start_byte].decode("utf-8", "replace")
        self.mods = (text(next(iter(named(node)), None)), *go_build_lines(above))

    def _import_declaration(self, node: Any) -> None:
        for spec in specs(node, "import_spec"):
            path = text(spec.child_by_field_name("path")).strip('"`')
            name = text(spec.child_by_field_name("name"))
            self.imports.append(Member(name, "import", value=("import", path)))

    def _type_declaration(self, node: Any) -> None:
        self.types.declare(node)

    # -- Functions -----------------------------------------------------------

    def _function_declaration(self, node: Any) -> None:
        name = text(node.child_by_field_name("name"))
        with self.types.scope():
            params, bounds = self.types.parameters(node, "$f")
            made = self._function(node, name, "function", name)
        self.package.append(made._replace(tparams=params, bounds=bounds))

    def _method_declaration(self, node: Any) -> None:
        declared = next(iter(named(node.child_by_field_name("receiver"))), None)
        if declared is None:  # broken code
            return
        owner, params = self.types.receiver(declared.child_by_field_name("type"))
        receiver, name = (text(n.child_by_field_name("name")) for n in (declared, node))
        with self.types.scope(params):
            made = self._function(node, name, "method", f"{owner}.{name}", receiver)
        mods = (f"recv:{receiver}",) if receiver else ()
        self.methods.setdefault((owner, len(params)), []).append(made._replace(mods=mods))

    def _function(
        self, node: Any, name: str, kind: str, function: str, receiver: str = ""
    ) -> Member:
        """The member *node* declares, whose own types are named after *function*."""
        made = self.types.signature(node, name, kind)
        block = node.child_by_field_name("body")
        if block is None:  # written in assembly
            return made
        _, results = self.types.result(node.child_by_field_name("result"))
        names = [receiver, *(p.name for p in made.params), *(n for n, _ in results)]
        reader = BodyReader(self.types, function)
        root = reader.block(block, names)
        return made._replace(body=self._keep(reader.body(results, root)))

    def _keep(self, body: Body | None) -> int | None:
        if body is None:
            return None
        self.bodies.append(body)
        return len(self.bodies) - 1

    # -- Variables and constants ---------------------------------------------

    def _var_declaration(self, node: Any) -> None:
        for spec in specs(node, "var_spec"):
            names = names_of(spec)
            written = self.types.read(spec.child_by_field_name("type"))
            values = named(spec.child_by_field_name("value"))
            self._variables(spec, names, written, self._shapes(values, len(names)), values)

    def _const_declaration(self, node: Any) -> None:
        written: TRef = None
        shapes: list[Expr] = []
        for spec in specs(node, "const_spec"):
            names = names_of(spec)
            values = named(spec.child_by_field_name("value"))
            if values:  # else those of the constant before it hold again
                written = self.types.read(spec.child_by_field_name("type"))
                shapes = self._shapes(values, len(names))
            self._variables(spec, names, written, shapes, values)

    def _variables(
        self, spec: Any, names: list[str], written: TRef, shapes: list[Expr], values: list[Any]
    ) -> None:
        reader = BodyReader(self.types, names[0] if names else "_")
        with self.types.scope():
            read = tuple(map(reader.read, values))
        body = self._keep(reader.body((), ("block", read)))
        for place, name in enumerate(names):
            self.package.append(
                Member(
                    name,
                    "field",
                    ret=written,
                    value=shapes[place] if written is None and place < len(shapes) else None,
                    symbol_id=self.ids.at(spec, name),
                    line=spec.start_point[0] + 1,
                    body=body if place == 0 else None,
                )
            )

    def _shapes(self, values: list[Any], count: int) -> list[Expr]:
        """What each of *count* variables holds."""
        reader = ShapeReader(self.types, "")
        with self.types.scope():
            shapes = [reader.read(value) for value in values]
        if len(shapes) == 1 and count > 1:
            return [("part", shapes[0], place, count) for place in range(count)]
        return shapes
