from __future__ import annotations

import argparse
import csv
import fnmatch
import io
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import time
from collections import defaultdict
from contextlib import nullcontext, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Configuration Constants
# ---------------------------------------------------------------------------

TIER_INFO = {
    1: {
        "code": "T1",
        "name": "Safe / Auto-Regenerated",
        "risk": "Very Low Risk",
        "guidance": "Safe to delete immediately without backup.",
    },
    2: {
        "code": "T2",
        "name": "Reproducible Dependencies & Build Outputs",
        "risk": "Low Risk",
        "guidance": "Safe to remove for inactive projects once lockfiles/manifests are confirmed.",
    },
    3: {
        "code": "T3",
        "name": "Large Re-Downloadable Assets & Inactive App State",
        "risk": "Medium Risk",
        "guidance": "Inspect before removal; check for custom weights, chat history, or config.",
    },
    4: {
        "code": "T4",
        "name": "Stateful, Active, or Potentially Irreplaceable Data",
        "risk": "High Risk",
        "guidance": "Do NOT prune blindly. Inspect/back up first and remove only confirmed targets.",
    },
}

# Directory name -> (category, default_tier)
DIRECTORIES = {
    "node_modules": ("Node dependencies", 2),
    "__pycache__": ("Python bytecode", 1),
    ".pytest_cache": ("Pytest cache", 1),
    ".mypy_cache": ("Mypy cache", 1),
    ".ruff_cache": ("Ruff cache", 1),
    ".tox": ("Tox environments", 2),
    ".nox": ("Nox environments", 2),
    ".vite": ("Vite cache", 1),
    ".next": ("Next.js build", 1),
    ".nuxt": ("Nuxt build", 1),
    ".turbo": ("Turborepo cache", 1),
    ".parcel-cache": ("Parcel cache", 1),
    ".svelte-kit": ("SvelteKit build", 1),
    ".gradle": ("Gradle cache", 1),
    ".terraform": ("Terraform providers", 2),
    ".clangd": ("Clangd index cache", 1),
}

OPTIONAL_DIRECTORIES = {
    "dist": ("Distribution output", 2),
    "build": ("Build output", 2),
    "htmlcov": ("Coverage report", 1),
}

MODEL_EXTENSIONS = {
    ".gguf": "LLM model (GGUF)",
    ".ggml": "LLM model (GGML)",
    ".safetensors": "LLM model (Safetensors)",
    ".llamafile": "LLM model (Llamafile)",
    ".onnx": "ML model (ONNX)",
}

CONTEXTUAL_MODEL_EXTENSIONS = {
    ".pt": "ML model (PyTorch)",
    ".pth": "ML model (PyTorch)",
    ".ckpt": "ML model (Checkpoint)",
    ".bin": "ML model (Binary weights)",
}

MODEL_PATH_HINTS = (
    "huggingface",
    "ollama",
    "lmstudio",
    "lm-studio",
    "torch",
    "comfyui",
    "comfy",
    "vllm",
    "llama",
    "whisper",
    "fastembed",
    "gpt4all",
    "nomic",
    "checkpoint",
    "models",
)

DEFAULT_MODEL_LOCATIONS = [
    ("~/.cache/huggingface", True),
    ("~/.cache/lm-studio", True),
    ("~/.cache/gpt4all", True),
    ("~/.cache/ollama", True),
    ("~/.cache/vllm", True),
    ("~/.cache/whisper", True),
    ("~/.cache/fastembed", True),
    ("~/.cache/torch/hub", True),
    ("~/.ollama", True),
    ("~/.lmstudio", True),
    ("~/.local/share/ollama", True),
    ("~/.local/share/nomic.ai", True),
    ("~/ComfyUI/models", True),
    ("~/Downloads", True),
    ("~/models", True),
    ("~/projects", False),
    ("/usr/share/ollama", True),
    ("/var/lib/ollama", True),
    ("/opt", True),
    ("/srv", True),
]

# (path, category, tier, cleanup_hint)
DEFAULT_CACHE_LOCATIONS = [
    ("~/.cache/pip", "Pip cache", 1, "pip cache purge"),
    ("~/.cache/uv", "uv cache", 1, "uv cache clean"),
    ("~/.cache/pnpm", "pnpm cache", 1, "pnpm store prune"),
    ("~/.local/share/pnpm/store", "pnpm store", 1, "pnpm store prune"),
    ("~/.npm/_cacache", "npm cache", 1, "npm cache clean --force"),
    ("~/.npm/_npx", "npx runner cache", 1, "rm -rf ~/.npm/_npx"),
    ("~/.cache/yarn", "Yarn cache", 1, "yarn cache clean"),
    ("~/.cache/ms-playwright", "Playwright browsers", 1, "rm -rf ~/.cache/ms-playwright"),
    ("~/.cache/playwright", "Playwright cache", 1, "rm -rf ~/.cache/playwright"),
    ("~/.cache/puppeteer", "Puppeteer browsers", 1, "rm -rf ~/.cache/puppeteer"),
    ("~/.cache/torch", "PyTorch cache", 1, "rm -rf ~/.cache/torch"),
    ("~/.cache/pre-commit", "pre-commit cache", 1, "pre-commit clean"),
    ("~/.cargo/registry/cache", "Cargo registry cache", 1, "rm -rf ~/.cargo/registry/cache"),
    ("~/.cargo/registry/src", "Cargo registry sources", 1, "rm -rf ~/.cargo/registry/src"),
    ("~/.cache/go-build", "Go build cache", 1, "go clean -cache"),
    ("~/go/pkg/mod", "Go module cache", 2, "go clean -modcache"),
    ("~/.gradle/caches", "Gradle global cache", 1, "rm -rf ~/.gradle/caches"),
    ("~/.m2/repository", "Maven repository", 2, "rm -rf ~/.m2/repository"),
    ("~/.cache/clangd", "Clangd index cache", 1, "rm -rf ~/.cache/clangd"),
    ("~/.cache/clip", "CLIP model cache", 3, "rm -rf ~/.cache/clip"),
    ("~/.cache/whisper", "Whisper model cache", 3, "rm -rf ~/.cache/whisper"),
]

SKIP = {
    ".git",
    ".svn",
    ".hg",
    ".locks",
    "Trash",
}

IGNORED_PATHS = {
    Path(p).expanduser().resolve()
    for p in (
        "~/Applications",
        "~/snap",
        "~/.vscode",
        "~/.antigravity-ide",
        "~/.agents",
        "~/.gemini",
        "~/.codex",
        "~/.local/lib",
        "~/.local/npm-global",
        "~/.local/share/Trash",
        "~/.local/share/uv",
        "~/.local/share/pnpm",
        "~/.local/share/liferea",
        "~/.local/share/nautilus-python",
        "~/.cache/uv",
        "~/.cache/pnpm",
        "~/.cache/node",
        "~/.cache/typescript",
    )
}

DOCKER_MODEL_KEYWORDS = (
    "ollama",
    "open-webui",
    "open_webui",
    "webui",
    "huggingface",
    "hf_cache",
    "hf-cache",
    "localai",
    "llama",
    "vllm",
    "comfy",
    "whisper",
    "lmstudio",
    "lm-studio",
    "fastembed",
    "model",
)

DOCKER_DB_KEYWORDS = (
    "postgres",
    "pgdata",
    "pg_data",
    "mysql",
    "mariadb",
    "mongo",
    "redis",
    "valkey",
    "sqlite",
    "cockroach",
    "clickhouse",
    "influx",
    "timescale",
    "neo4j",
    "cassandra",
    "elastic",
    "opensearch",
    "qdrant",
    "chroma",
    "milvus",
    "weaviate",
    "database",
)

DOCKER_DB_WORD_RE = re.compile(r"(?:^|[-_./])db(?:$|[-_./])", re.IGNORECASE)

REPRODUCIBILITY_MANIFESTS = {
    "Node dependencies": (
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "bun.lock",
        "bun.lockb",
        "package.json",
    ),
    "Python virtual environment": (
        "uv.lock",
        "poetry.lock",
        "Pipfile.lock",
        "pyproject.toml",
        "requirements.txt",
        "setup.py",
        "setup.cfg",
        "environment.yml",
    ),
    "Conda environment": (
        "environment.yml",
        "environment.yaml",
        "pyproject.toml",
        "requirements.txt",
    ),
    "Tox environments": ("tox.ini", "pyproject.toml"),
    "Nox environments": ("noxfile.py", "pyproject.toml"),
    "Rust target build": ("Cargo.lock", "Cargo.toml"),
    "Gradle build output": ("build.gradle.kts", "build.gradle", "settings.gradle.kts", "settings.gradle"),
    "Terraform providers": (".terraform.lock.hcl", "main.tf", "versions.tf"),
    "CMake build output": ("CMakeLists.txt",),
}


# ---------------------------------------------------------------------------
# Formatting, Parsing & Progress Helpers
# ---------------------------------------------------------------------------

def human_size(size: float, si: bool = False) -> str:
    sign = "-" if size < 0 else ""
    value = abs(float(size))
    base = 1000.0 if si else 1024.0
    units = ("B", "kB", "MB", "GB", "TB") if si else ("B", "KiB", "MiB", "GiB", "TiB")
    for unit in units:
        if value < base or unit == units[-1]:
            if unit == "B":
                return f"{sign}{int(round(value))} B"
            return f"{sign}{value:.2f} {unit}"
        value /= base
    return f"{sign}{value:.2f} {units[-1]}"


def parse_size(value: str, default_si_for_two_letter: bool = True) -> int:
    """Parse human-readable size strings like '10MB', '500KiB', '522.7M', '7.09GB'."""
    match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]*)\s*$", value)
    if not match:
        raise ValueError(f"Invalid size: {value!r}")

    number = float(match.group(1))
    unit = match.group(2)

    if not unit or unit.upper() == "B":
        return int(number)

    iec_multipliers = {
        "K": 1024,
        "M": 1024 ** 2,
        "G": 1024 ** 3,
        "T": 1024 ** 4,
        "KIB": 1024,
        "MIB": 1024 ** 2,
        "GIB": 1024 ** 3,
        "TIB": 1024 ** 4,
    }
    si_multipliers = {
        "KB": 1000,
        "MB": 1000 ** 2,
        "GB": 1000 ** 3,
        "TB": 1000 ** 4,
    }

    upper = unit.upper()
    if upper in iec_multipliers:
        return int(number * iec_multipliers[upper])
    if upper in si_multipliers:
        if default_si_for_two_letter:
            return int(number * si_multipliers[upper])
        return int(number * iec_multipliers[upper[0]])

    raise ValueError(f"Unknown size unit in {value!r}")


def parse_docker_size(value: str) -> int:
    try:
        # Docker occasionally appends parenthetical percentages e.g. "7.088GB (99%)"
        token = value.strip().split()[0] if value and value.strip() else "0B"
        return parse_size(token, default_si_for_two_letter=True)
    except ValueError:
        return 0


def parse_duration(value: str) -> float:
    """Parse durations such as '30d', '12w', '6m', '6mo', '1y', '24h' into seconds."""
    match = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(s|m|min|h|d|w|mo|y)\s*$", value, re.IGNORECASE)
    if not match:
        raise ValueError(
            f"Invalid duration {value!r}. Expected formats like 24h, 30d, 12w, 6mo, 1y."
        )
    amount = float(match.group(1))
    unit = match.group(2).lower()
    seconds_per = {
        "s": 1,
        "min": 60,
        "h": 3600,
        "d": 86400,
        "w": 7 * 86400,
        "m": 30 * 86400,
        "mo": 30 * 86400,
        "y": 365 * 86400,
    }
    return amount * seconds_per[unit]


def parse_tiers(value: str) -> set[int]:
    tiers: set[int] = set()
    for part in value.split(","):
        cleaned = part.strip().upper().lstrip("T")
        if cleaned not in {"1", "2", "3", "4"}:
            raise ValueError(f"Invalid tier {part!r}. Use values from 1 to 4 (e.g. '1,2').")
        tiers.add(int(cleaned))
    return tiers


def format_age(mtime: float | None, now: float) -> str:
    if mtime is None or mtime <= 0:
        return "-"
    delta = max(0.0, now - mtime)
    if delta < 3600:
        return "<1h"
    if delta < 86400:
        return f"{int(delta // 3600)}h"
    days = delta / 86400
    if days < 60:
        return f"{int(days)}d"
    if days < 365:
        return f"{int(days // 30)}mo"
    return f"{days / 365:.1f}y"


def age_days_from_mtime(mtime: float | None, now: float) -> float | None:
    if mtime is None or mtime <= 0:
        return None
    return round(max(0.0, now - mtime) / 86400.0, 1)


def parse_iso_timestamp(value: str | None) -> float | None:
    if not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


class Tee:
    def __init__(self, *streams: Any):
        self.streams = streams

    def write(self, data: str) -> int:
        for stream in self.streams:
            stream.write(data)
        return len(data)

    def flush(self) -> None:
        for stream in self.streams:
            stream.flush()


class ProgressReporter:
    def __init__(self, enabled: bool = True):
        self.enabled = enabled and sys.stderr.isatty()
        self._last_draw = 0.0
        self._active = False
        self.dirs_scanned = 0
        self.items_found = 0

    def update(self, current_path: str | Path, force: bool = False) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        if not force and (now - self._last_draw) < 0.15:
            return
        self._last_draw = now
        self._active = True

        cols = shutil.get_terminal_size((80, 24)).columns
        prefix = f"Scanning ({self.dirs_scanned} dirs, {self.items_found} found): "
        avail = max(10, cols - len(prefix) - 1)
        path_str = str(current_path)
        if len(path_str) > avail:
            path_str = "..." + path_str[-(avail - 3):]
        sys.stderr.write(f"\r\033[K{prefix}{path_str}")
        sys.stderr.flush()

    def clear(self) -> None:
        if self._active:
            sys.stderr.write("\r\033[K")
            sys.stderr.flush()
            self._active = False


# ---------------------------------------------------------------------------
# Filesystem Scanning (os.scandir, Hardlink Dedup, Ecosystems & Caches)
# ---------------------------------------------------------------------------

def _record_os_error(error: OSError, error_stats: dict[str, int] | None) -> None:
    if error_stats is None:
        return
    if isinstance(error, PermissionError) or error.errno == 13:
        error_stats["permission_denied"] += 1
    else:
        error_stats["other_errors"] += 1


def _stat_size(info: os.stat_result, disk_usage: bool) -> int:
    if disk_usage and hasattr(info, "st_blocks"):
        return info.st_blocks * 512
    return info.st_size


def directory_size_and_mtime(
    directory: Path,
    disk_usage: bool = False,
    global_hardlinks: set[tuple[int, int]] | None = None,
    error_stats: dict[str, int] | None = None,
    progress: ProgressReporter | None = None,
) -> tuple[int, int, float | None]:
    """Measure directory size via iterative os.scandir with symlink safety and hardlink dedup.

    Returns (size_bytes, unique_size_bytes, max_mtime).
    - size_bytes deduplicates hardlinks within this directory.
    - unique_size_bytes also deduplicates hardlinks shared across previously scanned items.
    """
    total = 0
    unique_total = 0
    max_mtime: float | None = None
    local_hardlinks: set[tuple[int, int]] = set()

    try:
        root_stat = directory.lstat()
        max_mtime = root_stat.st_mtime
    except OSError as exc:
        _record_os_error(exc, error_stats)

    stack: list[Path] = [directory]
    while stack:
        current = stack.pop()
        if progress is not None:
            progress.dirs_scanned += 1
            progress.update(current)

        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        info = entry.stat(follow_symlinks=False)
                    except OSError as exc:
                        _record_os_error(exc, error_stats)
                        continue

                    if max_mtime is None or info.st_mtime > max_mtime:
                        max_mtime = info.st_mtime

                    mode = info.st_mode
                    if stat.S_ISDIR(mode):
                        stack.append(Path(entry.path))
                    elif stat.S_ISREG(mode):
                        fsize = _stat_size(info, disk_usage)
                        if info.st_nlink > 1:
                            inode_key = (info.st_dev, info.st_ino)
                            if inode_key in local_hardlinks:
                                continue
                            local_hardlinks.add(inode_key)
                            total += fsize
                            if global_hardlinks is not None:
                                if inode_key not in global_hardlinks:
                                    global_hardlinks.add(inode_key)
                                    unique_total += fsize
                            else:
                                unique_total += fsize
                        else:
                            total += fsize
                            unique_total += fsize
        except OSError as exc:
            _record_os_error(exc, error_stats)
            continue

    return total, unique_total, max_mtime


def directory_size(directory: Path, disk_usage: bool = False) -> int:
    size, _, _ = directory_size_and_mtime(directory, disk_usage=disk_usage)
    return size


def is_ignored(path: Path) -> bool:
    return path in IGNORED_PATHS or any(
        path.is_relative_to(ignored) for ignored in IGNORED_PATHS
    )


def matches_exclude(path: Path, exclude_patterns: list[str]) -> bool:
    if not exclude_patterns:
        return False
    path_str = str(path)
    name = path.name
    for pattern in exclude_patterns:
        if fnmatch.fnmatch(path_str, pattern) or fnmatch.fnmatch(name, pattern):
            return True
        if "/" in pattern or pattern.startswith("~"):
            try:
                expanded = Path(pattern).expanduser().resolve()
                if path == expanded or path.is_relative_to(expanded):
                    return True
            except OSError:
                pass
        elif pattern in path.parts:
            return True
    return False


def is_npx_cache_node_modules(path: Path) -> bool:
    parts = path.parts
    return (
        path.name == "node_modules"
        and ".npm" in parts
        and "_npx" in parts
    )


def find_reproducibility_manifest(path: Path, category: str) -> str | None:
    candidates = REPRODUCIBILITY_MANIFESTS.get(category)
    search_dirs = [path.parent]
    if category == "Python virtual environment" and path.parent.parent != path.parent:
        search_dirs.append(path.parent.parent)

    if category == ".NET build output":
        try:
            with os.scandir(path.parent) as it:
                for entry in it:
                    if entry.name.endswith((".csproj", ".fsproj", ".vbproj")):
                        return entry.name
        except OSError:
            return None
        return None

    if not candidates:
        return None

    for search_dir in search_dirs:
        try:
            existing = {entry.name for entry in os.scandir(search_dir)}
        except OSError:
            continue
        for manifest in candidates:
            if manifest in existing:
                return manifest
    return None


def classify_dir(
    path: Path,
    dir_names: set[str],
    file_names: set[str],
    parent_files: set[str],
    include_builds: bool,
    include_models: bool,
    models_only: bool = False,
) -> tuple[str, int, str] | None:
    """Return (category, tier, tier_reason) or None."""
    if not models_only:
        if "pyvenv.cfg" in file_names:
            return (
                "Python virtual environment",
                2,
                "Reproducible Python virtualenv (pyvenv.cfg)",
            )

        if "conda-meta" in dir_names:
            return (
                "Conda environment",
                2,
                "Reproducible Conda environment (conda-meta)",
            )

        if path.name in DIRECTORIES:
            if is_npx_cache_node_modules(path):
                return (
                    "npx runner cache",
                    1,
                    "Ephemeral ~/.npm/_npx execution cache",
                )
            category, tier = DIRECTORIES[path.name]
            reason = (
                "Auto-regenerated cache/build artifact"
                if tier == 1
                else "Reproducible project dependency/environment"
            )
            return (category, tier, reason)

        if path.name.endswith(".egg-info"):
            return (
                "Python package metadata",
                1,
                "Auto-regenerated Python packaging metadata",
            )

        # Context-aware ecosystem build artifacts (low false-positive rate)
        if path.name == "target" and "Cargo.toml" in parent_files:
            return (
                "Rust target build",
                2,
                "Rust Cargo build output (sibling Cargo.toml found)",
            )

        if path.name == "build" and (
            "build.gradle" in parent_files or "build.gradle.kts" in parent_files
        ):
            return (
                "Gradle build output",
                2,
                "Gradle build output (sibling build.gradle found)",
            )

        if path.name in {"bin", "obj"} and any(
            name.endswith((".csproj", ".fsproj", ".vbproj")) for name in parent_files
        ):
            return (
                ".NET build output",
                2,
                ".NET build directory (sibling project file found)",
            )

        if path.name.startswith("cmake-build-"):
            return (
                "CMake build output",
                2,
                "CMake out-of-source build directory",
            )

        if include_builds and path.name in OPTIONAL_DIRECTORIES:
            category, tier = OPTIONAL_DIRECTORIES[path.name]
            reason = (
                "Auto-regenerated coverage report"
                if tier == 1
                else "Build/distribution output (verify no unreleased artifacts)"
            )
            return (category, tier, reason)

    if include_models:
        if path.name.startswith("models--") and path.parent.name != ".locks":
            return (
                "Hugging Face model cache",
                3,
                "Large re-downloadable Hugging Face model cache",
            )

        if path.name == "models" and path.parent.name == ".ollama":
            return (
                "Ollama models",
                3,
                "Large re-downloadable Ollama weights (verify custom Modelfiles)",
            )

        if path.name == "models" and path.parent.name in {".lmstudio", "lm-studio"}:
            return (
                "LM Studio models",
                3,
                "Large re-downloadable LM Studio model weights",
            )

        if path.name == "models" and path.parent.name.lower() == "comfyui":
            return (
                "ComfyUI models",
                3,
                "Large re-downloadable ComfyUI checkpoints/LoRAs",
            )

        if path.name == "fastembed_cache":
            return (
                "FastEmbed model cache",
                3,
                "Re-downloadable FastEmbed model cache",
            )

        if path.name == "vllm" and path.parent.name == ".cache":
            return (
                "vLLM cache",
                3,
                "vLLM compilation/model cache",
            )

        if path.name == "whisper" and path.parent.name == ".cache":
            return (
                "Whisper model cache",
                3,
                "Re-downloadable Whisper model weights",
            )

    return None


def classify_file(path: Path, include_models: bool) -> tuple[str, int, str] | None:
    if not include_models:
        return None
    suffix = path.suffix.lower()
    if suffix in MODEL_EXTENSIONS:
        return (
            MODEL_EXTENSIONS[suffix],
            3,
            "Large standalone model weight file (verify origin before deleting)",
        )
    if suffix in CONTEXTUAL_MODEL_EXTENSIONS:
        lower_path = str(path).lower()
        if any(hint in lower_path for hint in MODEL_PATH_HINTS):
            return (
                CONTEXTUAL_MODEL_EXTENSIONS[suffix],
                3,
                "ML model weight/checkpoint inside model directory",
            )
    return None


def scan(
    directory: Path,
    include_builds: bool = False,
    include_models: bool = False,
    models_only: bool = False,
    disk_usage: bool = False,
    exclude_patterns: list[str] | None = None,
    global_hardlinks: set[tuple[int, int]] | None = None,
    error_stats: dict[str, int] | None = None,
    progress: ProgressReporter | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    exclude_patterns = exclude_patterns or []
    now = now if now is not None else time.time()

    # Stack entries: (path, parent_file_names)
    stack: list[tuple[Path, set[str]]] = [(directory, set())]

    while stack:
        path, parent_files = stack.pop()

        if is_ignored(path) or matches_exclude(path, exclude_patterns):
            continue

        if progress is not None:
            progress.dirs_scanned += 1
            progress.update(path)

        subdirs: list[Path] = []
        dir_names: set[str] = set()
        file_names: set[str] = set()
        file_entries: list[os.DirEntry[str]] = []

        try:
            with os.scandir(path) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            dir_names.add(entry.name)
                            subdirs.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            file_names.add(entry.name)
                            if include_models:
                                file_entries.append(entry)
                    except OSError as exc:
                        _record_os_error(exc, error_stats)
                        continue
        except OSError as exc:
            _record_os_error(exc, error_stats)
            continue

        classified = classify_dir(
            path,
            dir_names,
            file_names,
            parent_files,
            include_builds,
            include_models,
            models_only=models_only,
        )

        if classified:
            # Never select the scan root itself
            if path == directory:
                continue

            category, tier, tier_reason = classified
            size, unique_size, max_mtime = directory_size_and_mtime(
                path,
                disk_usage=disk_usage,
                global_hardlinks=global_hardlinks,
                error_stats=error_stats,
                progress=progress,
            )
            manifest = find_reproducibility_manifest(path, category) if tier == 2 else None
            if tier == 2 and manifest:
                tier_reason = f"{tier_reason} (manifest: {manifest})"
            elif tier == 2 and category in REPRODUCIBILITY_MANIFESTS:
                tier_reason = f"{tier_reason} (no manifest found in parent)"

            results.append({
                "source": "filesystem",
                "path": path,
                "category": category,
                "tier": tier,
                "tier_reason": tier_reason,
                "size": size,
                "unique_size": unique_size,
                "mtime": max_mtime,
                "age_days": age_days_from_mtime(max_mtime, now),
                "manifest": manifest,
                "reclaimable": True,
            })
            if progress is not None:
                progress.items_found += 1
            # Prune children to avoid double-counting nested dependencies/models
            continue

        if include_models:
            for entry in file_entries:
                file_path = Path(entry.path)
                if matches_exclude(file_path, exclude_patterns):
                    continue
                file_classified = classify_file(file_path, include_models)
                if not file_classified:
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode):
                        continue
                except OSError as exc:
                    _record_os_error(exc, error_stats)
                    continue

                fsize = _stat_size(info, disk_usage)
                unique_fsize = fsize
                if info.st_nlink > 1 and global_hardlinks is not None:
                    inode_key = (info.st_dev, info.st_ino)
                    if inode_key in global_hardlinks:
                        unique_fsize = 0
                    else:
                        global_hardlinks.add(inode_key)

                f_category, f_tier, f_reason = file_classified
                results.append({
                    "source": "filesystem",
                    "path": file_path,
                    "category": f_category,
                    "tier": f_tier,
                    "tier_reason": f_reason,
                    "size": fsize,
                    "unique_size": unique_fsize,
                    "mtime": info.st_mtime,
                    "age_days": age_days_from_mtime(info.st_mtime, now),
                    "manifest": None,
                    "reclaimable": True,
                })
                if progress is not None:
                    progress.items_found += 1

        # Queue subdirectories (filtering SKIP / IGNORED_PATHS early)
        for subdir in subdirs:
            if subdir.name in SKIP:
                continue
            if subdir in IGNORED_PATHS:
                continue
            if matches_exclude(subdir, exclude_patterns):
                continue
            stack.append((subdir, file_names))

    return sorted(results, key=lambda item: item["size"], reverse=True)


def scan_caches(
    disk_usage: bool = False,
    exclude_patterns: list[str] | None = None,
    global_hardlinks: set[tuple[int, int]] | None = None,
    error_stats: dict[str, int] | None = None,
    progress: ProgressReporter | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Measure known global package, toolchain, and browser cache directories."""
    results: list[dict[str, Any]] = []
    exclude_patterns = exclude_patterns or []
    now = now if now is not None else time.time()
    seen_roots: set[Path] = set()

    for raw_path, category, tier, cleanup_hint in DEFAULT_CACHE_LOCATIONS:
        try:
            candidate = Path(raw_path).expanduser()
            if not candidate.exists() or candidate.is_symlink() or not candidate.is_dir():
                continue
            resolved = candidate.resolve()
        except OSError as exc:
            _record_os_error(exc, error_stats)
            continue

        if resolved in seen_roots or matches_exclude(resolved, exclude_patterns):
            continue
        seen_roots.add(resolved)

        size, unique_size, max_mtime = directory_size_and_mtime(
            resolved,
            disk_usage=disk_usage,
            global_hardlinks=global_hardlinks,
            error_stats=error_stats,
            progress=progress,
        )
        if size == 0:
            continue

        results.append({
            "source": "cache",
            "path": resolved,
            "category": category,
            "tier": tier,
            "tier_reason": f"Global tool/package cache ({cleanup_hint})",
            "size": size,
            "unique_size": unique_size,
            "mtime": max_mtime,
            "age_days": age_days_from_mtime(max_mtime, now),
            "manifest": None,
            "cleanup_hint": cleanup_hint,
            "reclaimable": True,
        })
        if progress is not None:
            progress.items_found += 1

    return sorted(results, key=lambda item: item["size"], reverse=True)


def deduplicate_directories(paths: list[Path]) -> list[Path]:
    filtered: list[Path] = []
    for path in sorted(set(paths), key=lambda p: len(p.parts)):
        if not any(path.is_relative_to(parent) for parent in filtered):
            filtered.append(path)
    return filtered


def deduplicate_path_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prevent double-counting when e.g. both ~/.npm/_npx and ~/.npm/_npx/*/node_modules appear."""
    # Sort shallowest paths first so parent caches supersede nested matches
    ordered = sorted(items, key=lambda item: (len(item["path"].parts), item["source"] != "cache"))
    kept: list[dict[str, Any]] = []
    kept_paths: list[Path] = []
    for item in ordered:
        item_path: Path = item["path"]
        if any(item_path == existing or item_path.is_relative_to(existing) for existing in kept_paths):
            continue
        kept.append(item)
        kept_paths.append(item_path)
    return sorted(kept, key=lambda item: item["size"], reverse=True)


# ---------------------------------------------------------------------------
# Container Runtime Reporting (Docker & Podman)
# ---------------------------------------------------------------------------

def is_docker_model_name(name: str) -> bool:
    lower = name.lower()
    return any(keyword in lower for keyword in DOCKER_MODEL_KEYWORDS)


def is_docker_db_name(name: str) -> bool:
    lower = name.lower()
    if any(keyword in lower for keyword in DOCKER_DB_KEYWORDS):
        return True
    return bool(DOCKER_DB_WORD_RE.search(lower))


def _parse_label_string(raw_labels: Any) -> dict[str, str]:
    if isinstance(raw_labels, dict):
        return {str(k): str(v) for k, v in raw_labels.items()}
    if not isinstance(raw_labels, str) or not raw_labels.strip():
        return {}
    parsed: dict[str, str] = {}
    for pair in raw_labels.split(","):
        if "=" in pair:
            key, val = pair.split("=", 1)
            parsed[key.strip()] = val.strip()
    return parsed


def _inspect_volumes_metadata(runtime: str, volume_names: list[str]) -> dict[str, dict[str, Any]]:
    """Batch-inspect volumes to retrieve Compose project labels and creation timestamps."""
    metadata: dict[str, dict[str, Any]] = {}
    if not volume_names:
        return metadata

    chunk_size = 100
    for idx in range(0, len(volume_names), chunk_size):
        chunk = volume_names[idx: idx + chunk_size]
        try:
            proc = subprocess.run(
                [runtime, "volume", "inspect", *chunk],
                capture_output=True,
                text=True,
                check=True,
            )
            inspected = json.loads(proc.stdout)
        except (subprocess.CalledProcessError, OSError, json.JSONDecodeError):
            continue

        if not isinstance(inspected, list):
            continue

        for entry in inspected:
            if not isinstance(entry, dict):
                continue
            name = entry.get("Name") or ""
            if not name:
                continue
            labels = entry.get("Labels") or {}
            if not isinstance(labels, dict):
                labels = {}
            metadata[name] = {
                "compose_project": labels.get("com.docker.compose.project") or None,
                "compose_dir": labels.get("com.docker.compose.project.working_dir") or None,
                "compose_volume": labels.get("com.docker.compose.volume") or None,
                "is_anonymous": "com.docker.volume.anonymous" in labels,
                "created_at": entry.get("CreatedAt") or None,
            }
    return metadata


def _parse_df_summary_rows(stdout: str) -> list[dict[str, Any]]:
    text = stdout.strip()
    if not text:
        return []
    # Handle JSON array or single object (Podman / newer Docker) as well as NDJSON
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [row for row in parsed if isinstance(row, dict)]
        if isinstance(parsed, dict):
            # Podman --format json may return {"Images": [...], "Containers": [...], "Volumes": [...]}
            if "Type" in parsed:
                return [parsed]
            rows = []
            for key in ("Images", "Containers", "Volumes", "Local Volumes", "Build Cache"):
                if key in parsed and isinstance(parsed[key], list):
                    entries = parsed[key]
                    total_sz = sum(
                        int(item.get("Size", 0))
                        if isinstance(item.get("Size"), (int, float))
                        else parse_docker_size(str(item.get("Size", "0B")))
                        for item in entries
                        if isinstance(item, dict)
                    )
                    rows.append({
                        "Type": key,
                        "TotalCount": str(len(entries)),
                        "Active": "0",
                        "Size": human_size(total_sz, si=True),
                        "Reclaimable": "0B",
                    })
            return rows
    except json.JSONDecodeError:
        pass

    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows


def scan_container_runtime(
    runtime: str = "docker",
    now: float | None = None,
) -> dict[str, Any]:
    """Collect read-only disk usage, volumes, images, and stopped containers for Docker or Podman."""
    now = now if now is not None else time.time()
    report: dict[str, Any] = {
        "runtime": runtime,
        "available": False,
        "error": None,
        "summary_rows": [],
        "total_bytes": 0,
        "reclaimable_bytes": 0,
        "build_cache_reclaimable": 0,
        "volumes": [],
        "images": [],
        "stopped_containers": [],
        "active_containers_bytes": 0,
        "active_containers_count": 0,
    }

    if shutil.which(runtime) is None:
        report["error"] = f"{runtime.capitalize()} CLI not found in PATH."
        return report

    report["available"] = True

    summary_cmd = (
        [runtime, "system", "df", "--format", "json"]
        if runtime == "podman"
        else [runtime, "system", "df", "--format", "{{json .}}"]
    )
    try:
        proc = subprocess.run(
            summary_cmd,
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as error:
        details = (error.stderr or error.stdout or str(error)).strip()
        report["error"] = f"Failed to query {runtime}: {details}"
        return report
    except OSError as error:
        report["error"] = f"Failed to execute {runtime}: {error}"
        return report

    raw_rows = _parse_df_summary_rows(proc.stdout)
    for row in raw_rows:
        item_type = str(row.get("Type", ""))
        total_count = str(row.get("TotalCount", ""))
        active_count = str(row.get("Active", ""))
        size_str = str(row.get("Size", "0B"))
        reclaim_str = str(row.get("Reclaimable", "0B"))

        size_bytes = parse_docker_size(size_str)
        reclaim_bytes = parse_docker_size(reclaim_str)

        report["total_bytes"] += size_bytes
        report["reclaimable_bytes"] += reclaim_bytes
        if "build" in item_type.lower():
            report["build_cache_reclaimable"] = reclaim_bytes

        report["summary_rows"].append({
            "type": item_type,
            "total_count": total_count,
            "active_count": active_count,
            "size_str": size_str,
            "size_bytes": size_bytes,
            "reclaimable_str": reclaim_str,
            "reclaimable_bytes": reclaim_bytes,
        })

    # Detailed inspection via `<runtime> system df -v`
    detail_cmd = (
        [runtime, "system", "df", "-v", "--format", "json"]
        if runtime == "podman"
        else [runtime, "system", "df", "-v", "--format", "{{json .}}"]
    )
    details: dict[str, Any] = {}
    try:
        dproc = subprocess.run(
            detail_cmd,
            capture_output=True,
            text=True,
            check=True,
        )
        parsed_details = json.loads(dproc.stdout)
        if isinstance(parsed_details, dict):
            details = parsed_details
    except (subprocess.CalledProcessError, OSError, json.JSONDecodeError):
        return report

    # Map Compose project -> working directory from containers metadata
    compose_dirs: dict[str, str] = {}
    for container in details.get("Containers") or []:
        if not isinstance(container, dict):
            continue
        labels = _parse_label_string(container.get("Labels"))
        proj = labels.get("com.docker.compose.project")
        wdir = labels.get("com.docker.compose.project.working_dir")
        if proj and wdir and proj not in compose_dirs:
            compose_dirs[proj] = wdir

        state = str(container.get("State", "")).lower()
        status = str(container.get("Status", ""))
        size_str = str(container.get("Size", "0B"))
        size_bytes = (
            int(size_str)
            if isinstance(container.get("Size"), (int, float))
            else parse_docker_size(size_str)
        )
        is_running = state == "running" or status.lower().startswith("up")

        if is_running:
            report["active_containers_count"] += 1
            report["active_containers_bytes"] += size_bytes
        else:
            cname = str(container.get("Names") or container.get("Name") or container.get("ID", ""))
            report["stopped_containers"].append({
                "id": str(container.get("ID", ""))[:12],
                "name": cname,
                "image": str(container.get("Image", "")),
                "status": status or state or "stopped",
                "size_str": size_str,
                "size": size_bytes,
                "compose_project": proj,
                "tier": 2,
                "tier_reason": "Stopped container (verify logs/state not needed)",
                "reclaimable": True,
            })

    report["stopped_containers"].sort(key=lambda item: item["size"], reverse=True)

    # Volumes + inspect labels
    raw_volumes = [v for v in (details.get("Volumes") or []) if isinstance(v, dict)]
    vol_names = [str(v.get("Name") or v.get("VolumeName") or "") for v in raw_volumes]
    vol_meta = _inspect_volumes_metadata(runtime, [n for n in vol_names if n])

    volumes: list[dict[str, Any]] = []
    for vol in raw_volumes:
        name = str(vol.get("Name") or vol.get("VolumeName") or "")
        raw_size = vol.get("Size", "0B")
        if isinstance(raw_size, (int, float)):
            size_bytes = int(raw_size)
            size_str = human_size(size_bytes, si=True)
        else:
            size_str = str(raw_size)
            size_bytes = parse_docker_size(size_str)

        links_raw = vol.get("Links", 0)
        try:
            links_int = int(links_raw)
        except (TypeError, ValueError):
            links_int = 0

        meta = vol_meta.get(name, {})
        compose_project = meta.get("compose_project")
        compose_dir = meta.get("compose_dir") or (
            compose_dirs.get(compose_project) if compose_project else None
        )
        created_ts = parse_iso_timestamp(meta.get("created_at"))
        is_model = is_docker_model_name(name)
        is_db = is_docker_db_name(name)
        is_anonymous = bool(meta.get("is_anonymous"))

        # Classify volume into Tier 3 or Tier 4 per AGENTS.md
        if links_int > 0:
            tier = 4
            tier_reason = f"Active volume attached to {links_int} container(s)"
            reclaimable = False
        elif is_db:
            tier = 4
            tier_reason = "Unattached database volume (Links: 0) — inspect/backup before removal"
            reclaimable = True
        elif is_model:
            tier = 3
            if "webui" in name.lower():
                tier_reason = "Unused AI UI volume (may contain chat history, users, RAG docs)"
            else:
                tier_reason = "Unused AI/model volume (expensive to re-download)"
            reclaimable = True
        else:
            tier = 3
            tier_reason = "Unused Docker/container volume (may hold app config or local state)"
            reclaimable = True

        tags: list[str] = []
        if is_db:
            tags.append("database")
        if is_model:
            tags.append("model/ai")
        if links_int == 0:
            tags.append("unused")
        if is_anonymous:
            tags.append("anonymous")
        if compose_project:
            tags.append(f"compose:{compose_project}")

        volumes.append({
            "name": name,
            "size_str": size_str,
            "size": size_bytes,
            "links": links_int,
            "is_model": is_model,
            "is_db": is_db,
            "is_anonymous": is_anonymous,
            "compose_project": compose_project,
            "compose_dir": compose_dir,
            "created_at": meta.get("created_at"),
            "mtime": created_ts,
            "age_days": age_days_from_mtime(created_ts, now),
            "tier": tier,
            "tier_reason": tier_reason,
            "tags": tags,
            "reclaimable": reclaimable,
        })

    volumes.sort(key=lambda item: item["size"], reverse=True)
    report["volumes"] = volumes

    # Images (track all images: active -> T4, dangling unused -> T1, tagged unused -> T2)
    images: list[dict[str, Any]] = []
    for img in details.get("Images") or []:
        if not isinstance(img, dict):
            continue
        repo = str(img.get("Repository") or "<none>")
        tag = str(img.get("Tag") or "<none>")
        full_name = f"{repo}:{tag}" if tag else repo
        raw_size = img.get("Size", "0B")
        if isinstance(raw_size, (int, float)):
            size_bytes = int(raw_size)
            size_str = human_size(size_bytes, si=True)
        else:
            size_str = str(raw_size)
            size_bytes = parse_docker_size(size_str)

        try:
            containers_int = int(img.get("Containers", 0))
        except (TypeError, ValueError):
            containers_int = 0

        is_dangling = repo == "<none>" and tag == "<none>"
        is_model = is_docker_model_name(full_name)

        if containers_int > 0:
            tier = 4
            tier_reason = f"Active image used by {containers_int} container(s)"
            reclaimable = False
        elif is_dangling:
            tier = 1
            tier_reason = "Dangling (<none>) untagged image"
            reclaimable = True
        else:
            tier = 2
            tier_reason = "Unused image (re-pullable if registry-backed)"
            reclaimable = True

        tags = []
        if is_model:
            tags.append("model/ai")
        if is_dangling:
            tags.append("dangling")
        elif containers_int == 0:
            tags.append("unused")

        images.append({
            "id": str(img.get("ID", "")).replace("sha256:", "")[:12],
            "name": full_name,
            "size_str": size_str,
            "size": size_bytes,
            "containers": containers_int,
            "is_dangling": is_dangling,
            "is_model": is_model,
            "tier": tier,
            "tier_reason": tier_reason,
            "tags": tags,
            "reclaimable": reclaimable,
        })

    images.sort(key=lambda item: item["size"], reverse=True)
    report["images"] = images
    return report


# ---------------------------------------------------------------------------
# Linux System Bloat Scanning (--system, strictly read-only)
# ---------------------------------------------------------------------------

def scan_system(
    disk_usage: bool = False,
    error_stats: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Collect read-only Linux system bloat metrics (journal, apt, snap, flatpak, trash)."""
    items: list[dict[str, Any]] = []

    # 1. Systemd journal
    if shutil.which("journalctl") is not None:
        try:
            proc = subprocess.run(
                ["journalctl", "--disk-usage"],
                capture_output=True,
                text=True,
                check=True,
            )
            match = re.search(r"take up\s+([0-9]+(?:\.[0-9]+)?\s*[a-zA-Z]+)", proc.stdout)
            if match:
                size_bytes = parse_size(match.group(1), default_si_for_two_letter=False)
                if size_bytes > 0:
                    items.append({
                        "source": "system",
                        "category": "Systemd journal logs",
                        "target": "/var/log/journal",
                        "size": size_bytes,
                        "tier": 1,
                        "tier_reason": "Systemd journal archive (vacuumable without data loss)",
                        "cleanup_cmd": "sudo journalctl --vacuum-time=7d",
                        "details": proc.stdout.strip(),
                        "reclaimable": True,
                    })
        except (subprocess.CalledProcessError, OSError, ValueError):
            pass

    # 2. APT package cache
    apt_cache = Path("/var/cache/apt/archives")
    if apt_cache.is_dir():
        apt_bytes = 0
        deb_count = 0
        try:
            with os.scandir(apt_cache) as it:
                for entry in it:
                    if not entry.name.endswith(".deb"):
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):
                            apt_bytes += _stat_size(info, disk_usage)
                            deb_count += 1
                    except OSError as exc:
                        _record_os_error(exc, error_stats)
        except OSError as exc:
            _record_os_error(exc, error_stats)

        if apt_bytes > 0:
            items.append({
                "source": "system",
                "category": "APT package cache",
                "target": str(apt_cache),
                "size": apt_bytes,
                "tier": 1,
                "tier_reason": f"Cached .deb installers ({deb_count} packages)",
                "cleanup_cmd": "sudo apt-get clean",
                "details": f"{deb_count} cached .deb files",
                "reclaimable": True,
            })

    # 3. Disabled Snap revisions
    if shutil.which("snap") is not None:
        try:
            proc = subprocess.run(
                ["snap", "list", "--all"],
                capture_output=True,
                text=True,
                check=True,
            )
            disabled_revs: list[tuple[str, str, int]] = []
            for line in proc.stdout.splitlines()[1:]:
                cols = line.split()
                if len(cols) < 6:
                    continue
                name, _, rev = cols[0], cols[1], cols[2]
                notes = cols[-1]
                if "disabled" not in notes.split(","):
                    continue
                snap_file = Path(f"/var/lib/snapd/snaps/{name}_{rev}.snap")
                fsize = 0
                try:
                    info = snap_file.lstat()
                    fsize = _stat_size(info, disk_usage)
                except OSError as exc:
                    _record_os_error(exc, error_stats)
                disabled_revs.append((name, rev, fsize))

            if disabled_revs:
                total_snap = sum(item[2] for item in disabled_revs)
                cmds = [
                    f"sudo snap remove {shlex.quote(name)} --revision={shlex.quote(rev)}"
                    for name, rev, _ in disabled_revs
                ]
                items.append({
                    "source": "system",
                    "category": "Snap disabled revisions",
                    "target": f"{len(disabled_revs)} disabled snap revision(s)",
                    "size": total_snap,
                    "tier": 1,
                    "tier_reason": "Old inactive Snap revisions retained for rollback",
                    "cleanup_cmd": " && ".join(cmds) if len(cmds) <= 3 else cmds,
                    "details": ", ".join(f"{n} (rev {r})" for n, r, _ in disabled_revs[:6])
                    + (f", +{len(disabled_revs) - 6} more" if len(disabled_revs) > 6 else ""),
                    "revisions": [
                        {"name": n, "revision": r, "size": s} for n, r, s in disabled_revs
                    ],
                    "reclaimable": True,
                })
        except (subprocess.CalledProcessError, OSError):
            pass

    # 4. Flatpak unused runtimes (strictly read-only probe)
    if shutil.which("flatpak") is not None:
        try:
            proc = subprocess.run(
                ["flatpak", "uninstall", "--unused", "--assumeno"],
                capture_output=True,
                text=True,
                check=False,
            )
            # Parse lines looking like " 1.  org.freedesktop.Platform  ..."
            unused_refs = [
                line.strip()
                for line in proc.stdout.splitlines()
                if re.match(r"^\d+\.\s+\S+", line.strip())
            ]
            if unused_refs:
                items.append({
                    "source": "system",
                    "category": "Flatpak unused runtimes",
                    "target": f"{len(unused_refs)} unused Flatpak runtime(s)",
                    "size": 0,
                    "tier": 1,
                    "tier_reason": "Unreferenced Flatpak runtimes",
                    "cleanup_cmd": "flatpak uninstall --unused",
                    "details": f"{len(unused_refs)} unused runtime(s) reported",
                    "reclaimable": True,
                })
        except OSError:
            pass

    # 5. User Trash
    trash_files = Path("~/.local/share/Trash/files").expanduser()
    if trash_files.is_dir() and not trash_files.is_symlink():
        trash_size, _, _ = directory_size_and_mtime(
            trash_files, disk_usage=disk_usage, error_stats=error_stats
        )
        if trash_size > 0:
            items.append({
                "source": "system",
                "category": "User Trash",
                "target": str(trash_files.resolve()),
                "size": trash_size,
                "tier": 3,
                "tier_reason": "Trashed user files (inspect before permanently emptying)",
                "cleanup_cmd": f"ls -la {shlex.quote(str(trash_files.resolve()))}",
                "details": "Inspect contents before emptying Trash",
                "reclaimable": True,
            })

    return sorted(items, key=lambda item: item["size"], reverse=True)


# ---------------------------------------------------------------------------
# Unified 4-Tier Aggregation
# ---------------------------------------------------------------------------

def filter_container_report(
    report: dict[str, Any],
    tiers_filter: set[int] | None = None,
    min_size_bytes: int = 0,
) -> dict[str, Any]:
    """Return a copy of a container report with item lists filtered by tier and min_size."""
    if tiers_filter is None and min_size_bytes <= 0:
        return report

    def _keep(tier: int, size: int) -> bool:
        if tiers_filter is not None and tier not in tiers_filter:
            return False
        if min_size_bytes > 0 and size < min_size_bytes:
            return False
        return True

    filtered = dict(report)
    filtered["volumes"] = [
        v for v in report["volumes"] if _keep(v["tier"], v["size"])
    ]
    filtered["images"] = [
        i for i in report["images"] if _keep(i["tier"], i["size"])
    ]
    filtered["stopped_containers"] = [
        c for c in report["stopped_containers"] if _keep(c["tier"], c["size"])
    ]
    if not _keep(1, report["build_cache_reclaimable"]):
        filtered["build_cache_reclaimable"] = 0
    if tiers_filter is not None and 4 not in tiers_filter:
        filtered["active_containers_count"] = 0
        filtered["active_containers_bytes"] = 0
    return filtered


def aggregate_tiers(
    fs_items: list[dict[str, Any]],
    container_reports: list[dict[str, Any]],
    system_items: list[dict[str, Any]],
) -> dict[int, dict[str, Any]]:
    tiers: dict[int, dict[str, Any]] = {
        t: {
            "tier": t,
            "code": TIER_INFO[t]["code"],
            "name": TIER_INFO[t]["name"],
            "risk": TIER_INFO[t]["risk"],
            "count": 0,
            "reclaimable_bytes": 0,
            "active_bytes": 0,
            "total_bytes": 0,
            "unique_fs_bytes": 0,
        }
        for t in (1, 2, 3, 4)
    }

    for item in fs_items:
        bucket = tiers[item["tier"]]
        bucket["count"] += 1
        bucket["total_bytes"] += item["size"]
        bucket["unique_fs_bytes"] += item["unique_size"]
        bucket["reclaimable_bytes"] += item["unique_size"]

    for report in container_reports:
        if not report.get("available") or report.get("error"):
            continue
        if report["build_cache_reclaimable"] > 0:
            b = tiers[1]
            b["count"] += 1
            b["total_bytes"] += report["build_cache_reclaimable"]
            b["reclaimable_bytes"] += report["build_cache_reclaimable"]

        for vol in report["volumes"]:
            if vol["size"] == 0 and vol["links"] == 0:
                continue
            b = tiers[vol["tier"]]
            b["count"] += 1
            b["total_bytes"] += vol["size"]
            if vol["reclaimable"]:
                b["reclaimable_bytes"] += vol["size"]
            else:
                b["active_bytes"] += vol["size"]

        for img in report["images"]:
            b = tiers[img["tier"]]
            b["count"] += 1
            b["total_bytes"] += img["size"]
            if img["reclaimable"]:
                b["reclaimable_bytes"] += img["size"]
            else:
                b["active_bytes"] += img["size"]

        for ctr in report["stopped_containers"]:
            b = tiers[ctr["tier"]]
            b["count"] += 1
            b["total_bytes"] += ctr["size"]
            b["reclaimable_bytes"] += ctr["size"]

        if report["active_containers_count"] > 0:
            b = tiers[4]
            b["count"] += report["active_containers_count"]
            b["total_bytes"] += report["active_containers_bytes"]
            b["active_bytes"] += report["active_containers_bytes"]

    for item in system_items:
        b = tiers[item["tier"]]
        b["count"] += 1
        b["total_bytes"] += item["size"]
        if item["reclaimable"]:
            b["reclaimable_bytes"] += item["size"]
        else:
            b["active_bytes"] += item["size"]

    return tiers


# ---------------------------------------------------------------------------
# Diff Engine (--diff [FILE])
# ---------------------------------------------------------------------------

def find_latest_prior_snapshot(log_dir: Path, exclude_path: Path | None = None) -> Path | None:
    if not log_dir.is_dir():
        return None
    candidates = [
        p
        for p in log_dir.iterdir()
        if p.is_file()
        and p.name.startswith("scan_for_bloat_")
        and p.suffix in {".json", ".log"}
        and (exclude_path is None or p.resolve() != exclude_path.resolve())
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def load_snapshot(path: Path) -> dict[str, int]:
    """Load an item->size_bytes map from a prior .json or .log report."""
    items: dict[str, int] = {}
    if path.suffix.lower() == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        for entry in data.get("filesystem_items", []):
            items[f"fs:{entry['path']}"] = int(entry.get("size", 0))
        for rt in data.get("containers", []):
            rname = rt.get("runtime", "docker")
            for vol in rt.get("volumes", []):
                items[f"{rname}:vol:{vol['name']}"] = int(vol.get("size", 0))
            for img in rt.get("images", []):
                items[f"{rname}:img:{img['name']}"] = int(img.get("size", 0))
        for entry in data.get("system_items", []):
            items[f"sys:{entry['category']}:{entry['target']}"] = int(entry.get("size", 0))
        return items

    # Fallback: parse text .log files (supports both legacy and enhanced formats)
    text = path.read_text(encoding="utf-8", errors="replace")
    # Enhanced fs line: "   146.22 MiB  T1   12d  npx runner cache  /path/to/..."
    new_fs_re = re.compile(
        r"^\s*([0-9]+(?:\.[0-9]+)?\s*(?:B|KiB|MiB|GiB|TiB|kB|KB|MB|GB|TB))\s+T[1-4]\s+\S+\s+.+?\s{2,}(/\S.*)$"
    )
    # Legacy fs line: "   146.22 MB  Node dependencies             /path/to/..."
    old_fs_re = re.compile(
        r"^\s*([0-9]+(?:\.[0-9]+)?\s*(?:B|KiB|MiB|GiB|TiB|kB|KB|MB|GB|TB))\s+.+?\s{2,}(/\S.*)$"
    )
    # Volume line (old or new):
    # Legacy: "     3.088GB      0  example-ollama-data  [model/ai, unused]"
    # New:    "     3.088GB  T3       0     1d  example-ollama-data  [model/ai, ...]"
    vol_re = re.compile(
        r"^\s*([0-9]+(?:\.[0-9]+)?\s*(?:B|KiB|MiB|GiB|TiB|kB|KB|MB|GB|TB))\s+"
        r"(?:T[1-4]\s+)?(\d+)\s+"
        r"(?:(?:<1h|\d+(?:\.\d+)?(?:h|d|mo|y)|-)\s+)?"
        r"([a-zA-Z0-9_.-]+)(?:\s+\[.*\])?\s*$"
    )

    in_volumes = False
    for line in text.splitlines():
        if "VOLUMES" in line and line.strip().isupper():
            in_volumes = True
            continue
        if line.startswith("=") or line.startswith("To inspect") or "IMAGES" in line and line.strip().isupper():
            in_volumes = False
            continue

        if in_volumes:
            m_vol = vol_re.match(line)
            if m_vol:
                sz = parse_docker_size(m_vol.group(1))
                vname = m_vol.group(3)
                if vname != "Volume":
                    items[f"docker:vol:{vname}"] = sz
            continue

        m_new = new_fs_re.match(line)
        if m_new:
            try:
                sz = parse_size(m_new.group(1), default_si_for_two_letter=False)
                # Strip trailing annotation like " [manifest: ...]"
                raw_path = re.sub(r"\s+\[[^\]]+\]\s*$", "", m_new.group(2).strip())
                items[f"fs:{raw_path}"] = sz
            except ValueError:
                pass
            continue

        m_old = old_fs_re.match(line)
        if m_old:
            try:
                sz = parse_size(m_old.group(1), default_si_for_two_letter=False)
                items[f"fs:{m_old.group(2).strip()}"] = sz
            except ValueError:
                pass

    return items


def build_current_snapshot(
    fs_items: list[dict[str, Any]],
    container_reports: list[dict[str, Any]],
    system_items: list[dict[str, Any]],
) -> dict[str, int]:
    snap: dict[str, int] = {}
    for item in fs_items:
        snap[f"fs:{item['path']}"] = item["size"]
    for report in container_reports:
        rname = report["runtime"]
        for vol in report["volumes"]:
            snap[f"{rname}:vol:{vol['name']}"] = vol["size"]
        for img in report["images"]:
            snap[f"{rname}:img:{img['name']}"] = img["size"]
    for item in system_items:
        snap[f"sys:{item['category']}:{item['target']}"] = item["size"]
    return snap


def compute_diff(previous: dict[str, int], current: dict[str, int]) -> dict[str, Any]:
    prev_total = sum(previous.values())
    curr_total = sum(current.values())
    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []

    all_keys = set(previous) | set(current)
    for key in all_keys:
        old_val = previous.get(key)
        new_val = current.get(key)
        if old_val is None and new_val is not None:
            added.append({"key": key, "size": new_val, "delta": new_val})
        elif new_val is None and old_val is not None:
            removed.append({"key": key, "size": old_val, "delta": -old_val})
        elif old_val is not None and new_val is not None and old_val != new_val:
            changed.append({
                "key": key,
                "old_size": old_val,
                "new_size": new_val,
                "delta": new_val - old_val,
            })

    added.sort(key=lambda x: x["size"], reverse=True)
    removed.sort(key=lambda x: x["size"], reverse=True)
    changed.sort(key=lambda x: abs(x["delta"]), reverse=True)
    return {
        "previous_total": prev_total,
        "current_total": curr_total,
        "delta_bytes": curr_total - prev_total,
        "added": added,
        "removed": removed,
        "changed": changed,
    }


# ---------------------------------------------------------------------------
# Output Renderers (Text, JSON, CSV, Cleanup Script)
# ---------------------------------------------------------------------------

def render_container_report_text(
    report: dict[str, Any],
    all_volumes: bool = False,
    tiers_filter: set[int] | None = None,
    si: bool = False,
    now: float | None = None,
) -> None:
    runtime = report["runtime"]
    title = runtime.upper()
    now = now if now is not None else time.time()

    print("\n" + "=" * 78)
    print(f"{title} DISK USAGE (REPORT ONLY)")
    print("=" * 78)

    if report.get("error"):
        print(report["error"])
        return

    if not report["summary_rows"]:
        print(f"No {runtime} disk usage data returned.")
        return

    print(
        f"{'Type':<16} {'Total':>6} {'Active':>7} "
        f"{'Size':>12}  {'Reclaimable'}"
    )
    print("-" * 78)
    for row in report["summary_rows"]:
        print(
            f"{row['type']:<16} {row['total_count']:>6} {row['active_count']:>7} "
            f"{row['size_str']:>12}  {row['reclaimable_str']}"
        )
    print("-" * 78)
    unit_note = "SI decimal" if si else "IEC binary; raw lines above are SI"
    print(
        f"Total {runtime.capitalize()} size:       "
        f"{human_size(report['total_bytes'], si=si)}  ({unit_note})"
    )
    print(
        f"Estimated reclaimable:   "
        f"{human_size(report['reclaimable_bytes'], si=si)}"
    )

    def _allowed(tier: int) -> bool:
        return tiers_filter is None or tier in tiers_filter

    # Database volumes (always highlight because they are Tier 4 even if unused!)
    db_volumes = [v for v in report["volumes"] if v["is_db"] and v["size"] > 0 and _allowed(v["tier"])]
    if db_volumes:
        print(f"\nDATABASE {title} VOLUMES (TIER 4 — HIGH RISK)")
        print("-" * 78)
        print(f"{'Size':>12}  {'Tier':<4} {'Links':>5}  {'Age':>5}  Volume")
        for vol in db_volumes:
            tag_str = f"  [{', '.join(vol['tags'])}]" if vol["tags"] else ""
            print(
                f"{vol['size_str']:>12}  T{vol['tier']:<3} {vol['links']:>5}  "
                f"{format_age(vol['mtime'], now):>5}  {vol['name']}{tag_str}"
            )

    # Model / AI volumes
    model_volumes = [
        v for v in report["volumes"] if v["is_model"] and v["size"] > 0 and _allowed(v["tier"])
    ]
    if model_volumes:
        print(f"\nMODEL / AI {title} VOLUMES")
        print("-" * 78)
        print(f"{'Size':>12}  {'Tier':<4} {'Links':>5}  {'Age':>5}  Volume")
        for vol in model_volumes:
            tag_str = f"  [{', '.join(vol['tags'])}]" if vol["tags"] else ""
            print(
                f"{vol['size_str']:>12}  T{vol['tier']:<3} {vol['links']:>5}  "
                f"{format_age(vol['mtime'], now):>5}  {vol['name']}{tag_str}"
            )

    # Volumes list (Top 10 or all)
    sized_volumes = [v for v in report["volumes"] if v["size"] > 0 and _allowed(v["tier"])]
    shown_volumes = sized_volumes if all_volumes else sized_volumes[:10]
    if shown_volumes:
        heading = (
            f"ALL {title} VOLUMES ({len(shown_volumes)})"
            if all_volumes or len(sized_volumes) <= 10
            else f"LARGEST {title} VOLUMES (TOP 10 OF {len(sized_volumes)}; use --all-volumes for all)"
        )
        print(f"\n{heading}")
        print("-" * 78)
        print(f"{'Size':>12}  {'Tier':<4} {'Links':>5}  {'Age':>5}  Volume")
        for vol in shown_volumes:
            tag_str = f"  [{', '.join(vol['tags'])}]" if vol["tags"] else ""
            print(
                f"{vol['size_str']:>12}  T{vol['tier']:<3} {vol['links']:>5}  "
                f"{format_age(vol['mtime'], now):>5}  {vol['name']}{tag_str}"
            )
            if vol.get("compose_dir"):
                print(f"{'':>31}  project dir: {vol['compose_dir']}")

    # Model / AI images
    model_images = [i for i in report["images"] if i["is_model"] and _allowed(i["tier"])]
    if model_images:
        print(f"\nMODEL / AI {title} IMAGES")
        print("-" * 78)
        print(f"{'Size':>12}  {'Tier':<4} {'Used':>5}  Image")
        for img in model_images:
            tag_str = f"  [{', '.join(img['tags'])}]" if img["tags"] else ""
            print(
                f"{img['size_str']:>12}  T{img['tier']:<3} {img['containers']:>5}  "
                f"{img['name']}{tag_str}"
            )

    # Unused images (non-active)
    unused_images = [i for i in report["images"] if i["containers"] == 0 and _allowed(i["tier"])]
    if unused_images:
        print(f"\nUNUSED {title} IMAGES ({len(unused_images)})")
        print("-" * 78)
        print(f"{'Size':>12}  {'Tier':<4} {'Used':>5}  Image")
        for img in unused_images:
            tag_str = f"  [{', '.join(img['tags'])}]" if img["tags"] else ""
            print(
                f"{img['size_str']:>12}  T{img['tier']:<3} {img['containers']:>5}  "
                f"{img['name']}{tag_str}"
            )

    # Stopped containers
    stopped = [c for c in report["stopped_containers"] if _allowed(c["tier"])]
    if stopped:
        print(f"\nSTOPPED {title} CONTAINERS ({len(stopped)})")
        print("-" * 78)
        print(f"{'Size':>12}  {'Tier':<4} {'ID':<12}  {'Name':<24}  Status")
        for ctr in stopped:
            print(
                f"{ctr['size_str']:>12}  T{ctr['tier']:<3} {ctr['id']:<12}  "
                f"{ctr['name']:<24}  {ctr['status']}"
            )

    # Safe targeted advice
    has_risky_unused_volumes = any(
        v["links"] == 0 and v["tier"] in (3, 4) for v in report["volumes"]
    )
    print(f"\nTo inspect or clean up {runtime.capitalize()} safely, use:")
    print(f"  {runtime} system df -v               # detailed breakdown")
    if report["build_cache_reclaimable"] > 0:
        print(f"  {runtime} builder prune              # [T1] clean unused build cache")
    if any(i["is_dangling"] and i["containers"] == 0 for i in report["images"]):
        print(f"  {runtime} image prune                # [T1] clean dangling (<none>) images")
    if report["stopped_containers"]:
        print(f"  {runtime} container prune            # [T2] clean stopped containers")
    if has_risky_unused_volumes:
        print(
            f"  WARNING: Unused T3/T4 volumes exist — avoid blanket '{runtime} volume prune'."
        )
        print(f"  {runtime} volume inspect <name>      # inspect volume labels/mountpoint first")
        print(f"  {runtime} volume rm <name>           # remove only verified volume(s)")


def render_system_report_text(
    system_items: list[dict[str, Any]],
    si: bool = False,
) -> None:
    print("\n" + "=" * 78)
    print("LINUX SYSTEM BLOAT (REPORT ONLY)")
    print("=" * 78)
    if not system_items:
        print("No reclaimable system caches found (or tools unavailable).")
        return

    print(f"{'Size':>12}  {'Tier':<4} {'Category':<26}  Target / Details")
    print("-" * 78)
    for item in system_items:
        size_label = human_size(item["size"], si=si) if item["size"] > 0 else "unknown"
        print(
            f"{size_label:>12}  T{item['tier']:<3} {item['category']:<26}  "
            f"{item['target']}"
        )
        if item.get("details"):
            print(f"{'':>20}{item['details']}")
        cmd = item.get("cleanup_cmd")
        if isinstance(cmd, str):
            print(f"{'':>20}hint: {cmd}")
        elif isinstance(cmd, list):
            print(f"{'':>20}hint: {len(cmd)} snap remove command(s) (use --emit-cleanup)")


def render_tier_summary_text(
    tiers: dict[int, dict[str, Any]],
    si: bool = False,
) -> None:
    print("\n" + "=" * 78)
    print("REMOVAL SAFETY SUMMARY (4-TIER FRAMEWORK)")
    print("=" * 78)
    print(f"{'Tier':<6} {'Risk Level':<16} {'Items':>6}  {'Reclaimable':>12}  {'Active/In-Use':>13}  Description")
    print("-" * 78)
    total_reclaimable = 0
    total_active = 0
    for t in (1, 2, 3, 4):
        b = tiers[t]
        total_reclaimable += b["reclaimable_bytes"]
        total_active += b["active_bytes"]
        active_str = human_size(b["active_bytes"], si=si) if b["active_bytes"] > 0 else "-"
        print(
            f"{b['code']:<6} {b['risk']:<16} {b['count']:>6}  "
            f"{human_size(b['reclaimable_bytes'], si=si):>12}  {active_str:>13}  "
            f"{b['name']}"
        )
    print("-" * 78)
    print(f"Total reclaimable (T1-T4): {human_size(total_reclaimable, si=si)}")
    if total_active > 0:
        print(f"Active / in-use (T4):      {human_size(total_active, si=si)}")


def render_diff_text(
    diff_result: dict[str, Any],
    baseline_path: Path,
    si: bool = False,
) -> None:
    print("\n" + "=" * 78)
    print(f"DIFF AGAINST PREVIOUS SCAN ({baseline_path.name})")
    print("=" * 78)
    delta = diff_result["delta_bytes"]
    sign = "+" if delta > 0 else ""
    print(f"Previous total: {human_size(diff_result['previous_total'], si=si)}")
    print(f"Current total:  {human_size(diff_result['current_total'], si=si)}")
    print(f"Net change:     {sign}{human_size(delta, si=si)}")

    if diff_result["added"]:
        print(f"\nNew items ({len(diff_result['added'])}):")
        for entry in diff_result["added"][:15]:
            print(f"  + {human_size(entry['size'], si=si):>12}  {entry['key']}")
    if diff_result["removed"]:
        print(f"\nRemoved items ({len(diff_result['removed'])}):")
        for entry in diff_result["removed"][:15]:
            print(f"  - {human_size(entry['size'], si=si):>12}  {entry['key']}")
    if diff_result["changed"]:
        print(f"\nChanged items ({len(diff_result['changed'])}):")
        for entry in diff_result["changed"][:15]:
            d = entry["delta"]
            s = "+" if d > 0 else ""
            print(
                f"  ~ {s}{human_size(d, si=si):>12}  "
                f"({human_size(entry['old_size'], si=si)} -> {human_size(entry['new_size'], si=si)})  "
                f"{entry['key']}"
            )
    if not (diff_result["added"] or diff_result["removed"] or diff_result["changed"]):
        print("\nNo changes detected compared to baseline.")


def render_cleanup_script(
    fs_items: list[dict[str, Any]],
    container_reports: list[dict[str, Any]],
    system_items: list[dict[str, Any]],
    tiers: dict[int, dict[str, Any]],
    si: bool = False,
    tiers_filter: set[int] | None = None,
) -> str:
    """Emit a reviewable, annotated bash script grouped by safety tier (strictly read-only)."""
    included_tiers = sorted(tiers_filter) if tiers_filter is not None else [1, 2, 3, 4]
    lines: list[str] = [
        "#!/usr/bin/env bash",
        "# Generated by scan_for_bloat.py (--emit-cleanup, READ-ONLY).",
        "# REVIEW EVERY COMMAND CAREFULLY BEFORE RUNNING.",
        "# Tier 2, Tier 3, and Tier 4 commands are commented out by default.",
        "set -euo pipefail",
        "",
    ]

    for t in included_tiers:
        b = tiers[t]
        lines.append(
            f"# {b['code']} ({b['risk']}): {b['count']} item(s), "
            f"{human_size(b['reclaimable_bytes'], si=si)} reclaimable — {b['name']}"
        )
    lines.append("")

    # --- Tier 1 ---
    if 1 in included_tiers:
        lines.append("# ======================================================================")
        lines.append("# TIER 1 — Safe / Auto-Regenerated (Very Low Risk)")
        lines.append("# ======================================================================")
        t1_any = False
        for item in fs_items:
            if item["tier"] != 1:
                continue
            t1_any = True
            lines.append(
                f"# [{human_size(item['size'], si=si)}] {item['category']}"
            )
            lines.append(f"rm -rf -- {shlex.quote(str(item['path']))}")

        for report in container_reports:
            rt = report["runtime"]
            if report["build_cache_reclaimable"] > 0:
                t1_any = True
                lines.append(
                    f"# [{human_size(report['build_cache_reclaimable'], si=si)}] {rt} unused build cache"
                )
                lines.append(f"{rt} builder prune -f")
            if any(i["tier"] == 1 for i in report["images"]):
                t1_any = True
                lines.append(f"# {rt} dangling (<none>) images")
                lines.append(f"{rt} image prune -f")

        for item in system_items:
            if item["tier"] != 1:
                continue
            t1_any = True
            lines.append(f"# [{human_size(item['size'], si=si)}] {item['category']}")
            cmd = item.get("cleanup_cmd")
            if isinstance(cmd, list):
                for subcmd in cmd:
                    lines.append(f"# {subcmd}")
            elif isinstance(cmd, str):
                # Keep sudo/system commands commented so user opts in deliberately
                lines.append(f"# {cmd}")

        if not t1_any:
            lines.append("# (No Tier 1 items found)")
        lines.append("")

    # --- Tier 2 ---
    if 2 in included_tiers:
        lines.append("# ======================================================================")
        lines.append("# TIER 2 — Reproducible Dependencies & Build Outputs (Low Risk)")
        lines.append("# Uncomment only for inactive projects after verifying lockfiles/manifests.")
        lines.append("# ======================================================================")
        t2_any = False
        for item in fs_items:
            if item["tier"] != 2:
                continue
            t2_any = True
            manifest_note = f" (manifest: {item['manifest']})" if item.get("manifest") else ""
            lines.append(
                f"# [{human_size(item['size'], si=si)}] {item['category']}{manifest_note}"
            )
            lines.append(f"# rm -rf -- {shlex.quote(str(item['path']))}")

        for report in container_reports:
            rt = report["runtime"]
            for img in report["images"]:
                if img["tier"] == 2:
                    t2_any = True
                    lines.append(f"# [{img['size_str']}] Unused {rt} image: {img['name']}")
                    lines.append(f"# {rt} image rm {shlex.quote(img['name'])}")
            for ctr in report["stopped_containers"]:
                if ctr["tier"] == 2:
                    t2_any = True
                    lines.append(f"# [{ctr['size_str']}] Stopped {rt} container: {ctr['name']}")
                    lines.append(f"# {rt} container rm {shlex.quote(ctr['id'])}")

        if not t2_any:
            lines.append("# (No Tier 2 items found)")
        lines.append("")

    # --- Tier 3 ---
    if 3 in included_tiers:
        lines.append("# ======================================================================")
        lines.append("# TIER 3 — Large Re-Downloadable Assets & Inactive App State (Medium Risk)")
        lines.append("# Inspect contents first; NEVER run blanket 'docker volume prune'.")
        lines.append("# ======================================================================")
        t3_any = False
        for item in fs_items:
            if item["tier"] != 3:
                continue
            t3_any = True
            lines.append(f"# [{human_size(item['size'], si=si)}] {item['category']}")
            lines.append(f"# rm -rf -- {shlex.quote(str(item['path']))}")

        for report in container_reports:
            rt = report["runtime"]
            for vol in report["volumes"]:
                if vol["tier"] == 3 and vol["size"] > 0:
                    t3_any = True
                    tags = ", ".join(vol["tags"])
                    lines.append(f"# [{vol['size_str']}] {rt} volume ({tags}): {vol['tier_reason']}")
                    lines.append(f"# {rt} volume inspect {shlex.quote(vol['name'])}")
                    lines.append(f"# {rt} volume rm {shlex.quote(vol['name'])}")

        for item in system_items:
            if item["tier"] == 3:
                t3_any = True
                lines.append(f"# [{human_size(item['size'], si=si)}] {item['category']}: {item['tier_reason']}")
                if isinstance(item.get("cleanup_cmd"), str):
                    lines.append(f"# {item['cleanup_cmd']}")

        if not t3_any:
            lines.append("# (No Tier 3 items found)")
        lines.append("")

    # --- Tier 4 ---
    if 4 in included_tiers:
        lines.append("# ======================================================================")
        lines.append("# TIER 4 — Stateful, Active, or Potentially Irreplaceable Data (High Risk)")
        lines.append("# INSPECTION ONLY — DO NOT DELETE WITHOUT EXPLICIT BACKUP & VERIFICATION.")
        lines.append("# ======================================================================")
        t4_any = False
        for report in container_reports:
            rt = report["runtime"]
            for vol in report["volumes"]:
                if vol["tier"] == 4 and vol["size"] > 0:
                    t4_any = True
                    lines.append(f"# [{vol['size_str']}] {rt} volume (Links: {vol['links']}): {vol['tier_reason']}")
                    lines.append(f"# {rt} volume inspect {shlex.quote(vol['name'])}")
        if not t4_any:
            lines.append("# (No Tier 4 items found)")
        lines.append("")

    return "\n".join(lines)


def serialize_json_payload(
    targets: list[Path],
    fs_items: list[dict[str, Any]],
    container_reports: list[dict[str, Any]],
    system_items: list[dict[str, Any]],
    tiers: dict[int, dict[str, Any]],
    error_stats: dict[str, int],
    args: argparse.Namespace,
    diff_result: dict[str, Any] | None = None,
    baseline_path: Path | None = None,
) -> dict[str, Any]:
    total_fs = sum(i["size"] for i in fs_items)
    unique_fs = sum(i["unique_size"] for i in fs_items)
    category_summary: dict[str, int] = defaultdict(int)
    for item in fs_items:
        category_summary[item["category"]] += item["size"]

    payload: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "mode": "READ ONLY",
        "size_unit_mode": "SI" if args.si else "IEC",
        "disk_usage_blocks": bool(args.disk_usage),
        "targets": [str(t) for t in targets],
        "filesystem_summary": {
            "items_found": len(fs_items),
            "total_bytes": total_fs,
            "unique_bytes": unique_fs,
            "hardlink_shared_bytes": max(0, total_fs - unique_fs),
            "by_category": dict(
                sorted(category_summary.items(), key=lambda x: x[1], reverse=True)
            ),
        },
        "filesystem_items": [
            {
                "source": item["source"],
                "path": str(item["path"]),
                "category": item["category"],
                "tier": item["tier"],
                "tier_reason": item["tier_reason"],
                "size": item["size"],
                "unique_size": item["unique_size"],
                "size_human": human_size(item["size"], si=args.si),
                "age_days": item["age_days"],
                "manifest": item.get("manifest"),
                "reclaimable": item["reclaimable"],
            }
            for item in fs_items
        ],
        "containers": container_reports,
        "system_items": system_items,
        "tier_summary": {str(k): v for k, v in tiers.items()},
        "errors": error_stats,
    }
    if diff_result is not None and baseline_path is not None:
        payload["diff"] = {
            "baseline": str(baseline_path),
            **diff_result,
        }
    return payload


def render_csv(
    fs_items: list[dict[str, Any]],
    container_reports: list[dict[str, Any]],
    system_items: list[dict[str, Any]],
    si: bool = False,
) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "source",
        "tier",
        "reclaimable",
        "size_bytes",
        "size_human",
        "age_days",
        "category",
        "path_or_name",
        "details",
    ])

    for item in fs_items:
        writer.writerow([
            item["source"],
            f"T{item['tier']}",
            str(item["reclaimable"]).lower(),
            item["size"],
            human_size(item["size"], si=si),
            "" if item["age_days"] is None else item["age_days"],
            item["category"],
            str(item["path"]),
            item["tier_reason"],
        ])

    for report in container_reports:
        rt = report["runtime"]
        if report["build_cache_reclaimable"] > 0:
            writer.writerow([
                rt,
                "T1",
                "true",
                report["build_cache_reclaimable"],
                human_size(report["build_cache_reclaimable"], si=si),
                "",
                f"{rt.capitalize()} build cache",
                "build-cache",
                "Unused build cache",
            ])
        for vol in report["volumes"]:
            if vol["size"] == 0 and vol["links"] == 0:
                continue
            writer.writerow([
                rt,
                f"T{vol['tier']}",
                str(vol["reclaimable"]).lower(),
                vol["size"],
                human_size(vol["size"], si=si),
                "" if vol["age_days"] is None else vol["age_days"],
                f"{rt.capitalize()} volume",
                vol["name"],
                "; ".join(filter(None, [vol["tier_reason"], ", ".join(vol["tags"])])),
            ])
        for img in report["images"]:
            writer.writerow([
                rt,
                f"T{img['tier']}",
                str(img["reclaimable"]).lower(),
                img["size"],
                human_size(img["size"], si=si),
                "",
                f"{rt.capitalize()} image",
                img["name"],
                img["tier_reason"],
            ])
        for ctr in report["stopped_containers"]:
            writer.writerow([
                rt,
                f"T{ctr['tier']}",
                "true",
                ctr["size"],
                human_size(ctr["size"], si=si),
                "",
                f"{rt.capitalize()} stopped container",
                ctr["name"],
                ctr["status"],
            ])

    for item in system_items:
        writer.writerow([
            "system",
            f"T{item['tier']}",
            str(item["reclaimable"]).lower(),
            item["size"],
            human_size(item["size"], si=si),
            "",
            item["category"],
            item["target"],
            item["tier_reason"],
        ])

    return buf.getvalue()


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Report regenerable development directories, global caches, "
            "LLM models, container disk usage, and Linux system bloat (read-only)."
        )
    )

    parser.add_argument(
        "directories",
        nargs="*",
        help=(
            "Directories to scan. Defaults to '.' "
            "(or common model locations when --models is set)."
        ),
    )

    # Scan scope flags
    scope = parser.add_argument_group("Scan Scope")
    scope.add_argument(
        "--include-builds",
        action="store_true",
        help="Include dist, build, and htmlcov directories.",
    )
    scope.add_argument(
        "--models",
        action="store_true",
        help=(
            "Include LLM/ML model caches and weight files (.gguf, .ggml, "
            ".safetensors, .llamafile, .onnx, contextual .pt/.pth/.ckpt/.bin, "
            "Hugging Face, Ollama, LM Studio, ComfyUI, vLLM, Whisper). "
            "When no directories are specified, scans common model locations."
        ),
    )
    scope.add_argument(
        "--caches",
        action="store_true",
        help=(
            "Include global package, toolchain, and browser caches "
            "(pip, uv, pnpm, npm, yarn, playwright, puppeteer, torch, cargo, go, maven, gradle)."
        ),
    )
    scope.add_argument(
        "--docker",
        action="store_true",
        help="Report Docker disk usage (images, containers, volumes, build cache).",
    )
    scope.add_argument(
        "--podman",
        action="store_true",
        help="Report Podman disk usage (images, containers, volumes).",
    )
    scope.add_argument(
        "--system",
        action="store_true",
        help="Report Linux system bloat (systemd journals, apt cache, disabled snaps, flatpak, trash).",
    )
    scope.add_argument(
        "--all",
        action="store_true",
        help="Enable --include-builds, --models, --caches, --docker, --podman (if installed), and --system.",
    )
    scope.add_argument(
        "--all-volumes",
        action="store_true",
        help="List all container volumes instead of only the Top 10.",
    )

    # Filtering & measurement flags
    filt = parser.add_argument_group("Filtering & Measurement")
    filt.add_argument(
        "--min-size",
        default=None,
        help="Hide items smaller than SIZE (e.g. 10MB, 500KiB, 1GiB).",
    )
    filt.add_argument(
        "--older-than",
        default=None,
        help="Only include filesystem/cache items older than DURATION (e.g. 30d, 12w, 6mo, 1y).",
    )
    filt.add_argument(
        "--top",
        type=int,
        default=None,
        help="Show only the top N largest filesystem/cache items (summaries still reflect all matches).",
    )
    filt.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="PATTERN",
        help="Skip paths matching glob, folder name, or path prefix (repeatable).",
    )
    filt.add_argument(
        "--tier",
        default=None,
        help="Filter displayed items by removal safety tier(s), e.g. '1' or '1,2'.",
    )
    filt.add_argument(
        "--disk-usage",
        action="store_true",
        help="Measure allocated disk blocks (st_blocks * 512) instead of apparent file size.",
    )
    filt.add_argument(
        "--si",
        action="store_true",
        help="Format sizes in decimal SI units (kB, MB, GB) instead of binary IEC units (KiB, MiB, GiB).",
    )

    # Output, diff & logging flags
    out = parser.add_argument_group("Output, Diff & Logging")
    fmt = out.add_mutually_exclusive_group()
    fmt.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    fmt.add_argument(
        "--csv",
        action="store_true",
        help="Emit machine-readable CSV output.",
    )
    fmt.add_argument(
        "--emit-cleanup",
        action="store_true",
        help="Emit a reviewable, annotated bash cleanup script grouped by safety tier (read-only).",
    )
    out.add_argument(
        "--diff",
        nargs="?",
        const="__LATEST__",
        default=None,
        metavar="FILE",
        help="Compare against a prior scan log/JSON (defaults to the latest file in logs/).",
    )
    out.add_argument(
        "--no-log",
        action="store_true",
        help="Do not write a report file under logs/.",
    )
    out.add_argument(
        "--log-dir",
        default=None,
        help="Directory for log output (defaults to logs/ next to scan_for_bloat.py).",
    )
    out.add_argument(
        "--no-progress",
        action="store_true",
        help="Disable live scan progress indicator on stderr.",
    )

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Expand --all convenience flag
    run_include_builds = args.include_builds or args.all
    run_models = args.models or args.all
    run_caches = args.caches or args.all
    run_docker = args.docker or (args.all and shutil.which("docker") is not None)
    run_podman = args.podman or (args.all and shutil.which("podman") is not None)
    run_system = args.system or args.all

    # Parse filter arguments
    min_size_bytes = 0
    if args.min_size:
        try:
            min_size_bytes = parse_size(args.min_size, default_si_for_two_letter=True)
        except ValueError as exc:
            parser.error(str(exc))

    older_than_secs: float | None = None
    if args.older_than:
        try:
            older_than_secs = parse_duration(args.older_than)
        except ValueError as exc:
            parser.error(str(exc))

    tiers_filter: set[int] | None = None
    if args.tier:
        try:
            tiers_filter = parse_tiers(args.tier)
        except ValueError as exc:
            parser.error(str(exc))

    if args.top is not None and args.top <= 0:
        parser.error("--top must be a positive integer.")

    # Resolve target directories
    models_only_dirs: set[Path] = set()
    if args.directories:
        directories: list[Path] = []
        for raw in args.directories:
            path = Path(raw).expanduser().resolve()
            if not path.is_dir():
                parser.error(f"Invalid directory: {path}")
            directories.append(path)
        directories = deduplicate_directories(directories)
    elif run_models:
        existing: list[Path] = []
        for raw, models_only in DEFAULT_MODEL_LOCATIONS:
            try:
                candidate = Path(raw).expanduser()
                if candidate.is_dir():
                    resolved = candidate.resolve()
                    existing.append(resolved)
                    if models_only:
                        models_only_dirs.add(resolved)
            except OSError:
                continue
        directories = deduplicate_directories(existing)
        if not directories and not (run_caches or run_docker or run_podman or run_system):
            parser.error("No default model directories found.")
    elif run_caches or run_docker or run_podman or run_system:
        directories = []
    else:
        directories = [Path(".").expanduser().resolve()]

    # Determine log destination before running so --diff excludes current output
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_dir = (
        Path(args.log_dir).expanduser().resolve()
        if args.log_dir
        else Path(__file__).resolve().parent / "logs"
    )
    if args.json:
        log_ext = ".json"
    elif args.csv:
        log_ext = ".csv"
    elif args.emit_cleanup:
        log_ext = ".sh"
    else:
        log_ext = ".log"
    log_path = None if args.no_log else log_dir / f"scan_for_bloat_{timestamp}{log_ext}"

    # Resolve baseline for --diff BEFORE creating the new log file
    baseline_path: Path | None = None
    previous_snapshot: dict[str, int] | None = None
    if args.diff is not None:
        if args.diff == "__LATEST__":
            baseline_path = find_latest_prior_snapshot(log_dir, exclude_path=log_path)
            if baseline_path is None:
                parser.error(f"No previous scan log found in {log_dir} to diff against.")
        else:
            baseline_path = Path(args.diff).expanduser().resolve()
            if not baseline_path.is_file():
                parser.error(f"Diff baseline file not found: {baseline_path}")
        try:
            previous_snapshot = load_snapshot(baseline_path)
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"Failed to read baseline {baseline_path}: {exc}")

    # Run scans
    now = time.time()
    error_stats = {"permission_denied": 0, "other_errors": 0}
    global_hardlinks: set[tuple[int, int]] = set()
    show_progress = not (args.no_progress or args.json or args.csv or args.emit_cleanup)
    progress = ProgressReporter(enabled=show_progress)

    raw_fs_items: list[dict[str, Any]] = []
    try:
        if directories:
            for directory in directories:
                raw_fs_items.extend(
                    scan(
                        directory,
                        include_builds=run_include_builds,
                        include_models=run_models,
                        models_only=directory in models_only_dirs,
                        disk_usage=args.disk_usage,
                        exclude_patterns=args.exclude,
                        global_hardlinks=global_hardlinks,
                        error_stats=error_stats,
                        progress=progress,
                        now=now,
                    )
                )

        if run_caches:
            raw_fs_items.extend(
                scan_caches(
                    disk_usage=args.disk_usage,
                    exclude_patterns=args.exclude,
                    global_hardlinks=global_hardlinks,
                    error_stats=error_stats,
                    progress=progress,
                    now=now,
                )
            )
    finally:
        progress.clear()

    fs_items = deduplicate_path_items(raw_fs_items)

    # Apply filesystem filters (--min-size, --older-than, --tier)
    filtered_fs_items: list[dict[str, Any]] = []
    for item in fs_items:
        if min_size_bytes > 0 and item["size"] < min_size_bytes:
            continue
        if older_than_secs is not None:
            if item["mtime"] is None or (now - item["mtime"]) < older_than_secs:
                continue
        if tiers_filter is not None and item["tier"] not in tiers_filter:
            continue
        filtered_fs_items.append(item)

    # Container runtimes
    container_reports: list[dict[str, Any]] = []
    if run_docker:
        container_reports.append(
            filter_container_report(
                scan_container_runtime("docker", now=now),
                tiers_filter=tiers_filter,
                min_size_bytes=min_size_bytes,
            )
        )
    if run_podman:
        container_reports.append(
            filter_container_report(
                scan_container_runtime("podman", now=now),
                tiers_filter=tiers_filter,
                min_size_bytes=min_size_bytes,
            )
        )

    # System bloat
    system_items: list[dict[str, Any]] = []
    if run_system:
        raw_system = scan_system(disk_usage=args.disk_usage, error_stats=error_stats)
        for item in raw_system:
            if min_size_bytes > 0 and item["size"] > 0 and item["size"] < min_size_bytes:
                continue
            if tiers_filter is not None and item["tier"] not in tiers_filter:
                continue
            system_items.append(item)

    # Tier aggregation
    tiers = aggregate_tiers(filtered_fs_items, container_reports, system_items)

    # Diff computation
    diff_result: dict[str, Any] | None = None
    if previous_snapshot is not None:
        current_snapshot = build_current_snapshot(
            filtered_fs_items, container_reports, system_items
        )
        diff_result = compute_diff(previous_snapshot, current_snapshot)

    # Prepare log writer context
    if log_path is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_cm: Any = log_path.open("w", encoding="utf-8")
    else:
        log_cm = nullcontext(None)

    with log_cm as log_file:
        out_stream = Tee(sys.stdout, log_file) if log_file is not None else sys.stdout
        with redirect_stdout(out_stream):
            if args.json:
                payload = serialize_json_payload(
                    targets=directories,
                    fs_items=filtered_fs_items,
                    container_reports=container_reports,
                    system_items=system_items,
                    tiers=tiers,
                    error_stats=error_stats,
                    args=args,
                    diff_result=diff_result,
                    baseline_path=baseline_path,
                )
                print(json.dumps(payload, indent=2))
                return 0

            if args.csv:
                sys.stdout.write(
                    render_csv(filtered_fs_items, container_reports, system_items, si=args.si)
                )
                return 0

            if args.emit_cleanup:
                print(
                    render_cleanup_script(
                        filtered_fs_items,
                        container_reports,
                        system_items,
                        tiers,
                        si=args.si,
                        tiers_filter=tiers_filter,
                    )
                )
                return 0

            # --- Human-readable report ---
            if len(directories) == 1:
                suffix = " (models only)" if directories[0] in models_only_dirs else ""
                print(f"Scanning: {directories[0]}{suffix}")
            elif len(directories) > 1:
                print("Scanning:")
                for directory in directories:
                    suffix = " (models only)" if directory in models_only_dirs else ""
                    print(f"  - {directory}{suffix}")
            else:
                active_modes = [
                    label
                    for flag, label in (
                        (run_caches, "Global caches"),
                        (run_docker, "Docker"),
                        (run_podman, "Podman"),
                        (run_system, "Linux system"),
                    )
                    if flag
                ]
                print(f"Scanning: {', '.join(active_modes) if active_modes else 'None'}")

            print("Mode: READ ONLY")
            unit_desc = "SI decimal (1000)" if args.si else "IEC binary (1024)"
            measure_desc = "allocated blocks (st_blocks)" if args.disk_usage else "apparent size (st_size)"
            print(f"Sizing: {measure_desc}, {unit_desc}")

            active_filters: list[str] = []
            if min_size_bytes > 0:
                active_filters.append(f"min-size={args.min_size}")
            if args.older_than:
                active_filters.append(f"older-than={args.older_than}")
            if tiers_filter is not None:
                active_filters.append("tiers=" + ",".join(f"T{t}" for t in sorted(tiers_filter)))
            if args.top is not None:
                active_filters.append(f"top={args.top}")
            if args.exclude:
                active_filters.append(f"exclude={len(args.exclude)} pattern(s)")
            if active_filters:
                print(f"Filters: {', '.join(active_filters)}")

            if log_path is not None:
                print(f"Log file: {log_path.resolve()}\n")
            else:
                print("Log file: disabled (--no-log)\n")

            if directories or run_caches:
                shown_items = (
                    filtered_fs_items[: args.top]
                    if args.top is not None
                    else filtered_fs_items
                )
                if shown_items:
                    print(f"{'Size':>12}  {'Tier':<4} {'Age':>5}  {'Category':<28}  Path")
                    print("-" * 78)
                    for item in shown_items:
                        note = f"  [manifest: {item['manifest']}]" if item.get("manifest") else ""
                        print(
                            f"{human_size(item['size'], si=args.si):>12}  "
                            f"T{item['tier']:<3} "
                            f"{format_age(item['mtime'], now):>5}  "
                            f"{item['category']:<28}  "
                            f"{item['path']}{note}"
                        )
                    if args.top is not None and len(filtered_fs_items) > args.top:
                        print(
                            f"... showing top {args.top} of {len(filtered_fs_items)} matching items"
                        )

                summary: dict[str, int] = defaultdict(int)
                total = 0
                unique_total = 0
                for item in filtered_fs_items:
                    total += item["size"]
                    unique_total += item["unique_size"]
                    summary[item["category"]] += item["size"]

                print("\n" + "=" * 78)
                print("FILESYSTEM & CACHE SUMMARY")
                print("=" * 78)
                for category, size in sorted(
                    summary.items(), key=lambda x: x[1], reverse=True
                ):
                    print(f"{category:<32} {human_size(size, si=args.si):>12}")
                print("-" * 78)
                print(f"Items found:            {len(filtered_fs_items)}")
                print(f"Total candidate size:   {human_size(total, si=args.si)}")
                if unique_total < total:
                    shared = total - unique_total
                    print(
                        f"Unique (hardlink-dedup): {human_size(unique_total, si=args.si)}  "
                        f"({human_size(shared, si=args.si)} shared via hardlinks)"
                    )

            for report in container_reports:
                render_container_report_text(
                    report,
                    all_volumes=args.all_volumes,
                    tiers_filter=tiers_filter,
                    si=args.si,
                    now=now,
                )

            if run_system:
                render_system_report_text(system_items, si=args.si)

            render_tier_summary_text(tiers, si=args.si)

            if diff_result is not None and baseline_path is not None:
                render_diff_text(diff_result, baseline_path, si=args.si)

            if error_stats["permission_denied"] > 0 or error_stats["other_errors"] > 0:
                parts = []
                if error_stats["permission_denied"] > 0:
                    parts.append(f"{error_stats['permission_denied']} permission denied")
                if error_stats["other_errors"] > 0:
                    parts.append(f"{error_stats['other_errors']} other I/O error(s)")
                print(f"\nNote: Skipped unreadable path(s): {', '.join(parts)}.")

            print("\nReport-only mode: no files or container resources have been deleted.")
            return 0


if __name__ == "__main__":
    raise SystemExit(main())
