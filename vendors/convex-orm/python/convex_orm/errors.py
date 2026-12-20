"""`require` failures. `class OutOfStock(Require): code = "out_of_stock"`; the generated TS throws `require:<code>`
and the runtime raises the matching class (or a bare `Require` carrying the code when none is declared)."""
import re
from typing import ClassVar


class Require(Exception):
    code: ClassVar[str] = ""
    registry: ClassVar[dict] = {}

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        if "code" not in cls.__dict__:
            cls.code = re.sub(r"(?<!^)(?=[A-Z])", "_", cls.__name__).lower()
        Require.registry[cls.code] = cls


class Unauthenticated(Exception):
    """The generated function requires a signed-in caller (`viewer()` / `auth=True`) and none was verified."""


_PAT = re.compile(r"require:([A-Za-z0-9_]+)")


def translate(exc: BaseException) -> BaseException:
    """Map a Convex server error from a failed `require` to its Require class; anything else is returned unchanged."""
    if "unauthenticated" in str(exc) and "require:" not in str(exc):
        return Unauthenticated("unauthenticated")
    m = _PAT.search(str(exc))
    if not m:
        return exc
    code = m.group(1)
    cls = Require.registry.get(code)
    if cls is not None:
        return cls(code)
    e = Require(code)
    return e
