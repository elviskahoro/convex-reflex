"""Make the vendored convex-orm package (vendors/convex-orm/python) importable as `convex_orm`."""

import sys
from pathlib import Path

_ORM = Path(__file__).resolve().parent.parent / "vendors" / "convex-orm" / "python"
if str(_ORM) not in sys.path:
    sys.path.insert(0, str(_ORM))
