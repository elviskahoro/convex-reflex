"""convex-orm Python frontend: schema classes and a symbolic tracer that emits the IR wire format (IR.md 8b).

    class Task(Table):
        text: Optional[str]; done: Optional[bool]; owner: Optional[str]
        by_owner = Index("owner")

    @mutation
    def toggle(m, id):
        t = m.get(Task, id)
        flipped = ~t.done.coalesce(False)
        m.patch(t, done=flipped)
        return flipped

`toggle.ir` is a dict ready for the Mojo bridge / TS emitter. Python control flow on symbolic values raises
`TraceError` (use `m.require`, `coalesce`, `m.foreach`); `None` means *absent* (the per-field `Optional` mapping),
`NULL` is an explicit null.
"""
from __future__ import annotations
import inspect
import types
from typing import Any, Callable, Optional, Union, get_args, get_origin, get_type_hints


class TraceError(Exception):
    pass


class _Null:
    pass


NULL = _Null()  # explicit Convex null
ABSENT_EXPR = {"absent": True}


def _coerce(x: Any) -> dict:
    if isinstance(x, Expr):
        return x._ir
    if x is None:
        return dict(ABSENT_EXPR)
    if x is NULL:
        return {"lit": None}
    if isinstance(x, (bool, int, float, str)):
        return {"lit": x}
    if isinstance(x, _AbsentSentinel):
        return dict(ABSENT_EXPR)
    if isinstance(x, Rows):
        return {"var": x._name}
    raise TraceError(f"cannot use {type(x).__name__} as a traced value")


class _AbsentSentinel:
    pass


ABSENT = _AbsentSentinel()  # explicit absent expression (e.g. patch(x=ABSENT) inside an expression context)


def _op(name: str, *args: Any) -> "Expr":
    return Expr({"op": name, "args": [_coerce(a) for a in args]})


class Expr:
    """A symbolic value. Operators build IR; truthiness is forbidden so `if` on symbols fails loudly."""

    def __init__(self, ir: dict):
        self._ir = ir

    def __bool__(self):
        raise TraceError("a traced value cannot be used in `if`/`and`/`or`/`not`; use m.require, coalesce, ~, & and |")

    __hash__ = None  # type: ignore

    def __add__(self, o): return _op("add", self, o)
    def __radd__(self, o): return _op("add", o, self)
    def __sub__(self, o): return _op("sub", self, o)
    def __rsub__(self, o): return _op("sub", o, self)
    def __mul__(self, o): return _op("mul", self, o)
    def __rmul__(self, o): return _op("mul", o, self)
    def __mod__(self, o): return _op("mod", self, o)
    def __rmod__(self, o): return _op("mod", o, self)
    def __truediv__(self, o): return _op("div", self, o)
    def __rtruediv__(self, o): return _op("div", o, self)
    def __eq__(self, o): return _op("eq", self, o)  # type: ignore[override]
    def __ne__(self, o): return _op("ne", self, o)  # type: ignore[override]
    def __lt__(self, o): return _op("lt", self, o)
    def __le__(self, o): return _op("le", self, o)
    def __gt__(self, o): return _op("gt", self, o)
    def __ge__(self, o): return _op("ge", self, o)
    def __and__(self, o): return _op("and", self, o)
    def __or__(self, o): return _op("or", self, o)
    def __invert__(self): return _op("not", self)

    def coalesce(self, default): return _op("coalesce", self, default)
    def is_absent(self): return _op("is_absent", self)
    def is_none(self): return _op("is_absent", self)
    def concat(self, o): return _op("concat", self, o)
    def length(self): return _op("length", self)          # Unicode code points
    def lower(self): return _op("lower", self)            # ASCII-only
    def upper(self): return _op("upper", self)            # ASCII-only
    def starts_with(self, o): return _op("starts_with", self, o)
    def ends_with(self, o): return _op("ends_with", self, o)
    def contains(self, o): return _op("contains", self, o)
    def min(self, o): return _op("min", self, o)
    def max(self, o): return _op("max", self, o)


def if_(cond, then, otherwise) -> Expr:
    return _op("if", cond, then, otherwise)


def obj(**fields: Any) -> Expr:
    """Object literal expression: `obj(key=g.key, recount=2)` -> `{"obj": {"key": ..., "recount": ...}}`."""
    return Expr({"obj": {k: _coerce(v) for k, v in fields.items()}})


def list_of(*items: Any) -> Expr:
    return Expr({"list": [_coerce(x) for x in items]})


def list_len(x: Any) -> Expr:
    return _op("list_len", x)


def last_field(rows: Any, name: str) -> Expr:
    rows_ir = rows._ir if isinstance(rows, Expr) else {"var": rows._name}
    return Expr({"op": "last_field", "args": [rows_ir, {"lit": name}]})


def first_field(rows: Any, name: str) -> Expr:
    rows_ir = rows._ir if isinstance(rows, Expr) else {"var": rows._name}
    return Expr({"op": "first_field", "args": [rows_ir, {"lit": name}]})


# ---------------------------------------------------------------- schema

class Index:
    def __init__(self, *fields: str):
        self.fields = list(fields)


class Table:
    """Subclass and annotate fields. `Optional[T]` fields may be absent (None writes remove the field)."""
    __table__: str = ""
    __fields__: dict = {}
    __indexes__: dict = {}

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        cls.__table__ = cls.__dict__.get("__table__") or cls.__name__.lower() + "s"
        cls.__fields__ = dict(getattr(cls, "__annotations__", {}))
        cls.__indexes__ = {k: v.fields for k, v in cls.__dict__.items() if isinstance(v, Index)}


_FIELD_TYPES = {str: "string", float: "number", int: "number", bool: "boolean"}


def _check_field_name(table: str, name: str) -> None:
    """Convex rejects (probe11.py): names with non-ASCII or control characters, names starting with `$`, and top-level
    names starting with `_` (reserved for _id/_creationTime). Fail at schema time instead of on the first write."""
    if not name.isascii() or not name.isprintable():
        raise TraceError(f"{table}.{name!r}: Convex field names must be printable ASCII")
    if name.startswith(("$", "_")):
        raise TraceError(f"{table}.{name!r}: top-level field names may not start with '$' or '_'")


def schema_ir(*tables: type[Table]) -> dict:
    """Index and field-type description the evaluator uses (field types are checked on every write, as Convex does)."""
    out = {}
    for t in tables:
        hints = get_type_hints(t)
        fields = {}
        for name in t.__fields__:
            _check_field_name(t.__table__, name)
            ann = hints[name]
            optional = get_origin(ann) is not None and type(None) in get_args(ann)
            base = next((a for a in get_args(ann) if a is not type(None)), ann) if optional else ann
            if base not in _FIELD_TYPES:
                raise TraceError(f"{t.__name__}.{name}: unsupported field type {ann!r}")
            fields[name] = {"type": _FIELD_TYPES[base], **({"optional": True} if optional else {})}
        # Every Convex table has a built-in `by_creation_time` index (a range on _creationTime), so reads can name it.
        out[t.__table__] = {"indexes": {"by_creation_time": ["_creationTime"], **t.__indexes__}, "fields": fields}
    return {"tables": out}


_VALIDATORS = {str: "v.string()", float: "v.number()", int: "v.number()", bool: "v.boolean()"}


def schema_ts(*tables: type[Table]) -> str:
    """Generate convex/schema.ts. int maps to float64 (Convex's default number); i64 needs an explicit type later."""
    out = ['import { defineSchema, defineTable } from "convex/server";', 'import { v } from "convex/values";', "", "export default defineSchema({"]
    for t in tables:
        fields = []
        hints = get_type_hints(t)  # resolves string annotations from `from __future__ import annotations`
        for name in t.__fields__:
            _check_field_name(t.__table__, name)
            ann = hints[name]
            optional = get_origin(ann) is not None and type(None) in get_args(ann)
            base = next((a for a in get_args(ann) if a is not type(None)), ann) if optional else ann
            if base not in _VALIDATORS:
                raise TraceError(f"{t.__name__}.{name}: unsupported field type {ann!r}")
            fields.append(f"    {name}: " + (f"v.optional({_VALIDATORS[base]})" if optional else _VALIDATORS[base]) + ",")
        idx = "".join(f'.index("{n}", {fs!r})'.replace("'", '"') for n, fs in t.__indexes__.items())
        out.append(f"  {t.__table__}: defineTable({{\n" + "\n".join(fields) + f"\n  }}){idx},")
    out.append("});")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- tracer

class Doc:
    """A traced document binding (a snapshot, as in Convex). Attribute access builds field expressions."""

    def __init__(self, name: str, table: type[Table]):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_table", table)

    def __getattr__(self, field: str) -> Expr:
        if field.startswith("_"):
            raise AttributeError(field)
        return Expr({"field": {"of": self._name, "name": field}})


class Rows:
    def __init__(self, name: str):
        self._name = name

    @property
    def has_more(self) -> Expr:
        return Expr({"op": "has_more", "args": [{"var": self._name}]})


class FoldRows(Rows):
    """Result of `m.fold(...)`: a list of `{key, value}` objects. Usable in `foreach` and as a return value."""


class ReadBuilder:
    def __init__(self, m: "Mutation", table: type[Table], name: str):
        self._m, self._table, self._name = m, table, name
        self._d: dict = {"as": name, "table": table.__table__, "eq": []}

    def index(self, name: str): self._d["index"] = name; return self
    def eq(self, *vals): self._d["eq"] = [_coerce(v) for v in vals]; return self
    def lo(self, v, inclusive: bool = False): self._d["lo"] = _coerce(v); self._d["lo_incl"] = inclusive; return self
    def hi(self, v, inclusive: bool = False): self._d["hi"] = _coerce(v); self._d["hi_incl"] = inclusive; return self
    def desc(self, on: bool = True): self._d["desc"] = on; return self
    def filter(self, ir): self._d["filter"] = ir; return self   # post-index filter, applied to scanned rows (IR.md)

    def take(self, n: int) -> Rows:
        if "index" not in self._d:
            raise TraceError("a read needs .index(name)")
        self._d["take"] = n
        self._m._emit({"read": self._d})
        return Rows(self._name)


class Mutation:
    def __init__(self, arg_names: list[str]):
        self.args = list(arg_names)
        self._body: list[dict] = [] 
        self._stack: list[list[dict]] = [self._body]
        self._n = 0

    # -- helpers
    def _fresh(self, hint: str) -> str:
        self._n += 1
        return f"{hint}{self._n}"

    def _emit(self, stmt: dict):
        self._stack[-1].append(stmt)

    # -- statements
    def let(self, expr, name: Optional[str] = None) -> Expr:
        name = name or self._fresh("t")
        self._emit({"let": {"as": name, "expr": _coerce(expr)}})
        return Expr({"var": name})

    def get(self, table: type[Table], id, name: Optional[str] = None) -> Doc:
        name = name or self._fresh("d")
        self._emit({"get": {"as": name, "table": table.__table__, "id": _coerce(id)}})
        return Doc(name, table)

    def read(self, table: type[Table], name: Optional[str] = None) -> ReadBuilder:
        return ReadBuilder(self, table, name or self._fresh("rows"))

    def require(self, cond, code: str):
        self._emit({"require": {"cond": _coerce(cond), "code": code}})

    def insert(self, table: type[Table], name: Optional[str] = None, **fields) -> Doc:
        name = name or self._fresh("d")
        self._emit({"insert": {"as": name, "table": table.__table__, "fields": {k: _coerce(v) for k, v in fields.items()}}})
        return Doc(name, table)

    def patch(self, doc: Doc, **fields):
        sets = {k: _coerce(v) for k, v in fields.items() if v is not None}
        unset = [k for k, v in fields.items() if v is None]
        body: dict = {"doc": doc._name, "set": sets}
        if unset:
            body["unset"] = unset
        self._emit({"patch": body})

    def delete(self, doc: Doc):
        self._emit({"delete": doc._name})

    def _upsert_like(self, kind: str, table, index, eq, name, fields) -> Doc:
        name = name or self._fresh("d")
        self._emit({kind: {"as": name, "table": table.__table__, "index": index, "eq": [_coerce(e) for e in eq],
                           "fields": {k: _coerce(v) for k, v in fields.items()}}})
        return Doc(name, table)

    def upsert(self, table, *, index: str, eq: list, name: Optional[str] = None, **fields) -> Doc:
        return self._upsert_like("upsert", table, index, eq, name, fields)

    def get_or_insert(self, table, *, index: str, eq: list, name: Optional[str] = None, **fields) -> Doc:
        return self._upsert_like("get_or_insert", table, index, eq, name, fields)

    def foreach(self, rows: Rows, name: str = "r", index: Optional[str] = None):
        return _Foreach(self, rows, name, index)

    def fold(self, rows: Rows, *, key, value, row: str = "r", name: Optional[str] = None, into: Optional[str] = None) -> "FoldRows":
        """Group+sum fold over a read: `{"fold": ...}` -> list of `{key, value}` sorted by key (Convex order).

        `key`/`value` are expressions over the row named `row`. This is the recount primitive behind
        aggregate verify/rebuild/enumerate (GH73-76, IR.md 8b). Bounded by the input read's `take`."""
        out = into or self._fresh("fold")
        self._emit({"fold": {"in": rows._name, "as": row, "key": _coerce(key), "value": _coerce(value), "into": out}})
        return FoldRows(out)

    def new_list(self, name: Optional[str] = None) -> Expr:
        name = name or self._fresh("lst")
        self._emit({"let": {"as": name, "expr": {"list": []}}})
        return Expr({"var": name})

    def append(self, target: Expr, value: Any):
        if not (isinstance(target, Expr) and "var" in target._ir):
            raise TraceError("append target must be a list variable (from m.new_list())")
        self._emit({"append": {"to": target._ir["var"], "value": _coerce(value)}})

    def returns(self, expr):
        self._emit({"return": _coerce(expr)})

    def when(self, cond):
        """`with m.when(cond): ...` traces the body under a conditional (executed only when cond holds)."""
        return _When(self, cond)


class _Foreach:
    """`with m.foreach(rows, "r", "i") as (r, i): ...` traces the body once into the loop."""

    def __init__(self, m: Mutation, rows: Rows, name: str, index: Optional[str]):
        self.m, self.rows, self.name, self.index = m, rows, name, index

    def __enter__(self):
        self.body: list[dict] = []
        self.m._stack.append(self.body)
        return Doc(self.name, None), (Expr({"var": self.index}) if self.index else None)  # type: ignore[arg-type]

    def __exit__(self, exc_type, exc, tb):
        self.m._stack.pop()
        if exc_type is None:
            loop: dict = {"in": self.rows._name, "as": self.name, "body": self.body}
            if self.index:
                loop["index"] = self.index
            self.m._emit({"foreach": loop})
        return False


class _When:
    def __init__(self, m: Mutation, cond):
        self.m, self.cond = m, cond

    def __enter__(self):
        self.body: list[dict] = []
        self.m._stack.append(self.body)
        return None

    def __exit__(self, exc_type, exc, tb):
        self.m._stack.pop()
        if exc_type is None:
            self.m._emit({"when": {"cond": _coerce(self.cond), "body": self.body}})
        return False


class Program:
    def __init__(self, name: str, ir: dict):
        self.name, self.ir = name, ir

    def __repr__(self):
        return f"<mutation {self.name}>"


_ARG_TYPES = {str: "string", float: "number", int: "number", bool: "boolean"}


def _arg_type(fn_name: str, param: str, ann) -> dict:
    optional = get_origin(ann) in (Union, types.UnionType) and type(None) in get_args(ann)
    base = next((a for a in get_args(ann) if a is not type(None)), ann) if optional else ann
    if base not in _ARG_TYPES:
        raise TraceError(f"{fn_name}({param}): unsupported argument type {ann!r}; use str, float, int, bool or Optional of those")
    return {"type": _ARG_TYPES[base], **({"optional": True} if optional else {})}


def mutation(fn: Callable) -> Program:
    """Trace `fn(m, *args)` once into an IR program. The return value (an expression) becomes `return`.

    Annotated parameters become Convex argument validators (`def add(m, text: str)` -> `v.string()`), so the server
    rejects wrongly typed calls. An unannotated parameter stays `v.any()`."""
    params = list(inspect.signature(fn).parameters)[1:]
    hints = get_type_hints(fn)
    m = Mutation(params)
    result = fn(m, *[Expr({"arg": p}) for p in params])
    if result is not None:
        m.returns(result)
    ir: dict = {"args": params, "body": m._body}
    arg_types = {p: _arg_type(fn.__name__, p, hints[p]) for p in params if p in hints}
    if arg_types:
        ir["arg_types"] = arg_types
    return Program(fn.__name__, ir)
