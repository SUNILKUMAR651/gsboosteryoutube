"""CLI worker entrypoint to execute a lecture processing job in an isolated worker process."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.worker.pipeline import run_lecture_pipeline


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m services.worker.cli <job_id>", file=sys.stderr)
        sys.exit(2)
    result = run_lecture_pipeline(sys.argv[1])
    print(result)
