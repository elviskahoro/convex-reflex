"""Single implementation of the test check; exec'd natively (RWX) and in Dagger."""

from __future__ import annotations

import subprocess
import sys


def main(argv: list[str]) -> int:
    return subprocess.call([sys.executable, "-m", "pytest", "-q", *argv])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
