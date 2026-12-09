"""A sandboxed view of the repository the agent is allowed to touch.

Every file path the model sends goes through `Workspace.resolve`, so the agent
cannot read or write outside the project root, follow a symlink out of it, or
touch secrets and VCS internals. Protected globs (for example the test files in
the benchmark) are readable but not writable.
"""

from __future__ import annotations

import difflib
import fnmatch
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

# Never shown to, or written by, the agent.
HIDDEN_GLOBS = (
    ".git", ".git/*", ".env", ".env.*", "*.pem", "*.key", "id_rsa*",
    "__pycache__", "__pycache__/*", "*/__pycache__/*", "*/__pycache__",
    ".pytest_cache", ".pytest_cache/*", "*/.pytest_cache/*",
    ".venv", ".venv/*", "node_modules", "node_modules/*",
)

MAX_FILE_BYTES = 200_000


class WorkspaceError(Exception):
    """Raised when the agent asks for something outside its sandbox."""


def _match(rel: str, globs: tuple[str, ...] | list[str]) -> bool:
    parts = rel.split("/")
    for g in globs:
        if fnmatch.fnmatch(rel, g):
            return True
        # a glob without a slash also matches any single path component
        if "/" not in g and any(fnmatch.fnmatch(p, g) for p in parts):
            return True
    return False


@dataclass
class Workspace:
    root: Path
    protected_globs: list[str] = field(default_factory=list)
    _snapshot: dict[str, str] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root).resolve()
        if not self.root.is_dir():
            raise WorkspaceError(f"workspace root does not exist: {self.root}")
        self._snapshot = self._read_all()

    # ---- path safety -------------------------------------------------------
    def rel(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def resolve(self, path: str, *, for_write: bool = False) -> Path:
        if not isinstance(path, str) or not path.strip():
            raise WorkspaceError("path must be a non-empty string")
        candidate = (self.root / path).resolve()
        try:
            rel = candidate.relative_to(self.root).as_posix()
        except ValueError:
            raise WorkspaceError(f"'{path}' is outside the workspace") from None
        if rel != "." and _match(rel, HIDDEN_GLOBS):
            raise WorkspaceError(f"'{path}' is not accessible")
        if for_write and _match(rel, self.protected_globs):
            raise WorkspaceError(f"'{path}' is protected and cannot be modified")
        return candidate

    # ---- listing -----------------------------------------------------------
    def iter_files(self, sub: str = "."):
        base = self.resolve(sub)
        if base.is_file():
            yield base
            return
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = self.rel(p)
            if _match(rel, HIDDEN_GLOBS):
                continue
            yield p

    # ---- change tracking ---------------------------------------------------
    def _read_all(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for p in self.iter_files():
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
            try:
                out[self.rel(p)] = p.read_text()
            except UnicodeDecodeError:
                continue
        return out

    def diff(self) -> str:
        """Unified diff of everything changed since the workspace was opened."""
        now = self._read_all()
        chunks: list[str] = []
        for name in sorted(set(self._snapshot) | set(now)):
            a, b = self._snapshot.get(name), now.get(name)
            if a == b:
                continue
            chunks.extend(
                difflib.unified_diff(
                    (a or "").splitlines(keepends=True),
                    (b or "").splitlines(keepends=True),
                    fromfile=f"a/{name}" if a is not None else "/dev/null",
                    tofile=f"b/{name}" if b is not None else "/dev/null",
                )
            )
        return "".join(chunks)

    def protected_fingerprint(self) -> str:
        """Hash of every protected file, used to prove tests were not edited."""
        h = hashlib.sha256()
        for p in self.iter_files():
            rel = self.rel(p)
            if _match(rel, self.protected_globs):
                h.update(rel.encode())
                h.update(p.read_bytes())
        return h.hexdigest()
