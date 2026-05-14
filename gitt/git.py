"""Thin git subprocess wrappers."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass, field


@dataclass
class Commit:
    sha: str
    short_sha: str
    parents: list[str]
    author: str
    date: str
    refs: str
    subject: str
    graph: str = ""  # graph prefix from `git log --graph`


def _run(args: list[str], cwd: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
    )


# Use bytes that are extremely unlikely to appear in author/subject/refs.
_REC = "\x01"  # marks start of commit metadata after graph prefix
_SEP = "\x1f"  # field separator inside record


def get_log(
    revs: list[str],
    *,
    cwd: str | None = None,
    max_count: int | None = None,
    grep: str | None = None,
    pickaxe: str | None = None,
) -> list[Commit]:
    fmt = f"format:{_REC}%H{_SEP}%h{_SEP}%P{_SEP}%an{_SEP}%ad{_SEP}%D{_SEP}%s"
    cmd = [
        "log",
        "--graph",
        "--topo-order",
        "--date=short",
        f"--pretty={fmt}",
    ]
    if max_count is not None:
        cmd.append(f"--max-count={max_count}")
    if grep:
        cmd.append(f"--grep={grep}")
    if pickaxe:
        cmd.append(f"-S{pickaxe}")
    cmd.extend(revs)
    result = _run(cmd, cwd=cwd)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "git log failed")

    commits: list[Commit] = []
    for raw_line in result.stdout.splitlines():
        if _REC not in raw_line:
            continue  # connector-only line in the graph
        prefix, rest = raw_line.split(_REC, 1)
        fields = rest.split(_SEP)
        if len(fields) < 7:
            continue
        sha, short, parents, author, date, refs, subject = fields[:7]
        commits.append(
            Commit(
                sha=sha,
                short_sha=short,
                parents=parents.split() if parents else [],
                author=author,
                date=date,
                refs=refs,
                subject=subject,
                graph=prefix,
            )
        )
    return commits


def get_files(sha: str, *, cwd: str | None = None) -> list[tuple[str, str]]:
    """Return [(status, path), ...] for a commit."""
    result = _run(
        ["show", "--name-status", "--format=", "-m", "--first-parent", sha],
        cwd=cwd,
    )
    files: list[tuple[str, str]] = []
    seen = set()
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status = parts[0]
        path = parts[-1]
        if path in seen:
            continue
        seen.add(path)
        files.append((status, path))
    return files


def get_diff(sha: str, *, cwd: str | None = None) -> str:
    result = _run(
        ["show", "--format=fuller", "--patch", "-m", "--first-parent", sha],
        cwd=cwd,
    )
    return result.stdout


def repo_toplevel(cwd: str | None = None) -> str | None:
    result = _run(["rev-parse", "--show-toplevel"], cwd=cwd)
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None
