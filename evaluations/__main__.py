"""Executable entry point: always use the isolated project-local test fixture."""

import subprocess
import sys

from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


if __name__ == "__main__":
    # No target URL, production DSN, credential or model parameter is accepted.
    # Dependencies must already be installed; this command never installs them.
    raise SystemExit(subprocess.call(
        [sys.executable, "-m", "pytest", str(ROOT / "tests/test_evals.py"), "-q",
         "--publish-evaluation-report"],
        cwd=ROOT))
