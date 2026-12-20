"""Code generation: Python programs and tables -> Convex TypeScript (`schema.ts`, `generated.ts`, `_rt.ts`).

    python -m convex_orm.codegen --module web.tasks_model --out convex --bridge ../convex-orm/core

Collects every `Table` subclass and every traced `Program` defined in the module. The TS emitter lives in the Mojo
core, so `--bridge` must point at a directory containing the built `convexcore` extension module
(`mojo build bridge.mojo --emit shared-lib -o convexcore.so`; see ../core/run_bridge.sh). Generated files are meant to
be committed; CI can re-run this and fail on a diff.
"""
from __future__ import annotations

import argparse
import importlib
import os
import shutil
import sys

from . import Program, Table, schema_ir, schema_ts
from . import model as _model


def collect(module) -> tuple[list[type], dict[str, dict]]:
    """Tables from either layer: draft `convex_orm.Table` or pydantic `convex_orm.model.Table`."""
    bases = (Table, _model.Table)
    tables = [v for v in vars(module).values() if isinstance(v, type) and issubclass(v, bases) and v not in bases and v.__module__ == module.__name__]
    programs = {v.name: v.ir for v in vars(module).values() if isinstance(v, Program)}
    if not programs:
        raise SystemExit(f"{module.__name__}: no @mutation programs found")
    return tables, programs


def generate(module, out: str, bridge: str) -> list[str]:
    sys.path.insert(0, bridge)
    import convexcore  # type: ignore[import-not-found]  # built Mojo extension

    tables, programs = collect(module)
    os.makedirs(out, exist_ok=True)
    written = []
    if tables and issubclass(tables[0], _model.Table):
        schema, sir = _model.schema_ts(*tables), _model.schema_ir(*tables)
        expanded = convexcore.expand(programs, sir)   # maintained aggregates: deltas injected, hidden tables added
        programs, sir = expanded["programs"], expanded["schema"]
    else:
        schema, sir = schema_ts(*tables), schema_ir(*tables)
    for name, text in (
        ("schema.ts", schema),
        ("generated.ts", convexcore.emit_module(programs, sir)),
    ):
        with open(os.path.join(out, name), "w") as f:
            f.write(text)
        written.append(name)
    shutil.copyfile(os.path.join(os.path.dirname(__file__), "rt.ts"), os.path.join(out, "_rt.ts"))
    written.append("_rt.ts")
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--module", required=True, help="module defining Table subclasses and programs, e.g. web.tasks_model")
    ap.add_argument("--out", default="convex", help="Convex functions directory")
    ap.add_argument("--bridge", required=True, help="directory containing the built convexcore extension")
    a = ap.parse_args()
    sys.path.insert(0, os.getcwd())
    written = generate(importlib.import_module(a.module), a.out, os.path.abspath(a.bridge))
    print("wrote " + ", ".join(os.path.join(a.out, w) for w in written))


if __name__ == "__main__":
    main()
