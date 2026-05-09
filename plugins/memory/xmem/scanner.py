"""Workspace deep-scanner for the xmem Hermes plugin.

Mirrors the OpenClaw plugin's scanner contract:
- 4 levels deep
- All relevant file types (code, docs, config, infra)
- Size cap 512 KB per file
- Skip noisy directories (node_modules, .git, dist, .venv, …)
- Triple-ingest target: artifacts + attachments + graph (server-side classifies
  whether to call the LLM-based /v1/capture pipeline)

The scanner runs on a background thread and reports progress via a logger.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Iterable, List, Optional

logger = logging.getLogger(__name__)

# File types we consider for ingest. Order ≈ priority.
RELEVANT_EXTENSIONS = {
    # Docs
    ".md", ".mdx", ".rst", ".txt", ".adoc",
    # Data / config
    ".json", ".yaml", ".yml", ".toml", ".ini", ".env.example", ".cfg",
    # Code
    ".ts", ".tsx", ".js", ".jsx", ".py", ".go", ".rs", ".java", ".kt",
    ".rb", ".php", ".c", ".cpp", ".h", ".hpp", ".cs", ".swift", ".sh",
    ".bash", ".zsh", ".sql", ".graphql", ".proto",
    # Web
    ".html", ".xml", ".svg", ".vue", ".svelte", ".css", ".scss", ".less",
}

SPECIAL_FILENAMES = {
    "Dockerfile", "Makefile", "Caddyfile", "nginx.conf",
    "README", "LICENSE", "CHANGELOG", "AGENTS", "SOUL", "TOOLS",
    "package.json", "tsconfig.json", "pyproject.toml", "requirements.txt",
    "go.mod", "Cargo.toml", "Gemfile", "composer.json", "pom.xml",
    "docker-compose.yml", "docker-compose.yaml",
}

IGNORED_DIRS = {
    "node_modules", ".git", ".hg", ".svn",
    "dist", "build", "out", ".next", ".nuxt",
    "target", "vendor", ".venv", "venv", ".env",
    "__pycache__", ".cache", ".pytest_cache", ".mypy_cache",
    ".idea", ".vscode",
    "secrets", "credentials", ".ssh",
}

DEFAULT_MAX_DEPTH = 4
DEFAULT_MAX_SIZE_BYTES = 512 * 1024  # 512 KB


def _is_relevant(path: Path) -> bool:
    if path.name in SPECIAL_FILENAMES:
        return True
    # Strip versioned prefixes like README.md, README.zh-CN.md
    stem_root = path.name.split(".", 1)[0]
    if stem_root in SPECIAL_FILENAMES:
        return True
    return path.suffix.lower() in RELEVANT_EXTENSIONS


def _classify_kind(path: Path) -> str:
    """Map a path to the artifact kind the xmem server understands."""
    name_lower = path.name.lower()
    if name_lower.startswith("dockerfile") or name_lower in {"docker-compose.yml", "docker-compose.yaml", "nginx.conf", "caddyfile"}:
        return "infra"
    if path.suffix.lower() in {".md", ".mdx", ".rst", ".txt", ".adoc"}:
        return "doc"
    if path.suffix.lower() in {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg"}:
        return "config"
    return "code"


def discover_files(root: Path, *, max_depth: int = DEFAULT_MAX_DEPTH,
                   max_size: int = DEFAULT_MAX_SIZE_BYTES) -> Iterable[Path]:
    """Yield candidate files for ingest under ``root``.

    Walks the tree breadth-first so shallow files (READMEs, root configs)
    surface first.
    """
    if not root.is_dir():
        return

    root_resolved = root.resolve()

    # BFS so root-level docs come first
    queue: List[tuple[Path, int]] = [(root_resolved, 0)]
    while queue:
        cur, depth = queue.pop(0)
        try:
            entries = sorted(cur.iterdir(), key=lambda p: (p.is_dir(), p.name))
        except (PermissionError, OSError) as e:
            logger.debug("cannot iterate %s: %s", cur, e)
            continue

        for entry in entries:
            try:
                if entry.is_symlink():
                    # Don't follow symlinks — avoid loops & escape
                    continue
                if entry.is_dir():
                    if entry.name in IGNORED_DIRS or entry.name.startswith("."):
                        continue
                    if depth + 1 <= max_depth:
                        queue.append((entry, depth + 1))
                    continue
                if not entry.is_file():
                    continue
                if not _is_relevant(entry):
                    continue
                try:
                    size = entry.stat().st_size
                except OSError:
                    continue
                if size == 0 or size > max_size:
                    continue
                yield entry
            except OSError:
                continue


def read_text_safe(path: Path, *, max_bytes: int = DEFAULT_MAX_SIZE_BYTES) -> Optional[str]:
    try:
        with path.open("rb") as f:
            raw = f.read(max_bytes + 1)
    except OSError as e:
        logger.debug("cannot read %s: %s", path, e)
        return None
    if len(raw) > max_bytes:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # Likely binary or unsupported encoding — skip
        return None


def relative_to_root(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def classify_kind(path: Path) -> str:
    """Public alias for ``_classify_kind`` so the provider can label artifacts."""
    return _classify_kind(path)


def workspace_root(env_value: Optional[str] = None) -> Path:
    """Resolve the workspace root with sensible Hermes defaults.

    Resolution order:
      1. Explicit ``XMEM_WORKSPACE`` env var
      2. ``HERMES_HOME`` env var
      3. ``$HOME/.hermes``
      4. Current working directory (last resort)
    """
    if env_value:
        return Path(os.path.expanduser(env_value))
    hermes_home = os.environ.get("HERMES_HOME")
    if hermes_home:
        return Path(hermes_home)
    home = Path.home() / ".hermes"
    if home.is_dir():
        return home
    return Path.cwd()
