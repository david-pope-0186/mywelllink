"""Run the web API on this PC.

Usage:
    python -m scripts.serve                 # http://127.0.0.1:8000  (API docs at /docs)
    python -m scripts.serve --port 8080
    python -m scripts.serve --reload        # restart when code changes (development)

Only this PC can reach it (127.0.0.1). Stop it with Ctrl+C; pending activity rows are
saved before it exits. Close data/activity.xlsx in Excel while the app runs.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]


def main(argv: list[str] | None = None) -> int:
    import uvicorn

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--reload", action="store_true", help="restart when code changes")
    ap.add_argument("--root", help="use the config/ and data/ of another folder (e.g. a test copy)")
    args = ap.parse_args(argv)
    if args.root:
        import os

        os.environ["LLH_ROOT"] = str(Path(args.root).resolve())
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run("app.main:create_app", factory=True, host="127.0.0.1", port=args.port,
                reload=args.reload, reload_dirs=[str(ROOT / "backend")] if args.reload else None,
                app_dir=str(ROOT / "backend"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
