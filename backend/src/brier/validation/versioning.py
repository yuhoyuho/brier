"""Content-based identities for runs (design decision D-c).

A walk-forward run is identified by (kind, dataset, config_hash, data_hash, code_git_sha), and
its id is derived from that identity, so replaying the same batch reuses the same run.
Hashes never include run-specific paths, wall-clock times or file modification times.
"""

from __future__ import annotations

import hashlib
import os
import json
import subprocess
import uuid
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path

from brier.timeutil import KST

RUN_NAMESPACE = uuid.UUID("6f0c2a52-7c51-4c1e-9a3e-0b8f3d1c2b77")


def _sha256(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(value: object) -> str:
    if isinstance(value, datetime):
        return value.astimezone(KST).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def config_hash(config: dict) -> str:
    return _sha256(json.dumps(config, sort_keys=True, separators=(",", ":"), default=_canonical))


def data_hash(
    rows: Iterable[Iterable[object]], *, calendar_version: str, extra: Iterable[Iterable[object]] = ()
) -> str:
    """Hash of the point-in-time snapshot: one line per row, in a stable order. `extra` holds other
    inputs of the run (known labels, the cutoff itself)."""
    lines = sorted("|".join(_canonical(value) for value in row) for row in [*rows, *extra])
    return _sha256(calendar_version + "\n" + "\n".join(lines))


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, check=True).stdout


def code_git_sha(repo: Path) -> str:
    """HEAD commit; a dirty tree adds a fingerprint of the diff and untracked (non-ignored) files,
    so different uncommitted code never reuses another code state's run."""
    try:
        sha = _git(repo, "rev-parse", "HEAD").decode().strip()
        diff = _git(repo, "diff", "HEAD", "--binary")
        untracked = _git(repo, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
    except (OSError, subprocess.CalledProcessError):
        # Container images carry no .git; the build passes the commit it was built from.
        return os.environ.get("BRIER_CODE_SHA", "").strip() or "unknown"
    untracked = sorted(name for name in untracked if name)
    if not diff and not untracked:
        return sha
    digest = hashlib.sha256(diff)
    for name in untracked:
        path = repo / name.decode()
        digest.update(b"\0" + name + b"\0")
        if path.is_file():
            digest.update(path.read_bytes())
    return f"{sha}-dirty-{digest.hexdigest()[:12]}"


def walkforward_run_id(*, dataset: str, config_hash: str, data_hash: str, code_git_sha: str) -> uuid.UUID:
    return uuid.uuid5(RUN_NAMESPACE, f"walkforward|{dataset}|{config_hash}|{data_hash}|{code_git_sha}")


def is_releasable(code_git_sha: str) -> bool:
    """A public demo run must come from a clean, known commit (40 hex characters)."""
    return len(code_git_sha) == 40 and all(c in "0123456789abcdef" for c in code_git_sha)
