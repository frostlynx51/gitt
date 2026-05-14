"""gitt entry point."""
from __future__ import annotations

import argparse
import sys

from .app import GittApp
from . import git as gitlib


def main() -> None:
    p = argparse.ArgumentParser(
        prog="gitt",
        description="Three-pane TUI git history viewer (commits + files + diff)",
    )
    p.add_argument(
        "revs",
        nargs="*",
        default=["HEAD"],
        help="Branches/tags/commits to trace history from (multiple → unified DAG). "
             "Default: HEAD",
    )
    p.add_argument(
        "-C", "--cwd",
        default=None,
        help="Run git as if started in this directory",
    )
    args = p.parse_args()

    if gitlib.repo_toplevel(cwd=args.cwd) is None:
        print("gitt: not inside a git repository", file=sys.stderr)
        sys.exit(2)

    app = GittApp(revs=args.revs, cwd=args.cwd)
    app.run()


if __name__ == "__main__":
    main()
