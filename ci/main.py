"""Dagger SDK program (no module). Subcommands mirror ci/run.sh."""

from __future__ import annotations

import sys
from pathlib import Path

import anyio
import dagger
from dagger import dag

ROOT = Path(__file__).resolve().parent.parent
PYTHON_IMAGE = "python:3.12-slim"
UV_IMAGE = "ghcr.io/astral-sh/uv:0.9.0"  # TODO: pin to the exact version used on RWX
EXCLUDE = [".git", ".venv", "**/__pycache__", ".pytest_cache", ".context", "node_modules",
           ".web", "web/.web", "vendors", "research", "ci", ".rwx"]


def _base() -> dagger.Container:
    src = dag.host().directory(str(ROOT), exclude=EXCLUDE)
    return (
        dag.container().from_(PYTHON_IMAGE)
        .with_file("/usr/local/bin/uv", dag.container().from_(UV_IMAGE).file("/uv"))
        .with_env_variable("UV_LINK_MODE", "copy")
        .with_env_variable("UV_PROJECT_ENVIRONMENT", "/opt/venv")
        .with_mounted_cache("/root/.cache/uv", dag.cache_volume("convex-reflex-uv"))
        .with_workdir("/src")
        .with_file("/src/pyproject.toml", src.file("pyproject.toml"))
        .with_file("/src/uv.lock", src.file("uv.lock"))
        .with_exec(["uv", "sync", "--frozen", "--no-install-project", "--group", "dev"])
        .with_directory("/src", src)
    )


async def test(args: list[str]) -> int:
    ctr = _base().with_exec(
        ["/opt/venv/bin/python", "scripts/run_pytest.py", *args],
        expect=dagger.ReturnType.ANY,
    )
    print(await ctr.stdout())
    print(await ctr.stderr(), file=sys.stderr)
    return await ctr.exit_code()


async def main() -> None:
    sub, *rest = sys.argv[1:] or ["all"]
    if rest[:1] == ["--"]:
        rest = rest[1:]
    async with dagger.connection(dagger.Config(log_output=sys.stderr)):
        if sub in ("test", "all"):
            code = await test(rest)
        else:
            raise SystemExit(f"unknown subcommand: {sub}")
    raise SystemExit(code)


anyio.run(main)
