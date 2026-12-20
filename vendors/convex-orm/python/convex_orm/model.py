"""User-facing layer (decisions in API.md): pydantic `Table` models, dataframe-style verbs, typed ids, `require` errors.

    class Task(Table):
        text: str
        owner: Optional[str] = None
        done: Optional[bool] = None
        by_owner = Index("owner")
        open_per_owner = Aggregate(count, group_by="owner", where=_.done == False)

    @mutation
    def toggle(id: Id[Task]):
        Task.get(id).update(done=~_.done.coalesce(False))

    @query
    def mine(owner: str):
        return Task.where(owner=owner).limit(50)

The verbs trace once into the IR (via the internal builder in `__init__`). `_` is the row being updated. Reads are
index ranges chosen by inference (shortest covering index; error naming the `Index(...)` to add). Nothing here
falls back to a scan.
"""
from __future__ import annotations

import contextvars
import re
import types
from typing import Any, Callable, Optional, Union, get_args, get_origin, get_type_hints

from pydantic import BaseModel, ConfigDict, Field

from .errors import Require
from . import Doc, Expr, Index, Mutation, Program, Rows, TraceError, _FIELD_TYPES, _check_field_name, _coerce

_current: contextvars.ContextVar[Optional["_Trace"]] = contextvars.ContextVar("convex_orm_trace", default=None)


class _Trace:
    def __init__(self, m: Mutation):
        self.m = m
        self.plan: list[dict] = []
        self.auth = False   # set by viewer() or auth=True: the generated function requires a signed-in caller


def viewer() -> Expr:
    """The caller's identity subject (the signed-in user id from the verified JWT), usable in any traced expression.

    It is never a client argument: the generated function derives it from `ctx.auth` and rejects unauthenticated
    callers with `unauthenticated`. Using it marks the program as requiring auth."""
    _trace().auth = True
    return Expr({"arg": "_viewer"})


def _trace() -> _Trace:
    t = _current.get()
    if t is None:
        raise TraceError("verbs (get/insert/where/update/delete/require) can only be used inside @mutation / @query functions")
    return t


def _table_name(cls: type) -> str:
    return cls.__dict__.get("__table__") or cls.__name__.lower() + "s"


# ---------------------------------------------------------------- ids, errors, placeholders

class Id(str):
    """`Id[Task]`: a string id of a Task document (generated args use `v.id("tasks")`). A plain `str` at runtime."""
    table: str = ""

    def __class_getitem__(cls, t: Any):
        name = t if isinstance(t, str) else _table_name(t)
        if isinstance(t, str) and not t.endswith("s"):
            name = t.lower() + "s"
        return type(f"Id[{name}]", (cls,), {"table": name})

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        from pydantic_core import core_schema
        return core_schema.no_info_after_validator_function(cls, core_schema.str_schema())


def require(cond: Any, error: Union[str, type]) -> None:
    code = error.code if isinstance(error, type) and issubclass(error, Require) else error
    if not isinstance(code, str) or not code:
        raise TraceError("require(cond, ErrorClass or 'code')")
    _trace().m.require(cond, code)


class _RowProxy:
    """`_`: the row being updated. `_.done` is that row's `done` field (substituted when the update is built)."""

    def __getattr__(self, name: str) -> Expr:
        if name.startswith("__"):
            raise AttributeError(name)
        return Expr({"field": {"of": "$row", "name": name}})


_ = _RowProxy()


def _sub_row(ir: Any, name: str) -> Any:
    if isinstance(ir, dict):
        return {k: (name if (k == "of" and v == "$row") else _sub_row(v, name)) for k, v in ir.items()}
    if isinstance(ir, list):
        return [_sub_row(x, name) for x in ir]
    return ir


def _bind(v: Any, name: str) -> Any:
    return Expr(_sub_row(v._ir, name)) if isinstance(v, Expr) else v


# ---------------------------------------------------------------- aggregates

count = "count"
sum_ = "sum"


class Aggregate:
    """Maintained aggregate, declared like an index: `Aggregate(count, group_by="owner", where=_.done == False)` or
    `Aggregate(sum_, group_by="owner", field="points")`. Kept exact inside every write transaction (core/aggregates.mojo)."""

    def __init__(self, kind: str, *, group_by: str, field: Optional[str] = None, where: Optional[Expr] = None):
        if kind not in (count, sum_):
            raise TraceError("Aggregate kind must be count or sum_")
        if kind == sum_ and not field:
            raise TraceError("a sum aggregate needs field=")
        self.kind, self.group_by, self.field, self.where = kind, group_by, field, where
        self.name = ""
        self.table: Optional[type] = None

    def __set_name__(self, owner: type, name: str) -> None:
        self.name, self.table = name, owner

    def get(self, key: Any) -> Expr:
        """Maintained value for one group (0 when the group has no counter). One read of at most 2 documents."""
        m = _trace().m
        stub = types.SimpleNamespace(__table__="agg_" + self.name)
        rows = m.read(stub).index("by_key").eq(key).take(1)
        _trace().plan.append({"table": stub.__table__, "index": "by_key", "eq": ["key"], "limit": 1, "max_reads": 2})
        return Expr({"op": "first_field", "args": [{"var": rows._name}, {"lit": "n"}]}).coalesce(0)

    def to_ir(self) -> dict:
        d: dict = {"kind": self.kind, "group_by": self.group_by}
        if self.field:
            d["field"] = self.field
        if self.where is not None:
            d["where"] = _sub_row(self.where._ir, "row")
        return d


# ---------------------------------------------------------------- table model

class Table(BaseModel):
    """One class per Convex table. Unset field = absent, `None` = null (pydantic `model_fields_set`)."""
    model_config = ConfigDict(ignored_types=(Index, Aggregate), populate_by_name=True)
    id: str = Field(alias="_id")
    creation_time: float = Field(alias="_creationTime")

    @classmethod
    def __pydantic_init_subclass__(cls, **kw: Any) -> None:
        super().__pydantic_init_subclass__(**kw)
        cls.__table__ = _table_name(cls)
        cls.__indexes__ = {k: v.fields for k, v in cls.__dict__.items() if isinstance(v, Index)}
        cls.__aggregates__ = {k: v for k, v in cls.__dict__.items() if isinstance(v, Aggregate)}

    # ---- verbs
    @classmethod
    def get(cls, id: Any) -> "RowRef":
        m = _trace().m
        return RowRef(m.get(cls, id)._name, cls)

    @classmethod
    def insert(cls, **fields: Any) -> "RowRef":
        m = _trace().m
        return RowRef(m.insert(cls, **fields)._name, cls)

    @classmethod
    def where(cls, **eq: Any) -> "Query":
        return Query(cls, eq)


class RowRef(Doc):
    """A traced document binding (a snapshot, as in Convex). `.update(...)`, `.delete()`, field access, `.id`."""

    def __init__(self, name: str, table: type):
        super().__init__(name, table)

    @property
    def id(self) -> Expr:
        return Expr({"op": "id_of", "args": [{"var": self._name}]})

    def update(self, **fields: Any) -> "RowRef":
        _trace().m.patch(self, **{k: _bind(v, self._name) for k, v in fields.items()})
        return self

    def delete(self) -> None:
        _trace().m.delete(self)


# ---------------------------------------------------------------- reads: where / order_by / limit

class Query:
    def __init__(self, table: type, eq: dict):
        self.table, self.eq, self._desc = table, eq, False
        self._order: Optional[str] = None

    def order_by(self, field: str) -> "Query":
        if field not in ("creation_time", "-creation_time"):
            raise TraceError("order_by supports creation_time / -creation_time; other orders come from the index you filter on")
        self._order, self._desc = field, field.startswith("-")
        return self

    def _choose_index(self) -> tuple[str, list[str]]:
        table, fields = self.table, list(self.eq)
        if not fields:
            return "by_creation_time", []
        indexes: dict = table.__indexes__
        cands = [(name, f) for name, f in indexes.items() if len(f) >= len(fields) and set(f[: len(fields)]) == set(fields)]
        if not cands:
            want = ", ".join(repr(f) for f in fields)
            raise TraceError(f"no index serves {table.__name__}.where({', '.join(fields)}): add `Index({want})` to {table.__name__}")
        cands.sort(key=lambda c: len(c[1]))   # shortest covering index; ties keep declaration order (stable sort)
        if self._order and len(cands[0][1]) != len(fields):
            raise TraceError(f"order_by({self._order!r}) needs an index on exactly {fields}; add `Index({', '.join(repr(f) for f in fields)})`")
        return cands[0][0], list(cands[0][1][: len(fields)])

    def limit(self, n: int) -> "BoundRows":
        if not isinstance(n, int) or n < 1:
            raise TraceError("limit(n) needs a positive integer: every read is bounded")
        t = _trace()
        index, order = self._choose_index()
        rb = t.m.read(self.table).index(index).eq(*[self.eq[f] for f in order]).desc(self._desc)
        rows = rb.take(n)
        t.plan.append({"table": self.table.__table__, "index": index, "eq": order, "desc": self._desc, "limit": n, "max_reads": n + 1})
        return BoundRows(rows._name, self.table)


class BoundRows(Rows):
    """The result of `.limit(n)`: a bounded read. `.update(...)` / `.delete()` apply to every row; `.has_more` says whether more matched."""

    def __init__(self, name: str, table: type):
        super().__init__(name)
        self._table = table

    def update(self, **fields: Any) -> "BoundRows":
        m = _trace().m
        rname = m._fresh("r")
        with m.foreach(self, rname) as (row, _i):
            m.patch(row, **{k: _bind(v, rname) for k, v in fields.items()})
        return self

    def delete(self) -> "BoundRows":
        m = _trace().m
        rname = m._fresh("r")
        with m.foreach(self, rname) as (row, _i):
            m.delete(row)
        return self


# ---------------------------------------------------------------- programs

def _arg_type(fn: str, param: str, ann: Any) -> dict:
    optional = get_origin(ann) in (Union, types.UnionType) and type(None) in get_args(ann)
    base = next((a for a in get_args(ann) if a is not type(None)), ann) if optional else ann
    if isinstance(base, type) and issubclass(base, Id):
        d: dict = {"type": "id", "table": base.table}
    elif base in _FIELD_TYPES:
        d = {"type": _FIELD_TYPES[base]}
    else:
        raise TraceError(f"{fn}({param}): unsupported argument type {ann!r}; use str, float, int, bool, Id[Table] or Optional of those")
    if optional:
        d["optional"] = True
    return d


def _writes(stmts: list) -> bool:
    return any(k in s for s in stmts for k in ("insert", "patch", "delete", "upsert", "get_or_insert")) or any(
        "foreach" in s and _writes(s["foreach"]["body"]) for s in stmts)


class ModelProgram(Program):
    def __init__(self, name: str, ir: dict, plan: list):
        super().__init__(name, ir)
        self.plan = plan

    def explain(self) -> dict:
        """The IR and the index chosen for every read, with the read bound of each (`limit + 1`)."""
        return {"program": self.name, "reads": self.plan, "ir": self.ir}


def _trace_fn(fn: Callable, read_only: bool, internal: bool = True, auth: bool = False) -> ModelProgram:
    import inspect
    params = list(inspect.signature(fn).parameters)
    hints = get_type_hints(fn)
    tr = _Trace(Mutation(params))
    token = _current.set(tr)
    try:
        result = fn(*[Expr({"arg": p}) for p in params])
        if result is not None:
            tr.m.returns(result)
    finally:
        _current.reset(token)
    ir: dict = {"args": params, "body": tr.m._body}
    if auth or tr.auth:
        ir["auth"] = True   # emitted as an identity check; `viewer()` reads the subject (see core/emit.mojo)
    if internal:
        ir["internal"] = True   # internalMutation/internalQuery: only reachable with the admin key (API.md G)
    arg_types = {p: _arg_type(fn.__name__, p, hints[p]) for p in params if p in hints}
    if arg_types:
        ir["arg_types"] = arg_types
    if read_only and _writes(tr.m._body):
        raise TraceError(f"@query {fn.__name__} writes; use @mutation")
    return ModelProgram(fn.__name__, ir, tr.plan)


def mutation(fn: Optional[Callable] = None, *, public: bool = False, auth: bool = False):
    """Trace `fn(*args)` once into an IR program. Programs that never write are emitted as Convex queries.
    Internal by default (call with the admin key); `@mutation(public=True)` exposes it to any client."""
    if fn is None:
        return lambda f: _trace_fn(f, read_only=False, internal=not public, auth=auth)
    return _trace_fn(fn, read_only=False, internal=not public, auth=auth)


def query(fn: Optional[Callable] = None, *, public: bool = False, auth: bool = False):
    """Like `mutation`, but fails at decoration time if the function writes."""
    if fn is None:
        return lambda f: _trace_fn(f, read_only=True, internal=not public, auth=auth)
    return _trace_fn(fn, read_only=True, internal=not public, auth=auth)


# ---------------------------------------------------------------- schema

def schema_ir(*tables: type) -> dict:
    """Index, field-type and aggregate description (`expand` then adds the hidden counter tables)."""
    out = {}
    for t in tables:
        hints = get_type_hints(t)
        fields = {}
        for name in t.model_fields:
            if name in ("id", "creation_time"):
                continue
            _check_field_name(t.__table__, name)
            ann = hints[name]
            optional = get_origin(ann) in (Union, types.UnionType) and type(None) in get_args(ann)
            base = next((a for a in get_args(ann) if a is not type(None)), ann) if optional else ann
            if base not in _FIELD_TYPES:
                raise TraceError(f"{t.__name__}.{name}: unsupported field type {ann!r}")
            fields[name] = {"type": _FIELD_TYPES[base], **({"optional": True} if optional else {})}
        entry: dict = {"indexes": {"by_creation_time": ["_creationTime"], **t.__indexes__}, "fields": fields}
        if t.__aggregates__:
            entry["aggregates"] = {k: v.to_ir() for k, v in t.__aggregates__.items()}
        out[t.__table__] = entry
    return {"tables": out}


_VALIDATORS = {str: "v.string()", float: "v.number()", int: "v.number()", bool: "v.boolean()"}


def schema_ts(*tables: type) -> str:
    """convex/schema.ts for model tables, including the hidden `agg_<name>` counter tables."""
    out = ['import { defineSchema, defineTable } from "convex/server";', 'import { v } from "convex/values";', "", "export default defineSchema({"]
    for t in tables:
        hints = get_type_hints(t)
        fields, vals = [], {}
        for name in t.model_fields:
            if name in ("id", "creation_time"):
                continue
            _check_field_name(t.__table__, name)
            ann = hints[name]
            optional = get_origin(ann) in (Union, types.UnionType) and type(None) in get_args(ann)
            base = next((a for a in get_args(ann) if a is not type(None)), ann) if optional else ann
            if base not in _VALIDATORS:
                raise TraceError(f"{t.__name__}.{name}: unsupported field type {ann!r}")
            vals[name] = _VALIDATORS[base]
            fields.append(f"    {name}: " + (f"v.optional({_VALIDATORS[base]})" if optional else _VALIDATORS[base]) + ",")
        idx = "".join(f'.index("{n}", {list(fs)!r})'.replace("'", '"') for n, fs in t.__indexes__.items())
        out.append(f"  {t.__table__}: defineTable({{\n" + "\n".join(fields) + f"\n  }}){idx},")
        for a in t.__aggregates__.values():
            out.append(f'  agg_{a.name}: defineTable({{\n    key: {vals[a.group_by]},\n    n: v.number(),\n  }}).index("by_key", ["key"]),')
    out.append("});")
    return "\n".join(out) + "\n"
