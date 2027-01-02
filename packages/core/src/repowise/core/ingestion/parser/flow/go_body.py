"""Go statements and expressions as the forms the engine evaluates
(:mod:`...type_engine.languages.go`).

A name has one type for as long as it is in scope, so a body is a list of statements with
blocks in it and says nothing of branches. What calls nothing and declares nothing is
left out.

Statements::

    ("block", statements)              ("define", names, values)
    ("var", names, TRef, values)       ("range", names, over, body, assigned to)
    ("tswitch", name, value, ((TRefs, body), ...))

Expressions::

    ("id", name)        ("sel", expr, name)    ("type", TRef)    ("lit", TRef)    ("null",)
    ("call", callee, TRefs, args, site)        ("handed", expr, site): a name passed on
    ("func", params, TRef, named results, body)
    ("made", TRef, elements)    ("conv", TRef, expr)    ("assert", expr, TRef)
    ("inst", expr, TRefs)       ("index", expr, expr, the index read as a TRef)
    ("slice", expr, bounds)     ("recv", expr)          ("bool", exprs)
    ("bin", first, ((op, expr), ...))    ("part", expr, which, of how many)
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from ...type_engine.facts import Body, Expr, Param, TRef
from ...type_engine.limits import MAX_NESTING
from .go_types import TYPE_NODES, TypeReader, named, names_of, specs, text

_LITERALS = {
    "interpreted_string_literal": "string",
    "raw_string_literal": "string",
    "int_literal": "int",
    "float_literal": "float64",
    "imaginary_literal": "complex128",
    "rune_literal": "rune",
    "true": "bool",
    "false": "bool",
    "iota": "int",
}
#: Those that are names, which a variable may take.
_PREDECLARED = frozenset({"true", "false", "iota", "nil"})
#: What an expression reads as that may be a function somebody else named.
_NAMED = frozenset({"id", "sel", "index", "inst"})
_CALLEE_WRAPPERS = frozenset({"parenthesized_expression", "index_expression", "generic_type"})
#: Where the name at the end of an expression stands.
_LAST_NAME = {"selector_expression": "field", "qualified_type": "name"}


def _kept(statements: Iterable[Expr]) -> tuple[Expr, ...]:
    return tuple(s for s in statements if s is not None)


class BodyReader:
    """Reads the body of one function, or what one declaration gives its variables."""

    def __init__(self, types: TypeReader, function: str) -> None:
        self.types = types
        #: The name of the function, which those of its types start with.
        self.function = function
        #: The start and the line of each name that is called or passed on.
        self.sites: list[tuple[int, int]] = []
        #: The locals that start as a name somebody else has too, and the names assigned
        #: after that. One in both may hold several functions.
        self._started: set[str] = set()
        self._assigned: set[str] = set()
        self._depth = 0

    def body(self, results: tuple[tuple[str, TRef], ...], root: Expr) -> Body | None:
        """The body made of *root*, which was read already. None when it calls nothing."""
        if not self.sites:
            return None
        several = tuple(sorted(self._started & self._assigned))
        return Body(("body", results, several, root), tuple(self.sites))

    # -- Statements ----------------------------------------------------------

    def block(self, node: Any, names: Iterable[str] = ()) -> Expr:
        """The statements of *node*, where the variables *names* are declared too."""
        with self.types.scope():
            for name in names:
                self.types.declare_variable(name)
            found: list[Expr] = []
            for child in named(node):
                held = named(child) if child.type == "statement_list" else [child]
                found += map(self.statement, held)
        return ("block", _kept(found))

    def statement(self, node: Any) -> Expr:
        reader = getattr(self, f"_do_{node.type}", None) if node is not None else None
        if reader is None or self._depth >= MAX_NESTING:
            return None
        self._depth += 1
        try:
            read: Expr = reader(node)
            return read
        finally:
            self._depth -= 1

    def dropped(self, nodes: Iterable[Any]) -> Expr:
        """Expressions nobody takes the value of, without those that call nothing."""
        kept = []
        for node in nodes:
            before = len(self.sites)
            read = self.read(node)
            if len(self.sites) > before:
                kept.append(read)
        return ("seq", tuple(kept)) if kept else None

    def _do_block(self, node: Any) -> Expr:
        return self.block(node)

    def _do_expression_statement(self, node: Any) -> Expr:
        held = named(node)
        if len(held) == 1 and held[0].type == "expression_list":
            held = named(held[0])
        return self.dropped(held)

    _do_go_statement = _do_defer_statement = _do_expression_statement
    _do_return_statement = _do_send_statement = _do_expression_statement
    _do_inc_statement = _do_dec_statement = _do_expression_statement

    def _do_labeled_statement(self, node: Any) -> Expr:
        return self.statement(next((c for c in named(node) if c.type != "label_name"), None))

    def _do_assignment_statement(self, node: Any) -> Expr:
        left = named(node.child_by_field_name("left"))
        self._assign(left)
        return self.dropped([*left, *named(node.child_by_field_name("right"))])

    def _assign(self, targets: Iterable[Any]) -> None:
        for target in targets:
            while target is not None and target.type == "parenthesized_expression":
                target = next(iter(named(target)), None)
            if target is not None and target.type == "identifier":
                self._assigned.add(text(target))

    def _declare(self, names: Iterable[str], values: list[Any]) -> tuple[Expr, ...]:
        """The *values* the variables *names* start with."""
        read = tuple(map(self.read, values))
        for name, value in zip(names, read, strict=False):
            if value is not None and value[0] in _NAMED:
                self._started.add(name)
        for name in names:
            if not self.types.declare_variable(name):  # ``g, x := ..`` after ``g := ..``
                self._assigned.add(name)
        return read

    def _do_short_var_declaration(self, node: Any) -> Expr:
        names = tuple(map(text, named(node.child_by_field_name("left"))))
        return ("define", names, self._declare(names, named(node.child_by_field_name("right"))))

    def _do_var_declaration(self, node: Any) -> Expr:
        found = []
        for spec in specs(node, "var_spec"):
            names = tuple(names_of(spec))
            written = self.types.read(spec.child_by_field_name("type"))
            values = self._declare(names, named(spec.child_by_field_name("value")))
            found.append(("var", names, written, values))
        return ("seq", tuple(found))

    def _do_const_declaration(self, node: Any) -> Expr:
        found = []
        written, values = None, ()
        for spec in specs(node, "const_spec"):
            names = tuple(names_of(spec))
            given = named(spec.child_by_field_name("value"))
            if given:
                written = self.types.read(spec.child_by_field_name("type"))
            read = self._declare(names, given)
            values = read or values  # those of the constant before it hold again
            found.append(("var", names, written, values))
        return ("seq", tuple(found))

    def _do_type_declaration(self, node: Any) -> Expr:
        self.types.declare(node, self.function)
        return None

    def _do_if_statement(self, node: Any) -> Expr:
        field = node.child_by_field_name
        with self.types.scope():
            return (
                "block",
                _kept(
                    (
                        self.statement(field("initializer")),
                        self.dropped([field("condition")]),
                        self.block(field("consequence")),
                        self.statement(field("alternative")),
                    )
                ),
            )

    def _do_for_statement(self, node: Any) -> Expr:
        head = next((c for c in named(node) if c.type != "block"), None)
        body = node.child_by_field_name("body")
        with self.types.scope():
            if head is None:
                return self.block(body)
            if head.type == "range_clause":
                return self._range(head, body)
            if head.type != "for_clause":
                return ("block", _kept((self.dropped([head]), self.block(body))))
            field = head.child_by_field_name
            steps = (
                self.statement(field("initializer")),
                self.dropped([field("condition")]),
                self.statement(field("update")),
                self.block(body),
            )
            return ("block", _kept(steps))

    def _range(self, head: Any, body: Any) -> Expr:
        left = named(head.child_by_field_name("left"))
        over = self.read(head.child_by_field_name("right"))
        if any(c.type == ":=" for c in head.children):
            names = tuple(map(text, left))
            return ("range", names, over, self.block(body, names), None)
        self._assign(left)
        return ("range", (), over, self.block(body), self.dropped(left))

    def _do_expression_switch_statement(self, node: Any) -> Expr:
        with self.types.scope():
            found = [
                self.statement(node.child_by_field_name("initializer")),
                self.dropped([node.child_by_field_name("value")]),
            ]
            for case in named(node):
                if case.type in ("expression_case", "default_case"):
                    found.append(self.dropped(named(case.child_by_field_name("value"))))
                    found.append(self._case(case))
        return ("block", _kept(found))

    def _do_type_switch_statement(self, node: Any) -> Expr:
        with self.types.scope():
            first = self.statement(node.child_by_field_name("initializer"))
            name = text(node.child_by_field_name("alias"))
            value = self.read(node.child_by_field_name("value"))
            cases = []
            for case in named(node):
                if case.type in ("type_case", "default_case"):
                    held = [t for t in case.children_by_field_name("type") if t.is_named]
                    types = tuple(None if text(t) == "nil" else self.types.read(t) for t in held)
                    cases.append((types, self._case(case, name)))
        return ("block", _kept((first, ("tswitch", name, value, tuple(cases)))))

    def _case(self, case: Any, name: str = "") -> Expr:
        """The statements of a *case*, in which the switch declares *name*."""
        held = next((c for c in named(case) if c.type == "statement_list"), None)
        read = self.block(held, (name,)) if held is not None else None
        return read if read is not None and read[1] else None

    def _do_select_statement(self, node: Any) -> Expr:
        found = []
        for case in named(node):
            if case.type in ("communication_case", "default_case"):
                with self.types.scope():
                    talk = case.child_by_field_name("communication")
                    found.append(("block", _kept((self.statement(talk), self._case(case)))))
        return ("seq", tuple(found))

    def _do_receive_statement(self, node: Any) -> Expr:
        left, right = named(node.child_by_field_name("left")), node.child_by_field_name("right")
        if any(c.type == ":=" for c in node.children):
            names = tuple(map(text, left))
            return ("define", names, self._declare(names, [right]))
        self._assign(left)
        return self.dropped([*left, right])

    # -- Expressions ---------------------------------------------------------

    def read(self, node: Any) -> Expr:
        if node is None or self._depth >= MAX_NESTING:
            return None
        kind = node.type
        if kind in _PREDECLARED and self.types.is_variable(text(node)):
            return ("id", text(node))
        if kind in _LITERALS:
            return ("lit", ("n", _LITERALS[kind], (), None))
        if kind in TYPE_NODES:
            return ("type", self.types.read(node))
        reader = getattr(self, f"_read_{kind}", None)
        if reader is None:
            return None
        self._depth += 1
        try:
            read: Expr = reader(node)
            return read
        finally:
            self._depth -= 1

    def _read_nil(self, _node: Any) -> Expr:
        return ("null",)

    def _read_identifier(self, node: Any) -> Expr:
        name = text(node)
        place = self.types.renamed(name)
        return ("type", ("n", place, (), None)) if place is not None else ("id", name)

    def _read_selector_expression(self, node: Any) -> Expr:
        on = self.read(node.child_by_field_name("operand"))
        return ("sel", on, text(node.child_by_field_name("field")))

    def _read_parenthesized_expression(self, node: Any) -> Expr:
        return self.read(next(iter(named(node)), None))

    _read_literal_element = _read_parenthesized_expression

    def _read_variadic_argument(self, node: Any) -> Expr:
        return ("spread", self._read_parenthesized_expression(node))

    def _read_unary_expression(self, node: Any) -> Expr:
        operator, operand = node.child_by_field_name("operator").type, node.children[-1]
        value = self.read(operand)
        if operator == "&":  # whoever gets its address may assign it
            self._assign([operand])
        if operator == "<-":
            return ("recv", value)
        return ("bool", (value,)) if operator == "!" else value

    def _read_binary_expression(self, node: Any) -> Expr:
        """A chain leans to the left and may be very long, so it reads as one list."""
        rights = []
        while node is not None and node.type == "binary_expression":
            field = node.child_by_field_name
            rights.append((field("operator").type, field("right")))
            node = field("left")
        first = self.read(node)
        return ("bin", first, tuple((op, self.read(right)) for op, right in reversed(rights)))

    def _read_index_expression(self, node: Any) -> Expr:
        on, index = self.read(node.child_by_field_name("operand")), node.child_by_field_name("index")
        return ("index", on, self.read(index), self.types.read(index))

    def _read_slice_expression(self, node: Any) -> Expr:
        on, *bounds = named(node)
        return ("slice", self.read(on), self.dropped(bounds))

    def _read_type_assertion_expression(self, node: Any) -> Expr:
        value = self.read(node.child_by_field_name("operand"))
        return ("assert", value, self.types.read(node.child_by_field_name("type")))

    def _read_type_instantiation_expression(self, node: Any) -> Expr:
        generic, *args = named(node)
        return ("inst", self._callee(generic), tuple(map(self.types.read, args)))

    def _read_type_conversion_expression(self, node: Any) -> Expr:
        written, operand = node.child_by_field_name("type"), node.child_by_field_name("operand")
        if written.type == "generic_type":  # ``F[T](x)``, which may be a call as well
            return self._call(written.child_by_field_name("type"), _type_arguments(written), [operand])
        return ("conv", self.types.read(written), self.read(operand))

    def _read_call_expression(self, node: Any) -> Expr:
        arguments = named(node.child_by_field_name("arguments"))
        return self._call(node.child_by_field_name("function"), _type_arguments(node), arguments)

    def _call(self, function: Any, type_arguments: list[Any], arguments: list[Any]) -> Expr:
        name = function
        while name.type in _CALLEE_WRAPPERS:
            name = named(name)[0]
        if name.type in _LAST_NAME:
            name = name.child_by_field_name(_LAST_NAME[name.type])
        callee = self._callee(function)
        written = name.type in ("identifier", "field_identifier", "type_identifier")
        site = self._site(name) if written else None
        types = tuple(map(self.types.read, type_arguments))
        return ("call", callee, types, tuple(map(self._argument, arguments)), site)

    def _callee(self, node: Any) -> Expr:
        """What is called, which the grammar may have taken for a type."""
        if node.type == "type_identifier":
            return self._read_identifier(node)
        if node.type == "qualified_type":
            package = text(node.child_by_field_name("package"))
            return ("sel", ("id", package), text(node.child_by_field_name("name")))
        return self.read(node)

    def _argument(self, node: Any) -> Expr:
        value = self.read(node)
        if node.type != "selector_expression":
            return value
        return ("handed", value, self._site(node.child_by_field_name("field")))

    def _site(self, name: Any) -> int | None:
        self.sites.append((name.start_byte, name.start_point[0] + 1))
        return len(self.sites) - 1

    def _read_func_literal(self, node: Any) -> Expr:
        params = self.types.params(node.child_by_field_name("parameters"))
        given, results = self.types.result(node.child_by_field_name("result"))
        names = [*(p.name for p in params), *(name for name, _ in results)]
        return self._function(params, given, results, node.child_by_field_name("body"), names)

    def _function(
        self, params: tuple[Param, ...], given: TRef, results: Any, body: Any, names: list[str]
    ) -> Expr:
        taken = tuple((p.name, p.type, p.mode) for p in params)
        return ("func", taken, given, results, self.block(body, names))

    def _read_composite_literal(self, node: Any) -> Expr:
        written = self.types.read(node.child_by_field_name("type"))
        return ("made", written, self._read_literal_value(node.child_by_field_name("body")))

    def _read_literal_value(self, node: Any) -> Expr:
        found = []
        for item in named(node):
            if item.type == "keyed_element":
                key = named(item.child_by_field_name("key"))
                if key and key[0].type != "identifier":
                    found.append(self.dropped(key))
                item = item.child_by_field_name("value")
            found += map(self._element, named(item)[:1])
        return ("seq", _kept(found))

    def _element(self, node: Any) -> Expr:
        """One value of a literal, None when it names nothing that could be a function."""
        before = len(self.sites)
        value = self.read(node)
        if node.type == "identifier":
            return ("handed", value, self._site(node))
        if node.type == "selector_expression":
            return ("handed", value, self._site(node.child_by_field_name("field")))
        return value if len(self.sites) > before else None


class ShapeReader(BodyReader):
    """Reads what a variable of a package holds, for other files: its type alone matters,
    so this keeps no site, no element of a literal and no body."""

    def _site(self, name: Any) -> int | None:
        return None

    def _function(
        self, params: tuple[Param, ...], given: TRef, results: Any, body: Any, names: list[str]
    ) -> Expr:
        return ("func", tuple((p.name, p.type, p.mode) for p in params), given, (), None)

    def _read_literal_value(self, node: Any) -> Expr:
        return None


def _type_arguments(node: Any) -> list[Any]:
    return named(node.child_by_field_name("type_arguments"))
